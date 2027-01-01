import importlib
import os
import sys
import threading
import types
import unittest
from unittest.mock import MagicMock, call, patch

from desktop_mcp.capture.coordinates import to_native_coords
from desktop_mcp.capture.displays import DisplayGeometry
from desktop_mcp.capture.gate import overlay_cursor_and_grid
from desktop_mcp.capture.ring_buffer import FramePacket, FrameRingBuffer
from desktop_mcp.config import _bool_setting, _float_setting, _int_setting
from PIL import Image


def _load_executor_with_mocked_pyautogui():
    pyautogui = types.ModuleType("pyautogui")
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.1
    for name in ("click", "moveTo", "mouseDown", "mouseUp", "write", "press", "hotkey", "scroll"):
        setattr(pyautogui, name, MagicMock())
    with patch.dict(sys.modules, {"pyautogui": pyautogui}):
        executor = importlib.import_module("desktop_mcp.control.executor")
    return executor, pyautogui


def _packet(request_id=0):
    display = DisplayGeometry(1, -1920, 0, 1920, 1080, False)
    return FramePacket(
        frame_id=1,
        captured_t=0.0,
        verified_t=0.0,
        jpeg_bytes=b"",
        stream_width=960,
        stream_height=540,
        display=display,
        changed=False,
        diff_score=0.0,
        grab_ms=0.0,
        encode_ms=0.0,
        request_id=request_id,
    )


class CoordinateTests(unittest.TestCase):
    def test_maps_stream_edges_to_physical_display_edges(self):
        packet = _packet()
        self.assertEqual(to_native_coords(0, 0, packet), (-1920, 0))
        self.assertEqual(to_native_coords(959, 539, packet), (-1, 1079))

    def test_cursor_overlay_maps_display_edge_to_frame_edge(self):
        image = Image.new("RGB", (100, 100), "black")
        rendered = overlay_cursor_and_grid(image, 0, 0, 100, 100, (99, 99))
        self.assertEqual(rendered.getpixel((99, 99)), (255, 0, 0))


class FrameBufferTests(unittest.TestCase):
    def test_wait_for_request_returns_acknowledged_frame(self):
        buffer = FrameRingBuffer()
        packet = _packet(request_id=4)
        buffer.push(packet)
        self.assertIs(buffer.wait_for_request(4, timeout=0.01), packet)

    def test_wait_for_request_raises_on_timeout(self):
        with self.assertRaises(TimeoutError):
            FrameRingBuffer().wait_for_request(1, timeout=0.001)


class CaptureWorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pyautogui = types.ModuleType("pyautogui")
        pyautogui.position = MagicMock()
        with patch.dict(sys.modules, {"pyautogui": pyautogui}):
            cls.grabber_module = importlib.import_module("desktop_mcp.capture.grabber")
        cls.pyautogui = pyautogui

    def test_cursor_probe_failure_is_logged_without_failing_capture(self):
        grabber = self.grabber_module.ScreenGrabber.__new__(
            self.grabber_module.ScreenGrabber
        )
        grabber._cursor_probe_failed = False

        with patch.object(self.pyautogui, "position", side_effect=RuntimeError("cursor unavailable")):
            with self.assertLogs("desktop_mcp.capture.grabber", level="ERROR"):
                self.assertIsNone(grabber._cursor_position())

        self.assertTrue(grabber._cursor_probe_failed)

    def test_capture_worker_retries_after_a_transient_frame_failure(self):
        grabber = self.grabber_module.ScreenGrabber.__new__(
            self.grabber_module.ScreenGrabber
        )
        grabber.display = DisplayGeometry(1, 0, 0, 100, 100, True)
        grabber._stop = threading.Event()
        calls = 0

        class FakeMSS:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def capture_once(_sct, _rect, _period):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("temporary capture failure")
            grabber._stop.set()

        grabber._capture_once = capture_once
        with patch.object(self.grabber_module.mss, "mss", return_value=FakeMSS()):
            with self.assertLogs("desktop_mcp.capture.grabber", level="ERROR"):
                grabber._run()

        self.assertEqual(calls, 2)


class ConfigurationTests(unittest.TestCase):
    def test_settings_validate_values_instead_of_silently_accepting_them(self):
        with patch.dict(os.environ, {"TEST_INT": "61", "TEST_FLOAT": "0.12", "TEST_BOOL": "maybe"}):
            with self.assertRaisesRegex(ValueError, "TEST_INT"):
                _int_setting("TEST_INT", 15, 1, 60)
            self.assertEqual(_float_setting("TEST_FLOAT", 0.0, 0.0, 2.0), 0.12)
            with self.assertRaisesRegex(ValueError, "TEST_BOOL"):
                _bool_setting("TEST_BOOL", True)


class InputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.executor, cls.pyautogui = _load_executor_with_mocked_pyautogui()

    def setUp(self):
        for name in ("click", "moveTo", "mouseDown", "mouseUp", "write", "press", "hotkey", "scroll"):
            getattr(self.pyautogui, name).reset_mock()

    def test_scroll_passes_wheel_steps_without_artificial_multiplier(self):
        self.executor.scroll_screen(-5)
        self.pyautogui.scroll.assert_called_once_with(-5)

    def test_drag_uses_interpolated_mouse_movement(self):
        self.executor.drag_path([(10, 10), (100, 100)])
        self.assertEqual(
            self.pyautogui.moveTo.call_args_list,
            [call(10, 10, duration=0.0), call(100, 100, duration=0.11)],
        )
        self.pyautogui.mouseDown.assert_called_once_with(button="left")
        self.pyautogui.mouseUp.assert_called_once_with(button="left")

    def test_secondary_monitor_coordinates_are_not_clamped_to_primary_size(self):
        self.executor.click(-1000, 300, clicks=1)
        self.pyautogui.click.assert_called_once_with(
            x=-1000, y=300, button="left", clicks=1, duration=0.0
        )


if __name__ == "__main__":
    unittest.main()
