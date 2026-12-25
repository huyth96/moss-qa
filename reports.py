"""Build a self-contained Vietnamese Moss QA report directory. No network access."""

import csv
from collections import Counter
from datetime import date, datetime, timedelta
from html import escape
from math import isfinite
from pathlib import Path
import shutil
import stat
from tempfile import mkdtemp

from daily import by_day, summarize
from fleet import DEFAULT_GOAL, number

LABELS = {
    "pass": "Đạt", "fail": "Lỗi", "skip": "Bỏ qua", "cancel": "Đã hủy",
    "interrupted": "Gián đoạn", "running": "Đang chạy", "unknown": "Chưa rõ",
    "future": "Chưa tới", "blank": "Chưa chạy", "partial": "Chưa đủ",
}
CSV_FIELDS = (
    "Ứng dụng", "Tên gói", "Ngày thứ", "Mã phiên", "Bắt đầu", "Kết thúc",
    "Cách chạy", "Trạng thái phiên", "Máy", "Phiên bản", "Kết quả",
    "Thời gian (giây)", "Chi tiết", "Kết quả ngày", "Số máy đạt trong ngày",
    "Mục tiêu máy", "Máy chưa đạt trong ngày", "Ảnh chụp", "Nhật ký",
)


def _text(value):
    return escape(str(value if value is not None else ""))


def _cell(value):
    """Avoid executing text as a spreadsheet formula when opening the CSV."""
    s = str(value if value is not None else "").replace("\0", "")
    if s.lstrip(" \t\n\r\v\f\ufeff\u200b").startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
        return "'" + s
    return s


def _status(key):
    return key if key in LABELS else "unknown"


def _tag(key):
    key = _status(key)
    return f'<span class="tag {key}">{LABELS[key]}</span>'


def _link(path):
    return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0)
                                     & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _copy_asset(raw, runs, out, name, allowed):
    # Check the entire path before copying. Do not even probe unrelated paths.
    if not raw:
        return ""
    try:
        p = Path(raw)
        if not p.is_absolute() or not p.is_relative_to(runs) or p.suffix.lower() not in allowed:
            return ""
        parts = p.relative_to(runs).parts
        if any(s == ".." or ":" in s for s in parts) or _link(runs):
            return ""
        cursor = runs
        for part in parts:
            cursor = cursor / part
            if _link(cursor):
                return ""
        if not p.is_file() or p.resolve(strict=True) != p or p.stat().st_nlink != 1:
            return ""
        dest = out / "assets" / (name + p.suffix.lower())
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(p, dest)
        return dest.relative_to(out).as_posix()
    except (OSError, RuntimeError, ValueError):
        # A rotating or locked log must not prevent export of other results.
        return ""


def _elapsed(row):
    try:
        n = float(row.get("seconds"))
        return round(n, 2) if isfinite(n) and n >= 0 else None
    except (TypeError, ValueError):
        return None


def _device(profiles, slot):
    return profiles.get(slot) or f"Máy {number(slot)}"


def _timeline(start, history, days, today, profiles, goal):
    counts = Counter()
    sessions = Counter()
    for run in history:
        day = run["started"][:10]
        if start <= date.fromisoformat(day) < start + timedelta(days=14):
            sessions[day] += 1
            counts.update(_status(row.get("status")) for row in run.get("results", []))
    cards = []
    achieved = 0
    empty = summarize([], goal)
    for i in range(14):
        day = start + timedelta(days=i)
        key = day.isoformat()
        summary = days.get(key, empty)
        status = summary["status"]
        if status == "blank" and day > today:
            status = "future"
        achieved += status == "pass"
        score = f'{summary["passed"]}/{summary["goal"]} máy đạt'
        pieces = ""
        for n in sorted(map(int, summary["slots"])):
            state = summary["slots"][str(n)]["status"]
            title = _text(f"{_device(profiles, n)} · {LABELS[state]}")
            pieces += f'<i class="{state}" title="{title}"></i>'
        pieces += '<i class="blank"></i>' * (summary["goal"] - len(summary["slots"]))
        cards.append(f"""<div class="day{' now' if day == today else ''}" title="{sessions[key]} phiên · {score}">
            <div class="dayhead"><b>{day:%d/%m}</b><small>{i+1:02}</small></div>
            <div class="bar">{pieces}</div>{_tag(status)}
            <div class="hint">{score}</div></div>""")
    done = counts["pass"] + counts["fail"]
    rate = f'{counts["pass"] / done:.0%}' if done else "—"
    metrics = (
        ("Ngày đạt", f"{achieved}/14"), ("Ngày có phiên", f"{len(sessions)}/14"),
        ("Số phiên", sum(sessions.values())), ("Lượt đạt", counts["pass"]),
        ("Lượt lỗi", counts["fail"]), ("Tỷ lệ đạt", rate)
    )
    boxes = "".join(f"<div><span>{label}</span><b>{value}</b></div>" for label, value in metrics)
    return boxes, "".join(cards)


def _details(root, out, project, history, start, days, profiles):
    entries = []
    with (out / "results.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
        writer.writerow(CSV_FIELDS)
        for seq, run in enumerate(history, 1):
            when = datetime.fromisoformat(run["started"])
            day = (when.date() - start).days + 1
            in_period = 1 <= day <= 14
            label = f"Ngày {day:02}" if in_period else "Ngoài đợt"
            source = {"manual": "Thủ công", "schedule": "Theo lịch", "all": "Chạy chung",
                      "retry": "Chạy bù"}.get(run.get("source"), "Khác")
            summary = days[when.date().isoformat()]
            pending = ", ".join(_device(profiles, n) for n in sorted(map(int, summary["slots"]))
                                if summary["slots"][str(n)]["status"] != "pass")
            daily_fields = [LABELS[summary["status"]], summary["passed"], summary["goal"], pending]
            key = _status(run.get("status"))
            rid = run.get("id", "")
            head = [project["name"], project["package"], day if in_period else label,
                    rid, run["started"], run.get("ended"), source, LABELS[key]]
            rows = []
            for idx, row in enumerate(run.get("results", []), 1):
                device = _device(profiles, row["slot"])
                version = row.get("version") or ""
                elapsed = _elapsed(row)
                duration = ("%.2f" % elapsed).replace(".", ",") + " s" if elapsed is not None else "—"
                status = _status(row.get("status"))
                msg = row.get("message", "")
                base = f"run-{seq:03d}-{idx:02d}"
                image = _copy_asset(row.get("screenshot"), root / "runs", out, base, {".png"})
                log = _copy_asset(row.get("log"), root / "runs", out, base, {".log", ".txt"})
                links = [f'<a href="{path}">{title}</a>' for title, path in (("Ảnh", image), ("Log", log)) if path]
                writer.writerow(map(_cell, head + [device, version, LABELS[status], elapsed, msg]
                                    + daily_fields + [image, log]))
                rows.append(f"""<tr><td>{_text(device)}</td><td>{_text(version) or '—'}</td>
                    <td>{_tag(status)}</td><td>{duration}</td>
                    <td class="msg">{_text(msg) or '—'}</td><td>{' · '.join(links) or '—'}</td></tr>""")
            if rows:
                content = f"""<div class="wrap"><table><thead><tr><th>Máy</th><th>Phiên bản</th>
                    <th>Kết quả</th><th>Thời gian</th><th>Chi tiết</th><th>Tệp</th></tr></thead>
                    <tbody>{''.join(rows)}</tbody></table></div>"""
            else:
                writer.writerow(map(_cell, head + [""] * 5 + daily_fields + ["", ""]))
                content = '<p class="empty">Chưa ghi nhận kết quả từ thiết bị.</p>'
            entries.append(f"""<article><header><b>{label} · {when:%d/%m/%Y %H:%M:%S}</b>
                <small>#{_text(rid)} · {source}</small>{_tag(key)}</header>{content}</article>""")
    return "".join(entries) or '<p class="empty">Chưa có phiên kiểm thử.</p>'


def export_report(folder: Path, project: dict, history: list, notes: list, profiles: dict, goal: int) -> Path:
    """Export the local QA record and return the absolute path to its HTML page.

    `profiles` maps every machine id to its name, `goal` is the machines a day needs.
    """
    start = date.fromisoformat(project["start"])
    end = start + timedelta(days=13)
    now = datetime.now()
    root = Path(folder).resolve()
    reports = root / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    if _link(reports) or reports.resolve(strict=True) != reports:
        raise ValueError("Thư mục báo cáo không hợp lệ.")
    out = Path(mkdtemp(prefix=f"QA-{now:%Y%m%d-%H%M%S}-", dir=reports))
    days = by_day(history, goal)
    metrics, timeline = _timeline(start, history, days, now.date(), profiles, goal)
    details = _details(root, out, project, history, start, days, profiles)
    mumu = (f" Ngày chỉ chạy trên máy ảo MuMu vẫn tính theo {DEFAULT_GOAL} máy."
            if any(day["goal"] != goal for day in days.values()) else "")
    feedback = "".join(
        f'<div class="note"><small>{_text(note.get("created"))}</small><div class="msg">{_text(note.get("text"))}</div></div>'
        for note in notes
    ) or '<p class="empty">Chưa có ghi chú.</p>'
    target = out / "index.html"
    target.write_text(f"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>{_text(project['name'])} · Moss QA</title><style>{STYLE}</style></head>
<body><main>
<section class="hero"><div class="line"><strong>◈ &nbsp; MOSS QA</strong>
<a href="results.csv" download>Tải kết quả CSV ↓</a></div>
<div class="eyebrow">BÁO CÁO KIỂM THỬ &nbsp; / &nbsp; {start:%d.%m.%Y} – {end:%d.%m.%Y}</div>
<h1>{_text(project['name'])}</h1><div class="package">{_text(project['package'])}</div></section>
<section class="metrics">{metrics}</section>
<h2>Tiến độ 14 ngày</h2>
<p>Một ngày đạt khi có ít nhất {goal} máy, mỗi máy đạt ít nhất một lần trong ngày đó.{mumu} Mỗi đoạn màu tương ứng với một máy đã thử, phần xám là chưa có kết quả.</p>
<div class="days">{timeline}</div>
<p>Xanh là đạt, đỏ là lỗi, vàng là bỏ qua hoặc hủy. Ngày tính theo thời điểm bắt đầu phiên trên máy tính.</p>
<p>Thống kê theo lượt vẫn giữ mọi lần chạy, kể cả khi chạy bù thành công. Tỷ lệ đạt chỉ tính trên các lượt đã đạt hoặc gặp lỗi.</p>
<h2>Ghi chú kiểm thử</h2><div class="notes">{feedback}</div>
<h2>Lịch sử các phiên</h2><p>Các phiên ngoài đợt được liệt kê riêng theo ngày và không tính vào số liệu 14 ngày.</p>
{details}
<footer>Moss QA · Xuất lúc {now:%H:%M:%S %d/%m/%Y} giờ máy tính. Báo cáo chỉ ghi nhận kiểm thử kỹ thuật.
Giữ nguyên cấu trúc thư mục khi chuyển báo cáo. Ảnh và nhật ký có thể chứa dữ liệu riêng tư.</footer>
</main></body></html>""", encoding="utf-8")
    return target


STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f3f6f3;color:#182e27;font:14px/1.55 'Segoe UI',Arial,sans-serif;font-variant-numeric:tabular-nums}
main{width:min(1120px,94%);margin:30px auto}
.hero{background:#104636;color:white;padding:24px 32px 30px;border-radius:18px 18px 0 0;overflow-wrap:anywhere}
.line,header,.dayhead{display:flex;align-items:center;justify-content:space-between;gap:10px}
.line strong,.eyebrow{letter-spacing:1.5px}
a{color:#117354;text-underline-offset:3px;font-weight:600}
.hero a{color:#104636;background:#c8f5c8;padding:8px 16px;border-radius:22px;text-decoration:none}
.eyebrow{font-size:12px;color:#c8f5c8;margin:32px 0 4px}
h1{font-size:clamp(24px,3vw,38px);line-height:1.2;letter-spacing:-.7px;margin:6px 0 10px}
.package{font:14px Consolas,monospace;color:#dcf0e7}
.metrics,.day,.notes,article,.empty{background:white;border:1px solid #dce6df;border-radius:12px}
.metrics{display:grid;grid-template-columns:repeat(6,1fr);border-radius:0 0 18px 18px;padding:23px 0}
.metrics div{padding:0 16px;border-right:1px solid #e2e9e4}
.metrics div:last-child{border:0}
.metrics b{display:block;font-size:27px;color:#104636}
.metrics span,small,.hint,p,footer{color:#546b61}
h2{font-size:21px;margin:32px 0 8px;letter-spacing:-.3px}
p{margin:0 0 12px;font-size:13px}
.days{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px;margin:15px 0}
.day{padding:12px 14px}
.now{border-color:#117354;box-shadow:inset 0 0 0 1px #117354}
.dayhead,.hint{font-size:13px}
.bar{display:flex;gap:1px;height:5px;background:#e4ece7;border-radius:4px;overflow:hidden;margin:11px 0}
.bar i{background:#d5ded9;flex:1}
.bar .pass{background:#19825c}.bar .fail{background:#d15345}
.bar .skip,.bar .interrupted,.bar .cancel{background:#d2a04a}
.tag{display:inline-block;background:#edf1ef;color:#4c635b;padding:3px 9px;border-radius:18px;font-weight:600;font-size:12px;white-space:nowrap}
.tag.pass{background:#ddf5e6;color:#11623f}
.tag.fail{background:#ffe7e1;color:#a03429}
.tag.skip,.tag.interrupted,.tag.cancel,.tag.partial{background:#fcf1d7;color:#865713}
.tag.running{color:#1e5884;background:#dfedfc}.hint{margin:5px 0 0}
.notes .empty,article .empty{border:0;margin:0}
.note,.empty{padding:14px 18px}.note+.note{border-top:1px solid #e4ece7}
article{margin:12px 0;overflow:hidden}
header{justify-content:flex-start;padding:13px 16px;flex-wrap:wrap}
header .tag{margin-left:auto}
.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;padding:10px 14px;vertical-align:top;border-top:1px solid #e5eee8;overflow-wrap:anywhere}
th{background:#f3f8f5;color:#496259;font-size:12px;white-space:nowrap}
td:nth-child(4),td:last-child{white-space:nowrap}
td:first-child{min-width:110px;max-width:200px}
td:nth-child(2){max-width:155px}
.msg{white-space:pre-wrap;overflow-wrap:anywhere}
footer{margin-top:28px;padding:16px 0;border-top:1px solid #cddbd1;font-size:12px}
@media screen and (max-width:830px){.days{grid-template-columns:repeat(4,1fr)}.metrics div{padding:0 10px}}
@media screen and (max-width:540px){.hero{padding:16px}.line{font-size:12px}.days,.metrics{grid-template-columns:repeat(2,1fr)}.metrics{gap:15px;padding:16px}.metrics div{border:0}.metrics b{font-size:22px}}
@page{size:A4 portrait;margin:12mm}
@media print{
*{print-color-adjust:exact;-webkit-print-color-adjust:exact}
body{background:white;font-size:10pt}main{margin:0;width:100%}
.hero a{display:none}.hero{padding:16px}.eyebrow{margin-top:14px}
.metrics{padding:12px 0}.metrics div{padding:0 10px}
.metrics b{font-size:16pt}.days{gap:4px}.day{padding:7px}
.tag,.hint,.dayhead,table,th,p{font-size:8pt}
.tag{padding:2px 5px}th,td{padding:5px}
header,h2{break-after:avoid}.note,tr,.days,.metrics{break-inside:avoid}
article,.wrap{overflow:visible}h2{margin-top:18px;font-size:13pt}
}
"""
