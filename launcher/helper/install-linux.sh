#!/usr/bin/env bash
# Registers the board-launcher:// scheme for the current user of a Linux desktop. Run it on the desktop, not in WSL.
# Read it before you run it.
# It copies the helper to ~/.local/share/board-launcher, saves the full path of zenity beside it, writes the launcher file
# ~/.local/share/applications/board-launcher.desktop that receives the URL and passes it to the helper, registers that
# file as the handler of the scheme with xdg-mime and, if you have none, creates a configuration file from the example.
#   bash install-linux.sh [--dry-run]     --dry-run prints the changes and makes none
# The script opens no link, because a link can start a command of your configuration. It prints the command for the test.
# The script prints one report line. Its last line is "installed helper version N", read from the installed copy.
# The report line and the lines after it name each entry with a missing folder or an absent program.
set -euo pipefail

dry=0
[ "${1:-}" = "--dry-run" ] && dry=1
here="$(cd "$(dirname "$0")" && pwd)"
dest="$HOME/.local/share/board-launcher"
config="$HOME/.config/board-launcher/config.json"
state="$HOME/.local/state/board-launcher"
apps="$HOME/.local/share/applications"
desktop="$apps/board-launcher.desktop"
mime="x-scheme-handler/board-launcher"
python="/usr/bin/python3"

fail() { echo "install-linux: $*" >&2; exit 1; }
# Makes a folder that only this user can use, before a file goes into it. A link in its place is refused.
private_folder() {
  [ ! -L "$1" ] || fail "$1 is a link. Remove it, then run this script again."
  (umask 077 && mkdir -p "$1") || fail "cannot create $1"
  [ -O "$1" ] || fail "$1 belongs to a different user"
  chmod 700 "$1"
}
# Writes standard input to a file: a temporary file in the same folder, then a rename.
# A rename replaces the name and never writes through a link. A link in the place of the file is refused.
put() {
  local mode="$1" target="$2" tmp
  if [ -L "$target" ] || { [ -e "$target" ] && [ ! -f "$target" ]; }; then
    fail "$target is a link or not a regular file. Remove it, then run this script again."
  fi
  tmp="$(mktemp "$(dirname "$target")/.board-launcher.XXXXXX" 2>/dev/null)" || fail "cannot write in $(dirname "$target")"
  if cat > "$tmp" && chmod "$mode" "$tmp" && mv -f "$tmp" "$target"; then
    return 0
  fi
  rm -f "$tmp"
  fail "cannot write $target"
}
# The confirm window comes from zenity. The system folder comes first. A program from PATH counts only as an absolute path,
# so a folder in PATH, and a relative entry such as ".", never puts a program of its own into the install file.
find_zenity() {
  local path
  for path in /usr/bin/zenity "$(command -v zenity 2>/dev/null || true)"; do
    case "$path" in /*) if [ -f "$path" ] && [ -x "$path" ]; then echo "$path"; return 0; fi ;; esac
  done
  return 1
}
# True when a path can stand in the Exec line of a desktop entry as it is, with no quote and no escape. Only these characters
# qualify. The reserved characters of the Desktop Entry specification (space, tab, quotes, backslash, > < ~ | & ; $ * ? # ( )
# and the backtick) need quoting, and % starts a field code. A colon is refused too: xdg-utils splits its lists of folders on it,
# so a home folder with a colon in its name is never searched for the handler. A program that opens a link with no desktop environment
# (xdg-open 1.2.1 in its generic mode) reads the quotes of the line as part of the word, so the line uses none.
exec_plain() {
  # The C locale, so that a range of letters means ASCII letters only.
  local LC_ALL=C
  case "$1" in ""|*[!A-Za-z0-9_./+@-]*) return 1 ;; esac
}

# Windows and macOS have their own scripts. A desktop of this kind has neither.
[ "$(uname -s)" = "Linux" ] || fail "this script is for a Linux desktop. On macOS, run install-macos.sh"
case "$(uname -r)" in *[Mm]icrosoft*) fail "this is WSL. Run install-windows.sh inside WSL, for the Windows desktop" ;; esac
case "$HOME" in /*) ;; *) fail "HOME is not an absolute path" ;; esac
exec_plain "$HOME" || fail "the home folder $HOME has a space or another special character. The Exec line of the launcher file would need quotes,
and a program that opens a link without a desktop environment reads quotes as part of the name.
Use a home folder whose path has only letters, digits and these characters: _ . / + @ -"
exec_plain "$dest/board_launcher.py" || fail "the path of the helper has a character that needs quoting: $dest/board_launcher.py"
# The launcher file names the system Python by its full path, never a Python from PATH.
{ [ -f "$python" ] && [ -x "$python" ]; } || { echo "install-linux: $python is absent or not executable" >&2; exit 1; }
zenity="$(find_zenity)" || fail "zenity was not found. It shows the confirm window, so no entry can open without it. Install it, then run this script again: sudo apt install zenity (Debian, Ubuntu), sudo dnf install zenity (Fedora)"
case "$zenity" in *[!A-Za-z0-9_./+@:-]*) fail "the path of zenity has a space or a special character: $zenity" ;; esac
command -v xdg-mime >/dev/null 2>&1 || fail "xdg-mime was not found. It registers the scheme. Install the package xdg-utils, then run this script again."
# The helper that the URL scheme starts later does not inherit a variable of this shell. Each helper call below
# runs without it, so the test link, the report and the check read the file that this script names.
if [ -n "${XDG_CONFIG_HOME:-}" ] || [ -n "${XDG_STATE_HOME:-}" ]; then
  echo "XDG_CONFIG_HOME or XDG_STATE_HOME is set in this shell. The install ignores them, because the helper that the URL scheme starts does not get them. It uses the configuration file and the state folder named below."
fi
if [ -n "${BOARD_LAUNCHER_CONFIG:-}" ]; then
  echo "BOARD_LAUNCHER_CONFIG is set in this shell. The install ignores it and uses the configuration file named below: $config"
fi
if [ -n "${XDG_DATA_HOME:-}" ] && [ "$XDG_DATA_HOME" != "$HOME/.local/share" ]; then
  echo "XDG_DATA_HOME is set to $XDG_DATA_HOME. The install ignores it and uses $HOME/.local/share. If your desktop does not find the launcher file there, link or copy it into the folder applications of XDG_DATA_HOME."
fi
echo "Helper:        $dest/board_launcher.py"
echo "Confirm window: $zenity"
echo "Configuration: $config$([ -e "$config" ] && echo ' (exists, not changed)')"
echo "State folder:  $state (mode 700)"
echo "Launcher file: $desktop"
echo "Handler:       xdg-mime default board-launcher.desktop $mime"
[ "$dry" = 1 ] && { echo "Dry run: nothing changed."; exit 0; }

private_folder "$dest"
# The helper keeps its log and its marks in this folder. A folder that was there before gets mode 700 too.
private_folder "$state"
(umask 077 && mkdir -p "$(dirname "$config")")
(umask 022 && mkdir -p "$apps")
put 755 "$dest/board_launcher.py" < "$here/board_launcher.py"
# The helper reads this file only when no other user can write it or its folder.
printf '{"zenity": "%s"}\n' "$zenity" | put 600 "$dest/install.json"
[ -e "$config" ] || put 600 "$config" < "$here/config.example.json"

# Each word of the Exec line has no quote and no escape (see exec_plain).
# The URL is the one word %u at the end. The helper then accepts it only if it is board-launcher://<action>/<name>.
# -I is the isolated mode of Python: no module comes from the folder of the helper or from PYTHONPATH.
{
  echo "[Desktop Entry]"
  echo "Type=Application"
  echo "Name=Board Launcher"
  echo "Comment=Opens an entry of your board launcher configuration after you confirm it"
  echo "Exec=$python -I $dest/board_launcher.py %u"
  echo "NoDisplay=true"
  echo "Terminal=false"
  echo "MimeType=$mime;"
} | put 644 "$desktop"
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$apps" || echo "install-linux: update-desktop-database failed. The handler can still work."
fi
xdg-mime default board-launcher.desktop "$mime" || fail "xdg-mime could not register $desktop"
registered="$(xdg-mime query default "$mime" 2>/dev/null || true)"
echo "Registered handler of $mime: ${registered:-none}"

# The test link uses a name that the installed configuration has. The helper prints it.
if ! link="$(/usr/bin/env -u BOARD_LAUNCHER_CONFIG -u XDG_CONFIG_HOME -u XDG_STATE_HOME "$python" -I "$dest/board_launcher.py" --test-link 2>/dev/null)"; then
  echo "Installed. The configuration has an error, so there is no test link. Correct $config, then run this script again."
elif [ -z "$link" ]; then
  echo "Installed. Your configuration has no entry, so there is no test link. Add an entry to $config, for example \"term\": {\"home\": {\"cwd\": \"~\"}}."
else
  echo "Installed. This script opens no link, because a link can start a command of your configuration."
  echo "Test it: xdg-open \"$link\""
  echo "A window asks if the link may open. Click OK within 30 seconds. A tab entry needs a terminal in the configuration (key terminal)."
fi
/usr/bin/env -u BOARD_LAUNCHER_CONFIG -u XDG_CONFIG_HOME -u XDG_STATE_HOME "$python" -I "$dest/board_launcher.py" --report
# What each entry runs. A line for each entry that cannot open yet follows.
echo "Your configuration allows these entries. Read what each entry runs:"
# The check ends with status 0 when it has notes only: a missing folder, an absent program.
# It ends with status 1 for a broken configuration or a file that is not safe.
broken=0
/usr/bin/env -u BOARD_LAUNCHER_CONFIG -u XDG_CONFIG_HOME -u XDG_STATE_HOME "$python" -I "$dest/board_launcher.py" --check || broken=1
# The last line names the version of the copy that is installed now.
installed="$(/usr/bin/env -u BOARD_LAUNCHER_CONFIG -u XDG_CONFIG_HOME -u XDG_STATE_HOME "$python" -I "$dest/board_launcher.py" --version)" || fail "cannot read the version of the installed helper"
echo "installed helper version ${installed##* }"
if [ "$registered" != "board-launcher.desktop" ]; then
  echo "install-linux: xdg-mime reports ${registered:-no handler} for $mime, not board-launcher.desktop. Another program may hold the scheme. Run: xdg-mime default board-launcher.desktop $mime" >&2
  exit 1
fi
if [ "$broken" = 1 ]; then
  echo "install-linux: the helper is installed, but the check found a broken configuration or a file that is not safe. A line above names it. Correct it, then run: $python -I \"$dest/board_launcher.py\" --check" >&2
  exit 1
fi
