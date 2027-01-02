# GD Assistant — Build & Environment (Qt desktop on `main`)

Verified on this machine; record is point-in-time — re-check versions after any dependency change.

## 1. Requirements

- **OS:** Windows only.
- **Python:** project developed/tested on **CPython 3.14.7** (`python --version`). `requirements.txt` lower bounds also allow 3.10+, but the codebase uses `tomllib` (3.11+) with a guarded fallback and 3.10-style typing; the maintained path is 3.14.
- **Qt:** **PySide6 6.11.2** installed (`requirements.txt` pins `PySide6>=6.8.0`). Rule: PySide6 (LGPL), never PyQt6, never QtWebEngine.

Dependencies (`requirements.txt`): `google-genai`, `pyautogui`, `pyperclip`, `requests`, `beautifulsoup4`, `ddgs`, `pillow`, `psutil`, `numpy`, `pyttsx3`, `sounddevice`, `keyboard`, `faster-whisper`, `edge-tts`, `PySide6`.

**No lockfile exists** (no `requirements.lock` / `poetry.lock` / `Pipfile.lock`). Exact reproduction relies on the `>=` lower bounds plus whatever PyPI serves — not byte-pinned. State this limitation when reproducing environments.

## 2. Install

The shipped/release flow builds against **global Python, no venv** (per the project's release ritual). A clean dev environment:

```powershell
python -m pip install -r requirements.txt
# optional, for building:
python -m pip install pyinstaller
```

The README still shows a `venv` quickstart (legacy guidance); that works for development but is not how the release `.exe` is produced.

## 3. Run (development)

```powershell
python main.py              # desktop app (controller + Qt UI thread)
python main.py --debug      # debug logging to launching console
python main.py --code       # Code Mode CLI
python main.py --code --gui # standalone Code Mode GUI
python main.py --terminal   # terminal chat
python main.py --voice      # voice-only terminal
python main.py --firstboot  # re-run setup wizard
```

Requires a Gemini API key (env `GEMINI_API_KEY` or the wizard-written `api.json`). No key is committed; never add one to the repo.

## 4. PyInstaller — active specification

- **Active spec for the current version:** `GD_Assistant-v0.7.2-BETA.spec` (matches `APP_VERSION = "v0.7.2-BETA"` in `main.py`).
- Retrieve older specs and installer scripts from the corresponding release in Git history.

The active spec:
- `collect_all` for `faster_whisper`, `sounddevice`, `edge_tts`, `ctranslate2`, `onnxruntime`.
- `hiddenimports = ['pyttsx3.drivers', 'pyttsx3.drivers.sapi5']`.
- Excludes Tcl/Tk, pystray, lxml, hf_xet and PIL._avif.
- One-file windowed build (`console=False`, `upx=True`), output `dist/GD_Assistant-v0.7.2-BETA.exe`.

Build command (release flow):

```powershell
$env:PYTHONIOENCODING = 'utf-8'
python -B -m PyInstaller --clean --noconfirm GD_Assistant-v0.7.2-BETA.spec
python -B test_packaging.py
```

## 5. Qt packaging validation

The desktop uses the Qt service for setup, the tray, Chat permissions and Settings. If Qt cannot start, terminal setup can prompt for a key and model interactively. The legacy source widgets remain available for historical tests. The theme and Markdown helpers in `ui_tk` do not import Tk.

Run `python -B run_desktop_checks.py` to test with Tk imports disabled. After building, run `python -B test_packaging.py` and, with GD Assistant closed, `python -B test_packaged_setup.py`. The second check opens and cancels the first-run wizard in a temporary profile. Neither check needs a Gemini key or model download.

- `hf_xet` is an optional fast-transport backend for `huggingface_hub` (pulled via `faster-whisper`). The packaged first-run download succeeded with this backend excluded.

## 6. Release build considerations

- Do **not** overwrite existing `dist/` artifacts casually; `dist/` is gitignored.
- On this machine `gh` CLI is not installed, so GitHub Release objects are created on the web; pushing a tag is the best available from here.
- Qt-branch releases are historically built in a **temporary `git worktree`** to avoid checking out `qt` over in-progress `main`-tree work; the built `exe` is copied back and the worktree removed. Follow that flow for an actual release.
- Version bumps, CHANGELOG, spec filename changes are release-ritual steps **out of scope here** and must not be done without explicit instruction (`APP_VERSION` is unchanged in this handover).
