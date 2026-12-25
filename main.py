"""Windows entry point for Moss QA. The hidden UI check uses a disposable store."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
import tempfile
import threading
import time

import version

TITLE = "Moss QA"
ROOT = Path(__file__).resolve().parent
LOG = logging.getLogger("mossqa")


def render_html() -> str:
    """Load packaged resources without depending on the working directory."""
    page = (ROOT / "index.html").read_text(encoding="utf-8-sig")
    for marker, tag, filename in (("<!--STYLE-->", "style", "style.css"),
                                  ("<!--SCRIPT-->", "script", "ui.js")):
        if marker not in page:
            raise ValueError(f"Thiếu {marker} trong index.html.")
        content = (ROOT / filename).read_text(encoding="utf-8-sig")
        page = page.replace(marker, f"<{tag}>{content}</{tag}>")
    return page.replace("<!--VERSION-->", version.full())


def _acquire_instance():
    # The real store must not be recovered while a different run is active.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    mutex = kernel.CreateMutexW(None, False, r"Local\MossQA.Desktop")
    err = ctypes.get_last_error()
    if not mutex:
        raise ctypes.WinError(err)
    if err != 183:  # ERROR_ALREADY_EXISTS
        return mutex
    kernel.CloseHandle(mutex)
    user = ctypes.windll.user32
    user.FindWindowW.restype = wintypes.HWND
    user.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    # A second click can arrive before WebView2 has created the first window.
    for _ in range(50):
        handle = user.FindWindowW(None, TITLE)
        if handle:
            hwnd = wintypes.HWND(handle)
            if user.IsIconic(hwnd):
                user.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
            if not user.SetForegroundWindow(hwnd):
                user.FlashWindow(hwnd, True)
            break
        time.sleep(0.1)
    return None


def _dimensions():
    user = ctypes.windll.user32
    user.SetProcessDPIAware()
    area = wintypes.RECT()
    if not user.SystemParametersInfoW(48, 0, ctypes.byref(area), 0):  # SPI_GETWORKAREA
        return 1190, 800, (910, 610)
    dpi = user.GetDpiForSystem() if hasattr(user, "GetDpiForSystem") else 96
    scale = (dpi or 96) / 96
    width = min(1190, int((area.right - area.left) / scale) - 16)
    height = min(800, int((area.bottom - area.top) / scale) - 16)
    return width, height, (min(910, width), min(610, height))


def _closing(window, engine):
    with engine.lock:
        if not engine.activity and not engine.live:
            engine.exit.set()
            return True

    def notify():
        try:
            window.evaluate_js("window.closeWarning()")
        except Exception:
            LOG.exception("Close warning could not be displayed")
            ctypes.windll.user32.MessageBoxW(
                None, "Hãy dừng hoặc chờ tác vụ hiện tại hoàn tất trước khi đóng.", TITLE, 0x30)

    # FormClosing runs on the UI thread. Synchronous JS here would deadlock.
    threading.Thread(target=notify, name="close-warning", daemon=True).start()
    return False


def _smoke(window, result):
    deadline = time.monotonic() + 35
    try:
        if not window.events.loaded.wait(15):
            raise TimeoutError("WebView2 chưa tải xong giao diện.")
        while time.monotonic() < deadline:
            info = window.evaluate_js("typeof window.smokeInfo === 'function' && window.smokeInfo()")
            if isinstance(info, dict):
                result.update({key: info.get(key) for key in ("ready", "scanned", "count")})
                if result["ready"] is True and info.get("error"):
                    raise RuntimeError(info["error"])
                # No phone has to be plugged in, only the first scan must have worked.
                if result["ready"] is True and result["scanned"] is True:
                    result["ok"] = True
                    return
            time.sleep(0.25)
        raise TimeoutError("Giao diện chưa quét xong điện thoại.")
    except Exception as exc:
        result.update(ok=False, error=str(exc)[:500])
    finally:
        window.destroy()


def _desktop(folder: Path, smoke=False) -> dict:
    import webview
    from engine import Bridge, Coordinator

    page = render_html()
    width, height, minimum = _dimensions()
    engine = Coordinator(folder, schedule=not smoke)
    result = {}
    try:
        window = webview.create_window(
            TITLE if not smoke else TITLE + " (self-test)",
            html=page, js_api=Bridge(engine), width=width, height=height,
            min_size=minimum, background_color="#f5f7f6", text_select=True,
            hidden=smoke, focus=not smoke)
        if window is None:
            raise RuntimeError("Không tạo được cửa sổ Moss QA.")
        window.events.closing += lambda: _closing(window, engine)

        def on_start():
            if webview.renderer != "edgechromium":
                result.update(ok=False, error="Cần cài Microsoft Edge WebView2 Runtime.")
                window.destroy()
            elif smoke:
                _smoke(window, result)

        webview.start(on_start, gui="edgechromium", private_mode=True)
        if smoke and not result:
            raise RuntimeError("Cửa sổ đã đóng trước khi kiểm tra xong.")
        if not smoke and result.get("error"):
            raise RuntimeError(result["error"])
        return result
    finally:
        with engine.lock:
            engine.exit.set()


def _self_test() -> int:
    report = Path(tempfile.gettempdir()) / "MossQA-ui-smoke.json"
    try:
        report.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(prefix="MossQA-test-") as folder:
            result = _desktop(Path(folder), smoke=True)
    except Exception as exc:
        result = dict(ok=False, error=f"{type(exc).__name__} {exc}"[:500])
    # Publish the complete record in a single rename for callers polling the file.
    with tempfile.NamedTemporaryFile("w", dir=report.parent, delete=False,
                                     encoding="utf-8", prefix="MossQA-") as stream:
        json.dump(result, stream, ensure_ascii=False)
    os.replace(stream.name, report)
    return 0 if result.get("ok") else 1


def main() -> int:
    if "--self-test" in sys.argv[1:]:
        return _self_test()
    mutex = None
    detail = ""
    try:
        mutex = _acquire_instance()
        if not mutex:
            return 0
        folder = Path(os.environ["LOCALAPPDATA"]) / "MossQA"
        folder.mkdir(parents=True, exist_ok=True)
        log = folder / "MossQA.log"
        handler = RotatingFileHandler(log, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        logging.basicConfig(handlers=[handler], level=logging.WARNING,
                            format="%(asctime)s %(name)s %(levelname)s %(message)s")
        detail = f"\n\nNhật ký lỗi\n{log}"
        _desktop(folder)
        return 0
    except Exception as exc:
        LOG.exception("Moss QA startup failed")
        ctypes.windll.user32.MessageBoxW(
            None, f"Không thể mở Moss QA.\n{str(exc)[:400]}{detail}", TITLE, 0x10)
        return 1
    finally:
        if mutex:
            ctypes.windll.kernel32.CloseHandle(wintypes.HANDLE(mutex))


if __name__ == "__main__":
    raise SystemExit(main())
