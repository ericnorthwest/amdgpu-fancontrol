import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from amdgpu_fancontrol.controller import FanController
from amdgpu_fancontrol.curve import make_example_curve
from amdgpu_fancontrol.errors import FanControlError
from amdgpu_fancontrol.hardware import AmdGpu


CURVE_TEXT = """OD_FAN_CURVE:
0: 0C 0%
1: 0C 0%
2: 0C 0%
3: 0C 0%
4: 0C 0%
OD_RANGE:
FAN_CURVE(hotspot temp): 25C 100C
FAN_CURVE(fan speed): 15% 100%
"""


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.hwmon = root / "hwmon" / "hwmon0"
        self.fan_ctrl = root / "gpu_od" / "fan_ctrl"
        self.hwmon.mkdir(parents=True)
        self.fan_ctrl.mkdir(parents=True)
        for name, value in {
            "pwm1": "0\n",
            "pwm1_enable": "2\n",
            "pwm1_min": "0\n",
            "pwm1_max": "255\n",
            "fan1_input": "0\n",
        }.items():
            (self.hwmon / name).write_text(value)
        (self.fan_ctrl / "fan_curve").write_text(CURVE_TEXT)
        (self.fan_ctrl / "fan_minimum_pwm").write_text(
            "FAN_MINIMUM_PWM:\n15\nOD_RANGE:\nMINIMUM_PWM: 15 100\n"
        )
        self.gpu = AmdGpu(
            card_name="card0",
            pci_address="0000:05:00.0",
            device_path=root,
            hwmon_path=self.hwmon,
        )
        self.controller = FanController(self.gpu)

    def tearDown(self):
        self.temp.cleanup()

    def test_fixed_pwm_switches_to_manual_and_converts_percentage(self):
        raw = self.controller.set_fixed(50)
        self.assertEqual(raw, 128)
        self.assertEqual((self.hwmon / "pwm1_enable").read_text().strip(), "1")
        self.assertEqual((self.hwmon / "pwm1").read_text().strip(), "128")

    def test_fixed_pwm_rejects_below_driver_minimum(self):
        with self.assertRaises(FanControlError):
            self.controller.set_fixed(10)

    def test_auto_restores_default_curve_and_hwmon_auto(self):
        self.controller.set_auto()
        self.assertEqual((self.fan_ctrl / "fan_curve").read_text().strip(), "r")
        self.assertEqual((self.hwmon / "pwm1_enable").read_text().strip(), "2")

    def test_curve_apply_sends_five_points_then_commit(self):
        points = make_example_curve(self.controller.read_curve().limits)
        writes = []

        def capture(path, value):
            writes.append((Path(path).name, value))

        with patch("amdgpu_fancontrol.controller.write_text", side_effect=capture):
            self.controller.apply_curve(points)

        self.assertEqual(
            [value for name, value in writes[:5]],
            [
                f"{i} {point.temperature} {point.pwm}"
                for i, point in enumerate(points)
            ],
        )
        self.assertEqual(writes[-1], ("fan_curve", "c"))


if __name__ == "__main__":
    unittest.main()
