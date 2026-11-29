#!/bin/bash
# Omachy Cursor Accent — ручное удаление.
# Весь cleanup вынесен в общий скрипт: его же вызывает systemd-watcher при
# удалении плагина через `omarchy plugin remove`.
set -uo pipefail

SRC="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CLEANER="$HOME/.local/share/omachy-cursor-accent/cleanup.sh"
[[ -x $CLEANER ]] || CLEANER="$SRC/assets/omachy-cursor-cleanup"

exec "$CLEANER" --force
