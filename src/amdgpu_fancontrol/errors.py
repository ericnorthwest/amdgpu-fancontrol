"""Application-specific exceptions."""


class FanControlError(RuntimeError):
    """Base error for hardware and fan-control failures."""


class DeviceNotFoundError(FanControlError):
    """No suitable AMDGPU device could be found."""


class SysfsError(FanControlError):
    """A sysfs attribute could not be read or written."""


class CurveError(FanControlError):
    """A fan curve is invalid or unsupported by the driver."""
