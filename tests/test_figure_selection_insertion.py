from pathlib import Path

from docx import Document

from academicgou.chart_utils import insert_comparison_table
from academicgou.data_detector import TableData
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


def test_chinese_document_title_does_not_shift_outline_numbering():
    workflow = AcademicGOUWorkflow.__new__(AcademicGOUWorkflow)
    outline = (
        "# 固态变压器绝缘封装与材料改进研究：现状、缺陷与技术路线\n"
        "1. 高频多应力耦合下绝缘系统的失效现状与物理机制\n"
        "1.1 高频PWM激励下的局部放电行为演变\n"
        "2. 封装材料与工艺优化路径\n"
    )

    headings = workflow._extract_headings_with_levels(outline)
    numbered = workflow._number_headings(headings)

    assert numbered[0][2] == "1 高频多应力耦合下绝缘系统的失效现状与物理机制"
    assert numbered[1][2] == "1.1 高频PWM激励下的局部放电行为演变"
    assert numbered[2][2] == "2 封装材料与工艺优化路径"


def test_single_l1_outline_is_not_truncated_at_four_subsections():
    workflow = AcademicGOUWorkflow.__new__(AcademicGOUWorkflow)
    heading_items = [("研究背景与核心挑战", 1)]
    for idx in range(1, 7):
        heading_items.append((f"二级标题{idx}", 2))
        heading_items.append((f"三级标题{idx}", 3))
    depth_cfg = {
        "max_total_headings": 60,
        "max_level2_per_l1": 4,
        "max_level3_per_l2": 3,
    }

    limited = workflow._apply_depth_limits(heading_items, depth_cfg)
    numbered = workflow._number_headings(limited)

    assert len(limited) == len(heading_items)
    assert numbered[-2][2].startswith("1.6 ")
    assert numbered[-1][2].startswith("1.6.1 ")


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


def test_docx_figures_and_tables_use_global_academic_numbering():
    image_path = Path("examples/opendraft.png")
    asset = _asset(39, caption="Fig. 1 Adobe JPEG fixture")
    asset.image_path = str(image_path)
    doc = Document()

    insert_comparison_table(
        doc,
        TableData(title="材料性能对比", headers=["对象", "数值"], rows=[["A", "1"], ["B", "2"]]),
    )
    inserted = insert_paper_figure_into_docx(doc, asset)

    assert inserted is True
    texts = [paragraph.text for paragraph in doc.paragraphs]
    assert any(text.startswith("表 1 材料性能对比") for text in texts)
    assert any(text.startswith("图 1 Fig. 1 Adobe JPEG fixture") for text in texts)
    assert not any(text.startswith("表：") or text.startswith("图：") for text in texts)


def test_remaining_slots_respect_unlimited_and_zero_limits():
    workflow = AcademicGOUWorkflow.__new__(AcademicGOUWorkflow)
    workflow.max_inserted_paper_figures = None
    assert workflow._remaining_paper_figure_slots({"a", "b"}) is None

    workflow.max_inserted_paper_figures = 0
    assert workflow._remaining_paper_figure_slots(set()) == 0

    workflow.max_inserted_paper_figures = 3
    assert workflow._remaining_paper_figure_slots({"a"}) == 2


def test_unset_figure_download_limit_means_unlimited_without_env(monkeypatch):
    workflow = AcademicGOUWorkflow.__new__(AcademicGOUWorkflow)
    workflow.max_figure_pdfs = None
    monkeypatch.delenv("ACADEMICGOU_MAX_FIGURE_PDFS", raising=False)

    assert workflow._resolve_limit(workflow.max_figure_pdfs, "ACADEMICGOU_MAX_FIGURE_PDFS", 3) is None


def test_section_prompt_uses_global_reference_indexes():
    workflow = AcademicGOUWorkflow.__new__(AcademicGOUWorkflow)
    workflow.language = "zh"
    captured = {}

    class State:
        user_topic = "测试主题"
        abstract_draft = "摘要"
        prompt_overrides = {}

    def fake_gen(prompt, phase="report"):
        captured["prompt"] = prompt
        return "正文[12, 15]"

    workflow._gen = fake_gen
    text = workflow._generate_single_section(
        State(),
        section_idx=1,
        total_sections=1,
        heading="章节",
        level=1,
        numbered_heading="1 章节",
        section_refs=[
            {
                "ref_index": "12",
                "title": "A",
                "year": "2024",
                "authors": "Author",
                "doi": "",
                "url": "",
            }
        ],
        min_section_chars=100,
        reference_block="",
    )

    assert "[12] A" in captured["prompt"]
    assert "Do not renumber references locally" in captured["prompt"]
    assert text == "正文[12, 15]"


def test_superscript_citations_handle_lists_and_ranges():
    workflow = AcademicGOUWorkflow.__new__(AcademicGOUWorkflow)
    doc = Document()

    workflow._add_text_with_superscript_citations(doc, "复合引用[12, 15]和范围引用[20-22]。")

    superscript_texts = [run.text for p in doc.paragraphs for run in p.runs if run.font.superscript]
    assert superscript_texts == ["[12, 15]", "[20-22]"]


def test_actual_chinese_document_title_is_dropped_before_numbering():
    workflow = AcademicGOUWorkflow.__new__(AcademicGOUWorkflow)
    outline = (
        "# 固态变压器绝缘封装材料改进研究：现状、缺陷与技术路线\n"
        "1. 高频多应力耦合下绝缘系统的失效现状与物理机制\n"
        "1.1 高频PWM激励下的局部放电行为演变\n"
    )

    numbered = workflow._number_headings(workflow._extract_headings_with_levels(outline))

    assert numbered[0][2] == "1 高频多应力耦合下绝缘系统的失效现状与物理机制"
    assert numbered[1][2] == "1.1 高频PWM激励下的局部放电行为演变"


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
