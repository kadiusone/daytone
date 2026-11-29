"""Linux fbdev output and evdev touch for panels with unreliable EGL scanout.

Pygame still renders all UI pixels. This adapter only copies the completed frame
to the kernel's framebuffer and maps the first touch contact to UI coordinates.
"""
import ctypes
import fcntl
import mmap
import os
import struct


class Bitfield(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint32) for name in ("offset", "length", "msb_right")]


class VarInfo(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint32) for name in (
        "xres", "yres", "xres_virtual", "yres_virtual", "xoffset", "yoffset", "bits_per_pixel", "grayscale")]
    _fields_ += [(name, Bitfield) for name in ("red", "green", "blue", "transp")]
    _fields_ += [(name, ctypes.c_uint32) for name in (
        "nonstd", "activate", "height", "width", "accel_flags", "pixclock", "left_margin", "right_margin",
        "upper_margin", "lower_margin", "hsync_len", "vsync_len", "sync", "vmode", "rotate", "colorspace")]
    _fields_ += [("reserved", ctypes.c_uint32 * 4)]


class FixInfo(ctypes.Structure):
    _fields_ = [("id", ctypes.c_char * 16), ("smem_start", ctypes.c_ulong),
                ("smem_len", ctypes.c_uint32), ("type", ctypes.c_uint32),
                ("type_aux", ctypes.c_uint32), ("visual", ctypes.c_uint32),
                ("xpanstep", ctypes.c_uint16), ("ypanstep", ctypes.c_uint16),
                ("ywrapstep", ctypes.c_uint16), ("line_length", ctypes.c_uint32),
                ("mmio_start", ctypes.c_ulong), ("mmio_len", ctypes.c_uint32),
                ("accel", ctypes.c_uint32), ("capabilities", ctypes.c_uint16),
                ("reserved", ctypes.c_uint16 * 2)]


def ioctl_info(fd, command, cls):
    buffer = bytearray(ctypes.sizeof(cls))
    fcntl.ioctl(fd, command, buffer, True)
    return cls.from_buffer_copy(buffer)


def axis_range(fd, axis):
    # EVIOCGABS(axis), struct input_absinfo (six signed 32-bit integers).
    buffer = bytearray(24)
    fcntl.ioctl(fd, 0x80184540 + axis, buffer, True)
    _, minimum, maximum, *_ = struct.unpack("=6i", buffer)
    if maximum <= minimum:
        raise ValueError("Invalid touch axis range")
    return minimum, maximum


def normalize(value, limits, extent):
    low, high = limits
    return max(0, min(extent - 1, round((value - low) * (extent - 1) / (high - low))))


class Touch:
    event = struct.Struct("@llHHi")

    def __init__(self, path):
        self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            try:
                self.xrange, self.yrange = axis_range(self.fd, 53), axis_range(self.fd, 54)
            except (OSError, ValueError):
                self.xrange, self.yrange = axis_range(self.fd, 0), axis_range(self.fd, 1)
        except Exception:
            os.close(self.fd)
            raise
        self.x, self.y = self.xrange[0], self.yrange[0]
        self.down = self.previous = False
        self.slot = 0
        self.buffer = b""
        self.last_point = None

    def decode(self, event_type, code, value):
        if event_type == 3:  # EV_ABS
            if code == 47:
                self.slot = value
            elif self.slot == 0:
                if code in (0, 53):
                    self.x = value
                elif code in (1, 54):
                    self.y = value
                elif code == 57:
                    self.down = value >= 0
        elif event_type == 1 and code == 330:  # BTN_TOUCH
            self.down = bool(value)
        elif event_type == 0 and code == 3:  # SYN_DROPPED: wait for next complete gesture.
            self.down = self.previous = True
            return "cancel", None
        elif event_type == 0 and code == 0:  # SYN_REPORT
            point = normalize(self.x, self.xrange, 800), normalize(self.y, self.yrange, 480)
            was_down = self.previous
            self.previous = self.down
            if self.down:
                changed = self.last_point != point
                self.last_point = point
                if not was_down:
                    return "down", point
                if changed:
                    return "move", point
            elif was_down:
                self.last_point = None
                return "up", point
        return None

    def read(self):
        points = []
        # Bound work per frame even if an input device floods events.
        for _ in range(8):
            try:
                raw = os.read(self.fd, self.event.size * 128)
            except BlockingIOError:
                break
            if not raw:
                break
            self.buffer += raw
            while len(self.buffer) >= self.event.size:
                _, _, kind, code, value = self.event.unpack(self.buffer[:self.event.size])
                self.buffer = self.buffer[self.event.size:]
                point = self.decode(kind, code, value)
                if point is not None:
                    points.append(point)
        return points

    def close(self):
        os.close(self.fd)


class Framebuffer:
    def __init__(self, pygame, path="/dev/fb0", touch_path="/dev/input/event0"):
        self.pg = pygame
        self.fd = os.open(path, os.O_RDWR)
        self.memory = self.touch = None
        self.old_mode = None
        try:
            var = ioctl_info(self.fd, 0x4600, VarInfo)
            fix = ioctl_info(self.fd, 0x4602, FixInfo)
            if fix.type != 0 or fix.visual != 2 or var.bits_per_pixel not in (16, 24, 32):
                raise ValueError("Framebuffer requires packed true-color RGB16/24/32")
            masks = tuple(((1 << field.length) - 1) << field.offset if field.length else 0
                          for field in (var.red, var.green, var.blue, var.transp))
            self.size = (var.xres, var.yres)
            self.native = pygame.Surface(self.size, depth=var.bits_per_pixel, masks=masks)
            self.stride = fix.line_length
            self.row_bytes = var.xres * (var.bits_per_pixel // 8)
            self.offset = var.yoffset * self.stride + var.xoffset * (var.bits_per_pixel // 8)
            if self.offset + (var.yres - 1) * self.stride + self.row_bytes > fix.smem_len:
                raise ValueError("Framebuffer geometry exceeds mapped memory")
            self.memory = mmap.mmap(self.fd, fix.smem_len, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
            # fbdev must be unblanked after SDL's KMSDRM exit restores console state.
            fcntl.ioctl(self.fd, 0x4611, 0)  # FBIOBLANK, FB_BLANK_UNBLANK
            self.touch = Touch(touch_path) if touch_path else None
            try:
                old = bytearray(4)
                fcntl.ioctl(0, 0x4B3B, old, True)  # KDGETMODE on controlling tty
                self.old_mode = struct.unpack("=i", old)[0]
                fcntl.ioctl(0, 0x4B3A, 1)  # KDSETMODE, KD_GRAPHICS
            except OSError:
                self.old_mode = None
        except Exception:
            self.close()
            raise

    def present(self, canvas):
        if canvas.get_size() == self.size:
            self.native.blit(canvas, (0, 0))
        else:
            self.native.blit(self.pg.transform.scale(canvas, self.size), (0, 0))
        raw = self.native.get_buffer().raw
        if self.native.get_pitch() == self.stride and self.row_bytes == self.stride:
            self.memory[self.offset:self.offset + len(raw)] = raw
        else:
            for y in range(self.size[1]):
                dest = self.offset + y * self.stride
                source = y * self.native.get_pitch()
                self.memory[dest:dest + self.row_bytes] = raw[source:source + self.row_bytes]

    def touches(self):
        return self.touch.read() if self.touch else []

    def close(self):
        if self.touch is not None:
            self.touch.close()
            self.touch = None
        if self.memory is not None:
            self.memory.close()
            self.memory = None
        if self.old_mode is not None:
            try:
                fcntl.ioctl(0, 0x4B3A, self.old_mode)
            except OSError:
                pass
            self.old_mode = None
        os.close(self.fd)
