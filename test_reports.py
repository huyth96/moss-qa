import csv
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fleet import MUMU, legacy_name
from reports import export_report

NAMES = {n: legacy_name(n) for n in MUMU} | {n: f"Galaxy {n - 100:02}" for n in range(101, 116)}


def export(root, project, history, notes, profiles=NAMES, goal=12):
    return export_report(root, project, history, notes, profiles, goal)


class ReportTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.runs = self.root / "runs"
        self.runs.mkdir()
        self.project = {"id": 1, "name": "Thử <script> & '", "package": "com.example.app",
                        "start": "2026-12-01"}
        self.run1 = {"id": 2, "started": "2026-12-14 11:00:00", "ended": "2026-12-14 11:03:00",
                     "source": "manual", "status": "fail", "results": []}

    @staticmethod
    def _csv(target):
        with (target.parent / "results.csv").open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.reader(stream))

    def test_empty(self):
        target = export(self.root, self.project, [], [])
        self.assertTrue(target.is_absolute())
        self.assertTrue(target.is_relative_to(self.root / "reports"))
        html = target.read_text("utf-8")
        self.assertIn("0/14", html)
        self.assertIn("Chưa có phiên kiểm thử.", html)
        self.assertNotIn("100%", html.split("</style>")[-1])
        self.assertEqual(len(self._csv(target)), 1)
        self.assertNotEqual(target, export(self.root, self.project, [], []))
        self.assertEqual(html.count('<i class="blank"></i>'), 14 * 12)

    def _bar(self, target, day):
        """Machine segments of one calendar day, in display order."""
        card = target.read_text(encoding="utf8").split(f"<b>{day}</b>")[1].split("</div><span")[0]
        return re.findall(r'<i class="(\w+)"(?: title="([^"]*)")?>', card)

    def test_names_come_from_profiles_for_phones_and_old_emulators(self):
        self.run1["results"] = [dict(slot=3, status="pass"), dict(slot=101, status="fail"),
                                dict(slot=102, status="pass"), dict(slot=140, status="pass")]
        names = NAMES | {101: '=Máy <b> của "Lan"'}
        target = export(self.root, self.project, [self.run1], [], names)
        rows = self._csv(target)[1:]
        self.assertEqual([r[8] for r in rows], ["MuMu 03", '\'=Máy <b> của "Lan"', "Galaxy 02", "Máy 40"])
        self.assertEqual(rows[0][16], '\'=Máy <b> của "Lan"')
        page = target.read_text(encoding="utf8")
        self.assertNotIn("Máy <b>", page)
        self.assertIn("<td>=Máy &lt;b&gt; của &quot;Lan&quot;</td>", page)
        self.assertEqual(self._bar(target, "14/12")[:4], [
            ("pass", "MuMu 03 · Đạt"), ("fail", "=Máy &lt;b&gt; của &quot;Lan&quot; · Lỗi"),
            ("pass", "Galaxy 02 · Đạt"), ("pass", "Máy 40 · Đạt")])

    def test_day_bar_is_padded_to_the_goal_and_never_cut(self):
        self.run1["results"] = [dict(slot=n, status="pass") for n in (101, 102, 103)]
        for goal, blanks, status in ((5, 2, "Chưa đủ"), (3, 0, "Đạt"), (2, 0, "Đạt")):
            with self.subTest(goal=goal):
                target = export(self.root, self.project, [self.run1], [], goal=goal)
                self.assertEqual([s for s, _ in self._bar(target, "14/12")], ["pass"] * 3 + ["blank"] * blanks)
                page = target.read_text(encoding="utf8")
                self.assertIn(f"3/{goal} máy đạt", page)
                self.assertIn(f"có ít nhất {goal} máy", page)
                header, *rows = self._csv(target)
                self.assertEqual(header[13:17], ["Kết quả ngày", "Số máy đạt trong ngày", "Mục tiêu máy",
                                                 "Máy chưa đạt trong ngày"])
                self.assertEqual(rows[0][13:17], [status, "3", str(goal), ""])

    def test_emulator_days_keep_the_goal_they_were_run_for(self):
        old = dict(self.run1, id=1, started="2026-12-13 09:00:00", status="pass",
                   results=[dict(slot=n, status="pass") for n in range(1, 12)])
        self.run1.update(status="pass", results=[dict(slot=101, status="pass"), dict(slot=102, status="pass")])
        target = export(self.root, self.project, [self.run1, old], [], goal=2)
        page = target.read_text(encoding="utf8")
        self.assertIn("Ngày đạt</span><b>1/14", page)
        self.assertIn("11/12 máy đạt", page)
        self.assertIn("2/2 máy đạt", page)
        self.assertIn("có ít nhất 2 máy", page)
        self.assertIn("MuMu vẫn tính theo 12 máy", page)
        self.assertEqual([s for s, _ in self._bar(target, "13/12")], ["pass"] * 11 + ["blank"])
        self.assertEqual([r[13:16] for r in self._csv(target)[1:3]], [["Đạt", "2", "2"]] * 2)
        self.assertEqual(self._csv(target)[-1][13:16], ["Chưa đủ", "11", "12"])
        self.assertNotIn("MuMu", export(self.root, self.project, [self.run1], [], goal=2).read_text(encoding="utf8"))

    def test_calendar_retry_counts_distinct_slots_and_keeps_original_error(self):
        first = dict(self.run1, id=7, source="all",
                     results=[dict(slot=i, status="fail" if i == 105 else "pass")
                              for i in range(101, 113)])
        retry = dict(self.run1, id=8, status="pass", source="retry",
                     results=[dict(slot=105, status="pass")])
        target = export(self.root, self.project, [retry, first], [])
        html = target.read_text(encoding="utf8")
        self.assertIn("Ngày đạt</span><b>1/14", html)
        self.assertIn("12/12 máy đạt", html)
        self.assertIn("Lượt lỗi</span><b>1", html)
        self.assertIn("92%", html)
        self.assertIn("Chạy chung", html)
        self.assertIn("Chạy bù", html)
        header, *items = self._csv(target)
        self.assertEqual(len(items), 13)
        for item in items:
            self.assertEqual(len(item), len(header))
            self.assertEqual(item[13:17], ["Đạt", "12", "12", ""])
        self.assertEqual(items[5][10], "Lỗi")
        self.assertEqual(items[0][10], "Đạt")

    def test_partial_sets_do_not_cross_days(self):
        first = dict(self.run1, status="pass", results=[dict(slot=i, status="pass") for i in range(101, 111)]
                     + [dict(slot=111, status="skip")])
        second = dict(self.run1, id=1, started="2026-12-13 17:15:00", status="pass",
                      results=[dict(slot=112, status="pass")])
        target = export(self.root, self.project, [first, second], [])
        html = target.read_text(encoding="utf8")
        self.assertIn("Ngày đạt</span><b>0/14", html)
        self.assertIn("10/12 máy đạt", html)
        self.assertIn("1/12 máy đạt", html)
        self.assertNotIn("12/12 máy đạt", html)
        rows = self._csv(target)
        self.assertEqual(rows[1][13:17], ["Bỏ qua", "10", "12", "Galaxy 11"])
        self.assertEqual(rows[-1][13:17], ["Chưa đủ", "1", "12", ""])

    def test_detailed(self):
        image, log = self.runs / "capture.png", self.runs / "data.log"
        image.write_bytes(b"test fixture")
        log.write_text("text")
        self.run1["results"] = [
            {"slot": 3, "status": "fail", "message": "\t=1+2", "version": "+1", "seconds": 4.6,
             "screenshot": str(image), "log": str(log)},
            {"slot": 5, "status": "pass", "message": "Kết quả, \n<b>", "seconds": 0.25},
        ]
        old = dict(self.run1, id=1, started="2026-11-30 23:59:59", results=[self.run1["results"][1]])
        target = export(self.root, self.project, [self.run1, old], [{"text": "<b>Ghi chú</b>"}])
        page = target.read_text("utf8")
        self.assertNotIn("<script>", page)
        for expected in ["50%", "Ngày 14", "1/14", "Ngoài đợt", "MuMu 03", "4,60 s",
                         "&lt;script&gt;", "&lt;b&gt;Ghi chú&lt;/b&gt;"]:
            self.assertIn(expected, page)
        self.assertTrue((target.parent / "results.csv").read_bytes().startswith(b"\xef\xbb\xbf"))
        rows = self._csv(target)
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[1][2], "14")
        self.assertEqual(rows[1][9], "'+1")
        self.assertEqual(rows[1][12], "'\t=1+2")
        self.assertEqual(rows[2][12], "Kết quả, \n<b>")
        self.assertEqual(rows[3][2], "Ngoài đợt")
        for name, src in zip(rows[1][-2:], [image, log]):
            self.assertIn(f'href="{name}"', page)
            self.assertEqual((target.parent / name).read_bytes(), src.read_bytes())

    def test_outside_paths_rejected(self):
        outside = self.root / "outside.txt"
        outside.write_text("private")
        bad = self.runs / "hidden.exe"
        bad.write_text("other")
        external = [outside, self.runs / ".." / outside.name, bad, self.runs / "missing.png", "./fake.png"]
        try:
            link = self.runs / "linked.txt"
            link.hardlink_to(outside)
            external.append(link)
        except OSError:
            pass
        self.run1["results"] = [dict(slot=i, status="skip", log=p, screenshot=p)
                                for i, p in enumerate(external, 1)]
        target = export(self.root, self.project, [self.run1], [])
        self.assertFalse((target.parent / "assets").exists())
        self.assertTrue(all(row[-2:] == ["", ""] for row in self._csv(target)[1:]))
        self.assertNotIn("outside.txt", target.read_text("utf8"))

    def test_interrupted(self):
        report = export(self.root, self.project, [dict(self.run1, status="interrupted")], [])
        self.assertIn("Gián đoạn", report.read_text("utf8"))
        rows = self._csv(report)
        self.assertEqual(len(rows[0]), len(rows[1]))
        self.assertEqual(rows[1][7], "Gián đoạn")


if __name__ == "__main__":
    unittest.main()
