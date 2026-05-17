# AcademicGOU 1.0

AcademicGOU 是一个面向中文学术写作的本地桌面工作流工具，可根据用户输入的研究主题、兴趣点、参考文档和大纲，生成学术综述、研究报告、博士论文式章节草稿和项目研究框架，并导出为 DOCX。

当前版本定位为 **稳定 1.0 版本**，重点保证 GUI 可启动、DeepSeek/OpenAI-compatible 后端可用、outline 确认后按小标题逐级生成、引用可追溯、图表与研究框架可落地到 Word 文档。

## 核心能力

- 桌面 GUI：运行 `python launch_gui.py` 启动。
- 多后端模型：支持 DeepSeek、OpenAI、Claude、Gemini、Kimi，并保留本地/兼容模型扩展空间。
- 真实文献检索：基于 OpenAlex、Semantic Scholar、Crossref 等公开学术索引检索，避免编造引用。
- Outline 预览确认：生成正文前可人工审阅和编辑大纲。
- 逐级小标题生成：严格按确认后的 Level 1 / Level 2 / Level 3 或 `1 / 1.1 / 1.1.1` 结构逐节生成，不将小标题合并吞掉。
- 逐章/逐节生成：避免一次性生成超长文本导致失败。
- DOCX 导出：包含封面、摘要、关键词、正文、参考文献、研究框架和必要图表/数据表。
- 图表质量门槛：仅在横纵轴和类别有明确语义时生成图；否则退回为数据分析表，避免无意义“采样点/系列1”图。
- 研究框架：按“大课题-小课题-核心任务-关键方法-预期产出”矩阵呈现项目整体结构。
- 异常可诊断：GUI 日志和控制台输出完整 traceback，便于定位真实错误。

## 安装

建议使用 Python 3.10+ 的虚拟环境。

```bash
pip install -r requirements.txt
```

也可以按包方式安装：

```bash
pip install .
```

`tkinter` 通常随 Python 自带；如果 Linux 环境缺失，请安装系统包，例如：

```bash
sudo apt install python3-tk
```

## 运行 GUI

```bash
python launch_gui.py
```

也可在安装后使用：

```bash
academicgou-gui
```

## API 配置

GUI 中可直接选择 provider、model，并填写 API Key。也可以使用环境变量：

```bash
AI_PROVIDER=deepseek
DEEPSEEK_API_KEY=your_key
DEEPSEEK_MODEL=deepseek-v4-flash
DEEPSEEK_BASE_URL=https://api.deepseek.com
```

其他后端常用变量：

- `OPENAI_API_KEY` / `OPENAI_MODEL`
- `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL`
- `GOOGLE_API_KEY` / `GEMINI_MODEL`
- `KIMI_API_KEY` / `KIMI_MODEL`

如果 Anaconda 或系统环境中 `SSL_CERT_FILE` 指向失效证书文件，程序会自动回退到 `certifi` 证书包，避免 OpenAI-compatible 客户端初始化失败。

## 推荐工作流

1. 输入研究主题和兴趣点。
2. 选择模型 provider、model，填写 API Key。
3. 可选：上传 `.docx` / `.txt` / `.md` 参考材料。
4. 运行主流程，等待主流文献检索与摘要生成。
5. 在 outline 预览窗口中审阅并确认大纲。
6. 系统按确认后的大纲逐级生成正文。
7. 最终导出 DOCX。

## 大纲硬性规则

AcademicGOU 1.0 将大纲层级视为硬性结构约束：

- `Level 1 标题`、`Level 2 标题`、`Level 3 标题` 必须被识别为对应层级。
- `1`、`1.1`、`1.1.1` 必须保留层级关系。
- 每一个 Level 2 和 Level 3 小标题都必须进入独立生成单元。
- 写作提示只用于指导生成，不得进入最终标题。
- 若无法解析出小标题，GUI 日志会显示结构统计或真实异常，不静默降级为只生成一级标题。

## 依赖说明

主要运行依赖记录在 `requirements.txt` 和 `pyproject.toml` 中：

- LLM SDK：`openai`、`anthropic`、`google-genai`
- 文档导出：`python-docx`、`markdown`、`weasyprint`
- 文献检索和网络：`requests`、`beautifulsoup4`、`lxml`
- 图表：`matplotlib`、`numpy`
- 结构化校验：`pydantic`
- 稳定性：`tenacity`、`psutil`、`certifi`

## 合规与引用

- 默认使用公开合法学术索引，不内置绕过版权或付费墙能力。
- 生成内容需由用户最终审阅，尤其是事实、引用、数据表和图表。
- 引文必须来自可追溯文献，不应编造 DOI、作者或标题。
- 上传参考材料前，请确认你有权在本地研究流程中使用该材料。

## 发布状态

当前版本：`1.0.0`

发布目标：

- GUI 稳定启动和生成。
- DeepSeek 默认链路可用。
- 大纲确认后逐级生成。
- DOCX 可导出。
- 真实错误可通过 GUI 日志和控制台 traceback 定位。

## 开源说明

本项目基于 OpenDraft 思路进行二次开发，加入 AcademicGOU GUI 工作流、中文学术生成约束、逐级大纲生成、研究框架矩阵、图表质量门槛和多后端配置。公开发布时请保留必要的上游致谢、许可证和安全说明。
## Paper Figure References

- The report workflow can extract figures from open-access PDFs or user-authorized PDFs and stores provenance in `figure_registry.json`.
- Each inserted figure keeps its source reference index, DOI or URL, page number, caption, and local image path.
- The default DeepSeek path selects figures from text metadata such as captions, paper titles, references, and section text. It does not require multimodal image understanding.
- The workflow does not bypass paywalls and does not integrate Sci-Hub. Users must verify reuse rights before publishing extracted figures.
- Optional controls: `ACADEMICGOU_ENABLE_PAPER_FIGURES=false`, `ACADEMICGOU_MAX_FIGURE_PDFS=3`, `ACADEMICGOU_MAX_FIGURES_PER_PDF=3`.
