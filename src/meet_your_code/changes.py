"""What one merge changed, from git and the overview alone (#9326, D-002, D-036).

`snapshot(folder)` records, when the overview is drawn, which commit the folder is at and
which of its paths have uncommitted changes. `changes(snap, payload, start, end)` asks git which files
changed between two commits and which commits are in the range, then names the components
and shared helper files the overview puts those files in. It does that only when the
overview was drawn from exactly `end` with no uncommitted change to code it charts; otherwise the files are
listed and the reason said, never placed in parts the code at `end` may not have.
A changed file in no part, and a deleted file, are named as such.

A lesson on saved, uncommitted edits (#9348) ends at `saved_commit`, the working tree made a commit no branch
points at; the snapshot keeps the working tree's tree, so an overview drawn from those very files matches it.

Known limit (accepted by Erik, 2026-12-04): the uncommitted-change check looks only at charted
files, manifests read and files a reader would chart. Three uncommitted inputs can still make
the parts wrong while it says "match": a path alias edited in tsconfig.json, a manifest edited
in a parent folder, and a git-ignored source file the overview read. The page says so.
"""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from meet_your_code import built, javascript
from meet_your_code.state import PlanError

SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
SECTIONS = (("python", "components"), ("javascript", "js_components"))
MAX_COMMITS = 50  # a merge of a long branch still lists the first ones; the rest are counted
GIT_SECONDS = 10
# A hook exports these for its own repository; the server it starts must find the repository from its folder.
HOOK_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR")
SAVED_SUBJECT = "Saved edits, not committed"
SAVED_BY = {  # the same for every saved-edits commit, so the same code makes the same commit
    "GIT_AUTHOR_NAME": "Meet Your Code", "GIT_AUTHOR_EMAIL": "lessons@meet-your-code.invalid",
    "GIT_COMMITTER_NAME": "Meet Your Code", "GIT_COMMITTER_EMAIL": "lessons@meet-your-code.invalid",
    "GIT_AUTHOR_DATE": "@0 +0000", "GIT_COMMITTER_DATE": "@0 +0000",
}


def _run(root, *args, stdin=None, extra=None):
    """git's finished process in `root` (never a shell, time-limited, messages in English), or a PlanError.
    `stdin` is text for git to read; `extra` adds environment variables."""
    env = {k: v for k, v in os.environ.items() if k not in HOOK_ENV}
    env["LC_ALL"] = "C"  # "not a git repository" is read below
    env.update(extra or {})
    try:
        return subprocess.run(
            ["git", *args], cwd=root, capture_output=True, encoding="utf-8", errors="replace",
            timeout=GIT_SECONDS, env=env, input=stdin,
        )
    except subprocess.TimeoutExpired:
        raise PlanError(f"git {args[0]} did not answer in {GIT_SECONDS} s") from None
    except OSError as exc:
        raise PlanError(f"git could not run: {exc}") from None


def _git(root, *args, stdin=None, extra=None):
    """git's output in `root`, or a PlanError saying why there is none."""
    done = _run(root, *args, stdin=stdin, extra=extra)
    if done.returncode != 0:
        raise PlanError(f"git {args[0]} failed: {done.stderr.strip() or f'exit {done.returncode}'}")
    return done.stdout


def snapshot(target):
    """{"root", "head", "dirty"} for a folder in a git work tree, as the overview is about to be drawn from it;
    None for a file or a folder git says is not in a repository. Any other git failure is a PlanError."""
    folder = Path(target)
    if not folder.is_dir():
        return None
    inside = _run(folder, "rev-parse", "--is-inside-work-tree")
    if inside.returncode != 0 and "not a git repository" in inside.stderr:
        return None
    if inside.returncode != 0:
        raise PlanError(f"git rev-parse failed: {inside.stderr.strip() or f'exit {inside.returncode}'}")
    if inside.stdout.strip() != "true":  # a folder inside .git: no work tree to chart
        return None
    head = _run(folder, "rev-parse", "-q", "--verify", "HEAD^{commit}")
    prefix = _git(folder, "rev-parse", "--show-prefix").strip()  # porcelain names are from the top of the repository
    # Every path under the folder that differs from HEAD: edited, staged, deleted or new (the overview charts new files too).
    status = _git(
        folder, "status", "--porcelain", "-z", "--no-renames", "--ignore-submodules=none", "--untracked-files=all", "--", "."
    )
    dirty = sorted(entry[3:].removeprefix(prefix) for entry in status.split("\0") if entry)
    snap = {"root": folder, "head": head.stdout.strip() if head.returncode == 0 else None, "dirty": dirty}
    # What a saved-edits lesson's last commit is matched by (#9348); saves that put HEAD's code back match too.
    if dirty:
        snap["tree"] = _worktree_tree(folder)
    elif snap["head"]:
        snap["tree"] = _git(folder, "rev-parse", f"{snap['head']}^{{tree}}").strip()
    return snap


def _worktree_tree(root):
    """The tree of the whole working tree as saved now, untracked files git does not ignore included. Built in
    a copy of the index, so the real index and the files are untouched."""
    index = Path(_git(root, "rev-parse", "--path-format=absolute", "--git-path", "index").strip())
    with tempfile.TemporaryDirectory() as scratch:
        own = {"GIT_INDEX_FILE": str(Path(scratch) / "index")}
        if index.exists():
            shutil.copyfile(index, own["GIT_INDEX_FILE"])  # its file stats spare git hashing unchanged files again
        _git(root, "add", "-A", "--", ":/", extra=own)
        return _git(root, "write-tree", extra=own).strip()


def _commit(root, tree, *parents):
    """A commit of `tree` that no branch points at (git's gc removes it in time). Fixed names and dates make
    the same code the same commit, so a lesson on it keeps one identity in the learning log."""
    parents = [word for parent in parents for word in ("-p", parent)]
    return _git(root, "commit-tree", "--no-gpg-sign", tree, *parents, "-m", SAVED_SUBJECT, extra=SAVED_BY).strip()


def saved_commit(root):
    """The working tree as saved now, as a commit on HEAD (none before the first commit): where a lesson on
    saved, uncommitted edits ends (#9348), so the merge lesson's page and log serve it unchanged."""
    head = _run(root, "rev-parse", "-q", "--verify", "HEAD^{commit}")
    return _commit(root, _worktree_tree(root), *([head.stdout.strip()] if head.returncode == 0 else []))


def empty_commit(root):
    """A commit of no files: where the first saved-edits lesson starts before a repository's first commit."""
    return _commit(root, _git(root, "hash-object", "-t", "tree", "-w", "--stdin", stdin="").strip())


def drawn_head(snap, end):
    """The commit the overview at `snap` counts as drawn from, for a lesson ending at `end`: `end` itself when it is
    a saved-edits commit of exactly the working tree the overview was drawn from, else HEAD."""
    if snap.get("tree") and isinstance(end, str) and SHA.fullmatch(end) and end != snap["head"]:
        tree = _run(snap["root"], "rev-parse", "-q", "--verify", f"{end}^{{tree}}")
        if tree.returncode == 0 and tree.stdout.strip() == snap["tree"]:
            return end
    return snap["head"]


def _readable(root, path):
    """Whether a reader would chart `path` (under `root`) by its own rules: a Python or JS/TS source file that is
    not a test and not in a folder that language's reader skips (each reader has its own list) or a hidden one."""
    path = Path(path)
    if path.suffix == ".py":
        skipped, own = built._SKIP_DIRS, not built._is_test_file(path)
    elif path.suffix in javascript.PARSERS:
        skipped, own = javascript.SKIP, javascript._own(Path(root) / path)
    else:
        return False
    return own and not any(part in skipped or part.startswith(".") for part in path.parts[:-1])


def _touches_chart(snap, payload):
    """The uncommitted paths that could change what the overview draws: a charted file, a manifest it read,
    or a file a reader would chart (a new or deleted one included). A test, a notes file or a video is not one."""
    charted = {f.get("id") for f in payload.get("files") or []} | set(payload.get("packages_read") or [])
    return [path for path in snap["dirty"] if path in charted or _readable(snap["root"], path)]


def changed_files(root, start, end):
    """(changed, deleted) paths between commits `start` and `end`, relative to `root` and only under it."""
    for sha in (start, end):
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise PlanError(f"not a full commit id: {sha!r}")
    # -z: names exactly as stored; --no-renames: a move is a deletion and an addition, both named;
    # --ignore-submodules=none: a submodule moved to another commit is a change, whatever the config says.
    out = _git(
        root, "diff", "--name-status", "-z", "--no-renames", "--no-ext-diff", "--no-textconv",
        "--ignore-submodules=none", "--relative", start, end, "--",
    )
    words = out.split("\0")
    changed, deleted = [], []
    for status, path in zip(words[0::2], words[1::2]):
        (deleted if status == "D" else changed).append(path)
    return sorted(changed), sorted(deleted)


def commit_subjects(root, start, end):
    """(subjects of the commits in start..end, newest first, at most MAX_COMMITS; how many in all)."""
    out = _git(root, "log", "--no-show-signature", "--format=%s", f"{start}..{end}", "--")
    subjects = out.splitlines()
    return subjects[:MAX_COMMITS], len(subjects)


def _member_file(member, boxes):
    box = boxes.get(member.get("id")) if isinstance(member, dict) else None
    if isinstance(box, dict) and box.get("file"):
        return box["file"]
    return member.get("file") or str(member.get("id", "")).split(":")[0]


def _ids(members):
    return {str(m.get("id")) for m in members if isinstance(m, dict)}


def parts(payload):
    """Every component and shared helper file in the overview, with the files its functions sit in and their ids."""
    boxes = payload.get("boxes") or {}
    found = []
    for language, field in SECTIONS:
        info = payload.get(field) or {}
        for comp in info.get("components") or []:
            members = comp.get("members") or []
            files = {_member_file(m, boxes) for m in members}
            found.append({"kind": "component", "language": language, "name": comp["name"], "files": files, "members": _ids(members)})
        for item in info.get("shared") or []:
            members = item.get("members") or []
            files = {_member_file(m, boxes) for m in members}
            if item.get("file"):
                files.add(item["file"])
            name = item.get("file") or item["name"]  # the key the page opens a shared helper by
            found.append({"kind": "shared", "language": language, "name": name, "files": files, "members": _ids(members)})
    return found


def changes(snap, payload, start, end):
    """The changes.json answer for the overview `payload` drawn at `snap`: commits, the parts the changed files
    are in (only when drawn from exactly `end`), other changed files, deleted files."""
    root = snap["root"]
    changed, deleted = changed_files(root, start, end)
    subjects, total = commit_subjects(root, start, end)
    if drawn_head(snap, end) != end:
        drawn = "other_commit"
    else:  # a saved-edits commit of the working tree drawn from matches it, uncommitted edits and all
        drawn = "uncommitted" if end == snap["head"] and _touches_chart(snap, payload) else "match"
    hit, placed = [], set()
    if drawn == "match":
        for part in parts(payload):
            files = sorted(part["files"].intersection(changed))
            if files:
                hit.append({"kind": part["kind"], "language": part["language"], "name": part["name"], "files": files})
                placed.update(files)
    return {
        "drawn": drawn,
        "commits": subjects,
        "commit_count": total,
        "parts": hit,
        "outside": [path for path in changed if path not in placed],
        "deleted": deleted,
    }
