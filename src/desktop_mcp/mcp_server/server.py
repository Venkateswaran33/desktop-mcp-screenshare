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
        f"(Use coordinates within 0..{pkt.stream_width - 1} and 0..{pkt.stream_height - 1})"
    )
    return [header, MCPImage(data=pkt.jpeg_bytes, format="jpeg")]


@mcp.tool()
def get_screen() -> list:
    """Returns the latest live screen frame and its coordinate bounds."""
    pkt = buffer.get_latest()
    return _format_frame_response(pkt, f"Frame #{pkt.frame_id} captured.")


@mcp.tool()
def click_at(x: int, y: int, button: str = "left", double_click: bool = False) -> list:
    """Clicks at (x, y) in the shared screen coordinates and returns the updated screen."""
    baseline = buffer.get_latest()
    real_x, real_y = to_native_coords(x, y, baseline)
    executor.click(real_x, real_y, button=button, clicks=2 if double_click else 1)

    updated = buffer.wait_for_change(baseline.frame_id, timeout=CFG.action_settle_delay + 0.5)
    return _format_frame_response(
        updated, f"Clicked ({x}, {y}) -> OS ({real_x}, {real_y})."
    )


@mcp.tool()
def type_text(text: str, press_enter: bool = False) -> list:
    """Types text into the currently focused window and returns the updated screen."""
    baseline = buffer.get_latest()
    executor.type_text(text, press_enter=press_enter)

    updated = buffer.wait_for_change(baseline.frame_id, timeout=CFG.action_settle_delay + 0.5)
    return _format_frame_response(updated, f"Typed {len(text)} characters.")


@mcp.tool()
def press_hotkey(keys: list[str]) -> list:
    """Presses a keyboard shortcut like ['ctrl', 's'] or ['command', 'space']."""
    baseline = buffer.get_latest()
    executor.press_hotkey(keys)

    updated = buffer.wait_for_change(baseline.frame_id, timeout=CFG.action_settle_delay + 0.7)
    return _format_frame_response(updated, f"Pressed hotkey: {'+'.join(keys)}.")


@mcp.tool()
def scroll(clicks: int, x: int | None = None, y: int | None = None) -> list:
    """Scrolls vertically (positive = up, negative = down) and returns the updated screen."""
    baseline = buffer.get_latest()
    real_coords = to_native_coords(x, y, baseline) if (x is not None and y is not None) else (None, None)
    executor.scroll_screen(clicks, real_coords[0], real_coords[1])

    updated = buffer.wait_for_change(baseline.frame_id, timeout=CFG.action_settle_delay + 0.4)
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

    updated = buffer.wait_for_change(baseline.frame_id, timeout=CFG.action_settle_delay + 0.5)
    return _format_frame_response(updated, f"Drew {len(strokes)} strokes.")

def run() -> None:
    grabber.start()
    start_stream_server(buffer)
    mcp.run(transport="stdio")