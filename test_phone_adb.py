"""adb output samples from real phones. No adb server and no phone is used."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import phone_adb

DEVICES = """List of devices attached
R58M42ABCDE            device product:a53xnaxx model:SM_A536E device:a53x transport_id:3
8d5b3f1e               device usb:1-4 product:sweet_global model:Redmi_Note_10_Pro device:sweet transport_id:11
ZY22GQ7XYZ             unauthorized transport_id:4
0a1b2c3d4e5f           offline transport_id:9
emulator-5554          device product:sdk_gphone64_x86_64 model:sdk_gphone64_x86_64 device:emu64xa transport_id:1
127.0.0.1:16384        device product:mumu model:MuMu device:mumu transport_id:2
192.168.1.7:5555       device product:a53xnaxx model:SM_A536E device:a53x transport_id:5
adb-R58M42ABCDE-x1Y2z3._adb-tls-connect._tcp device product:a53xnaxx model:SM_A536E device:a53x transport_id:6
adb-8d5b3f1e-Ab3 (2)._adb-tls-connect._tcp offline transport_id:7
"""


def getprop(**values):
    names = {"brand": "ro.product.brand", "maker": "ro.product.manufacturer", "model": "ro.product.model",
             "release": "ro.build.version.release", "booted": "sys.boot_completed"}
    values = {"release": "13", "booted": "1", **values}
    lines = ["[dalvik.vm.heapsize]: [512m]", "[persist.sys.multi]: [first", "second]"]
    lines += [f"[{names.get(k, k)}]: [{v}]" for k, v in values.items()]
    return "\r\n".join(lines) + "\r\n"


SAMSUNG = getprop(brand="samsung", maker="samsung", model="SM-A536E", release="14")
REDMI = getprop(brand="Redmi", maker="Xiaomi", model="M2101K6G",
                **{"ro.product.marketname": "Redmi Note 10 Pro"})


class ScanTests(unittest.TestCase):
    def setUp(self):
        phone_adb._props.clear()
        self.listing = DEVICES
        self.props = {"R58M42ABCDE": SAMSUNG, "8d5b3f1e": REDMI}
        self.calls = []
        for name, value in (("start_server", lambda: None), ("run", self.run_adb)):
            p = patch.object(phone_adb, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.dict(os.environ)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("MOSSQA_TEST_SERIAL", None)

    def run_adb(self, *args, timeout=15, stop=None):
        self.calls.append(args)
        if args == ("devices", "-l"):
            return subprocess.CompletedProcess(args, 0, self.listing.replace("\n", "\r\n").encode(), b"")
        self.assertEqual((args[0], args[2:]), ("-s", ("shell", "getprop")))
        answer = self.props[args[1]]
        if isinstance(answer, Exception):
            raise answer
        return subprocess.CompletedProcess(args, 0 if answer else 1, answer.encode(), b"")

    def test_only_phones_on_a_cable_are_listed(self):
        rows = {r["serial"]: r for r in phone_adb.scan()}
        self.assertEqual(list(rows), ["R58M42ABCDE", "8d5b3f1e", "ZY22GQ7XYZ", "0a1b2c3d4e5f"])
        self.assertEqual(rows["R58M42ABCDE"], dict(
            serial="R58M42ABCDE", state="device", ready=True, brand="Samsung", model="SM-A536E",
            android="14", label="Samsung SM-A536E", error=""))
        self.assertEqual((rows["8d5b3f1e"]["label"], rows["8d5b3f1e"]["brand"]), ("Redmi Note 10 Pro", "Redmi"))
        locked = rows["ZY22GQ7XYZ"]
        self.assertEqual((locked["state"], locked["ready"], locked["label"]), ("unauthorized", False, ""))
        self.assertIn("Cho phép gỡ lỗi USB", locked["error"])
        self.assertIn("Rút cáp", rows["0a1b2c3d4e5f"]["error"])

    def test_properties_are_read_once_per_connection(self):
        phone_adb.scan()
        phone_adb.scan()
        self.assertEqual(sum("getprop" in c for c in self.calls), 2)
        self.listing = DEVICES.replace("transport_id:3\n", "transport_id:12\n")
        phone_adb.scan()
        self.assertEqual(sum("getprop" in c for c in self.calls), 3)

    def test_unplugged_phone_disappears(self):
        phone_adb.scan()
        self.listing = "List of devices attached\n\n"
        self.assertEqual(phone_adb.scan(), [])
        self.assertEqual(phone_adb.state("R58M42ABCDE"), "")
        self.assertEqual(phone_adb.problem(""), phone_adb.LOST)

    def test_booting_phone_is_not_ready_and_is_read_again(self):
        self.listing = DEVICES.splitlines()[1]
        self.props["R58M42ABCDE"] = SAMSUNG.replace("[sys.boot_completed]: [1]", "[sys.boot_completed]: []")
        row = phone_adb.scan()[0]
        self.assertEqual((row["state"], row["ready"], row["model"]), ("device", False, "SM-A536E"))
        self.assertIn("khởi động", row["error"])
        self.props["R58M42ABCDE"] = SAMSUNG
        self.assertTrue(phone_adb.scan()[0]["ready"])

    def test_phone_that_does_not_answer_yet_gets_no_identity(self):
        self.listing = DEVICES.splitlines()[1]
        for answer in ("", phone_adb.CommandTimeout("busy")):
            self.props["R58M42ABCDE"] = answer
            row = phone_adb.scan()[0]
            self.assertEqual((row["state"], row["ready"], row["label"]), ("connecting", False, ""))
            self.assertTrue(row["error"])

    def test_two_phones_with_one_serial_are_both_refused(self):
        line = "0123456789ABCDEF       device product:x model:Y device:z transport_id:"
        self.listing = f"List of devices attached\n{line}1\n{line}2\n"
        rows = phone_adb.scan()
        self.assertEqual([(r["ready"], r["state"]) for r in rows], [(False, "duplicate")] * 2)
        self.assertTrue(all("trùng số serial" in r["error"] for r in rows))
        self.assertEqual(phone_adb.state("0123456789ABCDEF"), "duplicate")
        self.assertFalse(any("getprop" in c for c in self.calls))

    def test_unusual_states(self):
        self.listing = ("* daemon not running; starting now at tcp:5037\n* daemon started successfully\n"
                        "List of devices attached\n"
                        "(no serial number)     device transport_id:1\n"
                        "HT4A1            recovery product:p model:m device:d transport_id:2\n"
                        "HT4A2\tauthorizing transport_id:3\n"
                        "HT4A3            no permissions (user in plugdev group); see [http://developer.android.com] transport_id:4\n"
                        "HT4A4            device\n")
        self.props["HT4A4"] = SAMSUNG
        rows = {r["serial"]: r for r in phone_adb.scan()}
        self.assertEqual({s: r["ready"] for s, r in rows.items()},
                         {"(no serial number)": False, "HT4A1": False, "HT4A2": False, "HT4A3": False, "HT4A4": True})
        self.assertTrue(all(r["error"] for s, r in rows.items() if s != "HT4A4"))
        self.assertIn("khôi phục", rows["HT4A1"]["error"])

    def test_stand_in_serial_for_rehearsal(self):
        self.props["127.0.0.1:16384"] = getprop(brand="Xiaomi", model="2211133C")
        os.environ["MOSSQA_TEST_SERIAL"] = "127.0.0.1:16384"
        self.assertIn("127.0.0.1:16384", [r["serial"] for r in phone_adb.scan()])
        self.assertNotIn("emulator-5554", [r["serial"] for r in phone_adb.scan()])

    def test_names_of_many_brands(self):
        for props, label in [
            (dict(brand="google", model="Pixel 7a"), "Google Pixel 7a"),
            (dict(brand="OPPO", model="CPH2531", **{"ro.vendor.oplus.market.name": "OPPO Reno10 5G"}), "OPPO Reno10 5G"),
            (dict(brand="vivo", model="V2250", **{"ro.vivo.market.name": "vivo V29"}), "vivo V29"),
            (dict(brand="HUAWEI", model="LIO-L29", **{"ro.config.marketing_name": "HUAWEI Mate 30 Pro"}), "HUAWEI Mate 30 Pro"),
            (dict(brand="POCO", model="POCO F1"), "POCO F1"),
            (dict(brand="TECNO", model="TECNO KI5k", **{"ro.product.marketname": "unknown"}), "TECNO KI5k"),
            (dict(brand="Acme", model="X1", **{"ro.acme.product.marketing_name": "Acme One"}), "Acme One"),
            (dict(brand="Nokia", model="Nokia G21"), "Nokia G21"),
        ]:
            with self.subTest(label=label):
                self.assertEqual(phone_adb._describe(dict(phone_adb._PROP.findall(getprop(**props))))["label"], label)

    def test_failed_listing_is_an_error_not_an_empty_list(self):
        with patch.object(phone_adb, "run", return_value=subprocess.CompletedProcess((), 1, b"", b"error: protocol fault")):
            with self.assertRaisesRegex(RuntimeError, "danh sách máy"):
                phone_adb.scan()


class TransportTests(unittest.TestCase):
    def setUp(self):
        # A plain Python process stands in for adb.exe.
        p = patch.object(phone_adb, "adb_path", return_value=sys.executable)
        p.start()
        self.addCleanup(p.stop)

    def test_output_error_and_exit_code(self):
        proc = phone_adb.run("-c", "import sys; print('chào'.encode()); sys.stderr.write('bad'); sys.exit(3)", timeout=30)
        self.assertEqual((proc.returncode, proc.stderr), (3, b"bad"))
        self.assertIn(b"ch", proc.stdout)

    def talk(self, body):
        # `python -s FILE shell -T …` runs FILE: the serial takes the place of a script.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        script = Path(folder.name) / "phone.py"
        script.write_text("import sys, time\nout = sys.stdout.buffer\n" + body, encoding="utf-8")
        talk = phone_adb.Talk(str(script), "Screen")
        self.addCleanup(talk.close)
        return talk

    def test_talk_answers_again_and_again(self):
        talk = self.talk("for i, line in enumerate(sys.stdin):\n"
                         "    out.write(b'x' * 200_000 + b' %d\\r\\n#end\\r\\n' % i); out.flush()\n")
        for i in range(3):
            answer = talk.ask(20)
            self.assertTrue(answer.endswith(b"x %d\r\n#end\r\n" % i))
            self.assertEqual(answer.count(b"x"), 200_000)
        talk.close()
        self.assertEqual(talk.proc.returncode, 0, "it ends by itself when the input is closed")

    def test_talk_that_ends_hangs_or_is_stopped(self):
        with self.assertRaisesRegex(RuntimeError, "closed"):
            self.talk("print('error: device offline')\n").ask(20)
        hanging = "for line in sys.stdin:\n    time.sleep(30)\n"
        started = time.monotonic()
        with self.assertRaises(phone_adb.CommandTimeout):
            self.talk(hanging).ask(1)
        stop = threading.Event()
        stop.set()
        with self.assertRaises(phone_adb.Stopped):
            self.talk(hanging).ask(20, stop)
        self.assertLess(time.monotonic() - started, 12)

    def test_large_output_is_complete(self):
        proc = phone_adb.run("-c", "import sys; sys.stdout.buffer.write(b'x' * 3_000_000)", timeout=30)
        self.assertEqual(len(proc.stdout), 3_000_000)

    def test_stop_ends_a_slow_command_at_once(self):
        stop = threading.Event()
        timer = threading.Timer(.5, stop.set)
        timer.start()
        self.addCleanup(timer.cancel)
        started = time.monotonic()
        with self.assertRaises(phone_adb.Stopped):
            phone_adb.run("-c", "import time; time.sleep(30)", timeout=30, stop=stop)
        self.assertLess(time.monotonic() - started, 8)

    def test_timeout(self):
        with self.assertRaisesRegex(phone_adb.CommandTimeout, "không phản hồi"):
            phone_adb.run("-c", "import time; time.sleep(30)", timeout=.6)

    def test_server_never_keeps_the_folder_of_moss_qa_in_use(self):
        # A client can start the server too, and the server keeps the client's folder.
        proc = phone_adb.run("-c", "import os; print(os.getcwd())", timeout=30)
        self.assertTrue(os.path.samefile(proc.stdout.decode().strip(), Path(sys.executable).parent))
        with patch.object(phone_adb.socket, "create_connection", side_effect=ConnectionRefusedError), \
             patch.object(phone_adb.subprocess, "run") as run:
            phone_adb.start_server()
        self.assertTrue(os.path.samefile(run.call_args.kwargs["cwd"], Path(sys.executable).parent))

    def test_missing_program(self):
        with patch.object(phone_adb, "adb_path", return_value=r"C:\none\adb.exe"):
            with self.assertRaisesRegex(RuntimeError, "Không chạy được adb"):
                phone_adb.run("devices")


class ServerTests(unittest.TestCase):
    def test_running_server_is_shared_and_never_started_again(self):
        with patch.object(phone_adb.socket, "create_connection") as connect, patch.object(phone_adb.subprocess, "run") as run:
            phone_adb.start_server()
        connect.assert_called_once_with(("127.0.0.1", 5037), timeout=.5)
        run.assert_not_called()

    def test_server_start_never_gets_our_pipes(self):
        with patch.object(phone_adb.socket, "create_connection", side_effect=ConnectionRefusedError), \
             patch.object(phone_adb, "adb_path", return_value="adb.exe"), patch.object(phone_adb.subprocess, "run") as run:
            phone_adb.start_server()
        self.assertEqual(run.call_args.args[0], ["adb.exe", "start-server"])
        for stream in ("stdin", "stdout", "stderr"):
            self.assertEqual(run.call_args.kwargs[stream], subprocess.DEVNULL)

    def test_server_that_does_not_start(self):
        with patch.object(phone_adb.socket, "create_connection", side_effect=OSError), \
             patch.object(phone_adb, "adb_path", return_value="adb.exe"), \
             patch.object(phone_adb.subprocess, "run", side_effect=subprocess.TimeoutExpired("adb", 20)):
            with self.assertRaisesRegex(RuntimeError, "Không khởi động được adb"):
                phone_adb.start_server()

    def test_adb_is_found_in_order(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            def make(path):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"")
                return str(path)
            env = dict(LOCALAPPDATA=str(root / "local"), ANDROID_HOME=str(root / "sdk"),
                       ProgramFiles=str(root / "programs"), MOSSQA_ADB=str(root / "mine.exe"))
            with patch.dict(os.environ, env), patch.object(phone_adb.shutil, "which", return_value=None) as which:
                with self.assertRaisesRegex(RuntimeError, "Không tìm thấy adb"):
                    phone_adb.adb_path()
                mumu = make(root / "programs/Netease/MuMuPlayer/nx_main/adb.exe")
                self.assertEqual(phone_adb.adb_path(), mumu)
                which.return_value = make(root / "path/adb.exe")
                self.assertEqual(phone_adb.adb_path(), which.return_value)
                sdk = make(root / "sdk/platform-tools/adb.exe")
                self.assertEqual(phone_adb.adb_path(), sdk)
                studio = make(root / "local/Android/Sdk/platform-tools/adb.exe")
                self.assertEqual(phone_adb.adb_path(), studio)
                self.assertEqual(phone_adb.adb_path(), studio)
                self.assertEqual(phone_adb.adb_path() if make(root / "mine.exe") else "", str(root / "mine.exe"))
                # Started from another folder, a relative path would not be found.
                here = os.getcwd()
                try:
                    os.chdir(root)
                    os.environ["MOSSQA_ADB"] = "mine.exe"
                    self.assertTrue(os.path.isabs(phone_adb.adb_path()))
                    self.assertTrue(os.path.samefile(phone_adb.adb_path(), root / "mine.exe"))
                finally:
                    os.chdir(here)


if __name__ == "__main__":
    unittest.main()
