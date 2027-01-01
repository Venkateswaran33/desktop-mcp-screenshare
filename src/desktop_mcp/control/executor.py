import platform
import time
import pyautogui
import pygetwindow as gw
import pyperclip

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.0

SAFE_MARGIN = 5  # Prevents accidental corner failsafe aborts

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
    """Avoids PyAutoGUI's failsafe corner without clamping other monitor coordinates."""
    if 0 <= x < SAFE_MARGIN and 0 <= y < SAFE_MARGIN:
        return SAFE_MARGIN, SAFE_MARGIN
    return x, y


def click(x: int, y: int, button: str = "left", clicks: int = 1) -> None:
    """Moves immediately to (x, y) and performs mouse click(s)."""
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
            # PyAutoGUI interpolates smoothly when duration > 0.1s
            pyautogui.moveTo(px, py, duration=0.11)
    finally:
        pyautogui.mouseUp(button=button)


def type_text(text: str, press_enter: bool = False) -> None:
    """Types ASCII text character-by-character into the active window."""
    pyautogui.write(text, interval=0.005)
    if press_enter:
        pyautogui.press("enter")


def paste_text(text: str, press_enter: bool = False) -> None:
    """Copies text (including Unicode/newlines) to the clipboard and pastes it via Ctrl/Cmd+V."""
    pyperclip.copy(text)
    time.sleep(0.03)
    mod_key = "command" if platform.system() == "Darwin" else "ctrl"
    pyautogui.hotkey(mod_key, "v")
    if press_enter:
        time.sleep(0.02)
        pyautogui.press("enter")


def read_clipboard() -> str:
    """Returns the current plain-text contents of the system clipboard."""
    return pyperclip.paste()


def press_hotkey(keys: list[str]) -> None:
    """Normalizes key aliases and executes a keyboard shortcut combination."""
    normalized = [_normalize_key(k) for k in keys]
    pyautogui.hotkey(*normalized)


def scroll_screen(clicks: int, x: int | None = None, y: int | None = None) -> None:
    """Moves to optional (x, y) and scrolls by the requested number of wheel steps."""
    if x is not None and y is not None:
        x, y = _clamp_safe(x, y)
        pyautogui.moveTo(x, y, duration=0.0)
    pyautogui.scroll(clicks)


def list_windows() -> list[dict]:
    """Returns visible open windows with their title, bounding box, and active/minimized state."""
    active_win = gw.getActiveWindow()
    active_title = active_win.title if active_win else ""
    results = []
    for win in gw.getAllWindows():
        title = (win.title or "").strip()
        if not title or win.width <= 0 or win.height <= 0:
            continue
        results.append(
            {
                "title": title,
                "left": int(win.left),
                "top": int(win.top),
                "width": int(win.width),
                "height": int(win.height),
                "is_active": title == active_title,
                "is_minimized": bool(getattr(win, "isMinimized", False)),
            }
        )
    return results


def focus_window(title_query: str) -> str:
    """Finds the first window matching `title_query` (case-insensitive substring), restores it if minimized, and activates it."""
    needle = title_query.strip().lower()
    if not needle:
        raise ValueError("title_query cannot be empty")

    matches = [
        w for w in gw.getAllWindows()
        if w.title and needle in w.title.lower() and w.width > 0 and w.height > 0
    ]
    if not matches:
        available = [w.title.strip() for w in gw.getAllWindows() if w.title and w.title.strip()]
        raise RuntimeError(f"No window matched '{title_query}'. Open windows: {available}")

    # Prefer exact match first, otherwise shortest matching title
    matches.sort(key=lambda w: (w.title.strip().lower() != needle, len(w.title)))
    target = matches[0]

    if getattr(target, "isMinimized", False):
        target.restore()
        time.sleep(0.1)

    try:
        target.activate()
    except Exception:
        # Windows foreground lock workaround: briefly toggle minimize/restore or click title bar
        target.minimize()
        time.sleep(0.05)
        target.restore()

    return target.title.strip()