#!/usr/bin/env bash
# Removes the board-launcher:// scheme of the current Windows user and the copied helper.
# It also removes the log and the other state files. It keeps your configuration file. Run it inside WSL.
# It cannot remove the "Always allow" choice that Chrome stored. Its last lines say how to remove it.
set -euo pipefail
dest="${XDG_DATA_HOME:-$HOME/.local/share}/board-launcher"
key='HKCU\Software\Classes\board-launcher'
reg=/mnt/c/Windows/System32/reg.exe
[ -x "$reg" ] || reg="$(command -v reg.exe 2>/dev/null || true)"
case "$reg" in /*) ;; *) reg="" ;; esac
[ -n "$reg" ] && [ -x "$reg" ] || { echo "uninstall-windows: reg.exe not found. Run this inside WSL." >&2; exit 1; }
if "$reg" query "$key" >/dev/null 2>&1; then
  "$reg" delete "$key" /f >/dev/null
  echo "Removed the registry key $key"
else
  echo "No registry key $key"
fi
if [ -L "$dest" ]; then
  echo "$dest is a link, so the helper in it was not removed."
else
  rm -f "$dest/board_launcher.py" "$dest/install.json"
  rmdir "$dest" 2>/dev/null || true
  echo "Removed the helper in $dest"
fi
state="$HOME/.local/state/board-launcher"
# The install scripts refuse a state folder that is a link, and so does this script: it removes nothing in the target of a link.
if [ -L "$state" ]; then
  echo "$state is a link, so its files were not removed. Remove the link, and the files in its target if you want them gone."
else
  rm -f "$state/log" "$state/log.1" "$state/last" "$state"/last.* "$state"/ask.* "$state"/declined.* "$state/note" "$state/lock" "$state/asking"
  rmdir "$state" 2>/dev/null || true
  echo "Removed the state files of $state"
fi
echo "The configuration file stays: $HOME/.config/board-launcher/config.json"
echo "Chrome keeps your \"Always allow\" choice for board-launcher links. This script cannot remove it."
echo "The choice is active again after a new install. To remove it in Chrome: Delete browsing data,"
echo "All time, Cookies and other site data. That removes the choice for every site and signs you out of sites."
