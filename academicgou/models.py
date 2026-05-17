from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Dict, Optional


@dataclass
class Paper:
    title: str
    authors: List[str]
    year: int
    venue: str
    doi: str
    url: str
    abstract: str = ""
    open_access_url: str = ""
    pdf_url: str = ""


@dataclass
class WorkflowState:
    user_topic: str
    language: str = "zh"
    research_depth: str = "standard"
    translated_topic: str = ""

    mainstream_papers: List[Paper] = field(default_factory=list)
    mainstream_brief: str = ""

    interest_focus_user: str = ""
    translated_interest_focus: str = ""
    focus_papers: List[Paper] = field(default_factory=list)
    abstract_draft: str = ""

    report_outline: str = ""
    format_spec: str = ""
    report_draft: str = ""
    reference_list_text: str = ""
    final_docx_path: Optional[Path] = None
    page_limit_enabled: bool = False
    page_limit: Optional[int] = None
    estimated_pages: int = 0

    research_framework: Dict[str, str] = field(default_factory=dict)
    prompt_overrides: Dict[str, str] = field(default_factory=dict)
    figure_assets: List[Dict[str, str]] = field(default_factory=list)
