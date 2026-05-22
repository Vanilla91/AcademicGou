from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import List, Optional

from .figure_assets import FigureAsset, normalize_figure_caption
from .models import Paper

logger = logging.getLogger(__name__)


CAPTION_PREFIX_RE = re.compile(r"(?i)^\s*(?:fig(?:ure)?\.?\s*\d+[a-z]?|\u56fe\s*\d+[a-z]?)\b")
CAPTION_BOUNDARY_RE = re.compile(
    r"(?i)^\s*(?:fig(?:ure)?\.?\s*\d+[a-z]?|\u56fe\s*\d+[a-z]?|table\s*\d+[a-z]?|\u8868\s*\d+[a-z]?|"
    r"references?|acknowledg(?:e)?ments?|abstract|keywords?|introduction|conclusions?)\b"
)


def extract_figures_from_pdf(
    pdf_path: Path,
    paper: Paper,
    source_ref_index: int,
    output_dir: Path,
    max_figures: Optional[int] = 3,
) -> List[FigureAsset]:
    """Extract raster figures from a PDF with traceable source metadata."""
    try:
        import fitz  # PyMuPDF
    except Exception as exc:
        logger.info("PyMuPDF unavailable; skipping figure extraction: %s", exc)
        return []

    if not pdf_path.exists():
        return []

    output_dir.mkdir(parents=True, exist_ok=True)
    assets: List[FigureAsset] = []
    seen_hashes: set[str] = set()

    try:
        doc = fitz.open(str(pdf_path))
    except Exception as exc:
        logger.info("Cannot open PDF for figure extraction %s: %s", pdf_path, exc)
        return []

    try:
        for page_index in range(len(doc)):
            if max_figures is not None and len(assets) >= max_figures:
                break
            page = doc[page_index]
            caption = _find_caption(page.get_text("text") or "", fallback_title=paper.title)
            for image_info in page.get_images(full=True):
                if max_figures is not None and len(assets) >= max_figures:
                    break
                xref = image_info[0]
                try:
                    image = doc.extract_image(xref)
                    image_bytes = image.get("image", b"")
                    ext = image.get("ext", "png")
                except Exception:
                    continue
                if len(image_bytes) < 8_000:
                    continue
                if _is_likely_author_or_decorative_image(image_info, image_bytes, caption, page_index):
                    continue
                digest = hashlib.sha256(image_bytes).hexdigest()
                if digest in seen_hashes:
                    continue
                seen_hashes.add(digest)
                figure_id = _figure_id(paper, page_index + 1, len(assets) + 1)
                image_path = output_dir / f"{figure_id}.{ext}"
                image_path.write_bytes(image_bytes)
                assets.append(
                    FigureAsset(
                        figure_id=figure_id,
                        source_ref_index=source_ref_index,
                        source_title=paper.title,
                        source_doi=paper.doi,
                        source_url=paper.url or (f"https://doi.org/{paper.doi}" if paper.doi else ""),
                        page=page_index + 1,
                        caption=normalize_figure_caption(caption),
                        image_path=str(image_path),
                    )
                )
    finally:
        doc.close()

    return assets


def _find_caption(page_text: str, fallback_title: str) -> str:
    lines = [(line or "").strip() for line in (page_text or "").splitlines()]
    for index, line in enumerate(lines):
        if not CAPTION_PREFIX_RE.match(line):
            continue

        parts = [line]
        for next_line in lines[index + 1 : index + 5]:
            next_line = next_line.strip()
            if not next_line:
                if _caption_has_title_text(" ".join(parts)):
                    break
                continue
            if CAPTION_BOUNDARY_RE.match(next_line):
                break
            parts.append(next_line)
            if len(" ".join(parts)) >= 240:
                break

        caption = normalize_figure_caption(" ".join(parts), fallback="")
        if caption and _caption_has_title_text(caption):
            return caption
    return f"Referenced paper figure: {fallback_title[:120]}"


def _has_explicit_figure_caption(caption: str) -> bool:
    return bool(CAPTION_PREFIX_RE.match(caption or ""))


def _caption_has_title_text(caption: str) -> bool:
    text = normalize_figure_caption(caption, fallback="")
    text = CAPTION_PREFIX_RE.sub("", text, count=1).strip(" .:\uFF1A-\u2013\u2014")
    return bool(re.search(r"[A-Za-z\u4e00-\u9fff]", text))


def _is_likely_author_or_decorative_image(
    image_info: tuple,
    image_bytes: bytes,
    caption: str,
    page_index: int,
) -> bool:
    """Reject first-page headshots/logos when the page has no real figure caption."""
    explicit_caption = _has_explicit_figure_caption(caption)
    width = int(image_info[2] or 0) if len(image_info) > 2 else 0
    height = int(image_info[3] or 0) if len(image_info) > 3 else 0
    if width <= 0 or height <= 0:
        return False

    ratio = width / max(height, 1)
    area = width * height
    caption_lower = (caption or "").lower()
    if any(term in caption_lower for term in {"author photo", "profile photo", "portrait", "headshot", "biography"}):
        return True

    if explicit_caption:
        return False

    if page_index <= 1 and 0.55 <= ratio <= 1.35 and area < 650_000:
        return True
    if page_index == 0 and area < 120_000:
        return True
    if len(image_bytes) < 20_000 and page_index <= 1:
        return True
    return False


def _figure_id(paper: Paper, page: int, index: int) -> str:
    seed = f"{paper.doi or paper.title}-{page}-{index}"
    return "fig_" + hashlib.md5(seed.encode("utf-8")).hexdigest()[:10]
