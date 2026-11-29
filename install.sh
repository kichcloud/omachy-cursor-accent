#!/bin/bash
# Omachy Cursor Accent — installer.
# Installs a self-contained system plugin: script, theme-set hook, session
# environment and a small Hyprland Lua module. Never edits packaged Omarchy
# files; only files under ~/.config and ~/.local are touched.
set -euo pipefail

SRC="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN="$HOME/.config/omarchy/plugins/bibata-accent"
HOOK="$HOME/.config/omarchy/hooks/theme-set.d/zz-bibata-accent"
LUAFILE="$HOME/.config/hypr/hyprland.lua"

need() {
  command -v "$1" >/dev/null 2>&1 || { echo "Missing dependency: $1" >&2; exit 1; }
}

need python3
need rsvg-convert
need hyprctl
need gsettings

PYVER="$(python3 -c 'import sys; print(sys.version_info >= (3, 11))')"
[[ $PYVER == True ]] || { echo "Python 3.11+ is required (tomllib)" >&2; exit 1; }
if ! command -v hyprcursor-util >/dev/null 2>&1; then
  echo "Warning: hyprcursor-util is missing; Wayland will use the Xcursor fallback."
fi

# XSETTINGS is how Chromium/CEF (Steam) learns about a cursor theme change.
# The daemon is user-local: no sudo, no changes outside ~/.local and ~/.config.
mkdir -p "$HOME/.local/bin"
if command -v xsettingsd >/dev/null 2>&1; then
  system_xs="$(command -v xsettingsd)"
  if [[ $system_xs != "$HOME/.local/bin/xsettingsd" && ! -e $HOME/.local/bin/xsettingsd ]]; then
    ln -s "$system_xs" "$HOME/.local/bin/xsettingsd"
  fi
elif [[ ! -x $HOME/.local/bin/xsettingsd ]]; then
  echo "Fetching a user-local xsettingsd"
  version="$(pacman -Si xsettingsd 2>/dev/null | awk '/^Version/{print $3}')"
  mirror="$(grep -m1 '^Server = ' /etc/pacman.d/mirrorlist | sed 's/^Server = //; s|\$repo|extra|; s|\$arch|x86_64|')"
  if [[ -n $version && -n $mirror ]]; then
    tmp="$(mktemp -d)"
    if curl -fsSL --max-time 60 -o "$tmp/xsettingsd.pkg.tar.zst" \
      "${mirror%/}/xsettingsd-${version}-x86_64.pkg.tar.zst"; then
      (cd "$tmp" && (tar --zstd -xf xsettingsd.pkg.tar.zst 2>/dev/null || bsdtar -xf xsettingsd.pkg.tar.zst)) &&
        install -m 755 "$tmp/usr/bin/xsettingsd" "$HOME/.local/bin/xsettingsd"
    fi
    rm -rf "$tmp"
  fi
fi
[[ -x $HOME/.local/bin/xsettingsd ]] || echo "Warning: xsettingsd unavailable; X11 apps may keep a cached cursor"

echo "Installing plugin files to $PLUGIN"
mkdir -p "$PLUGIN/bin" "$PLUGIN/hook"
install -m 755 "$SRC/bin/bibata-accent" "$PLUGIN/bin/bibata-accent"
install -m 644 "$SRC/manifest.json" "$PLUGIN/manifest.json"
install -m 644 "$SRC/README.md" "$PLUGIN/README.md"
install -m 755 "$SRC/hook/theme-set" "$PLUGIN/hook/theme-set"
[[ -f $PLUGIN/config.toml ]] || install -m 644 "$SRC/config.toml" "$PLUGIN/config.toml"

echo "Installing theme-set hook"
mkdir -p "$(dirname "$HOOK")"
install -m 755 "$SRC/hook/theme-set" "$HOOK"

echo "Building and applying the cursor theme (first run downloads Bibata v2.0.7)"
"$PLUGIN/bin/bibata-accent" apply --verbose

# Register the Hyprland module only after its file exists, so an automatic
# config reload can never see a missing require target.
echo "Registering the Hyprland module"
[[ -f $LUAFILE ]] || touch "$LUAFILE"
if ! grep -Fq 'require("hypr.bibata-accent")' "$LUAFILE"; then
  cp -p "$LUAFILE" "${LUAFILE}.bak.$(date +%s)"
  printf '\n%s\nrequire("hypr.bibata-accent")\n%s\n' \
    '-- >>> omarchy-bibata-accent >>>' '-- <<< omarchy-bibata-accent <<<' >>"$LUAFILE"
fi

# Import the new variables into the already running user session.
if command -v systemctl >/dev/null 2>&1; then
  systemctl --user import-environment XCURSOR_THEME XCURSOR_PATH XCURSOR_SIZE >/dev/null 2>&1 || true
fi

echo
echo "Done. The active theme now drives the Bibata cursor in Wayland and X11."
echo "Edit $PLUGIN/config.toml and run: $PLUGIN/bin/bibata-accent apply --force"
