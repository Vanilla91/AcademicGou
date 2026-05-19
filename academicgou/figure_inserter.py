from __future__ import annotations

import logging
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.image.exceptions import UnrecognizedImageError
from docx.shared import Inches, Pt, RGBColor

from .figure_assets import FigureAsset, normalize_figure_caption

logger = logging.getLogger(__name__)

_DOC_FIGURE_COUNTER_ATTR = "_academicgou_figure_counter"


def _next_doc_figure_number(doc: Document) -> int:
    value = int(getattr(doc, _DOC_FIGURE_COUNTER_ATTR, 0)) + 1
    setattr(doc, _DOC_FIGURE_COUNTER_ATTR, value)
    return value


def insert_paper_figure_into_docx(
    doc: Document,
    asset: FigureAsset,
    width_inches: float = 5.6,
    figure_number: int | None = None,
) -> bool:
    """Insert an extracted paper figure with caption, provenance, and reuse warning."""
    image_path = Path(asset.image_path)
    if not image_path.exists():
        return False

    img_para = doc.add_paragraph()
    img_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    try:
        img_para.add_run().add_picture(str(image_path), width=Inches(width_inches))
    except UnrecognizedImageError:
        converted_path = _convert_image_for_docx(image_path)
        if not converted_path:
            logger.info("Skipping unsupported paper figure image: %s", image_path)
            return False
        img_para.add_run().add_picture(str(converted_path), width=Inches(width_inches))
    except Exception as exc:
        logger.info("Skipping paper figure image %s: %s", image_path, exc)
        return False

    caption = normalize_figure_caption(
        asset.caption,
        fallback=f"引自文献[{asset.source_ref_index}]: {asset.source_title[:80]}",
    )
    cap_para = doc.add_paragraph()
    cap_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    number = figure_number if figure_number is not None else _next_doc_figure_number(doc)
    cap_run = cap_para.add_run(f"图 {number} {caption}")
    cap_run.font.size = Pt(10)
    cap_run.font.bold = True
    cap_run.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

    source_bits = [f"来源：参考文献[{asset.source_ref_index}]"]
    if asset.page:
        source_bits.append(f"第 {asset.page} 页")
    if asset.source_doi:
        source_bits.append(f"DOI: {asset.source_doi}")
    elif asset.source_url:
        source_bits.append(asset.source_url)

    source_para = doc.add_paragraph()
    source_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    source_run = source_para.add_run("；".join(source_bits))
    source_run.font.size = Pt(9)
    source_run.font.italic = True
    source_run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
    return True


def _convert_image_for_docx(image_path: Path) -> Path | None:
    """Convert uncommon PDF-extracted image variants into PNG for python-docx."""
    try:
        from PIL import Image
    except Exception as exc:
        logger.info("Pillow unavailable; cannot convert unsupported figure %s: %s", image_path, exc)
        return None

    try:
        converted_dir = image_path.parent / "_docx_converted"
        converted_dir.mkdir(parents=True, exist_ok=True)
        converted_path = converted_dir / f"{image_path.stem}.png"
        with Image.open(image_path) as img:
            if img.mode not in {"RGB", "RGBA"}:
                img = img.convert("RGB")
            elif img.mode == "RGBA":
                # Preserve transparency for PNG while normalizing the container.
                img = img.copy()
            else:
                img = img.copy()
            img.save(converted_path, format="PNG")
        return converted_path if converted_path.exists() and converted_path.stat().st_size > 0 else None
    except Exception as exc:
        logger.info("Image conversion failed for %s: %s", image_path, exc)
        return None
