import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv() -> None:
    """Loads key=value pairs from .env in the project root if present."""
    env_path = Path(__file__).resolve().parents[2] / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_dotenv()


def _int_setting(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}, got {value}")
    return value


def _float_setting(name: str, default: float, minimum: float, maximum: float) -> float:
    raw = os.getenv(name, str(default))
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}, got {value}")
    return value


def _bool_setting(name: str, default: bool) -> bool:
    raw = os.getenv(name, str(default)).strip().lower()
    if raw not in {"true", "false"}:
        raise ValueError(f"{name} must be 'true' or 'false', got {raw!r}")
    return raw == "true"


@dataclass(frozen=True)
class Config:
    monitor_index: int = _int_setting("MONITOR_INDEX", 1, 1, 32)
    max_width: int = _int_setting("SCREEN_MAX_WIDTH", 1600, 320, 8192)
    target_fps: int = _int_setting("SCREEN_FPS", 15, 1, 60)
    jpeg_quality: int = _int_setting("JPEG_QUALITY", 80, 40, 95)
    enable_stream: bool = _bool_setting("ENABLE_LIVE_STREAM", True)
    stream_host: str = os.getenv("STREAM_HOST", "127.0.0.1")
    stream_port: int = _int_setting("STREAM_PORT", 8765, 1, 65535)
    action_settle_delay: float = _float_setting("ACTION_SETTLE_DELAY", 0.12, 0.0, 2.0)


CFG = Config()