import asyncio
import socket
import sys
import threading
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, StreamingResponse
from desktop_mcp.capture.ring_buffer import FrameRingBuffer
from desktop_mcp.config import CFG


def _find_available_port(host: str, start_port: int, max_tries: int = 10) -> int:
    for offset in range(max_tries):
        port = start_port + offset
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((host, port)) != 0:
                return port
    return start_port


def start_stream_server(buffer: FrameRingBuffer) -> None:
    if not CFG.enable_stream:
        return

    port = _find_available_port(CFG.stream_host, CFG.stream_port)
    app = FastAPI(title="Desktop MCP Live Screen Share")

    @app.get("/")
    async def index() -> HTMLResponse:
        return HTMLResponse(
            """
            <html><body style="margin:0;background:#111;display:flex;justify-content:center;align-items:center;height:100vh;">
            <img src="/stream" style="max-width:100%;max-height:100%;border:1px solid #333;" />
            </body></html>
            """
        )

    @app.get("/stream")
    async def mjpeg_stream() -> StreamingResponse:
        async def frame_generator():
            last_id = -1
            while True:
                pkt = buffer.get_latest()
                if pkt.frame_id != last_id:
                    last_id = pkt.frame_id
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n\r\n" + pkt.jpeg_bytes + b"\r\n"
                    )
                await asyncio.sleep(1.0 / max(1, CFG.target_fps))

        return StreamingResponse(
            frame_generator(),
            media_type="multipart/x-mixed-replace; boundary=frame",
        )

    def _serve() -> None:
        sys.stderr.write(f"Live MJPEG stream available at http://{CFG.stream_host}:{port}\n")
        uvicorn.run(app, host=CFG.stream_host, port=port, log_level="error")

    threading.Thread(target=_serve, name="MJPEGStreamServer", daemon=True).start()