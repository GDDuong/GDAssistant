# GD Assistant · Qt Chat UI audit and merge rehearsal

January 1, 2027 · Windows · [alpha 092fba9](https://github.com/GDDuong/GDAssistant/commit/092fba95f1a0403c661101071b222b2121ccd772) · [beta a5ceed6](https://github.com/GDDuong/GDAssistant/commit/a5ceed6478f67ca9f1d7fa57d8f86a749b640f4b)

**Decision — keep main on beta for now.** The candidate passed the selected automated checks. A real upgrade, rollback and interactive desktop pass remain open. The changes below are local and absent from the public alpha. The [roadmap](ROADMAP.md) gives the proposed release sequence.

## Evidence and scope

The installed alpha matched the release SHA-256 `577b71c4c87713ac24c7758fe9c3cc635c0e1a017848833e5b1205c8280e2a72`. It opened an isolated profile with two synthetic chats. The desktop capture showed history, a right-aligned user bubble, a formatted response, a code block and the composer. Settings opened over Chat. The test window was subsequently hidden to the tray. Remaining interaction checks used real Qt widgets offscreen with scripted messages and temporary data. They did not exercise personal files or send requests to Gemini.

The measurements below compare the tagged source with the working tree at the same window size. The standard window is 840 × 620 logical pixels and the minimum is 660 × 480. The settings review covered Technical, Shortcuts, Voice, Appearance and Personality in English and Vietnamese. Widget smoke checks also covered the wizard, Skills, menus, the voice overlay, maximization, reduced motion and transitions.

## Findings addressed locally

| Priority | How to reproduce on alpha | Candidate behavior |
|---|---|---|
| High | Archive a chat, enable Show archived and open its menu. It offers Archive again because the row lost its status. | Unarchive restores the saved conversation. The archived menu omits conversion. |
| High | Type a private draft, then open another chat. The composer still holds the first chat's text. | Drafts are isolated in memory by conversation. Home has its own draft. Deleting a conversation discards its draft. Nothing is written to disk before Send. |
| High | Queue two sends before the disabled state reaches the window. Both user messages enter history. | The controller ignores duplicate Send and voice starts while busy. Stop stays reachable when switching back to Home. |
| High | Select a white custom accent in Light mode. White button labels disappear on the fill. | Chat buttons, menu selections, Settings, Skills and setup choose black or white text from the fill luminance. |
| Medium | Open Home. Send, Skills and status are hidden. In the measured default layout the composer is 216 px wide and the model is cut off. | The composer uses 544 px in the same window. All three controls are visible before the first message. Hover exposes the full model name. |
| Medium | Resize Vietnamese Home to 660 × 480. The first and last words of the heading clip. | The heading wraps onto two lines. Checks cover both languages across Light, Dark and OLED. |
| Medium | Paste seven short lines. The editor stays at 36 px with a scroll range of six lines. | The editor uses font metrics. The same draft takes 137 px with no scrolling. Longer drafts scroll at 140 px. |
| Medium | Attach eight long names at minimum width. Five chips shrink to about 40 px. Three files are hidden behind a count. | A scrollable strip exposes every file and its remove button. Clear stays visible. Removing file eight emits index seven. |
| Medium | Move the history selection with arrows and press Enter. The highlighted row changes but the conversation does not. | Enter opens the selected chat. Blank renames are ignored. Delete defaults to No. |
| Medium | Inspect the header, attachment, microphone and rail controls with accessibility APIs. Several names are only symbols. | Localized names and tooltips identify the controls. Collapse, expand, maximize and restore reflect their current action. |
| Medium | Switch File → Mode → File by dismissing each popup over the other button. The stored button rectangles were cleared during replay. | Each popup keeps a copy of its rectangles. Repeated switching still needs a physical mouse pass. |

One regression introduced during this work retained a deleted draft in the in-memory cache. A failing test reproduced it and now covers its removal. The existing lazy-chat smoke test used a dummy worker that never finished the first turn. It now completes a scripted assistant answer and checks the enabled state before submitting the second prompt.

## Tk inventory

| Surface | Status |
|---|---|
| Chat, history, attachment picker, Settings, Skills, skill creation, wizard, voice orb and popup rendering | Already Qt in the public alpha. Windows may provide the native file picker. |
| Hidden root, unused buttons, menu definitions and scheduling | Removed from the normal desktop path. Plain menu records feed the Qt popup. An asyncio loop serializes controller work on the launcher thread. Widget work stays on the existing Qt service thread. |
| Desktop action confirmations | Custom Allow and Block labels made PyAutoGUI call its Tk fallback on Windows. The Qt prompt now displays literal text, defaults to Block and leaves Stop usable. Closing, stopping or timing out denies the action. |
| Duplicate-instance and startup warnings | Qt handles startup warnings. A native Windows error is available if PySide6 cannot import. Desktop setup uses the Qt wizard. |
| Command-line setup and confirmations | The old setup steps remain for CLI use when Qt cannot launch. CLI confirmations can still invoke Tk through PyAutoGUI. The build retains Tcl/Tk and its archive checks. |
| Legacy sidebar, attachment strip, tooltip, skill dialog, text renderer and Code panel | Legacy widget sources remain for compatibility. The active Chat launcher can use plain Markdown stripping without importing Tk from the renderer. The shared theme module contains palette data. Code Mode remains paused. |
| Tray and timer reminder | The tray uses pystray and the timer uses a Windows message box. Both are separate from Tk. A Qt tray needs restore, restart and exit tests before replacement. |

## Remaining work, ordered by risk

1. **Upgrade and rollback.** Install over a beta profile on a clean Windows machine, preserve a backup, then uninstall or roll back. Verify both installer paths, the release URL and checksum, shortcuts, existing history, saved credentials and the Whisper cache. Do not ship the rehearsal's mixed version labels.
2. **Real desktop behavior.** Exercise hotkeys, physical microphone and speakers, wake listening, mouse dismissal, tray restore, Stop while a permission window is open, and focus after a real file picker closes. Include a locked screen, a second monitor and Windows display scaling. The Qt service still runs on a dedicated thread.
3. **Small screens and focus.** Settings is fixed at 700 × 440 and setup at 540 × 470. Verify that all actions remain reachable on scaled displays. The sidebar handle is narrow, focus outlines are suppressed in parts of the list and composer, and long model names can still truncate at minimum width.
4. **Visual consistency.** Settings and setup use standard window frames while Chat uses a custom title bar. Combo boxes can resemble plain text. Add a consistent disclosure indicator and a visible conversation actions menu. Check custom-accent links, hover states, checked indicators and translucent backgrounds with high contrast enabled.
5. **Language and privacy.** Interface language changes still require restart. Vietnamese Settings mixes English and Vietnamese terms. The confirmation title and buttons are translated but the action description can be English. Verify screen-reader output and warn users that unsent drafts are memory-only.

## Rehearsal

The release branches diverge by 9 main-only and 26 Qt-only commits. A detached clone of main merged the Qt release with `--no-commit --no-ff`. It reproduced 18 conflicts. Only the clone received the trial resolutions.

| Conflicts | Trial choice |
|---|---|
| README and changelog | Keep the Qt overview and append beta build instructions. Preserve both release histories. Rewrite the combined release instructions before shipping. |
| Launcher, translations, themes, Chat reliability tests and configuration tests | Use the Qt implementation and overlay this pass's source and tests. Verify the beta data path separately. |
| Code CLI, agent, commands, tools, project, providers, terminal, registry, workspace, legacy panel and Code tests | Keep the Qt versions together for the rehearsal. No Code Mode development or independent sign-off. Review the differences against beta before the actual merge. |

The trial index had no unresolved paths and passed `git diff --cached --check`. Both beta specs and both Inno Setup sources matched main. A synthetic beta profile survived a Qt settings save and a subsequent beta read. The checks included a fake API key, model, hotkey, language, accent, microphone 0, personality, memory, Skills, active and archived conversations and their messages.

## Verification

The same 92 selected checks passed on the Qt working tree and in the rehearsal. Run each script in a separate process.

| Command | Passed |
|---|---:|
| `python -B test_chat_reliability.py` | 26 |
| `python -B test_chat_tools.py` | 15 |
| `python -B test_config_smoke.py` | 5 |
| `python -B test_skills.py` | 8 |
| `python -B test_qt_chat_ui.py` | 11 |
| `python -B test_qt_smoke.py` | 27 |

An additional isolated process exercised the real controller and Qt service threads with Tk root creation set to fail. A scripted streamed answer reached history, New Chat returned to Home and the default permission choice denied the action. These checks use simulated model responses. They do not establish live API or hardware behavior.

The two legacy Tk Skills tests passed separately. The rehearsal also passed `python -B test_packaging.py` after rebuilding from the alpha spec. The archived code included the new controller, Qt permission prompt, keyboard activation and contrast helper. With an isolated Vietnamese OLED profile and Qt's offscreen platform, the packaged process stayed running, started Qt and loaded cached Whisper without a traceback. This did not test a fresh model download or interactive packaged workflows.

The local rehearsal EXE has SHA-256 `20e6753226bf6271d888ad32814c8234c0f90e23a2ae80c208aba2d966b339ab`. The build warned about optional ONNX quantization, tzdata, sounddevice collection and third-party platform modules. No dependencies were changed. The local trial patch passed `git apply --check --whitespace=error` against beta. It records the trial choices for review and carries no merge history.
