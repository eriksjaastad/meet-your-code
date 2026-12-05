"""What has been taught (#9349): each lesson shown notes its new parts, and a later lesson teaches only what changed since."""

import http.client
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from test_changes import MergeCase, commit

from meet_your_code import changes, learning, overview, taught
from meet_your_code.server import OverviewServer

ALL = ["component:python:alpha", "shared:python:helpers.py", "component:javascript:go", "shared:javascript:h.js"]


class TaughtCase(MergeCase):
    def setUp(self):
        super().setUp()
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())) / "home"
        self.enterContext(mock.patch.dict(os.environ, {"MEET_YOUR_CODE_HOME": str(self.home)}))

    def lines(self):
        return [json.loads(line) for line in (self.home / "taught.jsonl").read_text().split("\n") if line]

    def change(self, name, text, message):
        """Commit one edit; returns the new commit with the snapshot and overview drawn from it."""
        (self.root / name).write_text(text)
        end = commit(self.root, message)
        return end, changes.snapshot(self.root), overview.build(self.root)

    def marked(self, snap, payload, start, end):
        found = changes.changes(snap, payload, start, end)
        taught.mark(snap, payload, found, start, end)
        return {taught.part_id(p): p["taught"] and p["taught"]["at"] for p in found["parts"]}


class RecordTest(TaughtCase):
    def test_a_lesson_shown_notes_its_parts_and_commits_once_and_no_code(self):
        self.assertEqual(taught.record(self.snap, self.payload, self.start, self.end), {"taught": ALL})
        self.assertEqual(taught.record(self.snap, self.payload, self.start, self.end), {"taught": ALL})  # shown again
        [line] = self.lines()
        self.assertEqual(set(line), {"date", "repo", "from", "to", "parts", "shapes"})
        self.assertEqual(sorted(line["shapes"]), sorted(ALL))
        self.assertEqual((line["repo"], line["from"], line["to"], line["parts"]), (str(self.root.resolve()), self.start, self.end, ALL))
        self.assertEqual((self.home / "taught.jsonl").stat().st_mode & 0o777, 0o600)

    def test_a_page_drawn_from_another_commit_notes_nothing(self):
        later, _, _ = self.change("beta.py", "from helpers import shared\n\ndef main():\n    return shared() + 9\n", "feat: Nine")
        self.assertEqual(taught.record(self.snap, self.payload, self.start, later), {"taught": []})  # drawn at self.end
        self.assertFalse((self.home / "taught.jsonl").exists())

    def test_a_bad_commit_id_is_refused(self):
        with self.assertRaisesRegex(changes.PlanError, "not a full commit id"):
            taught.record(self.snap, self.payload, "HEAD~1", self.end)


class ChangedSinceTaughtTest(TaughtCase):
    def test_a_second_change_teaches_only_the_new_part_and_a_changed_one_again(self):
        taught.record(self.snap, self.payload, self.start, self.end)
        # A merge holding both commits: what the first taught is marked, beta is new.
        second, snap, payload = self.change("beta.py", "from helpers import shared\n\ndef main():\n    return shared() + 7\n", "feat: Seven")
        self.assertEqual(self.marked(snap, payload, self.start, second), {**dict.fromkeys(ALL, self.end), "component:python:beta": None})
        self.assertEqual(taught.record(snap, payload, self.start, second), {"taught": ["component:python:beta"]})
        # alpha changes again: taught again; beta, taught at `second`, is unchanged.
        third, snap, payload = self.change("alpha.py", "from helpers import shared\n\ndef main():\n    return shared() * 3\n", "feat: Three")
        found = self.marked(snap, payload, self.start, third)
        self.assertIsNone(found["component:python:alpha"])
        self.assertEqual((found["component:python:beta"], found["component:javascript:go"]), (second, self.end))

    def test_the_lesson_that_taught_a_part_still_shows_it_as_new(self):
        taught.record(self.snap, self.payload, self.start, self.end)
        self.assertEqual(self.marked(self.snap, self.payload, self.start, self.end), dict.fromkeys(ALL))

    def test_a_commit_git_no_longer_has_or_another_repository_counts_as_not_taught(self):
        second, snap, payload = self.change("beta.py", "from helpers import shared\n\ndef main():\n    return shared() + 7\n", "feat: Seven")
        shapes = {taught.part_id(p): taught.shape(p) for p in changes.parts(payload)}
        gone = "0" * 40
        lines = [
            {"date": "x", "repo": str(self.root.resolve()), "from": gone, "to": gone, "parts": ["component:python:alpha"], "shapes": shapes},
            {"date": "x", "repo": "/elsewhere", "from": self.end, "to": second, "parts": ["component:python:beta"], "shapes": shapes},
            "not a record",
        ]
        self.home.mkdir(parents=True)
        (self.home / "taught.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n{broken\n")
        self.assertEqual(self.marked(snap, payload, self.end, second), {"component:python:beta": None})
        self.assertIsNone(self.marked(snap, payload, self.start, second)["component:python:alpha"])

    def test_a_name_that_now_means_other_code_is_taught_again(self):
        # Both commands taught, then swapped in the manifest: each name now runs the other file, unchanged since.
        second, snap, payload = self.change("beta.py", "from helpers import shared\n\ndef main():\n    return shared() + 7\n", "feat: Seven")
        taught.record(snap, payload, self.start, second)
        swapped = '[project]\nname = "demo"\n[project.scripts]\nalpha = "beta:main"\nbeta = "alpha:main"\n'
        third, snap, payload = self.change("pyproject.toml", swapped, "chore: Swap the commands")
        found = self.marked(snap, payload, self.start, third)
        self.assertEqual((found["component:python:alpha"], found["component:python:beta"]), (None, None))
        self.assertEqual(found["shared:python:helpers.py"], second, "an unchanged part is still marked")


class OnDemandTest(TaughtCase):
    """#9352: a lesson asked for on the page notes its one part, and "from where I left off" reads which are taught."""

    def taught(self, snap, payload):
        return {pid: bool(at) for pid, at in taught.progress(snap, payload)["parts"].items()}

    def test_a_part_seen_on_the_page_is_taught_until_its_files_change(self):
        self.assertFalse(any(self.taught(self.snap, self.payload).values()))
        self.assertEqual(taught.note(self.snap, self.payload, "component:python:alpha", self.end), {"taught": ["component:python:alpha"]})
        self.assertEqual(taught.note(self.snap, self.payload, "component:python:alpha", self.end), {"taught": []}, "seen again")
        [line] = self.lines()
        self.assertEqual((line["from"], line["to"], line["parts"], sorted(line["shapes"])), (self.end, self.end, ["component:python:alpha"], ["component:python:alpha"]))
        self.assertEqual([p for p, t in self.taught(self.snap, self.payload).items() if t], ["component:python:alpha"])
        _, snap, payload = self.change("alpha.py", "from helpers import shared\n\ndef main():\n    return shared() * 30\n", "feat: Thirty")
        self.assertFalse(self.taught(snap, payload)["component:python:alpha"], "changed since: taught again")

    def test_a_chart_drawn_with_uncommitted_edits_notes_nothing_and_says_so(self):
        # No commit holds uncommitted code (saved-edits commits went with #9355), so nothing is noted until it is.
        (self.root / "beta.py").write_text("from helpers import shared\n\ndef main():\n    return shared() + 400\n")
        snap, payload = changes.snapshot(self.root), overview.build(self.root)
        found = taught.progress(snap, payload)
        self.assertEqual((found["at"], found["error"]), (None, taught.UNCOMMITTED))
        self.assertFalse(any(found["parts"].values()))
        with self.assertRaisesRegex(changes.PlanError, "uncommitted edits"):
            taught.note(snap, payload, "component:python:beta", found["at"])
        self.assertFalse((self.home / "taught.jsonl").exists())
        merged = commit(self.root, "feat: Four hundred")
        snap, payload = changes.snapshot(self.root), overview.build(self.root)
        self.assertEqual(taught.note(snap, payload, "component:python:beta", merged), {"taught": ["component:python:beta"]})

    def test_a_merge_lesson_counts_as_seen_and_an_unknown_part_is_refused(self):
        taught.record(self.snap, self.payload, self.start, self.end)
        self.assertEqual({p for p, t in self.taught(self.snap, self.payload).items() if t}, set(ALL))
        self.assertEqual(taught.note(self.snap, self.payload, "component:python:alpha", self.end), {"taught": []})
        with self.assertRaisesRegex(changes.PlanError, "no part"):
            taught.note(self.snap, self.payload, "component:python:nope", self.end)
        self.assertEqual(len(self.lines()), 1)

    def test_a_page_drawn_from_older_code_notes_nothing(self):
        # The page was drawn at self.end; the server now shows a newer commit, then uncommitted edits on it.
        second, snap, payload = self.change("beta.py", "from helpers import shared\n\ndef main():\n    return shared() + 7\n", "feat: Seven")
        with self.assertRaisesRegex(learning.Stale, "reload"):
            taught.note(snap, payload, "component:python:beta", self.end)
        (self.root / "beta.py").write_text("from helpers import shared\n\ndef main():\n    return shared() + 7000\n")
        edited = changes.snapshot(self.root), overview.build(self.root)
        with self.assertRaisesRegex(changes.PlanError, "uncommitted edits"):
            taught.note(*edited, "component:python:beta", second)
        self.assertFalse((self.home / "taught.jsonl").exists())
        self.assertEqual(taught.note(snap, payload, "component:python:beta", second), {"taught": ["component:python:beta"]})


class TaughtServerTest(TaughtCase):
    def serve(self, snap, payload):
        try:
            server = OverviewServer(0, payload, git=snap)
        except PermissionError:
            self.skipTest("sandbox blocks loopback sockets")
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def ask(self, server, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection(*server.server_address, timeout=10)
        self.addCleanup(conn.close)
        raw = None if body is None else json.dumps(body).encode()
        conn.request(method, path, raw, headers or ({"Content-Type": "application/json"} if raw else {}))
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, json.loads(data) if resp.getheader("Content-Type", "").startswith("application/json") else None

    def test_what_one_server_noted_the_next_server_marks_taught(self):
        first = self.serve(self.snap, self.payload)
        status, said = self.ask(first, "POST", "/taught", {"from": self.start, "to": self.end})
        self.assertEqual((status, said), (200, {"taught": ALL}))
        second, snap, payload = self.change("beta.py", "from helpers import shared\n\ndef main():\n    return shared() + 7\n", "feat: Seven")
        restarted = self.serve(snap, payload)  # as `lessons open` restarts the server for the next lesson
        status, found = self.ask(restarted, "GET", f"/changes.json?from={self.start}&to={second}")
        self.assertEqual(status, 200)
        self.assertEqual({p["name"]: p["taught"] and p["taught"]["at"] for p in found["parts"]},
                         {"alpha": self.end, "beta": None, "helpers.py": self.end, "go": self.end, "h.js": self.end})

    def test_a_review_on_a_commit_lessons_range_marks_what_that_lesson_taught(self):
        # #9351: one commit between reviews gives the review the commit lesson's own range; it is a lesson of its own.
        server = self.serve(self.snap, self.payload)
        self.assertEqual(self.ask(server, "POST", "/taught", {"from": self.start, "to": self.end})[1], {"taught": ALL})
        status, found = self.ask(server, "GET", f"/changes.json?from={self.start}&to={self.end}&review=daily")
        self.assertEqual(status, 200)
        self.assertTrue(all(p["taught"] for p in found["parts"]), found["parts"])
        status, found = self.ask(server, "GET", f"/changes.json?from={self.start}&to={self.end}")
        self.assertFalse(any(p["taught"] for p in found["parts"]), "the commit lesson itself still reads the same on reload")
        said = self.ask(server, "POST", "/taught", {"from": self.start, "to": self.end, "review": "daily"})
        self.assertEqual(said, (200, {"taught": []}), "nothing new to note")
        self.assertEqual(self.ask(server, "POST", "/taught", {"from": self.start, "to": self.end, "review": "<b>"})[0], 400)

    def test_a_part_noted_on_one_server_is_taught_on_the_next_and_outside_git_there_is_no_record(self):
        server = self.serve(self.snap, self.payload)
        self.assertEqual(self.ask(server, "POST", "/taught", {"part": "shared:python:helpers.py", "at": self.end}), (200, {"taught": ["shared:python:helpers.py"]}))
        self.assertEqual(self.ask(server, "POST", "/taught", {"part": "nope", "at": self.end})[0], 400)
        status, found = self.ask(self.serve(self.snap, self.payload), "GET", "/taught.json")
        self.assertEqual(status, 200)
        self.assertEqual([p for p, t in found["parts"].items() if t], ["shared:python:helpers.py"])
        self.assertEqual((found["at"], found["parts"]["shared:python:helpers.py"]["at"]), (self.end, self.end))
        _, snap, payload = self.change("beta.py", "from helpers import shared\n\ndef main():\n    return shared() + 7\n", "feat: Seven")
        status, said = self.ask(self.serve(snap, payload), "POST", "/taught", {"part": "component:python:beta", "at": self.end})
        self.assertEqual(status, 409, "a page left open from before the restart")
        self.assertIn("reload", said["error"])
        self.assertEqual(len(self.lines()), 1)
        outside = self.serve(None, self.payload)
        self.assertEqual(self.ask(outside, "GET", "/taught.json")[0], 404)
        self.assertEqual(self.ask(outside, "POST", "/taught", {"part": "shared:python:helpers.py"})[0], 404)

    def test_the_chart_and_its_lessons_name_the_commit_they_show(self):
        def at(server, path):
            conn = http.client.HTTPConnection(*server.server_address, timeout=10)
            self.addCleanup(conn.close)
            conn.request("GET", path)
            resp = conn.getresponse()
            resp.read()
            return resp.getheader("X-Meet-Your-Code-At")

        server = self.serve(self.snap, self.payload)
        self.assertEqual((at(server, "/overview.json"), at(server, "/teach.json")), (self.end, self.end))
        (self.root / "beta.py").write_text("from helpers import shared\n\ndef main():\n    return shared() + 90000\n")
        snap, payload = changes.snapshot(self.root), overview.build(self.root)
        edited = self.serve(snap, payload)  # drawn with uncommitted edits: no commit holds it, so none is named
        self.assertEqual((at(edited, "/overview.json"), at(edited, "/teach.json")), (None, None))
        status, found = self.ask(edited, "GET", "/taught.json")
        self.assertEqual((status, found["at"], found["error"]), (200, None, taught.UNCOMMITTED))
        self.assertFalse(any(found["parts"].values()))
        self.assertIsNone(at(self.serve(None, self.payload), "/overview.json"))

    def test_taught_is_refused_without_json_or_git_and_a_bad_range_says_why(self):
        server = self.serve(self.snap, self.payload)
        self.assertEqual(self.ask(server, "POST", "/taught", {"from": "x", "to": self.end})[0], 400)
        status, _ = self.ask(server, "POST", "/taught", {"from": self.start, "to": self.end}, {"Content-Type": "text/plain"})
        self.assertEqual(status, 403)
        self.assertEqual(self.ask(self.serve(None, self.payload), "POST", "/taught", {"from": self.start, "to": self.end})[0], 404)
        self.assertFalse((self.home / "taught.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
