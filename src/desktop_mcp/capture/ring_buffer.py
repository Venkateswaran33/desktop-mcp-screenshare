from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from desktop_mcp.capture.displays import DisplayGeometry


@dataclass
class FramePacket:
    frame_id: int
    captured_t: float
    verified_t: float          # Updated even when ChangeGate skips unchanged frames
    jpeg_bytes: bytes
    stream_width: int
    stream_height: int
    display: DisplayGeometry
    changed: bool
    diff_score: float
    grab_ms: float
    encode_ms: float


class FrameRingBuffer:
    def __init__(self) -> None:
        self._cond = threading.Condition(threading.Lock())
        self._latest: FramePacket | None = None
        self._counter = 0

    def push(self, packet: FramePacket) -> FramePacket:
        with self._cond:
            self._counter += 1
            packet.frame_id = self._counter
            self._latest = packet
            self._cond.notify_all()
            return packet

    def touch_verified(self, t: float) -> None:
        """Marks the current frame as freshly verified unchanged."""
        with self._cond:
            if self._latest is not None:
                self._latest.verified_t = t

    def get_latest(self, timeout: float = 2.0) -> FramePacket:
        with self._cond:
            if self._latest is None:
                self._cond.wait(timeout=timeout)
            if self._latest is None:
                raise RuntimeError("Capture thread has not produced any frames.")
            return self._latest

    def wait_for_change(self, baseline_id: int, timeout: float = 1.5) -> FramePacket:
        """Waits until ChangeGate accepts a new changed frame after `baseline_id`."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                cur = self._latest
                if cur is not None and cur.frame_id > baseline_id and cur.changed:
                    return cur
                rem = deadline - time.monotonic()
                if rem <= 0:
                    return self._latest  # type: ignore[return-value]
                self._cond.wait(timeout=min(rem, 0.05))