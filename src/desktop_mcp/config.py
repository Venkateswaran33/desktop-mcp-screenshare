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


@dataclass(frozen=True)
class Config:
    monitor_index: int = int(os.getenv("MONITOR_INDEX", "1"))
    max_width: int = int(os.getenv("SCREEN_MAX_WIDTH", "1280"))
    target_fps: int = int(os.getenv("SCREEN_FPS", "10"))
    jpeg_quality: int = int(os.getenv("JPEG_QUALITY", "75"))
    enable_stream: bool = os.getenv("ENABLE_LIVE_STREAM", "true").lower() == "true"
    stream_host: str = os.getenv("STREAM_HOST", "127.0.0.1")
    stream_port: int = int(os.getenv("STREAM_PORT", "8765"))
    action_settle_delay: float = float(os.getenv("ACTION_SETTLE_DELAY", "0.25"))


CFG = Config()