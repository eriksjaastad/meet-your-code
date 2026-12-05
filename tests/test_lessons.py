import contextlib
import fcntl
import io
import os
import subprocess
import sys
import threading
import time
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

from meet_your_code import lessons, saves
from meet_your_code.cli import main

A, B = "a" * 40, "b" * 40
REAL_WATCHER_ARGV = lessons._watcher_argv


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def quiet(call, *args):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
        return call(*args), err.getvalue()


class LessonsHookTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        # This machine's own git config (a global core.hooksPath, say) stays out of the tests.
        self.config = Path(self.enterContext(tempfile.TemporaryDirectory())) / "gitconfig"
        self.config.write_text("")
        self.enterContext(
            mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(self.config), "GIT_CONFIG_NOSYSTEM": "1"})
        )
        git(self.repo, "init", "-q")
        self.hook = self.repo / ".git" / "hooks" / "post-merge"

    def test_on_writes_an_executable_marked_hook_and_off_removes_it(self):
        self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 0)
        text = self.hook.read_text()
        self.assertTrue(text.startswith("#!/bin/sh\n"))
        self.assertIn(lessons.MARKER, text)
        self.assertIn(' lessons open "$(git rev-parse --show-toplevel)" "$from" "$to"', text)
        self.assertTrue(os.access(self.hook, os.X_OK))
        self.assertEqual(quiet(lessons.turn_off, self.repo)[0], 0)
        self.assertFalse(self.hook.exists())
        self.assertEqual(quiet(lessons.turn_off, self.repo)[0], 0)  # already off is fine

    def test_a_second_on_rewrites_our_own_hook(self):
        quiet(lessons.turn_on, self.repo)
        first = self.hook.read_text()
        self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 0)
        self.assertEqual(self.hook.read_text(), first)

    def test_a_hook_someone_else_wrote_is_never_replaced_or_removed(self):
        self.hook.parent.mkdir(parents=True, exist_ok=True)
        self.hook.write_text("#!/bin/sh\necho theirs\n")
        code, err = quiet(lessons.turn_on, self.repo)
        self.assertEqual(code, 1)
        self.assertIn("was not written by Meet Your Code", err)
        self.assertIn("lessons open", err)  # says what line to add
        code, err = quiet(lessons.turn_off, self.repo)
        self.assertEqual(code, 1)
        self.assertIn("left alone", err)
        self.assertEqual(self.hook.read_text(), "#!/bin/sh\necho theirs\n")

    def test_a_linked_hook_is_foreign_and_its_target_is_untouched(self):
        target = self.repo / "shared-post-merge"
        target.write_text(f"#!/bin/sh\n{lessons.MARKER}\n")
        self.hook.parent.mkdir(parents=True, exist_ok=True)
        self.hook.symlink_to(target)
        self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 1)
        self.assertEqual(quiet(lessons.turn_off, self.repo)[0], 1)
        self.assertTrue(self.hook.is_symlink())
        self.assertEqual(target.read_text(), f"#!/bin/sh\n{lessons.MARKER}\n")

    def test_core_hooks_path_is_honoured(self):
        git(self.repo, "config", "core.hooksPath", "githooks")
        quiet(lessons.turn_on, self.repo)
        self.assertTrue((self.repo / "githooks" / "post-merge").exists())
        self.assertFalse(self.hook.exists())

    def test_a_global_hooks_path_is_never_written_and_is_named(self):
        shared = self.repo / "shared-hooks"
        self.config.write_text(f"[core]\n\thooksPath = {shared}\n")
        code, err = quiet(lessons.turn_on, self.repo)
        self.assertEqual(code, 1)  # git would run the shared hook, not ours: not on yet
        self.assertTrue(self.hook.exists())
        self.assertFalse(shared.exists())
        self.assertIn(f"core.hooksPath to {shared}", err)
        code, err = quiet(lessons.status, self.repo)
        self.assertEqual(code, 1)  # status says so too, not "on"
        self.assertIn(f"core.hooksPath to {shared}", err)
        shared.mkdir()
        (shared / "post-merge").write_text('#!/bin/sh\nhook="$(git rev-parse --git-common-dir)/hooks/post-merge"\n')
        self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 1)  # naming the path is not running it
        (shared / "post-merge").write_text(f"#!/bin/sh\n{lessons.DISPATCH}\n")
        code, err = quiet(lessons.turn_on, self.repo)
        self.assertEqual(code, 1)  # git skips a hook it cannot execute
        self.assertIn("not executable", err)
        (shared / "post-merge").chmod(0o755)
        self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 0)  # the shared hook runs ours now
        self.assertEqual(quiet(lessons.status, self.repo)[0], 0)

    def test_status_fails_for_a_hook_git_cannot_run(self):
        quiet(lessons.turn_on, self.repo)
        self.assertEqual(quiet(lessons.status, self.repo)[0], 0)
        self.hook.chmod(0o644)
        code, err = quiet(lessons.status, self.repo)
        self.assertEqual(code, 1)
        self.assertIn("is not executable", err)

    def test_outside_a_repository_it_says_so(self):
        outside = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(outside.parent)}):
            code, err = quiet(lessons.turn_on, outside)
        self.assertEqual(code, 1)
        self.assertIn("inside a git repository", err)

    def test_the_cli_routes_lessons_and_keeps_plan_paths(self):
        with contextlib.chdir(self.repo):
            self.assertEqual(quiet(main, ["lessons", "on"])[0], 0)
            self.assertTrue(self.hook.exists())
            self.assertEqual(quiet(main, ["lessons", "off"])[0], 0)
        with mock.patch("meet_your_code.cli._serve_overview", return_value=0) as served:
            main([str(self.repo)])
        served.assert_called_once()


class LessonUrlTest(unittest.TestCase):
    def test_the_url_carries_the_merge_range(self):
        self.assertEqual(lessons.lesson_url(8765, A, B), f"http://127.0.0.1:8765/?from={A}&to={B}")

    def test_only_commit_ids_go_into_the_url(self):
        for bad in ("HEAD", "a" * 39, A + "&x=1", "$(touch x)"):
            with self.assertRaises(ValueError):
                lessons.lesson_url(8765, bad, B)

    def repo(self):
        repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        git(repo, "init", "-q")
        return repo

    def open_with(self, asked_ago, earlier_port=9000, closes_during_restart=False):
        """open_lesson where a lesson tab last asked `asked_ago` seconds ago (None: never; "closed": it closed),
        the earlier server was on `earlier_port` (None: none), and the new one comes up on 9000."""
        repo, opened = self.repo(), []
        polled = repo / ".git" / "meet-your-code-lessons.polled"
        if asked_ago is not None:
            polled.touch()
            when = 0 if asked_ago == "closed" else time.time() - asked_ago
            os.utime(polled, (when, when))
        if earlier_port is not None:
            (repo / ".git" / "meet-your-code-lessons.server").write_text(f"{earlier_port} 77")
        latest = repo / ".git" / "meet-your-code-lessons.latest"
        seen_at_restart = []

        def restart(root):
            seen_at_restart.append(latest.exists())
            if closes_during_restart:
                os.utime(polled, (0, 0))
            return 9000

        with (
            mock.patch.object(lessons, "_server_port", side_effect=restart),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(lessons.open_lesson(repo, A, B, opener=opened.append), 0)
        self.assertEqual(seen_at_restart, [False], "the range is recorded once the new server answers, not before")
        self.assertEqual(latest.read_text(), f"{A} {B}\n")
        return opened, out.getvalue()

    def test_open_lesson_hands_the_range_url_to_the_opener_when_no_tab_is_open(self):
        url = f"http://127.0.0.1:9000/?from={A}&to={B}"
        for asked_ago in (None, "closed", lessons.WATCHED + 5):
            with self.subTest(asked_ago=asked_ago):
                self.assertEqual(self.open_with(asked_ago)[0], [url])
        with self.subTest("the tab closed while the server restarted"):
            self.assertEqual(self.open_with(1, closes_during_restart=True)[0], [url])
        for earlier in (9001, None):
            with self.subTest("the open tab asks a port the new server is not on", earlier=earlier):
                self.assertEqual(self.open_with(1, earlier_port=earlier)[0], [url])

    def test_an_open_tab_is_left_to_update_itself_and_the_browser_is_not_asked(self):
        # A tab in the background may ask only once a minute: still open.
        for asked_ago in (1, 65):
            with self.subTest(asked_ago=asked_ago):
                opened, out = self.open_with(asked_ago)
                self.assertEqual(opened, [])
                self.assertIn("the open lesson tab shows http://127.0.0.1:9000/", out)

    def test_a_bad_range_or_a_failed_start_is_not_recorded(self):
        repo = self.repo()
        with mock.patch.object(lessons, "_server_port") as port:
            self.assertEqual(quiet(lessons.open_lesson, repo, "HEAD", B)[0], 1)
        port.assert_not_called()
        with mock.patch.object(lessons, "_server_port", side_effect=OSError("did not answer")):
            self.assertEqual(quiet(lessons.open_lesson, repo, A, B)[0], 1)
        self.assertFalse((repo / ".git" / "meet-your-code-lessons.latest").exists())

    def test_on_macos_the_browser_opens_in_the_background(self):
        with (
            mock.patch.dict(os.environ, {"MEET_YOUR_CODE_OPEN": ""}),
            mock.patch.object(lessons.sys, "platform", "darwin"),
            mock.patch.object(lessons.subprocess, "run", return_value=mock.Mock(returncode=0)) as run,
            mock.patch.object(lessons.webbrowser, "open") as browser,
        ):
            lessons._open_browser("http://127.0.0.1:1/")
        self.assertEqual(run.call_args.args[0], ["open", "-g", "http://127.0.0.1:1/"])
        browser.assert_not_called()
        with (
            mock.patch.dict(os.environ, {"MEET_YOUR_CODE_OPEN": ""}),
            mock.patch.object(lessons.sys, "platform", "darwin"),
            mock.patch.object(lessons.subprocess, "run", return_value=mock.Mock(returncode=1, stderr="no app")),
            self.assertRaisesRegex(OSError, r"open -g could not open the lesson \(no app\); it is at http://127.0.0.1:1/"),
        ):
            lessons._open_browser("http://127.0.0.1:1/")

    def test_print_mode_prints_instead_of_opening(self):
        with (
            mock.patch.dict(os.environ, {"MEET_YOUR_CODE_OPEN": "print"}),
            mock.patch.object(lessons.webbrowser, "open") as browser,
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            lessons._open_browser("http://127.0.0.1:1/")
        browser.assert_not_called()
        self.assertEqual(out.getvalue(), "http://127.0.0.1:1/\n")

    def test_a_browser_that_cannot_open_is_reported(self):
        with (
            mock.patch.dict(os.environ, {"MEET_YOUR_CODE_OPEN": ""}),
            mock.patch.object(lessons.sys, "platform", "linux"),
            mock.patch.object(lessons.webbrowser, "open", return_value=False),
            mock.patch.object(lessons, "_server_port", return_value=9000),
        ):
            code, err = quiet(lessons.open_lesson, self.repo(), A, B)
        self.assertEqual(code, 1)
        self.assertIn(f"no browser could be opened; the lesson is at http://127.0.0.1:9000/?from={A}", err)

    def server_port(self, earlier=None, exits=None, kill=None):
        repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        git(repo, "init", "-q")
        child = mock.Mock(pid=4242, returncode=exits)
        child.poll.return_value = exits
        with (
            mock.patch.object(lessons, "_earlier", return_value=earlier),
            mock.patch.object(lessons.os, "kill", side_effect=kill) as kill,
            mock.patch.object(lessons, "_free", return_value=True),
            mock.patch.object(lessons, "_start", return_value=child) as start,
            mock.patch.object(lessons, "_serving", return_value=True),
        ):
            port = lessons._server_port(repo, 8765)
        state = (repo / ".git" / "meet-your-code-lessons.server").read_text()
        return port, kill, start, state

    def test_an_earlier_lessons_server_is_restarted_on_its_port_so_the_overview_is_new(self):
        port, kill, start, state = self.server_port(earlier=(9001, 77))
        self.assertEqual(port, 9001)
        kill.assert_called_once_with(77, lessons.signal.SIGTERM)
        self.assertEqual(start.call_args.args[1], 9001)
        self.assertEqual(state, "9001 4242")

    def test_with_no_earlier_server_one_starts_on_the_default_port(self):
        port, kill, start, state = self.server_port()
        self.assertEqual(port, 8765)
        kill.assert_not_called()
        self.assertEqual(state, "8765 4242")

    def test_a_server_that_fails_to_start_is_reported_at_once(self):
        with self.assertRaisesRegex(OSError, r"stopped \(exit 2\); see .*meet-your-code-lessons-server.log"):
            self.server_port(exits=2)

    def test_an_earlier_server_that_already_stopped_is_not_an_error(self):
        port, kill, start, state = self.server_port(earlier=(9001, 77), kill=ProcessLookupError)
        self.assertEqual([port, state], [9001, "9001 4242"])

    def test_while_another_hook_restarts_the_server_its_port_is_used(self):
        repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        git(repo, "init", "-q")
        (repo / ".git" / "meet-your-code-lessons.server").write_text("9007 1")
        with (
            open(repo / ".git" / "meet-your-code-lessons.lock", "w") as held,
            mock.patch.object(lessons, "_serving", return_value=True),
            mock.patch.object(lessons, "_start") as start,
        ):
            fcntl.flock(held, fcntl.LOCK_EX)  # the other hook, mid-restart
            release = threading.Timer(0.5, fcntl.flock, (held, fcntl.LOCK_UN))
            release.start()
            self.assertEqual(lessons._server_port(repo, 8765, wait=5), 9007)
            release.join()
        start.assert_not_called()


GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
COMMIT = ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q"]


def git_out(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def head(cwd):
    return git_out(cwd, "rev-parse", "HEAD")


class EarlierServerTest(unittest.TestCase):
    """`_earlier` against real processes: it must know our server and nothing else."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "my repo"
        self.state = self.root.parent / "state"
        # A stand-in whose command line carries the server's arguments, without serving anything.
        argv = lessons._argv(self.root, 8799)
        self.child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", *argv[1:]])
        self.addCleanup(self.child.wait)
        self.addCleanup(self.child.kill)

    def test_it_finds_our_server_and_only_ours(self):
        self.state.write_text(f"8799 {self.child.pid}")
        self.assertEqual(lessons._earlier(self.state, self.root), (8799, self.child.pid))
        self.assertIsNone(lessons._earlier(self.state, self.root.parent / "other"))
        self.state.write_text(f"8798 {self.child.pid}")
        self.assertIsNone(lessons._earlier(self.state, self.root))
        dead = subprocess.Popen([sys.executable, "-c", ""])
        dead.wait()
        self.state.write_text(f"8799 {dead.pid}")
        self.assertIsNone(lessons._earlier(self.state, self.root))
        self.state.write_text("not a record")
        self.assertIsNone(lessons._earlier(self.state, self.root))

    def test_the_server_start_uses_the_command_line_it_is_known_by(self):
        with mock.patch.object(lessons.subprocess, "Popen") as popen:
            lessons._start(self.root, 8799, None)
        self.assertEqual(popen.call_args.args[0], lessons._argv(self.root, 8799))
        self.assertEqual(popen.call_args.args[0][1:], ["-m", "meet_your_code", str(self.root), "--port", "8799"])


class RealHookTest(unittest.TestCase):
    """The written hook, run by git on a real fast-forward merge, in a folder with a space in its name."""

    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ, {**GIT_ENV, "MEET_YOUR_CODE_OPEN": "print"}))
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "a repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "app.py").write_text("def a():\n    return 1\n")
        git(self.repo, "add", "app.py")
        git(self.repo, *COMMIT, "-m", "one")
        self.log = self.repo / ".git" / "meet-your-code-lessons.log"
        # The real `lessons open`, with the server start stubbed so no port is held; slow on purpose.
        stub = (
            "import sys, time; from meet_your_code import lessons; "
            "lessons._server_port = lambda root: (time.sleep(3), 9123)[1]; "
            "sys.exit(lessons.main(sys.argv[2:]))"
        )
        with mock.patch.object(lessons, "command", return_value=[sys.executable, "-c", stub]):
            self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 0)

    def test_a_merge_opens_the_range_without_waiting_for_the_server(self):
        start = head(self.repo)
        git(self.repo, "checkout", "-q", "-b", "work")
        (self.repo / "app.py").write_text("def a():\n    return 2\n")
        git(self.repo, *COMMIT, "-am", "two")
        end = head(self.repo)
        git(self.repo, "checkout", "-q", "main")
        began = time.monotonic()
        git(self.repo, "merge", "-q", "--ff-only", "work")
        self.assertLess(time.monotonic() - began, 2.5)  # the 3 s server start runs in the background
        deadline = time.monotonic() + 20
        while "http" not in (self.log.read_text() if self.log.exists() else ""):
            self.assertLess(time.monotonic(), deadline, "the hook never logged a URL")
            time.sleep(0.1)
        self.assertEqual(self.log.read_text(), f"http://127.0.0.1:9123/?from={start}&to={end}\n")

    def test_no_change_opens_nothing(self):
        git(self.repo, "update-ref", "ORIG_HEAD", "HEAD")
        hook = self.repo / ".git" / "hooks" / "post-merge"
        subprocess.run([str(hook), "0"], cwd=self.repo, check=True, timeout=10)
        time.sleep(0.5)
        self.assertFalse(self.log.exists())

    def test_a_worktree_shares_the_repositorys_hook(self):
        tree = self.repo.parent / "the tree"
        git(self.repo, "worktree", "add", "-q", "-b", "wt", str(tree))
        self.assertEqual(lessons.hook_path(tree), self.repo / ".git" / "hooks" / "post-merge")


def wait_for(ready, seconds):
    deadline = time.monotonic() + seconds
    while not ready() and time.monotonic() < deadline:
        time.sleep(0.1)


class SavesTest(unittest.TestCase):
    """The local trigger's watcher (#9348): which saved paths are code, and one lesson per burst of saves."""

    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ, GIT_ENV))
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        git(self.repo, "init", "-q")
        (self.repo / ".gitignore").write_text("ignored.py\nout/\n")
        (self.repo / "app.py").write_text("def a():\n    return 1\n")

    def test_only_charted_code_that_git_does_not_ignore_counts(self):
        names = ["app.py", "ignored.py", "out/z.py", ".git/index", ".git/x.py", "dist/x.py", "build/y.js",
                 "node_modules/m.js", "README.md", "tests/test_a.py", "web/app.ts"]
        paths = [self.repo / name for name in names] + [self.repo.parent / "elsewhere.py"]
        self.assertEqual(saves.code_changes(self.repo, paths), ["app.py", "web/app.ts"])

    def test_a_submodule_or_nested_repository_is_not_this_ones_code(self):
        (self.repo / "lib").mkdir()
        (self.repo / "lib" / ".git").write_text("gitdir: ../.git/modules/lib\n")  # how a submodule's checkout looks
        (self.repo / "lib" / "deep").mkdir()
        paths = [self.repo / "lib" / "app.py", self.repo / "lib" / "deep" / "x.py", self.repo / "app.py"]
        self.assertEqual(saves.code_changes(self.repo, paths), ["app.py"])  # and git check-ignore is never asked about lib/

    def listen(self):
        """Run the watcher in a thread; the list it appends to at each lesson."""
        taught, stop = [], threading.Event()
        watcher = threading.Thread(target=saves.run, args=(self.repo, lambda: taught.append(time.monotonic()), stop))
        watcher.start()
        self.addCleanup(watcher.join)
        self.addCleanup(stop.set)
        time.sleep(3)  # listening, and past a lesson for setUp's writes, which macOS may report as the watch begins
        taught.clear()
        return taught

    def test_a_burst_of_saves_teaches_once_and_ignored_saves_never(self):
        taught = self.listen()
        for n in range(5):  # saves 300 ms apart: one burst
            (self.repo / "app.py").write_text(f"def a():\n    return {n}\n")
            time.sleep(0.3)
        wait_for(lambda: taught, 8)
        time.sleep(3)
        self.assertEqual(len(taught), 1)
        (self.repo / "ignored.py").write_text("x = 1\n")
        (self.repo / "README.md").write_text("notes\n")
        (self.repo / "dist").mkdir()
        (self.repo / "dist" / "built.py").write_text("x = 1\n")
        time.sleep(4)
        self.assertEqual(len(taught), 1)
        (self.repo / "app.py").write_text("def a():\n    return 9\n")
        wait_for(lambda: len(taught) > 1, 8)
        self.assertEqual(len(taught), 2)

    def test_saves_that_never_stop_still_teach_by_the_most_wait(self):
        self.enterContext(mock.patch.object(saves, "MOST_MS", 3000))
        taught = self.listen()
        began = time.monotonic()
        while time.monotonic() - began < 6:  # never quiet for QUIET_MS
            (self.repo / "app.py").write_text(f"x = {time.monotonic()}\n")
            time.sleep(0.5)
        self.assertTrue(taught)
        self.assertLess(taught[0] - began, 5)


class LocalTriggerTest(unittest.TestCase):
    """`lessons on --trigger local` with a real watcher process; only the server start is stubbed."""

    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ, {**GIT_ENV, "MEET_YOUR_CODE_OPEN": "print"}))
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "a repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "app.py").write_text("def a():\n    return 1\n")
        git(self.repo, "add", "app.py")
        git(self.repo, *COMMIT, "-m", "one")
        self.git_dir = self.repo / ".git"
        self.hook = self.git_dir / "hooks" / "post-merge"
        stub = (
            "import sys; from meet_your_code import lessons; "
            "lessons._server_port = lambda root: 9123; sys.exit(lessons.main(['watch', sys.argv[1]]))"
        )
        self.enterContext(mock.patch.object(lessons, "_watcher_argv", lambda root: [sys.executable, "-c", stub, str(root)]))
        self.addCleanup(lessons._stop_watcher, self.git_dir)

    def cli(self, *argv):
        with (
            contextlib.chdir(self.repo),
            contextlib.redirect_stdout(io.StringIO()) as out,
            contextlib.redirect_stderr(io.StringIO()) as err,
        ):
            code = main(["lessons", *argv])
        return code, out.getvalue() + err.getvalue()

    def test_a_saved_edit_opens_a_lesson_within_10_s_and_off_stops_the_watcher(self):
        self.assertEqual(self.cli("on")[0], 0)  # merge first: switching to local removes our hook
        self.assertTrue(self.hook.exists())
        code, said = self.cli("on", "--trigger", "local")
        self.assertEqual(code, 0, said)
        self.assertFalse(self.hook.exists())
        pid, root = lessons._watcher(self.git_dir)
        self.assertEqual(root, self.repo)
        self.assertEqual(self.cli("status"), (0, f"meet-your-code: lessons on, trigger local. Watching {self.repo}, process {pid}.\n"))
        time.sleep(3.5)  # listening, and past a lesson for setUp's writes, which macOS may report as the watch begins
        log = self.git_dir / "meet-your-code-lessons.watch.log"
        (self.git_dir / "meet-your-code-lessons.taught").unlink(missing_ok=True)  # governance: allow-delete DS001: a temp repository's state, so the first lesson starts at HEAD
        before = log.read_text().count("http")
        urls = []
        for n, (name, text) in enumerate([("app.py", "return 2"), ("new.py", "x = 1")], before + 1):
            began = time.monotonic()
            (self.repo / name).write_text(f"def a():\n    {text}\n")  # saved, not committed
            wait_for(lambda: log.read_text().count("http") == n, 10)
            self.assertLess(time.monotonic() - began, 10, f"no lesson within 10 s of save {n}")
            urls.append(log.read_text().splitlines()[-1])
        sha = head(self.repo)
        first, second = (parse_qs(urlparse(url).query) for url in urls)
        # Each lesson ends at the saved working tree as a commit on HEAD, and starts where the last one ended.
        self.assertEqual(first["from"], [sha])
        self.assertEqual(second["from"], first["to"])
        end = second["to"][0]
        self.assertEqual(git_out(self.repo, "rev-parse", f"{end}^"), sha)
        self.assertEqual(git_out(self.repo, "show", f"{end}:new.py"), "def a():\n    x = 1")
        self.assertEqual((self.git_dir / "meet-your-code-lessons.taught").read_text(), end)
        self.assertEqual(git_out(self.repo, "status", "--porcelain"), "M app.py\n?? new.py")  # nothing staged or committed
        code, said = self.cli("off")
        self.assertEqual(code, 0, said)
        self.assertIn(f"stopped the watcher (process {pid})", said)
        self.assertIsNone(lessons._watcher(self.git_dir))
        self.assertEqual(self.cli("status"), (0, "meet-your-code: lessons off.\n"))

    def test_the_merge_trigger_stops_the_watcher_and_a_dead_watcher_is_reported(self):
        self.assertEqual(self.cli("on", "--trigger", "local")[0], 0)
        os.kill(lessons._watcher(self.git_dir)[0], lessons.signal.SIGKILL)  # as a restart of the computer would
        wait_for(lambda: lessons._watcher(self.git_dir) is None, 5)
        code, said = self.cli("status")
        self.assertEqual(code, 1)
        self.assertIn("the watcher is not running", said)
        self.assertEqual(self.cli("on", "--trigger", "local")[0], 0)
        self.assertEqual(self.cli("on")[0], 0)
        self.assertIsNone(lessons._watcher(self.git_dir))
        self.assertTrue(self.hook.exists())
        self.assertIn("trigger merge. Hook:", self.cli("status")[1])

    def test_the_real_watcher_ignores_a_meet_your_code_folder_where_it_was_turned_on(self):
        poison = self.repo / "src" / "meet_your_code"
        poison.mkdir(parents=True)
        (poison / "__init__.py").write_text("raise SystemExit('the checkout copy was imported')\n")
        with mock.patch.object(lessons, "_watcher_argv", REAL_WATCHER_ARGV), contextlib.chdir(self.repo / "src"):
            code, said = quiet(main, ["lessons", "on", "--trigger", "local"])
        self.assertEqual(code, 0, said)

    def test_turned_on_in_a_subfolder_it_watches_the_whole_checkout(self):
        (self.repo / "src").mkdir()
        with contextlib.chdir(self.repo / "src"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["lessons", "on", "--trigger", "local"]), 0)
        self.assertEqual(lessons._watcher(self.git_dir)[1], self.repo)

    def test_another_worktree_is_told_its_saves_are_not_watched(self):
        tree = self.repo.parent / "the tree"
        git(self.repo, "worktree", "add", "-q", "-b", "wt", str(tree))
        self.assertEqual(self.cli("on", "--trigger", "local")[0], 0)
        with contextlib.chdir(tree), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["lessons", "status"]), 0)
        self.assertIn(f"Watching {self.repo}", out.getvalue())
        self.assertIn(f"Saves in this checkout ({tree}) do not open lessons", out.getvalue())

    def test_a_failed_switch_leaves_the_working_trigger_running(self):
        self.assertEqual(self.cli("on", "--trigger", "local")[0], 0)
        pid = lessons._watcher(self.git_dir)[0]
        self.hook.parent.mkdir(parents=True, exist_ok=True)
        self.hook.write_text("#!/bin/sh\necho theirs\n")
        self.assertEqual(self.cli("on")[0], 1)  # a foreign hook: merge cannot be set up
        self.assertEqual(lessons._watcher(self.git_dir)[0], pid)
        self.assertEqual(self.cli("status")[0], 0)
        self.hook.write_text(f"#!/bin/sh\n{lessons.MARKER}\n")  # ours: merge works
        self.hook.chmod(0o755)
        with mock.patch.object(lessons, "_start_watcher", side_effect=OSError("the watcher stopped (exit 1)")):
            self.assertEqual(self.cli("on")[0], 0)
            self.assertEqual(self.cli("on", "--trigger", "local")[0], 1)
        self.assertTrue(self.hook.exists())  # the merge hook stays when the watcher cannot start
        self.assertIn("trigger merge", self.cli("status")[1])

    def test_an_earlier_hook_without_a_saved_trigger_is_the_merge_trigger(self):
        self.assertEqual(self.cli("on")[0], 0)
        (self.git_dir / "meet-your-code-lessons.trigger").unlink()  # governance: allow-delete DS001: a temp repository, as a hook written before #9348 left it
        self.assertIn("trigger merge", self.cli("status")[1])


if __name__ == "__main__":
    unittest.main()
