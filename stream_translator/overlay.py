"""置顶、半透明、无边框的桌面悬浮字幕窗。

操作：
- 左键拖动：移动窗口
- 鼠标滚轮：调整字号
- 右键：菜单（显示/隐藏原文、调透明度、退出）
"""
import queue
import tkinter as tk
from tkinter import font as tkfont

BG = "#111111"
FG_TRANSLATED = "#FFFFFF"
FG_ORIGINAL = "#9AD0FF"
FG_STATUS = "#FFB070"


class Overlay:
    def __init__(self, cfg, on_close):
        self.cfg = cfg
        self.on_close = on_close
        self.events = queue.Queue()
        self.lines = []  # [(原文, 译文)]

        self.root = tk.Tk()
        self.root.title("Stream Translator")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", cfg.window_alpha)
        self.root.configure(bg=BG)

        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        width = min(cfg.window_width, sw - 40)
        self.width = width
        self.root.minsize(width, 60)
        self.root.geometry(f"+{(sw - width) // 2}+{int(sh * 0.72)}")

        family = self._pick_font()
        self.font_main = tkfont.Font(family=family, size=cfg.font_size, weight="bold")
        self.font_orig = tkfont.Font(family=family, size=max(10, int(cfg.font_size * 0.6)))
        self.font_status = tkfont.Font(family=family, size=10)

        self.frame = tk.Frame(self.root, bg=BG, padx=14, pady=8)
        self.frame.pack(fill="both", expand=True)
        self.status = tk.Label(self.frame, text="", fg=FG_STATUS, bg=BG,
                               font=self.font_status, anchor="w")
        self.status.pack(fill="x")
        self.text_frame = tk.Frame(self.frame, bg=BG)
        self.text_frame.pack(fill="both", expand=True)

        self._drag = (0, 0)
        for w in (self.root, self.frame, self.text_frame, self.status):
            self._bind_all(w)

        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="显示/隐藏原文", command=self._toggle_original)
        self.menu.add_command(label="更透明", command=lambda: self._alpha(-0.1))
        self.menu.add_command(label="更不透明", command=lambda: self._alpha(+0.1))
        self.menu.add_command(label="清空字幕", command=self._clear)
        self.menu.add_separator()
        self.menu.add_command(label="退出", command=self.close)

        self.set_status("正在监听电脑声音……（右键菜单，滚轮调字号，左键拖动）")
        self._render()
        self.root.after(50, self._poll)

    # ---------- 线程安全的入口 ----------
    def push_result(self, original, translated):
        self.events.put(("result", original, translated))

    def push_status(self, text):
        self.events.put(("status", text))

    # ---------- 内部 ----------
    def _pick_font(self):
        available = set(tkfont.families())
        for name in ("Microsoft YaHei UI", "Microsoft YaHei", "微软雅黑", "Noto Sans CJK SC",
                     "PingFang SC", "Yu Gothic UI", "Meiryo"):
            if name in available:
                return name
        return "TkDefaultFont"

    def _bind_all(self, widget):
        widget.bind("<ButtonPress-1>", self._start_drag)
        widget.bind("<B1-Motion>", self._on_drag)
        widget.bind("<Button-3>", self._show_menu)
        widget.bind("<MouseWheel>", self._on_wheel)

    def _start_drag(self, e):
        self._drag = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def _on_drag(self, e):
        self.root.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _show_menu(self, e):
        self.menu.tk_popup(e.x_root, e.y_root)

    def _on_wheel(self, e):
        size = self.font_main.cget("size") + (1 if e.delta > 0 else -1)
        size = max(10, min(60, size))
        self.font_main.configure(size=size)
        self.font_orig.configure(size=max(9, int(size * 0.6)))

    def _toggle_original(self):
        self.cfg.show_original = not self.cfg.show_original
        self._render()

    def _alpha(self, delta):
        a = float(self.root.attributes("-alpha")) + delta
        self.root.attributes("-alpha", max(0.3, min(1.0, a)))

    def _clear(self):
        self.lines.clear()
        self._render()

    def set_status(self, text):
        self.status.configure(text=text)

    def _render(self):
        for child in self.text_frame.winfo_children():
            child.destroy()
        wrap = self.width - 40
        lines = self.lines[-self.cfg.history_lines:] or [("", "（等待字幕）")]
        for i, (orig, trans) in enumerate(lines):
            latest = i == len(lines) - 1
            if self.cfg.show_original and orig:
                lbl = tk.Label(self.text_frame, text=orig, fg=FG_ORIGINAL, bg=BG,
                               font=self.font_orig, wraplength=wrap, justify="left", anchor="w")
                lbl.pack(fill="x")
                self._bind_all(lbl)
            lbl = tk.Label(self.text_frame, text=trans or "（翻译失败）",
                           fg=FG_TRANSLATED if latest else "#BBBBBB", bg=BG,
                           font=self.font_main, wraplength=wrap, justify="left", anchor="w")
            lbl.pack(fill="x", pady=(0, 4))
            self._bind_all(lbl)

    def _poll(self):
        changed = False
        try:
            while True:
                ev = self.events.get_nowait()
                if ev[0] == "result":
                    self.lines.append((ev[1], ev[2]))
                    self.lines = self.lines[-20:]
                    changed = True
                    self.set_status("")
                elif ev[0] == "status":
                    self.set_status(ev[1])
        except queue.Empty:
            pass
        if changed:
            self._render()
        self.root.after(50, self._poll)

    def close(self):
        try:
            self.on_close()
        finally:
            self.root.destroy()

    def run(self):
        self.root.mainloop()
