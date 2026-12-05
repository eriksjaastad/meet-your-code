"""The `local` lesson trigger (#9348): watch a working tree and teach once a burst of saved code edits settles.

watchfiles does the watching (the OS's file events, not a poller walking the tree; the standard library has
none). This module decides which changed paths are code: a file a reader would chart, by the rule changes.py
already uses, that git does not ignore. So .git, build output, tests and notes never trigger. It also groups
a burst itself: watchfiles groups only changes that arrive within its step, and macOS hands over file events
in chunks about a second apart, so one burst of saves came through as two.
"""

import sys
import time
from pathlib import Path

import watchfiles

from meet_your_code import changes
from meet_your_code.state import PlanError

QUIET_MS = 2000  # a burst of saves gives one lesson once no code change arrived for this long (> macOS's ~1 s chunks)
MOST_MS = 6000  # a burst that never goes quiet still gives a lesson by then, inside the ~10 s the card asks for
TICK_MS = 250


def code_changes(root, paths):
    """The paths among `paths` (absolute, as the watcher reports them) that are code under `root` a reader would
    chart and git does not ignore, relative to `root`."""
    root = Path(root)
    code = []
    for path in paths:
        try:
            relative = Path(path).relative_to(root)
        except ValueError:  # governance: allow-silent SF002: a path outside the folder is not its code
            continue
        # A folder holding its own .git is another repository (a submodule, say), whose code this one does not chart.
        nested = any((root / folder / ".git").exists() for folder in relative.parents if folder != Path("."))
        if changes._readable(root, relative) and not nested:
            code.append(str(relative))
    if not code:
        return []
    # Exit 0: some are ignored (listed), 1: none are, anything else: git failed.
    done = changes._run(root, "check-ignore", "-z", "--stdin", stdin="\0".join(code) + "\0")
    if done.returncode not in (0, 1):
        raise PlanError(f"git check-ignore failed: {done.stderr.strip() or f'exit {done.returncode}'}")
    ignored = set(done.stdout.split("\0"))
    return [path for path in code if path not in ignored]


def run(root, teach, stop_event=None):
    """Call `teach()` after each settled burst of saves that changed code under `root`, until `stop_event` is set."""
    root = Path(root).resolve()  # the watcher reports resolved paths (/private/var for /var on macOS)
    first = last = None  # when the unsettled burst's first and latest code change arrived
    # An empty batch every TICK_MS lets a settled burst be taught with no further change arriving.
    batches = watchfiles.watch(
        root, stop_event=stop_event, rust_timeout=TICK_MS, yield_on_timeout=True, raise_interrupt=False
    )
    for batch in batches:
        now = time.monotonic()
        try:
            code = batch and code_changes(root, [path for _, path in batch])
        except PlanError as exc:  # said in the watcher's log; the watch goes on for the next save
            print(f"meet-your-code: could not tell whether these saves are code: {exc}", file=sys.stderr, flush=True)
            code = []
        if code:
            first, last = first or now, now
        if first and (now - last >= QUIET_MS / 1000 or now - first >= MOST_MS / 1000):
            first = last = None
            teach()
