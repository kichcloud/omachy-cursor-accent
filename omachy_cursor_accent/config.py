"""Configuration, theme colours and palette mapping."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tomllib
from pathlib import Path

from .common import (
    BIBATA_VERSION,
    CONFIG_PATH,
    DEFAULT_CONFIG,
    THEME_ALIASES,
    XDG_CONFIG,
    XDG_STATE,
)

def load_config() -> dict:
    config = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.is_file():
        with CONFIG_PATH.open("rb") as handle:
            user = tomllib.load(handle)
        if not isinstance(user, dict):
            raise ValueError(f"{CONFIG_PATH}: expected a TOML table")
        for key in DEFAULT_CONFIG:
            if key in user:
                config[key] = user[key]
    size_raw = os.environ.get("XCURSOR_SIZE", "")
    if size_raw.isdigit() and int(size_raw) > 0:
        config["size"] = int(size_raw)
    config["size"] = max(16, min(128, int(config["size"])))
    sizes = sorted({int(s) for s in config["xcursor_sizes"] if 8 <= int(s) <= 256})
    if not sizes:
        sizes = list(DEFAULT_CONFIG["xcursor_sizes"])
    # XCURSOR_SIZE may differ from the configured raster sizes. Include it so
    # X11 clients get a native bitmap instead of a scaled one.
    if config["size"] not in sizes:
        sizes.append(config["size"])
    config["xcursor_sizes"] = sorted(sizes)
    config["animation_frames"] = max(1, min(54, int(config["animation_frames"])))
    if config["variant"] not in ("modern", "original"):
        raise ValueError("variant must be 'modern' or 'original'")
    if config["hand"] not in ("left", "right"):
        raise ValueError("hand must be 'left' or 'right'")
    return config


def theme_colors(theme_slug: str = "") -> dict[str, str]:
    """Read the colours Omarchy staged for the active theme.

    The staged copy under ~/.local/state/omarchy/current/theme already includes
    user overlays, so it is the single source of truth. Falls back to the
    user's theme folder and then to the packaged theme.
    """
    candidates: list[Path] = []
    staged = XDG_STATE / "omarchy" / "current" / "theme" / "colors.toml"
    if staged.is_file():
        candidates.append(staged)
    if theme_slug and re.fullmatch(r"[A-Za-z0-9._-]+", theme_slug):
        candidates.append(XDG_CONFIG / "omarchy" / "themes" / theme_slug / "colors.toml")
        omarchy_path = os.environ.get("OMARCHY_PATH", "/usr/share/omarchy")
        candidates.append(Path(omarchy_path) / "themes" / theme_slug / "colors.toml")
    current_name = XDG_STATE / "omarchy" / "current" / "theme.name"
    if current_name.is_file():
        slug = current_name.read_text(encoding="utf-8", errors="replace").strip()
        if re.fullmatch(r"[A-Za-z0-9._-]+", slug):
            candidates.append(XDG_CONFIG / "omarchy" / "themes" / slug / "colors.toml")
    seen: set[Path] = set()
    for path in candidates:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        try:
            with path.open("rb") as handle:
                data = tomllib.load(handle)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ValueError(f"cannot read {path}: {exc}") from exc
        return {str(k): str(v) for k, v in data.items()}
    raise FileNotFoundError("no colors.toml found for the active theme")


def parse_hex(value: str) -> tuple[int, int, int]:
    text = value.strip()
    if re.fullmatch(r"#[0-9A-Fa-f]{3}", text):
        return tuple(int(c * 2, 16) for c in text[1:])  # type: ignore[return-value]
    match = re.fullmatch(r"#?([0-9A-Fa-f]{6})([0-9A-Fa-f]{2})?", text)
    if not match:
        raise ValueError(f"not a hex colour: {value!r}")
    raw = match.group(1)
    return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)


def hex_of(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def luminance(rgb: tuple[int, int, int]) -> float:
    def channel(value: int) -> float:
        c = value / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def palette(colors: dict[str, str], config: dict) -> dict[str, str]:
    """Map theme colours onto Bibata's three SVG markers.

    The outline is picked for legibility from theme colours, always preferring
    the configured key unless it is too close to the fill.
    """
    def key(name: str, fallback: str) -> tuple[int, int, int]:
        value = colors.get(name) or colors.get(fallback, "")
        try:
            return parse_hex(value)
        except ValueError:
            return parse_hex(fallback)

    fill = key(str(config["fill"]), "#89b4fa")
    outline_key = key(str(config["outline"]), "#111111")
    shadow_key = key(str(config["shadow"]), "#101019")
    foreground = key("foreground", "#ffffff")
    background = key("background", "#111111")
    darker = key("darker_background", "#000000")
    light_foreground = key("light_foreground", "#ffffff")

    # An accent-coloured arrow is useless if its outline vanishes into it.
    candidates = [outline_key, background, darker, foreground, light_foreground]
    outline = max(candidates, key=lambda c: contrast(fill, c))
    if contrast(fill, outline) < 2.0:
        outline = (17, 17, 17) if luminance(fill) > 0.35 else (245, 245, 245)

    # The inner shadow keeps the material look without fighting the outline.
    shadow = shadow_key
    if contrast(shadow, outline) < 1.25:
        shadow = darker

    return {
        "fill": hex_of(fill),
        "outline": hex_of(outline),
        "shadow": hex_of(shadow),
    }


def full_palette(colors: dict[str, str], config: dict) -> dict[str, str]:
    """Palette plus the two theme colours used by Bibata's fixed badge fills."""
    result = palette(colors, config)
    result["body"] = colors.get("dark_background") or colors.get("background") or result["outline"]
    result["foreground"] = colors.get("foreground", "#ffffff")
    return result

def next_theme_name(state: dict) -> str:
    """Alternate the public alias so X11 apps and CEF see a real theme switch."""
    return THEME_ALIASES[0] if state.get("theme") != THEME_ALIASES[0] else THEME_ALIASES[1]


def signature(colors: dict[str, str], palette_data: dict[str, str], config: dict) -> str:
    # `size` only affects the live setcursor call, not the files on disk, so it
    # is compared separately in main() to avoid a pointless full rebuild.
    payload = {
        "bibata": BIBATA_VERSION,
        "variant": config["variant"],
        "hand": config["hand"],
        "sizes": config["xcursor_sizes"],
        "frames": config["animation_frames"],
        "hyprcursor": config["hyprcursor"],
        "source_dir": str(Path(str(config.get("source_dir") or "")).expanduser()),
        "palette": palette_data,
        "accent": colors.get("accent", ""),
        "background": colors.get("background", ""),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]
