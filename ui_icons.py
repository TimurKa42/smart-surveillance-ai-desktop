# =============================================================================
# LookBack
# © 2026 Тимур Каленик (Timur Kalenik Corporation) <timurkalenik950@gmail.com>
# Автор: Тимур Каленик. Усі права захищено.
#
# Проєкт створено для конкурсу МАН. Вихідний код відкрито для ознайомлення
# та оцінювання журі. Копіювання, поширення, зміна та використання коду
# (повністю або частково) без письмової згоди автора та без зазначення
# авторства заборонені. Повні умови — у файлі LICENSE.
# =============================================================================

# ui_icons.py, іконки, які малюю сам пілоу
#
# малюю у вісім разів більше і зменшую
# як користуватись:
#     image = get_icon("menu", 26, theme.TEXT)

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import customtkinter as ctk
from PIL import Image, ImageDraw

# у скільки разів малюю більше, і у скільки разів кінцева картинка більша за розмір
DRAW_SCALE = 8
OUTPUT_SCALE = 2

# готові іконки (кеш)
_icon_cache = {}

TRANSPARENT = (0, 0, 0, 0)


# ф-ція лінії із закругленими кінцями
def _round_line(draw, points, width, color):
    draw.line(points, fill=color, width=int(width), joint="curve")
    radius = width / 2
    for x, y in (points[0], points[-1]):
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)


# три смужки меню
def _draw_menu(draw, big, color):
    thickness = big * 0.11
    for part in (0.28, 0.5, 0.72):
        y = big * part
        draw.rounded_rectangle(
            (big * 0.16, y - thickness / 2, big * 0.84, y + thickness / 2),
            radius=thickness / 2, fill=color,
        )


# кошик: кришка, бак і дві прозорі смужки
def _draw_trash(draw, big, color):
    draw.rounded_rectangle((big * 0.16, big * 0.22, big * 0.84, big * 0.31), radius=big * 0.04, fill=color)
    draw.rounded_rectangle((big * 0.38, big * 0.11, big * 0.62, big * 0.25), radius=big * 0.04, fill=color)
    draw.rounded_rectangle((big * 0.25, big * 0.35, big * 0.75, big * 0.89), radius=big * 0.07, fill=color)
    for part in (0.41, 0.59):
        x = big * part
        draw.rounded_rectangle(
            (x - big * 0.03, big * 0.46, x + big * 0.03, big * 0.78),
            radius=big * 0.03, fill=TRANSPARENT,
        )


# відеокамера: корпус і трикутник об'єктива
def _draw_camera(draw, big, color):
    draw.rounded_rectangle((big * 0.10, big * 0.28, big * 0.62, big * 0.72), radius=big * 0.09, fill=color)
    points = [
        (big * 0.66, big * 0.46), (big * 0.90, big * 0.31),
        (big * 0.90, big * 0.69), (big * 0.66, big * 0.54),
    ]
    draw.polygon(points, fill=color)


# зелена галочка в колі
def _draw_check(draw, big, color):
    draw.ellipse((big * 0.04, big * 0.04, big * 0.96, big * 0.96), fill=color)
    points = [(big * 0.28, big * 0.52), (big * 0.44, big * 0.67), (big * 0.73, big * 0.36)]
    _round_line(draw, points, big * 0.10, "#FFFFFF")


# літера i в колі
def _draw_info(draw, big, color):
    ring = big * 0.07
    draw.ellipse((big * 0.08, big * 0.08, big * 0.92, big * 0.92), outline=color, width=int(ring))
    draw.ellipse((big * 0.45, big * 0.25, big * 0.55, big * 0.35), fill=color)
    draw.rounded_rectangle((big * 0.455, big * 0.43, big * 0.545, big * 0.73), radius=big * 0.04, fill=color)


# два повзунки, як на кнопці налаштувань
def _draw_sliders(draw, big, color):
    thickness = big * 0.07
    for y_part, knob_part in ((0.34, 0.66), (0.66, 0.34)):
        y = big * y_part
        draw.rounded_rectangle(
            (big * 0.10, y - thickness / 2, big * 0.90, y + thickness / 2),
            radius=thickness / 2, fill=color,
        )
        knob_x = big * knob_part
        knob_r = big * 0.12
        draw.ellipse((knob_x - knob_r, y - knob_r, knob_x + knob_r, y + knob_r), fill=color)


# документ з відрізаним кутом і двома рядками тексту, для кнопок пдф
def _draw_pdf(draw, big, color):
    points = [
        (big * 0.20, big * 0.08), (big * 0.60, big * 0.08), (big * 0.82, big * 0.30),
        (big * 0.82, big * 0.92), (big * 0.20, big * 0.92),
    ]
    draw.polygon(points, fill=color)
    for top in (0.52, 0.68):
        draw.rounded_rectangle(
            (big * 0.32, big * top, big * 0.70, big * (top + 0.07)),
            radius=big * 0.03, fill=TRANSPARENT,
        )


# стрілка вліво для кнопки «назад»
def _draw_back(draw, big, color):
    points = [(big * 0.62, big * 0.22), (big * 0.34, big * 0.5), (big * 0.62, big * 0.78)]
    _round_line(draw, points, big * 0.10, color)


# хрестик закриття
def _draw_close(draw, big, color):
    width = big * 0.10
    _round_line(draw, [(big * 0.28, big * 0.28), (big * 0.72, big * 0.72)], width, color)
    _round_line(draw, [(big * 0.72, big * 0.28), (big * 0.28, big * 0.72)], width, color)


DRAWERS = {
    "menu": _draw_menu,
    "trash": _draw_trash,
    "camera": _draw_camera,
    "check": _draw_check,
    "info": _draw_info,
    "sliders": _draw_sliders,
    "pdf": _draw_pdf,
    "back": _draw_back,
    "close": _draw_close,
}


# ф-ція малює одну картинку заданим кольором (hex), не забути її
def _render(name, size, color_hex):
    big = size * DRAW_SCALE
    image = Image.new("RGBA", (big, big), TRANSPARENT)
    draw = ImageDraw.Draw(image)
    DRAWERS[name](draw, big, color_hex)
    final_size = size * OUTPUT_SCALE
    return image.resize((final_size, final_size), Image.LANCZOS)


# ф-ція робить із кольору пару (світла, темна)
def _split_color(color):
    if isinstance(color, (tuple, list)):
        return color[0], color[1]
    return color, color


# ф-ція повертає іконку для кастомтікінтер, світла і темна версії міняються самі
def get_icon(name, size, color):
    light_color, dark_color = _split_color(color)
    key = (name, size, light_color, dark_color)
    if key in _icon_cache:
        return _icon_cache[key]

    light_image = _render(name, size, light_color)
    dark_image = _render(name, size, dark_color)
    icon = ctk.CTkImage(light_image=light_image, dark_image=dark_image, size=(size, size))
    _icon_cache[key] = icon
    return icon