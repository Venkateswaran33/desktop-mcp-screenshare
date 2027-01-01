import pyautogui

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.0

SAFE_MARGIN = 5  # Prevents accidental (0, 0) failsafe crash during drawing

KEY_ALIASES = {
    "pgdn": "pagedown",
    "pgup": "pageup",
    "esc": "escape",
    "del": "delete",
    "return": "enter",
    "control": "ctrl",
    "windows": "win",
    "cmd": "command",
}


def _normalize_key(k: str) -> str:
    cleaned = k.strip().lower()
    return KEY_ALIASES.get(cleaned, cleaned)


def _clamp_safe(x: int, y: int) -> tuple[int, int]:
    if 0 <= x < SAFE_MARGIN and 0 <= y < SAFE_MARGIN:
        return SAFE_MARGIN, SAFE_MARGIN
    return x, y


def click(x: int, y: int, button: str = "left", clicks: int = 1) -> None:
    x, y = _clamp_safe(x, y)
    pyautogui.click(x=x, y=y, button=button, clicks=clicks, duration=0.0)


def drag_path(points: list[tuple[int, int]], button: str = "left") -> None:
    """Draws a continuous stroke through a list of (x, y) points without lifting the mouse."""
    if len(points) < 2:
        return
    start_x, start_y = _clamp_safe(*points[0])
    pyautogui.moveTo(start_x, start_y, duration=0.0)
    pyautogui.mouseDown(button=button)
    try:
        for pt in points[1:]:
            px, py = _clamp_safe(*pt)
            # PyAutoGUI interpolates only when duration is greater than 0.1 seconds.
            pyautogui.moveTo(px, py, duration=0.11)
    finally:
        pyautogui.mouseUp(button=button)


def type_text(text: str, press_enter: bool = False) -> None:
    pyautogui.write(text, interval=0.005)
    if press_enter:
        pyautogui.press("enter")


def press_hotkey(keys: list[str]) -> None:
    normalized = [_normalize_key(k) for k in keys]
    pyautogui.hotkey(*normalized)


def scroll_screen(clicks: int, x: int | None = None, y: int | None = None) -> None:
    if x is not None and y is not None:
        x, y = _clamp_safe(x, y)
        pyautogui.moveTo(x, y, duration=0.0)
    pyautogui.scroll(clicks)