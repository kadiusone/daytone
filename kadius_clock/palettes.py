"""Color roles for Daytone's interactive touchscreen views."""
from dataclasses import dataclass

RGB = tuple[int, int, int]
DEFAULT_THEME = 'dark'


@dataclass(frozen=True)
class Palette:
    background: RGB
    surface: RGB
    text: RGB
    muted: RGB
    accent: RGB
    on_accent: RGB
    warning: RGB
    error: RGB
    inactive: RGB
    outline: RGB
    divider: RGB
    cover_rings: RGB


PALETTES = {
    'dark': Palette(
        background=(13, 21, 27), surface=(28, 40, 46),
        text=(242, 244, 237), muted=(168, 187, 191),
        accent=(169, 224, 194), on_accent=(21, 42, 36),
        warning=(237, 185, 115), error=(242, 139, 130),
        inactive=(104, 124, 129), outline=(60, 77, 80),
        divider=(43, 57, 62), cover_rings=(48, 74, 65),
    ),
    'amber': Palette(
        background=(24, 17, 12), surface=(43, 31, 22),
        text=(255, 242, 222), muted=(210, 183, 151),
        accent=(250, 184, 96), on_accent=(43, 27, 15),
        warning=(255, 219, 146), error=(255, 157, 145),
        inactive=(157, 134, 111), outline=(102, 75, 53),
        divider=(69, 50, 37), cover_rings=(108, 72, 39),
    ),
    'blue': Palette(
        background=(11, 23, 48), surface=(23, 42, 76),
        text=(237, 245, 255), muted=(170, 192, 224),
        accent=(132, 188, 255), on_accent=(16, 35, 66),
        warning=(255, 205, 132), error=(255, 158, 162),
        inactive=(127, 150, 184), outline=(67, 93, 133),
        divider=(43, 65, 101), cover_rings=(57, 91, 147),
    ),
    'light': Palette(
        background=(247, 246, 239), surface=(231, 236, 229),
        text=(25, 37, 33), muted=(69, 88, 80),
        accent=(28, 101, 80), on_accent=(255, 255, 247),
        warning=(124, 70, 19), error=(162, 51, 49),
        inactive=(76, 96, 87), outline=(130, 151, 139),
        divider=(180, 193, 184), cover_rings=(155, 176, 163),
    ),
    'purple': Palette(
        background=(26, 18, 38), surface=(40, 29, 56),
        text=(240, 234, 247), muted=(178, 166, 198),
        accent=(200, 168, 244), on_accent=(38, 24, 55),
        warning=(240, 190, 120), error=(255, 171, 181),
        inactive=(132, 116, 154), outline=(79, 63, 105),
        divider=(57, 43, 76), cover_rings=(97, 73, 132),
    ),
    'red': Palette(
        background=(23, 12, 16), surface=(49, 23, 29),
        text=(255, 240, 240), muted=(217, 174, 181),
        accent=(255, 110, 125), on_accent=(44, 12, 20),
        warning=(255, 207, 132), error=(255, 191, 187),
        inactive=(161, 119, 128), outline=(110, 62, 73),
        divider=(77, 42, 52), cover_rings=(121, 51, 67),
    ),
    'gold': Palette(
        background=(21, 23, 27), surface=(35, 38, 44),
        text=(243, 241, 234), muted=(174, 179, 188),
        accent=(247, 209, 122), on_accent=(30, 27, 22),
        warning=(252, 145, 96), error=(255, 138, 138),
        inactive=(122, 127, 136), outline=(82, 86, 95),
        divider=(55, 59, 66), cover_rings=(139, 116, 76),
    ),
    'light_blue': Palette(
        background=(220, 231, 241), surface=(203, 217, 230),
        text=(24, 43, 64), muted=(64, 87, 111),
        accent=(40, 92, 152), on_accent=(246, 250, 255),
        warning=(122, 69, 25), error=(145, 49, 64),
        inactive=(70, 91, 112), outline=(108, 132, 156),
        divider=(166, 185, 204), cover_rings=(146, 169, 192),
    ),
}
