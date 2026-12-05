"""What has been taught (#9349): so a new lesson teaches only what is new.

One line per lesson shown that taught something: when, which repository, the lesson's two commits (`to` is the
commit its parts were taught at: for saved edits, the saved-edits commit), the ids of the parts it taught, as
the lessons name them ("component:python:alpha", "shared:javascript:h.js"), and per part a hash of what it was
made of (its files and function ids), so a name that now means other code is not taken as taught. Never code or text. It lives beside
the learning log, in `learning.home()`, as `taught.jsonl`, so it outlasts the server. Lines are dated and in the
order the lessons were shown, for the end-of-day review (#9351) and "from where I left off" (#9352).

A part a lesson changed counts as taught when it was last taught made of the same files and functions, at a commit
from which none of those files changed by the lesson's end; then the page marks it taught instead of teaching it
again. A part that gained, lost or swapped a file or function (a command pointed at another function, a name
another component took over) is taught again, and so is one taught at a commit git no longer has (a saved-edits
commit gc removed).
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


def mark(snap, payload, found, start, end):
    """Give each of `found`'s parts (a changes.changes answer for start..end) "taught": {"at", "date"} when it was
    last taught at a commit from which none of its files changed by `end`, else None. The lesson's own record is left
    out, so the same lesson reads the same each time it is shown."""
    last = {}
    for entry in lines(Path(snap["root"]).resolve()):
        if (entry["from"], entry["to"]) != (start, end):
            for pid in entry["parts"]:
                last[pid] = entry
    now = {part_id(p): p for p in changes.parts(payload)}
    since = {}  # one diff per commit taught at
    for part in found["parts"]:
        pid, part["taught"] = part_id(part), None
        entry, current = last.get(pid), now.get(pid)
        if entry is None or current is None or entry["shapes"].get(pid) != shape(current):
            continue
        if entry["to"] not in since:
            since[entry["to"]] = _changed_since(snap["root"], entry["to"], end)
        changed = since[entry["to"]]
        if changed is not None and not current["files"] & changed:
            part["taught"] = {"at": entry["to"], "date": entry.get("date")}
    return found


def record(snap, payload, start, end):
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
            earlier = next((e for e in lines(root) if (e["from"], e["to"]) == (start, end)), None)
            if earlier is not None:
                return {"taught": earlier["parts"]}
            new = [part_id(p) for p in mark(snap, payload, found, start, end)["parts"] if p["taught"] is None]
            shapes = {part_id(p): shape(p) for p in changes.parts(payload) if part_id(p) in new}
            if new:
                entry = {
                    "date": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "repo": root,
                    "from": start,
                    "to": end,
                    "parts": new,
                    "shapes": shapes,
                }
                learning._append(fd, file, entry)
        finally:
            os.close(fd)  # lets go of the file lock too
    return {"taught": new}
