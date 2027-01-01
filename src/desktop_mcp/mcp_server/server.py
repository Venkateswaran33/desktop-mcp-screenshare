import io
import json
import platform
import time
from typing import Any
import mss
from PIL import Image

try:
    from mcp.server.mcpserver import MCPServer as FastMCP
    from mcp.server.mcpserver import Image as MCPImage
except ImportError:
    from mcp.server.fastmcp import FastMCP, Image as MCPImage

from desktop_mcp.capture.ring_buffer import FrameRingBuffer
from desktop_mcp.capture.grabber import ScreenGrabber
from desktop_mcp.capture.coordinates import to_native_coords
from desktop_mcp.stream.mjpeg_server import start_stream_server
from desktop_mcp.control import accessibility, executor
from desktop_mcp.config import CFG

mcp = FastMCP(
    "desktop-control",
    instructions=(
        "Desktop control workflow:\n"
        "1. Start each turn with `list_windows` (or `focus_window`) and `get_screen` to verify the active window and current state.\n"
        "2. For buttons, radio buttons, checkboxes, links, tabs, and text fields (forms, quizzes, dialogs), ALWAYS prefer "
        "`get_ui_elements`, `click_element`, and `fill_field` over raw pixel `click_at`.\n"
        "3. Use `zoom_region` + `click_at` only when `get_ui_elements` returns no matching control (such as Paint canvases or custom graphics).\n"
        "4. Use `run_actions` when chaining 2+ deterministic steps (e.g., focus -> paste -> enter) to avoid unnecessary round-trips."
    ),
)
buffer = FrameRingBuffer()
grabber = ScreenGrabber(buffer)


def _format_frame_response(pkt, status_msg: str) -> list:
    header = (
        f"{status_msg}\n"
        f"Stream Resolution: {pkt.stream_width}x{pkt.stream_height} "
        f"(Use coordinates within 0..{pkt.stream_width - 1} and 0..{pkt.stream_height - 1}; "
        f"red crosshair shows current cursor position)"
    )
    return [header, MCPImage(data=pkt.jpeg_bytes, format="jpeg")]


def _settle_and_capture(settle_s: float | None = None, max_wait_s: float = 1.0):
    """Waits for UI repaint and returns a freshly captured frame, even when pixels barely changed."""
    time.sleep(CFG.action_settle_delay if settle_s is None else settle_s)
    request_id = grabber.request_frame()
    return buffer.wait_for_request(request_id, timeout=max_wait_s)


@mcp.tool()
def get_screen() -> list:
    """Capture a fresh full-screen desktop frame with coordinate guides.

    Returns:
        - Stream resolution bounds: X in [0, width - 1], Y in [0, height - 1].
        - JPEG screenshot annotated with 100px red edge ruler ticks and a red crosshair at the live mouse cursor.

    When to use:
        - At the start of a task or turn to inspect the active screen before choosing an action.
        - Whenever you need to verify visual state without modifying anything.
    """
    pkt = _settle_and_capture(settle_s=0.0)
    return _format_frame_response(pkt, f"Frame #{pkt.frame_id} captured.")


@mcp.tool()
def zoom_region(x: int, y: int, radius: int = 200) -> list:
    """Capture a sharp 1:1 native-resolution crop centered at stream coordinates (x, y) without moving the cursor.

    Args:
        x: Horizontal center in full-screen stream coordinates.
        y: Vertical center in full-screen stream coordinates.
        radius: Half-size in native pixels (1..2000, default 200 -> 400x400px crop).

    When to use:
        - To read small text or inspect custom canvas graphics where `get_ui_elements` does not expose controls.
        - Important: Always pass full-screen stream coordinates (not crop-relative offsets) to `click_at`.
    """
    if not 1 <= radius <= 2000:
        raise ValueError("radius must be between 1 and 2000 pixels")

    baseline = buffer.get_latest()
    real_x, real_y = to_native_coords(x, y, baseline)

    left = max(baseline.display.x, real_x - radius)
    top = max(baseline.display.y, real_y - radius)
    width = min(baseline.display.width - (left - baseline.display.x), radius * 2)
    height = min(baseline.display.height - (top - baseline.display.y), radius * 2)

    with mss.mss() as sct:
        raw = sct.grab({"left": left, "top": top, "width": width, "height": height})
        crop = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    buf = io.BytesIO()
    crop.save(buf, format="JPEG", quality=85)
    msg = (
        f"1:1 Native Zoom around stream ({x}, {y}) -> OS ({real_x}, {real_y}). "
        f"Pass full-screen stream coordinates (0..{baseline.stream_width - 1}, 0..{baseline.stream_height - 1}) to click_at."
    )
    return [msg, MCPImage(data=buf.getvalue(), format="jpeg")]


@mcp.tool()
def get_ui_elements(
    role: str | None = None,
    name_query: str | None = None,
    max_elements: int = 80,
) -> str:
    """PRIMARY DISCOVERY TOOL: List interactive UI controls in the active foreground window with exact stream coordinates.

    Inspects the Windows UI Automation tree and returns matching controls (`Button`, `RadioButton`, `CheckBox`,
    `Edit`, `ComboBox`, `Link`, `TabItem`, `MenuItem`, `ListItem`, `ToggleButton`, `Slider`) with their
    accessible labels and exact center `(x, y)` coordinates in stream space.

    Args:
        role: Optional control type filter (e.g., 'Button', 'RadioButton', 'CheckBox', 'Edit', 'Link').
        name_query: Optional case-insensitive substring filter (e.g., 'Submit', 'Option B', 'Next').
        max_elements: Maximum controls to return (1..200, default 80).

    When to use:
        - Call this FIRST before `click_at` when answering quizzes, filling web forms, or navigating app dialogs.
        - Follow up with `click_element` or `fill_field` for exact center targeting without pixel guessing.
    """
    pkt = buffer.get_latest()
    elements = accessibility.get_ui_elements(
        pkt,
        role_filter=role,
        name_query=name_query,
        max_elements=max(1, min(200, max_elements)),
    )
    if not elements:
        return (
            "No matching interactive UI elements found in the foreground window. "
            "If using Chrome/Edge, ensure the page is focused or use get_screen() + click_at()."
        )
    lines = [f"[{el['role']}] \"{el['name']}\" at ({el['x']}, {el['y']})" for el in elements]
    return f"Found {len(elements)} interactive elements (stream coords):\n" + "\n".join(lines)


@mcp.tool()
def click_element(name: str, role: str | None = None, double_click: bool = False) -> list:
    """PRIMARY CLICK TOOL FOR UI CONTROLS: Locate an interactive control by label (`name`) and optional `role`, click its exact center, and return the updated screen.

    Prefer this over `click_at` for all buttons, radio buttons, checkboxes, links, menu items, and tabs.

    Args:
        name: Visible label or substring of the target control (e.g., 'Submit', 'Option B', 'Next').
        role: Optional role filter ('Button', 'RadioButton', 'CheckBox', 'Edit', 'Link', 'TabItem') to disambiguate matching labels.
        double_click: Set True to double-click the matched control.
    """
    baseline = buffer.get_latest()
    matches = accessibility.get_ui_elements(
        baseline,
        role_filter=role,
        name_query=name,
        max_elements=15,
    )
    if not matches:
        raise ValueError(
            f"No UI element matched name='{name}' (role={role}). "
            "Call get_ui_elements() to inspect available labels or use click_at(x, y)."
        )

    needle = name.strip().lower()
    matches.sort(key=lambda el: (el["name"].lower() != needle, len(el["name"])))
    target = matches[0]

    real_x, real_y = to_native_coords(target["x"], target["y"], baseline)
    executor.click(real_x, real_y, button="left", clicks=2 if double_click else 1)

    updated = _settle_and_capture()
    return _format_frame_response(
        updated,
        f"Clicked [{target['role']}] \"{target['name']}\" at stream ({target['x']}, {target['y']}) -> OS ({real_x}, {real_y}).",
    )


@mcp.tool()
def fill_field(
    name: str,
    text: str,
    clear_first: bool = True,
    press_enter: bool = False,
) -> list:
    """PRIMARY FORM-FILL TOOL: Locate a text input (`Edit` or `ComboBox`) by its accessible label/placeholder (`name`), focus it, clear it, paste `text`, and return the updated screen.

    Prefer this over `click_at` + `type_text` for all form inputs, search bars, and text boxes.

    Args:
        name: Visible label, placeholder, or aria-label substring of the input field (e.g., 'Email', 'Search', 'Username').
        text: Text to enter (supports Unicode, newlines, code, and special characters via clipboard paste).
        clear_first: If True (default), selects all existing text (Ctrl+A / Cmd+A) before pasting so old text is replaced.
        press_enter: If True, presses Enter after pasting to submit the input or form.
    """
    baseline = buffer.get_latest()

    matches = accessibility.get_ui_elements(
        baseline,
        role_filter="Edit",
        name_query=name,
        max_elements=15,
    )
    if not matches:
        matches = accessibility.get_ui_elements(
            baseline,
            role_filter="ComboBox",
            name_query=name,
            max_elements=15,
        )
    if not matches:
        raise ValueError(
            f"No editable input field matched name='{name}'. "
            "Call get_ui_elements(role='Edit') to inspect available field names or use click_at() + paste_text()."
        )

    needle = name.strip().lower()
    matches.sort(key=lambda el: (el["name"].lower() != needle, len(el["name"])))
    target = matches[0]

    real_x, real_y = to_native_coords(target["x"], target["y"], baseline)
    executor.click(real_x, real_y, button="left", clicks=1)
    time.sleep(0.05)

    if clear_first:
        mod_key = "command" if platform.system() == "Darwin" else "ctrl"
        executor.press_hotkey([mod_key, "a"])
        time.sleep(0.03)

    executor.paste_text(text, press_enter=press_enter)

    updated = _settle_and_capture()
    return _format_frame_response(
        updated,
        f"Filled [{target['role']}] \"{target['name']}\" at ({target['x']}, {target['y']}) with {len(text)} chars.",
    )


@mcp.tool()
def click_at(x: int, y: int, button: str = "left", double_click: bool = False) -> list:
    """FALLBACK PIXEL CLICK: Click raw (x, y) stream coordinates and return the updated screen.

    IMPORTANT: Do NOT use `click_at` first for standard buttons, radio buttons, checkboxes, links, or form inputs—
    use `get_ui_elements` + `click_element` (or `fill_field`) instead for exact center targeting.
    Use `click_at` only for custom canvases (like Paint), coordinates returned by `get_ui_elements`, or when UI Automation returns empty.

    Args:
        x: Horizontal pixel coordinate within [0, stream_width - 1].
        y: Vertical pixel coordinate within [0, stream_height - 1].
        button: 'left' (default), 'right', or 'middle'.
        double_click: Set True to double-click.
    """
    baseline = buffer.get_latest()
    real_x, real_y = to_native_coords(x, y, baseline)
    executor.click(real_x, real_y, button=button, clicks=2 if double_click else 1)

    updated = _settle_and_capture()
    return _format_frame_response(
        updated, f"Clicked ({x}, {y}) -> OS ({real_x}, {real_y})."
    )


@mcp.tool()
def type_text(text: str, press_enter: bool = False) -> list:
    """Type short ASCII keystrokes character-by-character into the already-focused control and return the updated screen.

    When to use:
        - Single-line ASCII inputs where physical keystroke events are required (e.g., Run dialog, terminal prompts).
        - For labeled form inputs, prefer `fill_field`. For multi-line, code, or Unicode text, prefer `paste_text`.

    Args:
        text: ASCII string to type.
        press_enter: Set True to press Enter immediately after typing.
    """
    executor.type_text(text, press_enter=press_enter)

    updated = _settle_and_capture()
    return _format_frame_response(updated, f"Typed {len(text)} characters.")


@mcp.tool()
def paste_text(text: str, press_enter: bool = False) -> list:
    """Paste text instantly via the system clipboard (Ctrl+V / Cmd+V) into the focused control and return the updated screen.

    When to use:
        - Multi-line text, code blocks, URLs with special characters, or Unicode/non-ASCII text.
        - For labeled form inputs, prefer `fill_field` (which focuses, clears, and pastes in one step).

    Args:
        text: Text payload to copy to clipboard and paste.
        press_enter: Set True to press Enter after pasting.
    """
    executor.paste_text(text, press_enter=press_enter)

    updated = _settle_and_capture()
    return _format_frame_response(updated, f"Pasted {len(text)} characters via clipboard.")


@mcp.tool()
def read_clipboard() -> str:
    """Read and return the current plain-text content of the system clipboard.

    When to use:
        - After selecting text on screen and calling `press_hotkey(['ctrl', 'c'])` to extract exact text without OCR errors.
    """
    content = executor.read_clipboard()
    return content if content else "(Clipboard is empty)"


@mcp.tool()
def press_hotkey(keys: list[str]) -> list:
    """Press a keyboard shortcut or navigation key combination and return the updated screen.

    Args:
        keys: List of lowercase key names pressed together (e.g., ['ctrl', 'c'], ['ctrl', 'a'], ['win', 'r'], ['pagedown'], ['enter'], ['tab']).

    Best practices:
        - Use ['pagedown'] or ['pageup'] for clean full-page scrolling in browsers and documents.
    """
    executor.press_hotkey(keys)

    updated = _settle_and_capture()
    return _format_frame_response(updated, f"Pressed hotkey: {'+'.join(keys)}.")


@mcp.tool()
def scroll(clicks: int, x: int | None = None, y: int | None = None) -> list:
    """Scroll vertically at optional stream coordinates and return the updated screen.

    Args:
        clicks: Scroll amount (negative = scroll down, positive = scroll up; e.g., -5 scrolls down ~300px on Windows).
        x: Optional horizontal stream coordinate to hover over before scrolling (required for scrollable sub-panels/iframes).
        y: Optional vertical stream coordinate to hover over before scrolling (must be supplied with `x`).
    """
    if (x is None) != (y is None):
        raise ValueError("x and y must be supplied together")
    baseline = buffer.get_latest()
    real_coords = to_native_coords(x, y, baseline) if (x is not None and y is not None) else (None, None)
    executor.scroll_screen(clicks, real_coords[0], real_coords[1])

    updated = _settle_and_capture()
    return _format_frame_response(updated, f"Scrolled {clicks} units.")


@mcp.tool()
def draw_strokes(strokes: list[list[list[int]]]) -> list:
    """Draw one or more continuous mouse-drag strokes on a canvas (e.g., Paint) in a single call and return the updated screen.

    Args:
        strokes: List of strokes, where each stroke is a list of [x, y] points in stream coordinates.
                 Best practice on Windows 11 Paint: pass 2-point straight segments `[[x0, y0], [x1, y1]]`
                 rather than long closed polylines so strokes do not collapse.
    """
    baseline = buffer.get_latest()
    for stroke in strokes:
        if len(stroke) >= 2:
            native_pts = [to_native_coords(pt[0], pt[1], baseline) for pt in stroke]
            executor.drag_path(native_pts)

    updated = _settle_and_capture()
    return _format_frame_response(updated, f"Drew {len(strokes)} strokes.")


@mcp.tool()
def list_windows() -> str:
    """List all visible open application windows with their titles, bounding boxes, active status, and minimized state.

    When to use:
        - At the start of a turn to check which applications are open and which window currently has focus.
    """
    windows = executor.list_windows()
    return json.dumps(windows, indent=2)


@mcp.tool()
def focus_window(title_query: str) -> list:
    """Find a visible or minimized window matching `title_query` (case-insensitive substring), bring it to the foreground, and return the updated screen.

    Args:
        title_query: Substring of the target window's title (e.g., 'Chrome', 'Edge', 'Paint', 'Notepad').
    """
    focused_title = executor.focus_window(title_query)
    updated = _settle_and_capture(settle_s=0.15)
    return _format_frame_response(updated, f"Focused window: '{focused_title}'.")


@mcp.tool()
def run_actions(steps: list[dict[str, Any]]) -> list:
    """Execute a multi-step sequence of UI actions in a single round-trip and return ONLY the final settled screen.

    Use this to batch deterministic sequences (e.g., open Run dialog -> type app name -> press enter -> wait)
    without paying for intermediate screenshots. Max 25 steps per call.

    Supported step objects:
        - {"action": "click", "x": 500, "y": 300, "button": "left", "double_click": false}
        - {"action": "type", "text": "hello", "press_enter": false}
        - {"action": "paste", "text": "multi-line or unicode text", "press_enter": true}
        - {"action": "hotkey", "keys": ["ctrl", "a"]}
        - {"action": "scroll", "clicks": -5, "x": 500, "y": 400}
        - {"action": "wait", "seconds": 0.5}
    """
    if not steps:
        raise ValueError("steps list cannot be empty")
    if len(steps) > 25:
        raise ValueError("Maximum 25 steps allowed per run_actions call")

    baseline = buffer.get_latest()
    executed_summary: list[str] = []

    for idx, step in enumerate(steps, start=1):
        act = str(step.get("action", "")).strip().lower()
        if act == "click":
            x, y = int(step["x"]), int(step["y"])
            real_x, real_y = to_native_coords(x, y, baseline)
            executor.click(
                real_x,
                real_y,
                button=str(step.get("button", "left")),
                clicks=2 if step.get("double_click") else 1,
            )
            executed_summary.append(f"{idx}:click({x},{y})")
        elif act == "type":
            executor.type_text(str(step["text"]), press_enter=bool(step.get("press_enter", False)))
            executed_summary.append(f"{idx}:type")
        elif act == "paste":
            executor.paste_text(str(step["text"]), press_enter=bool(step.get("press_enter", False)))
            executed_summary.append(f"{idx}:paste")
        elif act == "hotkey":
            keys = [str(k) for k in step["keys"]]
            executor.press_hotkey(keys)
            executed_summary.append(f"{idx}:hotkey({'+'.join(keys)})")
        elif act == "scroll":
            sx = int(step["x"]) if step.get("x") is not None else None
            sy = int(step["y"]) if step.get("y") is not None else None
            real_coords = to_native_coords(sx, sy, baseline) if (sx is not None and sy is not None) else (None, None)
            executor.scroll_screen(int(step["clicks"]), real_coords[0], real_coords[1])
            executed_summary.append(f"{idx}:scroll({step['clicks']})")
        elif act == "wait":
            delay = max(0.0, min(10.0, float(step.get("seconds", 0.25))))
            time.sleep(delay)
            executed_summary.append(f"{idx}:wait({delay}s)")
        else:
            raise ValueError(f"Unsupported action '{act}' at step {idx}")

        if idx < len(steps) and act != "wait":
            time.sleep(0.05)

    updated = _settle_and_capture()
    return _format_frame_response(
        updated, f"Executed {len(steps)} actions ({', '.join(executed_summary)})."
    )


def run() -> None:
    grabber.start()
    start_stream_server(buffer)
    mcp.run(transport="stdio")