from __future__ import annotations

import io
import os
import tempfile
from pathlib import Path
from typing import List, Dict, Optional, Tuple
import logging

import matplotlib
matplotlib.use("Agg")
try:
    import matplotlib.pyplot as plt
    import matplotlib.font_manager as fm
    from matplotlib import rcParams
except Exception as _exc:
    plt = None  # type: ignore
    fm = None  # type: ignore
    rcParams = None  # type: ignore
    import logging
    logging.getLogger(__name__).warning(f"matplotlib init failed, charts disabled: {_exc}")
from docx import Document
from docx.shared import Pt, Inches, RGBColor, Cm
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT

from .data_detector import (
    DetectedComparison, ComparisonType, ChartData, TableData, SeriesData,
)

logger = logging.getLogger(__name__)

# ── Chinese font setup (lazy, with fallback) ─────────────────────

_CHINESE_FONT = None


def _ensure_chinese_font():
    """Configure matplotlib for Chinese character rendering (lazy init)."""
    global _CHINESE_FONT
    if _CHINESE_FONT is not None or fm is None:
        return _CHINESE_FONT or "DejaVu Sans"
    if _CHINESE_FONT is not None:
        return _CHINESE_FONT
    try:
        chinese_fonts = [
            "SimHei", "Microsoft YaHei", "SimSun", "KaiTi", "FangSong",
            "Noto Sans CJK SC", "WenQuanYi Micro Hei", "WenQuanYi Zen Hei",
            "AR PL UMing CN", "AR PL UKai CN", "Source Han Sans SC",
        ]
        available = set()
        try:
            for f in fm.fontManager.ttflist:
                available.add(f.name)
        except Exception:
            pass
        for font in chinese_fonts:
            if font in available:
                rcParams["font.sans-serif"] = [font, "DejaVu Sans", "Arial"]
                rcParams["axes.unicode_minus"] = False
                _CHINESE_FONT = font
                return font
        # Fallback: try to find any CJK font
        for f in fm.fontManager.ttflist:
            if any(kw in f.name.lower() for kw in ["cjk", "hei", "ming", "song", "gothic", "chinese"]):
                rcParams["font.sans-serif"] = [f.name, "DejaVu Sans", "Arial"]
                rcParams["axes.unicode_minus"] = False
                _CHINESE_FONT = f.name
                return f.name
    except Exception as exc:
        logger.warning(f"Chinese font detection failed: {exc}")

    logger.warning("No Chinese font found; chart labels may render as boxes.")
    rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial"]
    rcParams["axes.unicode_minus"] = False
    _CHINESE_FONT = "DejaVu Sans"
    return _CHINESE_FONT

# ── Color palettes ─────────────────────────────────────────────────

COLOR_PALETTE = [
    "#3B82F6", "#EF4444", "#10B981", "#F59E0B", "#8B5CF6",
    "#EC4899", "#06B6D4", "#F97316", "#6366F1", "#14B8A6",
    "#E11D48", "#7C3AED", "#0891B2", "#D97706", "#059669",
]

CHART_DPI = 150
CHART_FIGSIZE = (7, 4.2)


def generate_chart_image(chart_data: ChartData, output_dir: Path) -> Optional[str]:
    """Generate a chart image from structured data and return the file path."""
    if plt is None:
        logger.warning("matplotlib unavailable; skipping chart generation")
        return None
    _ensure_chinese_font()  # lazy init before first chart render
    if not chart_data or not chart_data.categories or not chart_data.series:
        return None

    try:
        plt.close("all")
        fig, ax = plt.subplots(figsize=CHART_FIGSIZE, dpi=CHART_DPI)

        ctype = chart_data.chart_type
        categories = chart_data.categories
        colors = COLOR_PALETTE[:len(categories)]

        if ctype == "bar":
            _draw_bar_chart(ax, chart_data, colors)
        elif ctype == "line":
            _draw_line_chart(ax, chart_data, colors)
        elif ctype == "pie":
            _draw_pie_chart(ax, chart_data, colors)
        elif ctype == "scatter":
            _draw_scatter_chart(ax, chart_data, colors)
        elif ctype == "box":
            _draw_box_chart(ax, chart_data, colors)
        else:
            _draw_bar_chart(ax, chart_data, colors)

        ax.set_title(chart_data.title, fontsize=13, fontweight="bold", pad=12)
        if ctype != "pie" and chart_data.x_label:
            ax.set_xlabel(chart_data.x_label, fontsize=10)
        if ctype != "pie" and chart_data.y_label:
            ax.set_ylabel(chart_data.y_label, fontsize=10)

        fig.tight_layout()

        output_dir.mkdir(parents=True, exist_ok=True)
        import hashlib
        name_hash = hashlib.md5(chart_data.title.encode()).hexdigest()[:8]
        filepath = output_dir / f"chart_{name_hash}.png"
        fig.savefig(str(filepath), dpi=CHART_DPI, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        return str(filepath)

    except Exception as exc:
        logger.warning(f"Chart generation failed for '{chart_data.title}': {exc}")
        plt.close("all")
        return None


def _draw_bar_chart(ax, chart_data: ChartData, colors: List[str]):
    categories = chart_data.categories
    series_list = chart_data.series
    n_groups = len(categories)
    n_series = len(series_list)

    if n_series == 1:
        vals = series_list[0].values[:len(categories)]
        bars = ax.bar(range(n_groups), vals, color=colors[:n_groups], edgecolor="white", linewidth=0.6)
        ax.set_xticks(range(n_groups))
        ax.set_xticklabels(categories, rotation=30, ha="right", fontsize=9)
        for bar, val in zip(bars, vals):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + max(vals) * 0.01,
                    f"{val:.1f}", ha="center", va="bottom", fontsize=8)
    else:
        bar_width = 0.8 / n_series
        for i, series in enumerate(series_list):
            x_pos = [j + i * bar_width - (n_series - 1) * bar_width / 2 for j in range(n_groups)]
            vals = series.values[:n_groups]
            ax.bar(x_pos, vals, bar_width, label=series.name,
                   color=colors[i % len(colors)], edgecolor="white", linewidth=0.5)
        ax.set_xticks(range(n_groups))
        ax.set_xticklabels(categories, rotation=30, ha="right", fontsize=9)
        ax.legend(fontsize=8)


def _draw_line_chart(ax, chart_data: ChartData, colors: List[str]):
    categories = chart_data.categories
    for i, series in enumerate(chart_data.series):
        vals = series.values[:len(categories)]
        color = colors[i % len(colors)]
        ax.plot(range(len(vals)), vals, marker="o", linewidth=2, markersize=6,
                color=color, label=series.name)
        for j, val in enumerate(vals):
            ax.annotate(f"{val:.1f}", (j, val), textcoords="offset points",
                        xytext=(0, 10), ha="center", fontsize=7, color=color)
    ax.set_xticks(range(len(categories)))
    ax.set_xticklabels(categories, rotation=30, ha="right", fontsize=9)
    ax.grid(True, alpha=0.3, linestyle="--")
    if len(chart_data.series) > 1:
        ax.legend(fontsize=8)


def _draw_box_chart(ax, chart_data: ChartData, colors: List[str]):
    series = chart_data.series[0] if chart_data.series else None
    if not series or not series.values:
        return
    vals = series.values[:len(chart_data.categories)]
    bp = ax.boxplot(
        [vals],
        patch_artist=True,
        widths=0.42,
        showmeans=True,
        meanline=True,
        labels=[series.name],
        boxprops={"facecolor": "#DBEAFE", "edgecolor": "#1F3A5F", "linewidth": 1.2},
        medianprops={"color": "#EF4444", "linewidth": 1.6},
        meanprops={"color": "#10B981", "linewidth": 1.4},
        whiskerprops={"color": "#1F3A5F", "linewidth": 1.1},
        capprops={"color": "#1F3A5F", "linewidth": 1.1},
    )
    _ = bp
    x_base = 1.0
    offsets = [((i % 5) - 2) * 0.035 for i in range(len(vals))]
    ax.scatter(
        [x_base + off for off in offsets],
        vals,
        s=42,
        color=colors[1] if len(colors) > 1 else "#3B82F6",
        alpha=0.78,
        edgecolors="white",
        linewidth=0.5,
        zorder=3,
    )
    for off, val, label in zip(offsets, vals, chart_data.categories):
        ax.annotate(
            f"{label}: {val:.1f}",
            (x_base + off, val),
            textcoords="offset points",
            xytext=(8, 0),
            ha="left",
            va="center",
            fontsize=7,
            alpha=0.86,
        )
    if vals:
        stat_text = (
            f"n={len(vals)}  min={min(vals):.1f}  "
            f"max={max(vals):.1f}  mean={sum(vals) / len(vals):.1f}"
        )
        ax.text(0.02, 0.96, stat_text, transform=ax.transAxes, fontsize=8, va="top",
                bbox={"boxstyle": "round,pad=0.25", "facecolor": "#F8FAFC", "edgecolor": "#CBD5E1"})
    ax.grid(True, axis="y", alpha=0.28, linestyle="--")


def _draw_pie_chart(ax, chart_data: ChartData, colors: List[str]):
    vals = chart_data.series[0].values if chart_data.series else []
    labels = chart_data.categories[:len(vals)]
    wedges, texts, autotexts = ax.pie(
        vals, labels=labels, autopct="%1.1f%%",
        colors=colors[:len(vals)], startangle=90,
        pctdistance=0.75, labeldistance=1.08,
    )
    for t in autotexts:
        t.set_fontsize(8)
    for t in texts:
        t.set_fontsize(9)


def _draw_scatter_chart(ax, chart_data: ChartData, colors: List[str]):
    series_list = chart_data.series
    for i, series in enumerate(series_list):
        vals = series.values[:len(chart_data.categories)]
        x_vals = list(range(len(vals)))
        color = colors[i % len(colors)]
        ax.scatter(x_vals, vals, c=color, s=80, label=series.name, alpha=0.75, edgecolors="white", linewidth=0.5)
        # Annotate each point
        for j, (x, y) in enumerate(zip(x_vals, vals)):
            ax.annotate(f"({chart_data.categories[j]}, {y:.1f})",
                        (x, y), textcoords="offset points",
                        xytext=(0, 10), ha="center", fontsize=7, alpha=0.8)
    ax.set_xticks(range(len(chart_data.categories)))
    ax.set_xticklabels(chart_data.categories, rotation=30, ha="right", fontsize=9)
    ax.grid(True, alpha=0.3, linestyle="--")
    if len(series_list) > 1:
        ax.legend(fontsize=8)


# ── DOCX insertion helpers ─────────────────────────────────────────

def insert_chart_into_docx(doc: Document, image_path: str, title: str, width_inches: float = 5.8) -> None:
    """Insert a chart image into the DOCX document with a caption."""
    if not image_path or not Path(image_path).exists():
        return

    # Caption
    caption_para = doc.add_paragraph()
    caption_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption_run = caption_para.add_run(f"图：{title}")
    caption_run.font.size = Pt(10)
    caption_run.font.bold = True
    caption_run.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

    # Image
    img_para = doc.add_paragraph()
    img_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    img_run = img_para.add_run()
    img_run.add_picture(image_path, width=Inches(width_inches))

    # Spacer
    doc.add_paragraph()


def insert_comparison_table(doc: Document, table_data: TableData) -> None:
    """Insert a formatted comparison table into the DOCX document."""
    if not table_data or not table_data.rows:
        return

    headers = table_data.headers if table_data.headers else [f"列{i + 1}" for i in range(len(table_data.rows[0]))]
    n_cols = len(headers)
    # Normalize row lengths
    rows = []
    for r in table_data.rows:
        if len(r) < n_cols:
            r = r + [""] * (n_cols - len(r))
        elif len(r) > n_cols:
            r = r[:n_cols]
        rows.append(r)

    # Title
    if table_data.title:
        title_para = doc.add_paragraph()
        title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        title_run = title_para.add_run(f"表：{table_data.title}")
        title_run.font.size = Pt(10)
        title_run.font.bold = True
        title_run.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

    # Create table
    table = doc.add_table(rows=len(rows) + 1, cols=n_cols)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    # Header row styling
    header_cells = table.rows[0].cells
    for j, h in enumerate(headers):
        header_cells[j].text = ""
        p = header_cells[j].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(str(h))
        run.font.size = Pt(9)
        run.font.bold = True
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        # Header background
        shading = header_cells[j]._element.get_or_add_tcPr()
        shd = shading.makeelement(qn("w:shd"), {
            qn("w:val"): "clear",
            qn("w:color"): "auto",
            qn("w:fill"): "1F3A5F",
        })
        shading.append(shd)

    # Data rows
    for i, row in enumerate(rows):
        row_cells = table.rows[i + 1].cells
        for j, val in enumerate(row):
            row_cells[j].text = ""
            p = row_cells[j].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if j > 0 else WD_ALIGN_PARAGRAPH.LEFT
            run = p.add_run(str(val))
            run.font.size = Pt(9)
            # Alternate row shading
            if i % 2 == 1:
                shading = row_cells[j]._element.get_or_add_tcPr()
                shd = shading.makeelement(qn("w:shd"), {
                    qn("w:val"): "clear",
                    qn("w:color"): "auto",
                    qn("w:fill"): "F0F4FF",
                })
                shading.append(shd)

    doc.add_paragraph()  # spacer


# ── Research framework diagram (text-based visual) ──────────────────

def insert_research_framework_section(
    doc: Document,
    framework_data: Dict[str, str],
) -> None:
    """Insert the research framework section with a structured diagram.

    Args:
        doc: python-docx Document
        framework_data: dict with keys:
            - title: 研究框架标题
            - objectives: 研究目标
            - project_topics: 大课题/小课题分解矩阵
            - methodology: 研究方法与技术路线
            - framework_diagram: 框架图(文本描述)
            - expected_outcomes: 预期成果与创新点
            - milestones: 关键里程碑 (optional)
    """
    doc.add_page_break()
    doc.add_heading("项目研究框架", level=1)

    # 1. Research Objectives
    if framework_data.get("objectives"):
        doc.add_heading("1. 研究目标", level=2)
        for line in framework_data["objectives"].strip().split("\n"):
            line = line.strip()
            if line:
                doc.add_paragraph(line, style="List Bullet")

    if framework_data.get("project_topics"):
        doc.add_heading("2. 课题分解矩阵", level=2)
        _insert_project_topics_table(doc, framework_data["project_topics"])

    # 2. Methodology & Technical Route
    if framework_data.get("methodology"):
        doc.add_heading("3. 研究方法与技术路线", level=2)
        for line in framework_data["methodology"].strip().split("\n"):
            line = line.strip()
            if line:
                doc.add_paragraph(line)

    # 3. Framework Diagram (text-based flowchart)
    if framework_data.get("framework_diagram"):
        doc.add_heading("4. 研究框架图", level=2)
        _render_framework_diagram(doc, framework_data["framework_diagram"])

    # 4. Expected Outcomes & Innovations
    if framework_data.get("expected_outcomes"):
        doc.add_heading("5. 预期成果与创新点", level=2)
        for line in framework_data["expected_outcomes"].strip().split("\n"):
            line = line.strip()
            if line:
                doc.add_paragraph(line, style="List Bullet")

    # 5. Key Milestones / Timeline
    if framework_data.get("milestones"):
        doc.add_heading("6. 关键里程碑", level=2)
        milestone_lines = framework_data["milestones"].strip().split("\n")
        if milestone_lines:
            mt = doc.add_table(rows=1, cols=3)
            mt.style = "Table Grid"
            mt.alignment = WD_TABLE_ALIGNMENT.CENTER
            for j, h in enumerate(["阶段", "时间节点", "主要任务"]):
                mt.rows[0].cells[j].text = h
                for p in mt.rows[0].cells[j].paragraphs:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    for run in p.runs:
                        run.font.size = Pt(9)
                        run.font.bold = True
            for line in milestone_lines:
                parts = [p.strip() for p in line.replace("|", "｜").split("｜")]
                if len(parts) >= 2:
                    row = mt.add_row().cells
                    for j, val in enumerate(parts[:3]):
                        row[j].text = val
                        for p in row[j].paragraphs:
                            for run in p.runs:
                                run.font.size = Pt(9)

    doc.add_page_break()


def _insert_project_topics_table(doc: Document, topics_text: str) -> None:
    headers = ["课题编号", "大课题", "小课题", "核心任务", "关键方法", "预期产出"]
    rows: List[List[str]] = []
    for raw in topics_text.splitlines():
        line = raw.strip().strip("-•* ")
        if not line or "课题编号" in line:
            continue
        parts = [p.strip() for p in line.replace("|", "｜").split("｜")]
        if len(parts) < 4:
            continue
        if len(parts) < len(headers):
            parts += [""] * (len(headers) - len(parts))
        rows.append(parts[:len(headers)])

    if not rows:
        for raw in topics_text.splitlines():
            line = raw.strip().strip("-•* ")
            if line:
                rows.append(["", line, "", "", "", ""])

    table_data = TableData(title="项目大课题-小课题结构分解", headers=headers, rows=rows[:18])
    insert_comparison_table(doc, table_data)


def _render_framework_diagram(doc: Document, diagram_text: str) -> None:
    """Render a text-based research framework diagram as a formatted box-flow.

    Parses structured text like:
        [输入] → [处理] → [输出]
        研究背景 → 文献调研 → 方法设计 → 实验验证 → 结论
    """
    lines = [l.strip() for l in diagram_text.split("\n") if l.strip()]
    if not lines:
        return

    # Try to parse as arrow-delimited flow
    for line in lines:
        if "→" in line or "->" in line or "⇒" in line:
            _render_flow_line(doc, line)
        else:
            # Plain text: render as styled paragraph
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(line)
            run.font.size = Pt(10)
            run.font.name = "Courier New"


def _render_flow_line(doc: Document, line: str) -> None:
    """Render a single flow line as boxes connected by arrows in a table."""
    separator = "→" if "→" in line else ("->" if "->" in line else "⇒")
    nodes = [n.strip() for n in line.split(separator) if n.strip()]
    if len(nodes) < 2:
        p = doc.add_paragraph(line)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        return

    # Create a single-row table with boxed nodes and arrow columns
    n_cols = len(nodes) * 2 - 1  # node + arrow + node + arrow + ...
    table = doc.add_table(rows=1, cols=n_cols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    color_list = ["#1F3A5F", "#2E5A88", "#3B82F6", "#5B9BD5", "#7FB8E0",
                   "#3A6B4F", "#4A8B6F", "#6BAB8F", "#2E5A5A", "#4A7A7A"]

    for i, node in enumerate(nodes):
        col_idx = i * 2
        cell = table.rows[0].cells[col_idx]
        cell.text = ""
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(node)
        run.font.size = Pt(9)
        run.font.bold = True
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

        # Cell background
        shading = cell._element.get_or_add_tcPr()
        fill_color = color_list[i % len(color_list)].lstrip("#")
        shd = shading.makeelement(qn("w:shd"), {
            qn("w:val"): "clear",
            qn("w:color"): "auto",
            qn("w:fill"): fill_color,
        })
        shading.append(shd)

        # Arrow column
        if i < len(nodes) - 1:
            arrow_cell = table.rows[0].cells[col_idx + 1]
            arrow_cell.text = ""
            ap = arrow_cell.paragraphs[0]
            ap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            arun = ap.add_run("→")
            arun.font.size = Pt(14)
            arun.font.color.rgb = RGBColor(0x3B, 0x82, 0xF6)
            arun.font.bold = True

    doc.add_paragraph()  # spacer


# ── Process all detections for a section ────────────────────────────

def process_section_detections(
    doc: Document,
    section_text: str,
    section_title: str,
    chart_output_dir: Path,
    detections: List[DetectedComparison],
) -> int:
    """Process all detections for one section: generate charts and tables, insert into DOCX.

    Returns the number of charts/tables inserted.
    """
    inserted = 0
    needs_chart = {ComparisonType.TREND, ComparisonType.PROPORTION, ComparisonType.RANKING, ComparisonType.CORRELATION}

    for detection in detections:
        comp_type = detection.comparison_type

        if comp_type in needs_chart and detection.chart_data:
            chart_path = generate_chart_image(detection.chart_data, chart_output_dir)
            if chart_path:
                insert_chart_into_docx(doc, chart_path, detection.title)
                inserted += 1
        elif comp_type == ComparisonType.TABLE or (comp_type in needs_chart and not detection.chart_data):
            if detection.table_data:
                if not detection.table_data.title:
                    detection.table_data.title = detection.title
                insert_comparison_table(doc, detection.table_data)
                inserted += 1

    return inserted


def insert_simple_comparison_table(doc: Document, headers: List[str], rows: List[List[str]], title: str = "") -> None:
    """Convenience function to insert a simple comparison table."""
    td = TableData(title=title, headers=headers, rows=rows)
    insert_comparison_table(doc, td)
