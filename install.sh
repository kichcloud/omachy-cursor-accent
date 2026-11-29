#!/bin/bash
# Omachy Cursor Accent — manual installer.
# Preferred: `omarchy plugin add https://github.com/kichcloud/omachy-cursor-accent.git --enable`
# The shell service then runs bin/omachy-cursor-setup automatically.
# This script performs the same one-time setup directly, without sudo.
set -euo pipefail

SRC="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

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

PLUGIN="$HOME/.config/omarchy/plugins/bibata-accent"
mkdir -p "$PLUGIN/bin" "$PLUGIN/hook" "$PLUGIN/assets"
install -m 755 "$SRC/bin/bibata-accent" "$SRC/bin/omachy-cursor-setup" "$SRC/bin/register-hypr-module.py" "$PLUGIN/bin/"
install -m 644 "$SRC/manifest.json" "$SRC/README.md" "$SRC/Service.qml" "$PLUGIN/"
install -m 755 "$SRC/assets/omachy-cursor-cleanup" "$PLUGIN/assets/"
install -m 755 "$SRC/hook/theme-set" "$PLUGIN/hook/theme-set"
rm -rf "$PLUGIN/omachy_cursor_accent"
cp -R "$SRC/omachy_cursor_accent" "$PLUGIN/"
find "$PLUGIN/omachy_cursor_accent" -type d -name __pycache__ -prune -exec rm -rf {} +
[[ -f $PLUGIN/config.toml ]] || install -m 644 "$SRC/config.toml" "$PLUGIN/config.toml"

"$PLUGIN/bin/omachy-cursor-setup" --verbose

echo
echo "Done. The active theme now drives the Bibata cursor in Wayland and X11."
echo "Edit ~/.config/omarchy/plugins/bibata-accent/config.toml and run:"
echo "  ~/.config/omarchy/plugins/bibata-accent/bin/bibata-accent apply --force"
