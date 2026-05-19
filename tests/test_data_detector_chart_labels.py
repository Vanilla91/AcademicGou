from academicgou.data_detector import (
    ComparisonType,
    _build_chart_data,
    _category_from_metric_label,
    _derive_title,
)


def test_metric_title_and_series_do_not_use_sentence_fragment():
    text = (
        "接转化为体积热源，而磁性材料对比排名。"
        "前者的热膨胀系数为30，而后者仅为17。"
    )

    title = _derive_title(text, "测试章节", ComparisonType.RANKING)
    chart_data = _build_chart_data(text, ComparisonType.RANKING, title)

    assert title == "热膨胀系数对比排名"
    assert "接转化" not in title
    assert chart_data is not None
    assert chart_data.categories == ["前者", "后者"]
    assert chart_data.y_label == "热膨胀系数"
    assert chart_data.series[0].name == "热膨胀系数"
    assert chart_data.series[0].values == [30.0, 17.0]


def test_mixed_metrics_are_not_collapsed_into_one_series():
    text = (
        "据核心地位，源于其独特的材料对比排名。"
        "其体积电阻率通常为10，其他环氧树脂通常可达10，"
        "击穿场强超过20，环氧体系的玻璃化转变温度通常为120，"
        "另一体系的玻璃化转变温度通常为150。"
    )

    title = _derive_title(text, "测试章节", ComparisonType.RANKING)
    chart_data = _build_chart_data(text, ComparisonType.RANKING, title)

    assert title == "体积电阻率对比排名"
    assert chart_data is not None
    assert chart_data.y_label == "体积电阻率"
    assert chart_data.series[0].name == "体积电阻率"
    assert 20.0 not in chart_data.series[0].values
    assert 120.0 not in chart_data.series[0].values
    assert 150.0 not in chart_data.series[0].values
    assert all("击穿" not in category and "玻璃化" not in category for category in chart_data.categories)


def test_temperature_thresholds_are_not_rendered_as_percentage_pie():
    text = "器件需在芯片结温高达150℃乃至175℃的环境中保持稳定运行。"

    chart_data = _build_chart_data(text, ComparisonType.PROPORTION, "温度占比分布")

    assert chart_data is None


def test_metric_noise_is_removed_from_axis_categories():
    assert _category_from_metric_label("铜的CTE", "热膨胀系数") == "铜"
    assert _category_from_metric_label("环氧树脂的CTE则高", "热膨胀系数") == "环氧树脂"
