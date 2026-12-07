"""How insistent lessons are and what their reminder says, with three presets that set everything at once (#9356,
D-037). People learn differently: as it happens, finished features only, or in a study session. Each preset is one
choice of trigger, threshold, insistence, wording and review, so the right amount of insistent is one click away.
Settings live in the repository's .git folder beside the trigger and threshold `lessons on` saves there."""

import os
from pathlib import Path

from meet_your_code import worth

# How a lesson worth teaching reaches you, least insistent first.
INSISTENCE = {
    "quiet": "Only mark the tab",  # an open lesson tab counts it in its title and favicon; no tab ever opens
    "background": "Open a tab in the background",  # today's behaviour (#9347): a tab opens without taking focus
    "reminder": "Keep a reminder until I look",  # the tab opens, and its reminder stays until opened or snoozed
}
# What the reminder says: the code behind the change, never git mechanics.
WORDINGS = {
    "new": "Something new you haven't seen",
    "question": "What's the code behind the change you just made?",
}
# Whether the day's quiet changes come back as a review (#9351 owns the schedule; see set_review).
# A preset sets only the daily review; a weekly one set with `lessons review weekly` shows too, never changed here.
REVIEWS = ("off", "daily", "weekly", "daily+weekly")  # what read() shows
ASKED_REVIEWS = ("off", "daily")  # what a preset, `lessons on` or the page may ask for
PRESETS = {
    "as-it-happens": {
        "name": "As it happens",
        "about": "After each commit worth teaching, a lesson opens in the background with a question while it is "
        "fresh, and its reminder stays until you look.",
        "trigger": "commit", "threshold": "behaviour", "insistence": "reminder", "wording": "question", "review": "off",
    },
    "finished-features": {
        "name": "Finished features",
        "about": "After each merge worth teaching, a lesson opens in a background tab.",
        "trigger": "merge", "threshold": "behaviour", "insistence": "background", "wording": "new", "review": "off",
    },
    "study-session": {
        "name": "Study session",
        "about": "No tab opens when you merge. Lessons wait for one review a day, at {daily}, which opens them "
        "together in a background tab.",
        "trigger": "merge", "threshold": "behaviour", "insistence": "quiet", "wording": "new", "review": "daily",
    },
}
DEFAULT_PRESET = "finished-features"  # what lessons did before #9356, so an earlier install keeps behaving the same
FIELDS = ("trigger", "threshold", "insistence", "wording", "review")
SAVED = {"insistence": INSISTENCE, "wording": WORDINGS, "review": REVIEWS}  # the fields this module keeps


def choices(daily=None):
    """Every choice in the words the local page shows them in, so the page keeps no copy of its own. `daily` is the
    daily review's time already set, which a preset keeps (set_review); else the one it would set."""
    from meet_your_code import schedule  # here, not at the top: schedule imports lessons, which imports this module

    return {
        "presets": {key: {"name": p["name"], "about": p["about"].format(daily=daily or schedule.DAILY)}
                    for key, p in PRESETS.items()},
        "insistence": INSISTENCE,
        "wordings": WORDINGS,
    }


def state_file(git_dir, name):
    """One of the files in .git where lessons keep this repository's state."""
    return Path(git_dir) / f"meet-your-code-lessons.{name}"


def read(git_dir):
    """The saved insistence and wording, each the default preset's when none (or an unknown one) is saved, and the
    review: "daily" while the scheduled daily review (#9351) is on, else "off". The schedule is the one record of
    it, so `lessons review daily off` and the preset never disagree."""
    from meet_your_code import schedule  # here, not at the top: schedule imports lessons, which imports this module

    found = {}
    for name in ("insistence", "wording"):
        path = state_file(git_dir, name)
        word = path.read_text().strip() if path.exists() else ""
        found[name] = word if word in SAVED[name] else PRESETS[DEFAULT_PRESET][name]
    try:
        scheduled = schedule.settings(git_dir)
    except OSError:  # governance: allow-silent SF002: lessons.settings names the unreadable schedule; Off clears it
        scheduled = {"daily": None, "weekly": None}
    found["review"] = "+".join(k for k in ("daily", "weekly") if scheduled[k]) or "off"
    return found


def save(git_dir, values):
    """Save the insistence and wording (the review is set first, by set_review, since it can fail)."""
    for name in ("insistence", "wording"):
        _write(state_file(git_dir, name), values[name])


def set_review(git_dir, review):
    """Make the scheduled daily review (#9351) match a preset's choice: "daily" turns it on (at schedule.DAILY) when
    it is off, "off" turns it off when it is on. A daily review already on keeps its time, and `lessons on` with no
    flags reads "daily" back from the schedule, so it never undoes a review set with `lessons review`."""
    from meet_your_code import schedule  # here, not at the top: schedule imports lessons, which imports this module

    on, want = bool(schedule.settings(git_dir)["daily"]), "daily" in review
    if want and not on:
        schedule.set_review(git_dir, "daily", time=schedule.DAILY)
    elif on and not want:
        schedule.set_review(git_dir, "daily")


def forget(git_dir, checkout_dir):
    """Remove the saved settings, as `lessons off` removes the trigger and threshold, and the checkout's reminder."""
    for name in SAVED:
        state_file(git_dir, name).unlink(missing_ok=True)  # governance: allow-delete DS001: our own saved settings, which lessons on writes
    end_reminder(checkout_dir)


def resolve(asked, saved):
    """Every field: the one asked for, else the asked preset's, else the one saved, else the default preset's.
    Unknown values are refused with ValueError, so a page or a hand-made request cannot save one."""
    preset = asked.get("preset")
    if preset is not None and preset not in PRESETS:
        raise ValueError(f"no preset called {preset!r}; there are {', '.join(PRESETS)}")
    if asked.get("review") not in (None, *ASKED_REVIEWS):  # weekly is shown, never set here
        raise ValueError(f"review {asked['review']!r} can be asked as {' or '.join(ASKED_REVIEWS)}; "
                         "a weekly review is set with `meet-your-code lessons review weekly DAY HH:MM`")
    values = {}
    for name in FIELDS:
        value = asked.get(name)
        if value is None:
            value = PRESETS[preset][name] if preset else saved.get(name) or PRESETS[DEFAULT_PRESET][name]
        values[name] = value
    for name, allowed in SAVED.items():
        if values[name] not in allowed:
            raise ValueError(f"{name} {values[name]!r} is not one of {', '.join(allowed)}")
    return values


def preset_of(values):
    """The preset whose every field matches `values`, or None when they are a custom mix."""
    def same(p, name):  # a preset says only whether the daily review is on, whatever weekly one is set too
        if name == "review":
            return ("daily" in p["review"]) == ("daily" in str(values.get("review")))
        return p[name] == values.get(name)

    return next((key for key, p in PRESETS.items() if all(same(p, name) for name in FIELDS)), None)


def remind(git_dir, start, end, session=None):
    """Keep a reminder for the lesson start..end (a scheduled session's, #9351, named by `session`) until it is
    opened or snoozed; a newer lesson's replaces it."""
    _write(state_file(git_dir, "reminder"), " ".join([start, end, *([session] if session else [])]))


def reminder(git_dir):
    """The lesson range a reminder waits on, as {"from", "to"} and "session" for a scheduled one (#9351), or None
    when none waits (OSError for a broken file)."""
    path = state_file(git_dir, "reminder")
    try:
        start, end, *session = path.read_text().split()
    except FileNotFoundError:  # governance: allow-silent SF002: no file means no reminder waits
        return None
    except ValueError:
        raise OSError(f"{path} does not hold one lesson range") from None
    if len(session) > 1:
        raise OSError(f"{path} does not hold one lesson range")
    return {"from": start, "to": end, **({"session": session[0]} if session else {})}


def waiting(git_dir, settings_dir):
    """The reminder that waits in the checkout at `git_dir`, while the insistence saved in `settings_dir` is still
    reminder: lowering it (or `lessons off`, from any worktree) quiets a reminder kept from before."""
    return reminder(git_dir) if read(settings_dir)["insistence"] == "reminder" else None


def end_reminder(git_dir):
    """Remove the checkout's reminder, whatever lesson it was for."""
    state_file(git_dir, "reminder").unlink(missing_ok=True)  # governance: allow-delete DS001: our own reminder, which remind writes


def dismiss(root, git_dir, start, end, action, threshold):
    """End the reminder for start..end because it was opened ("seen") or snoozed ("later"). A newer lesson's reminder
    stays, so a click on a page that had not caught up yet never clears it. Whether one was ended."""
    if action not in ("seen", "later"):
        raise ValueError(f"unknown action {action!r}")
    waiting = reminder(git_dir)
    if not waiting or (waiting["from"], waiting["to"]) != (start, end):
        return False
    if action == "later":  # queued before it ends, so a failed write keeps the reminder for another try
        snooze(root, start, end, threshold)
    end_reminder(git_dir)
    return True


SNOOZED = "snoozed: Later on its reminder"
QUIETED = "waiting: lessons are quiet here, so no tab opened"


def snooze(root, start, end, threshold):
    """Later on a reminder: while `lessons snooze` runs (#9351) the lesson is held for the session at its end;
    otherwise it goes in quiet.jsonl, the queue the next review reads, so it is not lost."""
    from meet_your_code import schedule  # here, not at the top: schedule imports lessons, which imports this module

    if not schedule.hold(root, start, end):
        worth.note_quiet(root, start, end, {"weight": "", "reasons": [("", SNOOZED)]}, threshold)


def _write(path, word):
    """Write one setting whole, so a crash leaves the old value or the new one."""
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_text(f"{word}\n")
    os.replace(part, path)
