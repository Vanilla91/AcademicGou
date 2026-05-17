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
        ref_match = asset.source_ref_index in allowed_refs
        if allowed_refs and not ref_match:
            continue
        haystack = _tokens(f"{asset.caption} {asset.source_title}")
        overlap = len(tokens & haystack)
        score = overlap
        if ref_match:
            score += 3
        if overlap and asset.caption and not asset.caption.startswith("Referenced paper figure"):
            score += 2
        scored.append((score, asset))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [asset for score, asset in scored if score > 0][:max_figures]


def figure_asset_is_relevant(asset: FigureAsset, context_text: str, min_overlap: int = 1) -> bool:
    """Lightweight metadata gate before inserting extracted PDF images."""
    context_tokens = _tokens(context_text) - _stopwords()
    if not context_tokens:
        return True
    asset_tokens = _tokens(f"{asset.caption} {asset.source_title}") - _stopwords()
    if not asset_tokens:
        return False
    return len(context_tokens & asset_tokens) >= min_overlap


def _tokens(text: str) -> Set[str]:
    tokens: Set[str] = set()
    for raw in re.findall(r"[A-Za-z0-9_\-]+|[\u4e00-\u9fff]{2,}", text or ""):
        token = raw.lower()
        tokens.add(token)
        if re.fullmatch(r"[\u4e00-\u9fff]{3,}", token):
            tokens.update(token[i:i + 2] for i in range(len(token) - 1))
    return tokens


def _stopwords() -> Set[str]:
    return {
        "the", "and", "for", "with", "from", "this", "that", "research", "paper",
        "study", "analysis", "method", "result", "section",
        "研究", "分析", "方法", "结果", "论文", "本文", "图像", "材料",
    }
