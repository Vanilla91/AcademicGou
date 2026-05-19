#!/usr/bin/env python3
"""AcademicGOU GUI: 选题 -> 主流研究简报 -> 摘要 -> 摘要驱动报告 -> DOCX导出。"""

import os
import threading
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext, filedialog
from pathlib import Path
import queue
import sys
import logging
import re
import traceback
from contextlib import redirect_stdout, redirect_stderr
import json
from typing import Optional
from docx import Document

from engine.config import reset_config, get_provider_models
from academicgou import AcademicGOUWorkflow

DOGE_ICON_32_B64 = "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"
DOGE_BADGE_72_B64 = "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"



class _FilteredStderr:
    """过滤已知无害的 libpng iCCP 警告，避免污染终端日志。"""

    def __init__(self, original):
        self.original = original
        self._buffer = ""

    def write(self, data: str) -> int:
        if not data:
            return 0
        self._buffer += data
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            if "libpng warning: iCCP: known incorrect sRGB profile" in line:
                continue
            self.original.write(line + "\n")
        return len(data)

    def flush(self) -> None:
        if self._buffer:
            if "libpng warning: iCCP: known incorrect sRGB profile" not in self._buffer:
                self.original.write(self._buffer)
            self._buffer = ""
        self.original.flush()


# 安装 stderr 过滤器（仅移除指定 libpng 警告）
sys.stderr = _FilteredStderr(sys.stderr)


class ReviewBridge:
    def __init__(self, root: tk.Tk):
        self.root = root
        self._event = threading.Event()
        self._result = ""

    def review(self, title: str, content: str) -> str:
        self._event.clear()
        self.root.after(0, lambda: self._open(title, content))
        self._event.wait()
        return self._result

    def _open(self, title: str, content: str) -> None:
        win = tk.Toplevel(self.root)
        win.title(title)
        win.geometry("1100x760")

        ttk.Label(win, text=title).pack(anchor="w", padx=10, pady=8)
        txt = scrolledtext.ScrolledText(win, wrap=tk.WORD, font=("Consolas", 11))
        txt.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)
        txt.insert("1.0", content)

        frm = ttk.Frame(win)
        frm.pack(fill=tk.X, padx=10, pady=10)

        def confirm() -> None:
            value = txt.get("1.0", tk.END).strip()
            if not value:
                messagebox.showwarning("提示", "内容不能为空")
                return
            self._result = value
            win.destroy()
            self._event.set()

        ttk.Button(frm, text="确认并继续", command=confirm).pack(side=tk.RIGHT)
        win.transient(self.root)
        win.grab_set()


class AcademicGOUGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("AcademicGOU 🐶")
        self.root.geometry("1100x820")
        self._doge_icon, self._doge_badge = self._load_doge_images()
        self.root.iconphoto(True, self._doge_icon)

        self.provider_var = tk.StringVar(value="deepseek")
        self.model_var = tk.StringVar(value="deepseek-v4-flash")
        self.api_key_var = tk.StringVar()
        self.deepseek_disable_thinking_var = tk.BooleanVar(value=True)
        self.deepseek_toggle_btn: Optional[ttk.Button] = None
        self.auto_charts_toggle_btn: Optional[ttk.Button] = None
        self.paper_figures_toggle_btn: Optional[ttk.Button] = None
        self.provider_api_keys: dict[str, str] = {}
        self._active_provider = "deepseek"
        self.topic_var = tk.StringVar(value="固态变压器绝缘封装和绝缘材料提升")
        self.interest_var = tk.StringVar(
            value="当前主要的绝缘封装技术，存在缺陷及已有的故障报告，当前的绝缘材料热、磁寿命问题与提升技术路线"
        )
        self.lang_var = tk.StringVar(value="zh")
        self.depth_var = tk.StringVar(value="deep")
        self.year_range_var = tk.StringVar(value="2021-2025")
        self.mainstream_rows_var = tk.StringVar(value="30")
        self.focus_rows_var = tk.StringVar(value="15")
        self.enable_domain_focus_var = tk.BooleanVar(value=True)
        self.focus_domain_var = tk.StringVar(value="电气绝缘领域")
        self.output_dir_var = tk.StringVar(value=str(Path("tests/outputs/academicgou").resolve()))
        self.report_name_var = tk.StringVar(value="")
        self.save_api_var = tk.BooleanVar(value=False)
        self.reference_file_var = tk.StringVar(value="")
        self.enable_page_limit_var = tk.BooleanVar(value=False)
        self.page_limit_var = tk.StringVar(value="")
        self.enable_concurrency_var = tk.BooleanVar(value=True)
        self.search_concurrency_var = tk.StringVar(value="5")
        self.generation_concurrency_var = tk.StringVar(value="5")
        self.enable_auto_charts_var = tk.BooleanVar(value=True)
        self.enable_paper_figures_var = tk.BooleanVar(value=True)
        self.max_figure_pdfs_var = tk.StringVar(value="3")
        self.max_figures_per_pdf_var = tk.StringVar(value="3")
        self.max_inserted_figures_var = tk.StringVar(value="2")
        self.minimal_test_mode_var = tk.BooleanVar(value=False)
        self.reference_text: str = ""

        self.status_var = tk.StringVar(value="就绪")
        self.stage_var = tk.StringVar(value="阶段：未开始")
        self.log_queue: "queue.Queue[str]" = queue.Queue()
        self.stop_event = threading.Event()
        self.worker_thread: Optional[threading.Thread] = None
        self.start_btn: Optional[ttk.Button] = None
        self.stop_btn: Optional[ttk.Button] = None
        self.figure_option_widgets: list[tk.Widget] = []

        self.global_temp_var = tk.StringVar(value="0.55")
        self.temp_translate_var = tk.StringVar(value="0.10")
        self.temp_search_var = tk.StringVar(value="0.20")
        self.temp_brief_var = tk.StringVar(value="0.45")
        self.temp_abstract_var = tk.StringVar(value="0.55")
        self.temp_outline_var = tk.StringVar(value="0.35")
        self.temp_report_var = tk.StringVar(value="0.65")

        self.prompt_brief = tk.StringVar()
        self.prompt_abstract = tk.StringVar()
        self.prompt_outline = tk.StringVar()
        self.prompt_report = tk.StringVar()

        self._provider_models = get_provider_models()
        self._build()
        self._update_model()
        self._load_memory()
        self._refresh_feature_toggle_buttons()
        self._refresh_figure_options_visibility()
        self._active_provider = self.provider_var.get().strip() or "deepseek"
        self.api_key_var.set(self.provider_api_keys.get(self._active_provider, self.api_key_var.get()))
        self._update_model()
        self.root.after(100, self._flush_logs)

    def _build(self) -> None:
        frm = ttk.Frame(self.root, padding=12)
        frm.pack(fill=tk.BOTH, expand=True)

        banner = ttk.Frame(frm)
        banner.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(banner, image=self._doge_badge).pack(side=tk.LEFT)
        ttk.Label(banner, text="DOGE 模式已启用", font=("Arial", 12, "bold")).pack(side=tk.LEFT, padx=8)

        top = ttk.Frame(frm)
        top.pack(fill=tk.X)

        ttk.Label(top, text="Provider", width=10).grid(row=0, column=0, sticky="w")
        provider_combo = ttk.Combobox(top, textvariable=self.provider_var, state="readonly", values=["deepseek", "openai", "claude", "gemini", "kimi"])
        provider_combo.grid(row=0, column=1, sticky="ew", padx=4)
        provider_combo.bind("<<ComboboxSelected>>", self._on_provider_change)

        ttk.Label(top, text="Model", width=10).grid(row=0, column=2, sticky="w")
        self.model_combo = ttk.Combobox(top, textvariable=self.model_var, state="readonly")
        self.model_combo.grid(row=0, column=3, sticky="ew", padx=4)

        ttk.Label(top, text="API Key", width=10).grid(row=1, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.api_key_var, show="*").grid(row=1, column=1, columnspan=3, sticky="ew", padx=4)
        ttk.Label(top, text="研究主题", width=10).grid(row=2, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.topic_var).grid(row=2, column=1, columnspan=3, sticky="ew", padx=4)

        ttk.Label(top, text="兴趣点", width=10).grid(row=3, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.interest_var).grid(row=3, column=1, columnspan=3, sticky="ew", padx=4)

        ttk.Label(top, text="输出语言", width=10).grid(row=4, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.lang_var).grid(row=4, column=1, sticky="ew", padx=4)
        ttk.Label(top, text="研究深度", width=10).grid(row=4, column=2, sticky="w")
        ttk.Combobox(top, textvariable=self.depth_var, values=["deep"], state="readonly").grid(row=4, column=3, sticky="ew", padx=4)
        ttk.Button(top, text="?", width=2, command=self._show_depth_help).grid(row=4, column=4, sticky="w", padx=(2,0))

        ttk.Label(top, text="是否开启领域专注模式", width=18).grid(row=5, column=0, sticky="w")
        ttk.Checkbutton(top, variable=self.enable_domain_focus_var).grid(row=5, column=1, sticky="w")
        ttk.Label(top, text="专注领域", width=10).grid(row=5, column=2, sticky="w")
        ttk.Entry(top, textvariable=self.focus_domain_var).grid(row=5, column=3, sticky="ew", padx=4)

        ttk.Label(top, text="输出目录", width=10).grid(row=6, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.output_dir_var).grid(row=6, column=1, columnspan=2, sticky="ew", padx=4)
        ttk.Checkbutton(top, text="保存API到本地记忆", variable=self.save_api_var).grid(row=6, column=3, sticky="w", padx=4)

        ttk.Label(top, text="报告名称", width=10).grid(row=7, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.report_name_var).grid(row=7, column=1, columnspan=3, sticky="ew", padx=4)

        ttk.Label(top, text="参考报告", width=10).grid(row=8, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.reference_file_var).grid(row=8, column=1, columnspan=2, sticky="ew", padx=4)
        ttk.Button(top, text="上传文件", command=self._pick_reference_file).grid(row=8, column=3, sticky="ew", padx=4)

        ttk.Label(top, text="文献年份范围", width=10).grid(row=9, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.year_range_var).grid(row=9, column=1, sticky="ew", padx=4)
        ttk.Label(top, text="首轮数量", width=10).grid(row=9, column=2, sticky="w")
        ttk.Entry(top, textvariable=self.mainstream_rows_var).grid(row=9, column=3, sticky="ew", padx=4)

        ttk.Label(top, text="Focus数量", width=10).grid(row=10, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.focus_rows_var).grid(row=10, column=1, sticky="ew", padx=4)
        ttk.Label(top, text="启用页数限制", width=10).grid(row=10, column=2, sticky="w")
        ttk.Checkbutton(top, variable=self.enable_page_limit_var).grid(row=10, column=3, sticky="w")
        ttk.Label(top, text="页数上限(可空)", width=10).grid(row=11, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.page_limit_var).grid(row=11, column=1, sticky="ew", padx=4)

        ttk.Label(top, text="启用API并发", width=10).grid(row=12, column=0, sticky="w")
        ttk.Checkbutton(top, variable=self.enable_concurrency_var).grid(row=12, column=1, sticky="w")
        ttk.Label(top, text="检索并发数", width=10).grid(row=12, column=2, sticky="w")
        ttk.Entry(top, textvariable=self.search_concurrency_var, width=6).grid(row=12, column=3, sticky="w", padx=4)

        ttk.Label(top, text="生成并发数", width=10).grid(row=13, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.generation_concurrency_var, width=6).grid(row=13, column=1, sticky="w", padx=4)
        ttk.Checkbutton(top, text="最小化测试模式", variable=self.minimal_test_mode_var).grid(row=13, column=2, sticky="w", padx=4)

        ttk.Label(top, text="PDF下载数(x不限)", width=14).grid(row=14, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.max_figure_pdfs_var, width=8).grid(row=14, column=1, sticky="w", padx=4)
        ttk.Label(top, text="单PDF图数(x不限)", width=14).grid(row=14, column=2, sticky="w")
        ttk.Entry(top, textvariable=self.max_figures_per_pdf_var, width=8).grid(row=14, column=3, sticky="w", padx=4)

        ttk.Label(top, text="插入图数(x不限)", width=14).grid(row=15, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.max_inserted_figures_var, width=8).grid(row=15, column=1, sticky="w", padx=4)
        self.figure_option_widgets = top.grid_slaves(row=14) + top.grid_slaves(row=15)

        ttk.Label(top, text="全局温度", width=10).grid(row=16, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.global_temp_var).grid(row=16, column=1, sticky="ew", padx=4)
        ttk.Label(top, text="Translate/Search", width=12).grid(row=16, column=2, sticky="w")
        ttk.Entry(top, textvariable=self.temp_translate_var, width=8).grid(row=16, column=3, sticky="w", padx=2)

        ttk.Label(top, text="Brief/Abstract", width=12).grid(row=17, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.temp_brief_var).grid(row=17, column=1, sticky="ew", padx=4)
        ttk.Label(top, text="Outline", width=10).grid(row=17, column=2, sticky="w")
        ttk.Entry(top, textvariable=self.temp_outline_var).grid(row=17, column=3, sticky="ew", padx=4)

        ttk.Label(top, text="Search/Report", width=12).grid(row=18, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.temp_search_var).grid(row=18, column=1, sticky="ew", padx=4)
        ttk.Label(top, text="Report", width=10).grid(row=18, column=2, sticky="w")
        ttk.Entry(top, textvariable=self.temp_report_var).grid(row=18, column=3, sticky="ew", padx=4)
        self.auto_charts_toggle_btn = ttk.Button(top, command=self._toggle_auto_charts)
        self.auto_charts_toggle_btn.grid(row=19, column=0, sticky="w", padx=4, pady=(4, 0))
        self.paper_figures_toggle_btn = ttk.Button(top, command=self._toggle_paper_figures)
        self.paper_figures_toggle_btn.grid(row=19, column=1, sticky="w", padx=4, pady=(4, 0))
        self.deepseek_toggle_btn = ttk.Button(top, command=self._toggle_deepseek_thinking)
        self.deepseek_toggle_btn.grid(row=19, column=2, columnspan=2, sticky="w", padx=4, pady=(4, 0))
        self._refresh_feature_toggle_buttons()
        self._refresh_deepseek_toggle_button()

        for i in range(4):
            top.columnconfigure(i, weight=1)
        top.columnconfigure(4, weight=0)

        ttk.Label(frm, text="Agent提示词覆盖（可选）").pack(anchor="w", pady=(10, 4))
        pfrm = ttk.Frame(frm)
        pfrm.pack(fill=tk.X)
        ttk.Label(pfrm, text="brief_prompt").grid(row=0, column=0, sticky="w")
        ttk.Entry(pfrm, textvariable=self.prompt_brief).grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Label(pfrm, text="abstract_prompt").grid(row=1, column=0, sticky="w")
        ttk.Entry(pfrm, textvariable=self.prompt_abstract).grid(row=1, column=1, sticky="ew", padx=4)
        ttk.Label(pfrm, text="outline_prompt").grid(row=2, column=0, sticky="w")
        ttk.Entry(pfrm, textvariable=self.prompt_outline).grid(row=2, column=1, sticky="ew", padx=4)
        ttk.Label(pfrm, text="report_prompt").grid(row=3, column=0, sticky="w")
        ttk.Entry(pfrm, textvariable=self.prompt_report).grid(row=3, column=1, sticky="ew", padx=4)
        pfrm.columnconfigure(1, weight=1)

        action = ttk.Frame(frm)
        action.pack(fill=tk.X, pady=10)
        self.start_btn = ttk.Button(action, text="开始 AcademicGOU 流程", command=self.start)
        self.start_btn.pack(side=tk.LEFT)
        self.stop_btn = ttk.Button(action, text="停止当前生成", command=self.stop_generation, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=(6, 0))
        ttk.Label(action, textvariable=self.stage_var).pack(side=tk.LEFT, padx=20)
        ttk.Label(action, textvariable=self.status_var).pack(side=tk.RIGHT)

        ttk.Label(frm, text="运行日志").pack(anchor="w", pady=(8, 4))
        self.log_text = scrolledtext.ScrolledText(frm, wrap=tk.WORD, height=20, state=tk.DISABLED)
        self.log_text.pack(fill=tk.BOTH, expand=True)

    def _on_provider_change(self, _event=None) -> None:
        self._remember_current_provider_key()
        self._active_provider = self.provider_var.get().strip() or self._active_provider
        self.api_key_var.set(self.provider_api_keys.get(self._active_provider, ""))
        self._update_model()
        self._refresh_deepseek_toggle_button()

    def _toggle_deepseek_thinking(self) -> None:
        if not hasattr(self, "deepseek_disable_thinking_var"):
            self.deepseek_disable_thinking_var = tk.BooleanVar(value=True)
        self.deepseek_disable_thinking_var.set(not self.deepseek_disable_thinking_var.get())
        self._refresh_deepseek_toggle_button()

    def _toggle_auto_charts(self) -> None:
        self.enable_auto_charts_var.set(not self.enable_auto_charts_var.get())
        self._refresh_feature_toggle_buttons()

    def _toggle_paper_figures(self) -> None:
        self.enable_paper_figures_var.set(not self.enable_paper_figures_var.get())
        self._refresh_feature_toggle_buttons()
        self._refresh_figure_options_visibility()

    def _refresh_feature_toggle_buttons(self) -> None:
        if self.auto_charts_toggle_btn:
            status = "ON" if self.enable_auto_charts_var.get() else "OFF"
            self.auto_charts_toggle_btn.configure(text=f"自动形成图表: {status}")
        if self.paper_figures_toggle_btn:
            status = "ON" if self.enable_paper_figures_var.get() else "OFF"
            self.paper_figures_toggle_btn.configure(text=f"自动引用图片: {status}")

    def _refresh_deepseek_toggle_button(self) -> None:
        if not self.deepseek_toggle_btn:
            return
        if not hasattr(self, "deepseek_disable_thinking_var"):
            self.deepseek_disable_thinking_var = tk.BooleanVar(value=True)
        provider = (self.provider_var.get() or "").strip().lower()
        disabled = self.deepseek_disable_thinking_var.get()
        status = "ON" if disabled else "OFF"
        self.deepseek_toggle_btn.configure(
            text=f"DeepSeek思考模式关闭: {status}",
            state=(tk.NORMAL if provider == "deepseek" else tk.DISABLED),
        )

    def _refresh_figure_options_visibility(self) -> None:
        widgets = getattr(self, "figure_option_widgets", [])
        if not widgets:
            return
        for widget in widgets:
            if self.enable_paper_figures_var.get():
                widget.grid()
            else:
                widget.grid_remove()

    def _remember_current_provider_key(self) -> None:
        provider = (self._active_provider or self.provider_var.get().strip() or "deepseek").strip()
        self.provider_api_keys[provider] = self.api_key_var.get().strip()

    def _update_model(self) -> None:
        provider = self.provider_var.get()
        models = self._provider_models.get(provider, [])
        self.model_combo.configure(values=models)
        if models and self.model_var.get() not in models:
            self.model_var.set(models[0])

    def _load_doge_images(self) -> tuple[tk.PhotoImage, tk.PhotoImage]:
        """从内置 base64 资源加载 DOGE 图标，失败时回退到内置绘制图标。"""
        try:
            return tk.PhotoImage(data=DOGE_ICON_32_B64), tk.PhotoImage(data=DOGE_BADGE_72_B64)
        except Exception:
            return self._create_doge_icon(32), self._create_doge_icon(72)

    def _create_doge_icon(self, size: int = 32) -> tk.PhotoImage:
        """创建彩色 DOGE 头像图标（用于窗口图标与GUI头部）。"""
        s = max(24, size)
        img = tk.PhotoImage(width=s, height=s)

        # 背景
        img.put("#f5f7fb", to=(0, 0, s, s))

        # 头部底色
        img.put("#d49a52", to=(int(s*0.12), int(s*0.15), int(s*0.88), int(s*0.92)))

        # 耳朵
        img.put("#b97a38", to=(int(s*0.14), int(s*0.04), int(s*0.34), int(s*0.30)))
        img.put("#b97a38", to=(int(s*0.66), int(s*0.04), int(s*0.86), int(s*0.30)))
        img.put("#f3c989", to=(int(s*0.18), int(s*0.10), int(s*0.30), int(s*0.24)))
        img.put("#f3c989", to=(int(s*0.70), int(s*0.10), int(s*0.82), int(s*0.24)))

        # 脸颊与口鼻白色区域
        img.put("#fff7e8", to=(int(s*0.26), int(s*0.33), int(s*0.74), int(s*0.85)))

        # 眼睛
        img.put("#2a2a2a", to=(int(s*0.34), int(s*0.42), int(s*0.42), int(s*0.50)))
        img.put("#2a2a2a", to=(int(s*0.58), int(s*0.42), int(s*0.66), int(s*0.50)))
        img.put("#ffffff", to=(int(s*0.36), int(s*0.44), int(s*0.38), int(s*0.46)))
        img.put("#ffffff", to=(int(s*0.60), int(s*0.44), int(s*0.62), int(s*0.46)))

        # 鼻子和嘴
        img.put("#2c1e16", to=(int(s*0.45), int(s*0.58), int(s*0.55), int(s*0.66)))
        img.put("#7b3f2a", to=(int(s*0.40), int(s*0.70), int(s*0.60), int(s*0.73)))

        # 腮红
        img.put("#f3a18d", to=(int(s*0.24), int(s*0.62), int(s*0.30), int(s*0.68)))
        img.put("#f3a18d", to=(int(s*0.70), int(s*0.62), int(s*0.76), int(s*0.68)))

        return img

    def _append_log(self, line: str) -> None:
        if not line.strip():
            return
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, line + "\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _flush_logs(self) -> None:
        try:
            while True:
                self._append_log(self.log_queue.get_nowait().rstrip("\n"))
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self._flush_logs)

    def _show_depth_help(self) -> None:
        messagebox.showinfo(
            "研究深度说明",
            "当前版本仅保留 deep 模式：\n"
            "检索更广、内容更细，耗时更长，适合正式报告。"
        )

    def _set_stage(self, idx: int, total: int, name: str) -> None:
        self.root.after(0, lambda: self.stage_var.set(f"阶段：{name}（{idx}/{total}）"))

    def _ask_continue_low_relevance(self, message: str) -> bool:
        if self.stop_event.is_set():
            return False
        result = {"val": False}
        evt = threading.Event()

        def _ask():
            result["val"] = messagebox.askyesno("文献相关度不足", message)
            evt.set()

        self.root.after(0, _ask)
        evt.wait()
        return bool(result["val"])

    def _ask_search_round_action(self, message: str) -> str:
        if self.stop_event.is_set():
            return "stop"
        result = {"val": "continue"}
        evt = threading.Event()

        def _ask():
            action = messagebox.askyesnocancel(
                "检索轮次提醒",
                f"{message}\n\n是：继续搜索\n否：跳过搜索进入下一步\n取消：停止本次生成",
            )
            if action is True:
                result["val"] = "continue"
            elif action is False:
                result["val"] = "skip"
            else:
                result["val"] = "stop"
            evt.set()

        self.root.after(0, _ask)
        evt.wait()
        return str(result["val"])

    def _pick_reference_file(self) -> None:
        path = filedialog.askopenfilename(
            title="选择已有研究报告",
            filetypes=[
                ("Documents", "*.docx *.txt *.md"),
                ("Word", "*.docx"),
                ("Text/Markdown", "*.txt *.md"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        self.reference_file_var.set(path)
        try:
            self.reference_text = self._read_reference_file(Path(path))
            self._append_log(f"已加载参考报告: {path}（{len(self.reference_text)} 字符）")
        except Exception as e:
            self.reference_text = ""
            self._append_log(f"⚠ 参考报告读取失败: {e}")

    def _read_reference_file(self, path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in {".txt", ".md"}:
            return path.read_text(encoding="utf-8", errors="ignore")
        if suffix == ".docx":
            doc = Document(str(path))
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        raise ValueError("暂不支持该文件类型，请上传 .docx / .txt / .md")

    def _apply_env(self) -> None:
        self._remember_current_provider_key()
        p = self.provider_var.get().strip()
        k = self.api_key_var.get().strip()
        m = self.model_var.get().strip()
        os.environ["AI_PROVIDER"] = p
        if p == "deepseek":
            os.environ["DEEPSEEK_API_KEY"] = k
            os.environ["DEEPSEEK_MODEL"] = m
            os.environ["DEEPSEEK_BASE_URL"] = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip() or "https://api.deepseek.com"
            os.environ["DEEPSEEK_DISABLE_THINKING"] = "true" if self.deepseek_disable_thinking_var.get() else "false"
        elif p == "openai":
            os.environ["OPENAI_API_KEY"] = k
            os.environ["OPENAI_MODEL"] = m
        elif p == "claude":
            os.environ["ANTHROPIC_API_KEY"] = k
            os.environ["ANTHROPIC_MODEL"] = m
        elif p == "gemini":
            os.environ["GOOGLE_API_KEY"] = k
            os.environ["GEMINI_MODEL"] = m
        elif p == "kimi":
            os.environ["KIMI_API_KEY"] = k
            os.environ["KIMI_MODEL"] = m
        reset_config()
        self._save_memory()

    def _memory_path(self) -> Path:
        return Path.home() / ".academicgou_gui_config.json"

    def _load_memory(self) -> None:
        p = self._memory_path()
        if not p.exists():
            return
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            self.provider_var.set(data.get("provider", self.provider_var.get()))
            self.model_var.set(data.get("model", self.model_var.get()))
            self.lang_var.set(data.get("language", self.lang_var.get()))
            self.depth_var.set(data.get("depth", self.depth_var.get()))
            self.year_range_var.set(data.get("year_range", self.year_range_var.get()))
            self.mainstream_rows_var.set(str(data.get("mainstream_rows", self.mainstream_rows_var.get())))
            self.focus_rows_var.set(str(data.get("focus_rows", self.focus_rows_var.get())))
            self.enable_domain_focus_var.set(bool(data.get("enable_domain_focus", self.enable_domain_focus_var.get())))
            self.focus_domain_var.set(data.get("focus_domain", self.focus_domain_var.get()))
            self.output_dir_var.set(data.get("output_dir", self.output_dir_var.get()))
            self.report_name_var.set(data.get("report_name", self.report_name_var.get()))
            self.reference_file_var.set(data.get("reference_file", self.reference_file_var.get()))
            self.provider_api_keys = data.get("provider_api_keys", {}) or {}
            self.enable_page_limit_var.set(bool(data.get("enable_page_limit", self.enable_page_limit_var.get())))
            self.page_limit_var.set(str(data.get("page_limit", self.page_limit_var.get() or "")))
            self.global_temp_var.set(str(data.get("global_temp", self.global_temp_var.get())))
            self.temp_translate_var.set(str(data.get("temp_translate", self.temp_translate_var.get())))
            self.temp_search_var.set(str(data.get("temp_search", self.temp_search_var.get())))
            self.temp_brief_var.set(str(data.get("temp_brief", self.temp_brief_var.get())))
            self.temp_abstract_var.set(str(data.get("temp_abstract", self.temp_abstract_var.get())))
            self.temp_outline_var.set(str(data.get("temp_outline", self.temp_outline_var.get())))
            self.temp_report_var.set(str(data.get("temp_report", self.temp_report_var.get())))
            self.enable_concurrency_var.set(bool(data.get("enable_concurrency", self.enable_concurrency_var.get())))
            self.search_concurrency_var.set(str(data.get("search_concurrency", self.search_concurrency_var.get())))
            self.generation_concurrency_var.set(str(data.get("generation_concurrency", self.generation_concurrency_var.get())))
            self.enable_auto_charts_var.set(bool(data.get("enable_auto_charts", self.enable_auto_charts_var.get())))
            self.enable_paper_figures_var.set(bool(data.get("enable_paper_figures", self.enable_paper_figures_var.get())))
            self.max_figure_pdfs_var.set(str(data.get("max_figure_pdfs", self.max_figure_pdfs_var.get())))
            self.max_figures_per_pdf_var.set(str(data.get("max_figures_per_pdf", self.max_figures_per_pdf_var.get())))
            self.max_inserted_figures_var.set(str(data.get("max_inserted_figures", self.max_inserted_figures_var.get())))
            self.minimal_test_mode_var.set(bool(data.get("minimal_test_mode", self.minimal_test_mode_var.get())))
            self.deepseek_disable_thinking_var.set(
                bool(data.get("deepseek_disable_thinking", self.deepseek_disable_thinking_var.get()))
            )
            self._refresh_deepseek_toggle_button()
            self.save_api_var.set(bool(data.get("save_api", False)))
            if data.get("save_api"):
                legacy_key = data.get("api_key", "")
                provider = self.provider_var.get().strip()
                if legacy_key and provider and provider not in self.provider_api_keys:
                    self.provider_api_keys[provider] = legacy_key
                self.api_key_var.set(self.provider_api_keys.get(provider, legacy_key))
            if self.reference_file_var.get():
                ref_path = Path(self.reference_file_var.get())
                if ref_path.exists():
                    self.reference_text = self._read_reference_file(ref_path)
        except Exception:
            pass

    def _save_memory(self) -> None:
        data = {
            "provider": self.provider_var.get().strip(),
            "model": self.model_var.get().strip(),
            "language": self.lang_var.get().strip(),
            "depth": self.depth_var.get().strip(),
            "year_range": self.year_range_var.get().strip(),
            "mainstream_rows": self.mainstream_rows_var.get().strip(),
            "focus_rows": self.focus_rows_var.get().strip(),
            "enable_domain_focus": bool(self.enable_domain_focus_var.get()),
            "focus_domain": self.focus_domain_var.get().strip(),
            "output_dir": self.output_dir_var.get().strip(),
            "report_name": self.report_name_var.get().strip(),
            "reference_file": self.reference_file_var.get().strip(),
            "enable_concurrency": bool(self.enable_concurrency_var.get()),
            "search_concurrency": self.search_concurrency_var.get().strip(),
            "generation_concurrency": self.generation_concurrency_var.get().strip(),
            "enable_auto_charts": bool(self.enable_auto_charts_var.get()),
            "enable_paper_figures": bool(self.enable_paper_figures_var.get()),
            "max_figure_pdfs": self.max_figure_pdfs_var.get().strip(),
            "max_figures_per_pdf": self.max_figures_per_pdf_var.get().strip(),
            "max_inserted_figures": self.max_inserted_figures_var.get().strip(),
            "minimal_test_mode": bool(self.minimal_test_mode_var.get()),
            "enable_page_limit": bool(self.enable_page_limit_var.get()),
            "page_limit": self.page_limit_var.get().strip(),
            "global_temp": self.global_temp_var.get().strip(),
            "temp_translate": self.temp_translate_var.get().strip(),
            "temp_search": self.temp_search_var.get().strip(),
            "temp_brief": self.temp_brief_var.get().strip(),
            "temp_abstract": self.temp_abstract_var.get().strip(),
            "temp_outline": self.temp_outline_var.get().strip(),
            "temp_report": self.temp_report_var.get().strip(),
            "deepseek_disable_thinking": bool(self.deepseek_disable_thinking_var.get()),
            "save_api": bool(self.save_api_var.get()),
            "provider_api_keys": self.provider_api_keys if self.save_api_var.get() else {},
            "api_key": self.api_key_var.get().strip() if self.save_api_var.get() else "",
        }
        try:
            self._memory_path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            self._append_log(f"⚠ 保存本地记忆失败: {e}")

    def _parse_limit_value(self, value: str, label: str) -> Optional[int]:
        text = (value or "").strip().lower()
        if text in {"x", "all", "none", "unlimited", "无限", "不限"}:
            return None
        if not text:
            raise ValueError(f"{label}不能为空；请输入非负整数，或输入 x 表示不限制")
        try:
            parsed = int(text)
        except ValueError as exc:
            raise ValueError(f"{label}必须是非负整数，或输入 x 表示不限制") from exc
        if parsed < 0:
            raise ValueError(f"{label}不能小于 0；输入 x 表示不限制")
        return parsed

    def start(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            messagebox.showwarning("提示", "当前已有任务在运行中")
            return
        if not self.topic_var.get().strip() or not self.interest_var.get().strip():
            messagebox.showwarning("提示", "请填写研究主题和兴趣点")
            return
        if not self.minimal_test_mode_var.get() and not self.api_key_var.get().strip():
            messagebox.showwarning("提示", "请填写API Key")
            return

        self.status_var.set("运行中")
        self.stage_var.set("阶段：初始化（0/4）")
        self.stop_event.clear()
        if self.start_btn:
            self.start_btn.configure(state=tk.DISABLED)
        if self.stop_btn:
            self.stop_btn.configure(state=tk.NORMAL)

        bridge = ReviewBridge(self.root)

        class _GuiStream:
            def __init__(self, q: "queue.Queue[str]", original):
                self.q = q
                self.original = original

            def write(self, data: str) -> int:
                if data:
                    self.q.put(data)
                    if self.original:
                        self.original.write(data)
                return len(data)

            def flush(self) -> None:
                if self.original:
                    self.original.flush()

        class _QueueHandler(logging.Handler):
            def __init__(self, q: "queue.Queue[str]"):
                super().__init__()
                self.q = q

            def emit(self, record: logging.LogRecord) -> None:
                self.q.put(self.format(record) + "\n")

        def worker() -> None:
            root_logger = logging.getLogger()
            root_logger.setLevel(logging.INFO)
            h = _QueueHandler(self.log_queue)
            h.setLevel(logging.INFO)
            h.setFormatter(logging.Formatter("%(asctime)s | %(name)s | %(levelname)s | %(message)s"))
            root_logger.addHandler(h)
            try:
                def _check_cancel() -> None:
                    if self.stop_event.is_set():
                        raise RuntimeError("用户手动停止当前生成")

                self._apply_env()
                global_temp = float(self.global_temp_var.get().strip())
                phase_temps = {
                    "translate": float(self.temp_translate_var.get().strip()),
                    "search_query": float(self.temp_search_var.get().strip()),
                    "brief": float(self.temp_brief_var.get().strip()),
                    "abstract": float(self.temp_abstract_var.get().strip()),
                    "outline": float(self.temp_outline_var.get().strip()),
                    "report": float(self.temp_report_var.get().strip()),
                    "keyword": float(self.temp_search_var.get().strip()),
                }
                enable_concurrency = bool(self.enable_concurrency_var.get())
                search_conc = int(self.search_concurrency_var.get().strip() or "5")
                gen_conc = int(self.generation_concurrency_var.get().strip() or "5")
                enable_paper_figures = bool(self.enable_paper_figures_var.get())
                if enable_paper_figures:
                    max_figure_pdfs = self._parse_limit_value(self.max_figure_pdfs_var.get(), "PDF下载数")
                    max_figures_per_pdf = self._parse_limit_value(self.max_figures_per_pdf_var.get(), "单PDF图数")
                    max_inserted_figures = self._parse_limit_value(self.max_inserted_figures_var.get(), "插入图数")
                else:
                    max_figure_pdfs = 0
                    max_figures_per_pdf = 0
                    max_inserted_figures = 0
                workflow = AcademicGOUWorkflow(
                    language=self.lang_var.get().strip(),
                    output_dir=Path(self.output_dir_var.get().strip()),
                    model_temperature=global_temp,
                    phase_temperatures=phase_temps,
                    enable_concurrency=enable_concurrency,
                    search_concurrency=search_conc,
                    generation_concurrency=gen_conc,
                    max_figure_pdfs=max_figure_pdfs,
                    max_figures_per_pdf=max_figures_per_pdf,
                    max_inserted_paper_figures=max_inserted_figures,
                    enable_auto_charts=bool(self.enable_auto_charts_var.get()),
                    enable_paper_figures=enable_paper_figures,
                    minimal_test_mode=bool(self.minimal_test_mode_var.get()),
                )
                overrides = {
                    "brief_prompt": self.prompt_brief.get().strip(),
                    "abstract_prompt": self.prompt_abstract.get().strip(),
                    "outline_prompt": self.prompt_outline.get().strip(),
                    "report_prompt": self.prompt_report.get().strip(),
                }
                overrides = {k: v for k, v in overrides.items() if v}

                page_limit_override = None
                if self.page_limit_var.get().strip():
                    try:
                        page_limit_override = int(self.page_limit_var.get().strip())
                    except ValueError:
                        raise ValueError("页数上限必须是正整数")
                    min_page_limit = 10
                    if page_limit_override < min_page_limit:
                        raise ValueError(f"页数上限不能小于 {min_page_limit}，以避免与完整报告预期冲突")

                year_text = self.year_range_var.get().strip() or "2021-2025"
                m = re.match(r"^\s*(\d{4})\s*[-~—]\s*(\d{4})\s*$", year_text)
                if not m:
                    raise ValueError("文献年份范围格式应为 YYYY-YYYY，例如 2021-2025")
                year_from = int(m.group(1))
                year_to = int(m.group(2))
                main_rows = int(self.mainstream_rows_var.get().strip() or "30")
                focus_rows = int(self.focus_rows_var.get().strip() or "15")
                if not self.minimal_test_mode_var.get() and (main_rows < 20 or focus_rows < 1):
                    raise ValueError("首轮数量需>=20，Focus数量需>=1")

                with redirect_stdout(_GuiStream(self.log_queue, sys.__stdout__)), redirect_stderr(_GuiStream(self.log_queue, sys.__stderr__)):
                    state = workflow.run(
                        topic=self.topic_var.get().strip(),
                        interest_focus=self.interest_var.get().strip(),
                        research_depth=self.depth_var.get().strip(),
                        year_from=year_from,
                        year_to=year_to,
                        mainstream_rows=main_rows,
                        focus_rows=focus_rows,
                        reference_material=self.reference_text,
                        enable_domain_focus=bool(self.enable_domain_focus_var.get()),
                        focus_domain=self.focus_domain_var.get().strip(),
                        phase_callback=lambda idx, total, name: (_check_cancel(), self._set_stage(idx, total, name)),
                        log_callback=lambda msg: (_check_cancel(), self.log_queue.put(msg + "\n")),
                        continue_on_low_relevance_callback=self._ask_continue_low_relevance,
                        search_round_decision_callback=self._ask_search_round_action,
                        brief_review_callback=bridge.review,
                        abstract_review_callback=bridge.review,
                        outline_review_callback=bridge.review,
                        final_review_callback=bridge.review,
                        prompt_overrides=overrides,
                        enable_page_limit=bool(self.enable_page_limit_var.get()),
                        page_limit_override=page_limit_override,
                        report_name=self.report_name_var.get().strip(),
                    )

                self.root.after(0, lambda: self._done(state.final_docx_path))
            except Exception as e:
                tb = traceback.format_exc()
                print(tb, file=sys.__stderr__)
                self.log_queue.put(tb + "\n")
                # 捕获到异常后，用默认参数绑定，避免闭包在回调执行时变量已被清理
                self.root.after(0, lambda err=e, trace=tb: self._fail(err, trace))
            finally:
                root_logger.removeHandler(h)
                self.root.after(0, self._reset_action_buttons)

        self.worker_thread = threading.Thread(target=worker, daemon=True)
        self.worker_thread.start()

    def _reset_action_buttons(self) -> None:
        if self.start_btn:
            self.start_btn.configure(state=tk.NORMAL)
        if self.stop_btn:
            self.stop_btn.configure(state=tk.DISABLED)

    def stop_generation(self) -> None:
        self.stop_event.set()
        self.status_var.set("停止中")
        self._append_log("⏹ 用户请求停止当前生成任务，正在安全中断...")

    def _done(self, path: Path | None) -> None:
        self.status_var.set("完成")
        self.stage_var.set("阶段：全部完成（4/4）")
        self._append_log(f"已导出 DOCX: {path}")
        messagebox.showinfo("完成", f"AcademicGOU生成完成\n\nDOCX: {path}")

    def _fail(self, e: Exception, tb: str = "") -> None:
        self.status_var.set("失败")
        self.stage_var.set("阶段：失败")
        exc_type = type(e).__name__
        location = ""
        if e.__traceback__:
            last = traceback.extract_tb(e.__traceback__)[-1]
            location = f"{last.filename}:{last.lineno}"
        detail = f"{exc_type}: {e}"
        if location:
            detail = f"{detail}\nLocation: {location}"
        if tb:
            detail = f"{detail}\n\nTraceback:\n{tb.rstrip()}"
        self._append_log(f"错误: {detail}")
        messagebox.showerror("错误", detail)


def main() -> None:
    root = tk.Tk()
    AcademicGOUGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
