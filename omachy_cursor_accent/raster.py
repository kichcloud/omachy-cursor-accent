"""PNG decoding, Xcursor writing and parallel rasterisation."""
from __future__ import annotations

import io
import os
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .common import (
    Image,
    ImageChops,
    XCURSOR_FILE_VERSION,
    XCURSOR_MAGIC,
    XCURSOR_TYPE,
    THEME_NAME,
    log,
    run,
)
from .source import sample_frames

def decode_png(data: bytes) -> tuple[int, int, bytes]:
    """Decode a non-interlaced 8-bit RGB/RGBA PNG into raw RGBA bytes."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not a PNG")
    pos = 8
    width = height = depth = colour_type = 0
    idat = bytearray()
    while pos + 12 <= len(data):
        length = struct.unpack_from(">I", data, pos)[0]
        kind = data[pos + 4 : pos + 8]
        chunk = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, colour_type, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
            if depth != 8 or interlace != 0 or colour_type not in (2, 6):
                raise ValueError(f"unsupported PNG: depth={depth} type={colour_type} interlace={interlace}")
        elif kind == b"IDAT":
            idat.extend(chunk)
        elif kind == b"IEND":
            break
    if not width or not height:
        raise ValueError("PNG has no IHDR")

    bpp = 4 if colour_type == 6 else 3
    stride = width * bpp
    raw = zlib.decompress(bytes(idat))
    rows = bytearray()
    previous = bytearray(stride)
    offset = 0
    for _ in range(height):
        filter_type = raw[offset]
        offset += 1
        line = bytearray(raw[offset : offset + stride])
        offset += stride
        if len(line) != stride:
            raise ValueError("truncated PNG")
        if filter_type == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif filter_type == 2:
            for i in range(stride):
                line[i] = (line[i] + previous[i]) & 0xFF
        elif filter_type == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + previous[i]) >> 1)) & 0xFF
        elif filter_type == 4:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                up = previous[i]
                up_left = previous[i - bpp] if i >= bpp else 0
                guess = left + up - up_left
                distances = (abs(guess - left), abs(guess - up), abs(guess - up_left))
                predictor = (left, up, up_left)[distances.index(min(distances))]
                line[i] = (line[i] + predictor) & 0xFF
        elif filter_type != 0:
            raise ValueError(f"unknown PNG filter {filter_type}")
        rows.extend(line)
        previous = line

    if colour_type == 2:
        rgba = bytearray()
        for i in range(0, len(rows), 3):
            rgba.extend(rows[i : i + 3])
            rgba.append(0xFF)
        return width, height, bytes(rgba)
    return width, height, bytes(rows)


def png_rgba(data: bytes) -> tuple[int, int, bytes]:
    """Decode an rsvg PNG, preferring PIL's C decoder when it is available."""
    if Image is not None:
        with Image.open(io.BytesIO(data)) as image:
            rgba = image.convert("RGBA")
            return rgba.width, rgba.height, rgba.tobytes()
    return decode_png(data)


def render_svg(svg: Path, size: int, cache: dict) -> bytes:
    key = (str(svg), size)
    if key in cache:
        return cache[key]
    result = run(
        ["rsvg-convert", "-w", str(size), "-h", str(size), "-f", "png", str(svg)],
        timeout=30,
        text=False,
    )
    if not result.stdout:
        raise RuntimeError(f"rsvg-convert failed for {svg}: {result.stderr.strip()}")
    cache[key] = result.stdout
    return result.stdout


def rasterize(frame: Path, size: int, cache: dict, base_size: int) -> tuple[int, int, bytes]:
    """Render a shape once at base_size, then scale it to the requested size."""
    key = (str(frame), size)
    if key in cache:
        return cache[key]
    if Image is not None:
        base = cache.get(str(frame))
        if base is None:
            width, height, rgba = png_rgba(render_svg(frame, base_size, {}))
            base = Image.frombytes("RGBA", (width, height), rgba)
            cache[str(frame)] = base
        result = (size, size, base.resize((size, size), Image.Resampling.LANCZOS).tobytes())
    else:
        result = decode_png(render_svg(frame, size, {}))
    cache[key] = result
    return result


def premultiply(rgba: bytes) -> bytes:
    """Convert straight RGBA to Xcursor's premultiplied ARGB byte order.

    Xcursor stores premultiplied ARGB; on little-endian hosts that is B,G,R,A
    in memory. PIL does the channel math in C; the loop is the no-PIL fallback.
    """
    if not rgba:
        return b""
    if ImageChops is not None:
        image = Image.frombytes("RGBA", (len(rgba) // 4, 1), rgba)
        red, green, blue, alpha = image.split()
        return Image.merge(
            "RGBA",
            (
                ImageChops.multiply(blue, alpha),
                ImageChops.multiply(green, alpha),
                ImageChops.multiply(red, alpha),
                alpha,
            ),
        ).tobytes()
    pixels = bytearray(len(rgba))
    for offset in range(0, len(rgba), 4):
        alpha = rgba[offset + 3]
        pixels[offset] = rgba[offset + 2] * alpha // 255
        pixels[offset + 1] = rgba[offset + 1] * alpha // 255
        pixels[offset + 2] = rgba[offset] * alpha // 255
        pixels[offset + 3] = alpha
    return bytes(pixels)


def write_xcursor(path: Path, images: list[dict]) -> None:
    """Write an Xcursor file: 16-byte header, TOC, then 36-byte image chunks."""
    header = struct.pack("<4sIII", XCURSOR_MAGIC, 16, XCURSOR_FILE_VERSION, len(images))
    toc = bytearray()
    chunks = bytearray()
    position = len(header) + 12 * len(images)
    for image in images:
        pixels = premultiply(image["rgba"])
        chunk = struct.pack(
            "<IIIIIIIII",
            36,
            XCURSOR_TYPE,
            image["size"],
            1,
            image["width"],
            image["height"],
            image["xhot"],
            image["yhot"],
            image["delay"],
        ) + bytes(pixels)
        toc.extend(struct.pack("<III", XCURSOR_TYPE, image["size"], position))
        chunks.extend(chunk)
        position += len(chunk)
    path.write_bytes(header + bytes(toc) + bytes(chunks))


def build_xcursor(plan: list[dict], config: dict, stage: Path) -> None:
    cursor_dir = stage / "cursors"
    cursor_dir.mkdir(parents=True, exist_ok=True)
    render_cache: dict = {}
    base_size = min(256, max(96, 2 * max(config["xcursor_sizes"])))
    # Hyprcursor receives every SVG frame, but the raster Xcursor uses at most
    # animation_frames of them. Pick the frames first: rasterizing the rest is
    # pure waste (about half of all rsvg-convert calls with the default config).
    frame_sets = [
        sample_frames(cursor["frames"], int(config["animation_frames"]))
        if cursor["animated"]
        else cursor["frames"]
        for cursor in plan
    ]
    frames = {frame for cursor_frames in frame_sets for frame in cursor_frames}
    workers = min(8, max(2, os.cpu_count() or 2))
    if Image is not None:
        # One raster per shape, in parallel; the per-size images are just
        # in-memory rescales of it.
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for frame, (width, height, rgba) in pool.map(
                lambda item: (item, png_rgba(render_svg(item, base_size, {}))), frames
            ):
                render_cache[str(frame)] = Image.frombytes("RGBA", (width, height), rgba)
    else:
        jobs = [(frame, size) for frame in frames for size in config["xcursor_sizes"]]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for (frame, size), rgba in pool.map(
                lambda item: (item, decode_png(render_svg(item[0], item[1], {}))), jobs
            ):
                render_cache[(str(frame), size)] = rgba
    for cursor, cursor_frames in zip(plan, frame_sets):
        images: list[dict] = []
        hx, hy = cursor["hotspot"]
        for size in config["xcursor_sizes"]:
            for frame in cursor_frames:
                width, height, rgba = rasterize(frame, size, render_cache, base_size)
                if width != size or height != size:
                    raise ValueError(f"{frame}: rendered {width}x{height}, expected {size}x{size}")
                images.append(
                    {
                        "size": size,
                        "width": width,
                        "height": height,
                        "xhot": min(width - 1, max(0, round(hx * size / 256))),
                        "yhot": min(height - 1, max(0, round(hy * size / 256))),
                        "delay": cursor["delay"] if cursor["animated"] else 0,
                        "rgba": rgba,
                    }
                )
        write_xcursor(cursor_dir / cursor["name"], images)
        for alias in cursor["symlinks"]:
            if alias and alias != cursor["name"] and "/" not in alias and ".." not in alias:
                link = cursor_dir / alias
                if link.exists() or link.is_symlink():
                    link.unlink()
                link.symlink_to(cursor["name"])
    (stage / "index.theme").write_text(
        "[Icon Theme]\n"
        f"Name={THEME_NAME}\n"
        "Comment=Bibata cursors tinted with the active Omarchy theme\n"
        "Inherits=Adwaita\n",
        encoding="utf-8",
    )
    log(f"Xcursor: wrote {len(plan)} shapes × {len(config['xcursor_sizes'])} sizes")
