# AcademicGOU npm Wrapper

`npm/` 是历史 npx 包装入口目录，来源于 OpenDraft 的命令行分发方案。当前 AcademicGOU 公开版的主入口是仓库根目录的 Python GUI：

```bash
python launch_gui.py
```

## 当前状态

- 根包名为 `academicgou`，Python 入口为 `academicgou-gui`。
- `npm/` 目录不再作为主要发布入口维护。
- 如果后续需要恢复 `npx academicgou`，请先同步包名、仓库地址、CLI 参数和 Python 安装流程。

## 推荐使用方式

从仓库根目录安装并运行：

```bash
pip install -r requirements.txt
python launch_gui.py
```

或：

```bash
pip install .
academicgou-gui
```

## 发布前检查

如果要公开发布 npm 包装器，请确认：

- 不再指向旧 OpenDraft 包名、网站或 issue 地址。
- Node 入口会安装或调用本仓库的 `academicgou` Python 包。
- README、`package.json`、许可证和仓库 URL 与根目录保持一致。
- CLI 参数兼容现有 Python 工作流，不破坏 GUI 使用路径。
