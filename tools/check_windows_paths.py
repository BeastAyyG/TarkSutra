#!/usr/bin/env python3
"""Check tracked Git paths for Windows-invalid filename components."""
from __future__ import annotations

import re
import subprocess
import sys

DEVICE = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])$", re.IGNORECASE)
FORBIDDEN = frozenset('<>:"\\\\|?*')


def invalid_component(component: str) -> bool:
    return (
        not component
        or component.endswith((" ", "."))
        or any(c in FORBIDDEN or ord(c) < 32 for c in component)
        or bool(DEVICE.fullmatch(component.split(".", 1)[0]))
    )


def main() -> int:
    root = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip()
    data = subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
    paths = [p.decode("utf-8", "surrogateescape") for p in data.split(b"\0") if p]
    invalid = [p for p in paths if any(invalid_component(c) for c in p.split("/"))]
    for path in invalid:
        print(f"Windows-invalid filename: {path!r}", file=sys.stderr)
    print(f"{len(paths):,} paths checked; {len(invalid):,} invalid")
    return int(bool(invalid))


if __name__ == "__main__":
    sys.exit(main())
