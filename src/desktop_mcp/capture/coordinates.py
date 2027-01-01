from desktop_mcp.capture.displays import ensure_dpi_aware
from desktop_mcp.capture.ring_buffer import FramePacket


def to_native_coords(x: int, y: int, packet: FramePacket) -> tuple[int, int]:
    """Maps stream image (x, y) to physical OS virtual-screen coordinates."""
    ensure_dpi_aware()
    norm_x = max(0.0, min(1.0, x / float(packet.stream_width)))
    norm_y = max(0.0, min(1.0, y / float(packet.stream_height)))

    real_x = packet.display.x + int(round(norm_x * packet.display.width))
    real_y = packet.display.y + int(round(norm_y * packet.display.height))
    return real_x, real_y