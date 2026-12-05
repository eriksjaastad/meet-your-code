"""`meet-your-code lessons on|off|status`: open the project's overview after each merge (a git post-merge hook,
D-036) or after saved code edits (a watcher, #9348)."""

import argparse
import contextlib
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


MARKER = "# meet-your-code lessons hook: `meet-your-code lessons off` removes it"
PORT = 8765
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# The line a shared post-merge hook needs to run this repository's own one; `on` looks for it as written.
DISPATCH = 'hook="$(git rev-parse --git-common-dir)/hooks/post-merge"; [ -x "$hook" ] && "$hook" "$@"'
HOOK = """\
#!/bin/sh
{marker}
# After a merge, open its lesson in the background so the merge is not slowed.
from=$(git rev-parse -q --verify ORIG_HEAD) || exit 0
to=$(git rev-parse -q --verify HEAD) || exit 0
[ "$from" = "$to" ] && exit 0
log="$(git rev-parse --git-dir)/meet-your-code-lessons.log"
{command} lessons open "$(git rev-parse --show-toplevel)" "$from" "$to" >"$log" 2>&1 </dev/null &
exit 0
"""


def _git(cwd, *args):
    """One git answer for the repository at `cwd`, or None outside a repository."""
    try:
        done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        raise OSError(f"git {' '.join(args)} did not answer in 20 s") from None
    return done.stdout.strip() if done.returncode == 0 else None


def _shared_hooks(cwd):
    """The hooks folder core.hooksPath names in the global or system git config, which every repository shares."""
    found = _git(cwd, "config", "--show-scope", "--get", "core.hooksPath")
    scope, _, path = (found or "").partition("\t")
    return path if scope in ("global", "system") else None


def hook_path(cwd="."):
    """This repository's own post-merge hook (worktrees and a repository's core.hooksPath honoured).
    A hooks folder set globally is shared by every repository, so ours goes in the repository's own."""
    if _shared_hooks(cwd):
        hooks = _git(cwd, "rev-parse", "--git-common-dir")
        hooks = hooks and str(Path(hooks) / "hooks")
    else:
        hooks = _git(cwd, "rev-parse", "--git-path", "hooks")
    return None if hooks is None else (Path(cwd) / hooks).resolve() / "post-merge"  # the hook itself is not followed


def command():
    """How the hook calls Meet Your Code: the installed command, else `uv run` from this source checkout."""
    installed = shutil.which("meet-your-code")
    if installed:
        return [str(Path(installed).absolute())]  # not resolved: a uv tool link survives upgrades
    source = Path(__file__).resolve().parents[2]
    uv = shutil.which("uv") or str(Path.home() / ".local/bin/uv")
    return [uv, "run", "--project", str(source), "meet-your-code"]


def _ours(path):
    """Whether `path` is a hook we wrote (a link is never ours: its target may be shared)."""
    return not path.is_symlink() and path.exists() and MARKER in path.read_text(errors="replace")


def turn_on(cwd=".", trigger="merge"):
    """Turn lessons on with one trigger, saved in .git: `merge` writes our post-merge hook (replacing an earlier one
    of ours, never one written by someone else); `local` removes our hook and starts the watcher instead."""
    path = hook_path(cwd)
    if path is None:
        return _fail("lessons on runs inside a git repository.")
    git_dir = _common_dir(cwd)
    # The trigger in force is replaced only once the new one works, so a failed switch leaves the old one running.
    if trigger == "local":
        root = Path(_git(cwd, "rev-parse", "--show-toplevel"))  # the whole checkout, wherever this ran in it
        _stop_watcher(git_dir)  # one watcher per repository: its lock is in the shared .git
        pid = _start_watcher(root, git_dir)
        if _ours(path):  # a pull changes saved files too: the watcher teaches it, so the hook would teach it twice
            path.unlink()  # governance: allow-delete DS001: removes only a hook carrying our marker, which lessons on wrote and can rewrite
        _state(git_dir, "trigger").write_text("local\n")
        print(f"meet-your-code: lessons on, trigger local. Saved code edits in {root} open a lesson. Watcher: process {pid}")
        return 0
    line = " ".join(shlex.quote(part) for part in command())
    if path.is_symlink() or path.exists() and MARKER not in path.read_text(errors="replace"):
        return _fail(
            f"{path} already exists and was not written by Meet Your Code, so it was left alone.\n"
            "To have lessons too, add this line to it:\n"
            f'  {line} lessons open "$(git rev-parse --show-toplevel)" "$(git rev-parse ORIG_HEAD)" "$(git rev-parse HEAD)" &'
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(HOOK.format(marker=MARKER, command=line))
    path.chmod(0o755)
    problem = _merge_problem(cwd, path)
    if problem:
        return _fail(f"wrote {path}, but {problem}\nThen run `meet-your-code lessons on` again to check.")
    _stop_watcher(git_dir)
    _state(git_dir, "trigger").write_text("merge\n")
    print(f"meet-your-code: lessons on, trigger merge. After each merge here the overview opens. Hook: {path}")
    return 0


def _merge_problem(cwd, path):
    """Why git would not run our post-merge hook at `path` after a merge, or None when it would."""
    if not _ours(path):
        return f"our hook is missing from {path}"
    if not os.access(path, os.X_OK):
        return f"{path} is not executable, so git does not run it"
    shared = _shared_hooks(cwd)
    runner = Path(shared or ".").expanduser() / "post-merge"
    if shared and DISPATCH not in (runner.read_text(errors="replace") if runner.is_file() else ""):
        return (
            f"your git config sets core.hooksPath to {shared} for every repository, so git runs\n"
            f"{runner} instead of this hook, and lessons will not open until that hook also runs this one:\n"
            "  " + DISPATCH
        )
    if shared and not os.access(runner, os.X_OK):
        return f"git runs {runner} instead of this hook, and it is not executable, so git does not run it"
    return None


def turn_off(cwd="."):
    """Stop the watcher and remove our post-merge hook; a hook someone else wrote is left in place and named."""
    path = hook_path(cwd)
    if path is None:
        return _fail("lessons off runs inside a git repository.")
    git_dir = _common_dir(cwd)
    watcher = _stop_watcher(git_dir)
    _state(git_dir, "trigger").unlink(missing_ok=True)  # governance: allow-delete DS001: our own saved setting, which lessons on writes
    if watcher:
        print(f"meet-your-code: stopped the watcher (process {watcher}).")
    if not path.exists() and not path.is_symlink():
        print("meet-your-code: lessons off." if watcher else "meet-your-code: lessons were already off.")
        return 0
    if not _ours(path):
        return _fail(f"{path} was not written by Meet Your Code, so it was left alone.")
    path.unlink()  # governance: allow-delete DS001: removes only a hook carrying our marker, which lessons on wrote and can rewrite
    print(f"meet-your-code: lessons off. Removed {path}")
    return 0


def status(cwd="."):
    """Say whether lessons are on here and by which trigger; exit 1 when the saved trigger is not running."""
    path = hook_path(cwd)
    if path is None:
        return _fail("lessons status runs inside a git repository.")
    git_dir = _common_dir(cwd)
    saved = _state(git_dir, "trigger")
    # A hook written before triggers were saved is the merge trigger.
    trigger = saved.read_text().strip() if saved.exists() else "merge" if _ours(path) else None
    if trigger == "local":
        running = _watcher(git_dir)
        if running is None:
            return _fail("lessons on, trigger local, but the watcher is not running (stopped, or the computer "
                         "restarted). Run `meet-your-code lessons on --trigger local` to start it again.")
        pid, root = running
        here = Path(_git(cwd, "rev-parse", "--show-toplevel"))
        elsewhere = "" if root == here else f" Saves in this checkout ({here}) do not open lessons; run `lessons on --trigger local` here to watch it instead."
        print(f"meet-your-code: lessons on, trigger local. Watching {root}, process {pid}.{elsewhere}")
        return 0
    if trigger == "merge":
        problem = _merge_problem(cwd, path)
        if problem:
            return _fail(f"lessons on, trigger merge, but {problem}\nRun `meet-your-code lessons on` to check again.")
        print(f"meet-your-code: lessons on, trigger merge. Hook: {path}")
        return 0
    print("meet-your-code: lessons off.")
    return 0


def _common_dir(cwd):
    """The repository's own .git folder, shared by its worktrees as the post-merge hook is, so the trigger saved
    there is the one in force from any of them."""
    return Path(_git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"))


def _state(git_dir, name):
    """One of the files in .git where lessons keep this repository's state."""
    return Path(git_dir) / f"meet-your-code-lessons.{name}"


def _watcher_argv(root):
    """The watcher's command line: `lessons watch ROOT`, which only `lessons on --trigger local` starts."""
    return [sys.executable, "-m", "meet_your_code", "lessons", "watch", str(root)]


def _watcher(git_dir):
    """(pid, checkout it watches) of the watcher running for this repository, or None. A running watcher holds a
    lock on its file, so a pid left by one that died (or reused by another program) is never taken for it."""
    lock = _state(git_dir, "watcher")
    if not lock.exists():
        return None
    with open(lock) as held:
        try:
            fcntl.flock(held, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:  # governance: allow-silent SF002: held means a watcher runs; its record is the answer
            pid, _, root = lock.read_text().partition("\n")
            return (int(pid), Path(root)) if root else None  # empty only in the instant a starting watcher writes it
        return None


def _stop_watcher(git_dir):
    """Stop this repository's watcher, if one runs; its pid, or None."""
    running = _watcher(git_dir)
    pid = running and running[0]
    if pid is not None:
        with contextlib.suppress(ProcessLookupError):  # it stopped by itself: nothing to stop
            os.kill(pid, signal.SIGTERM)
        _wait(lambda: _watcher(git_dir) is None, f"the watcher (process {pid}) did not stop", 10)
    return pid


def _start_watcher(root, git_dir):
    """Start the watcher detached, so it outlives this command; its pid once it holds its lock."""
    with open(_state(git_dir, "watch.log"), "w") as log:
        # `-m` imports from the folder it starts in, so it starts in .git, not where `on` ran (this repository's
        # src/ holds a meet_your_code to shadow the installed one); the servers it starts begin there too.
        child = subprocess.Popen(
            _watcher_argv(root), cwd=git_dir, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
        )

    def ready():
        if child.poll() is not None:
            raise OSError(f"the watcher stopped (exit {child.returncode}); see {log.name}")
        return (_watcher(git_dir) or (None,))[0] == child.pid

    _wait(ready, "the watcher did not start in 10 s", 10)
    return child.pid


def watch(root):
    """What the watcher runs: hold the lock, then open a lesson after each settled burst of code edits, on the
    range from the code last taught here to the working tree as saved (a commit no branch points at)."""
    from meet_your_code import changes, saves  # here, so the merge hook's `lessons open` does not load the watcher
    from meet_your_code.state import PlanError

    root = Path(root).resolve()
    git_dir = _common_dir(root)
    with open(_state(git_dir, "watcher"), "a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return _fail(f"a watcher already runs for {root}")
        lock.truncate(0)
        lock.write(f"{os.getpid()}\n{root}")
        lock.flush()
        taught = _state(git_dir, "taught")

        def teach():
            try:
                end = changes.saved_commit(root)
                start = taught.read_text().strip() if taught.exists() else ""
                if not SHA.fullmatch(start) or _git(root, "cat-file", "-e", f"{start}^{{commit}}") is None:
                    # Nothing taught yet, or that commit is gone: from HEAD, or from no files before a first commit.
                    start = _git(root, "rev-parse", "-q", "--verify", "HEAD^{commit}") or changes.empty_commit(root)
            except PlanError as exc:  # governance: allow-silent SF002: said in the watcher log; the next save tries again
                print(f"meet-your-code: no lesson for these saves: {exc}", file=sys.stderr, flush=True)
                return
            if open_lesson(root, start, end) == 0:
                taught.write_text(end)

        saves.run(root, teach)
    return 0


def lesson_url(port, start, end):
    """The overview address carrying the merge range; only full commit ids are accepted."""
    for sha in (start, end):
        if not SHA.fullmatch(sha):
            raise ValueError(f"not a commit id: {sha!r}")
    return f"http://127.0.0.1:{port}/?{urlencode({'from': start, 'to': end})}"


def _serving(port):
    """Whether a Meet Your Code overview answers on `port`."""
    try:
        with urlopen(f"http://127.0.0.1:{port}/overview.json", timeout=2) as answer:
            return isinstance(json.load(answer), dict)
    except (OSError, ValueError):  # governance: allow-silent SF002: no answer as an overview means nothing of ours is serving yet
        return False


def _free(port):
    """Whether the overview server could bind `port` on 127.0.0.1 now (as it does, past TIME_WAIT)."""
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:  # governance: allow-silent SF002: a port that cannot be bound is the answer, not a failure
            return False
        return True


def _earlier(state, root):
    """(port, pid) of the server an earlier lesson started for this checkout, if that process still serves it."""
    try:
        port, pid = (int(word) for word in state.read_text().split())
    except (OSError, ValueError):  # governance: allow-silent SF002: no readable record means no earlier server to stop
        return None
    try:
        running = subprocess.run(["ps", "-ww", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=10)
    except subprocess.TimeoutExpired:
        raise OSError("ps did not answer in 10 s") from None
    if running.returncode not in (0, 1) or running.stderr.strip():  # 1 with no output: no such process
        raise OSError(f"cannot tell whether process {pid} is the earlier lesson's server: {running.stderr.strip()}")
    return (port, pid) if " ".join(_argv(root, port)[1:]) in running.stdout else None


def _argv(root, port):
    """The overview server's command line; `_earlier` knows our server by it."""
    return [sys.executable, "-m", "meet_your_code", str(root), "--port", str(port)]


def _start(root, port, log):
    """Start `meet-your-code ROOT --port PORT` detached, so it outlives the hook; its errors go to `log`."""
    return subprocess.Popen(
        _argv(root, port),
        stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
    )


def _wait(ready, why, wait):
    deadline = time.monotonic() + wait
    while not ready():
        if time.monotonic() > deadline:
            raise OSError(why)
        time.sleep(0.2)


def _server_port(root, port=PORT, wait=60):
    """A port serving `root`'s overview as it is after the merge. The overview is drawn once when a
    server starts, so the server an earlier lesson started for this checkout is restarted on its port."""
    git_dir = _git(root, "rev-parse", "--absolute-git-dir")
    if git_dir is None:
        raise OSError(f"{root} is not a git repository")
    state = Path(git_dir) / "meet-your-code-lessons.server"
    with open(Path(git_dir) / "meet-your-code-lessons.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:  # another merge's hook is restarting the server: use the one it starts
            return _started_elsewhere(lock, state, wait)
        return _restart(root, port, wait, git_dir, state)


def _started_elsewhere(lock, state, wait):
    """The port of the server another hook is starting, once that hook lets go of the lock."""

    def done():
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:  # governance: allow-silent SF002: still held means the other hook is still starting it
            return False
        return True

    _wait(done, "another merge's hook is still starting the server", wait)
    port = int(state.read_text().split()[0])
    if not _serving(port):
        raise OSError(f"the server another merge's hook started does not answer on port {port}")
    return port


def _restart(root, port, wait, git_dir, state):
    """Stop the server an earlier lesson started for this checkout and start a fresh one on its port."""
    earlier = _earlier(state, root)
    if earlier:
        port = earlier[0]
        with contextlib.suppress(ProcessLookupError):  # it stopped by itself: nothing to stop
            os.kill(earlier[1], signal.SIGTERM)
        _wait(lambda: _free(port), f"port {port} was not let go by the earlier lesson's server", 10)
    elif not _free(port):  # taken by someone else's server or program: use any free port
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
    with open(Path(git_dir) / "meet-your-code-lessons-server.log", "w") as log:
        server = _start(root, port, log)
    state.write_text(f"{port} {server.pid}")

    def ready():
        if server.poll() is not None:
            raise OSError(f"the overview server for {root} stopped (exit {server.returncode}); see {log.name}")
        return _serving(port)

    _wait(ready, f"the overview server for {root} did not answer on port {port}", wait)
    return port


def _open_browser(url):
    """Open the lesson in the browser without bringing it to the front (#9347): on macOS `open -g` leaves the app
    in use where it is. MEET_YOUR_CODE_OPEN=print prints the address instead (tests, checks)."""
    if os.environ.get("MEET_YOUR_CODE_OPEN") == "print":
        print(url, flush=True)
    elif sys.platform == "darwin":
        try:
            done = subprocess.run(["open", "-g", url], capture_output=True, text=True, timeout=20, check=False)
        except subprocess.TimeoutExpired:
            raise OSError(f"open -g did not answer in 20 s; the lesson is at {url}") from None
        if done.returncode != 0:
            raise OSError(f"open -g could not open the lesson ({done.stderr.strip()}); it is at {url}")
    elif not webbrowser.open(url):
        raise OSError(f"no browser could be opened; the lesson is at {url}")


# Seconds since an open lesson tab last asked for news, under which it is taken as open. A tab asks every 3 s, but a
# browser slows the timers of a tab left in the background to about once a minute, so the margin is wide.
WATCHED = 90


def latest_file(git_dir):
    """Where `lessons open` records the newest range for a checkout; the server's /latest.json reads it."""
    return Path(git_dir) / "meet-your-code-lessons.latest"


def polled_file(git_dir):
    """A file whose change time is when a lesson tab last asked /latest.json (set to 0 when the tab closes). It sits
    beside the checkout, not in the server, so a restart for the next lesson does not forget an open tab."""
    return Path(git_dir) / "meet-your-code-lessons.polled"


def _watched(git_dir):
    """Whether a lesson tab for this checkout asked in the last WATCHED seconds, and so shows a new lesson itself."""
    try:
        asked = polled_file(git_dir).stat().st_mtime
    except FileNotFoundError:  # governance: allow-silent SF002: no file means no tab has ever asked, so none is open
        return False
    return time.time() - asked < WATCHED


def _port_in(git_dir):
    """The port the server record for this checkout names, or None without a readable one."""
    try:
        return int((Path(git_dir) / "meet-your-code-lessons.server").read_text().split()[0])
    except (OSError, ValueError, IndexError):  # governance: allow-silent SF002: no record means no earlier server, so no tab can be asking it
        return None


def _record_latest(git_dir, start, end):
    """Record start..end as the checkout's newest lesson, whole or not at all, for an open tab to pick up.
    Each hook writes its own temporary file, so two merges' hooks never rename each other's."""
    path = latest_file(git_dir)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_text(f"{start} {end}\n")
    os.replace(part, path)


def open_lesson(root, start, end, opener=_open_browser):
    """Serve `root`'s overview on its port and show it on the merge range start..end. A lesson tab already open
    for this checkout picks the range up by itself, so the browser is asked only when none is (#9347). The range
    is recorded once the server answers with the overview as it is after the merge, so the tab redraws from that."""
    try:
        lesson_url(0, start, end)  # only full commit ids, checked before anything starts
        root = Path(root)
        git_dir = _git(root, "rev-parse", "--absolute-git-dir")
        if git_dir is None:
            raise OSError(f"{root} is not a git repository")
        before = _port_in(git_dir)
        port = _server_port(root)
        url = lesson_url(port, start, end)
        _record_latest(git_dir, start, end)
        # Asked after the restart, so a tab closed meanwhile counts as closed; an open tab still asks the old
        # port, so a server that had to move to another one needs a new tab.
        if port == before and _watched(git_dir):
            print(f"meet-your-code: the open lesson tab shows {url} by itself", flush=True)
        else:
            opener(url)
    except (OSError, ValueError) as exc:
        return _fail(str(exc))
    return 0


def _fail(message):
    print(f"meet-your-code: {message}", file=sys.stderr)
    return 1


def main(argv):
    """`meet-your-code lessons on|off|status` in a git repository; `open` is what the hook runs, `watch` the watcher."""
    parser = argparse.ArgumentParser(
        "meet-your-code lessons",
        description="Open a lesson on the changes in this git repository after every merge, or after saved code edits.",
    )
    actions = parser.add_subparsers(dest="action", required=True)
    on = actions.add_parser("on", help="turn lessons on in this repository, with one trigger")
    on.add_argument(
        "--trigger", choices=("merge", "local"), default="merge",
        help="merge (default): after a merge reaches this checkout (git pull included), by a post-merge hook; "
        "local: after saved code edits here, uncommitted ones included, by a watcher running in the background",
    )
    actions.add_parser("off", help="stop the watcher and remove the hook, if Meet Your Code wrote it")
    actions.add_parser("status", help="say whether lessons are on here, and by which trigger")
    actions.add_parser("watch", help="what --trigger local starts: watch ROOT and open a lesson after code edits").add_argument("root")
    shown = actions.add_parser("open", help="what the hook runs: serve ROOT and open the range FROM..TO")
    for name in ("root", "start", "end"):
        shown.add_argument(name)
    args = parser.parse_args(argv)
    try:
        if args.action == "on":
            return turn_on(trigger=args.trigger)
        if args.action == "off":
            return turn_off()
        if args.action == "status":
            return status()
        if args.action == "watch":
            return watch(args.root)
    except OSError as exc:
        return _fail(str(exc))
    return open_lesson(args.root, args.start, args.end)
