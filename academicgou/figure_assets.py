from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional


@dataclass
class FigureAsset:
    """Traceable figure extracted from an authorized or open-access paper."""

    figure_id: str
    source_ref_index: int
    source_title: str
    source_doi: str
    source_url: str
    page: int
    caption: str
    image_path: str
    license_note: str = "Open-access or user-authorized source; verify reuse rights before publication."

    def to_dict(self) -> Dict[str, str]:
        data = asdict(self)
        data["source_ref_index"] = str(self.source_ref_index)
        data["page"] = str(self.page)
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, object]) -> "FigureAsset":
        return cls(
            figure_id=str(data.get("figure_id", "")),
            source_ref_index=int(data.get("source_ref_index") or 0),
            source_title=str(data.get("source_title", "")),
            source_doi=str(data.get("source_doi", "")),
            source_url=str(data.get("source_url", "")),
            page=int(data.get("page") or 0),
            caption=str(data.get("caption", "")),
            image_path=str(data.get("image_path", "")),
            license_note=str(data.get("license_note", "")),
        )


class FigureRegistry:
    """Small JSON-backed registry for figure provenance."""

    def __init__(self, assets: Optional[Iterable[FigureAsset]] = None):
        self.assets: List[FigureAsset] = list(assets or [])

    def add(self, asset: FigureAsset) -> None:
        if not asset.figure_id or not asset.image_path:
            return
        if any(existing.figure_id == asset.figure_id for existing in self.assets):
            return
        self.assets.append(asset)

    def extend(self, assets: Iterable[FigureAsset]) -> None:
        for asset in assets:
            self.add(asset)

    def to_dict(self) -> Dict[str, object]:
        return {
            "version": 1,
            "total_figures": len(self.assets),
            "assets": [asset.to_dict() for asset in self.assets],
        }

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "FigureRegistry":
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(FigureAsset.from_dict(item) for item in data.get("assets", []))


def normalize_figure_caption(caption: str, fallback: str = "Referenced paper figure") -> str:
    text = re.sub(r"([A-Za-z])-\s+([A-Za-z])", r"\1\2", caption or "")
    cleaned = " ".join(text.replace("\n", " ").split())
    if not cleaned:
        return fallback
    return cleaned[:260]
