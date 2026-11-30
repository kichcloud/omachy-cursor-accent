"""Shared constants and helpers for Omachy Cursor Accent."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

try:
    from PIL import Image, ImageChops
except ImportError:  # fall back to one rsvg-convert call per size
    Image = ImageChops = None

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

THEME_NAME = "Bibata-Accent"
# GSettings emits no change signal for an identical value, and X11 apps cache
# cursor images by theme name. Alternating aliases make every theme change a
# real theme switch for them; both point at the same generated theme folder.
THEME_ALIASES = (THEME_NAME + "-A", THEME_NAME + "-B")
BIBATA_VERSION = "2.0.7"
BIBATA_URL = (
    f"https://github.com/ful1e5/Bibata_Cursor/archive/refs/tags/"
    f"v{BIBATA_VERSION}.tar.gz"
)
# sha256 from the official bibata-cursor-theme AUR PKGBUILD for v2.0.7.
BIBATA_SHA256 = (
    "1f21e5cade53d668476f973bd8ec827882a0e32c38e0e766abf007f8b3b46313"
)
XCURSOR_TYPE = 0xFFFD0002
XCURSOR_MAGIC = b"Xcur"
XCURSOR_FILE_VERSION = 0x00010000  # 1.0, as written by the stock themes here

# Markers used by Bibata's render.json / svg files.
MARKER_FILL = "#00FF00"
MARKER_OUTLINE = "#0000FF"
MARKER_SHADOW = "#FF0000"

# Bibata's badge shapes (link, copy, dnd, person, …) use fixed colours in
# addition to the three placeholders. Leaving them untouched makes those
# cursors look foreign in X11 applications.
FIXED_COLOURS = {
    "#606060": "body", "#2c2c2c": "body",
    "#fe0000": "fill", "#06b231": "fill", "#5f3be4": "fill",
    "#179dd8": "fill", "#0a6857": "fill", "#f27400": "fill",
    "#fcb813": "fill", "#f05024": "fill", "#7eba41": "fill",
    "#32a0da": "fill", "#fdbe2a": "fill", "#f1613a": "fill",
    "#96c865": "fill", "#4faddf": "fill",
}

# One compiled expression for every token. A single pass is essential: doing
# sequential re.sub() calls rewrites colours we just inserted whenever a
# palette colour happens to be another marker (e.g. accent #FF0000 is also
# the shadow marker).
_RECOLOR_RE = re.compile(
    "|".join(
        re.escape(token)
        for token in (
            MARKER_FILL,
            MARKER_OUTLINE,
            MARKER_SHADOW,
            *FIXED_COLOURS,
            'fill="black"',
            'fill="white"',
        )
    ),
    re.IGNORECASE,
)

DEFAULT_CONFIG = {
    "variant": "modern",       # modern | original
    "hand": "left",            # left | right
    "size": 24,                # only a fallback; XCURSOR_SIZE wins
    "xcursor_sizes": [24, 36, 48],
    "animation_frames": 12,    # cap for the raster Xcursor animation
    "fill": "accent",          # key in the active theme's colors.toml
    "outline": "dark_background",
    "shadow": "darker_background",
    "source_dir": "",          # optional local Bibata source tree
    "hyprcursor": False,       # native .hlc files can crash Hyprland at boot; Xcursor is the safe fallback
}

HOME = Path(os.environ.get("HOME", str(Path.home())))
XDG_CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config"))
XDG_CACHE = Path(os.environ.get("XDG_CACHE_HOME", HOME / ".cache"))
XDG_STATE = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local" / "state"))
XDG_DATA = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local" / "share"))

# Derived from the script location so renames/manual installs cannot desync
# the code from its configuration. Omarchy installs this file as
# ~/.config/omarchy/plugins/<id>/bin/bibata-accent.
PLUGIN_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = PLUGIN_DIR / "config.toml"
STATE_DIR = XDG_STATE / "omarchy-bibata-accent"
STATE_PATH = STATE_DIR / "state.json"
LOG_PATH = STATE_DIR / "bibata-accent.log"
LOCK_PATH = STATE_DIR / "apply.lock"
CACHE_DIR = XDG_CACHE / "omarchy-bibata-accent"
SOURCE_DIR = CACHE_DIR / f"bibata-v{BIBATA_VERSION}"
WORK_DIR = CACHE_DIR / "work"
ICON_DIR = XDG_DATA / "icons" / THEME_NAME
DEFAULT_LINK = XDG_DATA / "icons" / "default"
HYPR_LUA = XDG_CONFIG / "hypr" / "bibata-accent.lua"
ENV_CONF = XDG_CONFIG / "environment.d" / "99-bibata-accent.conf"
# PINNED FIX (do not remove): live cursor refresh inside Steam.
# Verified mechanism: alternating Gtk/CursorThemeName in XSETTINGS makes CEF
# drop its cached cursor; the next real pointer move loads the new theme.
XSETTINGS_FIX_ID = "omarchy-bibata-accent/xsettings-cursor-refresh/v1"
XSETTINGS_BIN = HOME / ".local" / "bin" / "xsettingsd"
XSETTINGS_CONFIG = XDG_CONFIG / "xsettingsd" / "xsettingsd.conf"
XSETTINGS_PID = STATE_DIR / "xsettingsd.pid"
# Hyprland's cursor ticker runs about every 500 ms. We keep the pointer
# hidden for this long so the ticker observes the already-installed theme.
# Overridable for live testing: 0.55 restores the old conservative value.
try:
    CURSOR_REFRESH_WINDOW = float(os.environ.get("OMACHY_CURSOR_REFRESH_WINDOW", "0.12"))
except ValueError:
    CURSOR_REFRESH_WINDOW = 0.12

def log(message: str) -> None:
    print(f"[bibata-accent] {message}", flush=True)


def run(
    cmd: list[str],
    *,
    check: bool = True,
    timeout: int = 30,
    text: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    """Run a command without a shell; every argument stays literal."""
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=text,
        check=check,
        timeout=timeout,
        env=env,
    )
