"""What has been taught (#9349): so a new lesson teaches only what is new.

One line per lesson shown that taught something: when, which repository, the lesson's two commits (`to` is the
commit its parts were taught at), the ids of the parts it taught, as
the lessons name them ("component:python:alpha", "shared:javascript:h.js"), and per part a hash of what it was
made of (its files and function ids), so a name that now means other code is not taken as taught. Never code or text. It lives beside
the learning log, in `learning.home()`, as `taught.jsonl`, so it outlasts the server. Lines are dated and in the
order the lessons were shown, for the end-of-day review (#9351) and "from where I left off" (#9352). A lesson
asked for on the page (#9352) notes the one part it showed, with the commit the page shows as both `from` and `to`.

A part a lesson changed counts as taught when it was last taught made of the same files and functions, at a commit
from which none of those files changed by the lesson's end; then the page marks it taught instead of teaching it
again. A part that gained, lost or swapped a file or function (a command pointed at another function, a name
another component took over) is taught again, and so is one taught at a commit git no longer has (one a rebase
dropped and gc removed).
"""

import fcntl
import hashlib
import json
import os
import threading
from datetime import datetime
from pathlib import Path

from meet_your_code import changes, learning

NAME = "taught.jsonl"
_LOCK = threading.Lock()  # with a lock on the file itself, as the learning log's check-then-append does


def path():
    """Where the record lives: beside the learning log."""
    return learning.home() / NAME


def part_id(part):
    """A changed part's id, the one its lesson has."""
    return f"{part['kind']}:{part['language']}:{part['name']}"


def shape(part):
    """A short hash of what a part is made of: its files and function ids (file, name and line), never their code."""
    raw = json.dumps([sorted(part["files"]), sorted(part["members"])])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def lines(root):
    """Repository `root`'s records, oldest first. A line that is not one (another program broke it) is passed over."""
    try:
        text = path().read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:  # governance: allow-silent SF002: no record yet means nothing was taught yet
        return []
    found = []
    for line in text.split("\n"):
        try:
            entry = json.loads(line) if line.strip() else None
        except (ValueError, RecursionError):  # governance: allow-silent SF002: a broken line is not a lesson
            entry = None
        if (
            isinstance(entry, dict)
            and entry.get("repo") == str(root)
            and all(isinstance(entry.get(k), str) and changes.SHA.fullmatch(entry[k]) for k in ("from", "to"))
            and isinstance(entry.get("parts"), list)
            and isinstance(entry.get("shapes"), dict)
        ):
            found.append(entry)
    return found


def _changed_since(root, commit, end):
    """The paths that changed or went between `commit` and `end`, or None when git no longer has `commit`."""
    if changes._run(root, "cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
        return None
    changed, deleted = changes.changed_files(root, commit, end)
    return set(changed) | set(deleted)


def _last(root, skip=None):
    """Each part id's latest record line in repository `root`, leaving out the lesson `skip` (from, to, review): a
    scheduled session (#9351) on a commit lesson's range is a lesson of its own, which that one taught before."""
    last = {}
    for entry in lines(root):
        if (entry["from"], entry["to"], entry.get("review")) != skip:
            for pid in entry["parts"]:
                last[pid] = entry
    return last


def _status(snap, payload, ids, end, skip=None):
    """{id: {"at", "date"} or None} for the part `ids`: taught when last taught made of the same files and functions,
    at a commit from which none of its files changed by `end`."""
    last = _last(Path(snap["root"]).resolve(), skip)
    now = {part_id(p): p for p in changes.parts(payload)}
    since = {}  # one diff per commit taught at
    found = {}
    for pid in ids:
        found[pid] = None
        entry, current = last.get(pid), now.get(pid)
        if entry is None or current is None or entry["shapes"].get(pid) != shape(current):
            continue
        if entry["to"] not in since:
            since[entry["to"]] = _changed_since(snap["root"], entry["to"], end)
        changed = since[entry["to"]]
        if changed is not None and not current["files"] & changed:
            found[pid] = {"at": entry["to"], "date": entry.get("date")}
    return found


def mark(snap, payload, found, start, end, review=None):
    """Give each of `found`'s parts (a changes.changes answer for start..end) "taught": {"at", "date"} when it was
    last taught at a commit from which none of its files changed by `end`, else None. The lesson's own record is left
    out, so the same lesson reads the same each time it is shown."""
    status = _status(snap, payload, [part_id(p) for p in found["parts"]], end, skip=(start, end, review))
    for part in found["parts"]:
        part["taught"] = status[part_id(part)]
    return found


UNCOMMITTED = "this chart shows uncommitted edits, which no commit holds, so lessons are not noted: commit them, then reload"


def drawn_commit(snap, payload):
    """The commit holding the code the overview shows, for a lesson asked for on the page (#9352): HEAD. None in a
    repository with nothing committed, and None when the overview was drawn with uncommitted edits to code it charts:
    no commit holds that code (saved-edits commits went with #9355), so nothing is noted, as for a mismatched page."""
    if snap["dirty"] and changes._touches_chart(snap, payload):
        return None
    return snap["head"]


def progress(snap, payload):
    """{"at": commit, "parts": {id: {"at", "date"} or None}} for every part in the overview, against the code it shows
    (`at`, its drawn_commit; None with nothing committed): which are taught and unchanged since, so "from where I left
    off" starts at the first that is not (#9352). The page sends `at` back with each note, so a page drawn from other
    code than this server's is never noted as taught. Drawn with uncommitted edits, "error" says why nothing is noted."""
    ids = [part_id(p) for p in changes.parts(payload)]
    end = drawn_commit(snap, payload)
    if end is None and snap["head"]:
        return {"at": None, "parts": dict.fromkeys(ids), "error": UNCOMMITTED}
    return {"at": end, "parts": dict.fromkeys(ids) if end is None else _status(snap, payload, ids, end)}


def record(snap, payload, start, end, review=None):
    """Note the parts the lesson start..end teaches as new, as the page shows it; returns {"taught": [ids]}.
    Nothing is noted when the overview does not show the lesson's parts (a page from another commit), and a lesson
    already noted is not noted twice."""
    found = changes.changes(snap, payload, start, end)
    if found["drawn"] != "match":
        return {"taught": []}
    root = str(Path(snap["root"]).resolve())
    file = path()
    file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _LOCK:
        fd = os.open(file, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            earlier = next((e for e in lines(root) if (e["from"], e["to"], e.get("review")) == (start, end, review)), None)
            if earlier is not None:
                return {"taught": earlier["parts"]}
            new = [part_id(p) for p in mark(snap, payload, found, start, end, review)["parts"] if p["taught"] is None]
            shapes = {part_id(p): shape(p) for p in changes.parts(payload) if part_id(p) in new}
            if new:
                entry = {
                    "date": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "repo": root,
                    "from": start,
                    "to": end,
                    "parts": new,
                    "shapes": shapes,
                    **({"review": review} if review else {}),
                }
                learning._append(fd, file, entry)
        finally:
            os.close(fd)  # lets go of the file lock too
    return {"taught": new}


def note(snap, payload, pid, at):
    """Note one part's lesson as shown on the page (#9352), at the commit the overview shows; returns {"taught": [ids]}.
    Its line has that commit as both `from` and `to`. A part already taught and unchanged since is not noted again.
    `at` is the commit the page was drawn from (progress' `at`): a page left open from before this server's code (a
    new commit) showed other code, so nothing is noted and learning.Stale says why."""
    current = next((p for p in changes.parts(payload) if part_id(p) == pid), None)
    if current is None:
        raise changes.PlanError(f"no part {pid!r} in this overview")
    end = drawn_commit(snap, payload)
    if end is None:
        raise changes.PlanError(UNCOMMITTED if snap["head"] else "nothing is committed here yet, so a lesson cannot be noted")
    if at != end:
        raise learning.Stale("this page shows older code than the folder has now: reload it to go on")
    root = str(Path(snap["root"]).resolve())
    file = path()
    file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _LOCK:
        fd = os.open(file, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            if _status(snap, payload, [pid], end)[pid] is not None:
                return {"taught": []}
            entry = {
                "date": datetime.now().astimezone().isoformat(timespec="seconds"),
                "repo": root,
                "from": end,
                "to": end,
                "parts": [pid],
                "shapes": {pid: shape(current)},
            }
            learning._append(fd, file, entry)
        finally:
            os.close(fd)  # lets go of the file lock too
    return {"taught": [pid]}
