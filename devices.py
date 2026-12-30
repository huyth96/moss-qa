"""Android driver for real phones plugged into this PC over USB.

All exported functions are synchronous. A machine is dict(slot, serial, name).
Installing a missing app requires explicit opt-in.
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import random
import re
import threading
import time
import unicodedata
from typing import Callable
from uuid import uuid4
import xml.etree.ElementTree as ET

from fleet import is_usb, number
import monkey
import play_install
import update_gate
import web_tab
import phone_adb
from phone_adb import scan  # part of this module's interface

_LOCKS: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
_queue = threading.local()

LOCKED = "Máy đang khóa. Mở khóa màn hình rồi chạy lại."
BLOCKED = ("Máy chặn điều khiển qua USB. Trong Tùy chọn nhà phát triển, bật "
           "Gỡ lỗi USB (Cài đặt bảo mật) rồi chạy lại.")
# Where input is blocked, the wake key is dropped too, before Android 14 without a word.
DARK = ("Không bật được màn hình. Mở màn hình điện thoại rồi chạy lại. "
        "Máy Xiaomi, OPPO, vivo cần bật thêm Gỡ lỗi USB (Cài đặt bảo mật).")
NOT_BACK = "Không quay lại được ứng dụng sau khi bấm."
NO_BUTTON = ("Mở được ứng dụng nhưng không tìm thấy nút an toàn để bấm. "
             "Xem ảnh màn hình, hoặc xóa bước bấm ngẫu nhiên nếu chỉ cần kiểm tra mở app.")
CHROME_SETUP = ("App này mở trong Chrome nhưng Chrome trên máy chưa được thiết lập. "
                "Mở Chrome một lần, làm xong màn hình chào rồi chạy lại.")
PAGE_DOWN = "Trang web của ứng dụng không tải được. Kiểm tra mạng của máy và trang web."
# reader/Screen.java. It reads screens that `uiautomator dump` gives up on because they never stand still.
READER = Path(__file__).resolve().parent / "screen.jar"
_ON_PHONE = "/data/local/tmp/mossqa.jar"
LOADING = 900  # seconds that one app may spend on a download that it shows as a percentage
STUCK = 90  # seconds without any progress in it
PATIENCE = 120  # seconds that one session waits in total for a phone that dropped off
STAY_ON = "stay_on_while_plugged_in"
# AC + USB. The switch in Developer options writes 7 or 15, so 3 is always ours.
KEEP_ON = "3"
_LAUNCH = "-a android.intent.action.MAIN -c android.intent.category.LAUNCHER"
# Also closes a full-screen ad or a permission dialog lying on the app's own task.
_REOPEN = " --activity-clear-top --activity-single-top"
_READS = ("getprop ", "dumpsys ", "pm ", "date ", "wm size", "logcat ", "settings get ", "pidof ",
          "cmd package resolve-activity ")
_COMPONENT = re.compile(r"([A-Za-z]\w*(?:\.\w+)*)/[\w$]*\.[\w.$]+", re.A)
_PERMISSION = re.compile(r"permissioncontroller/|/\S*GrantPermissionsActivity")
# Activities of game engines. AppActivity, GameActivity and NativeActivity are also
# ordinary names, so these count only in the package of the engine that uses them.
_ENGINE = re.compile(
    r"[\w.]+/(?:[\w.]+\.(?:Godot\w*|\w*UnityPlayer\w*|Cocos2dx\w*|DefoldActivity)"
    r"|(?:org\.cocos2dx|com\.cocos|com\.epicgames|com\.google\.androidgamesdk|android\.app)\.(?:\w+\.)*"
    r"(?:App|Game|Native)Activity)")


# The view that android.app.NativeActivity puts in its window. Android draws nothing in it.
_NATIVE = "android.app.NativeActivity$NativeContentView"


class _Cancelled(Exception):
    pass


class _Missing(Exception):
    """The phone or the app cannot be tested as it is now. Reported as skipped."""


class _Unplugged(_Missing):
    def __init__(self, reason=""):
        super().__init__(reason or phone_adb.LOST)


class _Busy(RuntimeError):
    def __init__(self):
        super().__init__("Máy đang được sử dụng để kiểm thử.")


class _UpdateBlocked(RuntimeError):
    def __init__(self):
        super().__init__("Ứng dụng yêu cầu cập nhật để tiếp tục. Đã dừng kiểm thử.")


def _update_app(session, package, note):
    """The app refuses to go on without an update: get it from CH Play, the way its own button would."""
    note("Ứng dụng bắt buộc cập nhật • tìm bản mới trên CH Play")
    session.stop_app(package)
    try:
        play_install.update(session, package, note)
    except play_install.InstallUnavailable as exc:
        raise RuntimeError(f"Ứng dụng yêu cầu cập nhật. {exc}") from None
    session.pause(5)
    play_install.leave_listing(session, package)
    session.new_app()


@dataclass(frozen=True)
class _Window:
    token: str
    title: str
    package: str
    size: tuple | None = None  # of the display, in its rotation at that moment


def validate_package(package: str) -> str:
    if not isinstance(package, str) or len(package) > 255 or not re.fullmatch(
        r"[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z][a-zA-Z0-9_]*)+", package
    ):
        raise ValueError("Tên gói Android không hợp lệ.")
    return package


def validate_steps(steps: list[dict]) -> list[dict]:
    if not isinstance(steps, list) or len(steps) > 30:
        raise ValueError("Kịch bản cần là danh sách tối đa 30 bước.")
    def valid(v, minimum, maximum):
        return type(v) in (float, int) and minimum <= v <= maximum and math.isfinite(v)
    result = []
    for i, step in enumerate(steps, 1):
        kind = step.get("type") if isinstance(step, dict) else None
        if kind == "wait" and valid(step.get("seconds"), 1, 60):
            result.append(dict(type=kind, seconds=step["seconds"]))
        elif kind == "tap" and all(valid(step.get(k), 0, 100) for k in ("x", "y")):
            result.append(dict(type=kind, x=step["x"], y=step["y"]))
        elif kind == "assert" and isinstance(step.get("text"), str) and 0 < len(step["text"].strip()) <= 120:
            result.append(dict(type=kind, text=step["text"].strip()))
        elif kind == "random" and type(step.get("count")) is int and 1 <= step["count"] <= 100:
            result.append(dict(type=kind, count=step["count"]))
        else:
            raise ValueError(f"Bước {i} không hợp lệ. Kiểm tra số lần bấm, thời gian, tọa độ hoặc văn bản.")
    if sum(s["count"] for s in result if s["type"] == "random") > 200:
        raise ValueError("Mỗi kịch bản bấm ngẫu nhiên tối đa 200 lần.")
    return result


def _lock(serial):
    with _locks_guard:
        return _LOCKS.setdefault(serial, threading.Lock())


def _screen_file() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "MossQA" / "man-hinh.json"


_screen_lock = threading.Lock()


def _screen_values() -> dict:
    """Screen settings still to be given back, by serial. Survives a crash of this app."""
    try:
        values = json.loads(_screen_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return values if isinstance(values, dict) else {}


def _save_screen_value(serial, value):
    with _screen_lock:
        values = _screen_values()
        if values.get(serial) == value:
            return
        if value is None:
            del values[serial]
        else:
            values[serial] = value
        path = _screen_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".tmp")
        part.write_text(json.dumps(values, indent=1), encoding="utf-8")
        os.replace(part, path)


class _Session:
    def __init__(self, machine, stop, emit):
        machine = machine if isinstance(machine, dict) else {}
        self.slot, self.serial = machine.get("slot"), machine.get("serial")
        if not is_usb(self.slot) or not isinstance(self.serial, str) or not self.serial.strip():
            raise ValueError("Máy không hợp lệ. Hãy quét lại và chọn máy đang cắm USB.")
        self.name = str(machine.get("name") or f"Máy {number(self.slot)}")
        self.stop, self.emit = stop, emit
        self.ready = False
        self.start_error = None
        self.cleanup = False  # giving the phone back must also work after a cancel
        self.woken = False
        self.original = None  # screen setting to restore
        self.dump_to_file = False
        self.pushed = False  # our own screen reader is on the phone
        self.talk = None  # and this is the connection to it while it runs
        self.patience = PATIENCE
        self.away = 0  # seconds spent waiting for a phone that dropped off
        self.unsure = False  # the connection was lost while the last command was on its way
        self.new_app()

    def new_app(self):
        self.target = ""
        self.since = None
        self.moving = 0  # screen reads in a row that failed because the app never stands still
        self.game = ""  # title of the window that was a game canvas when a screen was last readable
        self.token = ""  # the window that `moving` and `canvas` are about
        self.canvas = None  # last readable screen of a game: it shows where the ads are
        self.native = {}  # whether native code draws a window, by the token of that window
        self.reader = 3 if self.pushed else 0  # how often it may still fail in a row
        self.last = b""  # the last screen that could be read
        self.earlier = b""  # the same screen a moment before, when it was moving
        self.opening = False  # a browser tab that opens now is the app, a later one is a link
        self.web = set()  # browser tabs that lie on the task of the app
        self.host = None  # site in the toolbar of such a tab when it was first read
        self.ui = ""  # package that draws the screen: the app, or the browser that shows it
        self.screen = self.swiped = ""  # the screen last read, and the one that was last scrolled
        self.path = None  # how to scroll it
        self.swipes = self.vain = 0  # since the page changed, and since the last tap
        self.unread = 0  # screens in a row that are no game and could not be read
        self.quits = 0  # times the app ended by itself, without a crash
        self.loading = LOADING  # seconds left for downloads of the app itself
        self.backed = False  # BACK was pressed since the last random tap
        self.rng = None
        self.seen = Counter()

    def pause(self, seconds=0):
        if self.cleanup:
            time.sleep(seconds)
        elif self.stop.wait(seconds):
            raise _Cancelled

    # --- adb ---------------------------------------------------------------

    def _adb(self, *args, timeout):
        try:
            return phone_adb.run("-s", self.serial, *args, timeout=timeout, stop=None if self.cleanup else self.stop)
        except phone_adb.Stopped:
            raise _Cancelled from None

    def command(self, *args, timeout=12):
        self.pause()
        # Repeat only reads. Input events must never be replayed on a
        # transport error, even if the phone disconnects before replying.
        readonly = args[0] == "exec-out" or (args[0] == "shell" and args[1].startswith(_READS))
        attempt = 0
        while True:
            try:
                proc = self._adb(*args, timeout=timeout)
            except phone_adb.CommandTimeout:
                if not self._came_back():
                    raise
            else:
                if not proc.returncode:
                    return proc.stdout
                attempt += 1
                if readonly and attempt < 3:
                    self.pause(.6 * attempt)
                    continue
                if not self._came_back(phone_adb.dropped(proc)):
                    raise RuntimeError("Lệnh ADB không thành công. Kiểm tra máy và kết nối.")
            if not readonly:
                self.unsure = True  # it may have arrived or not: whoever sent it looks at the screen next
                return b""
            attempt = 0

    def _came_back(self, dropped=False, limit=PATIENCE):
        """Wait for a phone that dropped off: a loose cable, or adb restarted by another program.

        False when the connection is fine and something else failed.
        """
        started = time.monotonic()
        told = False
        limit = min(limit, self.patience, 15 if self.cleanup else PATIENCE)
        while True:
            try:
                now = phone_adb.state(self.serial)
            except RuntimeError:  # the adb server is just starting again
                now = ""
            waited = time.monotonic() - started
            if now == "device" and not (told or dropped):
                return False
            if now == "device" or waited >= limit:
                self.away += waited
                # Also limits a connection that is listed as fine but closes every command.
                self.patience = max(0, self.patience - max(5, waited))
                if now == "device" and self.patience:
                    return True
                self.ready = False  # a later app may find the phone plugged in again
                raise _Unplugged(phone_adb.problem(now))
            if not told:
                told = True
                self.emit("Mất kết nối • đang đợi điện thoại nối lại")
            self.pause(2)

    def shell(self, command, timeout=12):
        return self.command("shell", command, timeout=timeout).decode("utf-8", "replace").strip()

    def input(self, event):
        """Send one key or tap. Xiaomi, OPPO and vivo refuse it unless a second switch is on."""
        reply = self.shell(f"input {event} 2>&1 || true")
        if "INJECT_EVENTS" in reply:
            raise _Missing(BLOCKED)
        if re.search(r"(?m)Exception|^Error", reply):
            raise RuntimeError("Điện thoại không nhận thao tác bấm.")

    def back(self):
        self.backed = True
        self.input("keyevent KEYCODE_BACK")
        self.pause(.8)

    # --- start and end of a session ----------------------------------------

    def begin_app(self):
        """Prepare the phone once for a queue, then only make sure it is still unlocked."""
        self.pause()
        self.new_app()
        if self.ready:
            self.unlock()
            return
        if self.start_error is not None:
            raise self.start_error
        self.unsure = False
        try:
            self.start()
        except _Missing as exc:
            # These last until somebody picks up the phone: do not try again for each
            # app. Anything else can be a short hiccup of the phone or the cable.
            if str(exc) in (LOCKED, BLOCKED, DARK) and not self.unsure:
                self.start_error = exc
            raise
        self.ready = True

    def check_ready(self):
        now = phone_adb.state(self.serial)
        if now in ("", "offline", "connecting", "authorizing"):
            # It dropped off during this queue, or adb is just being restarted.
            self._came_back(limit=15 if self.patience == PATIENCE else PATIENCE)
            now = "device"
        problem = phone_adb.problem(now)
        if problem:
            raise _Unplugged if problem == phone_adb.LOST else _Missing(problem)
        if self.shell("getprop sys.boot_completed") != "1":
            raise _Missing("Máy đang khởi động. Đợi vào màn hình chính rồi chạy lại.")

    def start(self):
        self.emit("Kiểm tra kết nối USB")
        self.check_ready()
        self.hold_screen()
        self.unlock()
        # A key that no app reacts to. The wake key alone does not reveal a
        # phone that blocks input: before Android 14 it is dropped silently.
        self.input("keyevent KEYCODE_SHIFT_LEFT")
        # The first full-screen app on a new phone is covered by Android's hint 'Viewing full screen'
        # until somebody presses 'Got it'. This is what that button stores.
        if self.shell("settings get secure immersive_mode_confirmations") != "confirmed":
            self.shell("settings put secure immersive_mode_confirmations confirmed 2>&1 || true")
        try:
            self.command("push", str(READER), _ON_PHONE, timeout=20)
            self.pushed, self.reader = True, 3
        except RuntimeError:
            pass  # Android's own, slower one still works on most screens

    def _stay_on(self):
        value = self.shell(f"settings get global {STAY_ON}").rpartition("\n")[2].strip()
        return value if re.fullmatch(r"\d+|null", value) else None

    def hold_screen(self):
        """Keep the screen on while plugged in, and remember what the owner had."""
        now = self._stay_on()
        if now is None:
            return
        with _screen_lock:  # Windows cannot replace a file that is being read
            pending = str(_screen_values().get(self.serial))
        # Our own value with a pending original: this app died before giving it back.
        original = pending if now == KEEP_ON and re.fullmatch(r"\d+|null", pending) else now
        try:
            _save_screen_value(self.serial, original)
        except OSError:
            self.emit("Không ghi được cài đặt màn hình cũ nên giữ nguyên, màn hình có thể tự tắt.")
            return
        self.original = original
        self.shell(f"settings put global {STAY_ON} {KEEP_ON} 2>&1 || true")

    def restore_screen(self):
        value = self.original
        change = (f"delete global {STAY_ON}" if value == "null" else f"put global {STAY_ON} {value}")
        for _ in range(2):
            try:
                self.shell(f"settings {change} 2>&1 || true")
                restored = self._stay_on() == value
            except phone_adb.CommandTimeout:
                continue
            if restored:
                self.original = None
                try:
                    _save_screen_value(self.serial, None)
                except OSError:
                    pass
                return
        raise RuntimeError("Chưa trả lại được cài đặt màn hình của máy. Lần chạy sau sẽ trả lại.")

    def _lock_state(self):
        """(screen on, lock screen showing). None when this phone does not tell."""
        raw = self.shell("dumpsys power | grep -m1 'mWakefulness=' ; "
                         "dumpsys window policy | grep -iE 'showing=' || true")
        power = re.search(r"\bmWakefulness=(\w+)", raw)
        # The second one is a copy that Android refreshes only now and then.
        shown = (re.search(r"(?m)^\s*mIsShowing=(true|false)", raw) or
                 re.search(r"(?m)^\s*showing=(true|false)", raw))
        return power and power[1] == "Awake", shown and shown[1] == "true"

    def unlock(self):
        """Turn the screen on and leave a lock screen without a secret. Never enters a PIN."""
        awake, locked = self._lock_state()
        if awake and not locked:
            return
        if not awake:
            self.woken = True
            self.input("keyevent KEYCODE_WAKEUP")
            for _ in range(6):
                self.pause(.5)
                awake, locked = self._lock_state()
                if awake is not False:
                    break
            else:
                raise _Missing(DARK)
        for action in (lambda: self.shell("wm dismiss-keyguard 2>&1 || true"),
                       lambda: self.input("keyevent KEYCODE_MENU")):
            if not locked:
                return
            action()
            for _ in range(4):
                self.pause(.5)
                locked = self._lock_state()[1]
                if not locked:
                    return
        if locked:
            raise _Missing(LOCKED)

    def finish(self, close):
        """Give the phone back to its owner. Runs after a cancel or a failure too."""
        self.cleanup = True
        self.hang_up()
        try:
            if self.original is not None:
                self.restore_screen()
        except _Missing:
            pass  # unplugged: the saved value is restored by the next session
        finally:
            if close and (self.ready or self.woken):
                try:
                    self.input("keyevent KEYCODE_HOME")
                    self.input("keyevent KEYCODE_SLEEP")
                except (_Missing, RuntimeError):
                    pass

    def stop_app(self, package):
        before, self.cleanup = self.cleanup, True
        try:
            self.shell(f"am force-stop {package}")
        except (_Missing, RuntimeError):
            pass
        finally:
            self.cleanup = before

    # --- what is on the screen ---------------------------------------------

    def _display(self):
        """State of the phone's own display. No window has the focus while an activity changes."""
        for _ in range(3):
            section = self._read_display()
            if "mCurrentFocus=Window{" in section:
                return section
            self.pause(.4)
        return self._read_display()

    def _read_display(self):
        # A folding cover or a cast screen has its own section.
        raw = self.shell("dumpsys window displays | grep -E "
                         "'Display: mDisplayId=|mCurrentFocus=|mFocusedApp=|cur=[0-9]+x' || true")
        section = next((part for part in re.split(r"(?m)^(?=.*Display: mDisplayId=)", raw)
                        if re.search(r"Display: mDisplayId=0\b", part)), raw)
        if "mCurrentFocus=" not in section:
            # Android 9 prints the focus in another section. Never use the full
            # dump: it can start with a stale ANR snapshot.
            section += "\n" + self.shell(
                "dumpsys window windows | grep -E '^ *(mCurrentFocus|mFocusedApp)=' || true")
        return section

    def window(self) -> _Window | None:
        """The window that has the input focus now, with the package that owns it."""
        display = self._display()
        focus = re.search(r"mCurrentFocus=Window\{(\w+) u\d+ ?([^}\r\n]*)\}", display)
        if not focus:
            return None
        token, title = focus.groups()
        size = re.search(r"\bcur=(\d+)x(\d+)", display)
        size = size and (int(size[1]), int(size[2]))
        component = _COMPONENT.match(title)
        if component:
            return _Window(token, title, component[1], size)
        # Menus and some dialogs have a free title. Ask who owns that very window.
        owner = re.search(r"\bpackage=([\w.]+)", self.shell(
            f"dumpsys window windows | grep -A 8 -E 'Window #[0-9]+ Window[{{]{token} ' || true"))
        return _Window(token, title, owner[1] if owner else "", size)

    def size(self):
        """Display size in the current rotation, the coordinates that taps use."""
        now = re.search(r"\bcur=(\d+)x(\d+)", self._display())
        if now:
            return int(now[1]), int(now[2])
        sizes = re.findall(r"(?:Physical|Override) size:\s*(\d+)x(\d+)", self.shell("wm size"))
        if not sizes:
            raise RuntimeError("Không đọc được kích thước màn hình.")
        width, height = map(int, sizes[-1])
        rotation = self.shell("dumpsys input | grep -m1 SurfaceOrientation || true")
        if re.search(r"SurfaceOrientation:\s*[13]\b", rotation):
            width, height = height, width
        return width, height

    def read_screen(self) -> bytes:
        """The same from our own reader, b'' when it does not work on this phone or this screen."""
        self.earlier = b""
        if self.reader <= 0:
            return b""
        self.pause()
        try:
            if self.talk is None:
                self.talk = phone_adb.Talk(self.serial, "CLASSPATH=/system/framework/android.test.runner.jar:"
                                           f"/system/framework/uiautomator.jar:{_ON_PHONE} exec app_process /data/local/tmp Screen 2>&1")
            raw = self.talk.ask(16, None if self.cleanup else self.stop)
        except phone_adb.Stopped:
            raise _Cancelled from None
        except RuntimeError:  # the connection dropped, or this Android does not run it
            raw = b""
        before, _, now = raw.rpartition(b"<!--now-->")
        if re.search(rb"</hierarchy>|<hierarchy[^>]*/>", now):
            self.reader, self.moving = 3, 0
            self.earlier = before.partition(b"<!--earlier-->")[2]
            return now
        self.reader -= 1
        self.hang_up()  # Android's own reader works only while no other one is connected
        return b""

    def hang_up(self):
        if self.talk is not None:
            self.talk.close()
            self.talk = None

    def dump(self) -> bytes:
        """UI tree of the active window, b'' when Android cannot read it."""
        raw = self._dump()
        self.last = raw or self.last
        return raw

    def _dump(self) -> bytes:
        file = "/data/local/tmp/mossqa.xml"
        raw = self.read_screen()
        if raw:
            return raw
        direct = ("uiautomator", "dump", "/dev/tty")
        through_file = (f"rm -f {file}; uiautomator dump {file} 2>&1; cat {file}; rm -f {file}",)
        for way in ((through_file,) if self.dump_to_file else (direct, through_file)):
            try:
                raw = self.command("exec-out", *way, timeout=16)
            except phone_adb.CommandTimeout:
                raw = b"could not get idle state"
            if re.search(rb"</hierarchy>|<hierarchy[^>]*/>", raw):
                self.moving = 0
                self.dump_to_file = way is through_file
                return raw
            if b"could not get idle state" in raw:
                # Normal for a game that is always moving. Another way changes nothing.
                self.moving += 1
                break
        else:
            self.moving = 0  # it failed for another reason
        return b""

    # --- checks before touching the app ------------------------------------

    def _own_window(self, package):
        """The focused window when it belongs to the app under test, else None."""
        window = self.window()
        return window if self._owns(window, package) else None

    def _owns(self, window, package):
        """Is this a window of the app? Some apps are a web page that Chrome shows on the app's own task."""
        if window is None:
            return False
        if window.package != package:
            tab = web_tab.focused_tab(self._display()) if window.package in web_tab.BROWSERS else None
            if tab is None:
                return False
            if tab not in self.web:
                if not self.opening or not web_tab.hosted(tab, self.shell("dumpsys activity activities | grep -E "
                                                    "'Hist +#|(root|front)OfTask=.*task=Task' || true"), package):
                    return False
                self.web.add(tab)
        self.ui = window.package
        return True

    def foreground(self, package):
        return self._own_window(package) is not None

    def ensure_target(self, package):
        if not self.foreground(package):
            raise RuntimeError("Ứng dụng không ở tiền cảnh. Đã ngừng thao tác.")

    def screenshot(self, package, dest):
        self.ensure_target(package)
        data = self.command("exec-out", "screencap", "-p", timeout=20)
        # A folding phone prints a warning about its second screen first.
        data = data[max(0, data.find(b"\x89PNG\r\n\x1a\n")):]
        if not data.startswith(b"\x89PNG\r\n\x1a\n") or not data.endswith(b"IEND\xaeB\x60\x82"):
            raise RuntimeError("Không chụp được màn hình.")
        self.ensure_target(package)
        dest.write_bytes(data)

    def checked_screen(self, package):
        """Refuse a mandatory update. None when Android cannot read this verified app window."""
        for attempt in range(2):
            self.ensure_target(package)
            tree = monkey.parse(self.dump())
            self.ensure_target(package)
            if tree is None and self.moving:
                return None
            if tree is not None and tree.find(".//node") is not None:
                if update_gate.blocked_tree(tree, self.ui):
                    raise _UpdateBlocked()
                if self.ui in web_tab.BROWSERS and web_tab.error_page(tree):
                    raise RuntimeError(PAGE_DOWN)
                if _shows(tree, self.ui):
                    return tree
                if attempt:
                    raise RuntimeError("Có cửa sổ khác che ứng dụng. Đã ngừng thao tác.")
            if not attempt:
                self.pause(.65)
        return None

    def tap(self, package, x, y):
        width, height = self.size()
        px, py = round((width - 1) * x / 100), round((height - 1) * y / 100)
        self.checked_screen(package)
        window = self._own_window(package)
        if window is None or monkey.ad_screen(window.title):
            raise RuntimeError("Có cửa sổ khác hoặc quảng cáo che ứng dụng. Đã ngừng thao tác.")
        self.unsure = False
        self.input(f"tap {px} {py}")
        if self.unsure:
            raise _Unplugged
        self.pause(.6)

    def assert_visible(self, package, text):
        deadline = time.monotonic() + 12
        wanted = unicodedata.normalize("NFC", text).casefold()
        while True:
            tree = self.checked_screen(package)
            labels = [n.get("text", "") + " " + n.get("content-desc", "")
                      for n in (tree.iter("node") if tree is not None else ())
                      if n.get("package") == self.ui and n.get("password") != "true"
                      and n.get("visible-to-user") != "false"]
            # The same Vietnamese word can be written with separate combining marks.
            if any(wanted in unicodedata.normalize("NFC", label).casefold() for label in labels):
                return
            if time.monotonic() >= deadline:
                if tree is None:
                    raise RuntimeError("Android không đọc được chữ trên màn hình này nên không kiểm tra được nội dung.")
                raise RuntimeError("Không tìm thấy nội dung yêu cầu trong giao diện Android.")
            self.pause(.5)

    # --- opening the app ---------------------------------------------------

    def close_shade(self):
        """An open notification shade keeps the focus, whatever starts behind it."""
        self.shell("cmd statusbar collapse >/dev/null 2>&1 || true")

    def _am_start(self, extra=""):
        start = f"am start -W {_LAUNCH} {self.target}{extra} 2>&1 || true"
        self.unsure = False
        try:
            # Opening an app twice does no harm, not opening it would look like its fault.
            return self.shell(start, timeout=35) or (self.shell(start, timeout=35) if self.unsure else "")
        except phone_adb.CommandTimeout:
            # The start was accepted. Whether the app came up is checked on the screen.
            return ""

    def launch_package(self, package, fresh=False, extra=""):
        # Android can reject a package-scoped implicit intent for apps just
        # installed via Play. Resolve the package's own exported launcher.
        validate_package(package)
        self.target = f"-p {package}"
        component = None
        for _ in range(6 if fresh else 1):
            query = self.shell(f"cmd package resolve-activity --brief {_LAUNCH} -p {package} || true")
            component = next((line.strip() for line in query.splitlines()
                if re.fullmatch(re.escape(package)+r"/[A-Za-z_.$][A-Za-z0-9_.$]*",line.strip())),None)
            if component:
                self.target = f"-n '{component}'"
                break
            if fresh:
                self.pause(1)
        if fresh and not component:
            raise RuntimeError("Đã cài ứng dụng nhưng Android chưa tìm thấy màn hình khởi chạy.")
        self.close_shade()
        for attempt in range(2 if fresh else 1):
            reply = self._am_start(extra)
            if re.search(r"(?im)^\s*(Error|Exception|SecurityException|java\.\S*Exception|Status:\s*failed)", reply):
                raise RuntimeError("Android không mở được ứng dụng.")
            self.opening = True
            try:
                if self.settle(package):
                    return
            finally:
                self.opening = False
            if attempt or not fresh or not self.foreground(play_install.STORE):
                break
            # Never replay an app that has started or failed. Some Play
            # transitions intercept the first launch before Android starts it.
            state=self.shell(f"dumpsys package {package} | grep -m1 'User 0:' || true")
            if not all(flag in state.split() for flag in ('installed=true','stopped=true','notLaunched=true')):
                break
            self.emit("Android chưa mở ứng dụng. Đợi CH Play hoàn tất rồi thử mở lại một lần.")
            self.pause(2)
            if not self.foreground(play_install.STORE):
                break
        window = self.window()
        self._chrome_is_set_up(window)
        if window and _PERMISSION.search(window.title):
            raise _Missing("Ứng dụng đang hỏi quyền. Mở ứng dụng trên máy, trả lời hộp thoại rồi chạy lại.")
        raise RuntimeError("Ứng dụng không vào tiền cảnh sau khi mở.")

    def _chrome_is_set_up(self, window):
        # Its welcome screen asks to accept terms. That is up to the owner.
        if window and window.package in web_tab.BROWSERS and ".firstrun." in window.title:
            raise _Missing(CHROME_SETUP)

    def settle(self, package):
        """Wait until the app itself has stayed in front for two seconds.

        A first start can put a permission request or an Android notice on top
        of it. Those are only ever dismissed, never answered.
        """
        deadline = time.monotonic() + 20
        dismissed = 0
        while True:
            window = self.window()
            if self._owns(window, package):
                self.pause(2)
                if self._own_window(package):
                    return True
            elif window and dismissed < 4 and _system_prompt(window):
                dismissed += 1
                self.emit("Bỏ qua hộp thoại của Android")
                if dismissed == 3:
                    # Permission requests on Android 9 ignore BACK.
                    self._am_start(_REOPEN)
                else:
                    self.back()
                deadline = time.monotonic() + 20
            if time.monotonic() >= deadline:
                return False
            self.pause(.7)

    def clear_way(self, package):
        """Leave a system prompt or a full-screen ad that came up since the last step."""
        window = self.window()
        if window and _system_prompt(window):
            self.settle(package)
        elif window and window.package == package and monkey.ad_screen(window.title):
            self.leave_ad(package)

    def clock(self):
        epoch = re.match(r"\d{9,}(?:\.\d+)?", self.shell("date +%s.%N"))
        if not epoch:
            raise RuntimeError("Không đọc được thời gian hệ thống Android.")
        return float(epoch.group())

    def incident(self, package, since):
        # Filtered to crash tags by Android itself, never persist raw logcat.
        events = self.shell(
            f"logcat -d -v epoch -T {since:.3f} -b events -b system -b crash "
            "am_crash:I am_anr:I ActivityManager:E AndroidRuntime:E DEBUG:F '*:S'", timeout=25)
        reason = _incident(events, package, since)
        tab = next(iter(self.web), None)
        browser = tab.browser if tab else ""
        if not reason and browser:
            browser_error = _incident(events, browser, since)
            if browser_error:
                return f"{web_tab.BROWSERS[browser]} • {browser_error}"
        return reason

    # --- random taps -------------------------------------------------------

    def random_taps(self, package, count, note):
        """Tap random safe buttons of the app. Returns how many taps were really made."""
        if self.rng is None:
            seed = random.randrange(100000)
            self.rng = random.Random(seed)
            note(f"Mã ngẫu nhiên {seed}")
        done = lost = left = 0
        deadline = time.monotonic() + count * 8 + 60 - self.away
        for _ in range(count * 3 + 10):
            if done == count or time.monotonic() >= deadline + self.away:
                break
            self.pause()
            window = self._own_window(package)
            if window is None:
                lost = 0 if self.recover(package) else lost + 1
                if lost == 3:
                    raise RuntimeError(NOT_BACK)
                left += 1
                self.swipes = 0
                if left == 4:  # times in a row that nothing could be pressed before the app was gone again
                    note("Không còn nút an toàn để bấm • dừng bấm ngẫu nhiên")
                    break
                continue
            if monkey.ad_screen(window.title):
                self.leave_ad(package)
                continue
            if self.shell("dumpsys input_method | grep -m1 'mInputShown=true' || true"):
                self.back()
                continue
            target = self.pick(package, window)
            # An ad or a dialog may have opened while the screen was being read.
            if self._own_window(package) != window:
                continue
            if self.unread >= 2:
                note("Android không đọc được màn hình này • dừng bấm ngẫu nhiên")
                break
            if target is None and not self.unread and self.loading > 0 and _progress(monkey.parse(self.last), self.ui):
                waited = self.wait_loading(package, note)
                deadline += waited
                if waited:
                    continue
            # Nothing here, or nothing new: there may be more further down the page.
            if (target is None or target.kind == "button" and self.seen[target.key]) and self.scroll():
                self.unread = 0
                continue
            if target is None:
                self.back()
                self.swipes = 0
                continue
            self.backed = self.unsure = False
            self.input(f"tap {target.x} {target.y}")
            if self.unsure:
                continue
            if not self.seen[target.key]:
                self.swipes = self.vain = 0
            self.seen[target.key] += 1
            done += 1
            left = 0
            label = " ".join(target.label.split())[:40]
            note(f"Bấm {done}/{count} • " + (f"“{label}”" if label else "điểm ngẫu nhiên"))
            self.pause(.5)  # reading the next screen takes two more seconds
        window = self._own_window(package)
        if window and monkey.ad_screen(window.title):
            self.leave_ad(package)
            window = self._own_window(package)
        if window is None and not self.recover(package):
            raise RuntimeError(NOT_BACK)
        return done

    def wait_loading(self, package, note):
        """Let the app finish its own download. BACK would only stop it. Returns the seconds of real progress."""
        note("Ứng dụng đang tải dữ liệu • đợi tải xong")
        started = moved = told = time.monotonic()
        shown = None
        while time.monotonic() - started < self.loading and time.monotonic() - moved < STUCK:
            now = _progress(monkey.parse(self.last), self.ui)
            if not now:
                break
            if now != shown:
                shown, moved = now, time.monotonic()
            if time.monotonic() - told >= 30:
                told = time.monotonic()
                self.emit(f"Ứng dụng đang tải dữ liệu • {now[0]}")
            self.pause(3)
            window = self._own_window(package)
            if window is None or window.token != self.token or not self.dump():
                break
        self.loading -= time.monotonic() - started
        if time.monotonic() - moved >= STUCK:
            self.loading = 0
            note("Ứng dụng ngừng tải dữ liệu giữa chừng")
        return time.monotonic() - started if self.loading > 0 else 0

    def scroll(self):
        """Show more of a long page. False when the last swipe changed nothing, or there is no list."""
        if self.path is None or self.swipes >= 5 or self.vain >= 8 or self.swiped == self.screen:
            return False
        self.swiped = self.screen
        self.swipes += 1
        self.vain += 1
        x, start, end = self.path
        self.input(f"swipe {x} {start} {x} {end} 500")
        self.pause(.5)
        return True

    def pick(self, package, window):
        """Read the screen and let monkey choose. None means go back instead of tapping.

        A random point is for games only. On any other screen that Android cannot
        read, or not yet, it would sooner or later hit an ad, a price or a bin.
        """
        size = window.size or self.size()
        self.path, bounds = None, (0, 0, *size)
        engine = bool(_ENGINE.fullmatch(window.title))
        if window.token != self.token:
            # A dialog of a game carries the title of the game, but it can be read.
            if self.native.get(self.token):
                self.game = ""  # and it is asked about anew
            self.token, self.moving, self.canvas = window.token, 0, None
        for attempt in range(3):
            if attempt:
                self.emit("Chưa đọc được màn hình • đọc lại")
                self.pause(1)
            game = engine or self.game == window.title
            if game and self.moving >= 2 and self.moving % 5:
                # A game that never stands still costs ten seconds per failed read.
                self.moving += 1
                tree = None
            else:
                tree = monkey.parse(self.dump())
            if tree is not None and tree.find(".//node") is not None:
                if update_gate.blocked_tree(tree, window.package):
                    raise _UpdateBlocked()
                if not _shows(tree, window.package):
                    self.unread = 0
                    return None
                if window.package != package:
                    # Only inside the page, never in the browser's own controls.
                    site, page = web_tab.address(tree), web_tab.web_view(tree, window.package)
                    if page is None:
                        continue
                    if web_tab.error_page(page):
                        raise RuntimeError(PAGE_DOWN)
                    if self.host is None or not self.host and not self.seen:
                        self.host = site  # the toolbar can come a moment after the page
                    if site and site != self.host:
                        self.unread = 0
                        return None  # a link led to another site inside the same tab
                    web_tab.cover(tree, page)
                    tree, bounds = page, [*map(int, re.findall(r"-?\d+", page.get("bounds", "")))] or [0] * 4
                if self.earlier:
                    monkey.hold_still(tree, monkey.parse(self.earlier))
                canvas = monkey.game(tree, window.package, size)
                self.path = None if canvas else monkey.swipe(tree, window.package, size)
                self.screen = " ".join(n.get("bounds", "") + n.get("text", "") + n.get("content-desc", "")
                                       for n in tree.iter("node"))
                self.game = window.title if canvas else ""
                self.canvas = tree if canvas else None
                # A web page in front of a game, such as a consent form, is not the game.
                game = canvas or engine and not _web_page(tree, size)
            if not game and _blank(tree) and self.drawn_natively(window):
                game, self.game, self.canvas, self.path = True, window.title, tree, None
            target = monkey.choose(self.canvas if tree is None and game else tree, window.package, size, self.rng, self.seen)
            if target and target.kind != "button" and not game:
                continue  # unreadable, or a page whose content is not there yet
            self.unread = 0
            return target if target and _inside(target, *bounds) else None
        self.moving = 0  # says nothing about a game that opens next
        self.unread += 1
        return None

    def drawn_natively(self, window):
        """Does native code draw this whole window, as a game with an engine of its own does?

        Android then shows one empty frame, the same as for a page that is still loading.
        """
        if window.token in self.native:
            return self.native[window.token]
        if not _COMPONENT.fullmatch(window.title):
            return False
        try:
            # A dialog carries the title of the activity behind it, but it is another window.
            kind = re.search(r"\bty=(\w+)", self.shell(
                f"dumpsys window windows | grep -A 8 -E 'Window #[0-9]+ Window[{{]{window.token} ' || true"))
            views = self.shell(f"dumpsys activity '{window.title}' | grep -F -e 'View Hierarchy' -e '{_NATIVE}' || true") \
                if kind and kind[1] in ("BASE_APPLICATION", "1") else ""
        except RuntimeError:
            return False  # too busy to answer: ask again at the next look
        # A busy app answers without its views. That says nothing yet.
        if kind and (views or kind[1] not in ("BASE_APPLICATION", "1")):
            self.native[window.token] = _NATIVE in views
        return self.native.get(window.token, False)

    def recover(self, package):
        """Come back from another window with BACK and the app's launcher, never with a tap."""
        self.pause(.8)
        if self._own_window(package):
            return True
        reason = self.incident(package, self.since)
        if reason:
            raise RuntimeError(reason)
        awake, locked = self._lock_state()
        if locked or awake is False:
            raise _Missing("Màn hình bị khóa giữa chừng. Mở khóa máy rồi chạy lại.")
        if not self.backed and not self.web and not self.shell(f"pidof {package} || true"):
            self.quits += 1
            self.emit("Ứng dụng tự đóng • đang mở lại")
        else:
            self.emit("Đã rời ứng dụng • đang quay lại")
        for _ in range(2):
            self.back()
            if self._own_window(package):
                return True
        return self.reopen(package)

    def verified(self, package, taps, check):
        """Do a final check. The last random tap can lead out of the app a moment later: come back once."""
        try:
            return check()
        except _UpdateBlocked:
            raise
        except RuntimeError:
            if not taps:
                raise
        self.recover(package)
        return check()

    def reopen(self, package):
        try:
            self.launch_package(package, extra=_REOPEN)
            return True
        except _UpdateBlocked:
            raise
        except RuntimeError:
            return False

    def leave_ad(self, package):
        """Wait for a full-screen ad to allow BACK. A tap on it would be invalid ad traffic."""
        self.emit("Quảng cáo toàn màn hình • chờ đóng, không bấm")
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            self.pause(3)
            window = self._own_window(package)
            if window is None or not monkey.ad_screen(window.title):
                return
            self.back()
        self.reopen(package)


def _blank(tree):
    """Nothing on this screen has a text, a button or a web page."""
    return tree is None or not any(
        n.get("text") or n.get("content-desc") or n.get("clickable") == "true" or n.get("class", "").endswith("WebView")
        for n in tree.iter("node"))


def _progress(tree, package):
    """The texts of a screen that only shows a percentage and has nothing to press, [] for any other screen."""
    nodes = [n for n in (tree.iter("node") if tree is not None else ())
             if n.get("package") == package and n.get("visible-to-user") != "false"]
    if any(n.get("clickable") == "true" or n.get("scrollable") == "true" for n in nodes):
        return []
    texts = [t.strip() for n in nodes for t in (n.get("text", ""), n.get("content-desc", "")) if t.strip()]
    share = [t for t in texts if re.search(r"(?<![\d.,])\d{1,3}(?:[.,]\d+)?\s?%", t)]
    return share + texts if share and len(texts) <= 8 and not any(re.search(r"(?<!\d)100\s?%", t) for t in share) else []


def _shows(tree, package):
    return any(n.get("package") == package and n.get("visible-to-user") != "false" for n in tree.iter("node"))


def _web_page(tree, size):
    """A web view over a large part of the screen. A smaller one is a banner."""
    for node in tree.iter("node"):
        box = [*map(int, re.findall(r"-?\d+", node.get("bounds", "")))]
        if node.get("class", "").endswith("WebView") and len(box) == 4 and (
                (box[2] - box[0]) * (box[3] - box[1]) > .4 * size[0] * size[1]):
            return True
    return False


def _inside(target, left, top, right, bottom):
    return left <= target.x < right and top <= target.y < bottom


def _system_prompt(window):
    """A permission request, or a notice of Android itself about an old app."""
    return bool(_PERMISSION.search(window.title)) or (
        window.package == "android" and not window.title.startswith("Application "))


def _incident(events, package, since):
    match_pkg = re.compile(r"(?<![A-Za-z0-9._])" + re.escape(package) + r"(?=[:\s,\]]|$)")
    for line in events.splitlines():
        stamp = re.match(r"\s*(\d{9,}\.\d+)\b", line)
        if not stamp or float(stamp.group(1)) < since or not match_pkg.search(line):
            continue
        if re.search(r"\bam_anr\b|\bANR in\b", line):
            return "Ứng dụng không phản hồi (ANR)."
        if re.search(r"\bam_crash\b|\bProcess:|>>>|has crashed", line):
            return "Ứng dụng gặp sự cố (crash)."
    return ""


@contextmanager
def _borrow(machine):
    """Short use of a phone outside a test. Problems become messages for the operator."""
    session = _Session(machine, threading.Event(), lambda _: None)
    session.patience = 10  # somebody is waiting for the answer
    lock = _lock(session.serial)
    if not lock.acquire(blocking=False):
        raise _Busy
    try:
        session.check_ready()
        yield session
    except _Missing as exc:
        raise RuntimeError(str(exc)) from None
    finally:
        lock.release()


def installed_packages(machine: dict) -> list[str]:
    """Read user-installed applications. Works on a locked phone too."""
    with _borrow(machine) as session:
        raw = session.shell("pm list packages -3 --user 0")
    packages = set()
    for line in raw.splitlines():
        if line.startswith("package:"):
            try:
                packages.add(validate_package(line[8:].strip()))
            except ValueError:
                continue
    return sorted(packages)


def open_store(machine: dict, package: str) -> str:
    """Open the Play details view on the phone, without installing."""
    validate_package(package)
    with _borrow(machine) as session:
        session.unlock()
        text = session.shell(
            "am start -a android.intent.action.VIEW "
            f"-d 'market://details?id={package}' -p com.android.vending 2>&1 || true")
        if "Error" in text or "Exception" in text or session.unsure:
            raise RuntimeError("Không mở được CH Play.")
        return f"Đã yêu cầu mở CH Play trên {session.name}."


def _save_screen(raw, path, package):
    """Keep what a failed test saw, for a bug report.

    Of other apps, such as a message on top or an account page of CH Play, only
    the shape is kept. Never what somebody typed, nor an e-mail address.
    """
    tree = monkey.parse(raw)
    if tree is None:
        return
    private = {inner for node in tree.iter("node") if monkey.typed(node) for inner in node.iter("node")}
    for node in tree.iter("node"):
        for key in ("text", "content-desc"):
            if node in private or node.get("package") != package:
                node.set(key, "")
            else:
                node.set(key, monkey.EMAIL.sub("(email)", node.get(key, "")))
    path.write_bytes(ET.tostring(tree, encoding="utf-8"))


def _emit_progress(emit, message):
    try:
        emit(message)
    except Exception:
        # A disappearing UI must not interrupt giving the phone back.
        pass


@contextmanager
def keep_open(machine: dict, stop: threading.Event, emit: Callable[[str], None], close: bool = True):
    """Run apps on one thread and phone. The phone is only touched when the first app starts."""
    if getattr(_queue, "session", None) is not None:
        raise RuntimeError("Đã có phiên kiểm thử trên luồng này.")
    session = _Session(machine, stop, lambda message: _emit_progress(emit, message))
    lock = _lock(session.serial)
    if not lock.acquire(blocking=False):
        raise _Busy
    try:
        _queue.session = session
        try:
            yield
        finally:
            del _queue.session
            session.emit = lambda message: _emit_progress(emit, message)
            session.finish(close)
    finally:
        lock.release()


def run_device(machine: dict, package: str, steps: list[dict], folder: Path,
               stop: threading.Event, emit: Callable[[str], None], close: bool = True,
               auto_install: bool = False) -> dict:
    """Launch installed apps directly. Only use Play to install a missing app."""
    if getattr(_queue, "session", None) is not None:
        return _run_app(_queue.session, machine, package, steps, folder, stop, emit, close, auto_install)
    result = None
    try:
        with keep_open(machine, stop, emit, close):
            result = _run_app(_queue.session, machine, package, steps, folder, stop, emit, close, auto_install)
    except (RuntimeError, ValueError) as exc:
        if result is None:
            return dict(status="skip" if isinstance(exc, _Busy) else "fail", message=str(exc), version="",
                        seconds=0.0, screenshot="", log="")
        result["message"] += " " + str(exc)
    return result


def _success(fresh, taps, wanted, updated=False):
    source = "Đã cài từ CH Play, mở ứng dụng và " if fresh else "Đã cập nhật từ CH Play, mở ứng dụng và " if updated else ""
    if wanted:
        tapped = f"bấm ngẫu nhiên {taps if taps == wanted else f'{taps}/{wanted}'} lần"
        return (source or "Đã mở ứng dụng và ") + tapped + "."
    if source:
        return source + "hoàn tất kiểm thử."
    return "Đã mở ứng dụng và hoàn tất các bước kiểm thử."


def _run_app(session, machine, package, steps, folder, stop, emit, close, auto_install):
    started = time.monotonic()
    result = dict(status="fail", message="", version="", seconds=0.0, screenshot="", log="")
    log = []
    def note(s):
        log.append(f"{time.strftime('%H:%M:%S')}  {s}")
        _emit_progress(emit, s)

    dest = None
    launched = False
    taps = wanted = 0
    session.emit = note

    def test(fresh):
        """Open the app and go through the steps. Returns how many random taps were made."""
        nonlocal launched, taps
        taps = 0
        info = session.shell(f"dumpsys package {package} | grep -m1 versionName= || true")
        match = re.search(r"versionName=([^\r\n]+)", info)
        if match:
            result["version"] = match.group(1).strip()[:80]
            note(f"Phiên bản {result['version']}")
        note("Mở ứng dụng")
        # A clean start, with the reader connected before the first web page of the app is created.
        session.shell(f"am force-stop {package}")
        session.read_screen()
        session.since = session.clock()
        session.moving = 0  # reads of CH Play say nothing about this app
        launched = True
        session.launch_package(package, fresh=fresh)
        # A tap or assertion reads the screen itself. Check before an initial
        # wait too, so a mandatory update never consumes the whole test delay.
        if steps and steps[0]["type"] == "wait":
            session.checked_screen(package)
        for i, step in enumerate(steps, 1):
            session.pause()
            session.clear_way(package)
            prefix = f"Bước {i}/{len(steps)} • "
            if step["type"] == "wait":
                note(prefix + f"Đợi {step['seconds']} giây")
                session.pause(step["seconds"])
            elif step["type"] == "tap":
                note(prefix + f"Chạm tại {step['x']}%, {step['y']}%")
                session.tap(package, step["x"], step["y"])
            elif step["type"] == "assert":
                note(prefix + "Kiểm tra văn bản")
                session.assert_visible(package, step["text"])
            elif step["type"] == "random":
                note(prefix + f"Bấm ngẫu nhiên {step['count']} lần")
                taps += session.random_taps(package, step["count"], note)
        def last_look():
            session.clear_way(package)
            session.checked_screen(package)
        session.verified(package, taps, last_look)
        return taps

    try:
        package = validate_package(package)
        steps = validate_steps(steps)
        wanted = sum(s["count"] for s in steps if s["type"] == "random")
        if (not isinstance(machine, dict) or machine.get("serial") != session.serial
                or machine.get("slot") != session.slot or stop is not session.stop):
            raise ValueError("Máy hoặc phiên kiểm thử không khớp.")
        folder = Path(folder).resolve()
        folder.mkdir(exist_ok=True, parents=True)
        dest = folder / f"may-{number(session.slot)}-{uuid4().hex[:12]}"
        note(f"{session.name} • {package}")
        session.begin_app()
        note("Kiểm tra ứng dụng trên máy")
        freshly_installed = not play_install.installed(session, package)
        if freshly_installed:
            if auto_install is not True:
                raise _Missing("Ứng dụng chưa cài. Bật tự cài trong Cấu hình hoặc mở CH Play.")
            play_install.install(session, package, note)
            note("Đang đợi Android hoàn tất đăng ký ứng dụng…")
            session.pause(5)
            if not play_install.installed(session, package):
                raise _Missing("CH Play chưa cài được đúng tên gói. Đã dừng trước khi mở ứng dụng.")
            play_install.leave_listing(session, package)
        updated = False
        while True:
            try:
                taps = test(freshly_installed and not updated)
                break
            except _UpdateBlocked:
                if updated:
                    raise RuntimeError("Ứng dụng vẫn yêu cầu cập nhật dù đã lên bản mới nhất trên CH Play.") from None
                if auto_install is not True:
                    raise
            # What the app showed is the evidence if there is no update to be had.
            prompt = session.last
            try:
                session.screenshot(package, dest.with_suffix(".png"))
                result["screenshot"] = str(dest.with_suffix(".png"))
            except _Cancelled:
                raise
            except Exception:
                pass
            try:
                _update_app(session, package, note)
            except Exception:
                session.last = prompt
                raise
            updated = True
            result["screenshot"] = ""
        if wanted and not taps:
            raise _Missing(NO_BUTTON)
        result.update(status="pass", message=_success(freshly_installed, taps, wanted, updated))
    except _Cancelled:
        result.update(status="cancel", message="Đã dừng theo yêu cầu.")
    except (_Missing, play_install.InstallUnavailable) as exc:
        result.update(status="skip", message=str(exc))
    except Exception as exc:
        result.update(status="fail", message=str(exc) or "Không thể chạy kiểm thử.")
    finally:
        # `ready` is off after the cable was pulled: every further command would only fail.
        if launched and session.ready and not stop.is_set():
            passed = result["status"] == "pass"
            try:
                if not result["screenshot"]:
                    session.verified(package, passed and taps,
                                     lambda: session.screenshot(package, dest.with_suffix(".png")))
                    result["screenshot"] = str(dest.with_suffix(".png"))
            except _Cancelled:
                pass
            except Exception:
                note("Không lưu được ảnh màn hình đích.")
            try:
                err = session.incident(package, session.since)
                if err:
                    result.update(status="fail", message=err)
                if result["status"] == "pass":
                    session.verified(package, taps, lambda: session.ensure_target(package))
            except _Cancelled:
                pass
            except Exception as exc:
                if passed and isinstance(exc, _Missing):
                    result.update(status="skip", message=str(exc))
                elif passed:
                    result.update(status="fail", message=f"Không xác minh được kết quả. {exc}")
            if result["status"] == "pass" and session.quits:
                result["message"] += f" Ứng dụng tự đóng {session.quits} lần, xem nhật ký."
        if stop.is_set():
            result.update(status="cancel", message="Đã dừng theo yêu cầu.")
        if launched and close:
            session.stop_app(package)
        result["seconds"] = round(time.monotonic() - started, 2)
        note(result["message"])
        if dest is not None:
            try:
                if result["status"] in ("fail", "skip") or taps * 2 < wanted:
                    _save_screen(session.last, dest.with_suffix(".xml"), session.ui if session.ui in web_tab.BROWSERS else package)
                dest.with_suffix(".txt").write_text("\n".join(log) + "\n", encoding="utf-8-sig")
                result["log"] = str(dest.with_suffix(".txt"))
            except OSError:
                result["message"] += " Không lưu được nhật ký."
    return result
