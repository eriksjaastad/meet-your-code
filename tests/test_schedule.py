"""Scheduled teaching (#9351): daily and weekly reviews, snooze, and their mix with the commit and merge triggers."""

import contextlib
import io
import json
import os
import plistlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from meet_your_code import insist, lessons, schedule
from meet_your_code.cli import main

GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
COMMIT = ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q"]
TEACH = {"weight": "behaviour", "reasons": [("behaviour", "new function: b in app.py")]}
QUIET = {"weight": "code", "reasons": [("code", "wording only: app.py")]}


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def at(day, hour, minute=0):
    """A time in December 2026 on this computer's clock (4 Dec 2026 is a Friday)."""
    return datetime(2026, 12, day, hour, minute).astimezone()


class ScheduleCase(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, {**GIT_ENV, "MEET_YOUR_CODE_HOME": str(self.home)}))
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        git(self.repo, "init", "-q", "-b", "main")
        self.first = self.commit("one")
        # launchd stays out of the tests: its calls are recorded, and the agent goes in a temporary folder.
        self.agents = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(schedule, "agents_dir", return_value=self.agents))
        self.launchctl = []

        def launchctl(*args):
            self.launchctl.append(args)
            return (0, "") if args[0] != "print" or self.loaded() else (113, "not loaded")

        self.enterContext(mock.patch.object(schedule, "_launchctl", side_effect=launchctl))
        self.enterContext(mock.patch.object(schedule.sys, "platform", "darwin"))
        self.opened = []

    def loaded(self):
        return bool(list(self.agents.glob("*.plist")))

    def commit(self, message):
        (self.repo / "app.py").write_text(f"def a():\n    return {message!r}\n")
        git(self.repo, "add", "app.py")
        git(self.repo, *COMMIT, "-m", message)
        return git(self.repo, "rev-parse", "HEAD")

    def opener(self, root, start, end, review=None):
        self.opened.append((start, end, review))
        return 0

    def tick(self, when):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(schedule.tick(self.repo, when, self.opener), 0)
        return out.getvalue()

    def plist(self):
        (path,) = self.agents.glob("*.plist")
        return plistlib.loads(path.read_bytes())


class ReviewTest(ScheduleCase):
    def test_a_daily_review_opens_once_at_its_time_on_everything_since_it_was_turned_on(self):
        schedule.set_review(self.repo, "daily", time="18:00", at=at(4, 17))
        second = self.commit("two")
        third = self.commit("three")
        self.tick(at(4, 17, 30))
        self.assertEqual(self.opened, [], "not yet its time")
        self.tick(at(4, 18))
        self.assertEqual(self.opened, [(self.first, third, "daily")])
        self.tick(at(4, 18, 1))  # launchd's RunAtLoad or a second run at the same minute
        self.assertEqual(len(self.opened), 1, "never twice")
        fourth = self.commit("four")
        self.tick(at(5, 18))
        self.assertEqual(self.opened[1], (third, fourth, "daily"), "the next one starts where the last one ended")
        self.assertNotEqual(second, third)

    def test_turned_on_after_todays_time_waits_for_tomorrow(self):
        schedule.set_review(self.repo, "daily", time="18:00", at=at(4, 19))
        self.commit("two")
        self.tick(at(4, 19, 1))
        self.assertEqual(self.opened, [])
        self.tick(at(5, 18))
        self.assertEqual(len(self.opened), 1)

    def test_turned_back_on_it_starts_again_from_then(self):
        schedule.set_review(self.repo, "daily", time="18:00", at=at(1, 9))
        schedule.set_review(self.repo, "daily")
        self.commit("two")
        schedule.set_review(self.repo, "daily", time="18:00", at=at(4, 19))
        self.tick(at(4, 19, 1))
        self.assertEqual(self.opened, [], "the days it was off are not a missed review")

    def test_nothing_opens_when_nothing_changed(self):
        schedule.set_review(self.repo, "daily", time="18:00", at=at(4, 17))
        said = self.tick(at(4, 18))
        self.assertEqual(self.opened, [])
        self.assertIn("nothing changed", said)
        self.assertEqual(schedule.settings(self.repo)["last"]["at"], at(4, 18).isoformat(timespec="seconds"))

    def test_a_weekly_review_opens_on_its_day_only(self):
        schedule.set_review(self.repo, "weekly", day="friday", time="17:00", at=at(1, 9))  # a Tuesday
        end = self.commit("two")
        self.tick(at(3, 17))  # Thursday
        self.assertEqual(self.opened, [])
        self.tick(at(4, 17))  # Friday
        self.assertEqual(self.opened, [(self.first, end, "weekly")])

    def test_daily_and_weekly_due_together_open_one_weekly_session(self):
        schedule.set_review(self.repo, "daily", time="17:00", at=at(4, 9))
        schedule.set_review(self.repo, "weekly", day="fri", time="17:00", at=at(4, 9))
        end = self.commit("two")
        self.tick(at(4, 17))
        self.assertEqual(self.opened, [(self.first, end, "weekly")])

    def test_times_missed_while_asleep_open_one_review_on_wake(self):
        schedule.set_review(self.repo, "daily", time="18:00", at=at(1, 9))
        schedule.set_review(self.repo, "weekly", day="thu", time="12:00", at=at(1, 9))
        end = self.commit("two")
        # Asleep from the 1st to the morning of the 4th: three daily times and a weekly one passed with no run.
        self.tick(at(4, 8))
        self.tick(at(4, 8, 1))
        self.assertEqual(self.opened, [(self.first, end, "weekly")])

    def test_a_failed_open_is_not_recorded_so_the_next_run_tries_again(self):
        schedule.set_review(self.repo, "daily", time="18:00", at=at(4, 9))
        end = self.commit("two")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(schedule.tick(self.repo, at(4, 18), lambda *a, **k: 1), 1)
        self.tick(at(4, 18, 5))
        self.assertEqual(self.opened, [(self.first, end, "daily")])

    def test_the_launchd_agent_has_a_calendar_entry_per_time_and_goes_when_nothing_is_scheduled(self):
        schedule.set_review(self.repo, "daily", time="7:05", at=at(4, 9))
        schedule.set_review(self.repo, "weekly", day="sun", time="17:00", at=at(4, 9))
        agent = self.plist()
        self.assertEqual(agent["StartCalendarInterval"], [{"Hour": 7, "Minute": 5}, {"Weekday": 0, "Hour": 17, "Minute": 0}])
        self.assertEqual(agent["ProgramArguments"][-3:], ["lessons", "tick", str(self.repo)])
        self.assertTrue(agent["RunAtLoad"])
        self.assertEqual(agent["StartInterval"], 1800, "a failed or waiting run is tried again without a login")
        self.assertEqual(agent["EnvironmentVariables"]["MEET_YOUR_CODE_HOME"], str(self.home))
        self.assertIn("bootstrap", [call[0] for call in self.launchctl])
        schedule.set_review(self.repo, "daily")
        self.assertEqual(self.plist()["StartCalendarInterval"], [{"Weekday": 0, "Hour": 17, "Minute": 0}])
        schedule.set_review(self.repo, "weekly")
        self.assertFalse(self.loaded())
        self.assertEqual(self.launchctl[-1][0], "bootout")

    def test_set_from_a_worktree_the_agent_runs_in_the_main_checkout(self):
        side = self.repo.parent / f"{self.repo.name}-side"
        git(self.repo, "worktree", "add", "-q", str(side))
        self.addCleanup(git, self.repo, "worktree", "remove", "--force", str(side))
        schedule.set_review(side, "daily", time="18:00", at=at(4, 9))
        self.assertEqual(self.plist()["ProgramArguments"][-1], str(self.repo))
        self.assertEqual(schedule.settings(self.repo)["daily"], "18:00", "one schedule per repository")

    def test_bad_times_and_days_are_refused(self):
        for which, day, when in (("daily", None, "25:00"), ("daily", None, "6pm"), ("weekly", "fr", "17:00"),
                                 ("weekly", "fridays", "17:00"), ("weekly", None, "17:00"), ("hourly", None, "1:00")):
            with self.subTest(which=which, day=day, when=when), self.assertRaises(ValueError):
                schedule.set_review(self.repo, which, day=day, time=when)
        self.assertFalse(self.loaded())


class SnoozeTest(ScheduleCase):
    def hook(self, start, end, verdict=TEACH):
        """What the commit and merge hooks run, with the parser's verdict given."""
        with (
            mock.patch.object(lessons.worth, "classify", return_value=verdict),
            mock.patch.object(lessons, "open_lesson", side_effect=lambda r, s, e, **k: self.opener(r, s, e)),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(lessons.check_and_open(self.repo, start, end), 0)
        return out.getvalue()

    def test_a_snooze_holds_every_lesson_then_opens_one_session_on_all_of_them(self):
        schedule.set_snooze(self.repo, timedelta(hours=5), at=at(4, 13, 20))
        self.assertEqual(self.plist()["StartCalendarInterval"], [{"Month": 12, "Day": 4, "Hour": 18, "Minute": 20}])
        second = self.commit("two")
        with mock.patch.object(schedule, "now", return_value=at(4, 15)):
            self.assertIn("held", self.hook(self.first, second))
            third = self.commit("three")
            self.hook(second, third)
        self.assertEqual(self.opened, [])
        self.tick(at(4, 17))
        self.assertEqual(self.opened, [], "still snoozed")
        self.tick(at(4, 18, 20))
        self.assertEqual(self.opened, [(self.first, third, "snooze")])
        self.tick(at(4, 18, 21))
        self.assertEqual(len(self.opened), 1, "never twice")
        self.assertIsNone(schedule.settings(self.repo)["snooze"])

    def test_a_lesson_after_the_snooze_ends_opens_at_once(self):
        schedule.set_snooze(self.repo, timedelta(minutes=1), at=datetime.now().astimezone() - timedelta(minutes=5))
        second = self.commit("two")
        self.hook(self.first, second)
        self.assertEqual(self.opened, [(self.first, second, None)])

    def test_a_snooze_that_held_nothing_opens_nothing(self):
        schedule.set_snooze(self.repo, timedelta(hours=1), at=at(4, 13))
        self.tick(at(4, 14))
        self.assertEqual(self.opened, [])
        self.assertIsNone(schedule.settings(self.repo)["snooze"])

    def test_a_quiet_change_during_a_snooze_is_noted_not_held(self):
        schedule.set_snooze(self.repo, timedelta(hours=1), at=datetime.now().astimezone())
        second = self.commit("two")
        self.hook(self.first, second, QUIET)
        self.assertEqual(schedule.settings(self.repo)["snooze"]["held"], [])
        self.assertEqual(schedule.quiet_counts(self.repo, self.first, second), [{"what": "1 small text edit", "count": 1}])

    def test_a_review_due_at_the_snooze_end_is_the_one_session(self):
        schedule.set_review(self.repo, "daily", time="18:00", at=at(4, 9))
        schedule.set_snooze(self.repo, timedelta(hours=5), at=at(4, 14))
        held = [self.commit("two"), self.commit("three")]
        state = schedule.settings(self.repo)  # held as the hooks would have, during the snooze
        state["snooze"]["held"] = [[self.first, held[0]], [held[0], held[1]]]
        schedule._write(schedule._git_dir(self.repo), state)
        self.tick(at(4, 18))
        self.assertEqual(self.opened, [], "the review waits for the snooze")
        self.tick(at(4, 19))
        self.assertEqual(self.opened, [(self.first, held[1], "daily")])
        self.tick(at(4, 19, 1))
        self.assertEqual(len(self.opened), 1)

    def test_snooze_off_opens_what_was_held_now(self):
        schedule.set_snooze(self.repo, timedelta(hours=5), at=datetime.now().astimezone())
        second = self.commit("two")
        self.hook(self.first, second)
        with contextlib.redirect_stdout(io.StringIO()):
            schedule.set_snooze(self.repo, None, opener=self.opener)
        self.assertEqual(self.opened, [(self.first, second, "snooze")])
        self.assertFalse(self.loaded(), "nothing left scheduled, so the agent is gone")

    def test_hooks_finishing_out_of_order_still_give_one_session_from_where_the_snooze_began(self):
        schedule.set_snooze(self.repo, timedelta(hours=1), at=at(4, 13))
        c2, c3, c4 = self.commit("two"), self.commit("three"), self.commit("four")
        state = schedule.settings(self.repo)
        state["snooze"]["held"] = [[c3, c4], [self.first, c2], [c2, c3]]  # the background hooks' finishing order
        schedule._write(schedule._git_dir(self.repo), state)
        self.tick(at(4, 14))
        self.assertEqual(self.opened, [(self.first, c4, "snooze")])

    def test_a_lesson_held_on_another_branch_is_named_not_lost_silently(self):
        schedule.set_snooze(self.repo, timedelta(hours=1), at=at(4, 13))
        git(self.repo, "checkout", "-q", "-b", "side")
        side = self.commit("side")
        git(self.repo, "checkout", "-q", "main")
        main_two = self.commit("two")
        state = schedule.settings(self.repo)
        state["snooze"]["held"] = [[self.first, side], [self.first, main_two]]
        schedule._write(schedule._git_dir(self.repo), state)
        said = self.tick(at(4, 14))
        self.assertIn("1 held lesson(s) are on commits not in", said)
        self.assertEqual(self.opened, [(self.first, main_two, "snooze")])
        self.assertEqual(schedule.settings(self.repo)["snooze"]["held"], [[self.first, side]], "kept, not dropped")
        self.assertIn("1 lesson held from a snooze wait", schedule.describe(self.repo)["snooze"])
        self.tick(at(4, 14, 30))
        self.assertEqual(len(self.opened), 1, "nothing new here to open")
        git(self.repo, *COMMIT[:4], "merge", "-q", "--no-edit", "-X", "theirs", "side")  # the side branch's commits reach this branch
        merged = git(self.repo, "rev-parse", "HEAD")
        self.tick(at(4, 15))
        self.assertEqual(self.opened[1], (self.first, merged, "snooze"))
        self.assertIsNone(schedule.settings(self.repo)["snooze"])

    def test_a_hook_still_running_when_the_snooze_began_is_inside_the_session(self):
        second = self.commit("two")  # its hook is still judging it as the snooze starts at `second`
        schedule.set_snooze(self.repo, timedelta(hours=1), at=at(4, 13))
        with mock.patch.object(schedule, "now", return_value=at(4, 13, 1)):
            self.hook(self.first, second)
        self.tick(at(4, 14))
        self.assertEqual(self.opened, [(self.first, second, "snooze")])

    def test_a_review_turned_on_during_a_snooze_keeps_what_the_snooze_held(self):
        schedule.set_snooze(self.repo, timedelta(hours=1), at=at(4, 13))
        second = self.commit("two")
        with mock.patch.object(schedule, "now", return_value=at(4, 13, 5)):
            self.hook(self.first, second)
        schedule.set_review(self.repo, "daily", time="13:30", at=at(4, 13, 10))  # its baseline is `second`
        self.tick(at(4, 14))
        self.assertEqual(self.opened, [(self.first, second, "daily")])

    def test_a_hook_waits_for_a_session_opening_now_and_then_sees_it_covers_its_lesson(self):
        schedule.set_review(self.repo, "daily", time="18:00", at=at(4, 9))
        second = self.commit("two")
        latest = self.repo / ".git" / "meet-your-code-lessons.latest"
        hook = {}

        def opener(root, start, end, review=None):
            hook["thread"] = threading.Thread(target=self.hook, args=(self.first, end))
            hook["thread"].start()
            time.sleep(0.5)
            hook["blocked"] = hook["thread"].is_alive()  # the hook waits on the schedule lock
            latest.write_text(f"{start} {end} {review}\n")  # what open_lesson records
            return 0

        with contextlib.redirect_stdout(io.StringIO()):
            schedule.tick(self.repo, at(4, 18), opener)
        hook["thread"].join(20)
        self.assertTrue(hook["blocked"])
        self.assertEqual(self.opened, [], "the commit's own lesson never replaced the review")
        self.assertNotEqual(second, self.first)

    def test_uncommitted_code_edits_make_the_session_wait_and_it_opens_once_they_are_committed(self):
        schedule.set_review(self.repo, "daily", time="18:00", at=at(4, 9))
        self.commit("two")
        (self.repo / "new.py").write_text("def b():\n    return 2\n")  # a new file, not yet added
        (self.repo / "notes.md").write_text("docs do not count\n")
        said = self.tick(at(4, 18))
        self.assertIn("uncommitted edits to new.py", said)
        self.assertEqual(self.opened, [])
        self.assertEqual(schedule.settings(self.repo)["last"]["at"], at(4, 9).isoformat(timespec="seconds"))
        git(self.repo, "add", "new.py")
        git(self.repo, *COMMIT, "-m", "three")
        self.tick(at(4, 18, 30))  # the half-hourly run
        self.assertEqual(self.opened, [(self.first, git(self.repo, "rev-parse", "HEAD"), "daily")])

    def test_every_kind_of_uncommitted_code_edit_makes_a_session_wait(self):
        schedule.set_review(self.repo, "daily", time="18:00", at=at(4, 9))
        self.commit("two")
        (self.repo / "notes.md").write_text("one\n")
        git(self.repo, "add", "notes.md")
        git(self.repo, *COMMIT, "-m", "notes")
        edits = {
            "an unstaged edit": lambda: (self.repo / "app.py").write_text("def a():\n    return 9\n"),
            "a new folder of code": lambda: ((self.repo / "pkg").mkdir(), (self.repo / "pkg" / "b.py").write_text("x = 1\n")),
            "code renamed to text, staged": lambda: git(self.repo, "mv", "app.py", "app.txt"),
            "a manifest": lambda: (self.repo / "package.json").write_text("{}\n"),
        }
        for name, edit in edits.items():
            with self.subTest(edit=name):
                edit()
                self.assertIn("uncommitted edits", self.tick(at(4, 18)))
                self.assertEqual(self.opened, [])
                git(self.repo, "reset", "-q", "--hard")
                git(self.repo, "clean", "-qfd")
        self.tick(at(4, 18, 30))
        self.assertEqual(len(self.opened), 1, "clean, it opens")

    def test_a_commit_lesson_never_replaces_a_scheduled_session_reaching_the_same_commit(self):
        second = self.commit("two")
        (self.repo / ".git" / "meet-your-code-lessons.latest").write_text(f"{self.first} {second} daily\n")
        self.assertIn("already open", self.hook(self.first, second))
        self.assertEqual(self.opened, [])
        third = self.commit("three")
        self.hook(second, third)
        self.assertEqual(self.opened, [(second, third, None)], "a newer commit still opens")

    def test_bad_lengths_are_refused(self):
        for text in ("", "5", "h", "5x", "1h30", "-1h"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                schedule.parse_duration(text)
        self.assertEqual(schedule.parse_duration("1h30m"), timedelta(minutes=90))


class PresetTest(ScheduleCase):
    """#9356's presets set the review through insist.set_review, and its Later goes through the snooze."""

    def test_the_study_session_preset_turns_the_daily_review_on_and_another_preset_off(self):
        git_dir = self.repo / ".git"
        insist.set_review(git_dir, "daily")
        self.assertEqual(schedule.settings(self.repo)["daily"], schedule.DAILY)
        self.assertEqual(self.plist()["StartCalendarInterval"], [{"Hour": 18, "Minute": 0}])
        insist.set_review(git_dir, "off")
        self.assertIsNone(schedule.settings(self.repo)["daily"])
        self.assertFalse(self.loaded())

    def test_a_failed_hand_over_is_tried_again(self):
        with mock.patch.object(schedule, "_launchctl", return_value=(5, "Input/output error")), self.assertRaises(OSError):
            insist.set_review(self.repo / ".git", "daily")
        insist.set_review(self.repo / ".git", "daily")
        self.assertEqual(schedule.settings(self.repo)["daily"], schedule.DAILY)

    def test_a_scheduled_sessions_reminder_keeps_its_kind_for_show_me(self):
        second = self.commit("two")
        insist.remind(self.repo / ".git", self.first, second, "weekly")
        self.assertEqual(insist.reminder(self.repo / ".git"), {"from": self.first, "to": second, "session": "weekly"})
        self.assertTrue(insist.dismiss(self.repo, self.repo / ".git", self.first, second, "seen", "behaviour"))

    def on(self, **asked):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = lessons.turn_on(self.repo, **asked)
        self.assertEqual(code, 0, out.getvalue() + err.getvalue())

    def test_lessons_on_with_no_flags_never_undoes_a_review_set_by_hand(self):
        self.on(preset="finished-features")
        schedule.set_review(self.repo, "daily", time="07:30", at=at(4, 6))
        self.assertEqual(lessons.settings(self.repo)["review"], "daily")
        self.on()
        self.assertEqual(schedule.settings(self.repo)["daily"], "07:30")
        insist.set_review(self.repo / ".git", "daily")
        self.assertEqual(schedule.settings(self.repo)["daily"], "07:30", "the time set by hand stays")

    def test_a_daily_review_turned_off_by_hand_reads_off_and_the_preset_turns_it_back_on(self):
        self.on(preset="study-session")
        self.assertEqual(schedule.settings(self.repo)["daily"], schedule.DAILY)
        schedule.set_review(self.repo, "daily")  # `lessons review daily off`
        found = lessons.settings(self.repo)
        self.assertEqual((found["review"], found["preset"]), ("off", None), "status no longer claims the preset")
        with contextlib.chdir(self.repo), contextlib.redirect_stdout(io.StringIO()) as out:
            lessons.status()
        self.assertIn("review off (a custom mix)", out.getvalue())
        self.on(preset="study-session")
        self.assertEqual(schedule.settings(self.repo)["daily"], schedule.DAILY)
        self.assertEqual(lessons.settings(self.repo)["preset"], "study-session")

    def test_a_failed_hand_over_while_changing_trigger_leaves_hooks_and_settings_as_they_were(self):
        self.on(trigger="commit", preset="as-it-happens")
        hooks = self.repo / ".git" / "hooks"
        before = lessons.settings(self.repo)
        with mock.patch.object(schedule, "_launchctl", return_value=(5, "Input/output error")):
            with self.assertRaises(OSError):
                lessons.turn_on(self.repo, preset="study-session")  # merge trigger, daily review
        self.assertTrue((hooks / "post-commit").exists(), "the commit hook is still there")
        self.assertFalse((hooks / "post-merge").exists(), "no merge hook was written")
        after = lessons.settings(self.repo)
        self.assertEqual(after, before)
        self.assertIsNone(after["problem"])

    def test_a_weekly_review_shows_in_the_settings_and_the_preset_still_matches_by_daily(self):
        self.on(preset="study-session")
        schedule.set_review(self.repo, "weekly", day="fri", time="17:00", at=at(4, 9))
        found = lessons.settings(self.repo)
        self.assertEqual((found["review"], found["preset"]), ("daily+weekly", "study-session"))
        schedule.set_review(self.repo, "daily")
        self.assertEqual(lessons.settings(self.repo)["review"], "weekly")
        self.on()  # keeps what is set
        self.assertEqual((schedule.settings(self.repo)["daily"], schedule.settings(self.repo)["weekly"]), (None, "fri 17:00"))

    def test_a_weekly_review_cannot_be_asked_for_through_the_settings(self):
        self.on(preset="study-session")
        before = (lessons.settings(self.repo), schedule.settings(self.repo))
        for review in ("weekly", "daily+weekly"):
            with self.subTest(review=review), self.assertRaises(lessons.Refused) as refused:
                lessons.choose(self.repo, {"review": review})  # what the page's POST /settings and `lessons on` call
            self.assertIn("lessons review weekly", str(refused.exception))
        self.assertEqual((lessons.settings(self.repo), schedule.settings(self.repo)), before)

    def test_a_failed_review_hand_over_changes_no_other_setting(self):
        self.on(preset="finished-features")
        with mock.patch.object(schedule, "_launchctl", return_value=(5, "Input/output error")):
            with self.assertRaises(OSError):  # main() reports it
                lessons.turn_on(self.repo, preset="study-session")
        found = lessons.settings(self.repo)
        self.assertEqual((found["insistence"], found["review"]), ("background", "off"), "not left quiet with no review")

    def test_later_on_a_reminder_is_held_while_snoozed_and_queued_for_the_review_otherwise(self):
        second = self.commit("two")
        insist.snooze(self.repo, self.first, second, "behaviour")
        self.assertEqual(schedule.quiet_counts(self.repo, self.first, second), [{"what": "1 lesson put off with Later", "count": 1}])
        schedule.set_snooze(self.repo, timedelta(hours=1))
        third = self.commit("three")
        insist.snooze(self.repo, second, third, "behaviour")
        self.assertEqual(schedule.settings(self.repo)["snooze"]["held"], [[second, third]])

    def test_a_review_opens_a_tab_even_where_lessons_are_quiet(self):
        insist.save(self.repo / ".git", {"insistence": "quiet", "wording": "new"})
        second = self.commit("two")
        opened = []
        with (
            mock.patch.object(lessons, "_server_port", return_value=9123),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(lessons.open_lesson(self.repo, self.first, second, opener=opened.append, review="daily"), 0)
            self.assertEqual(lessons.open_lesson(self.repo, self.first, second, opener=opened.append), 0)
        self.assertEqual(len(opened), 1, "the plain lesson waits quietly; the review opens")
        self.assertIn("review=daily", opened[0])

    def test_a_review_in_a_new_repository_covers_its_first_commit(self):
        fresh = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        git(fresh, "init", "-q")
        schedule.set_review(fresh, "daily", time="18:00", at=at(4, 9))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            schedule.tick(fresh, at(4, 18), self.opener)
        self.assertIn("nothing changed", out.getvalue())
        (fresh / "a.py").write_text("x = 1\n")
        git(fresh, "add", "a.py")
        git(fresh, *COMMIT, "-m", "first")
        empty = schedule.settings(fresh)["last"]["commit"]
        with contextlib.redirect_stdout(io.StringIO()):
            schedule.tick(fresh, at(5, 18), self.opener)
        self.assertEqual(self.opened, [(empty, git(fresh, "rev-parse", "HEAD"), "daily")])


class AgentsFolderTest(unittest.TestCase):
    def test_with_MEET_YOUR_CODE_AGENTS_the_agent_is_written_there_and_launchd_never_asked(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(mock.patch.dict(os.environ, {**GIT_ENV, "MEET_YOUR_CODE_AGENTS": str(folder)}))
        git(repo, "init", "-q")
        with mock.patch.object(schedule, "_launchctl") as launchctl:
            schedule.set_review(repo, "daily", time="18:00", at=at(4, 9))
            self.assertEqual(len(list(folder.glob("*.plist"))), 1)
            schedule.set_review(repo, "daily")
        self.assertEqual(list(folder.glob("*.plist")), [])
        launchctl.assert_not_called()


class NewRepositoryTest(ScheduleCase):
    def test_a_snooze_over_a_review_set_before_the_first_commit_opens_one_session_from_the_start(self):
        fresh = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        git(fresh, "init", "-q")
        schedule.set_review(fresh, "daily", time="18:00", at=at(4, 9))
        schedule.set_snooze(fresh, timedelta(hours=1), at=at(4, 17))
        empty = schedule.settings(fresh)["last"]["commit"]
        ends = []
        for n in (1, 2):
            (fresh / "a.py").write_text(f"x = {n}\n")
            git(fresh, "add", "a.py")
            git(fresh, *COMMIT, "-m", str(n))
            ends.append(git(fresh, "rev-parse", "HEAD"))
        state = schedule.settings(fresh)
        state["snooze"]["held"] = [[empty, ends[0]], [ends[0], ends[1]]]  # the first commit's hook starts at nothing
        schedule._write(schedule._git_dir(fresh), state)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(schedule.tick(fresh, at(4, 18), self.opener), 0)
        self.assertEqual(self.opened, [(empty, ends[1], "daily")])


class QuietCountsTest(ScheduleCase):
    def test_counts_this_repositorys_quiet_changes_in_the_range_by_kind(self):
        second, third = self.commit("two"), self.commit("three")
        lines = [
            {"repo": str(self.repo), "to": second, "reasons": ["wording only: a.py", "tests only: tests/t.py"]},
            {"repo": str(self.repo), "to": third, "reasons": ["wording only: b.py", "renamed a -> b in c.py", "new function: f in d.py"]},
            {"repo": str(self.repo), "to": self.first, "reasons": ["wording only: before.py"]},  # before the range
            {"repo": "/another/repo", "to": third, "reasons": ["wording only: x.py"]},
        ]
        (self.home / "quiet.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n")
        found = [q["what"] for q in schedule.quiet_counts(self.repo, self.first, third)]
        self.assertEqual(found, ["2 small text edits", "1 test change", "1 rename", "1 other change"])
        self.assertEqual(schedule.quiet_counts(self.repo, third, third), [])


class CliTest(ScheduleCase):
    def cli(self, *argv):
        with (
            contextlib.chdir(self.repo),
            contextlib.redirect_stdout(io.StringIO()) as out,
            contextlib.redirect_stderr(io.StringIO()) as err,
        ):
            code = main(["lessons", *argv])
        return code, out.getvalue() + err.getvalue()

    def test_review_and_snooze_are_set_shown_and_removed_from_the_command_line(self):
        self.assertEqual(self.cli("review", "daily", "18:00")[0], 0)
        code, said = self.cli("review", "weekly", "fri", "17:00")
        self.assertEqual(code, 0, said)
        self.assertIn("daily at 18:00, weekly on fri at 17:00", said)
        self.assertEqual(self.cli("snooze", "2h")[0], 0)
        code, said = self.cli("status")
        self.assertEqual(code, 0, said)
        self.assertIn("lessons off.", said)
        self.assertIn("review daily at 18:00, weekly on fri at 17:00", said)
        self.assertIn("snoozed until", said)
        self.assertEqual(self.cli("review", "weekly", "off")[0], 0)
        self.assertEqual(self.plist()["StartCalendarInterval"][0], {"Hour": 18, "Minute": 0})
        code, said = self.cli("off")
        self.assertIn("scheduled review and snooze removed", said)
        self.assertFalse(self.loaded())
        self.assertEqual(self.cli("status"), (0, "meet-your-code: lessons off.\n"))

    def test_a_bad_review_or_snooze_says_how_to_write_it(self):
        for argv in (("review", "hourly"), ("review", "daily", "6pm"), ("snooze", "soon")):
            with self.subTest(argv=argv):
                code, said = self.cli(*argv)
                self.assertEqual(code, 1)
                self.assertIn("use", said)

    def test_the_url_and_latest_record_carry_the_session_kind(self):
        a, b = "a" * 40, "b" * 40
        self.assertEqual(lessons.lesson_url(1, a, b, "daily"), f"http://127.0.0.1:1/?from={a}&to={b}&review=daily")
        with self.assertRaises(ValueError):
            lessons.lesson_url(1, a, b, "<b>")
        lessons._record_latest(self.repo / ".git", a, b, "weekly")
        self.assertEqual(lessons.latest_file(self.repo / ".git").read_text(), f"{a} {b} weekly\n")


class CommitTriggerSnoozeTest(ScheduleCase):
    """The real post-commit hook, run by git, while snoozed: it holds the lesson instead of opening it."""

    def test_the_commit_hook_holds_while_snoozed(self):
        stub = (
            "import sys; from meet_your_code import lessons; "
            "lessons._server_port = lambda root: 9123; sys.exit(lessons.main(sys.argv[2:]))"
        )
        with (
            contextlib.chdir(self.repo),
            mock.patch.object(lessons, "command", return_value=[sys.executable, "-c", stub]),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(main(["lessons", "on", "--trigger", "commit"]), 0)
        schedule.set_snooze(self.repo, timedelta(hours=1))
        log = self.repo / ".git" / "meet-your-code-lessons.log"
        (self.repo / "app.py").write_text("def a():\n    return 1\n\ndef b():\n    return 2\n")
        git(self.repo, "add", "app.py")
        git(self.repo, *COMMIT, "-m", "two")
        deadline = time.monotonic() + 20
        while not (log.exists() and log.read_text().endswith("\n")) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertIn("snoozed;", log.read_text())
        self.assertEqual(schedule.settings(self.repo)["snooze"]["held"], [[self.first, git(self.repo, "rev-parse", "HEAD")]])


if __name__ == "__main__":
    unittest.main()
