from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import List
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from .figure_assets import FigureAsset, normalize_figure_caption
from .models import Paper

logger = logging.getLogger(__name__)

MAX_WEB_IMAGE_BYTES = 8 * 1024 * 1024
MIN_WEB_IMAGE_BYTES = 8_000
WEB_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


def extract_figures_from_web_page(
    paper: Paper,
    source_ref_index: int,
    output_dir: Path,
    max_figures: int | None = 3,
    timeout: int = 20,
) -> List[FigureAsset]:
    """Extract paper-related figures from the article web page before trying PDF download."""
    article_url = (paper.url or paper.open_access_url or "").strip()
    if not article_url or not article_url.lower().startswith(("http://", "https://")):
        return []

    try:
        resp = requests.get(article_url, timeout=timeout, headers=_headers(article_url))
        if not resp.ok:
            logger.info("Article page figure scan failed for %s: HTTP %s", article_url, resp.status_code)
            return []
    except Exception as exc:
        logger.info("Article page figure scan failed for %s: %s", article_url, exc)
        return []

    candidates = _find_figure_candidates(BeautifulSoup(resp.text or "", "html.parser"), article_url)
    logger.info("Article page figure candidates for %s: %d", article_url, len(candidates))
    if not candidates:
        return []

    output_dir.mkdir(parents=True, exist_ok=True)
    assets: List[FigureAsset] = []
    seen_hashes: set[str] = set()
    for image_url, caption in candidates:
        if max_figures is not None and len(assets) >= max_figures:
            break
        try:
            image_resp = requests.get(image_url, timeout=timeout, headers=_headers(image_url, referer=article_url))
            if not image_resp.ok:
                logger.info("Article image fetch failed for %s: HTTP %s", image_url, image_resp.status_code)
                continue
            content_type = (image_resp.headers.get("content-type") or "").split(";")[0].lower().strip()
            image_bytes = image_resp.content or b""
        except Exception as exc:
            logger.info("Article image fetch failed for %s: %s", image_url, exc)
            continue

        if not _looks_like_article_image(image_url, content_type, image_bytes, caption):
            logger.info("Skipping non-figure article image: %s", image_url)
            continue
        digest = hashlib.sha256(image_bytes).hexdigest()
        if digest in seen_hashes:
            continue
        seen_hashes.add(digest)

        ext = _image_extension(image_url, content_type)
        figure_id = _web_figure_id(paper, image_url, len(assets) + 1)
        image_path = output_dir / f"{figure_id}{ext}"
        image_path.write_bytes(image_bytes)
        assets.append(
            FigureAsset(
                figure_id=figure_id,
                source_ref_index=source_ref_index,
                source_title=paper.title,
                source_doi=paper.doi,
                source_url=article_url,
                page=0,
                caption=normalize_figure_caption(caption, fallback=f"Figure from article page: {paper.title[:100]}"),
                image_path=str(image_path),
            )
        )
    return assets


def _find_figure_candidates(soup: BeautifulSoup, article_url: str) -> List[tuple[str, str]]:
    candidates: List[tuple[str, str]] = []
    containers = list(soup.find_all("figure"))
    containers.extend(soup.find_all(class_=re.compile(r"(html-fig|art-fig|figure|figures|graphic|image)", re.I)))
    for container in containers:
        img = container.find("img") if hasattr(container, "find") else None
        if not img:
            continue
        src = _image_src(img)
        if not src:
            continue
        caption_node = (
            container.find("figcaption")
            or container.find(class_=re.compile("caption|legend|title", re.I))
        )
        caption = caption_node.get_text(" ", strip=True) if caption_node else (img.get("alt", "") or img.get("title", ""))
        if _caption_looks_like_paper_figure(caption) or _url_looks_like_paper_figure(src):
            candidates.append((urljoin(article_url, src), caption))

    for link in soup.find_all("a", href=True):
        href = link.get("href", "")
        caption = link.get_text(" ", strip=True)
        if _url_looks_like_paper_figure(href) and re.search(r"\.(?:png|jpe?g|webp)(?:$|[?#])", href, flags=re.I):
            candidates.append((urljoin(article_url, href), caption))

    for img in soup.find_all("img"):
        src = _image_src(img)
        if not src:
            continue
        caption = img.get("alt", "") or img.get("title", "")
        parent_text = img.parent.get_text(" ", strip=True) if img.parent else ""
        best_caption = caption or parent_text[:240]
        if _caption_looks_like_paper_figure(best_caption) or _url_looks_like_paper_figure(src):
            candidates.append((urljoin(article_url, src), best_caption))

    deduped: List[tuple[str, str]] = []
    seen: set[str] = set()
    for url, caption in candidates:
        if not url or url in seen:
            continue
        seen.add(url)
        deduped.append((url, caption))
    return deduped


def _image_src(img) -> str:
    for attr in ("data-src", "data-original", "data-large", "data-lazy-src", "src"):
        value = (img.get(attr) or "").strip()
        if value:
            return value
    srcset = (img.get("srcset") or "").strip()
    if srcset:
        return srcset.split(",")[-1].strip().split(" ")[0]
    return ""


def _caption_looks_like_paper_figure(caption: str) -> bool:
    text = " ".join((caption or "").split())
    if not text:
        return False
    return bool(re.search(r"\b(?:fig\.?|figure)\s*\d+|图\s*\d+", text, flags=re.I))


def _url_looks_like_paper_figure(url: str) -> bool:
    lowered = (url or "").lower()
    if any(bad in lowered for bad in ("logo", "avatar", "author", "profile", "portrait", "icon", "social")):
        return False
    return any(token in lowered for token in ("figure", "/fig", "fig-", "fig_", "article_deploy", "d_attachment", "manuscript", "graphic"))


def _looks_like_article_image(url: str, content_type: str, image_bytes: bytes, caption: str) -> bool:
    if len(image_bytes) < MIN_WEB_IMAGE_BYTES or len(image_bytes) > MAX_WEB_IMAGE_BYTES:
        return False
    if content_type and not content_type.startswith("image/"):
        return False
    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix and suffix not in WEB_IMAGE_EXTENSIONS:
        return False
    lowered = f"{url} {caption}".lower()
    if any(bad in lowered for bad in ("logo", "avatar", "author photo", "profile photo", "portrait", "headshot", "icon")):
        return False
    return _caption_looks_like_paper_figure(caption) or _url_looks_like_paper_figure(url)


def _image_extension(url: str, content_type: str) -> str:
    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix in WEB_IMAGE_EXTENSIONS:
        return ".jpg" if suffix == ".jpeg" else suffix
    if content_type == "image/png":
        return ".png"
    if content_type == "image/webp":
        return ".webp"
    return ".jpg"


def _headers(url: str, referer: str = "") -> dict[str, str]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 AcademicGOU/1.0"
        ),
        "Accept": "text/html,application/xhtml+xml,image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8,zh;q=0.7",
    }
    if referer:
        headers["Referer"] = referer
    return headers


def _web_figure_id(paper: Paper, image_url: str, index: int) -> str:
    seed = f"{paper.doi or paper.title}-{image_url}-{index}"
    return "webfig_" + hashlib.md5(seed.encode("utf-8")).hexdigest()[:10]
