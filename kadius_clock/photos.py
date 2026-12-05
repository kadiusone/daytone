"""Local album of display-sized JPEGs shared by the panel and touchscreen."""
import fcntl
import io
import os
import re
from pathlib import Path
from random import randrange, shuffle
from tempfile import NamedTemporaryFile
from uuid import uuid4

from PIL import Image, ImageFilter, ImageOps

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 16_000_000
MAX_PHOTOS = 50
PHOTO_SIZE = (800, 480)
PHOTO_INTERVALS = (15, 30, 60)
LANCZOS = getattr(Image, "Resampling", Image).LANCZOS


def photo_frame(path, protected):
    width, height = PHOTO_SIZE
    size = (width + 30, height + 18) if protected else PHOTO_SIZE
    with Image.open(path, formats=("JPEG",)) as image:
        if image.width * height == image.height * width:
            return image.resize(size, LANCZOS)
        # Extend the edges with the same photo while keeping the original composition visible.
        backdrop = ImageOps.fit(image, (160, 96), LANCZOS).filter(ImageFilter.GaussianBlur(10))
        frame = backdrop.resize(size, LANCZOS)
        max_size = (width - 16, height - 16) if protected else PHOTO_SIZE
        inset = ImageOps.contain(image, max_size, LANCZOS)
        frame.paste(inset, ((frame.width - inset.width) // 2, (frame.height - inset.height) // 2))
        return frame


class PhotoShuffle:
    def __init__(self):
        self.current = None
        self.pending = []
        self.changed_at = None

    def reset(self):
        self.pending.clear()
        self.changed_at = None

    def select(self, ids, tick, interval):
        if not ids:
            self.reset()
            return None
        if self.changed_at is not None and tick < self.changed_at + interval and self.current in ids:
            return self.current

        available = set(ids)
        self.pending = [photo_id for photo_id in self.pending if photo_id in available]
        if not self.pending:
            self.pending = list(ids)
            shuffle(self.pending)
            if len(self.pending) > 1 and self.pending[-1] == self.current:
                index = randrange(len(self.pending) - 1)
                self.pending[index], self.pending[-1] = self.pending[-1], self.pending[index]
        self.current = self.pending.pop()
        self.changed_at = tick
        return self.current


class InvalidPhoto(ValueError):
    pass


class AlbumFull(ValueError):
    pass


class PhotoAlbum:
    def __init__(self, state_dir):
        self.directory = Path(state_dir) / "photos"

    def path(self, photo_id):
        if not re.fullmatch(r"[a-f0-9]{32}", photo_id):
            raise FileNotFoundError(photo_id)
        return self.directory / f"{photo_id}.jpg"

    def ids(self):
        return sorted(path.stem for path in self.directory.glob("*.jpg")
                      if re.fullmatch(r"[a-f0-9]{32}", path.stem))

    def add(self, data, crop=False):
        if not 0 < len(data) <= MAX_BYTES:
            raise InvalidPhoto("Invalid file size")
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.directory / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if len(self.ids()) >= MAX_PHOTOS:
                raise AlbumFull()
            try:
                with Image.open(io.BytesIO(data), formats=("JPEG", "PNG")) as source:
                    if source.width * source.height > MAX_PIXELS or getattr(source, "is_animated", False):
                        raise InvalidPhoto("Invalid dimensions or animated photo")
                    image = ImageOps.exif_transpose(source)
                    # Palette modes must be converted before high-quality resampling.
                    transparent = "A" in image.getbands() or "transparency" in image.info
                    image = image.convert("RGBA" if transparent else "RGB")
                    if crop:
                        image = ImageOps.fit(image, PHOTO_SIZE, LANCZOS)
                    else:
                        image.thumbnail(PHOTO_SIZE, LANCZOS)
                    if transparent:
                        background = Image.new("RGB", image.size)
                        background.paste(image, mask=image.getchannel("A"))
                        image = background
                    image.info.clear()
            except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
                raise InvalidPhoto("Cannot decode photo") from exc

            photo_id = uuid4().hex
            temporary = None
            try:
                with NamedTemporaryFile(dir=self.directory, delete=False) as stream:
                    temporary = Path(stream.name)
                    image.save(stream, format="JPEG", quality=88)
                os.replace(temporary, self.path(photo_id))
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        return photo_id
