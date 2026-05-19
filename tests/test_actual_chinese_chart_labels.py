from academicgou.data_detector import ComparisonType, _build_chart_data, _derive_title


def test_actual_chinese_metric_labels_are_clean():
    text = "前者的热膨胀系数为30，而后者仅为17。"

    title = _derive_title(text, "材料性能对比", ComparisonType.RANKING)
    chart_data = _build_chart_data(text, ComparisonType.RANKING, title)

    assert title == "热膨胀系数对比排名"
    assert chart_data is not None
    assert chart_data.categories == ["前者", "后者"]
    assert chart_data.y_label == "热膨胀系数"
    assert chart_data.series[0].name == "热膨胀系数"
    assert chart_data.series[0].values == [30.0, 17.0]


def test_actual_chinese_mixed_metrics_keep_one_metric_series():
    text = (
        "前者的热膨胀系数为30，而后者仅为17。"
        "环氧体系的玻璃化转变温度通常为120，另一体系的玻璃化转变温度通常为150。"
    )

    chart_data = _build_chart_data(text, ComparisonType.RANKING, "材料性能对比排名")

    assert chart_data is not None
    assert chart_data.y_label == "热膨胀系数"
    assert chart_data.series[0].name == "热膨胀系数"
    assert chart_data.series[0].values == [30.0, 17.0]
    assert "环氧体系" not in chart_data.categories
