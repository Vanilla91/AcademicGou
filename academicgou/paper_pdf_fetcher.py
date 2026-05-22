from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Dict, List, Optional
from html import unescape
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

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
        candidates.extend(_preprints_pdf_candidates_from_doi(paper.doi))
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
    candidates.extend(_find_pdf_urls_from_aggregator_pages(paper, timeout=timeout))
    candidates.extend(_lookup_openalex_pdf_urls(paper, timeout=timeout))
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
    return bool(
        url
        and (
            re.search(r"\.pdf(?:$|[?#])", url, flags=re.IGNORECASE)
            or re.search(r"/(?:pdf|articlepdf|content/articlepdf)(?:/|$)", urlparse(url).path, flags=re.IGNORECASE)
        )
    )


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
        "en": "1996-1073",
        "ma": "1996-1944",
        "polym": "2073-4360",
        "s": "1424-8220",
        "app": "2076-3417",
        "nano": "2079-4991",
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


def _preprints_pdf_candidates_from_doi(doi: str) -> List[str]:
    match = re.search(r"10\.20944/preprints(?P<ym>\d{6})\.(?P<num>\d+)\.v(?P<version>\d+)", doi or "", flags=re.I)
    if not match:
        return []
    manuscript = f"{match.group('ym')}.{match.group('num')}"
    version = f"v{int(match.group('version'))}"
    return [
        f"https://www.preprints.org/manuscript/{manuscript}/{version}/download",
        f"https://www.preprints.org/frontend/manuscript/{manuscript}/{version}/download",
    ]


def _find_mdpi_pdf_urls_from_article_pages(paper: Paper, timeout: int = 30) -> List[str]:
    article_urls = _dedupe_urls(
        [
            _mdpi_article_url(paper.pdf_url),
            _mdpi_article_url(paper.open_access_url),
            _mdpi_article_url(paper.url),
            _mdpi_article_url(f"https://doi.org/{paper.doi}") if paper.doi else "",
        ]
    )
    candidates: List[str] = []
    for article_url in article_urls:
        fallback_candidates = _mdpi_res_pdf_candidates(article_url)
        try:
            logger.info("Inspecting MDPI article page for PDF links: %s", article_url)
            resp = requests.get(article_url, timeout=timeout, headers=_download_headers(article_url, paper))
            if not resp.ok:
                logger.info("MDPI article page fetch failed for %s: HTTP %s", article_url, resp.status_code)
                candidates.extend(fallback_candidates)
                continue
            candidates.extend(_extract_mdpi_pdf_urls(resp.text, article_url))
        except Exception as exc:
            logger.info("MDPI article page inspection failed for %s: %s", article_url, exc)
            candidates.extend(fallback_candidates)
    deduped = _dedupe_urls(candidates)
    if article_urls:
        logger.info("MDPI PDF candidates from article pages for %s: %d", paper.title[:80], len(deduped))
    return deduped


def _mdpi_res_pdf_candidates(article_url: str) -> List[str]:
    match = re.match(
        r"^https?://(?:www\.)?mdpi\.com/(?P<issn>\d{4}-\d{4})/(?P<vol>\d+)/(?P<issue>\d+)/(?P<article>\d+)",
        article_url or "",
        flags=re.IGNORECASE,
    )
    if not match:
        return []
    journal = _mdpi_journal_code_from_issn(match.group("issn"))
    if not journal:
        return []
    volume = int(match.group("vol"))
    article = int(match.group("article"))
    stem = f"{journal}-{volume:02d}-{article:05d}"
    base = f"https://mdpi-res.com/d_attachment/{journal}/{stem}/article_deploy"
    candidates = [f"{base}/{stem}.pdf"]
    candidates.extend(f"{base}/{stem}-v{version}.pdf" for version in range(1, 6))
    return candidates


def _mdpi_journal_code_from_issn(issn: str) -> str:
    return {
        "2079-9292": "electronics",
        "1996-1073": "energies",
        "1996-1944": "materials",
        "2073-4360": "polymers",
        "1424-8220": "sensors",
        "2076-3417": "applsci",
        "2079-4991": "nanomaterials",
    }.get((issn or "").lower(), "")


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


def _find_pdf_urls_from_aggregator_pages(paper: Paper, timeout: int = 30) -> List[str]:
    page_urls = _dedupe_urls(
        [
            url
            for url in (paper.open_access_url, paper.pdf_url, paper.url)
            if _is_pdf_aggregator_page(url)
        ]
    )
    candidates: List[str] = []
    for page_url in page_urls:
        try:
            logger.info("Inspecting aggregator page for PDF links: %s", page_url)
            resp = requests.get(page_url, timeout=timeout, headers=_download_headers(page_url, paper))
            if not resp.ok:
                logger.info("Aggregator page fetch failed for %s: HTTP %s", page_url, resp.status_code)
                continue
            candidates.extend(_extract_pdf_links_from_html(resp.text or "", page_url))
        except Exception as exc:
            logger.info("Aggregator page inspection failed for %s: %s", page_url, exc)
    deduped = _dedupe_urls(candidates)
    if page_urls:
        logger.info("Aggregator PDF candidates for %s: %d", paper.title[:80], len(deduped))
    return deduped


def _lookup_openalex_pdf_urls(paper: Paper, timeout: int = 30) -> List[str]:
    work_ids = _openalex_work_ids(paper)
    if not work_ids:
        return []
    candidates: List[str] = []
    for work_id in work_ids:
        api_url = f"https://api.openalex.org/works/{work_id}"
        try:
            logger.info("Inspecting OpenAlex API for PDF links: %s", api_url)
            resp = requests.get(
                api_url,
                params={"select": "id,doi,primary_location,best_oa_location,locations"},
                timeout=timeout,
                headers=_download_headers(api_url, paper),
            )
            if not resp.ok:
                logger.info("OpenAlex API fetch failed for %s: HTTP %s", api_url, resp.status_code)
                continue
            candidates.extend(_extract_openalex_pdf_urls(resp.json()))
        except Exception as exc:
            logger.info("OpenAlex API inspection failed for %s: %s", api_url, exc)
    deduped = _dedupe_urls(candidates)
    if work_ids:
        logger.info("OpenAlex API PDF candidates for %s: %d", paper.title[:80], len(deduped))
    return deduped


def _openalex_work_ids(paper: Paper) -> List[str]:
    ids: List[str] = []
    for raw in (paper.url, paper.open_access_url, paper.pdf_url):
        match = re.search(r"openalex\.org/(W\d+)", raw or "", flags=re.I)
        if match:
            ids.append(match.group(1).upper())
    return _dedupe_urls(ids)


def _extract_openalex_pdf_urls(data: Dict[str, object]) -> List[str]:
    locations: List[Dict[str, object]] = []
    for key in ("best_oa_location", "primary_location"):
        value = data.get(key)
        if isinstance(value, dict):
            locations.append(value)
    for item in data.get("locations") or []:
        if isinstance(item, dict):
            locations.append(item)

    candidates: List[str] = []
    for loc in locations:
        for key in ("pdf_url", "url_for_pdf", "landing_page_url", "url"):
            raw = str(loc.get(key) or "").strip()
            if not raw:
                continue
            candidates.extend(_candidate_urls_from_metadata(raw))
            if _looks_like_pdf_url(raw):
                candidates.append(raw)
    return _dedupe_urls(candidates)


def _is_pdf_aggregator_page(url: str) -> bool:
    host = urlparse(url or "").netloc.lower()
    return any(host.endswith(domain) for domain in ("openalex.org", "semanticscholar.org"))


def _extract_pdf_links_from_html(html_text: str, page_url: str) -> List[str]:
    if not html_text:
        return []
    candidates: List[str] = []
    soup = BeautifulSoup(html_text, "html.parser")
    for link in soup.find_all("a", href=True):
        href = (link.get("href") or "").strip()
        label = link.get_text(" ", strip=True)
        aria = (link.get("aria-label") or "").strip()
        title = (link.get("title") or "").strip()
        combined = " ".join([label, aria, title]).strip()
        if _looks_like_pdf_url(href) or re.fullmatch(r"PDF", combined, flags=re.IGNORECASE) or re.search(r"\bPDF\b", combined, flags=re.IGNORECASE):
            absolute = urljoin(page_url, href)
            if absolute.lower().startswith(("http://", "https://")):
                candidates.append(absolute)

    text = unescape(html_text).replace("\\/", "/")
    for match in re.finditer(
        r"""href=["']([^"']*(?:\.pdf|/articlepdf/|/pdf/)[^"']*)["']""",
        text,
        flags=re.IGNORECASE,
    ):
        candidates.append(urljoin(page_url, match.group(1).strip()))
    return _dedupe_urls(candidates)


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
