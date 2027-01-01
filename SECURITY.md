# Security Policy

## Scope & Threat Model

`desktop-mcp-screenshare` grants an AI agent the ability to view your screen and inject mouse and keyboard events on your local machine.

### Built-In Safeguards
- **Localhost Binding:** The live MJPEG stream server binds strictly to `127.0.0.1` by default. Do not bind `STREAM_HOST` to `0.0.0.0` on untrusted networks.
- **PyAutoGUI FailSafe:** Rapidly moving your mouse cursor to any corner of the primary display immediately raises a `FailSafeException` to abort active cursor automation.
- **Privacy Masking (`apply_privacy_mask`):** Supports `allowed_boxes` and `redacted_boxes` to black out sensitive regions or restrict capture to specific window bounds before JPEG compression.

## Reporting a Vulnerability

If you discover a security issue (such as unintended network exposure or input injection bypasses), please report it privately via GitHub Security Advisories rather than opening a public issue.