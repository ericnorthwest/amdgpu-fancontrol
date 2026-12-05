"""Command-line interface."""

from __future__ import annotations

import argparse
import os
import re
import sys

from . import __version__
from .controller import FanController
from .errors import FanControlError
from .hardware import discover_gpus, select_gpu
from .tui import edit_curve


_PERCENT_RE = re.compile(r"^\d{1,3}$")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="amdgpu-fancontrol",
        description="Control AMDGPU fan speed or edit its firmware fan curve.",
        epilog=(
            "Examples: --set-fan 100 | --set-fan 65 | --set-fan auto | "
            "--set-fan curve"
        ),
    )
    parser.add_argument(
        "--set-fan",
        metavar="VALUE",
        help="set a fixed percentage (0-100), restore firmware auto, or open curve editor",
    )
    parser.add_argument("--device", help="select a DRM card (card0) or PCI address (0000:05:00.0)")
    parser.add_argument("--status", action="store_true", help="show current fan mode and sensors")
    parser.add_argument("--list-devices", action="store_true", help="list supported AMD GPUs")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _require_root() -> None:
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        raise FanControlError("Changing fan settings requires root. Re-run with sudo.")


def _print_devices(devices) -> None:
    if not devices:
        print("No supported AMDGPU fan-control devices found.")
        return
    for gpu in devices:
        print(gpu.describe())


def _print_status(controller: FanController) -> None:
    status = controller.status()
    print(f"GPU: {controller.gpu.name} ({controller.gpu.pci_address}, {controller.gpu.card_name})")
    print(f"Fan mode: {status.mode}")
    print(f"PWM raw: {status.pwm if status.pwm is not None else 'n/a'}")
    print(f"Fan speed: {status.rpm if status.rpm is not None else 'n/a'} RPM")
    for label, temperature in status.temperatures:
        print(f"{label}: {temperature:.1f} °C")


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if not (args.set_fan is not None or args.status or args.list_devices):
        parser.print_help()
        return 0

    try:
        devices = discover_gpus()
        if args.list_devices:
            _print_devices(devices)
            if args.set_fan is None and not args.status:
                return 0

        if args.set_fan is None and not args.status:
            return 0

        gpu = select_gpu(devices, args.device)
        controller = FanController(gpu)

        if args.status:
            _print_status(controller)

        if args.set_fan is None:
            return 0

        value = args.set_fan.strip().lower()
        _require_root()

        if value == "auto":
            controller.set_auto()
            print(f"{gpu.card_name}: restored firmware automatic fan control.")
        elif value == "curve":
            result = edit_curve(controller)
            if result == "applied":
                print("Fan curve applied and committed.")
            elif result == "auto":
                print("Firmware automatic fan control restored.")
            else:
                print("No changes applied.")
        elif _PERCENT_RE.fullmatch(value):
            percent = int(value)
            raw = controller.set_fixed(percent)
            print(f"{gpu.card_name}: fixed fan speed set to {percent}% (PWM {raw}/255).")
        else:
            raise FanControlError("Invalid --set-fan value. Use 0-100, auto, or curve.")
        return 0
    except (FanControlError, OSError, ValueError) as exc:
        print(f"amdgpu-fancontrol: error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
