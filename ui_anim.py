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

# ui_anim.py, тут маленькі анімації для головного вікна
# плавна зміна кольору, висоти та поява скріншота
# усі анімації працюють через один таймер

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import atexit
import sys
import time
import tkinter as tk

from PIL import Image

import ui_widgets as widgets


# ф-ція вмикає точний таймер віндовс, не забути її
def enable_precise_timer():
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.winmm.timeBeginPeriod(1)
        atexit.register(ctypes.windll.winmm.timeEndPeriod, 1)
    except Exception:  # noqa: BLE001
        pass


enable_precise_timer()

# час між оновленнями анімації (50 кадрів за секунду)
TICK_MS = 20

# якщо True, пишу в консоль важкі тіки, потім вимкнути *щоб не забути*
SHOW_SLOW_TICKS = False

# налаштування зміни кольору
FADE_STEPS = 8
FADE_MS = 160

# налаштування появи скріншота
PHOTO_FADE_STEPS = 7
PHOTO_FADE_STEP_MS = 16

# тут зберігаю анімації, які зараз працюють
running = {}
sliding = {}
animations = []
_animation_root = None
_animation_job = None


def now_ms():
    return time.perf_counter() * 1000


def ease_out(t):
    # спершу рух швидший, в кінці сповільнюється
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def can_blend(color):
    # перевіряю, чи можна змішувати цей колір
    color = widgets.pick_color(color)
    if not isinstance(color, str) or len(color) != 7 or not color.startswith("#"):
        return False
    try:
        int(color[1:], 16)
    except ValueError:
        return False
    return True


def _color_to_rgb(color):
    color = widgets.pick_color(color)
    return (
        int(color[1:3], 16),
        int(color[3:5], 16),
        int(color[5:7], 16),
    )


def _blend_rgb(start, end, progress):
    return "#%02x%02x%02x" % tuple(
        round(a + (b - a) * progress) for a, b in zip(start, end)
    )


def _forget_animation(animation):
    widget_key = str(animation["widget"])
    if animation["kind"] == "fade":
        if running.get(widget_key) is animation:
            running.pop(widget_key, None)
    else:
        if sliding.get(widget_key) is animation:
            sliding.pop(widget_key, None)


def _stop_all_animations():
    global _animation_root, _animation_job
    for animation in animations:
        _forget_animation(animation)
    animations.clear()
    _animation_root = None
    _animation_job = None


def _schedule_animation():
    global _animation_job
    if _animation_root is None or _animation_job is not None:
        return
    try:
        _animation_job = _animation_root.after(TICK_MS, _run_animations)
    except tk.TclError:
        _stop_all_animations()


def _update_animation(animation):
    progress = (now_ms() - animation["started"]) / animation["duration"]
    progress = min(1.0, progress)

    if animation["kind"] == "fade":
        if progress >= 1:
            if animation["shown"] != animation["end"]:
                animation["shown"] = animation["end"]
                animation["setter"](animation["end"])
            return True

        color = _blend_rgb(
            animation["start_rgb"], animation["end_rgb"], ease_out(progress)
        )
        if color != animation["shown"]:
            animation["shown"] = color
            animation["setter"](color)
        return False

    height = round(
        animation["start"]
        + (animation["end"] - animation["start"]) * ease_out(progress)
    )
    if height != animation["shown"]:
        animation["shown"] = height
        animation["widget"].configure(height=height)

    if progress >= 1:
        return True
    return False


def _run_animations_work():
    global _animation_job, _animation_root
    _animation_job = None

    index = 0
    while index < len(animations):
        animation = animations[index]
        widget = animation["widget"]
        try:
            if not widget.winfo_exists():
                finished = True
            else:
                finished = _update_animation(animation)
        except tk.TclError:
            finished = True

        if finished:
            animations.pop(index)
            _forget_animation(animation)
            if animation["on_done"] is not None:
                animation["on_done"]()
        else:
            index += 1

    if animations:
        _schedule_animation()
    else:
        _animation_root = None


# ф-ція міряє, скільки йде один тік, і пише тільки важкі
def _run_animations():
    started = now_ms()
    _run_animations_work()
    spent = now_ms() - started
    if SHOW_SLOW_TICKS and spent > 12:
        print("важкий тік:", round(spent, 1), "мс, анімацій:", len(animations))


def _add_animation(widget, animation):
    global _animation_root
    if _animation_root is None:
        _animation_root = widget.winfo_toplevel()
    animation["widget"] = widget
    animations.append(animation)
    _schedule_animation()


def _stop_animation(widget, kind):
    global _animation_root, _animation_job
    widget_key = str(widget)
    if kind == "fade":
        animation = running.pop(widget_key, None)
    else:
        animation = sliding.pop(widget_key, None)

    if animation is None:
        return

    if animation in animations:
        animations.remove(animation)

    if not animations:
        if _animation_job is not None and _animation_root is not None:
            try:
                _animation_root.after_cancel(_animation_job)
            except tk.TclError:
                pass
        _animation_job = None
        _animation_root = None


def stop_fade(widget):
    _stop_animation(widget, "fade")


def fade_color(widget, old_color, new_color, setter=None, steps=FADE_STEPS):
    # якщо сеттер не передали, просто міняю колір самого віджета
    if setter is None:
        def set_widget_color(color):
            widget.configure(fg_color=color)
        setter = set_widget_color

    widget_key = str(widget)
    old_animation = running.get(widget_key)
    if old_animation is not None:
        old_color = old_animation["shown"]
    stop_fade(widget)

    if not can_blend(old_color) or not can_blend(new_color):
        setter(new_color)
        return

    if widgets.pick_color(old_color).lower() == widgets.pick_color(new_color).lower():
        return

    duration = FADE_MS * max(1, float(steps)) / FADE_STEPS
    animation = {
        "kind": "fade",
        "start": old_color,
        "end": new_color,
        "start_rgb": _color_to_rgb(old_color),
        "end_rgb": _color_to_rgb(new_color),
        "shown": old_color,
        "started": now_ms(),
        "duration": max(1, duration),
        "setter": setter,
        "on_done": None,
    }
    running[widget_key] = animation
    _add_animation(widget, animation)


SLIDE_STEPS = 12
SLIDE_MS = 220


def stop_slide(widget):
    _stop_animation(widget, "slide")


def slide_height(widget, end_height, on_done=None, steps=SLIDE_STEPS):
    start_height = int(widget.cget("height"))
    stop_slide(widget)
    end_height = int(end_height)

    if start_height == end_height:
        if on_done is not None:
            on_done()
        return

    duration = SLIDE_MS * max(1, float(steps)) / SLIDE_STEPS
    animation = {
        "kind": "slide",
        "start": start_height,
        "end": end_height,
        "shown": start_height,
        "started": now_ms(),
        "duration": max(1, duration),
        "on_done": on_done,
    }
    sliding[str(widget)] = animation
    _add_animation(widget, animation)


def fade_window_in(window):
    # залишаю ф-цію, її викликає головний файл
    return


def make_fade_frames(image, size, bg_color, steps=PHOTO_FADE_STEPS):
    # готую проміжні картинки для появи скріншота
    width = max(1, int(size[0]))
    height = max(1, int(size[1]))
    resampling = getattr(Image, "Resampling", Image).BILINEAR
    big = image.convert("RGB").resize((width, height), resampling)
    back = Image.new("RGB", (width, height), widgets.pick_color(bg_color))

    frames = []
    steps = max(2, int(steps))
    for i in range(1, steps):
        part = ease_out(i / steps)
        frames.append(Image.blend(back, big, part))
    return frames


# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com
