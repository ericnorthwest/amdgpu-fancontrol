"""High-level fan modes built on AMDGPU sysfs interfaces."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re

from .curve import CurveLimits, FanPoint, ParsedCurve, curve_commands, parse_curve, validate_points
from .errors import CurveError, FanControlError, SysfsError
from .hardware import AmdGpu
from .sysfs import read_int, read_text, write_text


MIN_PWM_RE = re.compile(r"FAN_MINIMUM_PWM\s*:\s*(\d+)", re.I)


@dataclass(frozen=True)
class FanStatus:
    mode: str
    pwm: int | None
    rpm: int | None
    temperatures: tuple[tuple[str, float], ...]


class FanController:
    def __init__(self, gpu: AmdGpu):
        self.gpu = gpu

    def _hwmon_file(self, name: str):
        if self.gpu.hwmon_path is None:
            return None
        path = self.gpu.hwmon_path / name
        return path if path.is_file() else None

    def read_curve(self) -> ParsedCurve:
        if not self.gpu.fan_curve_path.is_file():
            raise CurveError("This GPU/driver does not expose gpu_od/fan_ctrl/fan_curve.")
        return parse_curve(read_text(self.gpu.fan_curve_path))

    def _minimum_percent(self) -> int:
        minimum = 0
        minimum_file = self.gpu.fan_ctrl_path / "fan_minimum_pwm"
        if minimum_file.is_file():
            match = MIN_PWM_RE.search(read_text(minimum_file))
            if match:
                minimum = int(match.group(1))
        if minimum == 0 and self.gpu.fan_curve_path.is_file():
            try:
                minimum = self.read_curve().limits.pwm_min
            except (CurveError, SysfsError):
                pass
        pwm_min_path = self._hwmon_file("pwm1_min")
        pwm_max_path = self._hwmon_file("pwm1_max")
        pwm_min = read_int(pwm_min_path, 0) if pwm_min_path else 0
        pwm_max = read_int(pwm_max_path, 255) if pwm_max_path else 255
        if pwm_max and pwm_min:
            minimum = max(minimum, math.ceil(pwm_min * 100 / pwm_max))
        return minimum

    def set_fixed(self, percent: int) -> int:
        """Set a constant fan PWM percentage via the documented hwmon interface."""
        if not 0 <= percent <= 100:
            raise FanControlError("Fan percentage must be between 0 and 100.")
        enable_path = self._hwmon_file("pwm1_enable")
        pwm_path = self._hwmon_file("pwm1")
        if not enable_path or not pwm_path:
            raise FanControlError("This GPU does not expose the hwmon pwm1/pwm1_enable interface.")

        minimum = self._minimum_percent()
        if percent < minimum:
            raise FanControlError(
                f"This GPU reports a minimum fan PWM of {minimum}%. "
                "Use --set-fan auto to allow the firmware to stop the fans."
            )

        pwm_max = read_int(self._hwmon_file("pwm1_max"), 255) or 255
        pwm_min = read_int(self._hwmon_file("pwm1_min"), 0) or 0
        raw_pwm = round(pwm_max * percent / 100)
        raw_pwm = max(pwm_min, min(pwm_max, raw_pwm))

        try:
            write_text(enable_path, "1")
            write_text(pwm_path, str(raw_pwm))
        except SysfsError:
            try:
                write_text(enable_path, "2")
            except SysfsError:
                pass
            raise
        return raw_pwm

    def set_auto(self) -> None:
        """Restore the driver's default curve and explicitly select automatic hwmon control."""
        if self.gpu.fan_curve_path.is_file():
            write_text(self.gpu.fan_curve_path, "r")
        enable_path = self._hwmon_file("pwm1_enable")
        if enable_path:
            write_text(enable_path, "2")
        elif not self.gpu.fan_curve_path.is_file():
            raise FanControlError("No supported automatic fan-control interface was found.")

    def apply_curve(self, points: tuple[FanPoint, ...] | list[FanPoint]) -> None:
        """Apply five curve points transactionally where the driver allows it."""
        current = self.read_curve()
        validate_points(points, current.limits)
        path = self.gpu.fan_curve_path
        commands = curve_commands(points, current.limits)
        try:
            for command in commands:
                write_text(path, command)
            write_text(path, "c")
        except SysfsError:
            # Avoid leaving a partially edited curve active. Prefer the previous
            # curve when it was valid; otherwise restore the firmware defaults.
            try:
                validate_points(current.points, current.limits)
                for command in curve_commands(current.points, current.limits):
                    write_text(path, command)
                write_text(path, "c")
            except (SysfsError, CurveError):
                try:
                    write_text(path, "r")
                except SysfsError:
                    pass
            raise

    def status(self) -> FanStatus:
        enable = read_int(self._hwmon_file("pwm1_enable"), None)
        pwm = read_int(self._hwmon_file("pwm1"), None)
        rpm = read_int(self._hwmon_file("fan1_input"), None)
        mode = {0: "disabled", 1: "manual PWM", 2: "automatic"}.get(enable, "unknown")
        temperatures: list[tuple[str, float]] = []
        if self.gpu.hwmon_path:
            for index in range(1, 4):
                raw = read_int(self.gpu.hwmon_path / f"temp{index}_input", None)
                if raw is None:
                    continue
                label_path = self.gpu.hwmon_path / f"temp{index}_label"
                try:
                    label = read_text(label_path)
                except SysfsError:
                    label = f"temp{index}"
                temperatures.append((label, raw / 1000.0))
        return FanStatus(mode=mode, pwm=pwm, rpm=rpm, temperatures=tuple(temperatures))
