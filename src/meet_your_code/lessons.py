"""`meet-your-code lessons on|off|status`: open the project's overview after each merge or each commit (a git
post-merge or post-commit hook, D-036, D-037), when the parser finds the change worth teaching (worth.py, #9355),
as insistently as insist.py says (#9356)."""

import argparse
import contextlib
import fcntl
import http.client
import importlib.metadata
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
from urllib.error import HTTPError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, url2pathname, urlopen

from meet_your_code import insist, schedule, worth
from meet_your_code.insist import state_file as _state
from meet_your_code.state import PlanError

MARKER = "# meet-your-code lessons hook: `meet-your-code lessons off` removes it"
PORT = 8765
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# Each trigger is one git hook; one trigger is on at a time.
TRIGGERS = {"merge": "post-merge", "commit": "post-commit"}
# The scheduled sessions (#9351): the reviews, and the one at a snooze's end over the lessons it held.
REVIEWS = ("daily", "weekly", "snooze")


def dispatch(name):
    """The line a shared hook called `name` needs to run this repository's own one; `on` looks for it as written."""
    return f'hook="$(git rev-parse --git-common-dir)/hooks/{name}"; [ -x "$hook" ] && "$hook" "$@"'


DISPATCH = dispatch("post-merge")
HOOKS = {
    "merge": """\
#!/bin/sh
{marker}
# After a merge, open its lesson in the background so the merge is not slowed.
from=$(git rev-parse -q --verify ORIG_HEAD) || exit 0
to=$(git rev-parse -q --verify HEAD) || exit 0
[ "$from" = "$to" ] && exit 0
log="$(git rev-parse --git-dir)/meet-your-code-lessons.log"
{check}
{command} lessons open "$(git rev-parse --show-toplevel)" "$from" "$to" >"$log" 2>&1 </dev/null &
exit 0
""",
    "commit": """\
#!/bin/sh
{marker}
# After a commit, open its lesson in the background so the commit is not slowed. A rebase replays commits
# already made, so it opens none. An amend is taught from the commit it replaced, so only the amendment is new;
# a first commit from a commit of no files, made the same way each time.
git_dir=$(git rev-parse --git-dir) || exit 0
if [ -d "$git_dir/rebase-merge" ] || [ -d "$git_dir/rebase-apply" ]; then exit 0; fi
to=$(git rev-parse -q --verify HEAD) || exit 0
case "$(git reflog -1 --format=%gs HEAD 2>/dev/null)" in
  "commit (amend)"*) from=$(git rev-parse -q --verify 'HEAD@{{1}}') || exit 0 ;;
  *) from=$(git rev-parse -q --verify 'HEAD^') || from=$(GIT_AUTHOR_NAME="Meet Your Code" GIT_AUTHOR_EMAIL=lessons@meet-your-code.invalid \\
       GIT_COMMITTER_NAME="Meet Your Code" GIT_COMMITTER_EMAIL=lessons@meet-your-code.invalid \\
       GIT_AUTHOR_DATE="@0 +0000" GIT_COMMITTER_DATE="@0 +0000" \\
       git commit-tree --no-gpg-sign "$(git hash-object -t tree -w /dev/null)" -m "Nothing yet") || exit 0 ;;
esac
{check}
{command} lessons open "$(git rev-parse --show-toplevel)" "$from" "$to" >"$git_dir/meet-your-code-lessons.log" 2>&1 </dev/null &
exit 0
""",
}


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


def hook_path(cwd=".", name="post-merge"):
    """This repository's own hook called `name` (worktrees and a repository's core.hooksPath honoured).
    A hooks folder set globally is shared by every repository, so ours goes in the repository's own."""
    if _shared_hooks(cwd):
        hooks = _git(cwd, "rev-parse", "--git-common-dir")
        hooks = hooks and str(Path(hooks) / "hooks")
    else:
        hooks = _git(cwd, "rev-parse", "--git-path", "hooks")
    return None if hooks is None else (Path(cwd) / hooks).resolve() / name  # the hook itself is not followed


def command():
    """How the hook calls Meet Your Code. A copy uvx runs lives in uv's cache, which `uv cache prune` or `uv cache
    clean` deletes, so when the install records the very code installed (a git commit, a version from the package
    index, a folder here) the hook runs that again through uvx, which fetches it when it is gone. A moving source
    (a branch's zip archive) is never fetched again behind the user's back: the hook runs the cached copy and says
    plainly once it is gone (_check). Otherwise the installed command, else `uv run` from this source checkout."""
    uv = _uv()
    found = uv_cache_install(uv)
    if found and found["pinned"]:
        return [uv, "tool", "run", "--from", found["pinned"], "meet-your-code"]  # `uv tool run` is uvx
    installed = shutil.which("meet-your-code")
    if installed:
        return [str(Path(installed).absolute())]  # not resolved: a uv tool link survives upgrades
    return [uv, "run", "--project", str(Path(__file__).resolve().parents[2]), "meet-your-code"]


def _uv():
    """The uv to run; uv sets UV to itself for what it runs."""
    return os.environ.get("UV") or shutil.which("uv") or str(Path.home() / ".local/bin/uv")


def uv_cache_install(uv):
    """How uvx was asked for this copy, when it runs from uv's cache; None otherwise. From the install's PEP 610
    record (direct_url.json): "pinned", a source uvx fetches as the same code (None when the record pins none);
    "asked", the source as installed, for `uvx --from <asked> meet-your-code`; "needs", what the hook must find."""
    try:
        cache = subprocess.run([uv, "cache", "dir"], capture_output=True, text=True, timeout=20, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):  # governance: allow-silent SF002: no uv to ask means no uv cache to run from
        return None
    if not cache or not Path(sys.prefix).resolve().is_relative_to(Path(cache).resolve()):
        return None
    dist = importlib.metadata.distribution("meet-your-code")
    try:
        found = json.loads(dist.read_text("direct_url.json") or "null") or {}
    except ValueError:
        found = {}
    url = found.get("url")
    if not url:  # from the package index, whose versions never change
        return {"pinned": f"meet-your-code=={dist.version}", "asked": "meet-your-code", "needs": []}
    sub = found.get("subdirectory")
    if "vcs_info" in found:
        vcs = found["vcs_info"]
        commit, revision = vcs.get("commit_id"), vcs.get("requested_revision")
        tail = f"#subdirectory={sub}" if sub else ""
        return {
            "pinned": commit and f"{vcs['vcs']}+{url}@{commit}{tail}",  # the commit, never the branch it was asked by
            "asked": f"{vcs['vcs']}+{url}" + (f"@{revision}" if revision else "") + tail,
            "needs": [("command", vcs["vcs"])],
        }
    if "dir_info" in found:  # a folder on this machine: the user's own files
        folder = url2pathname(urlparse(url).path)
        project = str(Path(folder) / sub) if sub else folder
        return {"pinned": project, "asked": project, "needs": [("dir", project)]}
    tail = f"#subdirectory={sub}" if sub else ""
    return {"pinned": None, "asked": url + tail, "needs": []}  # uv records no archive hash and takes none in --from


def _check(run, found):
    """The hook lines that say plainly, instead of doing nothing, when what the hook runs is gone, with how to mend
    it the way this copy was installed. A source uvx fetches over the network is not checked: its error is in the log."""
    again = f"uvx --from {shlex.quote(found['asked'])} meet-your-code" if found else " ".join(shlex.quote(p) for p in run)
    tests = [(f"[ -x {shlex.quote(run[0])} ]", run[0])]
    for kind, what in found["needs"] if found and run[1:3] == ["tool", "run"] else []:
        test = f"command -v {shlex.quote(what)} >/dev/null" if kind == "command" else f"[ -d {shlex.quote(what)} ]"
        tests.append((test, what))
    lines = []
    for test, what in tests:
        said = f"meet-your-code: no lesson, {what} is gone. To mend the hook, run this in the project: {again} lessons on"
        lines.append(f"{test} || {{ echo {shlex.quote(said)} >&2; exit 0; }}")
    return "\n".join(lines)


def _ours(path):
    """Whether `path` is a hook we wrote (a link is never ours: its target may be shared)."""
    return not path.is_symlink() and path.exists() and MARKER in path.read_text(errors="replace")


class Refused(Exception):
    """lessons on could not do what was asked; the message says why and what to do instead."""


def turn_on(cwd=".", **asked):
    """`lessons on`: the fields asked for (a preset, trigger, threshold, insistence, wording), the rest kept as saved."""
    try:
        print(f"meet-your-code: {choose(cwd, asked)}")
    except Refused as exc:
        return _fail(str(exc))
    return 0


def choose(cwd, asked):
    """Turn lessons on with the fields `asked` (insist.resolve fills the rest) and say what is now on; Refused says why
    not. The CLI and the local page's settings both come here, so a choice means the same from either."""
    if hook_path(cwd) is None:
        raise Refused("lessons on runs inside a git repository.")
    saved = settings(cwd)
    try:
        values = insist.resolve({k: v for k, v in asked.items() if v is not None}, saved)
    except ValueError as exc:
        raise Refused(str(exc)) from None
    if values["trigger"] not in TRIGGERS or values["threshold"] not in worth.THRESHOLDS:
        raise Refused(f"trigger {values['trigger']!r} or threshold {values['threshold']!r} is not one this version has")
    return install(cwd, values)


def install(cwd, values):
    """Write our hook for the trigger (replacing an earlier one of ours, never one written by someone else), remove
    our hook for the other, then save every setting in .git; what is now on, or Refused."""
    trigger = values["trigger"]
    path = hook_path(cwd, TRIGGERS[trigger])
    git_dir = _common_dir(cwd)
    run = command()
    line = " ".join(shlex.quote(part) for part in run)
    if path.is_symlink() or path.exists() and MARKER not in path.read_text(errors="replace"):
        start = "ORIG_HEAD" if trigger == "merge" else "HEAD^"
        raise Refused(
            f"{path} already exists and was not written by Meet Your Code, so it was left alone.\n"
            "To have lessons too, add this line to it:\n"
            f'  {line} lessons open "$(git rev-parse --show-toplevel)" "$(git rev-parse {start})" "$(git rev-parse HEAD)" &'
        )
    insist.set_review(git_dir, values["review"])  # before any hook is written: if it fails, nothing has changed
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(HOOKS[trigger].format(marker=MARKER, check=_check(run, uv_cache_install(_uv())), command=line))
    path.chmod(0o755)
    problem = _hook_problem(cwd, path)
    if problem:  # the trigger in force stays until the new one works
        raise Refused(f"wrote {path}, but {problem}\nThen run `meet-your-code lessons on --trigger {trigger}` again to check.")
    for other, name in TRIGGERS.items():
        other_path = hook_path(cwd, name)
        if other != trigger and _ours(other_path):  # one trigger at a time, so a change is taught once
            other_path.unlink()  # governance: allow-delete DS001: removes only a hook carrying our marker, which lessons on wrote and can rewrite
    stopped = _stop_watcher(git_dir)
    _state(git_dir, "trigger").write_text(f"{trigger}\n")
    _state(git_dir, "threshold").write_text(f"{values['threshold']}\n")
    insist.save(git_dir, values)
    if values["insistence"] != "reminder":  # a reminder kept from before ends with the insistence that kept it
        insist.end_reminder(_git(cwd, "rev-parse", "--absolute-git-dir"))
    after = "each merge here (git pull included)" if trigger == "merge" else "each commit here"
    said = (f"lessons on, {describe(values)}. After {after}, a change worth teaching gets a lesson: "
            f"{_lower_first(insist.INSISTENCE[values['insistence']])}. Hook: {path}")
    if stopped:
        said += f"\nmeet-your-code: stopped the saved-edits watcher an older version started (process {stopped})."
    return said


def _lower_first(words):
    """`words` to follow a colon mid-sentence: only the first letter lowered, so "I" stays a capital."""
    return words[:1].lower() + words[1:]


def describe(values):
    """The settings in force, in one line: the preset they match, then each field."""
    preset = insist.preset_of(values)
    name = f"preset {insist.PRESETS[preset]['name']}" if preset else "a custom mix"
    return (f"trigger {values['trigger']}, threshold {values['threshold']}, insistence {values['insistence']}, "
            f"wording {values['wording']}, review {values['review']} ({name})")


def settings(cwd="."):
    """Every setting in force here, whether lessons are on (`on`), the preset they match (None: off, or a custom mix),
    the reminder waiting in this checkout, why git would not run the hook (`problem`, None when it would), the
    daily review's time (`daily`, "HH:MM" or None), which the page names (#9398), and why the schedule could not be
    read (`schedule_problem`, None when it could; the rest still comes back, so the page can still turn lessons off).
    The trigger is None while lessons are off."""
    git_dir = _common_dir(cwd)
    trigger = _saved_trigger(cwd, git_dir)
    on = trigger in TRIGGERS
    found = {"on": on, "trigger": trigger if on else None, "threshold": saved_threshold(git_dir), **insist.read(git_dir)}
    try:
        found["daily"], found["schedule_problem"] = schedule.settings(git_dir)["daily"], None
    except OSError as exc:
        found["daily"], found["schedule_problem"] = None, str(exc)
    found["preset"] = insist.preset_of(found) if on else None
    found["reminder"] = insist.waiting(_git(cwd, "rev-parse", "--absolute-git-dir"), git_dir)
    found["problem"] = _hook_problem(cwd, hook_path(cwd, TRIGGERS[trigger])) if on else None
    return found


def _saved_trigger(cwd, git_dir):
    """The trigger word saved for this repository; a hook written before triggers were saved is the merge trigger."""
    saved = _state(git_dir, "trigger")
    return saved.read_text().strip() if saved.exists() else "merge" if _ours(hook_path(cwd)) else None


def _hook_problem(cwd, path):
    """Why git would not run our hook at `path`, or None when it would."""
    if not _ours(path):
        return f"our hook is missing from {path}"
    if not os.access(path, os.X_OK):
        return f"{path} is not executable, so git does not run it"
    shared = _shared_hooks(cwd)
    runner = Path(shared or ".").expanduser() / path.name
    if shared and dispatch(path.name) not in (runner.read_text(errors="replace") if runner.is_file() else ""):
        missing = "" if runner.is_file() else f" ({runner} does not exist yet: make it a shell script with that line)"
        return (
            f"your git config sets core.hooksPath to {shared} for every repository, so git runs\n"
            f"{runner} instead of this hook, and lessons will not open until that hook also runs this one:\n"
            "  " + dispatch(path.name) + missing
        )
    if shared and not os.access(runner, os.X_OK):
        return f"git runs {runner} instead of this hook, and it is not executable, so git does not run it"
    return None


def turn_off(cwd="."):
    """`lessons off`: say what `stop` did, or why a hook was left (exit 1 then)."""
    try:
        said = stop(cwd)
    except Refused as exc:
        return _fail(str(exc))
    for line in said:
        print(f"meet-your-code: {line}")
    return 0


def stop(cwd="."):
    """Turn lessons off here: the scheduled review and snooze with their launchd agent (#9351), a watcher an older
    version started, the saved settings and our hooks. The CLI and the local page's Off (#9398) both come here, so
    Off means the same from either. The lines saying what was done; Refused, once the rest is done, naming a
    post-merge hook someone else wrote, which is left."""
    if hook_path(cwd) is None:
        raise Refused("lessons off runs inside a git repository.")
    git_dir = _common_dir(cwd)
    said = ["scheduled review and snooze removed."] if schedule.turn_off(cwd) else []
    watcher = _stop_watcher(git_dir)
    for name in ("trigger", "threshold"):
        _state(git_dir, name).unlink(missing_ok=True)  # governance: allow-delete DS001: our own saved settings, which lessons on writes
    insist.forget(git_dir, _git(cwd, "rev-parse", "--absolute-git-dir"))
    if watcher:
        said.append(f"stopped the saved-edits watcher an older version started (process {watcher}).")
    removed, foreign = [], []
    for name in TRIGGERS.values():
        hook = hook_path(cwd, name)
        if _ours(hook):
            hook.unlink()  # governance: allow-delete DS001: removes only a hook carrying our marker, which lessons on wrote and can rewrite
            removed.append(str(hook))
        elif name == "post-merge" and (hook.exists() or hook.is_symlink()):
            foreign.append(hook)  # someone else's post-commit is no business of ours; a post-merge was named before
    if foreign:
        raise Refused("\n".join([*said, f"{foreign[0]} was not written by Meet Your Code, so it was left alone."]))
    said.append(f"lessons off. Removed {', '.join(removed)}" if removed else
                "lessons off." if said else "lessons were already off.")
    return said


def status(cwd="."):
    """Say whether lessons are on here and with which settings (and preset), and any reminder waiting; exit 1 when git
    would not run the hook."""
    path = hook_path(cwd)
    if path is None:
        return _fail("lessons status runs inside a git repository.")
    git_dir = _common_dir(cwd)
    trigger = _saved_trigger(cwd, git_dir)
    if trigger in TRIGGERS:
        hook = hook_path(cwd, TRIGGERS[trigger])
        problem = _hook_problem(cwd, hook)
        if problem:
            return _fail(f"lessons on, trigger {trigger}, but {problem}\n"
                         f"Run `meet-your-code lessons on --trigger {trigger}` to check again.")
        found = settings(cwd)
        print(f"meet-your-code: lessons on, {describe(found)}. Hook: {hook}")
        waiting = found["reminder"]
        if waiting:
            print(f"meet-your-code: a reminder waits on the lesson {waiting['from'][:12]}..{waiting['to'][:12]} until "
                  "you open it or press Later in its tab.")
        return 0
    if trigger:  # "local", the saved-edits trigger an older version had (#9348), or a word we never wrote
        running = _watcher(git_dir)
        still = f" Its watcher still runs (process {running[0]}): `meet-your-code lessons off` stops it." if running else ""
        print(f"meet-your-code: lessons off. The saved trigger {trigger!r} is not one this version has (saved edits "
              f"no longer open lessons); run `meet-your-code lessons on --trigger commit` or `--trigger merge`.{still}")
        return 0
    print("meet-your-code: lessons off.")
    return 0


def saved_threshold(git_dir):
    """The threshold saved for this repository, or the default when none (or an unknown one) is saved."""
    saved = _state(git_dir, "threshold")
    word = saved.read_text().strip() if saved.exists() else ""
    return word if word in worth.THRESHOLDS else worth.DEFAULT


def _common_dir(cwd):
    """The repository's own .git folder, shared by its worktrees as the hooks are, so the trigger saved
    there is the one in force from any of them."""
    return Path(_git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"))


def _watcher(git_dir):
    """(pid, checkout) of a saved-edits watcher an older version (#9348) started and left running, or None.
    A running watcher holds a lock on its file, so a pid left by one that died is never taken for it."""
    lock = _state(git_dir, "watcher")
    if not lock.exists():
        return None
    with open(lock) as held:
        try:
            fcntl.flock(held, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:  # governance: allow-silent SF002: held means a watcher runs; its record is the answer
            pid, _, root = lock.read_text().partition("\n")
            return (int(pid), Path(root)) if pid.strip().isdigit() else None
        return None


def _stop_watcher(git_dir):
    """Stop the watcher an older version left running for this repository, if one runs; its pid, or None."""
    running = _watcher(git_dir)
    pid = running and running[0]
    if pid is not None:
        with contextlib.suppress(ProcessLookupError):  # it stopped by itself: nothing to stop
            os.kill(pid, signal.SIGTERM)
        _wait(lambda: _watcher(git_dir) is None, f"the old watcher (process {pid}) did not stop", 10)
    return pid


def check_and_open(root, start, end):
    """What the hooks run: open the lesson on start..end when the parser finds it worth teaching at this
    repository's threshold; otherwise note it in quiet.jsonl for the day's review and open nothing."""
    try:
        level = saved_threshold(_common_dir(root))
        verdict = worth.classify(root, start, end)
    except (PlanError, OSError, TypeError) as exc:  # unsure is taught: a missed lesson is worse than one extra tab
        print(f"meet-your-code: could not tell whether this change is worth teaching ({exc}); opening it", flush=True)
        return _open_or_hold(root, start, end)
    if worth.teaches(verdict, level):
        return _open_or_hold(root, start, end, verdict)
    noted = worth.note_quiet(root, start, end, verdict, level)
    why = "; ".join(why for _, why in verdict["reasons"][:3]) or "no files changed"
    print(f"meet-your-code: no lesson at threshold {level}: {why}. Noted in {noted}", flush=True)
    return 0


def _open_or_hold(root, start, end, verdict=None):
    """Open the lesson, or hold it while a snooze runs (#9351) for the one session at the snooze's end; neither when
    a newer lesson or a scheduled session already covers it."""
    try:
        guard, guarded = schedule.locked(root), True
    except (OSError, ValueError) as exc:  # a lesson opened during a snooze is better than one lost
        print(f"meet-your-code: could not read the snooze ({exc}); opening the lesson", flush=True)
        guard, guarded = contextlib.nullcontext(), False
    with guard:  # a scheduled session opening now finishes first, and is then seen to cover this lesson
        if _superseded(root, end):
            print(f"meet-your-code: a newer lesson is already open; {end[:12]} is inside it", flush=True)
            return 0
        try:
            held = guarded and schedule.hold(root, start, end, lock=False)
        except (OSError, ValueError) as exc:
            print(f"meet-your-code: could not read the snooze ({exc}); opening the lesson", flush=True)
            held = False
        if held:
            print(f"meet-your-code: snoozed; {end[:12]} is held for the session at the snooze's end", flush=True)
            return 0
        return open_lesson(root, start, end, verdict=verdict)


def _superseded(root, end):
    """Whether the newest lesson recorded for this checkout already covers `end`: two quick commits are judged in the
    background, and the earlier one finishing last must not replace the later one's lesson; nor may a commit's lesson
    replace a scheduled session (#9351) that reaches it, which covers more."""
    try:
        git_dir = _git(root, "rev-parse", "--absolute-git-dir")
        _, latest, *review = latest_file(git_dir).read_text().split()
    except (OSError, ValueError, TypeError):  # governance: allow-silent SF002: no readable record means no newer lesson
        return False
    if latest == end:
        return bool(review)
    return _git(root, "merge-base", "--is-ancestor", end, latest) is not None


def lesson_url(port, start, end, review=None):
    """The overview address carrying the merge range, and for a scheduled session (#9351) which one; only full
    commit ids are accepted."""
    for sha in (start, end):
        if not SHA.fullmatch(sha):
            raise ValueError(f"not a commit id: {sha!r}")
    if review not in (None, *REVIEWS):
        raise ValueError(f"not a scheduled session: {review!r}")
    query = {"from": start, "to": end, **({"review": review} if review else {})}
    return f"http://127.0.0.1:{port}/?{urlencode(query)}"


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


def _watching(git_dir):
    """The port of the server an open tab of this checkout asked in the last WATCHED seconds (its /latest.json writes
    it, #9369), or None: no tab open, or one served by a version that does not say."""
    polled = polled_file(git_dir)
    try:
        if time.time() - polled.stat().st_mtime >= WATCHED:
            return None
        return int(polled.read_text().split()[0])
    except (OSError, ValueError, IndexError):  # governance: allow-silent SF002: no port named means no tab to reuse; a lesson server is started as before
        return None


def _redraw(port, git_dir, wait=60):
    """Ask the server on `port` to draw this checkout again from its new commit (#9369); whether it did. The tab open
    on it then shows the lesson with the change in its chart, so no second server or tab is needed."""
    asked = Request(f"http://127.0.0.1:{port}/redraw", data=json.dumps({"git_dir": git_dir}).encode(),
                    headers={"Content-Type": "application/json"})
    try:
        with urlopen(asked, timeout=wait) as answer:
            return answer.status == 200
    except (OSError, http.client.HTTPException) as exc:  # governance: allow-silent SF002: said in the log; gone, another program or an older version means a lesson server starts as before
        if isinstance(exc, HTTPError):
            exc.close()
        print(f"meet-your-code: the open tab's server on port {port} could not draw the change ({exc}); "
              "starting a lesson server", flush=True)
        return False


def _port_in(git_dir):
    """The port the server record for this checkout names, or None without a readable one."""
    try:
        return int((Path(git_dir) / "meet-your-code-lessons.server").read_text().split()[0])
    except (OSError, ValueError, IndexError):  # governance: allow-silent SF002: no record means no earlier server, so no tab can be asking it
        return None


def _record_latest(git_dir, start, end, review=None):
    """Record start..end (and which scheduled session it is, if one) as the checkout's newest lesson, whole or not
    at all, for an open tab to pick up. Each hook writes its own temporary file, so two never rename each other's."""
    path = latest_file(git_dir)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_text(" ".join([start, end, *([review] if review else [])]) + "\n")
    os.replace(part, path)


def open_lesson(root, start, end, opener=_open_browser, verdict=None, review=None):
    """Serve `root`'s overview on its port and show it on the merge range start..end (a scheduled session's, for
    `review`, #9351). A lesson tab already open for this checkout picks the range up by itself, so the browser is
    asked only when none is (#9347), and never at insistence quiet (#9356), where a lesson no tab shows goes in
    quiet.jsonl for the day's review with the parser's `verdict`; a scheduled session is the review itself, so it
    opens at any insistence. At insistence reminder the lesson also keeps a reminder until it is opened or snoozed.
    The range is recorded once the server answers with the overview as it is after the merge, so the tab redraws
    from that."""
    try:
        lesson_url(0, start, end, review)  # only full commit ids, checked before anything starts
        root = Path(root)
        git_dir = _git(root, "rev-parse", "--absolute-git-dir")
        if git_dir is None:
            raise OSError(f"{root} is not a git repository")
        settings_dir = _common_dir(root)
        insistence = insist.read(settings_dir)["insistence"]
        before = _port_in(git_dir)
        # A tab already open on this checkout (a lesson's, or the one `meet-your-code <repo>` serves) has its own
        # server draw the new commit (#9369); only without one is a lesson server (re)started.
        watching = _watching(git_dir)
        port = watching if watching is not None and _redraw(watching, git_dir) else _server_port(root)
        url = lesson_url(port, start, end, review)
        if insistence == "reminder":  # before the range, so a tab that picks the range up finds its reminder too
            insist.remind(git_dir, start, end, review)
        _record_latest(git_dir, start, end, review)
        # Asked after the redraw or restart, so a tab closed meanwhile counts as closed; an open tab still asks the old
        # port, so a server that had to move to another one needs a new tab.
        if port in (before, watching) and _watched(git_dir):
            print(f"meet-your-code: the open lesson tab shows {url} by itself", flush=True)
        elif insistence == "quiet" and review is None:
            verdict = verdict or {"weight": "", "reasons": []}
            waits = {**verdict, "reasons": [("", insist.QUIETED), *verdict["reasons"]]}
            noted = worth.note_quiet(root, start, end, waits, saved_threshold(settings_dir))
            print(f"meet-your-code: lessons are quiet here, so no tab opens; the lesson waits at {url} and in {noted}",
                  flush=True)
        else:
            opener(url)
    except (OSError, ValueError) as exc:
        return _fail(str(exc))
    return 0


def _fail(message):
    print(f"meet-your-code: {message}", file=sys.stderr)
    return 1


def main(argv):
    """`meet-your-code lessons on|off|status` in a git repository; `open` is what the hooks run."""
    parser = argparse.ArgumentParser(
        "meet-your-code lessons",
        description="Open a lesson on the changes in this git repository after every merge or commit worth teaching.",
    )
    actions = parser.add_subparsers(dest="action", required=True)
    on = actions.add_parser(
        "on", help="turn lessons on in this repository; a setting not given keeps its saved value, else the preset's",
    )
    on.add_argument(
        "--preset", choices=tuple(insist.PRESETS),
        help="one choice that sets everything: " + "; ".join(
            f"{key} ({', '.join(p[f] for f in insist.FIELDS)})" for key, p in insist.PRESETS.items()
        ) + f". {insist.DEFAULT_PRESET} is the default",
    )
    on.add_argument(
        "--trigger", choices=tuple(TRIGGERS),
        help="merge (default): after a merge reaches this checkout (git pull included), by a post-merge hook; "
        "commit: after each commit here, by a post-commit hook",
    )
    on.add_argument(
        "--insistence", choices=tuple(insist.INSISTENCE),
        help="quiet: only mark an open lesson tab (title count and favicon dot), never open one; background (default): "
        "also open a tab in the background; reminder: also keep a reminder in the tab until the lesson is opened or "
        "snoozed",
    )
    on.add_argument(
        "--wording", choices=tuple(insist.WORDINGS),
        help="what the reminder says: " + "; ".join(f"{k}: {v!r}" for k, v in insist.WORDINGS.items()),
    )
    on.add_argument(
        "--threshold", choices=worth.THRESHOLDS,
        help="which changes open a lesson: big (a new part, page, route or command, or login, secrets or user input), "
        "behaviour (default: also a new function, changed calls between parts, a new package or service, a new failure "
        "path), everything (any change to code the chart draws); tests, docs and config never do",
    )
    actions.add_parser("off", help="remove the hook, if Meet Your Code wrote it, and any scheduled review or snooze")
    actions.add_parser("status", help="say whether lessons are on here, with which settings, any reminder waiting, and the schedule")
    review = actions.add_parser(
        "review", help="a review of everything since the last one, at a set time: daily 18:00 | weekly fri 17:00 | "
        "daily off | weekly off | off",
        description="At the time, one lesson opens in the background on everything changed since the last review: "
        "the commits, the small changes no lesson was opened for, the parts not yet taught, then a question. Nothing "
        "opens when nothing changed. Daily and weekly can both be on, with the commit or merge trigger or without it. "
        "macOS only (a launchd agent in ~/Library/LaunchAgents, removed by `review off`); a time missed while the Mac "
        "slept is caught up once when it wakes.",
    )
    review.add_argument("when", nargs="+", metavar="WHEN")
    snooze = actions.add_parser(
        "snooze", help="hold every lesson for a while, then open one session on all of them: 5h | 90m | 1h30m | off",
        description="I'm building for the next few hours, teach me then. `off` ends the snooze now and opens what it held.",
    )
    snooze.add_argument("length", metavar="LENGTH")
    shown = actions.add_parser("open", help="what the hooks run: open the range FROM..TO of ROOT if worth teaching")
    for name in ("root", "start", "end"):
        shown.add_argument(name)
    ticked = actions.add_parser("tick", help="what the launchd agent runs: open a review or snooze session now due")
    ticked.add_argument("root")
    args = parser.parse_args(argv)
    try:
        if args.action == "on":
            return turn_on(preset=args.preset, trigger=args.trigger, threshold=args.threshold,
                           insistence=args.insistence, wording=args.wording)
        if args.action == "off":
            return turn_off()
        if args.action == "status":
            code = status()
            if hook_path() is not None:
                for line in filter(None, schedule.describe().values()):
                    print(line)
            return code
        if args.action == "review":
            return _review(args.when)
        if args.action == "snooze":
            length = None if args.length == "off" else schedule.parse_duration(args.length)
            schedule.set_snooze(".", length)
            print(schedule.describe()["snooze"] or "meet-your-code: not snoozed.")
            return 0
        if args.action == "tick":
            return schedule.tick(args.root)
    except (OSError, ValueError) as exc:
        return _fail(str(exc))
    return check_and_open(args.root, args.start, args.end)


def _review(words):
    """`lessons review daily HH:MM | weekly DAY HH:MM | daily off | weekly off | off`."""
    if words == ["off"]:
        for which in schedule.REVIEWS:
            schedule.set_review(".", which)
    elif len(words) == 2 and words[0] in schedule.REVIEWS and words[1] == "off":
        schedule.set_review(".", words[0])
    elif len(words) == 2 and words[0] == "daily":
        schedule.set_review(".", "daily", time=words[1])
    elif len(words) == 3 and words[0] == "weekly":
        schedule.set_review(".", "weekly", day=words[1], time=words[2])
    else:
        raise ValueError(f"lessons review {' '.join(words)}: use daily 18:00, weekly fri 17:00, daily off, weekly off or off")
    print(schedule.describe()["review"] or "meet-your-code: no scheduled review.")
    return 0
