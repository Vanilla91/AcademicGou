from __future__ import annotations

import requests
from typing import List, Dict, Tuple
from datetime import datetime

from .models import Paper


def search_crossref_recent(query_en: str, rows: int = 30, max_age_years: int = 8) -> List[Paper]:
    """Search Crossref for recent literature and return normalized paper objects."""
    current_year = datetime.utcnow().year
    filter_str = f"from-pub-date:{current_year-max_age_years}-01-01"
    url = "https://api.crossref.org/works"
    params = {
        "query": query_en,
        "rows": rows,
        "sort": "published",
        "order": "desc",
        "filter": filter_str,
    }

    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    items = resp.json().get("message", {}).get("items", [])

    papers: List[Paper] = []
    for it in items:
        title = (it.get("title") or [""])[0].strip()
        if not title:
            continue

        authors = []
        for a in it.get("author", [])[:8]:
            given = a.get("given", "").strip()
            family = a.get("family", "").strip()
            full = " ".join(x for x in [given, family] if x).strip()
            if full:
                authors.append(full)

        year = 0
        date_parts = (
            it.get("published-print", {}).get("date-parts")
            or it.get("published-online", {}).get("date-parts")
            or it.get("created", {}).get("date-parts")
            or [[0]]
        )
        if date_parts and date_parts[0]:
            year = int(date_parts[0][0])

        venue = ""
        container = it.get("container-title") or []
        if container:
            venue = container[0]

        doi = (it.get("DOI") or "").strip()
        paper_url = it.get("URL") or (f"https://doi.org/{doi}" if doi else "")
        abstract = (it.get("abstract") or "").strip()

        papers.append(
            Paper(
                title=title,
                authors=authors,
                year=year,
                venue=venue,
                doi=doi,
                url=paper_url,
                abstract=abstract,
            )
        )

    return papers


def search_openalex_recent(query_en: str, rows: int = 30, max_age_years: int = 8) -> List[Paper]:
    """Search OpenAlex (large legal academic index)."""
    current_year = datetime.utcnow().year
    from_year = current_year - max_age_years
    url = "https://api.openalex.org/works"
    params = {
        "search": query_en,
        "per-page": rows,
        "sort": "publication_date:desc",
        "filter": f"from_publication_date:{from_year}-01-01,type:article|preprint|book-chapter",
    }
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    results = resp.json().get("results", [])
    papers: List[Paper] = []
    for it in results:
        title = (it.get("display_name") or "").strip()
        if not title:
            continue
        authors = [a.get("author", {}).get("display_name", "").strip() for a in it.get("authorships", [])[:8]]
        authors = [a for a in authors if a]
        year = int(it.get("publication_year") or 0)
        venue = (it.get("host_venue", {}) or {}).get("display_name", "") or ""
        doi = (it.get("doi") or "").replace("https://doi.org/", "").strip()
        paper_url = it.get("id", "") or (f"https://doi.org/{doi}" if doi else "")
        abstract = ""
        papers.append(Paper(title=title, authors=authors, year=year, venue=venue, doi=doi, url=paper_url, abstract=abstract))
    return papers


def search_semantic_scholar_recent(query_en: str, rows: int = 30, max_age_years: int = 8) -> List[Paper]:
    """Search Semantic Scholar API (legal academic index)."""
    current_year = datetime.utcnow().year
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params = {
        "query": query_en,
        "limit": rows,
        "fields": "title,year,authors,journal,externalIds,url,abstract",
    }
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json().get("data", [])
    papers: List[Paper] = []
    for it in data:
        year = int(it.get("year") or 0)
        if year and year < current_year - max_age_years:
            continue
        title = (it.get("title") or "").strip()
        if not title:
            continue
        authors = [a.get("name", "").strip() for a in it.get("authors", [])[:8] if a.get("name")]
        venue = (it.get("journal", {}) or {}).get("name", "") if isinstance(it.get("journal"), dict) else ""
        doi = ((it.get("externalIds") or {}).get("DOI") or "").strip()
        paper_url = (it.get("url") or "").strip() or (f"https://doi.org/{doi}" if doi else "")
        abstract = (it.get("abstract") or "").strip()
        papers.append(Paper(title=title, authors=authors, year=year, venue=venue, doi=doi, url=paper_url, abstract=abstract))
    return papers


def hybrid_search_recent(query_en: str, rows: int = 30, max_age_years: int = 8) -> List[Paper]:
    """Hybrid retrieval: OpenAlex + SemanticScholar + Crossref merged and deduplicated."""
    all_papers: List[Paper] = []
    for fn in (search_openalex_recent, search_semantic_scholar_recent, search_crossref_recent):
        try:
            all_papers.extend(fn(query_en, rows=rows, max_age_years=max_age_years))
        except Exception:
            continue

    dedup: Dict[Tuple[str, str], Paper] = {}
    for p in all_papers:
        key = ((p.doi or "").lower().strip(), p.title.lower().strip())
        if key in dedup:
            # keep richer record
            old = dedup[key]
            if len(p.abstract) > len(old.abstract):
                dedup[key] = p
        else:
            dedup[key] = p

    merged = list(dedup.values())
    merged.sort(key=lambda x: x.year, reverse=True)
    return merged[: rows * 3]


class ScihubPyCompatAdapter:
    """
    Scihub.py 风格兼容适配层（合规模式）。

    说明：
    - 不对接 Sci-Hub（版权与合规风险）。
    - 使用 OpenAlex / Semantic Scholar / Crossref 做合法检索。
    - 提供与常见 Scihub.py 使用方式相近的查询入口，便于迁移。
    """

    def search(self, query: str, limit: int = 30) -> List[Paper]:
        return hybrid_search_recent(query, rows=limit)

    def fetch_by_doi(self, doi: str) -> Dict[str, str]:
        """
        按 DOI 获取元数据与可公开访问链接（如有）。
        """
        crossref_url = "https://api.crossref.org/works"
        resp = requests.get(f"{crossref_url}/{doi}", timeout=20)
        resp.raise_for_status()
        msg = resp.json().get("message", {})
        title = (msg.get("title") or [""])[0]
        publisher_url = msg.get("URL", "")

        # Unpaywall legal OA lookup (email param required by service)
        oa_url = ""
        try:
            up = requests.get(
                f"https://api.unpaywall.org/v2/{doi}",
                params={"email": "academicgou@example.com"},
                timeout=20,
            )
            if up.ok:
                upj = up.json()
                oa_loc = upj.get("best_oa_location") or {}
                oa_url = oa_loc.get("url_for_pdf") or oa_loc.get("url") or ""
        except Exception:
            pass

        return {
            "doi": doi,
            "title": title,
            "publisher_url": publisher_url,
            "open_access_url": oa_url,
        }


def query_scihub_compat(query_en: str, rows: int = 30) -> List[Paper]:
    """兼容函数入口：保留 Scihub.py 查询风格，但走合法学术索引。"""
    return ScihubPyCompatAdapter().search(query_en, limit=rows)
