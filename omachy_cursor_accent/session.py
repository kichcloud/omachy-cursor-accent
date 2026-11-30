"""Publishing the theme to Hyprland, GSettings and XSETTINGS."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import time
from pathlib import Path

from .common import (
    ENV_CONF,
    HOME,
    HYPR_LUA,
    LOG_PATH,
    PLUGIN_DIR,
    THEME_NAME,
    XDG_DATA,
    XSETTINGS_BIN,
    XSETTINGS_CONFIG,
    XSETTINGS_PID,
    log,
    run,
)

def gsettings_get(schema: str, key: str) -> str:
    if not shutil.which("gsettings"):
        return ""
    try:
        return run(["gsettings", "get", schema, key], timeout=10).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return ""


def unquote(value: str) -> str:
    return value[1:-1] if len(value) >= 2 and value[0] == value[-1] == "'" else value


def cursor_visibility(value: str) -> None:
    """Toggle cursor:invisible via `hl.config` (hyprctl keyword needs a legacy parser)."""
    run(
        ["hyprctl", "eval", f"hl.config({{cursor = {{invisible = {value}}}}})"],
        check=False,
        timeout=10,
    )


def original_cursor_visibility() -> str:
    current = run(["hyprctl", "getoption", "cursor:invisible"], check=False, timeout=10).stdout
    match = re.search(r"bool:\s*(true|false)", current)
    return "true" if match and match.group(1) == "true" else "false"


def ensure_xsettings(theme: str, size: int) -> None:
    """PINNED FIX — see XSETTINGS_FIX_ID and README.md. Do not remove.

    Publish the cursor theme through XSETTINGS.

    Chromium/CEF (Steam) does not watch GSettings, but it does watch
    Gtk/CursorThemeName. Alternating the public alias in XSETTINGS makes it
    drop its cached X cursor; the next real pointer movement then loads the
    rewritten theme files with the new accent.
    """
    if not XSETTINGS_BIN.is_file() or not os.environ.get("DISPLAY"):
        return
    config_text = (
        "# Managed by omarchy-bibata-accent.\n"
        f'Gtk/CursorThemeName "{theme}"\n'
        f"Gtk/CursorThemeSize {size}\n"
    )
    XSETTINGS_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    changed = not XSETTINGS_CONFIG.is_file() or XSETTINGS_CONFIG.read_text(encoding="utf-8") != config_text
    if changed:
        XSETTINGS_CONFIG.write_text(config_text, encoding="utf-8")

    pid = 0
    try:
        pid = int(XSETTINGS_PID.read_text(encoding="utf-8"))
        if Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip() != "xsettingsd":
            pid = 0
    except (OSError, ValueError):
        pid = 0

    if pid:
        if changed:
            os.kill(pid, signal.SIGHUP)
        return

    with LOG_PATH.open("a", encoding="utf-8") as logfile:
        process = subprocess.Popen(
            [str(XSETTINGS_BIN), "-c", str(XSETTINGS_CONFIG)],
            stdin=subprocess.DEVNULL,
            stdout=logfile,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    XSETTINGS_PID.write_text(f"{process.pid}\n", encoding="utf-8")
    log(f"XSETTINGS: cursor theme {theme}")


def apply_live(config: dict, theme: str) -> None:
    size = config["size"]
    cursor_path = os.pathsep.join(
        [str(XDG_DATA / "icons"), str(HOME / ".icons"), "/usr/share/icons", "/usr/share/pixmaps"]
    )

    if shutil.which("hyprctl"):
        # Publish the real theme name, not the A/B alias: uwsm captures the
        # compositor environment at logout and feeds it to the next boot,
        # where an alias with no loaded config crashes setCursorFromName().
        env_pairs = (
            ("XCURSOR_THEME", THEME_NAME),
            ("XCURSOR_PATH", cursor_path),
            ("XCURSOR_SIZE", str(size)),
        )
        # One hyprctl round trip instead of three. Fall back to separate
        # calls if a path ever contains the batch separator.
        if all(";" not in value for _, value in env_pairs):
            batch = "; ".join(f"setenv {key} {value}" for key, value in env_pairs)
            run(["hyprctl", "--batch", batch], check=False, timeout=10)
        else:
            for key, value in env_pairs:
                run(["hyprctl", "setenv", key, value], check=False, timeout=10)
        # We no longer ship native .hlc files. Force the Xcursor fallback so
        # setCursorFromName() cannot fail on a missing hyprcursor theme.
        run(["hyprctl", "keyword", "cursor:enable_hyprcursor", "false"], check=False, timeout=10)
        # GSettings carries the A/B alias for the Steam cache-busting fix, but
        # Hyprland must keep using the real name from setcursor: with sync
        # enabled it would re-apply the alias and fall back to the stock cursor.
        run(["hyprctl", "keyword", "cursor:sync_gsettings_theme", "false"], check=False, timeout=10)
        # Use the real theme directory, not the A/B alias: the aliases exist
        # for GSettings/XSETTINGS cache busting, but their manifest still says
        # `name = Bibata-Accent`, and resolving a symlinked alias at compositor
        # startup can leave Hyprland with a null cursor surface.
        # A same-size setcursor does not always redraw the visible pointer
        # (Hyprland issue #6350); nudge the size once.
        run(["hyprctl", "setcursor", THEME_NAME, str(max(16, size - 1))], check=False, timeout=10)
        time.sleep(0.08)
        result = run(["hyprctl", "setcursor", THEME_NAME, str(size)], check=False, timeout=10)
        if result.returncode != 0:
            log(f"warning: hyprctl setcursor: {result.stderr.strip()}")
        else:
            log(f"Wayland: hyprctl setcursor {THEME_NAME} {size}")

    if shutil.which("dbus-update-activation-environment"):
        run(
            [
                "dbus-update-activation-environment",
                "--systemd",
                "XCURSOR_THEME",
                "XCURSOR_PATH",
                "XCURSOR_SIZE",
            ],
            check=False,
            timeout=10,
            env={**os.environ, "XCURSOR_THEME": THEME_NAME},
        )

    if shutil.which("gsettings"):
        run(
            ["gsettings", "set", "org.gnome.desktop.interface", "cursor-theme", theme],
            check=False,
            timeout=10,
        )
        run(
            ["gsettings", "set", "org.gnome.desktop.interface", "cursor-size", str(size)],
            check=False,
            timeout=10,
        )
        log(f"GTK/X11: GSettings cursor-theme={theme}, cursor-size={size}")

    ensure_xsettings(theme, size)
    if shutil.which("xsetroot") and os.environ.get("DISPLAY"):
        run(["xsetroot", "-cursor_name", "left_ptr"], check=False, timeout=10)

    # environment.d is inherited by the compositor before the user config and
    # our Lua module load. Publish the REAL theme name so Omarchy's
    # startup-cursor.lua never falls back to the A/B alias stored in GSettings
    # (resolving that alias with no config loaded crashes Hyprland).
    env_text = (
        "# Managed by omachy-cursor-accent; edits are overwritten on rebuild.\n"
        f"XCURSOR_THEME={THEME_NAME}\n"
        f"XCURSOR_PATH={cursor_path}\n"
        f"XCURSOR_SIZE={size}\n"
    )
    ENV_CONF.parent.mkdir(parents=True, exist_ok=True)
    if not ENV_CONF.is_file() or ENV_CONF.read_text(encoding="utf-8") != env_text:
        ENV_CONF.write_text(env_text, encoding="utf-8")

    # Omarchy calls theme-set hooks only at the end of a detached retint
    # chain. A Hyprland config reload happens right after the theme is staged,
    # so react to it here and recolour the cursor without that wait.
    # --if-changed exits early on an unchanged signature, so the compositor
    # keeps its default cursor after a fresh boot even though GSettings/XSETTINGS
    # already point at our theme. --refresh toggles the alias and re-publishes
    # the cursor without rebuilding the theme.
    command = shlex.quote(str(PLUGIN_DIR / "bin" / "bibata-accent")) + " apply --refresh"
    lua = (
        "-- Managed by omarchy-bibata-accent; edits are overwritten on rebuild.\n"
        f'hl.env("XCURSOR_THEME", "{THEME_NAME}")\n'
        f'hl.env("XCURSOR_PATH", "{cursor_path}")\n'
        f'hl.env("XCURSOR_SIZE", "{size}")\n'
        "hl.config({ cursor = { enable_hyprcursor = false, sync_gsettings_theme = false } })\n"
        "\n"
        # Omarchy clears the hypr.* Lua module cache on every config reload.
        # A global "already listening" flag survives that reload, so it would
        # silently prevent re-registration here. Register unconditionally when
        # this module is (re-)required.
        "hl.on('config.reloaded', function()\n"
        "  hl.timer(function()\n"
        f"    hl.exec_cmd({json.dumps(command)})\n"
        "  end, { timeout = 400, type = 'oneshot' })\n"
        "end)\n"
    )
    HYPR_LUA.parent.mkdir(parents=True, exist_ok=True)
    if not HYPR_LUA.is_file() or HYPR_LUA.read_text(encoding="utf-8") != lua:
        HYPR_LUA.write_text(lua, encoding="utf-8")
