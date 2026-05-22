from academicgou.figure_extractor import _find_caption, _is_likely_author_or_decorative_image


def test_figure_caption_regex_handles_english_and_chinese_titles():
    assert _find_caption("Fig. 2 Thermal conductivity and enhancement rate", "paper").startswith("Fig. 2")
    assert _find_caption("图 3：绝缘材料击穿强度对比", "paper").startswith("图 3")


def test_figure_caption_collects_title_from_following_lines():
    page_text = """Figure 1.
Preparation process of multi-scale particles EPR composites.
Table 1. Material properties
"""

    assert _find_caption(page_text, "paper") == "Figure 1. Preparation process of multi-scale particles EPR composites."


def test_figure_caption_rejects_bare_number_without_title():
    assert _find_caption("Figure 2\nTable 1. Results", "fallback paper") == "Referenced paper figure: fallback paper"


def test_figure_caption_repairs_pdf_hyphenation():
    page_text = """Fig. 2 a Thermal conductivity and enhancement rate of EPR com-
posites under different filler ratios.
"""

    assert "composites" in _find_caption(page_text, "paper")


def test_first_page_uncaptioned_portrait_is_filtered():
    image_info = (1, 0, 320, 420)

    assert _is_likely_author_or_decorative_image(
        image_info=image_info,
        image_bytes=b"x" * 50_000,
        caption="Referenced paper figure: example paper",
        page_index=0,
    ) is True

    assert _is_likely_author_or_decorative_image(
        image_info=image_info,
        image_bytes=b"x" * 50_000,
        caption="Fig. 1 Device topology",
        page_index=0,
    ) is False
