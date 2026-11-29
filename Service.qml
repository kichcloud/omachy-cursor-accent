import Quickshell
import QtQuick
import qs.Commons

// Omarchy shell service. `omarchy plugin add` clones and enables the plugin,
// then the shell loads this component, which performs the idempotent setup:
// theme-set hook, Hyprland module, env file, xsettingsd and cursor build.
Item {
  id: root

  readonly property string setupScript: Quickshell.env("HOME") +
    "/.config/omarchy/plugins/bibata-accent/bin/omachy-cursor-setup"

  Component.onCompleted: Qt.callLater(function() {
    Util.execArgv([setupScript])
  })
}
