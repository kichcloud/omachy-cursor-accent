"""Bibata source management and SVG preparation."""
from __future__ import annotations

import hashlib
import io
import os
import shutil
import tarfile
import tempfile
import tomllib
import urllib.request
from pathlib import Path

from .common import (
    BIBATA_SHA256,
    BIBATA_URL,
    BIBATA_VERSION,
    CACHE_DIR,
    FIXED_COLOURS,
    MARKER_FILL,
    MARKER_OUTLINE,
    MARKER_SHADOW,
    SOURCE_DIR,
    _RECOLOR_RE,
    log,
)

def ensure_source(config: dict) -> Path:
    override = str(config.get("source_dir") or "").strip()
    if override:
        source = Path(override).expanduser()
        if not (source / "configs" / "normal" / "x.build.toml").is_file():
            raise FileNotFoundError(f"source_dir has no Bibata build config: {source}")
        return source

    source = SOURCE_DIR
    marker = source / ".omarchy-bibata-accent-ok"
    if (
        marker.is_file()
        and all((source / "svg" / name).is_dir() for name in ("modern", "original"))
        and list((source / "svg" / "modern" / "wait").glob("*.svg"))
    ):
        return source

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    log(f"downloading pinned Bibata v{BIBATA_VERSION} sources")
    request = urllib.request.Request(BIBATA_URL, headers={"User-Agent": "omarchy-bibata-accent"})
    with urllib.request.urlopen(request, timeout=60) as response:
        archive = response.read()

    digest = hashlib.sha256(archive).hexdigest()
    if digest != BIBATA_SHA256:
        raise ValueError(f"Bibata archive sha256 mismatch: {digest}")

    top = f"Bibata_Cursor-{BIBATA_VERSION}"
    staging = Path(tempfile.mkdtemp(prefix="bibata-src-", dir=CACHE_DIR))
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            files: dict[str, bytes] = {}
            links: dict[str, str] = {}
            for member in tar.getmembers():
                parts = Path(member.name).parts
                if not parts or parts[0] != top or len(parts) == 1:
                    continue
                relative = str(Path(*parts[1:]))
                if member.isfile():
                    handle = tar.extractfile(member)
                    if handle is not None:
                        files[relative] = handle.read()
                elif member.issym():
                    links[relative] = member.linkname

            def normalise(relative: str, target: str) -> str:
                parts: list[str] = []
                for component in (Path(relative).parent / target).parts:
                    if component == "..":
                        if parts:
                            parts.pop()
                    elif component not in (".", ""):
                        parts.append(component)
                return "/".join(parts)

            # Upstream keeps svg/modern, svg/original, ... as symlink farms:
            # individual SVGs and whole animation directories link into svg/groups.
            link_targets = {
                relative: normalise(relative, target)
                for relative, target in links.items()
                if not target.startswith("/")
            }

            def resolve(relative: str, visited: frozenset[str] = frozenset()) -> bytes | None:
                """Dereference a symlink to a file, inside the archive only."""
                if relative in visited:
                    return None
                if relative in files:
                    return files[relative]
                target = link_targets.get(relative)
                if target is None:
                    return None
                return resolve(target, visited | {relative})

            def write(relative: str, content: bytes) -> None:
                destination = staging / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(content)

            # Directory symlinks first (e.g. svg/modern/wait -> ../groups/shared/wait).
            for relative, target in link_targets.items():
                prefix = target + "/"
                for source_path, content in files.items():
                    if source_path.startswith(prefix):
                        write(relative + "/" + source_path[len(prefix) :], content)
                for source_path in link_targets:
                    if source_path.startswith(prefix):
                        content = resolve(source_path)
                        if content is not None:
                            write(relative + "/" + source_path[len(prefix) :], content)

            for relative, content in files.items():
                write(relative, content)
            for relative in link_targets:
                content = resolve(relative)
                if content is not None:
                    write(relative, content)

        if SOURCE_DIR.exists():
            shutil.rmtree(SOURCE_DIR)
        os.replace(staging, SOURCE_DIR)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)

    (SOURCE_DIR / ".omarchy-bibata-accent-ok").write_text(digest + "\n", encoding="utf-8")
    return source


def recolor_svg(text: str, colors: dict[str, str]) -> str:
    """Replace every Bibata marker exactly once, in a single pass.

    Sequential substitutions corrupt the result when a palette colour is
    itself another marker (a red accent collides with MARKER_SHADOW, a blue
    accent with MARKER_OUTLINE), so all tokens are matched together and the
    replacement is looked up by the matched text.
    """
    body = colors.get("body") or colors["outline"]
    foreground = colors.get("foreground") or "#ffffff"
    mapping = {
        MARKER_FILL.lower(): colors["fill"],
        MARKER_OUTLINE.lower(): colors["outline"],
        MARKER_SHADOW.lower(): colors["shadow"],
        'fill="black"': f'fill="{body}"',
        'fill="white"': f'fill="{foreground}"',
    }
    for marker, role in FIXED_COLOURS.items():
        mapping[marker.lower()] = colors.get(role) or body
    return _RECOLOR_RE.sub(lambda match: mapping[match.group(0).lower()], text)


def sample_frames(frames: list[Path], limit: int) -> list[Path]:
    if len(frames) <= limit:
        return frames
    step = (len(frames) - 1) / (limit - 1) if limit > 1 else 1
    indices = sorted({round(i * step) for i in range(limit)})
    return [frames[i] for i in indices]


def cursor_plan(source: Path, config: dict, colors: dict[str, str], work: Path) -> list[dict]:
    """Resolve Bibata's x.build.toml into a list of cursors to build."""
    hand_suffix = "-right" if config["hand"] == "right" else ""
    svg_dir = source / "svg" / f"{config['variant']}{hand_suffix}"
    if not svg_dir.is_dir():
        raise FileNotFoundError(f"Bibata SVG set not found: {svg_dir}")
    config_dir = source / "configs" / (
        "right" if config["hand"] == "right" else "normal"
    )
    with (config_dir / "x.build.toml").open("rb") as handle:
        build = tomllib.load(handle)

    fallback = build.get("cursors", {}).get("fallback_settings", {})
    default_hotspot = (int(fallback.get("x_hotspot", 128)), int(fallback.get("y_hotspot", 128)))
    default_delay = int(fallback.get("x11_delay", 40))

    out_svg = work / "svg"
    out_svg.mkdir(parents=True, exist_ok=True)
    plan: list[dict] = []

    for name, entry in build.get("cursors", {}).items():
        if name == "fallback_settings" or not isinstance(entry, dict):
            continue
        pattern = str(entry.get("png", ""))
        if not pattern.endswith(".png"):
            continue
        stem = pattern[:-4]
        if "*" in stem:
            # Bibata keeps animation frames in svg/<variant>/<name>/<name>-NN.svg
            stem = stem.split("*", 1)[0].rstrip("-")
            frame_dir = svg_dir / stem
            if frame_dir.is_dir():
                candidates = sorted(frame_dir.glob("*.svg"))
            else:
                candidates = sorted(svg_dir.glob(f"{stem}*.svg"))
            animated = True
            # Keep every frame: Hyprcursor uses SVGs and can afford all of them.
            # Only the raster Xcursor pass downsamples to animation_frames.
        else:
            candidates = [svg_dir / f"{stem}.svg"]
            animated = False
        candidates = [p for p in candidates if p.is_file()]
        if not candidates:
            log(f"warning: no SVG for {name} ({pattern}) — skipped")
            continue

        frame_paths: list[Path] = []
        for frame in candidates:
            target = out_svg / frame.name
            target.write_text(recolor_svg(frame.read_text(encoding="utf-8"), colors), encoding="utf-8")
            frame_paths.append(target)

        plan.append(
            {
                "name": str(entry.get("x11_name", name)),
                "frames": frame_paths,
                "hotspot": (
                    int(entry.get("x_hotspot", default_hotspot[0])),
                    int(entry.get("y_hotspot", default_hotspot[1])),
                ),
                "delay": int(entry.get("x11_delay", default_delay)),
                "animated": animated,
                "symlinks": [str(s) for s in entry.get("x11_symlinks", [])],
            }
        )
    if not plan:
        raise ValueError("Bibata source produced no cursor shapes")
    return plan
