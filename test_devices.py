"""Offline tests against a simulated phone. No adb server, phone or account is used."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import devices as d
import monkey

PKG = "vn.moss.demo"
MAIN = f"{PKG}/{PKG}.MainActivity"
HOME = "com.sec.android.app.launcher/com.sec.android.app.launcher.activities.LauncherActivity"
GRANT = "com.google.android.permissioncontroller/com.android.permissioncontroller.permission.ui.GrantPermissionsActivity"
AD = f"{PKG}/com.google.android.gms.ads.AdActivity"
CHROME = "com.android.chrome/com.google.android.apps.chrome.Main"
GODOT = f"{PKG}/com.godot.game.GodotAppLauncher"
DETAIL = f"{PKG}/{PKG}.DetailActivity"
SERIAL = "R58M42ABCDE"
MACHINE = dict(slot=101, serial=SERIAL, name="Galaxy A53")
PNG = b"\x89PNG\r\n\x1a\nfooIEND\xaeB\x60\x82"
DENIED_9 = """java.lang.SecurityException: Injecting to another application requires INJECT_EVENTS permission
\tat android.os.Parcel.createException(Parcel.java:1950)
\tat com.android.commands.input.Input.main(Input.java:61)"""
DENIED_14 = """
Exception occurred while executing 'tap':
java.lang.SecurityException: Injecting input events requires the caller (or the source of the instrumentation, if any) to have the INJECT_EVENTS permission.
\tat com.android.server.input.InputManagerService.injectInputEventToTarget(InputManagerService.java:869)"""


def screen(*buttons, package=PKG, text="Trang chủ", extra=""):
    """A dump with one row per button, as `uiautomator dump /dev/tty` prints it."""
    rows = "".join(
        f'<node text="{b}" class="android.widget.Button" package="{package}" clickable="true" enabled="true" '
        f'visible-to-user="true" bounds="[100,{600 + 200 * i}][980,{720 + 200 * i}]"/>' for i, b in enumerate(buttons))
    return (f"<?xml version='1.0' encoding='UTF-8' standalone='yes' ?><hierarchy rotation=\"0\">"
            f'<node class="android.widget.FrameLayout" package="{package}" enabled="true" bounds="[0,0][1080,2400]">'
            f'<node text="{text}" class="android.widget.TextView" package="{package}" enabled="true" '
            f'bounds="[40,200][900,300]"/>{rows}{extra}</node></hierarchy>UI hierchary dumped to: /dev/tty\n').encode()


def view(kind, bounds="[0,0][1080,2400]"):
    """An app window with one view in it that tells nothing about itself."""
    return screen(text="", extra=f'<node class="{kind}" package="{PKG}" enabled="true" bounds="{bounds}"/>')


CANVAS, WEB_PAGE = view("android.view.SurfaceView"), view("android.webkit.WebView", "[0,90][1080,2337]")


REAL = dict(choose=monkey.choose, game=monkey.game)


def drawn(tree, package, size):
    """Predictable stand-in for monkey.game."""
    return any(n.get("class") == "android.view.SurfaceView" for n in tree.iter("node"))


def first_new_button(tree, package, size, rng, seen):
    """Predictable stand-in for monkey.choose. test_monkey.py covers the real one."""
    if tree is None:
        return monkey.Target(size[0] // 2, size[1] // 2, "", "point", "point")
    buttons = [n for n in tree.iter("node") if n.get("package") == package and n.get("clickable") == "true"]
    if not buttons:
        return None
    node = min(buttons, key=lambda n: seen[n.get("text")])
    left, top, right, bottom = map(int, re.findall(r"\d+", node.get("bounds")))
    return monkey.Target((left + right) // 2, (top + bottom) // 2, node.get("text"), node.get("text"), "button")


class Phone:
    """Answers adb the way Android does, with a clock and a stack of windows."""

    def __init__(self):
        self.now = 1000.0
        self.epoch = 1766600000.0
        self.state = "device"
        self.booted = self.awake = self.wakes = True
        self.lock = None  # 'swipe', 'oem' (needs the menu key) or 'pin'
        self.stay_on = "0"
        self.settings_denied = False
        self.input_reply = ""
        self.packages = {PKG}
        self.windows = [(HOME, False)]
        self.token = "d9b3f7e"  # of the focused window
        self.hint = "confirmed"  # Android's note about full-screen apps was read
        self.reader = False  # accepts screen.jar, so screens are read without waiting for them to stand still
        self.activities = ""
        self.view = ""  # line of the view tree that says who draws the window
        self.keeps_open = set()  # windows that ignore BACK
        self.opens = MAIN  # what the launcher icon leads to, None when Android refuses
        self.keyboard = self.shade = False
        self.ended = False  # the process of the app is gone
        self.screen = lambda: screen("Bắt đầu", "Cài đặt")
        self.crashes = ""
        self.commands, self.inputs, self.taps = [], [], []
        self.on_tap = self.on_command = lambda _: None
        self.display = "init=1080x2400 420dpi cur=1080x2400 app=1080x2209 rng=1080x1006-2209x2126"

    @property
    def front(self):
        return "NotificationShade" if self.shade else self.windows[-1][0]

    def push(self, title, own_task=True):
        self.windows.append((title, own_task))

    def advance(self, seconds):
        self.now += seconds

    def since_start(self):
        return self.epoch + self.now - 1000

    def run(self, *args, timeout=15, stop=None):
        self.advance(.1)
        if args[0] == "-s":
            assert args[1] == SERIAL, args
        if stop is not None and stop.is_set():
            raise d.phone_adb.Stopped
        def done(value, code=0):
            data = value if isinstance(value, bytes) else value.replace("\n", "\r\n").encode()
            return subprocess.CompletedProcess(args, code, data, b"")
        if self.state != "device":
            return subprocess.CompletedProcess(args, 1, b"", f"adb.exe: device '{SERIAL}' not found".encode())
        if args[2] == "push":
            return subprocess.CompletedProcess(args, 0 if self.reader else 1, b"", b"" if self.reader else
                                               b"adb: error: failed to copy: remote couldn't create file: Permission denied")
        cmd = args[3] if args[2] == "shell" else " ".join(args[3:])
        self.commands.append(cmd)
        reply = self.on_command(cmd)
        if reply is not None:
            return done(reply)
        if self.state != "device" or self.now > 1e6:
            return subprocess.CompletedProcess(args, 1, b"", b"error: closed")
        return done(self.answer(cmd))

    def answer(self, cmd):
        start = cmd.startswith
        if start("getprop sys.boot_completed"):
            return "1" if self.booted else ""
        if start("settings get secure immersive_mode_confirmations"):
            return self.hint
        if start("settings put secure immersive_mode_confirmations "):
            self.hint = cmd.split()[4]
            return ""
        if start("settings get global stay_on_while_plugged_in"):
            return self.stay_on
        if start(("settings put global stay_on_while_plugged_in ", "settings delete global stay_on_while_plugged_in")):
            if self.settings_denied:
                return "java.lang.SecurityException: Permission denial: writing to settings requires:android.permission.WRITE_SECURE_SETTINGS"
            self.stay_on = "null" if "delete" in cmd else cmd.split()[4]
            return "Deleted 1 rows" if "delete" in cmd else ""
        if start("dumpsys power"):
            locked = str(bool(self.lock)).lower()
            return (f"  mWakefulness={'Awake' if self.awake else 'Dozing'}\n"
                    f"      showing=true\n      showingAndNotOccluded=true\n        mIsShowing={locked}")
        if start("wm dismiss-keyguard"):
            if self.lock == "swipe":
                self.lock = None
            return ""
        if start("input "):
            event = cmd.partition(" 2>&1")[0][6:]
            if self.input_reply:
                return self.input_reply
            self.input(event)
            return ""
        if start("dumpsys window displays"):
            return (f"  Display: mDisplayId=0 (organized)\n    {self.display}\n"
                    f"  mCurrentFocus=Window{{{self.token} u0 {self.front}}}\n  mFocusedApp=ActivityRecord{{a1 u0 {self.front} t12}}")
        if start("dumpsys window windows"):
            owner = "com.android.systemui" if self.front == "NotificationShade" else "android"
            kind = "BASE_APPLICATION" if self.token == Phone().token else "APPLICATION"
            return (f"  Window #4 Window{{{self.token} u0 {self.front}}}:\n    mDisplayId=0 mSession=Session{{b1 1337:1000}}\n"
                    f"    mOwnerUid=1000 showForAllUsers=false package={owner} appop=NONE\n"
                    f"    mAttrs={{(0,0)(fillxfill) sim={{adjust=resize}} ty={kind} fmt=TRANSLUCENT")
        if start("dumpsys input_method"):
            return "    mInputShown=true" if self.keyboard else ""
        if start("pm path "):
            return "package:/data/app/~~a==/base.apk\npackage:/data/app/~~a==/split.apk" if cmd.split()[2] in self.packages else ""
        if start("pm list packages -3 --user 0"):
            return "package:vn.test.gamma\npackage:vn.test.alpha\npackage:invalid bad"
        if start("dumpsys package "):
            return "    versionName=2.1"
        if start("cmd statusbar collapse"):
            self.shade = False
            return ""
        if start("dumpsys activity activities"):
            return self.activities
        if start("dumpsys activity '"):
            return self.view if cmd.split("'")[1] == self.front else ""
        if start("pidof "):
            return "" if self.ended else "4321"
        if start("cmd package resolve-activity"):
            return "priority=0 preferredOrder=0 match=0x108000 specificIndex=-1 isDefault=false\n" + cmd.split(" -p ")[1].split()[0] + "/.MainActivity"
        if start("am start -W"):
            self.ended = False
            self.windows = [w for i, w in enumerate(self.windows) if i == 0 or w[1]]
            if "--activity-clear-top" in cmd and self.opens:
                self.windows = self.windows[:1] + [(self.opens, True)]
            elif len(self.windows) == 1 and self.opens:
                self.push(self.opens)
            return "Starting: Intent { act=android.intent.action.MAIN }\nStatus: ok\nLaunchState: COLD\nComplete"
        if start("am start -a android.intent.action.VIEW"):
            return "Starting: Intent { act=android.intent.action.VIEW dat=market://details/... }"
        if start("am force-stop "):
            self.windows = [w for w in self.windows if not w[0].startswith(cmd.split()[2] + "/")]
            return ""
        if start("date "):
            return f"{self.since_start():.9f}"
        if start("logcat -d -v epoch -T "):
            assert float(cmd.split()[5]) <= self.since_start()
            return self.crashes
        if cmd == "uiautomator dump /dev/tty":
            value = self.screen()
            if value is None:
                self.advance(10)
                return "ERROR: could not get idle state.\n"
            return value
        if cmd == "screencap -p":
            return PNG
        raise AssertionError("Unexpected command: " + cmd)

    def input(self, event):
        self.inputs.append(event)
        if event == "keyevent KEYCODE_WAKEUP":
            self.awake = self.wakes
        elif event == "keyevent KEYCODE_SLEEP":
            self.awake = False
        elif event == "keyevent KEYCODE_MENU" and self.lock == "oem":
            self.lock = None
        elif event == "keyevent KEYCODE_HOME":
            self.windows = self.windows[:1]
        elif event == "keyevent KEYCODE_BACK":
            if self.shade:
                self.shade = False
            elif self.keyboard:
                self.keyboard = False
            elif len(self.windows) > 1 and self.front not in self.keeps_open:
                self.windows.pop()
        elif event.startswith("tap "):
            self.taps.append((self.front, event))
            self.on_tap(event)


class FakeTalk:
    """screen.jar running on the fake phone. A screen given as (before, now) is a moving one."""
    open = 0

    def __init__(self, phone, serial, command):
        assert serial == SERIAL and d._ON_PHONE in command
        self.phone = phone
        FakeTalk.open += 1

    def ask(self, timeout, stop=None):
        self.phone.advance(.1)
        self.phone.commands.append("reader")
        self.phone.on_command("reader")
        if stop is not None and stop.is_set():
            raise d.phone_adb.Stopped
        if self.phone.state != "device":
            raise RuntimeError("closed")
        tree = self.phone.screen()
        if tree is None:
            return b"no root node\r\n\r\n#end\r\n"
        before, now = tree if isinstance(tree, tuple) else (b"", tree)
        return (b"\n<!--earlier-->" + before if before else b"") + b"\n<!--now-->" + now + b"\r\n#end\r\n"

    def close(self):
        FakeTalk.open -= 1


class DeviceTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.screen_file = self.folder / "man-hinh.json"
        self.phone = Phone()
        self.stop = threading.Event()
        self.stop.wait = self.wait
        clock = SimpleNamespace(monotonic=lambda: self.phone.now, sleep=lambda s: self.phone.advance(s),
                                strftime=time.strftime)
        for target, name, value in (
            (d, "time", clock), (d.phone_adb, "run", self.phone.run), (d.phone_adb, "state", lambda _: self.phone.state),
            (d, "_screen_file", lambda: self.screen_file), (d.monkey, "choose", first_new_button),
            (d.monkey, "game", drawn), (d, "_LOCKS", {}),
            (d.phone_adb, "Talk", lambda *args: FakeTalk(self.phone, *args)),
        ):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.progress = []

    def wait(self, seconds=None):
        self.phone.advance(seconds or 0)
        return self.stop.is_set()

    def simulate(self, steps=(), package=PKG, close=True, auto_install=False, machine=MACHINE):
        return d.run_device(machine, package, list(steps), self.folder / "may-01", self.stop,
                            self.progress.append, close, auto_install)

    def tapped(self):
        return [event for _, event in self.phone.taps]

    def cancel_on(self, prefix):
        def cancel(cmd):
            if cmd.startswith(prefix):
                self.stop.set()
        self.phone.on_command = cancel


def taps(count):
    return dict(type="random", count=count)


class SessionTests(DeviceTest):
    def test_screen_of_a_run_that_needs_a_look_is_kept(self):
        kept = lambda result: Path(result["log"]).with_suffix(".xml").is_file()
        self.assertFalse(kept(self.simulate([taps(3)])))
        self.assertTrue(kept(self.simulate([dict(type="assert", text="không có chữ này")])))
        self.phone.screen = lambda: screen()
        self.assertTrue(kept(self.simulate([taps(3)])), "no button was found")

    def test_run_gives_the_phone_back_as_it_was(self):
        self.phone.awake = False
        during = []
        self.phone.on_tap = lambda _: during.append((self.phone.stay_on, self.phone.awake))
        result = self.simulate([dict(type="wait", seconds=1), dict(type="tap", x=100, y=0), dict(type="assert", text="TRANG CHỦ")])
        self.assertEqual((result["status"], result["version"]), ("pass", "2.1"), result)
        self.assertEqual(result["message"], "Đã mở ứng dụng và hoàn tất các bước kiểm thử.")
        self.assertEqual(self.tapped(), ["tap 1079 0"])
        self.assertEqual(during, [("3", True)])
        self.assertEqual(self.phone.stay_on, "0")
        self.assertFalse(self.phone.awake)
        self.assertEqual(json.loads(self.screen_file.read_text()), {})
        self.assertIn(f"am force-stop {PKG}", self.phone.commands)
        self.assertEqual(self.phone.inputs[-2:], ["keyevent KEYCODE_HOME", "keyevent KEYCODE_SLEEP"])
        self.assertEqual(Path(result["screenshot"]).read_bytes(), PNG)
        self.assertRegex(Path(result["log"]).name, r"^may-01-[0-9a-f]{12}\.txt$")
        self.assertIn("Galaxy A53 • " + PKG, Path(result["log"]).read_text(encoding="utf-8-sig"))

    def test_app_stays_open_when_asked_but_the_setting_is_restored(self):
        self.phone.stay_on = "null"
        self.assertEqual(self.simulate(close=False)["status"], "pass")
        self.assertEqual(self.phone.front, MAIN)
        self.assertTrue(self.phone.awake)
        self.assertEqual(self.phone.stay_on, "null")
        stops = [i for i, c in enumerate(self.phone.commands) if "force-stop" in c]
        opened = next(i for i, c in enumerate(self.phone.commands) if c.startswith("am start"))
        self.assertTrue(stops and max(stops) < opened, "closed before the test for a clean start, not after it")

    def test_original_screen_setting_survives_a_crash_of_this_app(self):
        self.screen_file.write_text(json.dumps({SERIAL: "0", "other": "15"}))
        for current, restored in (("3", "0"), ("7", "7")):  # 7: the owner changed it since
            with self.subTest(current=current):
                self.phone.stay_on = current
                self.assertEqual(self.simulate()["status"], "pass")
                self.assertEqual(self.phone.stay_on, restored)
                self.assertEqual(json.loads(self.screen_file.read_text()), {"other": "15"})
                self.screen_file.write_text(json.dumps({SERIAL: "0", "other": "15"}))

    def test_original_is_saved_before_the_setting_changes(self):
        saved = []
        def look(cmd):
            if cmd.startswith("settings put") and not saved:
                saved.append(json.loads(self.screen_file.read_text()))
        self.phone.on_command = look
        self.simulate()
        self.assertEqual(saved, [{SERIAL: "0"}])

    def test_setting_is_left_alone_when_it_cannot_be_saved_or_read(self):
        with patch.object(d, "_save_screen_value", side_effect=OSError):
            self.assertEqual(self.simulate()["status"], "pass")
        self.screen_file.write_text("broken")
        self.phone.stay_on = "cmd: Can't find service: settings"
        self.assertEqual(self.simulate()["status"], "pass")
        self.assertFalse(any(c.startswith("settings put") for c in self.phone.commands))

    def test_phone_that_refuses_the_setting_still_runs(self):
        self.phone.settings_denied = True
        self.assertEqual(self.simulate()["status"], "pass")
        self.assertEqual(json.loads(self.screen_file.read_text()), {})

    def test_setting_is_restored_after_cancel_failure_and_engine_error(self):
        self.cancel_on("input tap")
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            self.assertEqual(self.simulate([taps(5)])["status"], "cancel")
            before = len(self.phone.commands)
            self.assertEqual(self.simulate()["status"], "cancel")
            self.assertEqual(len(self.phone.commands), before)
        self.assertEqual((self.phone.stay_on, self.phone.awake, self.phone.front), ("0", False, HOME))
        self.assertEqual(len(self.phone.taps), 1)

        self.stop.clear()
        self.phone.on_command = lambda _: None
        self.phone.awake, self.phone.opens = True, None
        self.assertEqual(self.simulate()["status"], "fail")
        self.assertEqual(self.phone.stay_on, "0")
        self.phone.opens = MAIN
        with self.assertRaisesRegex(ValueError, "engine error"):
            with d.keep_open(MACHINE, self.stop, self.progress.append):
                self.assertEqual(self.simulate()["status"], "pass")
                raise ValueError("engine error")
        self.assertEqual(self.phone.stay_on, "0")
        self.assertFalse(d._lock(SERIAL).locked())

    def test_setting_that_does_not_come_back_is_reported_and_kept_for_later(self):
        def stuck(cmd):
            if cmd.startswith("settings put") and " 0 " in cmd:
                return ""
        self.phone.on_command = stuck
        with self.assertRaisesRegex(RuntimeError, "cài đặt màn hình"):
            with d.keep_open(MACHINE, self.stop, Mock(side_effect=RuntimeError("window closed"))):
                self.assertEqual(self.simulate()["status"], "pass")
        self.assertEqual(json.loads(self.screen_file.read_text()), {SERIAL: "0"})
        self.assertFalse(d._lock(SERIAL).locked())

    def test_locked_phone_is_skipped_without_opening_anything(self):
        self.phone.lock, self.phone.awake = "pin", False
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            first = self.simulate([taps(3)])
            self.assertEqual((first["status"], first["message"]), ("skip", d.LOCKED))
            before = len(self.phone.commands)
            self.assertEqual(self.simulate()["message"], d.LOCKED)
            self.assertEqual(len(self.phone.commands), before)
        self.assertFalse(any(c.startswith("am start") for c in self.phone.commands))
        self.assertEqual(self.phone.taps, [])
        self.assertEqual((self.phone.stay_on, self.phone.awake), ("0", False))
        self.assertFalse(any(re.search(r"input (text|swipe)|KEYCODE_\d", c) for c in self.phone.commands))

    def test_one_hiccup_does_not_condemn_the_queue(self):
        def hang(cmd):
            self.phone.on_command = lambda _: None
            raise d.phone_adb.CommandTimeout("Điện thoại không phản hồi sau 12 giây.")
        self.phone.on_command = hang
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            self.assertEqual([self.simulate()["status"] for _ in range(3)], ["fail", "pass", "pass"])
            # The cable is moved: the phone is listed, but not usable, for a moment.
            self.phone.on_command = lambda cmd: setattr(self.phone, "state", "") if cmd.startswith("am start") else None
            self.assertEqual(self.simulate()["message"], d.phone_adb.LOST)
            self.phone.on_command = lambda _: None
            self.phone.state = "authorizing"
            self.assertEqual(self.simulate()["message"], "Đang kết nối. Đợi vài giây.")
            self.phone.state = "device"
            self.assertEqual(self.simulate()["status"], "pass")
        self.assertEqual((self.phone.stay_on, json.loads(self.screen_file.read_text())), ("0", {}))

    def test_reasons_that_last_are_found_only_once(self):
        def dark():
            self.phone.awake = self.phone.wakes = False
        for message, prepare in ((d.LOCKED, lambda: setattr(self.phone, "lock", "pin")), (d.DARK, dark),
                                 (d.BLOCKED, lambda: setattr(self.phone, "input_reply", DENIED_14))):
            with self.subTest(message=message):
                self.phone.awake, self.phone.wakes, self.phone.lock, self.phone.input_reply = True, True, None, ""
                prepare()
                with d.keep_open(MACHINE, self.stop, self.progress.append):
                    self.assertEqual(self.simulate()["message"], message)
                    before = len(self.phone.commands)
                    self.assertEqual(self.simulate()["message"], message)
                    self.assertEqual(len(self.phone.commands), before)

    def test_screen_setting_is_read_only_while_no_other_phone_writes_it(self):
        session = d._Session(MACHINE, self.stop, self.progress.append)
        self.phone.stay_on = d.KEEP_ON
        with ThreadPoolExecutor(max_workers=1) as pool:
            with d._screen_lock:
                self.screen_file.write_text("{")  # half written by the thread of another phone
                running = pool.submit(session.hold_screen)
                time.sleep(.2)
                self.screen_file.write_text(json.dumps({SERIAL: "0"}))
            running.result(5)
        self.assertEqual(session.original, "0")

    def test_swipe_lock_is_dismissed(self):
        for kind in ("swipe", "oem"):
            with self.subTest(kind=kind):
                self.phone.lock, self.phone.awake = kind, False
                self.assertEqual(self.simulate()["status"], "pass")

    def test_phone_locked_again_between_two_apps(self):
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            self.assertEqual(self.simulate()["status"], "pass")
            self.phone.awake, self.phone.lock = False, "swipe"
            self.assertEqual(self.simulate()["status"], "pass")
            self.phone.awake, self.phone.lock = False, "pin"
            self.assertEqual(self.simulate()["message"], d.LOCKED)

    def test_screen_that_stays_dark(self):
        self.phone.awake = self.phone.wakes = False
        result = self.simulate()
        self.assertEqual(result["status"], "skip")
        self.assertIn("Không bật được màn hình", result["message"])

    def test_dark_phone_that_drops_the_wake_key_silently(self):
        # Xiaomi, OPPO and vivo before Android 14, with the second USB switch off.
        self.phone.awake = False
        self.phone.on_command = lambda cmd: "" if cmd.startswith("input ") else None
        result = self.simulate([taps(3)])
        self.assertEqual(result["status"], "skip")
        self.assertIn("Mở màn hình điện thoại", result["message"])
        self.assertIn("Gỡ lỗi USB (Cài đặt bảo mật)", result["message"])

    def test_phone_without_lock_information_is_still_tested(self):
        self.phone.on_command = lambda cmd: "" if cmd.startswith("dumpsys power") else None
        self.assertEqual(self.simulate()["status"], "pass")

    def test_blocked_input_is_found_before_the_app_opens(self):
        for reply in (DENIED_9, DENIED_14):
            with self.subTest(reply=reply[:20]):
                self.phone.input_reply = reply
                result = self.simulate([taps(3)])
                self.assertEqual((result["status"], result["message"]), ("skip", d.BLOCKED))
                self.assertIn("Gỡ lỗi USB (Cài đặt bảo mật)", result["message"])
                self.assertFalse(any(c.startswith("am start") for c in self.phone.commands))
                self.assertEqual(self.phone.stay_on, "0")

    def test_phone_that_is_not_usable_yet(self):
        for state, text in (("unauthorized", "Cho phép gỡ lỗi USB"), ("offline", "Rút cáp"),
                            ("duplicate", "trùng số serial"), ("", "Mất kết nối USB")):
            with self.subTest(state=state):
                self.phone.state = state
                result = self.simulate()
                self.assertEqual(result["status"], "skip")
                self.assertIn(text, result["message"])
        self.assertEqual(self.phone.commands, [])
        self.phone.state, self.phone.booted = "device", False
        self.assertIn("khởi động", self.simulate()["message"])

    def test_cable_pulled_in_the_middle(self):
        def pull(_):
            if len(self.phone.taps) == 2:
                self.phone.state = ""
        self.phone.on_tap = pull
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            first = self.simulate([taps(10)])
            self.assertEqual((first["status"], first["message"]), ("skip", d.phone_adb.LOST))
            self.assertTrue(Path(first["log"]).is_file())
            started = self.phone.now
            for _ in range(5):
                self.assertEqual(self.simulate([taps(10)])["message"], first["message"])
            self.assertLess(self.phone.now - started, 5)
        self.assertEqual(json.loads(self.screen_file.read_text()), {SERIAL: "0"})
        # Plugged in again later: the phone still has our value, the owner's one comes back.
        self.phone.on_tap = lambda _: None
        self.phone.state = "device"
        self.assertEqual(self.phone.stay_on, "3")
        self.assertEqual(self.simulate()["status"], "pass")
        self.assertEqual(self.phone.stay_on, "0")

    def test_queue_continues_when_the_cable_is_back(self):
        self.phone.on_command = lambda cmd: setattr(self.phone, "state", "") if cmd.startswith("am start") else None
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            self.assertEqual(self.simulate()["status"], "skip")
            self.phone.on_command = lambda _: None
            self.phone.state = "device"
            self.assertEqual(self.simulate()["status"], "pass")
        self.assertEqual(self.phone.stay_on, "0")

    def test_new_phone_does_not_stop_at_the_full_screen_hint(self):
        # Seen on a Vsmart Active 3: the hint had the focus, so the game did not count as open.
        self.phone.hint = "null"
        def launch(cmd):
            if cmd.startswith("am start -W") and self.phone.hint != "confirmed":
                self.phone.opens = "ImmersiveModeConfirmation"
        self.phone.on_command = launch
        self.assertEqual(self.simulate([taps(3)])["status"], "pass")

    def test_short_drop_does_not_end_the_app_or_the_queue(self):
        # Seen on 2026-12-25: another program restarted adb, and four apps were skipped with the cable in place.
        def drop(_):
            if len(self.phone.taps) == 2:
                self.phone.state = ""
                self.back_at = self.phone.now + 30
        self.phone.on_tap = drop
        def state(_):
            if not self.phone.state and self.phone.now >= self.back_at:
                self.phone.state = "device"
            return self.phone.state
        with patch.object(d.phone_adb, "state", state):
            result = self.simulate([taps(5)])
        self.assertEqual(result["status"], "pass", result)
        self.assertIn("Mất kết nối • đang đợi điện thoại nối lại", self.progress)
        self.assertGreaterEqual(len(self.phone.taps), 5)
        self.assertEqual(self.phone.stay_on, "0")

    def test_waiting_for_a_lost_phone_is_limited_for_the_whole_queue(self):
        self.phone.on_command = lambda cmd: setattr(self.phone, "state", "") if cmd.startswith("am start") else None
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            started = self.phone.now
            self.assertEqual([self.simulate()["message"] for _ in range(4)], [d.phone_adb.LOST] * 4)
            self.assertLess(self.phone.now - started, d.PATIENCE + 30)

    def blink(self, prefix, seconds=4, times=1):
        """The connection is lost while a command that starts like this is on its way, and is back a moment later."""
        self.back_at, left = 0, [times]
        def lose(cmd):
            if cmd.startswith(prefix) and left[0]:
                left[0] -= 1
                self.phone.state = ""
                self.back_at = self.phone.now + seconds
        self.phone.on_command = lose
        def state(_):
            if not self.phone.state and self.phone.now >= self.back_at:
                self.phone.state = "device"
            return self.phone.state
        p = patch.object(d.phone_adb, "state", state)
        p.start()
        self.addCleanup(p.stop)

    def test_adb_restart_at_any_moment_does_not_skip_the_queue(self):
        for prefix in ("am force-stop", "logcat", "am start -W", "input tap", "dumpsys window", "settings get", "reader"):
            with self.subTest(prefix=prefix):
                self.setUp()
                self.phone.reader = prefix == "reader"
                self.blink(prefix)
                with d.keep_open(MACHINE, self.stop, self.progress.append):
                    self.assertEqual([self.simulate([taps(3)])["status"] for _ in range(4)], ["pass"] * 4)
                self.assertEqual((self.phone.stay_on, self.phone.awake), ("0", False))

    def test_queue_that_starts_while_adb_restarts(self):
        self.blink("nothing")
        self.phone.state, self.back_at = "", self.phone.now + 4
        self.assertEqual(self.simulate([taps(2)])["status"], "pass")

    def test_connection_that_closes_every_command_is_given_up(self):
        calls = []
        def closed(*args, **_):
            calls.append(args)
            return subprocess.CompletedProcess(args, 1, b"", b"error: closed")
        with patch.object(d.phone_adb, "run", closed):
            self.assertEqual(self.simulate([taps(2)])["status"], "skip")
        self.assertLess(len(calls), 400)

    def test_client_cut_off_without_a_word(self):
        real, cut = self.phone.run, []
        def run(*args, **kwargs):
            if args[2] == "shell" and args[3].startswith("input tap") and not cut:
                cut.append(args)
                return subprocess.CompletedProcess(args, 255, b"", b"")
            return real(*args, **kwargs)
        with patch.object(d.phone_adb, "run", run):
            self.assertEqual(self.simulate([taps(3)])["status"], "pass")
        self.assertEqual(len(self.phone.taps), 3)

    def test_lost_wake_key_does_not_condemn_the_queue(self):
        self.phone.awake = False
        self.blink("input keyevent KEYCODE_WAKEUP")
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            self.assertEqual([self.simulate()["status"] for _ in range(3)][1:], ["pass"] * 2)

    def test_fixed_tap_that_was_lost_is_not_a_pass(self):
        self.blink("input tap")
        result = self.simulate([dict(type="tap", x=50, y=50)])
        self.assertEqual((result["status"], result["message"]), ("skip", d.phone_adb.LOST))

    def test_stop_ends_the_wait_for_a_lost_phone(self):
        self.phone.on_command = lambda cmd: setattr(self.phone, "state", "") if cmd.startswith("am start") else None
        self.stop.wait = lambda seconds=0: (self.phone.advance(seconds or 0), self.phone.state == "" and self.stop.set(),
                                            self.stop.is_set())[-1]
        self.assertEqual(self.simulate()["status"], "cancel")

    def test_cable_pulled_while_the_result_is_verified(self):
        self.phone.on_command = lambda cmd: setattr(self.phone, "state", "") if cmd.startswith("logcat") else None
        self.assertEqual(self.simulate()["status"], "skip")

    def test_queue_prepares_once_and_keeps_each_result(self):
        other = "vn.moss.second"
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            self.phone.crashes = f"{self.phone.epoch + 90:.3f}  1234  1250 I am_crash: [123,0,{PKG},550026820,java.lang.IllegalStateException,x,Main.java,12,0]"
            first = self.simulate()
            self.assertEqual((first["status"], first["message"]), ("fail", "Ứng dụng gặp sự cố (crash)."))
            skipped = self.simulate(package="vn.moss.missing")
            self.assertEqual(skipped["status"], "skip")
            self.assertIn("chưa cài", skipped["message"])
            self.phone.packages.add(other)
            self.phone.opens = f"{other}/{other}.Main"
            self.phone.screen = lambda: screen("Mở", package=other)
            passed = self.simulate(package=other)
            self.assertEqual(passed["status"], "pass", passed)
            self.assertTrue(self.phone.awake)
        self.assertEqual(len({r["log"] for r in (first, skipped, passed)}), 3)
        self.assertEqual(self.phone.commands.count("getprop sys.boot_completed"), 1)
        self.assertEqual(self.phone.inputs.count("keyevent KEYCODE_SLEEP"), 1)
        self.assertEqual([c for c in self.phone.commands if "force-stop" in c],
                         [f"am force-stop {PKG}"] * 2 + [f"am force-stop {other}"] * 2)

    def test_empty_cancelled_and_mismatched_queues_never_touch_the_phone(self):
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            pass
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            for machine, stop in ((dict(MACHINE, slot=102), self.stop), (dict(MACHINE, serial="X"), self.stop),
                                  (MACHINE, threading.Event())):
                result = d.run_device(machine, PKG, [], self.folder, stop, self.progress.append)
                self.assertEqual(result["status"], "fail")
                self.assertIn("không khớp", result["message"])
            with self.assertRaises(RuntimeError):
                with d.keep_open(MACHINE, self.stop, self.progress.append):
                    pass
            self.stop.set()
            self.assertEqual(self.simulate()["status"], "cancel")
        self.assertEqual(self.phone.commands, [])

    def test_one_phone_is_used_by_one_thread(self):
        busy = threading.Event()
        def other_thread():
            result = d.run_device(MACHINE, PKG, [], self.folder, self.stop, lambda _: None)
            with self.assertRaisesRegex(RuntimeError, "đang được sử dụng"):
                d.installed_packages(MACHINE)
            with self.assertRaises(RuntimeError):
                with d.keep_open(MACHINE, self.stop, lambda _: None):
                    pass
            with d.keep_open(dict(slot=102, serial="OTHER", name="Pixel"), self.stop, lambda _: None):
                busy.set()
            return result
        with ThreadPoolExecutor(max_workers=1) as pool:
            with d.keep_open(MACHINE, self.stop, self.progress.append):
                result = pool.submit(other_thread).result(5)
                self.assertEqual((result["status"], result["message"]),
                                 ("skip", "Máy đang được sử dụng để kiểm thử."))
                self.assertTrue(busy.is_set())
                self.assertEqual(self.phone.commands, [])
                self.assertEqual(self.simulate()["status"], "pass")

    def test_reject_malicious_arguments(self):
        for invalid in ("org.moss.app;echo hello", "bad", "foo..bar", "test.abc\n", "-a"):
            self.assertEqual(self.simulate(package=invalid)["status"], "fail")
        for step in ({"type": "shell"}, {"type": "tap", "x": 20, "y": 201}, taps(0), taps(101), taps(True), taps(2.0),
                     {"type": "wait", "seconds": float("nan")}, {"type": "assert", "text": ""}):
            self.assertEqual(self.simulate([step])["status"], "fail")
        for machine in (None, {}, dict(MACHINE, slot=3), dict(MACHINE, slot=True), dict(MACHINE, serial="")):
            self.assertEqual(self.simulate(machine=machine)["status"], "fail")
        self.assertEqual(self.phone.commands, [])

    def test_random_steps(self):
        steps = [taps(100), dict(type="wait", seconds=2), taps(100)]
        self.assertEqual(d.validate_steps(steps), steps)
        with self.assertRaisesRegex(ValueError, "200"):
            d.validate_steps(steps + [taps(1)])


class ReadingTests(DeviceTest):
    """Answers of different Android versions and brands."""

    def setUp(self):
        super().setUp()
        self.session = d._Session(MACHINE, self.stop, self.progress.append)
        self.answers = {}
        self.phone.on_command = lambda cmd: next((v for k, v in self.answers.items() if cmd.startswith(k)), None)

    def test_focus_on_android_9(self):
        self.answers = {
            "dumpsys window displays": "  Display: mDisplayId=0\n    init=1080x2160 440dpi cur=2160x1080 app=2029x1080 rng=1080x1005-2029x1954",
            "dumpsys window windows | grep -E '^ *": f"  mCurrentFocus=Window{{6f1c2a u0 {MAIN}}}\n"
                f"  mFocusedApp=AppWindowToken{{ab token=Token{{cd ActivityRecord{{ef u0 {PKG}/.MainActivity t9}}}}}}"}
        self.assertEqual(self.session.window(), d._Window("6f1c2a", MAIN, PKG, (2160, 1080)))
        self.assertTrue(self.session.foreground(PKG))
        self.assertFalse(self.session.foreground("vn.moss"))
        self.assertEqual(self.session.size(), (2160, 1080))

    def test_only_the_phones_own_display_counts(self):
        def displays(first, second):
            return (f"  Display: mDisplayId=2\n    init=1080x748 cur=1080x748\n  mCurrentFocus={second}\n"
                    f"  Display: mDisplayId=0 (organized)\n    init=1080x2640 cur=1080x2640\n  mCurrentFocus={first}\n")
        app = f"Window{{a1 u0 {MAIN}}}"
        for first, second, expected in ((app, "null", True), ("null", app, False), (f"Window{{b2 u0 {HOME}}}", app, False)):
            self.answers = {"dumpsys window displays": displays(first, second)}
            self.assertEqual(self.session.foreground(PKG), expected)
            self.assertEqual(self.session.size(), (1080, 2640))
        # Without display headings any window that has the focus is used.
        self.answers = {"dumpsys window displays": f"  mCurrentFocus=null\n  mCurrentFocus={app}"}
        self.assertTrue(self.session.foreground(PKG))

    def test_menu_without_a_component_is_attributed_to_its_owner(self):
        owner = ("  Window #7 Window{{1d5e0b4 u0 {0}}}:\n    mDisplayId=0 rootTaskId=12 mSession=Session{{b1 31337:u0a234}}\n"
                 "    mOwnerUid=10234 showForAllUsers=false package={1} appop=NONE\n")
        for title, package, front in (("PopupWindow:9f0c2", PKG, True), ("Bạn có chắc?", PKG, True), ("", PKG, True),
                                      ("NotificationShade", "com.android.systemui", False), ("Có/Không", "other.app", False),
                                      (f"Application Error: {PKG}", "android", False), (f"Splash Screen {PKG}", "com.android.systemui", False)):
            with self.subTest(title=title):
                self.answers = {"dumpsys window displays": f"  Display: mDisplayId=0\n  mCurrentFocus=Window{{1d5e0b4 u0 {title}}}",
                                "dumpsys window windows | grep -A 8 -E 'Window #[0-9]+ Window[{]1d5e0b4 '": owner.format(title, package)}
                self.assertEqual(self.session.foreground(PKG), front)

    def test_size_without_current_line(self):
        self.answers = {"dumpsys window displays": "", "dumpsys window windows": "", "wm size": "Physical size: 1080x1920\nOverride size: 720x1280",
                        "dumpsys input |": "        SurfaceOrientation: 1"}
        self.assertEqual(self.session.size(), (1280, 720))
        self.answers["wm size"] = "error"
        with self.assertRaises(RuntimeError):
            self.session.size()

    def test_dump_through_a_file_when_the_terminal_prints_nothing(self):
        for direct in ("UI hierchary dumped to: /dev/tty", "java.io.FileNotFoundException: /dev/tty: open failed: ENXIO", "Killed"):
            with self.subTest(direct=direct):
                self.phone.commands.clear()
                self.session.dump_to_file = False
                self.answers = {"uiautomator dump /dev/tty": direct, "rm -f /data/local/tmp/mossqa.xml; uiautomator dump": screen("OK")}
                self.assertIn(b"</hierarchy>", self.session.dump())
                self.session.dump()
                self.assertEqual([c.split()[0] for c in self.phone.commands], ["uiautomator", "rm", "rm"])
        self.assertTrue(self.phone.commands[-1].endswith("rm -f /data/local/tmp/mossqa.xml"))

    def test_moving_game_is_not_read_twice(self):
        self.answers = {"uiautomator": "ERROR: could not get idle state.\n"}
        self.assertEqual(self.session.dump(), b"")
        self.assertEqual(len(self.phone.commands), 1)
        self.assertEqual(self.session.moving, 1)

    def test_other_read_failure_is_not_a_moving_game(self):
        self.session.moving = 1
        self.answers = {"uiautomator": "ERROR: null root node returned by UiTestAutomationBridge.\n", "rm -f": "cat: No such file"}
        self.assertEqual(self.session.dump(), b"")
        self.assertEqual(self.session.moving, 0)

    def test_focus_is_missing_for_a_moment_while_an_activity_changes(self):
        no_focus = "  Display: mDisplayId=0\n    init=1080x2400 cur=1080x2400\n  mCurrentFocus=null"
        for gap in (1, 3):
            with self.subTest(gap=gap):
                left = [no_focus] * gap
                self.phone.windows = [(HOME, False), (MAIN, True)]
                self.phone.on_command = lambda cmd: left.pop() if left and cmd.startswith("dumpsys window displays") else None
                self.session.ensure_target(PKG)
        # It is not waited out forever, and another app's window is no gap.
        self.phone.on_command = lambda cmd: no_focus if cmd.startswith("dumpsys window displays") else None
        self.assertIsNone(self.session.window())
        self.phone.on_command = lambda _: None
        self.phone.push(CHROME)
        started = self.phone.now
        with self.assertRaisesRegex(RuntimeError, "không ở tiền cảnh"):
            self.session.ensure_target(PKG)
        self.assertLess(self.phone.now - started, .3)

    def test_reads_are_repeated_but_input_never(self):
        counts = {}
        real = self.phone.run
        def flaky(*args, **kwargs):
            command = args[-1]
            counts[command] = counts.get(command, 0) + 1
            if counts[command] == 1:
                return subprocess.CompletedProcess(args, 1, b"", b"error: device offline")
            return real(*args, **kwargs)
        with patch.object(d.phone_adb, "run", flaky):
            self.session.shell("getprop sys.boot_completed")
            for event in ("tap 10 10", "keyevent KEYCODE_BACK"):
                self.session.unsure = False
                self.session.input(event)
                self.assertTrue(self.session.unsure)
            self.assertEqual(self.session.shell(f"am start -W {d._LAUNCH} -p {PKG}"), "")
        self.assertEqual(sorted(counts.values()), [1, 1, 1, 2])
        self.assertEqual(self.phone.inputs, [])

    def test_timeout_of_a_phone_that_is_gone(self):
        with patch.object(d.phone_adb, "run", side_effect=d.phone_adb.CommandTimeout("Điện thoại không phản hồi sau 12 giây.")):
            with self.assertRaises(d.phone_adb.CommandTimeout):
                self.session.shell("date +%s")
            self.phone.state = "offline"
            with self.assertRaises(d._Unplugged):
                self.session.shell("date +%s")

    def test_screenshot_of_a_folding_phone(self):
        self.phone.windows.append((MAIN, True))
        self.answers = {"screencap": b"[Warning] Multiple displays were found, but no display id was specified!\n" + PNG}
        self.session.screenshot(PKG, self.folder / "a.png")
        self.assertEqual((self.folder / "a.png").read_bytes(), PNG)
        self.answers = {"screencap": PNG[:-4]}
        with self.assertRaises(RuntimeError):
            self.session.screenshot(PKG, self.folder / "b.png")
        self.assertFalse((self.folder / "b.png").exists())

    def test_incidents_since_the_start_of_the_app(self):
        since = 1766600000.0
        lines = {
            f"         1766599999.500  1000  2452  2470 I am_crash: [0,123,{PKG},100]": "",
            f"         1766600031.000  1000  2452  2470 I am_crash: [0,123,{PKG}.other,100]": "",
            f"         1766600031.000  1000  2452  2470 I am_crash: [12345,0,{PKG},550026820,java.lang.NullPointerException,x,A.java,5,0]": "crash",
            f"         1766600008.010 10234  9001  9001 E AndroidRuntime: Process: {PKG}:service, PID: 9001": "crash",
            f"         1766600008.010 10234  9001  9001 F DEBUG   : pid: 9001, tid: 9020, name: GLThread  >>> {PKG} <<<": "crash",
            f"         1766600008.000  1000  2452  2470 I am_anr  : [0,111,{PKG},550026820,Input dispatching timed out]": "ANR",
            f"         1766600008.000  1000  2452  2470 E ActivityManager: ANR in {PKG} ({PKG}/.MainActivity)": "ANR",
        }
        for line, expected in lines.items():
            with self.subTest(line=line[30:]):
                self.answers = {"logcat -d -v epoch -T 1766600000.000 -b events -b system -b crash ": line}
                reason = self.session.incident(PKG, since)
                self.assertIn(expected, reason)
                self.assertEqual(bool(expected), bool(reason))


class LaunchTests(DeviceTest):
    def test_only_the_apps_own_launcher_is_started(self):
        with patch.object(d.play_install, "install") as install:
            self.assertEqual(self.simulate(auto_install=True)["status"], "pass")
        install.assert_not_called()
        starts = [c for c in self.phone.commands if c.startswith("am start")]
        self.assertEqual(starts, [f"am start -W {d._LAUNCH} -n '{PKG}/.MainActivity' 2>&1 || true"])
        self.phone.commands.clear()
        self.phone.on_command = lambda cmd: "other.app/.MainActivity\n" if cmd.startswith("cmd package") else None
        self.assertEqual(self.simulate()["status"], "pass")
        self.assertTrue(any(f" -p {PKG} " in c for c in self.phone.commands if c.startswith("am start")))
        self.assertFalse(any("other.app" in c for c in self.phone.commands))

    def test_auto_install_only_when_missing_and_enabled(self):
        self.phone.packages.clear()
        with patch.object(d.play_install, "install") as install, patch.object(d.play_install, "leave_listing"):
            self.assertEqual(self.simulate()["status"], "skip")
            install.assert_not_called()
            install.side_effect = lambda *_: self.phone.packages.add(PKG)
            result = self.simulate(auto_install=True)
            self.assertEqual(result["message"], "Đã cài từ CH Play, mở ứng dụng và hoàn tất kiểm thử.")
            self.phone.packages.clear()
            self.assertEqual(self.simulate([taps(2)], auto_install=True)["message"],
                             "Đã cài từ CH Play, mở ứng dụng và bấm ngẫu nhiên 2 lần.")
            for error in (None, d.play_install.InstallUnavailable("Cần xác thực"), d._Cancelled()):
                self.phone.packages.clear()
                self.phone.commands.clear()
                install.side_effect = error
                result = self.simulate([taps(2)], auto_install=True)
                self.assertEqual(result["status"], "cancel" if isinstance(error, d._Cancelled) else "skip")
                self.assertFalse(any(c.startswith(("am start", "input tap")) for c in self.phone.commands))
                self.assertEqual((result["screenshot"], self.phone.stay_on), ("", "0"))

    def test_fresh_launch_repeats_only_when_never_started(self):
        for never in (True, False):
            self.phone.windows = [(HOME, False), (f"{d.play_install.STORE}/com.google.android.finsky.activities.MainActivity", False)]
            starts = []
            def answer(cmd):
                if cmd.startswith("dumpsys package"):
                    return f"    User 0: ceDataInode=1 installed=true hidden=false stopped=true notLaunched={str(never).lower()}"
                if cmd.startswith("am start"):
                    starts.append(cmd)
                    return "Status: ok" if len(starts) == 1 else None
            self.phone.on_command = answer
            session = d._Session(MACHINE, self.stop, self.progress.append)
            if never:
                session.launch_package(PKG, fresh=True)
                self.assertEqual(len(starts), 2)
            else:
                with self.assertRaises(RuntimeError):
                    session.launch_package(PKG, fresh=True)
                self.assertEqual(len(starts), 1)

    def test_permission_request_on_the_first_start_is_dismissed(self):
        def ask(cmd):
            if cmd.startswith("am start") and "clear-top" not in cmd:
                self.phone.windows = [(HOME, False), (MAIN, True), (GRANT, True)]
                return "Status: ok"
        self.phone.on_command = ask
        self.assertEqual(self.simulate()["status"], "pass")
        self.assertEqual(self.phone.inputs.count("keyevent KEYCODE_BACK"), 1)
        # Android 9 does not let BACK close the request, a fresh top of the task does.
        self.phone.keeps_open = {GRANT}
        self.assertEqual(self.simulate()["status"], "pass")
        self.assertEqual(self.phone.taps, [])

    def test_app_that_insists_on_a_permission_needs_a_person(self):
        self.phone.opens = GRANT
        self.phone.keeps_open = {GRANT}
        result = self.simulate()
        self.assertEqual(result["status"], "skip")
        self.assertIn("hỏi quyền", result["message"])
        # The request is closed with the app, so it has to be opened again first.
        self.assertIn("Mở ứng dụng trên máy", result["message"])

    def test_open_notification_shade_is_closed_before_each_app(self):
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            for _ in range(2):
                self.phone.shade = True
                self.assertEqual(self.simulate()["status"], "pass")

    def test_focus_gap_at_any_moment_does_not_fail_the_run(self):
        for start in range(0, 60, 2):
            with self.subTest(start=start / 10):
                opened = []
                def gap(cmd):
                    if cmd.startswith("am start"):
                        opened.append(self.phone.now)
                    if (cmd.startswith("dumpsys window displays") and opened
                            and 0 <= self.phone.now - opened[0] - start / 10 < .3):
                        return "  Display: mDisplayId=0\n    cur=1080x2400\n  mCurrentFocus=null"
                self.phone.on_command = gap
                result = self.simulate()
                self.assertEqual(result["status"], "pass", result)

    def test_notice_about_an_old_app_is_dismissed(self):
        # Android 16 shows an untitled dialog of the system for apps with old native code.
        def notice(cmd):
            if cmd.startswith("am start"):
                self.phone.windows = [(HOME, False), (MAIN, True), ("", True)]
                return "Status: ok"
        self.phone.on_command = notice
        self.assertEqual(self.simulate()["status"], "pass")

    def test_slow_start_is_judged_by_the_screen(self):
        def slow(cmd):
            if cmd.startswith("am start"):
                self.phone.answer(cmd)
                return "Status: timeout\nActivity: " + MAIN + "\nWaitTime: 10043\nComplete"
        self.phone.on_command = slow
        self.assertEqual(self.simulate()["status"], "pass")
        def stuck(cmd):
            if cmd.startswith("am start"):
                self.phone.answer(cmd)
                raise d.phone_adb.CommandTimeout("35")
        self.phone.on_command = stuck
        self.assertEqual(self.simulate()["status"], "pass")

    def test_app_that_does_not_open(self):
        self.phone.opens = None
        self.assertIn("không vào tiền cảnh", self.simulate()["message"])
        self.phone.on_command = lambda cmd: "Error type 3\nError: Activity class {a/b} does not exist." if cmd.startswith("am start") else None
        self.assertIn("không mở được", self.simulate()["message"])

    def test_app_that_disappears_while_the_result_is_verified(self):
        def vanish(cmd):
            if cmd.startswith("logcat"):
                self.phone.windows = [(HOME, False)]
        self.phone.on_command = vanish
        result = self.simulate()
        self.assertEqual(result["status"], "fail")
        self.assertIn("Không xác minh được kết quả", result["message"])

    def test_app_that_closes_itself_right_away(self):
        def flash(cmd):
            if cmd.startswith("am start"):
                self.phone.push(MAIN)
                self.closing = self.phone.now + 1
                return "Status: ok"
            if self.phone.front == MAIN and self.phone.now > self.closing:
                self.phone.windows.pop()
        self.phone.on_command = flash
        self.assertEqual(self.simulate()["status"], "fail")

    def test_mandatory_update_never_gets_a_tap_or_a_pass(self):
        gate = screen("Tải về / Download", "Thoát / Exit", text="Có phiên bản mới. Vui lòng tải và cài đặt phiên bản mới để tiếp tục chơi.")
        wait, tap = dict(type="wait", seconds=10), dict(type="tap", x=50, y=50)
        for steps, screens in [([], [gate]), ([wait, tap], [gate]), ([wait, tap], [screen("Chơi"), gate]), ([wait], [screen("Chơi"), gate]),
                               ([dict(type="assert", text="Download")], [gate]), ([taps(5)], [gate])]:
            with self.subTest(steps=steps):
                self.phone.screen = iter(screens).__next__
                result = self.simulate(steps)
                self.assertEqual(result["status"], "fail", result)
                self.assertIn("yêu cầu cập nhật", result["message"])
                self.assertTrue(result["screenshot"])
                self.assertEqual(self.phone.taps, [])
                self.assertNotIn("Tải về / Download", Path(result["log"]).read_text(encoding="utf-8-sig"))

    def test_mandatory_update_is_taken_from_play_once(self):
        gate = screen("Tải về / Download", "Thoát / Exit", text="Có phiên bản mới. Vui lòng tải và cài đặt phiên bản mới để tiếp tục chơi.")
        for steps, message in ((taps(3),), "bấm ngẫu nhiên 3 lần."), ((dict(type="wait", seconds=5),), "hoàn tất kiểm thử."):
            with self.subTest(steps=steps):
                self.phone.screen = lambda: gate
                calls = []
                def update(session, package, note):
                    calls.append((package, self.phone.front))
                    self.phone.screen = lambda: screen("Chơi")
                with patch.object(d.play_install, "update", update), patch.object(d.play_install, "leave_listing"):
                    result = self.simulate(steps, auto_install=True)
                self.assertEqual((result["status"], result["message"]), ("pass", "Đã cập nhật từ CH Play, mở ứng dụng và " + message))
                self.assertEqual(calls, [(PKG, HOME)])  # the old game was closed first
        self.assertEqual(self.tapped(), ["tap 540 660"] * 3)

    def test_mandatory_update_that_play_cannot_give(self):
        gate = screen("Tải về / Download", "Thoát / Exit", text="Có phiên bản mới. Vui lòng tải và cài đặt phiên bản mới để tiếp tục chơi.")
        self.phone.screen = lambda: gate
        nothing = d.play_install.InstallUnavailable("CH Play chưa có bản mới cho tài khoản trên máy này.")
        for effect, words, times in ((nothing, "yêu cầu cập nhật. CH Play chưa có bản mới", 1), (None, "vẫn yêu cầu cập nhật", 1)):
            with patch.object(d.play_install, "update", side_effect=effect) as update, patch.object(d.play_install, "leave_listing"):
                result = self.simulate([taps(3)], auto_install=True)
            self.assertEqual((result["status"], update.call_count), ("fail", times))
            self.assertIn(words, result["message"])
            self.assertTrue(result["screenshot"])  # the prompt, not the page of CH Play
            self.assertIn("Tải về", Path(result["log"]).with_suffix(".xml").read_text(encoding="utf-8"))
        with patch.object(d.play_install, "update") as update:
            self.assertIn("Đã dừng kiểm thử", self.simulate([taps(3)])["message"])
        update.assert_not_called()  # automatic installs are off
        self.assertEqual(self.phone.taps, [])

    def test_text_check_accepts_combining_marks(self):
        self.phone.screen = lambda: screen("Ca\u0300i \u0111\u0103\u0323t")
        self.assertEqual(self.simulate([dict(type="assert", text="cài đặt")])["status"], "pass")

    def test_moving_game_passes_every_kind_of_step_except_text(self):
        self.phone.screen = lambda: None
        result = self.simulate([dict(type="wait", seconds=5), dict(type="tap", x=50, y=50)])
        self.assertEqual(result["status"], "pass", result)
        self.assertEqual(self.tapped(), ["tap 540 1200"])
        result = self.simulate([dict(type="assert", text="Chơi")])
        self.assertEqual(result["status"], "fail")
        self.assertIn("không đọc được chữ", result["message"])

    def test_fixed_tap_never_reaches_another_app(self):
        def switch():
            self.phone.push(CHROME, False)
            return screen("Mua", package="com.android.chrome")
        self.phone.screen = switch
        self.assertEqual(self.simulate([dict(type="tap", x=50, y=50)])["status"], "fail")
        self.assertEqual(self.phone.taps, [])

    def test_ad_at_the_start_is_left_before_a_fixed_tap(self):
        def app_open_ad(cmd):
            if cmd.startswith("am start"):
                self.phone.windows = [(HOME, False), (MAIN, True), (AD, True)]
                return "Status: ok"
        self.phone.on_command = app_open_ad
        self.assertEqual(self.simulate([dict(type="tap", x=50, y=50)])["status"], "pass")
        self.assertEqual([front for front, _ in self.phone.taps], [MAIN])
        # An ad that comes up between the last look and the tap.
        self.phone.taps.clear()
        self.phone.on_command = lambda _: None
        def read():
            if self.phone.front == MAIN:
                self.phone.push(AD)
            return screen("Chơi")
        self.phone.screen = read
        self.assertEqual(self.simulate([dict(type="tap", x=50, y=50)])["status"], "fail")
        self.assertEqual(self.phone.taps, [])

    def test_overlay_of_another_app_stops_a_fixed_tap(self):
        self.phone.screen = lambda: screen("Đóng", package="com.android.systemui")
        result = self.simulate([dict(type="tap", x=50, y=50)])
        self.assertIn("cửa sổ khác", result["message"])
        self.assertEqual(self.phone.taps, [])

    def test_permission_request_during_a_wait_does_not_fail_the_run(self):
        self.phone.on_command = lambda _: None
        def late(seconds=None):
            if seconds == 9:
                self.phone.push(GRANT)
            return self.wait(seconds)
        self.stop.wait = late
        self.assertEqual(self.simulate([dict(type="wait", seconds=9)])["status"], "pass")

    def test_store_and_packages(self):
        self.assertEqual(d.installed_packages(MACHINE), ["vn.test.alpha", "vn.test.gamma"])
        self.assertIn("Galaxy A53", d.open_store(MACHINE, PKG))
        self.assertTrue(any(f"market://details?id={PKG}" in c for c in self.phone.commands))
        self.assertFalse(any(c.startswith("settings") for c in self.phone.commands))
        self.phone.lock = "pin"
        with self.assertRaisesRegex(RuntimeError, "đang khóa"):
            d.open_store(MACHINE, PKG)
        self.assertTrue(d.installed_packages(MACHINE))
        self.phone.state = "unauthorized"
        for call in (lambda: d.open_store(MACHINE, PKG), lambda: d.installed_packages(MACHINE)):
            with self.assertRaisesRegex(RuntimeError, "Cho phép"):
                call()
        self.assertFalse(d._lock(SERIAL).locked())


class WebAppTests(DeviceTest):
    """An app that is a web page: Chrome shows it on the app's own task. Texts read from a web app on Android 12."""
    TAB = "com.android.chrome/org.chromium.chrome.browser.customtabs.TranslucentCustomTabActivity"

    def setUp(self):
        super().setUp()
        for name, value in REAL.items():
            p = patch.object(d.monkey, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.phone.opens = self.TAB
        self.owner = PKG
        self.site = ""
        self.labels = ["Guide", "Tools"]
        self.phone.screen = self.page
        self.show_task()

    def show_task(self, owner=PKG):
        self.phone.activities = (
            f"    topResumedActivity=ActivityRecord{{a1 u0 {self.TAB} t12}}\n"
            f"    * Hist  #0: ActivityRecord{{a1 u0 {self.TAB} t12}}\n"
            f"      rootOfTask=true task=Task{{b770891 #12 type=standard A=10060:{owner} U=0 visible=true sz=1}}")

    def page(self):
        def node(kind, box, inner="", rid="", text="", click="false"):
            return (f'<node class="{kind}" package="com.android.chrome" resource-id="{rid}" text="{text}" clickable="{click}" '
                    f'enabled="true" bounds="{box}">{inner}</node>')
        links = "".join(node("android.widget.Button", f"[60,{500 + 200 * i}][1020,{640 + 200 * i}]", text=label, click="true")
                        for i, label in enumerate(self.labels))
        bar = node("android.widget.EditText", "[100,90][900,200]", rid="com.android.chrome:id/url_bar", text=self.site) if self.site else ""
        close = node("android.widget.ImageButton", "[0,90][100,200]", rid="com.android.chrome:id/close_button", click="true")
        return ('<hierarchy rotation="0">' + node("android.widget.FrameLayout", "[0,0][1080,2400]", bar + close + node(
            "android.webkit.WebView", "[0,220][1080,2300]", links)) + "</hierarchy>").encode()

    def test_page_on_the_task_of_the_app_is_the_app(self):
        result = self.simulate([taps(6)])
        self.assertEqual((result["status"], result["message"]), ("pass", "Đã mở ứng dụng và bấm ngẫu nhiên 6 lần."))
        self.assertTrue(all(int(t.split()[2]) > 220 for t in self.tapped()), "never the browser's own buttons")
        self.assertTrue(result["screenshot"])

    def test_chrome_on_its_own_task_is_another_app(self):
        self.show_task("com.android.chrome")
        self.assertEqual(self.simulate([taps(3)])["status"], "fail")
        self.assertEqual(self.phone.taps, [])

    def test_link_to_another_site_is_left(self):
        def follow(_):
            self.site = "ads.example.com"
            self.labels = ["Đọc tiếp"]
        self.phone.on_tap = follow
        real = self.phone.input
        def back(event):
            if event == "keyevent KEYCODE_BACK" and self.site:
                self.site, self.labels = "", ["Guide", "Tools"]
                self.phone.inputs.append(event)
            else:
                real(event)
        with patch.object(self.phone, "input", back):
            result = self.simulate([taps(4)])
        self.assertEqual(result["status"], "pass", result)
        self.assertNotIn("Đọc tiếp", " ".join(self.progress))

    def test_page_opened_by_a_button_of_the_app_is_not_the_app(self):
        # A sign-in or a payment page lies on the app's own task too.
        self.phone.opens = MAIN
        self.phone.screen = lambda: self.page() if self.phone.front == self.TAB else screen("Mở trang", "Trang chủ")
        self.labels = ["Ngân hàng nội địa"]
        self.phone.on_tap = lambda _: self.phone.push(self.TAB, False)
        result = self.simulate([taps(6)])
        self.assertEqual(result["status"], "pass", result)
        self.assertEqual({front for front, _ in self.phone.taps}, {MAIN})

    def test_bars_of_the_browser_over_the_page_are_not_tapped(self):
        plain = self.page
        bar = ('<node class="android.widget.LinearLayout" package="com.android.chrome" enabled="true" bounds="[0,540][1080,620]">'
               '<node class="android.widget.Button" text="Lưu" package="com.android.chrome" clickable="true" enabled="true" '
               'bounds="[300,540][1080,620]"/></node></node></hierarchy>').encode()
        self.phone.screen = lambda: plain().replace(b"</node></hierarchy>", bar)
        self.assertEqual(self.simulate([taps(30)])["status"], "pass")
        spots = [tuple(map(int, t.split()[1:])) for t in self.tapped()]
        self.assertFalse([p for p in spots if p[0] >= 300 and 540 <= p[1] < 620])

    def test_site_that_is_down_is_not_a_pass(self):
        self.labels = ["ERR_CONNECTION_TIMED_OUT", "Tải lại"]
        result = self.simulate([taps(3)])
        self.assertEqual((result["status"], result["message"]), ("fail", d.PAGE_DOWN))
        self.assertEqual(self.phone.taps, [])

    def test_chrome_that_was_never_opened(self):
        self.phone.opens = "com.android.chrome/org.chromium.chrome.browser.firstrun.FirstRunActivity"
        result = self.simulate([taps(3)])
        self.assertEqual((result["status"], result["message"]), ("skip", d.CHROME_SETUP))
        self.assertEqual(self.phone.taps, [])

    def test_crash_of_the_browser_is_reported(self):
        self.phone.crashes = f"{self.phone.epoch + 20:.3f}  1234  1250 I am_crash: [123,0,com.android.chrome,550026820,java.lang.Error,x,A.java,1,0]"
        self.assertEqual(self.simulate([taps(2)])["message"], "Chrome • Ứng dụng gặp sự cố (crash).")


class RandomTapTests(DeviceTest):
    def notes(self, result):
        return [line[10:] for line in Path(result["log"]).read_text(encoding="utf-8-sig").splitlines()]

    def test_taps_are_counted_named_and_explained(self):
        long = "Một nhãn nút rất dài dùng để kiểm tra giới hạn"
        self.phone.screen = lambda: screen("Bắt đầu", long)
        with patch.object(d.random, "randrange", return_value=48213):
            result = self.simulate([taps(3), taps(2)])
        self.assertEqual((result["status"], result["message"]), ("pass", "Đã mở ứng dụng và bấm ngẫu nhiên 5 lần."))
        notes = self.notes(result)
        self.assertEqual(notes.count("Mã ngẫu nhiên 48213"), 1)
        self.assertIn("Bước 1/2 • Bấm ngẫu nhiên 3 lần", notes)
        self.assertIn("Bấm 1/3 • “Bắt đầu”", notes)
        self.assertIn(f"Bấm 2/3 • “{long[:40]}”", notes)
        # Later taps prefer what was not pressed yet, also across two steps.
        self.assertEqual(self.tapped(), ["tap 540 660", "tap 540 860"] * 2 + ["tap 540 660"])

    def test_real_chooser(self):
        with patch.object(d.monkey, "choose", self.real_choose):
            self.phone.screen = lambda: screen("Chơi ngay", "Mua gói 49.000đ", "Xóa tài khoản", "Hướng dẫn")
            result = self.simulate([taps(8)])
        self.assertEqual(result["status"], "pass", result)
        pressed = {n.split(" • ")[1] for n in self.notes(result) if re.match(r"Bấm \d+/8", n)}
        self.assertLessEqual(pressed, {"“Chơi ngay”", "“Hướng dẫn”"})

    real_choose = staticmethod(monkey.choose)

    def test_other_apps_get_back_only(self):
        def leave(_):
            self.phone.push(CHROME if len(self.phone.taps) % 2 else GRANT, False)
        self.phone.on_tap = leave
        result = self.simulate([taps(4)])
        self.assertEqual(result["message"], "Đã mở ứng dụng và bấm ngẫu nhiên 4 lần.")
        self.assertEqual({front for front, _ in self.phone.taps}, {MAIN})
        self.assertEqual(sum(c.startswith("am start") for c in self.phone.commands), 1)

    def test_app_that_was_left_is_opened_again(self):
        self.phone.on_tap = lambda _: self.phone.windows.pop()
        result = self.simulate([taps(3)])
        self.assertEqual(result["status"], "pass")
        self.assertEqual(len(self.phone.taps), 3)
        self.assertEqual(sum(c.startswith("am start") for c in self.phone.commands), 4)

    def test_phone_locked_during_the_taps_is_not_a_fault_of_the_app(self):
        def lock(_):
            self.phone.push("NotificationShade", False)
            self.phone.lock = "pin"
        self.phone.on_tap = lock
        result = self.simulate([taps(5)])
        self.assertEqual(result["status"], "skip")
        self.assertIn("bị khóa giữa chừng", result["message"])
        self.assertEqual(len(self.phone.taps), 1)

    def test_app_that_cannot_be_reached_again(self):
        def lose(_):
            self.phone.windows = [(HOME, False)]
            self.phone.opens = None
        self.phone.on_tap = lose
        started = self.phone.now
        result = self.simulate([taps(10)])
        self.assertEqual((result["status"], result["message"]), ("fail", "Không quay lại được ứng dụng sau khi bấm."))
        self.assertEqual(len(self.phone.taps), 1)
        self.assertLess(self.phone.now - started, 90)

    def test_crash_and_anr_end_the_run_at_once(self):
        for event, message in ((f"am_crash: [901,0,{PKG},0,java.lang.Error,x,A.java,1,0]", "crash"),
                               (f"am_anr: [0,901,{PKG},0,Input dispatching timed out]", "ANR")):
            with self.subTest(event=event[:9]):
                self.phone.taps.clear()
                def crash(_):
                    self.phone.crashes = f"{self.phone.since_start():.3f}  1000  2452 I {event}"
                    self.phone.windows = [(HOME, False)] if message == "crash" else [(HOME, False), (f"Application Not Responding: {PKG}", True)]
                    self.reopened = sum(c.startswith("am start") for c in self.phone.commands)
                self.phone.on_tap = crash
                result = self.simulate([taps(10)])
                self.assertEqual(result["status"], "fail")
                self.assertIn(message, result["message"])
                self.assertEqual(len(self.phone.taps), 1)
                self.assertEqual(sum(c.startswith("am start") for c in self.phone.commands), self.reopened)
                self.phone.crashes = ""

    def test_full_screen_ad_is_never_tapped(self):
        def show_ad(_):
            if len(self.phone.taps) == 1:
                self.phone.push(AD)
        self.phone.on_tap = show_ad
        result = self.simulate([taps(3)])
        self.assertEqual(result["status"], "pass", result)
        self.assertEqual([front for front, _ in self.phone.taps], [MAIN] * 3)
        self.assertIn("Quảng cáo toàn màn hình • chờ đóng, không bấm", self.notes(result))

    def test_ad_that_ignores_back_is_replaced_by_the_app(self):
        self.phone.keeps_open = {AD}
        self.phone.on_tap = lambda _: self.phone.push(AD) if len(self.phone.taps) == 1 else None
        started = self.phone.now
        result = self.simulate([taps(3)])
        self.assertEqual(result["status"], "pass", result)
        self.assertEqual([front for front, _ in self.phone.taps], [MAIN] * 3)
        self.assertTrue(any("--activity-clear-top" in c for c in self.phone.commands))
        self.assertLess(self.phone.now - started, 110)

    def test_ad_after_the_last_tap_is_not_the_final_screen(self):
        self.phone.on_tap = lambda _: self.phone.push(AD)
        self.assertEqual(self.simulate([taps(1)])["status"], "pass")
        shot = max(i for i, c in enumerate(self.phone.commands) if c.startswith("screencap"))
        backs = max(i for i, c in enumerate(self.phone.commands) if "KEYCODE_BACK" in c)
        self.assertLess(backs, shot)

    def test_ad_that_opens_while_the_screen_is_read(self):
        def read():
            if len(self.phone.taps) == 1 and self.phone.front == MAIN and not self.phone.crashes:
                self.phone.crashes = " "
                self.phone.push(AD)
            return screen("Chơi")
        self.phone.screen = read
        self.assertEqual(self.simulate([taps(3)])["status"], "pass")
        self.assertEqual([front for front, _ in self.phone.taps], [MAIN] * 3)

    def test_keyboard_is_closed_before_the_next_tap(self):
        open_when_tapped = []
        def tap(_):
            open_when_tapped.append(self.phone.keyboard)
            self.phone.keyboard = len(self.phone.taps) == 1
        self.phone.on_tap = tap
        self.assertEqual(self.simulate([taps(2)])["status"], "pass")
        self.assertEqual(open_when_tapped, [False, False])
        self.assertEqual(self.phone.inputs.count("keyevent KEYCODE_BACK"), 1)

    def test_screen_without_a_safe_button_is_left_with_back(self):
        self.phone.screen = lambda: screen()
        started = self.phone.now
        result = self.simulate([taps(5)])
        self.assertEqual((result["status"], result["message"]), ("skip", d.NO_BUTTON))
        self.assertFalse(any("không đọc được" in line for line in self.notes(result)))
        self.assertEqual(self.phone.taps, [])
        self.assertLess(self.phone.now - started, 5 * 8 + 60 + 60)

    def test_system_overlay_is_not_a_canvas(self):
        self.phone.opens = GODOT
        shown = iter([screen("Đóng", package="com.android.systemui")] * 2)
        self.phone.screen = lambda: next(shown, screen("Chơi"))
        seen_by_monkey = []
        def anywhere(tree, *_):
            seen_by_monkey.append(d._shows(tree, PKG))
            return monkey.Target(540, 660, "", "point", "point")
        with patch.object(d.monkey, "choose", anywhere):
            self.assertEqual(self.simulate([taps(1)])["status"], "pass")
        self.assertEqual(seen_by_monkey, [True])
        self.assertEqual(self.tapped(), ["tap 540 660"])

    def test_slow_phone_does_not_run_forever(self):
        def slow():
            self.phone.advance(14)
            return screen("Chơi")
        self.phone.screen = slow
        started = self.phone.now
        result = self.simulate([taps(20)])
        self.assertEqual(result["status"], "pass")
        self.assertRegex(result["message"], r"^Đã mở ứng dụng và bấm ngẫu nhiên 1\d/20 lần\.$")
        self.assertLess(self.phone.now - started, 20 * 8 + 60 + 60)

    def test_moving_game_is_tapped_without_waiting_for_each_read(self):
        self.phone.screen = lambda: None
        for name in ("com.godot.game.GodotAppLauncher", "com.godot.game.GodotApp", "com.unity3d.player.UnityPlayerActivity",
                     "com.unity3d.player.UnityPlayerGameActivity", f"{PKG}.MyUnityPlayerActivity", "org.cocos2dx.lib.Cocos2dxActivity",
                     "org.cocos2dx.cpp.AppActivity", "org.cocos2dx.javascript.AppActivity", "com.cocos.game.AppActivity",
                     "com.epicgames.unreal.GameActivity", "android.app.NativeActivity", "com.dynamo.android.DefoldActivity"):
            with self.subTest(name=name):
                self.phone.commands.clear()
                self.phone.opens = f"{PKG}/{name}"
                started = self.phone.now
                result = self.simulate([taps(15)])
                self.assertEqual(result["message"], "Đã mở ứng dụng và bấm ngẫu nhiên 15 lần.")
                self.assertIn("Bấm 15/15 • điểm ngẫu nhiên", self.notes(result))
                self.assertLessEqual(sum(c.startswith("uiautomator") for c in self.phone.commands), 6)
                self.assertLess(self.phone.now - started, 15 * 8 + 60)

    def test_ordinary_app_that_never_stands_still_is_not_tapped_blindly(self):
        # A ticker, a countdown or a video next to an ad: any point could be that ad.
        def broken(cmd):
            if cmd.startswith(("uiautomator", "rm -f")):
                return "ERROR: null root node returned by UiTestAutomationBridge."
        for title in (MAIN, f"{PKG}/{PKG}.GameActivity", f"{PKG}/{PKG}.AppActivity", f"{PKG}/vn.moss.NativeActivity"):
            for answer in (lambda _: None, broken):
                with self.subTest(title=title, answer=answer.__name__):
                    self.phone.commands.clear()
                    self.phone.opens, self.phone.screen, self.phone.on_command = title, lambda: None, answer
                    started = self.phone.now
                    result = self.simulate([taps(15), taps(15)])
                    self.assertEqual((result["status"], result["message"]), ("skip", d.NO_BUTTON))
                    self.assertEqual(self.phone.taps, [])
                    self.assertIn("Android không đọc được màn hình này • dừng bấm ngẫu nhiên", self.notes(result))
                    # Two screens of three reads, and one more try for the second step.
                    self.assertLess(self.phone.now - started, 150)

    def test_never_idle_app_does_not_hold_the_phone(self):
        self.phone.screen = lambda: None
        started = self.phone.now
        self.assertEqual(self.simulate([taps(100)])["status"], "skip")
        self.assertLess(self.phone.now - started, 100)
        # One start and one restart. The app stays in front after the second screen.
        self.assertEqual(sum(c.startswith("am start") for c in self.phone.commands), 2)

    def test_later_step_starts_again_once_something_is_readable(self):
        shown = iter([None] * 6 + [screen("Đóng", package="com.android.systemui")])
        self.phone.screen = lambda: next(shown, screen("Chơi"))
        result = self.simulate([taps(2), taps(2)])
        self.assertEqual(result["message"], "Đã mở ứng dụng và bấm ngẫu nhiên 2/4 lần.")
        self.assertEqual(self.tapped(), ["tap 540 660"] * 2)

    def test_unreadable_page_inside_a_readable_app_is_left(self):
        self.phone.on_tap = lambda _: self.phone.push(DETAIL)
        self.phone.screen = lambda: screen("Xem") if self.phone.front == MAIN else None
        result = self.simulate([taps(3)])
        self.assertEqual(result["status"], "pass", result)
        self.assertEqual(self.phone.taps, [(MAIN, "tap 540 660")] * 3)

    def test_page_that_becomes_readable_is_waited_for(self):
        shown = iter([None, None])
        self.phone.screen = lambda: next(shown, screen("Chơi"))
        result = self.simulate([taps(3)])
        self.assertEqual(result["message"], "Đã mở ứng dụng và bấm ngẫu nhiên 3 lần.")
        self.assertEqual(self.tapped(), ["tap 540 660"] * 3)
        self.assertNotIn("keyevent KEYCODE_BACK", self.phone.inputs)

    def test_nothing_is_pressed_on_a_window_that_opened_during_the_reads(self):
        def read():
            if self.phone.front == MAIN:
                self.phone.windows[-1] = (DETAIL, True)
                self.phone.advance(20)
                return screen()
            return screen("Chơi")
        self.phone.screen = read
        self.assertEqual(self.simulate([taps(1)])["status"], "pass")
        self.assertNotIn("keyevent KEYCODE_BACK", self.phone.inputs)

    def test_game_in_its_own_activity_is_known_after_one_readable_screen(self):
        shown = iter([CANVAS])
        self.phone.screen = lambda: next(shown, None)
        with patch.object(d.monkey, "choose", self.anywhere):
            result = self.simulate([taps(15)])
        self.assertEqual(result["message"], "Đã mở ứng dụng và bấm ngẫu nhiên 15 lần.")

    def test_canvas_of_one_window_says_nothing_about_another(self):
        # The last readable screen was the game. Its shop or an unknown ad activity is not.
        self.phone.screen = lambda: CANVAS if self.phone.front == MAIN else None
        self.phone.on_tap = lambda _: self.phone.push(DETAIL)
        with patch.object(d.monkey, "choose", self.anywhere):
            self.simulate([taps(3)])
        self.assertEqual([front for front, _ in self.phone.taps], [MAIN] * 3)

    def test_long_page_is_scrolled_until_something_new_can_be_pressed(self):
        # A form with inputs only: its button is below the fold.
        def page():
            swipes = sum(e.startswith("swipe") for e in self.phone.inputs)
            field = '<node text="" class="android.widget.EditText" package="%s" clickable="true" enabled="true" bounds="[40,%d][1040,%d]"/>'
            button = ('<node text="Tính toán" class="android.widget.Button" package="%s" clickable="true" enabled="true" '
                      'bounds="[40,1800][1040,1940]"/>' % PKG if swipes >= 2 else "")
            rows = "".join(field % (PKG, y, y + 120) for y in range(300 + swipes * 7, 1500, 200))
            return (f'<hierarchy rotation="0"><node class="android.widget.ScrollView" package="{PKG}" enabled="true" scrollable="true" '
                    f'bounds="[0,100][1080,2300]">{rows}{button}</node></hierarchy>').encode()
        self.phone.screen = page
        with patch.multiple(d.monkey, **REAL):
            result = self.simulate([taps(1)])
        self.assertEqual(result["status"], "pass", result)
        self.assertEqual([e.split()[0] for e in self.phone.inputs if e.startswith(("swipe", "tap"))], ["swipe", "swipe", "tap"])
        self.assertNotIn("keyevent KEYCODE_BACK", self.phone.inputs)

    def test_page_that_does_not_move_is_swiped_once(self):
        page = (f'<hierarchy rotation="0"><node class="android.widget.ScrollView" package="{PKG}" enabled="true" scrollable="true" '
                f'bounds="[0,100][1080,2300]"/></hierarchy>').encode()
        self.phone.screen = lambda: page
        self.phone.keeps_open = {MAIN}
        with patch.multiple(d.monkey, **REAL):
            result = self.simulate([taps(2)])
        self.assertEqual(result["message"], d.NO_BUTTON)
        self.assertEqual(sum(e.startswith("swipe") for e in self.phone.inputs), 1)

    def test_app_without_buttons_does_not_hold_the_phone_for_minutes(self):
        self.phone.screen = lambda: screen()
        started = self.phone.now
        result = self.simulate([taps(15)])
        self.assertEqual(result["message"], d.NO_BUTTON)
        self.assertIn("Không còn nút an toàn để bấm • dừng bấm ngẫu nhiên", self.notes(result))
        self.assertLess(self.phone.now - started, 60)

    def test_own_reader_is_used_and_replaced_when_it_fails(self):
        self.phone.reader = True
        self.assertEqual(self.simulate([taps(3)])["status"], "pass")
        self.assertFalse([c for c in self.phone.commands if c.startswith("uiautomator")])
        self.phone.commands.clear()
        good = self.phone.screen
        self.phone.screen = lambda: good() if self.phone.commands[-1].startswith("uiautomator") else None
        self.assertEqual(self.simulate([taps(6)])["status"], "pass")
        self.assertEqual(self.phone.commands.count("reader"), 3)
        self.assertEqual(FakeTalk.open, 0, "the connection is given back")

    def test_reader_gets_a_new_chance_with_every_app(self):
        self.phone.reader = True
        good = self.phone.screen
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            self.phone.screen = lambda: good() if self.phone.commands[-1].startswith("uiautomator") else None
            self.assertEqual(self.simulate([taps(6)])["status"], "pass")
            self.phone.screen = good
            self.phone.commands.clear()
            self.assertEqual(self.simulate([taps(2)])["status"], "pass")
        self.assertFalse([c for c in self.phone.commands if c.startswith("uiautomator")])

    def test_empty_list_does_not_end_the_taps(self):
        empty = (f'<hierarchy rotation="0"><node class="androidx.recyclerview.widget.RecyclerView" package="{PKG}" enabled="true" '
                 f'scrollable="true" bounds="[0,100][1080,2300]"/></hierarchy>').encode()
        page = screen("Danh sách", "Thêm")
        self.phone.screen = lambda: empty if self.phone.front == DETAIL else page
        self.phone.on_tap = lambda _: self.phone.front == MAIN and self.phone.push(DETAIL, False)
        with patch.multiple(d.monkey, **REAL):
            self.assertEqual(self.simulate([taps(8)])["message"], "Đã mở ứng dụng và bấm ngẫu nhiên 8 lần.")

    def test_two_pictures_of_a_moving_screen_are_not_mixed_up(self):
        # Play parses the reply itself, and must get one tree.
        self.phone.reader = True
        self.phone.screen = lambda: (screen("Cũ"), screen("Chơi"))
        with d.keep_open(MACHINE, self.stop, self.progress.append):
            session = d._queue.session
            session.begin_app()
            raw = session.dump()
            self.assertEqual(raw.count(b"<hierarchy"), 1)
            self.assertIn("Chơi".encode(), raw)
            self.assertIn("Cũ".encode(), session.earlier)

    def test_reader_is_connected_before_the_app_opens_and_only_once(self):
        # Older web views stop telling their content when readers come and go.
        self.phone.reader = True
        opened = []
        talk = d.phone_adb.Talk
        with patch.object(d.phone_adb, "Talk", lambda *a: (opened.append(len(self.phone.commands)), talk(*a))[1]):
            self.assertEqual(self.simulate([taps(8)])["status"], "pass")
        self.assertEqual(len(opened), 1)
        self.assertLess(opened[0], next(i for i, c in enumerate(self.phone.commands) if c.startswith("am start")))
        self.assertEqual(FakeTalk.open, 0)

    def test_only_what_stands_still_on_a_moving_screen_is_tapped(self):
        self.phone.reader = True
        def moving():
            at = lambda y: screen("Đọc").replace(b"</node></hierarchy>UI hierchary dumped to: /dev/tty\n", (
                f'<node text="Xem" class="android.widget.Button" package="{PKG}" clickable="true" enabled="true" '
                f'bounds="[100,{y}][980,{y + 160}]"/></node></hierarchy>').encode())
            return at(1620), at(1500)
        self.phone.screen = moving
        with patch.multiple(d.monkey, **REAL):
            result = self.simulate([taps(6)])
        self.assertEqual(result["status"], "pass", result)
        self.assertNotIn("Xem", " ".join(self.progress))

    def test_dialog_over_a_moving_game_is_read_first(self):
        # A dialog has the title of its activity, here the engine, but it is another window.
        self.phone.opens, self.phone.screen = GODOT, lambda: None
        def offer(_):
            if len(self.phone.taps) == 3:
                self.phone.token = "77aa01b"
                self.phone.screen = lambda: screen("Mua 49.000 ₫", "Để sau")
        self.phone.on_tap = offer
        with patch.multiple(d.monkey, **REAL):
            result = self.simulate([taps(8)])
        labels = [line.split("• ")[-1] for line in self.notes(result) if "Bấm " in line and "/8" in line]
        self.assertEqual(labels[:3], ["điểm ngẫu nhiên"] * 3)
        self.assertEqual(set(labels[3:]), {"“Để sau”"})

    def test_place_of_an_ad_is_remembered_while_the_game_cannot_be_read(self):
        game = (b'<hierarchy rotation="0"><node class="android.view.SurfaceView" package="%s" bounds="[0,0][1080,2400]"/>'
                b'<node class="com.google.android.gms.ads.AdView" package="%s" bounds="[100,800][980,1500]"/></hierarchy>'
                % (PKG.encode(), PKG.encode()))
        self.phone.opens = GODOT
        shown = iter([game])
        self.phone.screen = lambda: next(shown, None)
        with patch.multiple(d.monkey, **REAL):
            self.assertEqual(self.simulate([taps(40)])["status"], "pass")
        spots = [tuple(map(int, line.split()[1:])) for line in self.tapped()]
        self.assertEqual(len(spots), 40)
        self.assertFalse([p for p in spots if 100 <= p[0] < 980 and 800 <= p[1] < 1500])

    def test_godot_view_without_a_size_is_played_and_never_left(self):
        # BACK closes such a game. It used to be pressed over and over until the run was skipped.
        game = ('<hierarchy rotation="0"><node class="android.widget.FrameLayout" package="{0}" bounds="[0,0][1080,2400]">'
                '<node class="android.view.View" package="{0}" content-desc="Godot Engine" bounds="[0,0][0,0]"/>'
                '<node class="android.widget.EditText" package="{0}" clickable="true" bounds="[0,0][1080,144]"/>'
                '</node></hierarchy>').format(PKG).encode()
        self.phone.opens, self.phone.screen = GODOT, lambda: game
        with patch.multiple(d.monkey, **REAL):
            result = self.simulate([taps(15)])
        self.assertEqual((result["status"], result["message"]), ("pass", "Đã mở ứng dụng và bấm ngẫu nhiên 15 lần."))
        self.assertEqual(len(self.tapped()), 15)
        self.assertFalse([line for line in self.notes(result) if "Đã rời" in line])

    def test_game_drawn_by_native_code_is_played(self):
        # Read from a Samsung SM-A205F: Android sees one empty frame, as it does for a page that is still loading.
        self.phone.opens = f"{PKG}/vn.moss.game.MyNativeActivity"
        native = "    View Hierarchy:\n            android.app.NativeActivity$NativeContentView{875396c V.ED..... ......ID 0,0-1507,720}"
        empty = view("android.view.View")
        asked = lambda: sum(c.startswith("dumpsys activity '") for c in self.phone.commands)
        for shown in (lambda: empty, lambda: None):
            with self.subTest(readable=shown() is not None), patch.multiple(d.monkey, **REAL):
                self.phone.commands.clear()
                self.phone.taps.clear()
                self.phone.screen, self.phone.view = shown, native
                result = self.simulate([taps(15)])
                self.assertEqual((result["status"], result["message"]), ("pass", "Đã mở ứng dụng và bấm ngẫu nhiên 15 lần."))
                self.assertEqual((len(self.tapped()), asked()), (15, 1))
        # The same empty frame without that view stays untouched.
        self.phone.taps.clear()
        self.phone.screen, self.phone.view = lambda: empty, "    View Hierarchy:"
        with patch.multiple(d.monkey, **REAL):
            result = self.simulate([taps(15)])
        self.assertEqual((result["status"], self.phone.taps), ("skip", []))

    def test_native_game_that_is_busy_at_first_is_asked_again(self):
        self.phone.opens = f"{PKG}/vn.moss.game.MyNativeActivity"
        ready = self.phone.now + 14
        def hang(cmd):  # Android gives up on a hanging app after a few seconds and prints no views
            if cmd.startswith("dumpsys activity '") and self.phone.now < ready:
                self.phone.advance(5)
                return ""
        self.phone.on_command = hang
        self.phone.view = "    View Hierarchy:\n   android.app.NativeActivity$NativeContentView{875396c V.ED.....}"
        self.phone.screen = lambda: view("android.view.View")
        with patch.multiple(d.monkey, **REAL):
            result = self.simulate([taps(15)])
        self.assertEqual((result["status"], len(self.tapped())), ("pass", 15), result)

    def test_dialog_and_web_page_over_a_native_game_are_not_blind(self):
        self.phone.opens = f"{PKG}/vn.moss.game.MyNativeActivity"
        self.phone.view = "    View Hierarchy:\n   android.app.NativeActivity$NativeContentView{875396c V.ED.....}"
        with patch.multiple(d.monkey, **REAL):
            self.phone.screen = lambda: screen("Mua 49.000 ₫", "Để sau")
            result = self.simulate([taps(6)])
            self.assertEqual({line.split("• ")[-1] for line in self.notes(result) if "/6" in line}, {"“Để sau”"})
            self.phone.taps.clear()
            self.phone.screen = lambda: WEB_PAGE
            self.assertEqual((self.simulate([taps(6)])["status"], self.phone.taps), ("skip", []))
            # A dialog that Android cannot read has the title of the game but is another window.
            for unread in (lambda: None, lambda: view("android.widget.ImageView", "[200,700][880,1500]")):
                self.phone.taps.clear()
                self.phone.token, self.phone.screen = Phone().token, lambda: view("android.view.View")
                def offer(_):
                    if len(self.phone.taps) == 3:
                        self.phone.token, self.phone.screen = "aaaa111", unread
                self.phone.on_tap = offer
                self.simulate([taps(15)])
                self.assertEqual(len(self.phone.taps), 3)

    def loading(self, *texts):
        rows = "".join(f'<node text="{t}" class="android.widget.TextView" package="{PKG}" bounds="[90,{900 + 60 * i}][900,{950 + 60 * i}]"/>'
                       for i, t in enumerate(texts))
        return (f'<hierarchy rotation="0"><node class="android.webkit.WebView" package="{PKG}" bounds="[0,0][1080,2400]">'
                f'{rows}</node></hierarchy>').encode()

    def test_download_of_the_app_itself_is_waited_for(self):
        # The first start after an update: 2 GB of game data, a percentage and no button. BACK would close the game.
        begin = self.phone.now
        def show():
            share = int(self.phone.now - begin - 5) // 2
            return screen("Chơi") if share >= 100 else self.loading("Installing 6/66", f"{share}%", f"{20 * share} MB / 1998 MB")
        self.phone.screen = show
        result = self.simulate([taps(10)])
        self.assertEqual((result["status"], result["message"]), ("pass", "Đã mở ứng dụng và bấm ngẫu nhiên 10 lần."), result)
        notes = self.notes(result)
        self.assertIn(sum("đang tải dữ liệu" in line for line in notes), range(5, 9))  # every half minute
        self.assertFalse([line for line in notes if "Đã rời" in line])
        self.assertTrue(any(re.search(r"• [4-6]\d%$", line) for line in notes), notes)

    def test_download_that_stops_or_never_ends_has_a_limit(self):
        begin = self.phone.now
        for text, longest in ((lambda: "42%", 400), (lambda: f"{int(self.phone.now) % 99}%", 1300)):
            started = self.phone.now
            self.phone.screen = lambda: self.loading("Đang tải", text())
            result = self.simulate([taps(10)])
            self.assertEqual((result["status"], self.phone.taps), ("skip", []))
            self.assertLess(self.phone.now - started, longest)

    def test_a_percentage_on_an_ordinary_screen_is_not_a_download(self):
        shows = lambda raw: bool(d._progress(monkey.parse(raw), PKG))
        self.assertTrue(shows(self.loading("Đang tải 7 %")))
        self.assertFalse(shows(self.loading("Đang tải", "100%")))
        self.assertFalse(shows(self.loading("Đang tải")))
        self.assertFalse(shows(self.loading(*[f"Giảm {n}%" for n in range(10, 19)])))
        self.assertFalse(shows(screen("Mua", text="Giảm 50%")))

    def test_small_views_over_a_native_game_are_left_alone(self):
        self.phone.opens = f"{PKG}/vn.moss.game.MyNativeActivity"
        self.phone.view = "    View Hierarchy:\n   android.app.NativeActivity$NativeContentView{875396c V.ED.....}"
        image = f'<node class="android.widget.ImageView" package="{PKG}" bounds="[300,900][780,1400]"/>'
        self.phone.screen = lambda: screen(text="", extra=f'<node class="android.view.View" package="{PKG}" bounds="[0,0][1080,2400]"/>' + image)
        with patch.multiple(d.monkey, **REAL):
            self.assertEqual(self.simulate([taps(60)])["status"], "pass")
        spots = [tuple(map(int, line.split()[1:])) for line in self.tapped()]
        self.assertFalse([p for p in spots if 300 <= p[0] < 780 and 900 <= p[1] < 1400])

    def test_game_is_forgotten_after_an_ordinary_screen(self):
        shown = iter([CANVAS, screen("Cửa hàng")])
        self.phone.screen = lambda: next(shown, None)
        with patch.object(d.monkey, "choose", self.anywhere):
            self.simulate([taps(5)])
        self.assertEqual(self.tapped(), ["tap 500 900", "tap 540 660"])

    @staticmethod
    def anywhere(tree, package, size, rng, seen):
        """Like the real one, a point wherever no button is known."""
        return tree is not None and first_new_button(tree, package, size, rng, seen) or monkey.Target(500, 900, "", "point", "point")

    def test_empty_page_is_read_again_and_never_tapped_at_a_point(self):
        for real in (False, True):
            with self.subTest(real=real), patch.object(d.monkey, "choose", self.real_choose if real else self.anywhere):
                # Every page of a web app is empty in the first read, as on a vivo 1907.
                self.phone.taps.clear()
                self.phone.opens = MAIN
                fresh = [True]
                def read():
                    empty, fresh[0] = fresh[0], False
                    return WEB_PAGE if empty else screen("Tra cứu")
                self.phone.screen = read
                self.phone.on_tap = lambda _: fresh.__setitem__(0, True)
                result = self.simulate([taps(6)])
                self.assertEqual(result["message"], "Đã mở ứng dụng và bấm ngẫu nhiên 6 lần.")
                self.assertEqual({n for n in self.notes(result) if n.startswith("Bấm ")}, {f"Bấm {i}/6 • “Tra cứu”" for i in range(1, 7)})
                # A page that never shows its content, also on top of a game: a consent form.
                self.phone.taps.clear()
                self.phone.screen = lambda: WEB_PAGE
                for title in (MAIN, GODOT):
                    self.phone.opens = title
                    result = self.simulate([taps(6)])
                    self.assertEqual((result["status"], result["message"]), ("skip", d.NO_BUTTON))
                    self.assertEqual(self.phone.taps, [])

    def test_banner_does_not_stop_a_game(self):
        self.phone.opens = GODOT
        self.phone.screen = lambda: view("android.webkit.WebView", "[0,2200][1080,2350]")
        with patch.object(d.monkey, "choose", self.anywhere):
            self.assertEqual(self.simulate([taps(5)])["status"], "pass")
        self.assertEqual(self.tapped(), ["tap 500 900"] * 5)

    def test_reads_of_the_store_say_nothing_about_the_new_game(self):
        self.phone.packages.clear()
        self.phone.opens = GODOT
        def install(session, package, note):
            self.phone.screen = lambda: None
            for _ in range(6):
                session.dump()  # the progress in CH Play keeps moving
            self.phone.screen = lambda: screen("Để sau")
            self.phone.packages.add(package)
        with patch.object(d.play_install, "install", install), patch.object(d.play_install, "leave_listing"):
            result = self.simulate([taps(5)], auto_install=True)
        self.assertEqual(result["status"], "pass", result)
        self.assertEqual(self.tapped(), ["tap 540 660"] * 5)

    def test_unreadable_start_screen_does_not_blind_the_game_after_it(self):
        self.phone.opens = f"{PKG}/{PKG}.SplashActivity"
        self.phone.keeps_open = {self.phone.opens}
        reads = []
        def read():
            if self.phone.front == GODOT:
                return screen("Để sau")
            reads.append(1)
            if len(reads) == 3:
                self.phone.windows[-1] = (GODOT, True)
            return None
        self.phone.screen = read
        self.assertEqual(self.simulate([taps(3)])["status"], "pass")
        self.assertEqual(self.tapped(), ["tap 540 660"] * 3)

    def after_the_last_tap(self, count, event):
        """Let `event` happen at every moment between the last tap and the end of the run."""
        for tenths in range(100):
            self.phone = Phone()
            due, happened = [], []
            self.phone.on_tap = lambda _: due.append(self.phone.now + tenths / 10) if len(self.phone.taps) == count else None
            def later(cmd):
                if due and not happened and self.phone.now >= due[0]:
                    happened.append(cmd)
                    event()
            self.phone.on_command = later
            with patch.object(d.phone_adb, "run", self.phone.run):
                result = self.simulate([taps(count)], close=False)
            if not happened or happened[0].startswith("settings"):  # the phone is given back
                self.assertGreater(tenths, 15)
                return
            yield result
        self.fail("The run did not end.")

    def test_last_tap_that_leads_out_a_moment_later(self):
        for title in (CHROME, GRANT, "NotificationShade"):
            for result in self.after_the_last_tap(3, lambda: self.phone.push(title, False)):
                self.assertEqual(result["status"], "pass", result)
                self.assertTrue(result["screenshot"])
                self.assertEqual([front for front, _ in self.phone.taps], [MAIN] * 3)

    def test_crash_or_lock_after_the_last_tap_is_still_reported(self):
        def crash():
            self.phone.windows = [(HOME, False)]
            self.phone.crashes = f"{self.phone.since_start():.3f}  1000  2452 I am_crash: [901,0,{PKG},0,java.lang.Error,x,A.java,1,0]"
        def lock():
            self.phone.lock = "pin"
            self.phone.push("NotificationShade", False)
        for event, status, message in ((crash, "fail", "crash"), (lock, "skip", "bị khóa giữa chừng")):
            for result in self.after_the_last_tap(1, event):
                self.assertEqual(result["status"], status, result)
                self.assertIn(message, result["message"])

    def test_app_without_random_taps_is_not_opened_again(self):
        def leave(cmd):
            if cmd.startswith("screencap"):
                self.phone.push(CHROME, False)
        self.phone.on_command = leave
        self.assertEqual(self.simulate([dict(type="tap", x=50, y=50)])["status"], "fail")
        self.assertEqual(sum(c.startswith("am start") for c in self.phone.commands), 1)

    def test_app_that_ends_by_itself_is_reported(self):
        def end(_):
            if len(self.phone.taps) in (2, 5, 6):
                self.phone.windows, self.phone.ended = [(HOME, False)], True
        self.phone.on_tap = end
        result = self.simulate([taps(6)])
        self.assertEqual((result["status"], result["message"]),
                         ("pass", "Đã mở ứng dụng và bấm ngẫu nhiên 6 lần. Ứng dụng tự đóng 3 lần, xem nhật ký."))
        self.assertEqual(self.notes(result).count("Ứng dụng tự đóng • đang mở lại"), 3)

    def test_app_that_ends_on_back_or_stays_alive_is_not_reported(self):
        # BACK on the first screen ends many games. That is what BACK is for.
        shown = iter([screen()])
        self.phone.screen = lambda: next(shown, screen("Chơi"))
        ended = []
        def back(cmd):
            if "KEYCODE_BACK" in cmd and self.phone.front == MAIN:
                self.phone.ended = True
                ended.append(cmd)
        self.phone.on_command = back
        self.phone.on_tap = lambda _: self.phone.windows.pop() if len(self.phone.taps) == 2 else None
        result = self.simulate([taps(3)])
        self.assertEqual(len(ended), 1)
        self.assertEqual(sum(c.startswith("am start") for c in self.phone.commands), 3)
        self.assertEqual(result["message"], "Đã mở ứng dụng và bấm ngẫu nhiên 3 lần.")

    def test_target_outside_the_display_is_refused(self):
        self.phone.opens = GODOT
        with patch.object(d.monkey, "choose", return_value=monkey.Target(1080, 900, "", "x", "point")):
            result = self.simulate([taps(2)])
        self.assertEqual(self.phone.taps, [])
        self.assertEqual((result["status"], result["message"]), ("skip", d.NO_BUTTON))

    def test_cancel_stops_before_the_next_tap(self):
        self.phone.on_tap = lambda _: self.stop.set() if len(self.phone.taps) == 3 else None
        result = self.simulate([taps(50)])
        self.assertEqual((result["status"], result["screenshot"]), ("cancel", ""))
        self.assertEqual(len(self.phone.taps), 3)
        self.assertEqual((self.phone.stay_on, self.phone.front, self.phone.awake), ("0", HOME, False))

    def test_input_blocked_only_for_taps(self):
        def refuse(cmd):
            if cmd.startswith("input tap"):
                return DENIED_14
        self.phone.on_command = refuse
        result = self.simulate([taps(5)])
        self.assertEqual((result["status"], result["message"]), ("skip", d.BLOCKED))
        self.assertEqual(sum(c.startswith("input tap") for c in self.phone.commands), 1)


if __name__ == "__main__":
    unittest.main()
