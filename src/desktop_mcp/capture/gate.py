from __future__ import annotations

import io
from PIL import Image, ImageChops, ImageDraw, ImageStat

THUMB = (96, 60)


def fit_size(width: int, height: int, max_edge: int) -> tuple[int, int]:
    """Size with the long edge capped at max_edge, aspect kept, never upscaled."""
    long_edge = max(width, height)
    if long_edge <= max_edge:
        return width, height
    s = max_edge / long_edge
    return max(1, round(width * s)), max(1, round(height * s))


def downscale(img: Image.Image, max_edge: int) -> Image.Image:
    size = fit_size(img.width, img.height, max_edge)
    if size == img.size:
        return img
    return img.resize(size, Image.Resampling.BILINEAR)


def apply_privacy_mask(
    img: Image.Image,
    allowed_boxes: list[tuple[int, int, int, int]] | None = None,
    redacted_boxes: list[tuple[int, int, int, int]] | None = None,
) -> Image.Image:
    """Blacks out everything outside `allowed_boxes` or inside `redacted_boxes` (in stream pixels)."""
    if allowed_boxes:
        masked = Image.new("RGB", img.size, (0, 0, 0))
        for x0, y0, x1, y1 in allowed_boxes:
            crop = img.crop((max(0, x0), max(0, y0), min(img.width, x1), min(img.height, y1)))
            masked.paste(crop, (max(0, x0), max(0, y0)))
        img = masked

    if redacted_boxes:
        draw = ImageDraw.Draw(img)
        for x0, y0, x1, y1 in redacted_boxes:
            draw.rectangle((x0, y0, x1, y1), fill=(0, 0, 0))
    return img


def overlay_cursor_and_grid(
    img: Image.Image,
    display_x: int,
    display_y: int,
    display_w: int,
    display_h: int,
    cursor_position: tuple[int, int] | None = None,
) -> Image.Image:
    """Draws the live mouse cursor crosshair and 100px edge coordinate ticks on the shared frame."""
    out = img.copy()
    draw = ImageDraw.Draw(out)
    w, h = out.size

    for x in range(100, w, 100):
        draw.line([(x, 0), (x, 8)], fill=(255, 80, 80), width=1)
        draw.text((x + 2, 2), str(x), fill=(255, 80, 80))
    for y in range(100, h, 100):
        draw.line([(0, y), (8, y)], fill=(255, 80, 80), width=1)
        draw.text((2, y + 2), str(y), fill=(255, 80, 80))

    if cursor_position is not None:
        mx, my = cursor_position
        rel_x = (mx - display_x) / float(display_w)
        rel_y = (my - display_y) / float(display_h)
        if 0.0 <= rel_x <= 1.0 and 0.0 <= rel_y <= 1.0:
            sx = int(round(rel_x * (w - 1)))
            sy = int(round(rel_y * (h - 1)))
            r = 8
            draw.ellipse((sx - r, sy - r, sx + r, sy + r), outline=(255, 0, 0), width=2)
            draw.line([(sx - 12, sy), (sx + 12, sy)], fill=(255, 0, 0), width=2)
            draw.line([(sx, sy - 12), (sx, sy + 12)], fill=(255, 0, 0), width=2)

    return out


def encode_jpeg(img: Image.Image, quality: int = 75) -> bytes:
    if img.mode != "RGB":
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=False)
    return buf.getvalue()


def thumbnail(img: Image.Image) -> Image.Image:
    return img.convert("L").resize(THUMB, Image.Resampling.BILINEAR)


def diff_score(a: Image.Image | None, b: Image.Image) -> float:
    """Mean absolute difference of two gray thumbnails, 0..255. None -> 255."""
    if a is None:
        return 255.0
    return float(ImageStat.Stat(ImageChops.difference(a, b)).mean[0])


class ChangeGate:
    """Keep a frame when it differs enough from the last kept frame, or when
    `heartbeat_s` has passed so the agent never works from a stale view."""

    def __init__(self, threshold: float = 1.5, heartbeat_s: float = 2.0) -> None:
        self.threshold = threshold
        self.heartbeat_s = heartbeat_s
        self.last_thumb: Image.Image | None = None
        self.last_kept_t: float | None = None

    def check(self, img: Image.Image, t: float) -> tuple[bool, bool, float]:
        th = thumbnail(img)
        score = diff_score(self.last_thumb, th)
        changed = score >= self.threshold
        heartbeat = self.last_kept_t is None or (t - self.last_kept_t) >= self.heartbeat_s
        keep = changed or heartbeat
        if keep:
            self.last_thumb = th
            self.last_kept_t = t
        return keep, changed, score