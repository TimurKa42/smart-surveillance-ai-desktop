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

# main.py, тут головний файл з вікном програми (кастомтікінтер)
#
# як користуватись, щоб не забути:
# 1) обираю відео (кнопкою або перетягуванням)
# 2) пишу, кого або що шукати
# 3) обираю тип аналізу: «Швидкий» або «Детально»
# 4) натискаю «Почати аналіз»
# 5) дивлюсь звіт: зліва список моментів, справа фото
#
# важка робота (нарізка відео і запити до джемині) іде в video_tools.py
# і gemini_tools.py. тут тільки інтерфейс

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import logging
import os
import queue
import shutil
import sys
import threading
import time
import uuid
import webbrowser
from datetime import datetime
import tkinter as tk
import customtkinter as ctk
from tkinter import filedialog
from PIL import Image, ImageTk

import app_paths

# збірка апп з файндера стартує з робочої теки "/", де писати не можна
# переходжу в теку даних користувача, щоб logs/, .env і settings.json працювали
if app_paths.is_frozen():
    os.chdir(app_paths.user_data_dir())

from app_logging import setup_logging

setup_logging()
logger = logging.getLogger(__name__)

import config
import history_store
import dnd_tools
import notify_tools
from video_tools import extract_frames, grab_screenshots_batch, format_time, get_video_duration_sec, ScreenshotDiskFullError
from gemini_tools import (
    find_object_in_frames_streaming,
    check_api_key,
    MissingApiKeyError,
    GeminiApiError,
    STREAM_END,
)
from pdf_export import (
    export_frame_to_pdf,
    export_report_to_pdf,
    build_pdf_filename,
    build_full_report_filename,
)
from localization import Localization
import ui_icons as icons
import ui_theme as theme
import ui_widgets as widgets
import ui_anim as anim
import ui_panels as panels
from keep_awake import KeepAwake, SuspendWatchdog
from settings_store import load_settings, save_settings, SETTINGS_PATH


# ---- перемикач анімацій ----
# коли анімації вимкнені, функції з ui_anim одразу ставлять кінцевий стан без кадрів
# це працює і для ui_widgets (вони теж кличуть ui_anim.fade_color)
def _install_animation_switch():
    original_fade_color = anim.fade_color
    original_slide_height = anim.slide_height
    original_fade_window_in = anim.fade_window_in

    def fade_color(widget, old_color, new_color, setter=None, *args, **kwargs):
        if widgets.animations_enabled():
            return original_fade_color(widget, old_color, new_color, setter, *args, **kwargs)
        if setter is not None:
            setter(new_color)
        else:
            widget.configure(fg_color=new_color)

    def slide_height(widget, height, *args, on_done=None, **kwargs):
        if widgets.animations_enabled():
            return original_slide_height(widget, height, *args, on_done=on_done, **kwargs)
        widget.configure(height=height)
        if on_done is not None:
            on_done()

    def fade_window_in(window, *args, **kwargs):
        if widgets.animations_enabled():
            return original_fade_window_in(window, *args, **kwargs)
        try:
            window.attributes("-alpha", 1.0)
        except Exception:  # noqa: BLE001
            pass

    anim.fade_color = fade_color
    anim.slide_height = slide_height
    anim.fade_window_in = fade_window_in


_install_animation_switch()

# дрег енд дроп файлів з ос. якщо бібліотеки нема, програма працює без нього
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    _DND_IMPORT_OK = True
except ImportError:
    DND_FILES = None
    TkinterDnD = None
    _DND_IMPORT_OK = False

# беру ДнДврапер, а не ТкінтерДнД.Тк: Тк уже є в базовому класі ЦТК,
# і два Тк дали б конфлікт
_APP_BASE_CLASSES = (ctk.CTk, TkinterDnD.DnDWrapper) if _DND_IMPORT_OK else (ctk.CTk,)

# код помилки з gemini_tools, на ключ тексту для статусу
# "unknown" сюди не входить, для нього показую сам текст помилки
GEMINI_ERROR_STATUS_KEYS = {
    "network": "status_error_network",
    "timeout": "status_error_timeout",
    "rate_limit": "status_error_rate_limit",
    "quota_daily": "status_error_quota_daily",
    "invalid_key": "status_error_invalid_key",
    "server": "status_error_server",
    "blocked": "status_error_blocked",
}

# сторінка, де беру безкоштовний ключ джемині
API_KEY_URL = "https://aistudio.google.com/apikey"

# прогрес-бар плавно доганяє ціль: кожні 30 мс рухається на 18% різниці
PROGRESS_ANIM_INTERVAL_MS = 45
PROGRESS_ANIM_SPEED = 0.25

# скільки секунд після 100% показую капсулу прогресу
PROGRESS_HOLD_AT_100_MS = 3000

# зелений колір прогрес-бару (однаковий у світлій і темній темі)
PROGRESS_BAR_COLOR = "#33C761"

# максимум символів у полі запиту
MAX_PROMPT_CHARS = 200

# тексти, яких нема в localization.py, підмішую через _install_extra_strings, щоб не забути
EXTRA_STRINGS = {
    "ua": {
        "no_file_selected": "Спочатку обери відео",
        "photo_placeholder": "Тут з'явиться звіт зі знайденими моментами",
        "list_placeholder": "Тут з'являться знайдені моменти",
        "prompt_hint": "Наприклад: людина в червоній куртці",
        "hint_need_video": "Щоб почати, оберіть відео",
        "hint_need_mode": "Щоб почати, оберіть тип аналізу",
        "hint_need_query": "Щоб почати, напишіть, що шукати",
        "badge_working": "Аналізується",
        "badge_done": "Завершено",
        "badge_partial": "Неповний результат",
        "badge_error": "Помилка",
        "badge_stopped": "Зупинено",
        "window_screenshot_saved": "Знімок вікна збережено: {path}",
        "export_hint_none": "PDF-звіт стане доступним після завершення аналізу",
        "export_hint_running": "Йде аналіз, PDF можна буде зберегти після його завершення",
        "export_hint_empty": "Нічого не знайдено, зберігати в PDF нема що",
        "export_pdf_error": "Не вдалось зберегти PDF. Перевір, чи файл не відкрито в іншій програмі, і чи є місце на диску",
        "save_image_error": "Не вдалось зберегти зображення. Перевір, чи є місце на диску і доступ до теки",
        "mode_fast_hint": "{count} кадрів",
        "mode_detail_hint": "точніше",
        "clear_short": "Очистити все",
        "history_pick_hint": "Оберіть аналіз зліва, щоб побачити його кадри",
        "status_error_disk_full": "Не вистачає місця на диску. Звільни місце і спробуй ще раз",
        "status_error_video_open": "Не вдалось відкрити відео. Перевір, що файл не пошкоджений",
        "status_error_unknown": "Щось пішло не так під час аналізу. Спробуй ще раз",
        "welcome_title": "Вітаємо у LookBack!",
        "welcome_text": (
            "Програма знаходить людей і об'єкти на відео за вашим описом "
            "та показує знайдені моменти зі скріншотами."
        ),
        "welcome_step_1": "Оберіть відео або перетягніть файл у вікно",
        "welcome_step_2": "Напишіть, кого або що шукати",
        "welcome_step_3": "Натисніть «Почати аналіз» і перегляньте результат",
        "welcome_note": "Програма вже готова до роботи - ключ вводити не потрібно.",
        "own_key_button": "Використати власний ключ",
        "default_key_button": "Повернутись до стандартного ключа",
        "default_key_title": "Стандартний ключ",
        "default_key_confirm": (
            "Повернутись до стандартного ключа? Ваш власний ключ буде "
            "видалено з цього комп'ютера."
        ),
        "status_default_key_restored": "Використовується стандартний ключ",
        "status_error_quota_daily": (
            "Вичерпано добовий ліміт Gemini. Спробуй завтра або встав власний ключ у «Меню»"
        ),
        "status_error_invalid_key": "API-ключ недійсний. Онови його в «Меню»",
        "about_tip_1": (
            "Програма працює зі стандартним ключем. За бажання підключіть "
            "власний ключ у «Меню»."
        ),
    },
    "en": {
        "no_file_selected": "Choose a video first",
        "photo_placeholder": "Your report with the moments found will appear here",
        "list_placeholder": "Found moments will appear here",
        "prompt_hint": "For example: a person in a red jacket",
        "hint_need_video": "To start, choose a video",
        "hint_need_mode": "To start, choose an analysis type",
        "hint_need_query": "To start, write what to look for",
        "badge_working": "Analyzing",
        "badge_done": "Done",
        "badge_partial": "Incomplete result",
        "badge_error": "Error",
        "badge_stopped": "Stopped",
        "window_screenshot_saved": "Window screenshot saved: {path}",
        "export_hint_none": "The PDF report will be available after the analysis finishes",
        "export_hint_running": "Analysis is running, you can save a PDF once it finishes",
        "export_hint_empty": "Nothing was found, so there is nothing to save as PDF",
        "export_pdf_error": "Couldn't save the PDF. Check that the file isn't open in another app and that there is free disk space",
        "save_image_error": "Couldn't save the image. Check that there is free disk space and access to the folder",
        "mode_fast_hint": "{count} frames",
        "mode_detail_hint": "more accurate",
        "clear_short": "Clear all",
        "history_pick_hint": "Pick an analysis on the left to see its frames",
        "status_error_disk_full": "Not enough disk space. Free some space and try again",
        "status_error_video_open": "Couldn't open the video. Check that the file isn't damaged",
        "status_error_unknown": "Something went wrong during the analysis. Try again",
        "welcome_title": "Welcome to LookBack!",
        "welcome_text": (
            "The app finds people and objects in a video from your description "
            "and shows the moments it found with screenshots."
        ),
        "welcome_step_1": "Choose a video or drag the file into the window",
        "welcome_step_2": "Write who or what to look for",
        "welcome_step_3": "Press \u201cStart analysis\u201d and check the result",
        "welcome_note": "The app is ready to use - no key setup needed.",
        "own_key_button": "Use my own key",
        "default_key_button": "Go back to the default key",
        "default_key_title": "Default key",
        "default_key_confirm": (
            "Go back to the default key? Your own key will be removed "
            "from this computer."
        ),
        "status_default_key_restored": "Using the default key",
        "status_error_quota_daily": (
            "The daily Gemini limit is used up. Try again tomorrow or add your own key in \u201cMenu\u201d"
        ),
        "status_error_invalid_key": "API key is invalid. Update it in \u201cMenu\u201d",
        "about_tip_1": (
            "The app works with a default key. If you want, add your own key in \u201cMenu\u201d."
        ),
    },
}

# ширина колонки часу в списку звіту
REPORT_TIME_COL_WIDTH = 118
REPORT_ROW_HOVER_COLOR = theme.ACCENT_PRESSED
# колір часу в рядку списку і світла рамка обраного рядка
REPORT_TIME_COLOR = ("#1F2937", "#FFFFFF")
REPORT_SELECT_BORDER = "#BBD6FF"

# тека для скріншотів
SCREENSHOTS_FOLDER = os.path.join(app_paths.user_data_dir(), "screenshots")


# ---------- іконка вікон (тільки віндовс) ----------
# кастомтікінтер ставить свою іконку в кожне вікно, підміняю її на нашу
def _find_app_icon():
    if not sys.platform.startswith("win"):
        return None
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(base, "assets", "icon.ico")
    return path if os.path.exists(path) else None


APP_ICON_PATH = _find_app_icon()

if APP_ICON_PATH:
    def _set_own_titlebar_icon(self):
        try:
            if not self._iconbitmap_method_called:
                self.iconbitmap(APP_ICON_PATH)
        except Exception:  # noqa: BLE001 - іконка не важлива
            pass

    ctk.CTkToplevel._windows_set_titlebar_icon = _set_own_titlebar_icon
    ctk.CTk._windows_set_titlebar_icon = _set_own_titlebar_icon

# таймер масштабу CustomTkinter може спрацювати, коли вікно вже знищене, і падає з TclError
# обгортаю його, щоб при закритті не було червоного тексту в терміналі, не забути її
_original_check_dpi = ctk.ScalingTracker.check_dpi_scaling.__func__


def _safe_check_dpi_scaling(cls):
    try:
        _original_check_dpi(cls)
    except tk.TclError:
        pass


ctk.ScalingTracker.check_dpi_scaling = classmethod(_safe_check_dpi_scaling)

# максимум довжини відео: 70 хвилин
MAX_VIDEO_DURATION_SEC = 70 * 60

# усі режими беруть одну модель, вона дешева і має багато запитів на добу
ANALYSIS_MODEL_NAME = "gemini-3.5-flash-lite"

# режим «Швидкий»: 200 кадрів (5 запитів по 40), найслабше "мислення", низька роздільність
FAST_MODE_FRAMES = 200
FAST_MODE_THINKING_LEVEL = "minimal"
FAST_MODE_MEDIA_RESOLUTION = "MEDIA_RESOLUTION_LOW"

# режим «Детально»: 4 рівні слайдера
# (ключ назви, thinkingLevel, кількість кадрів, mediaResolution)
# кількості кратні 40, щоб не було маленького останнього запиту
DETAIL_LEVELS = [
    ("detail_level_weak", "minimal", 400, "MEDIA_RESOLUTION_LOW"),
    ("detail_level_medium", "low", 800, "MEDIA_RESOLUTION_LOW"),
    ("detail_level_high", "medium", 1200, "MEDIA_RESOLUTION_MEDIUM"),
    ("detail_level_max", "high", 2000, "MEDIA_RESOLUTION_HIGH"),
]
DEFAULT_DETAIL_LEVEL_INDEX = 1  # «Середній», 800 кадрів

BUTTON_COLOR = theme.ACCENT

# кольори кнопок: (світла тема, темна тема)
BUTTON_COLOR_SELECTED = theme.ACCENT
MODEL_NEUTRAL_COLOR = theme.CHIP
TEXT_COLOR_SELECTED = "white"
TEXT_COLOR_NEUTRAL = theme.TEXT

# кольори статусів, тільки кортежі, інакше колір не зміниться при зміні теми
STATUS_COLOR_NEUTRAL = theme.TEXT_MUTED
STATUS_COLOR_ERROR = theme.DANGER_TEXT
WARNING_COLOR = theme.WARNING

# режими аналізу
MODE_FAST = "fast"
MODE_DETAIL = "detail"
MODEL_OPTIONS = [
    ("model_fast_label", MODE_FAST),
    ("model_detail_label", MODE_DETAIL),
]

# теми: ключ у settings.json, на значення для кастомтікінтер
THEME_MODES = {
    "auto": "System",
    "light": "Light",
    "dark": "Dark",
}
THEME_OPTIONS = [
    ("auto", "theme_auto"),
    ("light", "theme_light"),
    ("dark", "theme_dark"),
]

LANGUAGE_OPTIONS = [
    ("ua", "UA"),
    ("en", "EN"),
]

# тип ключа джемині: безкоштовний чи платний, обирає користувач у меню
# від цього залежить, скільки потоків можна запускати одночасно
API_TIER_OPTIONS = [
    ("free", "api_tier_free"),
    ("paid", "api_tier_paid"),
]
DEFAULT_API_TIER = None  # поки не обрано
VALID_API_TIERS = {key for key, _ in API_TIER_OPTIONS}

RESIZE_DEBOUNCE_MS = 60
# найдовша сторона зменшеної копії кадру для головного вікна
PHOTO_SOURCE_MAX = 1600
LIGHTBOX_PADDING = 40
LIGHTBOX_BG_COLOR = "#1a1a1a"

# кроки масштабу у перегляді фото: від 100% до 500%
ZOOM_LEVELS = [1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0]

MENU_BUTTON_COLOR = "#ED8221"
MENU_BUTTON_HOVER_COLOR = "#FF9E4D"

# червоний для небезпечних дій (видалення)
DANGER_COLOR = theme.DANGER
DANGER_HOVER_COLOR = theme.DANGER_PRESSED

SETTINGS_BUTTON_COLOR = "#7B2D3B"
SETTINGS_BUTTON_HOVER_COLOR = "#642230"

# ---------- розміри і кольори нового дизайну ----------
LEFT_COLUMN_WIDTH = 420
HISTORY_LEFT_WIDTH = 400
REPORT_LIST_WIDTH = 196
REPORT_DESC_MAX_PX = 138
PHOTO_PADDING = 8
FILE_BUTTON_WIDTH = 176
FILE_BUTTON_HEIGHT = 56
FILE_BUTTON_X = 8
FILE_NAME_MAX_PX = 150

# пульс обводки: 16 кроків по 50 мс туди і стільки ж назад, це приблизно 1.6 секунди
# (менше перемальовувань кнопки: кожне configure у CustomTkinter малює її наново)
PULSE_STEPS = 16
PULSE_INTERVAL_MS = 50

# трясіння кнопки: зсуви в пікселях і пауза між ними
SHAKE_OFFSETS = [-8, 8, -6, 4, 0]
SHAKE_STEP_MS = 60

CHIP_COLOR = theme.CHIP
CHIP_HOVER_COLOR = theme.CHIP_HOVER
CHIP_SELECTED_COLOR = theme.ACCENT
SEGMENT_OFF_COLOR = theme.FIELD

# висота бордової кнопки «Налаштування», така ж, як у MaroonButton
DETAIL_BUTTON_HEIGHT = 50


# ф-ція робить першу літеру великою, не забути її
def big_first(text):
    if not text:
        return text
    return text[0].upper() + text[1:]


# ф-ція точного часу з мілісекундами, наприклад 00:00:05.420
# звичайний format_time дає тільки секунди, тому два моменти в одну секунду були б однакові
def format_time_precise(seconds):
    total_ms = int(round(seconds * 1000))
    hours = total_ms // 3600000
    minutes = (total_ms % 3600000) // 60000
    secs = (total_ms % 60000) // 1000
    millis = total_ms % 1000
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"


# ф-ція патча для скролбара текстбокса, не забути її
# інколи кастомтікінтер викликає перевірку скролбара вже після того,
# як віджет знищено, тоді падає ТклЕррор. ловлю її і виходжу тихо
def _patch_ctk_textbox_scrollbar_check():
    original = getattr(ctk.CTkTextbox, "_check_if_scrollbars_needed", None)
    if original is None or getattr(original, "_is_safe_wrapper", False):
        return

    def safe_check(self, *args, **kwargs):
        try:
            if not self.winfo_exists():
                return None
            return original(self, *args, **kwargs)
        except tk.TclError:
            return None

    safe_check._is_safe_wrapper = True
    ctk.CTkTextbox._check_if_scrollbars_needed = safe_check


_patch_ctk_textbox_scrollbar_check()


class App(*_APP_BASE_CLASSES):
    # змінні для анімацій, щоб вони були ще до першого використання
    _photo_fade_pending = False
    _photo_fade_job = None
    _photo_fade_frames = None
    _submit_was_ready = None
    _prompt_has_focus = False

    def __init__(self):
        super().__init__()
        self._wipe_on_exit = False  # видалити дані після закриття (кнопка «Видалити всі дані»)
        self._closing = False

        # ---- налаштування з settings.json ----
        self.settings = load_settings()
        # старі файли налаштувань можуть не мати поля api_tier
        self.settings.setdefault("api_tier", DEFAULT_API_TIER)
        self.settings.setdefault("animations", True)
        widgets.set_animations_enabled(self.settings["animations"])
        if self.settings["api_tier"] not in VALID_API_TIERS:
            self.settings["api_tier"] = None
        self.loc = Localization(self.settings["language"])
        self._install_extra_strings()
        ctk.set_appearance_mode(THEME_MODES.get(self.settings["theme"], "System"))
        ctk.set_default_color_theme("blue")
        theme.apply_to_customtkinter()
        self.configure(fg_color=theme.BG)

        self.title(self.loc.t("window_title"))
        self.geometry("1100x720")
        self.minsize(1040, 640)
        if APP_ICON_PATH:
            try:
                self.iconbitmap(APP_ICON_PATH)
            except Exception:  # noqa: BLE001
                pass
            # ставлю іконку ще раз із затримкою, бо кастомтікінтер її перебиває
            self.after(400, lambda: app_paths.apply_crisp_window_icon(self, APP_ICON_PATH))
            self.after(1500, lambda: app_paths.apply_crisp_window_icon(self, APP_ICON_PATH))

        self.video_path = None
        self.report_buttons = []        # пари (кнопка, результат) для звіту
        self.current_pil_image = None   # оригінал відкритого фото
        self.current_result = None      # момент, який зараз показано

        # прапорець «Зупинити», фоновий потік його перевіряє
        self._cancel_event = threading.Event()
        self._analysis_running = False

        self.selected_mode = None
        self.model_buttons = []         # (кнопка, режим, ключ підпису)
        self.theme_buttons = []         # (кнопка, ключ теми, ключ підпису)
        self.language_buttons = []      # (кнопка, код мови)
        self.api_tier_buttons = []      # (кнопка, ключ типу)

        # ---- рівень деталізації ----
        self.remember_detail_level = self.settings.get("remember_detail_level", False)
        if self.remember_detail_level:
            self.detail_level_index = self.settings.get("detail_level_index", DEFAULT_DETAIL_LEVEL_INDEX)
        else:
            self.detail_level_index = DEFAULT_DETAIL_LEVEL_INDEX

        # вікна меню, налаштувань, історії створюються щоразу заново,
        # тому посилання тримаю тут, щоб перемалювати їх при зміні мови
        self._menu_dialog = None
        self._menu_title_label = None
        self._menu_about_btn = None
        self._menu_exit_btn = None
        self._menu_theme_label = None
        self._menu_lang_label = None
        self._menu_tier_label = None
        self._menu_tier_hint = None
        self._menu_history_btn = None
        self._menu_reset_key_btn = None
        self._menu_wipe_btn = None

        self._about_dialog = None
        self._about_content = None

        self._detail_dialog = None
        self._detail_title_label = None
        self._detail_info_btn = None
        self._detail_slider = None
        self._detail_level_label = None
        self._detail_frames_label = None
        self._detail_remember_checkbox = None
        self._detail_remember_var = None
        self._detail_info_dialog = None
        self._detail_info_body_label = None
        self._detail_caption_labels = []

        self._model_info_dialog = None
        self._model_info_body_label = None

        self._history_window = None
        self._history_sessions = []
        self._history_selection_mode = False
        self._history_selected_ids = set()
        self._history_scroll = None
        self._history_delete_btn = None
        self._history_select_all_var = None
        self._history_select_all_frame = None
        self._history_select_all_chk = None

        self._history_session_window = None
        self._history_current_session = None
        self._history_session_frames = []
        self._history_frame_selection_mode = False
        self._history_frame_selected_ids = set()
        self._history_frame_scroll = None
        self._history_frame_delete_btn = None
        self._history_frame_select_all_var = None
        self._history_frame_select_all_frame = None
        self._history_frame_select_all_chk = None
        self._history_session_export_btn = None
        self._history_selected_session_id = None
        self._history_detail_frame = None
        self._history_row_widgets = {}

        # статус запам'ятовую як ключ + параметри, щоб перемалювати при зміні мови
        self._status_key = None
        self._status_kwargs = {}
        self._status_color = STATUS_COLOR_NEUTRAL
        self._no_results_label = None
        self._last_prompt_text = ""
        self._photo_state = "placeholder"  # placeholder / image / no_results

        self._resize_job = None

        # ---- капсула прогресу ----
        self.progress_frame = None
        self.progress_bar = None
        self.progress_percent_label = None
        self._progress_target = 0           # куди йду
        self._progress_displayed = 0.0      # що намальовано зараз
        self._progress_anim_job = None
        self._progress_hide_job = None

        # ---- повноекранний перегляд ----
        self.lightbox_frame = None
        self.lightbox_canvas = None
        self.lightbox_photo = None
        self.lightbox_image_item = None
        self.lightbox_caption_label = None
        self.lightbox_time_label = None
        self._suspend_watchdog = None
        self.zoom_index = 0
        self.pan_x = 0
        self.pan_y = 0
        self._drag_start = None

        # тут зберігаю дані для появи скріншота
        self._photo_fade_generation = 0
        self._photo_fade_queue = None
        self._photo_fade_frames = None
        self._photo_fade_width = 0
        self._photo_fade_height = 0

        self._build_interface()
        self._setup_drag_and_drop()

        self.prompt_box.bind("<Return>", self._on_prompt_enter)
        self.prompt_box.bind("<Shift-Return>", lambda e: None)

        # стрілки гортають звіт, якщо фокус не в полі запиту
        self.bind("<F12>", self._save_window_screenshot)
        self.bind("<Left>", lambda e: self._navigate_report(-1))
        self.bind("<Up>", lambda e: self._navigate_report(-1))
        self.bind("<Right>", lambda e: self._navigate_report(1))
        self.bind("<Down>", lambda e: self._navigate_report(1))
        # Escape закриває верхню панель
        self.bind("<Escape>", lambda e: panels.close_top_panel())

        # спершу зупиняю мейнлуп, потім знищую вікно
        # інакше фонові колбеки кастомтікінтер падають на мертвому вікні
        self.protocol("WM_DELETE_WINDOW", self._on_close_window)
        if sys.platform == "darwin":
            # Cmd+Q і «Вийти» в доці інакше вбивають вікно одразу, а таймери ще живі
            try:
                self.createcommand("::tk::mac::Quit", self._on_close_window)
            except tk.TclError:
                pass

        # старт з перевіркою, щоб вікно точно встигло намалюватись
        anim.fade_window_in(self)
        self._ready_checks = 0
        self._last_size = None
        self.after(300, self._wait_window_ready)

    def _on_close_window(self):
        self._closing = True
        self._cancel_event.set()
        self.quit()

    def report_callback_exception(self, exc, val, tb):
        # під час закриття ТклЕррор це нормально, його не друкую
        if getattr(self, "_closing", False) and isinstance(val, tk.TclError):
            return
        # таймер CustomTkinter може спрацювати вже після знищення вікна, це не помилка
        if isinstance(val, tk.TclError) and "application has been destroyed" in str(val):
            return
        super().report_callback_exception(exc, val, tb)

    # ф-ція shutdown, скасовує всі відкладені таймери і знищує вікно, не забути її
    def shutdown(self):
        self._closing = True
        self._cancel_event.set()
        try:
            pending_jobs = self.tk.splitlist(self.tk.call("after", "info"))
        except tk.TclError:
            pending_jobs = ()
        for job in pending_jobs:
            try:
                self.after_cancel(job)
            except Exception:
                pass
        try:
            self.destroy()
        except tk.TclError:
            pass
        if self._wipe_on_exit:
            self._wipe_data_now()

    # ф-ція додає тексти з EXTRA_STRINGS до self.loc.t()
    def _install_extra_strings(self):
        original_t = self.loc.t

        def t(key, **kwargs):
            extra = EXTRA_STRINGS.get(self.loc.language, EXTRA_STRINGS["en"]).get(key)
            if extra is not None:
                return extra.format(**kwargs) if kwargs else extra
            return original_t(key, **kwargs)

        self.loc.t = t

    # ф-ція чекає, поки вікно покажеться і перестане міняти розмір, не забути її
    # без цього знімок фону для діалога ловив ще не намальоване вікно (видно робочий стіл)
    def _wait_window_ready(self):
        try:
            self.update()
            size = (self.winfo_width(), self.winfo_height())
            ready = self.winfo_viewable() and size[0] > 200 and size[1] > 200
            # розмір має бути однаковий два рази підряд
            stable = ready and size == self._last_size
            self._last_size = size
        except tk.TclError:
            return
        self._ready_checks += 1
        # більше 40 перевірок (приблизно 4 секунди) не чекаю, щоб не зависнути
        if stable or self._ready_checks >= 40:
            # ще маленька пауза, щоб віндовс встиг намалювати кадр
            self.after(250, self._on_start)
        else:
            self.after(100, self._wait_window_ready)

    def _on_start(self):
        # вітання показую один раз, потім перевіряю ключ
        if self.settings.get("welcome_shown"):
            self._ensure_api_key()
        else:
            self._open_welcome_dialog()

    def _open_welcome_dialog(self):
        dialog = self._create_modal_dialog(self.loc.t("welcome_title"), 460, 440, header=False)

        def on_close():
            self.settings["welcome_shown"] = True
            save_settings(self.settings)
            dialog.destroy()
            self._ensure_api_key()

        dialog.protocol("WM_DELETE_WINDOW", on_close)

        # кнопку пакую першою, щоб вона завжди була видна
        ctk.CTkButton(
            dialog, text=self.loc.t("dialog_understood"), command=on_close
        ).pack(side="bottom", pady=(0, 24))

        ctk.CTkLabel(
            dialog, text=self.loc.t("welcome_title"),
            font=ctk.CTkFont(size=22, weight="bold"), wraplength=400,
        ).pack(padx=26, pady=(26, 8))
        ctk.CTkLabel(
            dialog, text=self.loc.t("welcome_text"), wraplength=400,
            justify="left", text_color=STATUS_COLOR_NEUTRAL,
        ).pack(padx=26, pady=(0, 16))

        for number in range(1, 4):
            ctk.CTkLabel(
                dialog, text="\u2022  " + self.loc.t("welcome_step_" + str(number)),
                wraplength=400, justify="left", anchor="w",
            ).pack(fill="x", padx=26, pady=3)

        ctk.CTkLabel(
            dialog, text=self.loc.t("welcome_note"), wraplength=400,
            justify="left", anchor="w", text_color=STATUS_COLOR_NEUTRAL,
        ).pack(fill="x", padx=26, pady=(16, 0))

    def _ensure_api_key(self):
        # якщо ключа нема, відкриваю вікно для його введення
        if not config.load_api_key():
            self._open_api_key_dialog(is_first_setup=True)

    def _build_interface(self):
        self.font_report_time = ctk.CTkFont(size=13, weight="bold")
        self.font_report_text = ctk.CTkFont(size=13)
        self.font_report_time_big = ctk.CTkFont(size=16, weight="bold")
        self.font_report_text_big = ctk.CTkFont(size=16)
        self.font_report_desc = ctk.CTkFont(size=12)
        self.font_file_name = ctk.CTkFont(size=14)
        self.font_file_hint = ctk.CTkFont(size=15, weight="bold")
        self._pulse_job = None
        self._pulse_step = 0

        self._build_header()

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(6, 16))

        # зліва керування, справа звіт
        left_column = ctk.CTkFrame(body, fg_color="transparent", width=LEFT_COLUMN_WIDTH)
        left_column.pack(side="left", fill="y")
        left_column.pack_propagate(False)

        right_column = ctk.CTkFrame(body, fg_color="transparent")
        right_column.pack(side="left", fill="both", expand=True, padx=(14, 0))

        self._build_file_card(left_column)
        self._build_prompt_card(left_column)
        self._build_submit_row(left_column)
        self._build_mode_card(left_column)
        self._build_status_area(left_column)
        self._build_report_area(right_column)

        self.update_char_count()
        self._refresh_video_state()
        self._refresh_detail_summary()

    # ф-ція шапки: меню зліва, кошик справа, назву прибрав, вона є в заголовку вікна
    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(10, 2))

        self.menu_button = ctk.CTkButton(
            header, text="", image=icons.get_icon("menu", 26, theme.TEXT),
            width=48, height=48, corner_radius=14,
            fg_color=theme.CARD, hover_color=theme.CHIP_HOVER,
            command=self._open_menu,
        )
        self.menu_button.pack(side="left")

        self.clear_button = ctk.CTkButton(
            header, text=self.loc.t("clear_short"),
            image=icons.get_icon("trash", 22, theme.TEXT_MUTED), compound="top",
            width=96, height=54, corner_radius=14,
            fg_color="transparent", hover_color=theme.CARD, text_color=theme.TEXT_MUTED,
            font=ctk.CTkFont(size=12),
            command=self._confirm_reset_all,
        )
        self.clear_button.pack(side="right")

    # ф-ція картки з вибором відео
    def _build_file_card(self, parent):
        card = ctk.CTkFrame(parent, corner_radius=theme.CARD_RADIUS)
        card.pack(fill="x", pady=(0, 10))

        # кнопку кладу через place в окрему рамку, щоб її можна було трусити без зсуву сусідів
        holder_width = FILE_BUTTON_WIDTH + 2 * FILE_BUTTON_X
        holder = ctk.CTkFrame(card, fg_color="transparent", width=holder_width, height=FILE_BUTTON_HEIGHT)
        holder.pack(side="left", padx=(8, 4), pady=12)
        holder.pack_propagate(False)

        self.file_button = ctk.CTkButton(
            holder, text=self.loc.t("choose_video"),
            image=icons.get_icon("camera", 24, "#FFFFFF"), compound="left",
            font=ctk.CTkFont(size=15, weight="bold"), corner_radius=16,
            width=FILE_BUTTON_WIDTH, height=FILE_BUTTON_HEIGHT,
            border_width=3, border_color=theme.CARD,
            command=self.choose_file,
        )
        self.file_button.place(x=FILE_BUTTON_X, y=0)

        self.file_label = ctk.CTkLabel(
            card, text="", anchor="w", justify="left", wraplength=FILE_NAME_MAX_PX + 20,
        )
        self.file_label.pack(side="left", fill="x", expand=True, padx=(0, 6))

        # зелена галочка, з'являється, коли відео обрано
        self.check_label = ctk.CTkLabel(card, text="", image=icons.get_icon("check", 26, theme.GOOD))

    # ф-ція картки із запитом
    def _build_prompt_card(self, parent):
        card = ctk.CTkFrame(parent, corner_radius=theme.CARD_RADIUS)
        card.pack(fill="x", pady=(0, 10))

        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(12, 0))

        self.search_prompt_label_widget = ctk.CTkLabel(
            header, text=self.loc.t("search_prompt_label"), text_color=theme.TEXT_MUTED,
        )
        self.search_prompt_label_widget.pack(side="left")

        self.word_count_label = ctk.CTkLabel(
            header, text=self.loc.t("char_count", count=0, max=MAX_PROMPT_CHARS), text_color=STATUS_COLOR_NEUTRAL,
        )
        self.word_count_label.pack(side="right")

        self.prompt_box = ctk.CTkTextbox(
            card, height=92, corner_radius=theme.FIELD_RADIUS, fg_color=theme.FIELD,
            border_width=2, border_color=theme.FIELD, wrap="word", font=ctk.CTkFont(size=14),
            undo=True,
        )
        self.prompt_box.pack(fill="x", padx=12, pady=(8, 12))
        self.prompt_box._textbox.bind("<FocusIn>", self._on_prompt_focus_in, add="+")
        self.prompt_box._textbox.bind("<FocusOut>", self._on_prompt_focus_out, add="+")
        self._fix_prompt_cursor()
        self.prompt_box.bind("<KeyRelease>", self.update_char_count)
        # обрізаю текст, який довший за ліміт (вставка, друк)
        self.prompt_box._textbox.bind("<<Modified>>", self._on_prompt_modified, add="+")
        self._bind_clipboard_shortcuts(self.prompt_box)

        # у текстбокса нема підказки, тому кладу зверху підпис, поки поле порожнє
        self.prompt_hint_label = ctk.CTkLabel(
            self.prompt_box, text=self.loc.t("prompt_hint"),
            text_color=theme.TEXT_MUTED, font=ctk.CTkFont(size=14),
        )
        self.prompt_hint_label.bind("<Button-1>", self._focus_prompt)

    # ф-ція кнопки «Почати» або «Зупинити», видима тільки одна з двох
    def _build_submit_row(self, parent):
        self.submit_row = ctk.CTkFrame(parent, fg_color="transparent")
        self.submit_row.pack(fill="x", pady=(0, 10))

        big_font = ctk.CTkFont(size=17, weight="bold")

        self.submit_button = ctk.CTkButton(
            self.submit_row, text=self.loc.t("start_analysis"), height=52,
            corner_radius=16, font=big_font, command=self.start_analysis,
        )
        self.submit_button.pack(fill="x")

        self.stop_button = ctk.CTkButton(
            self.submit_row, text=self.loc.t("stop_analysis"), height=52,
            corner_radius=16, font=big_font,
            fg_color=DANGER_COLOR, hover_color=DANGER_HOVER_COLOR,
            command=self.stop_analysis,
        )
        # не пакую, з'явиться під час аналізу

        # підказка під кнопкою: чого ще не вистачає для старту
        self.submit_hint_label = ctk.CTkLabel(
            parent, text="", anchor="w", font=ctk.CTkFont(size=12), text_color=theme.TEXT_MUTED,
        )
        self.submit_hint_label.pack(fill="x", padx=6, pady=(0, 8))

    # ф-ція картки з типом аналізу
    def _build_mode_card(self, parent):
        card = ctk.CTkFrame(parent, corner_radius=theme.CARD_RADIUS, fg_color=theme.CARD)
        card.pack(fill="x", pady=(0, 10))

        title_row = ctk.CTkFrame(card, fg_color="transparent")
        title_row.pack(fill="x", padx=16, pady=(12, 0))

        self.choose_model_label_widget = ctk.CTkLabel(
            title_row, text=self.loc.t("choose_model_label"), text_color=theme.TEXT_MUTED,
        )
        self.choose_model_label_widget.pack(side="left")

        self.model_info_btn = ctk.CTkButton(
            title_row, text="", image=icons.get_icon("info", 22, theme.TEXT_MUTED),
            width=28, height=28, corner_radius=14, fg_color="transparent",
            hover_color=theme.CHIP_HOVER, command=self._open_model_info_dialog,
        )
        self.model_info_btn.pack(side="left", padx=(6, 0))

        # перемикач: дві половинки в одній темній доріжці
        track = ctk.CTkFrame(card, corner_radius=18, fg_color=theme.FIELD, bg_color=theme.CARD)
        track.pack(fill="x", padx=12, pady=(8, 12))
        track.grid_columnconfigure((0, 1), weight=1, uniform="mode")

        for column, (label_key, mode) in enumerate(MODEL_OPTIONS):
            btn = widgets.ModeButton(
                track, text=self._mode_button_text(label_key, mode), height=68, corner_radius=14,
                bg_color=theme.FIELD,
                fg_color=SEGMENT_OFF_COLOR, hover_color=CHIP_HOVER_COLOR,
                text_color=STATUS_COLOR_NEUTRAL, font=ctk.CTkFont(size=14),
                command=lambda mode=mode: self._select_mode(mode),
            )
            btn.grid(row=0, column=column, sticky="ew", padx=4, pady=4)
            self.model_buttons.append((btn, mode, label_key))

        # бордова кнопка є тільки для режиму «Детально», тут її не пакую
        self.detail_settings_button = widgets.MaroonButton(card, command=self._open_detail_settings)

    # ф-ція тексту на половинці перемикача: назва і маленька підказка під нею
    def _mode_button_text(self, label_key, mode):
        if mode == MODE_FAST:
            hint = self.loc.t("mode_fast_hint", count=FAST_MODE_FRAMES)
        else:
            hint = self.loc.t("mode_detail_hint")
        return self.loc.t(label_key) + "\n" + hint

    # ф-ція статусу і капсули прогресу під картками
    def _build_status_area(self, parent):
        self.status_label = ctk.CTkLabel(
            parent, text="", anchor="w", justify="left",
            wraplength=LEFT_COLUMN_WIDTH - 24, text_color=STATUS_COLOR_NEUTRAL,
            font=ctk.CTkFont(size=13),
        )
        self.status_label.pack(fill="x", padx=6, pady=(0, 4))

        # плашка стану над статусом, спочатку схована
        self.state_badge = ctk.CTkLabel(
            parent, text="", corner_radius=10, height=24,
            font=ctk.CTkFont(size=12, weight="bold"),
        )

        # капсула прогресу, спочатку схована
        self.progress_frame = ctk.CTkFrame(parent, fg_color="transparent")

        self.progress_bar = ctk.CTkProgressBar(
            self.progress_frame, height=10, corner_radius=5, progress_color=PROGRESS_BAR_COLOR,
        )
        self.progress_bar.set(0)
        self.progress_bar.pack(side="left", fill="x", expand=True, padx=(6, 0))

        self.progress_percent_label = ctk.CTkLabel(
            self.progress_frame, text="", width=46, font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.progress_percent_label.pack(side="left", padx=(4, 0))

    # ф-ція правої колонки: чіпи часу, опис, фото і кнопки пдф
    def _build_report_area(self, parent):
        results_frame = ctk.CTkFrame(parent, corner_radius=theme.CARD_RADIUS)
        results_frame.pack(fill="both", expand=True)

        self.report_list = ctk.CTkScrollableFrame(
            results_frame, width=REPORT_LIST_WIDTH, fg_color="transparent",
        )
        self.report_list.pack(side="left", fill="y", padx=(10, 4), pady=10)

        panel = ctk.CTkFrame(results_frame, fg_color="transparent")
        panel.pack(side="left", fill="both", expand=True, padx=(4, 14), pady=14)

        self._build_caption(panel)
        self._build_export_row(panel)

        # контейнер для фото, його розмір потрібен, щоб вписати картинку
        self.photo_container = ctk.CTkFrame(
            panel, corner_radius=16, fg_color=theme.FIELD, border_width=2, border_color=theme.LINE,
        )
        self.photo_container.pack(fill="both", expand=True)
        self.photo_container.bind("<Configure>", self._on_photo_container_resize)

        self._show_list_placeholder()

        self._create_photo_label()

    # ф-ція малює заглушку в порожньому списку, не забути її
    def _show_list_placeholder(self):
        box = ctk.CTkFrame(self.report_list, fg_color="transparent")
        box.pack(fill="x", pady=(60, 0))
        ctk.CTkLabel(
            box, text="", image=icons.get_icon("camera", 40, theme.TEXT_MUTED),
        ).pack()
        self._list_placeholder_label = ctk.CTkLabel(
            box, text=self.loc.t("list_placeholder"), text_color=theme.TEXT_MUTED,
            wraplength=150, justify="center",
        )
        self._list_placeholder_label.pack(pady=(8, 0))

    # ф-ція підпису над фото: час і опис
    def _build_caption(self, panel):
        self._description_wrap = 470

        self.caption_frame = ctk.CTkFrame(panel, fg_color="transparent")
        self.caption_frame.pack(pady=(0, 8), anchor="w", fill="x")
        self.caption_frame.grid_columnconfigure(1, weight=1)

        self.caption_time_label = ctk.CTkLabel(
            self.caption_frame, text="", width=REPORT_TIME_COL_WIDTH + 14,
            height=34, corner_radius=17, fg_color=theme.ACCENT, text_color="#FFFFFF",
            font=self.font_report_time_big, anchor="center", justify="center",
        )
        self.caption_time_label.grid(row=0, column=0, sticky="nw", padx=(0, 8))
        self.caption_time_label.grid_remove()

        self.description_label = ctk.CTkLabel(
            self.caption_frame, text="", wraplength=self._description_wrap, justify="left",
            anchor="w", font=ctk.CTkFont(size=19, weight="bold"),
        )
        self.description_label.grid(row=0, column=1, sticky="nw", pady=(4, 0))

    # ф-ція кнопок експорту в пдф, вони внизу під фото
    def _build_export_row(self, panel):
        export_row = ctk.CTkFrame(panel, fg_color="transparent")
        export_row.pack(side="bottom", fill="x", pady=(10, 0))

        # підказка над кнопками, пакую після рядка кнопок, тоді вона стоїть вище нього
        self.export_hint_label = ctk.CTkLabel(
            panel, text="", anchor="w", justify="left", wraplength=300,
            text_color=STATUS_COLOR_NEUTRAL, font=ctk.CTkFont(size=12),
        )
        self.export_hint_label.pack(side="bottom", fill="x", pady=(8, 0))

        self.export_pdf_button = ctk.CTkButton(
            export_row, text=self.loc.t("export_pdf_button"), width=190, height=44,
            image=icons.get_icon("pdf", 20, "#FFFFFF"), compound="left",
            corner_radius=14, border_width=2, border_color=theme.ACCENT,
            state="disabled", command=self.export_current_pdf,
        )
        self.export_pdf_button.pack(side="left")

        self.export_full_report_button = ctk.CTkButton(
            export_row, text=self.loc.t("export_full_report_button"), width=190, height=44,
            image=icons.get_icon("pdf", 20, theme.TEXT), compound="left",
            corner_radius=14,
            fg_color="transparent", border_width=2, border_color=theme.ACCENT,
            text_color=theme.TEXT, hover_color=theme.CHIP,
            state="disabled", command=self.export_full_report_pdf,
        )
        self.export_full_report_button.pack(side="left", padx=(8, 0))

    # ---------------- стан «є відео / нема відео» ----------------

    # ф-ція оновлює все, що залежить від того, чи обрано відео, не забути її
    def _refresh_video_state(self):
        has_video = bool(self.video_path)
        if has_video:
            name = self._short_file_name(os.path.basename(self.video_path))
            self.file_label.configure(text=name, text_color=theme.TEXT_MUTED, font=self.font_file_name)
            self.check_label.pack(side="right", padx=(0, 14), before=self.file_label)
        else:
            self.file_label.configure(
                text=self.loc.t("no_file_selected"), text_color=theme.WARNING, font=self.font_file_hint,
            )
            self.check_label.pack_forget()
        self._refresh_submit_look(has_video)
        self._update_file_pulse()

    # ф-ція скорочує довгу назву файлу посередині, щоб було видно початок і розширення
    def _short_file_name(self, name):
        if self.font_file_name.measure(name) <= FILE_NAME_MAX_PX:
            return name
        base, ext = os.path.splitext(name)
        tail = base[-3:] + ext
        head = base[:-3]
        while len(head) > 1 and self.font_file_name.measure(head + "…" + tail) > FILE_NAME_MAX_PX:
            head = head[:-1]
        return head + "…" + tail

    # ф-ція ставить текст підказки під фото: що з пдф зараз і чому
    def _refresh_export_hint(self):
        label = getattr(self, "export_hint_label", None)
        if label is None:
            return
        if self._analysis_running:
            key = "export_hint_running"
        elif self.report_buttons:
            key = "export_hint"
        elif self._photo_state == "no_results":
            key = "export_hint_empty"
        else:
            key = "export_hint_none"
        label.configure(text=self.loc.t(key))

    # ф-ція повертає ключ підказки, чого ще не вистачає для старту, або None
    def _missing_hint_key(self):
        if not self.video_path:
            return "hint_need_video"
        if not self.selected_mode:
            return "hint_need_mode"
        if not self.prompt_box.get("1.0", "end-1c").strip():
            return "hint_need_query"
        return None

    # ф-ція ставить підказку під кнопкою старту, під час аналізу вона порожня
    def _refresh_submit_hint(self):
        label = getattr(self, "submit_hint_label", None)
        if label is None:
            return
        key = None
        if not self._analysis_running:
            key = self._missing_hint_key()
        label.configure(text=self.loc.t(key) if key else "")

    # ф-ція перевіряє, чи все готово до старту: відео, режим і запит
    def _ready_to_start(self):
        if not self.video_path:
            return False
        if not self.selected_mode:
            return False
        text = self.prompt_box.get("1.0", "end-1c")
        if len(text) >= MAX_PROMPT_CHARS:
            return False  # 200 і більше, лічильник вже червоний
        return bool(text.strip())

    # ф-ція перевіряє, чи є що очищати
    def _has_something_to_clear(self):
        if self._analysis_running or self.video_path or self.selected_mode:
            return True
        if self._photo_state != "placeholder":
            return True
        return bool(self.prompt_box.get("1.0", "end-1c").strip())

    # ф-ція робить кнопку старту сірою, поки не все готово (вона все одно натискається,
    # тоді статус пояснює чого не вистачає), і вимикає «Очистити все», коли нема що чистити
    # параметр has_video не потрібен, лишив щоб старі виклики не ламались
    def _refresh_submit_look(self, has_video=None):
        self._update_submit_button()
        if self._has_something_to_clear():
            self.clear_button.configure(state="normal")
        else:
            self.clear_button.configure(state="disabled")
        self._refresh_export_hint()
        self._refresh_submit_hint()

    # ф-ція ставить вигляд кнопки старту, колір фону міняється плавно, не забути її
    def _update_submit_button(self):
        ready = self._ready_to_start()
        old_color = self.submit_button.cget("fg_color")
        if ready:
            new_color = theme.ACCENT
            self.submit_button.configure(
                state="normal", hover_color=theme.ACCENT_PRESSED,
                border_width=2, border_color=("#7FB2FF", "#7FB2FF"),
                text_color="#FFFFFF",
            )
        else:
            new_color = theme.INACTIVE
            self.submit_button.configure(
                state="disabled", hover_color=theme.INACTIVE_HOVER,
                text_color=theme.INACTIVE_TEXT, text_color_disabled=theme.INACTIVE_TEXT,
                border_width=2, border_color=theme.LINE,
            )

        was_ready = self._submit_was_ready
        self._submit_was_ready = ready
        if was_ready is None:
            self.submit_button.configure(fg_color=new_color)
        elif was_ready != ready:
            anim.fade_color(self.submit_button, old_color, new_color)

    # ф-ція підсумку на бордовій кнопці, наприклад «Середній · 800»
    def _refresh_detail_summary(self):
        level_key, _, frames, _ = DETAIL_LEVELS[self.detail_level_index]
        summary = self.loc.t(level_key) + " · " + str(frames)
        self.detail_settings_button.set_texts(self.loc.t("settings_button"), summary)

    # ---------------- пульс обводки і трясіння кнопки ----------------

    # ф-ція вмикає або вимикає пульс: дихає тільки поки нема відео і нема аналізу
    def _update_file_pulse(self):
        should_pulse = (not self.video_path) and (not self._analysis_running)
        if should_pulse and not widgets.animations_enabled():
            # без анімацій обводка просто постійно підсвічена, без таймера
            self._stop_file_pulse()
            self.file_button.configure(border_color=theme.RING)
            return
        if should_pulse:
            if self._pulse_job is None:
                self._pulse_step = 0
                self._pulse_tick()
        else:
            self._stop_file_pulse()

    # ф-ція одного кроку пульсу, колір обводки йде туди і назад
    def _pulse_tick(self):
        cycle = 2 * PULSE_STEPS
        phase = self._pulse_step % cycle
        if phase <= PULSE_STEPS:
            t = phase / PULSE_STEPS
        else:
            t = (cycle - phase) / PULSE_STEPS
        t = t * t * (3 - 2 * t)  # плавний початок і кінець
        # поки поверх відкрита панель, кнопки не видно, тому її не перемальовую,
        # і колір, який не змінився, теж
        if not panels.Panel.stack:
            color = widgets.blend_colors(theme.CARD, theme.RING, t)
            if color != getattr(self, "_pulse_last_color", None):
                self._pulse_last_color = color
                self.file_button.configure(border_color=color)
        self._pulse_step += 1
        self._pulse_job = self.after(PULSE_INTERVAL_MS, self._pulse_tick)

    def _stop_file_pulse(self):
        if self._pulse_job is not None:
            self.after_cancel(self._pulse_job)
            self._pulse_job = None
        self._pulse_last_color = None
        self.file_button.configure(border_color=theme.CARD)

    # ф-ція трясе кнопку «Обрати відео», коли відео не обрано
    def _shake_file_button(self):
        if not widgets.animations_enabled():
            return
        self._shake_step(0)

    def _shake_step(self, index):
        if index >= len(SHAKE_OFFSETS):
            return
        self.file_button.place_configure(x=FILE_BUTTON_X + SHAKE_OFFSETS[index])
        self.after(SHAKE_STEP_MS, lambda: self._shake_step(index + 1))

    # ---------------- розмір опису ----------------

    # ф-ція підганяє ширину тексту опису під ширину правої панелі
    def _fit_description_width(self, panel_width):
        wrap = max(200, panel_width - 160)
        if abs(wrap - self._description_wrap) < 4:
            return
        self._description_wrap = wrap
        self.description_label.configure(wraplength=wrap)
        self.export_hint_label.configure(wraplength=wrap)

    # ф-ція вставки з буфера в поле (ентрі або текстбокс), не забути її
    # повертає False, якщо в буфері нема тексту
    def _paste_clipboard_into(self, widget):
        is_entry_like = hasattr(widget, "select_present")

        # на маку текст іноді лежить як UTF8_STRING, тому пробую обидва типи
        clipboard_text = None
        for clip_type in (None, "UTF8_STRING"):
            try:
                clipboard_text = (
                    widget.clipboard_get(type=clip_type) if clip_type
                    else widget.clipboard_get()
                )
                break
            except tk.TclError:
                continue

        if clipboard_text is None:
            return False

        has_selection = widget.select_present() if is_entry_like else bool(widget.tag_ranges("sel"))
        if has_selection:
            widget.delete("sel.first", "sel.last")
        widget.insert("insert", clipboard_text)
        return True

    # ф-ція додає копі, кат, пейст і селект ол для текстових полів
    # тікінтер на маку не завжди має ці комбінації, тому прив'язую самі
    def _bind_clipboard_shortcuts(self, widget):
        is_entry_like = hasattr(widget, "select_present")

        def has_selection():
            if is_entry_like:
                return widget.select_present()
            return bool(widget.tag_ranges("sel"))

        def get_selection():
            if is_entry_like:
                return widget.selection_get()
            return widget.get("sel.first", "sel.last")

        def do_copy(event=None):
            if has_selection():
                widget.clipboard_clear()
                widget.clipboard_append(get_selection())
            return "break"

        def do_cut(event=None):
            if has_selection():
                widget.clipboard_clear()
                widget.clipboard_append(get_selection())
                widget.delete("sel.first", "sel.last")
            return "break"

        def do_paste(event=None):
            self._paste_clipboard_into(widget)
            return "break"

        def do_select_all(event=None):
            if is_entry_like:
                widget.select_range(0, "end")
                widget.icursor("end")
            else:
                widget.tag_add("sel", "1.0", "end-1c")
            return "break"

        # відкат є тільки у великому полі запиту, в маленьких полях тікінтер його не вміє
        def do_undo(event=None):
            if not is_entry_like:
                try:
                    widget.edit_undo()
                except tk.TclError:
                    pass
            return "break"

        # тільки ctrl, бо Command у віндовс це NumLock, через нього літери a і x спрацьовували без ctrl
        # на маку лишаю Command
        modifiers = ["Control"]
        if sys.platform == "darwin":
            modifiers.append("Command")
        for modifier in modifiers:
            widget.bind(f"<{modifier}-c>", do_copy)
            widget.bind(f"<{modifier}-x>", do_cut)
            widget.bind(f"<{modifier}-v>", do_paste)
            widget.bind(f"<{modifier}-a>", do_select_all)
            widget.bind(f"<{modifier}-z>", do_undo)

        # у віндовс з українською розкладкою літери не збігаються з латинськими,
        # тому ловлю комбінації за кодом клавіші
        if sys.platform.startswith("win"):
            win_keycode_actions = {65: do_select_all, 67: do_copy, 86: do_paste, 88: do_cut, 90: do_undo}

            def on_ctrl_keypress(event):
                action = win_keycode_actions.get(event.keycode)
                if action is not None:
                    return action(event)
                return None

            widget.bind("<Control-KeyPress>", on_ctrl_keypress, add="+")

    # ---------- вікна ----------
    # ф-ція створює панель усередині головного вікна замість окремого вікна, не забути її
    # kind: dialog (по центру), drawer (зліва), screen (на все вікно)
    # старі параметри (minsize, resizable, grab, parent) беру в ignored і не використовую
    def _create_modal_dialog(self, title, width, height, *, kind="dialog", header=True,
                             back_text="", animate=True, on_shown=None, **ignored):
        return panels.Panel(
            self, title, kind=kind, back_text=back_text, width=width, height=height,
            header=header, animate=animate, on_shown=on_shown,
        )

    # ф-ція діалогу «Так / Ні», повертає True, якщо натиснули «Так»
    def _ask_yes_no(self, title, message, yes_color=None, yes_hover_color=None, message_color=None):
        dialog = self._create_modal_dialog(title, 400, 200)
        result = {"confirmed": False}

        message_kwargs = {"text_color": message_color} if message_color else {}
        ctk.CTkLabel(
            dialog, text=message, wraplength=340, justify="left", **message_kwargs
        ).pack(padx=24, pady=(20, 16))

        button_row = ctk.CTkFrame(dialog, fg_color="transparent")
        button_row.pack(pady=(0, 20))

        def on_no():
            result["confirmed"] = False
            dialog.close()

        def on_yes():
            result["confirmed"] = True
            dialog.close()

        ctk.CTkButton(
            button_row, text=self.loc.t("dialog_no"), width=100,
            fg_color="transparent", border_width=1, text_color=theme.TEXT,
            command=on_no,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            button_row, text=self.loc.t("dialog_yes"), width=100,
            fg_color=yes_color or DANGER_COLOR, hover_color=yes_hover_color or DANGER_HOVER_COLOR,
            command=on_yes,
        ).pack(side="left")

        # хрестик, Escape і клік по темному фону рахуються як «Ні»
        dialog.protocol("WM_DELETE_WINDOW", on_no)
        dialog.fit_height(420)

        self.wait_window(dialog)
        return result["confirmed"]

    # ф-ція створює лейбл для фото з нуля, не забути її
    # старий лейбл не чищу через configure(image=None): кастомтікінтер
    # після цього іноді ламається
    def _create_photo_label(self):
        self.photo_label = ctk.CTkLabel(
            self.photo_container, text=self.loc.t("photo_placeholder"), text_color=theme.TEXT_MUTED,
            image=icons.get_icon("camera", 48, theme.TEXT_MUTED), compound="top",
            font=ctk.CTkFont(size=15),
        )
        self.photo_label.pack(fill="both", expand=True, padx=PHOTO_PADDING, pady=PHOTO_PADDING)
        self.photo_label.bind("<Button-1>", self.toggle_lightbox)

    # ф-ція прибирає фото і підпис, повертає заглушку
    def _reset_photo_area(self):
        self._cancel_photo_fade()
        self.current_pil_image = None
        self.photo_label.destroy()
        self._create_photo_label()
        self._photo_state = "placeholder"
        self._set_caption("", "")
        self.export_pdf_button.configure(state="disabled")
        self.export_full_report_button.configure(state="disabled")

    # ---------------- тема і мова ----------------

    def _select_theme(self, theme_key):
        # та сама тема, нічого перемальовувати не треба
        if theme_key == self.settings["theme"]:
            return
        self.settings["theme"] = theme_key
        save_settings(self.settings)

        for btn, key, _ in self.theme_buttons:
            is_selected = key == theme_key
            btn.configure(
                fg_color=BUTTON_COLOR_SELECTED if is_selected else MODEL_NEUTRAL_COLOR,
                hover_color=REPORT_ROW_HOVER_COLOR if is_selected else CHIP_HOVER_COLOR,
                text_color=TEXT_COLOR_SELECTED if is_selected else TEXT_COLOR_NEUTRAL,
            )

        # спочатку малюю натиснуту кнопку, а важку перемальовку роблю окремим кроком
        self.update_idletasks()
        self.after(20, lambda: self._apply_theme_mode(theme_key))

    # ф-ція міняє тему, її кличе _select_theme, не забути її
    # панелі ховаю ДО зміни теми, щоб був один мигок, а не два (раніше було: фриз, потім ще мигок)
    def _apply_theme_mode(self, theme_key):
        start = time.perf_counter()
        # поки міняю тему, меню не перемальовую по Configure, це була друга важка перемальовка
        self._skip_menu_redraw_until = time.time() + 0.8
        # ховаю лише панелі, стара підкладка лишається і закриває вікно, тому мигання нема
        stack = panels.hide_panels_only()
        ctk.set_appearance_mode(THEME_MODES[theme_key])
        self._fix_prompt_cursor()
        # даю вікну домалюватись під підкладкою, вона ще стара і її не видно
        self.update_idletasks()
        middle = time.perf_counter()
        # тепер ховаю стару підкладку, знімок фону і повернення панелей вже в новій темі
        panels.hide_scrims(stack)
        panels.restore_all_later(stack)
        logging.info("перемикання теми: віджети %.0f мс", (middle - start) * 1000)

    def _select_language(self, lang_code):
        if lang_code == self.loc.language:
            return
        self.loc.set_language(lang_code)
        self.settings["language"] = lang_code
        save_settings(self.settings)

        for btn, code in self.language_buttons:
            is_selected = code == lang_code
            btn.configure(
                fg_color=BUTTON_COLOR_SELECTED if is_selected else MODEL_NEUTRAL_COLOR,
                hover_color=REPORT_ROW_HOVER_COLOR if is_selected else CHIP_HOVER_COLOR,
                text_color=TEXT_COLOR_SELECTED if is_selected else TEXT_COLOR_NEUTRAL,
            )

        self._apply_language()

    # ф-ція перевіряє, чи обрано тип ключа, вшитий ключ безкоштовний, тому вибір не потрібен
    def _has_api_tier(self):
        if not config.is_using_custom_key() and config.has_embedded_key():
            return True
        return self.settings.get("api_tier") in VALID_API_TIERS

    # ф-ція типу ключа, з яким працюю, вшитий ключ = безкоштовний
    def _effective_api_tier(self):
        if not config.is_using_custom_key():
            return "free"
        return self.settings.get("api_tier") or "free"

    def _select_api_tier(self, tier_key):
        if tier_key not in VALID_API_TIERS:
            return
        if tier_key == self.settings.get("api_tier"):
            return
        self.settings["api_tier"] = tier_key
        save_settings(self.settings)
        for btn, key in self.api_tier_buttons:
            is_selected = key == tier_key
            btn.configure(
                fg_color=BUTTON_COLOR_SELECTED if is_selected else MODEL_NEUTRAL_COLOR,
                hover_color=REPORT_ROW_HOVER_COLOR if is_selected else CHIP_HOVER_COLOR,
                text_color=TEXT_COLOR_SELECTED if is_selected else TEXT_COLOR_NEUTRAL,
            )
        if self._menu_tier_hint is not None:
            self._menu_tier_hint.configure(text="")
        if self._status_key == "status_choose_api_tier":
            self._set_status(None)

    # ф-ція перемальовує всі написи поточною мовою, не забути її
    def _apply_language(self):
        self.title(self.loc.t("window_title"))


        self.file_button.configure(text=self.loc.t("choose_video"))
        self._refresh_video_state()
        self.clear_button.configure(text=self.loc.t("clear_short"))

        self.search_prompt_label_widget.configure(text=self.loc.t("search_prompt_label"))
        self.update_char_count()

        self.submit_button.configure(text=self.loc.t("start_analysis"))
        self.stop_button.configure(text=self.loc.t("stop_analysis"))
        self.choose_model_label_widget.configure(text=self.loc.t("choose_model_label"))

        self.prompt_hint_label.configure(text=self.loc.t("prompt_hint"))
        for btn, mode, label_key in self.model_buttons:
            btn.configure(text=self._mode_button_text(label_key, mode))
        self._refresh_detail_summary()

        self.export_pdf_button.configure(text=self.loc.t("export_pdf_button"))
        self.export_full_report_button.configure(text=self.loc.t("export_full_report_button"))


        # відкрите меню
        if self._menu_dialog is not None and self._menu_dialog.winfo_exists():
            self._menu_dialog.title(self.loc.t("menu_title"))
            self._menu_title_label.configure(text=self.loc.t("menu_title"))
            self._menu_theme_label.configure(text=self.loc.t("theme_label"))
            for btn, _, text_key in self.theme_buttons:
                btn.configure(text=self.loc.t(text_key))
            self._menu_lang_label.configure(text=self.loc.t("language_label"))
            self._menu_anim_label.configure(text=self.loc.t("animations_label"))
            self._menu_anim_hint.configure(text=self.loc.t("animations_hint"))
            self._menu_tier_label.configure(text=self.loc.t("api_tier_label"))
            for (btn, _tier_key), (_, text_key) in zip(self.api_tier_buttons, API_TIER_OPTIONS):
                btn.configure(text=self.loc.t(text_key))
            self._menu_tier_hint.configure(
                text="" if self._has_api_tier() else self.loc.t("api_tier_required_hint")
            )
            self._menu_history_btn.configure(text=self.loc.t("view_history_button"))
            self._menu_about_btn.configure(text=self.loc.t("menu_about_button"))
            self._menu_exit_btn.configure(text=self.loc.t("menu_exit_button"))
            self._menu_reset_key_btn.configure(text=self._key_button_text())
            self._menu_wipe_btn.configure(text=self.loc.t("wipe_all_button"))

        # відкрита історія сесій
        if self._history_window is not None and self._history_window.winfo_exists():
            self._history_window.title(self.loc.t("history_sessions_title"))
            self._history_window.set_back_text(self.loc.t("back_button"))
            self._history_delete_btn.configure(text=self.loc.t("history_delete_button"))
            if self._history_select_all_chk is not None:
                self._history_select_all_chk.configure(text=self.loc.t("history_select_all"))
            self._history_rebuild_rows()

        # права частина історії (кадри або заглушка)
        if self._history_window is not None and self._history_window.winfo_exists():
            self._render_history_detail()

        if self._about_dialog is not None and self._about_dialog.winfo_exists():
            self._about_dialog.title(self.loc.t("about_title"))
            self._render_about_content()

        if self._detail_dialog is not None and self._detail_dialog.winfo_exists():
            self._detail_dialog.title(self.loc.t("settings_title"))
            self._detail_title_label.configure(text=self.loc.t("settings_title"))
            self._detail_info_btn.configure(text=self.loc.t("settings_info_button"))
            level_key, _, frames, _ = DETAIL_LEVELS[self.detail_level_index]
            self._detail_level_label.configure(text=self.loc.t(level_key))
            self._detail_frames_label.configure(text=self.loc.t("detail_level_frames_hint", count=frames))
            for caption, level_key in self._detail_caption_labels:
                caption.configure(text=self.loc.t(level_key))
            self._detail_remember_checkbox.configure(text=self.loc.t("remember_detail_level"))

        if self._detail_info_dialog is not None and self._detail_info_dialog.winfo_exists():
            self._detail_info_dialog.title(self.loc.t("detail_info_title"))
            self._detail_info_body_label.configure(text=self.loc.t("detail_info_body"))

        if self._model_info_dialog is not None and self._model_info_dialog.winfo_exists():
            self._model_info_dialog.title(self.loc.t("model_info_title"))
            self._model_info_body_label.configure(text=self.loc.t("model_info_body"))

        # заглушку або «нічого не знайдено» перемальовую, реальний опис від джемині не чіпаю
        if self._photo_state == "placeholder":
            self.photo_label.configure(text=self.loc.t("photo_placeholder"))
        elif self._photo_state == "no_results":
            self.photo_label.configure(text=self.loc.t("nothing_found_photo"))
            self._set_caption("", self.loc.t("nothing_found_description", query=self._last_prompt_text))

        placeholder_label = getattr(self, "_list_placeholder_label", None)
        if placeholder_label is not None and placeholder_label.winfo_exists():
            placeholder_label.configure(text=self.loc.t("list_placeholder"))

        if self._no_results_label is not None:
            self._no_results_label.configure(text=self.loc.t("nothing_found_list"))

        if self._status_key:
            self.status_label.configure(
                text=self.loc.t(self._status_key, **self._status_kwargs), text_color=self._status_color
            )
        self._refresh_state_badge()

    # ---------------- меню ----------------

    # ф-ція меню з темою, мовою, типом ключа, історією та іншим, не забути її
    def _open_menu(self, parent=None, on_shown=None):
        if self._menu_dialog is not None and self._menu_dialog.winfo_exists():
            self._menu_dialog.lift()
            return

        dialog = self._create_modal_dialog(
            self.loc.t("menu_title"), 340, 600, kind="drawer", on_shown=on_shown,
        )
        self._menu_dialog = dialog

        def on_menu_close():
            dialog.destroy()
            self._menu_dialog = None

        dialog.protocol("WM_DELETE_WINDOW", on_menu_close)

        # заголовок меню тепер у шапці панелі
        self._menu_title_label = dialog.title_label

        # низ пакую першим, щоб він завжди лишався внизу
        self._build_menu_bottom(dialog)
        self._build_menu_settings(dialog)
        self._build_menu_links(dialog)

        # перший раз після розкладки, другий коли панель уже виїхала, третій про всяк випадок
        dialog.after(80, lambda: self._redraw_menu(dialog))
        dialog.after(400, lambda: self._redraw_menu(dialog))
        dialog.after(800, lambda: self._redraw_menu(dialog))

        # якщо розмір змінився (масштаб, вікно), малюю кути наново, з невеликою затримкою
        redraw_job = {"id": None}

        def on_menu_configure(event=None):
            # під час зміни теми цей виклик зайвий, віджети вже перемальовані
            if time.time() < getattr(self, "_skip_menu_redraw_until", 0):
                return
            if redraw_job["id"] is not None:
                try:
                    dialog.after_cancel(redraw_job["id"])
                except Exception:  # noqa: BLE001
                    pass
            redraw_job["id"] = dialog.after(60, lambda: self._redraw_menu(dialog))

        dialog.bind("<Configure>", on_menu_configure, add="+")

    # ф-ція перемальовує скруглені віджети меню, щоб не лишалось кутів, що стирчать, не забути її
    def _redraw_menu(self, dialog):
        try:
            if not dialog.winfo_exists():
                return
            dialog.update_idletasks()
            # кути карток (історія, анімації, видалення) фарбую наново перед кожною перемальовкою
            for child in dialog.winfo_children():
                if isinstance(child, ctk.CTkFrame) and child.cget("corner_radius") == 16:
                    self._menu_fix_corners(child)
            self._redraw_children(dialog)
        except tk.TclError:
            pass

    # ф-ція проходить по всіх вкладених віджетах і малює рамки наново
    def _redraw_children(self, parent):
        for child in parent.winfo_children():
            try:
                if isinstance(child, ctk.CTkFrame):
                    ctk.CTkFrame.configure(child, require_redraw=True)
                elif isinstance(child, ctk.CTkButton):
                    ctk.CTkButton.configure(child, require_redraw=True)
            except Exception:  # noqa: BLE001
                pass
            self._redraw_children(child)

    # ф-ція явно заливає кути скругленого віджета кольором панелі, щоб не лишалось світлих куточків
    def _menu_fix_corners(self, widget):
        try:
            widget.configure(background_corner_colors=(theme.CARD, theme.CARD, theme.CARD, theme.CARD))
        except (ValueError, TypeError, tk.TclError):
            pass

    # ф-ція підпису групи в меню (Тема, Мова), маленький і сірий, не забути її
    def _menu_group_label(self, parent, text_key):
        label = ctk.CTkLabel(
            parent, text=self.loc.t(text_key), anchor="w",
            text_color=theme.TEXT_MUTED, font=ctk.CTkFont(size=12),
        )
        label.pack(padx=22, pady=(16, 6), fill="x")
        return label

    # ф-ція доріжки для перемикача, така ж, як у «Тип аналізу» на головному екрані
    def _menu_make_track(self, parent, count):
        # доріжка прозора, щоб не було темного фону за кнопками
        track = ctk.CTkFrame(parent, corner_radius=18, fg_color="transparent")
        track.pack(padx=20, fill="x")
        track.grid_columnconfigure(tuple(range(count)), weight=1, uniform="segment")
        return track

    # ф-ція однієї половинки перемикача
    def _menu_make_segment(self, track, column, text, is_selected, command):
        btn = ctk.CTkButton(
            track, text=text, width=60, height=36, corner_radius=14,
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=BUTTON_COLOR_SELECTED if is_selected else MODEL_NEUTRAL_COLOR,
            hover_color=REPORT_ROW_HOVER_COLOR if is_selected else CHIP_HOVER_COLOR,
            text_color=TEXT_COLOR_SELECTED if is_selected else TEXT_COLOR_NEUTRAL,
            command=command,
        )
        btn.grid(row=0, column=column, sticky="ew", padx=3, pady=3)
        return btn

    # ф-ція налаштувань зверху: тема, мова і тип ключа
    def _build_menu_settings(self, dialog):
        self.theme_buttons = []
        self.language_buttons = []
        self.api_tier_buttons = []

        self._menu_theme_label = self._menu_group_label(dialog, "theme_label")
        track = self._menu_make_track(dialog, len(THEME_OPTIONS))
        for column, (theme_key, text_key) in enumerate(THEME_OPTIONS):
            btn = self._menu_make_segment(
                track, column, self.loc.t(text_key), theme_key == self.settings["theme"],
                lambda theme_key=theme_key: self._select_theme(theme_key),
            )
            self.theme_buttons.append((btn, theme_key, text_key))

        self._menu_lang_label = self._menu_group_label(dialog, "language_label")
        track = self._menu_make_track(dialog, len(LANGUAGE_OPTIONS))
        for column, (lang_code, label) in enumerate(LANGUAGE_OPTIONS):
            btn = self._menu_make_segment(
                track, column, label, lang_code == self.loc.language,
                lambda lang_code=lang_code: self._select_language(lang_code),
            )
            self.language_buttons.append((btn, lang_code))

        self._build_menu_tier(dialog)

    # ф-ція вмикає або вимикає анімації, на слабких комп'ютерах вони можуть пригальмовувати
    def _on_animations_switch(self):
        enabled = bool(self._menu_anim_switch.get())
        self.settings["animations"] = enabled
        save_settings(self.settings)
        widgets.set_animations_enabled(enabled)
        # перезапускаю або зупиняю пульс обводки
        self._update_file_pulse()

    # клік по тексту картки теж перемикає
    def _toggle_animations_by_click(self, event=None):
        self._menu_anim_switch.toggle()
        self._on_animations_switch()

    # ф-ція типу ключа, показую тільки для власного ключа
    def _build_menu_tier(self, dialog):
        block = ctk.CTkFrame(dialog, fg_color="transparent")
        if config.is_using_custom_key() or not config.has_embedded_key():
            block.pack(fill="x")

        self._menu_tier_label = self._menu_group_label(block, "api_tier_label")
        track = self._menu_make_track(block, len(API_TIER_OPTIONS))
        current_tier = self.settings.get("api_tier")
        for column, (tier_key, text_key) in enumerate(API_TIER_OPTIONS):
            btn = self._menu_make_segment(
                track, column, self.loc.t(text_key), tier_key == current_tier,
                lambda tier_key=tier_key: self._select_api_tier(tier_key),
            )
            self.api_tier_buttons.append((btn, tier_key))

        # червона підказка, поки тип не обрано
        self._menu_tier_hint = ctk.CTkLabel(
            block,
            text="" if self._has_api_tier() else self.loc.t("api_tier_required_hint"),
            text_color=STATUS_COLOR_ERROR, anchor="w", font=ctk.CTkFont(size=12),
        )
        self._menu_tier_hint.pack(padx=22, pady=(4, 0), fill="x")

    # ф-ція відступів рядків у картці: кути рядків не мають виходити за скруглення картки,
    # інакше біля країв видно світлі квадратики (це і були ті кути)
    def _menu_pad_card_rows(self, card):
        rows = [child for child in card.winfo_children() if isinstance(child, widgets.MenuRow)]
        for index, row in enumerate(rows):
            top = 8 if index == 0 else 2
            bottom = 8 if index == len(rows) - 1 else 2
            row.pack_configure(padx=8, pady=(top, bottom))

    # ф-ція одного рядка в картці меню, не забути її
    def _menu_add_row(self, card, text, command, danger=False, show_arrow=True):
        row = widgets.MenuRow(card, text=text, command=command, danger=danger, show_arrow=show_arrow)
        row.pack(fill="x", padx=4, pady=3)
        return row

    # ф-ція картки з посиланнями: історія, про застосунок, ключ
    def _build_menu_links(self, dialog):
        self._build_menu_animations(dialog)
        card = ctk.CTkFrame(dialog, corner_radius=16, fg_color=theme.CHIP, bg_color=theme.CARD)
        card.pack(padx=20, pady=(22, 0), fill="x")
        self._menu_fix_corners(card)
        self._menu_history_btn = self._menu_add_row(
            card, self.loc.t("view_history_button"), self._open_history_window,
        )
        self._menu_about_btn = self._menu_add_row(
            card, self.loc.t("menu_about_button"), self._open_about_dialog,
        )
        self._menu_reset_key_btn = self._menu_add_row(
            card, self._key_button_text(), self._on_key_button,
        )
        self._menu_pad_card_rows(card)

    # ф-ція картки з перемикачем анімацій: зліва назва і підказка, справа Switch
    def _build_menu_animations(self, dialog):
        card = ctk.CTkFrame(dialog, corner_radius=16, fg_color=theme.CHIP, bg_color=theme.CARD)
        card.pack(padx=20, pady=(22, 0), fill="x")
        self._menu_fix_corners(card)

        texts = ctk.CTkFrame(card, fg_color="transparent")
        texts.pack(side="left", padx=(16, 0), pady=10)
        self._menu_anim_label = ctk.CTkLabel(
            texts, text=self.loc.t("animations_label"), anchor="w",
            text_color=theme.TEXT, font=ctk.CTkFont(size=14),
        )
        self._menu_anim_label.pack(anchor="w")
        self._menu_anim_hint = ctk.CTkLabel(
            texts, text=self.loc.t("animations_hint"), anchor="w",
            text_color=theme.TEXT_MUTED, font=ctk.CTkFont(size=11),
        )
        self._menu_anim_hint.pack(anchor="w")

        self._menu_anim_switch = widgets.ToggleSwitch(
            card, value=self.settings.get("animations", True),
            command=self._on_animations_switch,
        )
        self._menu_anim_switch.pack(side="right", padx=(8, 16))

        for part in (card, texts, self._menu_anim_label, self._menu_anim_hint):
            part.bind("<Button-1>", self._toggle_animations_by_click)

    # ф-ція низу меню: видалення даних, вихід і підпис автора
    # повне видалення даних потрібне, бо мак і віндовс не видаляють теку даних разом із програмою
    def _build_menu_bottom(self, dialog):
        footer = ctk.CTkLabel(
            dialog, text=self.loc.t("window_title") + "  ·  © 2026 Тимур Каленик",
            text_color=theme.TEXT_MUTED, font=ctk.CTkFont(size=11),
        )
        footer.pack(side="bottom", pady=(0, 14))

        card = ctk.CTkFrame(dialog, corner_radius=16, fg_color=theme.CHIP, bg_color=theme.CARD)
        card.pack(side="bottom", padx=20, pady=(0, 12), fill="x")
        self._menu_fix_corners(card)
        self._menu_wipe_btn = self._menu_add_row(
            card, self.loc.t("wipe_all_button"), self._confirm_wipe_all_data,
            danger=True, show_arrow=False,
        )
        self._menu_exit_btn = self._menu_add_row(
            card, self.loc.t("menu_exit_button"), self._confirm_exit, show_arrow=False,
        )
        self._menu_pad_card_rows(card)

    def _confirm_exit(self):
        key = "exit_confirm_running" if self._analysis_running else "exit_confirm"
        if not self._ask_yes_no(
            self.loc.t("exit_title"), self.loc.t(key),
            yes_color=BUTTON_COLOR, yes_hover_color=REPORT_ROW_HOVER_COLOR,
        ):
            return
        self._on_close_window()

    def _confirm_reset_all(self):
        if not self._ask_yes_no(self.loc.t("clear_all_title"), self.loc.t("clear_all_confirm")):
            return
        self.reset_all()

    def _confirm_wipe_all_data(self):
        if not self._ask_yes_no(self.loc.t("wipe_all_title"), self.loc.t("wipe_all_confirm")):
            return
        self._wipe_on_exit = True
        self._on_close_window()

    # ф-ція викликається після закриття вікна, видаляє дані користувача
    def _wipe_data_now(self):
        logging.shutdown()
        if app_paths.wipe_user_data():
            return
        # під час розробки видаляю тільки ключ і налаштування
        config.clear_api_key()
        try:
            os.remove(SETTINGS_PATH)
        except OSError:
            pass

    # ф-ція тексту кнопки ключа в меню
    def _key_button_text(self):
        if not config.has_embedded_key():
            return self.loc.t("reset_api_key_button")
        if config.is_using_custom_key():
            return self.loc.t("default_key_button")
        return self.loc.t("own_key_button")

    def _on_key_button(self):
        if not config.has_embedded_key():
            self._confirm_reset_api_key()
            return
        if config.is_using_custom_key():
            self._confirm_default_key()
            return
        # зараз стандартний ключ, даю ввести свій, меню не чіпаю, воно лишається під вікном
        self._open_api_key_dialog(is_first_setup=False)

    # ф-ція видаляє власний ключ, далі працює вшитий
    def _confirm_default_key(self):
        confirmed = self._ask_yes_no(
            self.loc.t("default_key_title"),
            self.loc.t("default_key_confirm"),
            yes_color=BUTTON_COLOR, yes_hover_color=REPORT_ROW_HOVER_COLOR,
        )
        if not confirmed:
            return
        config.clear_api_key()
        if self._menu_dialog is not None and self._menu_dialog.winfo_exists():
            self._menu_dialog.destroy()
        self._menu_dialog = None
        self._set_status("status_default_key_restored")

    def _confirm_reset_api_key(self):
        confirmed = self._ask_yes_no(
            self.loc.t("reset_api_key_title"),
            self.loc.t("reset_api_key_confirm"),
        )
        if not confirmed:
            return

        config.clear_api_key()

        if self._menu_dialog is not None and self._menu_dialog.winfo_exists():
            self._menu_dialog.destroy()
        self._menu_dialog = None

        # скидаю поточну сесію, історія лишається
        self.reset_all()
        self._open_api_key_dialog(is_first_setup=True)

    # ф-ція вікна «Про застосунок», короткі кроки і поради
    def _open_about_dialog(self):
        if self._about_dialog is not None and self._about_dialog.winfo_exists():
            self._about_dialog.lift()
            return

        dialog = self._create_modal_dialog(self.loc.t("about_title"), 480, 600, header=False)
        self._about_dialog = dialog

        def on_close():
            dialog.destroy()
            self._about_dialog = None

        dialog.protocol("WM_DELETE_WINDOW", on_close)

        close_btn = ctk.CTkButton(dialog, text=self.loc.t("dialog_understood"), command=on_close)
        close_btn.pack(side="bottom", pady=(0, 20))
        self._about_content = ctk.CTkFrame(dialog, fg_color="transparent")
        self._about_content.pack(fill="both", expand=True, padx=26, pady=(22, 10))
        self._render_about_content()

        dialog.fit_height(max(self.winfo_height() - 60, 400))

    # ф-ція малює вміст вікна «Про застосунок» заново (треба при зміні мови)
    def _render_about_content(self):
        frame = self._about_content
        for widget in frame.winfo_children():
            widget.destroy()

        t = self.loc.t
        bold = ctk.CTkFont(weight="bold")

        def divider():
            ctk.CTkFrame(frame, fg_color=theme.LINE, height=1).pack(fill="x", pady=14)

        ctk.CTkLabel(
            frame, text=t("window_title"), anchor="w",
            font=ctk.CTkFont(size=24, weight="bold"),
        ).pack(fill="x")
        ctk.CTkLabel(
            frame, text=t("about_subtitle"), anchor="w", justify="left",
            wraplength=420, text_color=STATUS_COLOR_NEUTRAL,
        ).pack(fill="x", pady=(4, 0))
        divider()

        ctk.CTkLabel(
            frame, text=t("about_steps_title"), anchor="w",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(fill="x", pady=(0, 10))

        for number in range(1, 6):
            row = ctk.CTkFrame(frame, fg_color="transparent")
            row.pack(fill="x", pady=(0, 10))
            ctk.CTkLabel(
                row, text=str(number), width=26, height=26, corner_radius=13,
                fg_color=BUTTON_COLOR, text_color=TEXT_COLOR_SELECTED, font=bold,
            ).pack(side="left", anchor="n", padx=(0, 12))
            column = ctk.CTkFrame(row, fg_color="transparent")
            column.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(
                column, text=t(f"about_step_{number}_title"), anchor="w", font=bold,
            ).pack(fill="x")
            ctk.CTkLabel(
                column, text=t(f"about_step_{number}_text"), anchor="w", justify="left",
                wraplength=375, text_color=STATUS_COLOR_NEUTRAL,
            ).pack(fill="x")
        divider()

        ctk.CTkLabel(
            frame, text=t("about_tips_title"), anchor="w",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(fill="x", pady=(0, 8))
        for number in range(1, 4):
            ctk.CTkLabel(
                frame, text="\u2022  " + t(f"about_tip_{number}"), anchor="w",
                justify="left", wraplength=420,
            ).pack(fill="x", pady=(0, 4))

        ctk.CTkLabel(
            frame, text=t("about_credit"), anchor="w", justify="left",
            wraplength=420, text_color=STATUS_COLOR_NEUTRAL,
            font=ctk.CTkFont(size=11),
        ).pack(fill="x", side="bottom")

    # ---------------- налаштування деталізації ----------------

    # ф-ція вікна зі слайдером рівня деталізації (для режиму «Детально»)
    def _open_detail_settings(self):
        if self._detail_dialog is not None and self._detail_dialog.winfo_exists():
            self._detail_dialog.lift()
            return

        dialog = self._create_modal_dialog(self.loc.t("settings_title"), 480, 340, header=False)
        self._detail_dialog = dialog

        def on_close():
            dialog.destroy()
            self._detail_dialog = None

        dialog.protocol("WM_DELETE_WINDOW", on_close)

        title_row = ctk.CTkFrame(dialog, fg_color="transparent")
        title_row.pack(padx=20, pady=(20, 0), fill="x")

        self._detail_title_label = ctk.CTkLabel(
            title_row, text=self.loc.t("settings_title"),
            font=ctk.CTkFont(size=16, weight="bold"), anchor="w",
        )
        self._detail_title_label.pack(side="left")

        self._detail_info_btn = ctk.CTkButton(
            title_row, text=self.loc.t("settings_info_button"), width=28, height=28,
            corner_radius=14, fg_color="transparent",
            hover_color=theme.CHIP_HOVER,
            text_color=theme.TEXT_MUTED,
            font=ctk.CTkFont(size=16),
            command=self._open_detail_info_dialog,
        )
        self._detail_info_btn.pack(side="left", padx=(6, 0), pady=(3, 0))

        # хрестик у правому верхньому куті, кладу через place, щоб не зсувати вміст
        self._detail_close_btn = ctk.CTkButton(
            dialog, text="", image=icons.get_icon("close", 20, theme.TEXT_MUTED),
            width=34, height=34, corner_radius=12,
            fg_color="transparent", hover_color=theme.CHIP_HOVER,
            command=on_close,
        )
        self._detail_close_btn.place(relx=1.0, x=-14, y=12, anchor="ne")

        label_key, _, frames, _ = DETAIL_LEVELS[self.detail_level_index]
        self._detail_level_label = ctk.CTkLabel(
            dialog, text=self.loc.t(label_key), font=ctk.CTkFont(size=26, weight="bold"),
        )
        self._detail_level_label.pack(padx=20, pady=(20, 0))

        self._detail_frames_label = ctk.CTkLabel(
            dialog, text=self.loc.t("detail_level_frames_hint", count=frames), text_color=STATUS_COLOR_NEUTRAL,
        )
        self._detail_frames_label.pack(padx=20, pady=(2, 12))

        def on_slider_move(value):
            index = round(value)
            self.detail_level_index = index
            self._refresh_detail_summary()
            level_key, _, level_frames, _ = DETAIL_LEVELS[index]
            self._detail_level_label.configure(text=self.loc.t(level_key))
            self._detail_frames_label.configure(text=self.loc.t("detail_level_frames_hint", count=level_frames))
            # зберігаю рівень, тільки якщо стоїть галочка «Запам'ятати»
            if self.remember_detail_level:
                self.settings["detail_level_index"] = index
                save_settings(self.settings)

        self._detail_slider = ctk.CTkSlider(
            dialog, from_=0, to=len(DETAIL_LEVELS) - 1,
            number_of_steps=len(DETAIL_LEVELS) - 1,
            command=on_slider_move,
            fg_color=MODEL_NEUTRAL_COLOR,
            progress_color=BUTTON_COLOR_SELECTED,
            button_color=BUTTON_COLOR_SELECTED,
            button_hover_color=BUTTON_COLOR_SELECTED,
        )
        self._detail_slider.set(self.detail_level_index)
        self._detail_slider.pack(padx=34, pady=(0, 4), fill="x")

        # підписи під слайдером, ставлю їх у ті самі точки, де стоять кружки
        captions_row = ctk.CTkFrame(dialog, fg_color="transparent", height=18)
        captions_row.pack(padx=34, pady=(0, 0), fill="x")
        self._detail_caption_labels = []
        last_index = len(DETAIL_LEVELS) - 1
        for i, (level_key, _, _, _) in enumerate(DETAIL_LEVELS):
            relx = i / last_index
            anchor = "w" if i == 0 else "e" if i == last_index else "center"
            caption = ctk.CTkLabel(
                captions_row, text=self.loc.t(level_key),
                font=ctk.CTkFont(size=10), text_color=STATUS_COLOR_NEUTRAL,
            )
            caption.place(relx=relx, rely=0.5, anchor=anchor)
            self._detail_caption_labels.append((caption, level_key))

        self._detail_remember_var = tk.BooleanVar(value=self.remember_detail_level)

        def on_remember_toggle():
            self.remember_detail_level = self._detail_remember_var.get()
            self.settings["remember_detail_level"] = self.remember_detail_level
            if self.remember_detail_level:
                self.settings["detail_level_index"] = self.detail_level_index
            save_settings(self.settings)

        self._detail_remember_checkbox = ctk.CTkCheckBox(
            dialog, text=self.loc.t("remember_detail_level"),
            variable=self._detail_remember_var, command=on_remember_toggle,
        )
        self._detail_remember_checkbox.pack(padx=20, pady=(16, 20), anchor="w")

    # ф-ція вікна з поясненням режиму «Детально»
    def _open_detail_info_dialog(self):
        if self._detail_info_dialog is not None and self._detail_info_dialog.winfo_exists():
            self._detail_info_dialog.lift()
            return

        # вікно відкривається поверх «Налаштувань», тому повертаю фокус назад
        previous_grab = self.grab_current()

        dialog = self._create_modal_dialog(self.loc.t("detail_info_title"), 400, 320)
        self._detail_info_dialog = dialog

        def on_close():
            dialog.destroy()
            self._detail_info_dialog = None
            if previous_grab is not None and previous_grab.winfo_exists():
                previous_grab.grab_set()

        dialog.protocol("WM_DELETE_WINDOW", on_close)

        self._detail_info_body_label = ctk.CTkLabel(
            dialog, text=self.loc.t("detail_info_body"),
            wraplength=360, justify="left", anchor="nw",
        )
        self._detail_info_body_label.pack(padx=20, pady=20, fill="both", expand=True)

        ctk.CTkButton(dialog, text=self.loc.t("dialog_understood"), command=on_close).pack(pady=(0, 20))
        dialog.fit_height(520)

    # ф-ція вікна з поясненням «Швидкий» і «Детально»
    def _open_model_info_dialog(self):
        if self._model_info_dialog is not None and self._model_info_dialog.winfo_exists():
            self._model_info_dialog.lift()
            return

        previous_grab = self.grab_current()

        dialog = self._create_modal_dialog(self.loc.t("model_info_title"), 420, 360)
        self._model_info_dialog = dialog

        def on_close():
            dialog.destroy()
            self._model_info_dialog = None
            if previous_grab is not None and previous_grab.winfo_exists():
                previous_grab.grab_set()

        dialog.protocol("WM_DELETE_WINDOW", on_close)

        self._model_info_body_label = ctk.CTkLabel(
            dialog, text=self.loc.t("model_info_body"),
            wraplength=380, justify="left", anchor="nw",
        )
        self._model_info_body_label.pack(padx=20, pady=20, fill="both", expand=True)

        ctk.CTkButton(dialog, text=self.loc.t("dialog_understood"), command=on_close).pack(pady=(0, 20))
        dialog.fit_height(520)

    # ---------------- ЕйПіАй-ключ ----------------

    # ф-ція вікна введення ключа джемині, не забути її
    # при першому запуску ключ потрібен, але закрити вікно можна:
    # тоді при старті аналізу воно відкриється знову
    def _open_api_key_dialog(self, is_first_setup=False):
        dialog = self._create_modal_dialog(self.loc.t("setup_title"), 480, 320)
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)

        description_key = "setup_description_first" if is_first_setup else "setup_description_change"
        ctk.CTkLabel(
            dialog, text=self.loc.t(description_key), wraplength=440, justify="left"
        ).pack(padx=20, pady=(20, 4), fill="x")

        # посилання відкриває браузер, бо текст мишкою не скопіюється
        ctk.CTkButton(
            dialog,
            text=self.loc.t("setup_open_link_button"),
            fg_color="transparent",
            hover_color=theme.CHIP_HOVER,
            text_color=("#1F6AA5", "#4DA3E8"),
            anchor="w",
            command=lambda: webbrowser.open(API_KEY_URL),
        ).pack(padx=16, pady=(0, 10), fill="x")

        entry_row = ctk.CTkFrame(dialog, fg_color="transparent")
        entry_row.pack(padx=20, pady=5)

        entry = ctk.CTkEntry(entry_row, width=330, placeholder_text="AQ.Ab8...")
        existing_key = config.load_custom_key()  # вшитий ключ не показую
        if existing_key:
            entry.insert(0, existing_key)
        entry.pack(side="left")
        entry.focus_set()
        self._bind_clipboard_shortcuts(entry)

        def do_paste_button():
            if not self._paste_clipboard_into(entry):
                status_label.configure(text=self.loc.t("setup_clipboard_empty"), text_color=STATUS_COLOR_ERROR)
            entry.focus_set()

        # кнопка «Вставити» на випадок, якщо Cmd+V не працює
        ctk.CTkButton(
            entry_row, text=self.loc.t("setup_paste_button"), width=80,
            command=do_paste_button,
        ).pack(side="left", padx=(6, 0))

        status_label = ctk.CTkLabel(dialog, text="", text_color=STATUS_COLOR_NEUTRAL, wraplength=440)
        status_label.pack(padx=20, pady=(8, 0), fill="x")

        def do_save():
            key = entry.get().strip()
            if not key:
                status_label.configure(text=self.loc.t("setup_empty"), text_color=STATUS_COLOR_ERROR)
                return

            save_btn.configure(state="disabled")
            status_label.configure(text=self.loc.t("setup_checking"), text_color=STATUS_COLOR_NEUTRAL)

            # перевірка йде у фоні, щоб вікно не зависало
            def worker():
                result = check_api_key(key)

                def finish():
                    if not dialog.winfo_exists():
                        return
                    if result == "valid":
                        config.save_api_key(key)
                        dialog.destroy()
                        # меню відкрите, оновлюю текст кнопки ключа
                        if self._menu_dialog is not None and self._menu_dialog.winfo_exists():
                            self._menu_reset_key_btn.configure(text=self._key_button_text())
                    else:
                        save_btn.configure(state="normal")
                        status_key = "setup_invalid" if result == "invalid" else "setup_network_error"
                        status_label.configure(text=self.loc.t(status_key), text_color=STATUS_COLOR_ERROR)

                self.after(0, finish)

            threading.Thread(target=worker, daemon=True).start()

        save_btn = ctk.CTkButton(dialog, text=self.loc.t("setup_save_button"), command=do_save)
        save_btn.pack(pady=15)

        entry.bind("<Return>", lambda e: do_save())
        dialog.fit_height(500)

    # ---------------- історія ----------------

    # ф-ція вікна історії: зліва список аналізів, справа кадри обраного, не забути її
    # ф-ція відкриває меню після того, як історія закрилась, не забути її
    # раніше меню відкривалось одразу, і знімок фону ловив ще не прибрану історію
    # тому тут спершу даю вікну перемалюватись, а потім відкриваю меню
    def _open_menu_after_history(self):
        try:
            self.update()
        except tk.TclError:
            return
        self.after(80, self._open_menu)

    def _open_history_window(self):
        if self._history_window is not None and self._history_window.winfo_exists():
            return

        # меню виїжджає вліво, а історія в цей самий час справа
        old_menu = self._menu_dialog
        self._menu_dialog = None
        if old_menu is not None and old_menu.winfo_exists():
            old_menu.close()

        win = self._create_modal_dialog(
            self.loc.t("history_sessions_title"), 0, 0,
            kind="screen", back_text=self.loc.t("back_button"),
        )
        self._history_window = win

        # «Назад» повертає в меню, а не закриває програму
        def on_close():
            self._history_window = None
            self._history_selected_session_id = None
            self._history_current_session = None
            self._history_detail_frame = None
            self._history_frame_scroll = None
            self._history_row_widgets = {}
            # меню відкриваю, коли історія вже виїхала, а не одразу
            win.close(on_done=self._open_menu_after_history)

        win.protocol("WM_DELETE_WINDOW", on_close)

        self._history_selection_mode = False
        self._history_selected_ids = set()
        self._history_selected_session_id = None
        self._history_current_session = None

        body = ctk.CTkFrame(win, fg_color="transparent")
        body.pack(fill="both", expand=True)

        # зліва список аналізів
        left = ctk.CTkFrame(body, fg_color="transparent", width=HISTORY_LEFT_WIDTH)
        left.pack(side="left", fill="y", padx=(15, 7), pady=(0, 15))
        left.pack_propagate(False)

        # справа вміст обраного аналізу
        right = ctk.CTkFrame(body, corner_radius=theme.CARD_RADIUS)
        right.pack(side="left", fill="both", expand=True, padx=(7, 15), pady=(5, 15))
        self._history_detail_frame = right

        top_row = ctk.CTkFrame(left, fg_color="transparent")
        top_row.pack(fill="x", pady=(10, 5))

        self._history_delete_btn = ctk.CTkButton(
            top_row, text=self.loc.t("history_delete_button"), width=110,
            font=self._history_btn_font(False),
            command=self._history_on_delete_pressed,
        )
        self._history_delete_btn.pack(side="left")

        # чекбокс «Всі» з'являється тільки в режимі вибору
        self._history_select_all_var = tk.BooleanVar(value=False)
        self._history_select_all_frame = ctk.CTkFrame(top_row, fg_color="transparent")
        self._history_select_all_chk = ctk.CTkCheckBox(
            self._history_select_all_frame, text=self.loc.t("history_select_all"),
            width=24, variable=self._history_select_all_var,
            command=self._history_toggle_all,
        )
        self._history_select_all_chk.pack(side="left")

        self._history_update_delete_btn_style()

        self._history_scroll = ctk.CTkScrollableFrame(left)
        self._history_scroll.pack(fill="both", expand=True, pady=(5, 0))

        self._history_sessions = history_store.load_sessions(SCREENSHOTS_FOLDER)
        self._history_rebuild_rows()
        self._history_show_detail_placeholder()

    # ф-ція очищає праву картку
    def _history_clear_detail(self):
        pane = self._history_detail_frame
        if pane is None:
            return None
        for widget in pane.winfo_children():
            widget.destroy()
        self._history_frame_scroll = None
        self._history_frame_delete_btn = None
        self._history_frame_select_all_frame = None
        self._history_frame_select_all_chk = None
        self._history_session_export_btn = None
        return pane

    # ф-ція заглушки справа, поки нічого не обрано
    def _history_show_detail_placeholder(self):
        pane = self._history_clear_detail()
        if pane is None:
            return
        box = ctk.CTkFrame(pane, fg_color="transparent")
        box.place(relx=0.5, rely=0.5, anchor="center")
        ctk.CTkLabel(
            box, text="", image=icons.get_icon("camera", 40, theme.TEXT_MUTED),
        ).pack()
        ctk.CTkLabel(
            box, text=self.loc.t("history_pick_hint"), text_color=theme.TEXT_MUTED,
            wraplength=320, justify="center", font=ctk.CTkFont(size=15),
        ).pack(pady=(8, 0))

    # ф-ція перемальовує праву частину (треба при зміні мови)
    def _render_history_detail(self):
        if self._history_detail_frame is None or not self._history_detail_frame.winfo_exists():
            return
        if self._history_current_session is None:
            self._history_show_detail_placeholder()
        else:
            self._open_history_session_window(self._history_current_session, animate=False)

    # ф-ція обирає аналіз зліва: підсвічує його і показує кадри справа
    def _history_select_session(self, session):
        self._history_selected_session_id = session["session_id"]
        self._history_refresh_row_highlight()
        self._open_history_session_window(session)

    # ф-ція фарбує обраний рядок синім, решту сірим, без перебудови списку
    def _history_refresh_row_highlight(self):
        for sid, (row, label) in self._history_row_widgets.items():
            selected = sid == self._history_selected_session_id
            try:
                row.configure(fg_color=theme.ACCENT if selected else theme.CHIP)
                label.configure(text_color="white" if selected else theme.TEXT)
            except tk.TclError:
                pass

    # ф-ція заголовка сесії: дата і час завершення, старі записи це «Без категорії»
    def _format_session_title(self, session):
        if session.get("is_legacy"):
            return self.loc.t("history_uncategorized")
        iso_str = session.get("finished_at", "")
        try:
            dt = datetime.fromisoformat(iso_str)
        except (ValueError, TypeError):
            return self.loc.t("history_uncategorized")
        return self.loc.t("history_session_row_title", date=dt.strftime("%d.%m.%Y %H:%M:%S"))

    def _history_rebuild_rows(self):
        if self._history_scroll is None or not self._history_scroll.winfo_exists():
            return

        for widget in self._history_scroll.winfo_children():
            widget.destroy()
        self._history_row_widgets = {}

        if not self._history_sessions:
            ctk.CTkLabel(
                self._history_scroll, text=self.loc.t("history_sessions_empty"), text_color=STATUS_COLOR_NEUTRAL
            ).pack(pady=20)
            return

        for session in self._history_sessions:
            title_text = self._format_session_title(session)
            subtitle_parts = [part for part in (
                session.get("video_name", ""),
                self.loc.t("history_frames_count", count=len(session.get("frames", []))),
            ) if part]

            row = ctk.CTkFrame(self._history_scroll, fg_color=theme.CHIP)
            row.pack(fill="x", pady=4)

            def on_row_click(event=None, s=session):
                self._history_on_row_click(s)

            label = ctk.CTkLabel(
                row,
                text=f"{title_text}\n{'   •   '.join(subtitle_parts)}",
                anchor="w", justify="left", wraplength=290,
            )
            label.pack(side="left", fill="x", expand=True, padx=10, pady=8)
            label.bind("<Button-1>", on_row_click)
            row.bind("<Button-1>", on_row_click)
            self._bind_row_hover(row, label, session["session_id"])
            self._history_row_widgets[session["session_id"]] = (row, label)

            if self._history_selection_mode:
                var = tk.BooleanVar(value=session["session_id"] in self._history_selected_ids)
                chk = ctk.CTkCheckBox(
                    row, text="", width=24, variable=var,
                    command=lambda s=session, v=var: self._history_toggle_one(s, v),
                )
                chk.pack(side="right", padx=8, pady=8)

        self._history_refresh_row_highlight()

    # ф-ція підсвічує рядок історії, коли наводжу мишку, і ставить руку замість стрілки
    # session_id потрібен, щоб обраний (синій) рядок не перефарбовувався наведенням
    def _bind_row_hover(self, row, label, session_id=None):
        def is_selected():
            return session_id is not None and session_id == self._history_selected_session_id

        def on_enter(event=None):
            if not is_selected():
                row.configure(fg_color=theme.CHIP_HOVER)

        def on_leave(event=None):
            row.configure(fg_color=theme.ACCENT if is_selected() else theme.CHIP)

        for widget in (row, label):
            widget.bind("<Enter>", on_enter, add="+")
            widget.bind("<Leave>", on_leave, add="+")
            try:
                widget.configure(cursor="hand2")
            except Exception:  # noqa: BLE001
                pass

    def _history_on_row_click(self, session):
        if self._history_selection_mode:
            sid = session["session_id"]
            if sid in self._history_selected_ids:
                self._history_selected_ids.discard(sid)
            else:
                self._history_selected_ids.add(sid)
            self._history_rebuild_rows()
            self._history_sync_select_all_var()
            self._history_update_delete_btn_style()
            return
        self._history_select_session(session)

    def _history_toggle_one(self, session, var):
        sid = session["session_id"]
        if var.get():
            self._history_selected_ids.add(sid)
        else:
            self._history_selected_ids.discard(sid)
        self._history_sync_select_all_var()
        self._history_update_delete_btn_style()

    def _history_toggle_all(self):
        if self._history_select_all_var.get():
            self._history_selected_ids = {s["session_id"] for s in self._history_sessions}
        else:
            self._history_selected_ids = set()
        self._history_rebuild_rows()
        self._history_update_delete_btn_style()

    # ф-ція галочки «Всі», стоїть тільки якщо вибрано всі сесії
    def _history_sync_select_all_var(self):
        if self._history_select_all_var is None:
            return
        all_selected = bool(self._history_sessions) and (
            len(self._history_selected_ids) == len(self._history_sessions)
        )
        self._history_select_all_var.set(all_selected)

    # ф-ція двох шрифтів для кнопок «Видалити», створюю один раз, не забути її
    def _history_btn_font(self, bold):
        if not hasattr(self, "_history_fonts"):
            self._history_fonts = (
                ctk.CTkFont(size=13, weight="normal"),
                ctk.CTkFont(size=13, weight="bold"),
            )
        return self._history_fonts[1 if bold else 0]

    # ф-ція міняє жирність без перемальовки всієї кнопки, не забути її
    # (звичайний configure(font=...) у CTkButton стирає і ставить текст наново, через це кнопка смикалась)
    def _history_apply_btn_style(self, btn, mode):
        # mode: "danger", "select" або "normal"; якщо стиль той самий, нічого не чіпаю
        if getattr(btn, "_history_style_mode", None) == mode:
            return
        btn._history_style_mode = mode
        font = self._history_btn_font(mode != "normal")
        if mode == "danger":
            btn.configure(fg_color=DANGER_COLOR, hover_color=DANGER_HOVER_COLOR, text_color="white")
        else:
            btn.configure(fg_color=MODEL_NEUTRAL_COLOR, hover_color=MODEL_NEUTRAL_COLOR,
                          text_color=TEXT_COLOR_NEUTRAL)
        try:
            btn._font = font
            btn._text_label.configure(font=btn._apply_font_scaling(font))
        except Exception:  # noqa: BLE001
            btn.configure(font=font)

    # ф-ція стилю кнопки «Видалити», не забути її:
    # - звичайна (сіра), коли не вибираю
    # - жирна сіра, коли вибираю, але нічого не обрано
    # - червона, коли щось обрано
    def _history_update_delete_btn_style(self):
        if self._history_delete_btn is None:
            return

        if self._history_selection_mode and self._history_selected_ids:
            state = "danger"
        elif self._history_selection_mode:
            state = "select"
        else:
            state = "normal"
        self._history_apply_btn_style(self._history_delete_btn, state)

    def _history_set_selection_mode(self, enabled):
        self._history_selection_mode = enabled
        if enabled:
            self._history_select_all_var.set(False)
            self._history_select_all_frame.pack(side="left", padx=(10, 0))
        else:
            self._history_select_all_frame.pack_forget()
            self._history_selected_ids = set()

    def _history_on_delete_pressed(self):
        # одна кнопка і входить у режим вибору, і підтверджує видалення
        if not self._history_selection_mode:
            self._history_set_selection_mode(True)
            self._history_rebuild_rows()
            self._history_update_delete_btn_style()
            return

        if not self._history_selected_ids:
            self._history_set_selection_mode(False)
            self._history_rebuild_rows()
            self._history_update_delete_btn_style()
            return

        count = len(self._history_selected_ids)
        confirmed = self._ask_yes_no(
            self.loc.t("history_session_delete_confirm_title"),
            self.loc.t("history_session_delete_confirm_message", count=count),
        )
        if confirmed:
            self._history_do_delete()

    # ф-ція видаляє обрані сесії разом з їхніми кадрами (файли і записи)
    def _history_do_delete(self):
        ids_to_delete = self._history_selected_ids
        remaining = []
        for session in self._history_sessions:
            if session["session_id"] in ids_to_delete:
                for frame in session.get("frames", []):
                    file_path = os.path.join(SCREENSHOTS_FOLDER, frame.get("filename", ""))
                    try:
                        os.remove(file_path)
                    except OSError:
                        pass
            else:
                remaining.append(session)

        history_store.save_sessions(SCREENSHOTS_FOLDER, remaining)
        self._history_sessions = remaining
        if self._history_selected_session_id in ids_to_delete:
            self._history_selected_session_id = None
            self._history_current_session = None
            self._history_show_detail_placeholder()
        self._history_set_selection_mode(False)
        self._history_rebuild_rows()
        self._history_update_delete_btn_style()

    # ---------------- кадри однієї сесії ----------------

    # ф-ція показує кадри обраного аналізу в правій частині, тут же експорт усього аналізу в пдф
    def _open_history_session_window(self, session, animate=True):
        pane = self._history_clear_detail()
        if pane is None:
            return

        self._history_current_session = session
        self._history_session_frames = list(session.get("frames", []))
        self._history_frame_selection_mode = False
        self._history_frame_selected_ids = set()

        ctk.CTkLabel(
            pane, text=self._format_session_title(session), anchor="w",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(fill="x", padx=15, pady=(14, 0))

        if session.get("video_name"):
            ctk.CTkLabel(
                pane, text=session.get("video_name", ""), text_color=STATUS_COLOR_NEUTRAL, anchor="w",
            ).pack(fill="x", padx=15, pady=(0, 5))

        top_row = ctk.CTkFrame(pane, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(0, 5))

        self._history_frame_delete_btn = ctk.CTkButton(
            top_row, text=self.loc.t("history_delete_button"), width=110,
            font=self._history_btn_font(False),
            command=self._history_frame_on_delete_pressed,
        )
        self._history_frame_delete_btn.pack(side="left")

        self._history_frame_select_all_var = tk.BooleanVar(value=False)
        self._history_frame_select_all_frame = ctk.CTkFrame(top_row, fg_color="transparent")
        self._history_frame_select_all_chk = ctk.CTkCheckBox(
            self._history_frame_select_all_frame, text=self.loc.t("history_select_all"),
            width=24, variable=self._history_frame_select_all_var,
            command=self._history_frame_toggle_all,
        )
        self._history_frame_select_all_chk.pack(side="left")

        self._history_session_export_btn = ctk.CTkButton(
            top_row, text=self.loc.t("export_full_report_button"),
            command=self._history_session_export_pdf,
        )
        self._history_session_export_btn.pack(side="right")

        self._history_frame_update_delete_btn_style()

        self._history_frame_scroll = ctk.CTkScrollableFrame(pane, fg_color="transparent")
        self._history_frame_scroll.pack(fill="both", expand=True, padx=10, pady=(5, 10))

        self._history_frame_rebuild_rows()

    def _history_frame_rebuild_rows(self):
        if self._history_frame_scroll is None or not self._history_frame_scroll.winfo_exists():
            return

        for widget in self._history_frame_scroll.winfo_children():
            widget.destroy()

        if not self._history_session_frames:
            ctk.CTkLabel(
                self._history_frame_scroll, text=self.loc.t("history_empty"), text_color=STATUS_COLOR_NEUTRAL
            ).pack(pady=20)
            return

        for frame in self._history_session_frames:
            timestamp_sec = frame.get("timestamp_sec")
            time_text = format_time(timestamp_sec) if timestamp_sec is not None else "—"

            row = ctk.CTkFrame(self._history_frame_scroll, fg_color=theme.CHIP)
            row.pack(fill="x", pady=4)

            def on_row_click(event=None, f=frame):
                self._history_frame_on_row_click(f)

            label = ctk.CTkLabel(
                row,
                text=f"{time_text}\n{frame.get('description', '')[:60]}",
                anchor="w", justify="left",
            )
            label.pack(side="left", fill="x", expand=True, padx=10, pady=8)
            label.bind("<Button-1>", on_row_click)
            row.bind("<Button-1>", on_row_click)
            self._bind_row_hover(row, label)

            if self._history_frame_selection_mode:
                var = tk.BooleanVar(value=frame["id"] in self._history_frame_selected_ids)
                chk = ctk.CTkCheckBox(
                    row, text="", width=24, variable=var,
                    command=lambda f=frame, v=var: self._history_frame_toggle_one(f, v),
                )
                chk.pack(side="right", padx=8, pady=8)

    def _history_frame_on_row_click(self, frame):
        if self._history_frame_selection_mode:
            fid = frame["id"]
            if fid in self._history_frame_selected_ids:
                self._history_frame_selected_ids.discard(fid)
            else:
                self._history_frame_selected_ids.add(fid)
            self._history_frame_rebuild_rows()
            self._history_frame_sync_select_all_var()
            self._history_frame_update_delete_btn_style()
            return
        self._show_history_preview(frame, self._history_current_session)

    def _history_frame_toggle_one(self, frame, var):
        fid = frame["id"]
        if var.get():
            self._history_frame_selected_ids.add(fid)
        else:
            self._history_frame_selected_ids.discard(fid)
        self._history_frame_sync_select_all_var()
        self._history_frame_update_delete_btn_style()

    def _history_frame_toggle_all(self):
        if self._history_frame_select_all_var.get():
            self._history_frame_selected_ids = {f["id"] for f in self._history_session_frames}
        else:
            self._history_frame_selected_ids = set()
        self._history_frame_rebuild_rows()
        self._history_frame_update_delete_btn_style()

    def _history_frame_sync_select_all_var(self):
        if self._history_frame_select_all_var is None:
            return
        all_selected = bool(self._history_session_frames) and (
            len(self._history_frame_selected_ids) == len(self._history_session_frames)
        )
        self._history_frame_select_all_var.set(all_selected)

    def _history_frame_update_delete_btn_style(self):
        if self._history_frame_delete_btn is None:
            return

        if self._history_frame_selection_mode and self._history_frame_selected_ids:
            state = "danger"
        elif self._history_frame_selection_mode:
            state = "select"
        else:
            state = "normal"
        self._history_apply_btn_style(self._history_frame_delete_btn, state)

    def _history_frame_set_selection_mode(self, enabled):
        self._history_frame_selection_mode = enabled
        if enabled:
            self._history_frame_select_all_var.set(False)
            self._history_frame_select_all_frame.pack(side="left", padx=(10, 0))
        else:
            self._history_frame_select_all_frame.pack_forget()
            self._history_frame_selected_ids = set()

    def _history_frame_on_delete_pressed(self):
        if not self._history_frame_selection_mode:
            self._history_frame_set_selection_mode(True)
            self._history_frame_rebuild_rows()
            self._history_frame_update_delete_btn_style()
            return

        if not self._history_frame_selected_ids:
            self._history_frame_set_selection_mode(False)
            self._history_frame_rebuild_rows()
            self._history_frame_update_delete_btn_style()
            return

        count = len(self._history_frame_selected_ids)
        confirmed = self._ask_yes_no(
            self.loc.t("history_delete_confirm_title"),
            self.loc.t("history_delete_confirm_message", count=count),
        )
        if confirmed:
            self._history_frame_do_delete()

    # ф-ція видаляє обрані кадри, якщо кадрів не лишилось, сесію теж прибираю
    def _history_frame_do_delete(self):
        ids_to_delete = self._history_frame_selected_ids
        remaining = []
        for frame in self._history_session_frames:
            if frame["id"] in ids_to_delete:
                file_path = os.path.join(SCREENSHOTS_FOLDER, frame.get("filename", ""))
                try:
                    os.remove(file_path)
                except OSError:
                    pass
            else:
                remaining.append(frame)

        self._history_session_frames = remaining
        self._history_current_session["frames"] = remaining

        sessions = history_store.load_sessions(SCREENSHOTS_FOLDER)
        current_id = self._history_current_session.get("session_id")
        if remaining:
            sessions = [
                self._history_current_session if s.get("session_id") == current_id else s
                for s in sessions
            ]
        else:
            sessions = [s for s in sessions if s.get("session_id") != current_id]
        history_store.save_sessions(SCREENSHOTS_FOLDER, sessions)
        self._history_sessions = sessions

        self._history_frame_set_selection_mode(False)

        if not remaining:
            self._history_selected_session_id = None
            self._history_current_session = None
            self._history_rebuild_rows()
            self._history_show_detail_placeholder()
            return

        self._history_frame_rebuild_rows()
        self._history_frame_update_delete_btn_style()
        self._history_rebuild_rows()

    # ф-ція експорту всіх кадрів сесії в один пдф
    def _history_session_export_pdf(self):
        session = self._history_current_session
        if session is None or not session.get("frames"):
            return

        results = []
        for frame in session.get("frames", []):
            timestamp_sec = frame.get("timestamp_sec")
            results.append({
                "time_str": format_time(timestamp_sec) if timestamp_sec is not None else "",
                "description": frame.get("description", ""),
                "screenshot_path": os.path.join(SCREENSHOTS_FOLDER, frame.get("filename", "")),
            })

        default_name = build_full_report_filename()
        path = filedialog.asksaveasfilename(
            title=self.loc.t("export_pdf_dialog_title"),
            defaultextension=".pdf",
            initialfile=default_name,
            filetypes=[("PDF", "*.pdf")],
        )
        if not path:
            return
        try:
            export_report_to_pdf(
                path, results,
                video_name=session.get("video_name", ""),
                video_path=session.get("video_path", ""),
                lang=self.loc.language,
            )
            self._set_status("export_pdf_success", path=os.path.basename(path))
        except Exception as error:
            self._set_status("export_pdf_error", error=error)

    # ф-ція окремого вікна з одним кадром з історії: фото, час, опис, кнопки
    def _show_history_preview(self, frame, session=None):
        screenshot_path = os.path.join(SCREENSHOTS_FOLDER, frame.get("filename", ""))
        if not os.path.exists(screenshot_path):
            return

        win = self._create_modal_dialog(
            self.loc.t("history_preview_title"), 0, 0,
            kind="screen", back_text=self.loc.t("back_button"),
        )

        timestamp_sec = frame.get("timestamp_sec")
        time_str = format_time(timestamp_sec) if timestamp_sec is not None else ""
        video_name = session.get("video_name", "") if session else ""
        video_path = session.get("video_path", "") if session else ""
        header_parts = [part for part in (time_str, video_name) if part]

        header_row = ctk.CTkFrame(win, fg_color="transparent")
        header_row.pack(fill="x", padx=15, pady=(15, 5))

        ctk.CTkLabel(
            header_row, text="  •  ".join(header_parts), font=ctk.CTkFont(weight="bold"),
        ).pack(side="left", anchor="w")

        image_container = ctk.CTkFrame(win, fg_color="transparent")
        image_container.pack(fill="both", expand=True, padx=15)

        pil_image = Image.open(screenshot_path)
        image_label = ctk.CTkLabel(image_container, text="")
        image_label.pack(fill="both", expand=True)

        def render(event=None):
            fitted = self._fit_image(
                pil_image, image_container.winfo_width(), image_container.winfo_height()
            )
            if fitted is None:
                return
            ctk_img = ctk.CTkImage(light_image=pil_image, dark_image=pil_image, size=fitted)
            image_label.configure(image=ctk_img, text="")
            image_label.image = ctk_img

        image_container.bind("<Configure>", render)

        ctk.CTkLabel(
            win, text=frame.get("description", ""), wraplength=520, justify="left",
        ).pack(padx=15, pady=(8, 10), anchor="w", fill="x")

        preview_status_label = ctk.CTkLabel(win, text="", text_color=STATUS_COLOR_NEUTRAL, wraplength=520)
        preview_status_label.pack(padx=15, pady=(0, 4), anchor="w", fill="x")

        def set_preview_status(key, is_error=False, **kwargs):
            if not win.winfo_exists():
                return
            preview_status_label.configure(
                text=self.loc.t(key, **kwargs),
                text_color=STATUS_COLOR_ERROR if is_error else STATUS_COLOR_NEUTRAL,
            )

        def do_export_pdf():
            default_name = build_pdf_filename(time_str or "frame")
            path = filedialog.asksaveasfilename(
                title=self.loc.t("export_pdf_dialog_title"),
                defaultextension=".pdf",
                initialfile=default_name,
                filetypes=[("PDF", "*.pdf")],
            )
            if not path:
                return
            try:
                export_frame_to_pdf(
                    path, screenshot_path, time_str, frame.get("description", ""),
                    video_name=video_name, video_path=video_path,
                    lang=self.loc.language,
                )
                set_preview_status("export_pdf_success", path=os.path.basename(path))
            except Exception as error:
                set_preview_status("export_pdf_error", is_error=True, error=error)

        def do_save_image():
            _, ext = os.path.splitext(frame.get("filename", ""))
            ext = ext or ".jpg"
            path = filedialog.asksaveasfilename(
                title=self.loc.t("save_image_dialog_title"),
                defaultextension=ext,
                initialfile=f"frame{ext}",
                filetypes=[("Image", f"*{ext}"), (self.loc.t("file_dialog_all_files"), "*.*")],
            )
            if not path:
                return
            try:
                shutil.copy(screenshot_path, path)
                set_preview_status("save_image_success", path=os.path.basename(path))
            except OSError as error:
                set_preview_status("save_image_error", is_error=True, error=error)

        actions_row = ctk.CTkFrame(win, fg_color="transparent")
        actions_row.pack(padx=15, pady=(0, 10), fill="x")

        ctk.CTkButton(
            actions_row, text=self.loc.t("export_pdf_button"), command=do_export_pdf,
        ).pack(side="left", expand=True, fill="x", padx=(0, 5))
        ctk.CTkButton(
            actions_row, text=self.loc.t("history_save_image_button"), command=do_save_image,
        ).pack(side="left", expand=True, fill="x", padx=(5, 0))

    # ---------------- обробники подій ----------------

    # ф-ція знімка вікна на F12, щоб показати інтерфейс розробнику, не забути її
    # під час розробки файл лежить поруч з main.py, у зібраній програмі в теці даних
    def _save_window_screenshot(self, event=None):
        try:
            from PIL import ImageGrab
            self.update_idletasks()
            left = self.winfo_rootx()
            top = self.winfo_rooty()
            right = left + self.winfo_width()
            bottom = top + self.winfo_height()
            image = ImageGrab.grab(bbox=(left, top, right, bottom))

            if app_paths.is_frozen():
                folder = app_paths.user_data_dir()
            else:
                folder = os.path.dirname(os.path.abspath(__file__))
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = os.path.join(folder, f"lookback_window_{stamp}.png")
            image.save(path)
            self._flash_status("window_screenshot_saved", path=path, duration_ms=5000)
        except Exception as error:  # noqa: BLE001
            print(f"[log] Не вдалось зробити знімок вікна: {error}")
        return "break"

    def _on_prompt_enter(self, event):
        self.start_analysis()
        return "break"  # ентер запускає аналіз, а не переносить рядок

    # ф-ція перевіряє, чи фокус зараз у полі запиту (тоді стрілки рухають курсор)
    def _is_typing_in_prompt(self):
        focused = self.focus_get()
        if focused is None:
            return False
        return str(focused).startswith(str(self.prompt_box))

    # ф-ція гортання звіту, direction: -1 попередній момент, +1 наступний
    def _navigate_report(self, direction):
        if panels.Panel.stack:
            return
        if self._is_typing_in_prompt():
            return
        if not self.report_buttons:
            return

        current_index = 0
        for i, (btn, result) in enumerate(self.report_buttons):
            if result is self.current_result:
                current_index = i
                break

        new_index = current_index + direction
        if 0 <= new_index < len(self.report_buttons):
            _, new_result = self.report_buttons[new_index]
            self.show_photo(new_result)

    # ф-ція показує бордову кнопку: вона плавно виїжджає вниз, не забути її
    def _show_detail_button(self):
        button = self.detail_settings_button
        if not button.winfo_manager():
            button.configure(height=2)
            button.pack(fill="x", padx=12, pady=(0, 12))
        anim.slide_height(button, DETAIL_BUTTON_HEIGHT)

    # ф-ція ховає бордову кнопку: вона складається, а потім її прибираю
    def _hide_detail_button(self):
        button = self.detail_settings_button
        if not button.winfo_manager():
            return
        anim.slide_height(button, 2, on_done=self._forget_detail_button)

    # ф-ція прибирає кнопку, але тільки якщо за цей час знову не обрали «Детально»
    def _forget_detail_button(self):
        if self.selected_mode != MODE_DETAIL:
            self.detail_settings_button.pack_forget()

    def _select_mode(self, mode):
        self.selected_mode = mode
        for btn, name, _ in self.model_buttons:
            is_selected = name == mode
            btn.configure(
                hover_color=REPORT_ROW_HOVER_COLOR if is_selected else CHIP_HOVER_COLOR,
                text_color=TEXT_COLOR_SELECTED if is_selected else STATUS_COLOR_NEUTRAL,
            )
            btn.fade_to(BUTTON_COLOR_SELECTED if is_selected else SEGMENT_OFF_COLOR)

        if mode == MODE_DETAIL:
            self._show_detail_button()
        else:
            self._hide_detail_button()
        self._refresh_submit_look()

    def choose_file(self):
        path = filedialog.askopenfilename(
            title=self.loc.t("file_dialog_title"),
            filetypes=[
                (self.loc.t("file_dialog_video_files"), "*.mp4 *.avi *.mov *.mkv"),
                (self.loc.t("file_dialog_all_files"), "*.*"),
            ],
        )
        if not path:
            return
        self._accept_video_path(path)

    # ф-ція спільної точки для вибору відео: діалогом і перетягуванням, не забути її
    def _accept_video_path(self, path):
        # тривалість читаю з заголовка файлу, це швидко
        try:
            duration_sec = get_video_duration_sec(path)
        except ValueError:
            duration_sec = 0

        if duration_sec and duration_sec > MAX_VIDEO_DURATION_SEC:
            self._set_status(
                "status_video_too_long",
                color=STATUS_COLOR_ERROR,
                duration=format_time(duration_sec),
                max=format_time(MAX_VIDEO_DURATION_SEC),
            )
            return

        if not duration_sec:
            # тривалість невідома, питаю користувача
            confirmed = self._ask_yes_no(
                self.loc.t("duration_unknown_title"),
                self.loc.t("duration_unknown_message"),
                yes_color=BUTTON_COLOR, yes_hover_color=theme.ACCENT_PRESSED[1],
                message_color=WARNING_COLOR,
            )
            if not confirmed:
                return

        self.video_path = path
        self._refresh_video_state()
        self._set_status(None)

    # ---------------- перетягування файлу ----------------

    # ф-ція дозволяє перетягнути відео у вікно, без бібліотеки просто вимикаю
    def _setup_drag_and_drop(self):
        self._dnd_enabled = False
        self._dnd_status_reset_job = None
        self._status_before_flash = (None, {}, STATUS_COLOR_NEUTRAL)
        self._dnd_probe_busy = False

        if not _DND_IMPORT_OK:
            print("[diag] drag-and-drop вимкнено: бібліотека tkinterdnd2 не встановлена")
            return

        try:
            self.TkdndVersion = TkinterDnD._require(self)
        except Exception as error:  # noqa: BLE001
            print(f"[diag] drag-and-drop вимкнено: {error}")
            return

        # темний напис «відпустіть файл», показую коли файл над вікном
        self._dnd_overlay = ctk.CTkFrame(self, fg_color=("gray20", "gray10"), corner_radius=0)
        self._dnd_overlay_label = ctk.CTkLabel(
            self._dnd_overlay, text=self.loc.t("dnd_drop_hint"),
            font=ctk.CTkFont(size=20, weight="bold"), text_color="white",
        )
        self._dnd_overlay_label.place(relx=0.5, rely=0.5, anchor="center")
        self._dnd_overlay.place_forget()

        self.drop_target_register(DND_FILES)
        self.dnd_bind("<<DropEnter>>", self._on_dnd_enter)
        self.dnd_bind("<<DropLeave>>", self._on_dnd_leave)
        self.dnd_bind("<<Drop>>", self._on_dnd_drop)

        self._dnd_enabled = True

    def _on_dnd_enter(self, event):
        self._dnd_overlay_label.configure(text=self.loc.t("dnd_drop_hint"))
        self._dnd_overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._dnd_overlay.lift()
        return event.action

    def _on_dnd_leave(self, event):
        self._dnd_overlay.place_forget()
        return event.action

    def _on_dnd_drop(self, event):
        self._dnd_overlay.place_forget()

        if self._analysis_running:
            self._flash_status("status_dnd_analysis_running", color=STATUS_COLOR_ERROR)
            return event.action

        paths = self._parse_dnd_paths(event.data)
        if not paths:
            return event.action
        path = paths[0]  # беру перший файл

        if self._dnd_probe_busy:
            return event.action

        # перевірка файлу може йти довго, тому в окремому потоці
        self._dnd_probe_busy = True

        def worker():
            try:
                status = dnd_tools.classify_dropped_file(path)
            except Exception:  # noqa: BLE001
                status = dnd_tools.STATUS_UNKNOWN
            self.after(0, lambda: self._on_dnd_classified(path, status))

        threading.Thread(target=worker, daemon=True).start()
        return event.action

    # ф-ція продовження перетягування, вже в головному потоці
    def _on_dnd_classified(self, path, status):
        self._dnd_probe_busy = False

        if self._analysis_running:
            self._flash_status("status_dnd_analysis_running", color=STATUS_COLOR_ERROR)
            return

        if status == dnd_tools.STATUS_NOT_VIDEO:
            self._flash_status("status_dnd_not_video", color=STATUS_COLOR_ERROR)
            return

        if status == dnd_tools.STATUS_UNKNOWN:
            confirmed = self._ask_yes_no(
                self.loc.t("dnd_unknown_confirm_title"),
                self.loc.t("dnd_unknown_confirm_message"),
                yes_color=BUTTON_COLOR, yes_hover_color=theme.ACCENT_PRESSED[1],
                message_color=WARNING_COLOR,
            )
            if not confirmed:
                return

        self._accept_video_path(path)

    # ф-ція розбирає рядок зі шляхами, який віддає tkinterdnd2
    def _parse_dnd_paths(self, data):
        if not data:
            return []
        try:
            return list(self.tk.splitlist(data))
        except Exception:
            return [data]

    # ф-ція коротке повідомлення в статусі, яке саме зникає і повертає попередній текст
    def _flash_status(self, key, color=None, duration_ms=2500, **kwargs):
        if self._dnd_status_reset_job is not None:
            self.after_cancel(self._dnd_status_reset_job)
        else:
            self._status_before_flash = (self._status_key, dict(self._status_kwargs), self._status_color)
        self._set_status(key, color=color, **kwargs)

        def restore():
            self._dnd_status_reset_job = None
            if self._status_key != key:
                return  # статус уже змінили, не чіпаю
            prev_key, prev_kwargs, prev_color = self._status_before_flash
            self._set_status(prev_key, color=prev_color, **prev_kwargs)

        self._dnd_status_reset_job = self.after(duration_ms, restore)

    # ф-ція оновлює лічильник при зміні тексту, більше MAX_PROMPT_CHARS не обрізаю
    # лічильник показує справжню кількість букв і червоніє, коли їх забагато
    def _on_prompt_modified(self, event=None):
        textbox = self.prompt_box._textbox
        if not textbox.edit_modified():
            return
        textbox.edit_modified(False)
        self.update_char_count()

    def update_char_count(self, event=None):
        count = len(self.prompt_box.get("1.0", "end-1c"))
        color = STATUS_COLOR_NEUTRAL if count < MAX_PROMPT_CHARS else STATUS_COLOR_ERROR
        self.word_count_label.configure(
            text=self.loc.t("char_count", count=count, max=MAX_PROMPT_CHARS), text_color=color
        )
        self._update_prompt_hint(count)
        self._refresh_submit_look()

    # ф-ція робить курсор у полі запиту видимим і трохи товстішим, не забути її
    # кастомтікінтер ставить колір курсора сам, і він міг збігатись з фоном
    def _fix_prompt_cursor(self):
        box = self.prompt_box._textbox
        color = widgets.pick_color(theme.TEXT)
        box.configure(insertbackground=color, insertwidth=2, insertontime=600, insertofftime=400)

    # ф-ція для кліку по підказці: ставлю курсор у кінець тексту
    def _focus_prompt(self, event=None):
        box = self.prompt_box._textbox
        box.focus_force()
        box.mark_set("insert", "end-1c")
        return "break"

    # ф-ція ставить колір рамки поля запиту, її кличе анімація
    def _set_prompt_border(self, color):
        self.prompt_box.configure(border_color=color)

    # ф-ція плавно підсвічує рамку, коли курсор у полі, не забути її
    def _on_prompt_focus_in(self, event=None):
        self._prompt_has_focus = True
        self.prompt_hint_label.place_forget()
        anim.fade_color(self.prompt_box, theme.FIELD, theme.ACCENT, self._set_prompt_border)

    def _on_prompt_focus_out(self, event=None):
        self._prompt_has_focus = False
        self._update_prompt_hint(len(self.prompt_box.get("1.0", "end-1c")))
        anim.fade_color(self.prompt_box, theme.ACCENT, theme.FIELD, self._set_prompt_border)

    # ф-ція показує підказку в полі запиту, тільки поки поле порожнє
    def _update_prompt_hint(self, count):
        if count == 0 and not self._prompt_has_focus:
            self.prompt_hint_label.place(x=12, y=8)
        else:
            self.prompt_hint_label.place_forget()

    # ф-ція підпису під фото: час жирним зліва, опис праворуч
    def _set_caption(self, time_str, text):
        if time_str:
            self.caption_time_label.configure(text=time_str)
            self.caption_time_label.grid()
        else:
            self.caption_time_label.configure(text="")
            self.caption_time_label.grid_remove()
        self.description_label.configure(text=text)

    # ф-ція повертає програму до початкового стану, не забути її
    def reset_all(self):
        self.close_lightbox()

        if self._analysis_running:
            # якщо аналіз іще йде, зупиняю його
            self._cancel_event.set()

        self.video_path = None
        self._refresh_video_state()

        self.prompt_box.delete("1.0", "end")
        self.update_char_count()

        self._set_status(None)
        self._set_progress(None)
        self._set_analysis_running(False)

        self._clear_report_list()
        self._reset_photo_area()

        self._show_list_placeholder()

        # режим треба вибрати заново
        self.selected_mode = None
        for btn, name, _ in self.model_buttons:
            btn.configure(
                fg_color=SEGMENT_OFF_COLOR, hover_color=CHIP_HOVER_COLOR, text_color=STATUS_COLOR_NEUTRAL,
            )
        self.detail_settings_button.pack_forget()
        self._refresh_submit_look()

    # ф-ція прибирає список знайдених моментів
    def _clear_report_list(self):
        for widget in self.report_list.winfo_children():
            widget.destroy()
        self.report_buttons = []
        self.current_result = None
        self._no_results_label = None
        self._last_prompt_text = ""

    # ф-ція прибирає старий звіт перед новим аналізом, запит, відео і режим лишаються
    def _clear_report_view(self):
        self._clear_report_list()
        self._reset_photo_area()

    # ф-ція показує «Почати» або «Зупинити»
    def _set_analysis_running(self, running):
        self._analysis_running = running
        if running:
            self.submit_button.pack_forget()
            self.stop_button.configure(state="normal")
            self.stop_button.pack(fill="x")
        else:
            self.stop_button.pack_forget()
            self.submit_button.configure(state="normal")
            self.submit_button.pack(fill="x")
        self._update_file_pulse()
        self._refresh_submit_look()

    # ф-ція для кнопки «Зупинити», фоновий потік сам побачить прапорець і вийде
    def stop_analysis(self):
        if not self._analysis_running:
            return
        self._cancel_event.set()
        self.stop_button.configure(state="disabled")
        self._set_status("status_cancelling")

    def _on_analysis_cancelled(self):
        self._set_status("status_cancelled")
        self._set_progress(None)
        self._set_analysis_running(False)

    def start_analysis(self):
        if not self.video_path:
            self._set_status("status_choose_video_first", color=WARNING_COLOR)
            self._shake_file_button()
            return

        if not self.selected_mode:
            self._set_status("status_choose_model", color=WARNING_COLOR)
            return

        prompt_text = self.prompt_box.get("1.0", "end").strip()
        if not prompt_text:
            self._set_status("status_write_query", color=WARNING_COLOR)
            return

        if len(self.prompt_box.get("1.0", "end-1c")) >= MAX_PROMPT_CHARS:
            return  # 200 і більше, не запускаю

        if not self._has_api_tier():
            self._set_status("status_choose_api_tier", color=WARNING_COLOR)
            return

        if not config.load_api_key():
            self._open_api_key_dialog(is_first_setup=True)
            return

        prompt_text = prompt_text[:MAX_PROMPT_CHARS]

        self._cancel_event.clear()
        self._set_analysis_running(True)
        self._clear_report_view()
        self._show_list_placeholder()
        self._set_status("status_cutting_frames")
        self._set_progress(0, allow_decrease=True)

        # параметри беру тут, а не у фоновому потоці: користувач міг би
        # посмикати слайдер уже під час аналізу
        if self.selected_mode == MODE_FAST:
            max_frames = FAST_MODE_FRAMES
            thinking_level = FAST_MODE_THINKING_LEVEL
            media_resolution = FAST_MODE_MEDIA_RESOLUTION
        else:
            _, thinking_level, max_frames, media_resolution = DETAIL_LEVELS[self.detail_level_index]

        # аналіз у фоновому потоці, інакше вікно зависне
        thread = threading.Thread(
            target=self._run_pipeline_guarded,
            args=(prompt_text, ANALYSIS_MODEL_NAME, self.loc.language, max_frames, thinking_level, media_resolution),
            daemon=True,
        )
        thread.start()

    # ф-ція вмикає «не засинати» на час аналізу і запускає пайплайн
    def _run_pipeline_guarded(self, *pipeline_args):
        keep_awake = KeepAwake()
        watchdog = SuspendWatchdog()
        self._suspend_watchdog = watchdog
        keep_awake.start()
        watchdog.start()
        try:
            self.run_pipeline(*pipeline_args)
        finally:
            watchdog.stop()
            keep_awake.stop()

    # ф-ція головної роботи: нарізка відео, запити до джемині, скріншоти, збереження, йде у фоні, не забути її
    def run_pipeline(self, prompt_text, model_name, language, max_frames, thinking_level, media_resolution):
        pipeline_start_ts = time.time()
        print(f"[log] Старт аналізу: {self.video_path}")
        self._failed_batches = 0
        full_res_dir = None  # тимчасова тека для повних кадрів, видаляю в кінці
        try:
            # нарізка і запити до джемині йдуть одночасно:
            # нарізка кладе кадри в чергу, а джемині забирає їх пачками
            full_res_dir = os.path.join(SCREENSHOTS_FOLDER, f".cache_{uuid.uuid4().hex}")
            os.makedirs(full_res_dir, exist_ok=True)

            frames = []
            frames_lock = threading.Lock()
            frame_queue = queue.Queue()
            extraction_error_box = {}
            # нарізку зупиняю або по кнопці, або якщо джемині впав
            gemini_stop_event = threading.Event()

            def combined_is_cancelled():
                return self._cancel_event.is_set() or gemini_stop_event.is_set()

            # ---- прогрес: нарізка 0-40%, аналіз 40-90%, скріншоти 90-97% ----
            # рахую в "одиницях роботи": кожен кадр = нарізати + проаналізувати
            cut_progress_box = {"fraction": 0.0}
            analysis_progress_box = {
                "done_frames": 0,
                "done_batches": 0,
                "total_batches": 1,
                # найбільший відсоток, який уже показав, бар не повертається назад
                "max_combined_percent": 0.0,
                # скільки кадрів уже нарізано (для паралельної нарізки)
                "parallel_frame_count_hint": 0,
            }
            # точна кількість кадрів, коли нарізка завершилась
            final_extracted_total_box = {"value": None}

            progress_lock = threading.Lock()

            def _push_combined_progress():
                with frames_lock:
                    extracted_count = len(frames)
                extracted_count = max(extracted_count, analysis_progress_box["parallel_frame_count_hint"])
                cut_fraction = cut_progress_box["fraction"]
                done_frames = analysis_progress_box["done_frames"]

                # скільки кадрів буде всього
                if final_extracted_total_box["value"] is not None:
                    expected_total = max(1, final_extracted_total_box["value"])
                else:
                    expected_total = max_frames
                    if cut_fraction >= 0.05 and extracted_count > 0:
                        expected_total = min(max_frames, max(extracted_count, round(extracted_count / cut_fraction)))
                    expected_total = max(1, expected_total)

                units_done = min(extracted_count, expected_total) + min(done_frames, expected_total)
                combined_percent = units_done / (2 * expected_total) * 90

                with progress_lock:
                    combined_percent = max(combined_percent, analysis_progress_box["max_combined_percent"])
                    analysis_progress_box["max_combined_percent"] = combined_percent
                self._set_progress_async(combined_percent)

                if cut_fraction < 1.0:
                    self._set_status_async(
                        "status_cutting_and_analyzing", cut_count=extracted_count, done=done_frames,
                    )
                else:
                    self._set_status_async(
                        "status_analyzing_batches", done=done_frames, total=extracted_count,
                    )

            def on_cut_progress(fraction):
                cut_progress_box["fraction"] = fraction
                _push_combined_progress()

            def on_parallel_frame_count(count):
                analysis_progress_box["parallel_frame_count_hint"] = count
                _push_combined_progress()

            def on_frame_ready(frame, _index):
                with frames_lock:
                    frames.append(frame)
                frame_queue.put(frame)
                _push_combined_progress()

            def extraction_worker():
                try:
                    print("[log] Нарізаю відео на кадри (паралельно з Gemini)...")
                    result_frames = extract_frames(
                        self.video_path, max_frames=max_frames, progress_callback=on_cut_progress,
                        is_cancelled=combined_is_cancelled, full_res_dir=full_res_dir,
                        on_frame_ready=on_frame_ready, frame_count_callback=on_parallel_frame_count,
                    )
                    final_extracted_total_box["value"] = len(result_frames)
                    _push_combined_progress()
                    # якщо якісь кадри не пройшли через on_frame_ready, докидаю їх
                    with frames_lock:
                        streamed_count = len(frames)
                        if streamed_count < len(result_frames):
                            for extra_frame in result_frames[streamed_count:]:
                                frames.append(extra_frame)
                                frame_queue.put(extra_frame)
                except Exception as error:  # noqa: BLE001
                    extraction_error_box["error"] = error
                    frame_queue.put(error)
                finally:
                    frame_queue.put(STREAM_END)

            cut_start_ts = time.time()
            extraction_thread = threading.Thread(target=extraction_worker, daemon=True)
            extraction_thread.start()

            def on_batch_done(done_batches, total_batches, done_frames, total_frames):
                analysis_progress_box["done_frames"] = done_frames
                analysis_progress_box["done_batches"] = done_batches
                analysis_progress_box["total_batches"] = total_batches
                if not extraction_thread.is_alive():
                    cut_progress_box["fraction"] = 1.0
                _push_combined_progress()

            gemini_start_ts = time.time()
            print(f"[log] Питаю Gemini ({model_name}), запит: «{prompt_text}»...")
            try:
                matches = find_object_in_frames_streaming(
                    frame_queue, prompt_text, model_name=model_name, language=language,
                    progress_callback=on_batch_done,
                    is_cancelled=self._cancel_event.is_set,
                    thinking_level=thinking_level,
                    max_frames_hint=max_frames,
                    media_resolution=media_resolution,
                    api_tier=self._effective_api_tier(),
                )
            except GeminiApiError:
                # фатальна помилка: зупиняю нарізку, далі вона не потрібна
                gemini_stop_event.set()
                raise
            finally:
                extraction_thread.join()

            gemini_elapsed_sec = time.time() - gemini_start_ts
            cut_elapsed_sec = time.time() - cut_start_ts
            print(f"[timing] нарізка кадрів: {cut_elapsed_sec:.1f}с (паралельно з Gemini), кадрів: {len(frames)}")
            print(f"[timing] аналіз Gemini: {gemini_elapsed_sec:.1f}с, моментів: {len(matches)}")

            if self._cancel_event.is_set():
                print("[log] Аналіз скасовано користувачем")
                self.after(0, self._on_analysis_cancelled)
                return

            self._set_status_async("status_frames_cut", count=len(frames))
            self._set_progress_async(90)

            self._failed_batches = getattr(matches, "failed_batches", 0)
            self._set_status_async("status_moments_found", count=len(matches))
            self._set_progress_async(90)

            print("[log] Зберігаю скріншоти знайдених моментів...")
            screenshots_start_ts = time.time()
            os.makedirs(SCREENSHOTS_FOLDER, exist_ok=True)

            # для кожного знайденого кадру готую ім'я файлу
            # юайді, щоб файли з різних аналізів не перезаписували один одного
            pending = []
            for match in matches:
                if not (0 <= match.frame_number < len(frames)):
                    continue
                timestamp_sec = frames[match.frame_number]["timestamp_sec"]
                filename = history_store.new_screenshot_filename()
                screenshot_path = os.path.join(SCREENSHOTS_FOLDER, filename)
                pending.append((match, timestamp_sec, screenshot_path, filename))

            def on_screenshot_progress(fraction):
                self._set_progress_async(90 + fraction * 7)

            # спочатку беру повні кадри з кешу (вони вже є після нарізки)
            # відео відкриваю тільки для тих, яких у кеші нема
            saved_paths = set()
            to_grab = []
            for match, timestamp_sec, path, _ in pending:
                cached = frames[match.frame_number].get("full_path")
                if cached and os.path.exists(cached):
                    try:
                        os.replace(cached, path)
                        saved_paths.add(path)
                        continue
                    except OSError:
                        pass
                to_grab.append((timestamp_sec, path))

            if to_grab:
                try:
                    saved_paths |= grab_screenshots_batch(
                        self.video_path, to_grab, progress_callback=on_screenshot_progress,
                    )
                except ScreenshotDiskFullError as error:
                    # диск скінчився, зберігаю те, що вже встиг записати,
                    # а не викидаю весь звіт
                    saved_paths |= error.saved
                    print(f"[log] Місце на диску скінчилось ({error.done_targets}/{error.total_targets}) - "
                          f"продовжую з тим, що збережено ({len(saved_paths)}/{len(pending)})")
            screenshots_elapsed_sec = time.time() - screenshots_start_ts
            print(f"[timing] збереження скріншотів: {screenshots_elapsed_sec:.1f}с, "
                  f"збережено: {len(saved_paths)}/{len(pending)}")

            if self._cancel_event.is_set():
                print("[log] Аналіз скасовано користувачем (під час збереження скріншотів)")
                self.after(0, self._on_analysis_cancelled)
                return

            results = []
            finished_at = datetime.now().isoformat()
            video_name = os.path.basename(self.video_path) if self.video_path else ""
            video_path = self.video_path or ""
            session_frames = []

            for match, timestamp_sec, screenshot_path, filename in pending:
                if screenshot_path not in saved_paths:
                    continue
                if not os.path.exists(screenshot_path):
                    print(f"[log] Скріншот не знайдено на диску, пропускаю: {screenshot_path}")
                    continue
                results.append({
                    "time_str": format_time(timestamp_sec),
                    "time_precise": format_time_precise(timestamp_sec),
                    "timestamp_sec": timestamp_sec,
                    "description": big_first(match.description),
                    "screenshot_path": screenshot_path,
                })
                session_frames.append({
                    "id": history_store.new_record_id(),
                    "filename": filename,
                    "timestamp_sec": timestamp_sec,
                    "description": big_first(match.description),
                })

            # кадри в історії за часом відео
            session_frames.sort(key=lambda f: f["timestamp_sec"])

            if session_frames:
                session = {
                    "session_id": history_store.new_session_id(),
                    "finished_at": finished_at,
                    "video_name": video_name,
                    "video_path": video_path,
                    "frames": session_frames,
                }
                history_store.append_session(SCREENSHOTS_FOLDER, session)

            self._set_progress_async(97)

            results.sort(key=lambda r: r["timestamp_sec"])

            wall_elapsed_sec = time.time() - pipeline_start_ts
            idle_sec = self._suspend_watchdog.suspended_sec if self._suspend_watchdog else 0.0
            # час, поки комп'ютер спав, не рахую
            total_elapsed_sec = max(0.0, wall_elapsed_sec - idle_sec)
            if idle_sec >= 1.0:
                print(f"[timing] весь аналіз загалом: {total_elapsed_sec:.1f}с "
                      f"(без простою системи {idle_sec:.0f}с; за годинником минуло {wall_elapsed_sec:.1f}с)")
            else:
                print(f"[timing] весь аналіз загалом: {total_elapsed_sec:.1f}с")
            print(f"[log] Готово. Знайдено моментів: {len(results)}")

            # сповіщення, якщо користувач міг згорнути вікно
            self.after(0, lambda n=len(results): self._notify_analysis_done(n))

            self.after(0, lambda: self.show_results(results, prompt_text, total_elapsed_sec, idle_sec))

        except MissingApiKeyError:
            self.after(0, lambda: self._set_analysis_running(False))
            try:
                print("[log] Помилка: не знайдено API-ключ Gemini")
                self._set_status_async("status_error_missing_key")
                self._set_progress_async(None)
            except Exception:  # noqa: BLE001
                pass
            self.after(0, lambda: self._open_api_key_dialog(is_first_setup=True))

        except GeminiApiError as error:
            self.after(0, lambda: self._set_analysis_running(False))
            try:
                print(f"[log] Помилка Gemini ({error.kind}): {error}")
                status_key = GEMINI_ERROR_STATUS_KEYS.get(error.kind)
                if status_key:
                    self._set_status_async(status_key)
                else:
                    self._set_status_async("status_error_unknown")
                self._set_progress_async(None)
            except Exception:  # noqa: BLE001
                pass

        except Exception as error:
            # спершу розблоковую інтерфейс, щоб він не завис, навіть якщо
            # далі логування теж впаде (наприклад, диск повний)
            self.after(0, lambda: self._set_analysis_running(False))
            try:
                if isinstance(error, OSError) and error.errno == 28:
                    print(f"[log] Місце на диску скінчилось: {error}")
                else:
                    print(f"[log] Непередбачена помилка: {error}")
                self._set_status_async(self._friendly_error_key(error))
                self._set_progress_async(None)
            except Exception:  # noqa: BLE001
                pass

        finally:
            # тимчасові повні кадри видаляю
            if full_res_dir:
                shutil.rmtree(full_res_dir, ignore_errors=True)

    # ф-ція системного сповіщення, якщо вікно не активне
    def _notify_analysis_done(self, count):
        if not (notify_tools.is_available() or sys.platform == "darwin"):
            return
        try:
            window_active = self.state() != "iconic" and self.focus_displayof() is not None
        except Exception:  # noqa: BLE001
            window_active = False
        if window_active:
            return
        title = self.loc.t("notification_analysis_complete_title")
        message = self.loc.t("notification_analysis_complete_message", count=count)
        threading.Thread(target=notify_tools.notify, args=(title, message), daemon=True).start()

    # ф-ція ставить текст статусу за ключем перекладу (або прибирає його, якщо key=None)
    # ключ запам'ятовую, щоб перемалювати статус при зміні мови
    def _set_status(self, key, color=None, **kwargs):
        self._status_key = key
        self._status_kwargs = kwargs
        self._status_color = color or self._default_status_color(key)
        text = self.loc.t(key, **kwargs) if key else ""
        self.status_label.configure(text=text, text_color=self._status_color)
        self._refresh_state_badge()

    # ф-ція кольору статусу за ключем: помилка червона, готово зелена, решта сіра
    def _default_status_color(self, key):
        if key is None:
            return STATUS_COLOR_NEUTRAL
        if key.startswith("status_error") or key == "export_pdf_error":
            return STATUS_COLOR_ERROR
        if key.startswith("status_done"):
            return STATUS_COLOR_NEUTRAL
        return STATUS_COLOR_NEUTRAL

    # ф-ція підбирає зрозумілий текст помилки, технічний текст користувачу не показую
    # він лишається тільки в консолі (принт вище по коду)
    # валью еррор це коли відео не відкрилось, не забути це
    def _friendly_error_key(self, error):
        if isinstance(error, OSError) and getattr(error, "errno", None) == 28:
            return "status_error_disk_full"
        if isinstance(error, ValueError):
            return "status_error_video_open"
        return "status_error_unknown"

    # ф-ція визначає стан за ключем статусу: working, done, partial, error, stopped або None
    def _status_state(self):
        key = self._status_key
        if not key:
            return None
        working_keys = (
            "status_cutting_frames", "status_frames_cut", "status_moments_found",
            "status_analyzing_batches", "status_cutting_and_analyzing", "status_cancelling",
        )
        if key in working_keys:
            return "working"
        if key == "status_done_partial":
            return "partial"
        if key.startswith("status_done"):
            return "done"
        if key.startswith("status_error"):
            return "error"
        if key == "status_cancelled":
            return "stopped"
        return None

    # ф-ція показує або ховає плашку стану, не забути її
    def _refresh_state_badge(self):
        badge = getattr(self, "state_badge", None)
        if badge is None:
            return
        state = self._status_state()
        if state is None:
            badge.pack_forget()
            return
        colors = {
            "working": (theme.ACCENT, "#FFFFFF"),
            "done": (("#2E9E4F", "#2E9E4F"), "#FFFFFF"),
            "partial": (("#B7791F", "#B7791F"), "#FFFFFF"),
            "error": (theme.DANGER, "#FFFFFF"),
            "stopped": (theme.CHIP, theme.TEXT_MUTED),
        }
        fill_color, text_color = colors[state]
        badge.configure(
            text="  " + self.loc.t("badge_" + state) + "  ",
            fg_color=fill_color, text_color=text_color,
        )
        badge.pack(anchor="w", padx=6, pady=(0, 4), before=self.status_label)

    def _set_status_async(self, key, color=None, **kwargs):
        self.after(0, lambda: self._set_status(key, color=color, **kwargs))

    # ф-ція показує прогрес (0-100), значення плавно доганяється, не забути її
    # value=None, ховаю капсулу одразу
    # нижче цілі не опускаю, крім випадку allow_decrease=True
    # (тільки при старті нового аналізу)
    def _set_progress(self, value, allow_decrease=False):
        if value is None:
            if self._progress_anim_job is not None:
                self.after_cancel(self._progress_anim_job)
                self._progress_anim_job = None
            if self._progress_hide_job is not None:
                self.after_cancel(self._progress_hide_job)
                self._progress_hide_job = None
            self._progress_target = 0
            self._progress_displayed = 0.0
            self.progress_bar.set(0)
            self.progress_percent_label.configure(text="")
            self.progress_frame.pack_forget()
            return

        # нове значення скасовує старий таймер «сховати після 100%»
        if self._progress_hide_job is not None:
            self.after_cancel(self._progress_hide_job)
            self._progress_hide_job = None

        new_target = min(max(value, 0), 100)
        if not allow_decrease and new_target < self._progress_target:
            return
        self._progress_target = new_target

        if not self.progress_frame.winfo_ismapped():
            self.progress_frame.pack(fill="x", pady=(0, 6))

        if self._progress_anim_job is None:
            self._animate_progress_step()

    # ф-ція одного кроку анімації прогресу, зупиняється, коли вже біля цілі
    def _animate_progress_step(self):
        diff = self._progress_target - self._progress_displayed
        if abs(diff) < 0.3:
            self._progress_displayed = self._progress_target
            self._render_progress()
            self._progress_anim_job = None
            return

        self._progress_displayed += diff * PROGRESS_ANIM_SPEED
        self._render_progress()
        self._progress_anim_job = self.after(PROGRESS_ANIM_INTERVAL_MS, self._animate_progress_step)

    def _render_progress(self):
        self.progress_bar.set(self._progress_displayed / 100)
        self.progress_percent_label.configure(text=f"{round(self._progress_displayed)}%")

    def _set_progress_async(self, value):
        self.after(0, lambda: self._set_progress(value))

    def show_results(self, results, prompt_text="", elapsed_sec=None, idle_sec=0.0):
        self._set_analysis_running(False)
        elapsed_str = format_time(elapsed_sec) if elapsed_sec is not None else format_time(0)
        if idle_sec >= 60:
            self._set_status(
                "status_done_idle", count=len(results), elapsed=elapsed_str, idle=format_time(idle_sec)
            )
        else:
            self._set_status("status_done", count=len(results), elapsed=elapsed_str)
        failed = getattr(self, "_failed_batches", 0)
        if failed:
            self._set_status("status_done_partial", color=WARNING_COLOR,
                             count=len(results), elapsed=elapsed_str, failed=failed)
        self._last_prompt_text = prompt_text

        # 100% показую кілька секунд, потім ховаю
        # таймер зберігаю, щоб новий старт міг його скасувати
        self._set_progress(100)
        self._progress_hide_job = self.after(PROGRESS_HOLD_AT_100_MS, lambda: self._set_progress(None))

        self._clear_report_list()

        if not results:
            self._no_results_label = ctk.CTkLabel(
                self.report_list, text=self.loc.t("nothing_found_list"), text_color=STATUS_COLOR_NEUTRAL
            )
            self._no_results_label.pack(pady=10)

            self._photo_state = "no_results"
            self._set_caption("", self.loc.t("nothing_found_description", query=prompt_text))

            self.current_pil_image = None
            self.photo_label.destroy()
            self._create_photo_label()
            self.photo_label.configure(text=self.loc.t("nothing_found_photo"))

            self.export_pdf_button.configure(state="disabled")
            self.export_full_report_button.configure(state="disabled")
            self._refresh_submit_look()
            return

        self.export_full_report_button.configure(state="normal")

        rows = []
        for number, result in enumerate(results, start=1):
            row = self._make_report_row(result, number)
            self.report_buttons.append((row, result))
            rows.append(row)
        self._pack_rows_animated(rows)

        self.show_photo(results[0])
        self._refresh_submit_look()

    # ф-ція ставить один рядок у список, якщо його вже не знищили (новий аналіз або очищення)
    def _pack_row(self, row):
        try:
            if row.winfo_exists():
                row.pack(fill="x", pady=3, padx=3)
        except tk.TclError:
            pass

    # ф-ція ставить решту рядків одним махом
    def _pack_rest_rows(self, rows):
        for row in rows:
            self._pack_row(row)

    # ф-ція показує перші 8 рядків по черзі, решту одразу після них
    # порядок не збивається, бо затримки ростуть, а решта йде останньою
    def _pack_rows_animated(self, rows):
        animated_count = min(len(rows), 8)
        step_ms = 40
        for i in range(animated_count):
            if i == 0:
                self._pack_row(rows[0])
            else:
                self.after(i * step_ms, lambda r=rows[i]: self._pack_row(r))
        rest = rows[animated_count:]
        if rest:
            self.after(animated_count * step_ms, lambda: self._pack_rest_rows(rest))

    # ф-ція скорочує текст до ширини в пікселях, в кінці ставлю три крапки
    def _short_text_px(self, text, font, max_px):
        text = text.replace("\n", " ").strip()
        if font.measure(text) <= max_px:
            return text
        while len(text) > 1 and font.measure(text + "…") > max_px:
            text = text[:-1]
        return text.rstrip() + "…"

    # ф-ція обрізає опис по символах, щоб влізло в дві строки, не забути її
    # параметри font і max_px не використовую, лишив щоб виклик не міняти
    def _two_lines_text(self, text, font, max_px):
        text = text.replace("\n", " ").strip()
        if len(text) <= 44:
            return text
        return text[:43].rstrip() + "…"

    # ф-ція рядка звіту: номер, точний час і короткий опис, number це номер у списку
    def _make_report_row(self, result, number=1):
        row = ctk.CTkFrame(self.report_list, fg_color=CHIP_COLOR, corner_radius=14, height=84, border_width=0)
        row.pack_propagate(False)

        time_text = str(number) + ".  " + result.get("time_precise", result["time_str"])
        row.time_label = ctk.CTkLabel(
            row, text=time_text, font=self.font_report_time,
            text_color=REPORT_TIME_COLOR, anchor="w",
        )
        row.time_label.pack(fill="x", padx=10, pady=(8, 0))

        short_description = self._two_lines_text(
            result["description"], self.font_report_desc, REPORT_DESC_MAX_PX
        )
        row.desc_label = ctk.CTkLabel(
            row, text=short_description, font=self.font_report_desc, wraplength=140, justify="left",
            text_color=STATUS_COLOR_NEUTRAL, anchor="w",
        )
        row.desc_label.pack(fill="x", padx=10, pady=(0, 6))

        def on_enter(event=None):
            if self.current_result is not result:
                anim.fade_color(row, CHIP_COLOR, CHIP_HOVER_COLOR, steps=5)

        def on_leave(event=None):
            self._style_report_row(row, self.current_result is result)

        for widget in (row, row.time_label, row.desc_label):
            widget.bind("<Button-1>", lambda e, r=result: self.show_photo(r))
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)
            try:
                widget.configure(cursor="hand2")
            except Exception:  # noqa: BLE001
                pass
        return row

    # ф-ція кольору чіпа: обраний синій, інші сірі, не забути її
    def _style_report_row(self, row, is_selected):
        if is_selected:
            row.configure(border_width=2, border_color=REPORT_SELECT_BORDER)
            anim.fade_color(row, row.cget("fg_color"), CHIP_SELECTED_COLOR)
            row.time_label.configure(text_color=TEXT_COLOR_SELECTED)
            row.desc_label.configure(text_color=TEXT_COLOR_SELECTED)
        else:
            row.configure(border_width=0)
            anim.fade_color(row, row.cget("fg_color"), CHIP_COLOR, steps=5)
            row.time_label.configure(text_color=REPORT_TIME_COLOR)
            row.desc_label.configure(text_color=STATUS_COLOR_NEUTRAL)

    def show_photo(self, result):
        self.current_result = result
        self._photo_state = "image"

        # підсвічую обраний рядок звіту
        selected_btn = None
        for btn, r in self.report_buttons:
            is_selected = r is result
            self._style_report_row(btn, is_selected)
            if is_selected:
                selected_btn = btn

        if selected_btn is not None:
            self._scroll_report_to_button(selected_btn)

        self._set_caption(result.get("time_precise", result["time_str"]), result["description"])
        self.export_pdf_button.configure(state="normal")

        # відкриваю картинку один раз і зберігаю в пам'яті
        try:
            self.current_pil_image = self._load_result_image(result["screenshot_path"])
        except Exception as error:  # noqa: BLE001
            print(f"[log] Не вдалось відкрити скріншот {result['screenshot_path']}: {error}")
            self.current_pil_image = None
            self.photo_label.destroy()
            self._create_photo_label()
            self.photo_label.configure(text=self.loc.t("photo_open_error", error=error))
            return
        self.photo_label.configure(cursor="hand2")
        self._photo_fade_pending = widgets.animations_enabled()
        self._render_photo()

        # якщо відкрито перегляд на весь екран, оновлюю і його
        if self.lightbox_frame:
            self.zoom_index = 0
            self.pan_x = 0
            self.pan_y = 0
            if self.lightbox_caption_label is not None:
                self.lightbox_time_label.configure(text=result["time_str"])
                self.lightbox_caption_label.configure(text=result["description"])
                fit = getattr(self, "_lightbox_fit_caption", None)
                if fit is not None:
                    fit()
            self._render_lightbox_image()

    # ф-ція відкриває скріншот, останні кілька тримаю в пам'яті, щоб гортання було швидким
    # більше 4 не тримаю, повні кадри важкі
    def _load_result_image(self, path):
        cache = self.__dict__.setdefault("_image_cache", {})
        if path in cache:
            return cache[path]
        with Image.open(path) as opened:
            opened.load()
            image = opened.copy()
        cache[path] = image
        while len(cache) > 4:
            oldest_path = next(iter(cache))
            del cache[oldest_path]
        return image

    @staticmethod
    def _result_caption(result):
        return f"{result['time_str']} — {result['description']}"

    # ---------------- експорт у пдф ----------------

    # ф-ція зберігає поточний момент в пдф
    def export_current_pdf(self):
        if not self.current_result:
            return

        default_name = build_pdf_filename(self.current_result["time_str"])
        path = filedialog.asksaveasfilename(
            title=self.loc.t("export_pdf_dialog_title"),
            defaultextension=".pdf",
            initialfile=default_name,
            filetypes=[("PDF", "*.pdf")],
        )
        if not path:
            return

        video_name = os.path.basename(self.video_path) if self.video_path else ""
        try:
            export_frame_to_pdf(
                path,
                self.current_result["screenshot_path"],
                self.current_result.get("time_precise", self.current_result["time_str"]),
                self.current_result["description"],
                video_name=video_name,
                video_path=self.video_path or "",
                lang=self.loc.language,
            )
            self._set_status("export_pdf_success", path=os.path.basename(path))
        except Exception as error:
            self._set_status("export_pdf_error", error=error)

    # ф-ція зберігає весь звіт в один пдф, по сторінці на момент
    def export_full_report_pdf(self):
        if not self.report_buttons:
            return

        results = [result for _, result in self.report_buttons]
        default_name = build_full_report_filename()
        path = filedialog.asksaveasfilename(
            title=self.loc.t("export_pdf_dialog_title"),
            defaultextension=".pdf",
            initialfile=default_name,
            filetypes=[("PDF", "*.pdf")],
        )
        if not path:
            return

        video_name = os.path.basename(self.video_path) if self.video_path else ""
        try:
            export_report_to_pdf(path, results, video_name=video_name,
                                 video_path=self.video_path or "", lang=self.loc.language)
            self._set_status("export_pdf_success", path=os.path.basename(path))
        except Exception as error:
            self._set_status("export_pdf_error", error=error)

    # ---------------- показ фото ----------------

    def _on_photo_container_resize(self, event=None):
        if event is not None:
            self._fit_description_width(event.width)
        # перерахунок розміру з затримкою, щоб не гальмувало під час розтягування вікна
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(RESIZE_DEBOUNCE_MS, self._render_photo)

    # ф-ція зменшеної копії кадру для головного вікна (повний кадр потрібен тільки
    # для перегляду на весь екран); без цього кожне розтягування вікна зменшує
    # повний кадр з нуля, і на маку це гальмує
    def _photo_source(self):
        image = self.current_pil_image
        cached = getattr(self, "_photo_source_cache", None)
        if cached is not None and cached[0] is image:
            return cached[1]
        longest = max(image.size)
        small = image
        if longest > PHOTO_SOURCE_MAX:
            scale = PHOTO_SOURCE_MAX / longest
            small = image.resize(
                (max(1, int(image.width * scale)), max(1, int(image.height * scale))),
                Image.BILINEAR,
            )
        self._photo_source_cache = (image, small)
        return small

    # ф-ція зупиняє появу скріншота, якщо вона йде
    def _cancel_photo_fade(self):
        self._photo_fade_generation += 1
        if self._photo_fade_job is not None:
            try:
                self.after_cancel(self._photo_fade_job)
            except tk.TclError:
                pass
            self._photo_fade_job = None
        self._photo_fade_pending = False
        self._photo_fade_frames = None
        self._photo_fade_queue = None

    # ф-ція готує кадри у фоновому потоці
    def _prepare_photo_fade(
        self, frames_queue, source, width, height, bg_color, generation
    ):
        try:
            frames = anim.make_fade_frames(source, (width, height), bg_color)
            result = (generation, frames, None)
        except Exception as error:  # noqa: BLE001 - якщо не вийшло, покажу фото без ефекту
            result = (generation, None, error)
        frames_queue.put(result)

    # ф-ція запускає підготовку появи скріншота
    def _start_photo_fade(self, source, width, height):
        generation = self._photo_fade_generation
        frames_queue = queue.Queue(maxsize=1)
        self._photo_fade_queue = frames_queue
        self._photo_fade_width = width
        self._photo_fade_height = height
        bg_color = widgets.pick_color(theme.FIELD)

        thread = threading.Thread(
            target=self._prepare_photo_fade,
            args=(frames_queue, source, width, height, bg_color, generation),
            daemon=True,
        )
        thread.start()
        self._photo_fade_job = self.after(
            10, lambda: self._wait_photo_fade(generation)
        )

    # ф-ція перевіряє, чи вже готові кадри для появи
    def _wait_photo_fade(self, generation):
        self._photo_fade_job = None
        if self._closing or generation != self._photo_fade_generation:
            return

        frames_queue = self._photo_fade_queue
        if frames_queue is None:
            return

        try:
            result_generation, frames, error = frames_queue.get_nowait()
        except queue.Empty:
            self._photo_fade_job = self.after(
                10, lambda: self._wait_photo_fade(generation)
            )
            return

        if result_generation != self._photo_fade_generation:
            return

        self._photo_fade_queue = None
        if error is not None or not frames:
            if error is not None:
                logger.debug("Не вдалося підготувати появу скріншота: %s", error)
            self._render_photo()
            return

        self._photo_fade_frames = frames
        self._photo_fade_step(
            0, self._photo_fade_width, self._photo_fade_height, generation
        )

    # ф-ція показує один кадр появи скріншота
    def _photo_fade_step(self, index, width, height, generation):
        self._photo_fade_job = None
        if self._closing or generation != self._photo_fade_generation:
            return
        if self.current_pil_image is None:
            return

        try:
            if not self.photo_label.winfo_exists():
                return
            if index >= len(self._photo_fade_frames):
                self._render_photo()
                return

            frame = self._photo_fade_frames[index]
            ctk_image = ctk.CTkImage(
                light_image=frame, dark_image=frame, size=(width, height)
            )
            self.photo_label.configure(image=ctk_image, text="")
            self.photo_label.image = ctk_image
        except tk.TclError:
            return

        self._photo_fade_job = self.after(
            anim.PHOTO_FADE_STEP_MS,
            lambda: self._photo_fade_step(index + 1, width, height, generation),
        )

    def _render_photo(self):
        fade_wanted = self._photo_fade_pending
        self._cancel_photo_fade()
        self._resize_job = None
        if self.current_pil_image is None:
            return

        container_w = self.photo_container.winfo_width() - 2 * PHOTO_PADDING
        container_h = self.photo_container.winfo_height() - 2 * PHOTO_PADDING
        fitted = self._fit_image(self.current_pil_image, container_w, container_h)
        if fitted is None:
            return

        new_w, new_h = fitted
        source = self._photo_source()
        if fade_wanted:
            self._start_photo_fade(source, new_w, new_h)
            return
        ctk_image = ctk.CTkImage(
            light_image=source,
            dark_image=source,
            size=(new_w, new_h),
        )
        self.photo_label.configure(image=ctk_image, text="")
        self.photo_label.image = ctk_image  # без цього картинка зникне

    # ф-ція розміру картинки, щоб вона цілком влізла і не спотворилась
    @staticmethod
    def _fit_image(pil_image, available_w, available_h, min_size=50):
        if available_w < min_size or available_h < min_size:
            return None

        img_w, img_h = pil_image.size
        if img_w <= 0 or img_h <= 0:
            return None

        scale = min(available_w / img_w, available_h / img_h)
        new_w = max(1, int(img_w * scale))
        new_h = max(1, int(img_h * scale))
        return new_w, new_h

    # ф-ція прокручує список звіту, щоб вибраний рядок було видно
    def _scroll_report_to_button(self, btn):
        canvas = getattr(self.report_list, "_parent_canvas", None)
        if canvas is None:
            return

        self.report_list.update_idletasks()
        bbox = canvas.bbox("all")
        if not bbox:
            return

        total_height = bbox[3] - bbox[1]
        if total_height <= 0:
            return

        btn_top = btn.winfo_y()
        btn_bottom = btn_top + btn.winfo_height()

        canvas_height = canvas.winfo_height()
        visible_top = canvas.yview()[0] * total_height
        visible_bottom = visible_top + canvas_height

        if btn_top < visible_top:
            canvas.yview_moveto(btn_top / total_height)
        elif btn_bottom > visible_bottom:
            new_top = max(0, btn_bottom - canvas_height)
            canvas.yview_moveto(new_top / total_height)

    # ---------------- перегляд на весь екран ----------------

    def toggle_lightbox(self, event=None):
        if self.current_pil_image is None:
            return
        if self.lightbox_frame:
            self.close_lightbox()
        else:
            self.open_lightbox()

    def open_lightbox(self):
        self.zoom_index = 0
        self.pan_x = 0
        self.pan_y = 0
        self._drag_start = None
        self.lightbox_image_item = None

        # темна підкладка на все вікно
        self.lightbox_frame = ctk.CTkFrame(self, fg_color=LIGHTBOX_BG_COLOR, corner_radius=0)
        self.lightbox_frame.place(x=0, y=0, relwidth=1, relheight=1)
        self.lightbox_frame.bind("<Button-1>", lambda e: self.close_lightbox())

        # верхня панель: «Закрити» зліва, масштаб справа, підпис по центру
        controls = ctk.CTkFrame(self.lightbox_frame, fg_color="transparent", height=48)
        controls.pack(fill="x", padx=20, pady=15)
        controls.pack_propagate(False)

        ctk.CTkButton(
            controls, text=self.loc.t("lightbox_close"), width=100, command=self.close_lightbox
        ).pack(side="left")

        ctk.CTkButton(
            controls, text="+", width=40, command=self.zoom_in
        ).pack(side="right", padx=(5, 0))

        self.zoom_label = ctk.CTkLabel(
            controls, text="100%", width=60,
            text_color="white", font=self.font_report_text_big,
        )
        self.zoom_label.pack(side="right", padx=5)

        ctk.CTkButton(
            controls, text="-", width=40, command=self.zoom_out
        ).pack(side="right", padx=(0, 5))

        time_text = self.current_result["time_str"] if self.current_result else ""
        desc_text = self.current_result["description"] if self.current_result else ""
        caption_frame = ctk.CTkFrame(controls, fg_color="transparent")
        caption_frame.place(relx=0.5, rely=0.5, anchor="center")
        self.lightbox_time_label = ctk.CTkLabel(
            caption_frame, text=time_text, width=90, font=self.font_report_time_big,
            text_color="white", anchor="w", justify="left",
        )
        self.lightbox_time_label.grid(row=0, column=0, sticky="nw", padx=(0, 10))
        self.lightbox_caption_label = ctk.CTkLabel(
            caption_frame, text=desc_text, font=self.font_report_text_big,
            text_color="white", anchor="w", justify="left", wraplength=500,
        )
        self.lightbox_caption_label.grid(row=0, column=1, sticky="nw")

        # ф-ція підганяє ширину і висоту підпису під панель
        def fit_caption(event=None):
            label = self.lightbox_caption_label
            if label is None or not label.winfo_exists():
                return
            width = event.width if event is not None else controls.winfo_width()
            label.configure(wraplength=max(200, width - 2 * 200 - 100))
            caption_frame.update_idletasks()
            needed = max(48, caption_frame.winfo_reqheight() + 8)
            if abs(int(controls.cget("height")) - needed) > 1:
                controls.configure(height=needed)

        self._lightbox_fit_caption = fit_caption
        controls.bind("<Configure>", fit_caption)

        self.lightbox_canvas = tk.Canvas(
            self.lightbox_frame, bg=LIGHTBOX_BG_COLOR, highlightthickness=0
        )
        self.lightbox_canvas.pack(
            fill="both", expand=True, padx=LIGHTBOX_PADDING, pady=(0, LIGHTBOX_PADDING)
        )
        self.lightbox_canvas.bind("<Button-1>", self._on_lightbox_press)
        self.lightbox_canvas.bind("<B1-Motion>", self._on_lightbox_drag)
        self.lightbox_canvas.bind("<Configure>", self._on_lightbox_resize)

        self.lightbox_frame.lift()
        self._render_lightbox_image()

    def close_lightbox(self):
        if self.lightbox_frame:
            self.lightbox_frame.destroy()
        self.lightbox_frame = None
        self.lightbox_canvas = None
        self.lightbox_image_item = None
        self.lightbox_caption_label = None
        self.lightbox_time_label = None

    def zoom_in(self):
        if self.zoom_index < len(ZOOM_LEVELS) - 1:
            self.zoom_index += 1
            self.pan_x = 0
            self.pan_y = 0
            self._render_lightbox_image()

    def zoom_out(self):
        if self.zoom_index > 0:
            self.zoom_index -= 1
            self.pan_x = 0
            self.pan_y = 0
            self._render_lightbox_image()

    def _on_lightbox_press(self, event):
        self._drag_start = (event.x, event.y)

    def _on_lightbox_drag(self, event):
        if self._drag_start is None or self.lightbox_image_item is None:
            return
        dx = event.x - self._drag_start[0]
        dy = event.y - self._drag_start[1]
        self.pan_x += dx
        self.pan_y += dy
        self._drag_start = (event.x, event.y)
        # рухаю картинку без повного перемалювання
        self.lightbox_canvas.move(self.lightbox_image_item, dx, dy)

    def _on_lightbox_resize(self, event=None):
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(RESIZE_DEBOUNCE_MS, self._render_lightbox_image)

    def _render_lightbox_image(self):
        self._resize_job = None
        if not self.lightbox_frame or self.current_pil_image is None:
            return

        canvas_w = self.lightbox_canvas.winfo_width()
        canvas_h = self.lightbox_canvas.winfo_height()
        fitted = self._fit_image(self.current_pil_image, canvas_w, canvas_h)
        if fitted is None:
            return
        base_w, base_h = fitted

        zoom = ZOOM_LEVELS[self.zoom_index]
        new_w = max(1, int(base_w * zoom))
        new_h = max(1, int(base_h * zoom))

        resized_image = self.current_pil_image.resize((new_w, new_h), Image.BILINEAR)
        self.lightbox_photo = ImageTk.PhotoImage(resized_image)

        center_x = canvas_w / 2 + self.pan_x
        center_y = canvas_h / 2 + self.pan_y

        self.lightbox_canvas.delete("all")
        self.lightbox_image_item = self.lightbox_canvas.create_image(
            center_x, center_y, anchor="center", image=self.lightbox_photo
        )

        self.zoom_label.configure(text=f"{int(zoom * 100)}%")


if __name__ == "__main__":
    # потрібно для зібраного ехе на віндовс, інакше дочірні процеси відкривають вікна
    import multiprocessing
    multiprocessing.freeze_support()

    app = App()
    try:
        app.mainloop()
    except KeyboardInterrupt:
        # Ctrl+C або «Стоп» у пайчарм минає WM_DELETE_WINDOW, тому закриваю тут
        logger.info("Отримано KeyboardInterrupt (Ctrl+C / Stop) - завершую")
        app.quit()
    logger.info("Головний цикл завершено, закриваю вікно")
    app.shutdown()
    print("[log] Вікно закрито, програма завершується нормально")

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com