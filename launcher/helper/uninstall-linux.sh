#!/usr/bin/env bash
# Removes the board-launcher:// handler of the current user of a Linux desktop, the launcher file and the copied helper.
# It also removes the log and the other state files. It keeps your configuration file.
# The scheme stays registered with xdg-mime only as long as ~/.config/mimeapps.list names the launcher file, and this script
# removes that line only when it names the launcher file of the install. Its last lines name what stays on the desktop.
# It refuses WSL and macOS, which have their own scripts. On WSL the Windows install uses the same folders.
set -euo pipefail

fail() { echo "uninstall-linux: $*" >&2; exit 1; }
[ "$(uname -s)" = "Linux" ] || fail "this script is for a Linux desktop. On macOS, run uninstall-macos.sh"
case "$(uname -r)" in *[Mm]icrosoft*) fail "this is WSL. Run uninstall-windows.sh inside WSL, for the Windows desktop" ;; esac

desktop="$HOME/.local/share/applications/board-launcher.desktop"
apps="$HOME/.local/share/applications"
dest="$HOME/.local/share/board-launcher"
mime="x-scheme-handler/board-launcher"

# The files where a desktop keeps the choice of a handler. xdg-mime default writes the first one, and a desktop that sets
# XDG_CONFIG_HOME writes the second. The third is the old place.
lists=("$HOME/.config/mimeapps.list")
[ -z "${XDG_CONFIG_HOME:-}" ] || lists+=("$XDG_CONFIG_HOME/mimeapps.list")
lists+=("$apps/mimeapps.list")
# Only a line that names the launcher file of the install and nothing else. A line for another program stays.
line="^$mime=board-launcher\.desktop;*$"
# The temporary file of the rewrite below. An interrupt (Ctrl-C, a kill with TERM) or any exit while it exists removes it.
rest=""
trap '[ -z "$rest" ] || rm -f "$rest"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
for list in "${lists[@]}"; do
  if [ -L "$list" ]; then
    # A dotfiles manager can link the list. The script writes no file through a link, so it only says that the line stays.
    if grep -q -e "$line" "$list" 2>/dev/null; then
      echo "$list is a link, so its line for $mime was not removed. Edit the file that the link points to if you want it gone."
    fi
    continue
  fi
  [ -f "$list" ] || continue
  grep -q -e "$line" "$list" || continue
  # The list is rewritten in a temporary file in the same folder and then renamed over the original. Any failure before the
  # rename leaves the original as it was. A status of grep above 1 is an error, not "no line left".
  rest=""
  rest="$(mktemp "$(dirname "$list")/.board-launcher.XXXXXX")" || { rest=""; echo "uninstall-linux: cannot write in $(dirname "$list"), so $list keeps its line for $mime" >&2; continue; }
  # The mode of the list goes to the new file. When it cannot be read, the new file keeps mode 600, which is never wider.
  mode="$(stat -c %a "$list" 2>/dev/null || stat -f %Lp "$list" 2>/dev/null)" || mode=""
  # A temporary file that cannot be written would make grep end with status 1, the same as "no line left". So test it first.
  status=2
  if [ -w "$rest" ]; then
    status=0
    grep -v -e "$line" "$list" > "$rest" || status=$?
  fi
  if [ "$status" -le 1 ] && { [ -z "$mode" ] || chmod "$mode" "$rest"; } && mv -f "$rest" "$list"; then
    echo "Removed the handler of $mime from $list"
  else
    rm -f "$rest"
    echo "uninstall-linux: cannot rewrite $list, so it keeps its line for $mime" >&2
  fi
  rest=""
done
if [ -e "$desktop" ] || [ -L "$desktop" ]; then
  rm -f "$desktop"
  echo "Removed $desktop"
  if command -v update-desktop-database >/dev/null 2>&1 && [ -d "$apps" ]; then
    update-desktop-database "$apps" || true
  fi
else
  echo "No launcher file $desktop"
fi
if [ -L "$dest" ]; then
  echo "$dest is a link, so the helper in it was not removed."
else
  removed=0
  for file in "$dest/board_launcher.py" "$dest/install.json"; do
    if [ -e "$file" ] || [ -L "$file" ]; then
      rm -f "$file"
      removed=1
    fi
  done
  if [ -d "$dest" ] && rmdir "$dest" 2>/dev/null; then
    removed=1
  fi
  if [ "$removed" = 1 ]; then echo "Removed the helper in $dest"; else echo "No helper in $dest"; fi
fi
state="$HOME/.local/state/board-launcher"
# The install scripts refuse a state folder that is a link, and so does this script: it removes nothing in the target of a link.
if [ -L "$state" ]; then
  echo "$state is a link, so its files were not removed. Remove the link, and the files in its target if you want them gone."
else
  removed=0
  for file in "$state/log" "$state/log.1" "$state/last" "$state"/last.* "$state"/ask.* "$state"/declined.* "$state/note" "$state/lock" "$state/asking"; do
    if [ -e "$file" ] || [ -L "$file" ]; then
      rm -f "$file"
      removed=1
    fi
  done
  if [ -d "$state" ] && rmdir "$state" 2>/dev/null; then
    removed=1
  fi
  if [ "$removed" = 1 ]; then echo "Removed the state files of $state"; else echo "No state files in $state"; fi
fi
config="$HOME/.config/board-launcher/config.json"
if [ -e "$config" ] || [ -L "$config" ]; then
  echo "The configuration file stays: $config"
fi
echo "The browser keeps your \"Always allow\" choice for board-launcher links. This script cannot remove it."
echo "The choice is active again after a new install. In Chrome, to remove it: Delete browsing data,"
echo "All time, Cookies and other site data. That removes the choice for every site and signs you out of sites."
echo "In Firefox, the choice is in Settings, General, Applications, under board-launcher."
