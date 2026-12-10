"""The learning log (#9327, D-036): one line per merge question, answered or skipped, on this computer only.

Each line is a JSON object: when, which repository, the merge's two commits, the question asked,
the outcome, and for an answer the words typed and how many facts the coaching counted right,
missed and wrong. Never code text or file contents: the coaching's own text names code, so only
its counts are kept. `~/.meet-your-code/learning-log.jsonl`, or under MEET_YOUR_CODE_HOME.
`summary` reads it back for the "Am I learning?" view (#9328).
"""

import fcntl
import json
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path

from meet_your_code.changes import SHA
from meet_your_code.state import PlanError

OUTCOMES = ("answered", "skipped")
MAX_ANSWER = 4000  # the answer box's own maxlength
LOG_NAME = "learning-log.jsonl"
# The check for an earlier line and the append happen together: a thread lock for this server's threads,
# and a lock on the log file itself for another server on the same checkout (flock is per open file).
_LOCK = threading.Lock()


def home():
    """The folder this computer's learning records live in: MEET_YOUR_CODE_HOME (for tests and checks) or ~/.meet-your-code."""
    folder = os.environ.get("MEET_YOUR_CODE_HOME")
    return Path(folder).expanduser() if folder else Path.home() / ".meet-your-code"


def log_path():
    """Where the log lives, in `home()`."""
    return home() / LOG_NAME


def _lines(path):
    """(entries, passed over): every entry in the log with a known outcome, oldest first, and how many
    non-blank lines were not one (not a JSON object, or an outcome this version does not know)."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:  # governance: allow-silent SF002: no log yet means nothing was asked yet
        return [], 0
    entries, passed = [], 0
    for line in text.split("\n"):  # the record delimiter only: an answer may hold U+2028 and the like
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except (ValueError, RecursionError):  # governance: allow-silent SF002: a line another program broke is not an answer; counted below
            entry = None
        if isinstance(entry, dict) and entry.get("outcome") in OUTCOMES:
            entries.append(entry)
        else:
            passed += 1
    return entries, passed


def asked(root, start, end):
    """What the log says happened to the question on the merge start..end in repository `root`, or None:
    {"outcome", "question"} from its latest line for that merge, as the page shows it."""
    found = None
    for entry in _lines(log_path())[0]:
        if (entry.get("repo"), entry.get("from"), entry.get("to")) == (str(root), start, end):
            found = entry
    if found is None:
        return None
    return {key: found.get(key) for key in ("outcome", "question")}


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


def _append(fd, path, entry):
    """Add `entry` as one line with a single write, so a crash leaves a whole line or none. A line an earlier
    crash left unfinished is ended first, so this one is still read back."""
    line = (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8")
    size = os.fstat(fd).st_size
    if size and os.pread(fd, 1, size - 1) != b"\n":
        line = b"\n" + line
    if os.write(fd, line) != len(line):
        raise OSError(f"the learning log at {path} took only part of the line")


def validate(packet, body):
    """The request's (from, to, lesson, outcome, answer), or a PlanError naming what is wrong with it.
    The question's text never comes from the request: the server works it out (#9492)."""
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
    else:
        try:
            answer.encode("utf-8")
        except UnicodeEncodeError:  # a lone surrogate (JSON allows "\ud800"), which no log line can hold
            raise PlanError("the answer holds a character that is not valid text") from None
    return start, end, lesson, outcome, answer and answer.strip()


def record(packet, root, head, body, coach, lesson_for):
    """Log one answer or skip for a merge question; `lesson_for(lesson, start, end)` lists the lessons the server would
    ask it from (about what the merge changed, #9492): the one whose question the page sent is logged, so the log holds
    the question shown, and any other question is refused. `coach(that lesson, answer)` is the teach-back check and
    `head` the commit the overview (and so the question) was drawn from.
    Returns {"asked": ..., "check": result or None}. A merge already in the log is refused (one question per
    merge), and an answer whose coaching failed is not logged, so it can be answered again."""
    start, end, lesson, outcome, answer = validate(packet, body)
    if end != head:  # a tab from an earlier merge, after the next one restarted the server on newer code
        raise Stale("this page is from an earlier merge than the code now shown; reload it")
    shown = next((x for x in lesson_for(lesson, start, end) if x.get("question") == body.get("question")), None)
    if shown is None:
        raise PlanError("that is not the question this merge asks; reload the page")
    path = log_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _LOCK:
        fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            earlier = asked(root, start, end)
            if earlier is not None:
                raise AlreadyAsked(earlier)
            check = coach(shown, answer) if outcome == "answered" else None
            entry = {
                "date": datetime.now().astimezone().isoformat(timespec="seconds"),
                "repo": str(root),
                "from": start,
                "to": end,
                "component": {"kind": lesson.get("kind"), "language": lesson.get("language"), "name": lesson.get("name")},
                "question_id": lesson["id"],
                "question": shown.get("question"),
                "outcome": outcome,
            }
            if check is not None:
                entry["answer"] = answer
                entry["coaching"] = _summary(check)
            _append(fd, path, entry)
        finally:
            os.close(fd)  # lets go of the file lock too
    return {"asked": {key: entry[key] for key in ("outcome", "question")}, "check": check}


def _when(entry):
    """The entry's date as a datetime, or None when it has none this can read."""
    try:
        return datetime.fromisoformat(entry.get("date"))
    except (TypeError, ValueError):  # governance: allow-silent SF002: an undated line is counted as passed over
        return None


def _coached(entry):
    """An answered entry's coaching counts {named, missed}, or None when it carries none to count.
    Merge answers are coached offline (verdict not_checked): that check counts the facts an answer named
    and missed, and leaves right and wrong empty, since only a model judges those."""
    coaching = entry.get("coaching") if entry.get("outcome") == "answered" else None
    if not isinstance(coaching, dict):
        return None
    counts = {key: coaching.get(key) for key in ("named", "missed")}
    if not all(type(n) is int and n >= 0 for n in counts.values()):
        return None
    return counts


def summary(root, lessons):
    """The "Am I learning?" view (#9328), from the log alone: repository `root`'s lessons (None outside git)
    per week (weeks start Monday, in the time zone each line was written in), answered and skipped, the
    facts the coaching found named and missed in the answered ones, the part lessons in `lessons` never asked about, and one total
    across every repository. A line with no known outcome or readable date is counted, never shown."""
    entries, passed = _lines(log_path())
    dated = []
    for entry in entries:
        when = _when(entry)
        if when is None:
            passed += 1
        else:
            dated.append((when, entry))
    mine = [(when, entry) for when, entry in dated if root is not None and entry.get("repo") == str(root)]
    weeks = {}
    for when, entry in mine:
        start = (when.date() - timedelta(days=when.weekday())).isoformat()
        week = weeks.setdefault(
            start, {"week": start, "shown": 0, "answered": 0, "skipped": 0, "coached": 0, "named": 0, "missed": 0}
        )
        week["shown"] += 1
        week[entry["outcome"]] += 1
        counts = _coached(entry)
        if counts is not None:
            week["coached"] += 1
            for key, n in counts.items():
                week[key] += n
    seen = {entry.get("question_id") for _, entry in mine if isinstance(entry.get("question_id"), str)}
    # The lessons a merge can ask about: the page's mergeLesson needs an id and a question.
    parts = [x for x in lessons if isinstance(x, dict) and isinstance(x.get("id"), str) and isinstance(x.get("question"), str)]
    everywhere = [entry for _, entry in dated]
    return {
        "repo": None if root is None else str(root),
        "shown": len(mine),
        "weeks": [weeks[key] for key in sorted(weeks)],
        "parts": len(parts),
        "never_asked": [{key: x.get(key) for key in ("kind", "language", "name")} for x in parts if x["id"] not in seen],
        "all_repos": {
            "shown": len(everywhere),
            "answered": sum(entry["outcome"] == "answered" for entry in everywhere),
            "repos": len({str(entry.get("repo")) for entry in everywhere}),
        },
        "passed_over": passed,
    }


class AlreadyAsked(Exception):
    """This merge's question is already in the log; `.asked` says how it went."""

    def __init__(self, earlier):
        super().__init__("this merge's question was already answered or skipped")
        self.asked = earlier


class Stale(Exception):
    """The answer is for a merge older than the code the server now shows."""
