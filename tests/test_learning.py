"""The learning log (#9327): one line per merge question, answered or skipped, written through the local server."""

import fcntl
import http.client
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from meet_your_code import changes, learning
from meet_your_code.server import OverviewServer
from test_changes import MergeCase, commit


class LearningLogTest(MergeCase):
    def setUp(self):
        super().setUp()
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())) / "nested" / "home"
        self.enterContext(mock.patch.dict(os.environ, {"MEET_YOUR_CODE_HOME": str(self.home)}))
        self.log = self.home / "learning-log.jsonl"
        self.server = self.serve(self.snap)
        self.qid = "component:python:alpha"

    def serve(self, snap):
        try:
            server = OverviewServer(0, self.payload, git=snap)
        except PermissionError:
            self.skipTest("sandbox blocks loopback sockets")
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def post(self, body, server=None, headers=None):
        server = server or self.server
        conn = http.client.HTTPConnection(*server.server_address, timeout=10)
        self.addCleanup(conn.close)
        raw = json.dumps(body).encode()
        conn.request("POST", "/lesson-log", raw, headers or {"Content-Type": "application/json"})
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read() or b"null") if resp.getheader("Content-Type", "").startswith("application/json") else None

    def changes_json(self, start=None, end=None):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=10)
        self.addCleanup(conn.close)
        conn.request("GET", f"/changes.json?from={start or self.start}&to={end or self.end}")
        return json.loads(conn.getresponse().read())

    def body(self, **extra):
        return {"from": self.start, "to": self.end, "question_id": self.qid, "outcome": "skipped", **extra}

    def lines(self):
        return [json.loads(line) for line in self.log.read_text().split("\n") if line]

    def test_an_answer_is_coached_and_logged_as_one_line_with_counts_and_no_code(self):
        status, said = self.post(self.body(outcome="answered", answer="  alpha doubles what the shared helper returns  "))
        self.assertEqual(status, 200)
        self.assertEqual(said["check"]["question_id"], self.qid, "the same teach-back check as Practice your answer")
        self.assertEqual(said["asked"]["outcome"], "answered")
        [line] = self.lines()
        self.assertEqual(
            set(line), {"date", "repo", "from", "to", "component", "question_id", "question", "outcome", "answer", "coaching"}
        )
        self.assertEqual((line["repo"], line["from"], line["to"]), (str(self.root.resolve()), self.start, self.end))
        self.assertEqual(line["component"], {"kind": "component", "language": "python", "name": "alpha"})
        self.assertEqual((line["question"], line["answer"]), ("What is alpha for?", "alpha doubles what the shared helper returns"))
        coaching = line["coaching"]
        self.assertEqual((coaching["source"], coaching["verdict"]), ("curriculum", "not_checked"))  # offline: Mock
        for field in ("right", "missed", "wrong", "named"):
            self.assertIsInstance(coaching[field], int)
        self.assertEqual(coaching["missed"], len(said["check"]["missed"]))
        self.assertRegex(line["date"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$")
        text = self.log.read_text()
        for code in ("return shared", "def main", "shared() * 2", "lines", said["check"]["what_the_code_does"]):
            self.assertNotIn(code, text, "the log keeps counts, never the code or the coaching's words about it")

    def test_a_skip_is_one_line_with_no_answer_or_coaching(self):
        status, said = self.post(self.body())
        self.assertEqual((status, said["check"], said["asked"]["outcome"]), (200, None, "skipped"))
        [line] = self.lines()
        self.assertEqual(line["outcome"], "skipped")
        self.assertNotIn("answer", line)
        self.assertNotIn("coaching", line)

    def test_each_bad_request_is_refused_and_writes_nothing(self):
        bad = {
            "short commit": self.body(**{"from": self.start[:12]}),
            "commit with a path": self.body(to=f"../{self.end[3:]}"),
            "missing commit": {k: v for k, v in self.body().items() if k != "to"},
            "unknown question": self.body(question_id="../../etc/passwd"),
            "a question, not a part lesson": self.body(question_id="secrets"),
            "outcome": self.body(outcome="maybe"),
            "answered without words": self.body(outcome="answered", answer="   "),
            "answer not text": self.body(outcome="answered", answer=["x"]),
            "answer too long": self.body(outcome="answered", answer="x" * (learning.MAX_ANSWER + 1)),
            "skip carrying words": self.body(answer="sneaky"),
        }
        for why, body in bad.items():
            with self.subTest(why):
                status, said = self.post(body)
                self.assertEqual(status, 400)
                self.assertIsInstance(said["error"], str)
        for headers in ({"Content-Type": "text/plain"}, {"Content-Type": "application/json", "Origin": "http://evil.example"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.post(self.body(), headers=headers)[0], 403)
        self.assertFalse(self.home.exists(), "nothing written, not even the folder")

    def test_the_log_only_grows_and_one_merge_is_asked_once(self):
        self.post(self.body())
        first = self.log.read_bytes()
        status, said = self.post(self.body(outcome="answered", answer="again"))
        self.assertEqual(status, 409, "the same merge is not asked twice")
        self.assertEqual(said["asked"]["outcome"], "skipped", "the refusal says how it went")
        self.assertEqual(self.log.read_bytes(), first)
        (self.root / "beta.py").write_text("def main():\n    return 3\n")
        later = commit(self.root, "second merge")
        # The next merge restarts the server on the newer code; a tab left from the first merge is refused.
        newer = self.serve(changes.snapshot(self.root))
        status, said = self.post(self.body(outcome="answered", answer="old tab", **{"from": self.end, "to": self.end}), server=newer)
        self.assertEqual(status, 409)
        self.assertIn("earlier merge", said["error"])
        self.assertEqual(self.post(self.body(**{"from": self.end, "to": later}, outcome="answered", answer="b"), server=newer)[0], 200)
        text = self.log.read_bytes()
        self.assertTrue(text.startswith(first), "earlier lines are never rewritten")
        self.assertEqual(text.count(b"\n"), 2)

    def test_an_answer_with_unicode_line_separators_is_read_back(self):
        answer = "it doubles then returns\u0085done \U0001f600"
        self.assertEqual(self.post(self.body(outcome="answered", answer=answer))[0], 200)
        self.assertEqual(self.changes_json()["asked"]["outcome"], "answered")
        self.assertEqual(self.post(self.body())[0], 409, "still one question per merge")
        self.assertEqual(self.lines()[0]["answer"], answer)

    def test_a_line_an_earlier_crash_left_unfinished_does_not_swallow_the_next(self):
        self.home.mkdir(parents=True)
        self.log.write_bytes(b'{"date": "x", "repo": "/r", "fr')  # cut off mid-line
        self.assertEqual(self.post(self.body())[0], 200)
        self.assertEqual(self.changes_json()["asked"]["outcome"], "skipped")
        self.assertTrue(self.log.read_bytes().startswith(b'{"date": "x", "repo": "/r", "fr\n'), "the fragment is kept, ended")

    def test_another_server_holding_the_log_makes_this_one_wait_then_see_its_line(self):
        self.home.mkdir(parents=True)
        other = open(self.log, "a")  # another process's server, mid-save
        self.addCleanup(other.close)
        fcntl.flock(other, fcntl.LOCK_EX)
        done = []
        waiting = threading.Thread(target=lambda: done.append(self.post(self.body())))
        waiting.start()
        waiting.join(0.5)
        self.assertEqual(done, [], "no check or write while the other server holds the log")
        other.write(json.dumps({"repo": str(self.root.resolve()), "from": self.start, "to": self.end, "outcome": "answered"}) + "\n")
        other.flush()
        fcntl.flock(other, fcntl.LOCK_UN)
        waiting.join(10)
        self.assertEqual(done[0][0], 409, "it reads the other server's line before deciding")
        self.assertEqual(len(self.lines()), 1)

    def test_an_answer_is_coached_offline_even_when_a_model_is_set_up(self):
        refuse = mock.Mock(side_effect=AssertionError("a model was asked"))
        self.enterContext(mock.patch("meet_your_code.connections.ClaudeCLI.__call__", refuse))
        self.enterContext(mock.patch("meet_your_code.connections.OpenRouter.__call__", refuse))
        for setting in ("claude", "1"):
            with self.subTest(setting=setting), mock.patch.dict(os.environ, {"MEET_YOUR_CODE_MODEL": setting}):
                status, said = self.post(self.body(outcome="answered", answer="alpha doubles it"))
                self.assertEqual(status, 200)
                self.assertEqual(said["check"]["source"], "curriculum")
                self.log.write_text("")  # the same merge again, for the next setting
        refuse.assert_not_called()

    def test_the_log_lives_under_meet_your_code_home_else_the_home_folder(self):
        self.assertEqual(learning.log_path(), self.log)
        with mock.patch.dict(os.environ, {"MEET_YOUR_CODE_HOME": ""}), mock.patch.object(Path, "home", return_value=Path("/u")):
            self.assertEqual(learning.log_path(), Path("/u/.meet-your-code/learning-log.jsonl"))
        self.post(self.body())
        self.assertEqual(self.home.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.log.stat().st_mode & 0o777, 0o600)

    def test_changes_json_reads_back_how_the_merge_question_went(self):
        found = self.changes_json()
        self.assertEqual((found["from"], found["to"], found["asked"]), (self.start, self.end, None))
        self.home.mkdir(parents=True)
        self.log.write_text("not json\n[1]\n")  # broken lines from elsewhere are passed over
        self.post(self.body(outcome="answered", answer="it doubles"))
        asked = self.changes_json()["asked"]
        self.assertEqual(asked["outcome"], "answered")
        self.assertEqual(asked, {"outcome": "answered", "question": "What is alpha for?"}, "only what the page shows")
        self.assertIsNone(self.changes_json(self.end, self.start)["asked"], "another range was not asked")

    def test_an_unreadable_log_is_said_on_the_page_not_a_failed_merge(self):
        self.home.mkdir(parents=True)
        self.log.mkdir()  # a folder where the log should be
        found = self.changes_json()
        self.assertIn("could not read the learning log", found["asked"]["error"])
        self.assertEqual([p["name"] for p in found["parts"]], ["alpha", "helpers.py", "go", "h.js"])
        status, said = self.post(self.body())
        self.assertEqual(status, 500)
        self.assertIn("learning log", said["error"])

    def test_without_git_there_is_no_log_endpoint(self):
        for snap in (None, {"error": "git failed"}):
            with self.subTest(snap=snap):
                self.assertEqual(self.post(self.body(), server=self.serve(snap))[0], 404)
        self.assertFalse(self.home.exists())


if __name__ == "__main__":
    unittest.main()
