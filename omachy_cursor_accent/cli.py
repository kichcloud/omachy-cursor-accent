"""Build orchestration and command line interface."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time

from .common import (
    BIBATA_VERSION,
    CURSOR_REFRESH_WINDOW,
    ICON_DIR,
    THEME_NAME,
    WORK_DIR,
    log,
)
from .config import (
    full_palette,
    load_config,
    next_theme_name,
    signature,
    theme_colors,
)
from .hyprcursor import build_hyprcursor
from .raster import build_xcursor
from .session import (
    apply_live,
    cursor_visibility,
    gsettings_get,
    original_cursor_visibility,
    unquote,
)
from .source import cursor_plan, ensure_source
from .state import acquire_lock, install_theme, read_state, theme_is_valid, write_state

def build(theme_slug: str = "", *, force: bool = False, config: dict | None = None) -> None:
    config = config or load_config()
    colors = theme_colors(theme_slug)
    palette_data = full_palette(colors, config)
    digest = signature(colors, palette_data, config)
    state = read_state()
    # Alternate the public theme name so GSettings and X11 apps see a change.
    theme_name = next_theme_name(state)
    if (
        not force
        and state.get("signature") == digest
        and ICON_DIR.is_dir()
        and theme_is_valid()
    ):
        log(f"nothing to rebuild (signature {digest})")
        return

    source = ensure_source(config)
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True)
    plan = cursor_plan(source, config, palette_data, WORK_DIR)
    stage = WORK_DIR / "stage"
    stage.mkdir()
    build_xcursor(plan, config, stage)
    if config["hyprcursor"]:
        build_hyprcursor(plan, WORK_DIR, stage)

    previous = install_theme(stage)
    write_state(
        {
            "signature": digest,
            "theme": theme_name,
            "size": config["size"],
            "palette": palette_data,
            "bibata": BIBATA_VERSION,
            "previous_default_link": state.get("previous_default_link", previous["target"]),
            "previous_default_link_kind": state.get("previous_default_link_kind", previous["kind"]),
            "previous_gtk_theme": state.get(
                "previous_gtk_theme", unquote(gsettings_get("org.gnome.desktop.interface", "cursor-theme"))
            ),
            "previous_gtk_size": state.get(
                "previous_gtk_size", gsettings_get("org.gnome.desktop.interface", "cursor-size")
            ),
            "previous_xcursor_theme": state.get("previous_xcursor_theme", os.environ.get("XCURSOR_THEME", "")),
            "previous_xcursor_path": state.get("previous_xcursor_path", os.environ.get("XCURSOR_PATH", "")),
            "previous_xcursor_size": state.get("previous_xcursor_size", os.environ.get("XCURSOR_SIZE", "")),
            "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
    )
    log(f"installed {ICON_DIR} (signature {digest})")

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bibata-accent", description=__doc__)
    parser.add_argument(
        "command",
        nargs="?",
        default="apply",
        choices=["build", "apply", "status", "config"],
        help="build only, build+apply (default), show state, or dump config",
    )
    parser.add_argument("theme_slug", nargs="?", default="", help="theme slug from the hook")
    parser.add_argument("--force", action="store_true", help="rebuild even if unchanged")
    parser.add_argument(
        "--refresh", action="store_true", help="toggle the alias and re-apply without rebuilding"
    )
    parser.add_argument(
        "--if-changed", action="store_true", help="only act when colours or config changed"
    )
    parser.add_argument("--no-hyprcursor", action="store_true", help="skip the native Wayland theme")
    parser.add_argument("--verbose", action="store_true", help="keep going with detailed subprocess errors")
    args = parser.parse_args(argv)

    try:
        config = load_config()
        if args.no_hyprcursor:
            config["hyprcursor"] = False

        if args.command == "config":
            print(json.dumps(config, indent=2))
            return 0
        if args.command == "status":
            state = read_state()
            print(json.dumps(state, indent=2, sort_keys=True))
            return 0

        skip_build = False
        if args.if_changed:
            colors = theme_colors()
            current = full_palette(colors, config)
            cached = read_state()
            if (
                cached.get("signature") == signature(colors, current, config)
                and ICON_DIR.is_dir()
                and theme_is_valid()
            ):
                if cached.get("size") == config["size"]:
                    return 0
                # Only the live size changed: publish it without re-rendering.
                skip_build = True

        # `--refresh` is the escape hatch for caches that ignore GSettings:
        # flip A/B and re-apply the very same theme files.
        if (
            args.refresh
            and ICON_DIR.is_dir()
            and theme_is_valid()
            and (skip_build or not args.if_changed)
        ):
            skip_build = True

        lock = acquire_lock()
        if lock is None:
            log("another build is already running — exiting")
            return 0
        with lock:
            if args.command == "build":
                build(args.theme_slug, force=args.force, config=config)
            elif args.refresh and skip_build:
                cached = read_state()
                theme = next_theme_name(cached)
                cached["theme"] = theme
                cached["size"] = config["size"]
                write_state(cached)
                apply_live(config, theme)
            else:
                # Hide before the rebuild: Hyprland's 500 ms rendering ticker
                # hides/starts the pointer in parallel with our work, and
                # showing it afterwards reloads the current shape from the new
                # theme. This removes the wait from the apply path.
                original = original_cursor_visibility()
                cursor_visibility("true")
                started = time.monotonic()
                try:
                    if skip_build:
                        cached = read_state()
                        cached["size"] = config["size"]
                        write_state(cached)
                    else:
                        build(args.theme_slug, force=args.force, config=config)
                    # `hyprctl reload` from the theme switch resets runtime
                    # config overrides, including our hidden cursor. If that
                    # happened, hide again now that the reload is over —
                    # otherwise the final "show" is a no-op and the compositor
                    # keeps the old cursor image until a shape change.
                    if original_cursor_visibility() != "true":
                        cursor_visibility("true")
                        time.sleep(CURSOR_REFRESH_WINDOW)
                    else:
                        remaining = CURSOR_REFRESH_WINDOW - (time.monotonic() - started)
                        if remaining > 0:
                            time.sleep(remaining)
                    apply_live(config, read_state().get("theme", THEME_NAME))
                finally:
                    cursor_visibility(original)
        return 0
    except Exception as exc:  # noqa: BLE001 - a hook must never take down the theme switch
        print(f"[bibata-accent] error: {exc}", file=sys.stderr, flush=True)
        if args.verbose:
            raise
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
