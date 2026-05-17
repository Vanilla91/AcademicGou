from academicgou import search


class DummyResponse:
    def __init__(self, payload, status_code=200, headers=None):
        self._payload = payload
        self.status_code = status_code
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


def test_openalex_uses_current_fields_and_year_window(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None, headers=None):
        calls.append((url, params, timeout, headers))
        return DummyResponse(
            {
                "results": [
                    {
                        "display_name": "Solid-state transformer insulation reliability",
                        "authorships": [{"author": {"display_name": "A. Author"}}],
                        "publication_year": 2022,
                        "primary_location": {"source": {"display_name": "IEEE Access"}},
                        "doi": "https://doi.org/10.1000/test",
                        "id": "https://openalex.org/W1",
                        "best_oa_location": {"url": "https://example.org/paper"},
                    }
                ]
            }
        )

    monkeypatch.setattr(search.requests, "get", fake_get)

    papers = search.search_openalex_recent("solid-state transformer insulation", rows=5, year_from=2010, year_to=2025)

    assert len(papers) == 1
    assert papers[0].venue == "IEEE Access"
    params = calls[0][1]
    assert "host_venue" not in params["select"]
    assert "primary_location" in params["select"]
    assert "from_publication_date:2010-01-01" in params["filter"]
    assert "to_publication_date:2025-12-31" in params["filter"]


def test_hybrid_search_passes_year_window_to_sources(monkeypatch):
    seen = []

    def fake_source(query, rows=30, max_age_years=8, year_from=None, year_to=None):
        seen.append((query, rows, year_from, year_to))
        return []

    monkeypatch.setattr(search, "search_openalex_recent", fake_source)
    monkeypatch.setattr(search, "search_semantic_scholar_recent", fake_source)
    monkeypatch.setattr(search, "search_crossref_recent", fake_source)

    search.hybrid_search_recent("query", rows=7, year_from=2010, year_to=2025)

    assert seen == [("query", 7, 2010, 2025)] * 3


def test_crossref_future_publication_year_falls_back_to_created(monkeypatch):
    def fake_get(url, params=None, timeout=None, headers=None):
        return DummyResponse(
            {
                "message": {
                    "items": [
                        {
                            "title": ["Future-dated metadata with valid created year"],
                            "author": [{"given": "A.", "family": "Author"}],
                            "published-online": {"date-parts": [[2107, 2, 14]]},
                            "created": {"date-parts": [[2017, 2, 15]]},
                            "container-title": ["Example Journal"],
                            "DOI": "10.1000/future",
                            "URL": "https://doi.org/10.1000/future",
                        }
                    ]
                }
            }
        )

    monkeypatch.setattr(search.requests, "get", fake_get)

    papers = search.search_crossref_recent("query", rows=1, year_from=2010, year_to=2025)

    assert len(papers) == 1
    assert papers[0].year == 2017
