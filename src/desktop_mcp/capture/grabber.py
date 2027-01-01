from __future__ import annotations

import logging
import threading
import time
import mss
import pyautogui
from PIL import Image

from desktop_mcp.capture.displays import DisplayGeometry, ensure_dpi_aware, list_displays
from desktop_mcp.capture.gate import (
    ChangeGate,
    apply_privacy_mask,
    downscale,
    encode_jpeg,
    overlay_cursor_and_grid,
)
from desktop_mcp.capture.ring_buffer import FramePacket, FrameRingBuffer
from desktop_mcp.config import CFG

logger = logging.getLogger(__name__)


class ScreenGrabber:
    def __init__(self, buffer: FrameRingBuffer, display_id: int | None = None) -> None:
        ensure_dpi_aware()
        self.buffer = buffer
        displays = list_displays()
        target_id = display_id or CFG.monitor_index
        self.display: DisplayGeometry | None = next(
            (d for d in displays if d.display_id == target_id), None
        )
        if self.display is None:
            available = ", ".join(str(display.display_id) for display in displays) or "none"
            raise ValueError(
                f"Monitor index {target_id} is unavailable; detected monitor indexes: {available}"
            )
        # Sensitive threshold (0.25) detects small UI toggles like radio buttons immediately
        self.gate = ChangeGate(threshold=0.25, heartbeat_s=2.0)
        self.allowed_boxes: list[tuple[int, int, int, int]] | None = None
        self.redacted_boxes: list[tuple[int, int, int, int]] | None = None
        self._last_cursor: tuple[int, int] | None = None
        self._cursor_probe_failed = False
        self._request_lock = threading.Lock()
        self._requested_frame_id = 0
        self._completed_frame_id = 0
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def request_frame(self) -> int:
        """Requests a fresh frame, bypassing the change gate once it is captured."""
        with self._request_lock:
            self._requested_frame_id += 1
            request_id = self._requested_frame_id
        self._wake.set()
        return request_id

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._wake.clear()
        self._thread = threading.Thread(target=self._run, name="mcp-grabber", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    def _cursor_position(self) -> tuple[int, int] | None:
        try:
            pos = pyautogui.position()
        except Exception:
            if not self._cursor_probe_failed:
                logger.exception("Could not read the mouse position; continuing without its overlay.")
                self._cursor_probe_failed = True
            return None

        if self._cursor_probe_failed:
            logger.info("Mouse position queries recovered.")
            self._cursor_probe_failed = False
        return int(pos.x), int(pos.y)

    def _capture_once(self, sct: mss.MSS, mon_rect: dict[str, int], period: float) -> None:
        with self._request_lock:
            capture_request_id = self._requested_frame_id
            force_capture = capture_request_id > self._completed_frame_id

        t0 = time.monotonic()
        raw = sct.grab(mon_rect)
        grab_ms = round((time.monotonic() - t0) * 1000, 1)

        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        scaled = downscale(img, CFG.max_width)
        cur_cursor = self._cursor_position()
        cursor_moved = cur_cursor != self._last_cursor

        keep, changed, score = self.gate.check(scaled, t0)
        if not keep and not cursor_moved and not force_capture:
            self.buffer.touch_verified(t0)
        else:
            self._last_cursor = cur_cursor
            t_enc = time.monotonic()
            annotated = overlay_cursor_and_grid(
                scaled,
                self.display.x,
                self.display.y,
                self.display.width,
                self.display.height,
                cur_cursor,
            )
            masked = apply_privacy_mask(annotated, self.allowed_boxes, self.redacted_boxes)
            jpeg = encode_jpeg(masked, CFG.jpeg_quality)
            encode_ms = round((time.monotonic() - t_enc) * 1000, 1)

            self.buffer.push(
                FramePacket(
                    frame_id=0,
                    captured_t=t0,
                    verified_t=t0,
                    jpeg_bytes=jpeg,
                    stream_width=masked.width,
                    stream_height=masked.height,
                    display=self.display,
                    changed=changed or cursor_moved,
                    diff_score=round(score, 2),
                    grab_ms=grab_ms,
                    encode_ms=encode_ms,
                    request_id=capture_request_id if force_capture else 0,
                )
            )
            if force_capture:
                with self._request_lock:
                    self._completed_frame_id = max(
                        self._completed_frame_id, capture_request_id
                    )

        wait_s = max(0.0, period - (time.monotonic() - t0))
        if wait_s > 0:
            self._wake.wait(wait_s)
        self._wake.clear()

    def _run(self) -> None:
        period = 1.0 / max(1, CFG.target_fps)
        mon_rect = {
            "left": self.display.x,
            "top": self.display.y,
            "width": self.display.width,
            "height": self.display.height,
        }
        failures = 0
        while not self._stop.is_set():
            try:
                with mss.mss() as sct:
                    while not self._stop.is_set():
                        self._capture_once(sct, mon_rect, period)
                        if failures:
                            logger.info("Screen capture recovered after %d failure(s).", failures)
                            failures = 0
            except Exception as exc:
                failures += 1
                if failures == 1 or failures & (failures - 1) == 0:
                    logger.exception(
                        "Screen capture failed (attempt %d); retrying.", failures
                    )
                else:
                    logger.warning("Screen capture still failing (attempt %d): %s", failures, exc)
                self._stop.wait(min(0.1 * (2 ** min(failures - 1, 3)), 0.8))