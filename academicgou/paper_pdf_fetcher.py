from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Dict, Optional

import requests

from .models import Paper

logger = logging.getLogger(__name__)


PDF_CONTENT_TYPES = {"application/pdf", "application/x-pdf", "binary/octet-stream"}


def find_open_pdf_url(paper: Paper, email: str = "academicgou@example.com") -> str:
    """Find a legal open PDF URL from paper metadata and open scholarly APIs."""
    if paper.pdf_url:
        return paper.pdf_url
    if _looks_like_pdf_url(paper.open_access_url):
        return paper.open_access_url
    if _looks_like_pdf_url(paper.url):
        return paper.url

    if paper.doi:
        unpaywall_url = _lookup_unpaywall_pdf(paper.doi, email=email)
        if unpaywall_url:
            return unpaywall_url

    return ""


def download_open_pdf(paper: Paper, output_dir: Path, timeout: int = 30) -> Optional[Path]:
    """Download a PDF only when an open or explicit PDF URL is available."""
    pdf_url = find_open_pdf_url(paper)
    if not pdf_url:
        return None

    output_dir.mkdir(parents=True, exist_ok=True)
    filename = _safe_pdf_filename(paper)
    target = output_dir / filename
    if target.exists() and target.stat().st_size > 1024:
        return target

    try:
        with requests.get(pdf_url, stream=True, timeout=timeout, headers={"User-Agent": "AcademicGOU/1.0"}) as resp:
            resp.raise_for_status()
            content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            if content_type and content_type not in PDF_CONTENT_TYPES and not _looks_like_pdf_url(pdf_url):
                logger.info("Skipping non-PDF response for %s: %s", paper.title[:80], content_type)
                return None
            total = 0
            with target.open("wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > 50 * 1024 * 1024:
                        logger.info("Skipping oversized PDF for %s", paper.title[:80])
                        target.unlink(missing_ok=True)
                        return None
                    f.write(chunk)
            if target.stat().st_size < 1024:
                target.unlink(missing_ok=True)
                return None
            return target
    except Exception as exc:
        logger.info("Open PDF download failed for %s: %s", paper.title[:80], exc)
        target.unlink(missing_ok=True)
        return None


def _lookup_unpaywall_pdf(doi: str, email: str) -> str:
    try:
        resp = requests.get(
            f"https://api.unpaywall.org/v2/{doi}",
            params={"email": email},
            timeout=20,
            headers={"User-Agent": "AcademicGOU/1.0"},
        )
        if not resp.ok:
            return ""
        data: Dict[str, object] = resp.json()
        best = data.get("best_oa_location") or {}
        if not isinstance(best, dict):
            return ""
        return str(best.get("url_for_pdf") or best.get("url") or "")
    except Exception as exc:
        logger.debug("Unpaywall lookup failed for DOI %s: %s", doi, exc)
        return ""


def _looks_like_pdf_url(url: str) -> bool:
    return bool(url and re.search(r"\.pdf(?:$|[?#])", url, flags=re.IGNORECASE))


def _safe_pdf_filename(paper: Paper) -> str:
    seed = paper.doi or paper.title or "paper"
    safe = re.sub(r"[^\w.-]+", "_", seed.strip().lower()).strip("._")
    return f"{safe[:90] or 'paper'}.pdf"
