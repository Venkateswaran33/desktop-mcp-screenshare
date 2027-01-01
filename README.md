# Desktop MCP Screen Share

A low-latency **Model Context Protocol (MCP)** server for VS Code and AI agents that provides continuous, change-gated screen sharing and DPI-aware desktop control (`pyautogui`).

Unlike standard MCP screenshot tools that block on slow single-frame captures and flood context windows with duplicate images, this server runs a background capture loop with perceptual diff gating, automatic resolution scaling, and an optional live MJPEG stream preview.

---

## Features

- **Continuous Background Capture (`mss`):** Grabs screen frames in a daemon thread at configurable FPS without blocking agent tool execution.
- **Change-Gated Frame Buffer (`ChangeGate`):** Compares `96x60` grayscale thumbnails (`ImageChops.difference`) to skip redundant JPEG encoding when the screen is idle while maintaining a periodic heartbeat.
- **DPI & Multi-Monitor Coordinate Mapping:** Enforces per-monitor DPI awareness on Windows (`SetProcessDpiAwarenessContext`) and translates normalized stream coordinates back to exact physical virtual-screen coordinates.
- **Action + Updated Frame in One Turn:** Tools (`click_at`, `type_text`, `press_hotkey`, `scroll`, `draw_strokes`) wait briefly for the UI to settle and return the updated JPEG directly in the tool response.
- **Live Browser Preview (MJPEG):** Streams the live feed at `http://127.0.0.1:8765` so you can watch the agent work inside VS Code's Simple Browser.
- **Privacy Masking Ready:** Supports `allowed_boxes` (window isolation) and `redacted_boxes` (sensitive region blackout) prior to JPEG compression.

---

## Project Structure

```text
desktop-mcp-screenshare/
├── .github/
│   └── workflows/
│       └── ci.yml                  # Cross-platform CI checks
├── .vscode/
│   └── mcp.json                    # VS Code MCP server configuration
├── src/
│   └── desktop_mcp/
│       ├── __init__.py
│       ├── __main__.py             # CLI entry point (stdio MCP + MJPEG stream)
│       ├── config.py               # .env loader & environment-driven settings
│       ├── capture/
│       │   ├── coordinates.py      # Stream-to-OS virtual screen coordinate mapper
│       │   ├── displays.py         # DPI-aware multi-monitor enumeration
│       │   ├── gate.py             # Downscaling, privacy masking, ChangeGate diffing
│       │   ├── grabber.py          # Background mss capture loop
│       │   └── ring_buffer.py      # Thread-safe latest-frame packet store
│       ├── control/
│       │   └── executor.py         # PyAutoGUI click, drag_path, type, hotkey, scroll
│       ├── mcp_server/
│       │   └── server.py           # FastMCP tool definitions
│       └── stream/
│           └── mjpeg_server.py     # FastAPI live MJPEG stream server
├── .env.example
├── .gitignore
├── CONTRIBUTING.md
├── LICENSE
├── pyproject.toml
├── README.md
├── requirements.txt
└── SECURITY.md