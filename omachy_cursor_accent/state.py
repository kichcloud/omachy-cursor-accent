"""State file, theme installation and locking."""
from __future__ import annotations

import ctypes
import fcntl
import json
import os
import shutil
from pathlib import Path

from .common import (
    DEFAULT_LINK,
    ICON_DIR,
    LOCK_PATH,
    STATE_DIR,
    STATE_PATH,
    THEME_ALIASES,
    THEME_NAME,
    XCURSOR_MAGIC,
)

def theme_is_valid() -> bool:
    """Detect a theme whose files were zeroed by an unclean shutdown.

    A state.json signature can still match after a crash truncated the
    generated files, so callers must check the actual Xcursor payload too.
    """
    try:
        index = ICON_DIR / "index.theme"
        cursor = ICON_DIR / "cursors" / "left_ptr"
        if not index.is_file() or index.stat().st_size == 0:
            return False
        if not cursor.is_file() or cursor.stat().st_size < 16:
            return False
        with cursor.open("rb") as handle:
            return handle.read(4) == XCURSOR_MAGIC
    except OSError:
        return False


def write_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    temp = STATE_PATH.with_suffix(".tmp")
    temp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, STATE_PATH)


def read_state() -> dict:
    try:
        with STATE_PATH.open(encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}


def exchange_dirs(new: Path, live: Path) -> None:
    """Atomically exchange two directories so clients never see a gap."""
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renameat2(-100, os.fsencode(new), -100, os.fsencode(live), 2) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(new))


def install_theme(stage: Path) -> dict[str, str | None]:
    """Install the theme and describe what `default` was before, for cleanup."""
    ICON_DIR.parent.mkdir(parents=True, exist_ok=True)
    if ICON_DIR.exists():
        try:
            exchange_dirs(stage, ICON_DIR)
        except OSError:
            # No RENAME_EXCHANGE on this filesystem: two renames with a
            # brief gap, still safe enough for the compositor.
            old = ICON_DIR.with_name(THEME_NAME + ".old")
            shutil.rmtree(old, ignore_errors=True)
            os.replace(ICON_DIR, old)
            os.replace(stage, ICON_DIR)
            stage = old
    else:
        os.replace(stage, ICON_DIR)
    if stage.exists():
        shutil.rmtree(stage, ignore_errors=True)

    previous: dict[str, str | None] = {"target": None, "kind": None}
    if DEFAULT_LINK.is_symlink():
        previous["target"] = os.readlink(DEFAULT_LINK)
        previous["kind"] = "symlink"
        DEFAULT_LINK.unlink()
    elif DEFAULT_LINK.is_dir():
        # A real directory is not a symlink target: storing its own path would
        # make cleanup create a self-referential link.
        previous["kind"] = "dir"
        shutil.rmtree(DEFAULT_LINK)
    elif DEFAULT_LINK.exists():
        previous["target"] = str(DEFAULT_LINK)
        previous["kind"] = "file"
        DEFAULT_LINK.unlink()
    DEFAULT_LINK.symlink_to(THEME_NAME)
    for alias in THEME_ALIASES:
        link = ICON_DIR.parent / alias
        if link.is_dir() and not link.is_symlink():
            shutil.rmtree(link)
        elif link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(THEME_NAME)
    return previous

def acquire_lock():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    handle = LOCK_PATH.open("a+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle
