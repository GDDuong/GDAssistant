"""Inspect the one-file Windows build without launching it or loading credentials."""
from pathlib import Path
import sys

from PyInstaller.archive.readers import CArchiveReader


def check(exe):
    archive = CArchiveReader(str(exe))
    modules = archive.open_embedded_archive("PYZ.pyz").toc
    files = {name.replace("\\", "/") for name in archive.toc}
    required = {"ui_qt.tray", "ui_qt.dialog_style", "ui_qt.wizard", "ui_qt.message_actions",
                "gd_core.chat_models", "ui_qt.chat_window", "ui_qt.greetings", "ui_qt.help_window", "ui_qt.code_window", "gd_core.providers", "faster_whisper"}
    assert not required.difference(modules), required.difference(modules)
    assert "LICENSE" in files
    assert "PySide6/QtSvg.pyd" in files
    assert not any(f.lower().startswith(("_tcl_data/", "_tk_data/", "pyi_rth__tkinter")) or
                   Path(f).name.lower().startswith(("_tkinter.", "tcl9", "tcl8", "tk8")) for f in files)
    for module in ("tkinter", "_tkinter", "pystray", "hf_xet", "PIL._avif", "lxml"):
        assert not any(m == module or m.startswith(module + ".") for m in modules), module
        assert not any(f.replace("/", ".").startswith(module + ".") for f in files), module
    assert not any(Path(f).name.lower() in {"api.json", ".env", "memory.json", "model.bin"}
                   for f in files)
    print(f"Package checks passed: {exe.name}")


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dist/GD_Assistant-v0.7.2-BETA.exe"))
