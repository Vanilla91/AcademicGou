from pathlib import Path

from docx import Document

from academicgou.figure_assets import FigureAsset
from academicgou.figure_inserter import insert_paper_figure_into_docx
from academicgou.figure_selector import figure_asset_is_relevant, select_figures_for_section
from academicgou.workflow import AcademicGOUWorkflow


def _asset(ref_index: int, caption: str = "Fig. 1 Thermal conductivity") -> FigureAsset:
    return FigureAsset(
        figure_id=f"fig_{ref_index}",
        source_ref_index=ref_index,
        source_title="A processable high thermal conductivity epoxy composites",
        source_doi="10.1000/example",
        source_url="https://example.test/paper",
        page=5,
        caption=caption,
        image_path=str(Path("missing.png")),
    )


def test_selector_uses_reference_match_without_text_overlap():
    selected = select_figures_for_section(
        section_title="绝缘材料提升",
        section_text="这一节使用中文正文，和英文图题没有直接词项重合。",
        section_ref_indexes=[49],
        assets=[_asset(49), _asset(12)],
        max_figures=1,
    )

    assert [asset.source_ref_index for asset in selected] == [49]


def test_selector_does_not_select_caption_only_without_relation():
    selected = select_figures_for_section(
        section_title="绝缘材料提升",
        section_text="这一节没有英文 token，也没有引用图像来源文献。",
        section_ref_indexes=[],
        assets=[_asset(49), _asset(12)],
        max_figures=1,
    )

    assert selected == []


def test_ref_index_extraction_handles_lists_and_ranges():
    workflow = AcademicGOUWorkflow.__new__(AcademicGOUWorkflow)

    assert workflow._extract_ref_indexes_from_text("已有研究[32, 49]和结果[51-53]显示") == [32, 49, 51, 52, 53]


def test_fallback_does_not_append_figures_at_document_end():
    image_path = Path("examples/opendraft.png")
    asset = _asset(49)
    asset.image_path = str(image_path)
    workflow = AcademicGOUWorkflow.__new__(AcademicGOUWorkflow)
    doc = Document()
    inserted_ids = set()

    inserted = workflow._insert_fallback_paper_figures(doc, [asset], inserted_ids, max_figures=1)

    assert inserted == 0
    assert inserted_ids == set()
    assert not any("参考文献图像摘录" in paragraph.text for paragraph in doc.paragraphs)


def test_global_figure_relevance_filter_rejects_unrelated_paper_metadata():
    unrelated = _asset(30, caption="Fig. 1 Conference welcome message")
    unrelated.source_title = "Message from the General and Program Chairs"
    relevant = _asset(31, caption="Fig. 2 Thermal runaway of epoxy resin insulation")
    relevant.source_title = "Thermal runaway and electrical failure of epoxy resin insulation"
    context = "高频 绝缘 环氧 树脂 热失控 thermal runaway epoxy resin insulation"

    assert figure_asset_is_relevant(relevant, context) is True
    assert figure_asset_is_relevant(unrelated, context) is False


def test_project_cache_dir_is_stable_per_project_and_isolated_between_topics():
    workflow = AcademicGOUWorkflow.__new__(AcademicGOUWorkflow)
    workflow.output_dir = Path("tests/outputs/test_project_cache_dir")
    workflow._active_project_dir = None

    first = workflow._set_active_project_dir("固态变压器绝缘", "项目A")
    same = workflow._set_active_project_dir("不同主题", "项目A")
    other = workflow._set_active_project_dir("固态变压器绝缘", "项目B")

    assert first == same
    assert first != other
    assert first.parent.name == "project_cache"


def test_outline_report_title_is_not_numbered_as_first_chapter():
    workflow = AcademicGOUWorkflow.__new__(AcademicGOUWorkflow)
    outline = (
        "# 固态变压器绝缘封装与绝缘材料改进研究：现状、缺陷与技术路线\n"
        "1. 高频多应力耦合下绝缘系统的失效现状与物理机制\n"
        "### 写作提示\n"
        "> 提示内容\n"
        "1.1 高频PWM激励下的局部放电行为演变与磁场效应\n"
        "1.2 功率模块封装绝缘在方波脉冲下的高温局部放电特性\n"
    )

    headings = workflow._extract_headings_with_levels(outline)
    numbered = workflow._number_headings(headings)

    assert numbered[0][2] == "1 高频多应力耦合下绝缘系统的失效现状与物理机制"
    assert numbered[1][2] == "1.1 高频PWM激励下的局部放电行为演变与磁场效应"


def test_inserter_converts_pdf_extracted_adobe_jpeg_for_docx():
    image_path = Path("tests/paper_figures/fig_61865771d3.jpeg")
    if not image_path.exists():
        return
    asset = _asset(39, caption="Fig. 1 Adobe JPEG fixture")
    asset.image_path = str(image_path)
    doc = Document()

    inserted = insert_paper_figure_into_docx(doc, asset)

    assert inserted is True
    assert Path("tests/paper_figures/_docx_converted/fig_61865771d3.png").exists()
    assert any("来源：参考文献[39]" in paragraph.text for paragraph in doc.paragraphs)


def test_remaining_slots_respect_unlimited_and_zero_limits():
    workflow = AcademicGOUWorkflow.__new__(AcademicGOUWorkflow)
    workflow.max_inserted_paper_figures = None
    assert workflow._remaining_paper_figure_slots({"a", "b"}) is None

    workflow.max_inserted_paper_figures = 0
    assert workflow._remaining_paper_figure_slots(set()) == 0

    workflow.max_inserted_paper_figures = 3
    assert workflow._remaining_paper_figure_slots({"a"}) == 2


def test_minimal_test_mode_exports_docx_without_model_setup():
    output_dir = Path("tests/outputs/test_minimal_mode")
    output_dir.mkdir(parents=True, exist_ok=True)
    workflow = AcademicGOUWorkflow(
        output_dir=output_dir,
        minimal_test_mode=True,
        max_inserted_paper_figures=1,
    )

    state = workflow.run("最小化测试主题", "测试所有功能", report_name="minimal_mode")

    assert state.final_docx_path is not None
    assert state.final_docx_path.exists()
    assert state.figure_assets
    assert state.reference_list_text
