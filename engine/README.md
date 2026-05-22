# AcademicGOU Engine

`engine/` 是 AcademicGOU 的研究、引文、生成和导出引擎。该目录保留了 OpenDraft 管线的主体能力，并被根目录的 `launch_gui.py` 和 `academicgou/` 工作流调用。

## 主要职责

- 检索和整理学术文献。
- 管理 citation database，执行去重、补全和质量过滤。
- 运行结构化写作管线：Research -> Structure -> Citations -> Compose -> Validate -> Compile。
- 导出 Markdown、PDF、DOCX 等结果。
- 为 GUI 工作流提供模型配置、agent runner 和文献工具。

## 目录结构

```text
engine/
  draft_generator.py        主生成管线编排器
  config.py                 provider、model、API key、限流与运行配置
  phases/                   分阶段生成流程
  utils/                    引文、导出、PDF、checkpoint 等工具
  prompts/                  研究、结构、写作、校验和润色提示词
  concurrency/              并发配置
  opendraft/                历史 CLI 兼容模块
```

## 从根目录运行

推荐从仓库根目录启动 GUI：

```bash
python launch_gui.py
```

直接调用引擎管线时，可在仓库根目录运行：

```bash
python engine/draft_generator.py --topic "你的研究主题" --level master
```

具体可用参数以 `engine/draft_generator.py` 中的 CLI 定义为准。公开发布前请优先保证根目录 GUI 路径可用。

## 环境变量

至少配置一个模型后端 API Key。常用变量如下：

```bash
AI_PROVIDER=deepseek
DEEPSEEK_API_KEY=your-key
OPENAI_API_KEY=your-key
ANTHROPIC_API_KEY=your-key
GOOGLE_API_KEY=your-key
KIMI_API_KEY=your-key
```

可选并发和检索变量：

```bash
SCOUT_PARALLEL_WORKERS=32
PROXY_LIST=http://127.0.0.1:7890
```

## 引文约束

引擎的 citation 管线要求写作 agent 只引用 citation database 中存在的文献 ID，不应从模型记忆中补写文献。修改引文相关逻辑时，请同时检查去重、质量过滤、引用格式化和最终参考文献导出。

## 验证

在仓库根目录运行：

```bash
python -m pytest tests/test_citation_styles.py
```
