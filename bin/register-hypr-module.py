#!/usr/bin/env python3
"""Idempotently register (or remove) our Lua module in Hyprland's config.

Rewrites the file only when it actually changes, and always leaves exactly one
marked block. Called under flock by the setup script so a shell service and a
manual install cannot race each other.
"""

from __future__ import annotations

import sys
from pathlib import Path

START = "-- >>> omarchy-bibata-accent >>>"
END = "-- <<< omarchy-bibata-accent <<<"
REQUIRE = 'require("hypr.bibata-accent")'
BLOCK = f"\n{START}\n{REQUIRE}\n{END}\n"


def normalize(path: Path, *, remove: bool) -> bool:
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    out: list[str] = []
    skipping = False
    for line in text.splitlines(keepends=True):
        if START in line or START.replace("--", "#") in line:
            skipping = True
            continue
        if skipping:
            if END in line or END.replace("--", "#") in line:
                skipping = False
            continue
        if REQUIRE in line:
            continue
        out.append(line)
    result = "".join(out)
    if not remove:
        result = result.rstrip("\n") + BLOCK
    if result != text:
        path.write_text(result, encoding="utf-8")
        return True
    return False


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("usage: register-hypr-module.py <hyprland.lua> [--remove]")
    changed = normalize(Path(sys.argv[1]), remove="--remove" in sys.argv)
    print("changed" if changed else "unchanged")
