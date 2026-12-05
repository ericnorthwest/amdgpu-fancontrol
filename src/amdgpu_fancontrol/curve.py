"""Parsing, validating, and formatting the AMDGPU fan_curve sysfs API."""

from __future__ import annotations

from dataclasses import dataclass
import re

from .errors import CurveError


POINT_RE = re.compile(r"^\s*(\d+)\s*:\s*(-?\d+)\s*C\s+(\d+)\s*%\s*$", re.I)
TEMP_RANGE_RE = re.compile(
    r"FAN_CURVE\s*\(\s*hotspot\s+temp\s*\)\s*:\s*(-?\d+)\s*C\s+(-?\d+)\s*C",
    re.I,
)
PWM_RANGE_RE = re.compile(
    r"FAN_CURVE\s*\(\s*fan\s+speed\s*\)\s*:\s*(\d+)\s*%\s+(\d+)\s*%",
    re.I,
)


@dataclass(frozen=True, order=True)
class FanPoint:
    temperature: int
    pwm: int


@dataclass(frozen=True)
class CurveLimits:
    temperature_min: int
    temperature_max: int
    pwm_min: int
    pwm_max: int


@dataclass(frozen=True)
class ParsedCurve:
    points: tuple[FanPoint, ...]
    limits: CurveLimits


def parse_curve(text: str) -> ParsedCurve:
    points_by_index: dict[int, FanPoint] = {}
    temperature_range = None
    pwm_range = None

    for line in text.splitlines():
        point_match = POINT_RE.match(line)
        if point_match:
            index, temperature, pwm = map(int, point_match.groups())
            points_by_index[index] = FanPoint(temperature, pwm)
            continue
        if temperature_range is None:
            match = TEMP_RANGE_RE.search(line)
            if match:
                temperature_range = tuple(map(int, match.groups()))
                continue
        if pwm_range is None:
            match = PWM_RANGE_RE.search(line)
            if match:
                pwm_range = tuple(map(int, match.groups()))

    if temperature_range is None or pwm_range is None:
        raise CurveError("The driver did not report valid FAN_CURVE ranges.")
    if sorted(points_by_index) != list(range(5)):
        raise CurveError("The driver did not report all five fan-curve anchor points.")

    limits = CurveLimits(
        temperature_min=temperature_range[0],
        temperature_max=temperature_range[1],
        pwm_min=pwm_range[0],
        pwm_max=pwm_range[1],
    )
    points = tuple(points_by_index[index] for index in range(5))
    return ParsedCurve(points=points, limits=limits)


def validate_points(points: tuple[FanPoint, ...] | list[FanPoint], limits: CurveLimits) -> None:
    if len(points) != 5:
        raise CurveError("Exactly five fan-curve points are required by this driver interface.")

    previous: FanPoint | None = None
    for index, point in enumerate(points):
        if not limits.temperature_min <= point.temperature <= limits.temperature_max:
            raise CurveError(
                f"Point {index}: temperature must be between "
                f"{limits.temperature_min} and {limits.temperature_max} °C."
            )
        if not limits.pwm_min <= point.pwm <= limits.pwm_max:
            raise CurveError(
                f"Point {index}: fan speed must be between {limits.pwm_min} and {limits.pwm_max}%."
            )
        if previous is not None:
            if point.temperature <= previous.temperature:
                raise CurveError("Curve temperatures must be strictly increasing.")
            if point.pwm < previous.pwm:
                raise CurveError("Fan speed must not decrease as temperature rises.")
        previous = point


def is_usable(points: tuple[FanPoint, ...], limits: CurveLimits) -> bool:
    try:
        validate_points(points, limits)
    except CurveError:
        return False
    return True


def make_example_curve(limits: CurveLimits) -> tuple[FanPoint, ...]:
    """Return a conservative, monotonic starter curve; it is never auto-applied."""
    temp_fractions = (0.15, 0.35, 0.55, 0.75, 0.95)
    pwm_fractions = (0.0, 0.18, 0.45, 0.72, 1.0)
    temp_span = limits.temperature_max - limits.temperature_min
    pwm_span = limits.pwm_max - limits.pwm_min
    points = tuple(
        FanPoint(
            temperature=round(limits.temperature_min + temp_span * fraction),
            pwm=round(limits.pwm_min + pwm_span * pwm_fraction),
        )
        for fraction, pwm_fraction in zip(temp_fractions, pwm_fractions)
    )
    validate_points(points, limits)
    return points


def curve_commands(points: tuple[FanPoint, ...] | list[FanPoint], limits: CurveLimits) -> list[str]:
    validate_points(points, limits)
    return [f"{index} {point.temperature} {point.pwm}" for index, point in enumerate(points)]
