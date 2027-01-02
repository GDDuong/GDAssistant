# Changelog

All notable changes to GD Assistant are documented here.

## Unreleased

<!-- Release checklist for every version
Compare the full diff with the previous release on the same channel and review the QA results.
Document every feature addition, behavior change and bug fix, including performance,
compatibility, permissions and setup changes. Group related items without omitting fixes.
Describe the affected step and scope of measurements. Keep GitHub release notes identical
to the version section below. Verify the comparison link and published assets.
-->

---

## v0.8-BETA

### Highlights

- Search conversation titles and messages with Ctrl+K. Include archived chats with Show archived, press Enter to open a result or Escape to clear the search. Pin conversations from the ⋯ menu or Shift+F10 to keep them above other matches.
- Start on New Chat by default. Settings → Technical → On startup also offers Last Opened and New Chat (Code Mode · WIP). Last Opened restores the selected saved Chat or Code conversation.
- Edit and resend a prompt or regenerate a reply in a new branch without overwriting the saved conversation. Reattach images and binary files in a new message. Regeneration and retries ask before repeating actions.
- Copy a full response or a single code block using vector icons. Choose from a menu when a reply contains several blocks. Localized tooltips, accessible names and a confirmation check mark make each action easier to identify.
- File → Temporary Chat keeps messages out of local history and disables local tools and persistent memory. Opening another chat or resending discards the temporary conversation. Messages still go to Gemini.
- Follow requests from waiting for Gemini through tool use, sending results and writing a reply. Tool calls shows names, approvals, blocks, cancellations, failures, completions and elapsed times for the latest turn in each chat.
- Press Escape to stop the current reply without losing your draft. Stop cannot undo completed tool actions.
- Open Help for seven offline guides, FAQs, tool descriptions and the MIT license. The interface supports English and Vietnamese.

### Bug fixes

- Gemini errors now explain problems with access, quota, models, attachments, connectivity and service availability. Failed replies offer Retry without exposing raw provider errors.
- Search respects the archive filter and leaves the open conversation unchanged until you activate a result. Missing or archived startup selections fall back to Home. Empty chats are no longer saved on startup.
- Removed raw tool arguments, returned content and exception details from Chat tool diagnostics. A completed action stays marked completed if Stop arrives as it finishes.
- Progress text wraps in narrow windows and tool details stay above the composer. Chat shortcuts stay scoped to Chat. Tab moves out of the personality fields in setup and Settings.
- Added missing web search, HTML parsing, HTTP and clipboard dependencies for clean Windows installs.

### Changes

- Startup skips loading the previous transcript by default and avoids a duplicate empty session. Chat reuses unchanged history entries, skips redundant sidebar rebuilds and avoids a Skills scan when no Skills are active.
- Ctrl+N starts a new chat and Ctrl+L focuses the composer. Setup, Settings and Chat permission dialogs share styles and clearer keyboard focus indicators.
- The localized Qt system tray replaces pystray. Click to restore the app or use the menu to exit. The Windows executable no longer bundles Tcl/Tk. A masked terminal setup fallback preserves existing settings when Qt is unavailable.
- Tool activity stays in memory for the session. Explicit Code launch flags still take priority over startup preferences.
- Added the MIT license, removed obsolete build specs and installer scripts, and added Windows CI for offline Chat, Settings, layout, older profiles, archive contents and packaged first run. Live Gemini checks remain opt-in.

### Code Mode (WIP)

Development remains paused. The desktop and CLI warnings remain in place. Use a disposable project copy.

**Full Changelog**: https://github.com/GDDuong/GDAssistant/compare/v0.7.2-BETA...v0.8-BETA

---

## v0.7.2-BETA

### Highlights

- Home now picks a local greeting in English or Vietnamese based on the time, date, weekday and selected holidays. Over 100 everyday prompts per language keep the mix varied even on holidays. Chat skips the last 80 headings in each language across restarts. No Gemini calls or tokens are needed.
- Draft the next prompt while Chat replies. Enter adds a line during generation. Stop remains available until the request ends, then Send returns. Drafts stay unsent until you submit them.
- Run text requests in different chats at once. Return to a running chat to see its partial response.

### Bug fixes

- Fixed streaming updates that could be skipped on short replies. Chat displays text as Gemini sends it and formats Markdown when the reply finishes.
- Fixed Stop and the disabled composer following you between conversations. Stop now affects only the selected chat. Deleting a running conversation cancels its request.
- Fixed the Home screen flashing between conversations and stale transitions after rapid switching.
- Web links in Chat replies now open in the default browser, including after a theme change. Local files and other URL schemes stay blocked.
- Restored Settings in the Chat File menu alongside Skills.

### Changes

- Desktop tools run one at a time so simultaneous requests cannot overwrite each other’s screenshot before it is read.
- The Settings gear stays at the bottom left when the conversation list collapses.
- The gear turns on hover and three dots animate while Chat is working. Both respect reduced motion.
- User messages have tighter padding and a subtle tint from your accent color.
- Added short transitions when opening Chat, switching conversations and navigating Settings. Reduced motion disables these transitions.
- Qt is now the default desktop when running from `main`. The older beta installer recipes remain available for reference.

### Code Mode (WIP)

Development remains paused. The desktop and CLI warnings remain in place. Use a disposable project copy.

**Full Changelog**: https://github.com/GDDuong/GDAssistant/compare/v0.7.1-BETA...v0.7.2-BETA

---

## v0.7.1-BETA

### Highlights

- **Context meter** — Chat shows how much of the context window is in use. Hover for token counts. A tilde marks estimates from chat text. Hide the meter in Settings.
- **Thinking effort** — choose a supported level at the top of the model menu or in Settings. Switching models resets effort to Default.
- **Custom models** — unknown models use provider defaults and show a token count without assuming a context limit.

### Code Mode (WIP)

Development remains paused. The desktop and CLI warnings remain in place. Use a disposable project copy.

**Full Changelog**: https://github.com/GDDuong/GDAssistant/compare/v0.7-BETA...v0.7.1-BETA

---

## v0.7-BETA

### Highlights

- **Qt desktop** — Chat, Settings, Skills, first-run setup and the voice overlay now use PySide6. Desktop Chat starts without a hidden Tk window.
- **Chat controls** — Send, Skills and status are visible on Home. Hover over the model selector to see the full model name.

### Performance

- **Tool requests** — Chat prepares requests such as “Read my screen and explain this dialog” faster by skipping a scan of installed Skills when there’s no extra skill to load. Screenshot analysis still requires Gemini, so total response time varies.
- **Local answers** — common clock and system stats questions skip two Gemini requests when you use the default personality without attachments or active Skills. CPU sampling now takes 100 ms instead of 500 ms.
- **Debugging** — debug output shows how long each Gemini round and local tool took.

### Changes and bug fixes

- **Drafts** — Home and each conversation keep separate drafts in memory. Deleting a conversation clears its draft. Unsent drafts expire when you quit.
- **History** — restore archived conversations, open a selected chat with Enter and avoid accidental deletion with No selected by default. Blank renames are ignored. Archived chats no longer offer conversion.
- **Sending** — duplicate Send and voice requests are ignored while busy. Stop stays available when you return to Home.
- **Composer** — multiline drafts grow before scrolling. Scroll through all attached files to remove any one of them, even in a narrow window.
- **Permissions** — desktop approval prompts default to Block. Stop cancels pending decisions.
- **Accessibility** — buttons and selections stay readable with light custom accents. Controls have localized names and tooltips. Vietnamese headings wrap in small windows.
- **Menus** — switching between File and Mode preserves the popup positions.

### Code Mode (WIP)

Development remains paused. The desktop and CLI warnings remain in place. Use a disposable project copy.

**Full Changelog**: https://github.com/GDDuong/GDAssistant/compare/v0.6.2-BETA...v0.7-BETA

---

## v0.6.1-ALPHA

### Qt interface preview

- **Attachments** — if a file becomes unreadable, Chat keeps your draft and tells you which file to check. PDFs are sent as documents, and Excel cells with mixed formatting keep their text in the right columns.
- **Chat replies** — interrupted answers are marked as incomplete. If Chat switches to a fallback after using a tool, you still get the final answer. Gemini can match parallel tool results to the right calls.
- **Voice** — Chat uses your saved microphone even after Whisper loads in the background. Microphone errors are visible, speech falls back to Windows playback when needed, and short wake words no longer trigger inside longer words.
- **Shortcuts and timers** — a failed shortcut change keeps your working shortcut. Reusing a timer name replaces the earlier alarm, and the reminder still appears if the beep fails.
- **Desktop actions** — Chat recognizes more app names, reports when it can’t focus a window, and keeps clicks at the screen edge inside the display. Blank memory entries are rejected.

### Code Mode (WIP)

Development is paused while we focus on Chat. The desktop app and Code CLI warn you when you enter Code Mode. Only use a disposable copy of your project. A missing workspace can redirect edits to another folder, and `/continue` can resume another chat’s task and permissions.

**Full Changelog**: https://github.com/GDDuong/GDAssistant/compare/v0.6-ALPHA...v0.6.1-ALPHA

---

## v0.6-ALPHA

### Qt interface preview

- **Chat history** — change Skills without losing messages or a renamed chat. Switching models from the picker or Settings keeps the current conversation.
- **Stop** — stop a Chat reply before a pending tool runs, even if its confirmation dialog is open. Stop also cancels the next tool or fallback request. It can’t undo actions that already ran.
- **Memory** — Chat picks up saved and forgotten details on the next request, including follow-ups in the same turn. Forgetting a detail leaves your previous messages intact.
- **Separate conversations** — switch chats while a reply streams and it stays with the original conversation. Starting or opening a different chat clears queued attachments.

### Code Mode (WIP)

Development is paused while we focus on Chat. The desktop app and Code CLI now warn you when you enter Code Mode. Only use a disposable copy of your project. A missing workspace can redirect edits to another folder, and `/continue` can resume another chat’s task and permissions.

**Full Changelog**: https://github.com/GDDuong/GDAssistant/compare/v0.5.1.3-ALPHA...v0.6-ALPHA

---

## v0.5.1.3-ALPHA

> **ALPHA preview — use disposable projects and back up your chat history first.** Code Mode can act in the wrong folder if a saved project is missing. In projects with multiple chats, `/continue` can resume a different chat with different permissions. Changing Skills in Chat can erase recent saved messages.

### Qt interface preview

- **Code Mode in Qt** — keep chats grouped under each project and use the right sidebar for activity, files, changes, plans and terminal output.
- **A new Home screen** — start a conversation without adding an empty chat to your history. The input box grows as you type, and replies have updated Markdown formatting.
- **Appearance and window controls** — try OLED Dark, choose an accent color and use Windows snap layouts. The app reads your Windows animation preference at startup.

### Code Mode & fixes

- **Multi-step Gemini requests** — Code Mode keeps signed response parts in order across tool calls and checkpoints, so Gemini can list a project, read related files and explain how they work together.
- **Supervised edits** — open Details in the approval prompt to see the proposed text diff before allowing a change.
- **Windows startup** — the standalone EXE includes the Tkinter and Tcl/Tk libraries needed to start the Qt interface.

### Known issues in this preview

- Save editor changes before switching files or chats. The Changes panel can lose its selection, making Accept and Reject fail. Backup or undo failures can leave files changed or missing.
- Deny pending command prompts directly. Stop may miss a command still awaiting approval, and the terminal can show a finished command as running.
- In Chat, Stop can still allow a pending tool to run. Start a fresh chat after changing saved memory. An active conversation can keep sending a forgotten value to the model.

**Full Changelog**: https://github.com/GDDuong/GDAssistant/compare/v0.5.1.2-ALPHA...v0.5.1.3-ALPHA

---

## v0.6.2-BETA

### Highlights

- **Attachments** — if a file becomes unreadable, Chat keeps your draft and tells you which file to check. PDFs are sent as documents, and Excel cells with mixed formatting keep their text in the right columns.
- **Chat replies** — interrupted answers are marked as incomplete. If Chat switches to a fallback after using a tool, you still get the final answer. Gemini can match parallel tool results to the right calls.
- **Voice** — Chat uses your saved microphone even after Whisper loads in the background. Microphone errors are visible, speech falls back to Windows playback when needed, and short wake words no longer trigger inside longer words.
- **Shortcuts and timers** — a failed shortcut change keeps your working shortcut. Reusing a timer name replaces the earlier alarm, and the reminder still appears if the beep fails.
- **Desktop actions** — Chat recognizes more app names, reports when it can’t focus a window, and keeps clicks at the screen edge inside the display. Blank memory entries are rejected.

### Code Mode (WIP)

Development is paused while we focus on Chat. The desktop app and Code CLI warn you when you enter Code Mode. Only use a disposable copy of your project.

**Full Changelog**: https://github.com/GDDuong/GDAssistant/compare/v0.6.1-BETA...v0.6.2-BETA

---

## v0.6.1-BETA

### Highlights

- **Chat history** — change Skills without losing messages or a renamed chat. Switching models in Settings keeps the current conversation.
- **Stop** — stop a Chat reply before a pending tool runs, even if its confirmation dialog is open. Stop also cancels the next tool or fallback request. It can’t undo actions that already ran.
- **Memory** — Chat picks up saved and forgotten details on the next request, including follow-ups in the same turn. Forgetting a detail leaves your previous messages intact.
- **Separate conversations** — switch chats while a reply streams and it stays with the original conversation. Starting or opening a different chat clears queued attachments.

### Code Mode (WIP)

Development is paused while we focus on Chat. The desktop app and Code CLI now warn you when you enter Code Mode. Only use a disposable copy of your project.

**Full Changelog**: https://github.com/GDDuong/GDAssistant/compare/v0.6-BETA...v0.6.1-BETA

---

## v0.6-BETA

### Highlights

- **Code Mode 2.0** — pick a project folder and the assistant works inside it: reads your code, runs terminal commands you can watch and collapse, proposes edits you accept or reject one by one, keeps a visible plan, and takes checkpoints so changes can be undone. Each project gets its own permission mode, chats are grouped under the project, and Minecraft mod projects have their own commands.
- **Skills** — reusable instruction packs you write once and call by name. Manage them in the Skills window, type `@` in Chat or Code to pick one from a popup, and the assistant follows it for that message only. Mentioned skills are highlighted in the conversation.
- **Accent color** — swap the default blue for a preset, a color from the picker, or your own hex value; it applies across Chat and Code.
- **Installers** — every release now comes as a portable one-file exe, a full offline installer, and a small web installer.

---

## v0.5.3-BETA

### Highlights

- **13 new local tools** — the assistant can now set timers, list and switch between open windows, write and read text files in your user folder, search the web and read the top result out for you, copy and paste clipboard text, control music playback and system volume, check battery level, and tell which window is currently focused.
- **`--console` is now `--debug`** — the launch flag that shows live diagnostics was renamed so it can't be confused with `--terminal`; update any shortcuts that used the old name.

---

## v0.5.2-BETA

### Highlights

- **Settings, reorganized** — options are now grouped into Technical, Shortcuts, Voice, Appearance, and Personality pages; new global hotkeys summon Voice Mode (`ctrl+alt+v`) and Code Mode (`ctrl+alt+c`), every hotkey applies the moment you save, and the summoning sentence stays locked until wake word is enabled.
- **Attachment chips** — files you queue with **+** now show as individual pills above the input, so you can pick several files at once and drop any one of them without clearing the whole list.

---

## v0.5.1.2-ALPHA

### Qt interface preview

- **Chat window rebuilt in Qt** — the glass frameless chat window now runs entirely on the new interface: sidebar with your chat history (new chat, rename, status, delete, archived view), formatted markdown replies, attachment chips, live streaming with a Stop button, and drag-and-drop files.
- **Settings in Qt** — the settings dialog is now a Qt window with a category rail (Technical, Shortcuts, Voice, Appearance, Personality), matching the chat window's look, plus a new opacity slider for the glass.
- **Menus in Qt** — the tray menu is now Qt-native with smooth entrance animations and reliable File/Mode tab clicks.
- **First-boot wizard in Qt** — new users go through setup in the new interface (no glass, fully opaque), including the opacity slider.
- **Window polish** — maximize/restore button (corners snap square and opaque when maximized), taskbar click minimizes again, sidebar collapse no longer drifts, and animation timing now follows your monitor's refresh rate for smoother motion.

### Also in this build (merged from v0.5.2–v0.5.3)

- Reorganized settings pages, global hotkeys for Voice (`ctrl+alt+v`) and Code (`ctrl+alt+c`) modes.
- 13 new local tools: timers, window control, text files, web search read-aloud, clipboard, music and volume control, battery check.
- **Voice orb popup** — the floating glass orb from v0.5.1.1 stays: rainbow pulse while listening, orbiting dots while thinking, answer pill you can click to open in the app. Toggle in Settings.
- `--console` launch flag renamed to `--debug`.
- This is an ALPHA preview of the Qt interface — expect rough edges and changes.

---

## v0.5.1-BETA

### Highlights

- **Upload any file to chat and code mode** — a **+** button next to the text box lets you attach files to your message: Word, Excel, PowerPoint, images, PDFs, code, and any text file. The assistant reads the real contents and can see images/PDFs directly, so file-based conversations aren't limited to plain text anymore.

---

## v0.5-BETA

### Highlights

- **Wake word ("summoning sentence")** — an optional always-listening mode hears a phrase like "hey assistant" and starts a voice conversation hands-free, no button or hotkey needed.

### Voice & Wake Word

- New always-on listener (`wakeword.py`): continuous microphone monitoring gated by an energy voice-activity detector, so the shared `base.en` speech model only transcribes short speech clips and stays easy on the CPU — no second model is loaded.
- Tolerant phrase matching forgives common mishearings like "Pay Assistant" — exact phrase, most words heard, or a fuzzy keyword match in short clips — and the decoder is primed with your phrase so it hears it correctly. Only short clips can trigger on the keyword alone, so ordinary sentences that merely mention "assistant" stay asleep. A short cooldown prevents double triggers.
- The listener pauses while the assistant records or speaks a reply — it never hears its own voice — and resumes automatically, recalibrating the room noise level afterward.
- New Settings controls: an **Enable wake word (always listening)** checkbox and a **Summoning sentence** field (default `hey assistant`); saving restarts the listener with the new settings.
- Waking brings the chat window forward (even from the system tray) and starts the same voice flow as the mic button. Wake word applies to Chat Mode; Code Mode ignores wake events.
- Vietnamese translations cover the new Settings controls.

### Fixes

- The wake listener reacts noticeably faster: a more sensitive voice-activity threshold catches soft speech sooner, and a 0.5 s end-of-speech window replaces the old 0.8 s one, so a summoning phrase is no longer split into two detections before it triggers.
- The listener logs only meaningful events (startup, calibration, detection, errors) instead of echoing every sound bite it hears to the console.
- Settings: fixed the Save button being squished to a thin line at the bottom of the dialog — the window now sizes itself to its content instead of using a hardcoded height.

### Other

- Added `ROADMAP.md` — the public development roadmap, from v0.4.x housekeeping through the v1.0 Qt migration.

---

**GD Assistant v0.5-BETA** is an in-progress beta release. Feedback and bug reports are welcome as development continues toward v1.0.

## v0.4-BETA

### Highlights

- **Chat history** — a collapsible sidebar in Chat Mode and Code Mode lists your saved conversations, with New Chat / New Project at the top, right-click options (open, rename, archive, unarchive, delete), and JSON files stored in `%APPDATA%\GD Assistant\history`.
- **Live token streaming** — replies appear as they are generated in Chat and Code Mode, with a red **Stop** button that interrupts mid-stream without corrupting the conversation.
- **Markdown replies** — typed requests now get formatted answers (headings, bold, italics, inline and fenced code, lists, links), while voice requests stay plain text so they sound natural spoken aloud.

### Chat & Projects

- Conversations persist across restarts and reopen with their full transcript.
- Code Mode conversations can have their own project workspace plus additional read-only reference directories, injected into the agent's instructions.
- A Chat conversation can be converted into a Code Mode project (one-way), importing the whole transcript as context.
- Code Mode chats can no longer be turned back into normal chats, keeping agent history trustworthy.

### Streaming & Control

- Chat and Code agents stream tokens through the Gemini API with an automatic fallback to blocking requests, so what you see is exactly what gets saved.
- The Send button becomes Stop while the agent works; stopping mid-tool skips pending tool calls safely and keeps model history valid.
- Streamed markdown is re-rendered at most every 50 ms, keeping long replies smooth.

### Markdown & Voice

- New lightweight markdown renderer (`mdrender.py`) shared by both modes, theme-aware and refreshable on appearance changes.
- Every user message carries a source tag for the model: `[TEXT]` (typed) enables markdown; `[VOICE]` (microphone) produces plain conversational text.
- Voice replies are stripped of markdown before display, text-to-speech, and saving, so the transcript matches what you heard.
- Vietnamese translations cover the sidebar, context menus, streaming controls, and all new status messages.

---

**GD Assistant v0.4-BETA** is an in-progress beta release. Feedback and bug reports are welcome as development continues toward v1.0.

## v0.3.1-BETA

### Highlights

- **Fixed the "Speaking..." freeze** — voice replies no longer hang the app when the speech service stalls.
- **Microphone selection** — pick your preferred microphone in Settings or during first-time setup.
- **Revamped first-time setup** — a themed, streamlined wizard now covers models, theme, microphone, and hotkey.

### Fixes

- Voice replies no longer freeze at "Speaking..." forever: Edge-TTS synthesis now times out after 20 seconds and falls back to the offline Windows (SAPI5) voice. Empty audio is rejected and temporary files are always cleaned up.
- The system tray tooltip shows the real app name and version from the app constants instead of a hardcoded "GD Assistant v0.1".

### Voice & Performance

- New **Microphone** dropdown in Settings and in setup: lists each physical microphone once (WASAPI only, fixing the duplicated entries Windows created per audio host API) and switches live without reloading the speech model.
- The Edge-TTS network path is warmed in the background at launch so the first spoken reply starts faster.
- The heavy Faster-Whisper import is deferred until a microphone is actually used, speeding up startup.
- More of the voice flow is localized (loading status, "no speech", and request-failure messages).

### First-Time Setup Wizard

- All wizard windows now use the app's Light/Dark palette, and Light plus English lead the choices as the defaults.
- Step 1 selects the theme with large Dark/Light buttons, matching the language picker — it comes right after the language choice and before the API key.
- Step 2 combines the API key with Chat and Code model dropdowns (including the "use the same model" option).
- Step 3 combines microphone choice with the global hotkey.
- Setup now also saves the code model, model sharing, theme, and microphone preference — previously it only saved the chat model, hotkey, language, and personality.

### Other

- All Code Mode CLI commands now require a leading slash (`/cd`, `/status`, `/model`, `/exit`); anything else is sent to the agent as a prompt.
- `requirements.txt` now lists `faster-whisper` and `edge-tts`, which were missing.
- Code Mode's screenshot tool reports the saved file path back to the agent.

---

**GD Assistant v0.3.1-BETA** is an in-progress beta release. Feedback and bug reports are welcome as development continues toward v1.0.

## v0.3-BETA

### Highlights

- **Light and Dark appearance modes** — choose the look that is easiest on your eyes from Settings.
- **Code Mode** — work with the Coding Agent in the integrated graphical interface or the focused terminal-based CLI.
- **Flexible Gemini models** — Chat and Code Mode can share one Gemini model, or each can use its own model selected in Settings.

### Code Mode

- Switch between **Chat** and **Code** from the main app window.
- Launch Code Mode directly in a terminal when you want a CLI-focused workflow.
- Change the active CLI model during a session with `/model <Gemini model name>`.

### Settings & Interface

- Appearance is now selected with clear Light/Dark radio buttons beside the language choice.
- Model pickers include common Gemini models while still allowing a custom model name.

### Performance & Localization

- Added Vietnamese translations for the new Chat/Code model settings, appearance options, Mode menu, Code GUI, and Code CLI.
- Voice recognition now warms its local Faster-Whisper model in the background and uses the faster `base.en` model by default.
- Reduced the end-of-speech silence delay so requests are sent sooner after speaking.

---

**GD Assistant v0.3-BETA** is an in-progress beta release. Feedback and bug reports are welcome as development continues toward v1.0.
