from __future__ import annotations

import re
from typing import Iterable, List, Set

from .figure_assets import FigureAsset


def select_figures_for_section(
    section_title: str,
    section_text: str,
    section_ref_indexes: Iterable[int],
    assets: Iterable[FigureAsset],
    max_figures: int = 1,
) -> List[FigureAsset]:
    """Select traceable figures using only text metadata, so DeepSeek/text backends remain compatible."""
    allowed_refs: Set[int] = {int(idx) for idx in section_ref_indexes if int(idx) > 0}
    tokens = _tokens(f"{section_title} {section_text}") - _stopwords()
    scored = []
    for asset in assets:
        if allowed_refs and asset.source_ref_index not in allowed_refs:
            continue
        haystack = _tokens(f"{asset.caption} {asset.source_title}")
        score = len(tokens & haystack)
        if asset.caption and not asset.caption.startswith("Referenced paper figure"):
            score += 2
        if asset.source_ref_index in allowed_refs:
            score += 2
        scored.append((score, asset))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [asset for score, asset in scored if score > 0][:max_figures]


def _tokens(text: str) -> Set[str]:
    return {t.lower() for t in re.findall(r"[A-Za-z0-9_\-]+|[\u4e00-\u9fff]{2,}", text or "")}


def _stopwords() -> Set[str]:
    return {
        "the", "and", "for", "with", "from", "this", "that", "research", "paper",
        "study", "analysis", "method", "result", "section",
    }
