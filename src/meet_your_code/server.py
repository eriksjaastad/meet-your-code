"""Localhost HTTP server for the live chart page, SSE event stream, component overview, and AI Teacher."""

import contextlib
import http.server
import json
import os
import sys
import threading
from pathlib import Path
from typing import NamedTuple
from urllib.parse import parse_qs

from meet_your_code import (
    changes,
    insist,
    learning,
    lessons,
    overview,
    schedule,
    taught,
    teach,
    teacher,
    worth,
)
from meet_your_code.connections import ConnectionFailed, Mock
from meet_your_code.state import PlanError

PAGE = Path(__file__).with_name("page")
FILES = (  # exactly what the page loads, as paths under the page folder
    "index.html main.js pipeline.js marks.js code.js render.js latest.js prepare.js layout.js lanes.js shapes.js draw.js "
    "arrows.js annotated.js vendor/elk.js vendor/rough.js"
).split()
OVERVIEW_FILES = ("overview.html", "overview.js", "annotated.js", "code.js", "shapes.js", "fonts.css")
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
MAX_POST_BYTES = 64_000


class Drawn(NamedTuple):
    """What the server shows, replaced whole by a redraw (#9369), so no request mixes two drawings."""

    overview: dict | None = None  # the parsed overview payload, which /changes.json maps a merge's files onto
    overview_json: bytes | None = None
    teach_packet: dict | None = None
    teach_json: bytes | None = None
    git: dict | None = None  # changes.snapshot as the payload was drawn, None outside git, or {"error": why}


class Handler(http.server.BaseHTTPRequestHandler):
    """Serve only the page's static files, `/events` SSE stream, `/overview.json`, `/teach.json`, `/changes.json`, `/learning.json`, `/taught.json`, `/latest.json`, `/teacher`, `/lesson-log`, `/taught` and `/redraw` on localhost."""

    def _write_json(self, status: int, body: dict | bytes, drawn: bool = False) -> None:
        """Write a JSON response with `status` and `Content-Type: application/json; charset=utf-8`; with `drawn`, an
        `X-Meet-Your-Code-At` header naming the commit the overview shows, when there is one (#9352): the page sends it
        back with each lesson it notes, so a page from before a restart on other code is never noted as taught."""
        raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        at = self.drawn_at() if drawn else None
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if at:
            self.send_header("X-Meet-Your-Code-At", at)
        self.end_headers()
        self.wfile.write(raw)

    def drawn_at(self):
        """The commit the overview shows (taught.drawn_commit), or None outside git or when git could not say."""
        snap = self.drawn.git
        if snap is None or "error" in snap or self.drawn.overview is None:
            return None
        try:
            return taught.drawn_commit(snap, self.drawn.overview)
        except PlanError:  # governance: allow-silent SF002: with no commit named, every note is refused and the page says so
            return None

    def do_GET(self):
        """Route GET requests for `/overview.json`, `/teach.json`, `/changes.json`, `/learning.json`, `/taught.json`, `/latest.json`, `/settings.json`, `/events`, and allowlisted static assets."""
        # The request line as sent: self.path has leading slashes folded away.
        path = self.requestline.split()[1].partition("?")[0]
        if path == "/overview.json":
            if self.drawn.overview_json is None:
                return self.send_error(404)
            return self._write_json(200, self.drawn.overview_json, drawn=True)
        if path == "/teach.json":
            if self.drawn.teach_json is None:
                return self.send_error(404)
            return self._write_json(200, self.drawn.teach_json, drawn=True)
        if path == "/changes.json":
            return self.changes()
        if path == "/learning.json":
            return self.learning()
        if path == "/taught.json":
            return self.progress()
        if path == "/latest.json":
            return self.latest()
        if path == "/settings.json":
            return self.settings()
        if path == "/events":
            if self.server.hub is None:
                return self.send_error(404)
            return self.events()
        file = self.server.files.get(path)
        if file is None:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", TYPES[file.suffix] + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(file.read_bytes())

    def do_POST(self):
        """Handle POST `/teacher` (explanations and Teach-Back), POST `/lesson-log` (a merge question's answer or skip), POST `/latest.json` (a lesson tab closing), POST `/taught` (a lesson shown), POST `/settings` (how lessons reach you), POST `/reminder` (a reminder opened or snoozed) and POST `/redraw` (a lesson's hook asking for the new commit's chart)."""
        path = self.requestline.split()[1].partition("?")[0]
        if path == "/latest.json":
            return self.latest()
        if path == "/settings":
            return self.settings()
        if path == "/reminder":
            return self.reminder()
        if path == "/lesson-log" and self.drawn.teach_packet is not None:
            return self.lesson_log()
        if path == "/taught":
            return self.taught()
        if path == "/redraw":
            return self.redraw()
        if path != "/teacher" or self.drawn.teach_packet is None:
            return self.send_error(404)
        data = self._read_json()
        if data is None:
            return
        action = data.get("action", "explain")
        question_id = data.get("question_id", "secrets")
        try:
            if action == "teach_back":
                result = teacher.check_teach_back(
                    self.drawn.teach_packet,
                    question_id,
                    data.get("student_text", ""),
                    connection=self.server.teacher_connection,
                )
            elif action == "explain":
                result = teacher.explain(
                    self.drawn.teach_packet,
                    question_id,
                    style=data.get("style", "analogy"),
                    follow_up=data.get("follow_up"),
                    connection=self.server.teacher_connection,
                    avoid=data.get("avoid"),
                )
            elif action == "pair":  # how two components work together (#9296): parsed, never a model
                result = teach.pair_lesson(self.drawn.teach_packet, str(question_id))
            else:
                return self._write_json(400, {"error": f"unknown action {action!r}"})
        except (PlanError, ConnectionFailed) as exc:
            return self._write_json(400, {"error": str(exc)})
        return self._write_json(200, result)

    def _read_json(self):
        """The request's JSON object, or None after answering 403 or 400 for it.
        Another site open in the browser may POST here: a JSON content type forces the browser to ask
        first (this server never answers yes), and a sent Origin must be ours."""
        kind = (self.headers.get("Content-Type") or "").partition(";")[0].strip().lower()
        origin = self.headers.get("Origin")
        if kind != "application/json" or (
            origin is not None and origin not in {f"http://{h}" for h in self.server.hosts}
        ):
            self.send_error(403)
            return None
        length = 0
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = -1
        if length <= 0 or length > MAX_POST_BYTES:
            self._write_json(400, {"error": "invalid request body size"})
            return None
        data = None
        try:
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            data = None
        if not isinstance(data, dict):
            self._write_json(400, {"error": "request body must be a JSON object"})
            return None
        return data

    def lesson_log(self):
        """Log a merge question's answer or skip to the learning log on this computer (#9327). An answer is
        coached first by the same teach-back check as Practice your answer, offline whatever MEET_YOUR_CODE_MODEL
        says, so nothing leaves the computer; its counts are what is logged."""
        snap = self.drawn.git
        if snap is None or "error" in snap:  # merge lessons need the repository the overview was drawn from
            return self.send_error(404)
        data = self._read_json()
        if data is None:
            return

        packet = self.drawn.teach_packet

        def coach(lesson, answer):  # checked against the facts of the question asked: the change's, for a change (#9492)
            return teacher.check_teach_back({**packet, "lessons": [lesson]}, lesson["id"], answer, connection=Mock())

        def lesson_for(lesson, start, end):  # the lessons this merge's question can be asked from (#9492)
            return merge_lessons(snap, self.drawn.overview, packet, lesson, start, end)

        try:
            result = learning.record(packet, Path(snap["root"]).resolve(), snap.get("head"), data, coach, lesson_for)
        except learning.AlreadyAsked as exc:
            return self._write_json(409, {"error": str(exc), "asked": exc.asked})
        except learning.Stale as exc:
            return self._write_json(409, {"error": str(exc)})
        except (PlanError, ConnectionFailed) as exc:
            return self._write_json(400, {"error": str(exc)})
        except OSError as exc:
            return self._write_json(500, {"error": f"could not write the learning log: {exc}"})
        return self._write_json(200, result)

    def redraw(self):
        """POST `{"git_dir"}`: a lesson's hook asks the server a tab of this checkout is open on to draw the overview
        again from the new commit (#9369), so that tab's chart has the change its lesson names; answers the commit now
        drawn. 409 when this server shows another checkout. Another site's page cannot send it (the JSON type makes the
        browser ask first, and an Origin must be ours); the worst a local program sending it does is redraw the same code."""
        if self.server.lesson_dir is None:  # outside git there is no lesson to draw for
            return self.send_error(404)
        data = self._read_json()
        if data is None:
            return
        asked = data.get("git_dir")
        if not isinstance(asked, str) or Path(asked).resolve() != Path(self.server.lesson_dir).resolve():
            return self._write_json(409, {"error": "this server shows another checkout"})
        try:
            self.server.redraw()
        except (PlanError, OSError) as exc:
            return self._write_json(500, {"error": f"could not draw the overview again: {exc}"})
        self.drawn = self.server.drawn  # answer with the commit just drawn
        return self._write_json(200, {"at": self.drawn_at()})

    def changes(self):
        """What the merge `?from=SHA&to=SHA` changed, from git in the project folder (#9326); 404 outside git,
        500 with git's reason when git could not be read as the overview was drawn."""
        snap = self.drawn.git
        if snap is None:
            return self.send_error(404)
        if "error" in snap:
            return self._write_json(500, {"error": snap["error"]})
        query = parse_qs(self.requestline.split()[1].partition("?")[2])
        start, end, review = (query.get(name, [""])[-1] for name in ("from", "to", "review"))
        review = review if review in lessons.REVIEWS else None
        try:
            found = read_changes(snap, self.drawn.overview, self.drawn.teach_packet, start, end)
            if found["drawn"] == "match":  # which of its parts were taught before and have not changed since (#9349)
                taught.mark(snap, self.drawn.overview, found, start, end, review)
        except PlanError as exc:
            return self._write_json(400, {"error": str(exc)})
        except OSError as exc:
            return self._write_json(500, {"error": f"could not read what was taught before: {exc}"})
        if review:  # a scheduled session also counts the small changes no lesson opened for (#9351)
            try:
                found.update({"review": review, "quiet": schedule.quiet_counts(snap["root"], start, end)})
            except OSError as exc:
                return self._write_json(500, {"error": f"could not count the small changes: {exc}"})
        # The range the answer is logged under, and whether this merge's question was already answered or skipped.
        try:
            asked = learning.asked(Path(snap["root"]).resolve(), start, end)
        except OSError as exc:
            asked = {"error": f"could not read the learning log: {exc}"}
        found.update({"from": start, "to": end, "asked": asked})
        return self._write_json(200, found)

    def taught(self):
        """Note the parts the lesson `{"from", "to"}` taught as new, once its page shows it (#9349), or the one part
        `{"part": id, "at": commit}` whose lesson was shown on a page drawn from `at` (#9352), in the record on this
        computer that tells the next lesson what is already taught. 409 when `at` is not this server's code."""
        snap = self.drawn.git
        if snap is None or "error" in snap:  # a lesson needs the repository the overview was drawn from
            return self.send_error(404)
        data = self._read_json()
        if data is None:
            return
        try:
            if "part" in data:
                result = taught.note(snap, self.drawn.overview, data["part"], data.get("at"))
            else:
                review = data.get("review")
                if review is not None and review not in lessons.REVIEWS:
                    return self._write_json(400, {"error": f"not a scheduled session: {review!r}"})
                result = taught.record(snap, self.drawn.overview, data.get("from"), data.get("to"), review)
        except learning.Stale as exc:
            return self._write_json(409, {"error": str(exc)})
        except PlanError as exc:
            return self._write_json(400, {"error": str(exc)})
        except OSError as exc:
            return self._write_json(500, {"error": f"could not note what this lesson taught: {exc}"})
        return self._write_json(200, result)

    def progress(self):
        """Which parts are taught and unchanged since, against the code this overview shows (#9352): where
        "from where I left off" starts. 404 outside git, 500 with git's reason when git could not be read."""
        snap = self.drawn.git
        if snap is None:
            return self.send_error(404)
        if "error" in snap:
            return self._write_json(500, {"error": snap["error"]})
        try:
            found = taught.progress(snap, self.drawn.overview)
        except PlanError as exc:
            return self._write_json(500, {"error": str(exc)})
        except OSError as exc:
            return self._write_json(500, {"error": f"could not read what was taught before: {exc}"})
        return self._write_json(200, found)

    def learning(self):
        """The "Am I learning?" view's facts (#9328): this repository's lines in the learning log, by week, and
        its part lessons never asked about. Read from the log on this computer and the overview alone."""
        if self.drawn.teach_packet is None:
            return self.send_error(404)
        snap = self.drawn.git
        if snap is not None and "error" in snap:  # git could not say which repository this is: not an empty history
            return self._write_json(500, {"error": f"could not read this folder's git repository: {snap['error']}"})
        root = None if snap is None else Path(snap["root"]).resolve()
        try:
            found = learning.summary(root, self.drawn.teach_packet.get("lessons") or [])
        except OSError as exc:
            return self._write_json(500, {"error": f"could not read the learning log: {exc}"})
        return self._write_json(200, found)

    def latest(self):
        """The newest lesson range `lessons open` recorded for this checkout (#9347). An open lesson tab asks every
        few seconds and shows a new one in place, so the browser never comes to the front; each ask is noted in a
        file `lessons open` reads to tell whether a tab is open. POST is the tab saying it is closing."""
        if self.server.lesson_dir is None:
            return self.send_error(404)
        polled = lessons.polled_file(self.server.lesson_dir)
        if self.command == "POST":
            # Sent as the tab closes. Another site could send it too: the worst it does is open a lesson tab.
            with contextlib.suppress(FileNotFoundError):  # no tab ever asked: nothing to forget
                os.utime(polled, (0, 0))
            self.send_response(204)
            return self.end_headers()
        latest = lessons.latest_file(self.server.lesson_dir)
        try:
            start, end, *review = latest.read_text().split()  # then a scheduled session's kind, if one (#9351)
            if review not in ([], *([kind] for kind in lessons.REVIEWS)):
                raise ValueError(f"not a lesson's range: {' '.join([start, end, *review])!r}")
        except FileNotFoundError:  # no lesson opened for this checkout yet
            start = end = None
            review = []
        except (OSError, ValueError) as exc:
            return self._write_json(500, {"error": f"could not read {latest}: {exc}"})
        try:
            # Which server the tab asks, so the next lesson's hook redraws this one instead of opening another (#9369).
            part = polled.with_name(f"{polled.name}.{os.getpid()}.{threading.get_ident()}.part")
            part.write_text(f"{self.server.server_port}\n")
            os.replace(part, polled)
            # How insistent the tab is about it, and what it says (#9356), read at each ask so a change applies at once.
            told = insist.read(self.server.settings_dir)
            shown = {**told, "words": insist.WORDINGS[told["wording"]],
                     "reminder": insist.waiting(self.server.lesson_dir, self.server.settings_dir)}
        except OSError as exc:
            return self._write_json(500, {"error": f"could not note this tab or read its settings: {exc}"})
        # A scheduled session (#9351) is named apart from the saved "review" setting insist.read gives.
        return self._write_json(200, {"from": start, "to": end, **shown, **({"session": review[0]} if review else {})})

    def settings(self):
        """GET: how lessons reach you here (#9356): lessons.settings. POST `{"preset"}`, `{"insistence"}` or
        `{"wording"}` (or several): turn lessons on with them, as `lessons on` does; `{"off": true}`: turn them off, as
        `lessons off` does (#9398). Answers the settings now in force with what was done (`said`); 400 with the reason
        when it was refused, and with the settings now in force too, since Off refuses only after doing the rest."""
        if self.server.lesson_dir is None:
            return self.send_error(404)
        root = self.drawn.git["root"]
        said = error = None
        if self.command == "POST":
            data = self._read_json()
            if data is None:
                return
            asked = {name: data.get(name) for name in ("preset", *insist.FIELDS) if isinstance(data.get(name), str)}
            off = data.get("off") is True
            if not asked and not off:
                return self._write_json(400, {"error": "nothing to change was sent"})
            try:
                said = "\n".join(lessons.stop(root)) if off else lessons.choose(root, asked)
            except lessons.Refused as exc:
                error = str(exc)
            except OSError as exc:
                return self._write_json(500, {"error": f"could not save the settings: {exc}"})
        try:
            found = lessons.settings(root)
        except OSError as exc:
            return self._write_json(500, {"error": error or f"could not read the settings: {exc}"})
        found = {**found, "said": said, "choices": insist.choices(found["daily"])}
        return self._write_json(400, {**found, "error": error}) if error else self._write_json(200, found)

    def reminder(self):
        """POST `{"action": "seen"|"later", "from", "to"}`: the lesson tab's reminder was opened or snoozed (#9356),
        so it ends; a newer lesson's reminder stays. Answers whether one ended."""
        if self.server.lesson_dir is None:
            return self.send_error(404)
        data = self._read_json()
        if data is None:
            return
        try:
            ended = insist.dismiss(self.drawn.git["root"], self.server.lesson_dir, data.get("from"), data.get("to"),
                                   data.get("action"), lessons.saved_threshold(self.server.settings_dir))
        except ValueError as exc:
            return self._write_json(400, {"error": str(exc)})
        except OSError as exc:
            return self._write_json(500, {"error": f"could not end the reminder: {exc}"})
        return self._write_json(200, {"ended": ended})

    def events(self):
        """Stream newer state messages from the hub as Server-Sent Events with periodic keep-alives."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        version = -1
        while True:
            hub = self.server.hub
            version, message = hub.newer_than(version, self.server.keep_alive)
            line = ": keep-alive" if message is None else f"data: {message}"
            self.wfile.write(f"{line}\n\n".encode())

    def parse_request(self):
        """Refuse any request, of any kind, whose Host is not this server's own address."""
        if not super().parse_request():
            return False
        # One drawing for the whole request, even if a redraw (#9369) replaces the server's meanwhile.
        self.drawn = self.server.drawn
        if self.headers.get("Host") not in self.server.hosts:
            self.send_error(403)
            return False
        return True

    def log_message(self, *args):
        """Say nothing per request: the command line prints the address once."""

    def end_headers(self):
        """Attach `Cache-Control: no-store` so the browser always reads fresh assets and state."""
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


class Server(http.server.ThreadingHTTPServer):
    """Localhost-bound HTTP server that serves the live chart page and streams plan updates from a Hub."""

    daemon_threads = True

    def __init__(self, port, hub, keep_alive=15):
        """Bind to `127.0.0.1:port` and serve the chart page backed by `hub`."""
        self.files = {"/" if n == "index.html" else f"/{n}": PAGE / n for n in FILES}
        self._start(port)
        self.hub, self.keep_alive = hub, keep_alive
        self.drawn = Drawn()
        self.teacher_connection = None
        self.lesson_dir = self.settings_dir = None

    # The drawing's parts, read-only: a redraw replaces `drawn` whole.
    overview = property(lambda self: self.drawn.overview)
    overview_json = property(lambda self: self.drawn.overview_json)
    teach_packet = property(lambda self: self.drawn.teach_packet)
    teach_json = property(lambda self: self.drawn.teach_json)
    git = property(lambda self: self.drawn.git)

    def _start(self, port):
        """Verify all static page assets exist, refuse port 80, and bind the server to 127.0.0.1."""
        for file in self.files.values():
            if not file.is_file():
                raise FileNotFoundError(f"{file} is missing from the installed package")
        # For http:// a browser drops only the default port, 80, from Host; the check below needs it.
        if port == 80:
            raise OSError(
                "browsers leave port 80 out of the address, which this server checks"
            )
        super().__init__(("127.0.0.1", port), Handler)
        self.hosts = {f"127.0.0.1:{self.server_port}", f"localhost:{self.server_port}"}

    def handle_error(self, request, client_address):
        """A page that closes its tab ends its stream with a broken pipe or reset: not an error to print."""
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def _change_lessons(found, verdict, payload, packet):
    """{part id: the lesson its merge question is asked from} for each changed part that was charted before the merge
    (not every file of it is new in it): a lesson about what changed in it (#9492), not about what the whole part is for."""
    lessons_by_id = {x.get("id"): x for x in (packet or {}).get("lessons") or [] if isinstance(x, dict)}
    files = {taught.part_id(p): p["files"] for p in changes.parts(payload)}
    found_lessons = {}
    for part in found["parts"]:
        pid = taught.part_id(part)
        functions = [{**fn, "file": path} for path in part["files"] for fn in (verdict["files"].get(path) or {}).get("functions") or []]
        if functions and pid in lessons_by_id and files.get(pid, set()) - set(verdict["added"]):
            found_lessons[pid] = teach.change_lesson(lessons_by_id[pid], functions)
    return found_lessons


def read_changes(snap, payload, packet, start, end):
    """changes.changes' answer for the merge start..end, with what changed in its code read once: the changed files in
    no part with their functions and the parser's reasons (#9399), and for each part charted before the merge the
    question about what changed in it (#9492). When the code changes cannot be read, the parts keep their lessons' own
    questions, and `uncharted_error` says why the changed files in no part are not shown, when there are any."""
    found = changes.changes(snap, payload, start, end)
    if not (found["parts"] or found["outside"]):
        return {**found, "uncharted": []}
    try:
        verdict = worth.classify(snap["root"], start, end)
    except (PlanError, OSError) as exc:
        if not found["outside"]:  # governance: allow-silent SF002: nothing is missing from the page but the change question, and the lesson's own question is asked instead
            return {**found, "uncharted": []}
        return {**found, "uncharted_error": f"Could not read what changed outside the charted parts: {exc}"}
    changed = _change_lessons(found, verdict, payload, packet)
    for part in found["parts"]:
        if taught.part_id(part) in changed:
            asked = changed[taught.part_id(part)]
            # The names an answer can be credited with, so the page can tell a short question from an answer naming them.
            part.update(question=asked["question"], names=[f["name"] for f in asked["facts"]])
    return {**found, "uncharted": worth.uncharted(verdict, found["outside"])}


def merge_lessons(snap, payload, packet, lesson, start, end):
    """The lessons this merge's question about `lesson` can be asked from (#9492): its change lesson, when the part was
    charted before the merge and the code changes can be read now, and `lesson` itself, which the page asks when they
    could not be read as it loaded."""
    found = changes.changes(snap, payload, start, end)
    if not found["parts"]:
        return [lesson]
    try:
        verdict = worth.classify(snap["root"], start, end)
    except (PlanError, OSError):  # governance: allow-silent SF002: the page then asked the lesson's own question, still accepted
        return [lesson]
    changed = _change_lessons(found, verdict, payload, packet).get(lesson["id"])
    return [changed, lesson] if changed else [lesson]


class OverviewServer(Server):
    """Serve the component overview page, `/overview.json`, `/teach.json`, `/changes.json`, `/learning.json`, `/taught.json`, and POST `/teacher`, `/lesson-log` and `/taught` on localhost only."""

    def __init__(self, port, payload, teach_packet=None, teacher_connection=None, git=None):
        self.files = {
            "/" if n == "overview.html" else f"/{n}": PAGE / n for n in OVERVIEW_FILES
        }
        self._start(port)
        self.hub, self.keep_alive = None, 15
        raw = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if teach_packet is None and isinstance(payload, dict):
            teach_packet = teach.from_overview(payload)
        packet_raw = (
            json.dumps(teach_packet, ensure_ascii=False).encode("utf-8") if isinstance(teach_packet, dict) else None
        )
        parsed = payload if isinstance(payload, dict) else json.loads(raw)
        self.drawn = Drawn(parsed, raw, teach_packet, packet_raw, git)
        self.teacher_connection = teacher_connection
        # Where `lessons open` records the newest range and /latest.json notes when a lesson tab last asked.
        git_dir = git and "error" not in git and lessons._git(git["root"], "rev-parse", "--absolute-git-dir")
        self.lesson_dir = git_dir or None
        # Where the repository's lesson settings are saved (#9356), shared by its worktrees.
        self.settings_dir = self.lesson_dir and lessons._common_dir(git["root"])
        self._redrawing = threading.Lock()

    def redraw(self):
        """Draw the overview again from its folder as it is now (#9369), the way the command drew it at the start, and
        put the new drawing in place of the old one once it is built; two asks at once draw one after the other."""
        with self._redrawing:
            git = changes.snapshot(self.git["root"])
            if git is None:
                raise PlanError(f"{self.git['root']} is no longer in a git repository")
            payload = overview.build(git["root"])
            packet = teach.from_overview(payload)
            raw, packet_raw = (json.dumps(x, ensure_ascii=False).encode("utf-8") for x in (payload, packet))
            self.drawn = Drawn(payload, raw, packet, packet_raw, git)  # one assignment: a request sees old or new, whole
