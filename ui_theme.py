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

# ui_theme.py, тут кольори і розміри нового вигляду програми
#
# усі кольори це пари (світла тема, темна тема)
# ф-ція apply_to_customtkinter підміняє стандартні кольори віджетів

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import customtkinter as ctk

# фон вікна і картки
BG = ("#EEF1F7", "#0E1424")
CARD = ("#FFFFFF", "#151C32")
CARD_ALT = ("#F1F4FA", "#1B2440")
FIELD = ("#E8ECF4", "#0B1020")
LINE = ("#D3DAE8", "#27304D")

# текст
TEXT = ("#1A2233", "#EAEFF8")
TEXT_MUTED = ("#5E6B82", "#98A3BC")

# синій акцент
ACCENT = ("#2467C4", "#1F66B8")
ACCENT_PRESSED = ("#1B539F", "#17539A")
RING = ("#6FA8EE", "#7FB2F0")

# стани: небезпека, підказка, успіх
DANGER = "#C0392B"
DANGER_PRESSED = "#A93226"
DANGER_TEXT = ("#C0392B", "#FF6B60")
WARNING = ("#D68A00", "#F5B942")
GOOD = "#33C761"

# бордова кнопка «Налаштування»
MAROON = ("#8A2A3E", "#7B2335")
MAROON_PRESSED = ("#701F31", "#651C2B")
ON_MAROON = "#FFFFFF"
ON_MAROON_MUTED = ("#F1D5DB", "#E3B7C0")

# сіра кнопка старту, поки відео не обрано
INACTIVE = ("#CBD2E0", "#242D4A")
INACTIVE_HOVER = ("#BFC8DA", "#2B3556")
INACTIVE_TEXT = ("#6B7690", "#8D98B3")

# чіпи з часом у звіті
CHIP = ("#E4E9F3", "#1E2845")
CHIP_HOVER = ("#D5DDEC", "#27345A")

# заокруглення
CARD_RADIUS = 18
FIELD_RADIUS = 14
BUTTON_RADIUS = 14


# ф-ція ставить одне значення в тему кастомтікінтер, якщо такий віджет є
def _set_value(widget_name, key, value):
    block = ctk.ThemeManager.theme.get(widget_name)
    if block is None:
        return
    block[key] = value


# ф-ція кольорів вікон і рамок
def _apply_window_colors():
    _set_value("CTk", "fg_color", BG)
    _set_value("CTkToplevel", "fg_color", BG)
    _set_value("CTkFrame", "fg_color", CARD)
    _set_value("CTkFrame", "top_fg_color", CARD_ALT)
    _set_value("CTkFrame", "border_color", LINE)
    _set_value("CTkFrame", "corner_radius", FIELD_RADIUS)
    _set_value("CTkLabel", "text_color", TEXT)


# ф-ція кольорів кнопок і галочок
def _apply_button_colors():
    _set_value("CTkButton", "corner_radius", BUTTON_RADIUS)
    _set_value("CTkButton", "fg_color", ACCENT)
    _set_value("CTkButton", "hover_color", ACCENT_PRESSED)
    _set_value("CTkButton", "border_color", LINE)
    _set_value("CTkButton", "text_color", "#FFFFFF")
    _set_value("CTkButton", "text_color_disabled", ("#9AA6BF", "#6B7690"))
    _set_value("CTkCheckBox", "fg_color", ACCENT)
    _set_value("CTkCheckBox", "hover_color", ACCENT_PRESSED)
    _set_value("CTkCheckBox", "border_color", TEXT_MUTED)
    _set_value("CTkCheckBox", "text_color", TEXT)


# ф-ція кольорів полів вводу, слайдера і скролбарів
def _apply_input_colors():
    _set_value("CTkTextbox", "fg_color", FIELD)
    _set_value("CTkTextbox", "text_color", TEXT)
    _set_value("CTkTextbox", "border_color", LINE)
    _set_value("CTkTextbox", "corner_radius", FIELD_RADIUS)
    _set_value("CTkEntry", "fg_color", FIELD)
    _set_value("CTkEntry", "border_color", LINE)
    _set_value("CTkEntry", "text_color", TEXT)
    _set_value("CTkEntry", "placeholder_text_color", TEXT_MUTED)
    _set_value("CTkSlider", "progress_color", ACCENT)
    _set_value("CTkSlider", "button_color", ACCENT)
    _set_value("CTkSlider", "button_hover_color", ACCENT_PRESSED)
    _set_value("CTkProgressBar", "fg_color", FIELD)
    _set_value("CTkProgressBar", "progress_color", ACCENT)
    _set_value("CTkScrollbar", "button_color", LINE)
    _set_value("CTkScrollbar", "button_hover_color", TEXT_MUTED)


# ф-ція, яку викликаю один раз після set_default_color_theme, не забути її
def apply_to_customtkinter():
    _apply_window_colors()
    _apply_button_colors()
    _apply_input_colors()