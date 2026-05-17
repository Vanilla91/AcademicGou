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

METRIC_KEYWORDS: List[Tuple[str, str]] = [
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
    categories, values, unit, selected_metric = _extract_chart_points(text, include_metric=True)
    if len(categories) < 2 or len(values) < 2:
        return None
    if comp_type == ComparisonType.PROPORTION and not _looks_like_part_whole_distribution(text, values, unit):
        return None
    if selected_metric and not title.startswith(selected_metric):
        title = f"{selected_metric}{_comparison_type_label(comp_type)}"
    ctype = _choose_chart_type(comp_type, values)
    x_label, y_label = _infer_axis_labels(text, comp_type, categories, unit, selected_metric)
    series = [SeriesData(name=_infer_series_name(text, title, comp_type, unit, selected_metric), values=values)]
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


def _extract_chart_points(text: str, include_metric: bool = False):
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
    matches = [(text.find(key), len(key), name) for key, name in METRIC_KEYWORDS if key in text]
    if not matches:
        return ""
    _, _, name = min(matches, key=lambda item: (item[0], -item[1]))
    return name


def _category_from_metric_label(label: str, metric: str) -> str:
    raw = label.strip()
    if metric:
        metric_keys = [key for key, name in METRIC_KEYWORDS if name == metric and key in raw]
        metric_key = max(metric_keys, key=len) if metric_keys else metric
        before = raw.split(metric_key, 1)[0] if metric_key in raw else raw
        category = before or raw.replace(metric_key, "")
    else:
        category = raw
    category = re.split(r"[，。、；;：:]", category)[-1]
    category = re.sub(r"(的)?(?:常可|通常|一般|约|仅|可达|超过|达到|表现为)$", "", category)
    category = re.sub(r"(的)?(?:系数|强度|温度|电阻率|性能)$", "", category)
    category = _clean_category_label(category)
    if category in {"前者", "后者"}:
        return category
    return category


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
    generic = re.compile(r"^(?:观测值|数据点|采样|样本|sample|point)\d*$", re.IGNORECASE)
    generic_count = sum(1 for c in chart_data.categories if generic.match(str(c).strip()))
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
