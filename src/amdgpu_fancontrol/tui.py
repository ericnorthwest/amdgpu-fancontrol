"""Curses-based five-point fan-curve editor."""

from __future__ import annotations

import curses
import sys

from .controller import FanController
from .curve import FanPoint, is_usable, make_example_curve, validate_points
from .errors import CurveError, FanControlError


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _adjust_point(points: list[FanPoint], index: int, *, temp_delta: int = 0, pwm_delta: int = 0, limits) -> None:
    point = points[index]
    if temp_delta:
        low_temp = limits.temperature_min if index == 0 else points[index - 1].temperature + 1
        high_temp = limits.temperature_max if index == 4 else points[index + 1].temperature - 1
        point = FanPoint(_clamp(point.temperature + temp_delta, low_temp, high_temp), point.pwm)
    if pwm_delta:
        low_pwm = limits.pwm_min if index == 0 else points[index - 1].pwm
        high_pwm = limits.pwm_max if index == 4 else points[index + 1].pwm
        point = FanPoint(point.temperature, _clamp(point.pwm + pwm_delta, low_pwm, high_pwm))
    points[index] = point


def _safe_addstr(stdscr, y: int, x: int, text: str, attribute: int = 0) -> None:
    """Draw clipped text without letting a narrow terminal abort the editor."""
    height, width = stdscr.getmaxyx()
    if y < 0 or y >= height or x < 0 or x >= width - 1:
        return
    clipped = str(text)[: max(0, width - x - 1)]
    if not clipped:
        return
    try:
        stdscr.addstr(y, x, clipped, attribute)
    except curses.error:
        # Terminal resizes can race a redraw; the next loop will repaint.
        pass


def _draw(stdscr, controller: FanController, points: list[FanPoint], selected: int, example: bool, message: str) -> None:
    stdscr.erase()
    height, width = stdscr.getmaxyx()
    title = " AMDGPU FAN CURVE EDITOR "
    _safe_addstr(stdscr, 0, max(0, (width - len(title)) // 2), title)
    _safe_addstr(stdscr, 2, 2, f"GPU: {controller.gpu.name} [{controller.gpu.pci_address}]")
    try:
        status = controller.status()
        temp_text = "  ".join(f"{name}: {temp:.1f} C" for name, temp in status.temperatures)
        _safe_addstr(stdscr, 3, 2, f"Fan: {status.rpm if status.rpm is not None else '?'} RPM | {temp_text}")
    except Exception:
        pass

    if example:
        _safe_addstr(stdscr, 5, 2, "Current driver curve is empty/invalid; this is an EXAMPLE draft.")
        _safe_addstr(stdscr, 6, 2, "Nothing is written until you press 's'.")
    else:
        _safe_addstr(stdscr, 5, 2, "Editing the curve currently reported by the driver.")

    _safe_addstr(stdscr, 8, 2, "POINT    HOTSPOT TEMP      FAN PWM")
    for index, point in enumerate(points):
        marker = ">" if index == selected else " "
        line = f" {marker}  {index}          {point.temperature:3d} C          {point.pwm:3d}%"
        if 9 + index < height - 5:
            if index == selected:
                _safe_addstr(stdscr, 9 + index, 2, line, curses.A_REVERSE)
            else:
                _safe_addstr(stdscr, 9 + index, 2, line)

    help_y = max(15, height - 4)
    if help_y < height - 1:
        _safe_addstr(stdscr, help_y, 2, "Up/Down: point | Left/Right: PWM | [ / ]: temperature")
    if help_y + 1 < height - 1:
        _safe_addstr(stdscr, help_y + 1, 2, "s: apply | a: firmware auto | r: example | q: quit")
    if height > 1:
        _safe_addstr(stdscr, height - 1, 0, message or "Ready")
    stdscr.refresh()


def _run(stdscr, controller: FanController) -> str:
    stdscr.keypad(True)
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    parsed = controller.read_curve()
    example = not is_usable(parsed.points, parsed.limits)
    initial = make_example_curve(parsed.limits) if example else parsed.points
    points = list(initial)
    selected = 0
    message = "Example curve loaded; it is not applied yet." if example else "Loaded current curve."

    while True:
        _draw(stdscr, controller, points, selected, example, message)
        key = stdscr.getch()
        if key == curses.KEY_UP:
            selected = max(0, selected - 1)
        elif key == curses.KEY_DOWN:
            selected = min(4, selected + 1)
        elif key == curses.KEY_LEFT:
            _adjust_point(points, selected, pwm_delta=-1, limits=parsed.limits)
        elif key == curses.KEY_RIGHT:
            _adjust_point(points, selected, pwm_delta=1, limits=parsed.limits)
        elif key in (ord("["),):
            _adjust_point(points, selected, temp_delta=-1, limits=parsed.limits)
        elif key in (ord("]"),):
            _adjust_point(points, selected, temp_delta=1, limits=parsed.limits)
        elif key in (ord("-"), ord("_")):
            _adjust_point(points, selected, pwm_delta=-5, limits=parsed.limits)
        elif key in (ord("+"), ord("=")):
            _adjust_point(points, selected, pwm_delta=5, limits=parsed.limits)
        elif key in (ord("r"), ord("R")):
            points = list(make_example_curve(parsed.limits))
            example = True
            message = "Example curve restored in editor only; press 's' to apply."
        elif key in (ord("a"), ord("A")):
            controller.set_auto()
            return "auto"
        elif key in (ord("s"), ord("S")):
            try:
                validate_points(points, parsed.limits)
                controller.apply_curve(points)
            except (CurveError, FanControlError) as exc:
                message = str(exc)
            else:
                return "applied"
        elif key in (ord("q"), ord("Q"), 27):
            return "cancelled"


def edit_curve(controller: FanController) -> str:
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise FanControlError("The curve editor needs an interactive terminal (TTY).")
    try:
        size = __import__("shutil").get_terminal_size()
    except OSError:
        size = None
    if size and (size.columns < 64 or size.lines < 18):
        raise FanControlError("Resize the terminal to at least 64 columns by 18 rows.")
    try:
        return curses.wrapper(_run, controller)
    except curses.error as exc:
        raise FanControlError(
            "Could not start the terminal UI. Check TERM and terminal dimensions."
        ) from exc
