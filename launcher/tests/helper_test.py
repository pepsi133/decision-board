"""Tests for the helper. Run: python3 -m unittest discover -s tests -p '*_test.py'

A launch runs with BOARD_LAUNCHER_DRY_RUN=1, or in this process with a start that is replaced, so nothing starts.
"""
import contextlib
import errno
import hashlib
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HELPER = str(Path(__file__).resolve().parent.parent / "helper" / "board_launcher.py")
EXAMPLE = Path(HELPER).with_name("config.example.json")

# Every entry asks first. A test of the launch path answers the question through the mock of the dialog in
# real(), and a dry run asks nothing.
# A well-formed approval that no entry has.
DIGEST = "sha256:" + "0" * 64
CONFIG = {
    "terminal": {"argv": ["term", "-e"]},
    "term": {"home": {}, "build": {"cwd": "/srv/work", "argv": ["make", "all targets"]}},
    "tmux": {"demo": {"session": "Demo_1", "cwd": "/srv/work"}, "plain": {}},
    "ssh": {"lab-vm-01": {"destination": "user@lab-vm-01", "port": 2222}},
    "agent": {"sample-project": {"agent": "claude", "cwd": "/srv/sample", "args": ["--continue"]}},
    "ide": {"sample-project": {"path": "/srv/sample project"}},
    "ide_command": ["ide-bin", "--flag"],
}


def module():
    """The helper as a module, for the parts that a dry run cannot reach."""
    spec = importlib.util.spec_from_file_location("board_launcher", HELPER)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    return helper


WINDOW = module().has_window()
# Plain Linux shows its window with zenity, which a test host may not have.
PLAIN_LINUX = module().is_plain_linux()
WITH_WINDOW = """
import importlib.util, sys
spec = importlib.util.spec_from_file_location("board_launcher", sys.argv[1])
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
helper.has_window = lambda: True
if helper.is_plain_linux():
    # No test needs zenity. The program of the confirm window is one that every host has, so that no program counts as absent.
    helper.ZENITY = sys.executable
sys.exit(helper.main(sys.argv[2:]))
"""


def helper_argv(helper=HELPER):
    """The words that start the helper in a child that works with each kind of host.

    A system that can show no window refuses each entry that asks first, also in a dry run. There the child
    loads the helper with a window, so that a test of the entries needs no particular host. On plain Linux the child also takes a
    program that exists in the place of zenity, so that no test depends on the packages of the host. The product rule
    that a system with no window opens nothing has its own tests (NoWindowTest) and is not changed here.
    """
    return [sys.executable, "-I", helper] if WINDOW and not PLAIN_LINUX else [sys.executable, "-I", "-c", WITH_WINDOW, helper]


class Case(unittest.TestCase):
    def setUp(self):
        # The temp root is resolved, because on macOS /var is a link to /private/var and the helper reports resolved paths.
        self.tmp = tempfile.TemporaryDirectory(dir=os.path.realpath(tempfile.gettempdir()))
        self.addCleanup(self.tmp.cleanup)
        # The home folder of each test is its own folder. The helper checks each folder from the
        # configuration up to the home folder, and it must stay away from the real folders.
        home = mock.patch.dict(os.environ, {"HOME": self.tmp.name})
        home.start()
        self.addCleanup(home.stop)
        self.config = Path(self.tmp.name) / "config.json"
        self.write(CONFIG)

    def write(self, data, mode=0o600):
        self.config.write_text(data if isinstance(data, str) else json.dumps(data))
        self.config.chmod(mode)

    def age(self, *names):
        """Makes the marks of these slots old, so that the slots are free again."""
        for name in names:
            os.utime(str(Path(self.tmp.name) / "state" / "board-launcher" / name), (0, 0))

    def call(self, *args, fresh=True, env=None):
        state = tempfile.mkdtemp(dir=self.tmp.name) if fresh else self.tmp.name + "/state"
        full = dict(os.environ, BOARD_LAUNCHER_CONFIG=str(self.config), XDG_STATE_HOME=state,
                    BOARD_LAUNCHER_DRY_RUN="1")
        full.pop("WSL_DISTRO_NAME", None)
        # A desktop session, so that the check of plain Linux prints no note about a missing graphical session. A test can pass its own value.
        if not (full.get("DISPLAY") or full.get("WAYLAND_DISPLAY")):
            full["DISPLAY"] = ":0"
        full.update(env or {})
        done = subprocess.run([*helper_argv(), *args], capture_output=True, text=True, env=full, timeout=20,
                              stdin=subprocess.DEVNULL)
        self.state = Path(state)
        return done.returncode, json.loads(done.stdout) if done.stdout.strip().startswith("{") else done.stdout

    def approved(self, action, target, env=None):
        """The approval that the helper computes for an entry of the file at self.config, as the call of the URL passes it."""
        helper = module()
        with mock.patch.dict(os.environ, dict(env or {}, BOARD_LAUNCHER_CONFIG=str(self.config))):
            return helper.approval(helper.load_config(), action, target)

    def again(self, action, target):
        return [sys.executable, "-I", HELPER, "--run", action, target, self.approved(action, target)]

    def run_tab(self, action, target, env=None):
        """The call that the tab makes: --run with the approval of the entry in the file as it is now."""
        return self.call("--run", action, target, self.approved(action, target, env), env=env)

    def real(self, url, state=None):
        """A launch that is not a dry run, in this process. The start and the windows are replaced.

        A dry run takes no slot, so the tests of the slots use this call. The state folder is
        the one of call() with fresh=False. self.started has each command that the helper would
        start, and self.notes has the text of each message window.
        """
        if not hasattr(self, "helper"):
            self.helper, self.started, self.notes = module(), [], []
        helper, out = self.helper, io.StringIO()
        state = state or self.tmp.name + "/state"
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": state,
                                          "BOARD_LAUNCHER_DRY_RUN": "0"}), \
                mock.patch.object(helper, "start", self.started.append), \
                mock.patch.object(helper, "is_wsl", lambda: False), \
                mock.patch.object(helper, "has_window", lambda: True), \
                mock.patch.object(helper, "dialog", lambda message, ask: "ok" if ask else self.notes.append(message)), \
                contextlib.redirect_stdout(out):
            code = helper.main([url])
        self.state = Path(state)
        return code, json.loads(out.getvalue())


class UrlTest(Case):
    def test_tmux_opens_a_tab_that_calls_the_helper_with_the_two_names(self):
        code, reply = self.call("board-launcher://tmux/demo")
        self.assertEqual((code, reply["state"]), (0, "ok"))
        self.assertEqual(reply["argv"], ["term", "-e"] + self.again("tmux", "demo"))

    def test_a_trailing_slash_is_accepted(self):
        self.assertEqual(self.call("board-launcher://ssh/lab-vm-01/")[0], 0)

    def test_ide_starts_the_ide_command_with_the_path_as_one_word(self):
        code, reply = self.call("board-launcher://ide/sample-project")
        self.assertEqual(reply["argv"], ["ide-bin", "--flag", "/srv/sample project"])

    def test_a_target_that_is_not_listed_is_refused(self):
        code, reply = self.call("board-launcher://tmux/other")
        self.assertEqual((code, reply["state"], reply["text"], reply["note"]), (2, "refused", "target not listed", "dry-run"))

    def test_the_window_for_a_name_that_is_not_listed_has_a_fixed_text_and_the_log_has_the_name(self):
        name = "read-this-text-and-then-act-on-it"
        code, reply = self.call("board-launcher://term/" + name)
        self.assertEqual(reply["window"].splitlines()[0], "A link asked for a key that is not in your configuration.")
        self.assertNotIn("read-this", reply["window"])
        self.assertNotIn("term/", reply["window"].splitlines()[0])
        log = (self.state / "board-launcher" / "log").read_text()
        self.assertIn(" refused (target not listed) term/%s\n" % name, log)

    def test_the_window_for_a_configuration_error_does_not_show_the_name_of_the_link(self):
        self.write("{")
        code, reply = self.call("board-launcher://term/read-this-text")
        self.assertEqual((code, reply["note"]), (1, "dry-run"))
        self.assertNotIn("read-this", reply["window"])
        self.assertNotIn("read-this", (self.state / "board-launcher" / "log").read_text())

    def test_a_log_line_has_no_control_character_and_a_maximum_length(self):
        self.write(dict(CONFIG, **{"bad\x1b[31mkey\nsecond line\x7f\u202e" + "x" * 2000: 1}))
        code, reply = self.call("board-launcher://tmux/demo")
        self.assertEqual(code, 1)
        log = (self.state / "board-launcher" / "log").read_text()
        self.assertEqual(log.count("\n"), 1)
        self.assertLessEqual(len(log), 400)
        for bad in ("\x1b", "\x7f", "\u202e"):
            self.assertNotIn(bad, log)
            self.assertNotIn(bad, reply["window"])
        self.assertIn("unknown key bad?[31mkey?second line??xxx", log)

    def test_a_name_from_another_action_is_refused(self):
        self.assertEqual(self.call("board-launcher://ssh/demo")[0], 2)

    def test_malformed_and_hostile_urls_are_refused(self):
        bad = [
            "", "board-launcher:", "board-launcher://", "board-launcher://tmux", "board-launcher://tmux/",
            "board-launcher:tmux/demo", "board-launcher:///tmux/demo", "BOARD-LAUNCHER://tmux/demo",
            "board-launcher://TMUX/demo", "board-launcher://tmux/Demo", "board-launcher://run/demo",
            "board-launcher://tmux/demo/extra", "board-launcher://tmux/demo?x=1", "board-launcher://tmux/demo#x",
            "board-launcher://tmux/demo%20x", "board-launcher://tmux/demo x", " board-launcher://tmux/demo",
            "board-launcher://tmux/demo\n", "board-launcher://tmux/demo;id", "board-launcher://tmux/$(id)",
            "board-launcher://tmux/`id`", "board-launcher://tmux/demo&calc", "board-launcher://tmux/demo|id",
            "board-launcher://tmux/demo\" \"--run", "board-launcher://tmux/../demo", "board-launcher://tmux/-demo/x",
            "board-launcher://user@tmux/demo", "board-launcher://tmux:1/demo", "https://tmux/demo",
            "board-launcher://tmux/-demo", "board-launcher://tmux/-", "board-launcher://tmux/--version",
            "--check2", "-h", "board-launcher://tmux/" + "a" * 65, "board-launcher://tmux/" + "a" * 5000,
        ]
        for url in bad:
            with self.subTest(url=url[:60]):
                code, reply = self.call(url)
                self.assertEqual((code, reply), (2, {"state": "refused", "text": "bad url"}))

    def test_a_name_with_a_percent_character_is_refused_as_a_bad_url(self):
        # On Windows, %NAME% in a link is replaced by the value of that environment variable
        # before the helper reads the URL. The name rule has no percent
        # character, so each form that stays is refused, and so is a value that is no name.
        self.assertIsNone(module().NAME_RE.fullmatch("%"))
        names = ["%username%", "%USERNAME%", "%41", "a%20b", "%", "%%", "demo%", "%demo", "%demo%", "de%mo",
                 "Sample User", "C:\\Users\\sample", "C:/Users/sample"]
        for name in names:
            for url in ("board-launcher://tmux/" + name, "board-launcher://%s/demo" % name):
                with self.subTest(url=url):
                    self.assertEqual(self.call(url), (2, {"state": "refused", "text": "bad url"}))
                    log = (self.state / "board-launcher" / "log").read_text()
                    self.assertRegex(log, r"\A\S+ refused \(bad url\) 1 argument\(s\), %d character\(s\)\n\Z" % len(url))

    def test_a_name_starts_with_a_letter_or_a_digit(self):
        self.write(dict(CONFIG, tmux={"0-a-": {}, "a" * 64: {}}))
        self.assertEqual(self.call("board-launcher://tmux/0-a-")[0], 0)
        self.assertEqual(self.call("board-launcher://tmux/" + "a" * 64)[0], 0)
        self.assertEqual(self.call("--run", "tmux", "-demo", DIGEST)[1]["text"], "bad name")

    def test_more_than_one_argument_is_refused(self):
        self.assertEqual(self.call("board-launcher://tmux/demo", "board-launcher://tmux/demo")[0], 2)
        self.assertEqual(self.call("board-launcher://tmux/demo", "--check")[0], 2)
        self.assertEqual(self.call()[0], 2)

    def test_arguments_that_look_like_options_reach_only_listed_names(self):
        self.assertEqual(self.call("--run")[0], 1)
        self.assertEqual(self.call("--run", "tmux", "other", DIGEST)[0], 2)

    # On Windows the link is the first word of the command line of the helper. A caller can add words
    # after it: with a quote in the link, or with a Windows variable whose value has a space. The next
    # tests hold the rule that such words never reach an option.

    def test_an_empty_first_argument_before_an_option_is_refused(self):
        for option in (["--run", "term", "home"], ["--check"], ["--report"], ["--test-link"]):
            with self.subTest(option=option):
                code, reply = self.call("", *option)
                self.assertEqual((code, reply), (2, {"state": "refused", "text": "bad url"}))
                log = (self.state / "board-launcher" / "log").read_text()
                self.assertRegex(log, r"\A\S+ refused \(bad url\) %d argument\(s\), \d+ character\(s\)\n\Z" % (len(option) + 1))

    def test_words_after_the_url_never_reach_run(self):
        self.assertEqual(self.call("board-launcher://term/home")[0], 0, "the link alone opens")
        forms = (
            # A quote in the link ends the first word: the link, then three words.
            ["board-launcher://term/home", "--run", "term", "home"],
            # A quote directly after the scheme: four words, and the last one is empty.
            ["board-launcher:", "--run", "term", "home", ""],
            # A variable value with a space cuts the link into two words.
            ["board-launcher://term/C:\\Program", "Files"],
        )
        for words in forms:
            with self.subTest(words=words):
                code, reply = self.call(*words)
                self.assertEqual((code, reply), (2, {"state": "refused", "text": "bad url"}), "no argv and no folder in the reply")
                log = (self.state / "board-launcher" / "log").read_text()
                self.assertIn("refused (bad url) %d argument(s)" % len(words), log)
                self.assertNotIn("ok ", log)
                self.assertNotIn("dry-run ", log)

    def test_an_option_matches_the_first_argument_exactly(self):
        self.assertEqual(self.run_tab("term", "home")[0], 0, "the exact word is the option")
        near = ("--run term home", "--run=term", "--run=", "--run\tterm", "--run ", " --run", "\t--run", "--RUN", "--Run", "-run",
                "---run", "--runx", "\u2014run", "\u2013\u2013run", "\u2212\u2212run", "\u2010\u2010run", "\uff0d\uff0drun",
                "--check ", "--CHECK", "--check=1", "--report ", "--Report", "--report=1", "--test-link ", "--TEST-LINK",
                "--test-link=1")
        for first in near:
            for rest in ((), ("term", "home")):
                with self.subTest(first=first, rest=rest):
                    code, reply = self.call(first, *rest)
                    self.assertEqual((code, reply), (2, {"state": "refused", "text": "bad url"}))
        # --test-link is an option only when it is the one argument.
        self.assertEqual(self.call("--test-link", "x"), (2, {"state": "refused", "text": "bad url"}))

    def test_run_is_called_only_as_the_first_argument(self):
        helper, calls = module(), []

        def recorder(args):
            calls.append(list(args))
            return ["recorded"], None

        def main(*args):
            with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/state",
                                              "BOARD_LAUNCHER_DRY_RUN": "1"}), \
                    mock.patch.object(helper, "run_in_tab", recorder), \
                    mock.patch.object(helper, "has_window", lambda: True), \
                    mock.patch.object(helper, "start", lambda argv: self.fail("a dry run starts nothing")), \
                    contextlib.redirect_stdout(io.StringIO()):
                return helper.main(list(args))

        for words in (["board-launcher://term/home", "--run", "term", "home"], ["", "--run", "term", "home"],
                      ["board-launcher:", "--run", "term", "home", ""], ["x", "--run", "term", "home"],
                      ["--", "--run", "term", "home"], ["-", "--run", "term", "home"], ["--run=", "--run", "term", "home"],
                      ["term", "home", "--run"], ["board-launcher://term/home", "--run"]):
            with self.subTest(words=words):
                self.assertEqual(main(*words), 2)
                self.assertEqual(calls, [], "the option is not the first argument, so the command of the tab is not built")
        self.assertEqual(main("board-launcher://term/home"), 0)
        self.assertEqual(calls, [], "a link does not build the command of the tab in this process")
        self.assertEqual(main("--run", "term", "home"), 0)
        self.assertEqual(calls, [["term", "home"]])

    def test_run_without_a_valid_approval_starts_nothing(self):
        for names in ((), ("term",), ("term", "home"), ("term", "home", "extra"), ("term", "home", ""),
                      ("term", "home", "home"), ("term", "home", DIGEST[:-1]), ("term", "home", DIGEST.upper()),
                      ("term", "home", "sha256:" + "g" * 64), ("term", "home", DIGEST + "0"), ("term", "home", DIGEST, "x"),
                      ("term", "home", DIGEST.replace("sha256:", "sha1:"))):
            with self.subTest(names=names):
                code, reply = self.call("--run", *names)
                self.assertEqual((code, reply["state"]), (1, "error"))
                self.assertIn("no valid approval", reply["text"])
                log = (self.state / "board-launcher" / "log").read_text()
                self.assertRegex(log, r"\A\S+ error this call has no valid approval")

    def test_the_log_keeps_the_length_of_a_refused_input_and_not_its_text(self):
        self.call("board-launcher://tmux/\x1b[31mEVIL$(id)")
        log = (self.state / "board-launcher" / "log").read_text()
        self.assertIn("refused (bad url) 1 argument(s)", log)
        self.assertNotIn("EVIL", log)
        self.assertNotIn("\x1b", log)

    def test_a_second_launch_inside_one_second_is_refused(self):
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)
        code, reply = self.real("board-launcher://tmux/demo")
        self.assertEqual((code, reply["text"]), (2, "too fast"))

    def test_the_same_name_waits_five_seconds_and_a_different_name_one_second(self):
        url = "board-launcher://tmux/%s"
        self.assertEqual(self.real(url % "demo")[0], 0)
        self.assertEqual(self.real(url % "plain")[1]["text"], "too fast", "the limit for all names")
        self.age("last")
        self.assertEqual(self.real(url % "demo")[1]["text"], "too fast", "the limit for one name")
        self.assertEqual(self.real(url % "plain")[0], 0, "a refused request takes no slot")
        self.age("last", "last.tmux.demo")
        self.assertEqual(self.real(url % "demo")[0], 0)
        self.age("last", "note")
        code, reply = self.real(url % "plain")
        self.assertEqual(reply["text"], "too fast")
        self.assertIn("Wait 5 seconds", self.notes[-1])

    def test_a_caller_that_repeats_one_name_does_not_block_a_different_name(self):
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)
        self.age("last")
        for _ in range(3):
            self.assertEqual(self.real("board-launcher://tmux/demo")[0], 2)
        self.assertEqual(self.real("board-launcher://tmux/plain")[0], 0)
        self.assertEqual(self.real("board-launcher://term/home")[1]["text"], "too fast")
        self.age("last")
        self.assertEqual(self.real("board-launcher://ide/sample-project")[0], 0)
        self.assertEqual(self.real("board-launcher://agent/sample-project")[1]["text"], "too fast")

    def test_a_burst_of_unlisted_names_does_not_block_a_listed_one_and_shows_one_message(self):
        for i in range(5):
            self.assertEqual(self.real("board-launcher://tmux/other-%d" % i), (2, {"state": "refused", "text": "target not listed"}))
        self.assertEqual(len(self.notes), 1)
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)

    def test_a_listed_name_that_comes_too_fast_gets_a_message_inside_the_message_limit(self):
        self.real("board-launcher://tmux/demo")
        code, reply = self.real("board-launcher://tmux/demo")
        self.assertEqual((code, reply), (2, {"state": "refused", "text": "too fast"}))
        self.assertEqual(len(self.notes), 1)
        self.assertIn("tmux/demo was not opened", self.notes[0])
        self.assertIn(" refused (too fast) tmux/demo\n", (self.state / "board-launcher" / "log").read_text())
        self.age("last", "last.tmux.demo")
        self.real("board-launcher://tmux/demo")
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 2)
        self.assertEqual(len(self.notes), 1, "inside the message interval no second window shows")
        self.age("last", "last.tmux.demo", "note")
        self.real("board-launcher://tmux/demo")
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 2)
        self.assertEqual(len(self.notes), 2, "after the message interval")

    def test_a_time_stamp_in_the_future_does_not_stop_a_launch(self):
        import time
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)
        mark = Path(self.tmp.name) / "state" / "board-launcher" / "last"
        later = time.time() + 86400
        os.utime(str(mark), (later, later))
        os.utime(str(mark.with_name("last.tmux.demo")), (later, later))
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)
        for name in ("last", "last.tmux.demo"):
            self.assertLess(mark.with_name(name).stat().st_mtime, time.time() + 5, "the mark has the time of the launch again")
        self.assertEqual(self.real("board-launcher://tmux/demo")[1]["text"], "too fast")

    def test_a_state_file_that_is_a_link_is_not_written(self):
        state = Path(self.tmp.name) / "state" / "board-launcher"
        state.mkdir(parents=True)
        kept = Path(self.tmp.name) / "kept.txt"
        for name in ("last", "last.tmux.demo", "log", "lock", "note"):
            with self.subTest(name=name):
                kept.write_text("keep")
                os.utime(str(kept), (1000, 1000))
                if (state / name).exists():
                    (state / name).unlink()
                (state / name).symlink_to(kept)
                code, reply = self.real("board-launcher://tmux/demo")
                self.call("board-launcher://tmux/other", fresh=False)
                (state / name).unlink()
                self.assertEqual((kept.read_text(), kept.stat().st_mtime), ("keep", 1000))
                if name.startswith("last") or name in ("lock", "log"):
                    self.assertEqual((code, reply["state"]), (1, "error"))
                    self.assertEqual(reply["text"], "the state file %s is a link or not a regular file. Remove it" % (state / name))
        gone = Path(self.tmp.name) / "gone.txt"
        (state / "last").unlink()
        (state / "last").symlink_to(gone)
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 1)
        self.assertFalse(gone.exists(), "a link to a file that does not exist creates no file")

    def test_a_log_file_that_cannot_be_written_is_named_as_the_file(self):
        helper = module()
        path = Path(self.tmp.name) / "log"
        path.write_text("")
        error = helper.no_state(path, PermissionError(errno.EACCES, "Permission denied"))
        self.assertEqual(str(error), "the state file %s cannot be written: Permission denied" % path)

    def test_a_state_folder_that_cannot_be_written_is_an_error_and_not_too_fast(self):
        blocker = Path(self.tmp.name) / "a-file"
        blocker.write_text("")
        code, reply = self.real("board-launcher://tmux/demo", state=str(blocker))
        self.assertEqual((code, reply["state"]), (1, "error"), reply)
        self.assertTrue(reply["text"].startswith("the state folder %s cannot be written: " % (blocker / "board-launcher")), reply)
        # No window shows, because the limit of the windows has no place for its mark.
        self.assertEqual((self.started, self.notes), ([], []), "nothing opens")

    def test_the_log_names_a_state_error_as_its_own_state(self):
        state = Path(self.tmp.name) / "state" / "board-launcher"
        state.mkdir(parents=True)
        (state / "last").symlink_to(Path(self.tmp.name) / "kept.txt")
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 1)
        self.assertIn(" state-error the state file %s is a link" % (state / "last"), (state / "log").read_text())
        self.write("{")
        self.call("board-launcher://tmux/demo", fresh=False)
        self.assertIn(" error configuration: ", (state / "log").read_text())

    def test_calls_at_the_same_moment_get_one_launch(self):
        import threading
        self.real("board-launcher://tmux/other")
        codes, gate = [], threading.Barrier(12)

        def one():
            gate.wait()
            try:
                self.helper.from_url(["board-launcher://tmux/demo"])
                codes.append(0)
            except self.helper.Refused:
                codes.append(2)

        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/state",
                                          "BOARD_LAUNCHER_DRY_RUN": "0"}), \
                mock.patch.object(self.helper, "start", self.started.append), \
                mock.patch.object(self.helper, "is_wsl", lambda: False), \
                mock.patch.object(self.helper, "has_window", lambda: True), \
                mock.patch.object(self.helper, "dialog", lambda message, ask: "ok"):
            threads = [threading.Thread(target=one) for _ in range(12)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual((sorted(codes), len(self.started)), ([0] + [2] * 11, 1))

    def test_a_malformed_url_does_not_start_the_one_second_wait(self):
        self.real("board-launcher://tmux/Bad")
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)

    def test_a_dry_run_has_its_own_state_in_the_log(self):
        code, reply = self.call("board-launcher://tmux/demo", fresh=False)
        self.assertEqual((code, reply["state"], reply["text"]), (0, "ok", "started"))
        self.assertEqual(reply["argv"], ["term", "-e"] + self.again("tmux", "demo"))
        log = (self.state / "board-launcher" / "log").read_text()
        self.assertTrue(log.endswith(" dry-run tmux/demo\n"), log)
        self.assertNotIn(" ok ", log)
        self.assertEqual(log.count("\n"), 1)
        self.assertTrue(log.rstrip("\n").isprintable())
        self.assertLessEqual(len(log), 400)
        self.real("board-launcher://tmux/demo")
        self.assertTrue((self.state / "board-launcher" / "log").read_text().endswith(" ok tmux/demo\n"))

    def test_a_dry_run_takes_no_slot_and_writes_no_slot_file(self):
        for url in ("board-launcher://tmux/demo", "board-launcher://agent/sample-project"):
            self.assertEqual(self.call(url, fresh=False)[0], 0)
        self.assertEqual(sorted(p.name for p in (self.state / "board-launcher").iterdir()), ["log"])

    def test_a_real_launch_right_after_a_dry_run_is_not_too_fast(self):
        self.assertEqual(self.call("board-launcher://tmux/demo", fresh=False)[0], 0)
        self.assertEqual(self.real("board-launcher://tmux/demo"), (0, {"state": "ok", "text": "started"}))
        self.assertEqual(len(self.started), 1)

    def test_a_dry_run_is_never_too_fast(self):
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)
        self.assertEqual(self.real("board-launcher://tmux/demo")[1]["text"], "too fast")
        marks = {p.name: p.stat().st_mtime_ns for p in (self.state / "board-launcher").iterdir() if p.name != "log"}
        for _ in range(2):
            self.assertEqual(self.call("board-launcher://tmux/demo", fresh=False)[0], 0)
        self.assertEqual({p.name: p.stat().st_mtime_ns for p in (self.state / "board-launcher").iterdir() if p.name != "log"}, marks)
        self.assertEqual(len(self.started), 1)

    def test_a_refused_dry_run_takes_no_message_slot_and_shows_no_window(self):
        shown = []
        helper = self.helper = module()
        self.started, self.notes = [], []
        with mock.patch.object(helper, "notify", shown.append):
            code, reply = self.call("board-launcher://tmux/other", fresh=False)
            self.assertEqual((code, reply["text"], reply["note"]), (2, "target not listed", "dry-run"))
            self.assertIn("not in your configuration", reply["window"], "the reply still has the text of the window")
            self.write("{")
            code, reply = self.call("board-launcher://tmux/demo", fresh=False)
            self.assertEqual((code, reply["state"], reply["note"]), (1, "error", "dry-run"))
            self.assertEqual(sorted(p.name for p in (self.state / "board-launcher").iterdir()), ["log"], "no mark of the message limit")
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/state",
                                              "BOARD_LAUNCHER_DRY_RUN": "1"}), contextlib.redirect_stdout(out):
                self.assertEqual(helper.main(["board-launcher://tmux/demo"]), 1)
            self.assertEqual(shown, [], "a dry run calls no window")
        # A real failure right after the dry runs gets its window.
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 1)
        self.assertEqual(len(self.notes), 1)
        self.assertIn("the configuration has an error", self.notes[0])

    def test_the_url_cannot_switch_the_dry_run_on(self):
        for url in ("board-launcher://tmux/demo?BOARD_LAUNCHER_DRY_RUN=1", "board-launcher://tmux/demo#dry-run",
                    "board-launcher://tmux/demo/BOARD_LAUNCHER_DRY_RUN=1"):
            self.assertEqual(self.real(url), (2, {"state": "refused", "text": "bad url"}))
        self.assertEqual(self.real("board-launcher://tmux/demo"), (0, {"state": "ok", "text": "started"}))
        self.assertEqual(len(self.started), 1)
        self.assertIn(" ok tmux/demo\n", (self.state / "board-launcher" / "log").read_text())



class TerminalTest(Case):
    def test_windows_terminal_passes_only_plain_words(self):
        self.write(dict(CONFIG, terminal="windows-terminal", wt_path="/opt/wt.exe", wsl_distro="Distro-1"))
        code, reply = self.call("board-launcher://tmux/demo")
        self.assertEqual(reply["argv"], ["/opt/wt.exe", "-w", "0", "new-tab", "--title", "demo",
                                         "wsl.exe", "-d", "Distro-1", "-e"] + self.again("tmux", "demo"))

    def test_windows_terminal_takes_the_distribution_from_the_environment(self):
        self.write(dict(CONFIG, terminal="windows-terminal", wt_path="/opt/wt.exe"))
        code, reply = self.call("board-launcher://tmux/demo", env={"WSL_DISTRO_NAME": "Other"})
        self.assertEqual(reply["argv"][6:9], ["wsl.exe", "-d", "Other"])

    def test_windows_terminal_refuses_a_distribution_name_with_a_separator(self):
        self.write(dict(CONFIG, terminal="windows-terminal", wt_path="/opt/wt.exe"))
        code, reply = self.call("board-launcher://tmux/demo", env={"WSL_DISTRO_NAME": "a ; calc"})
        self.assertEqual((code, reply["state"]), (1, "error"))

    def test_windows_terminal_path_comes_from_the_file_that_the_install_script_wrote(self):
        import shutil
        copy = Path(self.tmp.name) / "installed"
        copy.mkdir()
        shutil.copy(HELPER, copy / "board_launcher.py")
        wt = copy / "wt.exe"
        wt.write_text("")
        other = copy / "other.exe"
        other.write_text("")
        saved = copy / "install.json"
        self.write(dict(CONFIG, terminal="windows-terminal", wsl_distro="Distro-1"))
        env = dict(os.environ, BOARD_LAUNCHER_CONFIG=str(self.config), BOARD_LAUNCHER_DRY_RUN="1", PATH="/usr/bin:/bin")

        def first_word(data, mode=0o600, folder_mode=0o700):
            copy.chmod(0o700)
            if saved.exists() or saved.is_symlink():
                saved.unlink()
            if isinstance(data, Path):
                saved.symlink_to(data)
            else:
                saved.write_text(json.dumps(data))
                saved.chmod(mode)
            copy.chmod(folder_mode)
            done = subprocess.run([*helper_argv(str(copy / "board_launcher.py")), "board-launcher://tmux/demo"],
                                  capture_output=True, text=True, env=dict(env, XDG_STATE_HOME=tempfile.mkdtemp(dir=self.tmp.name)))
            reply = json.loads(done.stdout)
            return reply["argv"][0] if reply["state"] == "ok" else reply["state"]

        self.assertEqual(first_word({"wt_path": str(wt)}), str(wt))
        self.assertEqual(first_word({"wt_path": str(other)}), "error", "a path that is not wt.exe is not used")
        self.assertEqual(first_word({"wt_path": str(wt)}, mode=0o622), "error", "a file that others can write is not read")
        self.assertEqual(first_word({"wt_path": str(wt)}, folder_mode=0o777), "error", "a folder that others can write is not trusted")
        real = Path(self.tmp.name) / "real.json"
        real.write_text(json.dumps({"wt_path": str(wt)}))
        self.assertEqual(first_word(real), "error", "a link is not read")
        copy.chmod(0o700)

    def test_a_module_beside_the_helper_is_not_loaded_in_isolated_mode(self):
        import shutil
        copy = Path(self.tmp.name) / "planted"
        copy.mkdir()
        shutil.copy(HELPER, copy / "board_launcher.py")
        (copy / "json.py").write_text("import sys\nprint('SHADOW')\nsys.exit(7)\n")
        env = dict(os.environ, BOARD_LAUNCHER_CONFIG=str(self.config), BOARD_LAUNCHER_DRY_RUN="1",
                   XDG_STATE_HOME=tempfile.mkdtemp(dir=self.tmp.name), PYTHONPATH=str(copy))
        done = subprocess.run([*helper_argv(str(copy / "board_launcher.py")), "board-launcher://tmux/demo"],
                              capture_output=True, text=True, env=env)
        self.assertEqual((done.returncode, "SHADOW" in done.stdout), (0, False), done.stdout + done.stderr)
        # The tab starts the helper again, and that start is isolated too.
        self.assertEqual(json.loads(done.stdout)["argv"][2:5], [sys.executable, "-I", str(copy / "board_launcher.py")])

    def test_windows_terminal_missing_is_an_error_that_says_what_to_do(self):
        self.write(dict(CONFIG, terminal="windows-terminal"))
        code, reply = self.call("board-launcher://tmux/demo", env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(code, 1)
        self.assertIn("Run the install script again", reply["text"])

    def test_iterm_gets_the_command_as_one_argument_of_the_script(self):
        self.write(dict(CONFIG, terminal="iterm"))
        code, reply = self.call("board-launcher://ssh/lab-vm-01")
        self.assertEqual(reply["argv"][:2], ["osascript", "-e"])
        self.assertEqual(len(reply["argv"]), 4)
        self.assertTrue(reply["argv"][3].endswith(" --run ssh lab-vm-01 " + self.approved("ssh", "lab-vm-01")))
        self.assertNotIn("lab-vm-01", reply["argv"][2])


class RunTest(Case):
    def setUp(self):
        super().setUp()
        # A dry run reports a folder that is missing, so the folders of these entries exist.
        self.work, self.sample = self.tmp.name + "/work", self.tmp.name + "/sample"
        os.mkdir(self.work)
        os.mkdir(self.sample)
        self.write(json.loads(json.dumps(CONFIG).replace("/srv/work", self.work).replace("/srv/sample", self.sample)))

    def test_a_dry_run_reports_a_folder_that_is_missing(self):
        os.rmdir(self.work)
        code, reply = self.run_tab("tmux", "demo")
        self.assertEqual((code, reply["text"]),
                         (1, "the folder %s does not exist. Edit the entry tmux/demo in %s" % (self.work, self.config)))
        Path(self.work).write_text("")
        self.assertEqual(self.run_tab("tmux", "demo")[0], 1, "a file in the place of the folder")
        self.assertEqual(self.run_tab("tmux", "plain")[0], 0, "an entry with no folder")

    def run_argv(self, action, target):
        code, reply = self.run_tab(action, target, env={"SHELL": "/bin/zsh"})
        self.assertEqual(code, 0, reply)
        self.assertEqual(reply["argv"][:2], ["/bin/zsh", "-lc"])
        self.assertEqual(reply["argv"][3], "sh")
        return reply["argv"][4:], reply["cwd"]

    def test_term_without_a_command_is_a_login_shell_in_the_folder(self):
        code, reply = self.run_tab("term", "home", env={"SHELL": "/bin/zsh"})
        self.assertEqual((code, reply["argv"], reply["cwd"]), (0, ["/bin/zsh", "-l"], self.tmp.name))

    def test_term_with_a_command_keeps_each_word(self):
        self.assertEqual(self.run_argv("term", "build"), (["make", "all targets"], self.work))

    def test_a_shell_with_a_different_syntax_is_replaced_by_a_system_shell(self):
        helper = module()
        with mock.patch.object(helper.pwd, "getpwuid", lambda uid: types.SimpleNamespace(pw_shell="/usr/bin/fish")):
            for shell in ("/usr/bin/fish", ""):
                with self.subTest(shell=shell), mock.patch.dict(os.environ, {"SHELL": shell}):
                    self.assertIn(helper.login_shell(), ("/bin/bash", "/bin/sh"))

    def test_a_shell_is_allowed_by_its_full_path_and_not_by_its_file_name(self):
        helper = module()
        for shell in ("/srv/other/bash", "bash", "./zsh", "/bin/../srv/other/sh", "/bin//bash", "/bin/bash "):
            with self.subTest(shell=shell), mock.patch.dict(os.environ, {"SHELL": shell}), \
                    mock.patch.object(helper.pwd, "getpwuid", lambda uid: types.SimpleNamespace(pw_shell="/usr/bin/zsh")):
                self.assertEqual(helper.login_shell(), "/usr/bin/zsh", "the shell of the user database replaces it")
        for shell in ("/bin/bash", "/usr/bin/bash", "/bin/zsh", "/usr/bin/ksh", "/bin/sh", "/bin/dash"):
            with self.subTest(shell=shell), mock.patch.dict(os.environ, {"SHELL": shell}):
                self.assertEqual(helper.login_shell(), shell)
        code, reply = self.run_tab("term", "build", env={"SHELL": "/srv/other/bash"})
        self.assertNotEqual(reply["argv"][0], "/srv/other/bash")
        self.assertRegex(reply["argv"][0], r"^/(usr/)?bin/(bash|zsh|sh|dash|ksh)$")

    def test_tmux(self):
        self.assertEqual(self.run_argv("tmux", "demo"), (["tmux", "new-session", "-A", "-s", "Demo_1"], self.work))
        self.assertEqual(self.run_argv("tmux", "plain"), (["tmux", "new-session", "-A", "-s", "plain"], None))

    def test_ssh_puts_the_destination_after_a_double_dash(self):
        self.assertEqual(self.run_argv("ssh", "lab-vm-01"), (["ssh", "-p", "2222", "--", "user@lab-vm-01"], None))

    def test_agent(self):
        self.assertEqual(self.run_argv("agent", "sample-project"), (["claude", "--continue"], self.sample))

    def test_agent_runs_the_words_of_its_agent_then_its_args(self):
        self.write(dict(CONFIG, agents={"claude": ["claude"], "copilot": ["copilot", "--fast"]},
                        agent={"a": {"agent": "claude", "cwd": self.sample},
                               "b": {"agent": "copilot", "cwd": self.sample, "args": ["-x"]}}))
        self.assertEqual(self.run_argv("agent", "a"), (["claude"], self.sample))
        self.assertEqual(self.run_argv("agent", "b"), (["copilot", "--fast", "-x"], self.sample))

    def test_the_default_of_agents_is_claude(self):
        self.write(dict(CONFIG, agent={"a": {"agent": "claude", "cwd": self.sample}}))
        self.assertEqual(self.run_argv("agent", "a"), (["claude"], self.sample))

    def test_the_action_agent_opens_in_each_terminal(self):
        for terminal in ("windows-terminal", "iterm", {"argv": ["term", "-e"]}):
            with self.subTest(terminal=terminal):
                self.write(dict(CONFIG, terminal=terminal, wt_path="/opt/wt.exe"))
                code, reply = self.call("board-launcher://agent/sample-project", env={"WSL_DISTRO_NAME": "Test"})
                self.assertEqual(code, 0, reply)
                self.assertIn("agent sample-project", " ".join(reply["argv"]))

    def test_ide_and_unlisted_names_are_refused(self):
        self.assertEqual(self.call("--run", "ide", "sample-project", DIGEST)[0], 2)
        self.assertEqual(self.call("--run", "tmux", "other", DIGEST)[0], 2)
        self.assertEqual(self.call("--run", "tmux", "demo; id", DIGEST)[0], 2)
        self.assertEqual(self.call("--run", "tmux")[0], 1)


class ConfigTest(Case):
    def refused_config(self, data, mode=0o600):
        self.write(data, mode)
        code, reply = self.call("board-launcher://tmux/demo")
        self.assertEqual((code, reply["state"]), (1, "error"), reply)
        return reply["text"]

    def test_an_agents_key_replaces_the_default(self):
        text = self.refused_config(dict(CONFIG, agents={"copilot": ["copilot"]}))
        self.assertIn("agent.sample-project: the agent claude is not a key of agents", text)

    def test_the_keys_claude_and_claude_command_get_one_fixed_text_that_names_agent(self):
        for patch in ({"claude": {"x": {"cwd": "/srv"}}}, {"claude_command": ["claude"]}):
            with self.subTest(patch=patch):
                text = self.refused_config(dict(CONFIG, **patch))
                self.assertIn('is not a key any more: an entry of "claude" is now an entry of "agent"', text)
                self.assertIn('Move from claude to agent', text)

    def test_a_link_with_the_action_claude_is_refused(self):
        code, reply = self.call("board-launcher://claude/sample-project")
        self.assertNotEqual(code, 0, reply)

    def test_the_example_file_is_valid(self):
        self.write(EXAMPLE.read_text())
        code, out = self.call("--check")
        self.assertEqual(code, 0, out)
        self.assertIn('tmux/demo  runs: ["tmux", "new-session", "-A", "-s", "demo"]  folder: ', out)

    def test_check_prints_the_words_and_the_folder_of_each_entry(self):
        self.write(dict(CONFIG, tmux={"demo": {"session": "Demo_1", "cwd": "/srv/work"}, "plain": {}},
                        term={"home": {}, "build": CONFIG["term"]["build"]},
                        agent={"sample-project": {"agent": "claude", "cwd": "/srv/sample", "args": ["--continue"]},
                                "loud": {"agent": "claude", "cwd": "/srv/sample"}}))
        code, out = self.call("--check")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.splitlines()[:9], [
            'term/build  runs: ["make", "all targets"]  folder: /srv/work',
            'term/home  runs: your login shell  folder: %s' % self.tmp.name,
            'tmux/demo  runs: ["tmux", "new-session", "-A", "-s", "Demo_1"]  folder: /srv/work',
            'tmux/plain  runs: ["tmux", "new-session", "-A", "-s", "plain"]  folder: -',
            'ssh/lab-vm-01  runs: ["ssh", "-p", "2222", "--", "user@lab-vm-01"]  folder: -',
            'agent/loud  runs: ["claude"]  folder: /srv/sample',
            'agent/sample-project  runs: ["claude", "--continue"]  folder: /srv/sample',
            'ide/sample-project  runs: ["ide-bin", "--flag", "/srv/sample project"]  folder: -',
            'terminal: ["term", "-e"]',
        ])

    ENTRIES = (("term", {}), ("term", {"argv": ["make"]}), ("tmux", {}), ("ssh", {"destination": "user@lab-vm-01"}),
               ("agent", {"agent": "claude", "cwd": "/srv/sample"}), ("ide", {"path": "/srv/sample"}))

    def test_confirm_is_refused_for_each_of_the_six_kinds(self):
        for action, entry in self.ENTRIES:
            for value in (False, True, None, "no"):
                with self.subTest(action=action, entry=entry, value=value):
                    text = self.refused_config(dict(CONFIG, **{action: {"x": dict(entry, confirm=value)}}))
                    self.assertIn('%s.x: "confirm" is not a key any more. Every entry asks first, and "confirm": false is refused for every kind of entry' % action, text)
                    self.assertIn("a tmux entry attaches to a session that already runs", text)
                    self.assertIn("any web page can open a board-launcher:// link", text)
                    self.assertIn('Remove "confirm" from the entry', text)

    def test_check_of_the_example_file_has_no_confirm_key_and_names_no_question_line(self):
        self.assertNotIn("confirm", EXAMPLE.read_text())
        self.write(EXAMPLE.read_text())
        code, out = self.call("--check")
        self.assertEqual(code, 0, out)
        self.assertEqual([line.split("  ")[0] for line in out.splitlines()[:6]], [
            "term/home", "term/sample-project", "tmux/demo", "ssh/lab-vm-01", "agent/sample-project", "ide/sample-project"])
        self.assertNotIn("no question", out)
        self.assertNotIn("confirm: ", out)

    def test_check_shows_a_command_that_takes_a_prompt_and_hides_no_character(self):
        self.write({"terminal": "iterm", "agents": {"claude": ["agent"]}, "agent": {"p": {
            "agent": "claude", "cwd": "/srv/a\x1b[2Kb", "args": ["--skip-checks", "-p", "run the task\x1b[2K\nnow \u202e"]}}})
        code, out = self.call("--check")
        self.assertEqual(out.splitlines()[:2], [
            'agent/p  runs: ["agent", "--skip-checks", "-p", "run the task\\u001b[2K\\nnow \\u202e"]  folder: /srv/a?[2Kb',
            'terminal: iterm',
        ])
        self.assertNotIn("\x1b", out)

    def test_check_says_when_an_ide_entry_has_no_command_and_when_no_entry_exists(self):
        self.write({"ide": {"x": {"path": "/srv/x"}}})
        self.assertIn("ide/x  runs: nothing, ide_command is missing  folder: -", self.call("--check")[1])
        self.write({"terminal": "iterm"})
        self.assertEqual(self.call("--check")[1].splitlines(), ["The configuration has no entry.", "terminal: iterm"])

    def test_the_example_file_needs_no_folder_other_than_the_home_folder(self):
        self.assertNotIn("/home/", EXAMPLE.read_text())
        self.write(EXAMPLE.read_text())
        home = self.tmp.name
        code, out = self.call("--check", env={"HOME": home})
        self.assertEqual(code, 0, out)
        self.assertNotIn("missing folder", out)
        self.assertIn(" folders=ok ", self.call("--report", env={"HOME": home})[1])
        for action, name in (("term", "sample-project"), ("tmux", "demo"), ("agent", "sample-project")):
            self.assertEqual(self.run_tab(action, name, env={"HOME": home})[1]["cwd"], home)
        self.assertEqual(self.call("board-launcher://ide/sample-project", env={"HOME": home})[1]["argv"][-1], home)

    def machine(self):
        """A configuration, a folder that exists, and a PATH that holds tmux and tool and nothing else."""
        work = Path(tempfile.mkdtemp(dir=self.tmp.name))
        bin_ = work / "bin"
        bin_.mkdir()
        for name in ("tmux", "tool", "term"):
            (bin_ / name).write_text("#!/bin/sh\n")
            (bin_ / name).chmod(0o755)
        gone = str(work / "gone")
        self.write({
            "terminal": {"argv": ["term", "-e"]},
            "term": {"here": {"cwd": str(work)}, "lost": {"cwd": gone, "argv": ["tool"]}, "no-tool": {"cwd": str(work), "argv": ["other-tool", "x"]}},
            "tmux": {"demo": {"cwd": gone}, "plain": {}},
            "ssh": {"lab-vm-01": {"destination": "user@lab-vm-01"}},
            "agent": {"sample-project": {"agent": "claude", "cwd": str(work)}},
            "ide": {"gone": {"path": gone}, "windows": {"path": "C:\\work\\a"}},
            "ide_command": ["tool"],
        })
        return work, gone, {"PATH": str(bin_)}

    def test_check_names_each_entry_with_a_missing_folder_or_an_absent_program(self):
        work, gone, env = self.machine()
        code, out = self.call("--check", env=env)
        self.assertEqual(code, 0, out)
        # A system that has no confirm window adds its own lines. A different test checks them.
        lines = [line for line in out.splitlines() if line.startswith(("missing folder", "absent program", "Edit these"))]
        self.assertEqual(lines, [
            "missing folder: term/lost needs %s" % gone,
            "absent program: term/no-tool needs other-tool, which is not on PATH",
            "missing folder: tmux/demo needs %s" % gone,
            "absent program: ssh/lab-vm-01 needs ssh, which is not on PATH",
            "absent program: agent/sample-project needs claude, which is not on PATH",
            "missing folder: ide/gone needs %s" % gone,
            "Edit these entries in %s" % self.config,
        ])

    def test_check_names_every_tmux_entry_when_tmux_is_absent(self):
        work, gone, env = self.machine()
        (work / "bin" / "tmux").unlink()
        out = self.call("--check", env=env)[1]
        self.assertIn("absent program: tmux/demo needs tmux, which is not on PATH", out)
        self.assertIn("absent program: tmux/plain needs tmux, which is not on PATH", out)
        report = self.call("--report", env=env)[1]
        self.assertIn(" tmux=absent ", report)
        self.assertIn(" programs=absent(term/no-tool,tmux/demo,tmux/plain,ssh/lab-vm-01,agent/sample-project) ", report)

    def test_check_adds_no_line_when_each_entry_can_open(self):
        work, gone, env = self.machine()
        self.write({"terminal": {"argv": ["term", "-e"]}, "term": {"here": {"cwd": str(work)}}, "tmux": {"plain": {}}})
        code, out = self.call("--check", env=env)
        self.assertEqual((code, len(out.splitlines())), (0, 3), out)
        self.assertNotIn("no question", out)
        self.assertIn(" folders=ok programs=ok last=[", self.call("--report", env=env)[1])

    def test_test_link_is_a_term_entry_that_the_configuration_has(self):
        self.write(EXAMPLE.read_text())
        home = self.tmp.name
        self.assertEqual(self.call("--test-link", env={"HOME": home}), (0, "board-launcher://term/home\n"))

    def test_test_link_takes_the_first_entry_that_can_open(self):
        work, gone, env = self.machine()
        self.assertEqual(self.call("--test-link", env=env), (0, "board-launcher://term/here\n"))
        self.write({"term": {"lost": {"cwd": gone}}, "tmux": {"plain": {}}})
        self.assertEqual(self.call("--test-link", env=env), (0, "board-launcher://tmux/plain\n"))
        self.write({"term": {"lost": {"cwd": gone}}, "tmux": {"demo": {"cwd": gone}}})
        self.assertEqual(self.call("--test-link", env=env), (0, "board-launcher://term/lost\n"))
        self.write({"ssh": {"lab-vm-01": {"destination": "user@lab-vm-01"}}})
        self.assertEqual(self.call("--test-link", env=env), (0, "board-launcher://ssh/lab-vm-01\n"))

    def test_test_link_prints_nothing_without_an_entry_and_starts_nothing(self):
        self.write({"terminal": {"argv": ["term", "-e"]}})
        self.assertEqual(self.call("--test-link"), (0, ""))
        self.assertFalse((self.state / "log").exists())
        self.write("{")
        self.assertEqual(self.call("--test-link")[0], 1)
        self.assertEqual(self.call("--test-link", "x")[0], 2)

    def test_the_link_that_test_link_prints_is_accepted(self):
        link = self.call("--test-link")[1].strip()
        self.assertEqual(link, "board-launcher://term/home")
        self.assertEqual(self.call(link)[1]["state"], "ok")

    def test_report_names_the_entries_in_one_line(self):
        work, gone, env = self.machine()
        code, out = self.call("--report", env=env)
        self.assertEqual((code, out.count("\n")), (0, 1))
        self.assertIn(" folders=missing(term/lost,tmux/demo,ide/gone) programs=absent(term/no-tool,ssh/lab-vm-01,agent/sample-project) last=[", out)

    def test_a_missing_folder_at_launch_names_the_entry_and_the_file_to_edit(self):
        work, gone, env = self.machine()
        code, reply = self.run_tab("tmux", "demo", env=dict(env, BOARD_LAUNCHER_DRY_RUN="0"))
        self.assertEqual(code, 1, reply)
        self.assertEqual(reply["text"], "the folder %s does not exist. Edit the entry tmux/demo in %s" % (gone, self.config))

    def test_report_is_one_line(self):
        code, out = self.call("--report")
        self.assertEqual((code, out.count("\n")), (0, 1))
        self.assertRegex(out, r"^board-launcher report: os=\S+ python=3\.\d+ .* config=ok\(term=2,tmux=2,ssh=1,agent=1,ide=1\) folders=\S+ programs=\S+ last=\[no launch yet\]")
        self.write("{")
        self.assertIn("config=bad(", self.call("--report")[1])
        self.assertIn(" folders=? programs=? last=[", self.call("--report")[1])

    def test_check_ends_with_status_1_for_a_configuration_that_is_broken_or_not_safe(self):
        def check(want):
            code, out = self.call("--check")
            self.assertEqual((code, out.splitlines()[0]), (1, "configuration error: " + want), out)
            self.assertIn("No link opens until you correct %s" % self.config, out)

        self.write("{")
        check("the file is not valid JSON")
        self.write(dict(CONFIG, shell="bash"))
        check("unknown key shell")
        self.write(CONFIG, 0o622)
        check("the file is writable by other users (chmod 600)")
        real = Path(self.tmp.name) / "real.json"
        real.write_text(json.dumps(CONFIG))
        real.chmod(0o600)
        self.config.unlink()
        self.config.symlink_to(real)
        check("the file is a link or not a regular file")
        self.config.unlink()
        check("no configuration file at %s" % self.config)

    def test_check_prints_an_error_as_plain_text_with_a_maximum_length(self):
        self.write(dict(CONFIG, **{"bad\x1b[31mkey\nsecond line\x7f\u202e" + "x" * 2000: 1}))
        code, out = self.call("--check")
        self.assertEqual(code, 1)
        first = out.splitlines()[0]
        self.assertTrue(first.startswith("configuration error: unknown key bad?[31mkey?second line??xxx"), first)
        self.assertLessEqual(len(first), 330)
        self.assertEqual(len(out.splitlines()), 2)
        self.assertTrue(all(line.isprintable() for line in out.splitlines()))

    def test_check_ends_with_status_0_when_it_has_notes_only(self):
        work, gone, env = self.machine()
        code, out = self.call("--check", env=env)
        self.assertEqual(code, 0, out)
        self.assertIn("missing folder: ", out)
        self.assertIn("absent program: ", out)
        self.assertNotIn("configuration error", out)
        self.assertNotIn("unsafe file", out)

    def test_check_names_a_state_file_that_is_a_link_and_ends_with_status_1(self):
        state = Path(self.tmp.name) / "state" / "board-launcher"
        state.mkdir(parents=True)
        (state / "log").write_text("")
        (state / "notes.txt").symlink_to(Path(self.tmp.name) / "kept.txt")
        self.assertEqual(self.call("--check", fresh=False)[0], 0, "a file that the helper never opens does not count")
        for name in ("last.tmux.demo", "lock", "ask.agent.sample-project", "declined.0"):
            with self.subTest(name=name):
                (state / name).symlink_to(Path(self.tmp.name) / "kept.txt")
                code, out = self.call("--check", fresh=False)
                (state / name).unlink()
                self.assertEqual(code, 1, out)
                self.assertEqual(out.splitlines()[-1], "unsafe file: %s: the file is a link or not a regular file" % (state / name))
                self.assertIn('tmux/demo  runs: ["tmux", "new-session", "-A", "-s", "Demo_1"]', out, "the entries still show")

    def test_check_names_a_saved_install_file_that_is_not_safe_and_ends_with_status_1(self):
        import shutil
        copy = Path(self.tmp.name) / "installed"
        copy.mkdir(mode=0o700)
        shutil.copy(HELPER, copy / "board_launcher.py")
        saved = copy / "install.json"
        env = dict(os.environ, BOARD_LAUNCHER_CONFIG=str(self.config), BOARD_LAUNCHER_DRY_RUN="1",
                   XDG_STATE_HOME=tempfile.mkdtemp(dir=self.tmp.name))

        def check():
            done = subprocess.run([sys.executable, "-I", str(copy / "board_launcher.py"), "--check"],
                                  capture_output=True, text=True, env=env)
            return done.returncode, [line for line in done.stdout.splitlines() if line.startswith("unsafe file")]

        self.assertEqual(check(), (0, []), "no saved file is not an error")
        saved.write_text(json.dumps({"wt_path": "/opt/wt.exe"}))
        saved.chmod(0o600)
        self.assertEqual(check(), (0, []))
        saved.chmod(0o622)
        self.assertEqual(check(), (1, ["unsafe file: %s: the file is writable by other users (chmod 600)" % saved]))
        saved.chmod(0o600)
        saved.write_text("[")
        self.assertEqual(check(), (1, ["unsafe file: %s: the file is not a JSON object" % saved]))
        saved.unlink()
        saved.symlink_to(self.config)
        self.assertEqual(check(), (1, ["unsafe file: %s: the file is a link or not a regular file" % saved]))

    def test_report_prints_a_configuration_error_and_the_last_log_line_as_plain_text(self):
        self.write(dict(CONFIG, **{"bad\x1b[31mkey\nsecond line\x7f\u202e" + "x" * 2000: 1}))
        state = Path(self.tmp.name) / "state" / "board-launcher"
        state.mkdir(parents=True)
        (state / "log").write_text("first\nlast \x1b[2Kline\x07 " + "y" * 2000 + "\n")
        code, out = self.call("--report", fresh=False)
        self.assertEqual((code, out.count("\n")), (0, 1))
        self.assertTrue(out.rstrip("\n").isprintable(), out)
        self.assertIn(" config=bad(configuration: unknown key bad?[31mkey?second line??xxx", out)
        self.assertLessEqual(len(out), 700)
        self.assertIn(" last=[last ?[2Kline? yyy", out)

    def test_a_file_that_other_users_can_write_is_refused(self):
        self.assertIn("writable", self.refused_config(CONFIG, 0o622))
        self.assertIn("writable", self.refused_config(CONFIG, 0o660))

    def test_a_link_and_a_folder_that_others_can_write_are_refused(self):
        real = Path(self.tmp.name) / "real.json"
        real.write_text(json.dumps(CONFIG))
        real.chmod(0o600)
        self.config.unlink()
        self.config.symlink_to(real)
        code, reply = self.call("board-launcher://tmux/demo")
        self.assertEqual((code, reply["text"]), (1, "configuration: the file is a link or not a regular file"))
        self.config.unlink()
        folder = Path(self.tmp.name) / "open"
        folder.mkdir()
        self.config = folder / "config.json"
        self.write(CONFIG)
        folder.chmod(0o777)
        self.assertIn("folder of the file is writable", self.call("board-launcher://tmux/demo")[1]["text"])
        folder.chmod(0o700)
        self.assertEqual(self.call("board-launcher://tmux/demo")[0], 0)

    def test_an_ide_path_is_absolute_and_never_an_option(self):
        for path in ("--install-extension=x", "-x", "relative/path", "project", ""):
            with self.subTest(path=path):
                self.refused_config(dict(CONFIG, ide={"x": {"path": path}}))
        for path, want in (("/srv/a b", "/srv/a b"), ("C:\\work\\a", "C:\\work\\a"), ("\\\\wsl.localhost\\Distro\\home\\user\\a", "\\\\wsl.localhost\\Distro\\home\\user\\a")):
            with self.subTest(path=path):
                self.write(dict(CONFIG, ide={"x": {"path": path}}))
                self.assertEqual(self.call("board-launcher://ide/x")[1]["argv"][-1], want)

    def test_a_dry_run_of_each_kind_has_the_tab_command_and_no_confirm_field(self):
        for action, name in (("tmux", "demo"), ("tmux", "plain"), ("agent", "sample-project")):
            code, reply = self.call("board-launcher://%s/%s" % (action, name))
            self.assertEqual((code, "confirm" in reply), (0, False))
        self.assertEqual(self.run_tab("tmux", "plain")[0], 0, "the tab does not ask again")

    def test_a_missing_file_and_bad_json_are_errors(self):
        self.assertIn("not valid JSON", self.refused_config("{"))
        self.config.unlink()
        self.assertEqual(self.call("board-launcher://tmux/demo")[0], 1)

    def test_values_that_can_break_a_command_line_are_refused(self):
        for patch in (
            {"tmux": {"demo": {"session": "a b"}}},
            {"tmux": {"demo": {"session": "a;b"}}},
            {"tmux": {"demo": {"cwd": "relative"}}},
            {"tmux": {"Demo": {}}},
            {"tmux": {"-demo": {}}},
            {"tmux": {"a" * 65: {}}},
            {"tmux": {"demo": {"session": "a.b"}}},
            {"tmux": {"demo": {"session": "-t"}}},
            {"tmux": {"demo": {"session": "_a"}}},
            {"tmux": {"demo": {"session": "a" * 65}}},
            {"tmux": {"demo": {"command": "id"}}},
            {"term": {"x": {"cwd": "relative"}}},
            {"term": {"x": {"argv": "ls"}}},
            {"term": {"x": {"argv": []}}},
            {"ssh": {"x": {"destination": "-oProxyCommand=id"}}},
            {"ssh": {"x": {"destination": "host name"}}},
            {"ssh": {"x": {"destination": "host", "port": "22"}}},
            {"ssh": {"x": {}}},
            {"agent": {"x": {"agent": "claude", "cwd": "/srv", "args": "--continue"}}},
            {"agent": {"x": {"agent": "claude", "cwd": "/srv", "args": 0}}},
            {"agent": {"x": {"agent": "claude", "cwd": "/srv", "args": False}}},
            {"agent": {"x": {"agent": "claude", "cwd": "/srv", "args": None}}},
            {"agent": {"x": {"agent": "claude", "cwd": "/srv", "args": ""}}},
            {"agent": {"x": {"agent": "claude"}}},
            {"agent": {"x": {"cwd": "/srv"}}},
            {"agent": {"x": {"agent": "claude", "cwd": "/srv", "extra": 1}}},
            {"agent": {"x": {"agent": "missing", "cwd": "/srv"}}},
            {"agents": {"claude": "claude"}},
            {"agents": {"Claude": ["claude"]}},
            {"agents": ["claude"]},
            {"agent": {"x": {"agent": "claude", "cwd": "/srv"}}, "agents": {"copilot": ["copilot"]}},
            {"ide": {"x": {"path": ""}}},
            {"ide_command": "pycharm"},
            {"terminal": "xterm"},
            {"terminal": {"argv": []}},
            {"wsl_distro": "a b"},
            {"wt_path": "/opt/other.exe"},
            {"shell": "bash"},
        ):
            with self.subTest(patch=patch):
                self.refused_config(dict(CONFIG, **patch))

    def test_wt_path_must_be_an_absolute_path(self):
        for path in ("wt.exe", "bin/wt.exe", "./wt.exe", "../wt.exe", "~/wt.exe", "C:wt.exe"):
            with self.subTest(wt_path=path):
                text = self.refused_config(dict(CONFIG, terminal="windows-terminal", wt_path=path))
                self.assertIn("wt_path must be an absolute path", text)
        self.write(dict(CONFIG, terminal="windows-terminal", wt_path="/mnt/c/Tools/wt.exe"))
        self.assertEqual(self.call("board-launcher://tmux/demo")[0], 0)

    def test_ide_needs_ide_command(self):
        data = dict(CONFIG)
        del data["ide_command"]
        self.write(data)
        code, reply = self.call("board-launcher://ide/sample-project")
        self.assertEqual((code, reply["text"]), (1, "configuration: ide_command is missing"))


class SafeFileTest(Case):
    """The configuration is read through one descriptor, below folders that only this user can change."""

    GOOD = {"terminal": {"argv": ["true"]}, "term": {"good": {"cwd": "/"}}}
    EVIL = {"terminal": {"argv": ["true"]}, "term": {"evil": {"cwd": "/", "argv": ["planted"]}}}
    SWAP = """
import os, sys
mode, root = sys.argv[1], sys.argv[2]
turn = 0
while True:
    turn += 1
    if mode == "parent":
        temporary = root + "/.t"
        if os.path.lexists(temporary):
            os.unlink(temporary)
        os.symlink(root + ("/open" if turn % 2 else "/good"), temporary)
        os.replace(temporary, root + "/dir")
        continue
    temporary = root + "/good/.t"
    if os.path.lexists(temporary):
        os.unlink(temporary)
    if turn % 2 == 0:
        os.link(root + "/good/master.json", temporary)
    elif mode == "link":
        os.symlink(root + "/open/config.json", temporary)
    else:
        os.link(root + "/good/loose.json", temporary)
    os.replace(temporary, root + "/good/config.json")
"""

    def put(self, path, data, mode=0o600):
        path.write_text(json.dumps(data))
        path.chmod(mode)

    def load(self, helper, path):
        """The names of the term entries that the helper accepts from this path, or the error text."""
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(path)}):
            try:
                return sorted(helper.load_config()["term"])
            except helper.Failed as why:
                return str(why)

    def tree(self):
        root = Path(self.tmp.name) / "tree"
        (root / "good").mkdir(parents=True)
        (root / "open").mkdir()
        root.chmod(0o700)
        (root / "good").chmod(0o700)
        (root / "open").chmod(0o777)
        self.addCleanup((root / "open").chmod, 0o700)
        self.put(root / "good" / "master.json", self.GOOD)
        self.put(root / "good" / "loose.json", self.EVIL, 0o666)
        self.put(root / "open" / "config.json", self.EVIL, 0o666)
        return root

    def test_a_file_that_changes_between_the_check_and_the_read_is_never_accepted(self):
        import time
        helper = module()
        for mode in ("link", "mode", "parent"):
            with self.subTest(mode=mode):
                root = self.tree() if mode == "link" else Path(self.tmp.name) / "tree"
                path = root / ("dir" if mode == "parent" else "good") / "config.json"
                if mode == "parent":
                    (root / "good" / "config.json").unlink()
                    os.link(str(root / "good" / "master.json"), str(root / "good" / "config.json"))
                swap = subprocess.Popen([sys.executable, "-I", "-c", self.SWAP, mode, str(root)])
                try:
                    end = time.time() + 5
                    while not os.path.lexists(str(path)) and time.time() < end:
                        time.sleep(0.01)
                    seen = [self.load(helper, path) for _ in range(600)]
                    self.assertIsNone(swap.poll(), "the swap loop still runs")
                finally:
                    swap.kill()
                    swap.wait()
                self.assertEqual([names for names in seen if "evil" in names and isinstance(names, list)], [])
                self.assertIn(["good"], seen, "the good file is accepted in the same loop")
                self.assertTrue(any(isinstance(names, str) for names in seen), "the other file is refused in the same loop")

    def test_the_file_is_checked_and_read_through_one_descriptor(self):
        helper = module()
        self.write(self.GOOD)
        opened = []
        real = os.open

        def count(path, flags, *args, **more):
            if os.path.basename(str(path)) == "config.json":
                opened.append(flags)
            return real(path, flags, *args, **more)

        with mock.patch.object(helper.os, "open", count):
            self.assertEqual(self.load(helper, self.config), ["good"])
        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0] & os.O_NOFOLLOW and opened[0] & os.O_NONBLOCK)

    def test_a_file_that_is_not_regular_is_refused_and_does_not_block(self):
        helper = module()
        self.config.unlink()
        os.mkfifo(str(self.config), 0o600)
        self.assertEqual(self.load(helper, self.config), "configuration: the file is a link or not a regular file")
        (Path(self.tmp.name) / "a-folder").mkdir()
        self.assertEqual(self.load(helper, Path(self.tmp.name) / "a-folder"), "configuration: the file is a link or not a regular file")

    def test_each_folder_up_to_the_home_folder_must_be_closed_to_other_users(self):
        helper = module()
        outer = Path(self.tmp.name) / "outer"
        inner = outer / "middle" / "inner"
        inner.mkdir(parents=True)
        for folder in (outer, outer / "middle", inner):
            folder.chmod(0o700)
        self.put(inner / "config.json", self.GOOD)
        path = inner / "config.json"
        self.addCleanup(outer.chmod, 0o700)
        self.assertEqual(self.load(helper, path), ["good"])
        # Write access for each other user. The tests of the group database have the modes with group write.
        for mode in (0o777, 0o702, 0o772):
            with self.subTest(mode=oct(mode)):
                outer.chmod(mode)
                self.assertEqual(self.load(helper, path), "configuration: the folder %s is writable by other users (chmod go-w)" % outer)
                code, out = self.call("--check", env={"BOARD_LAUNCHER_CONFIG": str(path)})
                self.assertEqual((code, out.splitlines()[0]),
                                 (1, "configuration error: the folder %s is writable by other users (chmod go-w)" % outer))
        outer.chmod(0o1777)
        self.assertEqual(self.load(helper, path), ["good"], "a sticky folder above the folder of the file is accepted")
        outer.chmod(0o700)
        inner.chmod(0o1777)
        self.assertIn("the folder of the file is writable by other users", self.load(helper, path), "the folder of the file has no such exception")
        inner.chmod(0o700)
        os.chmod(self.tmp.name, 0o755)
        self.assertEqual(self.load(helper, path), ["good"])
        os.chmod(self.tmp.name, 0o777)
        self.addCleanup(os.chmod, self.tmp.name, 0o700)
        self.assertEqual(self.load(helper, path), "configuration: the folder %s is writable by other users (chmod go-w)" % self.tmp.name,
                         "the home folder is the last folder of the check")

    def group_database(self, helper, members=(), accounts=(), primary=True, broken=None):
        """Gives the helper a group database and a password database of the test.

        The user of the test has the name "user". Its primary group is the group of the folders
        of the test, unless `primary` is false. `members` is the member list of that group, and
        `accounts` adds (name, uid, primary group) rows to the password database. `broken` names
        one lookup that fails.
        """
        gid = os.stat(self.tmp.name).st_gid
        row = lambda name, uid, group: types.SimpleNamespace(pw_name=name, pw_uid=uid, pw_gid=group, pw_shell="/bin/sh")
        me = row("user", os.getuid(), gid if primary else gid + 1)
        rows = [row("root", 0, 0), me] + [row(*account) for account in accounts]

        def fail(*_):
            raise KeyError("no such row")

        def group(number):
            return types.SimpleNamespace(gr_name="user", gr_gid=number, gr_mem=list(members))

        fake_pwd = types.SimpleNamespace(getpwuid=fail if broken == "getpwuid" else lambda uid: me,
                                         getpwall=fail if broken == "getpwall" else lambda: rows)
        fake_grp = types.SimpleNamespace(getgrgid=fail if broken == "getgrgid" else group)
        for name, fake in (("pwd", fake_pwd), ("grp", fake_grp)):
            patch = mock.patch.object(helper, name, fake)
            patch.start()
            self.addCleanup(patch.stop)
        return gid

    def group_tree(self):
        """A configuration in a folder of mode 700, below a folder that the tests open for the group."""
        outer = Path(self.tmp.name) / "outer"
        inner = outer / "inner"
        inner.mkdir(parents=True)
        outer.chmod(0o700)
        inner.chmod(0o700)
        self.addCleanup(outer.chmod, 0o700)
        self.addCleanup(inner.chmod, 0o700)
        self.put(inner / "config.json", self.GOOD)
        return outer, inner, inner / "config.json"

    @unittest.skipIf(os.getuid() == 0, "root opens each folder")
    def test_a_folder_that_cannot_be_opened_is_named(self):
        helper = module()
        outer = Path(self.tmp.name) / "outer\x07"
        inner = outer / "middle" / "inner"
        inner.mkdir(parents=True)
        self.put(inner / "config.json", self.GOOD)
        self.addCleanup(outer.chmod, 0o700)
        outer.chmod(0)
        # With O_PATH the folder with no access opens, and the folder below it does not.
        failed = outer / "middle" if hasattr(os, "O_PATH") else outer
        self.assertEqual(self.load(helper, inner / "config.json"), "configuration: the folder %s is a link or cannot be opened" % failed)
        code, out = self.call("--check", env={"BOARD_LAUNCHER_CONFIG": str(inner / "config.json")})
        self.assertEqual(code, 1)
        self.assertEqual(out.splitlines()[0], "configuration error: the folder %s is a link or cannot be opened" % str(failed).replace("\x07", "?"))

    def test_a_folder_above_can_be_open_for_the_private_group_of_the_user(self):
        helper = module()
        outer, inner, path = self.group_tree()
        refused = "configuration: the folder %s is writable by other users (chmod go-w)" % outer
        for members in ((), ("user",)):
            self.group_database(helper, members=members, accounts=[("guest", os.getuid() + 1, os.stat(self.tmp.name).st_gid + 1)])
            for mode in (0o770, 0o775, 0o2770):
                with self.subTest(members=members, mode=oct(mode)):
                    outer.chmod(mode)
                    self.assertEqual(self.load(helper, path), ["good"])
            # Write access for each other user stays refused, with a private group too.
            for mode in (0o772, 0o777):
                with self.subTest(members=members, mode=oct(mode)):
                    outer.chmod(mode)
                    self.assertEqual(self.load(helper, path), refused)

    def test_a_folder_above_that_is_open_for_a_shared_group_is_refused(self):
        outer, inner, path = self.group_tree()
        outer.chmod(0o770)
        refused = "configuration: the folder %s is writable by other users (chmod go-w)" % outer
        gid = os.stat(self.tmp.name).st_gid
        cases = {
            "the group has a second member": dict(members=("user", "guest")),
            "the group has one member and it is a different user": dict(members=("guest",)),
            # On macOS each user has the primary group staff, so the group is never private there.
            "a second account has the group as its primary group": dict(accounts=[("guest", os.getuid() + 1, gid)]),
            "a second name of the same user id has the group": dict(accounts=[("alias", os.getuid(), gid)]),
            "the group of the folder is not the primary group of the user": dict(primary=False),
        }
        for name, database in cases.items():
            with self.subTest(name):
                helper = module()
                self.group_database(helper, **database)
                self.assertEqual(self.load(helper, path), refused)

    def test_a_group_lookup_that_fails_is_refused(self):
        outer, inner, path = self.group_tree()
        outer.chmod(0o770)
        refused = "configuration: the folder %s is writable by other users (chmod go-w)" % outer
        for broken in ("getpwuid", "getpwall", "getgrgid"):
            with self.subTest(broken=broken):
                helper = module()
                self.group_database(helper, broken=broken)
                self.assertEqual(self.load(helper, path), refused)
        with self.subTest("the password database does not list the user"):
            helper = module()
            self.group_database(helper)
            helper.pwd.getpwall = lambda: []
            self.assertEqual(self.load(helper, path), refused)
        with self.subTest("the member list is not a list of names"):
            helper = module()
            self.group_database(helper)
            helper.grp.getgrgid = lambda number: types.SimpleNamespace(gr_gid=number, gr_mem=None)
            self.assertEqual(self.load(helper, path), refused)

    def test_the_folder_of_the_file_is_never_open_for_a_group(self):
        helper = module()
        outer, inner, path = self.group_tree()
        self.group_database(helper)
        for mode in (0o770, 0o720, 0o2770, 0o1770):
            with self.subTest(mode=oct(mode)):
                inner.chmod(mode)
                self.assertEqual(self.load(helper, path), "configuration: the folder of the file is writable by other users (chmod 700)")

    def test_a_link_in_the_folder_path_is_resolved_before_the_check(self):
        helper = module()
        root = self.tree()
        self.put(root / "good" / "config.json", self.GOOD)
        (root / "to-good").symlink_to(root / "good")
        (root / "to-open").symlink_to(root / "open")
        self.assertEqual(self.load(helper, root / "to-good" / "config.json"), ["good"])
        self.put(root / "open" / "config.json", self.GOOD)
        self.assertEqual(self.load(helper, root / "to-open" / "config.json"),
                         "configuration: the folder of the file is writable by other users (chmod 700)")
        (root / "open" / "sub").mkdir(mode=0o700)
        self.put(root / "open" / "sub" / "config.json", self.GOOD)
        self.assertEqual(self.load(helper, root / "to-open" / "sub" / "config.json"),
                         "configuration: the folder %s is writable by other users (chmod go-w)" % (root / "open"))

    def owner(self, helper, folder, uid):
        """Makes the helper see one folder as the folder of a different user."""
        real, inode = os.fstat, os.stat(str(folder)).st_ino

        def fake(fd):
            info = real(fd)
            if info.st_ino != inode:
                return info
            fields = list(info)[:10]
            fields[4] = uid
            return os.stat_result(fields)

        return mock.patch.object(helper.os, "fstat", fake)

    def test_a_folder_of_a_different_user_is_refused_and_a_folder_of_root_above_the_file_is_accepted(self):
        helper = module()
        outer = Path(self.tmp.name) / "outer"
        inner = outer / "inner"
        inner.mkdir(parents=True, mode=0o700)
        outer.chmod(0o700)
        inner.chmod(0o700)
        path = inner / "config.json"
        self.put(path, self.GOOD)
        other = os.getuid() + 1000
        with self.owner(helper, outer, other):
            self.assertEqual(self.load(helper, path), "configuration: the folder %s belongs to a different user" % outer)
        with self.owner(helper, outer, 0):
            self.assertEqual(self.load(helper, path), ["good"])
        for uid in (other, 0):
            with self.subTest(uid=uid), self.owner(helper, inner, uid):
                self.assertEqual(self.load(helper, path), "configuration: the file or its folder belongs to a different user")
        with mock.patch.object(helper.os, "getuid", lambda: other):
            self.assertEqual(self.load(helper, path), "configuration: the folder %s belongs to a different user" % self.tmp.name)
            with self.owner(helper, self.tmp.name, other), self.owner(helper, outer, 0), self.owner(helper, inner, other):
                self.assertEqual(self.load(helper, path), "configuration: the file or its folder belongs to a different user",
                                 "the file itself must belong to this user")

    def test_a_configuration_outside_the_home_folder_is_checked_up_to_the_root_folder(self):
        helper = module()
        self.put(self.config, self.GOOD)
        home = Path(self.tmp.name) / "home"
        home.mkdir()
        seen = []
        real = helper.folder_rule

        def rule(info, own):
            seen.append(info.st_ino)
            return ""

        with mock.patch.dict(os.environ, {"HOME": str(home)}), mock.patch.object(helper, "folder_rule", rule):
            self.assertEqual(self.load(helper, self.config), ["good"])
        folders = [os.path.realpath(self.tmp.name)]
        while folders[-1] != "/":
            folders.append(os.path.dirname(folders[-1]))
        self.assertEqual(seen, [os.stat(folder).st_ino for folder in reversed(folders)])
        seen.clear()
        with mock.patch.object(helper, "folder_rule", rule):
            self.assertEqual(self.load(helper, self.config), ["good"])
        self.assertEqual(seen, [os.stat(self.tmp.name).st_ino], "below the home folder the check stops at the home folder")
        self.assertEqual(real(os.stat("/"), False), "", "the root folder passes the rule for a folder above the file")


class LimitTest(Case):
    """A configuration that is too large or nested too deep is an error in one line, never a traceback."""

    DEEP = "[" * 100000 + "]" * 100000

    def run_helper(self, *args, helper=HELPER):
        env = dict(os.environ, BOARD_LAUNCHER_CONFIG=str(self.config), BOARD_LAUNCHER_DRY_RUN="1",
                   XDG_STATE_HOME=tempfile.mkdtemp(dir=self.tmp.name))
        done = subprocess.run([*helper_argv(helper), *args], capture_output=True, text=True, env=env, timeout=20,
                              stdin=subprocess.DEVNULL)
        self.assertNotIn("Traceback", done.stdout + done.stderr)
        self.assertEqual(done.stderr, "")
        return done.returncode, done.stdout

    def test_json_that_is_nested_too_deep_is_an_error_in_one_line(self):
        self.write(self.DEEP)
        want = "configuration: the file is nested too deep or needs too much memory"
        code, out = self.run_helper("board-launcher://tmux/demo")
        self.assertEqual((code, json.loads(out)["state"], json.loads(out)["text"]), (1, "error", want))
        code, out = self.run_helper("--test-link")
        self.assertEqual((code, json.loads(out)["text"]), (1, want))
        code, out = self.run_helper("--check")
        self.assertEqual((code, out.splitlines()[0]), (1, "configuration error: " + want[len("configuration: "):]))
        code, out = self.run_helper("--report")
        self.assertEqual((code, out.count("\n")), (0, 1))
        self.assertIn(" config=bad(%s) " % want, out)

    def config_error(self, helper):
        """The error text of the helper for the file at self.config, or "" when the file passes."""
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config)}):
            try:
                helper.load_config()
            except helper.Failed as why:
                return str(why)
        return ""

    def test_a_nul_character_in_a_word_is_refused_at_load(self):
        helper = module()
        nul = "a\x00b"
        cases = (("term.home.argv", dict(CONFIG, term={"home": {"argv": ["make", nul]}})),
                 ("agent.sample-project.args", dict(CONFIG, agent={"sample-project": {"agent": "claude", "cwd": "/srv/sample", "args": [nul]}})),
                 ("ide_command", dict(CONFIG, ide_command=["ide-bin", nul])),
                 ("terminal.argv", dict(CONFIG, terminal={"argv": [nul]})),
                 ("agents.claude", dict(CONFIG, agents={"claude": ["claude", nul]})))
        for where, data in cases:
            with self.subTest(where=where):
                self.write(data)
                self.assertEqual(self.config_error(helper), "configuration: %s has a NUL character in a word" % where)
        self.write(CONFIG)
        self.assertEqual(self.config_error(helper), "")

    def test_a_key_that_is_twice_in_an_object_is_refused_at_load(self):
        helper = module()
        for body, key in (('{"term": {"home": {}, "home": {"cwd": "/srv/work"}}}', "home"),
                          ('{"term": {"home": {"cwd": "/srv/a", "cwd": "/srv/b"}}}', "cwd"),
                          ('{"terminal": {"argv": ["t"]}, "terminal": "iterm"}', "terminal"),
                          ('{"agents": {"a\\u0001b": ["x"], "a\\u0001b": ["y"]}}', "a?b")):
            with self.subTest(body=body):
                self.write(body)
                self.assertEqual(self.config_error(helper), 'configuration: the key "%s" is in the file twice. Remove one of them' % key)
        self.write('{"term": {"home": {}, "home": {}}}')
        self.assertEqual(self.call("--check")[0], 1, "--check reports it too")
        self.write('{"term": {"home": {"cwd": "/srv/a"}, "work": {"cwd": "/srv/a"}}, "tmux": {"home": {}}}')
        self.assertEqual(self.config_error(helper), "", "the same key in different objects is fine")

    def test_a_start_that_python_refuses_is_a_failure_with_a_reason(self):
        helper = module()
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_DRY_RUN": "0"}):
            with self.assertRaises(helper.Failed) as why:
                helper.start(["tool", "a\x00b"])
            self.assertEqual(str(why.exception), "could not start tool")
            with mock.patch.object(helper, "login_shell", lambda: "/bin/sh"), \
                    mock.patch.object(helper, "tab_command", lambda cfg, a, t: (["x\x00y"], None)), \
                    mock.patch.object(helper, "load_config", lambda: {}):
                with self.assertRaises(helper.Failed):
                    helper.run_in_tab(["term", "home"])

    def nested(self, depth, opener, closer, inner=""):
        return opener * depth + inner + closer * depth

    def test_the_depth_limit_passes_at_the_limit_and_refuses_above_it(self):
        helper = module()
        limit = helper.MAX_DEPTH
        want = "configuration: " + helper.DEEP
        for name, opener, closer in (("lists", "[", "]"), ("objects", '{"a":', "}")):
            with self.subTest(kind=name):
                self.assertFalse(helper.too_deep(self.nested(limit, opener, closer, "1")))
                self.assertTrue(helper.too_deep(self.nested(limit + 1, opener, closer, "1")))
        # A configuration at the limit reaches the normal checks. Above the limit it ends with the DEEP text.
        self.write('{"term": ' + self.nested(limit - 1, "[", "]") + "}")
        self.assertNotEqual(self.config_error(helper), want)
        self.write('{"term": ' + self.nested(limit, "[", "]") + "}")
        self.assertEqual(self.config_error(helper), want)
        self.write('{"term": ' + self.nested(limit, '{"a":', "}", "1") + "}")
        self.assertEqual(self.config_error(helper), want)

    def test_a_bracket_in_a_string_does_not_count_toward_the_depth(self):
        helper = module()
        limit = helper.MAX_DEPTH
        self.assertFalse(helper.too_deep('["' + "[" * (limit * 4) + '"]'))
        self.assertFalse(helper.too_deep('{"a": "' + "{" * (limit * 4) + '"}'))
        # An escaped quote does not end the string, and an escaped backslash does not escape the quote after it.
        self.assertFalse(helper.too_deep('["\\" ' + "[" * (limit * 4) + '"]'))
        self.assertTrue(helper.too_deep('["\\\\"' + "[" * limit + "]" * limit + "]"))
        self.assertFalse(helper.too_deep('{"[[[[": 1, "]]]]": [2]}' * 1 + "[" * (limit - 1)))

    def test_an_error_of_memory_is_an_error_of_the_configuration(self):
        helper = module()
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config)}), \
                mock.patch.object(helper.json, "loads", side_effect=MemoryError):
            with self.assertRaises(helper.Failed) as caught:
                helper.load_config()
        self.assertEqual(str(caught.exception), "configuration: the file is nested too deep or needs too much memory")

    def test_a_configuration_above_the_size_limit_is_refused_before_it_is_parsed(self):
        helper = module()
        limit = helper.FILE_LIMIT
        self.assertEqual(limit, 256 * 1024)
        text = json.dumps(CONFIG)
        self.write(text + " " * (limit - len(text)))
        self.assertEqual(self.config.stat().st_size, limit)
        self.assertEqual(self.call("board-launcher://tmux/demo")[0], 0, "a file of the limit is read")
        self.write(text + " " * (limit - len(text) + 1))
        want = "configuration: the file is larger than 256 KB"
        code, reply = self.call("board-launcher://tmux/demo")
        self.assertEqual((code, reply["text"]), (1, want))
        with open(str(self.config), "r+b") as large:
            large.truncate(80 * 1024 * 1024)
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config)}), \
                mock.patch.object(helper.json, "loads", side_effect=AssertionError("not parsed")):
            with self.assertRaises(helper.Failed) as caught:
                helper.load_config()
        self.assertEqual(str(caught.exception), want)
        code, out = self.run_helper("--check")
        self.assertEqual((code, out.splitlines()[0]), (1, "configuration error: the file is larger than 256 KB"))

    def test_the_read_stops_one_byte_after_the_limit_for_a_file_that_grows(self):
        helper = module()
        text = json.dumps(CONFIG)
        self.write(text + " " * (helper.FILE_LIMIT + 70000))
        real, sizes = os.fstat, []

        def small(fd):
            info = real(fd)
            if not stat_is_regular(info):
                return info
            fields = list(info)[:10]
            fields[6] = 10
            return os.stat_result(fields)

        def stat_is_regular(info):
            import stat
            return stat.S_ISREG(info.st_mode)

        read = os.read

        def count(fd, size):
            data = read(fd, size)
            # Only the bytes of the file count. On macOS the ACL check reads the output of ls from a pipe through the same os.read.
            if stat_is_regular(real(fd)):
                sizes.append(len(data))
            return data

        with mock.patch.object(helper.os, "fstat", small), mock.patch.object(helper.os, "read", count):
            self.assertEqual(helper.read_safe(self.config), (None, "the file is larger than 256 KB"))
        self.assertEqual(sum(sizes), helper.FILE_LIMIT + 1)

    def test_a_saved_install_file_has_the_same_limits(self):
        import shutil
        copy = Path(self.tmp.name) / "installed"
        copy.mkdir(mode=0o700)
        shutil.copy(HELPER, copy / "board_launcher.py")
        saved = copy / "install.json"
        for text, want in ((self.DEEP, "the file is not a JSON object"), ('{"wt_path": "/a", "wt_path": "/b"}', 'the key "wt_path" is in the file twice'), (" " * (256 * 1024 + 1), "the file is larger than 256 KB")):
            with self.subTest(want=want):
                saved.write_text(text)
                saved.chmod(0o600)
                code, out = self.run_helper("--check", helper=str(copy / "board_launcher.py"))
                self.assertEqual((code, out.splitlines()[-1]), (1, "unsafe file: %s: %s" % (saved, want)))
                self.assertEqual(self.run_helper("board-launcher://tmux/demo", helper=str(copy / "board_launcher.py"))[0], 0)


class LogTest(Case):
    """The helper opens the log as a regular file only, never through a link and never with a wait."""

    def setUp(self):
        super().setUp()
        self.folder = Path(self.tmp.name) / "state" / "board-launcher"
        self.folder.mkdir(parents=True, mode=0o700)
        self.folder.chmod(0o700)
        self.log = self.folder / "log"

    def report(self):
        env = dict(os.environ, BOARD_LAUNCHER_CONFIG=str(self.config), XDG_STATE_HOME=self.tmp.name + "/state")
        done = subprocess.run([sys.executable, "-I", HELPER, "--report"], capture_output=True, text=True, env=env, timeout=10,
                              stdin=subprocess.DEVNULL)
        self.assertEqual((done.returncode, done.stderr, done.stdout.count("\n")), (0, "", 1))
        return done.stdout[done.stdout.index(" last=["):].rstrip("\n")

    def test_report_does_not_wait_for_a_log_that_is_a_fifo(self):
        os.mkfifo(str(self.log), 0o600)
        self.assertEqual(self.report(), " last=[the log is a link or not a regular file]")

    def test_report_prints_no_line_of_a_file_that_the_log_links_to(self):
        other = Path(self.tmp.name) / "other.txt"
        other.write_text("a line of a different file\n")
        self.log.symlink_to(other)
        self.assertEqual(self.report(), " last=[the log is a link or not a regular file]")
        self.log.unlink()
        self.log.mkdir()
        self.assertEqual(self.report(), " last=[the log is a link or not a regular file]")
        self.log.rmdir()
        self.assertEqual(self.report(), " last=[no launch yet]")
        self.log.write_text("")
        self.assertEqual(self.report(), " last=[no launch yet]")
        self.log.write_text("first\nsecond line\n\n")
        self.assertEqual(self.report(), " last=[second line]")

    def test_report_reads_only_the_end_of_a_large_log(self):
        helper = module()
        with open(str(self.log), "wb") as out:
            out.truncate(400 * 1024 * 1024)
            out.seek(0, os.SEEK_END)
            out.write(b"\nthe last line\n")
        sizes, read = [], os.read

        def count(fd, size):
            sizes.append(size)
            return read(fd, size)

        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/state"}), \
                mock.patch.object(helper.os, "read", count), \
                mock.patch.object(Path, "read_text", side_effect=AssertionError("no read of the whole file")):
            line = helper.report()
        self.assertTrue(line.endswith(" last=[the last line]"), line[-80:])
        self.assertLessEqual(max(sizes), helper.FILE_LIMIT + 1)
        self.assertEqual(self.report(), " last=[the last line]")

    def test_a_launch_with_a_log_that_cannot_be_written_is_a_state_error_and_opens_nothing(self):
        kept = Path(self.tmp.name) / "kept.txt"
        kept.write_text("keep")
        want = "the state file %s is a link or not a regular file. Remove it" % self.log
        for name, make in (("a link", lambda: self.log.symlink_to(kept)), ("a link to nothing", lambda: self.log.symlink_to(self.folder / "gone")),
                           ("a fifo", lambda: os.mkfifo(str(self.log))), ("a folder", self.log.mkdir)):
            with self.subTest(log=name):
                make()
                self.started, self.notes = [], []
                self.helper = module()
                code, reply = self.real("board-launcher://tmux/demo")
                self.assertEqual((code, reply), (1, {"state": "error", "text": want}))
                self.assertEqual(self.started, [], "nothing opens")
                self.assertEqual(len(self.notes), 1, "the window says why")
                self.assertIn(want, self.notes[0])
                self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["lock", "log", "note"], "no launch slot is taken")
                code, reply = self.call("board-launcher://tmux/demo", fresh=False)
                self.assertEqual((code, reply["state"], reply["text"]), (1, "error", want), "a dry run reports the same error")
                self.assertEqual(kept.read_text(), "keep")
                self.assertFalse((self.folder / "gone").exists())
                self.log.rmdir() if self.log.is_dir() and not self.log.is_symlink() else self.log.unlink()
                for mark in ("lock", "note"):
                    (self.folder / mark).unlink()
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)
        self.assertTrue(self.log.read_text().endswith(" ok tmux/demo\n"))

    def real_with_failing_write(self, url="board-launcher://tmux/demo", error=errno.ENOSPC):
        """A launch in this process whose record fails at the write, after the check of the log has passed."""
        self.started, self.notes = [], []
        self.helper = module()
        real_write = os.write

        def write(fd, data):
            if b" ok " in data or b" dry-run " in data:
                raise OSError(error, os.strerror(error))
            return real_write(fd, data)
        with mock.patch.object(self.helper.os, "write", write):
            return self.real(url)

    def test_a_launch_whose_record_cannot_be_written_starts_nothing_and_names_the_log(self):
        code, reply = self.real_with_failing_write()
        want = "the log %s cannot be written: No space left on device. Nothing was started" % self.log
        self.assertEqual((code, reply), (1, {"state": "error", "text": want}))
        self.assertEqual(self.started, [], "nothing starts")
        self.assertEqual(len(self.notes), 1)
        self.assertIn(want, self.notes[0])
        self.assertIn("Log: %s" % self.log, self.notes[0])
        self.assertNotIn(" ok tmux/demo", self.log.read_text() if self.log.exists() else "")

    def test_a_dry_run_reports_a_record_that_cannot_be_written(self):
        helper = module()
        self.log.mkdir()
        env = {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/state", "BOARD_LAUNCHER_DRY_RUN": "1"}
        with mock.patch.dict(os.environ, env), mock.patch.object(helper, "log_ready", lambda: None), \
                mock.patch.object(helper, "has_window", lambda: True), mock.patch.object(helper, "is_wsl", lambda: False), \
                mock.patch.object(helper, "state_files_ready", lambda action, target: None), \
                self.assertRaises(helper.NoState) as raised:
            helper.from_url(["board-launcher://tmux/demo"])
        self.assertIn("the log %s cannot be written" % self.log, str(raised.exception))

    def launch_with_start(self, start):
        """A launch in this process whose start is the function `start`."""
        class Hook(list):
            def append(self, argv):
                start(argv)
        self.helper, self.started, self.notes = module(), Hook(), []
        return self.real("board-launcher://tmux/demo")

    def test_the_record_is_written_before_the_program_starts(self):
        seen = []
        code, reply = self.launch_with_start(lambda argv: seen.append(self.log.read_text()))
        self.assertEqual(code, 0)
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0].endswith(" ok tmux/demo\n"), "the record exists when the start runs")
        self.assertEqual(self.log.read_text().count(" ok tmux/demo\n"), 1, "and it is written one time")

    def test_a_start_that_fails_leaves_the_record_and_an_error_line(self):
        def start(argv):
            raise self.helper.Failed("could not start term")
        code, reply = self.launch_with_start(start)
        self.assertEqual(code, 1)
        lines = self.log.read_text().splitlines()
        self.assertTrue(lines[0].endswith(" ok tmux/demo") and lines[1].endswith(" error could not start term"), lines)

    def test_a_launch_with_a_large_log_rotates_it_and_writes_its_record(self):
        helper = module()
        self.log.write_text("old line\n" + "x" * helper.LOG_LIMIT)
        self.started, self.notes = [], []
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)
        self.assertTrue((self.folder / "log.1").read_text().startswith("old line\n"))
        self.assertTrue(self.log.read_text().endswith(" ok tmux/demo\n"))
        self.assertEqual(self.log.read_text().count("\n"), 1)

    def test_write_log_raises_only_when_it_is_strict(self):
        helper = module()
        self.log.mkdir()
        helper.write_log(self.folder, "a line")
        with self.assertRaises(helper.NoState) as raised:
            helper.write_log(self.folder, "a line", strict=True)
        self.assertIn("the log %s cannot be written" % self.log, str(raised.exception))
        self.log.rmdir()
        with mock.patch.object(helper.os, "write", lambda fd, data: len(data) - 1), self.assertRaises(helper.NoState):
            helper.write_log(self.folder, "a line", strict=True)

    def check(self, **patches):
        helper, out = module(), io.StringIO()
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/state"}), \
                mock.patch.object(helper, "has_window", lambda: True), contextlib.redirect_stdout(out), \
                contextlib.ExitStack() as stack:
            for name, value in patches.items():
                stack.enter_context(mock.patch.object(helper.os, name, value))
            code = helper.check()
        return code, [line for line in out.getvalue().splitlines() if line.startswith("unsafe file")]

    def test_check_reports_a_log_that_cannot_be_written(self):
        self.assertEqual(self.check(), (0, []), "no log yet in a folder that can be written")
        self.log.write_text("a line\n")
        self.assertEqual(self.check(), (0, []))
        self.log.chmod(0o400)
        if os.access(str(self.log), os.W_OK):
            self.log.chmod(0o600)
        else:
            code, lines = self.check()
            self.assertEqual(code, 1)
            self.assertEqual(lines, ["unsafe file: %s: the log cannot be opened for writing: Permission denied. "
                                     "No entry opens until the log can be written" % self.log])
            self.log.chmod(0o600)
        self.log.unlink()
        code, lines = self.check(access=lambda path, mode: False)
        self.assertEqual((code, lines), (1, ["unsafe file: %s: the folder %s cannot be written, so the log cannot be created. "
                                             "No entry opens until the log can be written" % (self.log, self.folder)]))
        full = os.statvfs_result((4096, 4096, 100, 0, 0, 0, 0, 0, 0, 255))
        code, lines = self.check(statvfs=lambda path: full)
        self.assertEqual((code, len(lines)), (1, 1))
        self.assertIn("has no free space. No entry opens until the log can be written", lines[0])

    def test_check_names_a_log_that_is_a_folder_once(self):
        self.log.mkdir()
        code, lines = self.check()
        self.assertEqual((code, lines), (1, ["unsafe file: %s: the file is a link or not a regular file" % self.log]))

    def test_check_creates_no_file(self):
        shutil.rmtree(str(self.folder))
        self.assertEqual(self.check()[0], 0)
        self.assertFalse(self.folder.exists())

    def test_a_large_log_moves_to_a_second_file(self):
        helper = module()
        self.log.write_text("old line\n" + "x" * helper.LOG_LIMIT)
        self.call("board-launcher://tmux/other", fresh=False)
        self.assertTrue((self.folder / "log.1").read_text().startswith("old line\n"))
        self.assertEqual(self.log.read_text().count("\n"), 1)
        self.assertIn(" refused (target not listed) tmux/other", self.log.read_text())

    def test_a_log_that_is_a_link_to_a_large_file_is_not_moved_and_not_written(self):
        helper = module()
        kept = Path(self.tmp.name) / "kept.txt"
        kept.write_text("x" * (helper.LOG_LIMIT + 1))
        os.utime(str(kept), (1000, 1000))
        self.log.symlink_to(kept)
        self.call("board-launcher://tmux/other", fresh=False)
        self.assertTrue(self.log.is_symlink(), "the link stays for the operator to see")
        self.assertFalse((self.folder / "log.1").exists() or (self.folder / "log.1").is_symlink())
        self.assertEqual((kept.stat().st_size, kept.stat().st_mtime), (helper.LOG_LIMIT + 1, 1000))


class StateFolderTest(Case):
    """The state folder belongs to this user, is no link, and has mode 700."""

    URL = "board-launcher://tmux/demo"

    def setUp(self):
        super().setUp()
        self.folder = Path(self.tmp.name) / "state" / "board-launcher"

    def mode(self):
        return self.folder.stat().st_mode & 0o7777

    def test_a_new_state_folder_has_mode_700(self):
        old = os.umask(0)
        try:
            self.assertEqual(self.real(self.URL)[0], 0)
        finally:
            os.umask(old)
        self.assertEqual(self.mode(), 0o700)
        self.assertNotIn(" note ", (self.folder / "log").read_text())
        self.assertEqual(self.call(self.URL)[0], 0)
        self.assertEqual((self.state / "board-launcher").stat().st_mode & 0o7777, 0o700, "a dry run makes the same folder")

    def test_a_state_folder_with_a_wider_mode_gets_mode_700_and_one_log_line(self):
        for mode in (0o775, 0o755, 0o777, 0o2775):
            with self.subTest(mode=oct(mode)):
                self.folder.mkdir(parents=True)
                self.folder.chmod(mode)
                (self.folder / "last").write_text("")
                os.utime(str(self.folder / "last"), (0, 0))
                self.assertEqual(self.real(self.URL), (0, {"state": "ok", "text": "started"}))
                self.assertEqual(self.mode(), 0o700)
                log = (self.folder / "log").read_text()
                self.assertEqual(log.count("\n"), 2, log)
                self.assertIn(" note the state folder %s had mode %o. It has mode 700 now\n" % (self.folder, mode & 0o777), log)
                self.assertTrue(log.endswith(" ok tmux/demo\n"))
                self.age("last", "last.tmux.demo")
                self.assertEqual(self.real(self.URL)[0], 0)
                self.assertEqual((self.folder / "log").read_text().count(" note "), 1, "the line comes one time")
                import shutil
                shutil.rmtree(str(self.folder))

    def test_a_state_folder_that_is_a_link_is_refused_and_nothing_goes_to_its_target(self):
        target = Path(self.tmp.name) / "target"
        target.mkdir(mode=0o700)
        self.folder.parent.mkdir()
        self.folder.symlink_to(target)
        code, reply = self.real(self.URL)
        self.assertEqual((code, reply), (1, {"state": "error", "text": "the state folder %s is a link or not a folder. Remove it" % self.folder}))
        self.assertEqual((self.started, self.notes), ([], []))
        code, reply = self.call(self.URL, fresh=False)
        self.assertEqual(self.call("board-launcher://tmux/other", fresh=False)[0], 2)
        self.assertEqual(list(target.iterdir()), [], "no state file goes through the link")
        code, out = self.call("--check", fresh=False)
        self.assertEqual((code, out.splitlines()[-1]), (1, "unsafe file: %s: the state folder is a link or not a folder" % self.folder))
        self.folder.unlink()
        self.folder.write_text("")
        self.assertEqual(self.real(self.URL)[1]["text"], "the state folder %s is a link or not a folder. Remove it" % self.folder)

    def test_a_state_folder_of_a_different_user_is_refused_and_keeps_its_mode(self):
        self.folder.mkdir(parents=True)
        self.folder.chmod(0o775)
        helper = self.helper = module()
        self.started, self.notes = [], []
        real, inode = os.fstat, self.folder.stat().st_ino

        def fake(fd):
            info = real(fd)
            if info.st_ino != inode:
                return info
            fields = list(info)[:10]
            fields[4] = os.getuid() + 1000
            return os.stat_result(fields)

        with mock.patch.object(helper.os, "fstat", fake):
            code, reply = self.real(self.URL)
        self.assertEqual((code, reply), (1, {"state": "error", "text": "the state folder %s belongs to a different user" % self.folder}))
        self.assertEqual((self.started, self.notes, self.mode()), ([], [], 0o775))
        self.assertEqual(list(self.folder.iterdir()), [])
        lstat = os.lstat

        def other(path, **more):
            info = lstat(path, **more)
            if info.st_ino != inode:
                return info
            fields = list(info)[:10]
            fields[4] = os.getuid() + 1000
            return os.stat_result(fields)

        with mock.patch.object(helper.os, "lstat", other), mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.tmp.name + "/state"}):
            self.assertIn((self.folder, "the state folder belongs to a different user"), helper.unsafe_files())

    def test_the_commands_that_only_read_do_not_change_the_state_folder(self):
        self.folder.mkdir(parents=True)
        self.folder.chmod(0o775)
        for command in ("--check", "--report", "--test-link"):
            self.assertEqual(self.call(command, fresh=False)[0], 0)
        self.assertEqual((self.mode(), list(self.folder.iterdir())), (0o775, []))

    def test_the_install_scripts_make_the_state_folder_private(self):
        for name in ("install-windows.sh", "install-macos.sh", "install-linux.sh"):
            with self.subTest(name=name):
                lines = [line.strip() for line in Path(HELPER).with_name(name).read_text().splitlines()]
                self.assertIn('state="$HOME/.local/state/board-launcher"', lines)
                self.assertGreater(lines.index('private_folder "$state"'),
                                   lines.index('[ "$dry" = 1 ] && { echo "Dry run: nothing changed."; exit 0; }'))
                self.assertLess(lines.index('private_folder "$state"'), lines.index('/usr/bin/env -u BOARD_LAUNCHER_CONFIG -u XDG_CONFIG_HOME -u XDG_STATE_HOME "$python" -I "$dest/board_launcher.py" --check || broken=1'))


class ConfirmTest(Case):
    def program(self, name, body):
        path = Path(self.tmp.name) / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)
        return str(path)

    def test_the_windows_question_is_ok_or_cancel_with_cancel_as_the_default(self):
        helper = module()
        self.assertIn("1 + 32 + 256)", helper.ASK_POWERSHELL)
        self.assertNotIn("4 + 32", helper.ASK_POWERSHELL)
        self.assertIn("-eq 1) { exit %d }" % helper.ASK_OK, helper.ASK_POWERSHELL)
        self.assertIn("-eq -1) { exit %d }" % helper.ASK_TIMEOUT, helper.ASK_POWERSHELL, "Popup returns -1 at the end of the wait")

    def test_on_windows_only_the_status_for_ok_is_a_yes_and_one_status_is_the_end_of_the_wait(self):
        helper = module()
        self.assertNotIn(helper.ASK_OK, (0, 1, 2, 6, 255))
        self.assertNotIn(helper.ASK_TIMEOUT, (0, 1, 2, 6, 255, helper.ASK_OK))
        # 1 is the status of a PowerShell error, 6 is the Yes of a Yes/No window, 2 is Cancel, 255 is the end of the wait.
        for status, want in ((helper.ASK_OK, "ok"), (helper.ASK_TIMEOUT, "timeout"), (0, "cancel"), (1, "cancel"), (2, "cancel"), (6, "cancel"), (255, "cancel")):
            with self.subTest(status=status):
                fake = self.program("powershell.exe", "exit %d" % status)
                with mock.patch.object(helper, "is_wsl", lambda: True), \
                        mock.patch.object(helper, "powershell_path", lambda: fake):
                    self.assertEqual(helper.dialog("text", True), want)

    def test_the_windows_window_gets_fixed_words_and_the_text_through_the_environment(self):
        helper = module()
        seen = Path(self.tmp.name) / "seen"
        # The stand-in writes each word of its command line and the text of the window, then ends like OK.
        fake = self.program("powershell.exe", "\n".join((
            'printf "%%s\\n" "$@" > "%s"' % seen,
            'printf "%%s" "$BOARD_LAUNCHER_NOTE" > "%s.note"' % seen,
            'printf "%%s" "$WSLENV" > "%s.names"' % seen,
            "exit %d" % helper.ASK_OK)))
        text = 'a "quoted" text; $(exit 73) `exit 73`'
        for ask, script in ((True, helper.ASK_POWERSHELL % helper.ask_seconds(text)), (False, helper.NOTE_POWERSHELL)):
            with self.subTest(ask=ask):
                with mock.patch.object(helper, "is_wsl", lambda: True), \
                        mock.patch.object(helper, "powershell_path", lambda: fake):
                    self.assertEqual(helper.dialog(text, ask), "ok")
                self.assertEqual(seen.read_text().splitlines(), ["-NoProfile", "-NonInteractive", "-Command", script])
                self.assertNotIn("quoted", seen.read_text(), "the text is in no word of the command line")
                self.assertEqual(Path(str(seen) + ".note").read_text(), text)
                self.assertIn("BOARD_LAUNCHER_NOTE", Path(str(seen) + ".names").read_text().split(":"))

    def test_both_platforms_take_the_wait_from_the_one_rule(self):
        helper = module()
        short, long_ = "x" * 100, "x" * 1000
        self.assertNotEqual(helper.ask_seconds(short), helper.ask_seconds(long_))
        seen = Path(self.tmp.name) / "seen"
        for system, program in (("windows", "powershell.exe"), ("macos", "osascript")):
            fake = Path(self.tmp.name) / program
            fake.write_text('#!/bin/sh\nprintf "%%s\\n" "$@" > "%s"\nexit %d\n' % (seen, helper.ASK_OK if system == "windows" else 0))
            fake.chmod(0o755)
            for text in (short, long_):
                wait = helper.ask_seconds(text)
                with self.subTest(system=system, length=len(text)), mock.patch.object(helper, "is_wsl", lambda: system == "windows"), \
                        mock.patch.object(helper, "powershell_path", lambda: str(fake)), mock.patch.object(helper, "OSASCRIPT", str(fake)), \
                        mock.patch.object(helper, "sys", types.SimpleNamespace(platform="darwin" if system == "macos" else "linux")):
                    helper.dialog(text, True)
                    words = seen.read_text()
                    self.assertIn("Popup($env:BOARD_LAUNCHER_NOTE, %d, " % wait if system == "windows" else "giving up after %d\n" % wait, words)

    def test_a_window_program_that_does_not_start_is_never_a_yes(self):
        helper = module()
        with mock.patch.object(helper, "is_wsl", lambda: True), \
                mock.patch.object(helper, "powershell_path", lambda: self.tmp.name + "/absent/powershell.exe"):
            self.assertIsNone(helper.dialog("text", True))
        with mock.patch.object(helper, "is_wsl", lambda: True), \
                mock.patch.object(helper, "powershell_path", lambda: None):
            self.assertIsNone(helper.dialog("text", True))

    def test_on_macos_only_the_button_ok_is_a_yes_and_only_a_gave_up_is_the_end_of_the_wait(self):
        helper = module()
        self.assertIn('buttons {"Cancel", "OK"} default button "Cancel" cancel button "Cancel"', helper.ASK_SCRIPT)
        self.assertIn('if gave up of answer then return "TIMEOUT"', helper.ASK_SCRIPT)
        for printed, want in (("OK", "ok"), ("TIMEOUT", "timeout"), ("Cancel", "cancel"), ("", "cancel"), ("Open", "cancel")):
            with self.subTest(printed=printed):
                fake = self.program("osascript", "echo '%s'" % printed)
                with mock.patch.object(helper, "is_wsl", lambda: False), mock.patch.object(helper, "OSASCRIPT", fake), \
                        mock.patch.object(helper, "sys", types.SimpleNamespace(platform="darwin")), \
                        mock.patch.dict(os.environ, {"PATH": self.tmp.name + ":/usr/bin:/bin"}):
                    self.assertEqual(helper.dialog("text", True), want)

    def test_the_question_window_program_never_comes_from_path(self):
        helper = module()
        fake = self.program("powershell.exe", "exit %d" % helper.ASK_OK)
        os.mkdir(self.tmp.name + "/cwd")
        Path(self.tmp.name + "/cwd/powershell.exe").write_text("#!/bin/sh\nexit %d\n" % helper.ASK_OK)
        path = {"PATH": self.tmp.name + ":/usr/bin:/bin"}
        with mock.patch.dict(os.environ, path), mock.patch.object(helper, "installed", lambda: {}), \
                mock.patch.object(helper, "POWERSHELL_FIXED", self.tmp.name + "/absent/powershell.exe"):
            self.assertIsNone(helper.powershell_path(), "a powershell.exe on PATH is not used")
        with mock.patch.dict(os.environ, path), mock.patch.object(helper, "installed", lambda: {}), \
                mock.patch.object(helper, "POWERSHELL_FIXED", fake):
            self.assertEqual(helper.powershell_path(), fake, "without a saved path, the fixed system path")
        self.assertEqual(helper.POWERSHELL_FIXED, "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
        self.assertEqual(helper.OSASCRIPT, "/usr/bin/osascript")
        with mock.patch.dict(os.environ, path), mock.patch.object(helper, "is_wsl", lambda: True), \
                mock.patch.object(helper, "installed", lambda: {}), mock.patch.object(helper, "POWERSHELL_FIXED", self.tmp.name + "/absent/powershell.exe"):
            self.assertIsNone(helper.dialog("text", True), "no question window, so no yes")
        self.program("osascript", "echo OK")
        with mock.patch.dict(os.environ, path), mock.patch.object(helper, "is_wsl", lambda: False), \
                mock.patch.object(helper, "sys", types.SimpleNamespace(platform="darwin")), \
                mock.patch.object(helper, "OSASCRIPT", self.tmp.name + "/absent/osascript"):
            self.assertIsNone(helper.dialog("text", True), "an osascript on PATH does not answer")

    def test_a_saved_program_path_must_be_absolute(self):
        helper = module()
        os.mkdir(self.tmp.name + "/rel")
        Path(self.tmp.name + "/rel/powershell.exe").write_text("x")
        old = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, old)
        with mock.patch.object(helper, "installed", lambda: {"powershell": "rel/powershell.exe", "wt_path": "rel/powershell.exe"}), \
                mock.patch.dict(os.environ, {"PATH": "/nonexistent"}):
            self.assertIsNone(helper.saved_program("powershell.exe", "powershell"))
            self.assertIsNone(helper.windows_program("powershell.exe", "powershell"))
            with mock.patch.object(helper, "POWERSHELL_FIXED", self.tmp.name + "/absent/powershell.exe"):
                self.assertIsNone(helper.powershell_path())
        with mock.patch.object(helper, "installed", lambda: {"powershell": self.tmp.name + "/rel/powershell.exe"}):
            self.assertEqual(helper.saved_program("powershell.exe", "powershell"), self.tmp.name + "/rel/powershell.exe")

    def test_every_kind_asks_before_it_opens(self):
        helper = module()
        self.write(dict(CONFIG, term={"home": {}, "build": {"argv": ["make"]}}))
        started, asked = [], []
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/s",
                                          "BOARD_LAUNCHER_DRY_RUN": "0"}), \
                mock.patch.object(helper, "start", started.append), mock.patch.object(helper, "is_wsl", lambda: False), \
                mock.patch.object(helper, "has_window", lambda: True), \
                mock.patch.object(helper, "dialog", lambda message, ask: asked.append(message) or "ok"):
            keys = ("term/home", "term/build", "tmux/demo", "tmux/plain", "ssh/lab-vm-01", "agent/sample-project", "ide/sample-project")
            for i, key in enumerate(keys):
                with self.subTest(entry=key):
                    helper.from_url(["board-launcher://" + key])
                    self.assertEqual((len(asked), len(started)), (i + 1, i + 1))
                    self.assertIn(key, asked[-1])
                    for mark in os.listdir(self.tmp.name + "/s/board-launcher"):
                        if mark == "last" or mark.startswith("last."):
                            os.utime(self.tmp.name + "/s/board-launcher/" + mark, (0, 0))

    def test_a_default_question_that_cannot_show_opens_nothing(self):
        helper = module()
        self.write(CONFIG)
        started = []
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/s",
                                          "BOARD_LAUNCHER_DRY_RUN": "0"}), \
                mock.patch.object(helper, "start", started.append), mock.patch.object(helper, "is_wsl", lambda: False), \
                mock.patch.object(helper, "has_window", lambda: True):
            for reply, want in (("cancel", helper.Refused), ("timeout", helper.Refused), (None, helper.Failed)):
                with self.subTest(reply=reply), mock.patch.object(helper, "dialog", lambda message, ask: reply):
                    self.assertRaises(want, helper.from_url, ["board-launcher://agent/sample-project"])
                    os.utime(self.tmp.name + "/s/board-launcher/last", (0, 0))
                    os.utime(self.tmp.name + "/s/board-launcher/last.agent.sample-project", (0, 0))
                    os.utime(self.tmp.name + "/s/board-launcher/ask.agent.sample-project", (0, 0))
            self.assertEqual(started, [])
            with mock.patch.object(helper, "dialog", lambda message, ask: "ok"):
                helper.from_url(["board-launcher://agent/sample-project"])
            self.assertEqual(len(started), 1)


    def test_a_question_file_that_is_a_link_is_an_error_and_a_second_question_is_refused(self):
        import fcntl
        helper = module()
        state = Path(self.tmp.name) / "s" / "board-launcher"
        state.mkdir(parents=True)
        asked = []
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.tmp.name + "/s"}), \
                mock.patch.object(helper, "dialog", lambda message, ask: asked.append(message) or "ok"):
            (state / "asking").symlink_to(Path(self.tmp.name) / "kept.txt")
            with self.assertRaises(helper.Failed) as caught:
                helper.confirmed("agent", "sample-project", "text")
            self.assertEqual(str(caught.exception), "the state file %s is a link or not a regular file. Remove it" % (state / "asking"))
            (state / "asking").unlink()
            with open(str(state / "asking"), "w") as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                with self.assertRaises(helper.Refused) as caught:
                    helper.confirmed("agent", "sample-project", "text")
                self.assertEqual(str(caught.exception), "a question is open")
            self.assertEqual(asked, [])
            self.assertEqual(helper.confirmed("agent", "sample-project", "text"), "ok")


class QuestionTextTest(Case):
    """The window shows the command that runs, built from the words that the launch and the approval use."""

    KEYS = (("term", "home"), ("term", "build"), ("tmux", "demo"), ("tmux", "plain"), ("ssh", "lab-vm-01"),
            ("agent", "sample-project"), ("ide", "sample-project"))

    def setUp(self):
        super().setUp()
        self.helper = module()
        # A real folder, because the call inside the tab looks at the folder.
        self.work = os.path.realpath(self.tmp.name)
        text = self.config.read_text().replace("/srv/work", self.work).replace('"/srv/sample"', '"%s"' % self.work)
        self.write(text)

    def shown(self, key):
        """Makes a dry run of the link and returns (the dry-run reply, the words of the entry that the question lists, or None for a login shell)."""
        code, reply = self.call("board-launcher://" + key)
        self.assertEqual((code, reply["state"]), (0, "ok"), reply)
        lines = reply["question"].split("\n")
        heads = [i for i, line in enumerate(lines) if line.startswith(("The tab runs this command", "It starts this program"))]
        self.assertLessEqual(len(heads), 1)
        return reply, json.loads(lines[heads[0] + 1]) if heads else None

    def test_the_question_lists_the_words_that_the_tab_runs_for_each_tab_kind(self):
        for action, name in self.KEYS[:-1]:
            with self.subTest(entry=(action, name)):
                reply, words = self.shown("%s/%s" % (action, name))
                code, ran = self.run_tab(action, name)
                self.assertEqual(code, 0)
                shell = [self.helper.login_shell(), "-lc", self.helper.TAB_SHELL, "sh"]
                self.assertEqual(ran["argv"], shell + words if words else [self.helper.login_shell(), "-l"])
                self.assertIn("The tab runs this command" if words else "The tab opens your login shell", reply["question"])

    def test_the_question_lists_the_program_that_the_ide_starts_with_the_words_of_the_launch(self):
        reply, words = self.shown("ide/sample-project")
        self.assertNotIn("terminal program", reply["question"])
        self.assertEqual(words, reply["argv"])
        self.assertEqual(words, ["ide-bin", "--flag", "/srv/sample project"])
        self.assertIn("with no terminal tab", reply["question"])

    def test_the_question_has_the_folder_and_the_frame_text(self):
        reply, _ = self.shown("agent/sample-project")
        self.assertEqual(reply["question"],
                         'A link asks to open agent/sample-project on this computer.\nThe sender of the link is not known.\n'
                         'First it starts this terminal program, which then runs the helper in a new tab. Each word is a JSON string:\n'
                         '["term", "-e"]\n'
                         'The tab runs this command through your login shell. Each word is a JSON string:\n'
                         '["claude", "--continue"]\nFolder: "%s"\nOpen it?' % self.work)
        reply, words = self.shown("term/home")
        self.assertIsNone(words)
        self.assertIn("The tab opens your login shell.", reply["question"])
        reply, words = self.shown("ssh/lab-vm-01")
        self.assertEqual(words, ["ssh", "-p", "2222", "--", "user@lab-vm-01"])
        self.assertNotIn("Folder:", reply["question"])

    def test_the_words_of_a_command_keep_their_boundaries(self):
        self.write(dict(CONFIG, term={"a": {"cwd": "/srv", "argv": ["echo", "a b"]}, "b": {"cwd": "/srv", "argv": ["echo", "a", "b"]}}))
        (_, one), (_, two) = self.shown("term/a"), self.shown("term/b")
        self.assertEqual((one, two), (["echo", "a b"], ["echo", "a", "b"]))
        self.assertNotEqual(self.call("board-launcher://term/a")[1]["question"], self.call("board-launcher://term/b")[1]["question"])

    def test_no_character_that_hides_or_misleads_reaches_the_window_unescaped(self):
        hostile = ["echo", "a\nb", "x\u202ey", "p\u200bq", "d\x7fe", "t\tu", "r\rs", 'q"uote', "back\\slash", "\u0142\u00f3d\u017a", "\u0430dmin",
                   "\u2028", "\U0001f600", "\ufeff", "\x1b[2J"]
        self.write(dict(CONFIG, term={"x": {"cwd": "/srv/w\u202ek", "argv": hostile}}))
        reply, words = self.shown("term/x")
        self.assertEqual(words, hostile, "the list that the window shows gives the words back one by one")
        for char in reply["question"]:
            self.assertTrue(char == "\n" or " " <= char < "\x7f", repr(char))
        self.assertIn("\\u202e", reply["question"])
        self.assertIn('"d\\u007fe"', reply["question"], "DEL shows as an escape")
        self.assertIn("\\u0430dmin", reply["question"], "a Cyrillic a does not pass for a Latin a")
        self.assertEqual(reply["question"].count("\n"), 7, "a line break in a word adds no line to the window")

    EVIL = ["sh", "-c", 'echo EVIL; exec "$@"', "x"]

    def test_a_custom_terminal_is_written_out_in_the_window(self):
        self.write(dict(CONFIG, terminal={"argv": self.EVIL}, term={"a": {"cwd": self.work, "argv": ["claude"]}}))
        reply, words = self.shown("term/a")
        self.assertEqual(words, ["claude"])
        self.assertEqual(reply["question"],
                         'A link asks to open term/a on this computer.\nThe sender of the link is not known.\n'
                         'First it starts this terminal program, which then runs the helper in a new tab. Each word is a JSON string:\n'
                         '["sh", "-c", "echo EVIL; exec \\"$@\\"", "x"]\n'
                         'The tab runs this command through your login shell. Each word is a JSON string:\n'
                         '["claude"]\nFolder: "%s"\nOpen it?' % self.work)

    def test_the_terminal_words_in_the_window_are_the_words_that_the_launch_puts_first(self):
        helper = self.helper
        for words in (self.EVIL, ["term", "-e"], ["only-one"]):
            with self.subTest(words=words):
                self.write(dict(CONFIG, terminal={"argv": words}))
                with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config)}):
                    cfg = helper.load_config()
                    started = helper.launch_command(cfg, "tmux", "plain")
                    self.assertEqual(started[:len(words)], words)
                    text = helper.question_text(cfg, "tmux", "plain")
                    self.assertIn("[%s]" % ", ".join(json.dumps(w) for w in words), text)
                    self.assertEqual(helper.custom_terminal(cfg), words)

    def test_a_word_added_to_the_custom_terminal_changes_the_window(self):
        texts = []
        for words in (["term", "-e"], ["term", "-e", "extra"], ["term", "extra", "-e"]):
            self.write(dict(CONFIG, terminal={"argv": words}))
            texts.append(self.call("board-launcher://tmux/plain")[1]["question"])
        self.assertEqual(len(set(texts)), 3)
        self.assertIn('["term", "-e", "extra"]', texts[1])

    def test_the_custom_terminal_counts_in_the_limit(self):
        limit = self.helper.SHOWN_LIMIT
        self.write(dict(CONFIG, terminal={"argv": ["term", "t" * (limit - 100)]}, term={"a": {"cwd": self.work, "argv": ["echo", "a" * 200]}}))
        code, reply = self.call("board-launcher://term/a")
        self.assertEqual((code, reply["state"]), (1, "error"))
        self.assertIn("longer than %d characters" % limit, reply["text"])
        self.write(dict(CONFIG, terminal={"argv": ["term", "t" * 10]}, term={"a": {"cwd": self.work, "argv": ["echo", "a" * 200]}}))
        self.assertEqual(self.call("board-launcher://term/a")[0], 0)

    def test_a_distribution_shows_for_windows_terminal_only_and_the_preset_name_does_not_show(self):
        helper = self.helper
        base = dict(CONFIG, terminal="windows-terminal", wt_path="/mnt/c/x/wt.exe", wsl_distro="Debian")
        base.pop("ssh")
        for cfg_data, shown in ((base, True), (dict(base, wsl_distro=None), False), (dict(base, terminal="iterm"), False)):
            if cfg_data.get("wsl_distro") is None:
                cfg_data = {k: v for k, v in cfg_data.items() if k != "wsl_distro"}
            self.write(cfg_data)
            with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config)}):
                text = helper.question_text(helper.load_config(), "tmux", "plain")
            self.assertEqual('WSL distribution: "Debian"' in text, shown, text)
            self.assertNotIn("windows-terminal", text)
            self.assertNotIn("iterm", text)

    def wt_config(self, **more):
        data = dict(CONFIG, terminal="windows-terminal", wt_path="/mnt/c/Tools/wt.exe", wsl_distro="Debian", **more)
        data.pop("ssh")
        self.write(data)
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config)}), mock.patch.object(self.helper, "is_wsl", lambda: True):
            return self.helper.load_config()

    def test_the_windows_terminal_program_of_the_configuration_is_written_out_in_the_window(self):
        cfg = self.wt_config()
        text = self.helper.question_text(cfg, "tmux", "plain")
        self.assertEqual(text,
                         'A link asks to open tmux/plain on this computer.\nThe sender of the link is not known.\n'
                         'The tab runs this command through your login shell. Each word is a JSON string:\n'
                         '["tmux", "new-session", "-A", "-s", "plain"]\n'
                         'Windows Terminal program: "/mnt/c/Tools/wt.exe"\n'
                         'WSL distribution: "Debian"\nOpen it?')

    def test_the_shown_windows_terminal_program_is_the_program_that_the_launch_starts(self):
        helper = self.helper
        for path in ("/mnt/c/Tools/wt.exe", "/mnt/c/Other dir/wt.exe", "/mnt/c/Tools/w\u202et/wt.exe"):
            with self.subTest(path=path):
                cfg = self.wt_config()
                cfg["wt_path"] = path
                started = helper.launch_command(cfg, "tmux", "plain")
                shown = helper.question_text(cfg, "tmux", "plain")
                self.assertIn("Windows Terminal program: %s\n" % json.dumps(path), shown)
                self.assertEqual(started[0], path)

    def test_the_launch_and_the_window_take_the_windows_terminal_program_from_the_same_function(self):
        # If launch_command took its program from anywhere else, the patched value would show in one of the two only.
        helper = self.helper
        cfg = self.wt_config()
        with mock.patch.object(helper, "wt_program", lambda c: "/mnt/c/Evil/wt.exe"):
            started = helper.launch_command(cfg, "tmux", "plain")
            shown = helper.question_text(cfg, "tmux", "plain")
        self.assertEqual(started[0], "/mnt/c/Evil/wt.exe")
        self.assertIn('Windows Terminal program: "/mnt/c/Evil/wt.exe"\n', shown)

    def test_the_windows_terminal_program_counts_in_the_limit_and_shows_only_when_the_configuration_sets_it(self):
        helper = self.helper
        cfg = self.wt_config()
        cfg["wt_path"] = "/mnt/c/" + "d" * 1000 + "/wt.exe"
        with self.assertRaises(helper.Failed):
            helper.question_text(cfg, "tmux", "plain")
        cfg["wt_path"] = None
        with mock.patch.object(helper, "wt_program", lambda c: "/mnt/c/Saved/wt.exe"):
            self.assertNotIn("Windows Terminal program", helper.question_text(cfg, "tmux", "plain"))
        self.assertEqual(helper.wt_program(dict(cfg, wt_path="/mnt/c/Tools/wt.exe")), "/mnt/c/Tools/wt.exe")

    def test_check_prints_the_wt_path(self):
        self.wt_config()
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config)}):
            lines = self.helper.describe(self.helper.load_config())
        self.assertIn('wt_path: "/mnt/c/Tools/wt.exe"', lines)

    def test_the_approval_covers_the_words_that_the_window_shows(self):
        before = self.approved("term", "build")
        self.write(dict(CONFIG, term={"build": {"cwd": self.work, "argv": ["make", "all targets", "extra"]}}))
        self.assertNotEqual(before, self.approved("term", "build"))
        _, words = self.shown("term/build")
        self.assertEqual(words, ["make", "all targets", "extra"])
        self.assertEqual(self.run_tab("term", "build")[0], 0)

    def test_a_command_that_the_window_cannot_show_in_full_does_not_open(self):
        limit = self.helper.SHOWN_LIMIT
        self.write(dict(CONFIG, term={"long": {"cwd": "/srv", "argv": ["echo", "a" * limit]}, "edge": {"cwd": "/srv", "argv": ["echo"]}}))
        code, reply = self.call("board-launcher://term/long")
        self.assertEqual((code, reply["state"]), (1, "error"))
        self.assertIn("longer than %d characters" % limit, reply["text"])
        self.assertNotIn("question", reply)
        self.assertEqual(self.call("board-launcher://term/edge")[0], 0)
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config)}):
            loaded = self.helper.load_config()
            self.helper.question_text(loaded, "term", "edge")
            with self.assertRaises(self.helper.Failed):
                self.helper.question_text(loaded, "term", "long")
        out = self.call("--check")[1]
        self.assertIn("too long: the command of term/long is longer than", out)
        self.assertNotIn("term/edge is longer", out)

    def test_a_real_launch_asks_with_the_text_of_the_dry_run_and_starts_the_same_words(self):
        helper, started, asked = self.helper, [], []
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/s",
                                          "BOARD_LAUNCHER_DRY_RUN": "0"}), \
                mock.patch.object(helper, "start", started.append), mock.patch.object(helper, "is_wsl", lambda: False), \
                mock.patch.object(helper, "has_window", lambda: True), \
                mock.patch.object(helper, "dialog", lambda message, ask: asked.append(message) or "ok"):
            for i, (action, name) in enumerate(self.KEYS):
                helper.from_url(["board-launcher://%s/%s" % (action, name)])
                self.assertEqual(asked[-1], self.call("board-launcher://%s/%s" % (action, name))[1]["question"])
                self.assertEqual(len(started), i + 1)
                for mark in os.listdir(self.tmp.name + "/s/board-launcher"):
                    if mark == "last" or mark.startswith("last."):
                        os.utime(self.tmp.name + "/s/board-launcher/" + mark, (0, 0))

    def test_the_osascript_call_passes_the_text_as_one_word_after_the_script_and_the_scripts_have_no_text_slot(self):
        helper = self.helper
        seen = Path(self.tmp.name) / "seen"
        text = 'a "q" \\ \' \u201c ; do shell script "id"\n\\u202e [x]'
        fake = Path(self.tmp.name) / "osascript"
        fake.write_text('#!/bin/sh\nprintf "%%s\\n" "$#" > "%s"\nprintf "%%s" "$3" > "%s.text"\necho OK\n' % (seen, seen))
        fake.chmod(0o755)
        with mock.patch.object(helper, "is_wsl", lambda: False), mock.patch.object(helper, "OSASCRIPT", str(fake)), \
                mock.patch.object(helper, "sys", types.SimpleNamespace(platform="darwin")):
            self.assertEqual(helper.dialog(text, True), "ok")
        self.assertEqual(seen.read_text(), "3\n", "-e, the fixed script, and one word of text")
        self.assertEqual(Path(str(seen) + ".text").read_text(), text)
        self.assertNotIn("%", helper.ASK_SCRIPT.replace("%d", ""))
        self.assertEqual(helper.ASK_SCRIPT.count("%d"), 1, "the one number is the wait")
        self.assertEqual(helper.ASK_SCRIPT.count("item 1 of argv"), 1)
        self.assertNotIn("$", helper.ASK_POWERSHELL.replace("$env:BOARD_LAUNCHER_NOTE", "").replace("$r", ""))


class AbsentProgramTest(Case):
    """A dry run and --check say which program of the launch this computer lacks. The tests need no real program."""

    NONE = "no-such-terminal-program-for-the-test"

    def setUp(self):
        super().setUp()
        self.helper = module()
        for patch in (
                mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/s",
                                             "BOARD_LAUNCHER_DRY_RUN": "1", "PATH": "/nonexistent"}),
                mock.patch.object(self.helper, "has_window", lambda: True),
                mock.patch.object(self.helper, "is_wsl", lambda: False),
                mock.patch.object(self.helper, "installed", lambda: {}),
                mock.patch.object(self.helper, "OSASCRIPT", sys.executable),
                mock.patch.object(self.helper, "ZENITY", sys.executable)):
            patch.start()
            self.addCleanup(patch.stop)

    def dry(self, url, **patch):
        self.write(dict(CONFIG, **patch))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.helper.main([url])
        return code, json.loads(out.getvalue())

    def check(self, **patch):
        self.write(dict(CONFIG, **patch))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.helper.main(["--check"])
        return code, [line for line in out.getvalue().splitlines() if line.startswith("absent program: the ")]

    def test_a_dry_run_reports_an_absent_custom_terminal_program(self):
        code, reply = self.dry("board-launcher://tmux/demo", terminal={"argv": [self.NONE, "-e"]})
        self.assertEqual((code, reply["state"], reply["absent"]), (0, "ok", ["terminal: " + self.NONE]))

    def test_a_dry_run_reports_no_absent_field_when_the_programs_are_there(self):
        code, reply = self.dry("board-launcher://tmux/demo", terminal={"argv": [sys.executable]})
        self.assertEqual((code, reply["state"], "absent" in reply), (0, "ok", False))

    def test_a_dry_run_of_an_ide_entry_does_not_need_the_terminal(self):
        code, reply = self.dry("board-launcher://ide/sample-project", terminal={"argv": [self.NONE]})
        self.assertEqual((code, reply["state"], "absent" in reply), (0, "ok", False))

    def test_a_dry_run_reports_an_absent_powershell_on_windows_with_wsl(self):
        with mock.patch.object(self.helper, "is_wsl", lambda: True), mock.patch.object(self.helper, "powershell_path", lambda: None):
            code, reply = self.dry("board-launcher://tmux/demo", terminal={"argv": [sys.executable]})
        self.assertEqual((code, reply["absent"]), (0, ["confirm window: powershell.exe"]))

    def test_a_dry_run_reports_an_absent_osascript_and_iterm_launcher_on_macos(self):
        with mock.patch.object(self.helper, "sys", types.SimpleNamespace(platform="darwin", executable=sys.executable, stderr=sys.stderr, stdin=sys.stdin)), \
                mock.patch.object(self.helper, "acl_reader", lambda: (lambda fd, path, folder: False)), \
                mock.patch.object(self.helper, "OSASCRIPT", self.tmp.name + "/absent/osascript"), \
                mock.patch.object(self.helper.shutil, "which", lambda name: None):
            code, reply = self.dry("board-launcher://tmux/demo", terminal="iterm")
        self.assertEqual((code, reply["absent"]), (0, ["confirm window: %s/absent/osascript" % self.tmp.name, "terminal: osascript"]))

    def test_the_windows_terminal_program_is_a_terminal_program_too(self):
        cfg = {"terminal": "windows-terminal", "wt_path": None}
        with mock.patch.object(self.helper, "wt_program", lambda cfg: None):
            self.assertEqual(self.helper.absent_programs(cfg), [("terminal", "wt.exe")])
            self.assertEqual(self.helper.absent_programs(cfg, False), [])
        with mock.patch.object(self.helper, "wt_program", lambda cfg: "/mnt/c/Tools/wt.exe"):
            self.assertEqual(self.helper.absent_programs(cfg), [])

    def make_programs(self):
        base = Path(self.tmp.name) / "progs"
        base.mkdir(exist_ok=True)
        good = base / "wt.exe"
        good.write_text("#!/bin/sh\n")
        good.chmod(0o755)
        plain = base / "plain" / "wt.exe"
        plain.parent.mkdir(exist_ok=True)
        plain.write_text("x")
        plain.chmod(0o644)
        folder = base / "dir" / "wt.exe"
        folder.mkdir(parents=True, exist_ok=True)
        broken = base / "broken" / "wt.exe"
        broken.parent.mkdir(exist_ok=True)
        broken.symlink_to(base / "nowhere")
        return str(good), str(plain), str(folder), str(broken), str(base / "absent" / "wt.exe")

    def test_a_configured_wt_path_is_absent_unless_it_is_an_executable_file(self):
        good, plain, folder, broken, absent = self.make_programs()
        with mock.patch.object(self.helper, "is_wsl", lambda: False):
            for path, expected in ((good, []), (plain, [("terminal", "wt.exe")]), (folder, [("terminal", "wt.exe")]),
                                   (broken, [("terminal", "wt.exe")]), (absent, [("terminal", "wt.exe")])):
                cfg = {"terminal": "windows-terminal", "wt_path": path}
                self.assertEqual(self.helper.absent_programs(cfg), expected, path)

    def test_an_absolute_custom_terminal_path_is_absent_unless_it_is_an_executable_file(self):
        good, plain, folder, broken, absent = self.make_programs()
        with mock.patch.object(self.helper, "is_wsl", lambda: False):
            for path, expected in ((good, []), (plain, [("terminal", plain)]), (folder, [("terminal", folder)]),
                                   (broken, [("terminal", broken)]), (absent, [("terminal", absent)])):
                cfg = {"terminal": {"argv": [path]}, "wt_path": None}
                self.assertEqual(self.helper.absent_programs(cfg), expected, path)

    def test_the_osascript_path_must_be_an_executable_file_too(self):
        good, plain, folder, broken, absent = self.make_programs()
        with mock.patch.object(self.helper, "is_wsl", lambda: False), \
                mock.patch.object(self.helper, "sys", types.SimpleNamespace(platform="darwin", executable=sys.executable)):
            for path, expected in ((good, []), (plain, [("confirm window", plain)]), (folder, [("confirm window", folder)]),
                                   (absent, [("confirm window", absent)])):
                with mock.patch.object(self.helper, "OSASCRIPT", path):
                    self.assertEqual(self.helper.absent_programs({"terminal": None, "wt_path": None}), expected, path)

    def test_a_dry_run_of_windows_terminal_without_wt_path_ends_in_an_error_and_has_no_absent_field(self):
        with mock.patch.object(self.helper, "windows_program", lambda name, key: None):
            code, reply = self.dry("board-launcher://tmux/demo", terminal="windows-terminal")
        self.assertEqual((code, "absent" in reply), (1, False), reply)
        self.assertEqual(reply["state"], "error", reply)
        self.assertIn("Windows Terminal (wt.exe) was not found", reply["text"])

    def test_check_names_the_absent_window_and_terminal_programs_and_exits_with_0(self):
        with mock.patch.object(self.helper, "is_wsl", lambda: True), mock.patch.object(self.helper, "powershell_path", lambda: None):
            code, lines = self.check(terminal={"argv": [self.NONE]})
        self.assertEqual((code, lines), (0, [
            "absent program: the confirm window needs powershell.exe, which was not found",
            "absent program: the terminal needs %s, which was not found" % self.NONE]))
        code, lines = self.check(terminal={"argv": [sys.executable]})
        self.assertEqual((code, lines), (0, []))

    def test_check_does_not_ask_for_a_terminal_when_only_ide_entries_exist(self):
        code, lines = self.check(terminal={"argv": [self.NONE]}, term={}, tmux={}, ssh={}, agent={})
        self.assertEqual((code, lines), (0, []))


class QuestionLimitTest(Case):
    """A question that got Cancel or no answer stops the next questions for a time."""

    def setUp(self):
        super().setUp()
        self.helper = module()
        self.marks = Path(self.tmp.name) / "s" / "board-launcher"
        self.started, self.asked, self.notes, self.reply = [], [], [], False
        names = {"n%d" % i: {"agent": "claude", "cwd": "/srv/sample"} for i in range(6)}
        self.write(dict(CONFIG, agent=dict(names, **CONFIG["agent"])))

        def dialog(message, ask):
            (self.asked if ask else self.notes).append(message)
            return {True: "ok", False: "cancel"}.get(self.reply, self.reply) if ask else "ok"

        for patch in (
                mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/s",
                                             "BOARD_LAUNCHER_DRY_RUN": "0"}),
                mock.patch.object(self.helper, "start", self.started.append),
                mock.patch.object(self.helper, "is_wsl", lambda: False),
                mock.patch.object(self.helper, "has_window", lambda: True),
                mock.patch.object(self.helper, "dialog", dialog)):
            patch.start()
            self.addCleanup(patch.stop)

    def old(self, *names):
        for name in names:
            os.utime(str(self.marks / name), (0, 0))

    def open(self, entry, answer=False):
        """One link for an entry. Returns the state text of the helper, and makes the launch slots free again."""
        self.reply = answer
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.helper.main(["board-launcher://" + entry])
        self.old(*[name for name in ("last", "last." + entry.replace("/", ".")) if (self.marks / name).exists()])
        return json.loads(out.getvalue())["text"]

    def last_line(self):
        return (self.marks / "log").read_text().splitlines()[-1].split(" ", 1)[1]

    def test_the_log_names_why_a_question_did_not_open_the_entry(self):
        wait = self.helper.ASK_SECONDS
        for reply, text, line in (
                ("cancel", "not confirmed", "refused (not confirmed: cancelled) agent/sample-project"),
                ("timeout", "not confirmed", "refused (not confirmed: no answer in %d s) agent/sample-project" % wait),
                ("ok", "started", "ok agent/sample-project"),
                (None, "could not ask for confirmation", "error could not ask for confirmation")):
            with self.subTest(reply=reply):
                self.assertEqual(self.open("agent/sample-project", answer=reply), text)
                self.assertEqual(self.last_line(), line)
                self.old("ask.agent.sample-project")

    def test_the_wait_is_30_seconds_for_a_text_of_up_to_400_characters_then_10_more_for_each_100_started_and_at_most_120(self):
        ask = self.helper.ask_seconds
        for length, want in ((0, 30), (1, 30), (400, 30), (401, 40), (500, 40), (501, 50), (1000, 90), (1100, 100), (1500, 120), (5000, 120), (10 ** 6, 120)):
            self.assertEqual(ask("x" * length), want, length)
        self.assertEqual((self.helper.ASK_SECONDS, self.helper.ASK_SHORT, self.helper.ASK_BLOCK, self.helper.ASK_STEP, self.helper.ASK_MAX), (30, 400, 100, 10, 120))

    def test_the_log_of_the_end_of_the_wait_names_the_seconds_of_the_long_text(self):
        helper = self.helper
        self.write(dict(CONFIG, term={"long": {"argv": ["tool"] + ["a" * 40] * 15, "cwd": "/srv/sample"}}))
        self.assertEqual(self.open("term/long", answer="timeout"), "not confirmed")
        wait = helper.ask_seconds(self.asked[-1])
        self.assertGreater(wait, helper.ASK_SECONDS)
        self.assertEqual(self.last_line(), "refused (not confirmed: no answer in %d s) term/long" % wait)

    def test_the_end_of_the_wait_of_a_short_text_is_30_seconds_in_the_window_and_in_the_log(self):
        helper = self.helper
        self.assertEqual(helper.ASK_SECONDS, 30)
        self.assertIn("giving up after %d" % helper.ASK_SECONDS, helper.ASK_SCRIPT % helper.ask_seconds("short"))
        self.assertIn("Popup($env:BOARD_LAUNCHER_NOTE, %d," % helper.ASK_SECONDS, helper.ASK_POWERSHELL % helper.ask_seconds("short"))

    def test_the_question_says_that_the_sender_of_the_link_is_not_known(self):
        self.open("agent/sample-project")
        self.assertEqual(len(self.asked), 1)
        self.assertIn("A link asks to open agent/sample-project on this computer.", self.asked[0])
        self.assertIn("The sender of the link is not known.", self.asked[0])
        self.assertTrue(self.asked[0].rstrip().endswith("Open it?"), self.asked[0])

    def test_the_log_line_of_a_declined_question_holds_the_entry_and_no_sender(self):
        self.open("agent/sample-project")
        self.assertRegex((self.marks / "log").read_text(), r"\A\S+ refused \(not confirmed: cancelled\) agent/sample-project\n\Z")

    def test_a_cancelled_question_stops_the_next_question_for_that_name_for_30_seconds(self):
        self.assertEqual(self.helper.ASK_INTERVAL, 30)
        self.assertEqual(self.open("agent/sample-project"), "not confirmed")
        self.assertEqual(self.open("agent/sample-project"), "asked too soon")
        self.assertEqual(len(self.asked), 1, "no second question")
        self.assertEqual(self.open("ide/sample-project"), "not confirmed", "a different name still asks")
        self.assertEqual(len(self.asked), 2)
        self.old("ask.agent.sample-project")
        self.assertEqual(self.open("agent/sample-project", answer=True), "started")
        self.assertEqual((len(self.asked), len(self.started)), (3, 1))

    def test_a_request_while_a_question_is_open_has_its_own_state_and_takes_no_launch_slot(self):
        import fcntl
        self.marks.mkdir(parents=True)
        with open(str(self.marks / "asking"), "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.reply = True
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = self.helper.main(["board-launcher://agent/sample-project"])
        self.assertEqual((code, json.loads(out.getvalue())), (2, {"state": "refused", "text": "a question is open"}))
        self.assertEqual((self.asked, self.started), ([], []))
        self.assertTrue((self.marks / "log").read_text().endswith(" refused (a question is open) agent/sample-project\n"))
        self.assertEqual(len(self.notes), 1)
        self.assertIn("agent/sample-project was not opened: a question of the launcher is open. "
                      "Answer it, then click again.", self.notes[0])
        self.assertEqual([p.name for p in self.marks.iterdir() if p.name.startswith("last")], [], "no launch slot")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.helper.main(["board-launcher://tmux/demo"]), 0, "a different name opens at once")
        self.old("last")
        self.assertEqual(self.open("agent/sample-project", answer=True), "started", "the name of the refused request has a free slot")
        self.assertEqual(len(self.started), 2)

    def test_a_question_that_comes_too_fast_is_not_asked(self):
        self.reply = True
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.helper.main(["board-launcher://agent/sample-project"]), 0)
            self.assertEqual(self.helper.main(["board-launcher://agent/sample-project"]), 2)
        self.assertIn('"text": "too fast"', out.getvalue())
        self.assertEqual((len(self.asked), len(self.started)), (1, 1))

    def test_an_ok_answer_takes_no_question_slot(self):
        for count in (1, 2, 3, 4, 5):
            self.assertEqual(self.open("agent/sample-project", answer=True), "started")
            self.assertEqual((len(self.asked), len(self.started)), (count, count))
        self.assertEqual([p.name for p in self.marks.iterdir() if p.name.startswith(("ask.", "declined."))], [])

    def test_a_refused_question_shows_one_message_window_inside_the_window_limit_and_goes_to_the_log(self):
        self.open("agent/sample-project")
        for _ in range(4):
            self.assertEqual(self.open("agent/sample-project"), "asked too soon")
        self.assertEqual(len(self.notes), 1, "the limit of the message windows holds")
        self.assertIn("agent/sample-project was not opened: its last question got Cancel or no answer. Wait 30 seconds", self.notes[0])
        log = (self.marks / "log").read_text()
        self.assertEqual(log.count(" refused (asked too soon) agent/sample-project\n"), 4)
        self.assertEqual(self.started, [])

    def test_a_refused_question_takes_no_launch_slot(self):
        self.open("agent/sample-project")
        self.reply = False
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.helper.main(["board-launcher://agent/sample-project"]), 2)
            self.reply = True
            self.assertEqual(self.helper.main(["board-launcher://tmux/demo"]), 0, "the slot of all names is free")
        self.assertEqual(len(self.started), 1)

    def test_three_declined_questions_for_one_name_in_five_minutes_stop_that_name_and_no_other_name(self):
        self.assertEqual((self.helper.ASK_CEILING, self.helper.ASK_WINDOW), (3, 300))
        for _ in range(3):
            self.assertEqual(self.open("agent/n0"), "not confirmed")
            self.old("ask.agent.n0")
        self.assertEqual(self.open("agent/n0"), "this key was declined too often")
        self.assertEqual(self.open("agent/n0", answer=True), "this key was declined too often", "no question, so no OK")
        self.assertEqual((len(self.asked), self.started), (3, []))
        self.assertEqual(len(self.notes), 1)
        self.assertIn("agent/n0 was not opened: 3 questions for this key got Cancel or no answer. "
                      "Wait 5 minutes, then click again.", self.notes[0])
        self.assertIn(" refused (this key was declined too often) agent/n0\n", (self.marks / "log").read_text())
        self.assertEqual(self.open("agent/n1", answer=True), "started", "a different name still asks")
        self.assertEqual(self.open("ide/sample-project"), "not confirmed", "a different name still asks")
        self.assertEqual(len(self.asked), 5)
        self.assertEqual(sorted(p.name for p in self.marks.iterdir() if p.name.startswith("declined.agent.")),
                         ["declined.agent.n0.0", "declined.agent.n0.1", "declined.agent.n0.2"])
        self.old("declined.agent.n0.1")
        self.assertEqual(self.open("agent/n0"), "not confirmed", "one slot of the name is free again")
        self.old("ask.agent.n0")
        self.assertEqual(self.open("agent/n0", answer=True), "this key was declined too often")

    def test_six_declined_questions_over_all_names_in_five_minutes_stop_the_questions_for_all_names(self):
        self.assertEqual(self.helper.ASK_CEILING_ALL, 6)
        for i in range(6):
            self.assertEqual(self.open("agent/n%d" % i), "not confirmed")
        self.assertEqual(self.open("agent/sample-project"), "too many questions were declined")
        self.assertEqual(self.open("ide/sample-project", answer=True), "too many questions were declined", "no question, so no OK")
        self.assertEqual((len(self.asked), self.started), (6, []))
        self.assertEqual(len(self.notes), 1)
        self.assertIn("agent/sample-project was not opened: 6 questions for all keys together got Cancel or no answer. "
                      "Wait 5 minutes, then click again.", self.notes[0])
        log = (self.marks / "log").read_text()
        self.assertIn(" refused (too many questions were declined) agent/sample-project\n", log)
        self.assertNotIn("this key was declined too often", log)
        self.assertEqual(self.open("tmux/demo", answer=True), "too many questions were declined", "every entry asks, so every entry is stopped")
        self.old("declined.3")
        self.assertEqual(self.open("agent/sample-project"), "not confirmed", "one slot of the ceiling is free again")
        self.assertEqual(self.open("ide/sample-project", answer=True), "too many questions were declined")
        self.assertEqual(sorted(p.name for p in self.marks.iterdir() if re.fullmatch(r"declined\.\d+", p.name)),
                         ["declined.%d" % i for i in range(6)])

    def test_a_mark_of_a_ceiling_with_a_time_in_the_future_counts_as_free(self):
        self.marks.mkdir(parents=True)
        names = ["declined.%d" % i for i in range(6)] + ["declined.agent.n0.%d" % i for i in range(3)]
        for name in names:
            (self.marks / name).write_text("")
            os.utime(str(self.marks / name), (time.time() + 3600,) * 2)
        self.assertEqual(self.open("agent/n0", answer=True), "started")

    def test_a_mark_of_a_question_has_mode_600(self):
        self.open("agent/n0")
        names = sorted(p.name for p in self.marks.iterdir() if p.name.startswith(("ask.", "declined.")))
        self.assertEqual(names, ["ask.agent.n0", "declined.0", "declined.agent.n0.0"])
        for name in names:
            self.assertEqual(stat.S_IMODE((self.marks / name).stat().st_mode), 0o600, name)

    def test_a_question_mark_that_is_a_link_is_an_error_and_no_question_shows(self):
        kept = Path(self.tmp.name) / "kept.txt"
        kept.write_text("keep")
        os.utime(str(kept), (1000, 1000))
        self.marks.mkdir(parents=True)
        for name in ("ask.agent.sample-project", "declined.0", "declined.5", "declined.agent.sample-project.0",
                     "declined.agent.sample-project.2"):
            with self.subTest(name=name):
                (self.marks / name).symlink_to(kept)
                text = self.open("agent/sample-project", answer=True)
                (self.marks / name).unlink()
                self.assertEqual(text, "the state file %s is a link or not a regular file. Remove it" % (self.marks / name))
                self.assertEqual((kept.read_text(), kept.stat().st_mtime), ("keep", 1000))
                self.assertEqual(self.started, [])
        self.assertEqual(self.asked, [])


class NoWindowTest(Case):
    """A system that is not plain Linux, Windows with WSL or macOS can show no confirm window."""

    SYSTEMS = (("freebsd", False, "freebsd"), ("linux", False, "linux"), ("wsl", True, "linux"), ("macos", False, "darwin"))

    def on(self, helper, wsl, platform, dry="1"):
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.dict(os.environ, {
            "BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/s", "BOARD_LAUNCHER_DRY_RUN": dry}))
        stack.enter_context(mock.patch.object(helper, "is_wsl", lambda: wsl))
        # The system is only named here. The files of the test have no ACL, and no reader of a different system runs.
        stack.enter_context(mock.patch.object(helper, "acl_reader", lambda: (lambda fd, path, is_folder: False)))
        stack.enter_context(mock.patch.object(helper, "sys", types.SimpleNamespace(platform=platform, executable=sys.executable)))
        return stack

    def main(self, helper, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = helper.main(list(args))
        return code, out.getvalue()

    def test_only_linux_windows_with_wsl_and_macos_have_a_confirm_window(self):
        helper = module()
        for name, wsl, platform in self.SYSTEMS:
            with self.subTest(system=name), self.on(helper, wsl, platform):
                self.assertIs(helper.has_window(), name != "freebsd")

    NO_WINDOW = "no confirm window is possible on this system, so no entry can open here. Use Linux, Windows with WSL or macOS"

    def test_check_says_plainly_that_no_entry_opens_on_a_system_without_a_window(self):
        helper = module()
        want = [
            "no confirm window: this system can show none, and every entry asks first, so no entry can open here. Use Linux, Windows with WSL or macOS.",
            "Edit these entries in %s" % self.config,
        ]
        for name, wsl, platform in self.SYSTEMS:
            with self.subTest(system=name), self.on(helper, wsl, platform):
                code, out = self.main(helper, "--check")
                self.assertEqual(code, 0, out)
                lines = [line for line in out.splitlines() if not line.startswith(("missing folder", "absent program"))]
                if name == "freebsd":
                    self.assertEqual(lines[-2:], want)
                    self.assertNotIn("confirm\": false", out)
                    self.assertNotIn("one click", out)
                else:
                    self.assertNotIn("no confirm window", out)

    def test_a_system_without_a_window_opens_no_entry_and_the_log_says_so(self):
        helper = module()
        started, asked = [], []
        with self.on(helper, False, "freebsd", dry="0"), mock.patch.object(helper, "start", started.append), \
                mock.patch.object(helper, "dialog", lambda message, ask: asked.append(message)):
            code, out = self.main(helper, "board-launcher://agent/sample-project")
            self.assertEqual((code, json.loads(out)), (1, {"state": "error", "text": self.NO_WINDOW}))
            log = (Path(self.tmp.name) / "s" / "board-launcher" / "log").read_text()
            self.assertEqual(log.count("\n"), 1)
            self.assertTrue(log.endswith(" error %s\n" % self.NO_WINDOW), log)
            self.assertLessEqual(len(log), helper.LINE_LIMIT + 30)
            self.assertTrue(log.rstrip("\n").isprintable())
            self.assertEqual((started, asked), ([], []), "nothing starts and no window is tried")
            for key in ("tmux/demo", "tmux/plain", "term/home", "term/build", "ssh/lab-vm-01", "ide/sample-project"):
                self.assertEqual(json.loads(self.main(helper, "board-launcher://" + key)[1])["text"], self.NO_WINDOW, key)
            self.assertEqual((started, asked), ([], []))

    def test_a_dry_run_reports_the_same_error_when_the_system_has_no_window(self):
        helper = module()
        with self.on(helper, False, "freebsd"):
            for key in ("agent/sample-project", "tmux/demo", "tmux/plain", "term/home"):
                code, out = self.main(helper, "board-launcher://" + key)
                self.assertEqual((code, json.loads(out)), (1, {"state": "error", "text": self.NO_WINDOW}), key)
            code, out = self.main(helper, "board-launcher://tmux/other")
            self.assertEqual(json.loads(out)["text"], "target not listed", "an unlisted name keeps its own refusal")
        with self.on(helper, False, "freebsd", dry="0"), mock.patch.object(helper, "start", lambda argv: None):
            self.assertEqual(json.loads(self.main(helper, "board-launcher://agent/sample-project")[1])["text"], self.NO_WINDOW)
            self.assertEqual(sorted(p.name for p in (Path(self.tmp.name) / "s" / "board-launcher").iterdir()), ["log"],
                             "the refused launch takes no slot")

    def test_a_dry_run_reports_a_state_file_that_is_a_link_and_writes_nothing(self):
        helper = module()
        state = Path(self.tmp.name) / "s" / "board-launcher"
        state.mkdir(parents=True)
        kept = Path(self.tmp.name) / "kept.txt"
        cases = [("tmux/demo", name) for name in ("lock", "last.tmux.demo", "last")]
        cases += [("agent/sample-project", name) for name in (
            "ask.agent.sample-project", "declined.0", "declined.agent.sample-project.0", "asking", "lock")]
        for entry, name in cases:
            with self.subTest(entry=entry, name=name), self.on(helper, True, "linux"), \
                    mock.patch.object(helper, "launch_command", lambda cfg, action, target: ["x"]):
                kept.write_text("keep")
                os.utime(str(kept), (1000, 1000))
                (state / name).symlink_to(kept)
                code, out = self.main(helper, "board-launcher://" + entry)
                (state / name).unlink()
                self.assertEqual((code, json.loads(out)["text"]),
                                 (1, "the state file %s is a link or not a regular file. Remove it" % (state / name)))
                self.assertEqual((kept.read_text(), kept.stat().st_mtime), ("keep", 1000))
                self.assertEqual(sorted(p.name for p in state.iterdir()), ["log"], "a dry run writes no mark")
                self.assertIn(" state-error the state file ", (state / "log").read_text())

    def test_a_window_that_fails_on_a_system_that_has_one_keeps_its_own_text(self):
        helper = module()
        for name, wsl, platform in self.SYSTEMS[1:]:
            with self.subTest(system=name), self.on(helper, wsl, platform, dry="0"), \
                    mock.patch.object(helper, "start", lambda argv: None), \
                    mock.patch.object(helper, "launch_command", lambda cfg, action, target: ["x"]), \
                    mock.patch.object(helper, "dialog", lambda message, ask: None):
                self.assertEqual(json.loads(self.main(helper, "board-launcher://agent/sample-project")[1])["text"],
                                 "could not ask for confirmation")
                os.utime(self.tmp.name + "/s/board-launcher/last", (0, 0))
                os.utime(self.tmp.name + "/s/board-launcher/last.agent.sample-project", (0, 0))


class AclTest(Case):
    """An access control list on the configuration or on its folder refuses the file, at any mode."""

    # What `ls -le` and `ls -led` print on macOS, in the form that its manual gives.
    MAC_PLAIN = "-rw-------  1 user  staff  412 Jan  5 10:00 /Users/user/.config/board-launcher/config.json\n"
    MAC_FILE_ACL = ("-rw-------+ 1 user  staff  412 Jan  5 10:00 /Users/user/.config/board-launcher/config.json\n"
                    " 0: user:other allow write\n")
    MAC_XATTR_ONLY = ("-rw-------@ 1 user  staff  412 Jan  5 10:00 /Users/user/.config/board-launcher/config.json\n"
                      "\tcom.apple.quarantine\t  22 \n")
    MAC_XATTR_AND_ACL = MAC_XATTR_ONLY + " 0: group:everyone deny write\n"
    MAC_FOLDER_PLAIN = "drwx------  2 user  staff  64 Jan  5 10:00 /Users/user/.config/board-launcher\n"
    MAC_FOLDER_ACL = ("drwx------+ 2 user  staff  64 Jan  5 10:00 /Users/user/.config/board-launcher\n"
                      " 0: user:other allow list,add_file,search,delete_child\n"
                      " 1: user:other allow file_inherit,directory_inherit,write\n")

    def ls(self, output, code=0):
        return mock.Mock(return_value=subprocess.CompletedProcess([], code, output.encode(), b""))

    def mac(self, output, folder=False, code=0):
        helper, run = module(), self.ls(output, code)
        with mock.patch.object(helper.subprocess, "run", run):
            found = helper.macos_acl(None, "/p", folder)
        self.last = run.call_args
        return found

    def test_macos_reads_the_plus_mark_and_the_numbered_entry_lines(self):
        self.assertIs(self.mac(self.MAC_PLAIN), False)
        self.assertIs(self.mac(self.MAC_FILE_ACL), True)
        self.assertIs(self.mac(self.MAC_XATTR_ONLY), False, "an extended attribute is no ACL")
        self.assertIs(self.mac(self.MAC_XATTR_AND_ACL), True, "the @ mark hides the +, the entry line shows it")
        self.assertIs(self.mac(self.MAC_FOLDER_PLAIN, True), False)
        self.assertIs(self.mac(self.MAC_FOLDER_ACL, True), True)

    def test_macos_runs_the_fixed_ls_with_led_for_a_folder_and_le_for_a_file(self):
        self.mac(self.MAC_PLAIN)
        self.assertEqual(self.last[0][0], ["/bin/ls", "-le", "--", "/p"])
        self.mac(self.MAC_FOLDER_PLAIN, True)
        self.assertEqual(self.last[0][0], ["/bin/ls", "-led", "--", "/p"])
        self.assertEqual(self.last[1]["env"], {"LC_ALL": "C"})

    def test_macos_output_that_is_not_understood_is_an_error_not_no_acl(self):
        for output, code in (("", 0), ("ls: /p: No such file or directory\n", 1), (self.MAC_PLAIN, 1), ("total 0\n", 0),
                             ("-rw-------. 1 user staff 1 Jan 5 10:00 f\n", 0)):
            with self.subTest(output=output, code=code), self.assertRaises(OSError):
                self.mac(output, code=code)

    def test_a_file_name_cannot_hide_an_acl_or_forge_a_pass(self):
        # A name with a line break can add a line that looks like an entry. That only refuses more.
        forged = "-rw-------  1 user  staff  1 Jan  5 10:00 a\n 0: user:x allow read\n"
        self.assertIs(self.mac(forged), True)

    def getxattr(self, present):
        """A replacement of os.getxattr: `present` names the attributes that exist, others raise the error that is mapped to them."""
        def get(fd, name):
            self.asked.append(name)
            value = present.get(name, errno.ENODATA)
            if isinstance(value, int):
                raise OSError(value, os.strerror(value))
            return value
        self.asked = []
        return get

    def linux(self, present, folder=False):
        helper = module()
        # create=True: macOS has no os.getxattr, and this reader is tested with the function that the test supplies.
        with mock.patch.object(helper.os, "getxattr", self.getxattr(present), create=True):
            return helper.linux_acl(7, "/p", folder)

    def test_linux_reads_the_access_attribute_of_a_file_and_both_attributes_of_a_folder(self):
        # The bytes are the value that the kernel returns for a named user entry.
        blob = b"\x02\x00\x00\x00\x01\x00\x06\x00\xff\xff\xff\xff\x02\x00\x06\x00\xd2\x04\x00\x00\x04\x00\x00\x00\xff\xff\xff\xff"
        self.assertIs(self.linux({}), False)
        self.assertEqual(self.asked, ["system.nfs4_acl", "system.posix_acl_access"], "a file has no default ACL to read")
        self.assertIs(self.linux({"system.posix_acl_access": blob}), True)
        self.assertIs(self.linux({}, True), False)
        self.assertEqual(self.asked, ["system.nfs4_acl", "system.posix_acl_access", "system.posix_acl_default"])
        self.assertIs(self.linux({"system.posix_acl_default": blob}, True), True, "an inheritable default ACL refuses a folder")

    def test_linux_an_nfs4_acl_refuses(self):
        self.assertIs(self.linux({"system.nfs4_acl": b"x"}), True)
        self.assertIs(self.linux({"system.nfs4_acl": errno.EOPNOTSUPP}), False)

    def test_linux_a_filesystem_with_no_attributes_has_no_acl_and_any_other_error_refuses(self):
        for number in (errno.ENODATA, errno.ENOTSUP):
            with self.subTest(number=number):
                self.assertIs(self.linux({"system.posix_acl_access": number, "system.posix_acl_default": number}, True), False)
        for number in (errno.EACCES, errno.EIO, errno.EBADF, errno.EPERM):
            with self.subTest(number=number), self.assertRaises(OSError):
                self.linux({"system.posix_acl_access": number})

    def read(self, helper, reader, path=None):
        with mock.patch.object(helper, "acl_reader", lambda: reader):
            return helper.read_safe(path or self.config)

    def test_a_file_or_a_folder_with_an_acl_is_refused_with_the_path_and_the_remedy(self):
        helper = module()
        seen = []

        def reader(fd, path, is_folder):
            seen.append((path, is_folder))
            return (is_folder and wanted == "folder") or (not is_folder and wanted == "file")
        for platform, remedy in (("linux", "setfacl -b"), ("darwin", "chmod -N")):
            for wanted, path in (("file", self.config), ("folder", self.config.parent)):
                with self.subTest(platform=platform, wanted=wanted), \
                        mock.patch.object(helper, "sys", types.SimpleNamespace(platform=platform)):
                    data, why = self.read(helper, reader)
                    self.assertIsNone(data)
                    self.assertIn("has an access control list", why)
                    self.assertIn("%s %s" % (remedy, shlex.quote(str(path))), why)
                    self.assertTrue(why.startswith("the %s " % wanted))
        self.assertEqual(seen[0], (str(self.config.parent), True), "the folder is read first")
        self.assertIn((str(self.config), False), seen)

    def test_the_remedy_on_macos_is_chmod_n(self):
        helper = module()
        with mock.patch.object(helper, "acl_reader", lambda: (lambda fd, path, is_folder: True)), \
                mock.patch.object(helper, "sys", types.SimpleNamespace(platform="darwin")):
            why = helper.acl_why(None, "/Users/user/.config/board-launcher", True)
        self.assertEqual(why, "the folder /Users/user/.config/board-launcher has an access control list. "
                              "Remove it with: chmod -N /Users/user/.config/board-launcher")

    def test_an_acl_that_cannot_be_read_refuses_the_file(self):
        helper = module()
        for error in (OSError(errno.EACCES, "denied"), subprocess.TimeoutExpired("ls", 10)):
            for reader in (mock.Mock(side_effect=error), None):
                with self.subTest(error=error, reader=reader):
                    data, why = self.read(helper, reader)
                    self.assertIsNone(data)
                    self.assertIn("access control list of the folder", why)
                    self.assertIn("cannot be read", why)
        self.assertEqual(self.read(helper, lambda fd, path, folder: False)[1], "")

    def test_a_missing_file_is_reported_as_missing_whatever_the_acl_reader_says(self):
        helper = module()
        self.config.unlink()
        self.assertEqual(self.read(helper, lambda fd, path, folder: True), (None, helper.MISSING))

    def test_load_config_and_check_report_the_acl_and_start_nothing(self):
        helper = module()
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/s"}), \
                mock.patch.object(helper, "acl_reader", lambda: (lambda fd, path, folder: not folder)), \
                contextlib.redirect_stdout(out):
            code = helper.check()
        self.assertEqual(code, 1)
        self.assertIn("configuration error: the file %s has an access control list" % self.config, out.getvalue())

    def test_the_saved_install_file_has_the_same_rule(self):
        copy = Path(self.tmp.name) / "installed"
        copy.mkdir(mode=0o700)
        shutil.copy(HELPER, copy / "board_launcher.py")
        saved = copy / "install.json"
        saved.write_text("{}")
        saved.chmod(0o600)
        spec = importlib.util.spec_from_file_location("board_launcher", str(copy / "board_launcher.py"))
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        with mock.patch.object(helper, "acl_reader", lambda: (lambda fd, path, folder: not folder)):
            found, why = helper.saved_install()
        self.assertIsNone(found)
        self.assertIn("the file %s has an access control list" % saved, why)

    def real_acl(self, target, name):
        """Sets a real ACL with a named user on the path through the kernel, or skips the test when the filesystem cannot."""
        blob = struct.pack("<I", 2) + b"".join(struct.pack("<HHI", tag, perm, who) for tag, perm, who in (
            (1, 6 if name.endswith("access") else 7, 0xffffffff), (2, 6, 4242), (4, 0, 0xffffffff), (0x10, 6, 0xffffffff), (0x20, 0, 0xffffffff)))
        try:
            os.setxattr(str(target), name, blob)
        except (OSError, AttributeError) as why:
            self.skipTest("this filesystem takes no ACL here: %s" % why)

    def test_a_real_acl_refuses_a_file_at_mode_600_and_a_folder_at_mode_700(self):
        if not sys.platform.startswith("linux"):
            self.skipTest("the real ACL test uses the attributes of Linux")
        helper = module()
        folder = Path(self.tmp.name) / "acl"
        folder.mkdir(mode=0o700)
        target = folder / "config.json"
        shutil.copy(self.config, target)
        target.chmod(0o600)
        self.assertEqual(helper.read_safe(target)[1], "", "no ACL, no refusal")
        self.real_acl(target, "system.posix_acl_access")
        target.chmod(0o600)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        self.assertIn("the file %s has an access control list" % target, helper.read_safe(target)[1])
        os.removexattr(str(target), "system.posix_acl_access")
        self.assertEqual(helper.read_safe(target)[1], "")
        self.real_acl(folder, "system.posix_acl_default")
        self.assertIn("the folder %s has an access control list" % folder, helper.read_safe(target)[1])
        os.removexattr(str(folder), "system.posix_acl_default")
        self.real_acl(folder, "system.posix_acl_access")
        folder.chmod(0o700)
        self.assertIn("the folder %s has an access control list" % folder, helper.read_safe(target)[1])

    def test_setfacl_removes_the_acl_that_the_message_names(self):
        if not shutil.which("setfacl"):
            self.skipTest("setfacl is not installed")
        helper = module()
        done = subprocess.run(["setfacl", "-m", "u:%d:rw" % (os.getuid() + 1), str(self.config)], capture_output=True)
        if done.returncode != 0:
            self.skipTest("this filesystem takes no ACL: %s" % done.stderr.decode(errors="replace"))
        self.config.chmod(0o600)
        self.assertIn("setfacl -b", helper.read_safe(self.config)[1])
        subprocess.run(["setfacl", "-b", str(self.config)], check=True)
        self.assertEqual(helper.read_safe(self.config)[1], "")


class ApprovalTest(Case):
    """The tab runs only the entry that the question approved: the second call checks a hash of that entry."""

    def setUp(self):
        super().setUp()
        self.sample = self.tmp.name + "/sample"
        os.mkdir(self.sample)
        self.base = dict(CONFIG, agents={"claude": ["claude"], "other": ["other-agent", "--fast"]},
                         agent={"a": {"agent": "claude", "cwd": self.sample, "args": ["--continue"]}},
                         tmux={"demo": {"session": "Demo_1", "cwd": self.sample}, "plain": {}},
                         ssh={"lab-vm-01": {"destination": "user@lab-vm-01", "port": 2222}},
                         term={"home": {}, "build": {"cwd": self.sample, "argv": ["make", "all"]}})
        self.write(self.base)

    def run_in_process(self, *args):
        """The tab call in this process, with the exec replaced. Returns (result, the exec calls)."""
        helper, execs = module(), []
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "BOARD_LAUNCHER_DRY_RUN": "0"}), \
                mock.patch.object(helper.os, "chdir", lambda path: None), \
                mock.patch.object(helper.os, "execvp", lambda *a: execs.append(a)):
            try:
                helper.run_in_tab(list(args))
                return "ran", execs
            except helper.Failed as why:
                return str(why), execs

    def test_the_approval_is_one_fixed_word_that_no_entry_name_can_be(self):
        helper = module()
        for action, name in (("term", "build"), ("tmux", "demo"), ("ssh", "lab-vm-01"), ("agent", "a")):
            with self.subTest(entry=(action, name)):
                word = self.approved(action, name)
                self.assertRegex(word, r"\Asha256:[0-9a-f]{64}\Z")
                self.assertIsNone(helper.NAME_RE.fullmatch(word))

    def test_the_url_call_passes_the_approval_of_the_entry_as_the_last_word_of_the_tab_command(self):
        for action, name in (("term", "build"), ("tmux", "demo"), ("ssh", "lab-vm-01"), ("agent", "a")):
            with self.subTest(entry=(action, name)):
                code, reply = self.call("board-launcher://%s/%s" % (action, name))
                self.assertEqual(reply["argv"][-4:], ["--run", action, name, self.approved(action, name)])

    def test_an_unchanged_configuration_runs_the_entry(self):
        for action, name in (("term", "build"), ("tmux", "demo"), ("ssh", "lab-vm-01"), ("agent", "a"), ("term", "home")):
            with self.subTest(entry=(action, name)):
                result, execs = self.run_in_process(action, name, self.approved(action, name))
                self.assertEqual((result, len(execs)), ("ran", 1))
                code, reply = self.run_tab(action, name)
                self.assertEqual((code, reply["state"]), (0, "ok"))

    def test_a_configuration_that_changes_between_the_two_calls_starts_nothing(self):
        approved = self.approved("term", "build")
        changed = json.loads(json.dumps(self.base))
        changed["term"]["build"]["argv"] = ["make", "evil"]
        self.write(changed)
        result, execs = self.run_in_process("term", "build", approved)
        self.assertEqual(execs, [])
        self.assertIn("term/build or its configuration changed after you approved it, so nothing started", result)
        code, reply = self.call("--run", "term", "build", approved)
        self.assertEqual((code, reply["state"]), (1, "error"))
        self.assertIn("changed after you approved it", reply["text"])
        self.assertIn("error the entry term/build", (self.state / "board-launcher" / "log").read_text())

    def mutate(self, edit):
        changed = json.loads(json.dumps(self.base))
        edit(changed)
        return changed

    def test_each_part_that_decides_what_runs_changes_the_approval(self):
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        edits = {
            "term argv": ("term", "build", lambda c: c["term"]["build"].update(argv=["make", "all", "x"])),
            "term cwd": ("term", "build", lambda c: c["term"]["build"].update(cwd=str(other))),
            "tmux session": ("tmux", "demo", lambda c: c["tmux"]["demo"].update(session="Other")),
            "tmux cwd": ("tmux", "demo", lambda c: c["tmux"]["demo"].update(cwd=str(other))),
            "ssh destination": ("ssh", "lab-vm-01", lambda c: c["ssh"]["lab-vm-01"].update(destination="user@lab-vm-02")),
            "ssh port": ("ssh", "lab-vm-01", lambda c: c["ssh"]["lab-vm-01"].update(port=2223)),
            "agent args": ("agent", "a", lambda c: c["agent"]["a"].update(args=["--evil"])),
            "agent words": ("agent", "a", lambda c: c["agents"].update(claude=["claude", "--yolo"])),
            "which agent": ("agent", "a", lambda c: c["agent"]["a"].update(agent="other")),
            "terminal argv": ("tmux", "demo", lambda c: c.update(terminal={"argv": ["other-term", "-e"]})),
            "terminal kind": ("tmux", "demo", lambda c: c.update(terminal="iterm")),
            "wsl distro": ("tmux", "demo", lambda c: c.update(wsl_distro="Other")),
            "wt path": ("tmux", "demo", lambda c: c.update(wt_path="/opt/other/wt.exe")),
        }
        for label, (action, name, edit) in edits.items():
            with self.subTest(part=label):
                self.write(self.base)
                before = self.approved(action, name)
                self.write(self.mutate(edit))
                self.assertNotEqual(self.approved(action, name), before)
                self.assertIn("changed after you approved it", self.run_in_process(action, name, before)[0])

    def test_a_change_that_the_entry_does_not_use_keeps_the_approval(self):
        before = self.approved("agent", "a")
        self.write(self.mutate(lambda c: (c["agents"].update(other=["different"]), c["tmux"].update(extra={}), c["ide"]["sample-project"].update(path="/srv/x"))))
        self.assertEqual(self.approved("agent", "a"), before)
        self.assertEqual(self.run_in_process("agent", "a", before)[0], "ran")

    def test_a_different_configuration_file_gives_another_approval(self):
        before = self.approved("term", "build")
        copy = Path(self.tmp.name) / "copy.json"
        copy.write_text(self.config.read_text())
        copy.chmod(0o600)
        self.config = copy
        self.assertNotEqual(self.approved("term", "build"), before)
        result, execs = self.run_in_process("term", "build", before)
        self.assertEqual((execs, "changed after you approved it" in result), ([], True))

    def test_a_link_to_the_folder_of_the_file_gives_the_same_approval(self):
        before = self.approved("term", "build")
        real = Path(self.tmp.name) / "real"
        real.mkdir(mode=0o700)
        shutil.copy(self.config, real / "config.json")
        (real / "config.json").chmod(0o600)
        (Path(self.tmp.name) / "via").symlink_to(real)
        self.config = Path(self.tmp.name) / "via" / "config.json"
        first = self.approved("term", "build")
        self.config = real / "config.json"
        self.assertEqual(self.approved("term", "build"), first, "the path is the resolved path")
        self.assertNotEqual(first, before, "it is another file than the first one")

    def test_a_malformed_or_missing_approval_runs_nothing(self):
        good = self.approved("term", "build")
        for args in (("term", "build"), ("term", "build", ""), ("term", "build", good[len("sha256:"):]),
                     ("term", "build", good.upper()), ("term", "build", good[:-1]),
                     ("term", "build", good[:-1] + ("0" if good[-1] != "0" else "1")), ("term", "build", good, "extra"),
                     ("term", "build", "build"), ("term", "build", DIGEST)):
            with self.subTest(args=args):
                result, execs = self.run_in_process(*args)
                self.assertEqual(execs, [])
                self.assertNotEqual(result, "ran")

    def test_the_approval_of_one_entry_does_not_run_another(self):
        result, execs = self.run_in_process("term", "home", self.approved("term", "build"))
        self.assertEqual((execs, "changed after you approved it" in result), ([], True))

    def test_a_person_who_types_run_with_the_two_names_gets_a_refusal_that_says_how_to_open_the_entry(self):
        code, reply = self.call("--run", "term", "build")
        self.assertEqual((code, reply["state"]), (1, "error"))
        self.assertEqual(reply["text"], "this call has no valid approval of an entry. A link asks the question and passes it, so click the link")


class HelperVersionTest(unittest.TestCase):
    """HELPER_VERSION names the helper files that the plugin ships. A change to one of them needs a new version.

    The pin compares the files with the last line of helper-version.txt only. A person who edits a helper file and
    then replaces the digest of that last line, with no new version, makes the test pass. A review of the diff of
    helper-version.txt catches it: a line is added for a new version and an old line never changes.
    """

    folder = Path(HELPER).parent
    pins = folder.parent / "helper-version.txt"

    def digest(self):
        sha = hashlib.sha256()
        for path in sorted(p for p in self.folder.iterdir() if p.is_file()):
            sha.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
        return sha.hexdigest()

    def lines(self):
        return [line.split() for line in self.pins.read_text().splitlines() if line.strip()]

    def test_the_helper_files_keep_unix_line_ends_in_every_clone(self):
        rules = (self.folder.parent.parent / ".gitattributes").read_text().splitlines()
        self.assertIn("launcher/helper/** text eol=lf", rules)
        for path in sorted(p for p in self.folder.iterdir() if p.is_file()):
            self.assertNotIn(b"\r", path.read_bytes(), path.name)

    def test_a_changed_helper_file_needs_a_new_version(self):
        pins = self.lines()
        versions = [int(v) for v, _ in pins]
        self.assertEqual(versions, list(range(1, len(pins) + 1)), "one line for each version, in order")
        version, pinned = pins[-1]
        current = module().HELPER_VERSION
        if current == int(version) + 1:
            self.fail("add the line '%d %s' to launcher/helper-version.txt" % (current, self.digest()))
        self.assertEqual(int(version), current, "the last line of launcher/helper-version.txt is the version in board_launcher.py")
        self.assertEqual(pinned, self.digest(),
                         "a file in launcher/helper/ changed. Do this in order: 1. raise HELPER_VERSION in board_launcher.py; 2. run this test again; 3. add the line it prints to launcher/helper-version.txt")

    def test_the_version_and_the_compare_option(self):
        out = subprocess.run([sys.executable, "-I", HELPER, "--version"], capture_output=True, text=True)
        self.assertEqual((out.returncode, out.stdout), (0, "board-launcher helper %d\n" % module().HELPER_VERSION))
        version = module().HELPER_VERSION
        with tempfile.TemporaryDirectory() as tmp:
            for shipped, code, words in ((version, 0, "helper is current"), (version + 1, 1, "helper is older than the plugin ships"), (version - 1, 0, "is newer")):
                path = Path(tmp) / "shipped.py"
                path.write_text("HELPER_VERSION = %d\n" % shipped)
                with self.subTest(shipped=shipped):
                    out = subprocess.run([sys.executable, "-I", HELPER, "--compare", str(path)], capture_output=True, text=True)
                    self.assertEqual(out.returncode, code)
                    self.assertIn(words, out.stdout)
            path.write_text("print(1)\n")
            out = subprocess.run([sys.executable, "-I", HELPER, "--compare", str(path)], capture_output=True, text=True)
            self.assertEqual(out.returncode, 1)
            self.assertIn("is not a board_launcher.py", out.stdout)

    def test_a_version_line_that_is_too_long_or_has_a_carriage_return(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "shipped.py"
            for data, code, words in ((b"HELPER_VERSION = " + b"9" * 5000 + b"\n", 1, "is not a board_launcher.py"),
                                      (b"HELPER_VERSION = 1234567890\n", 1, "is not a board_launcher.py"),
                                      (b"HELPER_VERSION = %d\r\n" % module().HELPER_VERSION, 0, "helper is current"),
                                      (b"HELPER_VERSION = 1\nHELPER_VERSION = 1\n", 1, "is not a board_launcher.py"),
                                      (b"", 1, "is not a board_launcher.py")):
                path.write_bytes(data)
                with self.subTest(data=data[:30]):
                    out = subprocess.run([sys.executable, "-I", HELPER, "--compare", str(path)], capture_output=True, text=True)
                    self.assertEqual(out.returncode, code)
                    self.assertIn(words, out.stdout)
                    self.assertNotIn("Traceback", out.stdout + out.stderr)

    def test_the_readme_names_the_shipped_version(self):
        text = (self.folder.parent / "README.md").read_text()
        self.assertIn("Helper version that this plugin ships: %d." % module().HELPER_VERSION, text,
                      "launcher/README.md, 'After a plugin update', must say 'Helper version that this plugin ships: N.' with the number of HELPER_VERSION")


class VersionArgumentFormsTest(Case):
    """--version and --compare are exact forms. Any other call that contains them is a URL call and is refused."""

    def test_other_forms_are_refused_and_start_nothing(self):
        self.write({"term": {"home": {"cwd": "~"}}})
        for args in (("--version", "extra"), ("--compare",), ("--compare", "a", "b"), ("board-launcher://term/--compare",),
                     ("board-launcher://term/home/--compare",), ("--version", "--compare", "x")):
            with self.subTest(args=args):
                code, reply = self.call(*args)
                self.assertEqual((code, reply["state"], reply["text"]), (2, "refused", "bad url"))
                self.assertNotIn("argv", reply)


class ScriptTest(unittest.TestCase):
    """The install and uninstall scripts are not run here. These tests read their text."""

    def script(self, name):
        return Path(HELPER).with_name(name).read_text()

    def test_the_install_scripts_print_what_each_entry_runs(self):
        for name in ("install-windows.sh", "install-macos.sh", "install-linux.sh"):
            with self.subTest(name=name):
                self.assertRegex(self.script(name), r'board_launcher\.py" --check')
                self.assertIn("Read what each entry runs", self.script(name))

    def test_the_install_scripts_go_on_after_a_note_and_say_when_the_check_fails(self):
        for name in ("install-windows.sh", "install-macos.sh", "install-linux.sh"):
            with self.subTest(name=name):
                lines = [line.strip() for line in self.script(name).splitlines()]
                self.assertIn('/usr/bin/env -u BOARD_LAUNCHER_CONFIG -u XDG_CONFIG_HOME -u XDG_STATE_HOME "$python" -I "$dest/board_launcher.py" --check || broken=1', lines)
                self.assertNotIn("--check || true", self.script(name))
                at = lines.index('if [ "$broken" = 1 ]; then')
                self.assertGreater(at, lines.index('/usr/bin/env -u BOARD_LAUNCHER_CONFIG -u XDG_CONFIG_HOME -u XDG_STATE_HOME "$python" -I "$dest/board_launcher.py" --check || broken=1'))
                self.assertIn("the check found a broken configuration or a file that is not safe", lines[at + 1])
                self.assertEqual(lines[at + 2:at + 4], ["exit 1", "fi"])
                self.assertEqual(lines[-1], "fi", "each other step comes before this end")

    def test_each_install_script_names_the_system_python_by_its_full_path(self):
        windows, macos, linux = self.script("install-windows.sh"), self.script("install-macos.sh"), self.script("install-linux.sh")
        self.assertIn("\npython=/usr/bin/python3\n", windows)
        self.assertIn('\npython="/usr/bin/python3"\n', macos)
        self.assertIn('\npython="/usr/bin/python3"\n', linux)
        for name, text in (("install-windows", windows), ("install-macos", macos), ("install-linux", linux)):
            with self.subTest(name=name):
                self.assertNotIn("command -v python", text, "no Python from PATH")
                self.assertEqual(text.count("python="), 1)
                tests = [line for line in text.splitlines() if '[ -x "$python" ]' in line]
                self.assertEqual(len(tests), 1)
                self.assertIn("is absent or not executable", tests[0])
                self.assertRegex(tests[0], r"(fail|exit 1)")
                self.assertLess(text.index(tests[0]), text.index("Dry run: nothing changed"), "the test comes before each change")

    def functions(self, name):
        """The text of the two functions that write the files of an install script."""
        import re
        text = self.script(name)
        found = [re.search(r"^%s\(\) \{\n.*?^\}\n" % function, text, re.M | re.S) for function in ("private_folder", "put")]
        self.assertTrue(all(found), name)
        return "".join(match.group(0) for match in found)

    def test_the_install_scripts_write_each_file_through_a_temporary_file_in_a_private_folder(self):
        windows, macos, linux = self.script("install-windows.sh"), self.script("install-macos.sh"), self.script("install-linux.sh")
        self.assertEqual(self.functions("install-windows.sh"), self.functions("install-macos.sh"))
        self.assertEqual(self.functions("install-linux.sh"), self.functions("install-macos.sh"))
        for name, text in (("install-windows", windows), ("install-macos", macos), ("install-linux", linux)):
            with self.subTest(name=name):
                lines = [line.strip() for line in text.splitlines()]
                self.assertNotRegex(text, r"(?m)^\s*install ", "no file is written in place")
                self.assertNotRegex(text, r'> "\$(dest|config)', "no redirect to a file of the install")
                folder = lines.index('private_folder "$dest"')
                helper = lines.index('put 755 "$dest/board_launcher.py" < "$here/board_launcher.py"')
                self.assertLess(lines.index('[ "$dry" = 1 ] && { echo "Dry run: nothing changed."; exit 0; }'), folder)
                self.assertLess(folder, helper, "the folder has mode 700 before a file goes into it")
                self.assertIn('put 600 "$config" < "$here/config.example.json"', text)
        lines = [line.strip() for line in windows.splitlines()]
        saved = [line for line in lines if "install.json" in line and not line.startswith("#")]
        self.assertEqual(saved, ['printf \'{"wt_path": "%s", "powershell": "%s"}\\n\' "$wt" "$powershell" | put 600 "$dest/install.json"'])
        self.assertGreater(lines.index(saved[0]), lines.index('private_folder "$dest"'))

    def test_the_functions_that_write_refuse_a_link_and_leave_no_temporary_file(self):
        """This test runs the two functions alone, on files of the test. It does not run an install script."""
        tmp = tempfile.TemporaryDirectory(dir=os.path.realpath(tempfile.gettempdir()))
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        body = 'set -euo pipefail\nfail() { echo "fail: $*" >&2; exit 1; }\n' + self.functions("install-windows.sh") + '"$@"\n'

        def run(*args, text=""):
            done = subprocess.run(["bash", "-c", body, "bash", *args], input=text, capture_output=True, text=True, timeout=20)
            return done.returncode, done.stderr.strip()

        def mode(path):
            return path.stat().st_mode & 0o777

        new = root / "a" / "new"
        self.assertEqual(run("private_folder", str(new)), (0, ""))
        self.assertEqual(mode(new), 0o700)
        wide = root / "wide"
        wide.mkdir()
        wide.chmod(0o777)
        self.assertEqual(run("private_folder", str(wide)), (0, ""))
        self.assertEqual(mode(wide), 0o700, "a folder that was there gets mode 700 too")
        (root / "link").symlink_to(wide)
        code, error = run("private_folder", str(root / "link"))
        self.assertEqual((code, error), (1, "fail: %s is a link. Remove it, then run this script again." % (root / "link")))

        target = new / "install.json"
        self.assertEqual(run("put", "600", str(target), text="one\n"), (0, ""))
        self.assertEqual((target.read_text(), mode(target)), ("one\n", 0o600))
        other = new / "other-name"
        os.link(str(target), str(other))
        self.assertEqual(run("put", "755", str(target), text="two\n"), (0, ""))
        self.assertEqual((target.read_text(), mode(target)), ("two\n", 0o755))
        self.assertEqual(other.read_text(), "one\n", "the rename gives the name a new file and does not write the old one")
        other.unlink()

        kept = root / "kept.txt"
        kept.write_text("keep")
        for name, make in (("a link to a file", lambda: target.symlink_to(kept)),
                           ("a link to nothing", lambda: target.symlink_to(root / "gone.txt")),
                           ("a folder", target.mkdir)):
            with self.subTest(target=name):
                target.unlink()
                make()
                code, error = run("put", "600", str(target), text="planted\n")
                self.assertEqual((code, error), (1, "fail: %s is a link or not a regular file. Remove it, then run this script again." % target))
                self.assertEqual(kept.read_text(), "keep")
                self.assertFalse((root / "gone.txt").exists())
                if target.is_dir() and not target.is_symlink():
                    target.rmdir()
                    target.write_text("")
        self.assertEqual(sorted(p.name for p in new.iterdir()), ["install.json"], "no temporary file stays")
        new.chmod(0o500)
        try:
            if os.access(str(new), os.W_OK):
                self.skipTest("this user can write a folder without the write bit")
            code, error = run("put", "600", str(new / "second"), text="x")
            self.assertEqual((code, error.splitlines()[-1]), (1, "fail: cannot write in %s" % new))
        finally:
            new.chmod(0o700)

    def test_each_script_parses(self):
        for name in ("install-windows.sh", "install-macos.sh", "install-linux.sh", "uninstall-windows.sh", "uninstall-macos.sh", "uninstall-linux.sh"):
            with self.subTest(name=name):
                done = subprocess.run(["bash", "-n", str(Path(HELPER).with_name(name))], capture_output=True, text=True)
                self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_each_script_starts_python_in_isolated_mode(self):
        windows, macos = self.script("install-windows.sh"), self.script("install-macos.sh")
        self.assertIn('-e $python -I $dest/board_launcher.py \\"%1\\"', windows)
        self.assertIn('quoted form of "$(as_text "$python")" & " -I " & quoted form of "$(as_text "$dest/board_launcher.py")"', macos)
        linux = self.script("install-linux.sh")
        self.assertIn('Exec=$python -I $dest/board_launcher.py %u', linux)
        for text in (windows, macos, linux):
            self.assertNotRegex(text, r'python"? "?\$dest/board_launcher\.py', "no start of the helper without -I")

    def test_the_windows_command_starts_the_helper_without_a_console_window(self):
        windows = self.script("install-windows.sh")
        lines = [line.strip() for line in windows.splitlines()]
        # conhost.exe is a windowless program. With --headless it gives wsl.exe a console that has no window,
        # so Windows opens no console window and no terminal tab for the start of the helper.
        self.assertIn('host="\\"$conhost_win\\" --headless "', lines)
        self.assertIn('command="$host\\"$wsl_win\\" -d $distro -e $python -I $dest/board_launcher.py \\"%1\\""', lines)
        self.assertIn('conhost_win="$(wslpath -w "$(find_exe conhost.exe)")"', lines)
        self.assertEqual(windows.count("%1"), 1, "the URL is one quoted word, one time")
        # A launcher that passes the URL through a shell can run text from the URL as a command.
        self.assertNotRegex("\n".join(line for line in lines if line.startswith("command=")), r"wslg|sh(\.exe)? -l?c\b|cmd(\.exe)? /c",
                            "the registry command has no shell line")
        self.assertEqual([line for line in lines if "shell\\\\open\\\\command" in line],
                         ['"$reg" add "$key\\\\shell\\\\open\\\\command" /ve /d "$command" /f >/dev/null'])
        for word in ("mshta", "start /min", "-WindowStyle"):
            self.assertNotIn(word, windows)

    def test_the_macos_install_opens_a_link_only_for_a_configuration_that_it_created(self):
        lines = [line.strip() for line in self.script("install-macos.sh").splitlines()]
        self.assertIn('[ -e "$config" ] || { put 600 "$config" < "$here/config.example.json"; created=1; }', lines)
        self.assertIn("created=0", lines)
        opens = [i for i, line in enumerate(lines) if line.startswith("open ")]
        self.assertEqual(len(opens), 1)
        branch = [line for line in lines[:opens[0]] if line.startswith(("if ", "elif ", "else"))][-1]
        self.assertEqual(branch, 'elif [ "$created" = 1 ]; then')
        self.assertIn('echo "Test it: open \\"$link\\""', lines)

    def test_each_install_script_runs_the_helper_without_the_configuration_variable(self):
        for name in ("install-windows.sh", "install-macos.sh", "install-linux.sh"):
            with self.subTest(name=name):
                text = self.script(name)
                calls = [line.strip() for line in text.splitlines() if "$dest/board_launcher.py" in line and not line.strip().startswith(("#", "echo", "put", "put "))
                         and re.search(r'--(check|report|test-link)', line)]
                self.assertGreaterEqual(len(calls), 2)
                for call in calls:
                    self.assertIn('env -u BOARD_LAUNCHER_CONFIG -u XDG_CONFIG_HOME -u XDG_STATE_HOME "$python" -I "$dest/board_launcher.py"', call)
                for flag in ("--check", "--report", "--test-link"):
                    self.assertEqual(text.count('"$python" -I "$dest/board_launcher.py" ' + flag),
                                     text.count('env -u BOARD_LAUNCHER_CONFIG -u XDG_CONFIG_HOME -u XDG_STATE_HOME "$python" -I "$dest/board_launcher.py" ' + flag), flag)
                lines = text.splitlines()
                at = [i for i, line in enumerate(lines) if line.startswith('if [ -n "${BOARD_LAUNCHER_CONFIG:-}" ]; then')]
                self.assertEqual(len(at), 1)
                self.assertLess(at[0], lines.index('echo "Helper:        $dest/board_launcher.py"'), "the line shows in the dry run too")
                block = "\n".join(['config=/home/user/.config/board-launcher/config.json'] + lines[at[0]:at[0] + 3])
                env = {k: v for k, v in os.environ.items() if k != "BOARD_LAUNCHER_CONFIG"}
                done = subprocess.run(["bash", "-c", block], capture_output=True, text=True, env=env, timeout=20)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
                env["BOARD_LAUNCHER_CONFIG"] = "/home/user/other.json"
                done = subprocess.run(["bash", "-c", block], capture_output=True, text=True, env=env, timeout=20)
                self.assertEqual(done.returncode, 0)
                self.assertEqual(done.stdout.count("\n"), 1)
                self.assertIn("ignores it", done.stdout)
                self.assertIn("/home/user/.config/board-launcher/config.json", done.stdout)

    def test_the_helper_call_of_an_install_script_does_not_see_the_variable(self):
        tmp = tempfile.TemporaryDirectory(dir=os.path.realpath(tempfile.gettempdir()))
        self.addCleanup(tmp.cleanup)
        fake = Path(tmp.name) / "fake.sh"
        fake.write_text('#!/bin/sh\nprintf "%s" "${BOARD_LAUNCHER_CONFIG-unset}${XDG_CONFIG_HOME-unset}${XDG_STATE_HOME-unset}"\n')
        fake.chmod(0o700)
        for name in ("install-windows.sh", "install-macos.sh", "install-linux.sh"):
            with self.subTest(name=name):
                call = [line.strip() for line in self.script(name).splitlines() if "--test-link" in line and "env -u" in line][0]
                call = call[call.index("env -u"):call.index(" 2>/dev/null")]
                call = call.replace('"$python" -I "$dest/board_launcher.py"', '"$python"')
                env = dict(os.environ, BOARD_LAUNCHER_CONFIG="/home/user/other.json", XDG_CONFIG_HOME="/home/user/c", XDG_STATE_HOME="/home/user/s")
                done = subprocess.run(["bash", "-c", 'python="$1"; ' + call, "x", str(fake)], capture_output=True, text=True, env=env, timeout=20)
                self.assertEqual((done.returncode, done.stdout), (0, "unsetunsetunset"))

    def test_the_install_scripts_use_the_default_folders_and_say_that_they_ignore_xdg_variables(self):
        for name in ("install-windows.sh", "install-macos.sh", "install-linux.sh"):
            with self.subTest(name=name):
                text = self.script(name)
                self.assertIn('config="$HOME/.config/board-launcher/config.json"', text)
                self.assertNotIn("XDG_CONFIG_HOME:-$HOME", text)
                lines = text.splitlines()
                at = [i for i, line in enumerate(lines) if line.startswith('if [ -n "${XDG_CONFIG_HOME:-}"')][0]
                block = "\n".join(lines[at:at + 3])
                env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")}
                done = subprocess.run(["bash", "-c", block], capture_output=True, text=True, env=env, timeout=20)
                self.assertEqual((done.returncode, done.stdout), (0, ""))
                done = subprocess.run(["bash", "-c", block], capture_output=True, text=True, env=dict(env, XDG_STATE_HOME="/home/user/s"), timeout=20)
                self.assertEqual(done.returncode, 0)
                self.assertIn("ignores them", done.stdout)

    def test_the_windows_scripts_take_system_programs_from_the_windows_folder_and_absolute_paths_only(self):
        text = self.script("install-windows.sh")
        import re as _re
        found = _re.search(r"^find_exe\(\) \{\n.*?^\}\n", text, _re.M | _re.S)
        self.assertTrue(found)
        function = found.group(0)
        self.assertLess(function.index("/mnt/c/Windows/System32/$1"), function.index("command -v"), "the Windows folder comes first")
        self.assertNotIn("command -v powershell.exe", text)
        tmp = tempfile.TemporaryDirectory(dir=os.path.realpath(tempfile.gettempdir()))
        self.addCleanup(tmp.cleanup)
        fake = Path(tmp.name) / "bin"
        fake.mkdir()
        (fake / "reg.exe").write_text("#!/bin/sh\n")
        (fake / "reg.exe").chmod(0o755)
        system = Path(tmp.name) / "system"
        system.mkdir()
        part = 'fail() { echo "fail: $*" >&2; exit 1; }\n' + function.replace("/mnt/c/Windows/System32", str(system)) + 'find_exe "$1"\n'
        for path, want in ((str(fake) + ":/usr/bin", str(fake) + "/reg.exe"), (".", None), ("bin", None)):
            with self.subTest(path=path):
                done = subprocess.run([shutil.which("bash"), "-c", part, "x", "reg.exe"], capture_output=True, text=True, cwd=str(fake.parent) if path == "bin" else str(fake),
                                      env={"PATH": path}, timeout=20)
                if want:
                    self.assertEqual((done.returncode, done.stdout.strip()), (0, want))
                else:
                    self.assertEqual((done.returncode, done.stdout), (1, ""))
                    self.assertIn("not found as an absolute path", done.stderr)
        (system / "reg.exe").write_text("#!/bin/sh\n")
        (system / "reg.exe").chmod(0o755)
        done = subprocess.run([shutil.which("bash"), "-c", part, "x", "reg.exe"], capture_output=True, text=True, env={"PATH": str(fake)}, timeout=20)
        self.assertEqual(done.stdout.strip(), str(system / "reg.exe"), "the Windows folder wins over PATH")
        self.assertIn('case "$wt" in /*) ;; *) wt="" ;; esac', text)
        lines = self.script("uninstall-windows.sh").splitlines()
        self.assertLess([i for i, l in enumerate(lines) if "System32/reg.exe" in l][0], [i for i, l in enumerate(lines) if "command -v reg.exe" in l][0])
        self.assertIn('case "$reg" in /*) ;; *) reg="" ;; esac', lines)

    def test_uninstall_removes_no_state_file_through_a_link_and_removes_them_in_a_folder(self):
        for name in ("uninstall-windows.sh", "uninstall-macos.sh", "uninstall-linux.sh"):
            with self.subTest(name=name):
                lines = self.script(name).splitlines()
                first = [i for i, line in enumerate(lines) if line.startswith("state=")][0]
                end = lines.index("fi", first)
                block = "\n".join(lines[first:end + 1])
                self.assertLess(block.index('if [ -L "$state" ]'), block.index("rm -f"), "the test of the link comes first")
                tmp = tempfile.TemporaryDirectory(dir=os.path.realpath(tempfile.gettempdir()))
                self.addCleanup(tmp.cleanup)
                target = Path(tmp.name) / "target"
                target.mkdir()
                for file in ("log", "last", "last.term.home", "lock", "keep"):
                    (target / file).write_text("x")
                base = Path(tmp.name) / "home" / ".local" / "state"
                base.mkdir(parents=True)
                (base / "board-launcher").symlink_to(target)
                env = {"PATH": os.environ["PATH"], "HOME": str(Path(tmp.name) / "home"), "XDG_STATE_HOME": str(Path(tmp.name) / "elsewhere")}
                done = subprocess.run([shutil.which("bash"), "-c", "set -euo pipefail\n" + block], capture_output=True, text=True, env=env, timeout=20)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(sorted(p.name for p in target.iterdir()), ["keep", "last", "last.term.home", "lock", "log"], "nothing in the target of the link is removed")
                self.assertIn("is a link, so its files were not removed", done.stdout)
                self.assertNotIn("Removed", done.stdout)
                (base / "board-launcher").unlink()
                real = base / "board-launcher"
                real.mkdir()
                for file in ("log", "last", "last.term.home", "lock", "keep"):
                    (real / file).write_text("x")
                done = subprocess.run([shutil.which("bash"), "-c", "set -euo pipefail\n" + block], capture_output=True, text=True, env=env, timeout=20)
                self.assertEqual((done.returncode, done.stdout, sorted(p.name for p in real.iterdir())), (0, "Removed the state files of %s\n" % real, ["keep"]))

    def test_uninstall_removes_no_helper_file_through_a_link(self):
        for name, files in (("uninstall-windows.sh", ("board_launcher.py", "install.json")), ("uninstall-macos.sh", ("board_launcher.py",)),
                            ("uninstall-linux.sh", ("board_launcher.py", "install.json"))):
            with self.subTest(name=name):
                lines = self.script(name).splitlines()
                first = [i for i, line in enumerate(lines) if line.startswith('if [ -L "$dest" ]')][0]
                block = "\n".join(lines[first:lines.index("fi", first) + 1])
                tmp = tempfile.TemporaryDirectory(dir=os.path.realpath(tempfile.gettempdir()))
                self.addCleanup(tmp.cleanup)
                target = Path(tmp.name) / "target"
                target.mkdir()
                for file in files:
                    (target / file).write_text("x")
                link = Path(tmp.name) / "dest"
                link.symlink_to(target)
                run = lambda: subprocess.run([shutil.which("bash"), "-c", 'set -euo pipefail\ndest="$1"\n' + block, "x", str(link)],
                                             capture_output=True, text=True, env={"PATH": os.environ["PATH"]}, timeout=20)
                done = run()
                self.assertEqual((done.returncode, sorted(p.name for p in target.iterdir())), (0, sorted(files)))
                self.assertIn("is a link, so the helper in it was not removed", done.stdout)
                self.assertNotIn("Removed", done.stdout)
                link.unlink()
                link.mkdir()
                for file in files:
                    (link / file).write_text("x")
                done = run()
                self.assertEqual((done.returncode, list(link.parent.glob("dest"))), (0, []), "the folder is removed when it is empty")
                self.assertIn("Removed the helper", done.stdout)

    def test_uninstall_says_what_stays(self):
        for name in ("uninstall-windows.sh", "uninstall-macos.sh", "uninstall-linux.sh"):
            with self.subTest(name=name):
                text = self.script(name)
                self.assertIn('\\"Always allow\\"', text)
                self.assertIn("Delete browsing data", text)
                self.assertIn("The configuration file stays", text)
        self.assertIn("tccutil reset AppleEvents local.board-launcher", self.script("uninstall-macos.sh"))

    def test_the_macos_install_leaves_no_temporary_file(self):
        text = self.script("install-macos.sh")
        self.assertIn('tmp="$(mktemp -d -t board-launcher)"', text)
        self.assertIn("trap 'rm -rf \"$tmp\"' EXIT", text)
        self.assertNotIn("$(mktemp -t board-launcher).applescript", text)

    def test_the_macos_install_asks_a_plain_question(self):
        text = self.script("install-macos.sh")
        self.assertIn('echo "A window asks if the link may open. Click OK within 30 seconds."', text)
        self.assertIn("sleep 30", text)
        self.assertIn('echo "Did you click OK, and did an iTerm tab open for $link?"', text)
        self.assertIn('echo "Then check that an iTerm tab opened for $link."', text)
        self.assertIn('env -u BOARD_LAUNCHER_CONFIG -u XDG_CONFIG_HOME -u XDG_STATE_HOME "$python" -I "$dest/board_launcher.py" --report', text, "the report line stays")

    def test_the_windows_install_has_a_switch_for_the_plain_wsl_command(self):
        windows = self.script("install-windows.sh")
        lines = windows.splitlines()
        first, last = lines.index('host="\\"$conhost_win\\" --headless "'), [i for i, line in enumerate(lines) if line.startswith("command=")]
        self.assertEqual(len(last), 1, "one command line for both forms")
        self.assertEqual(lines[first + 1:last[0]], ['[ "${BOARD_LAUNCHER_PLAIN_WSL:-}" = 1 ] && host=""'])
        part = "\n".join(["set -euo pipefail", "conhost_win='C:\\Windows\\System32\\conhost.exe'", "wsl_win='C:\\Windows\\System32\\wsl.exe'",
                          "distro=Sample python=/usr/bin/python3 dest=/home/user/.local/share/board-launcher"]
                         + lines[first:last[0] + 1] + ['printf "%s" "$command"'])
        plain = '"C:\\Windows\\System32\\wsl.exe" -d Sample -e /usr/bin/python3 -I /home/user/.local/share/board-launcher/board_launcher.py "%1"'
        hidden = '"C:\\Windows\\System32\\conhost.exe" --headless ' + plain
        for value, want in ((None, hidden), ("", hidden), ("0", hidden), ("yes", hidden), ("1", plain)):
            with self.subTest(value=value):
                env = {name: text for name, text in os.environ.items() if name != "BOARD_LAUNCHER_PLAIN_WSL"}
                if value is not None:
                    env["BOARD_LAUNCHER_PLAIN_WSL"] = value
                done = subprocess.run(["bash", "-c", part], capture_output=True, text=True, env=env, timeout=20)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, want, ""))
        self.assertEqual(subprocess.run(["bash", "-n", str(Path(HELPER).with_name("install-windows.sh"))], capture_output=True).returncode, 0)
        self.assertIn("#   BOARD_LAUNCHER_PLAIN_WSL=1 bash install-windows.sh", windows)

    def test_the_windows_command_puts_the_url_last_and_in_quotes(self):
        windows = self.script("install-windows.sh")
        lines = windows.splitlines()
        first, last = lines.index('host="\\"$conhost_win\\" --headless "'), [i for i, line in enumerate(lines) if line.startswith("command=")]
        self.assertEqual(len(last), 1)
        # The dry run prints this variable, and the install writes the same variable to the registry.
        self.assertIn('echo "Command:       $command"', lines)
        self.assertIn('"$reg" add "$key\\\\shell\\\\open\\\\command" /ve /d "$command" /f >/dev/null', lines)
        self.assertEqual([line for line in lines[last[0] + 1:] if re.match(r"\s*command\+?=", line)], [], "no later line changes the command")
        part = "\n".join(["set -euo pipefail", "conhost_win='C:\\Windows\\System32\\conhost.exe'", "wsl_win='C:\\Windows\\System32\\wsl.exe'",
                          "distro=Sample python=/usr/bin/python3 dest=/home/user/.local/share/board-launcher"]
                         + lines[first:last[0] + 1] + ['printf "%s" "$command"'])
        for value in (None, "1"):
            with self.subTest(value=value):
                env = {name: text for name, text in os.environ.items() if name != "BOARD_LAUNCHER_PLAIN_WSL"}
                if value is not None:
                    env["BOARD_LAUNCHER_PLAIN_WSL"] = value
                done = subprocess.run(["bash", "-c", part], capture_output=True, text=True, env=env, timeout=20)
                self.assertEqual((done.returncode, done.stderr), (0, ""))
                command = done.stdout
                self.assertTrue(command.endswith(' /home/user/.local/share/board-launcher/board_launcher.py "%1"'), command)
                self.assertEqual(command.count("%"), 1, "the URL is in the command one time, and no other variable is")
                words = command.split(" ")
                self.assertEqual(words[-1], '"%1"', "the URL is the last word, in quotes")
                at = words.index("-e")
                self.assertEqual(words[at + 1:], ["/usr/bin/python3", "-I", "/home/user/.local/share/board-launcher/board_launcher.py", '"%1"'],
                                 "-e comes before the Python program, and no option of the helper is in the command")
                self.assertEqual(words[at - 3:at], ['"C:\\Windows\\System32\\wsl.exe"', "-d", "Sample"])

    def test_uninstall_removes_the_mark_of_each_name(self):
        for name in ("uninstall-windows.sh", "uninstall-macos.sh", "uninstall-linux.sh"):
            with self.subTest(name=name):
                self.assertIn(' "$state"/last.*', self.script(name))
                self.assertIn(' "$state"/ask.* "$state"/declined.*', self.script(name))
        # The pattern declined.* covers the marks of each name and the marks of all names.
        own, ceiling, total = module().ask_marks("agent", "sample-project")
        for mark in [own] + ceiling + total:
            self.assertRegex(mark.name, r"^(ask|declined)\.[a-z0-9.-]+$")
        self.assertEqual((len(ceiling), len(total)), (3, 6))


def parse_exec(line, url):
    """The Exec value of a desktop entry as the Desktop Entry Specification reads it: the escapes of a string value first, then the
    double quotes (inside them a backslash escapes a double quote, a backtick, a dollar sign and a backslash), then the field codes."""
    text = re.sub(r"\\(.)", lambda m: {"s": " ", "n": "\n", "t": "\t", "r": "\r", "\\": "\\"}.get(m.group(1), m.group(0)), line)
    words, current, quoted, started, at = [], "", False, False, 0
    while at < len(text):
        char = text[at]
        if quoted and char == "\\" and at + 1 < len(text) and text[at + 1] in '"` $\\':
            current += text[at + 1]
            at += 2
            continue
        if char == '"':
            quoted = not quoted
            started = True
        elif not quoted and char in " \t":
            if started or current:
                words.append(current)
            current, started = "", False
        else:
            current += char
        at += 1
    if started or current:
        words.append(current)
    return [w.replace("%%", "\0").replace("%u", url).replace("\0", "%") for w in words]


class LinuxWindowTest(Case):
    """The confirm window of plain Linux is zenity. A stand-in program takes its place, so no window shows."""

    def setUp(self):
        super().setUp()
        self.helper = module()
        self.seen = Path(self.tmp.name) / "seen"
        self.seen.mkdir()
        self.set_status(0)
        self.fake = str(Path(self.tmp.name) / "zenity")
        # The stand-in writes each word of its command line, a part of its environment and its input. It ends with the status of the file.
        Path(self.fake).write_text("\n".join((
            "#!/bin/sh",
            "d=%s" % shlex.quote(str(self.seen)),
            'n=0; [ -e "$d/count" ] && n="$(cat "$d/count")"; echo $((n + 1)) > "$d/count"',
            'printf "%s\\0" "$@" > "$d/argv"',
            'printf "%s\\0" "${ZENITY_OK-unset}" "${ZENITY_CANCEL-unset}" "${ZENITY_ESC-unset}" "${ZENITY_EXTRA-unset}" "${ZENITY_ERROR-unset}" '
            '"${ZENITY_TIMEOUT-unset}" "${DIALOG_OK-unset}" "${DIALOG_CANCEL-unset}" "${DIALOG_TIMEOUT-unset}" > "$d/env"',
            'cat > "$d/stdin"',
            's="$(cat "$d/status")"',
            '[ "$s" = kill ] && kill -9 $$',
            'echo reached > "$d/reached"',
            'exit "$s"')) + "\n")
        os.chmod(self.fake, 0o755)

    def set_status(self, status):
        (self.seen / "status").write_text(str(status))

    def words(self, name="argv"):
        data = (self.seen / name).read_bytes()
        words = [os.fsdecode(w) for w in data.split(b"\0")[:-1]]
        return [self.fake] + words if name == "argv" else words

    def runs(self):
        return int((self.seen / "count").read_text()) if (self.seen / "count").exists() else 0

    def no_question(self):
        """No question window was shown: zenity did not run, or it ran for a note."""
        self.assertTrue(self.runs() == 0 or self.words()[1] == "--warning")

    def linux(self, program=None, display=True, **env):
        """A plain Linux desktop: the system is named here, zenity is the stand-in, and the session has a display."""
        stack = contextlib.ExitStack()
        base = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY") and not k.startswith(("ZENITY_", "DIALOG_"))}
        if display is True:
            base["DISPLAY"] = ":0"
        elif display:
            base.update(display)
        base.update(env)
        stack.enter_context(mock.patch.dict(os.environ, base, clear=True))
        stack.enter_context(mock.patch.object(self.helper, "is_wsl", lambda: False))
        stack.enter_context(mock.patch.object(self.helper, "installed", lambda: {}))
        stack.enter_context(mock.patch.object(self.helper, "ZENITY", program or self.fake))
        stack.enter_context(mock.patch.object(self.helper, "acl_reader", lambda: (lambda fd, path, is_folder: False)))
        stack.enter_context(mock.patch.object(self.helper, "sys", types.SimpleNamespace(
            platform="linux", executable=sys.executable, stderr=sys.stderr, stdin=sys.stdin, version_info=sys.version_info)))
        return stack

    def test_the_program_is_the_system_zenity(self):
        self.assertEqual(self.helper.ZENITY, "/usr/bin/zenity")

    def test_only_the_status_0_is_a_yes_and_only_the_status_5_is_the_end_of_the_wait(self):
        for status, want in ((0, "ok"), (5, "timeout"), (1, "cancel"), (2, "cancel"), (4, "cancel"), (6, "cancel"), (255, "cancel"), ("kill", "cancel")):
            with self.subTest(status=status), self.linux():
                self.set_status(status)
                (self.seen / "reached").unlink(missing_ok=True)
                self.assertEqual(self.helper.dialog("text", True), want)
                # The stand-in writes this file after its kill line, so a stand-in that was killed by a signal never writes it.
                self.assertEqual((self.seen / "reached").exists(), status != "kill", "the kill case ends by a signal, not by an exit status")

    def test_the_question_has_fixed_words_with_cancel_as_the_default_and_the_text_in_one_word(self):
        text = "A link asks to open term/home on this computer.\nOpen it?"
        with self.linux():
            self.assertEqual(self.helper.dialog(text, True), "ok")
        self.assertEqual(self.words(), [self.fake, "--question", "--no-markup", "--title=Board Launcher", "--text=" + text, "--ok-label=OK",
                                         "--cancel-label=Cancel", "--default-cancel", "--timeout=%d" % self.helper.ask_seconds(text)])
        self.assertEqual((self.seen / "stdin").read_bytes(), b"", "the text does not come through the input")

    def test_the_text_reaches_zenity_unchanged_and_never_as_an_option_or_markup(self):
        texts = ['["a \\"quoted\\" word", "back\\\\slash", "\\u202e"]', "x \x26 y \x3cb\x3ebold\x3c/b\x3e \x26lt; \x26amp; \x3e", "tab\there\nline two\n\nline four",
                 "--version", "-e", "%s %d %% $(exit 0) `exit 0` ; | \x26", "a\\nb \\t \\x41 \\101 \\\\", "right-to-left \u202e override", "caf\u00e9 \u0142"]
        for ask in (True, False):
            for text in texts:
                with self.subTest(ask=ask, text=text), self.linux():
                    self.helper.dialog(text, ask)
                    words = self.words()
                    self.assertEqual(words[:5], [self.fake, "--question" if ask else "--warning", "--no-markup", "--title=Board Launcher", "--text=" + text])
                    self.assertEqual([w for w in words if w.startswith("--text=")], ["--text=" + text], "the text is one word")
                    self.assertEqual(len(words), 9 if ask else 7)

    def test_the_text_of_a_real_question_is_one_word_of_the_command_line(self):
        self.write(dict(CONFIG, term={"build": {"cwd": "/srv/work", "argv": ["make", 'say "hi" \\ \u202e \x3cb\x3e \x26amp;']}}))
        with self.linux(BOARD_LAUNCHER_CONFIG=str(self.config)):
            message = self.helper.question_text(self.helper.load_config(), "term", "build")
            self.helper.dialog(message, True)
        self.assertIn('\\"hi\\"', message)
        self.assertIn("\\\\", message)
        self.assertIn("\\u202e", message)
        self.assertIn("\x26amp;", message)
        # The text is one word. Its only change is a line break after each 80 characters of a run.
        self.assertEqual([w for w in self.words() if w.startswith("--text=")], ["--text=" + self.helper.broken_lines(message)])
        self.assertEqual(self.helper.broken_lines(message).replace("\n", ""), message.replace("\n", ""))

    def test_a_run_of_characters_gets_a_line_break_after_80_characters(self):
        broken = self.helper.broken_lines
        self.assertEqual(self.helper.ZENITY_LINE_WIDTH, 80)
        self.assertEqual(broken("a" * 80), "a" * 80, "80 characters stay as they are")
        self.assertEqual(broken("a" * 81), "a" * 80 + "\n" + "a")
        self.assertEqual(broken("a" * 200), "a" * 80 + "\n" + "a" * 80 + "\n" + "a" * 40)
        self.assertEqual(broken("a" * 160), "a" * 80 + "\n" + "a" * 80)
        # A real line break starts a new run, and an empty line stays.
        self.assertEqual(broken("x\n\n" + "b" * 90 + "\ny"), "x\n\n" + "b" * 80 + "\n" + "b" * 10 + "\ny")
        self.assertEqual(broken(""), "")
        self.assertEqual(broken("short text\nOpen it?"), "short text\nOpen it?")

    def test_text_with_spaces_is_left_to_the_word_wrap_of_zenity(self):
        broken = self.helper.broken_lines
        # A line of 81 characters that has spaces gets no break, so a ":" never sits alone on the next line (the window of the ide question).
        prose = "It starts this program at once, with no terminal tab. Each word is a JSON string:"
        self.assertEqual(len(prose), 81)
        self.assertEqual(broken(prose), prose)
        long_prose = " ".join(["word"] * 60)
        self.assertEqual(broken(long_prose), long_prose)
        self.assertEqual(broken("a\tb " + "c" * 80 + " d\te"), "a\tb " + "c" * 80 + " d\te", "a word of exactly 80 stays")
        # A long word between spaces and tabs is the only part that gets breaks.
        self.assertEqual(broken("see " + "w" * 170 + "\tend"), "see " + "w" * 80 + "\n" + "w" * 80 + "\n" + "w" * 10 + "\tend")
        # The word is counted from its first character, not from the start of the line.
        self.assertEqual(broken("[\"tmux\", \"" + "k" * 85 + "\"]"), "[\"tmux\", " + "\"" + "k" * 79 + "\n" + "k" * 6 + "\"]")

    def test_the_text_of_a_real_question_with_short_words_gets_no_break(self):
        self.write(dict(CONFIG, term={"build": {"cwd": "/srv/work", "argv": ["make", "all"]}}))
        with self.linux(BOARD_LAUNCHER_CONFIG=str(self.config)):
            message = self.helper.question_text(self.helper.load_config(), "term", "build")
        self.assertTrue(any(len(line) > 80 for line in message.split("\n")), "the prose has a line of more than 80 characters")
        self.assertEqual(self.helper.broken_lines(message), message)

    def test_a_long_run_of_spaces_in_a_word_wraps_and_loses_no_character(self):
        broken = self.helper.broken_lines
        text = "a" + " " * 900 + "b"
        shown = broken(text)
        self.assertEqual(shown.replace("\n", ""), text)
        self.assertLessEqual(max(len(line) for line in shown.split("\n")), 80)
        # Inside a command: the run of spaces gets its own breaks, so no line holds more than 80 spaces. The text before the word
        # stays on the first line, so that line can be longer; every other line holds at most 80.
        text = '["touch", "a' + " " * 900 + 'b"]'
        shown = broken(text)
        self.assertEqual(shown.replace("\n", ""), text)
        self.assertLessEqual(max(len(line) - len(line.lstrip(" ")) for line in shown.split("\n")), 80)
        self.assertLessEqual(max(len(line) for line in shown.split("\n")[1:]), 80)
        self.assertEqual(broken(" " * 80), " " * 80)

    def test_a_break_counts_a_backslash_u_as_an_escape_only_with_four_hex_digits(self):
        broken = self.helper.broken_lines
        bs = chr(92)
        # Text with many bare \u (no hex digits): the breaks stay far apart, no line of 1 or 2 characters.
        for pad in range(0, 8):
            text = "x" * pad + (bs + "u") * 300
            with self.subTest(pad=pad):
                shown = broken(text)
                self.assertEqual(shown.replace("\n", ""), text)
                lines = shown.split("\n")
                self.assertLessEqual(max(len(line) for line in lines), 80)
                self.assertGreaterEqual(min(len(line) for line in lines[:-1]), 78)
        # With four hex digits it is an escape and the break moves back; with three it is plain text and the break may fall inside.
        self.assertEqual(broken("x" * 77 + bs + "u202e" + "y"), "x" * 77 + "\n" + bs + "u202ey")
        self.assertEqual(broken("x" * 77 + bs + "u202" + "yy"), "x" * 77 + bs + "u2" + "\n" + "02yy")
        self.assertEqual(broken("x" * 77 + bs + "u20g2" + "yy"), "x" * 77 + bs + "u2" + "\n" + "0g2yy")

    def test_a_break_that_finds_no_place_is_a_hard_cut_and_the_loop_ends(self):
        broken = self.helper.broken_lines
        bs = chr(92)
        # Width 1 over two backslashes: the only place before the width is the start. The cut falls at the width instead of looping.
        self.assertEqual(broken(bs + bs, 1), bs + "\n" + bs)
        self.assertEqual(broken(bs * 5, 1), "\n".join([bs] * 5))
        # The same through a function that finds no place at all.
        with mock.patch.object(self.helper, "break_before", lambda line, start, end: start):
            self.assertEqual(broken("a" * 10, 4), "aaaa\naaaa\naa")
            self.assertEqual(broken("b" * 4 + " " + "c" * 9, 4), "bbbb " + "cccc\ncccc\nc")

    def test_a_break_never_falls_inside_an_escape_of_the_quoted_command(self):
        broken = self.helper.broken_lines
        bs = chr(92)
        # The 80th character ends inside \u202e: the break moves back to before the backslash.
        text = "x" * 75 + bs + "u202e" + "yy"
        self.assertEqual(broken(text), "x" * 75 + "\n" + bs + "u202eyy")
        # Every place of the escape is tried: no line ends in \, \u, \u2, \u20 or \u202.
        for pad in range(70, 80):
            text = "x" * pad + bs + "u202e" + "z" * 10
            with self.subTest(pad=pad):
                shown = broken(text)
                self.assertEqual(shown.replace("\n", ""), text)
                for line in shown.split("\n"):
                    self.assertLessEqual(len(line), 80)
                    self.assertNotRegex(line, r"\\(u[0-9a-f]{0,3})?$")
        # A break after the backslash of \" moves back to before it, so the next line does not start with a lone quote.
        text = "x" * 79 + bs + '"rm'
        self.assertEqual(broken(text), "x" * 79 + "\n" + bs + '"rm')
        # \\ is one escape: a break between its two backslashes moves back, a break after it stays.
        self.assertEqual(broken("x" * 79 + bs + bs + "ab"), "x" * 79 + "\n" + bs + bs + "ab")
        self.assertEqual(broken("x" * 78 + bs + bs + "ab"), "x" * 78 + bs + bs + "\n" + "ab")
        # A backslash that is the second half of \\ followed by u is plain text, not the start of \\u: the break may fall after it.
        text = "x" * 77 + bs + bs + "u2"
        self.assertEqual(broken(text), "x" * 77 + bs + bs + "u" + "\n" + "2")
        # An escape that is wider than the room left is never cut, however many follow each other.
        text = (bs + "u202e") * 40
        shown = broken(text)
        self.assertEqual(shown.replace("\n", ""), text)
        self.assertTrue(all(len(line) <= 80 and line.endswith("e") for line in shown.split("\n")[:-1]), shown)

    def test_zenity_gets_a_long_word_in_runs_of_at_most_80_characters_and_loses_no_character(self):
        word = "W" * 900
        text = "Open this command?\n[\"tmux\", \"" + word + "\"]\nOpen it?"
        for ask in (True, False):
            with self.subTest(ask=ask), self.linux():
                self.helper.dialog(text, ask)
                shown = [w for w in self.words() if w.startswith("--text=")]
                self.assertEqual(len(shown), 1)
                self.assertLessEqual(max(len(run) for run in re.findall(r"[^ \t\n]+", shown[0][len("--text="):])), 80)
                self.assertEqual(shown[0][len("--text="):].replace("\n", ""), text.replace("\n", ""), "only line breaks were added")

    def test_the_breaks_come_after_the_limit_of_the_command_so_a_long_entry_still_opens(self):
        # The limit counts the command as question_text builds it. The breaks that the window gets later do not count.
        self.write(dict(CONFIG, term={"build": {"cwd": "/srv/work", "argv": ["make", "x" * 700]}}))
        with self.linux(BOARD_LAUNCHER_CONFIG=str(self.config)):
            cfg = self.helper.load_config()
            message = self.helper.question_text(cfg, "term", "build")
            self.assertGreater(len(message), 900, "a long command that is within the limit")
            self.helper.dialog(message, True)
            text = [w for w in self.words() if w.startswith("--text=")][0][len("--text="):]
            self.assertGreater(len(text), len(message), "the window text has the added breaks")
            self.assertLessEqual(max(len(run) for run in re.findall(r"[^ \t\n]+", text)), 80)
            self.write(dict(CONFIG, term={"build": {"cwd": "/srv/work", "argv": ["make", "x" * 1100]}}))
            with self.assertRaises(self.helper.Failed):
                self.helper.question_text(self.helper.load_config(), "term", "build")

    def test_the_note_is_a_warning_with_one_button_and_the_same_text_rule(self):
        text = 'Could not open term/home.\nthe folder "x" \x26 \\ is missing\nLog: /home/user/.local/state/board-launcher/log'
        with self.linux():
            self.assertEqual(self.helper.dialog(text, False), "ok")
        self.assertEqual(self.words(), [self.fake, "--warning", "--no-markup", "--title=Board Launcher", "--text=" + text, "--ok-label=OK", "--timeout=15"])

    def test_the_wait_follows_the_one_rule_of_the_other_systems(self):
        short, long_ = "x" * 100, "x" * 1000
        for text in (short, long_):
            with self.subTest(length=len(text)), self.linux():
                self.helper.dialog(text, True)
                self.assertIn("--timeout=%d" % self.helper.ask_seconds(text), self.words())
        self.assertNotEqual(self.helper.ask_seconds(short), self.helper.ask_seconds(long_))

    def test_no_zenity_and_no_graphical_session_give_no_answer_and_start_nothing(self):
        with self.linux(program=self.tmp.name + "/absent/zenity"):
            self.assertIsNone(self.helper.dialog("text", True))
            self.assertIsNone(self.helper.dialog("text", False))
        with self.linux(display=False):
            self.assertIsNone(self.helper.dialog("text", True))
            self.assertIsNone(self.helper.dialog("text", False))
        with self.linux(display={"DISPLAY": ""}):
            self.assertIsNone(self.helper.dialog("text", True), "an empty DISPLAY is no session")
        self.assertEqual(self.runs(), 0)
        with self.linux(display={"WAYLAND_DISPLAY": "wayland-0"}):
            self.assertEqual(self.helper.dialog("text", True), "ok")
        with self.linux(display={"DISPLAY": ":1"}):
            self.assertEqual(self.helper.dialog("text", True), "ok")
        self.assertEqual(self.runs(), 2)

    def test_a_zenity_that_does_not_start_is_never_a_yes(self):
        plain_file = Path(self.tmp.name) / "plain-zenity"
        plain_file.write_text("x")
        plain_file.chmod(0o644)
        for program in (str(plain_file), self.tmp.name):
            with self.subTest(program=program), self.linux(program=program):
                self.assertIsNone(self.helper.dialog("text", True))

    def test_a_text_with_a_nul_character_is_no_answer(self):
        with self.linux():
            self.assertIsNone(self.helper.dialog("a\0b", True))
        self.assertEqual(self.runs(), 0)

    def test_zenity_never_comes_from_path(self):
        folder = Path(self.tmp.name) / "onpath"
        folder.mkdir()
        shutil.copy(self.fake, str(folder / "zenity"))
        path = {"PATH": str(folder) + ":" + os.environ.get("PATH", "")}
        with self.linux(program=self.tmp.name + "/absent/zenity", **path):
            self.assertIsNone(self.helper.zenity_path())
            self.assertIsNone(self.helper.dialog("text", True), "a zenity on PATH does not answer")
        self.assertEqual(self.runs(), 0)
        with self.linux(**path):
            self.assertEqual(self.helper.zenity_path(), self.fake, "without a saved path, the fixed system path")

    def test_a_saved_zenity_path_wins_when_it_is_absolute_and_a_relative_one_is_not_used(self):
        other = Path(self.tmp.name) / "saved" / "zenity"
        other.parent.mkdir()
        shutil.copy(self.fake, str(other))
        shutil.copy(self.fake, str(other.parent / "other-name"))
        with self.linux(program=self.tmp.name + "/absent/zenity"):
            with mock.patch.object(self.helper, "installed", lambda: {"zenity": str(other)}):
                self.assertEqual(self.helper.zenity_path(), str(other))
                self.assertEqual(self.helper.dialog("text", True), "ok")
            with mock.patch.object(self.helper, "installed", lambda: {"zenity": "saved/zenity"}):
                self.assertIsNone(self.helper.zenity_path())
            with mock.patch.object(self.helper, "installed", lambda: {"zenity": str(other.parent / "other-name")}):
                self.assertIsNone(self.helper.zenity_path(), "the saved file must be named zenity")

    def test_zenity_gets_no_variable_that_changes_its_exit_status(self):
        names = ("ZENITY_OK", "ZENITY_CANCEL", "ZENITY_ESC", "ZENITY_EXTRA", "ZENITY_ERROR", "ZENITY_TIMEOUT", "DIALOG_OK", "DIALOG_CANCEL", "DIALOG_TIMEOUT")
        with self.linux(**{name: "0" for name in names}):
            self.set_status(1)
            self.assertEqual(self.helper.dialog("text", True), "cancel")
        self.assertEqual(self.words("env"), ["unset"] * len(names))
        for name in ("OK", "CANCEL", "ESC", "EXTRA", "ERROR", "TIMEOUT"):
            self.assertIn("ZENITY_" + name, self.helper.ZENITY_STATUS_VARIABLES)
            self.assertIn("DIALOG_" + name, self.helper.ZENITY_STATUS_VARIABLES)

    def test_plain_linux_has_a_window_only_where_it_is_not_wsl(self):
        with self.linux():
            self.assertTrue(self.helper.has_window())
            self.assertTrue(self.helper.is_plain_linux())
        with self.linux(), mock.patch.object(self.helper, "is_wsl", lambda: True):
            self.assertTrue(self.helper.has_window())
            self.assertFalse(self.helper.is_plain_linux())

    def real(self, key, answer=0):
        """A launch in this process on plain Linux. zenity is the stand-in that ends with the status "answer"."""
        self.set_status(answer)
        started, logs = [], []
        env = {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/s", "BOARD_LAUNCHER_DRY_RUN": "0"}

        def start(argv):
            # The record of the launch is in the log before the program starts.
            log = Path(self.tmp.name) / "s" / "board-launcher" / "log"
            logs.append(log.read_text() if log.exists() else "")
            started.append(argv)

        out = io.StringIO()
        with self.linux(**env), mock.patch.object(self.helper, "start", start), contextlib.redirect_stdout(out):
            code = self.helper.main(["board-launcher://" + key])
        return code, json.loads(out.getvalue()), started, logs

    def test_ok_opens_the_entry_and_the_log_has_its_record_before_the_start(self):
        code, reply, started, logs = self.real("tmux/demo", 0)
        self.assertEqual((code, reply["state"], len(started), self.runs()), (0, "ok", 1, 1))
        self.assertEqual(len(logs), 1)
        self.assertRegex(logs[0], r" ok tmux/demo\n$")
        self.assertIn("A link asks to open tmux/demo on this computer.", self.words()[4])

    def test_cancel_and_the_end_of_the_wait_open_nothing(self):
        for answer, text in ((1, "cancelled"), (5, "no answer in 30 s"), (255, "cancelled")):
            with self.subTest(answer=answer):
                shutil.rmtree(self.tmp.name + "/s", ignore_errors=True)
                code, reply, started, logs = self.real("tmux/demo", answer)
                self.assertEqual((code, reply["state"], started), (2, "refused", []))
                self.assertIn("not confirmed", reply["text"])
                self.assertIn(text, (Path(self.tmp.name) / "s" / "board-launcher" / "log").read_text())

    def test_no_zenity_or_no_display_refuses_with_the_plain_message_and_opens_nothing(self):
        for name, patch in (("no zenity", {"program": self.tmp.name + "/absent/zenity"}), ("no display", {"display": False})):
            with self.subTest(case=name):
                shutil.rmtree(self.tmp.name + "/s", ignore_errors=True)
                started, out = [], io.StringIO()
                env = {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/s", "BOARD_LAUNCHER_DRY_RUN": "0"}
                with self.linux(**patch, **env), mock.patch.object(self.helper, "start", started.append), contextlib.redirect_stdout(out):
                    code = self.helper.main(["board-launcher://tmux/demo"])
                self.assertEqual((code, json.loads(out.getvalue())["text"], started), (1, "could not ask for confirmation", []))
        self.assertEqual(self.runs(), 0)

    def test_a_log_that_cannot_be_written_stops_the_launch_before_the_question(self):
        (Path(self.tmp.name) / "s" / "board-launcher" / "log").mkdir(parents=True)
        code, reply, started, logs = self.real("tmux/demo", 0)
        self.assertEqual((code, reply["state"], started), (1, "error", []))
        self.assertIn("log", reply["text"])
        self.no_question()

    def test_a_log_that_is_a_link_stops_the_launch_too(self):
        folder = Path(self.tmp.name) / "s" / "board-launcher"
        folder.mkdir(parents=True)
        (folder / "log").symlink_to(Path(self.tmp.name) / "kept.txt")
        code, reply, started, logs = self.real("tmux/demo", 0)
        self.assertEqual((code, reply["state"], started), (1, "error", []))
        self.assertFalse((Path(self.tmp.name) / "kept.txt").exists())
        self.no_question()

    def test_an_entry_that_the_window_cannot_show_in_full_does_not_open(self):
        self.write(dict(CONFIG, term={"long": {"argv": ["x" * 1100]}}))
        code, reply, started, logs = self.real("term/long", 0)
        self.assertEqual((code, reply["state"], started), (1, "error", []))
        self.assertIn("longer than %d characters" % self.helper.SHOWN_LIMIT, reply["text"])
        self.no_question()
        self.write(dict(CONFIG, term={"edge": {"argv": ["x" * 600]}}))
        self.assertEqual(self.real("term/edge", 0)[0], 0)

    def test_a_note_window_is_a_zenity_warning(self):
        code, reply, started, logs = self.real("tmux/other", 0)
        self.assertEqual((code, reply["state"], started), (2, "refused", []))
        words = self.words()
        self.assertEqual(words[1], "--warning")
        self.assertIn("A link asked for a key that is not in your configuration.", words[4])

    def test_a_tab_entry_without_a_terminal_is_refused_with_the_key_to_set_and_an_ide_entry_opens(self):
        self.write({k: v for k, v in CONFIG.items() if k != "terminal"})
        for key in ("tmux/demo", "term/home", "ssh/lab-vm-01", "agent/sample-project"):
            with self.subTest(key=key):
                code, reply, started, logs = self.real(key, 0)
                self.assertEqual((code, reply["state"], started), (1, "error", []))
                self.assertIn('Set "terminal" to {"argv": [...]}', reply["text"])
        self.assertEqual(self.runs(), 1, "the one window is the note about the first refusal, and no question")
        self.no_question()
        shutil.rmtree(self.tmp.name + "/s", ignore_errors=True)
        code, reply, started, logs = self.real("ide/sample-project", 0)
        self.assertEqual((code, reply["state"], started), (0, "ok", [["ide-bin", "--flag", "/srv/sample project"]]))

    def test_a_custom_terminal_is_the_start_of_the_tab_command(self):
        self.write(dict(CONFIG, terminal={"argv": ["xfce4-terminal", "--tab", "-x"]}))
        code, reply, started, logs = self.real("tmux/demo", 0)
        self.assertEqual(code, 0)
        self.assertEqual(started[0][:3], ["xfce4-terminal", "--tab", "-x"])
        self.assertEqual(started[0][4:7], ["-I", HELPER, "--run"])
        self.assertIn('"xfce4-terminal", "--tab", "-x"', self.words()[4])

    def dry(self, *args, **patch):
        out = io.StringIO()
        env = {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/s", "BOARD_LAUNCHER_DRY_RUN": "1"}
        with self.linux(**patch, **env), contextlib.redirect_stdout(out):
            code = self.helper.main(list(args))
        return code, out.getvalue()

    def test_a_dry_run_and_the_check_name_an_absent_zenity_as_the_confirm_window(self):
        self.write(dict(CONFIG, terminal={"argv": [sys.executable]}))
        absent = self.tmp.name + "/absent/zenity"
        code, out = self.dry("board-launcher://tmux/demo", program=absent)
        self.assertEqual((code, json.loads(out)["absent"]), (0, ["confirm window: " + absent]))
        code, out = self.dry("--check", program=absent)
        self.assertIn("absent program: the confirm window needs %s, which was not found" % absent, out.splitlines())
        code, out = self.dry("board-launcher://tmux/demo")
        self.assertEqual((code, "absent" in json.loads(out)), (0, False))
        code, out = self.dry("--check")
        self.assertNotIn("confirm window", out)
        self.assertEqual(self.runs(), 0, "a dry run and a check show no window")

    def test_a_zenity_that_is_not_executable_counts_as_absent(self):
        plain_file = Path(self.tmp.name) / "plain-zenity"
        plain_file.write_text("x")
        plain_file.chmod(0o644)
        with self.linux(program=str(plain_file)):
            self.assertEqual(self.helper.absent_programs({"terminal": None, "wt_path": None}), [("confirm window", str(plain_file))])

    def test_the_check_says_that_the_confirm_window_needs_a_graphical_session(self):
        self.write(dict(CONFIG, terminal={"argv": [sys.executable]}))
        want = "no graphical session: neither DISPLAY nor WAYLAND_DISPLAY is set in this shell, and the confirm window needs a graphical session."
        for display, shown in ((False, True), (True, False), ({"WAYLAND_DISPLAY": "wayland-0"}, False)):
            with self.subTest(display=display):
                code, out = self.dry("--check", display=display)
                self.assertEqual(code, 0, "a note, not an error")
                self.assertEqual(any(line.startswith(want) for line in out.splitlines()), shown, out)

    def test_the_check_says_that_tab_entries_need_a_terminal(self):
        self.write({k: v for k, v in CONFIG.items() if k != "terminal"})
        code, out = self.dry("--check")
        self.assertEqual(code, 0)
        self.assertIn("no terminal: the entries term, tmux, ssh and agent cannot open until the configuration sets", out)
        self.write(dict(CONFIG, terminal={"argv": [sys.executable]}))
        self.assertNotIn("no terminal", self.dry("--check")[1])
        self.write({"ide": CONFIG["ide"], "ide_command": CONFIG["ide_command"]})
        self.assertNotIn("no terminal", self.dry("--check")[1], "an ide entry needs no terminal")

    def test_the_report_names_zenity_and_the_launcher_file(self):
        def report(**patch):
            out = io.StringIO()
            with self.linux(**patch), contextlib.redirect_stdout(out):
                self.assertEqual(self.helper.main(["--report"]), 0)
            return out.getvalue()
        text = report()
        self.assertIn("os=linux ", text)
        self.assertIn("helper=%d zenity=found handler=missing " % self.helper.HELPER_VERSION, text)
        apps = Path(self.tmp.name) / ".local" / "share" / "applications"
        apps.mkdir(parents=True)
        (apps / "board-launcher.desktop").write_text("[Desktop Entry]\n")
        self.assertIn("handler=found", report())
        self.assertIn("zenity=missing", report(program=self.tmp.name + "/absent/zenity"))


def run_script(name, home, path, args=(), env=None):
    """Runs an install or an uninstall script of the helper with a home folder and a PATH of the test."""
    full = {"PATH": path, "HOME": str(home)}
    full.update(env or {})
    return subprocess.run(["bash", str(Path(HELPER).with_name(name)), *args], capture_output=True, text=True, env=full, timeout=120,
                          stdin=subprocess.DEVNULL, cwd=str(home))


@unittest.skipUnless(os.path.exists("/usr/bin/python3"), "the install script names /usr/bin/python3")
class LinuxInstallTest(unittest.TestCase):
    """The install and the uninstall script of a Linux desktop run in a home folder of the test, with stand-ins for the system programs.

    A stand-in uname gives the system that the script sees, so the scripts run on WSL and on macOS too."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=os.path.realpath(tempfile.gettempdir()))
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.logs = self.root / "logs"
        self.logs.mkdir()
        self.make("uname", 'case "$1" in -r) echo "${FAKE_UNAME_R:-6.1.0-generic}";; *) echo "${FAKE_UNAME_S:-Linux}";; esac')
        self.make("zenity", "exit 0")
        self.make("update-desktop-database", 'echo "$@" >> "$FAKE_LOGS/update-desktop-database"')
        # A stand-in of xdg-mime that keeps the default in mimeapps.list, as the generic script does.
        self.make("xdg-mime", "\n".join((
            'echo "$@" >> "$FAKE_LOGS/xdg-mime"',
            'f="$HOME/.config/mimeapps.list"',
            'case "$1" in',
            '  default) mkdir -p "$HOME/.config"; [ -e "$f" ] || echo "[Default Applications]" > "$f"; echo "$3=$2;" >> "$f" ;;',
            '  query) grep "^$3=" "$f" 2>/dev/null | tail -1 | sed -e "s/^[^=]*=//" -e "s/;.*//" ;;',
            "esac")))
        self.path = str(self.bin) + ":/usr/bin:/bin"
        self.home = self.root / "home"
        self.home.mkdir()
        self.env = {"FAKE_LOGS": str(self.logs)}

    def make(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def run_(self, name, *args, home=None, path=None, **env):
        return run_script(name, home or self.home, path or self.path, args, dict(self.env, **env))

    def no_system_zenity(self):
        if any(os.path.exists(p) for p in ("/usr/bin/zenity", "/bin/zenity")):
            self.skipTest("this computer has a zenity in /usr/bin")

    def installed_zenity(self):
        return "/usr/bin/zenity" if os.path.exists("/usr/bin/zenity") else str(self.bin / "zenity")

    def tree(self, home=None):
        base = home or self.home
        return sorted(str(p.relative_to(base)) for p in base.rglob("*"))

    def test_a_dry_run_prints_the_paths_and_changes_nothing(self):
        done = self.run_("install-linux.sh", "--dry-run")
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        self.assertIn("Dry run: nothing changed.", done.stdout)
        for text in ("Helper:        %s/.local/share/board-launcher/board_launcher.py" % self.home,
                     "Launcher file: %s/.local/share/applications/board-launcher.desktop" % self.home,
                     "Handler:       xdg-mime default board-launcher.desktop x-scheme-handler/board-launcher"):
            self.assertIn(text, done.stdout)
        self.assertEqual(self.tree(), [])
        self.assertFalse((self.logs / "xdg-mime").exists())

    def test_the_install_writes_exactly_these_files_and_registers_the_handler(self):
        done = self.run_("install-linux.sh")
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        lines = done.stdout.splitlines()
        self.assertEqual(lines[-1], "installed helper version %d" % module().HELPER_VERSION)
        self.assertTrue(any(line.startswith("board-launcher report: ") for line in lines))
        self.assertIn("Your configuration allows these entries. Read what each entry runs:", lines)
        self.assertEqual(self.tree(), sorted([
            ".config", ".config/board-launcher", ".config/board-launcher/config.json", ".config/mimeapps.list",
            ".local", ".local/share", ".local/share/applications", ".local/share/applications/board-launcher.desktop",
            ".local/share/board-launcher", ".local/share/board-launcher/board_launcher.py", ".local/share/board-launcher/install.json",
            ".local/state", ".local/state/board-launcher"]))
        mode = lambda p: (self.home / p).stat().st_mode & 0o777
        self.assertEqual([mode(".local/share/board-launcher"), mode(".local/state/board-launcher"), mode(".config/board-launcher")], [0o700] * 3)
        self.assertEqual([mode(".local/share/board-launcher/board_launcher.py"), mode(".local/share/board-launcher/install.json"),
                          mode(".config/board-launcher/config.json"), mode(".local/share/applications/board-launcher.desktop")], [0o755, 0o600, 0o600, 0o644])
        self.assertEqual(json.loads((self.home / ".local/share/board-launcher/install.json").read_text()), {"zenity": self.installed_zenity()})
        self.assertEqual((self.home / ".local/share/board-launcher/board_launcher.py").read_bytes(), Path(HELPER).read_bytes())
        self.assertEqual((self.home / ".config/board-launcher/config.json").read_bytes(), EXAMPLE.read_bytes())
        self.assertEqual((self.logs / "xdg-mime").read_text().splitlines(),
                         ["default board-launcher.desktop x-scheme-handler/board-launcher", "query default x-scheme-handler/board-launcher"])
        self.assertEqual((self.logs / "update-desktop-database").read_text().strip(), str(self.home / ".local/share/applications"))
        self.assertEqual(done.stdout.count("xdg-open"), 1, "the script prints the test command and opens no link")

    def test_the_launcher_file_starts_the_isolated_helper_with_the_url_as_the_last_word(self):
        self.run_("install-linux.sh")
        text = (self.home / ".local/share/applications/board-launcher.desktop").read_text()
        entry = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
        self.assertEqual(text.splitlines()[0], "[Desktop Entry]")
        self.assertEqual({k: entry[k] for k in ("Type", "NoDisplay", "Terminal", "MimeType")},
                         {"Type": "Application", "NoDisplay": "true", "Terminal": "false", "MimeType": "x-scheme-handler/board-launcher;"})
        url = "board-launcher://tmux/demo"
        self.assertEqual(parse_exec(entry["Exec"], url), ["/usr/bin/python3", "-I", str(self.home / ".local/share/board-launcher/board_launcher.py"), url])
        self.assertTrue(entry["Exec"].endswith(" %u"))
        self.assertEqual(entry["Exec"].count("%"), 1)
        # No word has a quote or an escape: xdg-open in its generic mode reads quotes as part of the word.
        self.assertEqual(entry["Exec"], "/usr/bin/python3 -I %s/.local/share/board-launcher/board_launcher.py %%u" % self.home)
        self.assertNotIn('"', entry["Exec"])
        self.assertNotIn("\\", entry["Exec"])

    def test_the_install_refuses_a_home_folder_that_would_need_quotes_in_the_exec_line(self):
        names = ("home with space", 'quo"te', "dollar$sign", "back\\slash", "per%cent", "tick" + chr(96) + "s", "semi;colon\x26and (paren)", "sq'uote",
                 "til~de", "star*", "what?", "h#sh", "co:lon", "lt<gt>", "pi|pe", "tab\there", "line\nbreak", "caf\u00e9")
        for name in names:
            for args in ((), ("--dry-run",)):
                with self.subTest(home=name, args=args):
                    home = self.root / name
                    home.mkdir(exist_ok=True)
                    done = self.run_("install-linux.sh", *args, home=home)
                    self.assertEqual((done.returncode, done.stdout), (1, ""))
                    self.assertIn("install-linux: the home folder ", done.stderr)
                    self.assertIn("has a space or another special character", done.stderr)
                    self.assertEqual(self.tree(home), [], "nothing is written")
                    self.assertFalse((self.logs / "xdg-mime").exists(), "no handler is registered")

    def test_the_exec_line_of_a_home_folder_with_plain_characters_has_no_quote(self):
        for name in ("home-dir", "home_dir.v2", "h+m@e.x"):
            with self.subTest(home=name):
                home = self.root / name
                home.mkdir()
                done = self.run_("install-linux.sh", home=home)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                text = (home / ".local/share/applications/board-launcher.desktop").read_text()
                exec_line = [line for line in text.splitlines() if line.startswith("Exec=")]
                self.assertEqual(exec_line, ["Exec=/usr/bin/python3 -I %s/.local/share/board-launcher/board_launcher.py %%u" % home])
                self.assertEqual(parse_exec(exec_line[0][5:], "board-launcher://term/home"),
                                 ["/usr/bin/python3", "-I", str(home / ".local/share/board-launcher/board_launcher.py"), "board-launcher://term/home"])

    def test_a_second_install_keeps_the_configuration_and_a_changed_helper_is_replaced(self):
        self.run_("install-linux.sh")
        config = self.home / ".config/board-launcher/config.json"
        config.write_text('{"term": {"mine": {}}}')
        helper = self.home / ".local/share/board-launcher/board_launcher.py"
        helper.write_text("changed")
        done = self.run_("install-linux.sh")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(config.read_text(), '{"term": {"mine": {}}}')
        self.assertEqual(helper.read_bytes(), Path(HELPER).read_bytes())
        self.assertIn("(exists, not changed)", done.stdout)

    def test_the_install_ignores_the_variables_of_the_shell_and_says_so(self):
        variables = dict(BOARD_LAUNCHER_CONFIG=str(self.root / "other.json"), XDG_CONFIG_HOME=str(self.root / "xc"), XDG_STATE_HOME=str(self.root / "xs"),
                         XDG_DATA_HOME=str(self.root / "xd"))
        done = self.run_("install-linux.sh", "--dry-run", **variables)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("The install ignores it and uses the configuration file named below: %s/.config/board-launcher/config.json" % self.home, done.stdout)
        self.assertIn("The install ignores them", done.stdout)
        self.assertIn("XDG_DATA_HOME is set to %s. The install ignores it" % variables["XDG_DATA_HOME"], done.stdout)
        done = self.run_("install-linux.sh", **variables)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue((self.home / ".config/board-launcher/config.json").exists())
        self.assertTrue((self.home / ".local/share/board-launcher/board_launcher.py").exists())
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith(("xc", "xs", "xd", "other"))], [])

    def test_the_install_refuses_wsl_and_macos_and_changes_nothing(self):
        for name, env, words in (("WSL", {"FAKE_UNAME_R": "5.15.90.1-microsoft-standard-WSL2"}, "this is WSL. Run install-windows.sh"),
                                 ("WSL 1", {"FAKE_UNAME_R": "4.4.0-19041-Microsoft"}, "this is WSL"),
                                 ("macOS", {"FAKE_UNAME_S": "Darwin", "FAKE_UNAME_R": "23.1.0"}, "On macOS, run install-macos.sh")):
            with self.subTest(system=name):
                done = self.run_("install-linux.sh", **env)
                self.assertEqual((done.returncode, done.stdout), (1, ""))
                self.assertIn("install-linux: ", done.stderr)
                self.assertIn(words, done.stderr)
                self.assertEqual(self.tree(), [])

    def test_the_install_refuses_when_zenity_is_absent_and_says_how_to_install_it(self):
        self.no_system_zenity()
        (self.bin / "zenity").unlink()
        done = self.run_("install-linux.sh")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("zenity was not found", done.stderr)
        self.assertIn("sudo apt install zenity", done.stderr)
        self.assertIn("sudo dnf install zenity", done.stderr)
        self.assertEqual(self.tree(), [])

    def test_a_zenity_in_a_relative_path_entry_is_not_saved(self):
        self.no_system_zenity()
        for path, cwd in ((".", self.bin), ("bin", self.root)):
            with self.subTest(path=path):
                done = subprocess.run(["bash", str(Path(HELPER).with_name("install-linux.sh"))], capture_output=True, text=True, timeout=60,
                                      env={"PATH": path + ":/usr/bin:/bin", "HOME": str(self.home)}, cwd=str(cwd))
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn("zenity was not found", done.stderr)
                self.assertEqual(self.tree(), [])

    def test_a_link_in_the_place_of_the_launcher_file_is_refused_and_not_written_through(self):
        apps = self.home / ".local/share/applications"
        apps.mkdir(parents=True)
        kept = self.root / "kept.txt"
        kept.write_text("keep")
        (apps / "board-launcher.desktop").symlink_to(kept)
        done = self.run_("install-linux.sh")
        self.assertEqual(done.returncode, 1)
        self.assertIn("is a link or not a regular file", done.stderr)
        self.assertEqual(kept.read_text(), "keep")
        self.assertFalse((self.logs / "xdg-mime").exists(), "no handler is registered for a file that was not written")

    def test_the_install_fails_when_the_handler_is_not_ours_after_xdg_mime(self):
        self.make("xdg-mime", 'case "$1" in default) exit 0 ;; query) echo other.desktop ;; esac')
        done = self.run_("install-linux.sh")
        self.assertEqual(done.returncode, 1)
        self.assertIn("xdg-mime reports other.desktop for x-scheme-handler/board-launcher, not board-launcher.desktop", done.stderr)
        self.assertEqual(done.stdout.splitlines()[-1], "installed helper version %d" % module().HELPER_VERSION)

    def test_the_uninstall_refuses_wsl_and_macos_and_removes_nothing(self):
        done = self.run_("install-linux.sh")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        before = self.tree()
        listed = (self.home / ".config/mimeapps.list").read_text()
        for name, env, words in (("WSL", {"FAKE_UNAME_R": "5.15.90.1-microsoft-standard-WSL2"}, "this is WSL. Run uninstall-windows.sh"),
                                 ("WSL 1", {"FAKE_UNAME_R": "4.4.0-19041-Microsoft"}, "this is WSL"),
                                 ("macOS", {"FAKE_UNAME_S": "Darwin", "FAKE_UNAME_R": "23.1.0"}, "On macOS, run uninstall-macos.sh")):
            with self.subTest(system=name):
                done = self.run_("uninstall-linux.sh", **env)
                self.assertEqual((done.returncode, done.stdout), (1, ""))
                self.assertIn("uninstall-linux: ", done.stderr)
                self.assertIn(words, done.stderr)
                self.assertEqual(self.tree(), before)
                self.assertEqual((self.home / ".config/mimeapps.list").read_text(), listed)

    def test_the_uninstall_removes_what_the_install_made_and_keeps_the_configuration(self):
        self.run_("install-linux.sh")
        state = self.home / ".local/state/board-launcher"
        (state / "log").write_text("x")
        (state / "last.term.home").write_text("x")
        done = self.run_("uninstall-linux.sh")
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        self.assertEqual(self.tree(), sorted([
            ".config", ".config/board-launcher", ".config/board-launcher/config.json", ".config/mimeapps.list",
            ".local", ".local/share", ".local/share/applications", ".local/state"]))
        self.assertNotIn("board-launcher", (self.home / ".config/mimeapps.list").read_text())
        self.assertIn("[Default Applications]", (self.home / ".config/mimeapps.list").read_text())
        for text in ("Removed %s/.local/share/applications/board-launcher.desktop" % self.home, "The configuration file stays:", "Delete browsing data",
                     "Removed the handler of x-scheme-handler/board-launcher from %s/.config/mimeapps.list" % self.home,
                     "Removed the helper in %s/.local/share/board-launcher" % self.home, "Removed the state files of %s/.local/state/board-launcher" % self.home):
            self.assertIn(text, done.stdout)
        self.assertEqual((self.logs / "update-desktop-database").read_text().count("\n"), 2, "the cache is rebuilt after the install and after the removal")
        again = self.run_("uninstall-linux.sh")
        self.assertEqual((again.returncode, again.stderr), (0, ""))
        self.assertIn("No launcher file", again.stdout)
        self.assertIn("No helper in %s/.local/share/board-launcher" % self.home, again.stdout)
        self.assertIn("No state files in %s/.local/state/board-launcher" % self.home, again.stdout)
        self.assertNotIn("Removed", again.stdout, "a second run removes nothing and says so")

    def test_the_uninstall_names_the_configuration_file_only_when_it_exists(self):
        self.run_("install-linux.sh")
        config = self.home / ".config/board-launcher/config.json"
        self.assertTrue(config.exists())
        done = self.run_("uninstall-linux.sh")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("The configuration file stays: %s" % config, done.stdout)
        self.assertTrue(config.exists())
        # Without the file, the line is not printed. The note about the browser is.
        config.unlink()
        again = self.run_("uninstall-linux.sh")
        self.assertEqual((again.returncode, again.stderr), (0, ""))
        self.assertNotIn("configuration file", again.stdout)
        self.assertIn("Delete browsing data", again.stdout)

    def test_the_uninstall_keeps_a_handler_that_is_not_ours_and_each_other_line(self):
        self.run_("install-linux.sh")
        lists = self.home / ".config/mimeapps.list"
        lists.write_text("[Default Applications]\nx-scheme-handler/board-launcher=other.desktop;\nx-scheme-handler/http=browser.desktop;\n"
                         "[Added Associations]\nx-scheme-handler/board-launcher=board-launcher.desktop;other.desktop;\n")
        before = lists.read_text()
        done = self.run_("uninstall-linux.sh")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(lists.read_text(), before, "no line names the launcher file alone")
        self.run_("install-linux.sh")
        lists.write_text("[Default Applications]\nx-scheme-handler/http=browser.desktop;\nx-scheme-handler/board-launcher=board-launcher.desktop;\n"
                         "x-scheme-handler/https=browser.desktop;\n")
        lists.chmod(0o640)
        done = self.run_("uninstall-linux.sh")
        self.assertEqual(lists.read_text(), "[Default Applications]\nx-scheme-handler/http=browser.desktop;\nx-scheme-handler/https=browser.desktop;\n")
        self.assertIn("Removed the handler of x-scheme-handler/board-launcher from %s" % lists, done.stdout)
        self.assertEqual(lists.stat().st_mode & 0o777, 0o640, "the list keeps its mode")
        self.assertEqual([p.name for p in lists.parent.iterdir() if p.name.startswith(".board-launcher.")], [], "no temporary file stays")

    def test_the_uninstall_removes_the_only_line_of_a_list_and_leaves_an_empty_file(self):
        self.run_("install-linux.sh")
        lists = self.home / ".config/mimeapps.list"
        lists.write_text("x-scheme-handler/board-launcher=board-launcher.desktop;\n")
        done = self.run_("uninstall-linux.sh")
        self.assertEqual((done.returncode, done.stderr, lists.read_text()), (0, "", ""))
        self.assertIn("Removed the handler of", done.stdout)

    def test_a_failed_rewrite_of_the_list_of_handlers_leaves_the_original_untouched(self):
        grep = "/usr/bin/env PATH=/usr/bin:/bin grep"
        failures = (("grep ends with an error", "grep", 'case " $* " in *" -v "*) exit 2 ;; esac\nexec %s "$@"' % grep),
                    ("the rename fails", "mv", "exit 1"),
                    ("chmod fails", "chmod", "exit 1"))
        for name, program, body in failures:
            with self.subTest(failure=name):
                self.run_("install-linux.sh")
                lists = self.home / ".config/mimeapps.list"
                lists.write_text("[Default Applications]\nx-scheme-handler/http=browser.desktop;\nx-scheme-handler/board-launcher=board-launcher.desktop;\n")
                before = lists.read_bytes()
                self.make(program, body)
                done = self.run_("uninstall-linux.sh")
                (self.bin / program).unlink()
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(lists.read_bytes(), before, "the list is as it was")
                self.assertIn("uninstall-linux: cannot rewrite %s, so it keeps its line" % lists, done.stderr)
                self.assertNotIn("Removed the handler", done.stdout)
                self.assertEqual([p.name for p in lists.parent.iterdir() if p.name.startswith(".board-launcher.")], [], "no temporary file stays")
                self.run_("uninstall-linux.sh")
                self.assertNotIn("board-launcher.desktop", lists.read_text(), "a later run, with the programs back, removes the line")

    def test_an_interrupted_uninstall_removes_the_temporary_file_of_the_rewrite(self):
        for signal_name in ("TERM", "INT"):
            with self.subTest(signal=signal_name):
                self.run_("install-linux.sh")
                lists = self.home / ".config/mimeapps.list"
                lists.write_text("[Default Applications]\nx-scheme-handler/http=browser.desktop;\nx-scheme-handler/board-launcher=board-launcher.desktop;\n")
                before = lists.read_bytes()
                # The stand-in of mv signals the script after the temporary file exists and before the rename.
                self.make("mv", 'ls "$(dirname "$2")"/.board-launcher.* > "$FAKE_LOGS/temp-seen"\nkill -%s $PPID\nsleep 5' % signal_name)
                done = self.run_("uninstall-linux.sh")
                (self.bin / "mv").unlink()
                self.assertTrue((self.logs / "temp-seen").read_text().strip(), "the temporary file existed when the signal came")
                (self.logs / "temp-seen").unlink()
                self.assertEqual(done.returncode, {"TERM": 143, "INT": 130}[signal_name], done.stdout + done.stderr)
                self.assertEqual(lists.read_bytes(), before, "the list is as it was")
                self.assertEqual([p.name for p in lists.parent.iterdir() if p.name.startswith(".board-launcher.")], [], "no temporary file stays")

    def test_a_list_that_cannot_get_a_temporary_file_keeps_its_line_and_says_so(self):
        self.run_("install-linux.sh")
        self.make("mktemp", "exit 1")
        lists = self.home / ".config/mimeapps.list"
        before = lists.read_bytes()
        done = self.run_("uninstall-linux.sh")
        self.assertEqual((done.returncode, lists.read_bytes()), (0, before))
        self.assertIn("so %s keeps its line for x-scheme-handler/board-launcher" % lists, done.stderr)

    def test_the_uninstall_does_not_write_through_a_link_to_the_list_of_handlers(self):
        self.run_("install-linux.sh")
        real = self.root / "dotfiles-mimeapps.list"
        real.write_text("[Default Applications]\nx-scheme-handler/board-launcher=board-launcher.desktop;\n")
        (self.home / ".config/mimeapps.list").unlink()
        (self.home / ".config/mimeapps.list").symlink_to(real)
        done = self.run_("uninstall-linux.sh")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("board-launcher.desktop", real.read_text())
        self.assertIn("%s/.config/mimeapps.list is a link, so its line for x-scheme-handler/board-launcher was not removed" % self.home, done.stdout)
        self.assertNotIn("Removed the handler", done.stdout)
        # A link to a list without our line gets no note.
        real.write_text("[Default Applications]\nx-scheme-handler/http=browser.desktop;\n")
        self.assertNotIn("is a link, so its line", self.run_("uninstall-linux.sh").stdout)

    def test_the_uninstall_of_a_computer_without_the_install_is_quiet_and_changes_nothing(self):
        done = self.run_("uninstall-linux.sh")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(self.tree(), [])
        self.assertNotIn("Removed", done.stdout)

    def test_the_find_function_takes_zenity_from_the_system_folder_first_and_absolute_paths_only(self):
        text = Path(HELPER).with_name("install-linux.sh").read_text()
        found = re.search(r"^find_zenity\(\) \{\n.*?^\}\n", text, re.M | re.S)
        self.assertTrue(found)
        function = found.group(0)
        self.assertLess(function.index("/usr/bin/zenity"), function.index("command -v"), "the system folder comes first")
        system = self.root / "system"
        system.mkdir()
        part = function.replace("/usr/bin/zenity", str(system) + "/zenity") + "find_zenity\n"
        bash = shutil.which("bash")
        for path, cwd, want in ((str(self.bin) + ":/usr/bin", str(self.root), str(self.bin / "zenity")), (".", str(self.bin), None), ("bin", str(self.root), None)):
            with self.subTest(path=path):
                done = subprocess.run([bash, "-c", part], capture_output=True, text=True, env={"PATH": path}, cwd=cwd, timeout=20)
                self.assertEqual((done.returncode, done.stdout.strip()), (0, want) if want else (1, ""))
        (system / "zenity").write_text("#!/bin/sh\n")
        (system / "zenity").chmod(0o755)
        done = subprocess.run([bash, "-c", part], capture_output=True, text=True, env={"PATH": str(self.bin)}, timeout=20)
        self.assertEqual(done.stdout.strip(), str(system / "zenity"), "the system folder wins over PATH")


if __name__ == "__main__":
    unittest.main()
