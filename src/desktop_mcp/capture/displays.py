from __future__ import annotations

import ctypes
import platform
from dataclasses import dataclass
import mss


@dataclass(frozen=True)
class DisplayGeometry:
    display_id: int
    x: int          # Virtual screen top-left X (can be negative on secondary monitors)
    y: int          # Virtual screen top-left Y
    width: int      # Physical pixel width
    height: int     # Physical pixel height
    is_main: bool


def ensure_dpi_aware() -> None:
    """Prevents Windows DPI virtualization from misaligning mss and pyautogui coordinates."""
    if platform.system() != "Windows":
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()


def list_displays() -> list[DisplayGeometry]:
    ensure_dpi_aware()
    displays: list[DisplayGeometry] = []
    with mss.mss() as sct:
        # Index 0 is the combined virtual desktop; 1..N are individual monitors
        for idx, mon in enumerate(sct.monitors[1:], start=1):
            displays.append(
                DisplayGeometry(
                    display_id=idx,
                    x=int(mon["left"]),
                    y=int(mon["top"]),
                    width=int(mon["width"]),
                    height=int(mon["height"]),
                    is_main=(mon["left"] == 0 and mon["top"] == 0),
                )
            )
    return displays