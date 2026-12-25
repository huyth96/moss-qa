"""Pure daily rollups shared by the queue, calendar and exported report."""
from collections import defaultdict

from fleet import DEFAULT_GOAL, MUMU, is_slot


def summarize(runs, goal=DEFAULT_GOAL):
    """Merge runs from one project and local start date without mutating history.

    Only machines with a result appear in `slots`; a missing one has not run.
    A day tested only on the 12 MuMu machines can never be run again, so a
    later change of the goal does not touch it.
    """
    slots = {}
    latest = None
    for run in sorted(runs, key=lambda r: r.get("id", 0)):
        latest = run
        for row in run.get("results", ()):
            slot = row.get("slot")
            if not is_slot(slot):
                continue
            key = str(slot)
            status = row.get("status")
            if status not in ("pass", "fail", "skip", "cancel"):
                status = "unknown"
            if key in slots and slots[key]["status"] == "pass" and status != "pass":
                continue
            slots[key] = dict(status=status, message=row.get("message") or "", run=run.get("id"))

    if slots and all(int(key) in MUMU for key in slots):
        goal = DEFAULT_GOAL
    passed = sum(item["status"] == "pass" for item in slots.values())
    if latest is None:
        status = "blank"
    elif passed >= goal:
        status = "pass"
    else:
        # A successful partial run counts only the slots it actually covered.
        # A run may also be interrupted before writing its first result.
        unresolved = {item["status"] for item in slots.values()}
        latest_status = latest.get("status", "unknown")
        if latest_status in ("running", "interrupted") or not latest.get("results"):
            unresolved.add(latest_status)
        status = next((s for s in ("running", "fail", "interrupted", "cancel", "skip", "unknown")
                       if s in unresolved), "partial")
    return dict(status=status, passed=passed, goal=goal, slots=slots)


def by_day(runs, goal=DEFAULT_GOAL):
    """Return one rollup per local start date for a single project's history."""
    groups = defaultdict(list)
    for run in runs:
        groups[run["started"][:10]].append(run)
    return {day: summarize(group, goal) for day, group in groups.items()}
