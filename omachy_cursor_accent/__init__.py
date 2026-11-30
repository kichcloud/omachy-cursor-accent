"""Omachy Cursor Accent — cursor theme generation and live application.

The individual modules are also exported here so the historical
``bin/bibata-accent`` entry point can keep re-exporting a flat API.
"""

from . import cli, common, config, hyprcursor, raster, session, source, state
from .cli import build, main
from .common import (
    BIBATA_SHA256,
    BIBATA_URL,
    BIBATA_VERSION,
    CONFIG_PATH,
    CURSOR_REFRESH_WINDOW,
    DEFAULT_CONFIG,
    DEFAULT_LINK,
    FIXED_COLOURS,
    HOME,
    ICON_DIR,
    MARKER_FILL,
    MARKER_OUTLINE,
    MARKER_SHADOW,
    PLUGIN_DIR,
    STATE_DIR,
    THEME_ALIASES,
    THEME_NAME,
    XCURSOR_FILE_VERSION,
    XCURSOR_MAGIC,
    XCURSOR_TYPE,
    XDG_CACHE,
    XDG_CONFIG,
    XDG_DATA,
    XDG_STATE,
    XSETTINGS_FIX_ID,
    log,
    run,
)
from .config import (
    contrast,
    full_palette,
    hex_of,
    load_config,
    luminance,
    next_theme_name,
    palette,
    parse_hex,
    signature,
    theme_colors,
)
from .hyprcursor import build_hyprcursor
from .raster import (
    build_xcursor,
    decode_png,
    png_rgba,
    premultiply,
    rasterize,
    render_svg,
    write_xcursor,
)
from .session import (
    apply_live,
    cursor_visibility,
    ensure_xsettings,
    gsettings_get,
    original_cursor_visibility,
    unquote,
)
from .source import cursor_plan, ensure_source, recolor_svg, sample_frames
from .state import (
    acquire_lock,
    exchange_dirs,
    install_theme,
    read_state,
    theme_is_valid,
    write_state,
)

__all__ = [
    "BIBATA_SHA256", "BIBATA_URL", "BIBATA_VERSION", "CONFIG_PATH",
    "CURSOR_REFRESH_WINDOW", "DEFAULT_CONFIG", "DEFAULT_LINK",
    "FIXED_COLOURS", "HOME", "ICON_DIR", "MARKER_FILL",
    "MARKER_OUTLINE", "MARKER_SHADOW", "PLUGIN_DIR", "STATE_DIR",
    "THEME_ALIASES", "THEME_NAME", "XCURSOR_FILE_VERSION", "XCURSOR_MAGIC",
    "XCURSOR_TYPE", "XDG_CACHE", "XDG_CONFIG", "XDG_DATA", "XDG_STATE",
    "XSETTINGS_FIX_ID", "log", "run", "contrast", "full_palette", "hex_of",
    "load_config", "luminance", "next_theme_name", "palette", "parse_hex",
    "signature", "theme_colors", "build_hyprcursor", "build_xcursor",
    "decode_png", "png_rgba", "premultiply", "rasterize", "render_svg",
    "write_xcursor", "apply_live", "cursor_visibility", "ensure_xsettings",
    "gsettings_get", "original_cursor_visibility", "unquote", "cursor_plan",
    "ensure_source", "recolor_svg", "sample_frames", "acquire_lock",
    "exchange_dirs", "install_theme", "read_state", "theme_is_valid",
    "write_state", "build",
    "main", "cli", "common", "config", "hyprcursor", "raster", "session",
    "source", "state",
]
