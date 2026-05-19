\# OpenDraft Agent Rules



\## Always

\- 不得删除现有功能。

\- 修改应尽量最小化，优先解决用户当前明确提出的问题。

\- 修改后运行与本次改动最相关的最小验证命令；若环境缺依赖，只说明原因，不主动大范围修环境。

\- 引文相关功能不得生成伪造文献。



\## Only when relevant

\- 涉及 CLI 入口时，必须保持原有 CLI 参数兼容。

\- 涉及模型调用时，保留 Gemini / DeepSeek / 本地模型的后端扩展接口，不得写死单一供应商。

\- 涉及 outline 解析、逐章生成、DOCX 导出时，必须保留 Level 1/2/3 层级，不得吞并小标题。

\- 涉及博士论文生成时，优先正式中文学术风格。



\## Current roadmap, not automatic tasks

\- full\_thesis / literature\_review 模式

\- outline 预览确认

\- 模板选择

\- citation quality gate

\- 逐章生成

