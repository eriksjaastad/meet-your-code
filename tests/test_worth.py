"""Whether a change is worth a lesson (#9355): the parser's verdict on real commits in a temporary repository."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_changes import GIT_ENV, commit, git

from meet_your_code import changes, overview, worth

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
AUTH = '''\
import os

import jwt
import stripe
from flask_login import login_required

from app import app


@app.route("/pay", methods=["POST"])
@login_required
def pay():
    stripe.Charge.create(amount=100, currency="usd")
    return "Paid, thank you"


def token(text):
    return jwt.decode(text, os.environ["SECRET"], algorithms=["HS256"])
'''
SVC = 'API_URL = "https://one.example.net/v1"\n\n\ndef fetch(get):\n    return get(API_URL)\n'
CJS = "exports.a = function () {\n  return 1;\n};\n"
USES_JS = 'import * as lib from "./greet.js";\nexport function go() {\n  return lib.greet(1);\n}\n'
WIDGET_JS ="export class Widget {\n  draw() {\n    return 1;\n  }\n}\n"
JOBS = '''\
from a_mod import run


def nightly():
    if run():
        raise RuntimeError("a failed")
    return run()


def weekly():
    return 7
'''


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
            "auth.py": AUTH, "widget.js": WIDGET_JS, "jobs.py": JOBS,
            "a_mod.py": "def run():\n    return 'a'\n", "b_mod.py": "def run():\n    return 'b'\n\n\ndef start():\n    return 'B'\n",
            "svc.py": SVC, "cjs.js": CJS, "uses.js": USES_JS, "tests/helper.py": "def make():\n    return 1\n",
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
        self.assertVerdict({"helpers.py": secret}, "big", "helpers.py now reads a secret or setting from the environment: os.environ[API_KEY]")
        asked = HELPERS.replace("return 'y'", "return input('name? ')")
        self.assertVerdict({"helpers.py": asked}, "big", "helpers.py now takes user input: input()")
        login = "from flask_login import login_user\n" + APP
        self.assertVerdict({"app.py": login}, "big", "login or payments code: flask_login in app.py")

    def test_a_new_function_is_behaviour(self):
        self.assertVerdict({"helpers.py": HELPERS + "\n\ndef third():\n    return 'z'\n"}, "behaviour", "new function: third in helpers.py")
        js = SERVER_JS + "export function stop(server) {\n  server.close();\n}\n"
        self.assertVerdict({"server.js": js}, "behaviour", "new function: stop in server.js")

    def test_changed_calls_between_parts_are_behaviour(self):
        self.assertVerdict({"app.py": APP.replace("from helpers import shared", "from helpers import shared, other").replace("shared()", "other()")},
                           "behaviour", "calls between parts changed: helpers:other, helpers:shared in app.py")
        # A call to the standard library is not a call between parts.
        self.assertVerdict({"helpers.py": HELPERS.replace("return 'x'", "return str(len('x'))")}, "code", "changed code inside existing functions: helpers.py")

    def test_a_new_package_or_service_is_behaviour_once(self):
        fetch = HELPERS + "\n\ndef fetch(get):\n    return get('https://api.weather.example.net/today')\n"
        self.assertVerdict({"helpers.py": "import requests\n" + fetch}, "behaviour", "new outside package: requests in helpers.py")
        self.assertIn("new outside service: api.weather.example.net in helpers.py", [w for _, w in self.change({"helpers.py": fetch})["reasons"]])
        reasons = [w for _, w in self.change({"helpers.py": "from flask import jsonify\n" + HELPERS})["reasons"]]
        self.assertNotIn("new outside package: flask in helpers.py", reasons, "app.py imported flask already")
        dep = '[project]\nname = "demo"\ndependencies = ["flask", "stripe"]\n'
        self.assertVerdict({"pyproject.toml": dep}, "behaviour", "new outside package: stripe (pyproject.toml)")

    def test_a_new_failure_path_is_behaviour(self):
        failing = HELPERS.replace("return 'y'", "raise ValueError('no')")
        self.assertVerdict({"helpers.py": failing}, "behaviour", "new failure path (raise/throw or except/catch) in other (helpers.py)")
        js = SERVER_JS.replace("return app.listen(3000);", "try {\n    return app.listen(3000);\n  } catch (e) {\n    return null;\n  }")
        self.assertVerdict({"server.js": js}, "behaviour", "new failure path (raise/throw or except/catch) in start (server.js)")

    def test_code_the_parser_cannot_read_is_taught(self):
        self.assertVerdict({"helpers.py": "def broken(:\n"}, "behaviour", "the parser could not read helpers.py, so it is taught")


class ReviewCasesTest(WorthCase):
    """Codex round 1 on PR #96: changes the first classifier missed or taught wrongly."""

    def test_changed_login_payments_and_secret_code_is_big(self):
        why = "changed code that handles login, secrets or user input: pay in auth.py"
        self.assertVerdict({"auth.py": AUTH.replace("@login_required\n", "")}, "big", why)
        self.assertVerdict({"auth.py": AUTH.replace("amount=100", "amount=1")}, "big", why)
        self.assertVerdict({"auth.py": AUTH.replace('algorithms=["HS256"]', 'options={"verify_signature": False}')}, "big",
                           "changed code that handles login, secrets or user input: token in auth.py")
        self.assertVerdict({"auth.py": AUTH + '\nDEBUG = os.environ.get("DEBUG")\n'}, "big",
                           "auth.py now reads a secret or setting from the environment: os.environ.get[DEBUG]")
        posted = HELPERS + "\n\ndef save():\n    from flask import request\n    return request.json\n"
        self.assertVerdict({"helpers.py": posted}, "big", "helpers.py now takes user input: request.json")
        # Its wording is still only wording.
        self.assertVerdict({"auth.py": AUTH.replace("Paid, thank you", "Thanks!")}, "code", "wording only: auth.py")

    def test_nested_functions_methods_and_routes_in_a_factory(self):
        nested = HELPERS.replace("    return 'y'\n", "    def inner():\n        return 'y'\n    return inner()\n")
        self.assertVerdict({"helpers.py": nested}, "behaviour", "new function: other.inner in helpers.py")
        conditional = HELPERS + "\n\nif True:\n    def maybe():\n        return 1\n"
        self.assertVerdict({"helpers.py": conditional}, "behaviour", "new function: maybe in helpers.py")
        method = WIDGET_JS.replace("  draw() {", "  size() {\n    return 2;\n  }\n  draw() {")
        self.assertVerdict({"widget.js": method}, "behaviour", "new function: Widget.size in widget.js")
        factory = HELPERS + '\n\ndef create(app):\n    @app.get("/health")\n    def health():\n        return "ok"\n    return app\n'
        self.assertVerdict({"helpers.py": factory}, "big", "new route: GET /health in helpers.py")

    def test_more_route_forms(self):
        self.assertVerdict({"app.py": APP + '\napp.add_url_rule("/home", view_func=index)\n'}, "big", "new route: ROUTE /home in app.py")
        self.assertVerdict({"urls.py": 'from django.urls import path\nfrom views import home\nurlpatterns = [path("new/", home)]\n'},
                           "big", "new route: PATH /new/ in urls.py")
        self.assertVerdict({"auth.py": AUTH.replace('methods=["POST"]', 'methods=["GET", "POST"]')}, "big", "new route: GET,POST /pay in auth.py")

    def test_calls_follow_the_import_not_the_spelling(self):
        self.assertVerdict({"jobs.py": JOBS.replace("from a_mod import run", "from b_mod import run")}, "behaviour",
                           "calls between parts changed: a_mod:run, b_mod:run in jobs.py")
        self.assertVerdict({"jobs.py": JOBS + "\nrun()\n"}, "behaviour", "calls between parts changed: a_mod:run in jobs.py")
        verdict = self.change({"a_mod.py": "def start():\n    return 'a'\n", "jobs.py": JOBS.replace("run", "start")})
        self.assertEqual(verdict["weight"], "code", verdict["reasons"])  # a rename and its callers

    def test_an_address_in_prose_is_not_a_service(self):
        documented = HELPERS.replace("def shared():\n", 'def shared():\n    """See https://docs.python.org/3/."""\n')
        self.assertVerdict({"helpers.py": documented}, "code", "comments or formatting only: helpers.py")
        linked = PAGE_JSX.replace('<h1 className="t">Welcome</h1>', '<a href="https://help.example.net/">Welcome</a>')
        self.assertEqual(self.change({"page.jsx": linked})["weight"], "code")
        called = HELPERS + "\n\ndef fetch(get):\n    return get('https://api.example.net/x')\n"
        self.assertIn("new outside service: api.example.net in helpers.py", [w for _, w in self.change({"helpers.py": called})["reasons"]])

    def test_a_failure_path_moved_to_another_function_is_new(self):
        moved = JOBS.replace('    if run():\n        raise RuntimeError("a failed")\n', "").replace(
            "    return 7\n", '    if not run():\n        raise RuntimeError("no")\n    return 7\n')
        self.assertVerdict({"jobs.py": moved}, "behaviour", "new failure path (raise/throw or except/catch) in weekly (jobs.py)")

    def test_a_test_fixtures_manifest_is_a_test(self):
        self.assertVerdict({"tests/fixtures/package.json": '{"dependencies": {"left-pad": "1"}}'}, "", "tests only: tests/fixtures/package.json")


class VerifyCasesTest(WorthCase):
    """Codex's verify round on PR #96: regressions and cases still open after round 1."""

    def test_aliased_and_module_level_secret_reads(self):
        aliased = "import os as system\n" + HELPERS + "\n\ndef key():\n    return system.getenv('KEY')\n"
        self.assertVerdict({"helpers.py": aliased}, "big", "helpers.py now reads a secret or setting from the environment: os.getenv[KEY]")
        renamed = "from os import getenv as get\n" + HELPERS + "\n\ndef key():\n    return get('KEY')\n"
        self.assertVerdict({"helpers.py": renamed}, "big", "helpers.py now reads a secret or setting from the environment: os.getenv[KEY]")
        client = AUTH + '\nCLIENT = stripe.StripeClient("sk_test")\n'
        self.assertVerdict({"auth.py": client}, "big", "changed code that handles login, secrets or user input: code outside any function in auth.py")

    def test_a_constant_address_change_is_a_new_service_and_printed_help_is_not(self):
        self.assertVerdict({"svc.py": SVC.replace("one.example.net", "two.example.net")}, "behaviour", "new outside service: two.example.net in svc.py")
        helped = HELPERS.replace("    return 'y'\n", "    print('see https://docs.python.org/3/')\n    return 'y'\n")
        self.assertEqual(self.change({"helpers.py": helped})["weight"], "code")

    def test_a_rename_elsewhere_does_not_hide_a_real_rewiring(self):
        verdict = self.change({"a_mod.py": "def start():\n    return 'a'\n", "jobs.py": JOBS.replace("from a_mod import run", "from b_mod import start").replace("run()", "start()")})
        self.assertIn("calls between parts changed: a_mod:run, b_mod:start in jobs.py", [w for _, w in verdict["reasons"]])
        self.assertVerdict({"uses.js": USES_JS.replace("lib.greet", "lib . greet")}, "code", "comments or formatting only: uses.js")

    def test_commonjs_functions(self):
        self.assertVerdict({"cjs.js": CJS + "exports.b = function () {\n  return 2;\n};\n"}, "behaviour", "new function: b in cjs.js")
        self.assertVerdict({"cjs.js": CJS + "module.exports = { c: function () {\n  return 3;\n} };\n"}, "behaviour", "new function: c in cjs.js")

    def test_lookups_are_not_routes_and_keyword_rules_are(self):
        for files in ({"helpers.py": HELPERS + "\n\ndef find(look):\n    return look.get('/key')\n"},
                      {"greet.js": 'const m = new Map();\nexport function greet(w) {\n  return m.get("/key") || w;\n}\n'}):
            reasons = [w for _, w in self.change(files)["reasons"]]
            self.assertFalse([w for w in reasons if w.startswith("new route")], reasons)
        refund = AUTH + '\n\n@app.route(rule="/refund")\ndef refund():\n    return "no"\n'
        self.assertVerdict({"auth.py": refund}, "big", "new route: ROUTE /refund in auth.py")

    def test_failure_conditions_and_assertions(self):
        self.assertVerdict({"jobs.py": JOBS.replace("    if run():", "    if not run():")}, "behaviour",
                           "new failure path (raise/throw or except/catch) in nightly (jobs.py)")
        self.assertVerdict({"jobs.py": JOBS.replace("a failed", "a broke")}, "code", "wording only: jobs.py")
        self.assertVerdict({"jobs.py": JOBS.replace("    return 7\n", "    assert run()\n    return 7\n")}, "behaviour",
                           "new failure path (raise/throw or except/catch) in weekly (jobs.py)")

    def test_tests_by_name_and_a_test_moved_into_the_code(self):
        self.assertVerdict({"app_test.js": "test('x', () => {});\n"}, "", "tests only: app_test.js")
        (self.root / "tests" / "helper.py").rename(self.root / "helper.py")
        self.assertVerdict({}, "big", "new part: helper.py")


class PostVerifyReviewTest(WorthCase):
    """The fresh code-reviewer on 8e5d5b4."""

    def test_a_rename_in_an_index_init_or_dotted_file_with_its_callers_is_a_rename(self):
        for lib, importer, spec in (
            ("utils/index.js", "app2.js", "./utils"), ("foo.service.ts", "app3.ts", "./foo.service"),
        ):
            with self.subTest(lib=lib):
                (self.root / lib).parent.mkdir(parents=True, exist_ok=True)
                (self.root / lib).write_text("export function f() {\n  return 1;\n}\n")
                (self.root / importer).write_text(f'import {{ f }} from "{spec}";\nexport function go() {{\n  return f();\n}}\n')
                base, self.base = self.base, commit(self.root, "lib")
                verdict = self.change({lib: "export function g() {\n  return 1;\n}\n",
                                       importer: f'import {{ g }} from "{spec}";\nexport function go() {{\n  return g();\n}}\n'})
                self.assertEqual(verdict["weight"], "code", verdict["reasons"])
                self.base = base
                git(self.root, "reset", "-q", "--hard", base)
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "__init__.py").write_text("def f():\n    return 1\n")
        (self.root / "use_pkg.py").write_text("from pkg import f\n\n\ndef go():\n    return f()\n")
        self.base = commit(self.root, "pkg")
        verdict = self.change({"pkg/__init__.py": "def g():\n    return 1\n", "use_pkg.py": "from pkg import g\n\n\ndef go():\n    return g()\n"})
        self.assertEqual(verdict["weight"], "code", verdict["reasons"])

    def test_more_route_receivers_and_registrations(self):
        for line in ("fastify.get('/x', h);", "this.router.get('/x', h);", "userRoutes.post('/x', h);"):
            with self.subTest(line=line):
                verdict = self.change({"greet.js": "export function greet(w) {\n  return w;\n}\n" + line + "\n"})
                self.assertEqual(verdict["weight"], "big", verdict["reasons"])
        self.assertVerdict({"app.py": APP + "\napp.add_api_route('/items', index)\n"}, "big", "new route: ADD_API_ROUTE /items in app.py")

    def test_an_assigned_help_text_with_an_address_is_copy_and_an_address_constant_is_a_service(self):
        for name, text in (("helpers.py", HELPERS + "\nHELP = 'See https://docs.example.org/guide'\n"),
                           ("greet.js", "export function greet(w) {\n  return w;\n}\nconst HELP = 'See https://docs.example.org/guide';\n")):
            with self.subTest(name=name):
                self.assertNotIn("new outside service", " ".join(w for _, w in self.change({name: text})["reasons"]))
        self.assertVerdict({"helpers.py": HELPERS + "\nAPI: str = 'https://api.example.net/v2'\n"}, "behaviour",
                           "new outside service: api.example.net in helpers.py")
        for value in ("{'pay': 'https://api.foo.com/v1'}", "f'https://api.foo.com/{shared}'", "['https://api.foo.com/v1']",
                      "'https://api.foo.com' + '/v1'"):
            with self.subTest(value=value):
                self.assertIn("new outside service: api.foo.com in helpers.py",
                              [w for _, w in self.change({"helpers.py": HELPERS + f"\nU = {value}\n"})["reasons"]])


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


AUTH_TS = '''\
import { NextAuthOptions } from "next-auth"
import GitHubProvider from "next-auth/providers/github"

export const authOptions: NextAuthOptions = {
  providers: [GitHubProvider({ clientId: process.env.GITHUB_CLIENT_ID })],
  callbacks: {
    async session({ token, session }) {
      return session
    },
  },
}
'''
SIGN_IN = '''\
  callbacks: {
    async signIn({ user }) {
      const allowed = process.env.ALLOWED_EMAIL_DOMAIN
      if (!allowed) {
        return true
      }
      return !!user.email?.toLowerCase().endsWith(`@${allowed.toLowerCase()}`)
    },
'''
PAGE_TSX = 'import { authOptions } from "../lib/auth"\nexport default function Page() {\n  return <p>{String(authOptions)}</p>\n}\n'


class ChangedNamesTest(WorthCase):
    def test_a_changed_function_says_what_it_no_longer_and_now_uses(self):
        """#9492, PR #105's shape: main dropped the fallback to an old default plan path."""
        cli = ('from pathlib import Path\n\nPLAN = Path("p")\n{old}\n\ndef main(plan=PLAN):\n'
               '{body}    return plan.read_text()\n')
        (self.root / "cli.py").write_text(cli.format(
            old='OLD_PLAN = Path("o")\n', body="    if not PLAN.exists() and OLD_PLAN.exists():\n        plan = OLD_PLAN\n"))
        start = commit(self.root, "fallback")
        self.assertEqual(worth.classify(self.root, self.base, start)["added"], ["cli.py"])
        (self.root / "cli.py").write_text(cli.format(old="", body=""))
        end = commit(self.root, "drop it")
        verdict = worth.classify(self.root, start, end)
        self.assertEqual(verdict["added"], [])
        [main] = verdict["files"]["cli.py"]["functions"]
        # OLD_PLAN covers OLD_PLAN.exists; the parameter plan and plan.read_text are its own, never listed.
        self.assertEqual((main["name"], main["how"], main["gone"], main["added"]), ("main", "changed", ["OLD_PLAN", "PLAN.exists"], []))

    def test_only_names_worth_teaching_are_listed(self):
        """#9492: never a parameter, a local or a builtin ("a", "path", "len"); the module's names, imports and
        attributes on them, and self's, are."""
        before = ('import os\nfrom pathlib import Path\n\nLIMIT = 3\n\n\nclass Box:\n    def keep(self, path):\n'
                  '        a = len(path)\n        return a\n')
        after = ('import os\nfrom pathlib import Path\n\nLIMIT = 3\n\n\nclass Box:\n    def keep(self, path):\n'
                 '        a = min(len(path), LIMIT)\n        self.size = a\n        return Path(path).exists() and os.getcwd()\n')
        (self.root / "box.py").write_text(before)
        start = commit(self.root, "box")
        (self.root / "box.py").write_text(after)
        end = commit(self.root, "keep more")
        keep = next(f for f in worth.classify(self.root, start, end)["files"]["box.py"]["functions"] if f["name"] == "Box.keep")
        self.assertEqual(keep["added"], ["LIMIT", "Path", "os.getcwd", "self.size"])
        self.assertEqual(keep["gone"], [])

    def test_a_removed_definition_and_a_removed_file_are_listed(self):
        """#9492: a merge that only deletes a function still says so, and a deleted file lists what it held."""
        (self.root / "gone.py").write_text("def one():\n    return 1\n\n\nclass Two:\n    def three(self):\n        return 3\n")
        start = commit(self.root, "gone")
        (self.root / "helpers.py").write_text(HELPERS.replace("\n\n\ndef other():\n    return 'y'\n", "\n"))
        (self.root / "gone.py").unlink()  # governance: allow-delete DS001: a file in this test's own temporary repository, deleted to test a deletion
        end = commit(self.root, "drop")
        files = worth.classify(self.root, start, end)["files"]
        self.assertEqual(files["helpers.py"]["functions"], [{"name": "other", "line": 5, "how": "removed", "kind": "function"}])
        self.assertEqual([(f["name"], f["how"], f["kind"]) for f in files["gone.py"]["functions"]],
                         [("one", "removed", "function"), ("Two", "removed", "class")], "a method goes with its class")


class UnchartedTest(WorthCase):
    """A teach-worthy change in a file no part owns still has something to teach (#9399): the taxonomy step-4 shape,
    a signIn callback added to the NextAuth options object in lib/auth.ts."""

    def test_a_callback_added_in_an_options_object_in_no_part_is_shown_with_its_line_and_reasons(self):
        (self.root / "lib").mkdir()
        (self.root / "lib/auth.ts").write_text(AUTH_TS)
        (self.root / "app").mkdir()
        (self.root / "app/page.tsx").write_text(PAGE_TSX)
        start = commit(self.root, "auth")
        (self.root / "lib/auth.ts").write_text(AUTH_TS.replace("  callbacks: {\n", SIGN_IN))
        end = commit(self.root, "feat: restrict sign-in to our company email domain")

        verdict = worth.classify(self.root, start, end)
        self.assertTrue(worth.teaches(verdict), verdict["reasons"])
        found = changes.changes(changes.snapshot(self.root), overview.build(self.root), start, end)
        self.assertEqual(found["drawn"], "match")
        self.assertNotIn("lib/auth.ts", {f for p in found["parts"] for f in p["files"]}, "no part owns it")
        self.assertIn("lib/auth.ts", found["outside"])

        [shown] = worth.uncharted(verdict, found["outside"])
        self.assertEqual(shown["file"], "lib/auth.ts")
        self.assertEqual(shown["functions"], [{"name": "signIn", "line": 7, "how": "new", "kind": "function"}])
        self.assertIn("new function: signIn in lib/auth.ts", shown["reasons"])
        self.assertIn("lib/auth.ts now reads a secret or setting from the environment: process.env.ALLOWED_EMAIL_DOMAIN",
                      shown["reasons"])
        self.assertIn("changed code that handles login, secrets or user input: code outside any function in lib/auth.ts",
                      shown["reasons"])
        # The same reasons in plain words (#9400): one each, in order, and none says "outside any function" right
        # after naming the new function signIn; the top-level code that holds it is named instead, in one sentence,
        # and a setting is named by its key, not in code notation.
        self.assertEqual(len(shown["plain"]), len(shown["reasons"]))
        self.assertEqual(shown["plain"][:2], ["It adds a new function signIn.", "It now reads the setting ALLOWED_EMAIL_DOMAIN."])
        self.assertIn("Login, secrets or user input code changed in the file's top-level code.", shown["plain"])
        self.assertFalse([p for p in shown["plain"] if "outside any function" in p or "parser" in p])

    def test_a_plain_reason_names_a_key_and_each_place_in_one_sentence(self):
        self.assertEqual(worth._key("os.environ.get[K2]"), "K2")
        self.assertEqual(worth._key("process.env.API_TOKEN"), "API_TOKEN")
        self.assertIsNone(worth._key("os.environ"))
        self.assertIsNone(worth._key("input()"))
        self.assertEqual(worth._names(["login", worth.TOP], "the function", "the functions"),
                         "the function login and in the file's top-level code")
        self.assertEqual(worth._names([worth.MODULE], "the function", "the functions"), "the file's top-level code")

    def test_every_lesson_the_hook_opens_has_something_to_show(self):
        """The hook and the page agree: each teaching reason belongs to a changed file, so a change that teaches
        always shows something for its files outside the parts, and changed functions carry their lines."""
        for files in ({"helpers.py": HELPERS + "\n\ndef third():\n    return 'z'\n"},
                      {"pyproject.toml": '[project]\nname = "demo"\ndependencies = ["flask", "requests"]\n'},
                      {"jobs.py": JOBS.replace("return 7", "raise ValueError('no')")},
                      {"broken.py": "def (:\n"}):
            with self.subTest(files=list(files)):
                for name, text in files.items():
                    (self.root / name).write_text(text)
                end = commit(self.root, "change")
                verdict = worth.classify(self.root, self.base, end)
                self.assertTrue(worth.teaches(verdict))
                shown = worth.uncharted(verdict, list(files))
                self.assertEqual([s["file"] for s in shown], list(files))
                self.assertTrue(all(s["reasons"] for s in shown))
                for s in shown:  # every teaching reason has its plain form, free of the parser's words (#9400)
                    self.assertEqual(len(s["plain"]), len(s["reasons"]))
                    for line in s["plain"]:
                        self.assertTrue(line, s["reasons"])
                        self.assertNotRegex(line, r"parser|entry point|charted|raise|except|<module>|\.py|\.toml|\[", s)
                for f in (f for s in shown for f in s["functions"]):
                    self.assertIsInstance(f["line"], int)
                git(self.root, "reset", "-q", "--hard", self.base)

    def test_files_that_say_nothing_are_left_out(self):
        (self.root / "README.md").write_text("more\n")
        (self.root / "tests/test_app.py").write_text("def test_z():\n    assert 2\n")
        end = commit(self.root, "docs")
        verdict = worth.classify(self.root, self.base, end)
        self.assertEqual(worth.uncharted(verdict, ["README.md", "tests/test_app.py"]), [])
        self.assertEqual(worth.uncharted(verdict, []), [])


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
