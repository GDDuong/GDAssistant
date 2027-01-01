# -*- mode: python ; coding: utf-8 -*-
import os
from pathlib import Path
import sys
import zipfile
import _tkinter
from PyInstaller.utils.hooks import collect_all

# Tcl 9 on Windows may carry its scripts inside the DLLs. Expose those exact
# scripts before PyInstaller probes tkinter in an isolated interpreter.
if sys.platform == 'win32' and _tkinter.TCL_VERSION == _tkinter.TK_VERSION == '9.0':
    dlls = Path(_tkinter.__file__).parent
    libraries = (dlls / 'tcl90.dll', dlls / 'tcl9tk90.dll')
    if all(zipfile.is_zipfile(dll) for dll in libraries):
        runtime = Path(workpath) / 'tcltk'
        for dll, name in zip(libraries, ('tcl', 'tk')):
            with zipfile.ZipFile(dll) as archive:
                archive.extractall(runtime)
            os.environ[name.upper() + '_LIBRARY'] = str(runtime / (name + '_library'))

# One-folder build for the offline Inno Setup installer.
datas = []
binaries = []
hiddenimports = ['pyttsx3.drivers', 'pyttsx3.drivers.sapi5']
tmp_ret = collect_all('faster_whisper')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('sounddevice')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('edge_tts')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('ctranslate2')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('onnxruntime')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # lxml: bs4's optional builder (html.parser is what we use)
    # hf_xet: huggingface_hub's optional xet backend (falls back to plain HTTP)
    # PIL._avif: Pillow's optional AVIF plugin (init() skips it if absent)
    excludes=['lxml', 'hf_xet', 'PIL._avif'],
    noarchive=False,
    optimize=0,
)
if 'tkinter' not in {entry[0] for entry in a.pure} or not any(
        Path(entry[0]).stem == '_tkinter' for entry in a.binaries):
    raise SystemExit('Required tkinter runtime missing. Check Tcl/Tk discovery before building.')
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='GD_Assistant',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='GD_Assistant',
)
