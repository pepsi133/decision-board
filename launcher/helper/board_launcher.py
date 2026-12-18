#!/usr/bin/env python3
"""Board Launcher helper: the program behind the board-launcher:// URL scheme.

A URL carries two names, an action and a target: board-launcher://tmux/demo.
The helper looks both up in a configuration file that the operator owns and
refuses everything else. No part of the URL reaches a command line except the
two names, and each name matches [a-z0-9][a-z0-9-]{0,63}.

  board_launcher.py <url>                    called by the operating system
  board_launcher.py --run <action> <target> <approval>
                                             called inside the new terminal tab. The approval is the
                                             sha256:<64 hex digits> that the first call computed for the
                                             entry that you confirmed, and a call without it refuses
  board_launcher.py --check                  print what each entry runs, and what cannot open.
                                             Status 1 for a broken configuration or an unsafe file, else 0
  board_launcher.py --report                 print one line about this installation
  board_launcher.py --test-link              print one link for a name that the configuration has
  board_launcher.py --version                print the version of this installed helper
  board_launcher.py --compare <file>         compare this helper with board_launcher.py of the plugin, which is
                                             only read. Status 1 when this helper is older, else 0

Standard library only. Python 3.8 or later.

The install scripts start this file with python3 -I, the isolated mode. Python then loads no
module from the folder of the helper, from PYTHONPATH or from the user site folder.
"""
import errno
import fcntl
import grp
import hashlib
import hmac
import json
import os
import pwd
import re
import shlex
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

# The version of the helper, not of the plugin. Raise it by one when a file in launcher/helper/ changes,
# and add its line to launcher/helper-version.txt. A test holds both to the files.
HELPER_VERSION = 2
HELPER_VERSION_RE = re.compile(rb"^HELPER_VERSION = ([0-9]{1,9})\r?$", re.M)
TAB_ACTIONS = ("term", "tmux", "ssh", "agent")
ACTIONS = TAB_ACTIONS + ("ide",)
# A name starts with a letter or a digit, so that no program reads it as an option.
NAME = r"[a-z0-9][a-z0-9-]{0,63}"
URL_RE = re.compile(r"board-launcher://(%s)/(%s)/?" % ("|".join(ACTIONS), NAME))
NAME_RE = re.compile(NAME)
# The approval cannot be an entry name: a name has no colon.
APPROVAL_RE = re.compile(r"sha256:[0-9a-f]{64}")
# No dot and no colon: tmux reads them as the separators of a window and a pane.
SESSION_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
DESTINATION_RE = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_.@-]{0,254}")
DISTRO_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}")
# Words that cross wt.exe and wsl.exe, where quoting is not reliable.
PLAIN_RE = re.compile(r"[A-Za-z0-9_./:@+-]+")
MAX_URL = 128
# Seconds between two launches of any names, and between two launches of the same name.
# The second number is larger, so that a caller who repeats one name cannot hold the slot of all names.
MIN_INTERVAL = 1.0
NAME_INTERVAL = 5.0
NOTE_INTERVAL = 30.0
# The value of "note" in the reply of a dry run. A dry run takes no slot of the message windows and
# shows no window, so it cannot suppress the window of a real failure that comes after it.
DRY_NOTE = "dry-run"
# The confirm window waits ASK_SECONDS for a text of up to ASK_SHORT characters, then ASK_STEP seconds more for each further
# ASK_BLOCK characters that it started, at most ASK_MAX seconds. ask_seconds() is the one source for both platforms.
ASK_SECONDS = 30
ASK_SHORT = 400
ASK_BLOCK = 100
ASK_STEP = 10
ASK_MAX = 120
# The most characters of the command and the folder in the question window. A longer entry does not open, because the
# window would have to cut it.
SHOWN_LIMIT = 1000
# The longest word (a run with no space) in the zenity window text. A longer word gets line breaks (broken_lines).
ZENITY_LINE_WIDTH = 80
# A question that got Cancel or no answer stops the next question for that name for ASK_INTERVAL seconds.
# The ceiling counts each name by itself: after ASK_CEILING such questions for one name in ASK_WINDOW
# seconds, that name gets no question. Three permits a Cancel by mistake and two more tries.
# So a caller that repeats one listed name stops that name only, and not the name that the operator clicks.
# The wider ceiling counts all names together: after ASK_CEILING_ALL such questions in ASK_WINDOW
# seconds, no name gets a question. It limits a caller that rotates through the listed names.
# An OK answer takes no slot.
ASK_INTERVAL = 30.0
ASK_CEILING = 3
ASK_CEILING_ALL = 6
ASK_WINDOW = 300.0
# Every entry asks first, and no key switches the question off. A tmux entry attaches to a session that already
# runs, for example a root shell or an agent, and a plain shell opens in a focused tab, so the next text that the
# operator types goes there. Any web page can open a board-launcher:// link, and with "Always allow" in the
# browser only the confirm window stands between the page and the entry.
CONFIRM_GONE = (': "confirm" is not a key any more. Every entry asks first, and "confirm": false is refused for every '
                'kind of entry: a tmux entry attaches to a session that already runs, a plain shell opens in a focused tab, '
                'and any web page can open a board-launcher:// link. Remove "confirm" from the entry')
# The text for the two keys that "agent" replaced.
OLD_KEY = ('%s is not a key any more: an entry of "claude" is now an entry of "agent" with "agent": "claude", '
           'and "claude_command" is now agents.claude. See the section "Move from claude to agent" in the README')
LOG_LIMIT = 256 * 1024
# The maximum size of the configuration and of install.json. An entry takes about 100 bytes, so the
# limit holds more than a thousand entries, and a file of that size parses in a moment.
FILE_LIMIT = 256 * 1024
# The bytes at the end of the log that --report reads. A log line has a maximum of about 330 bytes.
LOG_TAIL = 4096
# The shells that can run the command of a tab, by full path. A file name alone does not count:
# a file named bash in a different folder is a different program.
SHELLS = tuple(folder + name for folder in ("/bin/", "/usr/bin/") for name in ("bash", "zsh", "sh", "dash", "ksh"))
LINE_LIMIT = 300
# The state files that the helper opens: these names, and each name with one of these starts.
STATE_NAMES = ("lock", "asking", "log", "note", "last")
STATE_STARTS = ("last.", "ask.", "declined.")

ITERM_SCRIPT = """on run argv
  tell application "iTerm"
    activate
    if (count of windows) = 0 then
      create window with default profile command (item 1 of argv)
    else
      tell current window to create tab with default profile command (item 1 of argv)
    end if
  end tell
end run"""

# The zenity window of plain Linux (zenity_words). The text goes in one word, --text=<message>, with --no-markup. Then zenity
# sets it as plain label text (src/msg.c, gtk_label_set_text) and runs no g_strcompress on it. Without --no-markup, zenity reads
# Pango markup and unescapes each backslash in the text (g_strcompress), so the window would show other words than the helper runs.
# A question has Cancel as the default button and a timeout. A note has one OK button and gives up after ZENITY_NOTE_SECONDS.
ZENITY_NOTE_SECONDS = 15
# The exit status of zenity: 0 is OK and 5 is the end of the timeout. Each other status is Cancel: a click on Cancel,
# the Escape key or a closed window (1), an error of its options or of the display (255), and a signal.
ZENITY_OK, ZENITY_TIMEOUT = 0, 5
# zenity takes its exit statuses from these variables of its environment, so ZENITY_OK=1 would turn each OK into a
# Cancel, and ZENITY_TIMEOUT=0 would turn the end of the wait into an OK. The helper starts zenity without them.
ZENITY_STATUS_VARIABLES = tuple(prefix + name for prefix in ("ZENITY_", "DIALOG_") for name in ("OK", "CANCEL", "ESC", "EXTRA", "ERROR", "TIMEOUT"))

NOTE_SCRIPT = """on run argv
  display dialog (item 1 of argv) with title "Board Launcher" buttons {"OK"} default button 1 giving up after 15
end run"""
# The text comes from the environment, so that no quoting rule of PowerShell applies to it.
NOTE_POWERSHELL = "(New-Object -ComObject WScript.Shell).Popup($env:BOARD_LAUNCHER_NOTE, 15, 'Board Launcher', 48) | Out-Null"

ASK_SCRIPT = """on run argv
  set answer to display dialog (item 1 of argv) with title "Board Launcher" buttons {"Cancel", "OK"} default button "Cancel" cancel button "Cancel" giving up after %d
  if gave up of answer then return "TIMEOUT"
  return button returned of answer
end run"""  # %d: ask_seconds(text)
# The window has the buttons OK and Cancel (1), a question mark (32), and Cancel as the default button (256).
# No letter key answers it, and Enter and Space press Cancel. Popup returns 1 for OK only, and -1 at the end of the wait.
# PowerShell ends with ASK_OK for OK and with ASK_TIMEOUT for the end of the wait. An error of PowerShell
# ends with 1, so 1 is not a yes. Cancel and each other result end with 2.
ASK_OK = 73
ASK_TIMEOUT = 74
# The one %d that is left is the wait in seconds: ask_seconds(text).
ASK_POWERSHELL = ("$r = (New-Object -ComObject WScript.Shell).Popup($env:BOARD_LAUNCHER_NOTE, %%d, 'Board Launcher', 1 + 32 + 256);"
                  " if ($r -eq 1) { exit %d } elseif ($r -eq -1) { exit %d } else { exit 2 }") % (ASK_OK, ASK_TIMEOUT)
# The answers of dialog(). None means that no window can show.
ANSWER_OK, ANSWER_CANCEL, ANSWER_TIMEOUT = "ok", "cancel", "timeout"
# The log text of an answer that did not open the entry.
DECLINED = (ANSWER_CANCEL, ANSWER_TIMEOUT)


def ask_seconds(message):
    """The seconds that the confirm window waits: ASK_SECONDS for a text of up to ASK_SHORT characters, then ASK_STEP more
    for each further ASK_BLOCK characters that the text has started, and never more than ASK_MAX."""
    blocks = -(-max(len(message) - ASK_SHORT, 0) // ASK_BLOCK)
    return min(ASK_SECONDS + ASK_STEP * blocks, ASK_MAX)


def declined_text(reply, message):
    """The log text of an answer that did not open the entry."""
    return "cancelled" if reply == ANSWER_CANCEL else "no answer in %d s" % ask_seconds(message)

# Keeps the tab open when the command fails, so that the operator sees why.
TAB_SHELL = '"$@"; s=$?; if [ "$s" -ne 0 ]; then echo "board-launcher: the command ended with status $s"; read -r _; fi'


# The answer of read_safe for a path that has no file.
MISSING = "the file does not exist"
LARGE = "the file is larger than %d KB" % (FILE_LIMIT // 1024)
DEEP = "the file is nested too deep or needs too much memory"
# The deepest nesting of brackets that the helper reads. A real configuration needs about 4 levels.
MAX_DEPTH = 32


def too_deep(text):
    """True if the brackets of the JSON text nest deeper than MAX_DEPTH. A bracket inside a string does not count."""
    depth = 0
    in_string = escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                return True
        elif char in "]}":
            depth -= 1
    return False


class Refused(Exception):
    """The request is not in the configuration, or it is not well formed."""


class Failed(Exception):
    """The configuration or the machine stops a request that is allowed."""


class NoState(Failed):
    """The state folder or one of its files cannot be used. The log has the state "state-error" for it."""


def config_path():
    env = os.environ.get("BOARD_LAUNCHER_CONFIG")
    if env:
        return Path(env)
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "board-launcher" / "config.json"


def state_dir():
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "board-launcher"


def home_folder():
    """The home folder with each link resolved, or None when this user has none."""
    try:
        home = str(Path.home())
    except (RuntimeError, KeyError, OSError):
        return None
    return os.path.realpath(home) if os.path.isabs(home) else None


def private_group(gid):
    """True when the group is the primary group of this user and no other account is in it.

    The member list of the group can hold the name of this user only. No other row of the
    password database can have the group as its primary group, and that database must list this
    user. A lookup that fails, and each answer that is not clear, gives False.
    """
    try:
        me = pwd.getpwuid(os.getuid())
        if me.pw_gid != gid or any(name != me.pw_name for name in grp.getgrgid(gid).gr_mem):
            return False
        mine = [(row.pw_name, row.pw_uid) for row in pwd.getpwall() if row.pw_gid == gid]
        return mine == [(me.pw_name, me.pw_uid)]
    except Exception:
        return False


def folder_rule(info, own):
    """Why a folder above a file that names programs is not safe, or "" when it is. `info` is its fstat result.

    `own` is true for the folder that holds the file: it must belong to this user, and no other
    user can have write access to it. A folder above that one can belong to root, and it can be
    writable by other users when it is sticky, because then no other user can rename its entries.
    A folder above that one can also be writable by its group, when private_group is true for that group.
    """
    if info.st_uid != os.getuid() and (own or info.st_uid != 0):
        return "belongs to a different user"
    if own or not info.st_mode & stat.S_ISVTX:
        if info.st_mode & stat.S_IWOTH or (info.st_mode & stat.S_IWGRP and (own or not private_group(info.st_gid))):
            return "is writable by other users"
    return ""


def open_folder(path):
    """Opens the folder of a file that names programs and returns (descriptor, ""), or (None, why).

    The links in the folder path are resolved first. The walk then starts at the home folder, or
    at the root folder for a path that is not below the home folder. It opens each folder from the
    descriptor of the folder above it and never through a link, and it checks each one with
    folder_rule on that descriptor. So a folder that is renamed after its check changes nothing:
    the walk goes on from the folder that it checked.
    """
    real, home = os.path.realpath(str(path)), home_folder()
    top = home if home and (real == home or real.startswith(home.rstrip("/") + "/")) else "/"
    names = [name for name in real[len(top):].split("/") if name]
    # O_PATH needs no read access to a folder. A system without it opens the folder for reading.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_PATH", 0)
    fd, where, tried = None, top, top
    try:
        for at, name in enumerate([top] + names):
            # The error of a folder that does not open names that folder.
            tried = os.path.join(where, name) if at else top
            below = os.open(name, flags, dir_fd=fd)
            if fd is not None:
                os.close(fd)
                where = os.path.join(where, name)
            fd = below
            why = folder_rule(os.fstat(fd), at == len(names))
            if why:
                os.close(fd)
                if at < len(names):
                    return None, "the folder %s %s%s" % (where, why, " (chmod go-w)" if "writable" in why else "")
                return None, ("the folder of the file is writable by other users (chmod 700)" if "writable" in why
                              else "the file or its folder belongs to a different user")
        return fd, ""
    except OSError as why:
        if fd is not None:
            os.close(fd)
        return None, MISSING if isinstance(why, FileNotFoundError) else "the folder %s is a link or cannot be opened" % tried


ACL_ACCESS, ACL_DEFAULT = "system.posix_acl_access", "system.posix_acl_default"
NFS4_ACL = "system.nfs4_acl"
# What `ls -le` prints in front of a file name: the mode string, then one mark. "+" is an access control list.
# "@" is an extended attribute, and it hides the "+", so the numbered entry lines decide too.
LS_MODE = re.compile(r"[-bcdlpsw?][-rwxsStTlL]{9}([ @+])")
LS_ENTRY = re.compile(r" \d+: ")


def linux_acl(fd, path, is_folder):
    """True when the file or folder behind the descriptor has a POSIX access control list. Raises OSError for an unclear answer.

    The kernel keeps an ACL that only repeats the mode bits as mode bits and stores no attribute for
    it, so the presence of system.posix_acl_access is a real extra entry. A folder can carry a default
    ACL too, which each new entry below it inherits. An absent attribute (ENODATA) is no ACL. A
    filesystem with no extended attributes (ENOTSUP) holds no POSIX ACL, because the ACL is stored as
    that attribute. Any other error, such as EACCES or EIO, is not an answer, so it is raised.
    An NFSv4 ACL (system.nfs4_acl) is an ACL too, so its presence refuses.
    """
    try:
        os.getxattr(fd, NFS4_ACL)
        return True
    except OSError:
        pass
    for name in (ACL_ACCESS, ACL_DEFAULT) if is_folder else (ACL_ACCESS,):
        try:
            os.getxattr(fd, name)
            return True
        except OSError as why:
            if why.errno not in (errno.ENODATA, errno.ENOTSUP, errno.EOPNOTSUPP):
                raise
    return False


def macos_acl(fd, path, is_folder):
    """True when `/bin/ls -le` (`-led` for a folder) shows an access control list on the path. Raises OSError for an unclear answer.

    The first line has the mode string and one mark. "+" is an ACL. "@" is an extended attribute and
    takes the place of the "+", so a line of an entry (" 0: user:name allow read") counts too.
    Any other first line, a failed run or no output is not an answer.
    """
    done = subprocess.run(["/bin/ls", "-led" if is_folder else "-le", "--", path], stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=10, env={"LC_ALL": "C"})
    lines = done.stdout.decode("utf-8", "replace").split("\n")
    mode = LS_MODE.match(lines[0])
    if done.returncode != 0 or mode is None:
        raise OSError("ls gave no usable answer")
    return mode.group(1) == "+" or any(LS_ENTRY.match(line) for line in lines[1:])


def acl_reader():
    """The function that reads the ACL on this system, or None for a system that has none."""
    return linux_acl if sys.platform.startswith("linux") else macos_acl if sys.platform == "darwin" else None


def acl_why(fd, path, is_folder):
    """Why a file or folder that names programs is not safe because of an access control list, or "" when it has none.

    Any entry refuses, also an entry that only denies. The mode bits do not show an ACL, and an
    ACL can let a different account write at mode 600. When the ACL cannot be read, the answer is a refusal too.
    """
    kind, where = "folder" if is_folder else "file", shlex.quote(plain(path))
    try:
        found = acl_reader()(fd, path, is_folder)
    except (OSError, TypeError, ValueError, subprocess.SubprocessError):
        return "the access control list of the %s %s cannot be read, so the %s is refused" % (kind, where, kind)
    if not found:
        return ""
    remedy = "chmod -N" if sys.platform == "darwin" else "setfacl -b"
    return "the %s %s has an access control list. Remove it with: %s %s" % (kind, where, remedy, where)


def read_safe(path):
    """Reads a file that names programs. Returns (bytes, ""), or (None, why) when it is not safe to read.

    One descriptor serves the check and the read, so the file that passed the check is the file
    that is read. The open never goes through a link and never waits for a FIFO. The file must be
    a regular file of this user with a maximum of FILE_LIMIT bytes, and no other user can have
    write access to it. The file and the folder that holds it must have no access control list
    (acl_why). open_folder gives the rules for the folders above it, and those folders are not
    read for an ACL: their owner is you or root, and folder_rule already lets them be unwritable
    by others. `why` is MISSING when no file is at the path.
    """
    folder_, why = open_folder(Path(path).parent)
    if why:
        return None, why
    # The path that the macOS reader gets. The folders above the file are not writable by other users
    # (folder_rule), so no other user can put a different folder or file there between the checks.
    here = os.path.realpath(str(Path(path).parent))
    try:
        fd = os.open(Path(path).name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0), dir_fd=folder_)
    except FileNotFoundError:
        return None, MISSING
    except OSError:
        return None, "the file is a link or not a regular file"
    else:
        # O_PATH, which open_folder may use, does not allow reading an attribute, so the folder opens again for the read.
        try:
            again = os.open(".", os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_CLOEXEC", 0), dir_fd=folder_)
        except OSError:
            again = None
        why = "unchecked"
        try:
            why = acl_why(again, here, True) if again is not None else (
                "the access control list of the folder %s cannot be read, so the folder is refused" % shlex.quote(plain(here)))
        finally:
            if again is not None:
                os.close(again)
            if why:
                # Also when acl_why raised: the descriptor of the file is not used any more.
                os.close(fd)
        if why:
            return None, why
    finally:
        os.close(folder_)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return None, "the file is a link or not a regular file"
        if info.st_uid != os.getuid():
            return None, "the file or its folder belongs to a different user"
        if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            return None, "the file is writable by other users (chmod 600)"
        why = acl_why(fd, os.path.join(here, Path(path).name), False)
        if why:
            return None, why
        # The size of the descriptor refuses a large file before a read. The read stops one byte
        # after the limit, for a file that grows after that look.
        data = b""
        while info.st_size <= FILE_LIMIT and len(data) <= FILE_LIMIT:
            part = os.read(fd, FILE_LIMIT + 1 - len(data))
            if not part:
                return data, ""
            data += part
        return None, LARGE
    except OSError:
        return None, "the file cannot be read"
    finally:
        os.close(fd)


class DuplicateKey(ValueError):
    pass


def no_duplicates(pairs):
    """The hook of json.loads that refuses an object with the same key twice. The last key would win otherwise."""
    found = {}
    for key, value in pairs:
        if key in found:
            raise DuplicateKey(key)
        found[key] = value
    return found


def saved_install():
    """The file that the install script saved beside the helper: (object, ""), or (None, why it is not used).

    No file there is ({}, "").
    """
    path = Path(__file__).with_name("install.json")
    if not os.path.lexists(str(path)):
        return {}, ""
    data, why = read_safe(path)
    if why:
        return None, "the file does not exist" if why is MISSING else why
    try:
        found = json.loads(data.decode("utf-8"), object_pairs_hook=no_duplicates)
    except DuplicateKey as why:
        return None, "the key %s is in the file twice" % json.dumps(plain(why.args[0], 80))
    except (ValueError, RecursionError, MemoryError):
        found = None
    return (found, "") if isinstance(found, dict) else (None, "the file is not a JSON object")


def installed():
    """Paths that the install script found on this machine and saved beside the helper."""
    return saved_install()[0] or {}


# The programs that show the question window. They come from a fixed system path, never from PATH: a program of the
# same name in an earlier PATH folder could answer each question with OK.
POWERSHELL_FIXED = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
OSASCRIPT = "/usr/bin/osascript"
ZENITY = "/usr/bin/zenity"


def saved_program(name, key):
    """The absolute path that the install script saved for a program, or None. A relative path is not used."""
    found = installed().get(key)
    if isinstance(found, str) and os.path.isabs(found) and os.path.basename(found) == name and os.path.lexists(found):
        return found
    return None


def windows_program(name, key):
    return saved_program(name, key) or shutil.which(name)


def powershell_path():
    """The program that shows the question window on Windows: the saved absolute path, else the fixed system path."""
    return saved_program("powershell.exe", "powershell") or (POWERSHELL_FIXED if os.path.lexists(POWERSHELL_FIXED) else None)


def zenity_path():
    """The program that shows the question window on plain Linux: the saved absolute path, else the fixed system path, else None."""
    return saved_program("zenity", "zenity") or (ZENITY if os.path.lexists(ZENITY) else None)


def is_wsl():
    return sys.platform == "linux" and "microsoft" in os.uname().release.lower()


def is_plain_linux():
    """True on Linux that is not WSL. A desktop there shows its window with zenity."""
    return sys.platform == "linux" and not is_wsl()


def has_window():
    """True on a system where the helper can try to show a window: Windows with WSL, macOS and Linux.

    On plain Linux the window can still fail: it needs zenity and a graphical session, and dialog() gives None without them."""
    return is_wsl() or sys.platform == "darwin" or is_plain_linux()


def need(condition, message):
    if not condition:
        raise Failed("configuration: " + message)


def text(value, where, pattern=None):
    need(isinstance(value, str) and value and "\x00" not in value and "\n" not in value, where + " must be text")
    if pattern is not None:
        need(pattern.fullmatch(value) is not None, where + " has characters that are not allowed")
    return value


def words(value, where):
    need(isinstance(value, list) and value and all(isinstance(w, str) and w for w in value), where + " must be a list of words")
    need(all("\x00" not in w for w in value), where + " has a NUL character in a word")
    return list(value)


def ide_path(value, where):
    """A path for the IDE: absolute in the form of Linux, macOS or Windows, so it is never read as an option."""
    text(value, where)
    need(re.match(r"/|~(/|$)|[A-Za-z]:[\\/]|\\\\", value) is not None, where + " must be an absolute path")
    return os.path.expanduser(value) if value.startswith("~") else value


def folder(value, where):
    text(value, where)
    need(value.startswith("/") or value == "~" or value.startswith("~/"), where + " must be an absolute path, or start with ~")
    return os.path.expanduser(value)


def login_shell():
    """The operator's own shell, so that a command finds the same PATH as in their terminal.

    SHELL counts only when it is one of SHELLS. The shell of the user database comes next,
    with the same rule, and then a system shell.
    """
    try:
        saved = pwd.getpwuid(os.getuid()).pw_shell
    except KeyError:
        saved = ""
    for shell in (os.environ.get("SHELL"), saved):
        if shell in SHELLS:
            return shell
    return "/bin/bash" if os.path.exists("/bin/bash") else "/bin/sh"


def load_config():
    path = config_path()
    data, why = read_safe(path)
    if why is MISSING:
        raise Failed("no configuration file at %s" % path)
    need(not why, why)
    try:
        body = data.decode("utf-8")
        if too_deep(body):
            raise Failed("configuration: " + DEEP)
        raw = json.loads(body, object_pairs_hook=no_duplicates)
    except DuplicateKey as why:
        raise Failed("configuration: the key %s is in the file twice. Remove one of them" % json.dumps(plain(why.args[0], 80)))
    except ValueError:
        raise Failed("configuration: the file is not valid JSON")
    except (RecursionError, MemoryError):
        raise Failed("configuration: " + DEEP)
    need(isinstance(raw, dict), "the top level must be an object")
    known = set(ACTIONS) | {"terminal", "wsl_distro", "wt_path", "ide_command", "agents"}
    for old in ("claude", "claude_command"):
        need(old not in raw, OLD_KEY % old)
    extra = sorted(set(raw) - known)
    need(not extra, "unknown key %s" % extra[0] if extra else "")
    cfg = {a: {} for a in ACTIONS}
    for action in ACTIONS:
        table = raw.get(action, {})
        need(isinstance(table, dict), action + " must be an object")
        for name, entry in table.items():
            where = "%s.%s" % (action, name)
            need(NAME_RE.fullmatch(name) is not None, where + ": a name uses a-z, 0-9 and '-' only, and starts with a letter or a digit")
            need(isinstance(entry, dict), where + " must be an object")
            cfg[action][name] = check_entry(action, name, entry, where)
    terminal = raw.get("terminal", "windows-terminal" if is_wsl() else "iterm" if sys.platform == "darwin" else None)
    if isinstance(terminal, dict):
        need(set(terminal) == {"argv"}, "terminal as an object takes the one key argv")
        terminal = {"argv": words(terminal["argv"], "terminal.argv")}
    else:
        need(terminal in ("windows-terminal", "iterm", None), "terminal must be windows-terminal, iterm or {argv}")
    cfg["terminal"] = terminal
    cfg["wsl_distro"] = text(raw["wsl_distro"], "wsl_distro", DISTRO_RE) if "wsl_distro" in raw else None
    cfg["wt_path"] = text(raw["wt_path"], "wt_path") if "wt_path" in raw else None
    need(cfg["wt_path"] is None or os.path.isabs(cfg["wt_path"]), "wt_path must be an absolute path: it starts with /, for example /mnt/c/Tools/wt.exe")
    need(cfg["wt_path"] is None or os.path.basename(cfg["wt_path"]) == "wt.exe", "wt_path must be the path of wt.exe")
    cfg["ide_command"] = words(raw["ide_command"], "ide_command") if "ide_command" in raw else None
    agents = raw.get("agents", {"claude": ["claude"]})
    need(isinstance(agents, dict), "agents must be an object")
    cfg["agents"] = {}
    for agent, command in agents.items():
        need(NAME_RE.fullmatch(agent) is not None, "agents.%s: a name uses a-z, 0-9 and '-' only, and starts with a letter or a digit" % agent)
        cfg["agents"][agent] = words(command, "agents." + agent)
    for name, entry in cfg["agent"].items():
        need(entry["agent"] in cfg["agents"], "agent.%s: the agent %s is not a key of agents" % (name, entry["agent"]))
    return cfg


def check_entry(action, name, entry, where):
    need("confirm" not in entry, where + CONFIRM_GONE)
    return check_fields(action, name, entry, where)


def check_fields(action, name, entry, where):
    def only(*keys):
        extra = sorted(set(entry) - set(keys))
        need(not extra, "%s: unknown key %s" % (where, extra[0] if extra else ""))

    if action == "term":
        only("cwd", "argv")
        out = {"cwd": folder(entry.get("cwd", "~"), where + ".cwd"), "argv": []}
        if "argv" in entry:
            out["argv"] = words(entry["argv"], where + ".argv")
        return out
    if action == "tmux":
        only("session", "cwd")
        out = {"session": text(entry.get("session", name), where + ".session", SESSION_RE)}
        if "cwd" in entry:
            out["cwd"] = folder(entry["cwd"], where + ".cwd")
        return out
    if action == "ssh":
        only("destination", "port")
        out = {"destination": text(entry.get("destination"), where + ".destination", DESTINATION_RE)}
        if "port" in entry:
            port = entry["port"]
            need(isinstance(port, int) and not isinstance(port, bool) and 0 < port < 65536, where + ".port must be a port number")
            out["port"] = port
        return out
    if action == "agent":
        only("agent", "cwd", "args")
        out = {"agent": text(entry.get("agent"), where + ".agent", NAME_RE), "cwd": folder(entry.get("cwd"), where + ".cwd"), "args": []}
        if "args" in entry:
            out["args"] = [] if entry["args"] == [] else words(entry["args"], where + ".args")
        return out
    only("path")
    return {"path": ide_path(entry.get("path"), where + ".path")}


def lookup(cfg, action, target):
    if action not in ACTIONS or NAME_RE.fullmatch(target) is None:
        raise Refused("bad name")
    entry = cfg[action].get(target)
    if entry is None:
        raise Refused("target not listed")
    return entry


def tab_command(cfg, action, target):
    """The command that runs inside the tab, and its working directory."""
    entry = lookup(cfg, action, target)
    if action == "term":
        return entry["argv"], entry["cwd"]
    if action == "tmux":
        return ["tmux", "new-session", "-A", "-s", entry["session"]], entry.get("cwd")
    if action == "ssh":
        port = ["-p", str(entry["port"])] if "port" in entry else []
        return ["ssh"] + port + ["--", entry["destination"]], None
    if action == "agent":
        return cfg["agents"][entry["agent"]] + entry["args"], entry["cwd"]
    raise Refused("bad name")


def run_words(cfg, action, target):
    """What an entry runs: (the words of the command, its folder or None). The one source for the launch, the approval and the question.

    A tab entry gives the command that runs inside the tab. An ide entry gives the command that the
    helper starts itself. The question window shows these words, and no other code builds them.
    """
    entry = lookup(cfg, action, target)
    if action == "ide":
        if not cfg["ide_command"]:
            raise Failed("configuration: ide_command is missing")
        return cfg["ide_command"] + [entry["path"]], None
    return tab_command(cfg, action, target)


def approval(cfg, action, target):
    """The approval of one tab entry: "sha256:" and the hash of everything that decides what the tab runs.

    The call that asks the question computes it, and the call inside the tab computes it again from
    its own read of the configuration. The record has the resolved command words and the folder, the
    entry, the name of its agent, the terminal values, and the path of the configuration file, so a
    changed file, a changed part that the entry pulls in, or another file gives another hash. The
    record is JSON with sorted keys and ASCII only, so that both calls make the same bytes.
    """
    argv, cwd = tab_command(cfg, action, target)
    entry = cfg[action][target]
    record = {"version": 1, "config": os.path.realpath(str(config_path())), "action": action, "target": target,
              "argv": argv, "cwd": cwd, "entry": entry, "agent": entry["agent"] if action == "agent" else None,
              "terminal": cfg["terminal"], "wsl_distro": cfg["wsl_distro"], "wt_path": cfg["wt_path"]}
    body = json.dumps(record, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(body.encode("ascii")).hexdigest()


def entry_folder(action, entry):
    """The folder that an entry needs on this machine, or None."""
    if action == "ide":
        # A path in the form of Windows is not checked from here.
        return entry["path"] if entry["path"].startswith("/") else None
    return entry.get("cwd")


def entry_program(cfg, action, entry):
    """The first word of the command that an entry starts, or None for a plain shell."""
    if action == "term":
        return entry["argv"][0] if entry["argv"] else None
    if action == "agent":
        return cfg["agents"][entry["agent"]][0]
    if action == "ide":
        return cfg["ide_command"][0] if cfg["ide_command"] else None
    return action


def problems(cfg):
    """Entries that cannot open on this machine: (kind, "action/name", detail), in the order of ACTIONS.

    kind is "folder" when the folder of the entry is missing, and "program" when its program
    is not on the PATH of this call. The check starts no program.
    """
    found = []
    for action in ACTIONS:
        for name in sorted(cfg[action]):
            entry = cfg[action][name]
            where = entry_folder(action, entry)
            if where and not os.path.isdir(where):
                found.append(("folder", "%s/%s" % (action, name), where))
            program = entry_program(cfg, action, entry)
            if program and not shutil.which(program):
                found.append(("program", "%s/%s" % (action, name), program))
    return found


def runnable(path):
    """True when path is an existing executable file (not a folder, not a broken link, not a file without the x bit)."""
    return os.path.isfile(str(path)) and os.access(str(path), os.X_OK)


def absent_programs(cfg, terminal_used=True):
    """The programs that a launch starts besides the program of the entry, and that this computer lacks: (role, program).

    The roles are "confirm window" (powershell.exe on Windows with WSL, osascript on macOS, zenity on plain Linux) and "terminal"
    (not for an ide entry, which opens no tab). The check starts nothing.
    """
    found = []
    if is_wsl():
        if not powershell_path():
            found.append(("confirm window", "powershell.exe"))
    elif sys.platform == "darwin" and not runnable(OSASCRIPT):
        found.append(("confirm window", OSASCRIPT))
    elif is_plain_linux():
        zenity = zenity_path()
        if not (zenity and runnable(zenity)):
            found.append(("confirm window", zenity or ZENITY))
    terminal = cfg["terminal"]
    if terminal_used and terminal is not None:
        if terminal == "windows-terminal":
            first = "wt.exe"
            there = wt_program(cfg)
            there = runnable(there) if cfg["wt_path"] else there
        elif terminal == "iterm":
            first, there = "osascript", shutil.which("osascript")
        else:
            first = terminal["argv"][0]
            there = runnable(first) if os.path.isabs(first) else shutil.which(first)
        if not there:
            found.append(("terminal", first))
    return found


def describe(cfg):
    """The lines of --check about the entries: what each one runs, where, and if a question comes first.

    The words are in the form of JSON, so that a space, a control character or a look-alike
    letter in a word cannot hide. The check starts no program.
    """
    lines = []
    for action in ACTIONS:
        for name in sorted(cfg[action]):
            entry, where = cfg[action][name], None
            if action == "ide":
                run = cfg["ide_command"] + [entry["path"]] if cfg["ide_command"] else None
            else:
                run, where = tab_command(cfg, action, name)
            shown = json.dumps(run) if run else "nothing, ide_command is missing" if action == "ide" else "your login shell"
            lines.append("%s/%s  runs: %s  folder: %s" % (
                action, name, shown, plain(where) if where else "-"))
    terminal = cfg["terminal"]
    lines = lines or ["The configuration has no entry."]
    lines.append("terminal: %s" % (terminal if isinstance(terminal, str) else json.dumps(terminal["argv"]) if terminal else "-"))
    if cfg["wt_path"]:
        lines.append("wt_path: %s" % json.dumps(cfg["wt_path"]))
    return lines


def log_unwritable():
    """Why the log cannot take a record, or "". It writes nothing and creates nothing, so --check changes no file.

    A log that exists must open for appending. A log that does not exist yet needs a state folder, or
    the first folder above it that exists, that this user can write. A full disk has no free blocks for
    this user. The check cannot see a failure that comes only at the write, and the launch itself has
    no such gap, because it writes its record before it starts anything (record).
    """
    path = state_dir() / "log"
    try:
        os.close(open_state(path, os.O_WRONLY | os.O_APPEND, create=False))
        where = state_dir()
    except FileNotFoundError:
        where = state_dir()
        while not os.path.isdir(str(where)) and where != where.parent:
            where = where.parent
        if not os.access(str(where), os.W_OK | os.X_OK):
            return "the folder %s cannot be written, so the log cannot be created" % where
    except OSError as why:
        return "the log cannot be opened for writing: %s" % (why.strerror or why)
    try:
        if os.statvfs(str(where)).f_bavail == 0:
            return "the disk of %s has no free space" % where
    except (OSError, AttributeError):
        pass
    return ""


def unsafe_files():
    """The files that the helper refuses to use, other than the configuration: (path, why).

    These are the file that the install script saved beside the helper, a state folder that is
    a link or belongs to a different user, and each state file with a link or a folder in its place.
    """
    found = []
    why = saved_install()[1]
    if why:
        found.append((Path(__file__).with_name("install.json"), why))
    try:
        info = os.lstat(str(state_dir()))
        if not stat.S_ISDIR(info.st_mode):
            found.append((state_dir(), "the state folder is a link or not a folder"))
        elif info.st_uid != os.getuid():
            found.append((state_dir(), "the state folder belongs to a different user"))
        names = [] if found and found[-1][0] == state_dir() else sorted(os.listdir(str(state_dir())))
    except OSError:
        names = []
    for name in names:
        if name in STATE_NAMES or name.startswith(STATE_STARTS):
            try:
                regular = stat.S_ISREG(os.lstat(str(state_dir() / name)).st_mode)
            except OSError:
                continue
            if not regular:
                found.append((state_dir() / name, "the file is a link or not a regular file"))
    # A state file or the state folder that is already named has its own line. The helper starts no
    # entry when it cannot write the log, so the check says so too.
    if not any(path in (state_dir(), state_dir() / "log") for path, _ in found):
        why = log_unwritable()
        if why:
            found.append((state_dir() / "log", why + ". No entry opens until the log can be written"))
    return found


def check():
    """Prints the lines of --check and returns the exit status.

    1: the configuration cannot be read or is not valid, or a file is not safe to use.
    0: each other result. A missing folder, an absent program and an entry that cannot ask are notes.
    """
    status = 0
    try:
        cfg = load_config()
    except Failed as why:
        message = str(why)
        print("configuration error: %s" % plain(message[len("configuration: "):] if message.startswith("configuration: ") else message))
        print("No link opens until you correct %s" % plain(config_path()))
        cfg, status = None, 1
    if cfg is not None:
        print("\n".join(describe(cfg)))
        for action in ACTIONS:
            for name in sorted(cfg[action]):
                try:
                    question_text(cfg, action, name)
                except Failed as why:
                    if action != "ide" or cfg["ide_command"]:
                        print("too long: %s" % plain(why, 400))
        found = problems(cfg)
        for kind_, entry, detail in found:
            if kind_ == "folder":
                print("missing folder: %s needs %s" % (entry, plain(detail)))
            else:
                print("absent program: %s needs %s, which is not on PATH" % (entry, plain(detail)))
        lacking = absent_programs(cfg, any(cfg[a] for a in ACTIONS if a != "ide"))
        for role, program in lacking:
            print("absent program: the %s needs %s, which was not found" % (role, plain(program)))
        silent = not has_window()
        if silent:
            print("no confirm window: this system can show none, and every entry asks first, so no entry can open here. Use Linux, Windows with WSL or macOS.")
        if is_plain_linux() and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            print("no graphical session: neither DISPLAY nor WAYLAND_DISPLAY is set in this shell, and the confirm window needs a graphical session. A link that your desktop opens has the environment of the desktop, so this can be fine here. Over ssh no entry can open.")
        # The tab entries start the terminal of the configuration. Plain Linux has no default terminal.
        no_terminal = cfg["terminal"] is None and any(cfg[a] for a in TAB_ACTIONS)
        if no_terminal:
            print('no terminal: the entries term, tmux, ssh and agent cannot open until the configuration sets "terminal" to {"argv": [...]}. The README has examples')
        if found or silent or no_terminal:
            print("Edit these entries in %s" % config_path())
    for path, why in unsafe_files():
        print("unsafe file: %s: %s" % (plain(path), why))
        status = 1
    return status


def test_link(cfg):
    """A link for one name of the configuration, or "" when the configuration has no entry.

    The order is the order of ACTIONS, so a term entry comes first. An entry that can open
    on this machine comes before an entry that problems() names.
    """
    names = ["%s/%s" % (action, name) for action in ACTIONS for name in sorted(cfg[action])]
    blocked = {entry for _, entry, _ in problems(cfg)}
    able = [name for name in names if name not in blocked] or names
    return "board-launcher://" + able[0] if able else ""


def custom_terminal(cfg):
    """The words of a custom terminal that start before the helper call, or [] for a preset. launch_command and the question use it."""
    terminal = cfg["terminal"]
    return list(terminal["argv"]) if isinstance(terminal, dict) else []


def wt_program(cfg):
    """The wt.exe that a windows-terminal launch starts: wt_path of the configuration, else the saved path or PATH. Or None."""
    return cfg["wt_path"] or windows_program("wt.exe", "wt_path")


def launch_command(cfg, action, target):
    """The command that the helper starts when the operating system passes a URL."""
    if action == "ide":
        return run_words(cfg, action, target)[0]
    # The tab starts this helper again with the two names and the approval of the entry. The real command
    # never crosses the terminal program's own command line, and the second call runs only the entry that this call read.
    again = [sys.executable or "python3", "-I", os.path.abspath(__file__), "--run", action, target, approval(cfg, action, target)]
    terminal = cfg["terminal"]
    if terminal == "windows-terminal":
        wt = wt_program(cfg)
        if not wt:
            unsafe = saved_install()[1]
            why = " The file install.json beside the helper was not read: %s." % unsafe if unsafe else ""
            raise Failed("Windows Terminal (wt.exe) was not found.%s Run the install script again, or set wt_path in the configuration" % why)
        distro = cfg["wsl_distro"] or os.environ.get("WSL_DISTRO_NAME", "")
        inner = ["wsl.exe"] + (["-d", distro] if distro else []) + ["-e"] + again
        for word in inner:
            if PLAIN_RE.fullmatch(word) is None:
                raise Failed("the helper path or the distribution name has characters that Windows Terminal can misread")
        return [wt, "-w", "0", "new-tab", "--title", target] + inner
    if terminal == "iterm":
        return ["osascript", "-e", ITERM_SCRIPT, " ".join(shlex.quote(w) for w in again)]
    if isinstance(terminal, dict):
        return custom_terminal(cfg) + again
    raise Failed('configuration: terminal is missing. Set "terminal" to {"argv": [...]}, the words of a terminal program that opens a tab and runs the rest of the command line. The README has examples')


def state_ready():
    """Makes the state folder ready and returns its path. A folder that cannot be used is the error NoState.

    A new folder gets mode 700. The folder must belong to this user and must not be a link.
    A folder of this user with a wider mode gets mode 700, and the log gets one line about it.
    The owner and the mode come from the descriptor of the folder, and the change of the mode
    goes to that descriptor.
    """
    path = state_dir()
    try:
        os.makedirs(str(path.parent), exist_ok=True)
        try:
            os.mkdir(str(path), 0o700)
        except FileExistsError:
            pass
        fd = os.open(str(path), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0))
    except OSError as why:
        if os.path.lexists(str(path)) and (os.path.islink(str(path)) or not os.path.isdir(str(path))):
            raise NoState("the state folder %s is a link or not a folder. Remove it" % path)
        raise NoState("the state folder %s cannot be written: %s" % (path, why.strerror or why))
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid():
            raise NoState("the state folder %s belongs to a different user" % path)
        wide = stat.S_IMODE(info.st_mode) & ~0o700
        if wide:
            os.fchmod(fd, 0o700)
    except OSError as why:
        raise NoState("the state folder %s cannot be written: %s" % (path, why.strerror or why))
    finally:
        os.close(fd)
    if wide:
        write_log(path, "note the state folder %s had mode %o. It has mode 700 now" % (path, stat.S_IMODE(info.st_mode) & 0o777))
    return path


def open_state(path, flags=os.O_WRONLY, create=True):
    """Opens a state file and returns the descriptor. Never through a link, and never with a wait for a FIFO.

    A link in the place of a state file can point at a different file of this user.
    Without `create`, a file that is not there is the error FileNotFoundError.
    """
    fd = os.open(str(path), flags | (os.O_CREAT if create else 0) | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0), 0o600)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError("not a regular file")
    return fd


def no_state(path, why):
    """The error for a state file that did not open: a link in its place, or a folder that cannot be written."""
    if os.path.lexists(str(path)) and (os.path.islink(str(path)) or not os.path.isfile(str(path))):
        return NoState("the state file %s is a link or not a regular file. Remove it" % path)
    if os.path.isfile(str(path)):
        return NoState("the state file %s cannot be written: %s" % (path, why.strerror or why))
    return NoState("the state folder %s cannot be written: %s" % (path.parent, why.strerror or why))


def take_slots(*slots):
    """True when each slot is free. This call then takes them all. A slot is (name, seconds).

    A slot is free when no call took it in its last `seconds`. When one slot is not free, the
    call takes none, so a refused request cannot use up a slot.
    A lock makes the check and the marks one step, so calls at the same moment get one slot.
    A mark with a time in the future counts as free: a clock that moved back must not stop every launch.
    A state folder or a state file that cannot be used is the error NoState, never the answer False.
    """
    folder_, marks = state_ready(), []
    try:
        lock = os.fdopen(open_state(folder_ / "lock"), "w")
    except OSError as why:
        raise no_state(folder_ / "lock", why)
    with lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            now, free = time.time(), True
            for name, seconds in slots:
                old = os.path.lexists(str(folder_ / name))
                try:
                    marks.append(open_state(folder_ / name))
                except OSError as why:
                    raise no_state(folder_ / name, why)
                if old and 0 <= now - os.fstat(marks[-1]).st_mtime < seconds:
                    free = False
                elif not old:
                    # A mark that this call created has the time of this moment. It is free.
                    os.utime(marks[-1], (0, 0))
            for mark in marks if free else []:
                os.utime(mark, (now, now))
            return free
        except OSError as why:
            raise NoState("the state folder %s cannot be written: %s" % (folder_, why.strerror or why))
        finally:
            for mark in marks:
                os.close(mark)


def ask_marks(action, target):
    """The mark of the last declined question for one name, the marks of the ceiling for that name,
    and the marks of the ceiling for all names.

    A name has no dot, so the mark of a name and the mark of a different name never share a file name.
    """
    folder_ = state_dir()
    return (folder_ / ("ask.%s.%s" % (action, target)),
            [folder_ / ("declined.%s.%s.%d" % (action, target, i)) for i in range(ASK_CEILING)],
            [folder_ / ("declined.%d" % i) for i in range(ASK_CEILING_ALL)])


def mark_time(path, now):
    """The time of a mark. 0 when no mark is there, and for a time in the future. A link is an error."""
    try:
        info = os.lstat(str(path))
    except FileNotFoundError:
        return 0
    except OSError as why:
        raise no_state(path, why)
    if not stat.S_ISREG(info.st_mode):
        raise NoState("the state file %s is a link or not a regular file. Remove it" % path)
    return info.st_mtime if info.st_mtime <= now else 0


def question_free(action, target):
    """Raises Refused when a declined question stops a new question for this name now."""
    now = time.time()
    own, ceiling, total = ask_marks(action, target)
    # Each mark is read, so a mark that is a link is an error also when a mark before it is free.
    full = [all([now - mark_time(mark, now) < ASK_WINDOW for mark in marks]) for marks in (ceiling, total)]
    if now - mark_time(own, now) < ASK_INTERVAL:
        why = Refused("asked too soon")
        why.note = "%s/%s was not opened: its last question got Cancel or no answer. Wait %d seconds, then click again." % (
            action, target, ASK_INTERVAL)
    elif full[0]:
        why = Refused("this key was declined too often")
        why.note = "%s/%s was not opened: %d questions for this key got Cancel or no answer. Wait %d minutes, then click again." % (
            action, target, ASK_CEILING, ASK_WINDOW // 60)
    elif full[1]:
        why = Refused("too many questions were declined")
        why.note = "%s/%s was not opened: %d questions for all keys together got Cancel or no answer. Wait %d minutes, then click again." % (
            action, target, ASK_CEILING_ALL, ASK_WINDOW // 60)
    else:
        return
    why.entry = "%s/%s" % (action, target)
    raise why


def question_declined(action, target):
    """Records a question that got Cancel or no answer: the mark of the name, the oldest mark of the
    ceiling of the name, and the oldest mark of the ceiling of all names.

    The caller holds the lock of the question, so one call at a time writes these marks.
    """
    now = time.time()
    own, ceiling, total = ask_marks(action, target)
    oldest = lambda marks: min(marks, key=lambda mark: mark_time(mark, now))
    for path in (own, oldest(ceiling), oldest(total)):
        try:
            mark = open_state(path)
            try:
                os.utime(mark, (now, now))
            finally:
                os.close(mark)
        except OSError as why:
            raise no_state(path, why)


def escape_start(line, at):
    """True when line[at] is a backslash that begins an escape, not the second half of an escaped backslash."""
    run = 0
    while at - run - 1 >= 0 and line[at - run - 1] == "\\":
        run += 1
    return line[at] == "\\" and run % 2 == 0


def break_before(line, start, end):
    """The place for a break in line[start:end + 1]: end, or an earlier place when end falls inside a JSON escape.

    The escapes are the ones that quoted() writes: a backslash and one character, or \\uXXXX with four hex digits. The break
    moves back to before the escape. A backslash and a u that no four hex digits follow is plain text. It can return start
    (a width of 1 reaches that); the caller then cuts at the width.
    """
    while end > start:
        # Inside \uXXXX: the backslash is one of the 5 characters before the break.
        inside = [at for at in range(max(start + 1, end - 5), end)
                  if line[at:at + 2] == "\\u" and re.fullmatch("[0-9a-fA-F]{4}", line[at + 2:at + 6]) and escape_start(line, at)]
        if inside:
            end = min(inside)
        # Right after a lone backslash, which is the first half of a two-character escape.
        elif line[end - 1] == "\\" and escape_start(line, end - 1):
            end -= 1
        else:
            break
    return end


def broken_word(word, width):
    """The word with a line break after at most `width` characters, moved back so that it never falls inside an escape."""
    out = []
    start = 0
    while len(word) - start > width:
        end = break_before(word, start, start + width)
        if end <= start:
            # No place before the width: a hard cut, so that the loop always advances.
            end = start + width
        out.append(word[start:end])
        start = end
    out.append(word[start:])
    return "\n".join(out)


def broken_lines(message, width=ZENITY_LINE_WIDTH):
    """The text of the zenity window, with a line break after at most `width` characters of a word that is longer than `width`.

    A GTK label is as wide as its longest word, so one word of several hundred characters makes a window wider than the
    screen, with the buttons out of reach. Only a run of more than `width` characters with no space (or tab), or a run of more than
    `width` spaces, gets breaks. All other text is left to the word wrap of zenity. The breaks go in only here, after question_text has counted the command.
    No character is lost or changed, only line breaks are added. A long word continues on the next line. A break never falls
    inside an escape that quoted() wrote (\\uXXXX, \\", \\\\ and the others): it moves back to before the escape, so a line never ends in
    a lone backslash or in half of a \\u escape.
    """
    # A run of spaces longer than the width is cut together with the characters that touch it. Text before that word stays on the first line.
    pattern = "[^ \t\n]*(?: {%d,})[^ \t\n]*|[^ \t\n]{%d,}" % (width + 1, width + 1)
    return re.sub(pattern, lambda run: broken_word(run.group(0), width), message)


def zenity_words(program, message, wait, ask):
    """The command line of the zenity window: a question with the buttons OK and Cancel, or a note with one button.

    The message is the value of one --text= word, so that it never reads as an option of its own. A NUL in it raises
    ValueError at the start of the program, and dialog() answers None for that. Long runs of characters get line breaks (broken_lines).
    """
    words = [program, "--question" if ask else "--warning", "--no-markup", "--title=Board Launcher", "--text=" + broken_lines(message), "--ok-label=OK"]
    if ask:
        words += ["--cancel-label=Cancel", "--default-cancel"]
    return words + ["--timeout=%d" % (wait if ask else ZENITY_NOTE_SECONDS)]


def dialog(message, ask):
    """Shows a message window, or asks a question with the buttons OK and Cancel.

    Returns ANSWER_OK for OK, ANSWER_TIMEOUT for the end of the wait, and None when no window can show.
    Each other result is ANSWER_CANCEL: Cancel, a closed window, and an error of the program that
    shows the window.
    """
    env = dict(os.environ)
    wait = ask_seconds(message)
    if is_wsl():
        powershell = powershell_path()
        if not powershell:
            return None
        argv = [powershell, "-NoProfile", "-NonInteractive", "-Command", ASK_POWERSHELL % wait if ask else NOTE_POWERSHELL]
        # The text goes through the environment, so that no quoting rule of PowerShell applies to it.
        env["BOARD_LAUNCHER_NOTE"] = message
        env["WSLENV"] = ":".join(filter(None, [env.get("WSLENV"), "BOARD_LAUNCHER_NOTE"]))
    elif sys.platform == "darwin":
        argv = [OSASCRIPT, "-e", ASK_SCRIPT % wait if ask else NOTE_SCRIPT, message]
    elif is_plain_linux():
        program = zenity_path()
        # A window needs a graphical session. Without one, zenity could only fail.
        if not program or not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
            return None
        argv = zenity_words(program, message, wait, ask)
        # zenity takes its exit statuses from its environment, and the answer is read from the status.
        for name in ZENITY_STATUS_VARIABLES:
            env.pop(name, None)
    else:
        return None
    try:
        # The helper waits, because its end can take the window with it.
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              env=env, timeout=wait + 30, cwd="/mnt/c" if is_wsl() and os.path.isdir("/mnt/c") else None)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if is_wsl():
        status = done.returncode
        return ANSWER_OK if status == ASK_OK else ANSWER_TIMEOUT if status == ASK_TIMEOUT else ANSWER_CANCEL
    if is_plain_linux():
        status = done.returncode
        return ANSWER_OK if status == ZENITY_OK else ANSWER_TIMEOUT if status == ZENITY_TIMEOUT else ANSWER_CANCEL
    printed = done.stdout.strip()
    return ANSWER_OK if printed == b"OK" else ANSWER_TIMEOUT if printed == b"TIMEOUT" else ANSWER_CANCEL


def quoted(word):
    """One word as a JSON string: quotes around it, a backslash before each quote and backslash, and an escape for each
    control character and for each character outside ASCII. So no word hides a space, a line break, a bidirectional
    override, a zero-width character or a look-alike letter, and each word ends at its closing quote."""
    return json.dumps(word)


def question_text(cfg, action, target):
    """The text of the question window, built from run_words, the same words that the launch and the approval use.

    Raises Failed when the command is longer than SHOWN_LIMIT characters: a window that hides the end of a
    command is no basis for a yes, so such an entry does not open.
    """
    def listed(words):
        return "[%s]" % ", ".join(quoted(w) for w in words)

    argv, cwd = run_words(cfg, action, target)
    lines = []
    if action == "ide":
        lines.append("It starts this program at once, with no terminal tab. Each word is a JSON string:\n" + listed(argv))
    else:
        # A custom terminal runs before the tab. It is the one list that launch_command puts in front of the helper call.
        if custom_terminal(cfg):
            lines.append("First it starts this terminal program, which then runs the helper in a new tab. Each word is a JSON string:\n"
                         + listed(custom_terminal(cfg)))
        if argv:
            lines.append("The tab runs this command through your login shell. Each word is a JSON string:\n" + listed(argv))
        else:
            lines.append("The tab opens your login shell.")
        # A wt_path of the configuration decides which program starts, so it shows. A path from the install file or PATH is not in the configuration.
        if cfg["terminal"] == "windows-terminal" and cfg["wt_path"]:
            lines.append("Windows Terminal program: %s" % quoted(wt_program(cfg)))
        if cfg["terminal"] == "windows-terminal" and cfg["wsl_distro"]:
            lines.append("WSL distribution: %s" % quoted(cfg["wsl_distro"]))
    if cwd:
        lines.append("Folder: %s" % quoted(cwd))
    what = "\n".join(lines)
    if len(what) > SHOWN_LIMIT:
        raise Failed("the command of %s/%s is longer than %d characters, so the confirm window cannot show all of it and the entry does not open. Shorten the entry" % (
            action, target, SHOWN_LIMIT))
    return "A link asks to open %s/%s on this computer.\nThe sender of the link is not known.\n%s\nOpen it?" % (action, target, what)


def confirmed(action, target, message, slots=lambda: None):
    """Asks the operator before a launch of an entry. One question at a time. `message` is the text of question_text.

    Returns the answer of dialog(): ANSWER_OK, ANSWER_CANCEL or ANSWER_TIMEOUT. An answer that is not OK takes the question slot of the name and one slot of each ceiling.
    `slots` takes the launch slots. It runs with the lock of the question held, so a request
    that finds a question open is refused before it takes a launch slot.
    """
    path = state_ready() / "asking"
    try:
        asking = os.fdopen(open_state(path), "w")
    except OSError as why:
        raise no_state(path, why)
    with asking:
        try:
            fcntl.flock(asking, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            # A different call holds the question.
            why = Refused("a question is open")
            why.note = "%s/%s was not opened: a question of the launcher is open. Answer it, then click again." % (action, target)
            why.entry = "%s/%s" % (action, target)
            raise why
        # A second look with the lock held: the question before this one can have ended a moment ago.
        question_free(action, target)
        slots()
        reply = dialog(message, True)
        if reply in DECLINED:
            question_declined(action, target)
    if reply is None:
        raise Failed("could not ask for confirmation")
    return reply


def plain(value, limit=LINE_LIMIT):
    """Text for the log and for a window: no control character and a maximum length."""
    return "".join(c if c.isprintable() else "?" for c in str(value))[:limit]


def log(line):
    """Writes one line to the log. A state folder or a log that cannot be used stops no request here."""
    try:
        write_log(state_ready(), line)
    except Failed:
        pass


def log_ready():
    """Raises NoState when the state folder cannot be used, or when the log is a link or not a regular file."""
    path = state_ready() / "log"
    try:
        os.close(open_state(path, os.O_WRONLY | os.O_APPEND))
    except OSError as why:
        raise no_state(path, why)


def state_files_ready(action, target):
    """Raises NoState when a state file that a launch of this name opens is a link or not a regular file.

    A dry run calls it in place of the slots. It looks at each file and writes nothing.
    """
    own, ceiling, total = ask_marks(action, target)
    names = [own.name] + [mark.name for mark in ceiling + total] + ["asking", "lock", "last.%s.%s" % (action, target), "last"]
    for name in names:
        mark_time(state_dir() / name, 0)


def write_log(folder_, line, strict=False):
    """Appends one line to the log, and rotates the log when it is larger than LOG_LIMIT.

    A write that fails is the error NoState with the path of the log when `strict` is true. Otherwise
    it is ignored, because a line about a refusal or an error stops nothing. A line is written with
    one call, and a short write counts as a failure.
    """
    path = folder_ / "log"
    try:
        fd = open_state(path, os.O_WRONLY | os.O_APPEND)
        # The size comes from the descriptor of the regular file, so a link is never measured and never moved.
        if os.fstat(fd).st_size > LOG_LIMIT:
            os.close(fd)
            os.replace(str(path), str(path.with_name("log.1")))
            fd = open_state(path, os.O_WRONLY | os.O_APPEND)
        try:
            data = ("%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S%z"), plain(line))).encode("utf-8")
            if os.write(fd, data) != len(data):
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        finally:
            os.close(fd)
    except OSError as why:
        if strict:
            raise NoState("the log %s cannot be written: %s. Nothing was started" % (path, why.strerror or why))


def record(line):
    """Writes the record of a launch, and raises NoState with the path of the log when that fails.

    It comes before the program starts, so a launch that the log cannot hold never starts. The write is
    the proof: a test of the log before the write could pass, and the write could still fail.
    """
    write_log(state_ready(), line, strict=True)


def note_slot():
    """A failure shows a message window, because the page that holds the link gets no result.
    At most one window in NOTE_INTERVAL seconds, so that a page cannot fill the screen.
    No window shows when the state folder cannot hold the mark of that limit."""
    try:
        return "shown" if take_slots(("note", NOTE_INTERVAL)) else "limited"
    except Failed:
        return "limited"


def notify(message):
    if os.environ.get("BOARD_LAUNCHER_DRY_RUN") != "1":
        dialog(message, False)


def start(argv):
    if os.environ.get("BOARD_LAUNCHER_DRY_RUN") == "1":
        return
    try:
        child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
    except (OSError, ValueError):
        raise Failed("could not start %s" % os.path.basename(argv[0]))
    try:
        # A terminal program hands the tab to its running window and ends at once.
        if child.wait(timeout=3) != 0:
            raise Failed("%s ended with status %d" % (os.path.basename(argv[0]), child.returncode))
    except subprocess.TimeoutExpired:
        pass


def from_url(args):
    if len(args) != 1 or len(args[0]) > MAX_URL:
        raise Refused("bad url")
    match = URL_RE.fullmatch(args[0])
    if match is None:
        raise Refused("bad url")
    action, target = match.group(1), match.group(2)
    dry = os.environ.get("BOARD_LAUNCHER_DRY_RUN") == "1"
    # A window shows the two names only after the lookup found them in the configuration.
    # Before that point the caller chose them, so the window has a fixed text.
    try:
        cfg = load_config()
    except Failed as why:
        why.note = "A link asked for a key, but the configuration has an error.\n%s" % plain(why)
        raise
    try:
        argv = launch_command(cfg, action, target)
    except Refused as why:
        why.note = "A link asked for a key that is not in your configuration."
        why.entry = "%s/%s" % (action, target)
        raise
    except Failed as why:
        why.note = "Could not open %s/%s.\n%s" % (action, target, plain(why))
        raise
    # Only a request for a listed name takes a launch slot. A request for other names cannot use one up.
    # Each listed name has its own slot, and one more slot limits all names together.
    # Every entry asks, so a system with no window opens none. Such a request takes no slot, and a dry run reports the same error.
    if not has_window():
        raise Failed("no confirm window is possible on this system, so no entry can open here. Use Linux, Windows with WSL or macOS")
    try:
        # The window text comes from the words that run. An entry that the window cannot show in full does not open.
        message = question_text(cfg, action, target)
    except Failed as why:
        why.note = "Could not open %s/%s.\n%s" % (action, target, plain(why, 400))
        raise
    try:
        # A launch that the log cannot record does not start, and a dry run reports the same error.
        log_ready()
        if dry:
            state_files_ready(action, target)
    except NoState as why:
        why.note = "Could not open %s/%s.\n%s" % (action, target, plain(why))
        raise
    if dry:
        # A dry run starts nothing. It takes no slot, writes no mark, asks no question and is never too fast.
        # It reports each error of the configuration and of the state files that a launch finds before it asks or starts.
        # It writes its record like a launch does, so a log that cannot be written fails the same way.
        try:
            record("dry-run %s/%s" % (action, target))
        except NoState as why:
            why.note = "Could not open %s/%s.\n%s" % (action, target, plain(why))
            raise
        return action, target, argv, message
    def slots():
        if not take_slots(("last.%s.%s" % (action, target), NAME_INTERVAL), ("last", MIN_INTERVAL)):
            why = Refused("too fast")
            why.note = "%s/%s was not opened: it came too soon after a launch. Wait %d seconds, then click again." % (action, target, NAME_INTERVAL)
            why.entry = "%s/%s" % (action, target)
            raise why

    try:
        # A name whose question is stopped, and a request that finds a question open, take no
        # launch slot, so they cannot hold the slot of all names.
        question_free(action, target)
        reply = confirmed(action, target, message, slots)
        declined = reply != ANSWER_OK
    except NoState as why:
        why.note = "Could not open %s/%s.\n%s" % (action, target, plain(why))
        raise
    if declined:
        why = Refused("not confirmed")
        why.detail = declined_text(reply, message)
        why.entry = "%s/%s" % (action, target)
        raise why
    try:
        record("ok %s/%s" % (action, target))
        start(argv)
    except Failed as why:
        why.note = "Could not open %s/%s.\n%s" % (action, target, plain(why))
        raise
    return action, target, argv, message


def run_in_tab(args):
    """Runs a tab entry that the call of the URL approved. A call without that approval, or with another one, starts nothing.

    A person who types --run has no approval: the question window comes only before the first call.
    """
    if len(args) != 3 or APPROVAL_RE.fullmatch(args[2]) is None:
        raise Failed("this call has no valid approval of an entry. A link asks the question and passes it, so click the link")
    cfg = load_config()
    argv, cwd = tab_command(cfg, args[0], args[1])
    if not hmac.compare_digest(approval(cfg, args[0], args[1]), args[2]):
        raise Failed("the entry %s/%s or its configuration changed after you approved it, so nothing started. Click the link again" % (args[0], args[1]))
    # No command: the tab is a plain login shell in the folder.
    argv = [login_shell(), "-lc", TAB_SHELL, "sh"] + argv if argv else [login_shell(), "-l"]
    dry = os.environ.get("BOARD_LAUNCHER_DRY_RUN") == "1"
    if cwd:
        try:
            # A dry run looks at the folder and stays where it is.
            if dry and not os.path.isdir(cwd):
                raise NotADirectoryError(cwd)
            if not dry:
                os.chdir(cwd)
        except OSError:
            raise Failed("the folder %s does not exist. Edit the entry %s/%s in %s" % (cwd, args[0], args[1], config_path()))
    if dry:
        return argv, cwd
    try:
        os.execvp(argv[0], argv)
    except ValueError:
        raise Failed("could not start %s" % os.path.basename(argv[0]))


def last_line():
    """The last line of the log for --report. The read takes the last LOG_TAIL bytes of a regular file only."""
    try:
        fd = open_state(state_dir() / "log", os.O_RDONLY, create=False)
    except FileNotFoundError:
        return "no launch yet"
    except OSError:
        return "the log is a link or not a regular file"
    try:
        os.lseek(fd, max(0, os.fstat(fd).st_size - LOG_TAIL), os.SEEK_SET)
        lines = os.read(fd, LOG_TAIL).decode("utf-8", "replace").strip().splitlines()
    except OSError:
        lines = []
    finally:
        os.close(fd)
    # The log is a file on disk, so the line goes through the same filter as each other output.
    return plain(lines[-1], 200) if lines else "no launch yet"


def report():
    """One line that says what this installation can do. It is a diagnostic for the operator."""
    try:
        cfg = load_config()
        config = "ok(%s)" % ",".join("%s=%d" % (a, len(cfg[a])) for a in ACTIONS)
        terminal = cfg["terminal"] if isinstance(cfg["terminal"], str) else "custom" if cfg["terminal"] else "none"
    except Failed as why:
        config, terminal = "bad(%s)" % plain(why, 160), "?"
        folders = programs = "?"
    else:
        found = problems(cfg)
        missing = [entry for kind, entry, _ in found if kind == "folder"]
        absent = [entry for kind, entry, _ in found if kind == "program"]
        folders = "missing(%s)" % ",".join(missing) if missing else "ok"
        programs = "absent(%s)" % ",".join(absent) if absent else "ok"
    if is_wsl():
        system = "wsl"
        program = "wt=%s" % ("found" if windows_program("wt.exe", "wt_path") else "missing")
    elif sys.platform == "darwin":
        system = "macos-" + os.uname().release
        apps = ("/Applications/iTerm.app", str(Path.home() / "Applications" / "iTerm.app"))
        program = "iterm=%s handler=%s" % (
            "found" if any(os.path.isdir(a) for a in apps) else "missing",
            "found" if os.path.isdir(str(Path.home() / "Applications" / "Board Launcher.app")) else "missing")
    elif is_plain_linux():
        zenity = zenity_path()
        system = sys.platform
        program = "zenity=%s handler=%s" % (
            "found" if zenity and runnable(zenity) else "missing",
            "found" if os.path.isfile(str(Path.home() / ".local" / "share" / "applications" / "board-launcher.desktop")) else "missing")
    else:
        system, program = sys.platform, "-"
    return "board-launcher report: os=%s python=%d.%d helper=%d %s tmux=%s terminal=%s config=%s folders=%s programs=%s last=[%s]" % (
        system, sys.version_info[0], sys.version_info[1], HELPER_VERSION, program,
        "found" if shutil.which("tmux") else "absent", terminal, config, folders, programs, last_line())


def compare(path):
    """Says if this helper is as new as the board_launcher.py that the plugin ships. It only reads that file."""
    try:
        with open(path, "rb") as handle:
            found = HELPER_VERSION_RE.findall(handle.read(1 << 20))
    except OSError as why:
        print("cannot read %s: %s" % (plain(path, 200), plain(why.strerror or why, 100)))
        return 1
    if len(found) != 1:
        print("%s is not a board_launcher.py of this plugin" % plain(path, 200))
        return 1
    shipped = int(found[0])
    if shipped > HELPER_VERSION:
        print("helper is older than the plugin ships (installed %d, shipped %d): run the install script of the plugin again" % (HELPER_VERSION, shipped))
        return 1
    if shipped < HELPER_VERSION:
        print("installed helper %d is newer than the file given (%d)" % (HELPER_VERSION, shipped))
        return 0
    print("helper is current (version %d)" % HELPER_VERSION)
    return 0


def answer(state, message, **more):
    reply = dict(state=state, text=message, **more)
    print(json.dumps(reply))
    return {"ok": 0, "error": 1, "refused": 2}[state]


def main(args):
    dry = os.environ.get("BOARD_LAUNCHER_DRY_RUN") == "1"
    try:
        if args[:1] == ["--check"]:
            return check()
        if args == ["--version"]:
            print("board-launcher helper %d" % HELPER_VERSION)
            return 0
        if len(args) == 2 and args[0] == "--compare":
            return compare(args[1])
        if args[:1] == ["--report"]:
            print(report())
            return 0
        if args == ["--test-link"]:
            link = test_link(load_config())
            if link:
                print(link)
            return 0
        if args[:1] == ["--run"]:
            argv, cwd = run_in_tab(args[1:])
            return answer("ok", "dry run", argv=argv, cwd=cwd)
        action, target, argv, message = from_url(args)
        if not dry:
            return answer("ok", "started")
        # A dry run starts nothing, so it says which program of the launch this computer lacks.
        lacking = ["%s: %s" % (role, program) for role, program in absent_programs(load_config(), action != "ide")]
        return answer("ok", "started", argv=argv, question=message, **({"absent": lacking} if lacking else {}))
    except Refused as why:
        # The input is not trusted. The log keeps the two names only when they passed the name rule,
        # and the length of every other input, never its text.
        entry = getattr(why, "entry", None)
        detail = getattr(why, "detail", None)
        log("refused (%s) %s" % ("%s: %s" % (why, detail) if detail else why, entry) if entry else
            "refused (%s) %d argument(s), %d character(s)" % (why, len(args), sum(len(a) for a in args)))
        note = (DRY_NOTE if dry else note_slot()) if getattr(why, "note", None) else None
        window = "%s\nLog: %s" % (why.note, state_dir() / "log") if note else None
        code = answer("refused", str(why), **({"note": note, "window": window} if dry and note else {}))
        if note == "shown":
            notify(window)
        return code
    except Failed as why:
        log("%s %s" % ("state-error" if isinstance(why, NoState) else "error", why))
        if getattr(why, "note", None):
            note = DRY_NOTE if dry else note_slot()
            window = "%s\nLog: %s" % (why.note, state_dir() / "log")
            answer("error", str(why), **({"note": note, "window": window} if dry else {}))
            if note == "shown":
                notify(window)
            return 1
        if args[:1] == ["--run"]:
            sys.stderr.write("board-launcher: %s\n" % plain(why))
            if sys.stdin.isatty():
                sys.stdin.readline()
        return answer("error", str(why))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
