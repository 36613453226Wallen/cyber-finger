"""核心逻辑单元测试（使用 FakeBackend，无需图形界面/真实设备）。"""

import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from autoclicker.backends import FakeBackend, deserialize_key, serialize_key
from autoclicker.engine import (
    ClickEngine,
    MacroPlayer,
    MacroRecorder,
    SwipeEngine,
)


def wait_until(predicate, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class ClickEngineTest(unittest.TestCase):
    def test_fixed_count_clicks(self):
        backend = FakeBackend()
        done = threading.Event()
        engine = ClickEngine(backend, on_finish=lambda n: done.set())
        engine.start(interval_ms=5, button="left", count=3)
        self.assertTrue(done.wait(3.0))
        self.assertEqual(backend.count("click"), 3)
        self.assertEqual(engine.count, 3)

    def test_fixed_position(self):
        backend = FakeBackend(start=(0, 0))
        done = threading.Event()
        engine = ClickEngine(backend, on_finish=lambda n: done.set())
        engine.start(interval_ms=1, button="right", count=1, position=(123, 456))
        self.assertTrue(done.wait(3.0))
        self.assertEqual(backend.get_position(), (123, 456))
        self.assertIn(("click", "right", 123, 456), backend.events)

    def test_stop_infinite(self):
        backend = FakeBackend()
        engine = ClickEngine(backend)
        engine.start(interval_ms=5, count=0)
        self.assertTrue(wait_until(lambda: backend.count("click") >= 2))
        engine.stop()
        self.assertTrue(wait_until(lambda: not engine.is_running()))


class SwipeEngineTest(unittest.TestCase):
    def test_end_point_cardinal(self):
        end = SwipeEngine.compute_end((100, 100), "right", 50)
        self.assertEqual(end, (150, 100))
        end = SwipeEngine.compute_end((100, 100), "up", 40)
        self.assertEqual(end, (100, 60))

    def test_end_point_diagonal_distance(self):
        # 对角线的真实位移长度应等于 distance。
        start = (0, 0)
        end = SwipeEngine.compute_end(start, "down_right", 100)
        dist = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
        self.assertAlmostEqual(dist, 100, delta=1.0)

    def test_drag_presses_and_releases(self):
        backend = FakeBackend(start=(500, 500))
        engine = SwipeEngine(backend)
        start, end = engine.do_swipe("left", distance=100, duration_ms=0, drag=True, steps=5)
        self.assertEqual(end, (400, 500))
        kinds = [e[0] for e in backend.events]
        self.assertEqual(kinds[0], "move")   # 回到起点
        self.assertIn("down", kinds)
        self.assertIn("up", kinds)
        self.assertLess(kinds.index("down"), kinds.index("up"))
        self.assertEqual(backend.get_position(), (400, 500))

    def test_move_only_no_buttons(self):
        backend = FakeBackend(start=(500, 500))
        engine = SwipeEngine(backend)
        engine.do_swipe("up", distance=60, duration_ms=0, drag=False, steps=6)
        kinds = [e[0] for e in backend.events]
        self.assertNotIn("down", kinds)
        self.assertNotIn("up", kinds)
        self.assertEqual(backend.get_position(), (500, 440))


class MacroTest(unittest.TestCase):
    def _record_manually(self):
        from pynput.keyboard import KeyCode

        rec = MacroRecorder()
        rec._recording = True
        rec._last_time = time.time()
        rec.on_move(10, 10)
        rec.on_click(10, 10, type("B", (), {"name": "left"}), True)
        rec.on_click(10, 10, type("B", (), {"name": "left"}), False)
        rec.on_press(KeyCode.from_char("a"))
        rec.on_release(KeyCode.from_char("a"))
        rec._recording = False
        return rec

    def test_recorder_collects_events(self):
        rec = self._record_manually()
        types = [e["type"] for e in rec.events]
        self.assertEqual(types, ["move", "click", "click", "key", "key"])
        self.assertEqual(rec.events[1]["button"], "left")
        self.assertTrue(rec.events[1]["pressed"])
        self.assertEqual(rec.events[3]["key"], "c:a")

    def test_ignore_keys(self):
        from pynput.keyboard import KeyCode

        rec = MacroRecorder(ignore_keys={"c:x"})
        rec._recording = True
        rec._last_time = time.time()
        rec.on_press(KeyCode.from_char("x"))
        self.assertEqual(rec.events, [])

    def test_player_applies_in_order_with_loops(self):
        backend = FakeBackend()
        events = [
            {"type": "move", "t": 0, "x": 5, "y": 6},
            {"type": "click", "t": 0, "x": 5, "y": 6, "button": "left", "pressed": True},
            {"type": "click", "t": 0, "x": 5, "y": 6, "button": "left", "pressed": False},
            {"type": "key", "t": 0, "key": "c:a", "pressed": True},
            {"type": "key", "t": 0, "key": "c:a", "pressed": False},
        ]
        done = threading.Event()
        player = MacroPlayer(backend, on_finish=lambda n: done.set())
        player.start(events, loop_count=2, loop_interval_ms=1, speed=10)
        self.assertTrue(done.wait(3.0))
        self.assertEqual(player.loops_done, 2)
        self.assertEqual(backend.count("down"), 2)
        self.assertEqual(backend.count("up"), 2)
        self.assertEqual(backend.count("key_down"), 2)


class KeySerializationTest(unittest.TestCase):
    def test_char_roundtrip(self):
        s = serialize_key(deserialize_key("c:a"))
        self.assertEqual(s, "c:a")

    def test_special_key_roundtrip(self):
        from pynput.keyboard import Key
        self.assertEqual(serialize_key(Key.enter), "k:enter")
        self.assertEqual(deserialize_key("k:enter"), Key.enter)


if __name__ == "__main__":
    unittest.main(verbosity=2)
