"""输入后端（Input backends）。

将“如何真正操作鼠标/键盘”与“连点/滑动/录制回放的逻辑”解耦，
这样核心逻辑可以在没有图形界面的环境里用假后端（FakeBackend）做单元测试。
"""

from __future__ import annotations

import threading
from typing import List, Optional, Tuple


class InputBackend:
    """输入后端接口。所有坐标均为屏幕绝对像素坐标。"""

    def move_to(self, x: float, y: float) -> None:
        raise NotImplementedError

    def get_position(self) -> Tuple[int, int]:
        raise NotImplementedError

    def mouse_down(self, button: str = "left") -> None:
        raise NotImplementedError

    def mouse_up(self, button: str = "left") -> None:
        raise NotImplementedError

    def click(self, button: str = "left") -> None:
        self.mouse_down(button)
        self.mouse_up(button)

    def scroll(self, dx: int, dy: int) -> None:
        raise NotImplementedError

    def key_down(self, key: str) -> None:
        raise NotImplementedError

    def key_up(self, key: str) -> None:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# 键位序列化：把 pynput 的按键对象转成可保存的字符串，回放时再还原。
# ---------------------------------------------------------------------------
def serialize_key(key) -> str:
    """把 pynput 按键对象序列化为字符串。"""
    from pynput.keyboard import Key, KeyCode

    if isinstance(key, KeyCode):
        if key.char is not None:
            return "c:" + key.char
        if key.vk is not None:
            return "vk:" + str(key.vk)
        return "c:?"
    if isinstance(key, Key):
        return "k:" + key.name
    return "k:" + str(key)


def deserialize_key(text: str):
    """把序列化字符串还原为 pynput 按键对象。"""
    from pynput.keyboard import Key, KeyCode

    kind, _, value = text.partition(":")
    if kind == "c":
        return KeyCode.from_char(value)
    if kind == "vk":
        return KeyCode.from_vk(int(value))
    if kind == "k":
        return getattr(Key, value, None) or KeyCode.from_char(value)
    return KeyCode.from_char(text)


class PynputBackend(InputBackend):
    """基于 pynput 的真实后端，实际驱动系统鼠标与键盘。"""

    def __init__(self) -> None:
        from pynput.mouse import Button, Controller as MouseController
        from pynput.keyboard import Controller as KeyboardController

        self._mouse = MouseController()
        self._keyboard = KeyboardController()
        self._buttons = {
            "left": Button.left,
            "right": Button.right,
            "middle": Button.middle,
        }

    def move_to(self, x: float, y: float) -> None:
        self._mouse.position = (int(round(x)), int(round(y)))

    def get_position(self) -> Tuple[int, int]:
        x, y = self._mouse.position
        return int(x), int(y)

    def mouse_down(self, button: str = "left") -> None:
        self._mouse.press(self._buttons.get(button, self._buttons["left"]))

    def mouse_up(self, button: str = "left") -> None:
        self._mouse.release(self._buttons.get(button, self._buttons["left"]))

    def scroll(self, dx: int, dy: int) -> None:
        self._mouse.scroll(dx, dy)

    def key_down(self, key: str) -> None:
        self._keyboard.press(deserialize_key(key))

    def key_up(self, key: str) -> None:
        self._keyboard.release(deserialize_key(key))


class FakeBackend(InputBackend):
    """用于单元测试的假后端：不触碰真实设备，只记录动作。"""

    def __init__(self, start: Tuple[int, int] = (0, 0)) -> None:
        self._pos = list(start)
        self.events: List[tuple] = []
        self._lock = threading.Lock()

    def _log(self, *event) -> None:
        with self._lock:
            self.events.append(event)

    def move_to(self, x: float, y: float) -> None:
        self._pos = [int(round(x)), int(round(y))]
        self._log("move", self._pos[0], self._pos[1])

    def get_position(self) -> Tuple[int, int]:
        return int(self._pos[0]), int(self._pos[1])

    def mouse_down(self, button: str = "left") -> None:
        self._log("down", button, self._pos[0], self._pos[1])

    def mouse_up(self, button: str = "left") -> None:
        self._log("up", button, self._pos[0], self._pos[1])

    def click(self, button: str = "left") -> None:
        self._log("click", button, self._pos[0], self._pos[1])

    def scroll(self, dx: int, dy: int) -> None:
        self._log("scroll", dx, dy)

    def key_down(self, key: str) -> None:
        self._log("key_down", key)

    def key_up(self, key: str) -> None:
        self._log("key_up", key)

    def count(self, kind: str) -> int:
        with self._lock:
            return sum(1 for e in self.events if e[0] == kind)
