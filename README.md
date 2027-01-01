# Desktop MCP Screen Share

A low-latency **Model Context Protocol (MCP)** server for VS Code and AI agents that provides continuous, change-gated screen sharing, Windows UI Automation semantic control (`uiautomation`), and DPI-aware desktop input (`pyautogui`).

Unlike standard MCP screenshot tools that block on slow single-frame captures and force models to guess pixel coordinates for tiny radio buttons and form inputs, this server runs a self-healing background capture loop (`mss`) alongside semantic UI tree discovery (`get_ui_elements`, `click_element`, `fill_field`) and an optional live MJPEG stream preview.

For a local setup, copy `.env.example` to `.env`, adjust the settings below if needed, and restart the MCP server after changing them.

| Setting | Default | Description |
| --- | --- | --- |
| `MONITOR_INDEX` | `1` | `mss` monitor index (`1` is the first physical display). |
| `SCREEN_MAX_WIDTH` | `1600` | Maximum stream edge in pixels; aspect ratio is preserved. |
| `SCREEN_FPS` | `15` | Capture-loop rate, from 1 to 60 frames per second. |
| `JPEG_QUALITY` | `80` | JPEG quality, from 40 to 95. |
| `ACTION_SETTLE_DELAY` | `0.12` | Seconds to let the UI repaint before a requested post-action capture. |
| `ENABLE_LIVE_STREAM` | `true` | Enables the local MJPEG preview. |
| `STREAM_HOST` / `STREAM_PORT` | `127.0.0.1` / `8765` | Bind address and port for the preview (auto-increments if port is in use). |

Invalid numeric ranges and boolean values fail at startup with the setting name rather than silently using an unintended value.

---

## Features

- **Semantic UI Automation (`uiautomation` on Windows):** Inspects foreground window controls (`Button`, `RadioButton`, `CheckBox`, `Edit`, `ComboBox`, `Link`, `TabItem`, `MenuItem`, `ListItem`, `ToggleButton`, `Slider`) and maps their exact centers into stream coordinates so agents can click options and fill named fields without pixel guessing.
- **Continuous Background Capture (`mss`):** Grabs screen frames in a self-healing daemon thread at configurable FPS with on-demand post-action wakeups (`request_frame`) and synchronous fallback.
- **Change-Gated Frame Buffer (`ChangeGate`):** Compares `96x60` grayscale thumbnails (`ImageChops.difference`) to skip redundant JPEG encoding when the screen is idle while maintaining a periodic heartbeat.
- **Visual Coordinate Guides & 1:1 Zoom:** Annotates shared frames with 100px red edge ruler ticks and a live cursor crosshair, plus `zoom_region` for sharp native-resolution inspection of dense areas.
- **DPI & Multi-Monitor Coordinate Mapping:** Enforces per-monitor DPI awareness on Windows (`SetProcessDpiAwarenessContext`) and translates normalized stream coordinates back to exact physical virtual-screen coordinates.
- **Action + Updated Frame in One Turn:** Input tools (`click_element`, `fill_field`, `click_at`, `type_text`, `paste_text`, `press_hotkey`, `scroll`, `draw_strokes`, `run_actions`) wait briefly for the UI to settle and return the updated JPEG directly in the tool response.
- **Live Browser Preview (MJPEG):** Streams the live feed at `http://127.0.0.1:8765` so you can watch the agent work inside VS Code's Simple Browser.
- **Privacy Masking Ready:** Supports `allowed_boxes` (window isolation) and `redacted_boxes` (sensitive region blackout) prior to JPEG compression.

---

## Project Structure

```text
desktop-mcp-screenshare/
├── .github/
│   ├── copilot-instructions.md     # Agent workflow & desktop-control rules
│   └── workflows/
│       └── ci.yml                  # Cross-platform CI checks
├── .vscode/
│   └── mcp.json                    # VS Code MCP server configuration
├── src/
│   └── desktop_mcp/
│       ├── __init__.py
│       ├── __main__.py             # CLI entry point (stdio MCP + MJPEG stream)
│       ├── config.py               # .env loader & validated environment settings
│       ├── capture/
│       │   ├── coordinates.py      # Stream-to-OS virtual screen coordinate mapper
│       │   ├── displays.py         # DPI-aware multi-monitor enumeration
│       │   ├── gate.py             # Downscaling, privacy masking, cursor overlay, ChangeGate
│       │   ├── grabber.py          # Self-healing background mss capture loop
│       │   └── ring_buffer.py      # Thread-safe frame & request-acknowledgement buffer
│       ├── control/
│       │   ├── accessibility.py    # Windows UI Automation tree scanner & coordinate mapper
│       │   └── executor.py         # PyAutoGUI click, drag_path, clipboard, hotkey, scroll, windows
│       ├── mcp_server/
│       │   └── server.py           # FastMCP server & 15 desktop-control tool definitions
│       └── stream/
│           └── mjpeg_server.py     # FastAPI live MJPEG stream server
├── tests/                          # Unit & regression tests
├── .env.example
├── .gitignore
├── CONTRIBUTING.md
├── LICENSE
├── pyproject.toml
├── README.md
├── requirements.txt
└── SECURITY.md