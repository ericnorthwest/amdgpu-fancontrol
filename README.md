# amdgpu-fancontrol

A modular, dependency-free Python CLI for AMDGPU fan control through Linux sysfs.

## Commands

```bash
sudo amdgpu-fancontrol --set-fan 100
sudo amdgpu-fancontrol --set-fan 65
sudo amdgpu-fancontrol --set-fan auto
sudo amdgpu-fancontrol --set-fan curve
sudo amdgpu-fancontrol --status
sudo amdgpu-fancontrol --list-devices
```

- A percentage selects fixed fan PWM using the kernel hwmon interface.
- `auto` restores the firmware/default fan curve and returns fan control to automatic mode.
- `curve` opens a curses-based editor for the five AMDGPU fan-curve anchor points.

The tool uses only the Python standard library. No daemon is required.

## Hardware and kernel interface

The preferred curve interface is:

`/sys/bus/pci/devices/<PCI-BDF>/gpu_od/fan_ctrl/fan_curve`

Curve points are written as `<index> <temperature-C> <fan-PWM-percent>`, followed by `c` to commit. Writing `r` restores the driver/firmware default curve.

Fixed PWM uses the AMDGPU hwmon files `pwm1_enable` and `pwm1`. The kernel documents `pwm1_enable=1` as manual PWM and `pwm1_enable=2` as automatic control.

See the [Linux kernel AMDGPU thermal documentation](https://docs.kernel.org/gpu/amdgpu/thermal.html).

## Install

Requires Python 3.10 or newer. The project has no runtime dependencies.

From a checkout, install the CLI with uv:

```bash
uv pip install --system .
```

Or run without installing:

```bash
sudo ./amdgpu-fancontrol --set-fan auto
```

After installation, write operations normally require root:

```bash
sudo amdgpu-fancontrol --set-fan 75
```

## Interactive curve editor

`sudo amdgpu-fancontrol --set-fan curve`

Keys:

- `↑` / `↓`: select an anchor point
- `←` / `→`: lower / raise fan speed
- `[` / `]`: lower / raise temperature
- `-` / `+`: change fan speed by 5%
- `s`: validate and apply the curve
- `a`: restore automatic firmware control
- `r`: load an example curve into the editor (does not apply it)
- `q`: quit without applying

If the driver reports an empty or invalid curve while running in automatic mode, the editor starts with a clearly labelled example curve. It is not written until you explicitly press `s`.

## Safety notes

- The CLI refuses values below the GPU's reported minimum PWM.
- Curve temperatures and fan percentages are checked against the ranges reported by the driver.
- Curve points must have increasing temperatures and non-decreasing fan speeds.
- The program does not change GPU clocks, voltage, power limits, or kernel parameters.
- Do not expose a privileged fan-control interface over a network.
- Fixed PWM is a manual setting; use `--set-fan auto` to return control to the GPU firmware.

## Development

Run tests with:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## License

MIT.
