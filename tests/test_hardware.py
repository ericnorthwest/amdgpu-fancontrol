import tempfile
import unittest
from pathlib import Path

from amdgpu_fancontrol.hardware import discover_gpus, select_gpu
from amdgpu_fancontrol.errors import DeviceNotFoundError


class HardwareDiscoveryTests(unittest.TestCase):
    def test_discovers_only_amd_gpu_bound_to_amdgpu(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            drm = root / "class" / "drm"
            devices = root / "devices"
            drivers = root / "drivers"
            drm.mkdir(parents=True)
            devices.mkdir()
            (drivers / "amdgpu").mkdir(parents=True)
            (drivers / "nvidia").mkdir(parents=True)

            amd = devices / "0000:05:00.0"
            (amd / "hwmon" / "hwmon3").mkdir(parents=True)
            (amd / "gpu_od" / "fan_ctrl").mkdir(parents=True)
            (amd / "vendor").write_text("0x1002\n")
            (amd / "device").write_text("0x7480\n")
            (amd / "driver").symlink_to(drivers / "amdgpu")
            (amd / "hwmon" / "hwmon3" / "pwm1").write_text("0\n")
            (amd / "hwmon" / "hwmon3" / "pwm1_enable").write_text("2\n")
            (amd / "gpu_od" / "fan_ctrl" / "fan_curve").write_text("curve\n")
            (drm / "card0").mkdir()
            (drm / "card0" / "device").symlink_to(amd)

            nvidia = devices / "0000:06:00.0"
            nvidia.mkdir()
            (nvidia / "vendor").write_text("0x10de\n")
            (nvidia / "driver").symlink_to(drivers / "nvidia")
            (drm / "card1").mkdir()
            (drm / "card1" / "device").symlink_to(nvidia)

            found = discover_gpus(root)
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0].card_name, "card0")
            self.assertEqual(found[0].pci_address, "0000:05:00.0")
            self.assertTrue(found[0].supports_fixed_pwm)
            self.assertTrue(found[0].supports_curve)
            self.assertEqual(select_gpu(found, "card0"), found[0])

    def test_requires_selector_when_multiple_gpus(self):
        class FakeGpu:
            card_name = "card0"
            pci_address = "0000:05:00.0"

        class FakeGpu2:
            card_name = "card1"
            pci_address = "0000:06:00.0"

        with self.assertRaises(DeviceNotFoundError):
            select_gpu([FakeGpu(), FakeGpu2()])


if __name__ == "__main__":
    unittest.main()
