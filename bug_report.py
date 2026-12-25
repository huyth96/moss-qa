"""One zip that lets somebody else find out what went wrong. Everything stays on the PC until the user sends it."""
import csv
import ctypes
from datetime import datetime, timedelta
import io
import json
import logging
import os
from pathlib import Path
import platform
import re
import zipfile

from fleet import number
import monkey
import phone_adb
import version

DAYS = 3
MAX_BYTES = 20_000_000


def _folder(path):
    """The user's folder in every spelling: C:\\\\Users in a Python error, C:/Users, %20 for a space."""
    parts = [re.escape(part).replace(r"\ ", "(?: |%20)") for part in re.split(r"[\\/]+", str(path)) if part]
    return r"[\\/]+".join(parts)


def _short(path):
    """The old 8.3 name of a folder (NGUYEN~1), which some programs still return."""
    buffer = ctypes.create_unicode_buffer(600)
    return buffer.value if ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 600) else str(path)


def _clean(text, secrets):
    """No serial numbers, no names of phones or Windows users, no e-mail addresses."""
    for pattern, name in secrets:
        text = re.sub(pattern, lambda _: name, text, flags=re.I)
    return monkey.EMAIL.sub("(email)", text)


def _is_model(phone):
    name = re.sub(r" \(\d+\)$", "", phone["name"]).casefold()
    return name in (phone["model"].casefold(), f"{phone['brand']} {phone['model']}".casefold())


def _adb():
    try:
        path = phone_adb.adb_path()
        return path + " · " + phone_adb.run("version", timeout=8).stdout.decode("utf-8", "replace").splitlines()[1]
    except (RuntimeError, IndexError) as exc:
        return str(exc) or "?"


def _results(store, since):
    rows = []
    for project in store.projects():
        for run in store.history(project["id"]):
            if run["started"] >= since:
                rows += [(run, project, result) for result in run["results"]]
    return sorted(rows, key=lambda row: (-row[0]["id"], row[2]["slot"]))


def create(folder: Path, store, phones: list, target: Path) -> Path:
    """Write the report into `target` and return its path. `phones` are the rows of the device page."""
    now = datetime.now()
    since = (now - timedelta(days=DAYS)).strftime("%Y-%m-%d")
    profiles = {p["id"]: p for p in store.profiles()}
    secrets = [(re.escape(p["serial"]), f"(serial máy {number(i)})") for i, p in profiles.items() if p["kind"] == "usb"]
    secrets += [(re.escape(row["serial"]), "(serial)") for row in phones if row.get("serial")]
    secrets += [(_folder(home), "%USERPROFILE%") for home in {str(Path.home()), _short(Path.home())}]
    # People name phones after their owner. The number and the model are enough here.
    secrets += [(rf"(?<!\w){re.escape(p['name'])}(?!\w)", f"Máy {number(i)}") for i, p in sorted(
        profiles.items(), key=lambda item: -len(item[1]["name"])) if p["kind"] == "usb" and not _is_model(p)]
    rows = _results(store, since)

    lines = [f"Moss QA {version.full()}", f"Xuất lúc {now:%H:%M:%S %d/%m/%Y}", f"Windows {platform.version()} · {platform.machine()}",
             f"adb: {_adb()}", f"Mục tiêu mỗi ngày: {store.goal()}",
             "Cấu hình chung: " + json.dumps(store.shared(), ensure_ascii=False), "", "Điện thoại"]
    lines += [f"- {row.get('no') or '?'} · {row['brand']} {row['model']} · Android {row['android'] or '?'} · "
              f"{row['state'] or 'đang rút'}{' · ' + row['error'] if row['error'] else ''}" for row in phones] or ["- không có"]

    table = io.StringIO()
    writer = csv.writer(table)
    writer.writerow(("Lượt", "Bắt đầu", "Cách chạy", "Gói", "Phiên bản app", "Máy", "Android", "Kết quả", "Giây", "Chi tiết", "Tệp"))
    names, files = {}, []
    for run, project, result in rows:
        phone = profiles.get(result["slot"], {})
        stem = ""
        if result["log"]:
            stem = f"{run['id']}-{Path(result['log']).stem}"
            files.append((result, stem))
        writer.writerow((run["id"], run["started"], run["source"], project["package"], result["version"], phone.get("name", result["slot"]),
                         phone.get("android", ""), result["status"], result["seconds"], result["message"], stem))

    target.mkdir(parents=True, exist_ok=True)
    path = target / f"MossQA-log-{now:%Y%m%d-%H%M%S}.zip"
    part = path.with_suffix(".tmp")
    runs = (Path(folder) / "runs").resolve()
    left = MAX_BYTES
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as out:
            out.writestr("thong-tin.txt", "\ufeff" + _clean("\n".join(lines), secrets))
            out.writestr("ket-qua.csv", "\ufeff" + _clean(table.getvalue(), secrets))
            try:
                log = (Path(folder) / "MossQA.log").read_text(encoding="utf-8", errors="replace")
                out.writestr("MossQA.log", _clean(log[-300_000:], secrets))
            except OSError:
                pass
            for result, stem in files:
                source = Path(result["log"])
                if not source.is_file() or not source.resolve().is_relative_to(runs):
                    continue
                # What was on the screen is kept only for runs that need a look, see devices.py.
                screen = source.with_suffix(".xml")
                wanted = [source, screen] + ([source.with_suffix(".png")] if screen.is_file() else [])
                for item in wanted:
                    if not item.is_file() or item.stat().st_size > left:
                        continue
                    data = item.read_bytes()
                    if item.suffix != ".png":
                        data = _clean(data.decode("utf-8-sig", "replace"), secrets).encode("utf-8")
                    out.writestr(f"luot/{stem}{item.suffix}", data)
                    left -= len(data)
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)
    logging.getLogger("mossqa").info("Bug report written")
    return path


def desktop() -> Path:
    """The user's desktop, also when OneDrive has moved it."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders") as key:
            place = Path(winreg.QueryValueEx(key, "Desktop")[0])
        if place.is_dir():
            return place
    except OSError:
        pass
    return Path.home() / "Desktop"
