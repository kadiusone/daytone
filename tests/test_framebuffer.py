import ctypes
import mmap
import os
import tempfile
import unittest

from kadius_clock.framebuffer import Framebuffer, Touch, VarInfo, normalize


class TouchTests(unittest.TestCase):
    def touch(self):
        touch = Touch.__new__(Touch)
        touch.xrange, touch.yrange = (0, 799), (0, 479)
        touch.x = touch.y = touch.slot = 0
        touch.down = touch.previous = False
        touch.buffer = b""
        touch.last_point = None
        return touch

    def test_linux_variable_info_layout(self):
        self.assertEqual(ctypes.sizeof(VarInfo), 160)
        self.assertEqual(VarInfo.red.offset, 32)

    def test_touch_coordinates_clamp_and_scale(self):
        self.assertEqual(normalize(-5, (0, 4095), 800), 0)
        self.assertEqual(normalize(4096, (0, 4095), 800), 799)
        self.assertEqual(normalize(50, (0, 100), 800), 400)

    def test_one_click_per_contact_with_matching_legacy_and_multitouch(self):
        touch = self.touch()
        for kind, code, value in ((3, 57, 5), (1, 330, 1), (3, 53, 250), (3, 54, 180)):
            self.assertIsNone(touch.decode(kind, code, value))
        self.assertEqual(touch.decode(0, 0, 0), ("down", (250, 180)))
        touch.decode(3, 53, 251)
        self.assertEqual(touch.decode(0, 0, 0), ("move", (251, 180)))
        self.assertIsNone(touch.decode(0, 0, 0))
        touch.decode(3, 57, -1)
        touch.decode(1, 330, 0)
        self.assertEqual(touch.decode(0, 0, 0), ("up", (251, 180)))
        touch.decode(3, 57, 6)
        self.assertEqual(touch.decode(0, 0, 0), ("down", (251, 180)))

    def test_second_contact_is_ignored(self):
        touch = self.touch()
        touch.decode(3, 47, 1)
        touch.decode(3, 53, 700)
        touch.decode(3, 57, 3)
        self.assertIsNone(touch.decode(0, 0, 0))
        self.assertEqual(touch.x, 0)

    def test_binary_event_reads_from_nonblocking_fd(self):
        touch = self.touch()
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, read_fd)
        self.addCleanup(os.close, write_fd)
        os.set_blocking(read_fd, False)
        touch.fd = read_fd
        events = [(3, 53, 400), (3, 54, 240), (1, 330, 1), (0, 0, 0), (1, 330, 0), (0, 0, 0)]
        os.write(write_fd, b"".join(touch.event.pack(0, 0, *event) for event in events))
        self.assertEqual(touch.read(), [("down", (400, 240)), ("up", (400, 240))])
        self.assertEqual(touch.read(), [])

    def test_dropped_events_do_not_generate_phantom_click(self):
        touch = self.touch()
        self.assertEqual(touch.decode(0, 3, 0), ("cancel", None))
        self.assertEqual(touch.decode(0, 0, 0), ("move", (0, 0)))
        touch.decode(3, 57, -1)
        touch.decode(0, 0, 0)
        touch.decode(3, 57, 10)
        self.assertEqual(touch.decode(0, 0, 0), ("down", (0, 0)))


class FramebufferTests(unittest.TestCase):
    def setUp(self):
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
        try:
            import pygame
        except ImportError:
            raise unittest.SkipTest("Install pygame")
        self.pg = pygame

    def test_rgb565_pixel_copy_preserves_row_padding(self):
        for stride in (4, 8):
            with self.subTest(stride=stride), tempfile.TemporaryFile() as file:
                file.write(b"\xaa" * (stride * 2))
                file.flush()
                with mmap.mmap(file.fileno(), stride * 2) as memory:
                    output = Framebuffer.__new__(Framebuffer)
                    output.pg = self.pg
                    output.size = (2, 2)
                    output.native = self.pg.Surface((2, 2), depth=16, masks=(0xF800, 0x07E0, 0x001F, 0))
                    output.stride, output.row_bytes, output.offset = stride, 4, 0
                    output.memory = memory
                    canvas = self.pg.Surface((2, 2))
                    canvas.fill((255, 0, 0))
                    output.present(canvas)
                    self.assertEqual(memory[:4], b"\x00\xf8" * 2)
                    self.assertEqual(memory[stride:stride + 4], b"\x00\xf8" * 2)
                    if stride == 8:
                        self.assertEqual(memory[4:8], b"\xaa" * 4)


if __name__ == "__main__":
    unittest.main()
