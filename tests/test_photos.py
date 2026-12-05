import errno
import io
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from kadius_clock.photos import AlbumFull, InvalidPhoto, MAX_BYTES, PhotoAlbum, PhotoShuffle, photo_frame


class PhotoAlbumTests(unittest.TestCase):
    def test_normalizes_orientation_crop_and_metadata_and_preserves_album_on_failure(self):
        image = Image.new("RGB", (1000, 500), (10, 30, 60))
        metadata = image.getexif()
        metadata[274] = 6
        metadata[305] = "test camera"
        source = io.BytesIO()
        image.save(source, "JPEG", exif=metadata)
        with tempfile.TemporaryDirectory() as state:
            album = PhotoAlbum(state)
            kept = album.add(source.getvalue())
            cropped = album.add(source.getvalue(), crop=True)
            self.assertNotEqual(kept, cropped)
            for photo_id, size in ((kept, (240, 480)), (cropped, (800, 480))):
                with Image.open(album.path(photo_id)) as result:
                    self.assertEqual((result.format, result.size), ("JPEG", size))
                    self.assertFalse(result.getexif())
            for invalid in (b"not an image", bytes(MAX_BYTES + 1)):
                with self.assertRaises(InvalidPhoto):
                    album.add(invalid)
            with patch("kadius_clock.photos.MAX_PIXELS", 20):
                with self.assertRaises(InvalidPhoto):
                    album.add(source.getvalue())
            with patch("kadius_clock.photos.MAX_PHOTOS", 2):
                with self.assertRaises(AlbumFull):
                    album.add(source.getvalue())
            with patch("kadius_clock.photos.os.replace", side_effect=OSError(errno.ENOSPC, "Disk full")):
                with self.assertRaises(OSError):
                    album.add(source.getvalue())
            self.assertEqual(set(album.ids()), {kept, cropped})
            self.assertEqual(len(list(album.directory.iterdir())), 3)

    def test_portrait_photo_keeps_edges_with_full_screen_background(self):
        image = Image.new("RGB", (240, 480), "red")
        image.paste("blue", (0, 400, 240, 480))
        source = io.BytesIO()
        image.save(source, "PNG")
        with tempfile.TemporaryDirectory() as state:
            album = PhotoAlbum(state)
            path = album.path(album.add(source.getvalue()))
            for protected, size in ((False, (800, 480)), (True, (830, 498))):
                frame = photo_frame(path, protected)
                self.assertEqual(frame.size, size)
                width, height = size
                self.assertGreater(frame.getpixel((0, 0))[0], 200)
                self.assertGreater(frame.getpixel((width // 2, 32))[0], 200)
                self.assertGreater(frame.getpixel((width // 2, height - 32))[2], 200)


class PhotoShuffleTests(unittest.TestCase):
    def test_rounds_never_repeat_at_boundary_and_restart_reshuffles(self):
        order = PhotoShuffle()
        ids = ["a", "b", "c"]
        with patch("kadius_clock.photos.shuffle") as shuffle:
            self.assertEqual(order.select(ids, 100, 15), "c")
            self.assertEqual(order.select(ids, 114, 15), "c")
            self.assertEqual(order.select(ids, 115, 15), "b")
            self.assertEqual(order.select(ids, 130, 15), "a")
            shuffle.assert_called_once()
        with patch("kadius_clock.photos.shuffle", side_effect=list.reverse) as shuffle:
            next_round = [order.select(ids, tick, 15) for tick in (145, 160, 175)]
            self.assertNotEqual(next_round[0], "a")
            self.assertCountEqual(next_round, ids)
            shuffle.assert_called_once()
            order.reset()
            self.assertNotEqual(order.select(ids, 176, 15), next_round[-1])
            self.assertEqual(shuffle.call_count, 2)

    def test_deleted_photos_are_skipped_and_new_ones_join_next_round(self):
        order = PhotoShuffle()
        with patch("kadius_clock.photos.shuffle"):
            self.assertEqual(order.select(["a", "b", "c"], 100, 15), "c")
            self.assertEqual(order.select(["a", "d"], 101, 15), "a")
            self.assertEqual(order.select(["a", "d"], 115, 15), "a")
            self.assertEqual(order.select(["a", "d"], 116, 15), "d")
            self.assertEqual(order.select(["d"], 131, 15), "d")
            self.assertIsNone(order.select([], 132, 15))
