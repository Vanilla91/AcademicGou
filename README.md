# AcademicGOU

AcademicGOU 是一个面向中文学术写作的本地桌面工作流工具。项目可以根据用户输入的研究主题、兴趣点、模板要求和参考材料，辅助生成学术综述、研究报告、博士论文式章节草稿、项目申报书等中文学术文本，并导出为 DOCX 文档。

当前版本定位为 `1.0.0` 稳定公开版，重点保证 GUI 可启动、多模型后端可配置、outline 可预览确认、正文可按章节和小标题逐步生成、引文来源可追溯。

## 功能特性

- 本地桌面 GUI：运行 `python launch_gui.py` 即可启动。
- 多模型后端：支持 DeepSeek、OpenAI-compatible、Claude、Gemini、Kimi，并保留本地模型扩展空间。
- 真实文献检索：基于 OpenAlex、Semantic Scholar、Crossref 等公开学术索引检索，降低编造引用风险。
- Outline 预览确认：正文生成前可人工审阅、编辑并确认大纲。
- 逐章逐节生成：按确认后的 Level 1 / Level 2 / Level 3 或 `1 / 1.1 / 1.1.1` 结构生成，避免一次性生成超长文本失败。
- DOCX 导出：包含封面、摘要、关键词、正文、参考文献、研究框架和必要图表。
- 图表质量门槛：仅在横纵轴和类别含义明确时生成图表，否则退回为数据分析表。
- 论文图片引用：可从开放获取 PDF 或用户授权 PDF 中提取图片，并记录 DOI、URL、页码、标题和本地路径。
- 可诊断日志：GUI 日志和控制台会输出真实异常信息，方便定位问题。

## 安装

建议使用 Python 3.11 的虚拟环境。

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

也可以按包方式安装：

```bash
pip install .
```

Linux 环境如果缺少 `tkinter`，请安装系统包：

```bash
sudo apt install python3-tk
```

## 快速启动

```bash
python launch_gui.py
```

安装为包后也可以使用：

```bash
academicgou-gui
```

## 模型配置

GUI 中可以直接选择 provider、model 并填写 API Key。也可以复制 `.env.example` 为 `.env`，用环境变量配置：

```bash
AI_PROVIDER=deepseek
DEEPSEEK_API_KEY=your-key
DEEPSEEK_MODEL=deepseek-v4-flash
DEEPSEEK_BASE_URL=https://api.deepseek.com
```

常用后端变量：

- `OPENAI_API_KEY` / `OPENAI_MODEL`
- `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL`
- `GOOGLE_API_KEY` / `GEMINI_MODEL`
- `KIMI_API_KEY` / `KIMI_MODEL`

如果 Anaconda 或系统环境中的 `SSL_CERT_FILE` 指向失效证书文件，程序会自动回退到 `certifi` 证书包，避免 OpenAI-compatible 客户端初始化失败。

## 推荐流程

1. 输入研究主题和兴趣点。
2. 选择模型 provider、model，并填写 API Key。
3. 可选：上传 `.docx`、`.txt`、`.md` 参考材料。
4. 设置文献年份范围、检索数量、输出目录和报告名称。
5. 运行 AcademicGOU 主流程，等待文献检索与摘要生成。
6. 在 outline 预览窗口中审阅、编辑并确认大纲。
7. 系统按确认后的章节结构逐节生成正文。
8. 导出 DOCX，并人工复核事实、引文、图表和格式。

## 大纲规则

AcademicGOU 将大纲层级视为硬性生成约束：

- `Level 1 标题`、`Level 2 标题`、`Level 3 标题` 会被识别为对应层级。
- `1`、`1.1`、`1.1.1` 会保留层级关系。
- 每个 Level 2 和 Level 3 小标题都会进入独立生成单元。
- 写作提示只用于指导生成，不应进入最终标题。
- 若无法解析出小标题，GUI 日志会显示结构统计或真实异常，不会静默降级为只生成一级标题。

## 输出与缓存

默认输出目录为：

```text
tests/outputs/academicgou
```

每次任务会创建项目缓存目录，用于保存检索结果、图片来源、生成过程材料和最终 DOCX。公开仓库中不应提交真实 API Key、未授权论文全文或包含敏感信息的生成缓存。

## 引文与合规

- 默认使用公开合法学术索引，不内置绕过版权或付费墙能力。
- 引文必须来自可追溯文献，不应编造 DOI、作者、题名或来源。
- 论文图片仅从开放获取 PDF 或用户授权 PDF 中提取，用户需在发布前确认复用权利。
- 生成内容必须由用户最终审阅，尤其是事实、引文、数据表、图表和政策法规表述。

## 目录说明

```text
academicgou/       GUI 工作流使用的核心模块
engine/            OpenDraft 衍生的研究、引文、生成和导出引擎
docs/              架构、流水线和维护文档
examples/          示例材料
npm/               历史 npx 包装入口说明
tests/             测试与输出检查脚本
launch_gui.py      桌面 GUI 入口
```

## 开发与验证

安装开发依赖后，可以运行测试：

```bash
python -m pytest
```

文档或轻量修改后，至少运行一个验证命令，例如：

```bash
python -m pytest tests/test_citation_styles.py
```

## 开源说明

本项目基于 OpenDraft 思路进行二次开发，加入 AcademicGOU GUI、中文学术生成约束、逐级大纲生成、研究框架矩阵、图表质量门槛和多后端配置。公开发布时请保留必要的上游致谢、许可证和安全说明。

## 许可证

本项目使用 MIT License。详见 `LICENSE`。
