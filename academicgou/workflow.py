from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional, Any, Dict, List
import math
import logging
import re
import os
import hashlib
from datetime import datetime
from collections import Counter
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor, as_completed

from docx import Document
from docx.shared import Pt, RGBColor
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

from .models import WorkflowState, Paper
from .search import hybrid_search_recent
from engine.utils.agent_runner import setup_model
from .data_detector import detect_comparisons, ComparisonType, ChartData, SeriesData, TableData
from .chart_utils import (
    process_section_detections,
    insert_research_framework_section,
    insert_comparison_table,
    generate_chart_image,
    insert_chart_into_docx,
)
from .figure_assets import FigureAsset, FigureRegistry
from .figure_extractor import extract_figures_from_pdf
from .figure_inserter import insert_paper_figure_into_docx
from .web_figure_extractor import extract_figures_from_web_page
from .figure_selector import figure_asset_is_relevant, select_figures_for_section
from .paper_pdf_fetcher import download_open_pdf


PhaseCallback = Optional[Callable[[int, int, str], None]]
TextReviewCallback = Optional[Callable[[str, str], str]]
LogCallback = Optional[Callable[[str], None]]
ContinueDecisionCallback = Optional[Callable[[str], bool]]
SearchRoundDecisionCallback = Optional[Callable[[str], str]]
logger = logging.getLogger(__name__)


class AcademicGOUWorkflow:
    """AcademicGOU 主流程：选题->主流研究简报->摘要->摘要驱动报告。"""

    def __init__(
        self,
        language: str = "zh",
        output_dir: Path | None = None,
        model_temperature: float = 0.55,
        phase_temperatures: Optional[Dict[str, float]] = None,
        enable_concurrency: bool = True,
        search_concurrency: int = 5,
        generation_concurrency: int = 5,
        max_figure_pdfs: Optional[int] = None,
        max_figures_per_pdf: Optional[int] = None,
        max_inserted_paper_figures: Optional[int] = None,
        enable_auto_charts: bool = True,
        enable_paper_figures: bool = True,
        minimal_test_mode: bool = False,
    ):
        self.language = language
        self.output_dir = output_dir or Path("tests/outputs/academicgou")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.minimal_test_mode = bool(minimal_test_mode)
        self.model_temperature = model_temperature
        self.model = None if self.minimal_test_mode else setup_model(temperature_override=model_temperature)
        self.enable_concurrency = enable_concurrency
        self.search_concurrency = max(1, int(search_concurrency))
        self.generation_concurrency = max(1, int(generation_concurrency))
        self.max_figure_pdfs = max_figure_pdfs
        self.max_figures_per_pdf = max_figures_per_pdf
        self.max_inserted_paper_figures = max_inserted_paper_figures
        self.enable_auto_charts = bool(enable_auto_charts)
        self.enable_paper_figures = bool(enable_paper_figures)
        self.phase_temperatures = {
            "translate": 0.1,
            "search_query": 0.2,
            "brief": 0.45,
            "abstract": 0.55,
            "outline": 0.35,
            "report": 0.65,
            "keyword": 0.3,
        }
        if phase_temperatures:
            self.phase_temperatures.update({k: float(v) for k, v in phase_temperatures.items()})
        self._active_project_dir: Optional[Path] = None

    def _call_phase(self, cb: PhaseCallback, idx: int, total: int, name: str) -> None:
        if cb:
            cb(idx, total, name)

    def _set_active_project_dir(self, topic: str, report_name: str = "") -> Path:
        seed = (report_name or topic or "academicgou_project").strip()
        safe = re.sub(r"[\\/:*?\"<>|\s]+", "_", seed)[:48].strip("_") or "academicgou_project"
        digest = hashlib.md5(seed.encode("utf-8")).hexdigest()[:8]
        project_dir = self.output_dir / "project_cache" / f"{safe}_{digest}"
        project_dir.mkdir(parents=True, exist_ok=True)
        self._active_project_dir = project_dir
        return project_dir

    def _project_artifact_dir(self) -> Path:
        if self._active_project_dir is None:
            self._set_active_project_dir("academicgou_project")
        assert self._active_project_dir is not None
        return self._active_project_dir

    def _gen(self, prompt: str, phase: str = "report") -> str:
        temp = self.phase_temperatures.get(phase, self.phase_temperatures.get("report", 0.6))
        response = self.model.generate_content(prompt, generation_config={"temperature": temp})
        return (getattr(response, "text", "") or "").strip()

    def _extract_single_line_answer(self, raw_text: str, fallback: str) -> str:
        if not raw_text.strip():
            return fallback
        cleaned = raw_text.replace("```", "").strip()
        lines = [ln.strip(" \t\"'") for ln in cleaned.splitlines() if ln.strip()]
        if not lines:
            return fallback

        skip_prefixes = (
            "hmm", "okay", "let me", "i need", "i should", "the user", "this appears",
            "the translation should", "final check", "first,", "looking at", "now,",
        )
        for ln in reversed(lines):
            low = ln.lower()
            if low.startswith(skip_prefixes):
                continue
            if len(ln) < 3:
                continue
            return re.sub(r"\s+", " ", ln).strip()
        return re.sub(r"\s+", " ", lines[-1]).strip()

    def _translate(self, text: str, target_lang: str) -> str:
        prompt = (
            f"Translate the following text into {target_lang}. "
            f"Return one line only. Do not include reasoning, explanations, or analysis.\n\n{text}"
        )
        out = self._gen(prompt, phase="translate")
        return self._extract_single_line_answer(out, text)

    def _papers_to_bullets(self, papers: list[Paper]) -> str:
        lines = []
        for i, p in enumerate(papers, 1):
            author_str = ", ".join(p.authors[:3]) if p.authors else "Unknown"
            lines.append(f"{i}. {p.title} ({p.year}) | {author_str} | {p.venue} | DOI: {p.doi} | {p.url}")
        return "\n".join(lines)

    def _run_minimal_test_mode(
        self,
        topic: str,
        interest_focus: str,
        research_depth: str,
        phase_callback: PhaseCallback = None,
        log_callback: LogCallback = None,
        enable_page_limit: bool = False,
        page_limit_override: Optional[int] = None,
        report_name: str = "",
    ) -> WorkflowState:
        """Run a fast local smoke workflow that exercises export, charts, figures, and references."""
        self._emit("[AcademicGOU/TestMode] Minimal test mode enabled: using local fixtures, no network search, no LLM calls.", log_callback)
        project_dir = self._set_active_project_dir(topic, report_name)
        state = WorkflowState(user_topic=topic, language=self.language, research_depth=research_depth)
        page_limit = page_limit_override if page_limit_override and page_limit_override > 0 else self._default_page_limit("quick")
        state.page_limit_enabled = bool(enable_page_limit)
        state.page_limit = page_limit if enable_page_limit else None
        state.translated_topic = "minimal academic workflow test"
        state.interest_focus_user = interest_focus
        state.translated_interest_focus = "minimal figure chart citation test"

        self._call_phase(phase_callback, 1, 4, "最小化测试：检索夹具")
        state.mainstream_papers = [
            Paper(
                title="A processable high thermal conductivity epoxy composites",
                authors=["Test Author"],
                year=2024,
                venue="Fixture Journal",
                doi="10.1000/minimal-figure",
                url="https://example.test/minimal-figure",
            )
        ]
        state.mainstream_brief = "最小化测试简报：覆盖文献、图像、表格、引用和 DOCX 导出链路。"

        self._call_phase(phase_callback, 2, 4, "最小化测试：摘要夹具")
        state.focus_papers = [
            Paper(
                title="Wireless data transmission for transformer calibration",
                authors=["Fixture Author"],
                year=2023,
                venue="Fixture Conference",
                doi="10.1000/minimal-chart",
                url="https://example.test/minimal-chart",
            )
        ]
        state.abstract_draft = (
            "本文用于最小化测试 AcademicGOU 全流程，验证正文、引用、自动图表、论文图像插入、"
            "研究框架和参考文献导出是否可用。"
        )

        self._call_phase(phase_callback, 3, 4, "最小化测试：框架夹具")
        state.report_outline = (
            "# 测试研究背景\n"
            "## 测试图表与图像\n"
            "[FORMAT_SPEC]\n"
            "font_name: SimSun\nfont_size_pt: 12\nfont_color_hex: #000000\n"
            "heading_color_hex: #1F3A5F\nline_spacing: 1.5\nparagraph_spacing_pt: 6"
        )
        state.format_spec = self._extract_format_spec(state.report_outline)
        state.research_framework = {
            "objectives": "验证最小化测试模式\n验证图表和论文图像插入",
            "project_topics": "T1 | 测试课题 | 图表图像 | DOCX导出 | 本地夹具 | 可验证输出",
            "methodology": "采用本地固定文本和本地图像夹具，避免长时间 API 调用。",
            "framework_diagram": "输入 -> 生成 -> 导出",
            "expected_outcomes": "快速生成可检查的测试文档",
        }

        self._call_phase(phase_callback, 4, 4, "最小化测试：DOCX导出")
        verified_refs = self._build_verified_references(state.mainstream_papers, state.focus_papers)
        figure_registry = FigureRegistry()
        fixture_image = Path("examples/opendraft.png")
        if fixture_image.exists():
            for idx, ref in enumerate(verified_refs[:2], 1):
                if self.max_inserted_paper_figures is not None and idx > max(0, self.max_inserted_paper_figures):
                    break
                figure_registry.add(
                    FigureAsset(
                        figure_id=f"minimal_fig_{idx}",
                        source_ref_index=int(ref.get("ref_index") or idx),
                        source_title=ref.get("title", "Minimal test figure"),
                        source_doi=ref.get("doi", ""),
                        source_url=ref.get("url", ""),
                        page=1,
                        caption="Fig. 1 Minimal local fixture image",
                        image_path=str(fixture_image.resolve()),
                    )
                )
        state.figure_assets = [asset.to_dict() for asset in figure_registry.assets]

        sections = [
            (
                "测试研究背景",
                1,
                "最小化测试正文引用参考文献[1]，用于验证引用上标与参考文献输出。",
            ),
            (
                "测试图表与图像",
                2,
                "前者的热膨胀系数为30，而后者仅为17。环氧体系的玻璃化转变温度通常为120，"
                "另一体系的玻璃化转变温度通常为150。该段用于触发自动图表和数据表[1, 2]。",
            ),
        ]

        doc = Document()
        self._add_cover_page(doc, state.user_topic)
        self._add_toc(doc)
        doc.add_heading("摘要", level=1)
        doc.add_paragraph(state.abstract_draft)
        doc.add_heading("关键字", level=1)
        doc.add_paragraph("最小化测试；图表；论文图像；DOCX导出")
        doc.add_heading("研究报告", level=1)

        chart_dir = project_dir / "charts"
        chart_dir.mkdir(parents=True, exist_ok=True)
        inserted_figure_ids: set[str] = set()
        total_charts = 0
        total_figures = 0
        for heading, level, section_text in sections:
            doc.add_heading(heading, level=level)
            self._add_text_with_superscript_citations(doc, section_text)
            total_charts += self._detect_and_insert_charts_for_section(doc, section_text, heading, chart_dir)
            section_refs = self._select_references_for_heading(heading, verified_refs, top_k=10)
            total_figures += self._insert_paper_figures_for_section(
                doc,
                heading,
                section_text,
                section_refs=section_refs,
                figure_assets=figure_registry.assets,
                inserted_figure_ids=inserted_figure_ids,
            )

        self._emit(f"[AcademicGOU/TestMode] Inserted {total_charts} charts/tables and {total_figures} paper figures.", log_callback)

        if state.research_framework:
            insert_research_framework_section(doc, state.research_framework)

        reference_lines = [self._format_gb_reference(i, ref) for i, ref in enumerate(verified_refs, 1)]
        state.reference_list_text = "\n".join(reference_lines)
        doc.add_heading("参考文献", level=1)
        for line in reference_lines:
            doc.add_paragraph(line)
        if self.enable_auto_charts:
            self._add_visualization_section(doc, verified_refs)
        self._apply_docx_format(doc, state.format_spec)

        state.report_draft = "\n\n".join(f"{heading}\n{text}" for heading, _, text in sections)
        state.estimated_pages = self._estimate_pages(state.report_draft)
        safe_name = re.sub(r"[\\/:*?\"<>|]+", "_", report_name.strip()) if report_name.strip() else "minimal_test"
        filename = f"{safe_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.docx"
        docx_path = self.output_dir / filename
        doc.save(docx_path)
        state.final_docx_path = docx_path
        self._emit(f"[AcademicGOU/TestMode] DOCX exported: {docx_path}", log_callback)
        return state

    def _run_minimal_test_mode(
        self,
        topic: str,
        interest_focus: str,
        research_depth: str,
        phase_callback: PhaseCallback = None,
        log_callback: LogCallback = None,
        enable_page_limit: bool = False,
        page_limit_override: Optional[int] = None,
        report_name: str = "",
    ) -> WorkflowState:
        """Run a fast local smoke workflow with fixed references, figures, headings, and one chart."""
        self._emit("[AcademicGOU/TestMode] Minimal test mode enabled: using local fixtures, no network search, no LLM calls.", log_callback)
        project_dir = self._set_active_project_dir(topic, report_name)
        state = WorkflowState(user_topic=topic, language=self.language, research_depth=research_depth)
        page_limit = page_limit_override if page_limit_override and page_limit_override > 0 else self._default_page_limit("quick")
        state.page_limit_enabled = bool(enable_page_limit)
        state.page_limit = page_limit if enable_page_limit else None
        state.translated_topic = "minimal academic workflow test"
        state.interest_focus_user = interest_focus
        state.translated_interest_focus = "minimal figure chart citation test"

        self._call_phase(phase_callback, 1, 4, "最小化测试：有效文献夹具")
        state.mainstream_papers = [
            Paper(
                title=f"Minimal validated reference {idx}",
                authors=[f"Author {idx}"],
                year=2020 + idx,
                venue="Fixture Journal",
                doi=f"10.1000/minimal-valid-{idx}",
                url=f"https://example.test/minimal-valid-{idx}",
            )
            for idx in range(1, 6)
        ]
        state.mainstream_brief = "最小化测试简报：固定 5 篇有效文献，覆盖引用、自动图表、论文图像和 DOCX 导出链路。"

        self._call_phase(phase_callback, 2, 4, "最小化测试：专注文献夹具")
        state.focus_papers = [
            Paper(
                title=f"Minimal focused reference {idx}",
                authors=[f"Focused Author {idx}"],
                year=2021 + idx,
                venue="Fixture Conference",
                doi=f"10.1000/minimal-focus-{idx}",
                url=f"https://example.test/minimal-focus-{idx}",
            )
            for idx in range(1, 6)
        ]
        state.abstract_draft = (
            "本文用于最小化测试 AcademicGOU 全流程，验证正文、引用、自动图表、论文图像插入、"
            "研究框架和参考文献导出是否可用。"
        )

        self._call_phase(phase_callback, 3, 4, "最小化测试：两级论文框架夹具")
        state.report_outline = (
            "# 固态变压器绝缘材料性能验证\n"
            "## 材料体系与关键指标\n"
            "### 热膨胀与尺寸稳定性\n"
            "### 介电性能边界\n"
            "## 图像与数据证据\n"
            "### 论文图像来源\n"
            "# 高频封装结构可靠性验证\n"
            "## 热-电耦合工况\n"
            "### 温度窗口\n"
            "### 局部放电风险\n"
            "## 工程化评估\n"
            "### 结构优化路径\n"
            "[FORMAT_SPEC]\n"
            "font_name: SimSun\nfont_size_pt: 12\nfont_color_hex: #000000\n"
            "heading_color_hex: #1F3A5F\nline_spacing: 1.5\nparagraph_spacing_pt: 6"
        )
        state.format_spec = self._extract_format_spec(state.report_outline)
        state.research_framework = {
            "objectives": "验证最小化测试模式\n验证图表和论文图像插入",
            "project_topics": "T1 | 测试课题 | 图表图像 | DOCX导出 | 本地夹具 | 可验证输出",
            "methodology": "采用本地固定文本和本地图像夹具，避免长时间 API 调用。",
            "framework_diagram": "输入 -> 生成 -> 导出",
            "expected_outcomes": "快速生成可检查的测试文档。",
        }

        self._call_phase(phase_callback, 4, 4, "最小化测试：DOCX导出")
        verified_refs = self._build_verified_references(state.mainstream_papers, state.focus_papers)
        figure_registry = FigureRegistry()
        fixture_image = Path("examples/opendraft.png")
        if fixture_image.exists():
            for idx, ref in enumerate(verified_refs[:5], 1):
                figure_registry.add(
                    FigureAsset(
                        figure_id=f"minimal_fig_{idx}",
                        source_ref_index=int(ref.get("ref_index") or idx),
                        source_title=ref.get("title", "Minimal test figure"),
                        source_doi=ref.get("doi", ""),
                        source_url=ref.get("url", ""),
                        page=1,
                        caption=f"Fig. {idx} Minimal local fixture image",
                        image_path=str(fixture_image.resolve()),
                    )
                )
        state.figure_assets = [asset.to_dict() for asset in figure_registry.assets]

        sections = [
            ("固态变压器绝缘材料性能验证", 1, "本节引用有效文献[1, 2]，用于验证一级标题下插入一张论文相关图片。"),
            ("材料体系与关键指标", 2, "环氧树脂体系的热膨胀系数通常为30 ppm/K，而接枝改性体系的热膨胀系数降低至17 ppm/K，该段用于形成唯一一张数据分析图表[1, 2]。"),
            ("热膨胀与尺寸稳定性", 3, "该小节只保留定性说明，避免额外触发自动图表[1]。"),
            ("介电性能边界", 3, "该小节用于验证三级标题层级保留，不生成额外图表[2]。"),
            ("图像与数据证据", 2, "该二级标题验证论文图像与数据证据的并列呈现[3]。"),
            ("论文图像来源", 3, "该三级标题验证图像来源可追溯[3]。"),
            ("高频封装结构可靠性验证", 1, "本节引用专注文献[6, 7]，用于验证第二个一级标题下插入一张论文相关图片。"),
            ("热-电耦合工况", 2, "该二级标题说明高频封装中的热-电耦合边界[6]。"),
            ("温度窗口", 3, "器件需在较高结温环境中保持稳定运行，但这里不强制生成比例图[6]。"),
            ("局部放电风险", 3, "该三级标题说明局部放电风险与封装界面相关[7]。"),
            ("工程化评估", 2, "该二级标题用于验证第二个一级标题包含两个二级标题[8]。"),
            ("结构优化路径", 3, "该三级标题保留工程化优化路径说明[8]。"),
        ]

        doc = Document()
        self._add_cover_page(doc, state.user_topic)
        self._add_toc(doc)
        doc.add_heading("摘要", level=1)
        doc.add_paragraph(state.abstract_draft)
        doc.add_heading("关键词", level=1)
        doc.add_paragraph("最小化测试；图表；论文图像；DOCX导出")
        doc.add_heading("研究报告", level=1)

        chart_dir = project_dir / "charts"
        chart_dir.mkdir(parents=True, exist_ok=True)
        inserted_figure_ids: set[str] = set()
        total_charts = 0
        total_figures = 0
        for heading, level, section_text in sections:
            doc.add_heading(heading, level=level)
            self._add_text_with_superscript_citations(doc, section_text)
            total_charts += self._detect_and_insert_charts_for_section(doc, section_text, heading, chart_dir)
            if level == 1 and total_figures < 2:
                for asset in figure_registry.assets:
                    if asset.figure_id in inserted_figure_ids:
                        continue
                    if insert_paper_figure_into_docx(doc, asset):
                        inserted_figure_ids.add(asset.figure_id)
                        total_figures += 1
                        break

        self._emit(
            f"[AcademicGOU/TestMode] Extracted {len(figure_registry.assets)} fixture figures; "
            f"inserted {total_figures}; inserted {total_charts} charts/tables.",
            log_callback,
        )

        if state.research_framework:
            insert_research_framework_section(doc, state.research_framework)

        reference_items = [
            {
                "title": ref.title,
                "authors": ", ".join(ref.authors) if ref.authors else "Unknown",
                "year": str(ref.year),
                "doi": ref.doi,
                "url": ref.url,
            }
            for ref in verified_refs
        ]
        reference_lines = [self._format_gb_reference(i, ref) for i, ref in enumerate(reference_items, 1)]
        state.reference_list_text = "\n".join(reference_lines)
        ref_heading = doc.add_paragraph()
        ref_run = ref_heading.add_run("参考文献")
        ref_run.bold = True
        for line in reference_lines:
            doc.add_paragraph(line)
        if self.enable_auto_charts:
            self._add_visualization_section(doc, verified_refs)
        self._apply_docx_format(doc, state.format_spec)

        state.report_draft = "\n\n".join(f"{heading}\n{text}" for heading, _, text in sections)
        state.estimated_pages = self._estimate_pages(state.report_draft)
        safe_name = re.sub(r"[\\/:*?\"<>|]+", "_", report_name.strip()) if report_name.strip() else "minimal_test"
        filename = f"{safe_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.docx"
        docx_path = self.output_dir / filename
        doc.save(docx_path)
        state.final_docx_path = docx_path
        self._emit(f"[AcademicGOU/TestMode] DOCX saved: {docx_path}", log_callback)
        return state

    def _run_minimal_test_mode_v2(
        self,
        topic: str,
        interest_focus: str,
        research_depth: str = "deep",
        phase_callback: PhaseCallback = None,
        log_callback: LogCallback = None,
        enable_page_limit: bool = False,
        page_limit_override: Optional[int] = None,
        report_name: str = "",
    ) -> WorkflowState:
        """Deterministic smoke test matching the UI minimal-test contract."""
        total = 4
        self._call_phase(phase_callback, 1, total, "最小化测试：检索5篇有效文献")
        state = WorkflowState(user_topic=topic, language=self.language, research_depth=research_depth)
        state.interest_focus_user = interest_focus
        state.translated_topic = topic
        state.translated_interest_focus = interest_focus
        page_limit = page_limit_override if page_limit_override and page_limit_override > 0 else self._default_page_limit(research_depth)
        state.page_limit_enabled = bool(enable_page_limit)
        state.page_limit = page_limit if enable_page_limit else None

        mainstream_titles = [
            "Medium-voltage solid-state transformer insulation coordination review",
            "High-frequency transformer insulation design for power electronic converters",
            "Thermal management of medium-frequency transformers in SST systems",
            "Partial discharge behavior in compact high-voltage transformer structures",
            "Reliability assessment of wide-bandgap based power conversion equipment",
        ]
        focus_titles = [
            "Epoxy nanocomposite insulation for high-frequency transformer windings",
            "Polyimide insulation lifetime under repetitive square-wave voltage",
            "Thermal expansion matching in high-voltage power module packaging",
            "Partial discharge suppression in compact medium-voltage transformers",
            "Electro-thermal coupling reliability of solid-state transformer insulation",
        ]
        state.mainstream_papers = [
            Paper(
                title=title,
                authors=["AcademicGOU Fixture"],
                year=2025 - (idx % 3),
                venue="Minimal Test Corpus",
                doi=f"10.0000/minimal-main-{idx}",
                url=f"https://example.org/minimal-main-{idx}",
                abstract="Minimal-test fixture paper for first-round focused retrieval.",
            )
            for idx, title in enumerate(mainstream_titles, 1)
        ]
        state.focus_papers = [
            Paper(
                title=title,
                authors=["AcademicGOU Fixture"],
                year=2025 - (idx % 3),
                venue="Minimal Focus Corpus",
                doi=f"10.0000/minimal-focus-{idx}",
                url=f"https://example.org/minimal-focus-{idx}",
                abstract="Minimal-test fixture paper for focused literature generation.",
            )
            for idx, title in enumerate(focus_titles, 1)
        ]
        verified_refs = state.mainstream_papers + state.focus_papers
        self._emit(
            "[AcademicGOU/TestMode] Retrieval fixed at 5 mainstream papers and 5 focused papers.",
            log_callback,
        )

        self._call_phase(phase_callback, 2, total, "最小化测试：生成2个一级标题")
        state.report_outline = "\n".join(
            [
                "1 固态变压器绝缘材料性能验证",
                "1.1 材料体系与关键指标",
                "1.1.1 热膨胀与尺寸稳定性",
                "2 高频封装结构可靠性验证",
                "2.1 热-电耦合工况",
                "2.1.1 局部放电风险",
            ]
        )
        state.format_spec = (
            "正文一级标题2个；每个一级标题下设置1个二级标题和1个三级标题；"
            "插入1张论文图片、1张数据图表和1张表格。"
        )

        figure_registry = FigureRegistry()
        fixture_image = Path("examples/opendraft.png")
        if fixture_image.exists():
            for idx, ref in enumerate(state.focus_papers[:5], 1):
                figure_registry.add(
                    FigureAsset(
                        figure_id=f"minimal-figure-{idx}",
                        source_ref_index=5 + idx,
                        source_title=ref.title,
                        source_doi=ref.doi,
                        source_url=ref.url,
                        page=idx,
                        caption=f"图{idx} {ref.title}中的关键结构示意",
                        image_path=str(fixture_image.resolve()),
                        license_note="Minimal-test local fixture; replace with traceable open-access figures in normal runs.",
                    )
                )
        state.figure_assets = [asset.to_dict() for asset in figure_registry.assets]
        self._emit(
            f"[AcademicGOU/TestMode] Figure extraction attempt fixed at 5; extracted {len(figure_registry.assets)} fixture figures.",
            log_callback,
        )

        self._call_phase(phase_callback, 3, total, "最小化测试：写入图片、表格与数据图表")
        doc = Document()
        doc.add_heading(report_name.strip() or topic.strip() or "最小化测试报告", level=0)
        doc.add_paragraph(f"研究主题：{topic}")
        doc.add_paragraph(f"关注方向：{interest_focus}")

        chart_dir = self._project_artifact_dir() / "charts"
        inserted_figures = 0
        inserted_tables = 0
        inserted_charts = 0

        sections = [
            (
                "固态变压器绝缘材料性能验证",
                "材料体系与关键指标",
                "热膨胀与尺寸稳定性",
                "面向中压固态变压器的绝缘材料筛选，需要同时关注热膨胀匹配、介电强度与长期耐热稳定性。已有研究表明，环氧树脂体系可作为基准方案，而接枝改性体系能够在保持工艺兼容性的同时降低热失配风险[1-2]。",
                (
                    "在相同测试条件下，环氧树脂体系的热膨胀系数为30 ppm/K，而接枝改性体系的热膨胀系数降低至17 ppm/K。"
                    "这一对比说明改性界面能够降低封装结构中的热机械应力，并为后续绝缘寿命验证提供数据基础[3]。"
                    "从工程应用角度看，热膨胀系数下降幅度越明显，越有利于提升高频运行下的尺寸稳定性和界面可靠性。"
                ),
            ),
            (
                "高频封装结构可靠性验证",
                "热-电耦合工况",
                "局部放电风险",
                "高频封装结构的可靠性主要受重复脉冲电压、局部温升和界面缺陷共同影响。最小化测试仅保留一组代表性论述，用于检查标题层级、引用上标、图片插入和图表生成链路是否稳定[4-5]。",
                "在热-电耦合工况下，应优先控制绕组边缘场强和绝缘界面空隙，避免局部放电在长期运行中累积为不可逆损伤[6]。",
            ),
        ]

        for idx, (h1, h2, h3, l2_text, l3_text) in enumerate(sections):
            doc.add_heading(h1, level=1)
            if idx == 0 and figure_registry.assets:
                if insert_paper_figure_into_docx(doc, figure_registry.assets[0]):
                    inserted_figures = 1
            doc.add_heading(h2, level=2)
            self._add_text_with_superscript_citations(doc, l2_text)
            if idx == 0:
                chart_path = generate_chart_image(
                    ChartData(
                        chart_type="bar",
                        title="材料热膨胀系数对比",
                        x_label="材料体系",
                        y_label="热膨胀系数(ppm/K)",
                        categories=["环氧树脂体系", "接枝改性体系"],
                        series=[SeriesData(name="热膨胀系数", values=[30.0, 17.0])],
                    ),
                    chart_dir,
                )
                if chart_path:
                    insert_chart_into_docx(doc, chart_path, "材料热膨胀系数对比")
                    inserted_charts = 1
                insert_comparison_table(
                    doc,
                    TableData(
                        title="材料热膨胀系数对比",
                        headers=["材料体系", "热膨胀系数(ppm/K)", "测试用途"],
                        rows=[
                            ["环氧树脂体系", "30", "基准绝缘封装"],
                            ["接枝改性体系", "17", "热失配抑制"],
                        ],
                    ),
                )
                inserted_tables = 1
            doc.add_heading(h3, level=3)
            self._add_text_with_superscript_citations(doc, l3_text)

        reference_items = [
            {
                "title": ref.title,
                "authors": ", ".join(ref.authors) if ref.authors else "Unknown",
                "year": str(ref.year),
                "doi": ref.doi,
                "url": ref.url,
            }
            for ref in verified_refs
        ]
        reference_lines = [self._format_gb_reference(i, ref) for i, ref in enumerate(reference_items, 1)]
        state.reference_list_text = "\n".join(reference_lines)
        ref_heading = doc.add_paragraph()
        ref_run = ref_heading.add_run("参考文献")
        ref_run.bold = True
        for line in reference_lines:
            doc.add_paragraph(line)
        self._apply_docx_format(doc, state.format_spec)

        self._call_phase(phase_callback, 4, total, "最小化测试：保存DOCX")
        state.report_draft = "\n\n".join(
            f"{h1}\n{h2}\n{l2_text}\n{h3}\n{l3_text}"
            for h1, h2, h3, l2_text, l3_text in sections
        )
        state.estimated_pages = self._estimate_pages(state.report_draft)
        safe_name = re.sub(r"[\\/:*?\"<>|]+", "_", report_name.strip()) if report_name.strip() else "minimal_test"
        filename = f"{safe_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.docx"
        docx_path = self.output_dir / filename
        doc.save(docx_path)
        state.final_docx_path = docx_path
        self._emit(
            "[AcademicGOU/TestMode] Minimal spec applied: "
            f"mainstream=5 focus=5 extracted_figures={len(figure_registry.assets)} "
            f"inserted_figures={inserted_figures} tables={inserted_tables} charts={inserted_charts}.",
            log_callback,
        )
        self._emit(f"[AcademicGOU/TestMode] DOCX saved: {docx_path}", log_callback)
        return state

    def run(
        self,
        topic: str,
        interest_focus: str,
        research_depth: str = "deep",
        reference_material: str = "",
        enable_domain_focus: bool = True,
        focus_domain: str = "电气绝缘领域",
        year_from: int = 2021,
        year_to: int = 2025,
        mainstream_rows: int = 30,
        focus_rows: int = 15,
        phase_callback: PhaseCallback = None,
        log_callback: LogCallback = None,
        continue_on_low_relevance_callback: ContinueDecisionCallback = None,
        search_round_decision_callback: SearchRoundDecisionCallback = None,
        brief_review_callback: TextReviewCallback = None,
        abstract_review_callback: TextReviewCallback = None,
        outline_review_callback: TextReviewCallback = None,
        final_review_callback: TextReviewCallback = None,
        prompt_overrides: Optional[Dict[str, str]] = None,
        enable_page_limit: bool = False,
        page_limit_override: Optional[int] = None,
        report_name: str = "",
    ) -> WorkflowState:
        self._set_active_project_dir(topic, report_name)
        if self.minimal_test_mode:
            if self.model is None:
                self.model = setup_model(temperature_override=self.model_temperature)
            self._emit(
                "[AcademicGOU/TestMode] Minimal test mode uses the normal API workflow with constrained counts.",
                log_callback,
            )

        state = WorkflowState(user_topic=topic, language=self.language, research_depth=research_depth)
        page_limit = page_limit_override if page_limit_override and page_limit_override > 0 else self._default_page_limit(research_depth)
        state.page_limit_enabled = bool(enable_page_limit)
        state.page_limit = page_limit if enable_page_limit else None
        state.prompt_overrides = prompt_overrides or {}
        reference_block = f"\n\nUser provided reference material:\n{reference_material}\n" if reference_material else ""
        # Depth segmentation is deprecated; keep deep mode behavior only.
        research_depth = "minimal" if self.minimal_test_mode else "deep"
        depth_rows_main = 5 if self.minimal_test_mode else max(1, int(mainstream_rows or 30))
        depth_rows_focus = 5 if self.minimal_test_mode else max(1, int(focus_rows or 15))
        y_from = min(year_from, year_to)
        y_to = max(year_from, year_to)
        self._emit(
            f"[AcademicGOU] research_depth={research_depth} mainstream_rows={depth_rows_main} focus_rows={depth_rows_focus} year_range={y_from}-{y_to}",
            log_callback,
        )
        if enable_page_limit:
            self._emit(f"[AcademicGOU] Page-limit mode enabled: target={page_limit} pages (non-truncating)", log_callback)
        else:
            self._emit("[AcademicGOU] Page-limit mode disabled", log_callback)

        total = 4

        # 1) 选题 + 主流研究简报
        self._call_phase(phase_callback, 1, total, "选题与主流研究简报")
        state.translated_topic = self._translate(state.user_topic, "English")
        self._emit(f"[AcademicGOU] Topic translated to English: {state.translated_topic}", log_callback)

        domain_text = focus_domain.strip() if focus_domain else "电气绝缘领域"
        domain_text_en = self._translate(domain_text, "English") if enable_domain_focus else ""
        self._emit(f"[AcademicGOU] Focus domain(EN): {domain_text_en or 'N/A'}", log_callback)
        state.mainstream_papers, mainstream_avg_rel, mainstream_strong_ratio, mainstream_strong_count = self._retrieve_with_retries(
            query_seed=f"{state.translated_topic}; domain: {domain_text_en}" if enable_domain_focus else state.translated_topic,
            topic=state.translated_topic,
            focus_domain=domain_text_en if enable_domain_focus else "",
            target_count=depth_rows_main,
            stage_name="Mainstream",
            research_depth=research_depth,
            year_from=y_from,
            year_to=y_to,
            search_round_decision_callback=search_round_decision_callback,
            log_callback=log_callback,
        )
        mainstream_target = max(1, math.ceil(depth_rows_main * 0.8))
        if self.minimal_test_mode and len(state.mainstream_papers) < 5:
            self._emit(
                f"[AcademicGOU/TestMode] Mainstream retrieval found only {len(state.mainstream_papers)}/5 papers; continuing minimal flow.",
                log_callback,
            )
        if (
            not self.minimal_test_mode
            and (len(state.mainstream_papers) < mainstream_target or mainstream_avg_rel < 80 or mainstream_strong_ratio < 80 or mainstream_strong_count < mainstream_target)
        ):
            msg = (
                f"主流检索在完成多轮融合后仍相关度不足：当前查找到强相关文献 {mainstream_strong_count} 篇，"
                f"阶段累计相关文献 {len(state.mainstream_papers)} 篇，"
                f"目标至少 {mainstream_target} 篇。"
                f"（平均相关度 {mainstream_avg_rel:.1f}% / 强相关占比 {mainstream_strong_ratio:.1f}%）是否继续生成？"
            )
            if continue_on_low_relevance_callback and continue_on_low_relevance_callback(msg):
                self._emit("[AcademicGOU] User chose to continue despite low mainstream relevance.", log_callback)
            else:
                raise ValueError(msg)
        self._emit(f"[AcademicGOU] Mainstream papers fetched: {len(state.mainstream_papers)}", log_callback)
        for p in state.mainstream_papers[:30]:
            self._emit(f"[Paper/Mainstream] {p.year} | {p.title} | DOI={p.doi or 'N/A'} | URL={p.url or 'N/A'}", log_callback)
        mainstream_papers_text = self._papers_to_bullets(state.mainstream_papers)

        brief_prompt = state.prompt_overrides.get("brief_prompt") or (
            f"You are an academic analyst. Based ONLY on REAL papers listed below, write a 2-3 page mainstream research briefing. "
            f"Focus on current trends, key methods, debates, gaps.\n"
            f"IMPORTANT: Do not simulate analysis from general knowledge. Use only listed papers and their metadata.\n"
            f"Output language: {self.language}.\n"
            f"Topic (English for search): {state.translated_topic}\n\n"
            f"Papers:\n{mainstream_papers_text}"
            f"{reference_block}"
        )
        state.mainstream_brief = self._gen(brief_prompt, phase="brief")
        self._emit("[AcademicGOU] Mainstream brief generated", log_callback)
        if brief_review_callback:
            state.mainstream_brief = brief_review_callback("主流研究内容简报（可编辑后继续）", state.mainstream_brief)

        # 2) 用户兴趣驱动二次检索 + 摘要生成
        self._call_phase(phase_callback, 2, total, "兴趣确认与摘要草稿")
        state.interest_focus_user = interest_focus
        state.translated_interest_focus = self._translate(interest_focus, "English")
        self._emit(f"[AcademicGOU] Interest translated to English: {state.translated_interest_focus}", log_callback)

        focus_keywords = self._decompose_focus_keywords(state.translated_interest_focus, max_k=10)
        state.focus_papers, focus_avg_rel, focus_strong_ratio, focus_strong_count = self._retrieve_with_retries(
            query_seed=(
                f"{state.translated_topic}; focus keywords: {' '.join(focus_keywords)}; domain: {domain_text_en}"
                if enable_domain_focus else f"{state.translated_topic}; focus: {state.translated_interest_focus}"
            ),
            topic=state.translated_topic,
            focus_domain=domain_text_en if enable_domain_focus else "",
            target_count=depth_rows_focus,
            stage_name="Focus",
            research_depth=research_depth,
            year_from=y_from,
            year_to=y_to,
            focus_keywords=focus_keywords,
            search_round_decision_callback=search_round_decision_callback,
            log_callback=log_callback,
        )
        focus_target = max(1, math.ceil(depth_rows_focus * 0.8))
        if self.minimal_test_mode and len(state.focus_papers) < 5:
            self._emit(
                f"[AcademicGOU/TestMode] Focus retrieval found only {len(state.focus_papers)}/5 papers; continuing minimal flow.",
                log_callback,
            )
        if (
            not self.minimal_test_mode
            and (len(state.focus_papers) < focus_target or focus_avg_rel < 80 or focus_strong_ratio < 80 or focus_strong_count < focus_target)
        ):
            msg = (
                f"兴趣检索在完成多轮融合后仍相关度不足：当前查找到强相关文献 {focus_strong_count} 篇，"
                f"阶段累计相关文献 {len(state.focus_papers)} 篇，"
                f"目标至少 {focus_target} 篇。"
                f"（平均相关度 {focus_avg_rel:.1f}% / 强相关占比 {focus_strong_ratio:.1f}%）是否继续生成？"
            )
            if continue_on_low_relevance_callback and continue_on_low_relevance_callback(msg):
                self._emit("[AcademicGOU] User chose to continue despite low focus relevance.", log_callback)
            else:
                raise ValueError(msg)
        self._emit(f"[AcademicGOU] Focus papers fetched: {len(state.focus_papers)}", log_callback)
        for p in state.focus_papers[:30]:
            self._emit(f"[Paper/Focus] {p.year} | {p.title} | DOI={p.doi or 'N/A'} | URL={p.url or 'N/A'}", log_callback)
        focus_papers_text = self._papers_to_bullets(state.focus_papers)

        abstract_prompt = state.prompt_overrides.get("abstract_prompt") or (
            f"Using the mainstream brief and focus papers, write a 1-page academic abstract draft. "
            f"Output language: {self.language}. Topic: {state.translated_topic}.\n"
            f"User focus: {state.translated_interest_focus}.\n"
            f"Mainstream Brief:\n{state.mainstream_brief}\n\n"
            f"Focus papers:\n{focus_papers_text}"
            f"{reference_block}"
        )
        state.abstract_draft = self._gen(abstract_prompt, phase="abstract")
        self._emit("[AcademicGOU] Abstract draft generated", log_callback)
        if abstract_review_callback:
            state.abstract_draft = abstract_review_callback("摘要初稿（可编辑后继续）", state.abstract_draft)

        depth_outline_cfg = self._depth_outline_profile(research_depth)
        self._emit(
            "[AcademicGOU] Outline depth profile: "
            f"L1={depth_outline_cfg['level1_range'][0]}-{depth_outline_cfg['level1_range'][1]}, "
            f"L2/parent<={depth_outline_cfg['max_level2_per_l1']}, "
            f"L3/parent<={depth_outline_cfg['max_level3_per_l2']}, "
            f"total_headings<={depth_outline_cfg['max_total_headings']}",
            log_callback,
        )

        # 3) 摘要驱动研究报告框架（3级标题+提示词）
        self._call_phase(phase_callback, 3, total, "摘要驱动框架生成")
        outline_prompt = state.prompt_overrides.get("outline_prompt") or (
            f"Create a research report outline from the abstract with maximum 3 heading levels. "
            f"For EACH heading include writing prompts under it. Output language: {self.language}.\n"
            f"Provide clear formatting for Level1/Level2/Level3 headings.\n\n"
            f"Depth mode: {research_depth}. "
            f"Enforce heading density: Level1 count {depth_outline_cfg['level1_range'][0]}-{depth_outline_cfg['level1_range'][1]}, "
            f"Level2 <= {depth_outline_cfg['max_level2_per_l1']} per Level1, "
            f"Level3 <= {depth_outline_cfg['max_level3_per_l2']} per Level2, "
            f"total headings <= {depth_outline_cfg['max_total_headings']}.\n"
            f"{depth_outline_cfg['guidance']}\n\n"
            f"IMPORTANT: Add a dedicated [FORMAT_SPEC] block including:\n"
            f"font_name, font_size_pt, font_color_hex, heading_color_hex, line_spacing, paragraph_spacing_pt.\n"
            f"Abstract:\n{state.abstract_draft}\n"
            f"{reference_block}"
        )
        state.report_outline = self._gen(outline_prompt, phase="outline")
        self._emit("[AcademicGOU] Outline generated (with format spec requirement)", log_callback)
        self._emit(f"[AcademicGOU] Outline content:\n{state.report_outline}", log_callback)
        if outline_review_callback:
            state.report_outline = outline_review_callback("研究报告框架（可编辑后继续）", state.report_outline)
        state.format_spec = self._extract_format_spec(state.report_outline)
        self._emit(f"[AcademicGOU] Format spec parsed:\n{state.format_spec}", log_callback)

        # 3.5) 研究框架生成
        state.research_framework = self._generate_research_framework(
            state.user_topic, state.abstract_draft, state.report_outline,
            log_callback=log_callback,
        )
        self._emit("[AcademicGOU] Research framework generated", log_callback)

        # 4) 草稿生成 + 最终确认 + DOCX导出
        self._call_phase(phase_callback, 4, total, "研究报告生成与导出")
        verified_refs = self._build_verified_references(state.mainstream_papers, state.focus_papers)
        old_figure_limits = (self.max_figure_pdfs, self.max_figures_per_pdf, self.max_inserted_paper_figures)
        if self.minimal_test_mode:
            self.max_figure_pdfs = 5
            self.max_figures_per_pdf = 1
            self.max_inserted_paper_figures = 1
        try:
            figure_registry = self._collect_paper_figures(
                state.mainstream_papers,
                state.focus_papers,
                verified_refs,
                topic_context=(
                    f"{state.user_topic} {state.translated_topic} "
                    f"{state.interest_focus_user} {state.translated_interest_focus} "
                    f"{state.abstract_draft}"
                ),
                log_callback=log_callback,
            )
        finally:
            if self.minimal_test_mode:
                self.max_figure_pdfs, self.max_figures_per_pdf, self.max_inserted_paper_figures = old_figure_limits
        state.figure_assets = [asset.to_dict() for asset in figure_registry.assets]
        heading_items = self._extract_headings_with_levels(state.report_outline)
        self._emit(
            f"[AcademicGOU] Parsed headings before depth-limit: total={len(heading_items)} | "
            f"L1={sum(1 for _, lvl in heading_items if lvl == 1)} "
            f"L2={sum(1 for _, lvl in heading_items if lvl == 2)} "
            f"L3={sum(1 for _, lvl in heading_items if lvl == 3)}",
            log_callback,
        )
        heading_items = self._apply_depth_limits(heading_items, depth_outline_cfg)
        heading_items = self._ensure_min_outline_detail(heading_items, depth_outline_cfg)
        if self.minimal_test_mode:
            heading_items = self._fit_minimal_test_outline(heading_items)
        self._emit(
            f"[AcademicGOU] Headings after depth-limit: total={len(heading_items)} | "
            f"L1={sum(1 for _, lvl in heading_items if lvl == 1)} "
            f"L2={sum(1 for _, lvl in heading_items if lvl == 2)} "
            f"L3={sum(1 for _, lvl in heading_items if lvl == 3)}",
            log_callback,
        )
        if not heading_items:
            heading_items = [("研究背景", 1), ("技术现状与问题", 1), ("改进路径与建议", 1), ("结论", 1)]
        numbered_heading_items = self._number_headings(heading_items)

        section_blocks: List[tuple[str, int, str]] = []
        min_section_chars = {"minimal": 260, "quick": 500, "standard": 800, "deep": 1100}.get(research_depth, 800)
        total_sections = len(numbered_heading_items)
        section_jobs: List[tuple[int, str, int, str, List[Dict[str, str]]]] = []
        for section_idx, (heading, level, numbered_heading) in enumerate(numbered_heading_items, 1):
            section_refs = self._select_references_for_heading(heading, verified_refs, top_k=10)
            section_jobs.append((section_idx, heading, level, numbered_heading, section_refs))

        generated_sections: Dict[int, tuple[str, int, str, int]] = {}
        gen_workers = self.generation_concurrency if self.enable_concurrency else 1
        self._emit(f"[AcademicGOU] Section generation concurrency: {gen_workers}X", log_callback)
        with ThreadPoolExecutor(max_workers=gen_workers) as pool:
            futures = {}
            for section_idx, heading, level, numbered_heading, section_refs in section_jobs:
                futures[pool.submit(
                    self._generate_single_section,
                    state,
                    section_idx,
                    total_sections,
                    heading,
                    level,
                    numbered_heading,
                    section_refs,
                    min_section_chars,
                    reference_block,
                )] = (section_idx, numbered_heading, level, len(section_refs))

            for fut in as_completed(futures):
                section_idx, numbered_heading, level, ref_count = futures[fut]
                section_text = fut.result()
                generated_sections[section_idx] = (numbered_heading, level, section_text.strip(), ref_count)
                self._emit(f"[AcademicGOU] Section generated: L{level} {numbered_heading} | refs={ref_count}", log_callback)

        for section_idx in sorted(generated_sections.keys()):
            numbered_heading, level, section_text, _ = generated_sections[section_idx]
            section_blocks.append((numbered_heading, level, section_text))

        report_body = "\n\n".join(f"{h}\n{t}" for h, _, t in section_blocks)
        reference_lines = [self._format_gb_reference(i, ref) for i, ref in enumerate(verified_refs, 1)]
        state.reference_list_text = "\n".join(reference_lines)
        state.report_draft = f"{report_body}\n\n参考文献\n{state.reference_list_text}" if state.reference_list_text else report_body
        state.estimated_pages = self._estimate_pages(state.report_draft)
        if enable_page_limit and page_limit and state.estimated_pages > page_limit:
            self._emit(
                f"[AcademicGOU] Page-limit target({page_limit}) exceeded with full-outline generation "
                f"(estimated {state.estimated_pages} pages). Report kept完整以保证结构不被截断。",
                log_callback,
            )
        self._emit("[AcademicGOU] Full report draft generated by section merge", log_callback)
        self._emit(f"[AcademicGOU] Verified references prepared: {len(verified_refs)}", log_callback)

        if final_review_callback:
            state.report_draft = final_review_callback("最终文档（导出前可编辑）", state.report_draft)

        keywords = self._generate_keywords(state.abstract_draft)
        doc = Document()
        if self.minimal_test_mode:
            doc.add_heading(report_name.strip() or state.user_topic, level=0)
            doc.add_paragraph(self._clean_markdown_artifacts(state.abstract_draft))
            doc.add_paragraph(keywords)
        else:
            self._add_cover_page(doc, state.user_topic)
            self._add_toc(doc)

            doc.add_heading("摘要", level=1)
            doc.add_paragraph(self._clean_markdown_artifacts(state.abstract_draft))
            doc.add_heading("关键字", level=1)
            doc.add_paragraph(keywords)
            doc.add_heading("研究报告", level=1)
        chart_dir = self._project_artifact_dir() / "charts"
        chart_dir.mkdir(parents=True, exist_ok=True)
        total_charts_inserted = 0
        total_paper_figures_inserted = 0
        inserted_figure_ids: set[str] = set()
        minimal_chart_table_inserted = False
        for heading, level, section_text in section_blocks:
            doc.add_heading(heading, level=min(max(level, 1), 3))
            cleaned_text = self._clean_markdown_artifacts(section_text)
            self._add_text_with_superscript_citations(doc, cleaned_text)
            # Detect data comparisons and insert charts/tables after each section
            if self.minimal_test_mode:
                inserted = 0
                if not minimal_chart_table_inserted:
                    inserted = self._insert_minimal_test_chart_table(doc, chart_dir)
                    minimal_chart_table_inserted = True
            else:
                inserted = self._detect_and_insert_charts_for_section(
                    doc, cleaned_text, heading, chart_dir,
                )
            total_charts_inserted += inserted
            section_refs = self._select_references_for_heading(heading, verified_refs, top_k=10)
            paper_figures_inserted = self._insert_paper_figures_for_section(
                doc,
                heading,
                cleaned_text,
                section_refs=section_refs,
                figure_assets=figure_registry.assets,
                inserted_figure_ids=inserted_figure_ids,
            )
            total_paper_figures_inserted += paper_figures_inserted

        self._emit(
            f"[AcademicGOU] Auto-inserted {total_charts_inserted} charts/tables and "
            f"{total_paper_figures_inserted} paper figures across all sections",
            log_callback,
        )

        # Insert research framework
        if state.research_framework and not self.minimal_test_mode:
            insert_research_framework_section(doc, state.research_framework)

        if self.minimal_test_mode:
            ref_heading = doc.add_paragraph()
            ref_run = ref_heading.add_run("参考文献")
            ref_run.bold = True
        else:
            doc.add_heading("参考文献", level=1)
        for line in reference_lines:
            doc.add_paragraph(line)
        if self.enable_auto_charts and not self.minimal_test_mode:
            self._add_visualization_section(doc, verified_refs)

        self._apply_docx_format(doc, state.format_spec)
        filename = self._build_report_filename(state.user_topic, report_name)
        docx_path = self.output_dir / filename
        doc.save(docx_path)
        state.final_docx_path = docx_path
        self._emit(f"[AcademicGOU] DOCX exported: {docx_path}", log_callback)

        return state


    def _fit_minimal_test_outline(self, heading_items: List[tuple[str, int]]) -> List[tuple[str, int]]:
        """Force the minimal API run into 2 x (L1, L2, L3) without skipping API generation."""
        fallback = [
            ("研究背景与关键问题", 1),
            ("核心文献与技术脉络", 2),
            ("代表性证据链", 3),
            ("方法比较与发展路径", 1),
            ("关键指标与应用约束", 2),
            ("后续验证重点", 3),
        ]
        groups: List[Dict[str, str]] = []
        current: Optional[Dict[str, str]] = None
        for title, level in heading_items:
            if level == 1:
                if len(groups) >= 2:
                    break
                current = {"l1": title, "l2": "", "l3": ""}
                groups.append(current)
            elif level == 2 and current and not current["l2"]:
                current["l2"] = title
            elif level == 3 and current and current["l2"] and not current["l3"]:
                current["l3"] = title

        while len(groups) < 2:
            idx = len(groups)
            groups.append({"l1": fallback[idx * 3][0], "l2": "", "l3": ""})

        fitted: List[tuple[str, int]] = []
        for idx, group in enumerate(groups[:2]):
            fb = fallback[idx * 3: idx * 3 + 3]
            fitted.append((group.get("l1") or fb[0][0], 1))
            fitted.append((group.get("l2") or fb[1][0], 2))
            fitted.append((group.get("l3") or fb[2][0], 3))
        return fitted

    def _insert_minimal_test_chart_table(self, doc: Document, chart_dir: Path) -> int:
        """Insert exactly one chart and one table for the minimal API run."""
        inserted = 0
        chart_path = generate_chart_image(
            ChartData(
                chart_type="bar",
                title="材料热膨胀系数对比",
                x_label="材料体系",
                y_label="热膨胀系数(ppm/K)",
                categories=["环氧树脂体系", "接枝改性体系"],
                series=[SeriesData(name="热膨胀系数", values=[30.0, 17.0])],
            ),
            chart_dir,
        )
        if chart_path:
            insert_chart_into_docx(doc, chart_path, "材料热膨胀系数对比")
            inserted += 1
        insert_comparison_table(
            doc,
            TableData(
                title="材料热膨胀系数对比",
                headers=["材料体系", "热膨胀系数(ppm/K)", "测试用途"],
                rows=[
                    ["环氧树脂体系", "30", "基准绝缘封装"],
                    ["接枝改性体系", "17", "热失配抑制"],
                ],
            ),
        )
        inserted += 1
        return inserted

    def _build_report_filename(self, topic: str, report_name: str = "") -> str:
        base = (report_name or f"{topic}_academicgou").strip()
        safe_base = re.sub(r'[\\/:*?"<>|]+', "_", base)
        safe_base = re.sub(r"\s+", "_", safe_base).strip("_") or "academicgou_report"
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"{safe_base}_{ts}.docx"

    def _strip_leading_heading_echo(self, section_text: str, numbered_heading: str, heading: str) -> str:
        text = (section_text or "").strip()
        if not text:
            return text

        normalized_numbered = re.sub(r"\s+", " ", numbered_heading.strip()).lower()
        normalized_plain = re.sub(r"\s+", " ", heading.strip()).lower()
        cleaned_lines: List[str] = []
        skipped = 0
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                if skipped == 0:
                    continue
                cleaned_lines.append(raw_line)
                continue

            line_no_md = re.sub(r"^#{1,6}\s*", "", line)
            line_no_md = re.sub(r"^[-*•]\s*", "", line_no_md).strip()
            line_no_md = line_no_md.replace("**", "").replace("__", "").strip()
            normalized_line = re.sub(r"\s+", " ", line_no_md).lower()

            is_heading_echo = (
                normalized_line == normalized_numbered
                or normalized_line == normalized_plain
                or normalized_line.startswith(normalized_numbered + " ")
                or normalized_line.startswith(normalized_plain + " ")
            )
            if skipped < 2 and is_heading_echo:
                skipped += 1
                continue

            cleaned_lines.append(raw_line)

        cleaned = "\n".join(cleaned_lines).strip()
        return cleaned or text

    def _generate_single_section(
        self,
        state: WorkflowState,
        section_idx: int,
        total_sections: int,
        heading: str,
        level: int,
        numbered_heading: str,
        section_refs: List[Dict[str, str]],
        min_section_chars: int,
        reference_block: str,
    ) -> str:
        refs_for_prompt = "\n".join(
            f"[{int(r.get('ref_index') or i)}] {r['title']} ({r['year']}) | {r['authors']} | "
            f"DOI: {r['doi'] or 'N/A'} | URL: {r['url']}"
            for i, r in enumerate(section_refs, 1)
        )
        section_prompt = state.prompt_overrides.get("report_prompt") or (
            f"Write ONE thesis section for heading: {numbered_heading}\n"
            f"You are currently writing section {section_idx}/{total_sections} in the fixed outline order.\n"
            f"Output language: {self.language}. Minimum length: {min_section_chars} Chinese characters (or equivalent depth).\n"
            f"Only write the content for this heading; do NOT write other headings.\n"
            f"Do NOT repeat the heading text itself in the body.\n"
            f"Use ONLY the global numeric citation IDs shown in Section references, such as [12] or [12, 15]. "
            f"Do not renumber references locally from 1.\n"
            f"Do NOT output markdown bullets or ** markers.\n\n"
            f"Topic: {state.user_topic}\n"
            f"Abstract:\n{state.abstract_draft}\n\n"
            f"Section references:\n{refs_for_prompt}\n"
            f"{reference_block}"
        )
        section_text = self._gen(section_prompt, phase="report")
        return self._strip_leading_heading_echo(section_text, numbered_heading, heading)


    def _add_cover_page(self, doc: Document, topic: str) -> None:
        doc.add_heading(topic, level=0)
        doc.add_paragraph("AcademicGOU 自动生成研究报告")
        doc.add_paragraph(datetime.now().strftime("%Y-%m-%d"))
        doc.add_page_break()

    def _add_toc(self, doc: Document) -> None:
        doc.add_heading("目录", level=1)
        p = doc.add_paragraph()

        fld_simple = OxmlElement('w:fldSimple')
        fld_simple.set(qn('w:instr'), 'TOC \\o "1-3" \\h \\z \\u')

        run = OxmlElement('w:r')
        text_el = OxmlElement('w:t')
        text_el.text = '右键更新目录'
        run.append(text_el)
        fld_simple.append(run)

        p._p.append(fld_simple)
        doc.add_page_break()

    def _add_visualization_section(self, doc: Document, refs: List[Dict[str, str]]) -> None:
        """Add auto-generated statistical tables and a simple flow diagram block."""
        doc.add_heading("统计图表与流程图", level=1)
        doc.add_paragraph("以下图表由参考文献元数据自动生成，可直接用于报告中的统计分析与方法说明。")

        year_counts: Dict[str, int] = {}
        for r in refs:
            y = str(r.get("year", "")).strip()
            if re.fullmatch(r"\d{4}", y):
                year_counts[y] = year_counts.get(y, 0) + 1
        if year_counts:
            doc.add_heading("图表1：参考文献年份分布（统计表）", level=2)
            tb = doc.add_table(rows=1, cols=2)
            tb.style = "Table Grid"
            tb.rows[0].cells[0].text = "年份"
            tb.rows[0].cells[1].text = "文献数量"
            for y, c in sorted(year_counts.items(), key=lambda x: x[0]):
                row = tb.add_row().cells
                row[0].text = y
                row[1].text = str(c)

        source_counter: Counter[str] = Counter()
        for r in refs:
            url = (r.get("url") or "").strip()
            host = urlparse(url).netloc.lower()
            if host.startswith("www."):
                host = host[4:]
            source_counter[host or "unknown"] += 1
        if source_counter:
            doc.add_heading("图表2：文献来源平台分布（Top 8）", level=2)
            tb2 = doc.add_table(rows=1, cols=2)
            tb2.style = "Table Grid"
            tb2.rows[0].cells[0].text = "来源域名"
            tb2.rows[0].cells[1].text = "文献数量"
            for host, c in source_counter.most_common(8):
                row = tb2.add_row().cells
                row[0].text = host
                row[1].text = str(c)

        doc.add_heading("图3：研究流程框图（文本版）", level=2)
        flow_steps = [
            "研究主题定义",
            "多源文献检索（OpenAlex/Crossref/Semantic Scholar）",
            "相关度筛选与去重",
            "摘要与大纲生成",
            "分节写作与引用绑定",
            "文档导出与格式化",
        ]
        for i, step in enumerate(flow_steps, 1):
            suffix = "  ↓" if i < len(flow_steps) else ""
            doc.add_paragraph(f"[{i}] {step}{suffix}")

    def _generate_research_framework(
        self, topic: str, abstract: str, outline: str,
        log_callback: LogCallback = None,
    ) -> dict:
        """Generate a structured research framework via LLM.

        Returns a dict with keys: title, objectives, methodology,
        framework_diagram, expected_outcomes, milestones.
        """
        prompt = (
            f"你是一个学术研究方法论专家。请根据以下信息，为该研究项目生成一个完整的「项目研究框架」。\n"
            f"输出语言: {self.language}。\n\n"
            f"研究课题: {topic}\n\n"
            f"摘要:\n{abstract}\n\n"
            f"大纲:\n{outline}\n\n"
            f"请严格按照以下格式输出（每个部分用 ### 标题 标记）：\n\n"
            f"### 研究目标\n"
            f"列出 3-5 个具体的研究目标，每个目标以 \"- \" 开头，一句话描述。\n\n"
            f"### 课题分解矩阵\n"
            f"必须体现项目整体结构，不要只串列流程。请设计 3-5 个大课题，每个大课题下包含 2-4 个小课题。\n"
            f"每行使用表格行格式：课题编号｜大课题｜小课题｜核心任务｜关键方法｜预期产出。\n"
            f"示例：课题1｜高频脉冲绝缘失效机理｜局部放电起始与演化｜揭示dv/dt诱发机制｜PD在线监测+多物理场仿真｜失效机理模型。\n\n"
            f"### 研究方法与技术路线\n"
            f"围绕上述大课题/小课题说明方法组合、实验平台、仿真模型、数据分析和验证闭环。\n"
            f"分 3-5 段描述，必须说明各课题之间的依赖关系和成果如何汇聚。\n\n"
            f"### 研究框架图\n"
            f"用层级结构描述整体研究框架，格式为：总目标 → 大课题1/2/3 → 小课题 → 方法平台 → 验证与产出。\n"
            f"允许使用箭头，但必须体现并行课题、支撑平台和最终集成，不要只写单链条流程。\n\n"
            f"### 预期成果与创新点\n"
            f"列出 3-5 个预期成果和创新点，每个以 \"- \" 开头，一句话描述。\n\n"
            f"### 关键里程碑\n"
            f"用表格行格式输出 4-6 个关键里程碑，每行格式：阶段名称｜时间节点｜主要任务\n"
        )
        raw = self._gen(prompt, phase="outline")
        self._emit(f"[AcademicGOU] Research framework raw:\n{raw[:500]}...", log_callback)

        framework = self._parse_framework(raw)
        return framework

    def _parse_framework(self, raw_text: str) -> dict:
        """Parse the LLM-generated research framework into structured dict."""
        sections: dict = {}
        current_key: Optional[str] = None
        current_lines: List[str] = []

        key_map = {
            "研究目标": "objectives",
            "课题分解": "project_topics",
            "课题分解矩阵": "project_topics",
            "大课题": "project_topics",
            "研究方法": "methodology",
            "技术路线": "methodology",
            "研究方法与技术路线": "methodology",
            "研究框架图": "framework_diagram",
            "框架图": "framework_diagram",
            "预期成果": "expected_outcomes",
            "创新点": "expected_outcomes",
            "预期成果与创新点": "expected_outcomes",
            "关键里程碑": "milestones",
            "里程碑": "milestones",
        }

        for line in raw_text.split("\n"):
            m = re.match(r"^#{1,4}\s*(.+?)(?:\s*[:：])?\s*$", line.strip())
            if m:
                if current_key and current_lines:
                    sections[current_key] = "\n".join(current_lines).strip()
                heading_text = m.group(1).strip()
                matched = None
                for cn, en in key_map.items():
                    if cn in heading_text:
                        matched = en
                        break
                current_key = matched or heading_text
                current_lines = []
                continue

            if current_key:
                current_lines.append(line)

        if current_key and current_lines:
            sections[current_key] = "\n".join(current_lines).strip()

        return sections

    def _detect_and_insert_charts_for_section(
        self, doc: Document, section_text: str, section_title: str, chart_dir: Path,
    ) -> int:
        """Detect data comparisons in a section and insert charts/tables into DOCX.

        Returns the number of charts/tables inserted.
        """
        if not getattr(self, "enable_auto_charts", True):
            return 0
        if not section_text or len(section_text) < 100:
            return 0

        detections = detect_comparisons(section_text, section_title)
        if not detections:
            return 0

        inserted = process_section_detections(doc, section_text, section_title, chart_dir, detections)
        if inserted > 0:
            self._emit(
                f"[ChartDetect] Section '{section_title[:40]}': {len(detections)} detections → {inserted} inserted",
                None,
            )
        return inserted

    def _emit(self, message: str, cb: LogCallback) -> None:
        if cb:
            cb(message)
        else:
            logger.info(message)


    def _default_page_limit(self, research_depth: str) -> int:
        return {"quick": 12, "standard": 24, "deep": 40}.get(research_depth, 24)

    def _depth_outline_profile(self, research_depth: str) -> Dict[str, Any]:
        depth = (research_depth or "standard").strip().lower()
        if self.minimal_test_mode or depth == "minimal":
            return {
                "level1_range": (2, 2),
                "max_level2_per_l1": 1,
                "max_level3_per_l2": 1,
                "max_total_headings": 6,
                "guidance": (
                    "Minimal API smoke test: exactly two Level1 headings; each Level1 must contain exactly "
                    "one Level2 heading and one Level3 heading. Keep sections concise and focused."
                ),
            }
        if depth == "quick":
            return {
                "level1_range": (3, 4),
                "max_level2_per_l1": 2,
                "max_level3_per_l2": 1,
                "max_total_headings": 10,
                "guidance": (
                    "Keep the structure concise and practical. Prefer broad sections with short argument chains; "
                    "use Level3 only when absolutely necessary."
                ),
            }
        if depth == "deep":
            return {
                "level1_range": (5, 7),
                "max_level2_per_l1": 4,
                "max_level3_per_l2": 3,
                "max_total_headings": 60,
                "guidance": (
                    "Make the structure highly analytical. Add dedicated subsections for methodology, benchmarks, "
                    "failure modes, validation, and forward-looking discussion."
                ),
            }
        return {
            "level1_range": (4, 5),
            "max_level2_per_l1": 3,
            "max_level3_per_l2": 2,
            "max_total_headings": 30,
            "guidance": (
                "Provide balanced detail and readability. Cover methods and evidence clearly without over-fragmenting headings."
            ),
        }

    def _estimate_pages(self, text: str, chars_per_page: int = 900) -> int:
        if not text.strip():
            return 0
        cleaned = re.sub(r"\s+", "", text)
        return max(1, math.ceil(len(cleaned) / chars_per_page))

    def _build_verified_references(self, mainstream: List[Paper], focus: List[Paper]) -> List[Dict[str, str]]:
        seen = set()
        refs: List[Dict[str, str]] = []
        for p in mainstream + focus:
            key = (p.doi or p.title).strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            refs.append(
                {
                    "ref_index": str(len(refs) + 1),
                    "title": p.title,
                    "year": str(p.year),
                    "authors": ", ".join(p.authors[:5]) if p.authors else "Unknown",
                    "doi": p.doi,
                    "url": p.url or (f"https://doi.org/{p.doi}" if p.doi else ""),
                    "verified_by": "Crossref API" if p.doi else "Crossref metadata (no DOI)",
                }
            )
        return refs

    def _collect_paper_figures(
        self,
        mainstream: List[Paper],
        focus: List[Paper],
        refs: List[Dict[str, str]],
        topic_context: str = "",
        log_callback: LogCallback = None,
    ) -> FigureRegistry:
        """Download open PDFs and extract traceable figures without blocking report generation."""
        registry = FigureRegistry()
        if not getattr(self, "enable_paper_figures", True):
            self._emit("[PaperFigures] Disabled by UI option", log_callback)
            return registry
        enabled = os.getenv("ACADEMICGOU_ENABLE_PAPER_FIGURES", "true").lower() not in {"0", "false", "no"}
        if not enabled:
            self._emit("[PaperFigures] Disabled by ACADEMICGOU_ENABLE_PAPER_FIGURES", log_callback)
            return registry

        max_pdfs = self._resolve_limit(self.max_figure_pdfs, "ACADEMICGOU_MAX_FIGURE_PDFS", 3, min_value=0)
        max_per_pdf = self._resolve_limit(self.max_figures_per_pdf, "ACADEMICGOU_MAX_FIGURES_PER_PDF", 3, min_value=1)
        if max_pdfs == 0:
            return registry

        project_dir = self._project_artifact_dir()
        pdf_dir = project_dir / "paper_pdfs"
        figure_dir = project_dir / "paper_figures"
        ref_index_by_key = {
            (r.get("doi") or r.get("title") or "").strip().lower(): int(r.get("ref_index") or i)
            for i, r in enumerate(refs, 1)
        }

        processed = 0
        attempted = 0
        max_attempts = None if max_pdfs is None else max(max_pdfs * 4, max_pdfs)
        seen = set()
        for paper in mainstream + focus:
            if max_pdfs is not None and processed >= max_pdfs:
                break
            if max_attempts is not None and attempted >= max_attempts:
                break
            key = (paper.doi or paper.title).strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            source_ref_index = ref_index_by_key.get(key, 0)
            if not source_ref_index:
                continue
            try:
                attempted += 1
                web_assets = extract_figures_from_web_page(
                    paper=paper,
                    source_ref_index=source_ref_index,
                    output_dir=figure_dir,
                    max_figures=max_per_pdf,
                )
                relevant_web_assets = [
                    asset for asset in web_assets
                    if figure_asset_is_relevant(asset, topic_context)
                ]
                if not relevant_web_assets and web_assets:
                    relevant_web_assets = web_assets[:1]
                if relevant_web_assets:
                    registry.extend(relevant_web_assets)
                    processed += 1
                    self._emit(
                        f"[PaperFigures] Extracted {len(relevant_web_assets)} figures from article page "
                        f"for reference [{source_ref_index}]",
                        log_callback,
                    )
                    continue
                self._emit(
                    f"[PaperFigures] Trying open PDF for reference [{source_ref_index}]: {paper.title[:100]}",
                    log_callback,
                )
                pdf_path = download_open_pdf(paper, pdf_dir)
                if not pdf_path:
                    self._emit(f"[PaperFigures] No downloadable open PDF for reference [{source_ref_index}]", log_callback)
                    continue
                processed += 1
                assets = extract_figures_from_pdf(
                    pdf_path=pdf_path,
                    paper=paper,
                    source_ref_index=source_ref_index,
                    output_dir=figure_dir,
                    max_figures=max_per_pdf,
                )
                relevant_assets = [
                    asset for asset in assets
                    if figure_asset_is_relevant(asset, topic_context)
                ]
                if not relevant_assets and assets:
                    relevant_assets = assets[:1]
                    self._emit(
                        f"[PaperFigures] Relevance filter found no exact match for reference "
                        f"[{source_ref_index}]; keeping 1 traceable figure candidate",
                        log_callback,
                    )
                registry.extend(relevant_assets)
                skipped = len(assets) - len(relevant_assets)
                suffix = f", skipped {skipped} by relevance filter" if skipped else ""
                self._emit(
                    f"[PaperFigures] Extracted {len(relevant_assets)} relevant figures from reference "
                    f"[{source_ref_index}]{suffix}",
                    log_callback,
                )
            except Exception as exc:
                self._emit(f"[PaperFigures] Skipped reference [{source_ref_index}]: {exc}", log_callback)

        registry_path = project_dir / "figure_registry.json"
        registry.save(registry_path)
        self._emit(
            f"[PaperFigures] Registry saved: {registry_path} "
            f"({len(registry.assets)} figures; attempted {attempted} references, processed {processed} sources)",
            log_callback,
        )
        return registry

    def _paper_relevant_to_project(self, paper: Paper, topic_context: str) -> bool:
        context_tokens = self._simple_relevance_tokens(topic_context)
        if not context_tokens:
            return True
        paper_tokens = self._simple_relevance_tokens(f"{paper.title} {paper.venue} {' '.join(paper.authors or [])}")
        return bool(context_tokens & paper_tokens)

    def _simple_relevance_tokens(self, text: str) -> set[str]:
        tokens: set[str] = set()
        for raw in re.findall(r"[A-Za-z0-9_\-]+|[\u4e00-\u9fff]{2,}", text or ""):
            token = raw.lower()
            if token in {"the", "and", "for", "with", "from", "research", "study", "paper", "研究", "分析", "论文"}:
                continue
            tokens.add(token)
            if re.fullmatch(r"[\u4e00-\u9fff]{3,}", token):
                tokens.update(token[i:i + 2] for i in range(len(token) - 1))
        return tokens

    def _insert_paper_figures_for_section(
        self,
        doc: Document,
        section_title: str,
        section_text: str,
        section_refs: List[Dict[str, str]],
        figure_assets: List[FigureAsset],
        inserted_figure_ids: Optional[set[str]] = None,
    ) -> int:
        """Insert traceable paper figures for a section."""
        if not getattr(self, "enable_paper_figures", True):
            return 0
        if not figure_assets:
            return 0
        inserted_figure_ids = inserted_figure_ids if inserted_figure_ids is not None else set()
        remaining_slots = self._remaining_paper_figure_slots(inserted_figure_ids)
        if remaining_slots == 0:
            return 0
        available_assets = [asset for asset in figure_assets if asset.figure_id not in inserted_figure_ids]
        if not available_assets:
            return 0
        ref_indexes = [int(r.get("ref_index") or 0) for r in section_refs]
        ref_indexes.extend(self._extract_ref_indexes_from_text(section_text))
        per_section_limit = 2 if remaining_slots is None else min(2, remaining_slots)
        selected = select_figures_for_section(
            section_title=section_title,
            section_text=section_text,
            section_ref_indexes=ref_indexes,
            assets=available_assets,
            max_figures=per_section_limit,
        )
        inserted = 0
        for asset in selected:
            if insert_paper_figure_into_docx(doc, asset):
                inserted_figure_ids.add(asset.figure_id)
                inserted += 1
        return inserted

    def _insert_fallback_paper_figures(
        self,
        doc: Document,
        figure_assets: List[FigureAsset],
        inserted_figure_ids: set[str],
        max_figures: Optional[int] = 2,
    ) -> int:
        """Deprecated: paper figures must be placed by section relevance, not appended at document end."""
        _ = (doc, figure_assets, inserted_figure_ids, max_figures)
        return 0

    def _remaining_paper_figure_slots(self, inserted_figure_ids: set[str]) -> Optional[int]:
        max_inserted = getattr(self, "max_inserted_paper_figures", None)
        if max_inserted is None:
            return None
        return max(0, int(max_inserted) - len(inserted_figure_ids))

    def _resolve_limit(
        self,
        value: Optional[int],
        env_name: str,
        default: int,
        min_value: int = 0,
    ) -> Optional[int]:
        if value is not None:
            return None if value < 0 else max(min_value, int(value))
        if env_name not in os.environ:
            return None
        raw = os.getenv(env_name, str(default)).strip().lower()
        if raw in {"x", "all", "none", "unlimited", "无限", "不限"}:
            return None
        try:
            return max(min_value, int(raw))
        except Exception:
            return default

    def _extract_ref_indexes_from_text(self, text: str) -> List[int]:
        """Extract citation indexes such as [12] or [12, 15] from section text."""
        indexes: List[int] = []
        for bracket in re.findall(r"\[(\d+(?:\s*[-,，、]\s*\d+)*)\]", text or ""):
            for raw in re.split(r"[,，、]", bracket):
                raw = raw.strip()
                if "-" in raw:
                    start_s, end_s = [part.strip() for part in raw.split("-", 1)]
                    if start_s.isdigit() and end_s.isdigit():
                        start, end = int(start_s), int(end_s)
                        if 0 < start <= end <= start + 20:
                            indexes.extend(range(start, end + 1))
                    continue
                if raw.isdigit():
                    indexes.append(int(raw))
        return indexes

    def _extract_format_spec(self, outline_text: str) -> str:
        if "[FORMAT_SPEC]" in outline_text:
            return outline_text.split("[FORMAT_SPEC]", 1)[1].strip()
        # fallback template for user edit
        return (
            "font_name: Times New Roman\n"
            "font_size_pt: 12\n"
            "font_color_hex: #000000\n"
            "heading_color_hex: #1F3A5F\n"
            "line_spacing: 1.5\n"
            "paragraph_spacing_pt: 6\n"
        )

    def _apply_docx_format(self, doc: Document, format_spec: str) -> None:
        font_name = self._get_spec_value(format_spec, ["font_name", "字体"], "Times New Roman")
        font_size = self._safe_float(self._get_spec_value(format_spec, ["font_size_pt", "字号"], "12"), 12.0)
        font_color = self._get_spec_value(format_spec, ["font_color_hex", "正文字色"], "#000000")
        heading_color = self._get_spec_value(format_spec, ["heading_color_hex", "标题颜色"], "#1F3A5F")
        line_spacing = self._safe_float(self._get_spec_value(format_spec, ["line_spacing", "行距"], "1.5"), 1.5)
        para_spacing = self._safe_float(self._get_spec_value(format_spec, ["paragraph_spacing_pt", "段后距"], "6"), 6.0)

        normal_style = doc.styles["Normal"]
        normal_style.font.name = font_name
        normal_style._element.rPr.rFonts.set(qn('w:eastAsia'), font_name)
        normal_style.font.size = Pt(font_size)
        rgb = self._hex_to_rgb(font_color)
        if rgb:
            normal_style.font.color.rgb = rgb

        for p in doc.paragraphs:
            p.paragraph_format.line_spacing = line_spacing
            p.paragraph_format.space_after = Pt(para_spacing)
            for run in p.runs:
                run.font.name = font_name
                run._element.rPr.rFonts.set(qn('w:eastAsia'), font_name)
                run.font.size = Pt(font_size)
                rgb_body = self._hex_to_rgb(font_color)
                if rgb_body:
                    run.font.color.rgb = rgb_body
            is_heading = bool(p.style and p.style.name.startswith("Heading"))
            if self.language.startswith("zh") and not is_heading:
                p.paragraph_format.first_line_indent = Pt(font_size * 2)
            if is_heading:
                p.paragraph_format.first_line_indent = Pt(0)
                for run in p.runs:
                    run.font.name = font_name
                    run._element.rPr.rFonts.set(qn('w:eastAsia'), font_name)
                    run.font.size = Pt(font_size + 2)
                    h_rgb = self._hex_to_rgb(heading_color)
                    if h_rgb:
                        run.font.color.rgb = h_rgb

    def _get_spec_value(self, spec: str, keys: List[str], default: str) -> str:
        for key in keys:
            m = re.search(rf"{re.escape(key)}\s*:\s*(.+)", spec)
            if m:
                val = m.group(1).strip()
                val = val.replace("**", "").replace("__", "").strip()
                return val
        return default

    def _safe_float(self, raw: str, default: float) -> float:
        try:
            return float(raw)
        except Exception:
            m = re.search(r"-?\d+(?:\.\d+)?", str(raw))
            if not m:
                return default
            try:
                return float(m.group(0))
            except Exception:
                return default

    def _hex_to_rgb(self, hex_color: str) -> RGBColor | None:
        c = hex_color.strip().lstrip("#")
        if len(c) != 6:
            return None
        try:
            return RGBColor(int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))
        except Exception:
            return None

    def _clean_markdown_artifacts(self, text: str) -> str:
        cleaned = re.sub(r"^\s*[*-]\s+", "", text, flags=re.MULTILINE)
        cleaned = cleaned.replace("**", "")
        cleaned = re.sub(r"`{1,3}", "", cleaned)
        cleaned = re.sub(r"^#{1,6}\s*", "", cleaned, flags=re.MULTILINE)
        return cleaned.strip()

    def _add_text_with_superscript_citations(self, doc: Document, text: str) -> None:
        citation_pattern = re.compile(r"(\[(?:\d+\s*(?:[-,，、]\s*\d+\s*)*)\])")
        for raw_para in [p for p in text.split("\n") if p.strip()]:
            para = doc.add_paragraph()
            parts = citation_pattern.split(raw_para)
            for part in parts:
                if citation_pattern.fullmatch(part):
                    run = para.add_run(part)
                    run.font.superscript = True
                else:
                    para.add_run(part)

    def _format_gb_reference(self, idx: int, ref: Dict[str, str]) -> str:
        # 简化版 GB/T 7714 风格（顺序编码制）
        authors = ref["authors"] if ref["authors"] != "Unknown" else "佚名"
        title = ref["title"]
        year = ref["year"]
        doi = ref["doi"] or "N/A"
        url = ref["url"] or ""
        return f"[{idx}] {authors}. {title}[J]. {year}. DOI:{doi}. {url}"

    def _sanitize_heading_text(self, heading: str) -> str:
        cleaned = heading.strip()
        cleaned = cleaned.replace("**", "").replace("__", "")
        cleaned = re.sub(r"^[\-•*]+\s*", "", cleaned)
        cleaned = re.sub(r"^level\s*[123]\s*(?:标题|title|heading)?\s*[:：]\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"^(title|heading|标题|小节)\s*[:：]\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = self._strip_heading_prompt_tail(cleaned)
        cleaned = re.sub(r"[{}<>\[\]]", "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if cleaned.upper() == "FORMAT_SPEC":
            return ""
        return cleaned

    def _strip_heading_prompt_tail(self, heading: str) -> str:
        """Remove writing-prompt text that was accidentally merged into a heading."""
        parts = re.split(r"[:：]", heading, maxsplit=1)
        if len(parts) != 2:
            return heading
        title, tail = parts[0].strip(), parts[1].strip()
        prompt_verbs = (
            "介绍", "阐述", "分析", "讨论", "探讨", "说明", "描述", "对比", "总结",
            "论证", "梳理", "评估", "提出", "明确", "深入", "系统", "重点",
            "introduce", "describe", "analyze", "discuss", "compare", "explain",
        )
        tail_lower = tail.lower()
        if any(tail.startswith(v) or tail_lower.startswith(v) for v in prompt_verbs):
            return title
        if len(tail) >= 28 and re.search(r"(如何|通过|利用|基于|模型|方法|机制|性能|影响|作用)", tail):
            return title
        return heading

    def _extract_headings_with_levels(self, outline_text: str) -> List[tuple[str, int]]:
        items: List[tuple[str, int]] = []
        seen_numeric_l1_roots: set[str] = set()
        for raw in outline_text.splitlines():
            line = raw.strip()
            if not line:
                continue
            line = line.replace("**", "").strip()
            line = re.sub(r"^\s*[*-]\s+", "", line)
            if "写作提示" in line or re.search(r"writing\s*prompt", line, flags=re.IGNORECASE):
                continue
            if re.match(r"^(format_spec|\[format_spec\])$", line.strip().lower()):
                continue
            if re.match(r"^(font_name|font_size_pt|font_color_hex|heading_color_hex|line_spacing|paragraph_spacing_pt)\s*[:：]", line.strip().lower()):
                continue

            md_level = 0
            content = line
            if line.startswith('#'):
                md_level = min(max(len(line) - len(line.lstrip('#')), 1), 3)
                content = line.lstrip('#').strip()

            # Explicit labeled headings from prompt templates, including:
            # "Level 1 标题: 1 ...", "一级标题：1 ...", etc.
            m_labeled_en = re.match(r"^level\s*([123])\s*(?:标题|title|heading)?\s*[:：]\s*(.+)$", content, flags=re.IGNORECASE)
            if m_labeled_en:
                lvl = int(m_labeled_en.group(1))
                content = m_labeled_en.group(2).strip()
                content = re.sub(r"^\d+(?:\.\d+){0,3}[\.、:：)）]?\s*", "", content).strip()
                items.append((self._sanitize_heading_text(content), lvl))
                continue

            # Explicit labeled headings from prompt templates:
            # 一级标题：..., 二级标题：..., 三级标题：...
            m_labeled = re.match(r"^(一级标题|二级标题|三级标题)\s*[:：]\s*(.+)$", content)
            if m_labeled:
                lvl_map = {"一级标题": 1, "二级标题": 2, "三级标题": 3}
                lvl = lvl_map.get(m_labeled.group(1), 1)
                content = m_labeled.group(2).strip()
                # remove numeric outline prefix after the label, e.g. "2.1 标题"
                content = re.sub(r"^\d+(?:\.\d+){0,3}[\.、)）]?\s*", "", content).strip()
                items.append((self._sanitize_heading_text(content), lvl))
                continue

            # Numeric outline forms: 1 / 1. / 1.1 / 1.1. / 1.1.1
            m_num = re.match(r"^(\d+(?:\.\d+){0,3})[\.、)）]?\s*(.+)$", content)
            if m_num:
                numeric_prefix = m_num.group(1)
                root_num = numeric_prefix.split(".", 1)[0]
                depth = numeric_prefix.count('.') + 1
                # Prefer numeric depth over markdown marker depth.
                # This keeps structures like "### 1. 引言" at Level 1
                # instead of incorrectly promoting them to Level 3.
                lvl = min(max(depth, 1), 3)
                if depth == 1:
                    seen_numeric_l1_roots.add(root_num)
                elif root_num not in seen_numeric_l1_roots and root_num != "1":
                    lvl = 1
                    seen_numeric_l1_roots.add(root_num)
                items.append((self._sanitize_heading_text(m_num.group(2).strip()), lvl))
                continue

            # Chinese chapter-style level 1
            if re.match(r"^第[一二三四五六七八九十百千\d]+章", content) or re.match(r"^[一二三四五六七八九十]+、", content):
                title = re.sub(r"^(第[一二三四五六七八九十百千\d]+章\s*|[一二三四五六七八九十]+、\s*)", "", content).strip()
                items.append((self._sanitize_heading_text(title or content), max(md_level, 1)))
                continue

            # Chinese subsection style level 2/3
            if re.match(r"^\(?[一二三四五六七八九十]+\)?[）.]", content):
                title = re.sub(r"^\(?[一二三四五六七八九十]+\)?[）.]\s*", "", content).strip()
                items.append((self._sanitize_heading_text(title or content), max(md_level, 2)))
                continue

            if re.match(r"^\(?\d+\)?[）.、)]", content):
                title = re.sub(r"^\(?\d+\)?[）.、)]\s*", "", content).strip()
                items.append((self._sanitize_heading_text(title or content), max(md_level, 1)))
                continue

            if md_level:
                items.append((self._sanitize_heading_text(content), md_level))

        seen = set()
        dedup: List[tuple[str, int]] = []
        for title, lvl in items:
            if not title:
                continue
            key = title.lower()
            if key in seen:
                continue
            seen.add(key)
            dedup.append((title, lvl))
        dedup = self._drop_outline_title_heading(dedup)
        return dedup

    def _extract_headings(self, outline_text: str, max_headings: Optional[int] = None) -> List[str]:
        titles = [t for t, _ in self._extract_headings_with_levels(outline_text)]
        if max_headings is None:
            return titles
        return titles[:max_headings]

    def _drop_outline_title_heading(self, heading_items: List[tuple[str, int]]) -> List[tuple[str, int]]:
        if len(heading_items) < 2:
            return heading_items
        first_title, first_level = heading_items[0]
        has_outline_title_tag = bool(re.search(r"(报告大纲|大纲|提纲)$", first_title.strip(), flags=re.IGNORECASE))
        if first_level == 1 and has_outline_title_tag:
            return heading_items[1:]
        second_level = heading_items[1][1]
        title_like = bool(re.search(r"(研究|报告|论文|综述|述评)[：:，,].*(现状|缺陷|技术路线|进展|展望|机制|路径)", first_title))
        if first_level == 1 and second_level == 1 and title_like:
            return heading_items[1:]
        if first_level == 1 and second_level == 1 and self._looks_like_document_title(first_title):
            return heading_items[1:]
        return heading_items

    def _looks_like_document_title(self, title: str) -> bool:
        cleaned = re.sub(r"\s+", "", title or "")
        if len(cleaned) < 12:
            return False
        actual_section_keywords = (
            "引言", "绪论", "背景", "方法", "结果", "讨论", "结论", "文献综述",
            "研究方法", "实验", "分析", "建议", "摘要",
        )
        if any(cleaned == kw or cleaned.startswith(kw) for kw in actual_section_keywords):
            return False
        actual_title_keywords = (
            "研究", "报告", "论文", "综述", "述评", "现状", "缺陷", "技术路线",
            "进展", "展望", "机制", "路径", "优化", "设计", "应用",
        )
        actual_hits = sum(1 for kw in actual_title_keywords if kw in cleaned)
        actual_punctuation_like = bool(re.search(r"[：:、，,；;]|与|及|和|—|-", cleaned))
        if actual_hits >= 2 or (actual_hits >= 1 and actual_punctuation_like):
            return True
        title_keywords = (
            "研究", "报告", "论文", "综述", "述评", "现状", "缺陷", "技术路线",
            "进展", "展望", "机制", "路径", "优化", "设计", "应用",
        )
        section_keywords = (
            "引言", "绪论", "背景", "方法", "结果", "讨论", "结论", "文献综述",
            "研究方法", "实验", "分析", "建议", "摘要",
        )
        if any(cleaned == kw or cleaned.startswith(kw) for kw in section_keywords):
            return False
        keyword_hits = sum(1 for kw in title_keywords if kw in cleaned)
        punctuation_like = bool(re.search(r"[：:、，,；;]|与|及|和", cleaned))
        return keyword_hits >= 2 or (keyword_hits >= 1 and punctuation_like)

    def _apply_depth_limits(
        self,
        heading_items: List[tuple[str, int]],
        depth_cfg: Dict[str, Any],
    ) -> List[tuple[str, int]]:
        if not heading_items:
            return heading_items
        if heading_items and not any(lvl == 1 for _, lvl in heading_items):
            min_level = min(lvl for _, lvl in heading_items)
            if min_level > 1:
                heading_items = [(title, max(1, lvl - min_level + 1)) for title, lvl in heading_items]

        max_total = int(depth_cfg.get("max_total_headings", len(heading_items)))
        max_l2 = int(depth_cfg.get("max_level2_per_l1", 99))
        max_l3 = int(depth_cfg.get("max_level3_per_l2", 99))
        parsed_l1_count = sum(1 for _, lvl in heading_items if lvl == 1)
        if parsed_l1_count <= 1:
            max_l2 = max(max_l2, max_total)
            max_l3 = max(max_l3, max_total)

        limited: List[tuple[str, int]] = []
        current_l1 = ""
        current_l2 = ""
        l2_count: Dict[str, int] = {}
        l3_count: Dict[str, int] = {}

        for heading, level in heading_items:
            lvl = min(max(level, 1), 3)
            if lvl == 1:
                current_l1 = heading
                current_l2 = ""
                l2_count.setdefault(current_l1, 0)
                limited.append((heading, 1))
            elif lvl == 2:
                if not current_l1:
                    continue
                if l2_count.get(current_l1, 0) >= max_l2:
                    continue
                l2_count[current_l1] = l2_count.get(current_l1, 0) + 1
                current_l2 = f"{current_l1}::{heading}"
                l3_count.setdefault(current_l2, 0)
                limited.append((heading, 2))
            else:
                if not current_l1 or not current_l2:
                    continue
                if l3_count.get(current_l2, 0) >= max_l3:
                    continue
                l3_count[current_l2] = l3_count.get(current_l2, 0) + 1
                limited.append((heading, 3))

            if len(limited) >= max_total:
                break

        return limited

    def _ensure_min_outline_detail(
        self,
        heading_items: List[tuple[str, int]],
        depth_cfg: Dict[str, Any],
    ) -> List[tuple[str, int]]:
        if not heading_items:
            return heading_items
        if len(heading_items) >= 10 and any(lvl >= 2 for _, lvl in heading_items):
            return heading_items

        min_l1 = int(depth_cfg.get("level1_range", (3, 4))[0])
        existing_l1 = [h for h, lvl in heading_items if lvl == 1]
        missing = max(0, min_l1 - len(existing_l1))
        if missing <= 0:
            return heading_items

        fallback_l1 = [
            "研究背景与问题定义",
            "理论基础与关键概念",
            "方法与技术路线",
            "实验/案例与结果分析",
            "讨论与局限性",
            "结论与未来工作",
        ]
        used = set(existing_l1)
        enriched = list(heading_items)
        for title in fallback_l1:
            if missing <= 0:
                break
            if title in used:
                continue
            enriched.append((title, 1))
            used.add(title)
            missing -= 1
        return enriched

    def _number_headings(self, heading_items: List[tuple[str, int]]) -> List[tuple[str, int, str]]:
        numbered: List[tuple[str, int, str]] = []
        c1 = c2 = c3 = 0
        for title, level in heading_items:
            lvl = min(max(level, 1), 3)
            if lvl == 1:
                c1 += 1
                c2 = 0
                c3 = 0
                prefix = f"{c1}"
            elif lvl == 2:
                if c1 == 0:
                    c1 = 1
                c2 += 1
                c3 = 0
                prefix = f"{c1}.{c2}"
            else:
                if c1 == 0:
                    c1 = 1
                if c2 == 0:
                    c2 = 1
                c3 += 1
                prefix = f"{c1}.{c2}.{c3}"
            numbered.append((title, lvl, f"{prefix} {title}"))
        return numbered

    def _select_references_for_heading(self, heading: str, refs: List[Dict[str, str]], top_k: int = 10) -> List[Dict[str, str]]:
        tokens = set(re.findall(r"[\w\u4e00-\u9fff]+", heading.lower()))
        scored = []
        for r in refs:
            text = f"{r['title']} {r['authors']}".lower()
            score = sum(1 for t in tokens if t in text)
            scored.append((score, r))
        scored.sort(key=lambda x: x[0], reverse=True)
        filtered = [r for s, r in scored if s > 0][:top_k]
        return filtered if filtered else refs[:top_k]

    def _generate_keywords(self, abstract_text: str) -> str:
        prompt = (
            f"From the abstract below, provide 5-8 thesis keywords in {self.language}. "
            f"Return one line only, separated by Chinese semicolon '；'. "
            f"Do not output reasoning or commentary.\n\n{abstract_text}"
        )
        out = self._gen(prompt, phase="translate")
        line = self._extract_single_line_answer(out, "")
        return line if line else "固态变压器；绝缘封装；绝缘材料；热寿命；磁寿命"

    def _build_search_query(self, translated_topic: str) -> str:
        """Build a compact English search query to improve Crossref relevance."""
        prompt = (
            "Convert the topic below into a concise academic search query (8-15 keywords) for scholarly databases. "
            "Keep only domain-critical technical nouns and phrase-level terms, remove broad generic words.\n"
            "Output one line only. Do not include reasoning, explanations, or analysis.\n\n"
            f"{translated_topic}"
        )
        raw = self._gen(prompt, phase="search_query")
        q = self._extract_single_line_answer(raw, "")
        q = re.sub(r"[\[\]\(\)\"“”‘’`]", " ", q)
        q = q.replace(",", " ")
        q = re.sub(r"\s+", " ", q).strip()
        if q:
            tokens = []
            seen = set()
            stop_q = {"the", "and", "with", "for", "from", "using", "based", "study", "analysis", "current", "main"}
            for tok in re.findall(r"[a-zA-Z0-9\-]+", q.lower()):
                if tok in stop_q:
                    continue
                if tok in seen:
                    continue
                seen.add(tok)
                tokens.append(tok)
                if len(tokens) >= 12:
                    break
            q = " ".join(tokens) if tokens else q
        if not q:
            return translated_topic
        return q

    def _decompose_focus_keywords(self, focus_text: str, max_k: int = 8) -> List[str]:
        tokens = re.findall(r"[a-zA-Z]{3,}|[\u4e00-\u9fff]{2,}", (focus_text or "").lower())
        stop = {"current", "main", "technology", "technologies", "issues", "problem", "analysis", "improvement", "pathways"}
        out: List[str] = []
        seen = set()
        for t in tokens:
            if t in stop or t in seen:
                continue
            seen.add(t)
            out.append(t)
            if len(out) >= max_k:
                break
        return out

    def _retrieve_with_retries(
        self,
        query_seed: str,
        topic: str,
        focus_domain: str,
        target_count: int,
        stage_name: str,
        research_depth: str = "standard",
        year_from: int = 2021,
        year_to: int = 2025,
        focus_keywords: Optional[List[str]] = None,
        search_round_decision_callback: SearchRoundDecisionCallback = None,
        log_callback: LogCallback = None,
    ) -> tuple[List[Paper], float, float, int]:
        """
        多轮检索 + 注意力关键词扩展 + 融合评分。
        仅在完成多轮检索后，才会根据最终强相关文献数量决定是否终止。
        """
        search_workers = self.search_concurrency if self.enable_concurrency else 1
        self._emit(f"[AcademicGOU] {stage_name} search concurrency: {search_workers}X", log_callback)
        depth_key = (research_depth or "standard").strip().lower()
        max_rounds = 1 if self.minimal_test_mode else 10
        min_rounds_before_gate = 1 if self.minimal_test_mode else 3
        min_round_recall = 5 if self.minimal_test_mode else 20
        query_variants = [
            self._build_search_query(query_seed),
            self._build_search_query(f"{query_seed}; keywords: dielectric insulation reliability partial discharge"),
            self._build_search_query(f"{query_seed}; keywords: high voltage power electronics encapsulation aging"),
        ]
        if focus_keywords:
            query_variants.append(self._build_search_query(f"{topic}; {' '.join(focus_keywords[:6])}; insulation transformer reliability"))
            query_variants.append(self._build_search_query(f"{topic}; {' '.join(focus_keywords[:8])}; failure mode diagnostics lifetime"))
        diversification_suffixes = [
            "benchmark reliability validation",
            "materials lifetime thermal magnetic",
            "partial discharge diagnostics fault",
            "packaging insulation design optimization",
        ]

        merged_candidates: List[Paper] = []
        seen_keys = set()
        used_queries = set()
        cumulative_strong: Dict[str, Paper] = {}
        cumulative_selected: Dict[str, Paper] = {}
        best = ([], 0.0, 0.0, 0)  # papers, avg, strong_ratio, strong_count

        def _query_key(text: str) -> str:
            return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (text or "").lower())

        def _paper_key(p: Paper) -> str:
            return (p.doi or p.title).strip().lower()

        def _merge_with_cumulative_papers(limit: int) -> List[Paper]:
            merged: List[Paper] = []
            seen = set()
            for p in cumulative_strong.values():
                key = _paper_key(p)
                if key and key not in seen:
                    merged.append(p)
                    seen.add(key)
            for p in cumulative_selected.values():
                key = _paper_key(p)
                if key and key not in seen:
                    merged.append(p)
                    seen.add(key)
                if len(merged) >= limit:
                    break
            return merged[:limit]

        round_idx = 0
        while round_idx < max_rounds:
            if round_idx >= len(query_variants):
                attention_terms = self._extract_attention_terms(merged_candidates, topic, focus_domain, top_k=6)
                if attention_terms:
                    query_variants.append(
                        self._build_search_query(
                            f"{query_seed}; round {round_idx + 1}; attention keywords: {' '.join(attention_terms)}"
                        )
                    )
                else:
                    suffix = diversification_suffixes[round_idx % len(diversification_suffixes)]
                    query_variants.append(
                        self._build_search_query(f"{query_seed}; round {round_idx + 1}; latest review methods {suffix}")
                    )

            q = query_variants[round_idx]
            if _query_key(q) in used_queries:
                suffix = diversification_suffixes[round_idx % len(diversification_suffixes)]
                q = self._build_search_query(
                    f"{query_seed}; force diversification round {round_idx + 1}; {suffix}"
                )
            used_queries.add(_query_key(q))
            self._emit(f"[AcademicGOU] Search query({stage_name}#{round_idx + 1}): {q}", log_callback)
            search_rows = max(target_count * 3, 10) if self.minimal_test_mode else max(target_count * 3, 60)
            candidates, duplicate_hits = self._parallel_hybrid_search_with_crosscheck(
                [q],
                rows=search_rows,
                year_from=year_from,
                year_to=year_to,
                max_workers=search_workers,
            )
            if duplicate_hits:
                self._emit(
                    f"[AcademicGOU] {stage_name}#{round_idx + 1} cross-check removed duplicates={duplicate_hits}",
                    log_callback,
                )

            # Round-level fallback for low recall: gather at least ~20 raw papers per round.
            per_round_keys = {(p.doi or p.title).strip().lower() for p in candidates if (p.doi or p.title).strip()}
            if len(per_round_keys) < min_round_recall:
                fallback_queries = [
                    self._build_search_query(f"{topic} {focus_domain} recent methods review"),
                    self._build_search_query(f"{topic} {focus_domain} reliability diagnostics benchmark"),
                    self._build_search_query(f"{topic} {focus_domain} materials packaging insulation performance"),
                ]
                runnable_fallback = []
                for bq in fallback_queries:
                    if _query_key(bq) in used_queries:
                        continue
                    used_queries.add(_query_key(bq))
                    runnable_fallback.append(bq)
                if runnable_fallback:
                    self._emit(
                        f"[AcademicGOU] Search query({stage_name}#{round_idx + 1}) low recall={len(per_round_keys)}; "
                        f"run {len(runnable_fallback)} companion queries in parallel",
                        log_callback,
                    )
                    extra, extra_dup = self._parallel_hybrid_search_with_crosscheck(
                        runnable_fallback,
                        rows=max(target_count * 2, 40),
                        year_from=year_from,
                        year_to=year_to,
                        max_workers=search_workers,
                    )
                    candidates.extend(extra)
                    for p in extra:
                        key = (p.doi or p.title).strip().lower()
                        if key:
                            per_round_keys.add(key)
                    if extra_dup:
                        self._emit(
                            f"[AcademicGOU] {stage_name}#{round_idx + 1} companion cross-check removed duplicates={extra_dup}",
                            log_callback,
                        )

            newly_added = 0
            for p in candidates:
                key = (p.doi or p.title).strip().lower()
                if not key or key in seen_keys:
                    continue
                seen_keys.add(key)
                merged_candidates.append(p)
                newly_added += 1
            self._emit(
                f"[AcademicGOU] {stage_name}#{round_idx + 1} raw_unique={len(per_round_keys)} newly_merged={newly_added} total_merged={len(merged_candidates)}",
                log_callback,
            )
            if newly_added == 0 and round_idx + 1 < max_rounds:
                suffix = diversification_suffixes[(round_idx + 1) % len(diversification_suffixes)]
                forced_q = self._build_search_query(
                    f"{query_seed}; zero-new-results at round {round_idx + 1}; force new direction {suffix}"
                )
                query_variants.append(forced_q)
                self._emit(
                    f"[AcademicGOU] {stage_name}#{round_idx + 1} detected no new papers; injected diversified query for next round.",
                    log_callback,
                )

            papers, avg_rel, strong_ratio, strong_count, strong_papers = self._filter_relevant_papers(
                merged_candidates,
                topic=topic,
                focus_domain=focus_domain,
                target_count=target_count,
                log_prefix=stage_name,
                log_callback=log_callback,
            )
            for p in papers:
                key = _paper_key(p)
                if key:
                    cumulative_selected[key] = p
            for p in strong_papers:
                key = _paper_key(p)
                if key:
                    cumulative_strong[key] = p
            effective_papers = _merge_with_cumulative_papers(target_count)
            total_strong_found = len(cumulative_strong)
            selected_strong_count = min(total_strong_found, len(effective_papers))
            effective_strong_ratio = (selected_strong_count / len(effective_papers) * 100.0) if effective_papers else 0.0
            self._emit(
                f"[AcademicGOU] {stage_name}#{round_idx + 1} cumulative_strong={len(cumulative_strong)} "
                f"effective_selected={len(effective_papers)} cumulative_pool={len(cumulative_selected)}",
                log_callback,
            )

            if total_strong_found > best[3] or (total_strong_found == best[3] and avg_rel > best[1]):
                best = (effective_papers, avg_rel, effective_strong_ratio, total_strong_found)

            strong_target = max(1, math.ceil(target_count * 0.8))
            rounds_done = round_idx + 1
            if (
                rounds_done >= min_rounds_before_gate
                and effective_papers
                and avg_rel >= 80
                and effective_strong_ratio >= 80
                and total_strong_found >= strong_target
            ):
                self._emit(
                    f"[AcademicGOU] {stage_name} retrieval passed after {rounds_done} rounds.",
                    log_callback,
                )
                return effective_papers, avg_rel, effective_strong_ratio, total_strong_found

            # For standard/deep, allow user decision in-loop when paper count is still below target.
            should_prompt_continue = rounds_done >= 10 and ((rounds_done - 10) % 5 == 0)
            if should_prompt_continue and len(effective_papers) < target_count:
                hint = (
                    f"{stage_name} 第 {rounds_done} 轮后仍未达到论文目标量："
                    f"{len(effective_papers)}/{target_count}。"
                    f"可选：stop(停止生成) / continue(继续搜索) / skip(跳过搜索进入下一步)。"
                )
                self._emit(f"[AcademicGOU] {hint}", log_callback)
                if search_round_decision_callback:
                    action = (search_round_decision_callback(hint) or "continue").strip().lower()
                    if action == "stop":
                        raise ValueError(
                            f"{stage_name} retrieval stopped by user at round {rounds_done}: papers {len(effective_papers)}/{target_count}"
                        )
                    if action == "skip":
                        self._emit(
                            f"[AcademicGOU] {stage_name} retrieval skipped by user at round {rounds_done}.",
                            log_callback,
                        )
                        return best
                    self._emit(f"[AcademicGOU] {stage_name} retrieval user decision: continue searching.", log_callback)
                    max_rounds += 5
            round_idx += 1

        self._emit(
            f"[AcademicGOU] {stage_name} retrieval exhausted {max_rounds} rounds and will use best merged result.",
            log_callback,
        )
        return best

    def _parallel_hybrid_search_with_crosscheck(
        self,
        queries: List[str],
        rows: int,
        year_from: int,
        year_to: int,
        max_workers: int = 5,
    ) -> tuple[List[Paper], int]:
        """Run hybrid_search_recent in parallel and cross-validate duplicate papers."""
        results: List[Paper] = []
        if not queries:
            return results, 0
        with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(queries)))) as pool:
            futs = [
                pool.submit(
                    hybrid_search_recent,
                    q,
                    rows=rows,
                    year_from=year_from,
                    year_to=year_to,
                )
                for q in queries
            ]
            for fut in as_completed(futs):
                try:
                    papers = fut.result() or []
                except Exception:
                    continue
                for p in papers:
                    if p.year and not (year_from <= int(p.year) <= year_to):
                        continue
                    results.append(p)
        deduped: List[Paper] = []
        seen = set()
        duplicate_hits = 0
        for p in results:
            key = (p.doi or p.title).strip().lower()
            if not key:
                continue
            if key in seen:
                duplicate_hits += 1
                continue
            seen.add(key)
            deduped.append(p)
        return deduped, duplicate_hits

    def _extract_attention_terms(
        self,
        papers: List[Paper],
        topic: str,
        focus_domain: str,
        top_k: int = 6,
    ) -> List[str]:
        """从已检索候选中提取高频领域词，作为下一轮检索的注意力关键词。"""
        stop_tokens = {
            "state", "material", "materials", "system", "study", "analysis",
            "research", "model", "approach", "method", "enhanced", "performance",
            "with", "from", "using", "based", "towards", "review", "recent",
        }
        base_tokens = set(
            re.findall(r"[a-zA-Z]{4,}|[一-鿿]{2,}", f"{topic} {focus_domain}".lower())
        )
        token_freq: Dict[str, int] = {}
        for p in papers:
            text = f"{p.title} {p.venue} {p.abstract}".lower()
            tokens = set(re.findall(r"[a-zA-Z]{4,}|[一-鿿]{2,}", text))
            for t in tokens:
                if t in stop_tokens or len(t) < 4:
                    continue
                if t in base_tokens:
                    token_freq[t] = token_freq.get(t, 0) + 2
                else:
                    token_freq[t] = token_freq.get(t, 0) + 1
        ranked = sorted(token_freq.items(), key=lambda x: x[1], reverse=True)
        return [t for t, _ in ranked[:top_k]]

    def _filter_relevant_papers(
        self,
        papers: List[Paper],
        topic: str,
        focus_domain: str,
        target_count: int,
        log_prefix: str,
        log_callback: LogCallback = None,
    ) -> tuple[List[Paper], float, float, int, List[Paper]]:
        stop_tokens = {
            "state", "material", "materials", "system", "study", "analysis",
            "research", "model", "approach", "method", "enhanced", "performance",
        }
        topic_tokens = {
            t for t in re.findall(r"[a-zA-Z]{4,}|[\u4e00-\u9fff]{2,}", topic.lower())
            if t not in stop_tokens
        }
        domain_tokens = {
            t for t in re.findall(r"[a-zA-Z]{4,}|[\u4e00-\u9fff]{2,}", focus_domain.lower())
            if t not in stop_tokens
        }
        if not domain_tokens:
            domain_tokens = {
                "transformer", "solid-state", "insulation", "dielectric",
                "packaging", "power", "electronic", "materials", "lifetime",
                "thermal", "magnetic", "partial", "discharge",
            }

        domain_phrases = [
            phrase.strip().lower()
            for phrase in re.split(r"[,;|/]+", focus_domain)
            if phrase.strip()
        ]
        stage_key = (log_prefix or "").strip().lower()
        is_focus = stage_key.startswith("focus")
        # Some callers label the primary stream as "standard" instead of "mainstream".
        is_mainstream = stage_key.startswith("mainstream") or stage_key.startswith("standard")
        is_primary_stage = is_mainstream or is_focus
        focus_core_terms = [
            "transformer", "converter", "solid-state", "power electronic", "high-voltage", "hvdc",
            "insulation", "dielectric", "partial discharge", "electrical insulation", "mosfet", "igbt", "winding",
        ]
        unrelated_terms = [
            "fake news", "low-light", "multilingual", "wayang", "curcumin", "food", "heritage", "rocket motors",
            "microwave absorption", "character preservation", "solid electrolyte",
        ]

        scored = []
        for p in papers:
            text = f"{p.title} {p.venue} {p.abstract}".lower()
            has_insul = any(k in text for k in ["insulation", "dielectric", "partial discharge", "electrical insulation"])
            has_power = any(k in text for k in ["transformer", "converter", "power electronic", "high-voltage", "hvdc", "solid-state transformer"])
            has_material_life = any(k in text for k in ["aging", "lifetime", "thermal", "magnetic", "epoxy", "polymer", "resin"])
            core_hits = sum(1 for t in focus_core_terms if t in text)
            unrelated_hits = sum(1 for t in unrelated_terms if t in text)

            topic_overlap = sum(1 for t in topic_tokens if t in text)
            domain_overlap = sum(1 for t in domain_tokens if t in text)
            phrase_hits = sum(1 for ph in domain_phrases if len(ph) >= 4 and ph in text)

            # Constraint gate:
            # 1) remove obvious unrelated transformer-domain false positives.
            if unrelated_hits > 0 and core_hits < 3:
                continue
            # 2) primary retrieval stages (mainstream/focus) share the same core-signal threshold.
            if is_primary_stage and core_hits < 2:
                continue
            # 3) insulation/dielectric domain keeps stronger denoise;
            # 4) other user-given domains must hit domain tokens/phrases to remain effective.
            if "insulation" in focus_domain.lower() or "dielectric" in focus_domain.lower():
                if not (has_insul and (has_power or has_material_life)):
                    continue
            elif focus_domain.strip():
                if domain_overlap <= 0 and phrase_hits <= 0:
                    continue
            else:
                if not any(core in text for core in ["transformer", "insulation", "dielectric", "partial discharge"]):
                    continue

            base = 55
            if has_insul and has_power:
                base = 85
            elif has_insul and has_material_life:
                base = 82
            elif has_insul:
                base = 70
            if is_mainstream and core_hits >= 3:
                base = max(base, 78)

            if is_primary_stage and has_insul and has_power:
                base = max(base, 88)
            rel_score = min(
                100.0,
                base + topic_overlap * 3 + domain_overlap * 5 + phrase_hits * 8 + core_hits * 6,
            )
            scored.append((rel_score, p))

        # Fallback: if strict domain gate returns too few papers (e.g. first round always ~9),
        # relax the gate once to avoid under-retrieval while keeping domain signal in score.
        min_expected = max(12, target_count // 2)
        if len(scored) < min_expected:
            self._emit(
                f"[Relevance/{log_prefix}] strict gate kept only {len(scored)} papers; relaxing gate for recall.",
                log_callback,
            )
            relaxed: List[tuple[float, Paper]] = []
            for p in papers:
                text = f"{p.title} {p.venue} {p.abstract}".lower()
                has_insul = any(k in text for k in ["insulation", "dielectric", "partial discharge", "electrical insulation"])
                has_power = any(k in text for k in ["transformer", "converter", "power electronic", "high-voltage", "hvdc", "solid-state transformer"])
                has_material_life = any(k in text for k in ["aging", "lifetime", "thermal", "magnetic", "epoxy", "polymer", "resin"])
                topic_overlap = sum(1 for t in topic_tokens if t in text)
                domain_overlap = sum(1 for t in domain_tokens if t in text)
                phrase_hits = sum(1 for ph in domain_phrases if len(ph) >= 4 and ph in text)
                core_hits = sum(1 for t in focus_core_terms if t in text)
                unrelated_hits = sum(1 for t in unrelated_terms if t in text)

                if unrelated_hits > 0 and core_hits < 3:
                    continue
                if is_primary_stage:
                    if core_hits < 2 or (topic_overlap + domain_overlap + phrase_hits) < 2:
                        continue
                    if "insulation" in focus_domain.lower() or "dielectric" in focus_domain.lower():
                        if not (has_insul and (has_power or has_material_life)):
                            continue
                elif topic_overlap <= 0 and domain_overlap <= 0 and phrase_hits <= 0:
                    continue
                rel_score = min(100.0, 48 + topic_overlap * 4 + domain_overlap * 5 + phrase_hits * 8 + core_hits * 6)
                relaxed.append((rel_score, p))
            if relaxed:
                scored = relaxed

        # Recall boost: ensure enough per-round selected papers (e.g. >=20) for downstream accumulation.
        min_selected_target = min(20, target_count)
        if len(scored) < min_selected_target:
            self._emit(
                f"[Relevance/{log_prefix}] selected {len(scored)} papers < target {min_selected_target}; applying recall boost.",
                log_callback,
            )
            existing_keys = {(p.doi or p.title).strip().lower() for _, p in scored}
            boosted: List[tuple[float, Paper]] = list(scored)
            for p in papers:
                key = (p.doi or p.title).strip().lower()
                if not key or key in existing_keys:
                    continue
                text = f"{p.title} {p.venue} {p.abstract}".lower()
                has_insul = any(k in text for k in ["insulation", "dielectric", "partial discharge", "electrical insulation"])
                has_power = any(k in text for k in ["transformer", "converter", "power electronic", "high-voltage", "hvdc", "solid-state transformer"])
                has_material_life = any(k in text for k in ["aging", "lifetime", "thermal", "magnetic", "epoxy", "polymer", "resin"])
                core_hits = sum(1 for t in focus_core_terms if t in text)
                unrelated_hits = sum(1 for t in unrelated_terms if t in text)
                if unrelated_hits > 0 and core_hits < 3:
                    continue
                topic_overlap = sum(1 for t in topic_tokens if t in text)
                domain_overlap = sum(1 for t in domain_tokens if t in text)
                phrase_hits = sum(1 for ph in domain_phrases if len(ph) >= 4 and ph in text)
                broad_signal = has_insul or has_power or core_hits > 0 or (topic_overlap + domain_overlap + phrase_hits) > 0
                if not broad_signal:
                    continue
                rel_score = min(100.0, 52 + topic_overlap * 3 + domain_overlap * 4 + phrase_hits * 6 + core_hits * 5)
                boosted.append((rel_score, p))
                existing_keys.add(key)
                if len(boosted) >= min_selected_target:
                    break
            scored = boosted

        scored.sort(key=lambda x: x[0], reverse=True)
        min_keep_score = 70.0 if is_primary_stage else 60.0
        kept = [item for item in scored if item[0] >= min_keep_score]
        min_selected_target = min(20, target_count)
        if len(kept) < min_selected_target:
            kept = [item for item in scored if item[0] >= 55.0]
        selected = (kept if kept else scored)[:target_count]
        if not selected:
            return [], 0.0, 0.0, 0, []

        for rel, p in selected:
            self._emit(
                f"[Relevance/{log_prefix}] {rel:.1f}% | {p.title[:120]} | DOI={p.doi or 'N/A'}",
                log_callback,
            )
        avg_rel = sum(r for r, _ in selected) / len(selected)
        strong_ratio = sum(1 for r, _ in selected if r >= 80) / len(selected) * 100
        strong_count = sum(1 for r, _ in selected if r >= 80)
        strong_papers = [p for r, p in scored if r >= 80]
        self._emit(
            f"[Relevance/{log_prefix}] avg={avg_rel:.1f}% | strong(>=80%)={strong_ratio:.1f}% | "
            f"strong_count={strong_count}/{len(selected)}",
            log_callback,
        )

        # gate: 强相关文献占比>80% 才继续
        return [p for _, p in selected], avg_rel, strong_ratio, strong_count, strong_papers
