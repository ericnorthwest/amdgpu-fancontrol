"""AMDGPU discovery and sysfs path mapping."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from .errors import DeviceNotFoundError


_CARD_RE = re.compile(r"card\d+$")


@dataclass(frozen=True)
class AmdGpu:
    """A discovered AMD GPU and its relevant sysfs paths."""

    card_name: str
    pci_address: str
    device_path: Path
    hwmon_path: Path | None

    @property
    def fan_ctrl_path(self) -> Path:
        return self.device_path / "gpu_od" / "fan_ctrl"

    @property
    def fan_curve_path(self) -> Path:
        return self.fan_ctrl_path / "fan_curve"

    @property
    def name(self) -> str:
        for attribute in ("product_name", "product_number", "device"):
            candidate = self.device_path / attribute
            try:
                value = candidate.read_text(encoding="utf-8").strip()
            except OSError:
                continue
            if value:
                return value
        return "AMD GPU"

    @property
    def supports_curve(self) -> bool:
        return self.fan_curve_path.is_file()

    @property
    def supports_fixed_pwm(self) -> bool:
        return bool(
            self.hwmon_path
            and (self.hwmon_path / "pwm1").is_file()
            and (self.hwmon_path / "pwm1_enable").is_file()
        )

    def describe(self) -> str:
        features = []
        if self.supports_fixed_pwm:
            features.append("fixed PWM")
        if self.supports_curve:
            features.append("fan curve")
        suffix = ", ".join(features) if features else "fan control unavailable"
        return f"{self.card_name}  {self.pci_address}  {self.name}  [{suffix}]"


def _find_hwmon(device_path: Path) -> Path | None:
    hwmon_root = device_path / "hwmon"
    if not hwmon_root.is_dir():
        return None
    candidates = sorted(hwmon_root.glob("hwmon*"))
    for candidate in candidates:
        if (candidate / "pwm1").is_file() and (candidate / "pwm1_enable").is_file():
            return candidate
    for candidate in candidates:
        if (candidate / "fan1_input").is_file():
            return candidate
    return candidates[0] if candidates else None


def discover_gpus(sys_root: Path = Path("/sys")) -> list[AmdGpu]:
    """Find AMD GPUs bound to amdgpu and exposing a fan-related sysfs node."""

    drm_root = sys_root / "class" / "drm"
    if not drm_root.exists():
        return []

    devices: list[AmdGpu] = []
    for card in sorted(drm_root.iterdir()):
        if not _CARD_RE.fullmatch(card.name):
            continue
        link = card / "device"
        if not link.exists():
            continue
        try:
            device_path = link.resolve(strict=True)
            vendor = (device_path / "vendor").read_text(encoding="ascii").strip().lower()
        except (OSError, RuntimeError):
            continue
        if vendor != "0x1002":
            continue

        driver_link = device_path / "driver"
        try:
            driver_name = driver_link.resolve(strict=True).name
        except (OSError, RuntimeError):
            continue
        if driver_name != "amdgpu":
            continue

        hwmon = _find_hwmon(device_path)
        gpu = AmdGpu(
            card_name=card.name,
            pci_address=device_path.name,
            device_path=device_path,
            hwmon_path=hwmon,
        )
        if gpu.supports_curve or gpu.supports_fixed_pwm:
            devices.append(gpu)
    return devices


def select_gpu(devices: list[AmdGpu], selector: str | None = None) -> AmdGpu:
    """Select a device by DRM card or PCI address; require an explicit choice if ambiguous."""

    if not devices:
        raise DeviceNotFoundError(
            "No AMDGPU device with a supported fan-control sysfs interface was found. "
            "Check that the amdgpu driver is loaded and ppfeaturemask enables OverDrive."
        )
    if selector:
        matches = [
            device
            for device in devices
            if selector in (device.card_name, device.pci_address)
        ]
        if len(matches) == 1:
            return matches[0]
        available = ", ".join(f"{d.card_name} ({d.pci_address})" for d in devices)
        raise DeviceNotFoundError(
            f"GPU '{selector}' was not found. Available devices: {available}"
        )
    if len(devices) > 1:
        available = ", ".join(f"{d.card_name} ({d.pci_address})" for d in devices)
        raise DeviceNotFoundError(
            "More than one supported AMD GPU was found. Select one with --device. "
            f"Available: {available}"
        )
    return devices[0]
