import io
import time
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
from desktop_mcp.control import executor
from desktop_mcp.config import CFG

mcp = FastMCP("desktop-control")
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
    """Returns the latest live screen frame (with red cursor crosshair & 100px ruler ticks) and coordinate bounds."""
    pkt = buffer.get_latest()
    return _format_frame_response(pkt, f"Frame #{pkt.frame_id} captured.")


@mcp.tool()
def zoom_region(x: int, y: int, radius: int = 200) -> list:
    """Captures a sharp 1:1 native-resolution crop centered around stream coordinates (x, y)
    so small controls like quiz radio buttons, checkboxes, or dense text can be inspected accurately."""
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
def click_at(x: int, y: int, button: str = "left", double_click: bool = False) -> list:
    """Clicks at (x, y) in shared screen coordinates and returns the updated screen.
    Tip: For radio buttons or checkboxes, click the option text label directly and verify the red crosshair in the returned frame."""
    baseline = buffer.get_latest()
    real_x, real_y = to_native_coords(x, y, baseline)
    executor.click(real_x, real_y, button=button, clicks=2 if double_click else 1)

    updated = _settle_and_capture()
    return _format_frame_response(
        updated, f"Clicked ({x}, {y}) -> OS ({real_x}, {real_y})."
    )


@mcp.tool()
def type_text(text: str, press_enter: bool = False) -> list:
    """Types text into the currently focused window and returns the updated screen."""
    executor.type_text(text, press_enter=press_enter)

    updated = _settle_and_capture()
    return _format_frame_response(updated, f"Typed {len(text)} characters.")


@mcp.tool()
def press_hotkey(keys: list[str]) -> list:
    """Presses a keyboard shortcut or key like ['ctrl', 's'], ['win', 'r'], or ['pagedown']."""
    executor.press_hotkey(keys)

    updated = _settle_and_capture()
    return _format_frame_response(updated, f"Pressed hotkey: {'+'.join(keys)}.")


@mcp.tool()
def scroll(clicks: int, x: int | None = None, y: int | None = None) -> list:
    """Scrolls vertically (negative = down, positive = up; e.g., clicks=-5 scrolls down five wheel steps)."""
    if (x is None) != (y is None):
        raise ValueError("x and y must be supplied together")
    baseline = buffer.get_latest()
    real_coords = to_native_coords(x, y, baseline) if (x is not None and y is not None) else (None, None)
    executor.scroll_screen(clicks, real_coords[0], real_coords[1])

    updated = _settle_and_capture()
    return _format_frame_response(updated, f"Scrolled {clicks} units.")


@mcp.tool()
def draw_strokes(strokes: list[list[list[int]]]) -> list:
    """Draws multiple continuous strokes on screen.
    `strokes` is a list of strokes, where each stroke is a list of [x, y] points in stream coordinates.
    Example for two lines: [[[100, 100], [100, 200]], [[150, 100], [150, 200]]]
    """
    baseline = buffer.get_latest()
    for stroke in strokes:
        if len(stroke) >= 2:
            native_pts = [to_native_coords(pt[0], pt[1], baseline) for pt in stroke]
            executor.drag_path(native_pts)

    updated = _settle_and_capture()
    return _format_frame_response(updated, f"Drew {len(strokes)} strokes.")


def run() -> None:
    grabber.start()
    start_stream_server(buffer)
    mcp.run(transport="stdio")