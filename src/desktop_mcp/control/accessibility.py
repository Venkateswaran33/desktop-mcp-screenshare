from __future__ import annotations

import platform
import time
from typing import Any

from desktop_mcp.capture.displays import ensure_dpi_aware
from desktop_mcp.capture.ring_buffer import FramePacket

INTERACTIVE_ROLES = {
    "ButtonControl": "Button",
    "RadioButtonControl": "RadioButton",
    "CheckBoxControl": "CheckBox",
    "EditControl": "Edit",
    "ComboBoxControl": "ComboBox",
    "HyperlinkControl": "Link",
    "MenuItemControl": "MenuItem",
    "TabItemControl": "TabItem",
    "ListItemControl": "ListItem",
    "ToggleButtonControl": "ToggleButton",
    "SliderControl": "Slider",
}


def _to_stream_coords(
    native_x: int, native_y: int, packet: FramePacket
) -> tuple[int, int] | None:
    """Converts native OS virtual-screen coordinates into stream image coordinates."""
    disp = packet.display
    if not (disp.x <= native_x < disp.x + disp.width and disp.y <= native_y < disp.y + disp.height):
        return None
    norm_x = (native_x - disp.x) / float(disp.width)
    norm_y = (native_y - disp.y) / float(disp.height)
    sx = int(round(norm_x * packet.stream_width))
    sy = int(round(norm_y * packet.stream_height))
    return (
        max(0, min(packet.stream_width - 1, sx)),
        max(0, min(packet.stream_height - 1, sy)),
    )


def get_ui_elements(
    packet: FramePacket,
    role_filter: str | None = None,
    name_query: str | None = None,
    max_elements: int = 80,
    max_depth: int = 12,
    timeout_s: float = 0.6,
) -> list[dict[str, Any]]:
    """Inspects interactive UI controls in the active foreground window and maps their centers to stream coordinates."""
    if platform.system() != "Windows":
        raise RuntimeError("UI Automation tree inspection is currently supported on Windows.")

    ensure_dpi_aware()
    import uiautomation as auto

    role_needle = role_filter.strip().lower() if role_filter else None
    name_needle = name_query.strip().lower() if name_query else None

    root = auto.GetForegroundControl()
    if root is None:
        return []

    results: list[dict[str, Any]] = []
    seen_centers: set[tuple[str, str, int, int]] = set()
    deadline = time.monotonic() + timeout_s

    # Iterative BFS with depth tracking so deep DOM trees never hang
    queue: list[tuple[Any, int]] = [(root, 0)]
    while queue and len(results) < max_elements and time.monotonic() < deadline:
        ctrl, depth = queue.pop(0)
        if depth > max_depth:
            continue

        try:
            if ctrl.IsOffscreen:
                continue

            ctrl_type = ctrl.ControlTypeName
            friendly_role = INTERACTIVE_ROLES.get(ctrl_type)

            if friendly_role is not None:
                raw_name = (ctrl.Name or "").strip()
                # Fall back to LegacyIAccessible Value/Description if Name is empty
                if not raw_name:
                    try:
                        val = ctrl.GetValuePattern().Value
                        raw_name = (val or "").strip()
                    except Exception:
                        pass

                rect = ctrl.BoundingRectangle
                if rect and rect.width() > 2 and rect.height() > 2 and raw_name:
                    role_ok = not role_needle or role_needle in friendly_role.lower()
                    name_ok = not name_needle or name_needle in raw_name.lower()

                    if role_ok and name_ok:
                        cx_native = int((rect.left + rect.right) // 2)
                        cy_native = int((rect.top + rect.bottom) // 2)
                        stream_pt = _to_stream_coords(cx_native, cy_native, packet)
                        if stream_pt is not None:
                            dedup_key = (friendly_role, raw_name, stream_pt[0], stream_pt[1])
                            if dedup_key not in seen_centers:
                                seen_centers.add(dedup_key)
                                results.append(
                                    {
                                        "role": friendly_role,
                                        "name": raw_name[:120],
                                        "x": stream_pt[0],
                                        "y": stream_pt[1],
                                    }
                                )

            if depth < max_depth:
                for child in ctrl.GetChildren():
                    queue.append((child, depth + 1))
        except Exception:
            continue

    return results