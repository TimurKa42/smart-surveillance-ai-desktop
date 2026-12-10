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

# ui_panels.py, панелі, які виїжджають усередині головного вікна
#
# фрейм поверх інтерфейсу через place, три види:
#     drawer, вузьке меню, виїжджає зліва
#     screen, екран на все вікно, виїжджає справа
#     dialog, картка по центру, виїжджає знизу
# під drawer і dialog фон темнішає (це Scrim)
# як користуватись:
#     panel = Panel(root, "Меню", kind="drawer")
#     label = ctk.CTkLabel(panel, text="привіт")
#     panel.close()

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import ctypes
import logging
import sys
import time
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageGrab, ImageStat, ImageTk

import ui_icons as icons
import ui_theme as theme
import ui_widgets as widgets

logger = logging.getLogger(__name__)

# скільки мілісекунд їде панель при відкритті і при закритті, і як часто міняю кадр
SLIDE_MS = 260
CLOSE_MS = 170
FRAME_MS = 16

# скруглення діалогів (бокове меню лишається прямим)
DIALOG_RADIUS = 20

# на скільки рівнів поділене затемнення фону, кожен рівень готується один раз
DIM_STEPS = 4

# ширина бокового меню
DRAWER_WIDTH = 330

# на скільки пікселів нижче стартує діалог
DIALOG_RISE = 40

# наскільки темніє фон під панеллю (0 це зовсім ні, 1 це чорний)
DIM_LEVEL = 0.6
DIM_COLOR = (5, 8, 16)

# колір підкладки, поки знімка нема
FALLBACK_COLOR = "#0B1020"

# затемнення фону знімком вікна
USE_DIM = True

# якщо True, пишу в консоль час знімка і затемнення, потім вимкнути
SHOW_OPEN_TIME = False


# ф-ція плавності: спочатку їде швидко, в кінці повільно, t від 0 до 1
def ease_out(t):
    return 1 - (1 - t) ** 3


# ф-ція плавності для закриття: спочатку повільно, потім швидко
def ease_in(t):
    return t * t


# ф-ція плавності для діалога: пружний ефект
def ease_out_back(t):
    c1 = 1.8
    c3 = c1 + 1
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


# ф-ція підганяє розмір діалога, щоб він не був більший за вікно
def fit_to_window(root, width, height):
    window_width = root.winfo_width()
    window_height = root.winfo_height()
    if window_width < 100 or window_height < 100:
        return width, height
    return min(width, window_width - 40), min(height, window_height - 40)


# структура прямокутника для макос (CGRect)
class CGRect(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_double), ("y", ctypes.c_double),
        ("width", ctypes.c_double), ("height", ctypes.c_double),
    ]


# ф-ція знімка області екрана для віндовс і лінукс, не забути її
# екран беру цілий і ріжу сам (ретіна)
def grab_screen_region(root):
    left = root.winfo_rootx()
    top = root.winfo_rooty()
    width = root.winfo_width()
    height = root.winfo_height()
    screen = ImageGrab.grab()
    factor = screen.width / root.winfo_screenwidth()
    box = (
        int(left * factor), int(top * factor),
        int((left + width) * factor), int((top + height) * factor),
    )
    if box[0] < 0 or box[1] < 0 or box[2] > screen.width or box[3] > screen.height:
        raise RuntimeError("вікно за межами екрана")
    return screen.crop(box).convert("RGB")


# ф-ція знімка тільки вікна самої програми на маку, не забути її
# системні виклики макос через ctypes
def grab_mac_window(root):
    objc = ctypes.cdll.LoadLibrary("/usr/lib/libobjc.dylib")
    quartz = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    core = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")

    objc.objc_getClass.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = [ctypes.c_char_p]
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    send = objc.objc_msgSend
    send.argtypes = [ctypes.c_void_p, ctypes.c_void_p]

    # беру головне вікно програми і його номер
    send.restype = ctypes.c_void_p
    app = send(objc.objc_getClass(b"NSApplication"), objc.sel_registerName(b"sharedApplication"))
    window = send(app, objc.sel_registerName(b"mainWindow"))
    if not window:
        window = send(app, objc.sel_registerName(b"keyWindow"))
    if not window:
        raise RuntimeError("не знайшов вікно програми")
    send.restype = ctypes.c_long
    number = send(window, objc.sel_registerName(b"windowNumber"))

    # знімок одного вікна: 8 це тільки це вікно, 1 і 16 це без тіні і без ретіна
    quartz.CGWindowListCreateImage.restype = ctypes.c_void_p
    quartz.CGWindowListCreateImage.argtypes = [
        CGRect, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
    ]
    null_rect = CGRect(float("inf"), float("inf"), 0.0, 0.0)
    cg_image = quartz.CGWindowListCreateImage(null_rect, 8, number, 1 | 16)
    if not cg_image:
        raise RuntimeError("макос не віддав знімок вікна")

    for name in ("CGImageGetWidth", "CGImageGetHeight", "CGImageGetBytesPerRow"):
        function = getattr(quartz, name)
        function.restype = ctypes.c_size_t
        function.argtypes = [ctypes.c_void_p]
    quartz.CGImageGetDataProvider.restype = ctypes.c_void_p
    quartz.CGImageGetDataProvider.argtypes = [ctypes.c_void_p]
    quartz.CGDataProviderCopyData.restype = ctypes.c_void_p
    quartz.CGDataProviderCopyData.argtypes = [ctypes.c_void_p]
    quartz.CGImageRelease.argtypes = [ctypes.c_void_p]
    core.CFDataGetBytePtr.restype = ctypes.c_void_p
    core.CFDataGetBytePtr.argtypes = [ctypes.c_void_p]
    core.CFDataGetLength.restype = ctypes.c_long
    core.CFDataGetLength.argtypes = [ctypes.c_void_p]
    core.CFRelease.argtypes = [ctypes.c_void_p]

    width = quartz.CGImageGetWidth(cg_image)
    height = quartz.CGImageGetHeight(cg_image)
    row_bytes = quartz.CGImageGetBytesPerRow(cg_image)
    provider = quartz.CGImageGetDataProvider(cg_image)
    data = quartz.CGDataProviderCopyData(provider)
    raw = ctypes.string_at(core.CFDataGetBytePtr(data), core.CFDataGetLength(data))
    core.CFRelease(data)
    quartz.CGImageRelease(cg_image)

    # піксель на маку йде як синій, зелений, червоний, прозорість
    image = Image.frombuffer("RGBA", (width, height), raw, "raw", "BGRA", row_bytes, 1).convert("RGB")

    # зверху стоїть рядок заголовка вікна, його відрізаю
    scale = width / root.winfo_width()
    client_height = int(root.winfo_height() * scale)
    top = max(0, height - client_height)
    return image.crop((0, top, width, height))


# підкладка на все вікно: знімок вікна, який темнішає
# клік по ній закриває панель
class Scrim(tk.Label):
    def __init__(self, root, on_click):
        super().__init__(root, bd=0, highlightthickness=0, bg=FALLBACK_COLOR)
        self._app_root = root
        self._on_click = on_click
        self._base = None
        self._dark = None
        self._photo = None
        self._steps = {}
        self._shown_index = None
        # для діалогів усі рівні, для drawer один темний кадр
        self._warm_levels = tuple(range(DIM_STEPS + 1))
        # знімок у розмірі вікна на момент зйомки, з нього тягну картинку при зміні розміру
        self._original = None
        self._resize_job = None
        # панель сюди ставить ф-цію, яку кличу після зміни розміру (для кутів)
        self.on_resized = None
        self.bind("<Button-1>", self._clicked)
        self._configure_id = root.bind("<Configure>", self._on_root_configure, add="+")
        self.take_photo()

    def _clicked(self, event=None):
        self._on_click()

    # ф-ція робить знімок вікна, викликати до того, як підкладку покладено
    def take_photo(self):
        self._base = None
        self._steps = {}
        self._shown_index = None
        try:
            self._app_root.update_idletasks()
            width = self._app_root.winfo_width()
            height = self._app_root.winfo_height()
            if sys.platform == "darwin":
                image = grab_mac_window(self._app_root)
            else:
                image = grab_screen_region(self._app_root)
            self._base = image.resize((width, height), Image.BILINEAR, reducing_gap=2.0)
            self._original = self._base
            self._dark = Image.new("RGB", (width, height), DIM_COLOR)
        except Exception as error:  # noqa: BLE001
            logger.warning("не вдалось зробити знімок вікна: %s", error)
            self._base = None

    def has_photo(self):
        return self._base is not None

    # ф-ція кличеться, коли міняється розмір головного вікна, не забути її
    # дивлюсь, що це саме вікно
    def _on_root_configure(self, event):
        if event.widget is not self._app_root or self._base is None:
            return
        if (event.width, event.height) == self._base.size:
            return
        # чекаю трохи, поки тягнуть край
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except tk.TclError:
                pass
        self._resize_job = self.after(40, self._apply_resize)

    # ф-ція розтягує старий знімок під новий розмір вікна
    def _apply_resize(self):
        self._resize_job = None
        try:
            if self._original is None or not self.winfo_exists():
                return
            width = self._app_root.winfo_width()
            height = self._app_root.winfo_height()
            if width < 50 or height < 50 or (width, height) == self._base.size:
                return
            self._base = self._original.resize((width, height), Image.BILINEAR)
            self._dark = Image.new("RGB", (width, height), DIM_COLOR)
            # старі рівні затемнення скидаю
            old_index = self._shown_index
            self._steps = {}
            self._shown_index = None
            if old_index is not None:
                self.set_level(old_index / DIM_STEPS)
            self.warm_up_later()
            if self.on_resized is not None:
                self.on_resized()
            # розтягнутий фон на час руху, потім справжній знімок
            schedule_resize_refresh(self._app_root)
        except Exception as error:  # noqa: BLE001
            logger.debug("не вдалось підігнати фон під розмір вікна: %s", error)

    def destroy(self):
        try:
            self._app_root.unbind("<Configure>", self._configure_id)
        except Exception:  # noqa: BLE001
            pass
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except tk.TclError:
                pass
        tk.Label.destroy(self)

    def show(self):
        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.lift()

    # ф-ція дає готову картинку одного рівня затемнення, рахується один раз, не забути її
    def _get_step(self, index):
        photo = self._steps.get(index)
        if photo is None:
            if index == 0:
                frame = self._base
            else:
                frame = Image.blend(self._base, self._dark, DIM_LEVEL * index / DIM_STEPS)
            photo = ImageTk.PhotoImage(frame, master=self)
            self._steps[index] = photo
        return photo

    # ф-ція готує потрібні рівні затемнення до початку руху панелі
    # для drawer тільки фінальний кадр
    def warm_up(self, levels=None):
        if self._base is None:
            return
        if levels is None:
            levels = range(DIM_STEPS + 1)
        self._warm_levels = tuple(
            sorted({max(0, min(DIM_STEPS, int(level))) for level in levels})
        )
        for index in self._warm_levels:
            self._get_step(index)

    # ф-ція готує потрібні рівні по одному після зміни розміру або теми
    def warm_up_later(self):
        levels = self._warm_levels

        def next_step(position):
            if self._base is None or position >= len(levels):
                return
            try:
                if not self.winfo_exists():
                    return
                self._get_step(levels[position])
                self.after(12, lambda: next_step(position + 1))
            except Exception:  # noqa: BLE001
                pass

        if levels:
            self.after(40, lambda: next_step(0))

    # ф-ція ставить рівень затемнення, level від 0 до 1
    # рівнів DIM_STEPS, кожен рахується один раз,
    # повертає True, якщо картинка змінилась
    def set_level(self, level):
        if self._base is None:
            return False
        index = max(0, min(DIM_STEPS, round(level * DIM_STEPS)))
        if index == self._shown_index:
            return False
        photo = self._get_step(index)
        self._shown_index = index
        self._photo = photo
        self.configure(image=photo)
        return True

    # ф-ція дає шматок затемненого фону (так, як він зараз видно на екрані), не забути її
    # x, y це верхній лівий кут шматка у вікні, w і h його розмір у справжніх пікселях
    # шматок за вікном - заливаю кольором підкладки
    def backdrop(self, x, y, w, h):
        if self._base is None or self._shown_index is None:
            return None

        base_w, base_h = self._base.size
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(base_w, x + w), min(base_h, y + h)
        if x1 <= x0 or y1 <= y0:
            return Image.new("RGB", (w, h), FALLBACK_COLOR)

        # беру тільки той шматок фону, який зараз потрібен
        base_part = self._base.crop((x0, y0, x1, y1))
        k = DIM_LEVEL * self._shown_index / DIM_STEPS
        if k > 0:
            dark_part = self._dark.crop((x0, y0, x1, y1))
            base_part = Image.blend(base_part, dark_part, k)

        if (x0, y0, x1, y1) == (x, y, x + w, y + h):
            return base_part

        out = Image.new("RGB", (w, h), FALLBACK_COLOR)
        out.paste(base_part, (x0 - x, y0 - y))
        return out


# ф-ція форм чотирьох кутів картки: два маски на кут, зовнішня (картка з обводкою)
# і внутрішня (тільки заливка), малюю у 4 рази більше і зменшую
# рахується один раз для пари (радіус, товщина обводки)
_corner_shape_cache = {}


def corner_shapes(radius, border):
    key = (radius, border)
    cached = _corner_shape_cache.get(key)
    if cached is not None:
        return cached
    scale = 4
    size = radius * 2 * scale
    outer = Image.new("L", (size, size), 0)
    ImageDraw.Draw(outer).rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=radius * scale, fill=255,
    )
    inner = Image.new("L", (size, size), 0)
    shift = border * scale
    ImageDraw.Draw(inner).rounded_rectangle(
        (shift, shift, size - 1 - shift, size - 1 - shift),
        radius=max(0, (radius - border) * scale), fill=255,
    )
    small = (radius * 2, radius * 2)
    outer = outer.resize(small, Image.LANCZOS)
    inner = inner.resize(small, Image.LANCZOS)

    def quarters(mask):
        return (
            mask.crop((0, 0, radius, radius)),                      # лівий верхній
            mask.crop((radius, 0, radius * 2, radius)),             # правий верхній
            mask.crop((radius, radius, radius * 2, radius * 2)),    # правий нижній
            mask.crop((0, radius, radius, radius * 2)),             # лівий нижній
        )

    result = list(zip(quarters(outer), quarters(inner)))
    _corner_shape_cache[key] = result
    return result


# ф-ція малює один кут: за дугою справжній фон, на дузі обводка, всередині колір картки
def render_corner(backdrop_image, outer_mask, inner_mask, card_rgb, line_rgb):
    size = backdrop_image.size
    image = Image.composite(Image.new("RGB", size, line_rgb), backdrop_image, outer_mask)
    return Image.composite(Image.new("RGB", size, card_rgb), image, inner_mask)


# ф-ція створює підкладку, якщо знімок вдався, інакше повертає None, не забути її
def make_scrim(root, on_click):
    if not USE_DIM:
        return None
    scrim = Scrim(root, on_click)
    if scrim.has_photo():
        return scrim
    scrim.destroy()
    return None


# панель усередині вікна, у неї є шапка (можна без неї) і місце під вміст
# вміст кладу прямо в саму панель, як у звичайне вікно
# методи title, protocol, winfo_exists як у звичайного вікна
class Panel(ctk.CTkFrame):
    # список відкритих панелей, остання це верхня, треба для Escape
    stack = []

    def __init__(self, root, title, kind="screen", back_text="", width=420, height=400,
                 header=True, animate=True, on_shown=None):
        if kind == "drawer":
            super().__init__(
                root, width=DRAWER_WIDTH, corner_radius=0, fg_color=theme.CARD,
                border_width=1, border_color=theme.LINE,
            )
        elif kind == "dialog":
            width, height = fit_to_window(root, width, height)
            # рамка квадратна, скруглення малюю кутами-картинками (див. _update_corners)
            super().__init__(
                root, width=width, height=height, corner_radius=0,
                fg_color=theme.CARD, border_width=1, border_color=theme.LINE,
            )
        else:
            super().__init__(root, corner_radius=0, fg_color=theme.BG, border_width=0)

        # фрейм не стискається під вміст
        self.pack_propagate(False)
        self.grid_propagate(False)

        self.kind = kind
        self.title_label = None
        self.back_button = None
        self.close_button = None
        self.scrim = None
        self.body = self
        self._closing = False
        self._slide_id = 0
        self._position = 0
        self._placed_key = None
        self._close_callback = None
        self._on_closed = None
        self._has_grab = False
        self._wants_grab = False
        self._corner_labels = []
        self._corner_key = None
        # чи вже почали показувати панель, діалог чекає, поки додадуть вміст
        self._started = False
        self._animate = animate
        self._on_shown = on_shown

        if header:
            self._build_header(title, back_text)

        # знімок вікна роблю тут, поки сама панель ще не видна
        # панелі, що закриваються, дозавершую
        if kind != "screen":
            for other in list(Panel.stack):
                if other.is_closing():
                    other.finish_now()
            started = time.perf_counter()
            self.scrim = make_scrim(root, self.request_close)
            if SHOW_OPEN_TIME:
                print("знімок вікна:", round((time.perf_counter() - started) * 1000), "мс")
            if self.scrim is not None:
                # після зміни розміру вікна кути перемальовую під новий фон
                self.scrim.on_resized = self._on_scrim_resized
                # для drawer один готовий темний кадр, діалогу всі рівні
                started = time.perf_counter()
                if kind == "drawer":
                    self.scrim.warm_up(levels=(DIM_STEPS,))
                else:
                    self.scrim.warm_up()
                if SHOW_OPEN_TIME:
                    print("рівні затемнення:", round((time.perf_counter() - started) * 1000), "мс")
            if kind == "dialog":
                if self.scrim is not None:
                    self._make_corner_labels()
                else:
                    # без знімка фону - звичайне скруглення
                    self.configure(corner_radius=DIALOG_RADIUS)
            # без підкладки - захоплення, клік повз панель закриває її
            self._wants_grab = self.scrim is None

        Panel.stack.append(self)
        if kind == "dialog":
            # діалог показую після fit_height,
            # або по таймеру *щоб не забути*
            self.after(30, self._start_show)
        else:
            self._start_show()

    # ф-ція запускає показ панелі один раз, повторні виклики нічого не роблять
    def _start_show(self):
        if self._started or self._closing:
            return
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        self._started = True
        self._show(self._animate, self._on_shown)

    # ---------- шапка ----------

    def _build_header(self, title, back_text):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(16, 10))

        if self.kind == "screen":
            self.back_button = ctk.CTkButton(
                header, text=back_text, image=icons.get_icon("back", 20, theme.TEXT),
                compound="left", width=100, height=40, corner_radius=12,
                fg_color=theme.CARD, hover_color=theme.CHIP_HOVER, text_color=theme.TEXT,
                command=self.request_close,
            )
            self.back_button.pack(side="left")
            self.title_label = ctk.CTkLabel(
                header, text=title, font=ctk.CTkFont(size=18, weight="bold"),
            )
            self.title_label.pack(side="left", padx=(16, 0))
        else:
            self.title_label = ctk.CTkLabel(
                header, text=title, font=ctk.CTkFont(size=20, weight="bold"),
            )
            self.title_label.pack(side="left", padx=(6, 0))
            self.close_button = ctk.CTkButton(
                header, text="", image=icons.get_icon("close", 20, theme.TEXT_MUTED),
                width=40, height=40, corner_radius=12,
                fg_color="transparent", hover_color=theme.CHIP_HOVER,
                command=self.request_close,
            )
            self.close_button.pack(side="right")

        ctk.CTkFrame(self, fg_color=theme.LINE, height=1).pack(fill="x")

    # ф-ція ставить заголовок, так само називається у звичайного вікна
    def title(self, text):
        if self.title_label is not None:
            self.title_label.configure(text=text)

    # ф-ція міняє текст кнопки «назад», треба при зміні мови
    def set_back_text(self, text):
        if self.back_button is not None:
            self.back_button.configure(text=text)

    # ---------- розмір ----------

    # ф-ція підганяє висоту діалога під вміст, не забути її викликати після наповнення
    def fit_height(self, max_height=600):
        self.pack_propagate(True)
        self.update_idletasks()
        needed = self.winfo_reqheight()
        self.pack_propagate(False)
        try:
            scale = ctk.ScalingTracker.get_widget_scaling(self)
        except Exception:  # noqa: BLE001
            scale = 1.0
        height = min(int(needed / scale), max_height)
        self.configure(height=height)
        if self._started:
            self._place_at(self._position)
            # розмір змінився - кути фарбую наново
            self._sync_corner_color()
        else:
            # розмір готовий, тепер можна показувати
            self._start_show()

    # ---------- захоплення (коли нема затемнення) ----------

    # ф-ція ставить захоплення, тоді кліки по решті програми не проходять
    # при невдачі пробую ще кілька разів
    def _take_grab(self, attempt=0):
        try:
            if self._closing or not self.winfo_exists():
                return
            self.update_idletasks()
            self.grab_set()
            self._has_grab = True
        except tk.TclError:
            if attempt < 10:
                self.after(50, lambda: self._take_grab(attempt + 1))

    # ф-ція знімає захоплення і повертає його попередній панелі
    def _release_grab(self):
        if not self._has_grab:
            return
        self._has_grab = False
        try:
            self.grab_release()
        except tk.TclError:
            pass
        for other in reversed(Panel.stack):
            if other is not self and other._wants_grab and not other.is_closing():
                other._take_grab()
                break

    # ф-ція кліку повз панель: якщо клік за її межами, закриваю її
    def _on_outside_click(self, event):
        left = self.winfo_rootx()
        top = self.winfo_rooty()
        inside_x = left <= event.x_root < left + self.winfo_width()
        inside_y = top <= event.y_root < top + self.winfo_height()
        if not (inside_x and inside_y):
            self.request_close()

    # ---------- закриття ----------

    # ф-ція запам'ятовує, що робити при закритті, як protocol у вікна
    def protocol(self, name, callback):
        self._close_callback = callback

    # ф-ція для кнопки «назад», хрестика, Escape і кліку по темному фону
    def request_close(self):
        if self._closing:
            return
        if self._close_callback is not None:
            self._close_callback()
        else:
            self.close()

    def is_closing(self):
        return self._closing

    # ф-ція ховає панель і знищує її, не забути її
    def close(self, animate=True, on_done=None):
        if self._closing:
            return
        self._closing = True
        self._on_closed = on_done
        self._release_grab()

        # панель ще не показували - без анімації
        if not animate or not widgets.animations_enabled() or not self._started:
            self.finish_now()
            return
        self._slide(self._position, self._hidden_position(), self.finish_now, CLOSE_MS, ease_in, 0)

    # ф-ція одразу знищує панель і один раз викликає on_done, не забути її
    def finish_now(self):
        self._slide_id = self._slide_id + 1
        callback = self._on_closed
        self._on_closed = None
        self._finish()
        if callback is not None:
            callback()

    # destroy теж закриває з анімацією
    def destroy(self):
        self.close()

    # ф-ція справжнього знищення: прибираю зі списку, знищую підкладку і сам фрейм
    def _finish(self):
        self._release_grab()
        if self in Panel.stack:
            Panel.stack.remove(self)
        if self.scrim is not None:
            self.scrim.destroy()
            self.scrim = None
        try:
            if self.winfo_exists():
                ctk.CTkFrame.destroy(self)
        except tk.TclError:
            pass

    # ---------- анімація ----------

    # ф-ція позиції, де панель ховається
    def _hidden_position(self):
        if self.kind == "drawer":
            return -DRAWER_WIDTH
        if self.kind == "dialog":
            return DIALOG_RISE
        return 1.0

    # ф-ція ставить панель у позицію
    # drawer це пікселі по x, dialog це пікселі по y, screen це частка ширини
    def _place_at(self, position):
        self._position = position
        # поки діалог не запущено, його не кладу на екран
        if not self._started:
            return
        # у те саме місце вдруге не кладу
        key = round(position, 3) if self.kind == "screen" else int(position)
        if key != self._placed_key:
            self._placed_key = key
            if self.kind == "drawer":
                self.place(x=int(position), y=0, relheight=1.0)
            elif self.kind == "dialog":
                self.place(relx=0.5, rely=0.5, y=int(position), anchor="center")
            else:
                self.place(relx=position, y=0, relwidth=1.0, relheight=1.0)
        if self.scrim is not None:
            if self.kind == "drawer":
                # затемнення drawer не анімую
                self.scrim.set_level(1.0)
            else:
                level = max(0.0, min(1.0, 1 - position / self._hidden_position()))
                self.scrim.set_level(level)
                if self.kind == "dialog":
                    self._update_corners()

    # ф-ція масштабу екрана для цього віджета
    def _scale(self):
        try:
            return ctk.ScalingTracker.get_widget_scaling(self)
        except Exception:  # noqa: BLE001
            return 1.0

    # ф-ція колір у вигляді трьох чисел, бере і hex, і пару світла/темна, не забути її
    def _rgb(self, color):
        from ui_widgets import pick_color
        red, green, blue = self.winfo_rgb(pick_color(color))
        return (red >> 8, green >> 8, blue >> 8)

    # ф-ція створює чотири картинки-кути поверх рамки діалога
    # вони діти самої панелі
    def _make_corner_labels(self):
        anchors = (
            {"x": 0, "y": 0, "anchor": "nw"},
            {"relx": 1.0, "x": 0, "y": 0, "anchor": "ne"},
            {"relx": 1.0, "rely": 1.0, "x": 0, "y": 0, "anchor": "se"},
            {"rely": 1.0, "x": 0, "y": 0, "anchor": "sw"},
        )
        self._corner_labels = []
        for place_args in anchors:
            label = tk.Label(self, bd=0, highlightthickness=0, padx=0, pady=0, bg=FALLBACK_COLOR)
            label.place(**place_args)
            self._corner_labels.append(label)

    # ф-ція перемальовує кути під той шматок фону, що зараз за ними
    # кличу на кожному кадрі руху
    def _update_corners(self):
        if not self._corner_labels or self.scrim is None:
            return
        try:
            root = self.master
            scale = self._scale()
            radius = max(4, round(DIALOG_RADIUS * scale))
            border = max(1, round(scale))
            width_px = round(int(self.cget("width")) * scale)
            height_px = round(int(self.cget("height")) * scale)
            left = (root.winfo_width() - width_px) // 2
            top = (root.winfo_height() - height_px) // 2 + round(self._position * scale)
            key = (self.scrim._shown_index, left, top, width_px, height_px, radius)
            if key == self._corner_key:
                return
            self._corner_key = key

            card_rgb = self._rgb(theme.CARD)
            line_rgb = self._rgb(theme.LINE)
            spots = (
                (left, top),
                (left + width_px - radius, top),
                (left + width_px - radius, top + height_px - radius),
                (left, top + height_px - radius),
            )
            shapes = corner_shapes(radius, border)
            for label, (x, y), (outer_mask, inner_mask) in zip(self._corner_labels, spots, shapes):
                back = self.scrim.backdrop(x, y, radius, radius)
                if back is None:
                    return
                corner_image = render_corner(back, outer_mask, inner_mask, card_rgb, line_rgb)

                # оновлюю стару картинку
                photo = getattr(label, "_corner_photo", None)
                if photo is not None and photo.width() == radius and photo.height() == radius:
                    photo.paste(corner_image)
                else:
                    photo = ImageTk.PhotoImage(corner_image, master=label)
                    label._corner_photo = photo
                    label.configure(image=photo)
                    # піднімаю кут поверх вмісту тільки після створення картинки
                    label.lift()
                label.image = photo
        except Exception as error:  # noqa: BLE001
            logger.debug("не вдалось перемалювати кути діалога: %s", error)

    # ф-ція кличеться, коли фон під діалогом розтягнувся під нове вікно
    def _on_scrim_resized(self):
        if self.kind == "dialog":
            self._corner_key = None
            self._update_corners()

    # ф-ція старої назви, тепер просто перемальовує кути
    def _sync_corner_color(self):
        if self.kind == "dialog":
            self._corner_key = None
            self._update_corners()

    def _show(self, animate, on_shown):
        animate = animate and widgets.animations_enabled()
        start = self._hidden_position() if animate else 0
        if self.scrim is not None:
            self.scrim.show()
        self._place_at(start)
        self.lift()
        self.focus_set()
        if self._wants_grab:
            self.bind("<Button-1>", self._on_outside_click)
            self._take_grab()

        # коли діалог доїхав, ще раз фарбую кути під його останнє місце
        def shown():
            self._sync_corner_color()
            if on_shown is not None:
                on_shown()

        if animate:
            self._slide(start, 0, shown, SLIDE_MS, ease_out_back if self.kind == "dialog" else ease_out)
        elif on_shown is not None:
            on_shown()

    # ф-ція їде з start у end за SLIDE_MS, кадр за кадром через after
    # нова анімація зупиняє стару
    def _slide(self, start, end, on_done=None, duration=SLIDE_MS, easing=ease_out, delay=12):
        self._slide_id = self._slide_id + 1
        my_id = self._slide_id
        clock = {"started": None}

        def step():
            if my_id != self._slide_id or not self.winfo_exists():
                return
            # час відраховую від першого справжнього кадру, а не від створення панелі
            if clock["started"] is None:
                clock["started"] = time.perf_counter()
            progress = (time.perf_counter() - clock["started"]) * 1000 / duration
            if progress > 1:
                progress = 1
            position = start + (end - start) * easing(progress)
            self._place_at(position)
            if progress < 1:
                self.after(FRAME_MS, step)
            elif on_done is not None:
                on_done()

        # перший кадр трохи пізніше
        if delay > 0:
            self.after(delay, step)
        else:
            step()

    # ---------- оновлення знімка (при зміні теми) ----------

    # ф-ція ховає панель і підкладку на час нового знімка
    def hide_for_capture(self):
        if self.scrim is not None:
            self.scrim.place_forget()
        self.place_forget()
        self._placed_key = None

    # ф-ція робить новий знімок і показує все назад
    def restore_after_capture(self):
        if self.scrim is not None:
            self.scrim.take_photo()
            self.scrim.show()
        self._place_at(self._position)
        self.lift()
        if self.scrim is not None:
            self.scrim.warm_up_later()


# таймер оновлення фону після зміни розміру
_resize_refresh = {"job": None}


# ф-ція чекає, поки вікно перестане мінятись у розмірі, і оновлює фон усіх панелей
def schedule_resize_refresh(root, delay=350):
    if _resize_refresh["job"] is not None:
        try:
            root.after_cancel(_resize_refresh["job"])
        except tk.TclError:
            pass
    _resize_refresh["job"] = root.after(delay, lambda: _do_resize_refresh(root))


def _do_resize_refresh(root):
    _resize_refresh["job"] = None
    try:
        if Panel.stack:
            refresh_scrims()
    except tk.TclError:
        pass


# ф-ція оновлює затемнений фон усіх панелей, викликаю після зміни теми, не забути її
# знімок робиться знизу вгору
def refresh_scrims():
    stack = hide_all()
    restore_all_later(stack)


# ф-ція ховає всі панелі і підкладки, повертає їх список, не забути її
# кличу до зміни теми
def hide_all():
    stack = list(Panel.stack)
    for panel in stack:
        panel.hide_for_capture()
    return stack


# ф-ція ховає тільки самі панелі, а стару підкладку лишає на місці
# стара підкладка закриває вікно, поки віджети перемальовуються *щоб не забути*
def hide_panels_only():
    stack = list(Panel.stack)
    for panel in stack:
        panel.place_forget()
        panel._placed_key = None
    return stack


# ф-ція ховає старі підкладки, кличу коли вікно вже перемальоване в новій темі
def hide_scrims(stack):
    for panel in stack:
        if panel.scrim is not None:
            panel.scrim.place_forget()


# ф-ція чекає, поки вікно перемалюється, і тоді знімає новий фон і повертає панелі
# чекаю 90 мс
def restore_all_later(stack, delay=90):
    if not stack:
        return
    root = stack[0].winfo_toplevel()
    root.update()
    root.after(delay, lambda: _restore_panels(stack))


def _restore_panels(stack):
    for panel in stack:
        if panel.winfo_exists() and not panel.is_closing():
            panel.restore_after_capture()


# ф-ція закриває верхню панель, викликаю по Escape
def close_top_panel():
    for panel in reversed(Panel.stack):
        if not panel.is_closing():
            panel.request_close()
            return True
    return False