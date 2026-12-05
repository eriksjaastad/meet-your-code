"""Scheduled teaching (#9351, D-037): a daily and a weekly review, and "I'm building for N hours, teach me then".

A review covers everything since the last one: the commits, the quiet changes (quiet.jsonl, as counts), the parts
not yet taught, then the question. A snooze holds every lesson the commit or merge hook would open, and at its end
opens one session over all of them. At a review's time the session opens in the background like any lesson
(lessons.open_lesson); nothing opens when nothing changed.

The clock is launchd, macOS's own scheduler: `review`/`snooze` write one user agent per repository into
~/Library/LaunchAgents (and remove it when nothing is scheduled), with a calendar entry for each time, so no
program of ours stays running. launchd runs a job missed while the Mac slept once on wake, and RunAtLoad runs it
at login after a shutdown. Each run (`lessons tick`) works out from the saved last review whether one is due, so a
catch-up and a calendar run never open two sessions. The settings are plain functions here so presets (#9356)
can set them too.
"""

import contextlib
import fcntl
import hashlib
import json
import os
import plistlib
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from meet_your_code import changes, learning, lessons, worth

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_FULL = dict(zip(DAYS, ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"), strict=True))
REVIEWS = ("daily", "weekly")
DAILY = "18:00"  # the daily review's time when a preset turns it on (insist.set_review)
_TIME = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")
_DURATION = re.compile(r"(?:(\d+)h)?(?:(\d+)m)?")
# Quiet changes by what worth.py said of them, as the review names them: "3 small text edits".
_QUIET_WORDS = {
    "wording only": ("small text edit", "small text edits"),
    "comments or formatting only": ("comment or formatting edit", "comment or formatting edits"),
    "renamed": ("rename", "renames"),
    "changed code inside existing functions": ("small change inside a function", "small changes inside functions"),
    "removed": ("removal", "removals"),
    "moved": ("moved file", "moved files"),
    "tests only": ("test change", "test changes"),
    "docs or wording": ("doc edit", "doc edits"),
    "styles": ("style edit", "style edits"),
    "lock file": ("lock file update", "lock file updates"),
    "page wording or markup": ("page text edit", "page text edits"),
    "config": ("config change", "config changes"),
    "config or other files": ("config change", "config changes"),
    "config with no new package or command": ("config change", "config changes"),
    "snoozed": ("lesson put off with Later", "lessons put off with Later"),  # insist.SNOOZED
    "waiting": ("lesson no tab showed", "lessons no tab showed"),  # insist.QUIETED: worth teaching, at insistence quiet
}
_OTHER = ("other change", "other changes")  # what a higher threshold kept quiet: a new function under "big", say


def now():
    """This computer's time, with its offset, so saved times compare across a time zone change."""
    return datetime.now().astimezone()


def parse_time(text):
    """(hour, minute) from "HH:MM" on a 24-hour clock."""
    match = _TIME.fullmatch(text)
    if not match:
        raise ValueError(f"not a time: {text!r} (use HH:MM, 24-hour, like 18:00)")
    return int(match[1]), int(match[2])


def parse_duration(text):
    """A timedelta from "5h", "90m" or "1h30m"."""
    match = _DURATION.fullmatch(text)
    if not text or not match or not any(match.groups()):
        raise ValueError(f"not a length of time: {text!r} (use 5h, 90m or 1h30m)")
    return timedelta(hours=int(match[1] or 0), minutes=int(match[2] or 0))


def _day(text):
    """"fri" from "fri" or "friday"."""
    day = text.lower()
    if day[:3] not in DAYS or day not in (day[:3], _FULL[day[:3]]):
        raise ValueError(f"not a day of the week: {text!r} (use mon, tue, wed, thu, fri, sat or sun)")
    return day[:3]


def _git_dir(cwd):
    found = lessons._git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if found is None:
        raise ValueError("scheduled lessons are set inside a git repository")
    return Path(found)


def _file(git_dir):
    return lessons._state(git_dir, "schedule")


def settings(cwd="."):
    """This repository's schedule: {"root", "daily": "HH:MM"|None, "weekly": "day HH:MM"|None, "last": {"at",
    "commit"}|None, "snooze": {"until", "held": [[from, to], ...]}|None}."""
    return _read(_git_dir(cwd))


def _read(git_dir):
    blank = {"root": None, "daily": None, "weekly": None, "last": None, "snooze": None}
    try:
        saved = json.loads(_file(git_dir).read_text())
    except FileNotFoundError:  # governance: allow-silent SF002: no file means nothing was ever scheduled here
        return blank
    except ValueError as exc:
        raise OSError(f"{_file(git_dir)} is not readable JSON ({exc}); `meet-your-code lessons off` clears it") from None
    return {**blank, **saved} if isinstance(saved, dict) else blank


def _write(git_dir, state):
    """Save the schedule whole or not at all."""
    path = _file(git_dir)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_text(json.dumps(state) + "\n")
    os.replace(part, path)


@contextlib.contextmanager
def _locked(git_dir):
    """Hold this repository's schedule lock: a hook holding a lesson and a run releasing them never cross."""
    with open(lessons._state(git_dir, "schedule.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _head(root):
    """HEAD's commit, or before the first commit one of no files, made the same way each time (as the commit hook
    does), so a review set in a new repository covers its first commit."""
    found = lessons._git(root, "rev-parse", "-q", "--verify", "HEAD^{commit}")
    if found is not None:
        return found
    tree = lessons._git(root, "hash-object", "-t", "tree", "-w", "/dev/null")
    who = {f"GIT_{role}_{part}": value for role in ("AUTHOR", "COMMITTER")
           for part, value in (("NAME", "Meet Your Code"), ("EMAIL", "lessons@meet-your-code.invalid"), ("DATE", "@0 +0000"))}
    try:
        made = subprocess.run(["git", "commit-tree", "--no-gpg-sign", tree or "", "-m", "Nothing yet"], cwd=root,
                              env={**os.environ, **who}, capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        raise OSError("git commit-tree did not answer in 20 s") from None
    if tree is None or made.returncode != 0:
        raise OSError(f"git could not make a starting commit in {root}: {made.stderr.strip()}")
    return made.stdout.strip()


def _root(cwd):
    """The repository's main checkout, where scheduled sessions open: it outlives the worktrees beside it, so the agent
    still finds it after a feature worktree is removed."""
    said = lessons._git(cwd, "worktree", "list", "--porcelain")
    first = (said or "").partition("\n")[0]
    if not first.startswith("worktree "):
        raise ValueError("scheduled lessons are set inside a git repository")
    return first.removeprefix("worktree ")


def set_review(cwd, which, day=None, time=None, at=None):
    """Turn the daily or weekly review on at `time` ("HH:MM"; weekly also `day`), or off with time None. The first
    review covers what changed since it was turned on, so turning it on never opens one at once."""
    if which not in REVIEWS:
        raise ValueError(f"no {which!r} review: daily or weekly")
    if time is not None:
        hour, minute = parse_time(time)
        time = f"{hour:02d}:{minute:02d}"
        if which == "weekly":
            time = f"{_day(day or '')} {time}"
    git_dir = _git_dir(cwd)
    root = _root(cwd)
    with _locked(git_dir):
        state = _read(git_dir)
        was_on = state["daily"] or state["weekly"]
        state[which] = time
        if time is not None:
            state["root"] = root or state["root"]
            if state["last"] is None or not was_on:
                state["last"] = {"at": (at or now()).isoformat(timespec="seconds"), "commit": _head(root)}
        _apply(git_dir, state)
    return state


def set_snooze(cwd, length, at=None, opener=None):
    """Hold every lesson for `length` (a timedelta), then open one session on them. None ends a snooze now: what it
    held opens at once, by the same run launchd starts at the time, and the agent is then written without it."""
    git_dir = _git_dir(cwd)
    root = _root(cwd)
    when = at or now()
    with _locked(git_dir):
        state = _read(git_dir)
        if length is None:
            if not state["snooze"]:
                return state
            state["snooze"]["until"] = when.isoformat(timespec="seconds")
            _write(git_dir, state)
        else:
            # On the minute launchd's calendar fires at, never before, so the run at that minute finds it ended.
            until = (when + length).replace(second=0, microsecond=0)
            until += timedelta(minutes=1) if until < when + length else timedelta()
            earlier = state["snooze"] or {}
            running = earlier and datetime.fromisoformat(earlier["until"]) > when
            # Where the session starts: HEAD now (or where a snooze still running began), whatever order the hooks
            # of the commits after it finish in. An ended one's start was delivered already.
            start = earlier.get("start") if running and earlier.get("start") else _head(root)
            state["snooze"] = {"until": until.isoformat(timespec="seconds"), "start": start, "held": earlier.get("held", [])}
            state["root"] = root or state["root"]
            _apply(git_dir, state)
            return state
    code = tick(root, when, opener)
    with _locked(git_dir):
        state = _read(git_dir)
        _apply(git_dir, state)
    if code != 0:
        raise OSError("what the snooze held could not be opened; it opens at the next scheduled run")
    return state


def turn_off(cwd="."):
    """Remove the schedule and its launchd agent (`lessons off`); held lessons are dropped. True when one was set."""
    git_dir = _git_dir(cwd)
    with _locked(git_dir):
        had = _file(git_dir).exists()
        _agent(git_dir, None)
        _file(git_dir).unlink(missing_ok=True)  # governance: allow-delete DS001: our own saved schedule, which review/snooze write
    return had


def _apply(git_dir, state):
    """Save `state` and make the launchd agent match it (written, or removed when nothing is scheduled)."""
    _agent(git_dir, state if _times(state) else None)
    _write(git_dir, state)


def _times(state):
    """launchd calendar entries for every time in `state` (Weekday 0 is Sunday)."""
    entries = []
    if state.get("daily"):
        hour, minute = parse_time(state["daily"])
        entries.append({"Hour": hour, "Minute": minute})
    if state.get("weekly"):
        day, time = state["weekly"].split()
        hour, minute = parse_time(time)
        entries.append({"Weekday": (DAYS.index(day) + 1) % 7, "Hour": hour, "Minute": minute})
    if state.get("snooze"):
        until = datetime.fromisoformat(state["snooze"]["until"]).astimezone()
        entries.append({"Month": until.month, "Day": until.day, "Hour": until.hour, "Minute": until.minute})
    return entries


def agents_dir():
    """Where launchd looks for this user's agents, or MEET_YOUR_CODE_AGENTS (tests and checks: the agent file is
    written there and launchd is never asked, as MEET_YOUR_CODE_OPEN=print opens no browser)."""
    return Path(os.environ.get("MEET_YOUR_CODE_AGENTS") or Path.home() / "Library" / "LaunchAgents")


def label(git_dir):
    """The agent's launchd name, one per repository."""
    return "com.meetyourcode.lessons." + hashlib.sha256(str(git_dir).encode()).hexdigest()[:12]


def _launchctl(*args):
    """Run launchctl; (exit code, what it said)."""
    try:
        done = subprocess.run(["launchctl", *args], capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        raise OSError(f"launchctl {args[0]} did not answer in 20 s") from None
    return done.returncode, (done.stderr or done.stdout).strip()


def _agent(git_dir, state):
    """Write and load this repository's agent for `state`, or unload and remove it for None. Never called from a
    run of the agent itself: unloading a job stops it."""
    name = label(git_dir)
    plist = agents_dir() / f"{name}.plist"
    written_only = bool(os.environ.get("MEET_YOUR_CODE_AGENTS"))
    launchd = sys.platform == "darwin" and not written_only
    if state is not None and sys.platform != "darwin" and not written_only:
        raise OSError("scheduled lessons use launchd, which only macOS has")
    service = f"gui/{os.getuid()}/{name}"
    if launchd and _launchctl("print", service)[0] == 0:
        code, said = _launchctl("bootout", service)
        if code != 0:
            raise OSError(f"launchctl could not unload {name}: {said}")
    if state is None:
        plist.unlink(missing_ok=True)  # governance: allow-delete DS001: the agent file review/snooze wrote, named by this repository
        return
    plist.parent.mkdir(parents=True, exist_ok=True)
    path = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    if os.environ.get("MEET_YOUR_CODE_HOME"):  # the learning records this run should read, as the hooks do
        path["MEET_YOUR_CODE_HOME"] = os.environ["MEET_YOUR_CODE_HOME"]
    log = str(lessons._state(git_dir, "schedule.log"))
    with open(plist, "wb") as out:
        plistlib.dump({
            "Label": name,
            "ProgramArguments": [*lessons.command(), "lessons", "tick", state["root"]],
            "StartCalendarInterval": _times(state),
            "RunAtLoad": True,  # catches up at login on a time missed while the Mac was off
            "StartInterval": 1800,  # and tries again every half hour after a run that failed or had to wait
            "EnvironmentVariables": path,
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }, out)
    code, said = _launchctl("bootstrap", f"gui/{os.getuid()}", str(plist)) if launchd else (0, "")
    if code != 0:
        raise OSError(f"launchctl could not load {plist}: {said}")


def locked(root):
    """The schedule lock of `root`'s repository. A hook checks whether a scheduled session covers its lesson, and
    opens or holds it, inside it; `tick` opens a session inside it: so neither replaces the other's lesson.
    The lock file is opened here, not at `with`, so a caller's fallback sees an OSError from it."""
    return _holding(open(lessons._state(_git_dir(root), "schedule.lock"), "w"))


@contextlib.contextmanager
def _holding(lock):
    with lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def hold(root, start, end, lock=True):
    """While a snooze runs, hold the lesson start..end for its end instead of opening it; whether it was held.
    `lock=False` when the caller already holds `locked(root)`."""
    git_dir = _git_dir(root)
    with _locked(git_dir) if lock else contextlib.nullcontext():
        state = _read(git_dir)
        snooze = state["snooze"]
        if not snooze or datetime.fromisoformat(snooze["until"]) <= now():
            return False
        snooze["held"].append([start, end])
        _write(git_dir, state)
    return True


def _moment(when, hour, minute, day=None):
    """The latest time at or before `when` that is hour:minute (on `day`, for a weekly review)."""
    local = when.replace(tzinfo=None)
    moment = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    back = 1 if day is None else 7
    if day is not None:
        moment -= timedelta(days=(moment.weekday() - DAYS.index(day)) % 7)
    if moment > local:
        moment -= timedelta(days=back)
    return moment.astimezone()


def due(state, when):
    """Which review is due at `when`: "weekly" or "daily" (weekly first when both), or None. A review is due when its
    latest time passed after the last review, so however many times were missed asleep, one review covers them."""
    last = state.get("last")
    if not last:
        return None
    since = datetime.fromisoformat(last["at"])
    if state.get("weekly"):
        day, time = state["weekly"].split()
        if _moment(when, *parse_time(time), day) > since:
            return "weekly"
    if state.get("daily") and _moment(when, *parse_time(state["daily"])) > since:
        return "daily"
    return None


def _uncommitted_code(root):
    """The code files with uncommitted edits (or new and not yet added), by the status the overview's own snapshot
    reads: a lesson drawn now could not show what the commits changed (changes.py says "uncommitted"), so a
    scheduled session waits for them to be committed."""
    return [path for path in changes.snapshot(root)["dirty"] if worth.kind(path) in ("python", "javascript", "page", "manifest")]


def _ancestor(root, commit, of):
    return lessons._git(root, "merge-base", "--is-ancestor", commit, of) is not None


def tick(root, when=None, opener=None):
    """What launchd runs at each time, at login and every half hour: end a snooze that is over and open what it held,
    and open the review that is due, in one session; open nothing when nothing changed. Saved only once the session
    opened, under the lock, so a second run finds nothing left to do, and a failed or waiting one is tried again at
    the next run. With uncommitted code edits it waits, since the lesson could not show the commits' parts then.
    The session starts at the oldest of the last review, the snooze's start and every held lesson's start, so a hook
    still running when the snooze began, or one that finished out of order, is inside it. A lesson held on commits
    this checkout's branch does not hold stays held until they reach it."""
    when = when or now()
    git_dir = _git_dir(root)
    with _locked(git_dir):
        state = _read(git_dir)
        snooze = state["snooze"]
        if snooze and datetime.fromisoformat(snooze["until"]) > when:
            print(f"meet-your-code: snoozed until {snooze['until']}; reviews and lessons wait", flush=True)
            return 0
        review = due(state, when)
        held = (snooze or {}).get("held", [])
        if not review and not held:
            if snooze:
                print("meet-your-code: the snooze ended with no lesson held; nothing opens", flush=True)
                state["snooze"] = None
                _write(git_dir, state)
            return 0
        head = _head(root)
        covered = [pair for pair in held if _ancestor(root, pair[1], head)]
        apart = [pair for pair in held if pair not in covered]
        if apart:
            print(f"meet-your-code: {len(apart)} held lesson(s) are on commits not in {root}'s current branch "
                  f"({', '.join(end[:12] for _, end in apart)}); they stay held until those commits reach it", flush=True)
        starts = [pair[0] for pair in covered]
        if covered and snooze.get("start"):
            starts.append(snooze["start"])
        if review:
            last = state["last"]["commit"]
            if lessons._git(root, "cat-file", "-e", f"{last}^{{commit}}") is None:
                # The last review's commit is gone (rewritten history): start from the newest one before it.
                last = lessons._git(root, "rev-list", "-1", f"--before={state['last']['at']}", "HEAD") or last
            starts.append(last)
        if not starts:
            return 0  # only lessons held on another branch: nothing to open here yet
        review = review or "snooze"
        start = lessons._git(root, "merge-base", "--octopus", *starts) if len(starts) > 1 else starts[0]
        if start is None:  # no shared history, as with the starting commit of a review set before the first commit
            dated = [(lessons._git(root, "log", "-1", "--format=%ct", s), s) for s in starts]
            if any(date is None for date, _ in dated):
                raise OSError(f"git could not read the session's starts {', '.join(s[:12] for s in starts)}")
            start = min(dated, key=lambda pair: int(pair[0]))[1]  # the oldest
        if start != head:
            waiting = _uncommitted_code(root)
            if waiting:
                print(f"meet-your-code: uncommitted edits to {', '.join(waiting[:3])}; the {review} lesson opens at the "
                      "next run after they are committed", flush=True)
                return 0
            code = (opener or lessons.open_lesson)(root, start, head, review=review)
            if code != 0:
                return code
        else:
            print(f"meet-your-code: nothing changed since {start[:12]}; no {review} lesson", flush=True)
        if review in REVIEWS:
            state["last"] = {"at": when.isoformat(timespec="seconds"), "commit": head}
        state["snooze"] = {**snooze, "held": apart} if apart else None
        _write(git_dir, state)
    return 0


def quiet_counts(root, start, end):
    """The quiet changes (quiet.jsonl) made in start..end in this repository, as [{"what", "count"}], most first."""
    inside = lessons._git(root, "rev-list", f"{start}..{end}")
    if inside is None:
        raise OSError(f"git could not list the commits in {start[:12]}..{end[:12]}")
    commits = set(inside.split())
    repo = str(Path(root).resolve())
    counts = Counter()
    try:
        text = (learning.home() / worth.QUIET).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:  # governance: allow-silent SF002: no file means no change was ever quiet
        return []
    for line in text.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:  # governance: allow-silent SF002: a broken line is no quiet change to count
            continue
        if not isinstance(entry, dict) or entry.get("repo") != repo or entry.get("to") not in commits:
            continue
        for reason in entry.get("reasons") or []:
            word = str(reason).split(" ", 1)[0]
            head = word if word in ("renamed", "removed", "moved") else str(reason).split(":", 1)[0]
            counts[_QUIET_WORDS.get(head, _OTHER)] += 1
    return [{"what": f"{n} {one if n == 1 else many}", "count": n} for (one, many), n in counts.most_common()]


def describe(cwd="."):
    """What is scheduled here, as lines for `lessons status`: {"review": line or None, "snooze": line or None}."""
    state = settings(cwd)
    found = {"review": None, "snooze": None}
    reviews = [f"daily at {state['daily']}"] if state["daily"] else []
    if state["weekly"]:
        day, time = state["weekly"].split()
        reviews.append(f"weekly on {day} at {time}")
    if reviews:
        since = (state["last"] or {}).get("at", "?")
        found["review"] = f"meet-your-code: review {', '.join(reviews)}; the next covers changes since {since}."
    snooze = state["snooze"]
    held = len((snooze or {}).get("held", []))
    if snooze and datetime.fromisoformat(snooze["until"]) > now():
        found["snooze"] = f"meet-your-code: snoozed until {snooze['until']}, {held} lesson{'' if held == 1 else 's'} held."
    elif held:
        found["snooze"] = f"meet-your-code: {held} lesson{'' if held == 1 else 's'} held from a snooze wait for their commits to reach this branch."
    return found
