from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor

from .figure_assets import FigureAsset, normalize_figure_caption


def insert_paper_figure_into_docx(doc: Document, asset: FigureAsset, width_inches: float = 5.6) -> bool:
    """Insert an extracted paper figure with provenance and reuse warning."""
    image_path = Path(asset.image_path)
    if not image_path.exists():
        return False

    img_para = doc.add_paragraph()
    img_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    img_para.add_run().add_picture(str(image_path), width=Inches(width_inches))

    caption = normalize_figure_caption(asset.caption)
    cap_para = doc.add_paragraph()
    cap_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap_run = cap_para.add_run(f"图：{caption}")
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
