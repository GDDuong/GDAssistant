# GD Assistant — Known Issues & Technical Debt (Qt desktop on `main`)

## v0.8 preview · January 2, 2027

- The localized Qt tray passed restore and exit checks and a simulated Windows TaskbarCreated notification. Recheck icon registration after a real Explorer restart on a disposable desktop.
- Clean-profile setup and archive checks passed without Tcl/Tk. The older packaging incident below applies to earlier builds. The hosted Windows CI run still needs verification after push.

## P0 findings on 2026-12-26

- **[fixed in follow-up]** A simulated Gemini 400 was sent again through non-streaming fallback. SDK API errors now propagate immediately. The live fixture passed twice without a signature error. Fallback before any returned parts remains covered offline.
- **[fixed in follow-up]** Raw paths could match an approved wildcard even when the resolved edit left that directory. Approval now checks resolved workspace paths and both move endpoints. Undeclared tool arguments fail validation. A failed approval callback now reports its error through the queued controller callback.
- **[fixed in follow-up]** Grouped undo trusted damaged backup contents. It now checks all original bytes against recorded hashes before changing any group member. A subsequent OS write failure can still interrupt a multi-file restore.
- **[fixed in follow-up]** A different workspace could read a prior terminal session. Qt and CLI isolate terminal sessions by root and close them on exit. CLI /cd also kept prior project messages, tool results and skills. Each workspace now has its own CLI agent session.
- **[fixed in packaging]** PyInstaller excluded tkinter when its build-time Tcl probe failed. The older v0.5.1.2 EXE included tkinter, _tkinter.pyd and the Tcl/Tk DLLs. The failed v0.5.1.3 build omitted all four. The recovered spec exposes embedded scripts from the matching Python DLLs before analysis, checks collection and keeps the exclusions. Both desktop entry points opened without external Tcl/Tk settings.

- **[verified]** The original checkout already preserved signed function-call parts in memory. The reported Gemini HTTP error did not recur on the live fixture. Signed text and metadata-only parts were lost, text was moved before calls, parallel responses were split and IDs were discarded. Binary signatures also broke JSON persistence, leaving a stale running checkpoint. The adapter now replays ordered SDK parts and groups corresponding results. Live sequential analysis passed. Offline tests cover fallback, parallel calls and resume.
- **[fixed]** Supervised text changes now include the actual diff in Details. Rejection leaves the file untouched and changes during approval block the write. Undo checks hashes and refuses redirected paths. Search, indexing and instruction discovery skip linked files. Terminal cancellation retains stopped status. Empty replies fail explicitly.
- **[fixed]** A paused review could resume with write permission. New checkpoints record read-only and planning flags. Older checkpoints missing those flags resume read-only. An old checkpoint cannot recover metadata that was never saved.
- **[fixed]** The strict config test now covers accent_color, voice_orb_enabled, window_opacity and maximize_opaque. Legacy panel tests run separately. See TESTING.md for all commands.
- **[source environment]** This interpreter failed to locate init.tcl by default. Source tests still use the process-local workaround in TESTING.md. The packaged app supplies its own scripts.
- **[limitation]** Command policy checks explicit path operands, filters secret environment variables and gates inline code. Approved programs and project scripts run with normal OS permissions. There is no OS sandbox. Review commands and use supervised mode for unfamiliar workspaces.
- **[limitation]** Checkpoint replay preserves model parts. The ordinary conversation list stores visible text and does not reconstruct missing tool rounds or binary user attachments. Stop is cooperative while waiting for provider I/O.

Each item is tagged: **[confirmed bug]**, **[limitation]**, **[unverified]**, or **[improvement]**. Conservative — only what was actually observed/verified this handover.

## Confirmed issues

1. **[confirmed bug]** Code-Mode activity `build_label` is created (`ui_qt/code_window.py:401-403`) but never updated anywhere — it permanently shows a static placeholder. Either wire it to a real build/test event source or remove it (YAGNI).

2. **[confirmed gap]** `APP_VERSION` / spec name are on `v0.5.1.3-ALPHA` while the legacy `main` line is on a higher version. Expected mid-migration; reconcile during the release ritual, not silently. (Version left unchanged here per instructions.)

3. **[confirmed debt — coupling]** `ProjectIndex` is stashed as a bare `workspace._project_index` attribute (set in `coding_tools.py:187`, `code_commands.py:104`; read in `code_agent.py:160`, `coding_tools.py:184/193`). `Workspace` never declares it — a hidden cross-module contract. Prefer owning it on `ToolContext`/session, or initialize `self._project_index = None` in `Workspace.__init__`.

## Limitations

- **[limitation]** Chat Mode is hard-coupled to Gemini: `main.py` `send_message_with_tools` / `AssistantSession` call `google.genai` types directly. The `providers.GeminiProvider` abstraction covers Code Mode only. Swapping chat providers requires rewriting that path.
- **[limitation]** Reduced motion follows the **Windows OS** animation setting only; there is no in-app toggle. It is read once when the Qt service first starts — changing the OS setting requires an app restart to take effect (same lifetime as opacity/maximize settings).
- **[limitation]** Code editor lacks the old Tk GUI polish: syntax highlighting, line numbers, tab→spaces, Ctrl-S binding, +/- diff coloring, multi-tab terminal, tab dirty-badges, persisted left-rail collapse. Most are explicitly deferred to post-1.0 by ROADMAP §5a.
- **[limitation]** Project Intelligence is regex/term based — no AST/call-graph, no embeddings/semantic retrieval. `relevant_files` is keyword scoring over cached symbols.
- **[limitation]** No dependency lockfile; exact reproduction of the environment is not guaranteed across dates (see BUILD.md §1).
- **[pre-existing security item]** API key stored plaintext in `%APPDATA%/GD Assistant/api.json` (env var override supported). Present on both branches; roadmap §4 wants migration to Windows Credential Manager via `keyring`. Not a qt regression.

## Unverified

- **[unverified]** Separate Windows machine without Python, interactive desktop message submission, microphone capture and transcription. The packaged first-run model download and initialization passed on the build machine.
- **[unverified]** Live/visual behavior beyond what the Qt smoke checks assert (smoke tests are offline-driven UI assertions, not a manual feel check).

## Suggested future improvements (do not implement in this handover)

- Add an in-app "Reduce motion" Settings toggle (en/vi strings) that overrides the OS preference, reusing the existing `window_opacity`/`maximize_opaque` save-and-propagate pattern.
- Give Chat Mode the same `providers` abstraction as Code Mode before adding a second provider.
- Move API key to `keyring`; adopt `platformdirs` for data paths (roadmap v0.4.x items).
- Improve retrieval behind the stable `ProjectIndex` API only when term-scoring measurably falls short (avoid a vector DB without a concrete need).
- Test packaging + CI (GitHub Actions) so the "tests pass" and "build launches" claims become reproducible rather than manual.
