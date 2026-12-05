"""Small, testable helpers for Linux sysfs access."""

from pathlib import Path

from .errors import SysfsError


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="ascii").strip()
    except OSError as exc:
        raise SysfsError(f"Cannot read {path}: {exc}") from exc


def write_text(path: Path, value: str) -> None:
    """Write one complete sysfs command/attribute value."""
    try:
        with path.open("w", encoding="ascii") as stream:
            stream.write(value)
            if not value.endswith("\n"):
                stream.write("\n")
    except OSError as exc:
        raise SysfsError(f"Cannot write {value!r} to {path}: {exc}") from exc


def read_int(path: Path | None, default: int | None = None) -> int | None:
    if path is None:
        return default
    try:
        return int(read_text(path).split()[0])
    except (SysfsError, ValueError, IndexError):
        return default
