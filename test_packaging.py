"""Inspect the one-file Windows build without launching it or loading credentials."""
from pathlib import Path
import sys

from PyInstaller.archive.readers import CArchiveReader


def check(exe):
    archive = CArchiveReader(str(exe))
    modules = archive.open_embedded_archive("PYZ.pyz").toc
    files = {name.replace("\\", "/") for name in archive.toc}
    required = {"tkinter", "tkinter.ttk", "tkinter.messagebox", "ui_tk.mdrender",
                "gd_core.chat_models", "ui_qt.chat_window", "ui_qt.greetings", "ui_qt.help_window", "ui_qt.code_window", "gd_core.providers", "faster_whisper"}
    assert not required.difference(modules), required.difference(modules)
    for name in ("LICENSE", "_tkinter.pyd", "pyi_rth__tkinter", "tcl90.dll", "tcl9tk90.dll",
                 "_tcl_data/init.tcl", "_tk_data/tk.tcl"):
        assert name in files, name
    for module in ("hf_xet", "PIL._avif", "lxml"):
        assert not any(m == module or m.startswith(module + ".") for m in modules), module
        assert not any(f.replace("/", ".").startswith(module + ".") for f in files), module
    assert not any(Path(f).name.lower() in {"api.json", ".env", "memory.json", "model.bin"}
                   for f in files)
    print(f"Package checks passed: {exe.name}")


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dist/GD_Assistant-v0.7.2-BETA.exe"))
