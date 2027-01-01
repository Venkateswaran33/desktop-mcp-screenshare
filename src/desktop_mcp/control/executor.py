import pyautogui

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.02

SAFE_MARGIN = 5  # Prevents accidental (0, 0) failsafe crash during drawing


def _clamp_safe(x: int, y: int) -> tuple[int, int]:
    w, h = pyautogui.size()
    return (
        max(SAFE_MARGIN, min(w - SAFE_MARGIN, x)),
        max(SAFE_MARGIN, min(h - SAFE_MARGIN, y)),
    )


def click(x: int, y: int, button: str = "left", clicks: int = 1) -> None:
    x, y = _clamp_safe(x, y)
    pyautogui.moveTo(x, y, duration=0.1)
    pyautogui.click(x=x, y=y, button=button, clicks=clicks)


def drag_path(points: list[tuple[int, int]], button: str = "left") -> None:
    """Draws a continuous stroke through a list of (x, y) points without lifting the mouse."""
    if len(points) < 2:
        return
    start_x, start_y = _clamp_safe(*points[0])
    pyautogui.moveTo(start_x, start_y, duration=0.08)
    pyautogui.mouseDown(button=button)
    try:
        for pt in points[1:]:
            px, py = _clamp_safe(*pt)
            pyautogui.moveTo(px, py, duration=0.04)
    finally:
        pyautogui.mouseUp(button=button)


def type_text(text: str, press_enter: bool = False) -> None:
    pyautogui.write(text, interval=0.02)
    if press_enter:
        pyautogui.press("enter")


def press_hotkey(keys: list[str]) -> None:
    pyautogui.hotkey(*keys)


def scroll_screen(clicks: int, x: int | None = None, y: int | None = None) -> None:
    if x is not None and y is not None:
        x, y = _clamp_safe(x, y)
        pyautogui.moveTo(x, y, duration=0.08)
    pyautogui.scroll(clicks)