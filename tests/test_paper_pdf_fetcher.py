from pathlib import Path

from academicgou.models import Paper
from academicgou.paper_pdf_fetcher import (
    _extract_openalex_pdf_urls,
    _extract_pdf_links_from_html,
    _looks_like_pdf_url,
    find_open_pdf_urls,
    download_open_pdf,
    find_open_pdf_url,
)


def test_mdpi_article_url_is_normalized_to_pdf_url():
    paper = Paper(
        title="A 75 kW Medium-Frequency Transformer Design Based in Inductive Power Transfer",
        authors=[],
        year=2025,
        venue="Electronics",
        doi="",
        url="https://www.mdpi.com/2079-9292/14/6/1059",
    )

    assert find_open_pdf_url(paper) == "https://www.mdpi.com/2079-9292/14/6/1059/pdf"


def test_mdpi_html_url_is_normalized_to_pdf_url():
    paper = Paper(
        title="MDPI HTML fixture",
        authors=[],
        year=2025,
        venue="Electronics",
        doi="",
        url="",
        open_access_url="https://www.mdpi.com/2079-9292/14/6/1059/html",
    )

    assert find_open_pdf_url(paper) == "https://www.mdpi.com/2079-9292/14/6/1059/pdf"


def test_arxiv_abs_url_is_normalized_to_pdf_url():
    paper = Paper(
        title="arXiv fixture",
        authors=[],
        year=2025,
        venue="arXiv",
        doi="",
        url="https://arxiv.org/abs/2501.01234",
    )

    assert find_open_pdf_url(paper) == "https://arxiv.org/pdf/2501.01234.pdf"


def test_mdpi_download_uses_article_deploy_pdf_from_article_page(monkeypatch, tmp_path: Path):
    article_url = "https://www.mdpi.com/2079-9292/14/6/1059"
    mdpi_res_pdf = (
        "https://mdpi-res.com/d_attachment/electronics/electronics-14-04486/"
        "article_deploy/electronics-14-04486-v3.pdf?version=1763534853"
    )
    calls = []

    class ArticleResponse:
        ok = True
        status_code = 200
        text = f'<meta name="citation_pdf_url" content="{mdpi_res_pdf}" />'

    class PdfResponse:
        headers = {"content-type": "application/pdf"}

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size=65536):
            yield b"%PDF-1.7\n" + (b"0" * 2048)

    def fake_get(url, *args, **kwargs):
        calls.append((url, kwargs))
        if url == article_url:
            return ArticleResponse()
        if url == mdpi_res_pdf:
            assert kwargs["headers"]["Referer"] == article_url
            return PdfResponse()
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr("academicgou.paper_pdf_fetcher.requests.get", fake_get)
    paper = Paper(title="MDPI deploy PDF", authors=[], year=2025, venue="", doi="", url=article_url)

    pdf_path = download_open_pdf(paper, tmp_path)

    assert pdf_path is not None
    assert pdf_path.read_bytes().startswith(b"%PDF")
    assert [url for url, _ in calls] == [article_url, mdpi_res_pdf]


def test_unpaywall_locations_provide_multiple_candidates(monkeypatch):
    class FakeResponse:
        ok = True

        def json(self):
            return {
                "best_oa_location": {
                    "url": "https://www.mdpi.com/2079-9292/14/6/1059",
                    "url_for_pdf": "",
                },
                "oa_locations": [
                    {"url_for_pdf": "https://example.org/paper.pdf", "url": ""},
                ],
            }

    def fake_get(*args, **kwargs):
        return FakeResponse()

    monkeypatch.setattr("academicgou.paper_pdf_fetcher.requests.get", fake_get)
    paper = Paper(title="x", authors=[], year=2025, venue="", doi="10.1234/test", url="")

    assert find_open_pdf_urls(paper) == [
        "https://www.mdpi.com/2079-9292/14/6/1059/pdf",
        "https://example.org/paper.pdf",
    ]


def test_html_body_from_pdf_like_url_is_not_saved(monkeypatch, tmp_path: Path):
    class FakeResponse:
        headers = {"content-type": "text/html"}

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size=65536):
            yield b"<html>Forbidden</html>" * 100

    def fake_get(*args, **kwargs):
        return FakeResponse()

    monkeypatch.setattr("academicgou.paper_pdf_fetcher.requests.get", fake_get)
    paper = Paper(title="x", authors=[], year=2025, venue="", doi="", url="https://example.org/paper.pdf")

    assert download_open_pdf(paper, tmp_path) is None
    assert list(tmp_path.glob("*.pdf")) == []


def test_openalex_pdf_button_link_is_extracted():
    html = """
    <a href="https://pubs.rsc.org/en/content/articlepdf/2025/mh/d5mh01525a"
       class="v-btn" target="_blank">
       <span class="v-btn__content"> PDF </span>
    </a>
    """

    urls = _extract_pdf_links_from_html(html, "https://openalex.org/W123")

    assert urls == ["https://pubs.rsc.org/en/content/articlepdf/2025/mh/d5mh01525a"]
    assert _looks_like_pdf_url(urls[0])


def test_openalex_api_locations_provide_articlepdf_url():
    data = {
        "best_oa_location": {
            "pdf_url": "https://pubs.rsc.org/en/content/articlepdf/2025/mh/d5mh01525a",
            "landing_page_url": "https://pubs.rsc.org/en/content/articlelanding/2025/mh/d5mh01525a",
        },
        "locations": [],
    }

    assert _extract_openalex_pdf_urls(data) == [
        "https://pubs.rsc.org/en/content/articlepdf/2025/mh/d5mh01525a"
    ]


def test_mdpi_short_doi_journal_code_is_normalized():
    paper = Paper(
        title="Energies DOI fixture",
        authors=[],
        year=2025,
        venue="Energies",
        doi="10.3390/en18236343",
        url="",
    )

    assert "https://www.mdpi.com/1996-1073/18/23/6343/pdf" in find_open_pdf_urls(paper)


def test_preprints_doi_adds_download_candidates():
    paper = Paper(
        title="Preprints fixture",
        authors=[],
        year=2025,
        venue="Preprints",
        doi="10.20944/preprints202512.1810.v1",
        url="",
    )

    assert find_open_pdf_urls(paper)[:2] == [
        "https://www.preprints.org/manuscript/202512.1810/v1/download",
        "https://www.preprints.org/frontend/manuscript/202512.1810/v1/download",
    ]
