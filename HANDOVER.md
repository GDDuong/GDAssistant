# GD Assistant — Development Handover (Qt desktop on `main`)

## January 2, 2027 · v0.8 preview

The active worktree is on main. The app version remains v0.7.2-BETA pending a release decision. Chat now has keyboard-accessible conversation actions, localized tool decisions, a Qt tray and shared dialog styles. The Windows package no longer includes Tcl/Tk. Keep the pure Python theme and Markdown helpers in ui_tk. Code Mode remains paused.

All seven desktop suites and both candidate package checks passed locally. See [Testing](TESTING.md) for commands and the remaining shell restart and hosted workflow checks. The candidate is under `build/v08-candidate`. The previous release executable in `dist` is unchanged.

## January 1, 2027

Qt is the default Windows desktop on `main`. The merge keeps the v0.7.1-BETA application unchanged, including the paused Code Mode GUI and CLI. Older notes below describe historical builds.

## Current priority — 2026-12-29

Focus on Chat Mode. The owner paused all Code Mode development on both branches. The GUI and CLI remain available with WIP warnings. Defer earlier Code Mode recommendations until the owner resumes work.

## Packaging recovery — 2026-12-26

P0 was pushed on qt as e708342. The standalone v0.5.1.3-ALPHA candidate passed archive inspection, normal desktop startup, Code GUI startup, first-run base.en download and initialization, and live Chat and read-only Code requests through the EXE's terminal modes. The verified file was copied to dist. No release was published. See TESTING.md for evidence and remaining manual checks. Earlier notes below describe the checkout before recovery.

## P0 checklist updated 2026-12-26

Current branch `qt`, HEAD `21da35d`, 13 commits ahead of origin/qt. The working tree already contained the v0.5.1.3-ALPHA spec rename, app and documentation edits, a partial Gemini fix and untracked handoff files. Preserve them. No staging, commit, push, release or version change was performed during this pass.

- [x] Preserve ordered Gemini parts including signed text, thought, call and signature-only parts. Use SDK JSON serialization and restore matching IDs for grouped tool responses. Checkpoint complete rounds only. No signatures are generated.
- [x] Verify live read-only analysis on a disposable project. Three tool rounds succeeded and four signed parts survived in the completed checkpoint. The exact historic API rejection did not recur on the original checkout. The original checkpoint stayed at running.
- [x] Exercise streaming, fallback, parallel calls and signed checkpoint replay offline. `/continue` preserves read-only and plan-only restrictions. Old checkpoints without permission flags resume read-only.
- [x] Check supervised single-file and multi-file decisions, exact previews, stale edits, undo, cancellation, command output and workspace boundaries. Supervised prompts show the diff in Details. Each proposed file has its own decision.
- [x] Rechecked the existing strict config assertions, separate legacy Tk suite and Gemini replay. All seven offline scripts passed with 82 checks and zero skips, including Chat and Code launch wiring with process-local Tcl libraries. See TESTING.md for commands.
- [x] Fixed and retested API error propagation, resolved path approvals, grouped undo with damaged backups, terminal isolation, CLI history on /cd and deferred approval errors. Cancellation during approval preserved file bytes and the signed checkpoint. The live two-file analysis passed before and after the provider change.
- [x] Restore Tk discovery, inspect the rebuilt archive and verify first-run Whisper initialization in a disposable profile.
- [ ] Repeat on a separate Windows machine without Python. Check desktop composer interaction and microphone capture.
- [ ] Manually inspect the native approval dialog and long diffs, cancel while a real API stream is waiting, and test live interruption and resume. Parallel and fallback API behavior still has only scripted coverage.
- [ ] Release publication remains out of scope.

## Original handover from 2026-12-13

The sections below describe the earlier snapshot. Use the checklist above for current results and version information.

Prepared 2026-12-13 for transfer to a new environment / coding agent. Documentation only — **no application code changed** in this task.

> **FIRST INSTRUCTION FOR THE RECEIVING AGENT: inspect the working tree before making any change.** Run `git status`, read the uncommitted diffs in `main.py` and `GD_Assistant-v0.5.1.2-ALPHA.spec`, and the docs below. There are deliberate uncommitted changes that must be preserved. Do not `reset`, `checkout --`, stash-and-forget, or overwrite them.

## 1. Current project state

- Branch: `qt`. HEAD: `21da35d` — "Remake Qt Code Mode with grouped projects and tool sidebar".
- Ahead of `origin/qt` by 13 commits; **nothing pushed** from this handover.
- Legacy `main` branch untouched (never checked out or modified here).
- App version: `APP_VERSION = "v0.5.1.2-ALPHA"` (`main.py:61`) — deliberately not bumped.
- Runtime verified here: Python **3.14.7**, PySide6 **6.11.2**.

## 2. Exact working-tree changes (uncommitted — preserve)

```
 M GD_Assistant-v0.5.1.2-ALPHA.spec   # Fix 1
 M main.py                            # Fix 2
?? .qoder/           (tool state — never stage)
?? SESSION_STATUS.txt (never stage)
?? build_exe.ps1      (never stage)
```
Nothing is staged. No merge/rebase in progress.

**Fix 1 — PyInstaller excludes restored** (`GD_Assistant-v0.5.1.2-ALPHA.spec:28`): `excludes=[]` → `excludes=['lxml', 'hf_xet', 'PIL._avif']`. Verified none are imported anywhere in the repo; matches the legacy `main` spec. Edit-only — **not build-verified** this handover.

**Fix 2 — reduced motion wired** (`main.py`): added `_system_reduced_motion()` (reads Windows `SPI_GETANIMATION` + `SPI_GETCLIENTAREAANIMATION` via `ctypes`, falls back to `False`) and changed `QtUiService()` → `QtUiService(reduced_motion=_system_reduced_motion())` at `main.py:592`. The flag already propagates through `ui_qt/service.py` to the orb, menus, `ChatWindow`, and `CodeWindow`, so the OS preference now actually drives the Qt UI. No config key or settings toggle added (none existed; a key with no setter is dead config).

## 3. Architecture

Full detail in **ARCHITECTURE.md** and **CODE_MODE.md**. Summary:
- **Tk owns the process; Qt runs on a daemon thread** bridged by `QtUiService`'s `_Bridge` signals (`ui_qt/service.py`).
- **UI-free engine** in `gd_core/` (never imports Tk/Qt); presentation in `ui_qt/`.
- **Provider abstraction**: `providers.GeminiProvider` normalizes to a `stream()` event protocol used by `CodeAgentSession`. **Code Mode is provider-neutral; Chat Mode is hard-wired to Gemini.**
- **Code Mode is already provider-neutral and already has a Project Intelligence layer** (`project.py`: `inspect_project` + persistent incremental `ProjectIndex`), exposed as tools, prompt context, and `/context`. Do not rebuild this — extend it (see CODE_MODE.md §13).

## 4. Development environment requirements

- Windows; Python 3.14.x (3.10+ per lower bounds, but 3.14 is the maintained path).
- `python -m pip install -r requirements.txt` (PySide6, google-genai, faster-whisper, sounddevice, edge-tts, pystray, keyboard, pillow, psutil, numpy, pyautogui, pyttsx3).
- No lockfile — versions are lower-bound only.
- Gemini API key via `GEMINI_API_KEY` env or `api.json` (created by the setup wizard). Never commit it.

## 5. Build & run

- Dev: `python main.py` (plus flags `--debug --code --terminal --voice --code --gui --firstboot`).
- Build: `PYTHONIOENCODING=utf-8 python -m PyInstaller GD_Assistant-v0.5.1.2-ALPHA.spec --noconfirm` → `dist/GD_Assistant-v0.5.1.2-ALPHA.exe`. Details and limitations in **BUILD.md**.

## 6. Test

No pytest; run each script: `python test_skills.py`, `test_code_mode.py`, `test_code_controller_smoke.py`, `test_qt_smoke.py`, `test_config_smoke.py`. Results this handover in **TESTING.md**: 4/5 pass; `test_config_smoke.py` fails due to a stale `CONFIG_KEYS` set in the test (not a real leak).

## 7. Known issues / unverified / limitations

See **KNOWN_ISSUES.md**. Highlights:
- **Unverified:** packaged `.exe` (no build run) and its first-run model download.
- **Confirmed:** stale `test_config_smoke.py` keys; orphan `build_label`; dead `ui_tk/code_gui.py` still test-coupled; `workspace._project_index` hidden attribute; reduced-motion is OS-only and read once at startup.
- **Pre-existing:** plaintext `api.json`; Chat's direct Gemini coupling; `APP_VERSION` behind `main`.

## 8. Important files & directories

```
main.py               entry point, lifecycle, Tk↔Qt glue, provider/client construction, config
gd_core/              engine: providers, code_agent, code_controller, coding_tools, tool_registry,
                      local_tools, code_commands, conversations, code_settings, task_state,
                      workspace, project, skills, terminal, attachments, voice, wakeword, translations
ui_qt/                Qt UI: service, chat_window, code_window, overlay, menu, settings_window,
                      skills_window, wizard, motion
ui_tk/                legacy Tk (tray.py still used; code_gui.py dead at runtime)
GD_Assistant-v*.spec  per-version PyInstaller specs (active = v0.5.1.2-ALPHA)
requirements.txt      deps (no lockfile)
ROADMAP.md            plan of record (v0.4.x→v1.0)
CHANGELOG.md          release notes
README.md             user-facing overview
ARCHITECTURE.md / CODE_MODE.md / BUILD.md / TESTING.md / KNOWN_ISSUES.md   created this handover
data: %APPDATA%\GD Assistant\  config.json, api.json, memory.json, history\, code-index\, code-checkpoints\, code-backups\
```

## 9. Recommended next steps for the receiving agent

1. **Fix the config test first** (cheap, unblocks green suite): update `test_config_smoke.py` `CONFIG_KEYS` to the current `load_app_config()` defaults, or relax to a subset assertion. Verify `python test_config_smoke.py` passes.
2. **Verify packaging**: run the `GD_Assistant-v0.5.1.2-ALPHA.spec` build, launch the produced exe, confirm the process stays alive and reduced-motion + Code Mode work. Until then, the build/exclusions remain unverified.
3. **Close Qt-migration gaps** from the audit: reduce-motion (now wired) → consider an in-app toggle; retarget `test_code_mode.py` Tk UiTests onto the Qt controller; remove dead `ui_tk/code_gui.py`; fix orphan `build_label`; tidy the `_project_index` attribute.
4. Then proceed to roadmap priorities (do not start until packaging + test suite are green).

## 10. Housekeeping notes

- Never stage `.qoder/`, `SESSION_STATUS.txt`, `build_exe.ps1`, or anything under `%APPDATA%`.
- Never force-push, amend published commits, or touch `main` from here.
- `gh` CLI is not installed on this machine (tag push only; release objects via web).

No commit, push, merge, or version change was performed in this handover.
