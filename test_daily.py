from copy import deepcopy
import unittest

from daily import by_day, summarize
from fleet import MUMU

PHONES = range(101, 113)


def make_run(rid, statuses, state="pass", day="2026-12-16"):
    return dict(id=rid, started=day + " 09:00:00", status=state,
                results=[dict(slot=n, status=status, message=f"lượt {rid}")
                         for n, status in statuses.items()])


class DailyTests(unittest.TestCase):
    def test_empty_and_success_without_records(self):
        self.assertEqual(summarize([]), dict(status="blank", passed=0, goal=12, slots={}))
        self.assertEqual(summarize([make_run(1, {})])["status"], "partial")
        for state in ("running", "interrupted", "cancel", "fail", "skip"):
            self.assertEqual(summarize([make_run(1, {}, state)])["status"], state)

    def test_only_distinct_known_machines_count(self):
        runs = [make_run(i, {103: "pass"}) for i in range(1, 16)]
        runs.append(make_run(16, {13: "pass", 0: "pass", 100: "pass", True: "pass", "102": "pass"}))
        summary = summarize(reversed(runs))
        self.assertEqual(summary, dict(status="partial", passed=1, goal=12,
                                       slots={"103": dict(status="pass", message="lượt 15", run=15)}))

    def test_goal_decides_when_the_day_is_done(self):
        runs = [make_run(1, {101: "pass", 102: "pass", 103: "fail"}, "fail")]
        for goal, status in ((1, "pass"), (2, "pass"), (3, "fail")):
            with self.subTest(goal=goal):
                day = summarize(runs, goal)
                self.assertEqual((day["status"], day["passed"], day["goal"]), (status, 2, goal))
        self.assertEqual(summarize([make_run(1, {101: "pass"})], 2)["status"], "partial")
        self.assertEqual(by_day(runs, 2)["2026-12-16"], summarize(runs, 2))

    def test_more_machines_than_the_goal(self):
        day = summarize([make_run(1, {n: "pass" for n in range(101, 116)})])
        self.assertEqual((day["status"], day["passed"], len(day["slots"])), ("pass", 15, 15))

    def test_old_emulators_still_count_together_with_phones(self):
        self.assertEqual(summarize([make_run(1, {n: "pass" for n in MUMU})])["status"], "pass")
        mixed = summarize([make_run(1, {n: "pass" for n in range(1, 7)}),
                           make_run(2, {n: "pass" for n in range(101, 107)})])
        self.assertEqual((mixed["status"], mixed["passed"]), ("pass", 12))
        self.assertEqual((mixed["slots"]["1"]["run"], mixed["slots"]["101"]["run"]), (1, 2))

    def test_changed_goal_leaves_days_on_the_emulators_alone(self):
        full, short = make_run(1, {n: "pass" for n in MUMU}), make_run(2, {n: "pass" for n in range(1, 12)}, day="2026-12-17")
        for goal in (3, 12, 15):
            with self.subTest(goal=goal):
                days = by_day([full, short], goal)
                self.assertEqual([(d["status"], d["passed"], d["goal"]) for d in days.values()],
                                 [("pass", 12, 12), ("partial", 11, 12)])
                # From the first phone on, the day can still reach the goal of today.
                self.assertEqual(summarize([short, make_run(3, {101: "fail"}, "fail")], goal)["goal"], goal)

    def test_retry_in_any_order_keeps_history_intact(self):
        runs = [make_run(8, {i: "pass" if i != 105 else "fail" for i in PHONES}, "fail"),
                make_run(9, {105: "pass"})]
        untouched = deepcopy(runs)
        before = summarize([runs[0]])
        self.assertEqual(before["status"], "fail")
        self.assertEqual(before["passed"], 11)
        self.assertEqual(before["slots"]["105"], dict(status="fail", message="lượt 8", run=8))
        after = summarize(runs)
        self.assertEqual(after, summarize(runs[::-1]))
        self.assertEqual(after["status"], "pass")
        self.assertEqual(after["passed"], 12)
        self.assertEqual(after["slots"]["105"]["run"], 9)
        self.assertEqual(after["slots"]["107"]["run"], 8)
        self.assertEqual(runs, untouched)

    def test_later_attempt_does_not_remove_an_earned_pass(self):
        full = make_run(21, {i: "pass" for i in PHONES})
        for state in ("fail", "cancel", "skip"):
            failed = make_run(22, {110: state}, state)
            summary = summarize([failed, full])
            self.assertEqual(summary["slots"]["110"]["run"], 21)
            self.assertEqual(summary["status"], "pass")

    def test_failed_repeat_of_green_slot_is_still_a_partial_day(self):
        partial = make_run(4, {101: "pass"})
        failed = make_run(5, {101: "fail"}, "fail")
        day = summarize([failed, partial])
        self.assertEqual(day["status"], "partial")
        self.assertEqual(day["passed"], 1)
        self.assertEqual(day["slots"]["101"]["run"], 4)
        self.assertEqual(summarize([partial, make_run(6, {}, "fail")])["status"], "fail")
        self.assertEqual(summarize([partial, make_run(7, {103: "fail"}, "fail")])["status"], "fail")

    def test_most_recent_unsuccessful_result_and_unknown(self):
        runs = [make_run(1, {108: "fail"}, "fail"),
                make_run(3, {108: "skip"}, "skip"), make_run(2, {108: "cancel"}, "cancel")]
        summary = summarize(runs)
        self.assertEqual(summary["slots"]["108"], dict(status="skip", message="lượt 3", run=3))
        self.assertEqual(summary["status"], "skip")
        self.assertEqual(summarize([make_run(4, {101: "unexpected"})])["status"], "unknown")

    def test_day_boundary_and_untested_slot(self):
        a = make_run(1, {i: "pass" for i in range(101, 112)})
        a["started"] = "2026-12-15 23:59:59"
        a["ended"] = "2026-12-16 00:00:10"
        b = make_run(2, {112: "pass"})
        days = by_day([b, a])
        self.assertEqual(days["2026-12-15"]["status"], "partial")
        self.assertEqual(days["2026-12-15"]["passed"], 11)
        self.assertNotIn("112", days["2026-12-15"]["slots"])
        self.assertEqual(days["2026-12-16"]["status"], "partial")
        self.assertEqual(days["2026-12-16"]["passed"], 1)
        self.assertEqual(by_day([]), {})


if __name__ == "__main__":
    unittest.main()
