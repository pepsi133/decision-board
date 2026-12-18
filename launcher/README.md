# Board Launcher

A launch key is a link on a board that opens something on your computer at once: a terminal tab in a
folder, a tmux session, an ssh tab, an agent session (for example Claude Code) in a project folder, a project in an IDE.

The key is a plain link with a URL scheme, `board-launcher://<action>/<name>`. A small helper program
on your computer receives the URL. It looks up the action and the name in a configuration file that
you own, and it refuses everything else. The browser needs no extension.

The helper is for Windows with WSL, for macOS and for a Linux desktop. A different system can show no confirm window.
Every entry asks first, so such a system opens no entry, and `--check` says so.

The board page writes these links from the `launch` field of a card. The rules for the agent are in
`../skills/decision-board/references/launch.md`. The helper, its tests and the install scripts are
in this folder. You install the helper yourself. An agent never runs the installer.

## Platform support

- Windows with WSL and Windows Terminal: supported. The install and uninstall scripts are not yet tested by an independent run.
- macOS: the confirm window is an `osascript` dialog, and the entries `term`, `tmux`, `ssh` and `agent` open a tab in iTerm.
  An `ide` entry starts the program that `ide_command` names. The launcher is attached to no IDE of its own.
- Plain Linux (a Linux desktop that is not WSL): the confirm window is a zenity dialog, and the install script registers the scheme with a
  `.desktop` file and `xdg-mime`. There is no common command for a new tab, so the entries `term`, `tmux`, `ssh` and `agent` need the key
  `terminal` with the words of your terminal program. See "Install on Linux". Without zenity or without a graphical session, no entry opens.
  The scripts are not yet tested by an independent run on more than one desktop.

Each artifact has its own frame address, so the "Always allow" choice of the browser for one board
does not cover a different artifact. See "Chrome and the frame of a board".

## The link

The board page writes the link from the `launch` field of a card. You write no link by hand. See
`../skills/decision-board/references/launch.md` for the field. For the key `tmux/demo` the page
writes this link:

```html
<a href="board-launcher://tmux/demo" target="_blank" rel="noopener noreferrer">tmux/demo</a>
```

- The link needs `target="_blank"`. A board runs in a sandboxed frame, and a plain link to a URL
  scheme does nothing there.
- Do not remove `target="_blank"` from a key on a page that sits in a sandboxed frame. With it, the
  launch starts from the main frame of a new tab, where the sandbox gate of the frame does not
  apply. A link without it depends on the sandbox flags of the frame.
- The action is one of `term`, `tmux`, `ssh`, `agent`, `ide`. The name is yours and matches `[a-z0-9][a-z0-9-]{0,63}`:
  lower-case letters, digits and `-`, with a letter or a digit first.
- The URL has no other part, except that the helper accepts one `/` at the end. A query, a
  fragment, an encoded character or a third path part makes the helper refuse it.
- The page gets no result. If the name is not listed or the launch fails, the helper shows a small
  message window with the reason for 15 seconds, at most one window each 30 seconds. A malformed
  URL gets no window. Each result is in the log.
- The window for a name that is not listed has a fixed text. It does not show the name, because the
  caller chose that name. The log has the name.
- The page cannot find out if a helper is installed. A phone shows the same links, and a tap there
  does nothing. So the board has the switch "Show launch keys on this device", and the page stores
  your choice in the browser of that device. A computer with a mouse starts with the switch on, a
  phone with it off.

## Configuration

The file is `~/.config/board-launcher/config.json`. On Windows it is in the WSL distribution, not in
the Windows profile. The helper reads the file only when each of these rules holds:

- The file is a regular file and not a symbolic link. It belongs to you, and no other user can
  write it. Keep it at mode `600`.
- The file has a maximum of 256 KB. An entry takes about 100 bytes, so that size holds more than a
  thousand entries. The helper refuses a larger file before it parses it.
- The folder of the file belongs to you, and no other user can write it. Keep it at mode `700`.
- The file and the folder that holds it have no access control list (ACL). The mode bits do not show
  an ACL, so a file at mode `600` can still let another account write it. The helper refuses any
  ACL entry, also an entry that only denies, and the folder counts with its default ACL, which each
  new entry below it inherits. When the helper cannot read the ACL, it refuses too. The message
  names the path. `setfacl -b <path>` on Linux and `chmod -N <path>` on macOS remove the ACL.
  The helper reads the ACL like this:
  - Linux and WSL: first the extended attribute `system.nfs4_acl`, the NFSv4 ACL of a file on an NFS mount. When
    the read of it gives a value, the file is refused. Any error of that read, also an error other than "absent",
    counts as no NFSv4 ACL, and the POSIX read that follows decides. That read takes the extended attribute
    `system.posix_acl_access` of the file, and `system.posix_acl_access` and `system.posix_acl_default` of the folder.
    An absent attribute is no ACL. A filesystem with no extended attributes holds no POSIX ACL, so it is no ACL there. Any
    other error of the POSIX read refuses. The kernel stores an ACL that only repeats the mode bits as mode bits
    and keeps no attribute for it, so an attribute that exists is always an extra entry.
  - macOS: `/bin/ls -le` for the file and `/bin/ls -led` for the folder. A `+` after the mode string,
    or a numbered entry line such as ` 0: user:name allow read`, is an ACL. A file with extended
    attributes shows `@` in place of the `+`, so the entry lines decide. Output that the helper does
    not understand refuses.
- Each folder above it, up to and including your home folder, belongs to you or to root. No other
  user can write it, unless the folder is sticky. `chmod go-w <folder>` corrects a folder that the
  helper names.
- One of these folders above can be writable by its group in one case. The group is your primary
  group, and no other account is in it. The folder of the file has no such exception.
- For a file that is not below your home folder, the same rule applies to each folder up to the
  root folder.
- A configuration on a Windows mount such as `/mnt/c` is refused, and so is a WSL home folder
  there. The folders of such a mount usually show mode `777`, so as far as the helper can see,
  any account can write there.

The helper resolves the symbolic links in the folder path first, and it checks the folders of the
resolved path. It opens the file one time and takes the owner, the mode and the content from that
one open file. The same rules apply to `install.json`, the file that the Windows and the Linux install script
save beside the helper, including the rule about ACLs.

The helper does not read the ACL of the folders above the folder of the file. The rules above
already limit them to your own folders and to folders of root that no other user can write, and a
folder that others can write is sticky, so no one can rename the entries of yours. An ACL that
you or root put on such a folder is outside what the helper checks. A check there would also refuse
each Mac, because the home folder and its `Documents`, `Downloads` and `Library` folders carry the entry
`group:everyone deny delete` from the system. Keep the configuration in `~/.config/board-launcher`,
not in one of those folders.

The helper refuses a file in which an object has the same key twice, for example two entries of the same name,
and the error names the key. The last key would win otherwise, and a person who reads the file would see the first.

```json
{
  "term": {
    "home": { "cwd": "~" },
    "sample-project": { "cwd": "~", "argv": ["ls", "-l"] }
  },
  "tmux": {
    "demo": { "session": "demo", "cwd": "~" }
  },
  "ssh": {
    "lab-vm-01": { "destination": "user@lab-vm-01" }
  },
  "agents": {
    "claude": ["claude"]
  },
  "agent": {
    "sample-project": { "agent": "claude", "cwd": "~", "args": ["--continue"] }
  },
  "ide": {
    "sample-project": { "path": "~" }
  },
  "ide_command": ["pycharm"]
}
```

This is the content of `helper/config.example.json`. Each folder in the example is your home
folder, `~`, because that folder exists on every computer. Replace it with the folders of your
projects. A folder is an absolute path, or it starts with `~`.

| Key | Meaning |
|---|---|
| `term.<name>` | Opens a tab in the folder `cwd` (default `~`). With `argv`, the tab runs those words; without it, the tab is your login shell. |
| `tmux.<name>` | Attaches to the session, or creates it. `session` defaults to the name and matches `[A-Za-z0-9][A-Za-z0-9_-]{0,63}`. A dot is not allowed, because tmux reads it as a separator. `cwd` is the folder of a new session. |
| `ssh.<name>` | Runs `ssh -- <destination>` in a new tab. `port` is optional, for example `"port": 22`, and adds `-p <port>` before the `--`. |
| `agent.<name>` | Runs the words of the agent `agent`, then `args`, in the folder `cwd`, in a new tab. `agent` is a key of `agents`. |
| `ide.<name>` | Runs `ide_command` with `path` as the last word. No terminal tab. The IDE starts detached, in a session of its own (`start_new_session`), not under a terminal and not under the helper or the macOS handler application: ending either does not end the IDE. `path` is absolute: `/…`, `~/…`, `C:\…` or `\\wsl.localhost\…`. |
| `ide_command` | The words that start your IDE. Necessary for `ide`. |
| `agents` | An object. Each key is an agent name, and each value is the list of words that start that agent: the program and its fixed options, for example `"copilot": ["copilot"]` or `"claude-opus": ["claude", "--model", "opus"]`. Default `{"claude": ["claude"]}`. A key of `agents` replaces the default, so list `claude` again if you use it. The helper does not read the aliases of your shell, so write the words of an alias here. |
| `terminal` | `"windows-terminal"` (default in WSL), `"iterm"` (default on macOS), or `{"argv": [...]}` for a different terminal: the helper adds its own command after these words. Plain Linux has no default, so set `{"argv": [...]}` there (see "The terminal on Linux"). |
| `wsl_distro` | The WSL distribution for the tab. Default: the one that the helper runs in. |
| `wt_path` | The absolute path of `wt.exe`, if it is not on `PATH`. It starts with `/`, for example `/mnt/c/Tools/wt.exe`. A relative path is refused, because it would name a different file for each folder that the helper starts in. |

Every entry asks first: `term` with or without `argv`, `tmux`, `ssh`, `agent` and `ide`. No key
switches the question off, and the helper refuses an entry that has the key `confirm`, with
`true` or `false`. A tmux entry attaches to a session that already runs, for example a shell with more
rights or an agent. A plain `term` entry opens a login shell in a focused tab, so the next text that
you type goes there. An `ide` entry counts too, because an IDE that opens a folder can run code from
that folder. Any web page can open a `board-launcher://` link, and with "Always allow" in the browser
only the confirm window stands between the page and the entry. The words of `terminal.argv` run for
every tab entry (`term`, `tmux`, `ssh` and `agent`), so that setting is a command of yours, and the window lists them.

### What the confirm window shows

The window names the entry and everything that the helper starts for it, for every kind: `term` (with its
`argv`), `tmux`, `ssh`, `agent` and `ide`, on Windows, on macOS and on Linux. For example, for an `agent` entry with
the preset terminal:

```text
A link asks to open agent/sample-project on this computer.
The sender of the link is not known.
The tab runs this command through your login shell. Each word is a JSON string:
["claude", "--continue"]
Folder: "/home/user"
Open it?
```

- **One source.** The words of the entry come from `run_words`, which builds the command of the tab and the
  command that the helper starts for `ide`. A custom `terminal.argv` comes from `custom_terminal`, which
  `launch_command` also puts in front of the helper call. The text of the window is built from these functions and
  from no other code. A `term` entry with no `argv` says that the tab opens your login shell. An `ide` entry says that
  the program starts at once, with no terminal tab.
- **Custom terminal.** With `"terminal": {"argv": [...]}`, the terminal program runs on every OK, so the window lists its words
  first, under "First it starts this terminal program". The helper adds its own call (the Python program, the helper
  path, `--run`, the two names and the approval) after those words, and the window does not repeat it.
- **Windows Terminal program and distribution.** With the terminal `windows-terminal` and `wt_path` set, the window adds
  `Windows Terminal program: "<path>"`, because the configuration then decides which program starts on OK. It comes from
  `wt_program`, which `launch_command` also uses for its first word. A `wt.exe` that the install script saved or
  that `PATH` finds is not chosen by the configuration, so the window does not show it. With `wsl_distro` set, the window adds
  `WSL distribution: "<name>"`, because it decides which Linux system runs the words. The window does not show the name of a
  preset terminal: the preset runs fixed words, and the approval hash covers the terminal values. `--check` prints `terminal`,
  and `wt_path` when it is set.
- **Quoting.** Each word is a JSON string in quotes, so the end of a word is clear: a quote or a backslash inside a word shows
  with a backslash, and a space stays inside the quotes. A line break, a tab and a carriage return show as `\n`, `\t` and `\r`.
  The other control characters, DEL, a bidirectional override, a zero-width character and every character
  outside ASCII show as a `\uXXXX` escape, so a look-alike letter, for example a Cyrillic `a`, cannot pass for a
  Latin one. The window text has printable ASCII and its own line breaks only. A path with a letter such as `ł` shows with the escape.
- **Length.** The lines between "The sender of the link is not known." and "Open it?" (the terminal words, the command, the
  Windows Terminal program line, the distribution and the folder, with their sentences, after escaping) have at most 1000 characters. That leaves about 900
  characters for one plain ASCII word with a preset terminal, and less with a custom terminal; a non-ASCII character takes 6.
  A longer entry does not open, and the window never cuts it: the link shows a message that says so, and `--check`
  prints a line that starts with `too long:` (its exit status stays 0). Shorten the entry, for example with a script that has a short path.
- **Approval.** For the tab kinds, the approval hash covers the shown words, the folder and the terminal values, and the tab
  starts nothing when its own read of the configuration gives another hash. An `ide` entry has no approval hash: it
  needs none, because the same call reads the configuration once, shows the text and starts the program from the same words, with no second read.
- **Window program.** The text reaches the window as data: on macOS it is the word after the fixed script in the
  `osascript` call (`osascript -e <script> <text>`), on Windows it goes through the environment to PowerShell, and on Linux it is the
  word `--text=<text>` of the zenity call, with `--no-markup`. No quoting rule of AppleScript, PowerShell or Pango markup applies to it.
- **Dry run.** `BOARD_LAUNCHER_DRY_RUN=1` puts the text of the window in the field `question` of its reply and shows no window.
  The reply also has the field `absent` when this computer lacks the program of the confirm window (`powershell.exe` on
  Windows with WSL, `osascript` on macOS, `zenity` on Linux) or the terminal program of the entry (not for an `ide` entry). Each item reads
  `confirm window: <program>` or `terminal: <program>`. The state stays `ok`, because a dry run starts nothing.
  One case ends before the field: with `"terminal": "windows-terminal"`, no `wt_path` and no `wt.exe` that the helper finds, the dry run
  builds the command, fails there, and replies with state `error` and the text "Windows Terminal (wt.exe) was not found", without
  an `absent` field. `terminal: wt.exe` shows up in `--check` only. A `wt_path` or a custom terminal path counts as present only when it is an
  existing executable file.
- **What the shown words cannot say.** The window shows the words exactly, but files of yours can change what they do:
  the profile of your login shell (a function with the name of the program, a changed `PATH`, a `cd`),
  `~/.ssh/config` (`ProxyCommand`, `RemoteCommand`, `LocalCommand`), and `tmux new-session -A`, which joins a
  session that already runs and that does whatever it already does. Keep those files under your own control.

A command in a tab starts through your login shell, so that it finds the same `PATH` as your terminal.
The helper uses `SHELL` only when it is the full path of `bash`, `zsh`, `sh`, `dash` or `ksh` in
`/bin` or `/usr/bin`. For each other value it uses the shell of your user account with the same
rule, and then `/bin/bash`.
If the command fails, the tab stays open and shows the status.
If the command ends with status 0, the shell in the tab ends, and the terminal usually closes the tab.
So an entry with a short command, for example `ls -l`, shows no output. Use an entry that keeps running, for example an agent session or a shell, when
you want to keep the tab.

`board_launcher.py --check` prints one line for each entry, or the first error. The line shows
the words that the entry runs and its folder.
It ends with status 1 for a broken configuration or a file that is not safe, and with status 0
for each other result. For the example
configuration of a user with the home folder `/home/user`, on Windows with WSL:

```text
term/home  runs: your login shell  folder: /home/user
term/sample-project  runs: ["ls", "-l"]  folder: /home/user
tmux/demo  runs: ["tmux", "new-session", "-A", "-s", "demo"]  folder: /home/user
ssh/lab-vm-01  runs: ["ssh", "--", "user@lab-vm-01"]  folder: -
agent/sample-project  runs: ["claude", "--continue"]  folder: /home/user
ide/sample-project  runs: ["pycharm", "/home/user"]  folder: -
terminal: windows-terminal
```

Read these lines after each change of the configuration. The words are in the form of JSON, so
no character in a word can hide.
With `"confirm": false` in the `agent` entry of the example, the check prints the error of the
configuration, and no link opens:

```text
configuration error: agent.sample-project: "confirm" is not a key any more. Every entry asks first, and "confirm": false is refused for every kind of entry: a tmux entry attaches to a session that already runs, a plain shell opens in a focused tab, and any web page can open a board-launcher:// link. Remove "confirm" from the entry
```

Then it prints one line for each entry that cannot open on this computer:

```text
missing folder: tmux/demo needs /srv/work
absent program: tmux/demo needs tmux, which is not on PATH
Edit these entries in ~/.config/board-launcher/config.json
```

It also names a program of the launch that is not an entry: the program of the confirm window and the terminal program
(the terminal program only when the configuration has an entry other than `ide`):

```text
absent program: the confirm window needs powershell.exe, which was not found
absent program: the terminal needs wt.exe, which was not found
```

On Linux it names zenity in the same way, with the full path (`/usr/bin/zenity`, or the path that the install saved). With no `terminal` in the
configuration and an entry other than `ide`, it prints one line that says which key to set:

```text
absent program: the confirm window needs /usr/bin/zenity, which was not found
no terminal: the entries term, tmux, ssh and agent cannot open until the configuration sets "terminal" to {"argv": [...]}. The README has examples
```

On a system that is not Linux, Windows with WSL or macOS, it also prints one line, because every entry
asks first and no confirm window can show there:

```text
no confirm window: this system can show none, and every entry asks first, so no entry can open here. Use Linux, Windows with WSL or macOS.
```

The error of a link on such a system says the same.

The check looks for the program on the `PATH` of the call, and it starts nothing. A program that
only your login shell finds can show as absent. For iTerm the check looks only for `osascript`, not for the iTerm application.

`board_launcher.py --report` prints one line about the installation and the last launch. Its fields
`folders=` and `programs=` hold the same entries, for example `folders=missing(tmux/demo)` and
`programs=absent(tmux/demo,ssh/lab-vm-01)`. Each field is `ok` when no entry has that problem. Each
install script prints the `--check` lines at the end.

`board_launcher.py --test-link` prints one link for a name that the configuration has. A `term`
entry comes first, and an entry that can open on this computer comes before an entry that cannot.
It prints nothing when the configuration has no entry. It starts nothing.

If the folder of an entry is missing at launch, the tab shows the entry and the path of the
configuration file to edit.
The log is `~/.local/state/board-launcher/log`. A launch needs it: the helper opens nothing when it cannot write the record.

### Environment

The helper reads these variables:

| Variable | Use |
|---|---|
| `BOARD_LAUNCHER_CONFIG` | The path of the configuration file. It wins over each other source. |
| `XDG_CONFIG_HOME` | The configuration is `$XDG_CONFIG_HOME/board-launcher/config.json` when `BOARD_LAUNCHER_CONFIG` is not set. |
| `XDG_STATE_HOME` | The state folder is `$XDG_STATE_HOME/board-launcher`. |
| `HOME` | Your home folder: the default place of both folders, the value of `~` in an entry, and the last folder of the check of the configuration. |
| `SHELL` | The shell that runs the command of a tab. See the rule above. |
| `PATH` | Where the helper finds the terminal program and the program of an entry. The program that shows the question window never comes from `PATH`. |
| `DISPLAY`, `WAYLAND_DISPLAY` | On Linux, the helper shows its windows only when one of them is set and not empty. Without one, it cannot ask, and no entry opens. |
| `BOARD_LAUNCHER_DRY_RUN` | The value `1` makes a dry run: the helper prints the command and starts nothing. |
| `WSL_DISTRO_NAME` | On Windows, the distribution for the tab when the configuration has no `wsl_distro`. |
| `WSLENV` | On Windows, the helper adds one name to it for the program that shows a window. |
| `ZENITY_OK`, `DIALOG_OK` and the same names for `CANCEL`, `ESC`, `EXTRA`, `ERROR` and `TIMEOUT` | zenity reads its exit statuses from these. The helper removes them from the environment of zenity. |

The order for the configuration path is `BOARD_LAUNCHER_CONFIG`, then
`$XDG_CONFIG_HOME/board-launcher/config.json`, then `~/.config/board-launcher/config.json`. A
variable that is empty counts as not set. The order for the state folder is
`$XDG_STATE_HOME/board-launcher`, then `~/.local/state/board-launcher`.

The install scripts run each helper call without `BOARD_LAUNCHER_CONFIG`, `XDG_CONFIG_HOME` and
`XDG_STATE_HOME`. They use `~/.config/board-launcher/config.json` and `~/.local/state/board-launcher`, and they
say so when one of these variables is set in your shell. The helper that the URL scheme starts later does not
inherit a variable of your shell. A variable that a Windows user sets and passes through `WSLENV`, or that
`launchctl setenv` sets on a Mac, does reach it, and then the helper reads another file than the one the
install checked.

When `HOME` is absent, the password database of the system gives the home folder. So a call with
an empty environment still reaches your real configuration and your real state folder. A test or
a second copy of the helper must set `HOME`, `XDG_STATE_HOME` and `BOARD_LAUNCHER_CONFIG` to stay
away from the real folders.

The state folder holds the log and the marks of the limits. The helper creates it with mode `700`.
It refuses a state folder that is a symbolic link or that belongs to a different user, and it
opens nothing then. A state folder of yours with a wider mode stays in use: the helper sets mode
`700` on it at the next launch and writes one log line about the change. Each install script sets
mode `700` on the state folder too.

### Move from claude to agent

The actions `claude` and the key `claude_command` do not exist any more. The helper refuses a
configuration that has one of them, and no link opens until you edit the file. To move:

1. Move each `claude.<name>` entry to `agent.<name>`, and add `"agent": "claude"` to it.
2. If you set `claude_command`, move its words to `agents.claude`: `"agents": {"claude": [...]}`.
   Delete `claude_command`.
3. A card on a board that has a key `claude/<name>` needs the key `agent/<name>`.
4. Delete the key `"confirm"`, with its value, from every entry of every action (`term`, `tmux`,
   `ssh`, `agent`, `ide`). The helper refuses it, `true` as well as `false`, and no link opens
   until you remove it. Every entry asks first, a plain `term` entry and a `tmux` entry too.
5. Publish the board page again, because the page has the list of actions.

The program of an agent is in your configuration and not in the link, so a page cannot choose it.
One terminal opens every tab, so there is no terminal for each agent. On macOS, a terminal other than
iTerm that you start through `{"argv": [...]}` is not tested.

## Install on Windows 11 with WSL

Run these commands inside WSL, in the folder `launcher/`. They need no administrator rights. Start
each script with `bash`, so that the file needs no executable bit.

1. See what the script changes: `bash helper/install-windows.sh --dry-run`.
2. Install: `bash helper/install-windows.sh`.
3. Edit `~/.config/board-launcher/config.json`.
4. Check it: `python3 -I ~/.local/share/board-launcher/board_launcher.py --check`.
5. Test without a browser. The script prints the command at its end, with a link for a name that
   your configuration has. With the example configuration it is
   `(cd /mnt/c && cmd.exe /c start "" "board-launcher://term/home")`. The helper asks first, as it
   does for every entry. Click OK within 30 seconds, and a Windows Terminal tab opens in your home
   folder. `board_launcher.py --test-link` prints the link again.
6. Click a launch key. Chrome asks before it opens the helper.

The script writes one registry key, `HKCU\Software\Classes\board-launcher`, with this command:

```text
"C:\Windows\System32\conhost.exe" --headless "C:\Windows\System32\wsl.exe" -d <distribution> -e /usr/bin/python3 -I <home>/.local/share/board-launcher/board_launcher.py "%1"
```

`conhost.exe --headless` starts `wsl.exe` with a console that has no window. So no console window
and no terminal tab opens when Windows starts the helper.

A security product can flag that start chain. The fallback is the plain `wsl.exe` command: the
same command without `conhost.exe --headless` in front. To register it, install with
`BOARD_LAUNCHER_PLAIN_WSL=1 bash helper/install-windows.sh`. With the plain command, a console tab
flashes on each launch. To go back, install again without the variable.

The `--headless` option is not in Microsoft's documentation. So check one launch after a Windows
update.

`-I` is the isolated mode of Python. Python then loads no module from the folder of the helper,
from `PYTHONPATH` or from your user site folder. The macOS application starts the helper the same
way, and the helper starts itself the same way inside the tab.

The install script copies the helper to `~/.local/share/board-launcher/` and saves the full paths of `wt.exe` and
`powershell.exe` beside it, because the folder of `wt.exe` is not on `PATH` when Windows starts the
helper. The install script takes `reg.exe`, `wsl.exe`, `conhost.exe`, `cmd.exe` and `powershell.exe` from
`C:\Windows\System32` first, and a program from `PATH` only as an absolute path. The helper uses a saved path
only when it is absolute. When no path was saved, the question window uses
`/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe` on Windows, `/usr/bin/osascript` on macOS and `/usr/bin/zenity` on Linux. If you have no
configuration file, it creates one from `helper/config.example.json`. Install again after the
helper changes.

The helper refuses a configuration below a folder that a different account can write. The error
names the folder, and `chmod go-w <folder>` corrects it.

`bash helper/uninstall-windows.sh` removes the registry key, the copied helper, the log and the other
state files. It keeps the configuration file.

The uninstall cannot remove the "Always allow" choice that Chrome stored. After a new install the
old choice is active again, and Chrome asks no question. To remove the choice, open "Delete
browsing data" in Chrome and delete "Cookies and other site data" for all time. That removes the
choice for every site, and it signs you out of sites.

## Install on macOS

Read `helper/install-macos.sh` before you run it. You need iTerm. tmux is necessary only for the
`tmux` action.

1. See the paths that the script uses: `bash helper/install-macos.sh --dry-run` in the folder
   `launcher/`.
2. Install: `bash helper/install-macos.sh`.
3. When the script created your configuration from the example in this run, it opens the test
   link `board-launcher://term/home`. The helper asks first, as it does for every entry: click OK
   within 30 seconds, and an iTerm tab in your home folder opens. Cancel or no answer opens
   nothing, which is also a correct result of the test.
   When your configuration was there before, the script opens no link, because the link can start
   a command of that configuration. It prints the command `open "<link>"` for you to run.
   macOS can ask one time if Board Launcher can control iTerm.
4. The script asks if an iTerm tab opened. It then prints one line that starts with
   `board-launcher report:`. That line is a diagnostic for you: the system, the Python version,
   the terminal and the state of the configuration.
5. The script then prints what each entry of your configuration runs, and one line for each entry
   that cannot open yet. Without tmux, each `tmux` entry is in those lines.

The script builds a small AppleScript application, `~/Applications/Board Launcher.app`, that
registers the scheme and passes each URL to the helper. With `"terminal": "iterm"` the helper asks
iTerm, through AppleScript, for a new tab that runs the command. macOS asks once if the application
can control iTerm. `bash helper/uninstall-macos.sh` removes the application, the helper and the
state files.

The helper refuses a configuration below a folder that a different account can write. The error
names the folder, and `chmod go-w <folder>` corrects it. On macOS your primary group is `staff`,
and each account is in it. So a folder that its group can write is refused there.

The uninstall keeps these items, and its last lines name them:

- The configuration file.
- The "Always allow" choice in Chrome. See the Windows section for how to remove it.
- The permission of Board Launcher to control iTerm. `tccutil reset AppleEvents local.board-launcher`
  removes it.

### What macOS asks for

macOS asks one time if Board Launcher can control iTerm. See the steps above.

On macOS, write `ide_command` with `open`, so that macOS starts the IDE and not the helper:

```json
"ide_command": ["open", "-na", "PyCharm", "--args"]
```

With this form, a Mac opens the IDE on the project folder and shows no macOS prompt. Replace
`PyCharm` with the name of your IDE.

With the IDE program itself in `ide_command`, a Mac can ask to let Board Launcher access the
Downloads folder. The cause is not known.

## Install on Linux

You need a Linux desktop with these programs: zenity for the confirm window, `xdg-mime` from the package `xdg-utils` for the
registration, and `/usr/bin/python3` (Python 3.8 or later). Install zenity with `sudo apt install zenity` (Debian, Ubuntu) or
`sudo dnf install zenity` (Fedora). The install script and the uninstall script refuse WSL (use the Windows section) and macOS.

Run these commands in the folder `launcher/`. Start each script with `bash`, so that the file needs no executable bit.

1. See what the script changes: `bash helper/install-linux.sh --dry-run`.
2. Install: `bash helper/install-linux.sh`.
3. Set the terminal for tab entries in `~/.config/board-launcher/config.json` (see "The terminal on Linux" below). Entries of the kind `ide` need no terminal.
4. Check it: `python3 -I ~/.local/share/board-launcher/board_launcher.py --check`.
5. Test without a browser. The script opens no link, because a link can start a command of your configuration. It prints the command,
   for example `xdg-open "board-launcher://term/home"`. The helper asks first, as it does for every entry. Click OK within 30 seconds.
   `board_launcher.py --test-link` prints the link again.
6. Click a launch key. The browser asks before it opens the helper.

The script changes these places, and nothing else:

- `~/.local/share/board-launcher/board_launcher.py`, the copy of the helper, and `install.json` beside it. The file `install.json`
  holds the full path of zenity. The state folder `~/.local/state/board-launcher` gets mode `700`.
- `~/.local/share/applications/board-launcher.desktop`, the launcher file. It has `Type=Application`, `NoDisplay=true`,
  `Terminal=false`, `MimeType=x-scheme-handler/board-launcher;` and one `Exec` line:
  `/usr/bin/python3 -I <home>/.local/share/board-launcher/board_launcher.py %u`. No word in that line has a quote or an escape,
  because `xdg-open` without a desktop environment (xdg-utils 1.2.1, generic mode) reads quotes as part of the word. So the script
  refuses a home folder with a space, a quote, a backslash, `$`, `%`, a backtick or another character that the Desktop Entry
  specification reserves, and says so before it changes anything. Only letters, digits and `_ . / + @ -` are accepted. A colon is
  refused too, because xdg-utils splits its lists of folders on it.
  `%u` is the URL, one word.
- The handler: `xdg-mime default board-launcher.desktop x-scheme-handler/board-launcher`, and `update-desktop-database` for the folder
  `~/.local/share/applications` when that program is present. The script ends with an error when `xdg-mime query default` does not
  name `board-launcher.desktop` afterwards, for example because another program holds the scheme.
- `~/.config/board-launcher/config.json`, from `helper/config.example.json`, only when you have none.

Like the other install scripts, this one ignores `BOARD_LAUNCHER_CONFIG`, `XDG_CONFIG_HOME` and `XDG_STATE_HOME` for its own paths,
and it ignores `XDG_DATA_HOME`, and it says so when one of them is set. The last line it prints is `installed helper version N`.

The install script takes zenity from `/usr/bin/zenity` first. A zenity from `PATH` counts only as an absolute path. The helper never
looks for zenity on `PATH`: it uses the path that the install saved, else `/usr/bin/zenity`.

`bash helper/uninstall-linux.sh` removes the launcher file, the copied helper, `install.json`, the log and the other state files. It
removes the line `x-scheme-handler/board-launcher=board-launcher.desktop;` from `~/.config/mimeapps.list` (and from the same file in
`XDG_CONFIG_HOME`, when set, and in `~/.local/share/applications`) only when the line names the launcher file and nothing else. A line
for another program stays. It rewrites the list in a temporary file in the same folder and then renames it over the original, so a
failed write leaves the list as it was. A list that is a symbolic link is not changed, and the script says so when the link holds
the line. The script names each item that it really removed, and says "No ..." for an item that was not there. It keeps your
configuration file. The browser keeps its "Always allow" choice: see the Windows section for Chrome.
In Firefox the choice is in Settings, General, Applications.

### The terminal on Linux

Linux has no command that opens a new tab in every terminal. So the helper has no default terminal on Linux, and the tab entries (`term`,
`tmux`, `ssh` and `agent`) need the key `terminal` with the words of your terminal program. The helper puts its own call after those words,
and the confirm window lists them. Without `terminal`, such an entry does not open: the link shows a message that names the key, and
`--check` prints a line that starts with `no terminal:`.

```json
"terminal": { "argv": ["xfce4-terminal", "--tab", "-x"] }
```

```json
"terminal": { "argv": ["gnome-terminal", "--tab", "--"] }
```

`xfce4-terminal -x` and `gnome-terminal --` run the rest of the command line inside the new tab. Use the options of your own terminal in the
same way: the last word must make the terminal run what follows as a command.

### What the window is on Linux

The confirm window is a zenity question with the same text as on the other systems. Its buttons are Cancel and OK, and Cancel is the default
button, so Enter and Space refuse. It closes after the same wait as the other windows (30 seconds, up to 120 for a long text) and then opens
nothing. The helper reads the exit status of zenity: 0 is OK, 5 is the end of the wait, and each other status is Cancel, for example a click on
Cancel, the Escape key, a closed window or an error of zenity. A message window (the reason for a failure) is a zenity warning with one OK
button that closes after 15 seconds.

The helper starts zenity with these words (the path is the saved one, or `/usr/bin/zenity`), with the text as one word:

```text
zenity --question --no-markup --title=Board Launcher --text=<text> --ok-label=OK --cancel-label=Cancel --default-cancel --timeout=<seconds>
```

`--no-markup` is necessary. zenity reads the text of a message window as Pango markup, and it also unescapes the text: it runs `g_strcompress`,
which turns `\\` into `\` and drops the backslash of `\u202e`. The window text has JSON quotes with backslashes and may have characters
such as `&`, `<` and `>`, so without `--no-markup` the window could show other words than the entry runs. In the source of zenity
(`src/msg.c`, versions 3.28 to 4.2.2), a message window with `--no-markup` sets the text with `gtk_label_set_text` and no unescaping, and a
window without it sets `g_strcompress (text)` with `gtk_label_set_markup`. The text is one word `--text=<text>`, so it never reads as an
option, and it does not come through the input of zenity.

zenity takes its exit statuses from the environment (`ZENITY_OK`, `ZENITY_CANCEL`, `ZENITY_ESC`, `ZENITY_EXTRA`, `ZENITY_ERROR`,
`ZENITY_TIMEOUT` and the same names with `DIALOG_`), so `ZENITY_TIMEOUT=0` would turn the end of the wait into a yes. The helper starts
zenity without these variables.

The window needs a graphical session: `DISPLAY` or `WAYLAND_DISPLAY` must be set in the environment of the helper. A desktop sets them
for the programs that it starts. Without zenity or without a session, the helper cannot ask, and the entry does not open: the reply is
"could not ask for confirmation". `board_launcher.py --check` prints a note when neither variable is set in your shell. The link of a
desktop has the environment of the desktop, so the note can be harmless, but over ssh no entry can open.

A word of more than 80 characters, that is a run with no space and no tab, gets a line break after at most 80 characters, so that
a very long word cannot make the window wider than the screen. A run of more than 80 spaces is broken the same way. The rest of the
text is left to the word wrap of zenity. A break never falls inside an escape such as `\u202e` or `\"`: it moves back to before the
escape. The limit of 1000 characters counts the command before the breaks.

## Security

The list in your configuration limits what opens. It does not limit who asks.

- Any program on your computer can open a `board-launcher://` URL and so open each listed name.
- Any web page can ask Chrome to open one. Chrome asks you the first time for each origin.
- After you tick "Always allow" for a board, every page on that origin can open each listed name,
  at any time and without a question. That includes each card that an agent writes. It is expected
  to include each later version of the board. It does not include a different artifact.

So list a name only if it is safe that a stranger opens it at a bad moment. `--check` shows what
each name runs.

The helper asks you in a window before it opens an entry: each `term`, `tmux`, `ssh`, `agent` and
`ide` entry. The window shows `action/name`. The helper
opens nothing unless you click OK in time. If the window cannot show, the helper opens
nothing and writes the error to the log.

The answer time depends on the length of the text in the window: it is 30 seconds for a text of up to 400 characters, and 10
seconds more for each further 100 characters that the text has started, at most 120 seconds. A short entry keeps
30 seconds. A text at the limit of the window (see "Length" above) waits about 100 seconds. One function computes the
time, and the Windows window, the macOS window and the Linux window use it. The end of the wait counts as Cancel.

A `tmux` entry attaches to a session that already runs, and a plain `term` entry opens a login
shell, so both ask, like every other entry. The helper does not accept the key `confirm` in any entry.

The window has the buttons OK and Cancel, and Cancel is the default button. No letter key answers
it. Enter, Space, Escape, a closed window and the end of the wait all open nothing.
The window names the entry and says that the sender of the link is not known. A URL scheme carries
no identity of the caller, so the helper cannot name one, and the log holds only what the helper
knows: the entry and the answer.
The log tells the answers apart. A Cancel, a closed window or an error of the window program gives
`refused (not confirmed: cancelled) <action>/<name>`. The end of the wait gives
`refused (not confirmed: no answer in <n> s) <action>/<name>`, with the seconds of that window. A system that can show no window
gives `error could not ask for confirmation`. The reply to the caller says `not confirmed` in both
refused cases.
On Windows, the helper shows this window and each message window without a console window and
without a terminal tab.

The text of a card comes from an agent, and that text can be hostile. Against a hostile caller the
helper does this:

- It accepts one argument that matches `board-launcher://<action>/<name>` as a whole, with a
  maximum of 128 characters.
- The action and the name are keys for a lookup in your configuration. Only values from the
  configuration become part of a command. A name that is not listed is refused.
- It starts programs with a list of words, never through a shell line made from input. The tab
  starts the helper a second time with the two names, so the real command never passes through the
  command line of the terminal program.
- The Windows command starts the helper through `wsl.exe -e`, which runs the program directly with
  the URL as one argument. A launcher that passes the URL through a shell (`wslg.exe`, `wsl.exe`
  without `-e`, `bash -c`) must never replace it, because a shell can run text from the URL as a
  command.
- It starts a maximum of one program each second, and the same name a maximum of one time each
  5 seconds. Each launch of a listed name also takes the shared slot of 1 second.
- So a caller that repeats one listed name cannot hold the launch slot of a different name for more
  than that 1 second. This limit is about launch slots only. The question ceilings below are
  different limits. A caller that rotates through many listed names can delay your click. Each such
  launch opens a visible tab or asks you first.
- It shows a maximum of one message window each 30 seconds.
- A request for a name that is not listed, and a malformed request, take no launch slot.
- It asks before it opens an entry. A configuration cannot switch that question off for any entry.
- It asks one confirmation question at a time. It refuses a request that comes while a question is
  open, with the log state `refused (a question is open)`. That request takes no launch slot.
- After a question gets Cancel or no answer, it asks no new question for that name for 30 seconds.
- After 3 such questions for one name in 5 minutes, it asks no new question for that name. The log
  state is `refused (this key was declined too often)`. A different name still gets its question.
- After 6 such questions for all names together in 5 minutes, it asks no new question for any
  name. The log state is `refused (too many questions were declined)`.
- Each ceiling is a denial that a caller can trigger. A caller that repeats one listed name stops
  that name only. A caller that rotates through the listed names and raises 6 questions that get
  no answer stops each entry for 5 minutes. The design prefers this denial to a stream of windows that has no limit.
- An OK answer takes no question slot. So a caller can raise one question after the other while you
  accept each one. Each OK opens only an entry that your configuration lists.
- It writes its log and its other state files only as regular files, never through a symbolic link.
- It opens nothing when it cannot write the log. The helper writes the record of a launch
  (`ok <action>/<name>`) after your OK and before it starts the program, so a launch that the log
  cannot hold never starts. When that write fails, for example on a full disk, the reply and the
  window name the log, and nothing starts. A failed start adds an `error` line after the record.
  The helper keeps the size limit of the log (256 KB) and moves a larger log to `log.1` first. A
  log that is a symbolic link is the state error `the state file … is a link or not a regular file`.
  `--check` says when the log cannot be opened for writing, when its folder cannot be written and
  when the disk has no free space. It writes nothing for that.
- `--report` reads the last 4 KB of the log, and only when the log is a regular file.
- It reads the configuration through one open file, below folders that only you or root can
  change. See "Configuration" for the rules.
- A window shows a name only after the helper found it in your configuration.
- The log keeps the length of a malformed input, not its text. It keeps a name only when the name
  matches the name rule. A log line has no control character and a maximum of 300 characters.

A caller can choose which listed target opens and when. It cannot add a target, a host, a folder or
a command.

A secret in the URL adds little. Every reader of the board, and every agent that writes a card, sees
the links.

Chrome gives a second barrier: it asks before a page opens an external program, and it remembers
"Always allow" for each origin separately. A different site must get its own approval.

On Windows, the URL goes into a command line, and a caller other than Chrome can put quotes in it
to add arguments
([Microsoft's warning](https://learn.microsoft.com/en-us/previous-versions/windows/internet-explorer/ie-developer/platform-apis/aa767914(v=vs.85))).
On Windows, `%NAME%` in a link is replaced by the value of that environment variable before the
helper reads the link, and a value with a space adds arguments too.
The helper refuses every call with a link that has more than one argument. An added argument comes after the
URL, so an option is never the first argument. `--run` takes two names and an approval, and it looks
both names up in your configuration. `--check`, `--report`, `--test-link`, `--version` and `--compare` start nothing. `--compare` reads one file that the operator names (at most 1 MiB) and only matches text in it: it never runs that file.

The terminal tab runs the helper a second time, and that call reads the configuration again. To make
sure that it runs the entry that you confirmed, the first call passes an approval as the third word
of `--run`: `sha256:` and 64 hex digits, a hash of the command words that the entry resolves to, its
folder, the entry, the agent that it pulls in, the terminal values (`terminal`, `wsl_distro`,
`wt_path`) and the resolved path of the configuration file. The second call computes the hash from
its own read of the configuration and starts nothing when it differs, when the word is missing, or
when it is not in that form. The tab then shows the error, and you click the link again. A change to
an entry that the link does not use does not matter.

A call of `--run` that you type has no approval, so it is refused. There is no manual form: the
question window comes before the first call only, and a form that skips it would be a way past the
window. A terminal that you already have needs no helper to run a command, and a link opens the
entry.

### Known limits

- `--check` and a dry run look up a terminal program on the `PATH` of the shell they run in. The link handler can have a different
  `PATH`, so write an absolute path as the first word of `terminal.argv`.
- A URL scheme carries no identity of the caller. The helper cannot find out which page or program
  asked. So each program that shows links can ask the helper for a listed name.
- After you tick "Always allow" for a board, each page on the address of that board can open a
  listed name without a question from Chrome. A program on your computer can do that at any time.
- The protection is the list that you own, and the confirm window. Read `--check` after each change.
- The confirm window shows the words that run. A login shell profile, `~/.ssh/config` and `tmux -A` (it joins an existing session) can change what those words do. See "What the confirm window shows".
- Each question ceiling is a denial that a caller can trigger. See the list above.
- On Windows, `%NAME%` in a link is replaced by the value of that environment variable before the
  helper reads the link. So the helper can see and log text from the environment in place of the
  text of the link. The name rule still decides, and a name that is not in the configuration
  opens nothing.
- A launch opens a tab that takes the focus. Text that you type at that moment can go to that tab.
  The helper cannot prevent this.
- An `ssh`, `agent` or `ide` entry starts a program of your own configuration. The helper checks
  the form of each value. It cannot check what that program does.
- The approval is a hash and not a secret. It proves that the second call reads the same entry as
  the first one. It does not prove that you clicked OK: a program that runs as you can compute it
  and call `--run`, as it could call `--run` before the approval existed. The window stops a link,
  not a program that already runs commands as you. The approval does not cover `SHELL`, which each
  call reads from its own environment.
- Another local application can register the same URL scheme. The operating system then sends
  the link, with the action and the entry name, to whichever handler it picks, and that program
  can ignore the helper, log the names, or answer in its own way. The helper cannot see this and
  cannot stop it. The link carries no secret and no command, but that program learns the action
  and the entry name of each link. On Windows the scheme is the key
  `HKEY_CURRENT_USER\Software\Classes\board-launcher`, and any program that runs as you can write
  it. On macOS any application bundle can declare the scheme in its `Info.plist`. On Linux any `.desktop` file can name
  `x-scheme-handler/board-launcher` in `MimeType`, and any program that runs as you can write the file `~/.config/mimeapps.list`
  that holds your choice. `xdg-mime query default x-scheme-handler/board-launcher` names the handler.
- The macOS application is signed ad hoc (`codesign --sign -`): the signature has no publisher
  identity and no certificate chain. It makes the bundle a valid code object that the system opens,
  and it proves nothing about who built it. The system has no publisher to compare, so it cannot
  tell this application from another bundle that names itself `Board Launcher` and declares the same
  scheme (its identifier `local.board-launcher` is a name that anyone can use), and no identity of a
  developer is checked when the bundle changes. The application is an AppleScript handler that
  starts `board_launcher.py`, and the trust of the helper rests on your configuration and your OK, not on
  the signature. The install script builds the application on your computer, and it is not
  notarized.
- To list the handlers of the scheme on macOS, dump the database of Launch Services and read the
  records that bind `board-launcher:`:

  ```bash
  /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -dump \
    | grep -E '^path:|board-launcher:'
  ```

  A `board-launcher:` line belongs to the `path:` line above it, the application that claims the
  scheme. Yours is
  `~/Applications/Board Launcher.app`. Any other path is a different handler, and
  `lsregister -u <path>` removes its registration. The command needs no administrator rights.
- Each user account on a computer needs its own install and its own configuration.
- The ACL check reads the NFSv4 attribute `system.nfs4_acl` and the POSIX ACL attributes on Linux, and the ACL of `ls -le` on macOS.
  It does not read an ACL that a Windows mount keeps. It checks the file and
  its own folder only, and it reads the ACL by the path on macOS, so it relies on the folder rules
  for the time between the read and the use.
- The exception for a folder that your own group can write trusts the local account list: the
  group database and the password database of the computer. The helper cannot see an account
  that those databases do not list. A directory service often does not list all accounts there.
  So a group that several accounts share can look private on such a computer.
- The check of the folders stops at your home folder. The helper does not check the folders above
  the home folder. It trusts the administrator of the computer for them.
- The helper does not check the folders above the state folder. A user who can write one of them
  can put a different folder in the place of the state folder. The helper then refuses a folder
  that is a symbolic link or that belongs to a different user.
- The helper trusts its environment. A program that sets `HOME`, `BOARD_LAUNCHER_CONFIG` or
  `XDG_CONFIG_HOME` for the helper chooses the configuration. Such a program can already start
  commands as you.

## Chrome and the frame of a board

- A board runs at `https://<artifact id>.frame.claudeusercontent.com`, in a frame inside `claude.ai`.
- `<artifact id>` is the id of the artifact itself, so each artifact has its own frame address.
- Chrome stores "Always allow" for the origin of the frame, not for `claude.ai`
  ([source](https://chromium.googlesource.com/chromium/src/+/HEAD/chrome/browser/external_protocol/external_protocol_handler.cc)).
  Chrome usually offers that choice on a board page.
- So "Always allow" that Chrome stores for one board does not cover a different artifact. Each
  board gets its own question.
- The address carries the artifact id and not the page version. So the stored choice stays when a
  new version of the page is published.
- A different account that views a shared artifact can get a different address. Chrome then asks
  that account its own question.
- After the program starts, Chrome closes the empty tab that the click opened, unless it is the
  only tab. If you cancel the question, the empty tab stays.
- The launch path of Chrome does not read the opener or the referrer, so `rel="noopener noreferrer"`
  on a key does not change a launch.
- Chrome blocks a second launch that has no new user gesture: one click, one launch. A page script
  cannot start several keys in a row.
- The Chrome policy
  [`AutoLaunchProtocolsFromOrigins`](https://chromium.googlesource.com/chromium/src/+/HEAD/components/policy/resources/templates/policy_definitions/Miscellaneous/AutoLaunchProtocolsFromOrigins.yaml)
  can remove the question for one scheme and a list of origins. A host in the list matches its
  subdomains, so `https://frame.claudeusercontent.com` matches every artifact of every author. Then
  only the list in your configuration stands between a page of a stranger and your computer. This
  setting is not recommended.

## Troubleshooting

- A click opens a blank tab and nothing else: the helper is not installed on this computer. Chrome
  shows no question when the system has no handler for the scheme.
- Chrome asks on each click and shows no "Always allow" tick box: Chrome usually offers the choice
  on a board page, and a question on each click is also normal on some setups. Chrome offers the
  tick box only for some page origins.
- Linux, a click opens nothing and the helper shows no window: the helper is not registered. `xdg-mime query default x-scheme-handler/board-launcher`
  must print `board-launcher.desktop`. If it prints another name, another program holds the scheme: run `xdg-mime default board-launcher.desktop
  x-scheme-handler/board-launcher`, or run the install script again.
- Linux, the log says "could not ask for confirmation": the helper found no zenity or no graphical session. `board_launcher.py --check` names the
  absent zenity. Install zenity (`sudo apt install zenity` or `sudo dnf install zenity`) and run the install script again, so that it saves the path. A helper
  that a script, a cron job or an ssh session starts has no `DISPLAY` or `WAYLAND_DISPLAY`, and it cannot ask.
- Linux, the window says "Could not open ..." with "terminal is missing": set the key `terminal` (see "The terminal on Linux"). The tab entries
  need it, and the `ide` entries do not.
- Linux, zenity shows no window or ends at once with another status: an old zenity that does not know one of the options of the question
  window (`--no-markup`, `--default-cancel`) ends with an error, and the helper reads that as Cancel. Update zenity.
- Chrome asks again after you ticked "Always allow": a different board is a different artifact
  with its own address, so Chrome asks one time for each board. The address does not
  change with a new version of the same board, so no new question comes then.

## URL catalog

Use a scheme that an application registers itself when it does the job. Use `board-launcher://`
when you need a terminal tab, a working folder, or a session.

"Documented" means that the vendor documentation gives the form.

### Schemes that applications register

| Opens | URL | Windows 11 | macOS |
|---|---|---|---|
| VS Code, file | `vscode://file/<full path>[:line[:column]]` | Documented | Documented |
| VS Code, folder | `vscode://file/<full path>/` | Documented | Documented |
| VS Code, folder in WSL | `vscode://vscode-remote/wsl+<distribution>/<path>` | In the source, not in the documentation | Does not apply |
| VS Code, folder through Remote-SSH | `vscode://vscode-remote/ssh-remote+<host>/<path>` | Fits the documented form, not confirmed | Fits the documented form, not confirmed |
| Claude Code in a folder, new session | `claude-cli://open?cwd=<absolute path>[&q=<prompt>]` | Documented | Documented |
| Claude Code in VS Code, resume a session | `vscode://anthropic.claude-code/open?session=<session id>` | Documented | Documented |
| Claude Desktop, SSH session | `claude://code/new?ssh_host=<user@host>[&ssh_folder=<path>]` | Documented | Documented |
| JetBrains IDE, file in a project that the IDE knows | `jetbrains://<ide>/navigate/reference?project=<name>&path=<relative path>[:line]` | In the source. JetBrains Toolbox handles the scheme | The same |
| JetBrains IDE, file or project by path | `idea://open?file=<absolute path>` | Not known | In the source for IntelliJ IDEA. `pycharm://` not known |
| Slack | `slack://open`, `slack://channel?team=<team id>&id=<channel id>`, `slack://user?team=<team id>&id=<user id>` | Documented | Documented |
| ssh | `ssh://user@host[:port]` | No program registers it | Terminal registers it. iTerm takes it when a profile has the scheme `ssh` in its URL Schemes setting |
| iTerm, run a command | `iterm2:/command?c=<command>[&d=<folder>]` | Does not apply | Documented. iTerm shows a review window each time |
| Windows Terminal | none | No scheme. [Request open](https://github.com/microsoft/terminal/issues/4842) | Does not apply |

Notes:

- VS Code asks "An external application wants to open …" for each file or folder URL, with a
  checkbox to stop the question. A remote URL opens a folder, or a file when it ends in `:<line>`.
- `claude-cli://` has no parameter that resumes a session. Claude Code registers the scheme for the
  user. The prompt in `q` is filled in, not sent.
- The JetBrains `navigate` form finds a project by name among the open and the recent projects. It
  cannot open a project by path.
- A bare `iterm2://` URL reaches iTerm and does nothing. The form has one slash:
  `iterm2:/command?c=…`.
- `ssh://` handlers have a history of option injection through the host part. iTerm fixed its
  handler in 3.5.0. Put no `ssh://` link on a board from text that an agent wrote.

Sources:
[VS Code](https://code.visualstudio.com/docs/configure/command-line),
[Claude Code deep links](https://code.claude.com/docs/en/deep-links),
[Claude Code in VS Code](https://code.claude.com/docs/en/vs-code),
[Claude Desktop](https://code.claude.com/docs/en/desktop),
[JetBrains platform source](https://github.com/JetBrains/intellij-community/blob/master/platform/lang-impl/src/com/intellij/navigation/NavigatorWithinProject.kt),
[JetBrains Toolbox](https://www.jetbrains.com/help/toolbox-app/daemon.html),
[Slack](https://docs.slack.dev/interactivity/deep-linking),
[iTerm URL scheme](https://iterm2.com/documentation-url-scheme.html),
[iTerm profiles](https://iterm2.com/documentation-preferences-profiles-general.html).

### The scheme of the helper

Each row needs an entry in your configuration. The helper has code for each row on each system. On Linux, the four tab rows need a `terminal` in the configuration.

| Opens | URL |
|---|---|
| Terminal tab in a folder, with an optional command | `board-launcher://term/<name>` |
| tmux session in a terminal tab, attach or create | `board-launcher://tmux/<name>` |
| ssh in a terminal tab | `board-launcher://ssh/<name>` |
| An agent in a folder, with your arguments (for example Claude Code with `--continue` or `--resume <id>`) | `board-launcher://agent/<name>` |
| Project in an IDE, by path | `board-launcher://ide/<name>` |

## Limits

- No result on the page, and no detection of the helper.
- The helper needs Python 3.8 or later: in the WSL distribution on Windows, `/usr/bin/python3` on
  macOS and on Linux. On macOS that program is a stub until the Command Line Tools are installed, so the
  install script stops without them.
- On Linux the helper opens a tab through the `terminal` words of your configuration. The new tab goes where your terminal puts it.
- The tab opens in the Windows Terminal window that you used last.

## The other route: a browser extension

An extension with a content script in the board frame and Chrome Native Messaging to a local host
program can do the same job. This repository ships no extension.

| | URL scheme and helper | Extension and native host |
|---|---|---|
| Parts to install | Helper and one registration | Extension, host program and one registration |
| Who can call it | Any page, after the Chrome question, and any local program | Only the extension, on the boards that you allow |
| Result on the page | None | Yes: started, refused, or the error |
| Keys hidden where it cannot work | A switch for each device | Automatic |
| Chrome question | One time for each origin, so one time for each board | None |
| Permissions | None in the browser | `nativeMessaging`, and access to `claude.ai` pages to read the address of the board |
| Chrome Web Store | Not necessary | A review that looks hard at `nativeMessaging`, or an unpacked extension that Chrome warns about |
| Browsers | Each browser that passes the scheme to the system | Chrome and browsers that load its extensions |

An extension is the route to take when you need the result on the page.

## After a plugin update

The installed copy of the helper does not change when the plugin changes. The helper has its own version, which is not the plugin version. It rises only when a file in `helper/` changes. Helper version that this plugin ships: 2.

Run these in the folder `launcher/` of the plugin: the clone of this repository, or the plugin folder that Claude Code keeps (see "Install the launcher helper" in the main README for how to find it). The installed copy is `~/.local/share/board-launcher/board_launcher.py` on Windows with WSL (the folder follows `XDG_DATA_HOME` when it is set: `"${XDG_DATA_HOME:-$HOME/.local/share}/board-launcher/board_launcher.py"`), `~/Library/Application Support/board-launcher/board_launcher.py` on macOS and `~/.local/share/board-launcher/board_launcher.py` on Linux. Quote the path: the macOS path has a space.

1. Compare. Windows with WSL:

   ```
   python3 -I "${XDG_DATA_HOME:-$HOME/.local/share}/board-launcher/board_launcher.py" --compare helper/board_launcher.py
   ```

   macOS:

   ```
   python3 -I "$HOME/Library/Application Support/board-launcher/board_launcher.py" --compare helper/board_launcher.py
   ```

   Linux:

   ```
   python3 -I "$HOME/.local/share/board-launcher/board_launcher.py" --compare helper/board_launcher.py
   ```

2. `helper is current` means that you do nothing. `helper is older than the plugin ships` means: run the install script again (status 1), `bash helper/install-windows.sh`, `bash helper/install-macos.sh` or `bash helper/install-linux.sh`. Your configuration stays. The install script prints `installed helper version N` as its last line.
3. `--version` prints the installed version, and `--report` has the field `helper=`. A helper installed before the helper had a version knows neither option. For `--version` or `--compare` it prints `{"state": "refused", "text": "bad url"}` and ends with status 2, and its `--report` has no `helper=` field. This means: run the install script again (the commands in step 2).

## Tests

```bash
python3 -m unittest discover -s tests -p '*_test.py'
```

The tests call the helper with `BOARD_LAUNCHER_DRY_RUN=1`, so nothing starts. A dry run comes only
from that variable in the environment of the helper, writes the log line `dry-run <action>/<name>` in
place of `ok <action>/<name>`, and takes no launch slot and no question slot, so it is never refused
as too fast. A dry run also takes no slot of the message windows and shows no window. Its reply has
`"note": "dry-run"` and the text of the window. A launch that would be allowed has the field `question`, the text of its confirm window. A dry run reports the same error as a launch for a
configuration error, a system that can show no window, a state folder or a state file that cannot
be used, and a missing folder of `--run`. It does not try the window and the terminal program. The tests of the slots run the helper in the test
process with the start replaced. Each test sets `HOME`, `XDG_STATE_HOME` and
`BOARD_LAUNCHER_CONFIG` to a folder of its own.
The tests cover valid URLs,
names that are not listed, malformed and hostile URLs, shell characters, long input, option-like
arguments, bad configuration files, missing folders, absent programs, the refusal of the key `confirm` and the question for every kind of entry.

The tests of the Linux window (`LinuxWindowTest`) put a stand-in program in the place of zenity. The stand-in writes each word of its command
line, its environment and its input to files, and it ends with a status that the test chooses, so no window shows. They check that the text
reaches zenity in one `--text=` word with `--no-markup` for texts with backslashes, quotes, `&`, `<`, `>`, line breaks and U+202E, that only the
status 0 is a yes and only the status 5 is the end of the wait, that no zenity on `PATH` answers, that a session without `DISPLAY` and
`WAYLAND_DISPLAY` gets no question, that the variables `ZENITY_*` and `DIALOG_*` do not reach zenity, and that a log that cannot be written stops
the launch before the question. The tests of the Linux scripts (`LinuxInstallTest`) run `install-linux.sh` and `uninstall-linux.sh` in a home folder
of the test, with stand-ins for `uname`, `xdg-mime`, `update-desktop-database` and zenity on `PATH`. The stand-in `uname` lets the scripts run on
WSL and on macOS too. The tests read the `Exec` line back with the rules of the Desktop Entry specification, and they check that the install refuses a home
folder with a space, a quote, a dollar sign, a backslash or a percent sign. The uninstall tests cover the refusal on WSL and macOS, a
failed rewrite of `mimeapps.list` and a list that is a link. The tests use `/usr/bin/python3`, and they are skipped where that program is absent.
