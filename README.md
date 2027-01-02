# GD Assistant

GD Assistant is a Windows desktop assistant for text and voice conversations with Gemini. Ask about a file, get help with what’s on screen or run a supported desktop action.

**[Download v0.8-BETA for Windows](https://github.com/GDDuong/GDAssistant/releases/download/v0.8-BETA/GD_Assistant-v0.8-BETA.exe)** · [Release notes](CHANGELOG.md) · [Source on main](https://github.com/GDDuong/GDAssistant/tree/main)

## Get started

1. Run the portable EXE. Python is only required when running from source.
2. Enter your Gemini API key in setup, choose a model and configure your preferred shortcuts. Voice input downloads the Whisper model on first use.
3. Press **Ctrl+Alt+G** by default to bring up Chat. Try “What time is it?” for a local answer or attach a document and ask for a summary.

## What’s new in v0.8-BETA

- **Find and organize chats.** Press **Ctrl+K** to search titles and messages. Turn on **Show archived** to include archived chats. Press Enter to open a result. Use **⋯** or **Shift+F10** in the list to pin, rename or archive a conversation.
- **Choose where to start.** Chat opens on a blank Home screen by default. Under **Settings → Technical → On startup**, choose **New Chat**, **Last Opened** or **New Chat (Code Mode · WIP)**. Missing and archived conversations fall back to Home.
- **Revise a conversation.** The pencil edits and resends a prompt. Circular arrows regenerate an answer. Both create a separate branch for saved chats. Reattach images and binary files in a new message. Check previous tool actions before confirming a repeat.
- **Copy answers and code.** Use the overlapping pages for a response or the code brackets for an individual code block. Hover over each icon for its name. A check mark confirms the copy.
- **Follow the work.** Open **Tool calls** to review requests, decisions, outcomes and elapsed times for the latest turn. **Escape** stops a reply without clearing your draft. It cannot undo completed actions. On failure, check the guidance before choosing **Retry**.
- **Start a temporary chat.** Choose **File → Temporary Chat** to avoid saving local history. Tools and persistent memory are disabled. Switching conversations or resending discards the temporary conversation. Gemini still receives your messages.
- **Learn the controls.** Open **Help** for seven offline guides, FAQs, tool descriptions and the MIT license in the English or Vietnamese interface. Press **Ctrl+N** to start a chat and **Ctrl+L** to return to the composer.

### Desktop and performance changes

The Qt tray menu can restore the app or exit in either language. Setup, Settings and permission prompts share a visual style with clearer keyboard focus. The portable build no longer bundles Tcl/Tk. The sidebar reuses unchanged history entries, and new chats avoid loading the previous transcript. Windows CI checks the desktop, older profiles and packaged setup without a live Gemini key.

## More Chat features

- **Local greetings** vary with your clock, weekday, date and selected holidays. The app remembers the last 80 greetings per language across restarts and avoids repeating them. They use no Gemini tokens.
- **Parallel chats** let you draft the next message while a reply streams, or switch to another chat and send a separate request. Stop affects only the selected chat.
- **Context usage** appears in the Chat footer. Hover for token counts. A tilde marks estimates based on chat text. Hide the meter in **Settings → Technical**.
- **Thinking effort** is the first item in the model menu and is also available in **Settings → Technical**. Options depend on the model. Changing models restores Default. Unknown models use provider defaults and show token counts without a percentage.
- **Faster tool requests** skip unnecessary Skills scans. Common clock and system stats questions run locally with the default personality, no attachments and no active Skills.
- **Conversations** keep separate unsent drafts until you quit. Restore archived chats, open a selection with Enter and remove individual attachments before sending.

**Privacy** — Gemini receives prompts and relevant context, including screenshots when Chat uses the screenshot tool. Hide sensitive information before asking about your screen. Voice transcription runs locally. The transcript goes to Gemini for model requests.

**Code Mode is WIP.** Development is paused. Use a disposable project copy for the GUI or CLI.

## Everyday features

- **Chat Mode** — a desktop chat interface with optional voice input and spoken replies.
- **Wake word** — say your summoning sentence (default "hey assistant") to start a hands-free voice conversation.
- **Code Mode (WIP)** — the desktop and terminal interfaces remain available for testing. Development is paused while we focus on Chat Mode.
- **Chat history** — saved conversations in a collapsible sidebar for both modes, archived or reopened anytime.
- **Live streaming** — replies appear token-by-token with a Stop button; typed replies render markdown while voice replies stay plain.
- **File attachments** — a **+** button next to the text box inserts one or more files into your next message in both Chat and Code Mode; text and Office documents (Word/Excel/PowerPoint) are quoted in full while images/PDFs are sent for the model to see.
- **Light, Dark and OLED themes** — choose the appearance you prefer in Settings.
- **Flexible Gemini models** — let Chat and Code Mode share one model, or configure a different model for each.
- **Local memory** — save and retrieve preferences or facts between sessions.
- **Controlled desktop tools** — approved app launching, system information, screenshots, file search, and more.

## Interface & Modes

### Chat Mode

The default Windows interface includes a conversation view, text input, a voice button, Settings, and a Mode menu for switching to Code Mode. It can remain available from the Windows system tray.

### Code Mode (WIP)

> Use a disposable copy of your project. Code Mode can lose changes. The desktop app and terminal display a warning when you enter this mode.

Code Mode is a workspace-focused coding assistant. In the GUI, select **Mode → Code**. The agent can inspect project files, make precise edits, create files, search code, and run development commands from the selected workspace.

For a terminal-oriented workflow, start Code CLI:

```powershell
python main.py --code
```

Useful Code CLI commands:

```text
/cd <path>                   Change the active workspace
/status                      Show the current workspace and model
/model <Gemini model name>   Change the active model for this CLI session
/exit                        Leave Code CLI
```

> **Important:** Code Mode can edit files and run development commands inside its chosen workspace. Only use it with projects and folders you trust.

### Other launch options

```powershell
# Normal desktop app
python main.py

# Desktop app with debug output in the launching console
python main.py --debug

# Terminal-only chat
python main.py --terminal

# Voice-only terminal session
python main.py --voice

# Open the standalone Code Mode GUI
python main.py --code --gui

# Re-run first-time setup
python main.py --firstboot
```

## Gemini Models & Settings

The default Chat and Code model is `gemini-3.5-flash-lite`.

In **File → Settings**, you can:

- Select a common Gemini model or type a custom model name.
- Choose whether Chat and Code Mode use the same model.
- Set a separate Code model when shared models are turned off.
- Choose **Dark**, **Light** or **OLED** appearance.
- Set the global hotkey, language, and assistant personality.

The Code CLI can also temporarily switch models with `/model <name>` without changing your saved settings.

## Local Tools

Chat Mode exposes a controlled list of local tools rather than unrestricted PC access.

| Tool | Purpose |
| --- | --- |
| `open_app` | Opens an approved Windows app or configured custom app. |
| `close_app` | Closes an approved app after confirmation. |
| `open_file` | Opens a local file or folder with Windows. |
| `get_system_stats` | Reports CPU, memory, and disk usage. |
| `search_files` | Searches file names in the user folder. |
| `open_url` | Opens an `http` or `https` link in the default browser. |
| `get_current_time` | Returns the local date and time. |
| `remember_info` / `forget_info` / `get_all_memory` | Manage local persistent memory. |
| `take_screenshot` | Captures the primary display for on-request analysis. |
| `click_at` / `type_text` / `press_key` / `scroll_screen` | Provides limited desktop interaction. |

### Security

GD Assistant does not grant Chat Mode unrestricted access to Windows. Local tools are explicitly registered, apps must be approved, browser links are limited to web URLs, and potentially disruptive actions such as closing applications and selected shortcuts require confirmation.

Tool results are logged in Console/Debug mode. The assistant uses those real results to distinguish successful actions from failed ones.

## Voice System

Voice input uses **Faster-Whisper** (`base.en`) locally on the CPU. The model warms in the background while the app opens, so Chat and Code Mode stay usable. Recording stops after a short period of silence, then sends the transcription to Gemini.

Voice replies use **Microsoft Edge TTS** with `en-US-AvaNeural`. If that is unavailable, GD Assistant falls back to Windows SAPI5 through `pyttsx3`.

**Wake word (optional):** enable *always listening* in Settings and GD Assistant waits in the background for your summoning sentence, then starts a voice conversation hands-free. Detection stays lightweight — the same speech model (`base.en`) already loaded for voice input runs only on short speech clips, so nothing extra sits in memory — and the listener pauses while the assistant listens or replies so it never hears its own voice. Wake word works in Chat Mode.

## Local Data & API Key

GD Assistant stores its configuration locally under:

```text
%APPDATA%\GD Assistant\
```

This includes:

```text
api.json       Gemini API key
config.json    Models, theme, language, hotkey, microphone, and personality
greetings.ini  Recent Home headings for each language
memory.json    Persistent assistant memory
history\       Saved chat and code conversations (one JSON file each)
```

You can alternatively provide the key through an environment variable:

```powershell
$env:GEMINI_API_KEY = "YOUR_API_KEY"
```

The environment variable takes priority. Never commit `api.json` or share your API key.

## Installation

### Requirements

- Windows
- Python 3.10 or later (developed/tested on **3.14.7**)
- A Gemini API key

Install dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Start the app:

```powershell
python main.py
```

The first launch opens the setup wizard to pick your theme, enter your Gemini API key with Chat and Code models, then choose your microphone, hotkey, and personality.

## Building the executable

Install PyInstaller, then build the windowed one-file release:

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --clean GD_Assistant-v0.8-BETA.spec
```

The finished build is created at:

```text
dist\GD_Assistant-v0.8-BETA.exe
```

## Development

Qt (PySide6) is the default desktop on `main`. v0.8-BETA uses Qt for setup, permissions, Settings and the system tray. Terminal setup has a console fallback if Qt is unavailable. See [Build](BUILD.md), [Testing](TESTING.md), [Known issues](KNOWN_ISSUES.md), [Roadmap](ROADMAP.md) and [Handover](HANDOVER.md).

## License

GD Assistant is available under the [MIT License](LICENSE). Third-party components retain their own licenses.
