#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
截图粘贴式 GUI。

用法: 从雀魂快速截图并复制到剪贴板，回到本窗口按 Cmd+V 或点击按钮。
程序会把剪贴板图片临时写入系统临时目录，识别完成后立即删除。
"""

import os
import subprocess
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from mahjong_efficiency import report_image


APP_TITLE = "雀魂截图出牌助手"


class ClipboardImageError(Exception):
    pass


def _run_applescript(script):
    proc = subprocess.run(
        ["osascript"],
        input=script,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0:
        raise ClipboardImageError(proc.stderr.strip() or proc.stdout.strip())


def _write_clipboard_image(path, apple_type):
    script = f'''
set outPath to "{path}"
try
    set imageData to the clipboard as {apple_type}
on error
    error "剪贴板里没有可读取的图片数据。"
end try
set outFile to open for access POSIX file outPath with write permission
try
    set eof of outFile to 0
    write imageData to outFile
    close access outFile
on error errMsg
    try
        close access outFile
    end try
    error errMsg
end try
'''
    _run_applescript(script)


def save_clipboard_image_to_temp():
    """把 macOS 剪贴板图片保存为临时文件，返回临时文件路径。"""
    attempts = [
        ("png", "«class PNGf»"),
        ("tiff", "TIFF picture"),
    ]
    last_error = None
    for ext, apple_type in attempts:
        fd, path = tempfile.mkstemp(prefix="mahjong_clipboard_", suffix=f".{ext}")
        os.close(fd)
        try:
            _write_clipboard_image(path, apple_type)
            if os.path.getsize(path) == 0:
                raise ClipboardImageError("剪贴板图片为空。")
            return path
        except Exception as e:
            last_error = e
            try:
                os.remove(path)
            except OSError:
                pass
    raise ClipboardImageError(str(last_error) if last_error else "剪贴板里没有图片。")


class MahjongAssistantApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("980x720")
        self.minsize(760, 540)
        self._busy = False
        self._preview_image = None

        self.config_var = tk.StringVar(value="vision_config.yaml")
        self.status_var = tk.StringVar(value="复制雀魂截图后按 Cmd+V。")

        self._build_ui()
        self.bind_all("<Command-v>", self._paste_from_clipboard)
        self.bind_all("<Control-v>", self._paste_from_clipboard)

    def _build_ui(self):
        root = ttk.Frame(self, padding=12)
        root.pack(fill=tk.BOTH, expand=True)

        top = ttk.Frame(root)
        top.pack(fill=tk.X)

        ttk.Label(top, text="识别配置").pack(side=tk.LEFT)
        config_entry = ttk.Entry(top, textvariable=self.config_var)
        config_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 8))
        ttk.Button(top, text="选择", command=self._choose_config).pack(side=tk.LEFT)

        actions = ttk.Frame(root)
        actions.pack(fill=tk.X, pady=(12, 10))
        self.paste_button = ttk.Button(
            actions,
            text="粘贴截图并分析  Cmd+V",
            command=self._paste_from_clipboard,
        )
        self.paste_button.pack(side=tk.LEFT)
        ttk.Button(actions, text="打开图片文件", command=self._open_image_file).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(actions, text="使用 example.png 测试", command=self._open_example_image).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(actions, text="清空结果", command=self._clear_output).pack(side=tk.LEFT, padx=(8, 0))

        ttk.Label(root, textvariable=self.status_var).pack(fill=tk.X)

        body = ttk.Panedwindow(root, orient=tk.HORIZONTAL)
        body.pack(fill=tk.BOTH, expand=True, pady=(10, 0))

        preview_frame = ttk.LabelFrame(body, text="最近一次截图")
        body.add(preview_frame, weight=1)
        self.preview_label = ttk.Label(
            preview_frame,
            text="截图粘贴后会在这里显示预览。\n若剪贴板只提供 TIFF 且本机 Tk 不支持预览，仍会继续分析。",
            anchor=tk.CENTER,
            justify=tk.CENTER,
        )
        self.preview_label.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        result_frame = ttk.LabelFrame(body, text="分析结果")
        body.add(result_frame, weight=2)
        self.output = tk.Text(result_frame, wrap=tk.WORD, font=("Menlo", 13), padx=10, pady=10)
        scroll = ttk.Scrollbar(result_frame, orient=tk.VERTICAL, command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        self.output.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

    def _choose_config(self):
        path = filedialog.askopenfilename(
            title="选择 vision_config.yaml",
            filetypes=[("YAML", "*.yaml *.yml"), ("All Files", "*")],
        )
        if path:
            self.config_var.set(path)

    def _clear_output(self):
        self.output.delete("1.0", tk.END)
        self.status_var.set("复制雀魂截图后按 Cmd+V。")

    def _paste_from_clipboard(self, event=None):
        if self._busy:
            return "break"
        try:
            image_path = save_clipboard_image_to_temp()
        except ClipboardImageError as e:
            messagebox.showerror("无法读取剪贴板图片", str(e))
            return "break"
        self._show_preview(image_path)
        self._analyze_image(image_path, delete_after=True)
        return "break"

    def _open_image_file(self):
        if self._busy:
            return
        path = filedialog.askopenfilename(
            title="选择截图",
            filetypes=[
                ("Images", "*.png *.jpg *.jpeg *.tif *.tiff *.bmp"),
                ("All Files", "*"),
            ],
        )
        if path:
            self._show_preview(path)
            self._analyze_image(path, delete_after=False)

    def _open_example_image(self):
        if self._busy:
            return
        path = Path(__file__).resolve().parent / "example.png"
        if not path.exists():
            messagebox.showerror("找不到示例图", f"未找到: {path}")
            return
        local_config = Path(__file__).resolve().parent / "vision_config.example-local.yaml"
        if local_config.exists():
            self.config_var.set(str(local_config))
        self._show_preview(str(path))
        self._analyze_image(str(path), delete_after=False)

    def _show_preview(self, image_path):
        try:
            self._preview_image = tk.PhotoImage(file=image_path)
            max_w, max_h = 320, 260
            zoomed = self._preview_image
            while zoomed.width() > max_w or zoomed.height() > max_h:
                zoomed = zoomed.subsample(2, 2)
            self._preview_image = zoomed
            self.preview_label.configure(image=self._preview_image, text="")
        except Exception:
            self._preview_image = None
            name = Path(image_path).name
            self.preview_label.configure(image="", text=f"已读取剪贴板图片: {name}\n当前格式无法预览，但会继续分析。")

    def _analyze_image(self, image_path, delete_after):
        self._set_busy(True, "正在识别截图...")
        self.output.delete("1.0", tk.END)
        self.output.insert(tk.END, "正在识别截图，请稍候...\n")

        config_path = self.config_var.get().strip() or "vision_config.yaml"
        worker = threading.Thread(
            target=self._worker_analyze,
            args=(image_path, config_path, delete_after),
            daemon=True,
        )
        worker.start()

    def _worker_analyze(self, image_path, config_path, delete_after):
        try:
            result = report_image(image_path, config_path)
        except Exception as e:
            result = f"[程序错误]\n{type(e).__name__}: {e}"
        finally:
            if delete_after:
                try:
                    os.remove(image_path)
                except OSError:
                    pass
        self.after(0, self._finish_analysis, result)

    def _finish_analysis(self, result):
        self.output.delete("1.0", tk.END)
        self.output.insert(tk.END, result)
        self.output.see("1.0")
        self._set_busy(False, "完成。复制下一张截图后可直接按 Cmd+V。")

    def _set_busy(self, busy, status):
        self._busy = busy
        self.status_var.set(status)
        state = tk.DISABLED if busy else tk.NORMAL
        self.paste_button.configure(state=state)


def main():
    app = MahjongAssistantApp()
    app.mainloop()


if __name__ == "__main__":
    main()
