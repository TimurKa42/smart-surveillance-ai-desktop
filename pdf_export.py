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

# pdf_export.py (десктопна версія)
# пдф-звіт зі скріншотами знайдених моментів: час у відео,
# опис від джеміні і номер моменту
# є два режими:
# export_frame_to_pdf() - пдф з одним моментом
# export_report_to_pdf() - пдф з усіма моментами, по одній сторінці на кожен
# окремий модуль без інтерфейсу
# беру бібліотеку фпдф2 (як у мобільній версії)

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import os
from datetime import datetime

from fpdf import FPDF
from PIL import Image

from localization import Localization

# кирилиця: шукаю системний ттф-шрифт, беру перший знайдений
# нічого нема - хелветика
_FONT_CANDIDATES = [
    # віндовс
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"),
    # мак
    ("/System/Library/Fonts/Supplemental/Arial.ttf",
     "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ("/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf"),
    # лінукс
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
]


# ф-ція шукає звичайний і жирний шрифт на диску, не забути її викликати
# якщо нічого немає, повертає (None, None)
def _find_cyrillic_font():
    for regular_path, bold_path in _FONT_CANDIDATES:
        if os.path.exists(regular_path):
            if os.path.exists(bold_path):
                return regular_path, bold_path
            return regular_path, regular_path
    return None, None


# тексти для пдф лежать у localization.py (ключі pdf_*)
# тут тільки беру перекладача потрібною мовою
def _translator(lang):
    return Localization(lang).t


PAGE_W = 210.0  # ширина А4, мм
PAGE_H = 297.0  # висота А4, мм
MARGIN = 18.0   # відступ від краю, мм


# ф-ція ріже дуже довге слово (наприклад шлях без пробілів) на шматки
def _split_long_word(word, pdf, max_width):
    pieces = []
    current = ""
    for char in word:
        if pdf.get_string_width(current + char) <= max_width:
            current += char
        else:
            pieces.append(current)
            current = char
    if current:
        pieces.append(current)
    return pieces


# ф-ція ділить текст на рядки, щоб кожен вміщався в max_width
def _wrap_text(text, pdf, max_width):
    words = text.split()
    lines = []
    current = ""
    for word in words:
        if pdf.get_string_width(word) > max_width:
            if current:
                lines.append(current)
                current = ""
            pieces = _split_long_word(word, pdf, max_width)
            lines.extend(pieces[:-1])
            current = pieces[-1]
            continue
        candidate = f"{current} {word}".strip()
        if pdf.get_string_width(candidate) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


# ф-ція чистить текст, якщо шрифт без кирилиці (хелветика)
# не забути її
def _clean_text(text, font_name):
    if font_name == "Helvetica":
        return text.encode("latin-1", errors="replace").decode("latin-1")
    return text


# ф-ція малює текст рядками з переносом
def _draw_lines(pdf, text, width, height):
    for line in _wrap_text(text, pdf, width):
        pdf.cell(width, height, line, new_x="LMARGIN", new_y="NEXT")


# ф-ція ділить опис на рядки по абзацах
def _split_description(description, pdf, max_width):
    lines = []
    for paragraph in description.splitlines() or [description]:
        lines.extend(_wrap_text(paragraph, pdf, max_width))
    return lines


# ф-ція створює новий пдф з полями і шрифтом
# повертає (pdf, назва_шрифту)
def _make_pdf():
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=MARGIN)
    pdf.set_margins(MARGIN, MARGIN, MARGIN)

    regular_path, bold_path = _find_cyrillic_font()
    if regular_path:
        pdf.add_font("Report", "", regular_path)
        pdf.add_font("Report", "B", bold_path)
        font_name = "Report"
    else:
        font_name = "Helvetica"

    return pdf, font_name


# ф-ція малює одну сторінку звіту: заголовок, дані, фото і опис
# її викликають export_frame_to_pdf і export_report_to_pdf, не забути
# висоту фото рахую від місця під опис
def _render_frame_page(pdf, font_name, time_str, description, image_path,
                        video_name="", video_path="", frame_index=None,
                        heading=None, lang="ua"):
    content_width = PAGE_W - 2 * MARGIN
    t = _translator(lang)
    if heading is None:
        heading = t("pdf_heading_frame")

    # заголовок
    pdf.set_font(font_name, "B", 16)
    pdf.cell(content_width, 9, _clean_text(heading, font_name), new_x="LMARGIN", new_y="NEXT")

    pdf.set_draw_color(190, 190, 190)
    y = pdf.get_y() + 2
    pdf.line(MARGIN, y, PAGE_W - MARGIN, y)
    pdf.set_y(y + 6)

    # дані про момент: час, номер, відео, дата
    pdf.set_font(font_name, "", 11)
    meta_lines = [t("pdf_time", value=time_str)]
    if frame_index is not None:
        meta_lines.append(t("pdf_moment", value=frame_index))
    if video_name:
        meta_lines.append(t("pdf_video", value=video_name))
    if video_path:
        meta_lines.append(t("pdf_video_path", value=video_path))
    meta_lines.append(t("pdf_created", value=datetime.now().strftime('%Y-%m-%d %H:%M:%S')))

    for line in meta_lines:
        _draw_lines(pdf, _clean_text(line, font_name), content_width, 6)
    pdf.ln(2)

    # опис готую наперед
    description = _clean_text(description or "-", font_name)
    description_lines = _split_description(description, pdf, content_width)
    description_height = 7 + 6 * len(description_lines) + 8

    # картинка
    if image_path and os.path.exists(image_path):
        try:
            with Image.open(image_path) as img:
                img_w, img_h = img.size
            aspect = img_h / float(img_w)

            space_left = PAGE_H - MARGIN - pdf.get_y()
            max_img_w = content_width
            max_img_h = min(PAGE_H * 0.55, space_left - description_height)
            max_img_h = max(max_img_h, 40.0)
            draw_w = max_img_w
            draw_h = draw_w * aspect
            if draw_h > max_img_h:
                draw_h = max_img_h
                draw_w = draw_h / aspect

            x = MARGIN + (content_width - draw_w) / 2
            pdf.image(image_path, x=x, y=pdf.get_y(), w=draw_w, h=draw_h)
            pdf.set_y(pdf.get_y() + draw_h + 8)
        except Exception:
            pdf.set_font(font_name, "", 10)
            pdf.cell(content_width, 10, _clean_text(t("pdf_image_failed"), font_name),
                     new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.set_font(font_name, "", 10)
        pdf.cell(content_width, 10, _clean_text(t("pdf_image_missing"), font_name),
                 new_x="LMARGIN", new_y="NEXT")

    # опис від джеміні
    pdf.set_font(font_name, "B", 12)
    pdf.cell(content_width, 7, _clean_text(t("pdf_description"), font_name),
             new_x="LMARGIN", new_y="NEXT")

    pdf.set_font(font_name, "", 11)
    for line in description_lines:
        pdf.cell(content_width, 6, line, new_x="LMARGIN", new_y="NEXT")


# ф-ція створює пдф з одним моментом (скріншот + дані)
# output_path - куди зберегти пдф
# image_path - шлях до скріншота
# time_str - час у відео, формат ГГ:ХХ:СС
# description - опис від джеміні
# video_name - назва відео (необов'язково)
# video_path - повний шлях до відео (необов'язково)
# frame_index - номер моменту, з 1 (необов'язково)
# lang - мова тексту в пдф: "ua" або "en"
def export_frame_to_pdf(output_path, image_path, time_str, description,
                         video_name="", video_path="", frame_index=None,
                         lang="ua"):
    pdf, font_name = _make_pdf()
    pdf.add_page()
    _render_frame_page(pdf, font_name, time_str, description, image_path,
                        video_name, video_path, frame_index, lang=lang)
    pdf.output(output_path)
    return output_path


# ф-ція створює один пдф з усіма знайденими моментами, по одній сторінці на кожен
# порядок такий самий, як у списку в програмі
# results - список словників: {"time_str", "description", "screenshot_path"}
# video_name - назва відео (необов'язково)
# video_path - повний шлях до відео (необов'язково)
def export_report_to_pdf(output_path, results, video_name="", video_path="",
                         lang="ua"):
    pdf, font_name = _make_pdf()

    for i, result in enumerate(results, start=1):
        pdf.add_page()
        _render_frame_page(
            pdf, font_name,
            time_str=result.get("time_precise", result["time_str"]),
            description=result["description"],
            image_path=result.get("screenshot_path"),
            video_name=video_name,
            video_path=video_path,
            frame_index=i,
            heading=_translator(lang)("pdf_heading_report", i=i, n=len(results)),
            lang=lang,
        )

    pdf.output(output_path)
    return output_path


# ф-ція робить ім'я файлу з часом і міткою часу
def build_pdf_filename(time_str, frame_index=None):
    safe_time = time_str.replace(":", "-")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if frame_index is not None:
        return f"report_{safe_time}_frame{frame_index}_{stamp}.pdf"
    return f"report_{safe_time}_{stamp}.pdf"


# ф-ція робить ім'я файлу для звіту з усіма моментами
def build_full_report_filename():
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"report_full_{stamp}.pdf"

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com