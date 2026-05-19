from academicgou.data_detector import (
    ComparisonType,
    _build_chart_data,
    _build_structured_data_spec,
)


def test_sentence_fragments_are_rejected_as_chart_categories():
    text = (
        "环氧树脂体系的热膨胀系数通常为30 ppm/K，而接枝改性体系的热膨胀系数降低至17 ppm/K，"
        "这一结果表明改性方法能够显著提升材料尺寸稳定性。"
    )

    chart_data = _build_chart_data(text, ComparisonType.RANKING, "热膨胀系数对比排名")

    assert chart_data is not None
    assert chart_data.categories == ["环氧树脂体系", "接枝改性体系"]
    assert chart_data.x_label == "材料/体系"
    assert chart_data.series[0].name == "热膨胀系数(ppm/K)"
    assert not any("通常为" in category or "降低至" in category for category in chart_data.categories)


def test_unclean_free_text_numbers_do_not_force_bad_chart():
    text = (
        "器件需在芯片结温高达150℃乃至175℃的环境中保持稳定运行，"
        "同时还要兼顾封装结构、散热路径和局部放电风险。"
    )

    assert _build_structured_data_spec(text, ComparisonType.PROPORTION) is None
    assert _build_chart_data(text, ComparisonType.PROPORTION, "温度占比分布") is None
