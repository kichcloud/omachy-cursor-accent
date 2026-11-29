import Quickshell
import QtQuick
import qs.Commons

// Omarchy shell service. `omarchy plugin add` clones and enables the plugin,
// then the shell loads this component, which performs the idempotent setup:
// theme-set hook, Hyprland module, env file, xsettingsd and cursor build.
Item {
  id: root

  // Resolve relative to this component instead of hardcoding the plugin id.
  readonly property string setupScript: {
    const url = Qt.resolvedUrl("bin/omachy-cursor-setup").toString();
    return url.startsWith("file://") ? decodeURIComponent(url.slice(7)) : url;
  }

  Component.onCompleted: Qt.callLater(function() {
    Util.execArgv([setupScript])
  })
}
