import unittest

from amdgpu_fancontrol.curve import (
    CurveLimits,
    FanPoint,
    curve_commands,
    is_usable,
    make_example_curve,
    parse_curve,
    validate_points,
)
from amdgpu_fancontrol.errors import CurveError


SAMPLE = """OD_FAN_CURVE:
0: 0C 0%
1: 0C 0%
2: 0C 0%
3: 0C 0%
4: 0C 0%
OD_RANGE:
FAN_CURVE(hotspot temp): 25C 100C
FAN_CURVE(fan speed): 15% 100%
"""


class CurveTests(unittest.TestCase):
    def test_parse_driver_output(self):
        parsed = parse_curve(SAMPLE)
        self.assertEqual(parsed.limits, CurveLimits(25, 100, 15, 100))
        self.assertEqual(parsed.points[0], FanPoint(0, 0))
        self.assertEqual(len(parsed.points), 5)

    def test_zero_curve_is_not_usable(self):
        parsed = parse_curve(SAMPLE)
        self.assertFalse(is_usable(parsed.points, parsed.limits))

    def test_example_curve_is_valid(self):
        parsed = parse_curve(SAMPLE)
        points = make_example_curve(parsed.limits)
        validate_points(points, parsed.limits)
        self.assertEqual(len(points), 5)
        self.assertEqual(points[-1].pwm, 100)

    def test_commands_use_kernel_format(self):
        points = make_example_curve(CurveLimits(25, 100, 15, 100))
        commands = curve_commands(points, CurveLimits(25, 100, 15, 100))
        self.assertEqual(commands[0].split()[0], "0")
        self.assertEqual(commands[-1].split()[0], "4")
        self.assertEqual(len(commands), 5)

    def test_decreasing_fan_speed_is_rejected(self):
        points = (
            FanPoint(30, 20), FanPoint(40, 35), FanPoint(50, 30),
            FanPoint(60, 70), FanPoint(90, 100),
        )
        with self.assertRaises(CurveError):
            validate_points(points, CurveLimits(25, 100, 15, 100))

    def test_non_increasing_temperature_is_rejected(self):
        points = (
            FanPoint(30, 20), FanPoint(40, 35), FanPoint(40, 50),
            FanPoint(60, 70), FanPoint(90, 100),
        )
        with self.assertRaises(CurveError):
            validate_points(points, CurveLimits(25, 100, 15, 100))

    def test_missing_ranges_are_rejected(self):
        with self.assertRaises(CurveError):
            parse_curve("OD_FAN_CURVE:\\n0: 30C 15%")


if __name__ == "__main__":
    unittest.main()
