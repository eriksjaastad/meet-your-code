"""#9356: how insistent lessons are, what their reminder says, and the three presets that set everything at once."""

import contextlib
import http.client
import io
import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from meet_your_code import insist, lessons, schedule
from meet_your_code.server import OverviewServer

A, B, C = "a" * 40, "b" * 40, "c" * 40
QUESTION = "What's the code behind the change you just made?"


def quiet(call, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
        return call(*args, **kwargs), out.getvalue() + err.getvalue()


class RepoCase(unittest.TestCase):
    def setUp(self):
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        config = Path(self.enterContext(tempfile.TemporaryDirectory())) / "gitconfig"
        config.write_text("")  # this machine's own git config (a global core.hooksPath, say) stays out
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))  # where quiet.jsonl goes
        # The Study session preset turns the daily review on (#9351): launchd stays out of the tests.
        self.agents = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, {
            "GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1", "MEET_YOUR_CODE_HOME": str(self.home),
            "MEET_YOUR_CODE_AGENTS": str(self.agents),
        }))
        self.config = config
        self.enterContext(mock.patch.object(schedule, "agents_dir", return_value=self.agents))
        self.enterContext(mock.patch.object(schedule, "_launchctl", return_value=(0, "")))
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        self.git_dir = self.repo / ".git"

    def queued(self):
        """The (from, to, reasons) lines quiet.jsonl holds for the day's review."""
        file = self.home / "quiet.jsonl"
        lines = file.read_text().splitlines() if file.exists() else []
        return [(e["from"], e["to"], e["reasons"]) for e in map(json.loads, lines)]

    def on(self, **asked):
        code, said = quiet(lessons.turn_on, self.repo, **asked)
        self.assertEqual(code, 0, said)
        return said


class ResolveTest(unittest.TestCase):
    def test_a_field_asked_wins_then_the_preset_then_the_saved_value_then_the_default(self):
        saved = {"trigger": "commit", "threshold": "big", "insistence": "quiet", "wording": "question", "review": "daily"}
        self.assertEqual(insist.resolve({}, {}), {k: insist.PRESETS["finished-features"][k] for k in insist.FIELDS})
        self.assertEqual(insist.resolve({}, saved), saved)
        self.assertEqual(insist.resolve({"wording": "new"}, saved), {**saved, "wording": "new"})
        self.assertEqual(
            insist.resolve({"preset": "study-session", "insistence": "reminder"}, saved),
            {k: insist.PRESETS["study-session"][k] for k in insist.FIELDS} | {"insistence": "reminder"},
        )

    def test_an_unknown_preset_or_value_is_refused(self):
        for asked in ({"preset": "loud"}, {"insistence": "shout"}, {"wording": "hey"}, {"review": "hourly"}):
            with self.subTest(asked=asked), self.assertRaises(ValueError):
                insist.resolve(asked, {})

    def test_each_preset_is_matched_by_its_own_fields_and_a_mix_by_none(self):
        for key, preset in insist.PRESETS.items():
            self.assertEqual(insist.preset_of({k: preset[k] for k in insist.FIELDS}), key)
        mix = {k: insist.PRESETS["study-session"][k] for k in insist.FIELDS} | {"insistence": "background"}
        self.assertIsNone(insist.preset_of(mix))

    def test_the_presets_are_the_three_ways_people_learn(self):
        rows = {k: tuple(p[f] for f in insist.FIELDS) for k, p in insist.PRESETS.items()}
        self.assertEqual(rows, {
            "as-it-happens": ("commit", "behaviour", "reminder", "question", "off"),
            "finished-features": ("merge", "behaviour", "background", "new", "off"),
            "study-session": ("merge", "behaviour", "quiet", "new", "daily"),
        })


class PresetCliTest(RepoCase):
    def test_each_preset_sets_every_field_and_status_names_it(self):
        for key, preset in insist.PRESETS.items():
            with self.subTest(preset=key):
                self.on(preset=key)
                found = lessons.settings(self.repo)
                self.assertEqual({k: found[k] for k in insist.FIELDS}, {k: preset[k] for k in insist.FIELDS})
                self.assertEqual(found["preset"], key)
                hook = self.git_dir / "hooks" / lessons.TRIGGERS[preset["trigger"]]
                self.assertTrue(hook.exists())
                code, said = quiet(lessons.status, self.repo)
                self.assertEqual(code, 0)
                self.assertIn(f"insistence {preset['insistence']}, wording {preset['wording']}", said)
                self.assertIn(f"({'preset ' + preset['name']})", said)

    def test_the_cli_takes_a_preset_and_each_setting(self):
        with contextlib.chdir(self.repo):
            code, said = quiet(lessons.main, ["on", "--preset", "study-session"])
            self.assertEqual(code, 0, said)
            self.assertIn("preset Study session", said)
            code, said = quiet(lessons.main, ["on", "--insistence", "reminder", "--wording", "question"])
            self.assertEqual(code, 0, said)
        self.assertEqual((self.git_dir / "meet-your-code-lessons.insistence").read_text(), "reminder\n")
        self.assertEqual((self.git_dir / "meet-your-code-lessons.wording").read_text(), "question\n")

    def test_fine_tuning_keeps_what_was_saved_and_becomes_a_custom_mix(self):
        self.on(preset="study-session")
        said = self.on(wording="question")
        self.assertIn("(a custom mix)", said)
        found = lessons.settings(self.repo)
        self.assertEqual((found["trigger"], found["insistence"], found["review"], found["preset"]), ("merge", "quiet", "daily", None))

    def test_an_install_from_before_presets_reads_as_finished_features(self):
        quiet(lessons.install, self.repo, {**insist.PRESETS["finished-features"]})
        for name in ("insistence", "wording", "review"):
            (self.git_dir / f"meet-your-code-lessons.{name}").unlink(missing_ok=True)  # governance: allow-delete DS001: a temp repository, as an install before #9356 left it
        self.assertEqual(lessons.settings(self.repo)["preset"], "finished-features")

    def test_off_forgets_the_settings_and_the_reminder(self):
        self.on(preset="as-it-happens")
        insist.remind(self.git_dir, A, B)
        self.assertEqual(quiet(lessons.turn_off, self.repo)[0], 0)
        left = sorted(p.name for p in self.git_dir.glob("meet-your-code-lessons.*"))
        self.assertEqual(left, ["meet-your-code-lessons.schedule.lock"], "only the schedule's lock")
        found = lessons.settings(self.repo)
        self.assertEqual((found["on"], found["preset"], found["reminder"]), (False, None, None))

    def test_lowering_insistence_ends_a_kept_reminder_and_a_wording_change_keeps_it(self):
        self.on(preset="as-it-happens")
        insist.remind(self.git_dir, A, B)
        self.on(wording="new")
        self.assertEqual(lessons.settings(self.repo)["reminder"], {"from": A, "to": B})
        self.on(insistence="background")
        self.assertIsNone(lessons.settings(self.repo)["reminder"])
        self.assertIsNone(insist.reminder(self.git_dir))

    def test_a_reminder_in_another_worktree_is_quiet_once_insistence_is_lowered(self):
        other = self.git_dir / "worktrees" / "other"
        other.mkdir(parents=True)
        self.on(preset="as-it-happens")
        insist.remind(other, A, B)
        self.assertEqual(insist.waiting(other, self.git_dir), {"from": A, "to": B})
        self.on(preset="study-session")
        self.assertIsNone(insist.waiting(other, self.git_dir))
        quiet(lessons.turn_off, self.repo)
        self.assertIsNone(insist.waiting(other, self.git_dir))

    def test_settings_say_when_git_would_not_run_the_hook(self):
        self.on(preset="finished-features")
        self.assertIsNone(lessons.settings(self.repo)["problem"])
        shared = Path(self.enterContext(tempfile.TemporaryDirectory()))  # a global hooks folder with no dispatcher
        self.config.write_text(f"[core]\n\thooksPath = {shared}\n")
        self.assertIn("core.hooksPath", lessons.settings(self.repo)["problem"])
        (self.git_dir / "hooks" / "post-merge").chmod(0o644)
        self.config.write_text("")
        self.assertIn("not executable", lessons.settings(self.repo)["problem"])

    def test_a_refusal_saves_nothing(self):
        self.on(preset="study-session")
        (self.git_dir / "hooks" / "post-commit").write_text("#!/bin/sh\necho mine\n")
        code, said = quiet(lessons.turn_on, self.repo, preset="as-it-happens")
        self.assertEqual(code, 1)
        self.assertIn("was not written by Meet Your Code", said)
        self.assertEqual(lessons.settings(self.repo)["preset"], "study-session")


class InsistenceTest(RepoCase):
    """`lessons open` at each insistence, with the server start stubbed (the browser test runs it for real)."""

    def open(self, insistence, tab_open=False, start=A, end=B):
        (self.git_dir / "meet-your-code-lessons.insistence").write_text(f"{insistence}\n")
        if tab_open:  # a lesson tab on the same port asked a moment ago
            (self.git_dir / "meet-your-code-lessons.server").write_text("9000 77")
            (self.git_dir / "meet-your-code-lessons.polled").touch()
        opened = []
        with mock.patch.object(lessons, "_server_port", return_value=9000):
            code, said = quiet(lessons.open_lesson, self.repo, start, end, opener=opened.append)
        self.assertEqual(code, 0, said)
        return opened, said

    def test_quiet_never_opens_a_tab_and_queues_the_lesson_for_the_review(self):
        opened, said = self.open("quiet")
        self.assertEqual(opened, [])
        self.assertIn(f"lessons are quiet here, so no tab opens; the lesson waits at http://127.0.0.1:9000/?from={A}", said)
        self.assertEqual((self.git_dir / "meet-your-code-lessons.latest").read_text(), f"{A} {B}\n")  # an open tab marks it
        self.assertIsNone(insist.reminder(self.git_dir))
        self.assertEqual(self.queued(), [(A, B, [insist.QUIETED])])
        self.open("quiet", tab_open=True, start=B, end=C)
        self.assertEqual(len(self.queued()), 1, "a lesson an open tab shows is not queued")

    def test_background_opens_a_tab_without_a_reminder(self):
        opened, _ = self.open("background")
        self.assertEqual(opened, [f"http://127.0.0.1:9000/?from={A}&to={B}"])
        self.assertIsNone(insist.reminder(self.git_dir))

    def test_reminder_opens_a_tab_and_keeps_a_reminder_until_opened_or_snoozed(self):
        opened, _ = self.open("reminder")
        self.assertEqual(len(opened), 1)
        self.assertEqual(insist.reminder(self.git_dir), {"from": A, "to": B})
        self.assertEqual(insist.reminder(self.git_dir), {"from": A, "to": B}, "reading it does not end it")
        dismiss = lambda start, end, action: insist.dismiss(self.repo, self.git_dir, start, end, action, "behaviour")  # noqa: E731
        self.assertFalse(dismiss(B, C, "seen"), "a click for another lesson leaves it")
        self.assertEqual(insist.reminder(self.git_dir), {"from": A, "to": B})
        self.assertTrue(dismiss(A, B, "seen"))
        self.assertIsNone(insist.reminder(self.git_dir))
        self.assertEqual(self.queued(), [], "an opened lesson is not queued")

        self.open("reminder", tab_open=True, start=B, end=C)
        self.assertEqual(insist.reminder(self.git_dir), {"from": B, "to": C}, "an open tab gets the reminder too")
        self.assertTrue(dismiss(B, C, "later"))
        self.assertIsNone(insist.reminder(self.git_dir))
        self.assertEqual(self.queued(), [(B, C, [insist.SNOOZED])], "a snoozed lesson waits for the review")
        insist.remind(self.git_dir, A, C)
        with mock.patch.object(insist.worth, "note_quiet", side_effect=OSError("disk full")), self.assertRaises(OSError):
            dismiss(A, C, "later")
        self.assertEqual(insist.reminder(self.git_dir), {"from": A, "to": C}, "a snooze that could not be queued keeps it")
        self.assertTrue(dismiss(A, C, "later"))
        self.assertEqual(self.queued()[-1], (A, C, [insist.SNOOZED]))
        with self.assertRaises(ValueError):
            dismiss(B, C, "never")

    def test_a_newer_lesson_replaces_the_reminder_and_status_names_it(self):
        self.open("reminder")
        self.open("reminder", start=B, end=C)
        self.assertEqual(insist.reminder(self.git_dir), {"from": B, "to": C})
        quiet(lessons.install, self.repo, {**insist.PRESETS["as-it-happens"]})
        self.assertIn(f"a reminder waits on the lesson {B[:12]}..{C[:12]}", quiet(lessons.status, self.repo)[1])

    def test_a_broken_reminder_file_is_an_error_not_no_reminder(self):
        (self.git_dir / "meet-your-code-lessons.reminder").write_text("half")
        with self.assertRaisesRegex(OSError, "does not hold one lesson range"):
            insist.reminder(self.git_dir)


class SettingsServerTest(RepoCase):
    def setUp(self):
        super().setUp()
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "one"],
                       cwd=self.repo, check=True)
        snap = {"root": self.repo, "head": None, "dirty": []}
        try:
            self.server = OverviewServer(0, {"project": "demo"}, git=snap)
        except PermissionError:
            self.skipTest("sandbox blocks loopback sockets")
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, body=None, origin=None):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=20)
        self.addCleanup(conn.close)
        headers = {"Content-Type": "application/json"} if body is not None else {}
        if origin:
            headers["Origin"] = origin
        conn.request(method, path, body=None if body is None else json.dumps(body), headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        return resp.status, json.loads(raw) if resp.getheader("Content-Type", "").startswith("application/json") else raw

    def test_the_page_reads_and_changes_the_settings_as_lessons_on_does(self):
        status, found = self.ask("GET", "/settings.json")
        self.assertEqual((status, found["on"], found["preset"]), (200, False, None))
        self.assertEqual(found["choices"]["presets"]["study-session"]["name"], "Study session")
        self.assertEqual(found["choices"]["wordings"]["question"], QUESTION)
        status, found = self.ask("POST", "/settings", {"preset": "study-session"})
        self.assertEqual((status, found["on"], found["preset"], found["insistence"]), (200, True, "study-session", "quiet"))
        self.assertIn("preset Study session", found["said"])
        self.assertTrue((self.git_dir / "hooks" / "post-merge").exists())
        status, found = self.ask("POST", "/settings", {"insistence": "reminder", "wording": "question"})
        self.assertEqual((status, found["preset"], found["insistence"], found["trigger"]), (200, None, "reminder", "merge"))

    def test_off_on_the_page_does_what_lessons_off_does_and_a_preset_turns_lessons_back_on(self):
        status, found = self.ask("POST", "/settings", {"preset": "study-session"})
        self.assertEqual((status, found["daily"]), (200, schedule.DAILY))
        self.assertIn(f"one review a day, at {schedule.DAILY}", found["choices"]["presets"]["study-session"]["about"])
        self.assertEqual(len(list(self.agents.glob("*.plist"))), 1)
        status, found = self.ask("POST", "/settings", {"off": True})
        self.assertEqual((status, found["on"], found["preset"], found["review"], found["daily"]), (200, False, None, "off", None))
        self.assertIn("scheduled review and snooze removed.", found["said"])
        self.assertIn("lessons off. Removed", found["said"])
        self.assertFalse((self.git_dir / "hooks" / "post-merge").exists())
        left = sorted(p.name for p in self.git_dir.glob("meet-your-code-lessons.*"))
        self.assertEqual(left, ["meet-your-code-lessons.schedule.lock"], "only the schedule's lock, as `lessons off` leaves it")
        self.assertEqual(list(self.agents.glob("*.plist")), [], "the review's launchd agent is gone")
        self.assertEqual(self.ask("POST", "/settings", {"off": "yes"})[0], 400, "only true turns lessons off")
        self.assertTrue(self.ask("POST", "/settings", {"preset": "finished-features"})[1]["on"])

    def test_off_on_the_page_says_a_hook_it_left_with_the_settings_now_off(self):
        self.ask("POST", "/settings", {"preset": "as-it-happens"})  # the commit trigger: our hook is post-commit
        (self.git_dir / "hooks" / "post-merge").write_text("#!/bin/sh\necho theirs\n")
        status, found = self.ask("POST", "/settings", {"off": True})
        self.assertEqual((status, found["on"], found["preset"]), (400, False, None))
        self.assertIn("post-merge was not written by Meet Your Code, so it was left alone", found["error"])
        self.assertIn("choices", found, "the page can draw the panel as it now is")
        self.assertFalse((self.git_dir / "hooks" / "post-commit").exists())

    def test_study_session_names_the_daily_time_already_set_and_an_unreadable_schedule_still_allows_off(self):
        schedule.set_review(self.repo, "daily", time="09:00")
        found = self.ask("GET", "/settings.json")[1]
        self.assertIn("one review a day, at 09:00", found["choices"]["presets"]["study-session"]["about"])
        (self.git_dir / "meet-your-code-lessons.schedule").write_text("{broken")
        status, found = self.ask("GET", "/settings.json")
        self.assertEqual((status, found["daily"]), (200, None))
        self.assertIn("lessons off` clears it", found["schedule_problem"])
        status, found = self.ask("POST", "/settings", {"off": True})
        self.assertEqual((status, found["schedule_problem"]), (200, None))

    def test_a_bad_choice_or_another_site_changes_nothing(self):
        self.assertEqual(self.ask("POST", "/settings", {"preset": "loud"})[0], 400)
        self.assertEqual(self.ask("POST", "/settings", {"other": 1})[0], 400)
        self.assertEqual(self.ask("POST", "/settings", {"preset": "study-session"}, origin="http://evil.example")[0], 403)
        self.assertFalse(self.ask("GET", "/settings.json")[1]["on"])

    def test_latest_json_says_how_insistent_and_the_reminder_ends_when_opened(self):
        self.ask("POST", "/settings", {"preset": "as-it-happens"})
        insist.remind(self.git_dir, A, B)
        status, told = self.ask("GET", "/latest.json")
        self.assertEqual((told["insistence"], told["wording"], told["words"], told["reminder"]),
                         ("reminder", "question", QUESTION, {"from": A, "to": B}))
        self.assertEqual(self.ask("POST", "/reminder", {"action": "seen", "from": B, "to": C}), (200, {"ended": False}))
        self.assertEqual(self.ask("POST", "/reminder", {"action": "seen", "from": A, "to": B}), (200, {"ended": True}))
        self.assertIsNone(self.ask("GET", "/latest.json")[1]["reminder"])
        self.assertEqual(self.ask("POST", "/reminder", {"action": "boom", "from": A, "to": B})[0], 400)
        self.ask("POST", "/settings", {"wording": "new"})
        self.assertEqual(self.ask("GET", "/latest.json")[1]["words"], "Something new you haven't seen")

    def test_without_git_there_are_no_settings(self):
        server = OverviewServer(0, {"project": "demo"}, git=None)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        conn = http.client.HTTPConnection(*server.server_address, timeout=10)
        self.addCleanup(conn.close)
        for method, path in (("GET", "/settings.json"), ("POST", "/settings"), ("POST", "/reminder")):
            conn.request(method, path)
            resp = conn.getresponse()
            resp.read()
            self.assertEqual(resp.status, 404, path)


if __name__ == "__main__":
    unittest.main()
