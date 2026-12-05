"""The learning log (#9327, D-036): one line per merge question, answered or skipped, on this computer only.

Each line is a JSON object: when, which repository, the merge's two commits, the question asked,
the outcome, and for an answer the words typed and how many facts the coaching counted right,
missed and wrong. Never code text or file contents: the coaching's own text names code, so only
its counts are kept. `~/.meet-your-code/learning-log.jsonl`, or under MEET_YOUR_CODE_HOME.
"""

import json
import os
import threading
from datetime import datetime
from pathlib import Path

from meet_your_code.changes import SHA
from meet_your_code.state import PlanError

OUTCOMES = ("answered", "skipped")
MAX_ANSWER = 4000  # the answer box's own maxlength
LOG_NAME = "learning-log.jsonl"
_LOCK = threading.Lock()  # one server's threads: the check for an earlier line and the append happen together


def log_path():
    """Where the log lives: MEET_YOUR_CODE_HOME (for tests and checks) or ~/.meet-your-code."""
    home = os.environ.get("MEET_YOUR_CODE_HOME")
    return Path(home).expanduser() / LOG_NAME if home else Path.home() / ".meet-your-code" / LOG_NAME


def _lines(path):
    """Every readable entry in the log, oldest first; a line that is not a JSON object is passed over."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:  # governance: allow-silent SF002: no log yet means nothing was asked yet
        return []
    entries = []
    for line in text.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:  # governance: allow-silent SF002: a line another program broke is not this merge's answer
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    return entries


def asked(root, start, end):
    """What the log says happened to the question on the merge start..end in repository `root`, or None:
    {"outcome", "question_id", "question", "date"} from its latest line for that merge."""
    found = None
    for entry in _lines(log_path()):
        if (entry.get("repo"), entry.get("from"), entry.get("to")) == (str(root), start, end):
            found = entry
    if found is None:
        return None
    return {key: found.get(key) for key in ("outcome", "question_id", "question", "date")}


def _summary(check):
    """The coaching result as counts and its verdict: never its text, which quotes the code."""
    count = lambda field: len(check.get(field) or [])  # noqa: E731
    return {
        "source": check.get("source"),
        "verdict": check.get("verdict"),
        "right": count("right"),
        "missed": count("missed"),
        "wrong": count("wrong"),
        "named": count("named"),
    }


def _append(path, entry):
    """Add `entry` as one line with a single write, so a crash leaves a whole line or none."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    line = (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        if os.write(fd, line) != len(line):
            raise OSError(f"the learning log at {path} took only part of the line")
    finally:
        os.close(fd)


def validate(packet, body):
    """The request's (from, to, lesson, outcome, answer), or a PlanError naming what is wrong with it.
    The question's text comes from the packet, never from the request."""
    start, end = body.get("from"), body.get("to")
    for sha in (start, end):
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise PlanError(f"not a full commit id: {sha!r}")
    outcome = body.get("outcome")
    if outcome not in OUTCOMES:
        raise PlanError(f"outcome must be one of {', '.join(OUTCOMES)}")
    qid = body.get("question_id")
    lessons = (packet or {}).get("lessons") or []
    lesson = next((x for x in lessons if isinstance(x, dict) and isinstance(qid, str) and x.get("id") == qid), None)
    if lesson is None:
        raise PlanError(f"unknown question {qid!r}: not one of this project's part lessons")
    answer = body.get("answer")
    if outcome == "skipped":
        if answer not in (None, ""):
            raise PlanError("a skipped question carries no answer")
        answer = None
    elif not isinstance(answer, str) or not answer.strip():
        raise PlanError("an answered question needs the answer's text")
    elif len(answer) > MAX_ANSWER:
        raise PlanError(f"the answer is longer than {MAX_ANSWER} characters")
    return start, end, lesson, outcome, answer and answer.strip()


def record(packet, root, body, coach):
    """Log one answer or skip for a merge question; `coach(question_id, answer)` is the teach-back check.
    Returns {"asked": ..., "check": result or None}. A merge already in the log is refused (one question per
    merge), and an answer whose coaching failed is not logged, so it can be answered again."""
    start, end, lesson, outcome, answer = validate(packet, body)
    root = str(root)
    with _LOCK:
        earlier = asked(root, start, end)
        if earlier is not None:
            raise AlreadyAsked(earlier)
        check = coach(lesson["id"], answer) if outcome == "answered" else None
        entry = {
            "date": datetime.now().astimezone().isoformat(timespec="seconds"),
            "repo": root,
            "from": start,
            "to": end,
            "component": {"kind": lesson.get("kind"), "language": lesson.get("language"), "name": lesson.get("name")},
            "question_id": lesson["id"],
            "question": lesson.get("question"),
            "outcome": outcome,
        }
        if check is not None:
            entry["answer"] = answer
            entry["coaching"] = _summary(check)
        _append(log_path(), entry)
    return {"asked": {key: entry[key] for key in ("outcome", "question_id", "question", "date")}, "check": check}


class AlreadyAsked(Exception):
    """This merge's question is already in the log; `.asked` says how it went."""

    def __init__(self, earlier):
        super().__init__("this merge's question was already answered or skipped")
        self.asked = earlier
