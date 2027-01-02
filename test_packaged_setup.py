"""Windows first-boot smoke test. Close only our disposable PyInstaller instance."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import psutil

from gd_core.translations import get_text


def check(exe):
    user = ctypes.windll.user32
    expected = get_text("wizard_lang_title", "en")
    with tempfile.TemporaryDirectory(prefix="gd_first_run_") as profile:
        env = dict(os.environ, APPDATA=profile, HF_HUB_OFFLINE="1")
        for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "TCL_LIBRARY", "TK_LIBRARY"):
            env.pop(key, None)
        proc = subprocess.Popen([str(exe.resolve()), "--firstboot"], cwd=profile, env=env)
        owner = psutil.Process(proc.pid)
        seen = set()
        try:
            deadline = time.monotonic() + 90
            while proc.poll() is None and time.monotonic() < deadline:
                pids = {proc.pid, *(p.pid for p in owner.children(recursive=True))}
                windows = []

                @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
                def collect(hwnd, _):
                    pid = wintypes.DWORD()
                    handle = wintypes.HWND(hwnd)
                    user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
                    if pid.value in pids and user.IsWindowVisible(handle):
                        title = ctypes.create_unicode_buffer(256)
                        user.GetWindowTextW(handle, title, len(title))
                        seen.add(title.value)
                        if title.value == expected:
                            windows.append(handle)
                    return True

                user.EnumWindows(collect, 0)
                if windows:
                    user.PostMessageW(windows[0], 0x0010, 0, 0)  # WM_CLOSE cancels setup.
                    assert proc.wait(timeout=20) == 2, "Unexpected setup cancellation exit"
                    assert not (Path(profile) / "GD Assistant" / "api.json").exists()
                    print("Packaged Qt setup opened and cancelled without credentials")
                    return
                time.sleep(0.25)
            raise AssertionError(f"Setup did not appear (exit {proc.poll()}, windows {seen})")
        finally:
            if proc.poll() is None:
                for child in owner.children(recursive=True):
                    try:
                        child.terminate()
                    except psutil.NoSuchProcess:
                        pass
                proc.terminate()
                proc.wait(timeout=10)


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dist/GD_Assistant-v0.7.2-BETA.exe"))
