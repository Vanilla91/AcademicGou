from bs4 import BeautifulSoup

from academicgou.web_figure_extractor import _dedupe_candidate_triples, _find_figure_candidates


def test_semantic_scholar_figure_list_image_is_extracted_from_srcset():
    html = """
    <img class="figure-list__figure-image"
         srcset="https://figures.semanticscholar.org/4db50ac30c471ab23d5dbea63206cb8b6226c402/250px/3-Figure3-1.png 1x,
                 https://figures.semanticscholar.org/4db50ac30c471ab23d5dbea63206cb8b6226c402/500px/3-Figure3-1.png 2x"
         src="https://figures.semanticscholar.org/4db50ac30c471ab23d5dbea63206cb8b6226c402/3-Figure3-1.png"
         alt="figure 3"
         data-test-id="figure-thumbnail-img">
    """

    candidates = _find_figure_candidates(
        BeautifulSoup(html, "html.parser"),
        "https://www.semanticscholar.org/paper/4db50ac30c471ab23d5dbea63206cb8b6226c402",
    )

    assert candidates == [
        (
            "https://figures.semanticscholar.org/4db50ac30c471ab23d5dbea63206cb8b6226c402/500px/3-Figure3-1.png",
            "figure 3",
        )
    ]


def test_dedupe_candidate_triples_prefers_real_caption_over_bare_label():
    candidates = _dedupe_candidate_triples(
        [
            ("https://example.test/figure-1.png", "Figure 1", "https://example.test/article"),
            (
                "https://example.test/figure-1.png",
                "Figure 1. Preparation process of multi-scale particles EPR composites.",
                "https://example.test/article",
            ),
        ]
    )

    assert candidates == [
        (
            "https://example.test/figure-1.png",
            "Figure 1. Preparation process of multi-scale particles EPR composites.",
            "https://example.test/article",
        )
    ]
