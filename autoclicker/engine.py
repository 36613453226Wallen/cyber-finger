"""核心逻辑引擎：连点、八方向滑动、录制与回放。

所有引擎都不直接依赖 pynput —— 它们通过 InputBackend 操作设备，
因此可以用 FakeBackend 在无界面环境下做单元测试。
"""

from __future__ import annotations

import math
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from .backends import InputBackend, serialize_key

# 八个方向对应的单位向量（屏幕坐标 y 轴向下为正）。
DIRECTIONS: Dict[str, Tuple[int, int]] = {
    "up": (0, -1),
    "down": (0, 1),
    "left": (-1, 0),
    "right": (1, 0),
    "up_left": (-1, -1),
    "up_right": (1, -1),
    "down_left": (-1, 1),
    "down_right": (1, 1),
}

# 方向的中文显示名。
DIRECTION_LABELS: Dict[str, str] = {
    "up_left": "左上", "up": "上", "up_right": "右上",
    "left": "左", "right": "右",
    "down_left": "左下", "down": "下", "down_right": "右下",
}


def _interruptible_sleep(stop: threading.Event, seconds: float) -> None:
    """可被中断的等待，保证“停止”按钮能及时生效。"""
    if seconds <= 0:
        return
    end = time.time() + seconds
    while not stop.is_set():
        remaining = end - time.time()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 0.02))


class ClickEngine:
    """连点引擎：以固定间隔重复点击。"""

    def __init__(
        self,
        backend: InputBackend,
        on_update: Optional[Callable[[int], None]] = None,
        on_finish: Optional[Callable[[int], None]] = None,
    ) -> None:
        self.backend = backend
        self.on_update = on_update
        self.on_finish = on_finish
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.count = 0

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(
        self,
        interval_ms: float,
        button: str = "left",
        count: int = 0,
        position: Optional[Tuple[int, int]] = None,
    ) -> bool:
        """开始连点。count<=0 表示一直点到手动停止。position=None 表示在当前鼠标位置点击。"""
        if self.is_running():
            return False
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run,
            args=(max(0.0, interval_ms / 1000.0), button, count, position),
            daemon=True,
        )
        self._thread.start()
        return True

    def _run(self, interval: float, button: str, count: int, position) -> None:
        self.count = 0
        while not self._stop.is_set():
            if position is not None:
                self.backend.move_to(*position)
            self.backend.click(button)
            self.count += 1
            if self.on_update:
                self.on_update(self.count)
            if count > 0 and self.count >= count:
                break
            _interruptible_sleep(self._stop, interval)
        if self.on_finish:
            self.on_finish(self.count)

    def stop(self) -> None:
        self._stop.set()


class SwipeEngine:
    """八方向滑动引擎：在当前位置朝指定方向滑动/拖拽，可循环。"""

    def __init__(
        self,
        backend: InputBackend,
        on_update: Optional[Callable[[int], None]] = None,
        on_finish: Optional[Callable[[int], None]] = None,
    ) -> None:
        self.backend = backend
        self.on_update = on_update
        self.on_finish = on_finish
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.count = 0

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @staticmethod
    def compute_end(
        start: Tuple[int, int], direction: str, distance: float
    ) -> Tuple[int, int]:
        """根据起点、方向和距离计算终点（对角线也保证真实位移等于 distance）。"""
        vx, vy = DIRECTIONS[direction]
        norm = math.hypot(vx, vy) or 1.0
        ux, uy = vx / norm, vy / norm
        return int(round(start[0] + ux * distance)), int(round(start[1] + uy * distance))

    def do_swipe(
        self,
        direction: str,
        distance: float,
        duration_ms: float,
        drag: bool = True,
        steps: Optional[int] = None,
    ) -> Tuple[Tuple[int, int], Tuple[int, int]]:
        """执行一次滑动。drag=True 时按住左键拖拽，False 时仅移动光标。"""
        start = self.backend.get_position()
        end = self.compute_end(start, direction, distance)
        if steps is None:
            steps = max(2, int(duration_ms / 10))
        step_delay = (duration_ms / 1000.0) / steps if steps else 0.0

        if drag:
            self.backend.move_to(*start)
            self.backend.mouse_down("left")
        try:
            for i in range(1, steps + 1):
                t = i / steps
                x = start[0] + (end[0] - start[0]) * t
                y = start[1] + (end[1] - start[1]) * t
                self.backend.move_to(x, y)
                if step_delay:
                    time.sleep(step_delay)
        finally:
            if drag:
                self.backend.mouse_up("left")
        return start, end

    def start(
        self,
        direction: str,
        distance: float,
        duration_ms: float,
        drag: bool = True,
        loop: bool = False,
        interval_ms: float = 500.0,
    ) -> bool:
        if self.is_running():
            return False
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run,
            args=(direction, distance, duration_ms, drag, loop, interval_ms / 1000.0),
            daemon=True,
        )
        self._thread.start()
        return True

    def _run(self, direction, distance, duration_ms, drag, loop, interval) -> None:
        self.count = 0
        while not self._stop.is_set():
            self.do_swipe(direction, distance, duration_ms, drag)
            self.count += 1
            if self.on_update:
                self.on_update(self.count)
            if not loop:
                break
            _interruptible_sleep(self._stop, interval)
        if self.on_finish:
            self.on_finish(self.count)

    def stop(self) -> None:
        self._stop.set()


class MacroRecorder:
    """录制鼠标与键盘操作，生成可回放的事件序列。"""

    def __init__(self, ignore_keys: Optional[set] = None, move_min_interval: float = 0.02) -> None:
        self.events: List[dict] = []
        self.ignore_keys = ignore_keys or set()
        self.move_min_interval = move_min_interval
        self._recording = False
        self._last_time = 0.0
        self._last_move_time = 0.0
        self._mouse_listener = None
        self._keyboard_listener = None

    def is_recording(self) -> bool:
        return self._recording

    def _dt(self) -> float:
        now = time.time()
        dt = now - self._last_time
        self._last_time = now
        return dt

    # --- 事件回调（也可被测试直接调用）---
    def on_move(self, x, y) -> None:
        if not self._recording:
            return
        now = time.time()
        if now - self._last_move_time < self.move_min_interval:
            return
        self._last_move_time = now
        self.events.append({"type": "move", "t": self._dt(), "x": int(x), "y": int(y)})

    def on_click(self, x, y, button, pressed) -> None:
        if not self._recording:
            return
        name = getattr(button, "name", str(button))
        self.events.append(
            {"type": "click", "t": self._dt(), "x": int(x), "y": int(y),
             "button": name, "pressed": bool(pressed)}
        )

    def on_scroll(self, x, y, dx, dy) -> None:
        if not self._recording:
            return
        self.events.append(
            {"type": "scroll", "t": self._dt(), "x": int(x), "y": int(y),
             "dx": int(dx), "dy": int(dy)}
        )

    def on_press(self, key) -> None:
        if not self._recording:
            return
        ks = serialize_key(key)
        if ks in self.ignore_keys:
            return
        self.events.append({"type": "key", "t": self._dt(), "key": ks, "pressed": True})

    def on_release(self, key) -> None:
        if not self._recording:
            return
        ks = serialize_key(key)
        if ks in self.ignore_keys:
            return
        self.events.append({"type": "key", "t": self._dt(), "key": ks, "pressed": False})

    def start(self) -> None:
        from pynput import keyboard, mouse

        self.events = []
        self._last_time = time.time()
        self._last_move_time = 0.0
        self._recording = True
        self._mouse_listener = mouse.Listener(
            on_move=self.on_move, on_click=self.on_click, on_scroll=self.on_scroll
        )
        self._keyboard_listener = keyboard.Listener(
            on_press=self.on_press, on_release=self.on_release
        )
        self._mouse_listener.start()
        self._keyboard_listener.start()

    def stop(self) -> List[dict]:
        self._recording = False
        for listener in (self._mouse_listener, self._keyboard_listener):
            if listener is not None:
                try:
                    listener.stop()
                except Exception:
                    pass
        self._mouse_listener = None
        self._keyboard_listener = None
        return self.events


class MacroPlayer:
    """回放录制好的事件序列，支持倍速与循环。"""

    def __init__(
        self,
        backend: InputBackend,
        on_update: Optional[Callable[[int], None]] = None,
        on_finish: Optional[Callable[[int], None]] = None,
    ) -> None:
        self.backend = backend
        self.on_update = on_update
        self.on_finish = on_finish
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.loops_done = 0

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(
        self,
        events: List[dict],
        loop_count: int = 1,
        loop_interval_ms: float = 500.0,
        speed: float = 1.0,
    ) -> bool:
        if self.is_running() or not events:
            return False
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run,
            args=(list(events), loop_count, loop_interval_ms / 1000.0, max(0.01, speed)),
            daemon=True,
        )
        self._thread.start()
        return True

    def _apply(self, ev: dict) -> None:
        kind = ev.get("type")
        if kind == "move":
            self.backend.move_to(ev["x"], ev["y"])
        elif kind == "click":
            self.backend.move_to(ev["x"], ev["y"])
            if ev.get("pressed"):
                self.backend.mouse_down(ev.get("button", "left"))
            else:
                self.backend.mouse_up(ev.get("button", "left"))
        elif kind == "scroll":
            self.backend.move_to(ev["x"], ev["y"])
            self.backend.scroll(ev.get("dx", 0), ev.get("dy", 0))
        elif kind == "key":
            if ev.get("pressed"):
                self.backend.key_down(ev["key"])
            else:
                self.backend.key_up(ev["key"])

    def _run(self, events, loop_count, loop_interval, speed) -> None:
        self.loops_done = 0
        while not self._stop.is_set():
            for ev in events:
                if self._stop.is_set():
                    break
                _interruptible_sleep(self._stop, ev.get("t", 0.0) / speed)
                if self._stop.is_set():
                    break
                self._apply(ev)
            self.loops_done += 1
            if self.on_update:
                self.on_update(self.loops_done)
            if loop_count > 0 and self.loops_done >= loop_count:
                break
            _interruptible_sleep(self._stop, loop_interval)
        if self.on_finish:
            self.on_finish(self.loops_done)

    def stop(self) -> None:
        self._stop.set()
