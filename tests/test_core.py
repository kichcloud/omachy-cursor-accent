"""Unit tests for the parts of bibata-accent that can run without a session."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import struct
import tempfile
import unittest
import zlib
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "bin" / "bibata-accent"
loader = importlib.machinery.SourceFileLoader("bibata_accent", str(SCRIPT))
spec = importlib.util.spec_from_loader(loader.name, loader)
ba = importlib.util.module_from_spec(spec)
loader.exec_module(ba)


def png_chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    )


def make_png(width: int, height: int, rows: list[tuple[int, bytes]]) -> bytes:
    """rows: list of (filter_type, filtered scanline bytes)."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    raw = b"".join(bytes([kind]) + line for kind, line in rows)
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", ihdr)
        + png_chunk(b"IDAT", zlib.compress(raw))
        + png_chunk(b"IEND", b"")
    )


class ColourTests(unittest.TestCase):
    def test_parse_hex(self) -> None:
        self.assertEqual(ba.parse_hex("#abc"), (170, 187, 204))
        self.assertEqual(ba.parse_hex("#AABBCC"), (170, 187, 204))
        self.assertEqual(ba.parse_hex("aabbccff"), (170, 187, 204))
        with self.assertRaises(ValueError):
            ba.parse_hex("not-a-colour")

    def test_contrast_ordering(self) -> None:
        white = ba.parse_hex("#ffffff")
        black = ba.parse_hex("#000000")
        self.assertGreater(ba.contrast(white, black), 20)
        self.assertAlmostEqual(ba.contrast(white, white), 1.0, places=5)

    def test_palette_is_legible(self) -> None:
        # A near-white accent against a light background must get a dark outline.
        colors = {
            "accent": "#f2f2f2",
            "dark_background": "#e8e8e8",
            "darker_background": "#d0d0d0",
            "background": "#eeeeee",
            "foreground": "#111111",
            "light_foreground": "#ffffff",
        }
        result = ba.palette(colors, dict(ba.DEFAULT_CONFIG))
        self.assertEqual(result["fill"], "#F2F2F2")
        self.assertGreaterEqual(ba.contrast(ba.parse_hex(result["fill"]), ba.parse_hex(result["outline"])), 2.0)

    def test_full_palette_adds_badge_colours(self) -> None:
        colors = {
            "accent": "#112233",
            "dark_background": "#101010",
            "foreground": "#eeeeee",
        }
        result = ba.full_palette(colors, dict(ba.DEFAULT_CONFIG))
        self.assertEqual(result["body"], "#101010")
        self.assertEqual(result["foreground"], "#eeeeee")

    def test_signature_ignores_live_size_but_tracks_source(self) -> None:
        config = dict(ba.DEFAULT_CONFIG)
        colors = {"accent": "#112233"}
        palette = ba.full_palette(colors, config)
        signature = ba.signature(colors, palette, config)
        size_only = dict(config, size=64)
        self.assertEqual(signature, ba.signature(colors, palette, size_only))
        other_source = dict(config, source_dir="/tmp/other-bibata")
        self.assertNotEqual(signature, ba.signature(colors, palette, other_source))

    def test_next_theme_name_alternates(self) -> None:
        first, second = ba.THEME_ALIASES
        self.assertEqual(ba.next_theme_name({}), first)
        self.assertEqual(ba.next_theme_name({"theme": first}), second)
        self.assertEqual(ba.next_theme_name({"theme": second}), first)

    def test_recolour_markers_case_insensitive(self) -> None:
        source = '<path fill="#00ff00" stroke="#0000FF"/><path fill="#FF0000"/>'
        result = ba.recolor_svg(source, {"fill": "#112233", "outline": "#445566", "shadow": "#778899"})
        self.assertIn('fill="#112233"', result)
        self.assertIn('stroke="#445566"', result)
        self.assertIn('fill="#778899"', result)
        self.assertNotIn("00ff00", result.lower())

    def test_recolour_does_not_cascade_into_inserted_colours(self) -> None:
        # A palette colour that is itself a marker used to be overwritten by a
        # later sequential substitution: red accent became the shadow colour.
        for accent, expected in (("#ff0000", "#FF0000"), ("#0000ff", "#0000FF")):
            colors = {
                "accent": accent,
                "dark_background": "#101010",
                "darker_background": "#000000",
                "background": "#181818",
                "foreground": "#ffffff",
                "light_foreground": "#ffffff",
            }
            palette = ba.full_palette(colors, dict(ba.DEFAULT_CONFIG))
            result = ba.recolor_svg('<path fill="#00FF00"/>', palette)
            self.assertIn(f'fill="{expected}"', result)


class ImageFormatTests(unittest.TestCase):
    def test_decode_png_filters(self) -> None:
        # 2x2 RGBA: first row filter 0; second row filter 1 (Sub).
        row0 = bytes([1, 2, 3, 255, 4, 5, 6, 255])
        filtered1 = bytes([9, 10, 11, 255, 20, 20, 20, 0])
        # Sub adds the pixel four bytes back: second pixel = (20+9, 20+10, 20+11, 0+255).
        png = make_png(2, 2, [(0, row0), (1, filtered1)])
        width, height, rgba = ba.decode_png(png)
        self.assertEqual((width, height), (2, 2))
        self.assertEqual(rgba[:8], row0)
        self.assertEqual(rgba[8:16], bytes([9, 10, 11, 255, 29, 30, 31, 255]))

    def test_write_xcursor(self) -> None:
        image = {
            "size": 24,
            "width": 1,
            "height": 1,
            "xhot": 0,
            "yhot": 0,
            "delay": 0,
            "rgba": bytes([10, 20, 30, 255]),
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "left_ptr"
            ba.write_xcursor(path, [image])
            data = path.read_bytes()
        magic, header_bytes, version, ntoc = struct.unpack_from("<4sIII", data, 0)
        self.assertEqual(magic, b"Xcur")
        self.assertEqual((header_bytes, ntoc), (16, 1))
        self.assertEqual(version, ba.XCURSOR_FILE_VERSION)
        kind, subtype, position = struct.unpack_from("<III", data, 16)
        self.assertEqual(kind, 0xFFFD0002)
        self.assertEqual(subtype, 24)
        self.assertEqual(position, 28)
        fields = struct.unpack_from("<IIIIIIIII", data, position)
        self.assertEqual(fields, (36, 0xFFFD0002, 24, 1, 1, 1, 0, 0, 0))
        # Premultiplied ARGB stored little-endian => B, G, R, A.
        self.assertEqual(data[position + 36 : position + 40], bytes([30, 20, 10, 255]))

    def test_write_xcursor_premultiplies_alpha(self) -> None:
        image = {
            "size": 24,
            "width": 1,
            "height": 1,
            "xhot": 0,
            "yhot": 0,
            "delay": 0,
            "rgba": bytes([200, 100, 50, 128]),
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cursor"
            ba.write_xcursor(path, [image])
            data = path.read_bytes()
        position = struct.unpack_from("<III", data, 16)[2]
        header_size = struct.unpack_from("<I", data, position)[0]
        # 200*128//255 = 100, 100*128//255 = 50, 50*128//255 = 25.
        self.assertEqual(
            data[position + header_size : position + header_size + 4],
            bytes([25, 50, 100, 128]),
        )

    def test_sample_frames(self) -> None:
        frames = [Path(f"f{i:02d}.svg") for i in range(10)]
        sampled = ba.sample_frames(frames, 3)
        self.assertEqual([p.name for p in sampled], ["f00.svg", "f04.svg", "f09.svg"])
        self.assertEqual(ba.sample_frames(frames, 50), frames)

    def test_build_xcursor_rasterizes_only_sampled_frames(self) -> None:
        # Hyprcursor needs every frame, but the raster Xcursor only uses
        # animation_frames of them. Rendering the rest wastes rsvg-convert calls.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            frames = [root / f"f{i}.svg" for i in range(5)]
            for frame in frames:
                frame.write_text("<svg/>", encoding="utf-8")
            plan = [{
                "name": "wait",
                "frames": frames,
                "hotspot": (128, 128),
                "delay": 40,
                "animated": True,
                "symlinks": [],
            }]
            config = dict(ba.DEFAULT_CONFIG)
            config["xcursor_sizes"] = [24]
            config["animation_frames"] = 2
            stage = root / "stage"
            stage.mkdir()
            rendered: list[tuple[Path, int]] = []
            base_size = 96

            def fake_render(svg: Path, size: int, cache: dict) -> bytes:
                rendered.append((svg, size))
                return b"not-a-real-png"

            def fake_decode(data: bytes) -> tuple[int, int, bytes]:
                return base_size, base_size, bytes([0, 0, 0, 255]) * (base_size * base_size)

            original = (ba.raster.render_svg, ba.raster.decode_png, ba.raster.png_rgba)
            ba.raster.render_svg = fake_render
            ba.raster.decode_png = fake_decode
            ba.raster.png_rgba = fake_decode
            try:
                ba.build_xcursor(plan, config, stage)
            finally:
                ba.raster.render_svg, ba.raster.decode_png, ba.raster.png_rgba = original

            self.assertEqual(len(rendered), 2)
            self.assertEqual({size for _, size in rendered}, {base_size})
            self.assertTrue((stage / "cursors" / "wait").is_file())


class SourceTests(unittest.TestCase):
    def test_cursor_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / "configs" / "normal"
            cfg.mkdir(parents=True)
            (cfg / "x.build.toml").write_text(
                "[cursors.fallback_settings]\n"
                "x11_sizes = [24]\n"
                "x_hotspot = 128\n"
                "y_hotspot = 128\n"
                "x11_delay = 40\n"
                "[cursors.left_ptr]\n"
                "png = 'left_ptr.png'\n"
                "x_hotspot = 55\n"
                "y_hotspot = 17\n"
                "x11_name = 'left_ptr'\n"
                "x11_symlinks = ['arrow', 'default']\n"
                "[cursors.wait]\n"
                "png = 'wait-*.png'\n"
                "x11_name = 'wait'\n",
                encoding="utf-8",
            )
            svg = root / "svg" / "modern"
            (svg / "wait").mkdir(parents=True)
            (svg / "left_ptr.svg").write_text('<svg fill="#00FF00"/>', encoding="utf-8")
            for i in range(1, 5):
                (svg / "wait" / f"wait-{i:02d}.svg").write_text(
                    '<svg stroke="#0000FF"/>', encoding="utf-8"
                )
            config = dict(ba.DEFAULT_CONFIG)
            config["animation_frames"] = 2
            plan = ba.cursor_plan(root, config, {"fill": "#AABBCC", "outline": "#102030", "shadow": "#000000"}, root / "work")
            self.assertEqual(len(plan), 2)
            by_name = {item["name"]: item for item in plan}
            self.assertEqual(by_name["left_ptr"]["hotspot"], (55, 17))
            self.assertEqual(by_name["left_ptr"]["symlinks"], ["arrow", "default"])
            self.assertEqual(len(by_name["wait"]["frames"]), 4)  # all frames go to Hyprcursor
            self.assertEqual(len(ba.sample_frames(by_name["wait"]["frames"], 2)), 2)  # Xcursor cap
            self.assertTrue(by_name["wait"]["animated"])
            self.assertIn("#AABBCC", by_name["left_ptr"]["frames"][0].read_text(encoding="utf-8"))

    def test_load_config_includes_session_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text("xcursor_sizes = [24]\n", encoding="utf-8")
            original = ba.config.CONFIG_PATH
            ba.config.CONFIG_PATH = path
            try:
                with mock.patch.dict(os.environ, {"XCURSOR_SIZE": "64"}):
                    config = ba.load_config()
            finally:
                ba.config.CONFIG_PATH = original
        self.assertEqual(config["size"], 64)
        self.assertIn(64, config["xcursor_sizes"])

    def test_install_theme_records_real_default_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            icons = root / "icons"
            default = icons / "default"
            default.mkdir(parents=True)
            stage = root / "stage"
            (stage / "cursors").mkdir(parents=True)
            original = (ba.state.ICON_DIR, ba.state.DEFAULT_LINK)
            ba.state.ICON_DIR = icons / ba.THEME_NAME
            ba.state.DEFAULT_LINK = default
            try:
                previous = ba.install_theme(stage)
                self.assertEqual(previous["kind"], "dir")
                self.assertIsNone(previous["target"])
                self.assertTrue(default.is_symlink())
            finally:
                ba.state.ICON_DIR, ba.state.DEFAULT_LINK = original


class HyprModuleTests(unittest.TestCase):
    """The Lua require must never be duplicated, even if setup runs twice."""

    @classmethod
    def setUpClass(cls) -> None:
        script = ROOT / "bin" / "register-hypr-module.py"
        loader = importlib.machinery.SourceFileLoader("register_hypr_module", str(script))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        cls.module = importlib.util.module_from_spec(spec)
        loader.exec_module(cls.module)

    def test_registration_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hyprland.lua"
            path.write_text('require("hypr.monitors")\n', encoding="utf-8")
            self.module.normalize(path, remove=False)
            self.module.normalize(path, remove=False)
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count('require("hypr.bibata-accent")'), 1)
            self.assertEqual(text.count("-- >>> omarchy-bibata-accent >>>"), 1)
            self.module.normalize(path, remove=True)
            self.assertNotIn("hypr.bibata-accent", path.read_text(encoding="utf-8"))


class ModuleSmokeTests(unittest.TestCase):
    """Catch missing module imports that only surface at runtime."""

    def test_session_parses_cursor_visibility(self) -> None:
        class Result:
            stdout = "cursor:invisible = bool: false\n"
            stderr = ""
            returncode = 0

        original = ba.session.run
        ba.session.run = lambda *args, **kwargs: Result()
        try:
            self.assertEqual(ba.original_cursor_visibility(), "false")
        finally:
            ba.session.run = original

    def test_source_can_replace_downloaded_tree(self) -> None:
        # ensure_source() reaches os.replace only on a fresh download.
        self.assertTrue(callable(ba.source.os.replace))


class SessionTests(unittest.TestCase):
    def test_apply_live_avoids_boot_cursor_alias(self) -> None:
        # environment.d is inherited before the user config loads. Publishing
        # the A/B alias there made a cold Hyprland start crash in
        # setCursorFromName(); setcursor must also use the real theme name.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_conf = root / "env.conf"
            hypr_lua = root / "hypr.lua"
            calls: list[tuple[list[str], dict]] = []

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            original = (
                ba.session.run,
                ba.session.shutil.which,
                ba.session.ENV_CONF,
                ba.session.HYPR_LUA,
                ba.session.XSETTINGS_BIN,
                ba.session.XDG_DATA,
            )
            ba.session.run = lambda cmd, **kwargs: (calls.append((cmd, kwargs)), Result())[1]
            ba.session.shutil.which = lambda name: (
                f"/usr/bin/{name}" if name in ("hyprctl", "dbus-update-activation-environment") else None
            )
            ba.session.ENV_CONF = env_conf
            ba.session.HYPR_LUA = hypr_lua
            ba.session.XSETTINGS_BIN = root / "no-xsettingsd"
            ba.session.XDG_DATA = root
            try:
                ba.apply_live(dict(ba.DEFAULT_CONFIG), ba.THEME_ALIASES[0])
            finally:
                (
                    ba.session.run,
                    ba.session.shutil.which,
                    ba.session.ENV_CONF,
                    ba.session.HYPR_LUA,
                    ba.session.XSETTINGS_BIN,
                    ba.session.XDG_DATA,
                ) = original

            text = env_conf.read_text(encoding="utf-8")
            self.assertIn(f"XCURSOR_THEME={ba.THEME_NAME}", text)
            self.assertNotIn(f"XCURSOR_THEME={ba.THEME_ALIASES[0]}", text)
            self.assertNotIn(f"XCURSOR_THEME={ba.THEME_ALIASES[1]}", text)
            self.assertIn("XCURSOR_PATH=", text)
            commands = [cmd for cmd, _ in calls]
            setcursor = [c for c in commands if len(c) > 2 and c[1] == "setcursor"]
            self.assertTrue(setcursor)
            self.assertTrue(all(c[2] == ba.THEME_NAME for c in setcursor))
            # uwsm captures the compositor environment and re-injects it at
            # the next boot, so no alias may leak into it via setenv/dbus/Lua.
            batches = [c for c in commands if len(c) > 2 and c[1] == "--batch"]
            self.assertTrue(batches)
            self.assertIn(f"setenv XCURSOR_THEME {ba.THEME_NAME}", batches[0][2])
            dbus = [kw for cmd, kw in calls if cmd and cmd[0] == "dbus-update-activation-environment"]
            self.assertTrue(dbus)
            self.assertEqual(dbus[0]["env"]["XCURSOR_THEME"], ba.THEME_NAME)
            lua_text = hypr_lua.read_text()
            self.assertIn(f'hl.env("XCURSOR_THEME", "{ba.THEME_NAME}")', lua_text)
            # A cold boot has an unchanged signature, so --if-changed would
            # skip setcursor and leave the compositor's default cursor.
            self.assertIn("apply --refresh", lua_text)
            self.assertNotIn("apply --if-changed", lua_text)
            # No .hlc files are shipped, so Hyprland must use the Xcursor path.
            self.assertIn("enable_hyprcursor = false", lua_text)
            self.assertIn("sync_gsettings_theme = false", lua_text)
            self.assertIn(
                ["hyprctl", "keyword", "cursor:enable_hyprcursor", "false"], commands
            )
            self.assertIn(
                ["hyprctl", "keyword", "cursor:sync_gsettings_theme", "false"], commands
            )
            # Omarchy clears the Lua module cache on reload; a stale global
            # guard would stop the handler from being registered again.
            self.assertNotIn("omarchy_bibata_accent_listening", lua_text)


class ThemeIntegrityTests(unittest.TestCase):
    def test_theme_is_valid_rejects_zeroed_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cursors").mkdir()
            (root / "index.theme").write_text("[Icon Theme]\nName=test\n", encoding="utf-8")
            cursor = root / "cursors" / "left_ptr"
            cursor.write_bytes(b"")
            original = ba.state.ICON_DIR
            ba.state.ICON_DIR = root
            try:
                self.assertFalse(ba.theme_is_valid())
                cursor.write_bytes(ba.XCURSOR_MAGIC + bytes(12))
                self.assertTrue(ba.theme_is_valid())
            finally:
                ba.state.ICON_DIR = original


class PinnedFixTests(unittest.TestCase):
    """Guard the Steam XSETTINGS fix against accidental removal.

    This is deliberate: a future cleanup must fail loudly rather than silently
    reintroducing the cached-cursor bug in Steam.
    """

    def test_xsettings_fix_is_pinned(self) -> None:
        # The implementation is split across modules; the guard checks all of them.
        source = "\n".join(
            path.read_text(encoding="utf-8")
            for path in [SCRIPT, *sorted((ROOT / "omachy_cursor_accent").glob("*.py"))]
        )
        self.assertIn("XSETTINGS_FIX_ID", source)
        self.assertIn("Gtk/CursorThemeName", source)
        self.assertIn("signal.SIGHUP", source)
        self.assertIn("ensure_xsettings(theme, size)", source)
        # The compositor refresh must survive a concurrent `hyprctl reload`
        # resetting runtime config overrides.
        self.assertIn('if original_cursor_visibility() != "true":', source)
        self.assertIn("timeout = 400", source)
        setup = (ROOT / "bin" / "omachy-cursor-setup").read_text(encoding="utf-8")
        self.assertIn("xsettingsd", setup)
        installer = (ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertIn("omachy-cursor-setup", installer)
        self.assertIn('"service": "Service.qml"', (ROOT / "manifest.json").read_text(encoding="utf-8"))
        self.assertIn("omachy-cursor-cleanup.path", setup)
        # The compositor must not inherit the cursor alias at boot.
        self.assertNotIn("import-environment XCURSOR_THEME", setup)
        # config.reloaded can fire before bottom-loaded Lua modules register,
        # so the cursor is also applied from Omarchy's post-boot hook.
        self.assertIn("post-boot.d/zz-bibata-accent", setup)
        # Регистрация require должна идти после apply: иначе shell может
        # перезагрузить конфиг раньше, чем появится Lua-модуль.
        self.assertLess(setup.index("apply --if-changed"), setup.rindex("register-hypr-module.py"))
        self.assertTrue((ROOT / "assets" / "omachy-cursor-cleanup").is_file())
        cleanup = (ROOT / "assets" / "omachy-cursor-cleanup").read_text(encoding="utf-8")
        self.assertIn("post-boot.d/zz-bibata-accent", cleanup)
        self.assertIn("gsettings reset", cleanup)
        self.assertIn("sleep 1", cleanup)
        # The downloader must verify Arch signatures, not just HTTP 200.
        self.assertIn("gpgv", setup)
        self.assertIn("pubring.gpg", setup)
        # A plugin reinstalled while the watcher was queued must survive.
        self.assertIn("установлен заново", cleanup)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("НЕ УДАЛЯТЬ", readme)
        self.assertIn("XSETTINGS_FIX_ID", readme)


if __name__ == "__main__":
    unittest.main()
