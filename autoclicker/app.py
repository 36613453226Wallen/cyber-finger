"""图形界面（中文）。

电脑连点器 · cyber-finger 桌面版
- 连点：可设置间隔时间、鼠标按键、点击位置、次数
- 八方向滑动：上/下/左/右 + 四个斜角，可循环
- 录制回放：点开始后录入鼠标与键盘操作，再按次数/倍速回放
"""

from __future__ import annotations

import json
import platform
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

from .backends import PynputBackend
from .engine import (
    DIRECTION_LABELS,
    ClickEngine,
    MacroPlayer,
    MacroRecorder,
    SwipeEngine,
)

APP_TITLE = "电脑连点器 · cyber-finger 桌面版"

# 全局热键（序列化后的形式），录制时会被忽略，避免把热键本身也录进去。
HOTKEY_IGNORE = {"k:f6", "k:f9", "k:f10", "k:f12"}


def _pick_font(root: tk.Tk) -> str:
    """挑选一个支持中文的字体。"""
    families = set(tkfont.families(root))
    for name in (
        "Microsoft YaHei UI", "Microsoft YaHei", "微软雅黑",
        "PingFang SC", "Heiti SC", "苹方-简",
        "Noto Sans CJK SC", "Source Han Sans SC",
        "WenQuanYi Micro Hei", "文泉驿微米黑", "WenQuanYi Zen Hei",
        "Droid Sans Fallback",
    ):
        if name in families:
            return name
    return tkfont.nametofont("TkDefaultFont").actual("family")


class AutoClickerApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("540x600")
        self.root.minsize(500, 560)

        self.backend = PynputBackend()
        self.click_engine = ClickEngine(
            self.backend,
            on_update=lambda n: self._post(lambda: self.click_status.set(f"已点击 {n} 次")),
            on_finish=lambda n: self._post(lambda: self._on_click_finished(n)),
        )
        self.swipe_engine = SwipeEngine(
            self.backend,
            on_update=lambda n: self._post(lambda: self.swipe_status.set(f"已滑动 {n} 次")),
            on_finish=lambda n: self._post(lambda: self.swipe_status.set(f"已停止（共 {n} 次）")),
        )
        self.recorder = MacroRecorder(ignore_keys=HOTKEY_IGNORE)
        self.player = MacroPlayer(
            self.backend,
            on_update=lambda n: self._post(lambda: self.play_status.set(f"已回放 {n} 轮")),
            on_finish=lambda n: self._post(lambda: self._on_play_finished(n)),
        )

        family = _pick_font(root)
        self.base_font = tkfont.Font(family=family, size=11)
        self.title_font = tkfont.Font(family=family, size=15, weight="bold")
        self.dir_font = tkfont.Font(family=family, size=13, weight="bold")
        root.option_add("*Font", self.base_font)

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TButton", font=self.base_font, padding=4)
        style.configure("TNotebook.Tab", font=self.base_font, padding=(14, 6))
        style.configure("Dir.TButton", font=self.dir_font, padding=6)
        style.configure("Go.TButton", foreground="white", background="#2e7d32")
        style.configure("Stop.TButton", foreground="white", background="#c62828")

        self._build_ui()
        self._start_hotkeys()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------ UI
    def _post(self, fn) -> None:
        """线程安全地在主线程更新界面。"""
        try:
            self.root.after(0, fn)
        except RuntimeError:
            pass

    def _build_ui(self) -> None:
        header = ttk.Label(self.root, text=APP_TITLE, font=self.title_font)
        header.pack(pady=(12, 2))
        tip = ttk.Label(
            self.root,
            text="热键：F6 连点开关 · F9 录制开关 · F10 回放开关 · F12 紧急停止",
            foreground="#555",
        )
        tip.pack(pady=(0, 8))

        notebook = ttk.Notebook(self.root)
        notebook.pack(fill="both", expand=True, padx=12, pady=4)
        self._build_click_tab(notebook)
        self._build_swipe_tab(notebook)
        self._build_macro_tab(notebook)

    # ---- 连点 ----
    def _build_click_tab(self, notebook: ttk.Notebook) -> None:
        tab = ttk.Frame(notebook, padding=14)
        notebook.add(tab, text="连点")

        self.interval_var = tk.StringVar(value="100")
        self.button_var = tk.StringVar(value="左键")
        self.pos_mode = tk.StringVar(value="current")
        self.pos_x = tk.StringVar(value="")
        self.pos_y = tk.StringVar(value="")
        self.count_mode = tk.StringVar(value="infinite")
        self.count_var = tk.StringVar(value="100")
        self.click_status = tk.StringVar(value="就绪")

        row = 0
        ttk.Label(tab, text="点击间隔：").grid(row=row, column=0, sticky="w", pady=6)
        ttk.Spinbox(tab, from_=1, to=600000, textvariable=self.interval_var, width=10).grid(
            row=row, column=1, sticky="w")
        ttk.Label(tab, text="毫秒（ms）").grid(row=row, column=2, sticky="w")

        row += 1
        ttk.Label(tab, text="鼠标按键：").grid(row=row, column=0, sticky="w", pady=6)
        ttk.Combobox(tab, textvariable=self.button_var, width=8, state="readonly",
                     values=["左键", "右键", "中键"]).grid(row=row, column=1, sticky="w")

        row += 1
        ttk.Label(tab, text="点击位置：").grid(row=row, column=0, sticky="nw", pady=6)
        pos_frame = ttk.Frame(tab)
        pos_frame.grid(row=row, column=1, columnspan=2, sticky="w")
        ttk.Radiobutton(pos_frame, text="跟随当前鼠标位置", variable=self.pos_mode,
                        value="current").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Radiobutton(pos_frame, text="固定坐标", variable=self.pos_mode,
                        value="fixed").grid(row=1, column=0, sticky="w")
        ttk.Entry(pos_frame, textvariable=self.pos_x, width=6).grid(row=1, column=1, padx=(4, 2))
        ttk.Entry(pos_frame, textvariable=self.pos_y, width=6).grid(row=1, column=2)
        ttk.Button(pos_frame, text="拾取坐标(2秒)", command=self._pick_position).grid(
            row=1, column=3, padx=6)

        row += 1
        ttk.Label(tab, text="连点次数：").grid(row=row, column=0, sticky="nw", pady=6)
        count_frame = ttk.Frame(tab)
        count_frame.grid(row=row, column=1, columnspan=2, sticky="w")
        ttk.Radiobutton(count_frame, text="一直连点", variable=self.count_mode,
                        value="infinite").grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(count_frame, text="指定次数", variable=self.count_mode,
                        value="fixed").grid(row=0, column=1, sticky="w")
        ttk.Entry(count_frame, textvariable=self.count_var, width=8).grid(row=0, column=2, padx=4)

        row += 1
        btns = ttk.Frame(tab)
        btns.grid(row=row, column=0, columnspan=3, pady=14, sticky="w")
        self.click_start_btn = ttk.Button(btns, text="开始 (F6)", style="Go.TButton",
                                           command=self.start_click)
        self.click_start_btn.grid(row=0, column=0, padx=(0, 8))
        ttk.Button(btns, text="停止", style="Stop.TButton", command=self.stop_click).grid(
            row=0, column=1)

        row += 1
        ttk.Label(tab, textvariable=self.click_status, foreground="#1565c0").grid(
            row=row, column=0, columnspan=3, sticky="w", pady=(6, 0))

    # ---- 八方向滑动 ----
    def _build_swipe_tab(self, notebook: ttk.Notebook) -> None:
        tab = ttk.Frame(notebook, padding=14)
        notebook.add(tab, text="八方向滑动")

        self.distance_var = tk.StringVar(value="200")
        self.duration_var = tk.StringVar(value="300")
        self.drag_var = tk.BooleanVar(value=True)
        self.loop_var = tk.BooleanVar(value=False)
        self.swipe_interval_var = tk.StringVar(value="500")
        self.swipe_status = tk.StringVar(value="就绪")

        grid = ttk.Frame(tab)
        grid.pack(pady=(2, 10))
        layout = [
            ["up_left", "up", "up_right"],
            ["left", None, "right"],
            ["down_left", "down", "down_right"],
        ]
        for r, line in enumerate(layout):
            for c, direction in enumerate(line):
                if direction is None:
                    ttk.Label(grid, text="方向", anchor="center").grid(
                        row=r, column=c, padx=4, pady=4, ipadx=8, ipady=8)
                    continue
                ttk.Button(
                    grid, text=DIRECTION_LABELS[direction], style="Dir.TButton", width=6,
                    command=lambda d=direction: self.start_swipe(d),
                ).grid(row=r, column=c, padx=4, pady=4, ipadx=6, ipady=6)

        opts = ttk.Frame(tab)
        opts.pack(fill="x", pady=4)
        ttk.Label(opts, text="滑动距离：").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(opts, textvariable=self.distance_var, width=8).grid(row=0, column=1, sticky="w")
        ttk.Label(opts, text="像素(px)").grid(row=0, column=2, sticky="w")
        ttk.Label(opts, text="滑动时长：").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(opts, textvariable=self.duration_var, width=8).grid(row=1, column=1, sticky="w")
        ttk.Label(opts, text="毫秒(ms)").grid(row=1, column=2, sticky="w")
        ttk.Checkbutton(opts, text="按住左键拖拽（取消则仅移动光标）",
                        variable=self.drag_var).grid(row=2, column=0, columnspan=3, sticky="w", pady=4)
        ttk.Checkbutton(opts, text="循环滑动，间隔", variable=self.loop_var).grid(
            row=3, column=0, sticky="w")
        ttk.Entry(opts, textvariable=self.swipe_interval_var, width=8).grid(row=3, column=1, sticky="w")
        ttk.Label(opts, text="毫秒(ms)").grid(row=3, column=2, sticky="w")

        btns = ttk.Frame(tab)
        btns.pack(fill="x", pady=8)
        ttk.Button(btns, text="停止", style="Stop.TButton", command=self.stop_swipe).pack(side="left")
        ttk.Label(tab, textvariable=self.swipe_status, foreground="#1565c0").pack(anchor="w", pady=(4, 0))
        ttk.Label(tab, text="提示：点击方向按钮即从当前鼠标位置开始滑动。",
                  foreground="#777").pack(anchor="w")

    # ---- 录制回放 ----
    def _build_macro_tab(self, notebook: ttk.Notebook) -> None:
        tab = ttk.Frame(notebook, padding=14)
        notebook.add(tab, text="录制回放")

        self.record_status = tk.StringVar(value="未录制")
        self.play_loop_mode = tk.StringVar(value="fixed")
        self.play_count_var = tk.StringVar(value="1")
        self.play_interval_var = tk.StringVar(value="500")
        self.play_speed_var = tk.StringVar(value="1")
        self.play_status = tk.StringVar(value="就绪")

        rec = ttk.LabelFrame(tab, text="录制", padding=10)
        rec.pack(fill="x")
        self.record_btn = ttk.Button(rec, text="开始录制 (F9)", style="Go.TButton",
                                     command=self.toggle_record)
        self.record_btn.grid(row=0, column=0, padx=(0, 8))
        ttk.Label(rec, textvariable=self.record_status, foreground="#1565c0").grid(
            row=0, column=1, sticky="w")

        play = ttk.LabelFrame(tab, text="回放", padding=10)
        play.pack(fill="x", pady=10)
        ttk.Radiobutton(play, text="无限循环", variable=self.play_loop_mode,
                        value="infinite").grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(play, text="指定轮数", variable=self.play_loop_mode,
                        value="fixed").grid(row=0, column=1, sticky="w")
        ttk.Entry(play, textvariable=self.play_count_var, width=6).grid(row=0, column=2, padx=4)
        ttk.Label(play, text="每轮间隔：").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(play, textvariable=self.play_interval_var, width=8).grid(row=1, column=1, sticky="w")
        ttk.Label(play, text="毫秒(ms)").grid(row=1, column=2, sticky="w")
        ttk.Label(play, text="回放倍速：").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Combobox(play, textvariable=self.play_speed_var, width=6, state="readonly",
                     values=["0.5", "1", "1.5", "2", "3"]).grid(row=2, column=1, sticky="w")

        pbtns = ttk.Frame(play)
        pbtns.grid(row=3, column=0, columnspan=3, pady=(8, 0), sticky="w")
        ttk.Button(pbtns, text="开始回放 (F10)", style="Go.TButton",
                   command=self.start_play).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(pbtns, text="停止", style="Stop.TButton",
                   command=self.stop_play).grid(row=0, column=1)

        files = ttk.Frame(tab)
        files.pack(fill="x")
        ttk.Button(files, text="保存脚本", command=self.save_macro).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(files, text="载入脚本", command=self.load_macro).grid(row=0, column=1)
        ttk.Label(tab, textvariable=self.play_status, foreground="#1565c0").pack(anchor="w", pady=(8, 0))

    # -------------------------------------------------------------- 连点逻辑
    def _button_key(self) -> str:
        return {"左键": "left", "右键": "right", "中键": "middle"}.get(self.button_var.get(), "left")

    def start_click(self) -> None:
        try:
            interval = float(self.interval_var.get())
        except ValueError:
            messagebox.showwarning("提示", "请输入有效的点击间隔（毫秒）。")
            return
        position = None
        if self.pos_mode.get() == "fixed":
            try:
                position = (int(self.pos_x.get()), int(self.pos_y.get()))
            except ValueError:
                messagebox.showwarning("提示", "固定坐标需要填写有效的 X、Y。")
                return
        count = 0
        if self.count_mode.get() == "fixed":
            try:
                count = max(1, int(self.count_var.get()))
            except ValueError:
                messagebox.showwarning("提示", "请输入有效的连点次数。")
                return
        if self.click_engine.start(interval, self._button_key(), count, position):
            self.click_status.set("连点中…")

    def stop_click(self) -> None:
        self.click_engine.stop()
        self.click_status.set("已停止")

    def _on_click_finished(self, n: int) -> None:
        self.click_status.set(f"已完成，共点击 {n} 次")

    def toggle_click(self) -> None:
        if self.click_engine.is_running():
            self.stop_click()
        else:
            self.start_click()

    def _pick_position(self) -> None:
        self.click_status.set("2 秒后拾取鼠标位置…")

        def grab() -> None:
            x, y = self.backend.get_position()
            self._post(lambda: (self.pos_x.set(str(x)), self.pos_y.set(str(y)),
                                self.pos_mode.set("fixed"),
                                self.click_status.set(f"已拾取坐标 ({x}, {y})")))

        threading.Timer(2.0, grab).start()

    # ------------------------------------------------------------ 滑动逻辑
    def start_swipe(self, direction: str) -> None:
        try:
            distance = float(self.distance_var.get())
            duration = float(self.duration_var.get())
            interval = float(self.swipe_interval_var.get())
        except ValueError:
            messagebox.showwarning("提示", "距离/时长/间隔需要是有效数字。")
            return
        if self.swipe_engine.is_running():
            self.swipe_engine.stop()
            time.sleep(0.05)
        ok = self.swipe_engine.start(direction, distance, duration, self.drag_var.get(),
                                     self.loop_var.get(), interval)
        if ok:
            self.swipe_status.set(f"向【{DIRECTION_LABELS[direction]}】滑动中…")

    def stop_swipe(self) -> None:
        self.swipe_engine.stop()
        self.swipe_status.set("已停止")

    # ------------------------------------------------------- 录制/回放逻辑
    def toggle_record(self) -> None:
        if self.recorder.is_recording():
            events = self.recorder.stop()
            self.record_btn.config(text="开始录制 (F9)")
            self.record_status.set(f"录制完成，共 {len(events)} 个事件")
        else:
            self.recorder.start()
            self.record_btn.config(text="停止录制")
            self.record_status.set("录制中…（操作鼠标和键盘）")

    def start_play(self) -> None:
        if not self.recorder.events:
            messagebox.showinfo("提示", "还没有录制内容，请先录制或载入脚本。")
            return
        if self.recorder.is_recording():
            messagebox.showwarning("提示", "请先停止录制再回放。")
            return
        loop_count = 0
        if self.play_loop_mode.get() == "fixed":
            try:
                loop_count = max(1, int(self.play_count_var.get()))
            except ValueError:
                messagebox.showwarning("提示", "请输入有效的回放轮数。")
                return
        try:
            interval = float(self.play_interval_var.get())
            speed = float(self.play_speed_var.get())
        except ValueError:
            messagebox.showwarning("提示", "间隔/倍速需要是有效数字。")
            return
        if self.player.start(self.recorder.events, loop_count, interval, speed):
            self.play_status.set("回放中…")

    def stop_play(self) -> None:
        self.player.stop()
        self.play_status.set("已停止")

    def _on_play_finished(self, n: int) -> None:
        self.play_status.set(f"回放结束，共 {n} 轮")

    def toggle_play(self) -> None:
        if self.player.is_running():
            self.stop_play()
        else:
            self.start_play()

    def save_macro(self) -> None:
        if not self.recorder.events:
            messagebox.showinfo("提示", "没有可保存的录制内容。")
            return
        path = filedialog.asksaveasfilename(defaultextension=".json",
                                            filetypes=[("连点器脚本", "*.json")])
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "events": self.recorder.events}, f, ensure_ascii=False, indent=2)
        self.play_status.set(f"已保存：{path}")

    def load_macro(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("连点器脚本", "*.json"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.recorder.events = data["events"]
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("载入失败", str(exc))
            return
        self.record_status.set(f"已载入 {len(self.recorder.events)} 个事件")
        self.play_status.set(f"已载入：{path}")

    # -------------------------------------------------------------- 热键
    def _start_hotkeys(self) -> None:
        try:
            from pynput import keyboard

            self._hotkeys = keyboard.GlobalHotKeys({
                "<f6>": lambda: self._post(self.toggle_click),
                "<f9>": lambda: self._post(self.toggle_record),
                "<f10>": lambda: self._post(self.toggle_play),
                "<f12>": lambda: self._post(self.panic_stop),
            })
            self._hotkeys.start()
        except Exception:  # noqa: BLE001
            self._hotkeys = None

    def panic_stop(self) -> None:
        self.click_engine.stop()
        self.swipe_engine.stop()
        self.player.stop()
        if self.recorder.is_recording():
            self.recorder.stop()
            self.record_btn.config(text="开始录制 (F9)")
        self.click_status.set("已紧急停止")
        self.swipe_status.set("已紧急停止")
        self.play_status.set("已紧急停止")

    def _on_close(self) -> None:
        self.panic_stop()
        if getattr(self, "_hotkeys", None) is not None:
            try:
                self._hotkeys.stop()
            except Exception:  # noqa: BLE001
                pass
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    AutoClickerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
