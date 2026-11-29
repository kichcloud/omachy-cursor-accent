"""Native Hyprcursor (Wayland) theme compilation."""
from __future__ import annotations

import shutil
from pathlib import Path

from .common import THEME_NAME, log, run

def build_hyprcursor(plan: list[dict], work: Path, stage: Path) -> None:
    util = shutil.which("hyprcursor-util")
    if not util:
        log("warning: hyprcursor-util missing — Wayland will use the Xcursor fallback")
        return

    working = work / "hyprsrc"
    if working.exists():
        shutil.rmtree(working)
    cursors_dir = working / "hyprcursors"
    cursors_dir.mkdir(parents=True)
    (working / "manifest.toml").write_text(
        '[General]\n'
        f'cursors_directory = "hyprcursors"\n'
        f'name = "{THEME_NAME}"\n'
        'description = "Bibata cursors tinted with the active Omarchy theme"\n'
        'version = "1.0"\n'
        'author = "omarchy-bibata-accent"\n',
        encoding="utf-8",
    )

    for cursor in plan:
        shape = cursors_dir / cursor["name"]
        shape.mkdir(parents=True, exist_ok=True)
        hx, hy = cursor["hotspot"]
        lines = [
            "resize_algorithm = bilinear",
            f"hotspot_x = {hx / 256:.6f}",
            f"hotspot_y = {hy / 256:.6f}",
            "nominal_size = 1",
        ]
        for frame in cursor["frames"]:
            if cursor["animated"]:
                lines.append(f"define_size = 0, {frame.name}, {cursor['delay']}")
            else:
                lines.append(f"define_size = 0, {frame.name}")
        overrides = [alias for alias in cursor["symlinks"] if alias and alias != cursor["name"]]
        if overrides:
            lines.append("define_override = " + ";".join(overrides))
        for frame in cursor["frames"]:
            shutil.copyfile(frame, shape / frame.name)
        (shape / "meta.hl").write_text("\n".join(lines) + "\n", encoding="utf-8")

    out_parent = work / "hyprout"
    if out_parent.exists():
        shutil.rmtree(out_parent)
    out_parent.mkdir(parents=True)
    result = run([util, "--create", str(working), "-o", str(out_parent)], timeout=180)
    compiled = out_parent / f"theme_{THEME_NAME}"
    if not compiled.is_dir():
        raise RuntimeError(f"hyprcursor-util produced no theme: {result.stdout} {result.stderr}")
    for item in compiled.iterdir():
        destination = stage / item.name
        if destination.is_dir():
            shutil.rmtree(destination)
        elif destination.exists() or destination.is_symlink():
            destination.unlink()
        if item.is_dir():
            shutil.copytree(item, destination)
        else:
            shutil.copy2(item, destination)
    log(f"Hyprcursor: wrote {len(plan)} shapes")
