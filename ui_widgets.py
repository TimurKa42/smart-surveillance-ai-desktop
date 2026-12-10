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

# ui_widgets.py, тут свої маленькі віджети нового дизайну

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import customtkinter as ctk

import ui_icons as icons
import ui_theme as theme


# глобальний перемикач анімацій (меню)
_animations_on = True


def animations_enabled():
    return _animations_on


def set_animations_enabled(value):
    global _animations_on
    _animations_on = bool(value)


# ф-ція вибирає з пари (світла, темна) колір для поточної теми
def pick_color(color):
    if isinstance(color, (tuple, list)):
        if ctk.get_appearance_mode() == "Dark":
            return color[1]
        return color[0]
    return color


# ф-ція переводить hex у три числа
def _hex_to_rgb(hex_color):
    text = hex_color.lstrip("#")
    return [int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)]


# ф-ція змішує два кольори, t від 0 (перший) до 1 (другий)
def blend_colors(color_a, color_b, t):
    rgb_a = _hex_to_rgb(pick_color(color_a))
    rgb_b = _hex_to_rgb(pick_color(color_b))
    mixed = []
    for i in range(3):
        mixed.append(round(rgb_a[i] + (rgb_b[i] - rgb_a[i]) * t))
    return "#%02x%02x%02x" % tuple(mixed)


# бордова кнопка «Налаштування»: ліворуч назва, праворуч короткий підсумок
class MaroonButton(ctk.CTkFrame):
    def __init__(self, master, command):
        super().__init__(master, fg_color=theme.MAROON, corner_radius=theme.BUTTON_RADIUS, height=50)
        self._command = command
        self.pack_propagate(False)

        self.icon_label = ctk.CTkLabel(
            self, text="", image=icons.get_icon("sliders", 24, theme.ON_MAROON),
        )
        self.icon_label.pack(side="left", padx=(14, 8))

        self.title_label = ctk.CTkLabel(
            self, text="", font=ctk.CTkFont(size=15, weight="bold"), text_color=theme.ON_MAROON,
        )
        self.title_label.pack(side="left")

        self.summary_label = ctk.CTkLabel(
            self, text="", font=ctk.CTkFont(size=13), text_color=theme.ON_MAROON_MUTED,
        )
        self.summary_label.pack(side="right", padx=(8, 16))

        self._bind_all_parts()

    # ф-ція вішає клік і наведення на кнопку та на всі її частини
    def _bind_all_parts(self):
        for part in (self, self.icon_label, self.title_label, self.summary_label):
            part.bind("<Button-1>", self._on_click)
            part.bind("<Enter>", self._on_enter)
            part.bind("<Leave>", self._on_leave)
            try:
                part.configure(cursor="hand2")
            except Exception:  # noqa: BLE001
                pass

    def _on_click(self, event=None):
        self._command()

    def _on_enter(self, event=None):
        self.configure(fg_color=theme.MAROON_PRESSED)

    def _on_leave(self, event=None):
        self.configure(fg_color=theme.MAROON)

    # ф-ція ставить тексти, не забути її
    def set_texts(self, title, summary):
        self.title_label.configure(text=title)
        self.summary_label.configure(text=summary)


# половинка перемикача режимів: зверху назва, під нею дрібна сіра підказка
# текст приходить як "назва\nпідказка"
# ф-ція configure приймає ті самі параметри, що й у кнопки, не забути її
class ModeButton(ctk.CTkFrame):
    def __init__(self, master, text="", height=68, corner_radius=16, fg_color="transparent",
                 hover_color=None, text_color=None, font=None, command=None, bg_color=None):
        # свої змінні ставлю до super
        self._mb_fg = fg_color
        self._mb_hover = hover_color or theme.CHIP_HOVER
        self._mb_text_color = text_color or theme.TEXT
        self._mb_command = command
        super().__init__(
            master, fg_color=fg_color, corner_radius=corner_radius, height=height,
            bg_color=bg_color or "transparent",
        )

        self.title_label = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=14, weight="bold"))
        self.hint_label = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=11))
        self.title_label.place(relx=0.5, rely=0.36, anchor="center")
        self.hint_label.place(relx=0.5, rely=0.69, anchor="center")

        self._mb_apply_text_color()
        self.configure(text=text)

        for part in (self, self.title_label, self.hint_label):
            part.bind("<Button-1>", self._mb_on_click)
            part.bind("<Enter>", self._mb_on_enter)
            part.bind("<Leave>", self._mb_on_leave)
            try:
                part.configure(cursor="hand2")
            except Exception:  # noqa: BLE001
                pass

    # ф-ція ставить кольори тексту: назва як є, підказка м'якша
    def _mb_apply_text_color(self):
        self.title_label.configure(text_color=self._mb_text_color)
        if self._mb_text_color == "white":
            self.hint_label.configure(text_color="#CFE0FA")
        else:
            self.hint_label.configure(text_color=theme.TEXT_MUTED)

    def configure(self, require_redraw=False, **kwargs):
        text = kwargs.pop("text", None)
        text_color = kwargs.pop("text_color", None)
        hover_color = kwargs.pop("hover_color", None)
        fg_color = kwargs.pop("fg_color", None)

        if text is not None and hasattr(self, "hint_label"):
            parts = text.split("\n")
            self.title_label.configure(text=parts[0])
            self.hint_label.configure(text=parts[1] if len(parts) > 1 else "")
        if text_color is not None:
            self._mb_text_color = text_color
            if hasattr(self, "hint_label"):
                self._mb_apply_text_color()
        if hover_color is not None:
            self._mb_hover = hover_color
        if fg_color is not None:
            self._mb_fg = fg_color
            kwargs["fg_color"] = fg_color
        if kwargs:
            ctk.CTkFrame.configure(self, require_redraw=require_redraw, **kwargs)

    def _mb_on_click(self, event=None):
        if self._mb_command is not None:
            self._mb_command()

    # ф-ція ставить колір фону без зміни _mb_fg, її кличе анімація
    def _mb_set_fg(self, color):
        ctk.CTkFrame.configure(self, fg_color=color)

    # ф-ція плавно міняє колір кнопки і запам'ятовує його, не забути її
    # імпорт тут, а не зверху *щоб не забути*
    def fade_to(self, new_color):
        old_color = self._mb_fg
        self._mb_fg = new_color
        if not animations_enabled():
            self._mb_set_fg(new_color)
            return
        import ui_anim
        ui_anim.fade_color(self, old_color, new_color, self._mb_set_fg)

    def _mb_on_enter(self, event=None):
        if not animations_enabled():
            self._mb_set_fg(self._mb_hover)
            return
        import ui_anim
        ui_anim.fade_color(self, self._mb_fg, self._mb_hover, self._mb_set_fg, steps=5)

    def _mb_on_leave(self, event=None):
        if not animations_enabled():
            self._mb_set_fg(self._mb_fg)
            return
        import ui_anim
        ui_anim.fade_color(self, self._mb_hover, self._mb_fg, self._mb_set_fg, steps=5)


# рядок меню: зліва текст, справа стрілочка, при наведенні плавно світлішає
# ф-ція configure приймає text, як і в кнопки, не забути її
class MenuRow(ctk.CTkFrame):
    def __init__(self, master, text="", command=None, danger=False, show_arrow=True):
        # свої змінні ставлю до super
        self._mr_command = command
        self._mr_base = theme.CHIP
        self._mr_hover = theme.CHIP_HOVER
        super().__init__(master, fg_color=self._mr_base, corner_radius=12, width=10, height=44)
        self.pack_propagate(False)

        text_color = theme.DANGER_TEXT if danger else theme.TEXT
        self.title_label = ctk.CTkLabel(
            self, text=text, anchor="w", font=ctk.CTkFont(size=14), text_color=text_color,
        )
        self.title_label.pack(side="left", padx=(16, 0))

        self.arrow_label = ctk.CTkLabel(
            self, text="\u203a", font=ctk.CTkFont(size=22), text_color=theme.TEXT_MUTED,
        )
        if show_arrow:
            self.arrow_label.pack(side="right", padx=(0, 16))

        for part in (self, self.title_label, self.arrow_label):
            part.bind("<Button-1>", self._mr_on_click)
            part.bind("<Enter>", self._mr_on_enter)
            part.bind("<Leave>", self._mr_on_leave)
            try:
                part.configure(cursor="hand2")
            except Exception:  # noqa: BLE001
                pass

    def configure(self, require_redraw=False, **kwargs):
        text = kwargs.pop("text", None)
        if text is not None and hasattr(self, "title_label"):
            self.title_label.configure(text=text)
        if kwargs:
            ctk.CTkFrame.configure(self, require_redraw=require_redraw, **kwargs)

    # ф-ція ставить колір фону без зміни основного, її кличе анімація
    def _mr_set_fg(self, color):
        ctk.CTkFrame.configure(self, fg_color=color)

    def _mr_on_click(self, event=None):
        if self._mr_command is not None:
            self._mr_command()

    # імпорт тут, а не зверху *щоб не забути*
    def _mr_on_enter(self, event=None):
        if not animations_enabled():
            self._mr_set_fg(self._mr_hover)
            return
        import ui_anim
        ui_anim.fade_color(self, self._mr_base, self._mr_hover, self._mr_set_fg, steps=5)

    def _mr_on_leave(self, event=None):
        if not animations_enabled():
            self._mr_set_fg(self._mr_base)
            return
        import ui_anim
        ui_anim.fade_color(self, self._mr_hover, self._mr_base, self._mr_set_fg, steps=5)


# перемикач-«пігулка»: доріжка і бігунок однією прозорою картинкою (пілоу)
# кольори під світлу й темну тему
# get/select/deselect/toggle працюють так само, як у CTkSwitch
class ToggleSwitch(ctk.CTkLabel):
    WIDTH = 48
    HEIGHT = 28
    PAD = 3
    SCALE = 4
    STEPS = 6
    OFF_COLOR = ("#C3C9D4", "#3B4457")

    def __init__(self, master, value=True, command=None):
        self._ts_on = bool(value)
        self._ts_command = command
        self._ts_job = None
        self._ts_progress = 1.0 if self._ts_on else 0.0
        self._ts_cache = {}
        super().__init__(
            master, text="", width=self.WIDTH, height=self.HEIGHT,
            image=self._ts_image(self._ts_progress), fg_color="transparent",
        )
        self.bind("<Button-1>", self._ts_on_click)
        try:
            self.configure(cursor="hand2")
        except Exception:  # noqa: BLE001
            pass

    # ф-ція малює один кадр: progress 0 це вимкнено, 1 це увімкнено
    def _ts_image(self, progress):
        key = round(progress * self.STEPS)
        if key in self._ts_cache:
            return self._ts_cache[key]
        from PIL import Image, ImageDraw
        t = key / self.STEPS
        frames = []
        for mode in (0, 1):
            off = _hex_to_rgb(self.OFF_COLOR[mode])
            on = _hex_to_rgb(theme.ACCENT[mode] if isinstance(theme.ACCENT, (tuple, list)) else theme.ACCENT)
            track = tuple(round(off[n] + (on[n] - off[n]) * t) for n in range(3)) + (255,)
            k = self.SCALE
            width, height, pad = self.WIDTH * k, self.HEIGHT * k, self.PAD * k
            image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            draw = ImageDraw.Draw(image)
            draw.rounded_rectangle((0, 0, width - 1, height - 1), radius=height // 2, fill=track)
            size = height - 2 * pad
            x_off, x_on = pad, width - pad - size
            x = round(x_off + (x_on - x_off) * t)
            draw.ellipse((x, pad, x + size - 1, pad + size - 1), fill=(255, 255, 255, 255))
            frames.append(image.resize((self.WIDTH * 2, self.HEIGHT * 2), Image.LANCZOS))
        result = ctk.CTkImage(light_image=frames[0], dark_image=frames[1], size=(self.WIDTH, self.HEIGHT))
        self._ts_cache[key] = result
        return result

    def _ts_on_click(self, event=None):
        self.toggle()
        if self._ts_command is not None:
            self._ts_command()

    def get(self):
        return 1 if self._ts_on else 0

    def select(self):
        self._ts_set(True)

    def deselect(self):
        self._ts_set(False)

    def toggle(self):
        self._ts_set(not self._ts_on)

    # ф-ція ставить стан: бігунок їде плавно, без анімацій стрибає одразу
    def _ts_set(self, value):
        value = bool(value)
        if value == self._ts_on and self._ts_job is None:
            return
        self._ts_on = value
        if self._ts_job is not None:
            self.after_cancel(self._ts_job)
            self._ts_job = None
        target = 1.0 if value else 0.0
        if not animations_enabled():
            self._ts_progress = target
            self.configure(image=self._ts_image(target))
            return
        start = self._ts_progress
        steps = self.STEPS

        def step(i):
            self._ts_job = None
            if not self.winfo_exists():
                return
            progress = start + (target - start) * (i / steps)
            self._ts_progress = progress
            self.configure(image=self._ts_image(progress))
            if i < steps:
                self._ts_job = self.after(16, lambda: step(i + 1))

        step(1)