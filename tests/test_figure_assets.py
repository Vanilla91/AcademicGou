from pathlib import Path

from academicgou.figure_assets import FigureAsset, FigureRegistry
from academicgou.figure_selector import select_figures_for_section


def test_figure_registry_roundtrip(tmp_path: Path):
    asset = FigureAsset(
        figure_id="fig_test",
        source_ref_index=2,
        source_title="Transformer ageing diagnostics",
        source_doi="10.1234/example",
        source_url="https://doi.org/10.1234/example",
        page=5,
        caption="Figure 2. Partial discharge feature extraction pipeline.",
        image_path=str(tmp_path / "fig.png"),
    )
    registry_path = tmp_path / "figure_registry.json"
    registry = FigureRegistry([asset])
    registry.save(registry_path)

    loaded = FigureRegistry.load(registry_path)

    assert len(loaded.assets) == 1
    assert loaded.assets[0].figure_id == "fig_test"
    assert loaded.assets[0].source_ref_index == 2
    assert loaded.assets[0].source_doi == "10.1234/example"


def test_select_figures_for_section_uses_reference_scope(tmp_path: Path):
    matching = FigureAsset(
        figure_id="fig_match",
        source_ref_index=1,
        source_title="Transformer insulation ageing",
        source_doi="10.1/a",
        source_url="https://doi.org/10.1/a",
        page=3,
        caption="Figure 1. Insulation ageing and partial discharge trend.",
        image_path=str(tmp_path / "a.png"),
    )
    other_ref = FigureAsset(
        figure_id="fig_other",
        source_ref_index=3,
        source_title="Battery cathode materials",
        source_doi="10.1/b",
        source_url="https://doi.org/10.1/b",
        page=2,
        caption="Figure 1. Cathode capacity retention.",
        image_path=str(tmp_path / "b.png"),
    )

    selected = select_figures_for_section(
        section_title="partial discharge insulation ageing trend",
        section_text="This section analyzes partial discharge and insulation ageing relationships.",
        section_ref_indexes=[1],
        assets=[matching, other_ref],
    )

    assert [asset.figure_id for asset in selected] == ["fig_match"]
