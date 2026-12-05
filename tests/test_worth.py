"""Whether a change is worth a lesson (#9355): the parser's verdict on real commits in a temporary repository."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_changes import GIT_ENV, commit, git

from meet_your_code import worth

APP = '''\
"""The app."""
from flask import Flask
from helpers import shared

app = Flask(__name__)


@app.get("/")
def index():
    # the home page
    return "Hello" + shared()
'''
HELPERS = "def shared():\n    return 'x'\n\n\ndef other():\n    return 'y'\n"
SERVER_JS = '''\
import express from "express";
import { greet } from "./greet.js";
const app = express();
app.get("/", (req, res) => res.send(greet("Hello")));
export function start() {
  return app.listen(3000);
}
'''
PAGE_JSX = 'export function Page() {\n  return <h1 className="t">Welcome</h1>;\n}\n'


class WorthCase(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ, GIT_ENV))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        git(self.root, "init", "-q")
        files = {
            "app.py": APP, "helpers.py": HELPERS, "server.js": SERVER_JS, "page.jsx": PAGE_JSX,
            "greet.js": "export function greet(w) {\n  return w;\n}\n", "README.md": "demo\n",
            "tests/test_app.py": "def test_x():\n    assert True\n",
            "pyproject.toml": '[project]\nname = "demo"\ndependencies = ["flask"]\n',
        }
        for name, text in files.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(text)
        self.base = commit(self.root, "first")

    def change(self, files):
        """The verdict on one commit writing `files` ({path: text}) on top of the first."""
        for name, text in files.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(text)
        end = commit(self.root, "change")
        verdict = worth.classify(self.root, self.base, end)
        git(self.root, "reset", "-q", "--hard", self.base)
        return verdict

    def assertVerdict(self, files, weight, why):
        verdict = self.change(files)
        self.assertEqual(verdict["weight"], weight, verdict["reasons"])
        self.assertIn(why, [text for _, text in verdict["reasons"]])


class QuietChangesTest(WorthCase):
    def test_comments_and_formatting(self):
        edited = APP.replace("# the home page", "# the landing page").replace('"Hello" + shared()', '"Hello"  +  shared( )')
        self.assertVerdict({"app.py": edited.replace('"""The app."""', '"""The whole app."""')}, "code", "comments or formatting only: app.py")
        self.assertVerdict({"server.js": SERVER_JS.replace("const app", "// the app\nconst  app")}, "code", "comments or formatting only: server.js")

    def test_wording_and_copy(self):
        self.assertVerdict({"app.py": APP.replace('"Hello"', '"Hi there"')}, "code", "wording only: app.py")
        self.assertVerdict({"page.jsx": PAGE_JSX.replace("Welcome", "Welcome back")}, "code", "wording only: page.jsx")
        self.assertVerdict({"server.js": SERVER_JS.replace('"Hello"', "'Hi there'")}, "code", "wording only: server.js")

    def test_a_rename(self):
        renamed = HELPERS.replace("def other", "def another")
        self.assertVerdict({"helpers.py": renamed}, "code", "renamed other to another in helpers.py")

    def test_tests_docs_config_and_dev_packages(self):
        self.assertVerdict({"tests/test_app.py": "def test_y():\n    assert 1\n"}, "", "tests only: tests/test_app.py")
        self.assertVerdict({"README.md": "a demo\n", "notes.txt": "x\n"}, "", "docs or wording: README.md")
        dev = '[project]\nname = "demo"\ndependencies = ["flask"]\n[dependency-groups]\ndev = ["pytest"]\n'
        self.assertVerdict({"pyproject.toml": dev}, "", "config with no new package or command: pyproject.toml")

    def test_a_changed_value_inside_a_function(self):
        self.assertVerdict({"helpers.py": HELPERS.replace("return 'x'", "return 'x' * 2")}, "code", "changed code inside existing functions: helpers.py")


class WorthTeachingTest(WorthCase):
    def test_a_new_part_route_or_page_is_big(self):
        self.assertVerdict({"billing.py": "def total(items):\n    return sum(items)\n"}, "big", "new part: billing.py")
        routed = APP + '\n\n@app.post("/signup")\ndef signup():\n    return "ok"\n'
        self.assertVerdict({"app.py": routed}, "big", "new route: POST /signup in app.py")
        js = SERVER_JS + 'app.post("/api/items", (req, res) => res.json([]));\n'
        self.assertVerdict({"server.js": js}, "big", "new route: POST /api/items in server.js")
        self.assertVerdict({"templates/about.html": "<h1>About</h1>\n"}, "big", "new page: templates/about.html")
        command = '[project]\nname = "demo"\ndependencies = ["flask"]\n[project.scripts]\ndemo = "app:index"\n'
        self.assertVerdict({"pyproject.toml": command}, "big", "new command: demo (pyproject.toml)")

    def test_secrets_input_and_login_are_big(self):
        secret = HELPERS + "\n\ndef key():\n    import os\n    return os.environ['API_KEY']\n"
        self.assertVerdict({"helpers.py": secret}, "big", "helpers.py now reads a secret or setting from the environment")
        asked = HELPERS.replace("return 'y'", "return input('name? ')")
        self.assertVerdict({"helpers.py": asked}, "big", "helpers.py now takes user input")
        login = "from flask_login import login_user\n" + APP
        self.assertVerdict({"app.py": login}, "big", "login or payments code: flask_login in app.py")

    def test_a_new_function_is_behaviour(self):
        self.assertVerdict({"helpers.py": HELPERS + "\n\ndef third():\n    return 'z'\n"}, "behaviour", "new function: third in helpers.py")
        js = SERVER_JS + "export function stop(server) {\n  server.close();\n}\n"
        self.assertVerdict({"server.js": js}, "behaviour", "new function: stop in server.js")

    def test_changed_calls_between_parts_are_behaviour(self):
        self.assertVerdict({"app.py": APP.replace("from helpers import shared", "from helpers import shared, other").replace("shared()", "other()")},
                           "behaviour", "calls between parts changed: other, shared in app.py")
        # A call to the standard library is not a call between parts.
        self.assertVerdict({"helpers.py": HELPERS.replace("return 'x'", "return str(len('x'))")}, "code", "changed code inside existing functions: helpers.py")

    def test_a_new_package_or_service_is_behaviour_once(self):
        fetch = HELPERS + "\n\ndef fetch():\n    return 'https://api.weather.example.net/today'\n"
        self.assertVerdict({"helpers.py": "import requests\n" + fetch}, "behaviour", "new outside package: requests in helpers.py")
        self.assertIn("new outside service: api.weather.example.net in helpers.py", [w for _, w in self.change({"helpers.py": fetch})["reasons"]])
        reasons = [w for _, w in self.change({"helpers.py": "from flask import jsonify\n" + HELPERS})["reasons"]]
        self.assertNotIn("new outside package: flask in helpers.py", reasons, "app.py imported flask already")
        dep = '[project]\nname = "demo"\ndependencies = ["flask", "stripe"]\n'
        self.assertVerdict({"pyproject.toml": dep}, "behaviour", "new outside package: stripe (pyproject.toml)")

    def test_a_new_failure_path_is_behaviour(self):
        failing = HELPERS.replace("return 'y'", "raise ValueError('no')")
        self.assertVerdict({"helpers.py": failing}, "behaviour", "new failure path (raise/throw or except/catch) in helpers.py")
        js = SERVER_JS.replace("return app.listen(3000);", "try {\n    return app.listen(3000);\n  } catch (e) {\n    return null;\n  }")
        self.assertVerdict({"server.js": js}, "behaviour", "new failure path (raise/throw or except/catch) in server.js")

    def test_code_the_parser_cannot_read_is_taught(self):
        self.assertVerdict({"helpers.py": "def broken(:\n"}, "behaviour", "the parser could not read helpers.py, so it is taught")


class ThresholdTest(WorthCase):
    def test_each_threshold(self):
        cases = {
            "big": self.change({"billing.py": "def total():\n    return 0\n"}),
            "behaviour": self.change({"helpers.py": HELPERS + "\n\ndef third():\n    return 'z'\n"}),
            "code": self.change({"app.py": APP.replace('"Hello"', '"Hi"')}),
            "": self.change({"README.md": "more\n"}),
        }
        expected = {
            "big": {"big"},
            "behaviour": {"big", "behaviour"},
            "everything": {"big", "behaviour", "code"},
        }
        for threshold, teaching in expected.items():
            for weight, verdict in cases.items():
                with self.subTest(threshold=threshold, weight=weight):
                    self.assertEqual(verdict["weight"], weight)
                    self.assertEqual(worth.teaches(verdict, threshold), weight in teaching)
        self.assertEqual(worth.DEFAULT, "behaviour")

    def test_a_quiet_change_is_noted_for_the_review(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        verdict = {"weight": "code", "reasons": [("code", "wording only: app.py")]}
        with mock.patch.dict(os.environ, {"MEET_YOUR_CODE_HOME": str(home)}):
            worth.note_quiet(self.root, "a" * 40, "b" * 40, verdict, "behaviour")
            worth.note_quiet(self.root, "b" * 40, "c" * 40, verdict, "behaviour")
        lines = [json.loads(line) for line in (home / "quiet.jsonl").read_text().splitlines()]
        self.assertEqual(len(lines), 2)
        self.assertEqual({k: lines[0][k] for k in ("repo", "from", "to", "threshold", "weight", "reasons")}, {
            "repo": str(self.root.resolve()), "from": "a" * 40, "to": "b" * 40, "threshold": "behaviour",
            "weight": "code", "reasons": ["wording only: app.py"],
        })

    def test_only_commit_ids_are_classified(self):
        with self.assertRaises(worth.PlanError):
            worth.classify(self.root, "HEAD", self.base)


class KindTest(unittest.TestCase):
    def test_paths(self):
        for path, kind in {
            "app.py": "python", "src/a/b.ts": "javascript", "web/Page.jsx": "javascript", "tests/test_a.py": "test",
            "a_test.py": "test", "x.test.js": "test", "src/__tests__/x.js": "test", "README.md": "docs",
            "site/a.css": "style", "index.html": "page", "pyproject.toml": "manifest", "package.json": "manifest",
            "requirements-dev.txt": "manifest", "uv.lock": "lock", "node_modules/x/a.js": "other",
            "dist/a.py": "other", ".github/x.py": "other", "types.d.ts": "other", "Dockerfile": "other",
        }.items():
            with self.subTest(path=path):
                self.assertEqual(worth.kind(path), kind)


if __name__ == "__main__":
    unittest.main()
