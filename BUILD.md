# GD Assistant — Build & Environment (Qt desktop on `main`)

Verified on this machine; record is point-in-time — re-check versions after any dependency change.

## 1. Requirements

- **OS:** Windows only.
- **Python:** project developed/tested on **CPython 3.14.7** (`python --version`). `requirements.txt` lower bounds also allow 3.10+, but the codebase uses `tomllib` (3.11+) with a guarded fallback and 3.10-style typing; the maintained path is 3.14.
- **Qt:** **PySide6 6.11.2** installed (`requirements.txt` pins `PySide6>=6.8.0`). Rule: PySide6 (LGPL), never PyQt6, never QtWebEngine.

Dependencies (`requirements.txt`): `google-genai`, `pyautogui`, `pillow`, `psutil`, `numpy`, `pyttsx3`, `sounddevice`, `pystray`, `keyboard`, `faster-whisper`, `edge-tts`, `PySide6`.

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
python main.py              # desktop app (Tk process + Qt UI thread)
python main.py --debug      # debug logging to launching console
python main.py --code       # Code Mode CLI
python main.py --code --gui # standalone Code Mode GUI
python main.py --terminal   # terminal chat
python main.py --voice      # voice-only terminal
python main.py --firstboot  # re-run setup wizard
```

Requires a Gemini API key (env `GEMINI_API_KEY` or the wizard-written `api.json`). No key is committed; never add one to the repo.

## 4. PyInstaller — active specification

- **Active spec for the current version:** `GD_Assistant-v0.7.1-BETA.spec` (matches `APP_VERSION = "v0.7.1-BETA"` in `main.py:61`).
- Older specs remain in the repo for past releases: `GD_Assistant-v0.5-BETA.spec`, `-v0.5.1-BETA`, `-v0.5.2-BETA`, `-v0.5.3-BETA`.

The active spec:
- `collect_all` for `faster_whisper`, `sounddevice`, `edge_tts`, `ctranslate2`, `onnxruntime`.
- `hiddenimports = ['pyttsx3.drivers', 'pyttsx3.drivers.sapi5']`.
- `excludes = ['lxml', 'hf_xet', 'PIL._avif']` — recently restored from the legacy `main` branch after a repo-wide grep confirmed none are imported by production code.
- One-file windowed build (`console=False`, `upx=True`), output `dist/GD_Assistant-v0.7.1-BETA.exe`.

Build command (release flow):

```powershell
$env:PYTHONIOENCODING = 'utf-8'
python -B -m PyInstaller --clean --noconfirm GD_Assistant-v0.7.1-BETA.spec
python -B test_packaging.py
```

`build_exe.ps1` exists in the working tree (untracked) as a convenience wrapper — it is intentionally **not** staged/committed per project rules (never stage `.qoder/`, `SESSION_STATUS.txt`, `build_exe.ps1`).

## 5. Tcl/Tk discovery and validation

Desktop Chat now runs without a Tk root. The packaging checks still require Tcl/Tk for the legacy CLI setup fallback and imported dependencies. Keep those checks until these paths have an independently tested replacement. On Windows Python with Tcl/Tk 9.0, the spec extracts the installed DLLs' embedded library ZIPs into PyInstaller's ignored work directory and sets process-local library paths before Analysis. The standard hook collects the scripts and sets paths inside the unpacked one-file application. No system environment changes are required. A missing tkinter module or native extension stops the build.

Select this spec explicitly. The local build_exe.ps1 helper sorts version numbers across release channels and can select a different spec. See TESTING.md for the candidate build, archive checks and live results. The executable downloads Whisper weights on first use. Keep binaries, credentials and build resources outside Git.

- `hf_xet` is an optional fast-transport backend for `huggingface_hub` (pulled via `faster-whisper`). The packaged first-run download succeeded with this backend excluded.

## 6. Release build considerations

- Do **not** overwrite existing `dist/` artifacts casually; `dist/` is gitignored.
- On this machine `gh` CLI is not installed, so GitHub Release objects are created on the web; pushing a tag is the best available from here.
- Qt-branch releases are historically built in a **temporary `git worktree`** to avoid checking out `qt` over in-progress `main`-tree work; the built `exe` is copied back and the worktree removed. Follow that flow for an actual release.
- Version bumps, CHANGELOG, spec filename changes are release-ritual steps **out of scope here** and must not be done without explicit instruction (`APP_VERSION` is unchanged in this handover).
