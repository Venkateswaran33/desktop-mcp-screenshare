## Desktop Control Rules (Lessons Learned)

1. **Re-check window focus at the start of every turn.**
   The user may have switched or closed apps between turns. Always call
   `list_windows` (or `focus_window`) and `get_screen` before clicking—never
   click coordinates remembered from a previous turn.

2. **Prefer semantic UI Automation tools for forms, quizzes, and standard controls.**
   For web forms, quizzes, dialogs, buttons, radio buttons, checkboxes, and
   text inputs, use `get_ui_elements`, `click_element`, and `fill_field` instead
   of guessing pixel coordinates with `click_at` or `type_text`.
   - Call `get_ui_elements` (filtered by `role` or `name_query`) to discover
     exact control labels and stream-space centers.
   - Use `fill_field` to focus, clear, and paste text into labeled `Edit` or
     `ComboBox` inputs in a single step, and `click_element` to select named
     buttons, radio options, or checkboxes accurately on the first attempt.
   - Fall back to `zoom_region` + `click_at` only for custom-rendered canvases
     or controls that do not expose an accessible name or bounding box.

3. **Verify focus before typing when floating toolbars appear.**
   After clicking a custom tool or input (like Paint's Text tool or font-size box),
   inspect the returned screenshot for an active caret/selection inside the
   intended field before sending `type_text` or `paste_text`. Pressing `Enter`
   on a combo box does not always return focus to the canvas.

4. **Verify before assuming an edit is committed.**
   Clicking outside a text box or dialog does not always commit it (in
   Windows 11 Paint, switch to the Select tool instead of clicking blank
   canvas). Always check the returned screenshot after committing or undoing.

5. **Break `draw_strokes` into 2-point straight segments.**
   On Windows 11 Paint, multi-point polylines inside a single stroke can
   collapse to a straight line from start to end, and closed loops where
   `points[0] == points[-1]` can collapse to a dot. Send `[[x0, y0], [x1, y1]]`
   segments and inspect after the first word/shape before drawing the rest.

6. **Fix the root cause in `executor.py` when possible.**
   If you update `drag_path` to interpolate manually with short settle pauses
   around `mouseDown`/`mouseUp`, document that in `draw_strokes` instead of
   relying on agents to work around it.

## Project-Specific Development

- **Keep screen and OS coordinates distinct.** Tool inputs and UI element
  coordinates returned to the agent use stream-image pixels; map them through
  `capture/coordinates.py` (or `_to_stream_coords` in `control/accessibility.py`)
  before calling `control/executor.py`. Preserve edge and multi-monitor
  behavior when changing scaling or display handling.
- **Bound UI Automation tree walks.** Keep depth, element count, and wall-clock
  timeouts capped in `control/accessibility.py` so deep browser DOM trees never
  block tool responses.
- **Return frames captured after the action.** Input tools request a fresh frame and
  wait for its request ID; do not replace this with change-gate-only waiting, which
  can time out or return stale frames when an action changes few pixels.
- **Keep capture alive through transient failures.** Log capture errors and recover
  without silently suppressing them or killing the worker; test request acknowledgement
  and recovery paths alongside capture/control changes.
- **Run the repository checks.** Use `python -m compileall -q src tests` and
  `python -m unittest discover -s tests -v` for code changes; keep focused regression
  tests in `tests/`.