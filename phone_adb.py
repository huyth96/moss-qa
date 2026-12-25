"""Phones plugged into this PC, seen through the standard adb server.

Only one adb server can own a USB phone, so Moss QA shares port 5037 with
Android Studio and scrcpy. It may start that server but never stops it.
"""
from __future__ import annotations

import os
import queue
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import threading
import time

PORT = 5037
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_LINE = re.compile(
    r"(\S.*?)\s+(device|offline|unauthorized|authorizing|connecting|recovery|sideload|rescue"
    r"|bootloader|host|detached|unknown|no permissions)(?=\s|$)(.*)")
# Emulators, `adb connect` targets and wireless debugging (mDNS) names.
_NOT_USB = re.compile(r"emulator-\d+$|.*:\d+$|.*\._adb(?:-tls-connect)?\._tcp")
_PROP = re.compile(r"(?m)^\[([^\]\r\n]+)\]: \[(.*?)\]\r*$")
_MARKET = ("ro.product.marketname", "ro.product.odm.marketname", "ro.product.vendor.marketname",
           "ro.config.marketing_name", "ro.vendor.oplus.market.name", "ro.vendor.oplus.market.enname",
           "ro.oppo.market.name", "ro.vivo.market.name", "ro.semc.product.name")
_MARKET_LIKE = re.compile(r"ro\..*(?:market(?:ing)?_?name|market\.(?:en)?name|mkt_?name)$")
_BRANDS = {b.casefold(): b for b in (
    "Samsung", "Google", "Xiaomi", "Redmi", "POCO", "OPPO", "OnePlus", "realme", "vivo", "iQOO",
    "Motorola", "Nokia", "HUAWEI", "HONOR", "Sony", "ASUS", "TECNO", "Infinix", "itel", "Nothing",
    "Vsmart", "Masstel", "ZTE", "TCL", "LGE", "HTC", "Lenovo", "Meizu")}

LOST = "Mất kết nối USB. Kiểm tra cáp rồi chạy bù."
_PROBLEMS = {
    "": LOST,
    "unauthorized": "Mở khóa điện thoại rồi chọn Cho phép gỡ lỗi USB.",
    "offline": "Máy không phản hồi. Rút cáp rồi cắm lại.",
    "detached": "Máy không phản hồi. Rút cáp rồi cắm lại.",
    "authorizing": "Đang kết nối. Đợi vài giây.",
    "connecting": "Đang kết nối. Đợi vài giây.",
    "duplicate": "Có hai máy trùng số serial. Chỉ cắm một trong hai máy.",
    "no serial": "Máy không có số serial nên không kiểm thử được.",
    "recovery": "Máy đang ở chế độ khôi phục. Khởi động lại máy.",
    "sideload": "Máy đang ở chế độ khôi phục. Khởi động lại máy.",
    "rescue": "Máy đang ở chế độ khôi phục. Khởi động lại máy.",
    "bootloader": "Máy đang ở chế độ khôi phục. Khởi động lại máy.",
}

_server_lock = threading.Lock()
_props_lock = threading.Lock()
_props: dict[tuple[str, str], dict] = {}


_DROPPED = re.compile(r"(?:adb(?:\.exe)?|error): .*(?:not found|offline|closed|protocol fault|connection reset|no devices"
                      r"|cannot connect to daemon|failed to (?:read|get|check)|device still)", re.I)


class CommandTimeout(RuntimeError):
    pass


class Stopped(Exception):
    """The caller's stop event was set while adb was still working."""


def problem(state: str) -> str:
    """Why a phone in this adb state cannot be used, in words for the operator."""
    return "" if state == "device" else _PROBLEMS.get(state, "Máy chưa sẵn sàng. Rút cáp rồi cắm lại.")


def adb_path() -> str:
    folder = Path("platform-tools/adb.exe")
    choices = [os.environ.get("MOSSQA_ADB")]
    if os.environ.get("LOCALAPPDATA"):
        choices.append(Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk" / folder)
        choices.append(Path(os.environ["LOCALAPPDATA"]) / "MossQA" / folder)  # fetched by build.ps1
    if os.environ.get("ANDROID_HOME"):
        choices.append(Path(os.environ["ANDROID_HOME"]) / folder)
    choices.append(shutil.which("adb"))
    choices.append(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Netease/MuMuPlayer/nx_main/adb.exe")
    for path in choices:
        if path and Path(path).is_file():
            return os.path.abspath(path)  # it is started from another folder, see _start_options()
    raise RuntimeError("Không tìm thấy adb trên PC. Chạy lại build.cmd để tải adb, rồi mở lại Moss QA.")


def _start_options(adb):
    # The server keeps the folder it was started from in use for its whole life.
    # It must not be the folder of Moss QA, which the owner moves and replaces.
    return dict(cwd=os.path.dirname(adb), stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)


def start_server():
    """Make sure a server is listening before a client with captured output runs.

    A client that finds no server starts one itself, and a daemon that inherits
    our pipes would keep them open forever.
    """
    with _server_lock:
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=.5).close()
            return
        except OSError:
            pass
        adb = adb_path()
        try:
            subprocess.run([adb, "start-server"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=20, **_start_options(adb))
        except (OSError, subprocess.TimeoutExpired):
            raise RuntimeError("Không khởi động được adb trên PC. Khởi động lại PC rồi thử lại.") from None


def run(*args, timeout=15, stop: threading.Event | None = None) -> subprocess.CompletedProcess:
    """One adb client call. Returns early with Stopped when `stop` is set."""
    adb = adb_path()
    try:
        proc = subprocess.Popen([adb, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                **_start_options(adb))
    except OSError:
        raise RuntimeError("Không chạy được adb trên PC. Cài lại Android platform-tools.") from None
    deadline = time.monotonic() + timeout
    while True:
        try:
            out, err = proc.communicate(timeout=max(.01, min(.25, deadline - time.monotonic())))
            return subprocess.CompletedProcess(args, proc.returncode, out, err)
        except subprocess.TimeoutExpired:
            stopped = stop is not None and stop.is_set()
            if not stopped and time.monotonic() < deadline:
                continue
        proc.kill()
        try:
            proc.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            pass
        if stopped:
            raise Stopped
        raise CommandTimeout(f"Điện thoại không phản hồi sau {timeout:g} giây.")


class Talk:
    """A program on the phone that stays running and answers one line at a time."""
    END = re.compile(rb"\n#end\r?\n$")

    def __init__(self, serial, command):
        adb = adb_path()
        options = dict(_start_options(adb), stdin=subprocess.PIPE)
        try:
            self.proc = subprocess.Popen([adb, "-s", serial, "shell", "-T", command], stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, **options)
        except OSError:
            raise RuntimeError("Không chạy được adb trên PC. Cài lại Android platform-tools.") from None
        self.parts = queue.Queue()
        threading.Thread(target=self._read, name="reader", daemon=True).start()

    def _read(self):
        # Windows cannot wait for a pipe with a time limit, so a thread does the waiting.
        while part := self.proc.stdout.read1(65536):
            self.parts.put(part)
        self.parts.put(None)

    def ask(self, timeout, stop=None) -> bytes:
        try:
            self.proc.stdin.write(b"read\n")
            self.proc.stdin.flush()
        except OSError:
            raise RuntimeError("closed") from None
        answer, deadline = b"", time.monotonic() + timeout
        while not self.END.search(answer[-9:]):
            if stop is not None and stop.is_set():
                raise Stopped
            if time.monotonic() >= deadline:
                raise CommandTimeout(f"Điện thoại không phản hồi sau {timeout:g} giây.")
            try:
                part = self.parts.get(timeout=.25)
            except queue.Empty:
                continue
            if part is None:
                raise RuntimeError("closed")
            answer += part
        return answer

    def close(self):
        """End of input ends the program on the phone as well."""
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()
        self.proc.stdout.close()


def _is_usb(serial):
    return serial == os.environ.get("MOSSQA_TEST_SERIAL") or not _NOT_USB.match(serial)


def _phones(raw: str) -> list[tuple[str, str, str]]:
    """(serial, state, transport id) for each physical phone in `adb devices -l`."""
    rows = []
    for line in raw.splitlines():
        match = _LINE.match(line.strip())
        if not match or line.startswith("*") or not _is_usb(match[1]):
            continue
        serial, state = match[1], match[2]
        if serial == "(no serial number)":
            state = "no serial"
        transport = re.search(r"\btransport_id:(\d+)\s*$", match[3])
        rows.append((serial, state, transport[1] if transport else ""))
    counts = {}
    for serial, _, _ in rows:
        counts[serial] = counts.get(serial, 0) + 1
    # adb itself refuses `-s` for a serial that matches two phones.
    return [(s, "duplicate" if counts[s] > 1 and state != "no serial" else state, t) for s, state, t in rows]


def _list():
    start_server()
    proc = run("devices", "-l", timeout=10)
    if proc.returncode:
        raise RuntimeError("adb không đọc được danh sách máy. Rút cáp rồi cắm lại, sau đó quét lại.")
    return _phones(proc.stdout.decode("utf-8", "replace"))


def dropped(proc) -> bool:
    """True when adb itself lost the phone or its own server, not when a command on the phone failed."""
    text = proc.stderr.decode("utf-8", "replace")
    # A client that is cut off in the middle of a command ends with 255 and says nothing.
    return proc.returncode == 255 and not text.strip() or bool(_DROPPED.search(text))


def state(serial: str) -> str:
    """Current adb state of one phone, or '' when it is not plugged in."""
    return next((now for s, now, _ in _list() if s == serial), "")


def _describe(props: dict) -> dict:
    def first(*keys):
        return next((v for v in (props.get(k, "").strip() for k in keys)
                     if v and v.casefold() != "unknown"), "")

    brand = first("ro.product.brand", "ro.product.manufacturer")
    brand = _BRANDS.get(brand.casefold(), brand)
    model = first("ro.product.model")
    market = first(*_MARKET, *sorted(k for k in props if _MARKET_LIKE.match(k)))
    same = model.casefold().startswith(brand.casefold())
    return dict(brand=brand, model=model, android=first("ro.build.version.release"),
                label=" ".join((market or (model if same else f"{brand} {model}")).split())[:60],
                booted=props.get("sys.boot_completed") == "1")


def _read_props(serial, transport):
    key = (serial, transport)
    with _props_lock:
        if key in _props:
            return _props[key]
    try:
        proc = run("-s", serial, "shell", "getprop", timeout=8)
    except CommandTimeout:
        return None
    props = dict(_PROP.findall(proc.stdout.decode("utf-8", "replace")))
    if proc.returncode or "ro.product.model" not in props:
        return None
    info = _describe(props)
    if info["booted"]:
        with _props_lock:
            _props[key] = info
    return info


def scan() -> list[dict]:
    """One row per phone on a USB cable, including phones that are not usable yet."""
    phones = _list()
    with _props_lock:
        for key in set(_props) - {(serial, transport) for serial, _, transport in phones}:
            del _props[key]
    rows = []
    for serial, state, transport in phones:
        info = _read_props(serial, transport) if state == "device" else None
        if state == "device" and info is None:
            # Not `device`: a profile created now would be left without a name.
            state = "connecting"
        row = dict(serial=serial, state=state, ready=False, brand="", model="", android="", label="",
                   error=problem(state))
        if info:
            row.update({k: info[k] for k in ("brand", "model", "android", "label")}, ready=info["booted"],
                       error="" if info["booted"] else "Máy đang khởi động. Đợi vào màn hình chính.")
        rows.append(row)
    return rows


if __name__ == "__main__":  # build.ps1 asks whether adb still has to be fetched
    try:
        adb_path()
    except RuntimeError:
        sys.exit(3)
