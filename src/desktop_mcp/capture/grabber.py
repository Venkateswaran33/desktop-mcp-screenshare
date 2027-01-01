from __future__ import annotations

import threading
import time
import mss
from PIL import Image

from desktop_mcp.capture.displays import DisplayGeometry, ensure_dpi_aware, list_displays
from desktop_mcp.capture.gate import ChangeGate, apply_privacy_mask, downscale, encode_jpeg
from desktop_mcp.capture.ring_buffer import FramePacket, FrameRingBuffer
from desktop_mcp.config import CFG


class ScreenGrabber:
    def __init__(self, buffer: FrameRingBuffer, display_id: int | None = None) -> None:
        ensure_dpi_aware()
        self.buffer = buffer
        displays = list_displays()
        target_id = display_id or CFG.monitor_index
        self.display: DisplayGeometry = next(
            (d for d in displays if d.display_id == target_id), displays[0]
        )
        self.gate = ChangeGate(threshold=1.5, heartbeat_s=2.0)
        self.allowed_boxes: list[tuple[int, int, int, int]] | None = None
        self.redacted_boxes: list[tuple[int, int, int, int]] | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="mcp-grabber", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    def _run(self) -> None:
        period = 1.0 / max(1, CFG.target_fps)
        mon_rect = {
            "left": self.display.x,
            "top": self.display.y,
            "width": self.display.width,
            "height": self.display.height,
        }
        with mss.mss() as sct:
            while not self._stop.is_set():
                t0 = time.monotonic()
                raw = sct.grab(mon_rect)
                grab_ms = round((time.monotonic() - t0) * 1000, 1)

                img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                scaled = downscale(img, CFG.max_width)

                keep, changed, score = self.gate.check(scaled, t0)
                if not keep:
                    self.buffer.touch_verified(t0)
                else:
                    t_enc = time.monotonic()
                    masked = apply_privacy_mask(scaled, self.allowed_boxes, self.redacted_boxes)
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
                            changed=changed,
                            diff_score=round(score, 2),
                            grab_ms=grab_ms,
                            encode_ms=encode_ms,
                        )
                    )

                elapsed = time.monotonic() - t0
                self._stop.wait(max(0.0, period - elapsed))