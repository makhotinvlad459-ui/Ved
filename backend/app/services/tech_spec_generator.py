# backend/app/services/tech_spec_generator.py
"""
Генератор PDF с техописанием товара.
Использует reportlab + Pillow (для конвертации WebP → PNG).
"""
import io
import os
from typing import Optional

import httpx
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image,
)


# ------------------------------------------------------------
# Шрифты с кириллицей
# ------------------------------------------------------------
_FONT_CANDIDATES = [
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/dejavu/DejaVuSans.ttf",
     "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
    ("/app/app/templates/fonts/DejaVuSans.ttf",
     "/app/app/templates/fonts/DejaVuSans-Bold.ttf"),
]

BASE_FONT = "Helvetica"
BOLD_FONT = "Helvetica-Bold"
for regular, bold in _FONT_CANDIDATES:
    if os.path.exists(regular) and os.path.exists(bold):
        pdfmetrics.registerFont(TTFont("DejaVu", regular))
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", bold))
        BASE_FONT = "DejaVu"
        BOLD_FONT = "DejaVu-Bold"
        break


# Порядок полей в таблице
FIELD_ORDER = [
    "Наименование",
    "Назначение",
    "Материал",
    "Ключевые параметры",
    "Модель/артикул",
    "Производитель",
]


# ------------------------------------------------------------
# Скачивание картинки
# ------------------------------------------------------------
def _download_image(url: str, timeout: float = 15.0) -> Optional[io.BytesIO]:
    """
    Скачивает картинку, конвертирует в PNG (если нужно) и возвращает BytesIO.
    Поддерживает JPEG/PNG/WebP через Pillow.
    """
    if not url:
        return None
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
            content = resp.content
    except Exception as e:
        print(f"⚠️ Не удалось скачать картинку {url}: {e}")
        return None

    try:
        img = PILImage.open(io.BytesIO(content))
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        return buf
    except Exception as e:
        print(f"⚠️ Не удалось обработать картинку {url}: {e}")
        return None


# ------------------------------------------------------------
# Генерация PDF
# ------------------------------------------------------------
def generate_tech_spec_pdf(
    product_name: str,
    structured: dict,
    source_url: str,
    output_path: str,
    image_url: Optional[str] = None,
) -> str:
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TitleRu", parent=styles["Title"],
        fontName=BOLD_FONT, fontSize=16, spaceAfter=8,
    )
    subtitle_style = ParagraphStyle(
        "SubRu", parent=styles["Normal"],
        fontName=BOLD_FONT, fontSize=11, spaceAfter=4,
    )
    normal = ParagraphStyle(
        "NormalRu", parent=styles["Normal"],
        fontName=BASE_FONT, fontSize=10, leading=14,
    )
    small = ParagraphStyle(
        "SmallRu", parent=styles["Normal"],
        fontName=BASE_FONT, fontSize=8, textColor=colors.grey,
    )

    story = []

    # Заголовок
    story.append(Paragraph("ТЕХНИЧЕСКОЕ ОПИСАНИЕ ТОВАРА", title_style))
    story.append(Paragraph(product_name, subtitle_style))
    story.append(Spacer(1, 6 * mm))

    # Фото
    if image_url:
        img_buf = _download_image(image_url)
        if img_buf:
            try:
                img = Image(img_buf)
                img._restrictSize(80 * mm, 70 * mm)
                img.hAlign = "CENTER"
                story.append(img)
                story.append(Spacer(1, 6 * mm))
            except Exception as e:
                print(f"⚠️ Не удалось вставить картинку в PDF: {e}")

    # Таблица полей (сначала FIELD_ORDER, потом остальные)
    rows = []
    for key in FIELD_ORDER:
        if key in structured:
            rows.append([
                Paragraph(f"<b>{key}</b>", normal),
                Paragraph(str(structured[key]), normal),
            ])
    for key, value in structured.items():
        if key not in FIELD_ORDER:
            rows.append([
                Paragraph(f"<b>{key}</b>", normal),
                Paragraph(str(value), normal),
            ])

    table = Table(rows, colWidths=[45 * mm, 125 * mm])
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(table)

    # Источник
    story.append(Spacer(1, 10 * mm))
    story.append(Paragraph(
        f"Источник данных: <link href='{source_url}'>{source_url}</link>",
        small,
    ))

    doc.build(story)
    return output_path