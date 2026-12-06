import contextlib
import fcntl
import http.client
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

from meet_your_code import changes, lessons, overview
from meet_your_code.cli import main
from meet_your_code.server import OverviewServer

A, B = "a" * 40, "b" * 40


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

    def test_the_insistence_keeps_its_capital_i(self):
        with contextlib.chdir(self.repo), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(lessons.main(["on", "--insistence", "reminder"]), 0)
        self.assertIn("a change worth teaching gets a lesson: keep a reminder until I look.", out.getvalue())

    def run_hook(self):
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "one")
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "two")
        git(self.repo, "update-ref", "ORIG_HEAD", "HEAD^")
        ran = subprocess.run(["sh", str(self.hook)], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(ran.returncode, 0)
        return ran.stderr

    def test_a_pruned_uvx_copy_says_so_and_how_to_mend_it_as_installed(self):
        gone = self.repo / "gone dir" / "meet-your-code"  # as a uv cache prune leaves a branch zip's uvx copy
        zip_url = "https://github.com/eriksjaastad/meet-your-code/archive/refs/heads/main.zip"
        with (
            mock.patch.object(lessons, "command", return_value=[str(gone)]),
            mock.patch.object(lessons, "uv_cache_install", return_value={"pinned": None, "asked": zip_url, "needs": []}),
        ):
            self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 0)
        self.assertEqual(self.run_hook(), f"meet-your-code: no lesson, {gone} is gone. To mend the hook, run this in the "
                                          f"project: uvx --from {zip_url} meet-your-code lessons on\n")

    def test_a_pinned_source_whose_git_is_gone_says_so(self):
        found = {"pinned": f"git+https://example.com/r.git@{A}", "asked": "git+https://example.com/r.git",
                 "needs": [("command", "no-such-git-x")]}
        with (
            mock.patch.object(lessons, "command", return_value=["/bin/sh", "tool", "run", "--from", found["pinned"], "x"]),
            mock.patch.object(lessons, "uv_cache_install", return_value=found),
        ):
            self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 0)
        self.assertEqual(self.run_hook(), "meet-your-code: no lesson, no-such-git-x is gone. To mend the hook, run this in "
                                          "the project: uvx --from git+https://example.com/r.git meet-your-code lessons on\n")

    def test_an_installed_copy_that_is_gone_names_itself_to_mend_the_hook(self):
        gone = self.repo / "bin" / "meet-your-code"
        with (
            mock.patch.object(lessons, "command", return_value=[str(gone)]),
            mock.patch.object(lessons, "uv_cache_install", return_value=None),
        ):
            self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 0)
        self.assertIn(f"run this in the project: {gone} lessons on\n", self.run_hook())


class HookCommandTest(unittest.TestCase):
    """command(): a copy uvx runs from uv's cache runs again through uvx only when its source pins the same code (#9370)."""

    def source(self, direct_url, cache=None):
        """command() and uv_cache_install() for a copy whose direct_url.json holds `direct_url` (None: no record)."""
        cache = Path(sys.prefix).parent if cache is None else cache
        dist = mock.Mock(version="1.2.3")
        dist.read_text.return_value = None if direct_url is None else json.dumps(direct_url)
        done = subprocess.CompletedProcess([], 0, stdout=f"{cache}\n")
        with (
            mock.patch.object(lessons.subprocess, "run", return_value=done),
            mock.patch.object(lessons.importlib.metadata, "distribution", return_value=dist),
            mock.patch.dict(os.environ, {"UV": "/bin/uv"}),
        ):
            return lessons.command(), lessons.uv_cache_install("/bin/uv")

    def test_a_pinned_source_runs_through_uvx_as_the_same_code(self):
        r = "https://example.com/r.git"
        run, found = self.source({"url": r, "vcs_info": {"vcs": "git", "requested_revision": "main", "commit_id": A}})
        self.assertEqual(run, ["/bin/uv", "tool", "run", "--from", f"git+{r}@{A}", "meet-your-code"])  # the commit, not main
        self.assertEqual((found["asked"], found["needs"]), (f"git+{r}@main", [("command", "git")]))
        run, found = self.source({"url": r, "vcs_info": {"vcs": "git", "commit_id": A}, "subdirectory": "pkg"})
        self.assertEqual((run[4], found["asked"]), (f"git+{r}@{A}#subdirectory=pkg", f"git+{r}#subdirectory=pkg"))
        run, found = self.source({"url": "file:///src/my%20code", "dir_info": {"editable": True}, "subdirectory": "py"})
        self.assertEqual((run[4], found["needs"]), ("/src/my code/py", [("dir", "/src/my code/py")]))
        self.assertEqual(self.source(None)[0][4], "meet-your-code==1.2.3")  # the package index never changes a version

    def test_a_moving_source_is_never_fetched_again(self):
        zip_url = "https://github.com/eriksjaastad/meet-your-code/archive/refs/heads/main.zip"
        branch = {"url": "https://example.com/r.git", "vcs_info": {"vcs": "git", "requested_revision": "main"}}
        for record, asked in (
            ({"url": zip_url, "archive_info": {}}, zip_url),
            ({"url": zip_url, "archive_info": {}, "subdirectory": "py"}, f"{zip_url}#subdirectory=py"),
            (branch, "git+https://example.com/r.git@main"),  # no commit recorded: nothing to pin
        ):
            run, found = self.source(record)
            self.assertNotIn("tool", run)  # the cached copy itself, said plainly once it is gone
            self.assertEqual((found["pinned"], found["asked"]), (None, asked))

    def test_a_copy_outside_the_uv_cache_runs_as_before(self):
        elsewhere = Path(self.enterContext(tempfile.TemporaryDirectory()))
        run, found = self.source({"url": "https://example.com/a.zip", "archive_info": {}}, cache=elsewhere)
        self.assertIsNone(found)
        self.assertNotIn("tool", run)
        self.assertTrue(run[-1].endswith("meet-your-code"), run)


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
        (self.repo / "app.py").write_text("def a():\n    return 1\n\n\ndef b():\n    return a()\n")  # worth teaching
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


class CommitTriggerTest(unittest.TestCase):
    """`lessons on --trigger commit` (#9355): the real post-commit hook, run by git, with the server start stubbed."""

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, {**GIT_ENV, "MEET_YOUR_CODE_OPEN": "print", "MEET_YOUR_CODE_HOME": str(self.home)}))
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "a repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "app.py").write_text("def a():\n    return 1\n")
        git(self.repo, "add", "app.py")
        git(self.repo, *COMMIT, "-m", "one")
        self.git_dir = self.repo / ".git"
        self.log = self.git_dir / "meet-your-code-lessons.log"
        self.stub = (
            "import sys; from meet_your_code import lessons; "
            "lessons._server_port = lambda root: 9123; sys.exit(lessons.main(sys.argv[2:]))"
        )

    def cli(self, *argv):
        with (
            contextlib.chdir(self.repo),
            mock.patch.object(lessons, "command", return_value=[sys.executable, "-c", self.stub]),
            contextlib.redirect_stdout(io.StringIO()) as out,
            contextlib.redirect_stderr(io.StringIO()) as err,
        ):
            code = main(["lessons", *argv])
        return code, out.getvalue() + err.getvalue()

    def commit(self, name, text, message):
        self.log.unlink(missing_ok=True)  # governance: allow-delete DS001: a temp repository's hook log, so each commit's line is its own
        start = head(self.repo)
        (self.repo / name).write_text(text)
        git(self.repo, "add", name)
        git(self.repo, *COMMIT, "-m", message)
        wait_for(lambda: self.log.exists() and self.log.read_text().endswith("\n"), 20)
        return start, head(self.repo), self.log.read_text()

    def test_a_commit_worth_teaching_opens_its_lesson_and_a_text_only_one_is_noted_quietly(self):
        code, said = self.cli("on", "--trigger", "commit")
        self.assertEqual(code, 0, said)
        self.assertIn("trigger commit, threshold behaviour", said)
        self.assertTrue((self.git_dir / "hooks" / "post-commit").exists())
        self.assertFalse((self.git_dir / "hooks" / "post-merge").exists())
        start, end, log = self.commit("app.py", "def a():\n    return 1\n\n\ndef b():\n    return a()\n", "feat: b")
        self.assertEqual(log, f"http://127.0.0.1:9123/?from={start}&to={end}\n")
        start, end, log = self.commit("README.md", "# Notes\n", "docs: notes")
        self.assertIn("no lesson at threshold behaviour: docs or wording: README.md", log)
        quiet_line = json.loads((self.home / "quiet.jsonl").read_text())
        self.assertEqual((quiet_line["from"], quiet_line["to"], quiet_line["weight"]), (start, end, ""))
        self.assertEqual(quiet_line["reasons"], ["docs or wording: README.md"])

    def test_the_threshold_is_saved_and_decides(self):
        self.assertEqual(self.cli("on", "--trigger", "commit", "--threshold", "everything")[0], 0)
        self.assertEqual(self.cli("status"), (0, "meet-your-code: lessons on, trigger commit, threshold everything, insistence "
                                              f"background, wording new, review off (a custom mix). Hook: {self.git_dir / 'hooks' / 'post-commit'}\n"))
        start, end, log = self.commit("app.py", "def a():\n    return 2\n", "fix: two")  # a changed value: code, not behaviour
        self.assertEqual(log, f"http://127.0.0.1:9123/?from={start}&to={end}\n")
        self.assertEqual(self.cli("on", "--trigger", "commit", "--threshold", "big")[0], 0)
        start, end, log = self.commit("app.py", "def a():\n    return 2\n\n\ndef c():\n    return 3\n", "feat: c")
        self.assertIn("no lesson at threshold big: new function: c in app.py", log)  # a new function is not big
        start, end, log = self.commit("web.py", "import os\n\ndef key():\n    return os.environ['KEY']\n", "feat: key")
        self.assertEqual(log, f"http://127.0.0.1:9123/?from={start}&to={end}\n")

    def test_a_rebase_opens_no_lessons(self):
        self.assertEqual(self.cli("on", "--trigger", "commit")[0], 0)
        (self.git_dir / "rebase-merge").mkdir()  # as git leaves it while a rebase replays commits
        (self.repo / "app.py").write_text("def a():\n    return 1\n\n\ndef b():\n    return 2\n")
        git(self.repo, *COMMIT, "-am", "feat: b")
        time.sleep(1)  # the hook ran (git waits for it); a lesson would have started its log by now
        self.assertFalse(self.log.exists())

    def test_an_amend_teaches_only_the_amendment(self):
        self.assertEqual(self.cli("on", "--trigger", "commit")[0], 0)
        start, end, log = self.commit("app.py", "def a():\n    return 1\n\n\ndef b():\n    return a()\n", "feat: b")
        self.assertIn("http://", log)
        self.log.unlink()  # governance: allow-delete DS001: a temp repository's hook log, so the amend's line is its own
        (self.repo / "app.py").write_text("def a():\n    return 1\n\n\ndef b():\n    # calls a\n    return a()\n")
        git(self.repo, "add", "app.py")
        git(self.repo, *COMMIT, "--amend", "--no-edit")
        wait_for(lambda: self.log.exists() and self.log.read_text().endswith("\n"), 20)
        self.assertIn("no lesson at threshold behaviour: comments or formatting only: app.py", self.log.read_text())
        self.assertEqual(json.loads((self.home / "quiet.jsonl").read_text())["from"], end)

    def test_a_first_commit_is_taught_from_no_files(self):
        fresh = self.repo.parent / "fresh"
        fresh.mkdir()
        git(fresh, "init", "-q", "-b", "main")
        self.repo, self.git_dir = fresh, fresh / ".git"
        self.log = self.git_dir / "meet-your-code-lessons.log"
        self.assertEqual(self.cli("on", "--trigger", "commit")[0], 0)
        (fresh / "app.py").write_text("def a():\n    return 1\n")
        git(fresh, "add", "app.py")
        git(fresh, *COMMIT, "-m", "first")
        wait_for(lambda: self.log.exists() and self.log.read_text().endswith("\n"), 20)
        url = self.log.read_text()
        self.assertIn(f"&to={head(fresh)}", url)
        empty = git_out(fresh, "rev-parse", f"{parse_qs(urlparse(url.strip()).query)['from'][0]}^{{tree}}")
        self.assertEqual(empty, git_out(fresh, "hash-object", "-t", "tree", "/dev/null"))

    def test_switching_triggers_keeps_one_hook(self):
        self.assertEqual(self.cli("on")[0], 0)
        self.assertEqual(self.cli("on", "--trigger", "commit")[0], 0)
        self.assertFalse((self.git_dir / "hooks" / "post-merge").exists())
        self.assertEqual(self.cli("on", "--trigger", "merge")[0], 0)
        self.assertFalse((self.git_dir / "hooks" / "post-commit").exists())
        self.assertIn("trigger merge, threshold behaviour", self.cli("status")[1])
        code, said = self.cli("off")
        self.assertEqual(code, 0, said)
        self.assertFalse((self.git_dir / "meet-your-code-lessons.threshold").exists())
        self.assertEqual(self.cli("status"), (0, "meet-your-code: lessons off.\n"))

    def test_a_shared_hooks_folder_without_a_post_commit_is_named(self):
        shared = self.repo.parent / "shared-hooks"
        shared.mkdir()
        (shared / "post-merge").write_text(f"#!/bin/sh\n{lessons.DISPATCH}\n")
        (shared / "post-merge").chmod(0o755)
        config = self.repo.parent / "gitconfig"
        config.write_text(f"[core]\n\thooksPath = {shared}\n")
        with mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(config)}):
            code, said = self.cli("on", "--trigger", "commit")
            self.assertEqual(code, 1)
            self.assertIn(lessons.dispatch("post-commit"), said)
            self.assertIn(f"{shared / 'post-commit'} does not exist yet", said)
            self.assertEqual(self.cli("on")[0], 0)  # the merge trigger works, its shared hook runs ours

    def test_an_old_local_setting_is_off_and_said_so(self):
        (self.git_dir / "meet-your-code-lessons.trigger").write_text("local\n")  # as #9348's `--trigger local` left it
        code, said = self.cli("status")
        self.assertEqual(code, 0)
        self.assertIn("lessons off. The saved trigger 'local' is not one this version has", said)
        self.assertIn("--trigger commit", said)
        self.assertEqual(self.cli("on", "--trigger", "commit")[0], 0)
        self.assertIn("trigger commit", self.cli("status")[1])

    def test_an_old_watcher_still_running_is_named_and_stopped(self):
        (self.git_dir / "meet-your-code-lessons.trigger").write_text("local\n")
        lock = self.git_dir / "meet-your-code-lessons.watcher"
        holder = (
            "import fcntl, sys, time; f = open(sys.argv[1], 'a+'); fcntl.flock(f, fcntl.LOCK_EX); "
            "f.truncate(0); f.write(f'{__import__(\"os\").getpid()}\\n{sys.argv[2]}'); f.flush(); time.sleep(60)"
        )
        old = subprocess.Popen([sys.executable, "-c", holder, str(lock), str(self.repo)])
        self.addCleanup(old.wait)
        self.addCleanup(old.kill)
        wait_for(lambda: lessons._watcher(self.git_dir) is not None, 10)
        self.assertIn(f"Its watcher still runs (process {old.pid})", self.cli("status")[1])
        code, said = self.cli("off")
        self.assertEqual(code, 0, said)
        self.assertIn(f"stopped the saved-edits watcher an older version started (process {old.pid})", said)
        self.assertIsNone(lessons._watcher(self.git_dir))

    def test_an_earlier_hook_without_a_saved_trigger_is_the_merge_trigger(self):
        self.assertEqual(self.cli("on")[0], 0)
        (self.git_dir / "meet-your-code-lessons.trigger").unlink()  # governance: allow-delete DS001: a temp repository, as a hook written before #9348 left it
        self.assertIn("trigger merge", self.cli("status")[1])


class OpenTabTest(unittest.TestCase):
    """#9369: `meet-your-code <repo> --port P` is open in a tab when a commit's lesson comes. That tab's server draws
    the new commit and the tab shows the lesson itself: no second server, no new tab, and never a stale chart."""

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, {**GIT_ENV, "MEET_YOUR_CODE_HOME": str(self.home)}))
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        git(self.repo, "init", "-q")
        (self.repo / "pyproject.toml").write_text('[project]\nname = "demo"\n[project.scripts]\nalpha = "alpha:main"\n')
        (self.repo / "alpha.py").write_text("def main():\n    return 1\n")
        git(self.repo, "add", "-A")
        git(self.repo, *COMMIT, "-m", "one")
        # What `meet-your-code <repo> --port P` serves (cli._serve_overview), started before the commit.
        try:
            self.server = OverviewServer(0, overview.build(self.repo), git=changes.snapshot(self.repo))
        except PermissionError:
            self.skipTest("sandbox blocks loopback sockets")
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def get(self, path):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=30)
        self.addCleanup(conn.close)
        conn.request("GET", path)
        return json.loads(conn.getresponse().read())

    def commit_beta(self):
        start = head(self.repo)
        (self.repo / "pyproject.toml").write_text(
            '[project]\nname = "demo"\n[project.scripts]\nalpha = "alpha:main"\nbeta = "beta:main"\n'
        )
        (self.repo / "beta.py").write_text("def main():\n    return 2\n")
        git(self.repo, "add", "-A")
        git(self.repo, *COMMIT, "-m", "two")
        return start, head(self.repo)

    def names(self):
        return {part["name"] for part in self.get("/overview.json")["components"]["components"]}

    def test_the_open_tabs_server_draws_the_commit_and_the_tab_shows_it_without_a_new_tab(self):
        self.get("/latest.json")  # the open tab asking for news
        self.assertNotIn("beta", self.names())
        start, end = self.commit_beta()
        opened = []
        with (
            mock.patch.object(lessons, "_server_port", side_effect=AssertionError("started a second server")),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(lessons.open_lesson(self.repo, start, end, opener=opened.append), 0)
        self.assertEqual(opened, [], "the browser was asked for a new tab")
        self.assertIn(f"the open lesson tab shows http://127.0.0.1:{self.server.server_port}/", out.getvalue())
        self.assertEqual(self.get("/latest.json")["to"], end)
        self.assertIn("beta", self.names(), "the open tab's chart lacks the commit its lesson names")

    def test_a_server_that_cannot_redraw_is_left_and_a_lessons_server_shows_the_commit(self):
        self.get("/latest.json")
        start, end = self.commit_beta()
        self.server.lesson_dir = None  # as an older version answers /redraw: 404
        opened = []
        with (
            mock.patch.object(lessons, "_server_port", return_value=9000) as started,
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(lessons.open_lesson(self.repo, start, end, opener=opened.append), 0)
        started.assert_called_once()
        self.assertEqual(opened, [f"http://127.0.0.1:9000/?from={start}&to={end}"])
        self.assertIn(f"port {self.server.server_port} could not draw the change", out.getvalue())

    def test_a_program_that_is_not_http_on_the_noted_port_is_left_and_a_lessons_server_starts(self):
        listener = socket.socket()
        self.addCleanup(listener.close)
        listener.bind(("127.0.0.1", 0))
        listener.listen()

        def answer_not_http():
            conn, _ = listener.accept()
            with conn:
                conn.recv(4096)
                conn.sendall(b"SSH-2.0-other\r\n")  # not a status line: http.client raises BadStatusLine

        threading.Thread(target=answer_not_http, daemon=True).start()
        polled = self.repo / ".git" / "meet-your-code-lessons.polled"
        polled.write_text(f"{listener.getsockname()[1]}\n")  # a tab that asked a port another program now holds
        start, end = self.commit_beta()
        opened = []
        with (
            mock.patch.object(lessons, "_server_port", return_value=9000) as started,
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(lessons.open_lesson(self.repo, start, end, opener=opened.append), 0)
        started.assert_called_once()
        self.assertEqual(opened, [f"http://127.0.0.1:9000/?from={start}&to={end}"])
        self.assertIn("could not draw the change", out.getvalue())


class CheckAndOpenTest(unittest.TestCase):
    def test_a_change_the_parser_cannot_judge_is_taught(self):
        with (
            mock.patch.object(lessons, "_common_dir", return_value=Path("/nowhere")),
            mock.patch.object(lessons.worth, "classify", side_effect=lessons.PlanError("git diff failed")),
            mock.patch.object(lessons, "open_lesson", return_value=0) as opened,
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(lessons.check_and_open("/r", A, B), 0)
        opened.assert_called_once_with("/r", A, B, verdict=None)
        self.assertIn("could not tell whether this change is worth teaching (git diff failed)", out.getvalue())

    def test_an_earlier_commit_judged_last_does_not_replace_the_newer_lesson(self):
        repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(mock.patch.dict(os.environ, GIT_ENV))
        git(repo, "init", "-q")
        shas = []
        for n in range(3):
            (repo / "a.py").write_text(f"def a{n}():\n    return {n}\n")
            git(repo, "add", "a.py")
            git(repo, *COMMIT, "-m", str(n))
            shas.append(head(repo))
        (repo / ".git" / "meet-your-code-lessons.latest").write_text(f"{shas[1]} {shas[2]}\n")  # the later commit's lesson
        teach = {"weight": "behaviour", "reasons": [("behaviour", "new function")]}
        with (
            mock.patch.object(lessons.worth, "classify", return_value=teach),
            mock.patch.object(lessons, "open_lesson", return_value=0) as opened,
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(lessons.check_and_open(repo, shas[0], shas[1]), 0)
            opened.assert_not_called()
            self.assertIn("a newer lesson is already open", out.getvalue())
            self.assertEqual(lessons.check_and_open(repo, shas[1], shas[2]), 0)  # the newest itself still opens
            opened.assert_called_once()


if __name__ == "__main__":
    unittest.main()
