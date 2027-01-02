# GD Assistant — Testing (Qt desktop on `main`)

## v0.8 preview · offline Windows verification

Run these from the repository root after installing the dependencies in BUILD.md. Close GD Assistant before the final command because the Windows instance lock applies to temporary profiles too.

```powershell
python -B run_desktop_checks.py
python -B -m PyInstaller --noconfirm GD_Assistant-v0.7.2-BETA.spec
python -B test_packaging.py
python -B test_packaged_setup.py
```

The GitHub Actions workflow uses the same steps on Windows after dependency installation. It runs on main pushes, pull requests and manual dispatch. The runner starts each script in a fresh process without provider keys or Tk imports. It excludes the opt-in Gemini live fixture and the source-only legacy Tk tests.

January 2 local run on Windows 11 passed all seven scripts. Configuration and profile compatibility passed 7 checks, meters 4, Chat reliability 45, tools 15, Skills 8 and Qt Chat UI 24. The Qt smoke suite also passed, including three Settings themes, setup, layout and existing startup checks. Both package checks passed against a separate candidate built with `--distpath build/v08-candidate --workpath build/v08-work`. The setup test cancels at the language page. It does not exercise live replies or model downloads.

For tray verification, hide Chat, restore it by clicking the icon and by using the localized menu, and exit from the tray. On a disposable Windows desktop, restart Explorer with Chat hidden and verify the icon returns once and restores Chat. The local native test sent TaskbarCreated only to the test process’s Qt tray window. A full shell restart remains manual.

## Historical packaging verification — 2026-12-26

Windows 11, Python 3.14.7, PyInstaller 6.22.3. The previous v0.5.1.3 executable failed the new archive check for missing tkinter, ttk and messagebox. The following commands passed on the rebuilt file. Copy the verified candidate to dist before the final check.

```powershell
$env:PYTHONIOENCODING = 'utf-8'
python -B -m PyInstaller --clean --noconfirm --distpath build/candidate GD_Assistant-v0.5.1.3-ALPHA.spec
python -B test_packaging.py build/candidate/GD_Assistant-v0.5.1.3-ALPHA.exe
Copy-Item build/candidate/GD_Assistant-v0.5.1.3-ALPHA.exe dist/ -Force
python -B test_packaging.py
```

Candidate and dist matched at 161,604,725 bytes, SHA-256 `22fe8ea29bc27c8136d7dc1ebb72c1fb9ed12a858880ddd80d06d55cc9de335b`. The archive check covers the Windows Tcl/Tk 9.0 build, Qt windows, provider, Whisper, exclusions and selected private filenames.

Live checks used temporary profiles, no inherited Tcl/Tk paths and the configured Gemini key passed by environment. They require network access and are separate from the archive test.

- Default launch and `--debug --codegui --workspace <sample>` each opened a GD Assistant v0.5.1.3-ALPHA window. The Code GUI run used an empty HF_HOME, downloaded a 145,216,508-byte model blob and logged Faster-Whisper model ready for base.en.
- `--terminal` returned the requested CHAT_OK_42 marker and exited successfully.
- `--code --workspace <sample>` with /explain ran list_files, read_file and read_file in separate rounds. The fixture was the two-file example from test_gemini_live.py. All tools succeeded, the response identified total and 6, and the completed read-only checkpoint had four signed parts. Both files remained byte-identical.
- Desktop automation could list the windows but was denied control. Verify interactive desktop sends, audio capture and startup on a clean Windows machine separately.

## P0 verification on 2026-12-26

Windows, Python 3.14.7, PySide6 6.11.2, google-genai 2.22.0, Tcl/Tk 9.0.4. Run the scripts as separate processes. The project uses plain Python scripts and unittest. The table records the final run against the working tree on `qt` at `21da35d`, with temporary data directories and disposable projects. All seven offline scripts passed, with 82 checks and zero skips. The last command sends a synthetic project to Gemini and uses API quota. It is opt-in.

| Command | Result | Coverage |
| --- | --- | --- |
| `python -B test_code_reliability.py` | 22 passed | Real SDK types with scripted responses, signed sequential and parallel rounds, fallback, resume, API errors, resolved approvals, damaged snapshots, CLI and terminal isolation, cancellation and read-only restrictions |
| `python -B test_code_mode.py` | 14 passed | Workspace, project detection, indexing, agent, terminal and settings |
| `python -B test_code_controller_smoke.py` | 1 passed | Controller operations, conversation persistence, permission callback, real subprocess and failure handling |
| `python -B test_config_smoke.py` | 5 passed | Strict schema and default values, JSON round trips, API key isolation and overrides |
| `python -B test_skills.py` | 8 passed | Skills, history and Chat mentions |
| `python -B test_qt_smoke.py` | 27 passed | 23 Qt widget/service checks including the file approval dialog, plus four Tk-dependent menu and startup checks |
| `python -B test_legacy_tk.py` | 5 passed | Legacy panel and skill widgets, split from the core suite |
| `python -B test_gemini_live.py --live` | Passed live | gemini-3.5-flash-lite used list_files, read_file and read_file in three rounds. All succeeded. The answer identified total and 6. The completed checkpoint contained four signed parts. |

Only sequential analysis ran against the API. Both follow-up live runs completed with the same three successful calls and four signed parts. The offline suite scripts model replies and approval decisions, using the real registry, files, subprocesses and checkpoints. It verifies per-file decisions, byte-for-byte undo with CRLF and no trailing newline, grouped parallel results, and cancellation during streaming, approval and command execution. Controller smoke checks also cover late output after a workspace switch and failed approval callbacks.

### Environment and reproduction

- Native Windows Qt passed. The offscreen plugin failed the chat bubble width ordering assertion. Keep the assertion and use `QT_QPA_PLATFORM=windows` for the full suite.
- The default Python process could import tkinter but failed to create a root because it could not find `init.tcl`. Both installed Tcl DLLs contain their matching libraries as ZIP resources. The final run used a temporary extraction and process-local variables only. The original launcher needed this workaround. The current Qt Chat controller runs without a Tk root. Verify clean-machine startup before release.
- To repeat that workaround for this Python installation in PowerShell, run the following in the same shell as the tests. It leaves the installation unchanged.

```powershell
$env:QT_QPA_PLATFORM = 'windows'
$runtime = Join-Path $env:TEMP ("gd-tcl-" + [guid]::NewGuid())
python -B -c "import pathlib,sys,zipfile; dlls=pathlib.Path(sys.base_prefix)/'DLLs'; [zipfile.ZipFile(dlls/name).extractall(sys.argv[1]) for name in ('tcl90.dll','tcl9tk90.dll')]" $runtime
$env:TCL_LIBRARY = Join-Path $runtime 'tcl_library'
$env:TK_LIBRARY = Join-Path $runtime 'tk_library'
```

- For a widget-only run, `python -B test_qt_smoke.py --qt-only` explicitly omits four integration checks. Run the full command for launch coverage. The separate legacy script reports Tk initialization failures as skips.
- In the initial pre-fix probe, the checkout answered the live request but left its JSON checkpoint at running. The historical HTTP missing-signature rejection did not recur. Offline comparisons reproduced dropped signed parts, changed order and incomplete response IDs. An early disposable harness also hit Windows file locking on temporary-directory cleanup. The new test avoids changing the process directory and exited cleanly.

## Earlier handover (historical results below)

## 1. Structure

There is **no pytest** installed on the dev machine and no `conftest.py`/CI harness in this repo. Tests are standalone scripts, each runnable directly and via `unittest` where they use `TestCase`. Each has an `if __name__ == "__main__"` runner (except the unittest-style ones which use `unittest.main()`).

| File | Covers | Style |
| --- | --- | --- |
| `test_skills.py` | SkillManager discovery/create/render, code-agent skill injection | unittest (8 cases) |
| `test_code_mode.py` | Workspace sandbox, CRUD, snapshots/undo, ignore+index, symlink escape guard, plus Tk CodeAgentPanel UiTests | unittest (19 cases) |
| `test_code_controller_smoke.py` | End-to-end `CodeModeController` with a fake provider (state, CRUD, diff accept/reject, commands, terminal, failure path, archived toggle) | script |
| `test_config_smoke.py` | `config.json` / `api.json` round-trip + isolation against a temp APPDATA | script |
| `test_qt_smoke.py` | Qt UI: opacity/maximize, native caption, toggle paint, wizard walk, orb/reduced-motion, skills manager, menu, launch wiring, chat+code startup | script (GUI; writes temp PNGs) |

## 2. Commands

From the repo root, run each suite directly:

```bash
python test_skills.py
python test_code_mode.py
python test_config_smoke.py
python test_code_controller_smoke.py
python test_qt_smoke.py
```

Notes:
- `test_qt_smoke.py` needs a Windows display/Qt context; it passes on this desktop session and writes screenshots under `%TEMP%`.
- `test_config_smoke.py` sandboxes `APPDATA` to a temp dir **before** importing `main`, so it does not touch real user data.
- `timeout` from Git Bash cannot resolve `python`; run `python <file>` directly (or use the full interpreter path).

## 3. Results — this handover (Python 3.14.7, PySide6 6.11.2)

| Suite | Result |
| --- | --- |
| `test_skills.py` | PASS — `Ran 8 tests ... OK` |
| `test_code_mode.py` | PASS — `Ran 19 tests ... OK` |
| `test_code_controller_smoke.py` | PASS — `CodeModeController smoke ok` |
| `test_qt_smoke.py` | PASS — all checks incl. "orb ... reduced motion", "Code Mode startup + attachments + Settings-first menu + session events", "service module exposes the menu + settings API" |
| `test_config_smoke.py` | **FAIL** — see §4 |

## 4. Known failure (pre-existing, environment/test drift — not from recent changes)

`test_config_smoke.py::test_api_key_round_trip_strips_and_isolates` aborts with `AssertionError: api key leaked into config` at line 54 (`set(main.load_app_config()) == CONFIG_KEYS`).

Root cause: the test's hardcoded `CONFIG_KEYS` (test_config_smoke.py:19-23) omits keys that `main.load_app_config()` (main.py:478-494) now seeds — `accent_color`, `voice_orb_enabled`, `window_opacity`, `maximize_opaque`. The equality assertion therefore fails. This is **test/code drift**, not a secret leak: `save_api_key` writes only `gemini_api_key` to a separate `api.json`, and no API key appears in `config.json`. It reproduces identically with the recent `main.py` reduced-motion change stashed, confirming it is unrelated to and predates those edits.

**Not fixed here** because this handover must not modify application code or tests merely to make them pass. Correct fix (when authorized): update `CONFIG_KEYS` in `test_config_smoke.py` to the current default set, or change the assertion to a `CONFIG_KEYS <= set(load_app_config())` subset check. The first test (`test_defaults_without_files`) shares the same assertion and would fail too; the suite aborts before reaching it because `__main__` runs alphabetically-sorted tests.

## 5. Missing coverage / gaps

- No automated test asserts the packaged `.exe` launches (build not run this handover).
- `test_code_mode.py` still exercises the legacy Tk `CodeAgentPanel` (`ui_tk/code_gui.py`), which is dead at runtime on `qt` — test signal partly targets superseded code. Retargeting those UiTests onto `CodeModeController`/`CodeWindow` is a worthwhile but separate task.
- Reduced-motion path is smoke-checked via `test_qt_smoke.py`'s "reduced motion" case, but `_system_reduced_motion()`'s OS-read behavior is not unit-tested (it depends on live OS animation settings).
- Provider-swap (non-Gemini) has no test, since only one provider exists.


## Local v0.7-BETA candidate | 2027-01-01

Built from the disposable integration rehearsal with Qt Chat improvements and exact local clock and stats shortcuts. No branch merge or release occurred.

Run each script separately with python -B. All 93 checks passed across test_chat_reliability.py (27), test_chat_tools.py (15), test_skills.py (8), test_config_smoke.py (5), test_qt_chat_ui.py (11) and test_qt_smoke.py (27). test_packaging.py passed against the one-file EXE. An isolated profile with a dummy key answered a terminal clock question. The offscreen desktop reached a Qt animation tick and Faster-Whisper readiness from cached weights.

Still to verify on a clean Windows profile: first download of speech weights, interactive desktop actions, installer and upgrade flows. The web installer needs a published asset and its matching hash. Code Mode remains WIP.

## Chat v0.7.1-BETA | 2027-01-01

Run each script separately with python -B. The six candidate suites (test_chat_reliability.py, test_chat_tools.py, test_skills.py, test_config_smoke.py, test_qt_chat_ui.py and test_qt_smoke.py) passed 94 checks including an end-to-end controller test for active Chat usage and model changes. test_chat_meters.py passed four more covering model capabilities, streamed and fallback usage, Settings persistence payloads and the model menu. A live Low effort request on gemini-3.5-flash-lite returned OK and a combined prompt and reply count of 2,391. Other effort choices were not all tested live. The installed google-genai 2.22.0 warns on XHIGH but serializes that value. Access to Argon and 2.5 Flash Lite was unavailable for the test account.

For a performance check, time AssistantSession.ask after startup. Six exact clock questions had a median of 0.04 ms locally and six system stats calls had a median of 101 ms. Two live Gemini clock tool exchanges took 3.78 and 4.58 seconds. These are single-machine samples, not a general speedup for model calls.

## Qt integration on main | 2027-01-01

The merged Python sources matched v0.7.1-BETA. All 140 offline checks passed using separate python -B processes. The seven Chat, configuration, Skills and Qt scripts above passed 98 checks. test_code_mode.py passed 14, test_code_reliability.py passed 22, test_code_controller_smoke.py passed one, and test_legacy_tk.py passed five without skips.

A live Chat request returned OK and usage metadata. test_gemini_live.py --live completed three read-only tool rounds on disposable files. The rebuilt portable EXE passed test_packaging.py, answered a terminal clock question with a dummy key and started Qt offscreen with cached Faster-Whisper. The installed versions satisfied all 12 requirements.

Physical microphone and wake-word input, multi-monitor interaction, first-time model downloads and installer upgrades were outside this automated run.
