#!/bin/bash
# Omarchy Bibata Accent — uninstaller. Restores the cursor state recorded at
# install time; never touches Omarchy's packaged files.
set -uo pipefail

PLUGIN="$HOME/.config/omarchy/plugins/bibata-accent"
HOOK="$HOME/.config/omarchy/hooks/theme-set.d/zz-bibata-accent"
LUAFILE="$HOME/.config/hypr/hyprland.lua"
LUAMOD="$HOME/.config/hypr/bibata-accent.lua"
ENVFILE="$HOME/.config/environment.d/99-bibata-accent.conf"
ICONDIR="$HOME/.local/share/icons/Bibata-Accent"
DEFAULTLINK="$HOME/.local/share/icons/default"
STATE="$HOME/.local/state/omarchy-bibata-accent/state.json"

value() { jq -r --arg key "$1" '.[$key] // ""' "$STATE" 2>/dev/null || true; }

prev_theme="$(value previous_gtk_theme)"
prev_size="$(value previous_gtk_size)"
prev_x_theme="$(value previous_xcursor_theme)"
prev_x_path="$(value previous_xcursor_path)"
prev_x_size="$(value previous_xcursor_size)"
prev_link="$(value previous_default_link)"

echo "Unregistering the Hyprland module first"
if [[ -f $LUAFILE ]] && command -v python3 >/dev/null 2>&1; then
  python3 - "$LUAFILE" <<'PY'
import sys
from pathlib import Path
path = Path(sys.argv[1])
lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
out, skipping = [], False
for line in lines:
    if "-- >>> omarchy-bibata-accent >>>" in line or "# >>> omarchy-bibata-accent >>>" in line:
        skipping = True
        continue
    if skipping:
        if "-- <<< omarchy-bibata-accent <<<" in line or "# <<< omarchy-bibata-accent <<<" in line:
            skipping = False
        continue
    if 'require("hypr.bibata-accent")' in line:
        continue
    out.append(line)
path.write_text("".join(out), encoding="utf-8")
PY
fi

echo "Removing theme-set hook and session config"
rm -f "$HOOK" "$ENVFILE" "$LUAMOD"

echo "Restoring cursor settings"
if command -v gsettings >/dev/null 2>&1; then
  [[ -n $prev_theme && $prev_theme != Bibata-Accent ]] && \
    gsettings set org.gnome.desktop.interface cursor-theme "$prev_theme" || true
  [[ -n $prev_size ]] && \
    gsettings set org.gnome.desktop.interface cursor-size "$prev_size" || true
fi
if command -v hyprctl >/dev/null 2>&1; then
  [[ -n $prev_x_theme ]] && hyprctl setenv XCURSOR_THEME "$prev_x_theme" >/dev/null 2>&1 || true
  [[ -n $prev_x_path ]] && hyprctl setenv XCURSOR_PATH "$prev_x_path" >/dev/null 2>&1 || true
  [[ -n $prev_x_size ]] && hyprctl setenv XCURSOR_SIZE "$prev_x_size" >/dev/null 2>&1 || true
  restore="${prev_x_theme:-$prev_theme}"
  [[ -n $restore ]] && hyprctl setcursor "$restore" "${prev_x_size:-24}" >/dev/null 2>&1 || true
fi
if command -v dbus-update-activation-environment >/dev/null 2>&1; then
  dbus-update-activation-environment --systemd XCURSOR_THEME XCURSOR_PATH XCURSOR_SIZE >/dev/null 2>&1 || true
fi
if command -v systemctl >/dev/null 2>&1; then
  systemctl --user unset-environment XCURSOR_THEME XCURSOR_PATH XCURSOR_SIZE >/dev/null 2>&1 || true
fi

if [[ -n $prev_link && $prev_link != Bibata-Accent && $prev_link != "$DEFAULTLINK" ]]; then
  rm -f "$DEFAULTLINK" 2>/dev/null || true
  ln -s "$prev_link" "$DEFAULTLINK" 2>/dev/null || true
else
  rm -f "$DEFAULTLINK" 2>/dev/null || true
fi

echo "Stopping the XSETTINGS helper"
pidfile="$HOME/.local/state/omarchy-bibata-accent/xsettingsd.pid"
if [[ -f $pidfile ]]; then
  pid=$(cat "$pidfile" 2>/dev/null || true)
  [[ -n $pid ]] && kill -TERM "$pid" 2>/dev/null || true
fi
rm -f "$HOME/.config/xsettingsd/xsettingsd.conf" "$HOME/.local/bin/xsettingsd"

echo "Removing generated themes and plugin files"
rm -f "$HOME/.local/share/icons/Bibata-Accent-A" "$HOME/.local/share/icons/Bibata-Accent-B"
rm -rf "$ICONDIR" "$ICONDIR.old" "$PLUGIN"
rm -rf "$HOME/.local/state/omarchy-bibata-accent" "$HOME/.cache/omarchy-bibata-accent"

echo "Uninstalled. Run 'hyprctl reload' to apply the Hyprland config change."
