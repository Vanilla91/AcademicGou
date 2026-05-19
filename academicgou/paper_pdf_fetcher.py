from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Dict, List, Optional
from html import unescape
from urllib.parse import urljoin

import requests

from .models import Paper

logger = logging.getLogger(__name__)


PDF_CONTENT_TYPES = {"application/pdf", "application/x-pdf", "binary/octet-stream"}
MAX_PDF_BYTES = 50 * 1024 * 1024


def find_open_pdf_url(paper: Paper, email: str = "academicgou@example.com") -> str:
    """Find a legal open PDF URL from paper metadata and open scholarly APIs."""
    candidates = find_open_pdf_urls(paper, email=email)
    return candidates[0] if candidates else ""


def find_open_pdf_urls(paper: Paper, email: str = "academicgou@example.com") -> List[str]:
    """Return legal/open PDF candidates in priority order."""
    candidates: List[str] = []
    candidates.extend(_candidate_urls_from_metadata(paper.pdf_url))
    candidates.extend(_candidate_urls_from_metadata(paper.open_access_url))
    candidates.extend(_candidate_urls_from_metadata(paper.url))
    if paper.doi:
        candidates.extend(_candidate_urls_from_metadata(f"https://doi.org/{paper.doi}"))
    if paper.doi:
        candidates.extend(_lookup_unpaywall_pdf_urls(paper.doi, email=email))
    return _dedupe_urls(candidates)


def _candidate_urls_from_metadata(url: str) -> List[str]:
    if not url:
        return []
    normalized = _normalize_pdf_url(url)
    if normalized != url or _looks_like_pdf_url(normalized):
        return [normalized]
    return []


def download_open_pdf(paper: Paper, output_dir: Path, timeout: int = 30) -> Optional[Path]:
    """Download a PDF only when an open or explicit PDF URL is available."""
    pdf_urls = _download_pdf_candidates(paper, timeout=timeout)
    if not pdf_urls:
        logger.info("No open PDF URL found for %s", paper.title[:80])
        return None

    output_dir.mkdir(parents=True, exist_ok=True)
    filename = _safe_pdf_filename(paper)
    target = output_dir / filename
    if target.exists() and target.stat().st_size > 1024:
        logger.info("Using cached open PDF for %s: %s", paper.title[:80], target)
        return target

    for pdf_url in pdf_urls:
        result = _try_download_pdf_url(paper, pdf_url, target, timeout=timeout)
        if result:
            return result
    return None


def _try_download_pdf_url(paper: Paper, pdf_url: str, target: Path, timeout: int) -> Optional[Path]:
    try:
        logger.info("Downloading open PDF for %s from %s", paper.title[:80], pdf_url)
        with requests.get(pdf_url, stream=True, timeout=timeout, headers=_download_headers(pdf_url, paper)) as resp:
            resp.raise_for_status()
            content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            if content_type and content_type not in PDF_CONTENT_TYPES and not _looks_like_pdf_url(pdf_url):
                logger.info("Skipping non-PDF response for %s: %s", paper.title[:80], content_type)
                return None
            total = 0
            first_chunk = b""
            with target.open("wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    if not first_chunk:
                        first_chunk = chunk[:16]
                        if not _looks_like_pdf_bytes(first_chunk):
                            logger.info("Skipping non-PDF body for %s from %s", paper.title[:80], pdf_url)
                            target.unlink(missing_ok=True)
                            return None
                    total += len(chunk)
                    if total > MAX_PDF_BYTES:
                        logger.info("Skipping oversized PDF for %s", paper.title[:80])
                        target.unlink(missing_ok=True)
                        return None
                    f.write(chunk)
            if not first_chunk or target.stat().st_size < 1024:
                target.unlink(missing_ok=True)
                return None
            return target
    except Exception as exc:
        logger.info("Open PDF download failed for %s: %s", paper.title[:80], exc)
        target.unlink(missing_ok=True)
        return None


def _download_pdf_candidates(paper: Paper, timeout: int = 30) -> List[str]:
    candidates: List[str] = []
    candidates.extend(_find_mdpi_pdf_urls_from_article_pages(paper, timeout=timeout))
    candidates.extend(find_open_pdf_urls(paper))
    deduped = _dedupe_urls(candidates)
    if deduped:
        logger.info("PDF candidates for %s: %s", paper.title[:80], "; ".join(deduped[:5]))
    return deduped


def _lookup_unpaywall_pdf(doi: str, email: str) -> str:
    candidates = _lookup_unpaywall_pdf_urls(doi, email=email)
    return candidates[0] if candidates else ""


def _lookup_unpaywall_pdf_urls(doi: str, email: str) -> List[str]:
    try:
        resp = requests.get(
            f"https://api.unpaywall.org/v2/{doi}",
            params={"email": email},
            timeout=20,
            headers={"User-Agent": "AcademicGOU/1.0"},
        )
        if not resp.ok:
            return []
        data: Dict[str, object] = resp.json()
        locations = []
        best = data.get("best_oa_location") or {}
        if isinstance(best, dict):
            locations.append(best)
        for loc in data.get("oa_locations") or []:
            if isinstance(loc, dict):
                locations.append(loc)
        candidates: List[str] = []
        for loc in locations:
            candidates.extend(_candidate_urls_from_metadata(str(loc.get("url_for_pdf") or "")))
            candidates.extend(_candidate_urls_from_metadata(str(loc.get("url") or "")))
        return _dedupe_urls(candidates)
    except Exception as exc:
        logger.debug("Unpaywall lookup failed for DOI %s: %s", doi, exc)
        return []


def _looks_like_pdf_url(url: str) -> bool:
    return bool(url and re.search(r"\.pdf(?:$|[?#])", url, flags=re.IGNORECASE))


def _normalize_pdf_url(url: str) -> str:
    return _mdpi_pdf_url(url) or _arxiv_pdf_url(url) or url


def _mdpi_article_url(url: str) -> str:
    if not url:
        return ""
    cleaned = url.strip()
    doi_match = re.search(r"(?:doi\.org/)?10\.3390/([A-Za-z]+)(\d{2})(\d{2})(\d{4,5})", cleaned, flags=re.IGNORECASE)
    if doi_match:
        journal, volume, issue, article = doi_match.groups()
        issn_slug = _mdpi_journal_slug(journal)
        if issn_slug:
            return f"https://www.mdpi.com/{issn_slug}/{int(volume)}/{int(issue)}/{int(article)}"
    match = re.match(
        r"^(https?://(?:www\.)?mdpi\.com/\d{4}-\d{4}/\d+/\d+/\d+)(?:/(?:html|htm|xml|pdf|notes))?/?(?:[?#].*)?$",
        cleaned,
        flags=re.IGNORECASE,
    )
    return match.group(1) if match else ""


def _mdpi_journal_slug(journal_code: str) -> str:
    return {
        "electronics": "2079-9292",
        "energies": "1996-1073",
        "materials": "1996-1944",
        "polymers": "2073-4360",
        "sensors": "1424-8220",
        "applsci": "2076-3417",
        "nanomaterials": "2079-4991",
    }.get((journal_code or "").lower(), "")


def _mdpi_pdf_url(url: str) -> str:
    if not url:
        return ""
    article_url = _mdpi_article_url(url)
    if not article_url:
        return ""
    return article_url + "/pdf"


def _find_mdpi_pdf_urls_from_article_pages(paper: Paper, timeout: int = 30) -> List[str]:
    article_urls = _dedupe_urls(
        [
            _mdpi_article_url(paper.pdf_url),
            _mdpi_article_url(paper.open_access_url),
            _mdpi_article_url(paper.url),
        ]
    )
    candidates: List[str] = []
    for article_url in article_urls:
        try:
            logger.info("Inspecting MDPI article page for PDF links: %s", article_url)
            resp = requests.get(article_url, timeout=timeout, headers=_download_headers(article_url, paper))
            if not resp.ok:
                logger.info("MDPI article page fetch failed for %s: HTTP %s", article_url, resp.status_code)
                continue
            candidates.extend(_extract_mdpi_pdf_urls(resp.text, article_url))
        except Exception as exc:
            logger.info("MDPI article page inspection failed for %s: %s", article_url, exc)
    deduped = _dedupe_urls(candidates)
    if article_urls:
        logger.info("MDPI PDF candidates from article pages for %s: %d", paper.title[:80], len(deduped))
    return deduped


def _extract_mdpi_pdf_urls(html_text: str, article_url: str) -> List[str]:
    if not html_text:
        return []
    text = unescape(html_text).replace("\\/", "/")
    candidates: List[str] = []
    for match in re.finditer(
        r"""(?:href|content|data-href)=["']([^"']+\.pdf(?:\?[^"']*)?)["']""",
        text,
        flags=re.IGNORECASE,
    ):
        candidates.append(urljoin(article_url, match.group(1).strip()))
    for match in re.finditer(
        r"""["']([^"']*(?:article_deploy|d_attachment)[^"']+?\.pdf(?:\?[^"']*)?)["']""",
        text,
        flags=re.IGNORECASE,
    ):
        candidates.append(urljoin(article_url, match.group(1).strip()))
    for match in re.finditer(
        r"""https?://mdpi-res\.com/[^\s"'<>]+?\.pdf(?:\?[^\s"'<>]+)?""",
        text,
        flags=re.IGNORECASE,
    ):
        candidates.append(match.group(0).strip())
    return [
        url
        for url in _dedupe_urls(candidates)
        if _looks_like_pdf_url(url) and ("mdpi-res.com" in url.lower() or "mdpi.com" in url.lower())
    ]


def _arxiv_pdf_url(url: str) -> str:
    if not url:
        return ""
    cleaned = url.strip()
    match = re.match(r"^https?://arxiv\.org/(?:abs|html)/([^?#/]+)(?:[?#].*)?$", cleaned, flags=re.IGNORECASE)
    if match:
        return f"https://arxiv.org/pdf/{match.group(1)}.pdf"
    match = re.match(r"^https?://arxiv\.org/pdf/([^?#/]+?)(?:\.pdf)?(?:[?#].*)?$", cleaned, flags=re.IGNORECASE)
    if match:
        return f"https://arxiv.org/pdf/{match.group(1)}.pdf"
    return ""


def _looks_like_pdf_bytes(chunk: bytes) -> bool:
    return (chunk or b"").lstrip().startswith(b"%PDF")


def _dedupe_urls(urls: List[str]) -> List[str]:
    seen: set[str] = set()
    deduped: List[str] = []
    for url in urls:
        normalized = (url or "").strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(normalized)
    return deduped


def _download_headers(url: str, paper: Optional[Paper] = None) -> Dict[str, str]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0 Safari/537.36 AcademicGOU/1.0"
        ),
        "Accept": "application/pdf,application/octet-stream;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8,zh;q=0.7",
    }
    lowered = (url or "").lower()
    if "mdpi.com" in lowered or "mdpi-res.com" in lowered:
        article_url = ""
        if paper:
            article_url = _mdpi_article_url(paper.url) or _mdpi_article_url(paper.open_access_url) or _mdpi_article_url(paper.pdf_url)
        if not article_url and "mdpi.com" in lowered:
            article_url = re.sub(r"/pdf(?:[?#].*)?$", "", url)
        headers["Referer"] = article_url or "https://www.mdpi.com/"
        headers["Origin"] = "https://www.mdpi.com"
    return headers


def _safe_pdf_filename(paper: Paper) -> str:
    seed = paper.doi or paper.title or "paper"
    safe = re.sub(r"[^\w.-]+", "_", seed.strip().lower()).strip("._")
    return f"{safe[:90] or 'paper'}.pdf"
