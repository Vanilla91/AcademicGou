from __future__ import annotations

import re
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, field
from enum import Enum


class ComparisonType(Enum):
    TREND = "trend"           # 趋势变化：折线图
    PROPORTION = "proportion" # 占比分布：饼图/堆叠柱状图
    RANKING = "ranking"       # 排名对比：柱状图
    CORRELATION = "correlation"  # 相关性：散点图
    TABLE = "table"           # 简单表格


@dataclass
class DetectedComparison:
    comparison_type: ComparisonType
    title: str
    confidence: float               # 0-1
    paragraph_idx: int              # which paragraph in the section
    chart_data: Optional[ChartData] = None
    table_data: Optional[TableData] = None
    source_text: str = ""


@dataclass
class ChartData:
    """Structured data for chart generation."""
    chart_type: str                 # "bar", "line", "pie", "scatter", "box"
    title: str
    x_label: str = ""
    y_label: str = ""
    categories: List[str] = field(default_factory=list)
    series: List[SeriesData] = field(default_factory=list)


@dataclass
class SeriesData:
    name: str
    values: List[float] = field(default_factory=list)


@dataclass
class TableData:
    """Structured data for table generation."""
    title: str
    headers: List[str] = field(default_factory=list)
    rows: List[List[str]] = field(default_factory=list)


@dataclass
class StructuredDataSpec:
    """Normalized object-metric-value data used as the only source for charts."""

    dimension_name: str
    metric_name: str
    unit: str = ""
    rows: List[Tuple[str, float, str]] = field(default_factory=list)


# ── Chinese comparison cue patterns ──────────────────────────────

TREND_KEYWORDS = [
    "趋势", "变化", "逐年", "增长", "下降", "上升", "降低", "升高",
    "从.*增加到", "从.*下降到", "呈现.*趋势", "呈.*趋势", "随时间",
    "年增", "年降", "递增", "递减", "走势", "演变", "波动",
    "increased from", "decreased from", "trend", "over time",
    "gradually", "steadily", "annual growth", "year over year",
]

PROPORTION_KEYWORDS = [
    "占比", "比例", "构成", "分布", "份额", "百分比",
    "其中.*占", "占总", "主要组成部分", "组成", "分配",
    "proportion", "percentage", "distribution", "composition",
    "share", "accounts for", "consists of",
]

RANKING_KEYWORDS = [
    "排名", "最高", "最低", "最大", "最小", "第一", "第二", "第三",
    "首位", "末位", "优于", "次于", "高于", "低于", "超过",
    "ranking", "highest", "lowest", "compared to", "versus",
    "outperforms", "superior", "inferior",
]

CORRELATION_KEYWORDS = [
    "相关", "正相关", "负相关", "相关系数", "关联", "随.*增加",
    "随.*减小", "成正比", "成反比", "线性关系", "非线性",
    "correlation", "correlated", "R²", "R^2", "r =", "p-value",
    "significantly associated",
]

TABLE_CUE_KEYWORDS = [
    "见表", "如表", "下表", "如下表", "表格", "汇总表",
    "如下所示", "列举", "总结", "汇总",
    "Table", "table", "summarized", "listed below",
]

# ── Number pattern extraction ─────────────────────────────────────

NUMBER_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*(%|％|个百分点|倍|万|亿|千|百|十|V|kV|kV/mm|kV·mm|mm|cm|m|s|ms|μs|ns|Hz|kHz|MHz|GHz|W|kW|MW|J|kJ|N|Pa|MPa|GPa|℃|K|A|mA|Ω|F|H|T)?"
)

PERCENT_PATTERN = re.compile(r"(\d+(?:\.\d+)?)\s*[%％]")

ACTUAL_CHINESE_METRIC_KEYWORDS: List[Tuple[str, str]] = [
    ("热膨胀系数", "热膨胀系数"),
    ("线膨胀系数", "热膨胀系数"),
    ("CTE", "热膨胀系数"),
    ("玻璃化转变温度", "玻璃化转变温度"),
    ("Tg", "玻璃化转变温度"),
    ("体积电阻率", "体积电阻率"),
    ("击穿场强", "击穿强度"),
    ("击穿强度", "击穿强度"),
    ("导热系数", "导热系数"),
    ("介质损耗", "介质损耗"),
    ("介电常数", "介电常数"),
    ("电阻率", "电阻率"),
    ("导热", "导热系数"),
    ("击穿", "击穿强度"),
    ("介电", "介电性能"),
    ("损耗", "介质损耗"),
    ("温度", "温度"),
    ("寿命", "寿命"),
    ("效率", "效率"),
    ("占比", "占比"),
]

METRIC_KEYWORDS: List[Tuple[str, str]] = [
    ("CTE", "热膨胀系数"),
    ("cte", "热膨胀系数"),
    ("热膨胀系数", "热膨胀系数"),
    ("玻璃化转变温度", "玻璃化转变温度"),
    ("热膨胀系数", "热膨胀系数"),
    ("体积电阻率", "体积电阻率"),
    ("击穿场强", "击穿强度"),
    ("击穿强度", "击穿强度"),
    ("导热系数", "导热系数"),
    ("介质损耗", "介质损耗"),
    ("介电常数", "介电常数"),
    ("电阻率", "电阻率"),
    ("导热", "导热系数"),
    ("击穿", "击穿强度"),
    ("介电", "介电性能"),
    ("损耗", "介质损耗"),
    ("温度", "温度"),
    ("寿命", "寿命"),
    ("效率", "效率"),
    ("占比", "占比"),
]

GENERIC_SERIES_NAMES = {"指标", "数值", "项目", "类别", "对比项", "变化幅度"}

COMPARISON_SENTENCE_PATTERNS = [
    re.compile(r"(\S+?)\s*(?:从|由)\s*([\d.]+)\s*(?:增[加长]|提高|上升|升高)(?:到|至|为)\s*([\d.]+)"),
    re.compile(r"(\S+?)\s*(?:从|由)\s*([\d.]+)\s*(?:下[降跌]|减少|降低)(?:到|至|为)\s*([\d.]+)"),
    re.compile(r"(\S+)\s*(?:达|达到|为|约为|约)\s*([\d.]+)\s*([%％\w]+)?"),
]


def detect_comparisons(section_text: str, section_title: str = "") -> List[DetectedComparison]:
    """Scan a section's text and detect all data comparison segments.

    Returns a list of DetectedComparison objects, one per detected comparison block.
    """
    if not section_text or len(section_text) < 50:
        return []

    paragraphs = [p.strip() for p in section_text.split("\n") if p.strip()]
    if not paragraphs:
        return []

    # Merge short continuation lines into logical paragraphs
    merged_paras = _merge_continuation_lines(paragraphs)

    results: List[DetectedComparison] = []
    seen_texts: set = set()

    for p_idx, para in enumerate(merged_paras):
        if len(para) < 30:
            continue

        para_normalized = re.sub(r"\s+", " ", para)
        para_key = para_normalized[:80].lower()
        if para_key in seen_texts:
            continue
        seen_texts.add(para_key)

        detection = _classify_paragraph(para, p_idx, section_title)
        if detection and detection.confidence >= 0.30:
            results.append(detection)

    # Merge adjacent detections of same type
    results = _merge_adjacent(results)
    return results[:10]


def _merge_continuation_lines(paragraphs: List[str]) -> List[str]:
    """Merge short continuation lines into logical paragraphs.

    Splits on single newlines can break Chinese sentences across multiple lines.
    This merges short lines (< 30 chars) with their neighbors to form coherent paragraphs.
    """
    if not paragraphs:
        return []
    merged: List[str] = []
    buffer = ""
    for para in paragraphs:
        if not para.strip():
            if buffer:
                merged.append(buffer.strip())
                buffer = ""
            continue
        if len(para) < 30 and buffer:
            buffer += para
        elif len(para) < 30 and not buffer and merged:
            merged[-1] = merged[-1] + para
        else:
            if buffer:
                merged.append(buffer.strip())
            buffer = para
    if buffer:
        merged.append(buffer.strip())
    return merged


# Broader number pattern that catches any numeric value with optional units
RAW_NUMBER_PATTERN = re.compile(r"\d+(?:\.\d+)?")


def _count_raw_numbers(text: str) -> int:
    """Count all numeric values in text."""
    return len(RAW_NUMBER_PATTERN.findall(text))


def _classify_paragraph(para: str, p_idx: int, section_title: str) -> Optional[DetectedComparison]:
    """Classify a single paragraph for data comparison content."""
    scores: Dict[ComparisonType, float] = {}
    percent_numbers = PERCENT_PATTERN.findall(para)
    raw_numbers = RAW_NUMBER_PATTERN.findall(para)
    has_percent = len(percent_numbers) >= 2
    has_any_numbers = len(raw_numbers) >= 3

    # Pattern-based: count "X为Y" / "X是Y" / "X占比Y" pairs
    pair_count = len(re.findall(r"([一-鿿\w]{1,10})\s*(?:占比?|为|是|达到|约为|约|占)\s*(\d+(?:\.\d+)?)", para))

    # Trend score
    trend_score = _keyword_density(para, TREND_KEYWORDS)
    if has_any_numbers and _has_ordered_sequence(para):
        trend_score += 0.25
    if pair_count >= 4 and _has_ordered_sequence(para):
        trend_score += 0.2
    scores[ComparisonType.TREND] = min(trend_score, 1.0)

    # Proportion score
    prop_score = _keyword_density(para, PROPORTION_KEYWORDS)
    if has_percent and ("占" in para or "%" in para or "％" in para):
        prop_score += 0.2
    if has_percent and pair_count >= 3:
        prop_score += 0.15
    scores[ComparisonType.PROPORTION] = min(prop_score, 1.0)

    # Ranking score
    rank_score = _keyword_density(para, RANKING_KEYWORDS)
    if has_any_numbers and pair_count >= 3:
        rank_score += 0.3
    if has_any_numbers and len(raw_numbers) >= 3:
        rank_score += 0.15
    scores[ComparisonType.RANKING] = min(rank_score, 1.0)

    # Correlation score
    corr_score = _keyword_density(para, CORRELATION_KEYWORDS)
    if any(kw in para.lower() for kw in ["r²", "r^2", "r =", "p-value", "p <", "p="]):
        corr_score += 0.3
    scores[ComparisonType.CORRELATION] = min(corr_score, 1.0)

    # Table score
    table_score = _keyword_density(para, TABLE_CUE_KEYWORDS)
    scores[ComparisonType.TABLE] = min(table_score, 1.0)

    # Determine best match
    best_type = max(scores, key=scores.get)
    best_score = scores[best_type]

    if best_score < 0.25:
        return None

    # If table cue is explicit, prefer table (but not for rich numeric data)
    if scores[ComparisonType.TABLE] >= 0.5 and not has_any_numbers:
        best_type = ComparisonType.TABLE
        best_score = scores[ComparisonType.TABLE]

    # If no numbers at all, only table-cued text passes
    if not has_any_numbers and not has_percent:
        if scores[ComparisonType.TABLE] >= 0.5:
            best_type = ComparisonType.TABLE
            best_score = scores[ComparisonType.TABLE]
        else:
            return None

    detection = DetectedComparison(
        comparison_type=best_type,
        title=_derive_title(para, section_title, best_type),
        confidence=best_score,
        paragraph_idx=p_idx,
        source_text=para[:500],
    )

    # Extract structured data
    table_data = _extract_table_from_text(para)
    if table_data and table_data.rows:
        detection.table_data = table_data

    chart_data = _build_chart_data(para, best_type, detection.title)
    if chart_data and _chart_data_is_meaningful(chart_data):
        detection.chart_data = chart_data
        if not detection.table_data or _table_data_looks_generic(detection.table_data):
            detection.table_data = _table_from_chart_data(chart_data)
    elif chart_data and not detection.table_data:
        detection.table_data = _table_from_chart_data(chart_data)

    return detection


def _keyword_density(text: str, keywords: List[str]) -> float:
    """Calculate keyword match density."""
    text_lower = text.lower()
    hits = 0
    for kw in keywords:
        if kw.startswith(".") or "*" in kw or "(" in kw:
            if re.search(kw, text_lower):
                hits += 1
        else:
            if kw in text_lower:
                hits += 1
    # Normalize: typical paragraph 200-500 chars, each hit adds ~0.15
    density = min(hits * 0.18, 1.0)
    return density


def _has_ordered_sequence(text: str) -> bool:
    """Check if text contains an ordered sequence of numbers (hints at trend)."""
    numbers = [float(n) for n in PERCENT_PATTERN.findall(text)]
    if len(numbers) < 3:
        return False
    # Check monotonic tendency
    increasing = all(numbers[i] <= numbers[i + 1] for i in range(len(numbers) - 1))
    decreasing = all(numbers[i] >= numbers[i + 1] for i in range(len(numbers) - 1))
    return increasing or decreasing


def _derive_title(text: str, section_title: str, comp_type: ComparisonType) -> str:
    """Derive a sensible chart/table title from text."""
    label = _comparison_type_label(comp_type)

    metric = _metric_name_from_text(text)
    if metric:
        return f"{metric}{label}"

    explicit_title_m = re.search(
        r"([\u4e00-\u9fffA-Za-z0-9（）()/·\-]{2,24}(?:对比排名|对比分析|趋势变化|占比分布|相关性分析|数据汇总))",
        text,
    )
    if explicit_title_m:
        return _clean_title_phrase(explicit_title_m.group(1))

    if section_title and section_title.strip():
        return f"{_clean_title_phrase(section_title)}{label}"

    key_phrase_m = re.search(
        r"([\u4e00-\u9fffA-Za-z0-9（）()/·\-]{2,12}(?:指标|参数|性能|效率|强度|电压|电流|频率|时间|年限|材料|方法|模型|方案))",
        text,
    )
    if key_phrase_m:
        return f"{_clean_title_phrase(key_phrase_m.group(1))}{label}"

    # Use first 30 chars as context
    context = _clean_title_phrase(text[:30].replace("\n", " "))
    return f"{context}的{label}"


def _extract_table_from_text(text: str) -> Optional[TableData]:
    """Attempt to extract structured tabular data from free text.

    Handles patterns like:
    - "A为X，B为Y，C为Z"  → 2-column table
    - "在X条件下Y为Z；在X2条件下Y2为Z2" → multi-row table
    - Numeric lists with labels
    """
    rows: List[List[str]] = []

    # Pattern 1: "X为Y，A为B" or "X是Y，A是B" or "X占比Y%"
    pair_matches = re.findall(r"([一-鿿\w]{1,8})\s*(?:占比?|为|是|达到|约为|约|占)\s*(\d+(?:\.\d+)?\s*[%％\w]*)", text)
    if len(pair_matches) >= 3:
        rows = [[label.strip(), val.strip()] for label, val in pair_matches]
        return TableData(
            title="",
            headers=["指标", "数值"],
            rows=rows[:12],
        )

    # Pattern 2: "X分别为：A、B、C" followed by numbers
    ratio_match = re.search(r"(\S{2,20})(?:分别)?为[：:]\s*(.+)$", text)
    if ratio_match:
        label = ratio_match.group(1).strip()
        values_str = ratio_match.group(2).strip()
        values = re.split(r"[、,，;；]", values_str)
        values = [v.strip() for v in values if v.strip()]
        numeric_vals = [v for v in values if re.match(r"[\d.]+", v)]
        if len(numeric_vals) >= 3:
            rows = [[f"{label}{i + 1}", v] for i, v in enumerate(numeric_vals[:12])]
            return TableData(
                title="",
                headers=["类别", "数值"],
                rows=rows,
            )

    # Pattern 3: "与X相比，Y提高了Z%；与A相比，B降低了C%"
    compare_matches = re.findall(
        r"(?:与|和|相比)\s*(\S{1,20})\s*(?:相比|对比|比较)[，,]?\s*(\S{1,20})\s*(?:提高|降低|增加|减少|增长|下降)了?\s*(\d+(?:\.\d+)?\s*[%％]?)",
        text,
    )
    if len(compare_matches) >= 2:
        rows = [[f"{b} vs {a}", c] for a, b, c in compare_matches[:10]]
        return TableData(
            title="",
            headers=["对比项", "变化幅度"],
            rows=rows,
        )

    # Pattern 4: Generic — detect label-number pairs
    generic_pairs = re.findall(
        r"([一-鿿\w]{1,15})\s*[：:＝=]\s*(\d+(?:\.\d+)?\s*[%％\w]*)",
        text,
    )
    if len(generic_pairs) >= 3:
        rows = [[l.strip(), v.strip()] for l, v in generic_pairs[:12]]
        return TableData(
            title="",
            headers=["项目", "数值"],
            rows=rows,
        )

    return None


def _build_chart_data(text: str, comp_type: ComparisonType, title: str) -> Optional[ChartData]:
    """Build structured chart data from detected comparison text."""
    spec = _build_structured_data_spec(text, comp_type)
    if not spec:
        return None
    categories = [row[0] for row in spec.rows]
    values = [row[1] for row in spec.rows]
    unit = spec.unit
    selected_metric = spec.metric_name
    if len(categories) < 2 or len(values) < 2:
        return None
    if comp_type == ComparisonType.PROPORTION and not _looks_like_part_whole_distribution(text, values, unit):
        return None
    if selected_metric and not title.startswith(selected_metric):
        title = f"{selected_metric}{_comparison_type_label(comp_type)}"
    ctype = _choose_chart_type(comp_type, values)
    x_label = spec.dimension_name or _infer_axis_labels(text, comp_type, categories, unit, selected_metric)[0]
    y_label = f"{selected_metric}({unit})" if unit and selected_metric else (selected_metric or _infer_axis_labels(text, comp_type, categories, unit, selected_metric)[1])
    series = [SeriesData(name=y_label, values=values)]
    if comp_type == ComparisonType.TREND and len(values) >= 3:
        change_rates = _derive_change_rate(values)
        if change_rates and any(abs(v) > 0.01 for v in change_rates):
            series.append(SeriesData(name="环比变化率(%)", values=change_rates))

    return ChartData(
        chart_type=ctype,
        title=title,
        x_label=x_label,
        y_label=y_label,
        categories=categories,
        series=series,
    )


def _build_structured_data_spec(text: str, comp_type: ComparisonType) -> Optional[StructuredDataSpec]:
    """Normalize free-text extraction into object-metric-value rows before charting."""
    actual_points = _extract_actual_chinese_chart_points(text)
    if actual_points:
        categories, values, unit, selected_metric = actual_points
        rows: List[Tuple[str, float, str]] = []
        seen_actual: set[str] = set()
        for raw_category, value in zip(categories, values):
            category = _normalize_chart_dimension_value(str(raw_category), selected_metric, text)
            if not category or category in seen_actual:
                continue
            seen_actual.add(category)
            rows.append((category, value, unit))
        if len(rows) >= 2:
            return StructuredDataSpec(
                dimension_name=_infer_dimension_name(comp_type, [row[0] for row in rows], text),
                metric_name=selected_metric or _metric_name_from_text(text) or "指标值",
                unit=unit,
                rows=rows,
            )

    normal_spec = _build_normal_chinese_structured_data_spec(text, comp_type)
    if normal_spec:
        return normal_spec
    categories, values, unit, selected_metric = _extract_chart_points(text, include_metric=True)
    if len(categories) < 2 or len(values) < 2:
        return None

    rows: List[Tuple[str, float, str]] = []
    seen: set[str] = set()
    for raw_category, value in zip(categories, values):
        category = _normalize_chart_dimension_value(str(raw_category), selected_metric, text)
        if not category or category in seen:
            continue
        seen.add(category)
        rows.append((category, value, unit))
        if len(rows) >= 12:
            break

    if len(rows) < 2:
        return None

    dimension_name = _infer_dimension_name(comp_type, [row[0] for row in rows], text)
    metric_name = selected_metric or _metric_name_from_text(text) or "指标值"
    return StructuredDataSpec(
        dimension_name=dimension_name,
        metric_name=metric_name,
        unit=unit,
        rows=rows,
    )


def _build_normal_chinese_structured_data_spec(text: str, comp_type: ComparisonType) -> Optional[StructuredDataSpec]:
    """Fast path for clean Chinese object-metric-value prose."""
    if not text:
        return None
    grouped: Dict[str, List[Tuple[str, float, str]]] = {}
    for metric_key, metric_name in ACTUAL_CHINESE_METRIC_KEYWORDS:
        if metric_key not in text:
            continue
        if len(metric_key) <= 2 and any(
            longer != metric_key and len(longer) > len(metric_key) and longer in text
            for longer, _ in ACTUAL_CHINESE_METRIC_KEYWORDS
        ):
            continue
        for sentence in re.split(r"[。；;\n]", text):
            if metric_key not in sentence:
                continue
            for match in re.finditer(
                rf"([\u4e00-\u9fffA-Za-z0-9/()（）\-]{{2,24}}?)(?:的)?{re.escape(metric_key)}"
                rf"[^0-9]{{0,18}}(\d+(?:\.\d+)?)\s*([%℃°CA-Za-zΩ·/.\-]*)",
                sentence,
            ):
                label = _normalize_chart_dimension_value(match.group(1), metric_name, sentence)
                if label:
                    grouped.setdefault(metric_name, []).append((label, _safe_float(match.group(2)), match.group(3)))
    if grouped:
        ordered_metrics = [
            metric for metric, points in grouped.items()
            if metric and len(points) >= 2 and text.find(metric) >= 0
        ]
        if ordered_metrics:
            metric = min(ordered_metrics, key=lambda item: text.find(item))
            points = grouped.get(metric, [])
        else:
            metric, points = _select_metric_group(grouped)
    else:
        metric, points = _select_metric_group(grouped)
    if len(points) < 2:
        return None
    rows: List[Tuple[str, float, str]] = []
    seen: set[str] = set()
    units: List[str] = []
    for label, value, unit in points:
        if label in seen:
            continue
        seen.add(label)
        rows.append((label, value, unit))
        if unit:
            units.append(unit)
        if len(rows) >= 12:
            break
    if len(rows) < 2:
        return None
    return StructuredDataSpec(
        dimension_name=_infer_dimension_name(comp_type, [row[0] for row in rows], text),
        metric_name=metric,
        unit=_pick_unit(units),
        rows=rows,
    )


def _normalize_chart_dimension_value(label: str, metric: str, source_text: str = "") -> str:
    """Clean and validate chart x-axis category values."""
    cleaned = re.sub(r"\s+", "", label or "")
    cleaned = cleaned.strip(" ，。、；;：:()（）[]【】")
    if not cleaned:
        return ""

    if re.fullmatch(r"(?:19|20)\d{2}", cleaned):
        return cleaned

    if metric:
        cleaned = _category_from_metric_label(cleaned, metric) or cleaned
    cleaned = re.sub(r"^(而|且|并且|同时|其中|具体|通常|一般|此外|相较于|相比于|与|在|当|由|对)", "", cleaned)
    cleaned = _strip_metric_noise_from_category(cleaned)
    for key, name in ACTUAL_CHINESE_METRIC_KEYWORDS + METRIC_KEYWORDS:
        if key and key in cleaned:
            cleaned = cleaned.replace(key, "")
        if name and name in cleaned:
            cleaned = cleaned.replace(name, "")

    cleaned = re.split(r"[，。、；;：:]", cleaned)[-1]
    cleaned = re.sub(r"^(而|其中|具体|通常|一般|同时|此外|相较于|相比于|与|在|当|由|对)", "", cleaned)
    cleaned = re.sub(r"(的|分别|其中|相比|相比于|相较于|通常|一般|可|能够|指标|数值|水平)$", "", cleaned)
    cleaned = cleaned.strip(" ，。、；;：:()（）[]【】")

    if cleaned in {"前者", "后者", "该体系", "对照组", "实验组", "改性体系", "未改性体系"}:
        return cleaned
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_\-/]{1,18}", cleaned):
        return cleaned
    if re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9_\-/（）()]{2,18}", cleaned) and not _looks_like_sentence_fragment(cleaned):
        return cleaned

    compact_source = re.sub(r"\s+", "", source_text or "")
    if cleaned and cleaned in compact_source and len(cleaned) <= 24 and not _looks_like_sentence_fragment(cleaned):
        return cleaned
    return ""


def _looks_like_sentence_fragment(label: str) -> bool:
    if not label:
        return True
    if len(label) > 18:
        return True
    bad_terms = (
        "达到", "高达", "超过", "提升", "提高", "降低", "下降", "增加", "减少", "表现",
        "形成", "产生", "揭示", "分析", "讨论", "说明", "显示", "通常为", "约为",
        "可达", "仅为", "分别为", "转化为", "来源于", "源于", "需在", "保持",
        "compared", "increase", "decrease", "reached", "showed",
    )
    lowered = label.lower()
    if any(term.lower() in lowered for term in bad_terms):
        return True
    if re.search(r"(为|达|占|是|高|低|大|小|强|弱)$", label):
        return True
    if re.fullmatch(r"(通过|利用|基于|由于|因此|同时|此外|例如|其中|采样|数据点|观测值|样本|指标值|数值)", label):
        return True
    return False


def _infer_dimension_name(comp_type: ComparisonType, categories: List[str], text: str) -> str:
    if categories and all(re.fullmatch(r"(?:19|20)\d{2}", c) for c in categories):
        return "年份"
    if any(token in text for token in ("材料", "树脂", "复合", "体系", "陶瓷", "环氧", "硅橡胶")):
        return "材料/体系"
    if any(token in text for token in ("温度", "频率", "电压", "场强", "压力", "时间", "阶段", "工况", "条件")):
        return "条件"
    if comp_type == ComparisonType.PROPORTION:
        return "类别"
    if comp_type == ComparisonType.RANKING:
        return "对象/方案"
    return "比较对象"


def _extract_chart_points(text: str, include_metric: bool = False):
    actual_points = _extract_actual_chinese_chart_points(text)
    if actual_points:
        categories, values, unit, selected_metric = actual_points
        result = (categories, values, unit, selected_metric)
        return result if include_metric else result[:3]

    categories: List[str] = []
    values: List[float] = []
    units: List[str] = []

    year_pairs = re.findall(r"(20\d{2}|19\d{2})\s*年?[^\d]{0,12}(\d+(?:\.\d+)?)\s*([%％A-Za-zμΩ℃°/·-]*)", text)
    if len(year_pairs) >= 2:
        for year, val, unit in year_pairs[:12]:
            categories.append(year)
            values.append(_safe_float(val))
            if unit:
                units.append(unit)
        return categories, values, _pick_unit(units)

    label_number = re.compile(
        r"([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9/·\-（）()]{1,28}?)"
        r"(?:为|达|达到|约为|提升至|降低至|增加至|下降至|占比|占|是|:|：)"
        r"\s*(\d+(?:\.\d+)?)\s*([%％A-Za-zμΩ℃°/·-]*)"
    )
    grouped_points: Dict[str, List[Tuple[str, float, str]]] = {}
    last_metric = ""
    for label, val, unit in label_number.findall(text):
        metric = _metric_name_from_text(label)
        category = _category_from_metric_label(label, metric)
        if not category:
            continue
        if not metric and last_metric:
            metric = last_metric
        if metric:
            last_metric = metric
        grouped_points.setdefault(metric or "", []).append((category, _safe_float(val), unit))
        if sum(len(points) for points in grouped_points.values()) >= 12:
            break

    selected_metric, selected_points = _select_metric_group(grouped_points)
    if len(selected_points) >= 2:
        for category, value, unit in selected_points[:12]:
            categories.append(category)
            values.append(value)
            if unit:
                units.append(unit)
        result = (categories, values, _pick_unit(units), selected_metric)
        return result if include_metric else result[:3]

    fallback_groups: Dict[str, List[Tuple[str, float, str]]] = {}
    last_metric = ""
    numbers = re.findall(r"(\d+(?:\.\d+)?)\s*([%％A-Za-zμΩ℃°/·-]*)", text)
    for idx, (num, unit) in enumerate(numbers[:12], 1):
        label = _nearby_label_for_number(text, num)
        if not label:
            continue
        metric = _metric_name_from_text(label)
        category = _category_from_metric_label(label, metric) or label
        if not metric and last_metric:
            metric = last_metric
        if metric:
            last_metric = metric
        fallback_groups.setdefault(metric or "", []).append((category, _safe_float(num), unit))
    selected_metric, selected_points = _select_metric_group(fallback_groups)
    for category, value, unit in selected_points[:12]:
        categories.append(category)
        values.append(value)
        if unit:
            units.append(unit)
    result = (categories, values, _pick_unit(units), selected_metric)
    return result if include_metric else result[:3]


def _extract_actual_chinese_chart_points(text: str) -> Optional[Tuple[List[str], List[float], str, str]]:
    """Extract stable object-metric-value triples from normal Chinese prose."""
    if not text:
        return None

    grouped: Dict[str, List[Tuple[str, float, str]]] = {}
    for metric_key, metric_name in ACTUAL_CHINESE_METRIC_KEYWORDS:
        if metric_key not in text:
            continue
        for sentence in re.split(r"[。；;\n]", text):
            if metric_key not in sentence:
                continue
            if any(
                longer_key != metric_key
                and len(longer_key) > len(metric_key)
                and metric_key in longer_key
                and longer_key in sentence
                for longer_key, _ in ACTUAL_CHINESE_METRIC_KEYWORDS
            ):
                continue
            sentence_points: List[Tuple[str, float, str]] = []
            explicit = re.finditer(
                rf"([\u4e00-\u9fffA-Za-z0-9/()（）\-]{{1,24}}?)(?:的)?{re.escape(metric_key)}"
                rf"[^0-9]{{0,16}}(\d+(?:\.\d+)?)\s*([%℃°CA-Za-zΩ·/.\-]*)",
                sentence,
            )
            for match in explicit:
                label = _clean_actual_category_label(match.group(1))
                if label:
                    sentence_points.append((label, _safe_float(match.group(2)), match.group(3)))

            if len(sentence_points) == 1:
                tail_points = re.finditer(
                    r"(前者|后者|另一体系|其他体系|其他[\u4e00-\u9fffA-Za-z/()（）\-]{0,12}|该体系|对照组|实验组|改性体系|未改性体系)"
                    r"[^0-9，。；;]{0,18}(\d+(?:\.\d+)?)\s*([%℃°CA-Za-zΩ·/.\-]*)",
                    sentence,
                )
                existing = {label for label, _, _ in sentence_points}
                for match in tail_points:
                    label = _clean_actual_category_label(match.group(1))
                    if label and label not in existing:
                        sentence_points.append((label, _safe_float(match.group(2)), match.group(3)))
                        existing.add(label)

            if len(sentence_points) < 2:
                paired = re.search(
                    rf"(其|该|[\u4e00-\u9fffA-Za-z0-9/()（）\-]{{2,18}}?)的?{re.escape(metric_key)}"
                    rf"[^0-9]{{0,16}}(\d+(?:\.\d+)?)\s*([%℃°CA-Za-zΩ·/.\-]*)"
                    rf"[^。；;\n]{{0,32}}?"
                    rf"(其他[\u4e00-\u9fffA-Za-z/()（）\-]{{0,12}}|另一体系|后者|对照组|实验组)"
                    rf"[^0-9]{{0,18}}(\d+(?:\.\d+)?)\s*([%℃°CA-Za-zΩ·/.\-]*)",
                    sentence,
                )
                if paired:
                    first_label = _clean_actual_category_label(paired.group(1))
                    if paired.group(1) in {"其", "该"}:
                        first_label = "该体系"
                    second_label = _clean_actual_category_label(paired.group(4))
                    sentence_points = [
                        (first_label, _safe_float(paired.group(2)), paired.group(3)),
                        (second_label, _safe_float(paired.group(5)), paired.group(6)),
                    ]

            if len(sentence_points) >= 2:
                grouped.setdefault(metric_name, []).extend(sentence_points)

    if grouped:
        ordered_metrics = [
            metric for metric, points in grouped.items()
            if metric and len(points) >= 2 and text.find(metric) >= 0
        ]
        if ordered_metrics:
            metric = min(ordered_metrics, key=lambda item: text.find(item))
            points = grouped.get(metric, [])
        else:
            metric, points = _select_metric_group(grouped)
    else:
        metric, points = _select_metric_group(grouped)
    if len(points) < 2:
        return None
    deduped: List[Tuple[str, float, str]] = []
    seen_labels: set[str] = set()
    for label, value, unit in points:
        if label in seen_labels:
            continue
        seen_labels.add(label)
        deduped.append((label, value, unit))
        if len(deduped) >= 12:
            break
    if len(deduped) < 2:
        return None
    categories = [label for label, _, _ in deduped]
    values = [value for _, value, _ in deduped]
    units = [unit for _, _, unit in deduped if unit]
    return categories, values, _pick_unit(units), metric


def _clean_actual_category_label(label: str) -> str:
    cleaned = re.sub(r"\s+", "", label or "")
    cleaned = re.sub(r"^(而|其中|具体|通常|一般|另外|同时|相较于|与|在)", "", cleaned)
    for metric_key, _ in ACTUAL_CHINESE_METRIC_KEYWORDS:
        cleaned = cleaned.replace(metric_key, "")
    cleaned = cleaned.replace("玻璃化转变", "")
    cleaned = cleaned.strip("，,；;：:。的")
    cleaned = re.sub(r"(通常可达|通常为|一般为|约为|仅为|可达|达到|高达|超过)$", "", cleaned)
    cleaned = re.sub(r"^(前述|上述|该|其)$", "", cleaned)
    if cleaned in {"而", "其中", "具体", "通常", "一般"}:
        return ""
    if len(cleaned) > 18:
        cleaned = re.split(r"[，,；;：:]", cleaned)[-1]
        cleaned = cleaned[-18:]
    return cleaned if len(cleaned) >= 2 else ""


def _clean_category_label(label: str) -> str:
    label = re.sub(r"^[，。、；;：:\s]+", "", label.strip())
    label = re.sub(r"^(而|上述)", "", label).strip()
    label = re.sub(r"(分别|其中|相比|与|在|当|可|能够|常可|通常|仅|材料|指标|的)$", "", label).strip()
    label = re.sub(r"\s+", "", label)
    if label in {"其", "前者", "后者"}:
        return label
    if len(label) < 2 or len(label) > 24:
        return ""
    if re.search(r"(需在|高达|乃至|超过|达到|降低|提升|产生|形成|揭示|分析|讨论|重点)", label):
        return ""
    if re.search(r"(为|达|占|是)$", label):
        return ""
    if re.fullmatch(r"(通过|利用|基于|由于|因此|同时|此外|例如|其中|采样|数据点|观测值|样本|指标值)", label):
        return ""
    return label


def _clean_title_phrase(title: str) -> str:
    title = re.sub(r"\s+", "", title.strip())
    title = re.sub(r"^[，。、；;：:的而与及和在由从基于]+", "", title)
    title = re.sub(r"^(据|由于|源于|来自|接转化为|转化为|体现为)", "", title)
    title = re.sub(r"^(其|该|此|上述|独特的)", "", title)
    title = re.sub(r"[，。、；;：:]+$", "", title)
    return title or "数据"


def _comparison_type_label(comp_type: ComparisonType) -> str:
    type_labels = {
        ComparisonType.TREND: "趋势变化",
        ComparisonType.PROPORTION: "占比分布",
        ComparisonType.RANKING: "对比排名",
        ComparisonType.CORRELATION: "相关性分析",
        ComparisonType.TABLE: "数据汇总",
    }
    return type_labels.get(comp_type, "数据对比")


def _metric_name_from_text(text: str) -> str:
    actual_matches = [(text.find(key), len(key), name) for key, name in ACTUAL_CHINESE_METRIC_KEYWORDS if key in text]
    if actual_matches:
        _, _, name = min(actual_matches, key=lambda item: (item[0], -item[1]))
        return name
    matches = [(text.find(key), len(key), name) for key, name in METRIC_KEYWORDS if key in text]
    if not matches:
        return ""
    _, _, name = min(matches, key=lambda item: (item[0], -item[1]))
    return name


def _category_from_metric_label(label: str, metric: str) -> str:
    raw = label.strip()
    if metric:
        metric_keys = [
            key for key, name in (ACTUAL_CHINESE_METRIC_KEYWORDS + METRIC_KEYWORDS)
            if name == metric and key in raw
        ]
        metric_key = max(metric_keys, key=len) if metric_keys else metric
        before = raw.split(metric_key, 1)[0] if metric_key in raw else raw
        category = before or raw.replace(metric_key, "")
    else:
        category = raw
    category = re.split(r"[，。、；;：:]", category)[-1]
    category = _strip_metric_noise_from_category(category)
    category = re.sub(r"的$", "", category).strip()
    if re.fullmatch(r"[\u4e00-\u9fff]", category):
        return category
    category = re.sub(r"(的)?(?:常可|通常|一般|约|仅|可达|超过|达到|表现为)$", "", category)
    category = re.sub(r"(的)?(?:系数|强度|温度|电阻率|性能)$", "", category)
    category = _clean_category_label(category)
    if category in {"前者", "后者"}:
        return category
    return category


def _strip_metric_noise_from_category(category: str) -> str:
    """Remove metric words and predicate fragments that make chart x labels unreadable."""
    cleaned = (category or "").strip()
    cleaned = re.sub(
        r"(?:的)?(?:CTE|cte|热膨胀系数|介质损耗|介电常数|导热系数|体积电阻率|击穿强度|玻璃化转变温度)"
        r"(?:则(?:更)?高|则(?:更)?低|较高|较低|偏高|偏低|仅为|为|约为|可达|达到|通常|一般|左右|以上|以下)?$",
        "",
        cleaned,
    )
    cleaned = re.sub(
        r"(?:则(?:更)?高|则(?:更)?低|较高|较低|偏高|偏低|仅为|为|约为|可达|达到|通常|一般).*$",
        "",
        cleaned,
    )
    cleaned = re.sub(r"(?:的|之)?(?:指标|数值|水平|方案|对象)$", "", cleaned)
    return cleaned.strip(" ，,、；;：:。")


def _select_metric_group(grouped_points: Dict[str, List[Tuple[str, float, str]]]) -> Tuple[str, List[Tuple[str, float, str]]]:
    if not grouped_points:
        return "", []
    metric_groups = {metric: points for metric, points in grouped_points.items() if metric and len(points) >= 2}
    if metric_groups:
        metric, points = max(metric_groups.items(), key=lambda item: len(item[1]))
        return metric, points
    untyped_points = grouped_points.get("", [])
    return ("", untyped_points) if len(untyped_points) >= 2 else ("", [])


def _nearby_label_for_number(text: str, number: str) -> str:
    pos = text.find(number)
    if pos < 0:
        return ""
    prefix = text[max(0, pos - 18):pos]
    m = re.search(r"([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9/·\-（）()]{1,14})\s*$", prefix)
    return _clean_category_label(m.group(1)) if m else ""


def _pick_unit(units: List[str]) -> str:
    clean = [u.replace("％", "%").strip() for u in units if u.strip()]
    if not clean:
        return ""
    return max(set(clean), key=clean.count)


def _choose_chart_type(comp_type: ComparisonType, values: List[float]) -> str:
    if comp_type == ComparisonType.TREND:
        return "line"
    if comp_type == ComparisonType.PROPORTION:
        return "pie" if len(values) <= 6 else "bar"
    if comp_type == ComparisonType.CORRELATION:
        return "scatter"
    return "bar"


def _looks_like_part_whole_distribution(text: str, values: List[float], unit: str) -> bool:
    normalized_unit = unit.replace("％", "%").strip()
    if normalized_unit == "%":
        return True
    if normalized_unit:
        return False
    if re.search(r"(占比|占据|比例|份额|构成|分布|百分比|percent|share|ratio)", text, flags=re.IGNORECASE):
        return True
    total = sum(values)
    return 98 <= total <= 102


def _infer_axis_labels(
    text: str,
    comp_type: ComparisonType,
    categories: List[str],
    unit: str,
    preferred_metric: str = "",
) -> Tuple[str, str]:
    if categories and all(re.fullmatch(r"(?:19|20)\d{2}", c) for c in categories):
        x_label = "年份"
    elif comp_type == ComparisonType.PROPORTION:
        x_label = "类别"
    elif comp_type == ComparisonType.RANKING:
        x_label = "对象/方案"
    else:
        x_label = "比较对象"
    metric = preferred_metric or _metric_name_from_text(text) or "指标值"
    return x_label, f"{metric}({unit})" if unit else metric


def _infer_series_name(
    text: str,
    title: str,
    comp_type: ComparisonType,
    unit: str,
    preferred_metric: str = "",
) -> str:
    if comp_type == ComparisonType.PROPORTION:
        base = "占比"
    elif comp_type == ComparisonType.TREND:
        base = "原始指标值"
    elif comp_type == ComparisonType.CORRELATION:
        base = "相关观测值"
    elif comp_type == ComparisonType.RANKING:
        base = "对比指标值"
    else:
        base = "统计指标值"
    metric = preferred_metric or _metric_name_from_text(title) or _metric_name_from_text(text)
    if metric:
        base = metric
    return f"{base}({unit})" if unit else base


def _derive_change_rate(values: List[float]) -> List[float]:
    rates = [0.0]
    for prev, cur in zip(values, values[1:]):
        rates.append(0.0 if abs(prev) < 1e-9 else (cur - prev) / abs(prev) * 100.0)
    return rates


def _chart_data_is_meaningful(chart_data: ChartData) -> bool:
    if not chart_data.x_label or not chart_data.y_label:
        return False
    if not chart_data.categories or not chart_data.series:
        return False
    cleaned_categories = [str(c).strip() for c in chart_data.categories]
    if any(_is_bad_chart_category(c, chart_data.y_label) for c in cleaned_categories):
        return False
    if len(set(cleaned_categories)) < 2:
        return False
    generic = re.compile(r"^(?:观测值|数据点|采样|样本|sample|point)\d*$", re.IGNORECASE)
    generic_count = sum(1 for c in cleaned_categories if generic.match(c))
    if generic_count:
        return False
    if chart_data.chart_type == "line":
        year_like = all(re.fullmatch(r"(?:19|20)\d{2}", str(c)) for c in chart_data.categories)
        ordered_like = any(k in chart_data.x_label for k in ("年", "时间", "阶段", "轮次", "温度", "频率"))
        if not year_like and not ordered_like:
            return False
    if chart_data.chart_type == "scatter":
        # Current extractor does not build true x/y paired physical variables; prefer table unless labels are explicit.
        return "相关" in chart_data.title or "关系" in chart_data.title
    return True


def _is_bad_chart_category(category: str, y_label: str = "") -> bool:
    """Reject metric names, predicates, and sentence fragments as x-axis categories."""
    label = re.sub(r"\s+", "", str(category or ""))
    if not label:
        return True
    if re.fullmatch(r"\d+(?:\.\d+)?(?:[%％A-Za-z/.-]*)?", label):
        return True
    metric_names = {name for _, name in ACTUAL_CHINESE_METRIC_KEYWORDS + METRIC_KEYWORDS if name}
    metric_keys = {key for key, _ in ACTUAL_CHINESE_METRIC_KEYWORDS + METRIC_KEYWORDS if key}
    metric_tokens = metric_names | metric_keys
    if label in metric_tokens:
        return True
    y_metric = re.sub(r"\([^)]*\)", "", y_label or "").strip()
    if y_metric and label == y_metric:
        return True
    generic_labels = {
        "指标", "指标值", "数值", "数据", "类别", "项目", "对象", "方案", "比较对象", "观察值", "观测值", "样本",
        "前者指标", "后者指标", "该体系", "这一体系", "该指标",
    }
    if label in generic_labels:
        return True
    bad_terms = (
        "达到", "高达", "超过", "提升", "提高", "降低", "下降", "增加", "减少", "表现", "形成",
        "产生", "揭示", "分析", "讨论", "说明", "显示", "通常为", "一般为", "约为", "仅为",
        "分别为", "转化为", "来源于", "源于", "需要在", "保持", "对比排名", "趋势变化",
    )
    if any(term in label for term in bad_terms):
        return True
    if len(label) > 18 and not re.fullmatch(r"(?:19|20)\d{2}", label):
        return True
    metric_suffixes = ("系数", "强度", "温度", "电阻率", "损耗", "常数", "效率", "占比")
    material_terms = ("体系", "材料", "树脂", "复合", "薄膜", "聚合物", "陶瓷", "铜", "铝", "SiC", "GaN")
    if label.endswith(metric_suffixes) and not any(term in label for term in material_terms):
        return True
    return _looks_like_sentence_fragment(label)


def _table_from_chart_data(chart_data: ChartData) -> TableData:
    headers = [chart_data.x_label or "对象/条件"]
    headers.extend(s.name for s in chart_data.series)
    rows: List[List[str]] = []
    for idx, category in enumerate(chart_data.categories):
        row = [category]
        for series in chart_data.series:
            row.append(f"{series.values[idx]:.3g}" if idx < len(series.values) else "")
        rows.append(row)
    return TableData(title=f"{chart_data.title}（数据分析表）", headers=headers, rows=rows)


def _table_data_looks_generic(table_data: TableData) -> bool:
    headers = {str(header).strip() for header in table_data.headers}
    return bool(headers) and headers.issubset(GENERIC_SERIES_NAMES)


def _safe_float(s: str) -> float:
    try:
        return float(s.strip())
    except ValueError:
        return 0.0


def _merge_adjacent(detections: List[DetectedComparison]) -> List[DetectedComparison]:
    """Merge adjacent detections of the same type within 2 paragraphs."""
    if len(detections) <= 1:
        return detections

    merged: List[DetectedComparison] = []
    current = detections[0]

    for next_det in detections[1:]:
        if (
            current.comparison_type == next_det.comparison_type
            and abs(current.paragraph_idx - next_det.paragraph_idx) <= 1
        ):
            # Merge: keep higher confidence, combine source text
            current.confidence = max(current.confidence, next_det.confidence)
            current.source_text += "\n" + next_det.source_text
            if next_det.chart_data and not current.chart_data:
                current.chart_data = next_det.chart_data
            if next_det.table_data and not current.table_data:
                current.table_data = next_det.table_data
        else:
            merged.append(current)
            current = next_det

    merged.append(current)
    return merged
