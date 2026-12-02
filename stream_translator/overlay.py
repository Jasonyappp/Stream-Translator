"""置顶的桌面悬浮字幕。

默认"无框"模式：没有背景，只有带黑色描边的文字浮在画面上。
操作（鼠标要放在文字上）：
- 左键拖动：移动字幕
- 鼠标滚轮：调整字号
- 右键：菜单（显示/隐藏原文、背景框开关、透明度、退出）
"""
import queue
import tkinter as tk
from tkinter import font as tkfont

# 无框模式下，这个颜色的像素会变成完全透明。选接近黑色的值，
# 这样文字边缘的抗锯齿像素看起来就像描边的一部分，不会有彩色毛边。
KEY_COLOR = "#010101"
BOX_COLOR = "#111111"
OUTLINE = "#000000"
FG_TRANSLATED = "#FFFFFF"
FG_OLD = "#C8C8C8"
FG_ORIGINAL = "#9AD0FF"
FG_STATUS = "#FFB070"
PAD_X, PAD_Y = 14, 8


class Overlay:
    def __init__(self, cfg, on_close):
        self.cfg = cfg
        self.on_close = on_close
        self.events = queue.Queue()
        self.lines = []  # [(原文, 译文)]
        self.status_text = ""

        self.root = tk.Tk()
        self.root.title("Stream Translator")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", cfg.window_alpha)

        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.width = min(cfg.window_width, sw - 40)
        # 自己记住位置：x 和字幕"底边"的 y。字幕变高时往上长，底边不动
        self.pos_x = (sw - self.width) // 2
        self.bottom = int(sh * 0.85)
        self.height = 120
        self.root.geometry(f"{self.width}x{self.height}+{self.pos_x}+{self.bottom - self.height}")

        family = self._pick_font()
        self.font_main = tkfont.Font(family=family, size=cfg.font_size, weight="bold")
        self.font_orig = tkfont.Font(family=family, size=max(10, int(cfg.font_size * 0.6)),
                                     weight="bold")
        self.font_status = tkfont.Font(family=family, size=10, weight="bold")

        self.canvas = tk.Canvas(self.root, width=self.width, height=120,
                                highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)

        # 无框模式需要 Windows 的透明色功能；不支持就退回带背景框
        self.can_transparent = True
        try:
            self.root.attributes("-transparentcolor", KEY_COLOR)
        except tk.TclError:
            self.can_transparent = False
        self.boxless = self.can_transparent and cfg.background != "box"
        self._apply_background()

        self._drag = (0, 0)
        for w in (self.root, self.canvas):
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._on_drag)
            w.bind("<Button-3>", self._show_menu)
            w.bind("<MouseWheel>", self._on_wheel)

        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="显示/隐藏原文", command=self._toggle_original)
        if self.can_transparent:
            self.menu.add_command(label="显示/隐藏背景框", command=self._toggle_box)
        self.menu.add_command(label="更透明", command=lambda: self._alpha(-0.1))
        self.menu.add_command(label="更不透明", command=lambda: self._alpha(+0.1))
        self.menu.add_command(label="清空字幕", command=self._clear)
        self.menu.add_separator()
        self.menu.add_command(label="退出", command=self.close)

        self.set_status("正在监听电脑声音……（鼠标放在文字上：右键菜单，滚轮调字号，左键拖动）")
        self.root.after(50, self._poll)

    # ---------- 线程安全的入口 ----------
    def push_result(self, original, translated):
        self.events.put(("result", original, translated))

    def push_status(self, text):
        self.events.put(("status", text))

    # ---------- 外观 ----------
    def _pick_font(self):
        available = set(tkfont.families())
        for name in ("Microsoft YaHei UI", "Microsoft YaHei", "微软雅黑", "Noto Sans CJK SC",
                     "PingFang SC", "Yu Gothic UI", "Meiryo"):
            if name in available:
                return name
        return "TkDefaultFont"

    def _apply_background(self):
        bg = KEY_COLOR if self.boxless else BOX_COLOR
        self.root.configure(bg=bg)
        self.canvas.configure(bg=bg)

    def _outlined_text(self, y, text, font, fill, outline_px):
        """画一段带描边的文字（居中），返回它的底部 y 坐标。"""
        x = self.width // 2
        wrap = self.width - PAD_X * 2
        if outline_px:
            for dx in range(-outline_px, outline_px + 1):
                for dy in range(-outline_px, outline_px + 1):
                    if dx or dy:
                        self.canvas.create_text(x + dx, y + dy, text=text, font=font,
                                                fill=OUTLINE, width=wrap, anchor="n",
                                                justify="center")
        item = self.canvas.create_text(x, y, text=text, font=font, fill=fill, width=wrap,
                                       anchor="n", justify="center")
        return self.canvas.bbox(item)[3] + outline_px

    def _render(self):
        self.canvas.delete("all")
        # 描边粗细跟着字号走；有背景框时不需要描边
        big = max(2, self.font_main.cget("size") // 10) if self.boxless else 0
        small = max(1, big - 1) if self.boxless else 0

        y = PAD_Y
        if self.status_text:
            y = self._outlined_text(y, self.status_text, self.font_status, FG_STATUS, small) + 4
        lines = self.lines[-self.cfg.history_lines:] or [("", "（等待字幕）")]
        for i, (orig, trans) in enumerate(lines):
            latest = i == len(lines) - 1
            if self.cfg.show_original and orig:
                y = self._outlined_text(y, orig, self.font_orig, FG_ORIGINAL, small) + 2
            y = self._outlined_text(y, trans or "（翻译失败）", self.font_main,
                                    FG_TRANSLATED if latest else FG_OLD, big) + 6

        self.height = int(y + PAD_Y)
        self.canvas.configure(height=self.height)
        self.root.geometry(
            f"{self.width}x{self.height}+{self.pos_x}+{self.bottom - self.height}")

    # ---------- 交互 ----------
    def _start_drag(self, e):
        self._drag = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def _on_drag(self, e):
        self.pos_x = e.x_root - self._drag[0]
        top = e.y_root - self._drag[1]
        self.bottom = top + self.height
        self.root.geometry(f"+{self.pos_x}+{top}")

    def _show_menu(self, e):
        self.menu.tk_popup(e.x_root, e.y_root)

    def _on_wheel(self, e):
        size = self.font_main.cget("size") + (1 if e.delta > 0 else -1)
        size = max(10, min(60, size))
        self.font_main.configure(size=size)
        self.font_orig.configure(size=max(9, int(size * 0.6)))
        self._render()

    def _toggle_original(self):
        self.cfg.show_original = not self.cfg.show_original
        self._render()

    def _toggle_box(self):
        self.boxless = not self.boxless
        self._apply_background()
        self._render()

    def _alpha(self, delta):
        a = float(self.root.attributes("-alpha")) + delta
        self.root.attributes("-alpha", max(0.3, min(1.0, a)))

    def _clear(self):
        self.lines.clear()
        self._render()

    def set_status(self, text):
        self.status_text = text
        self._render()

    def _poll(self):
        changed = False
        try:
            while True:
                ev = self.events.get_nowait()
                if ev[0] == "result":
                    self.lines.append((ev[1], ev[2]))
                    self.lines = self.lines[-20:]
                    self.status_text = ""
                elif ev[0] == "status":
                    self.status_text = ev[1]
                changed = True
        except queue.Empty:
            pass
        if changed:
            self._render()
        self.root.after(50, self._poll)

    def close(self):
        # 先收起右键菜单、立刻隐藏字幕，等菜单的点击事件处理完再真正销毁，
        # 否则 Windows 上可能残留一个空白的菜单框
        try:
            self.menu.unpost()
            self.root.grab_release()
            self.root.withdraw()
        except tk.TclError:
            pass
        self.root.after(50, self._finish)

    def _finish(self):
        try:
            self.on_close()
        finally:
            self.root.quit()
            self.root.destroy()

    def run(self):
        self.root.mainloop()
