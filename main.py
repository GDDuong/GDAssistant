"""GD Assistant: a local Windows chat assistant with a safe tool allowlist."""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import os
import re
import sys
import threading
import multiprocessing
from pathlib import Path
from typing import Any, Callable
import atexit
import glob
import tempfile
import time

from gd_core.chat_models import thinking_config, valid_effort
from gd_core.attachments import display_summary, prepare_chat_message
from gd_core.conversations import ConversationStore
from gd_core.skills import SkillManager
from gd_core.translations import CHAT_ACTIONS, get_text
from ui_tk.mdrender import strip_markdown
from ui_tk.themes import get_theme, is_hex_color
from ui_tk.tray import TrayDaemon

from gd_core.local_tools import (
    BLOCKED_HOTKEYS,
    close_app,
    forget_info,
    get_all_memory,
    get_current_time,
    get_system_stats,
    load_memory,
    open_app,
    open_file,
    open_url,
    remember_info,
    search_files,
    take_screenshot,
    click_at,
    type_text,
    press_key,
    scroll_screen,
    confirm_action,
    set_timer,
    cancel_timer,
    list_windows,
    focus_window,
    minimize_all,
    write_local_file,
    read_local_file,
    search_and_read_webpage,
    get_clipboard,
    set_clipboard,
    media_control,
    get_battery_status,
    get_active_window,
)

APP_NAME = "GD Assistant"
APP_VERSION = "v0.7.2-BETA"
_active_root = None
_ui_mode = "chat"
_mutex_handle = None

DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_CODE_MODEL = "gemini-3.5-flash-lite"
DEFAULT_HOTKEY = "ctrl+alt+g"
DEFAULT_VOICE_HOTKEY = "ctrl+alt+v"
DEFAULT_CODE_HOTKEY = "ctrl+alt+c"
DEFAULT_WAKE_PHRASE = "hey assistant"
DEFAULT_LANGUAGE = "en"
DEFAULT_PERSONALITY = ""
DEFAULT_THEME = "light"
COMMON_GEMINI_MODELS = (
    "gemini-4-hydrogen",
    "gemini-4-argon",
    "gemini-4-neon",
    "gemini-4-carbon",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.1-pro-preview",
    "gemini-3-flash-preview",
    "gemini-2.5-flash-lite",
)

def get_system_instruction(personality: str) -> str:
    base = (
        "You are GD Assistant, a helpful personal Windows desktop assistant. "
        "You may use your approved local tools when requested: open_app, close_app, "
        "get_system_stats, search_files, open_url, get_current_time, remember_info, "
        "forget_info, get_all_memory, open_file, take_screenshot, click_at, type_text, "
        "press_key, scroll_screen, set_timer, cancel_timer, list_windows, focus_window, "
        "minimize_all, write_local_file, read_local_file, search_web, get_clipboard, "
        "set_clipboard, media_control, get_battery_status, and get_active_window. "
        "Never claim to have performed a computer action unless the tool result confirms it. "
        "The local tool result is authoritative: if its status is SUCCESS, say the action succeeded; "
        "if FAILURE, report that it failed. "
        "When identifying click targets from screenshots, always output coordinates "
        "using a normalized 0 to 1000 integer scale (where x=0, y=0 is top-left and x=1000, y=1000 is bottom-right). "
        "Keep responses concise, conversational, and under 2-3 sentences when possible. "
        "Each user message begins with a source tag: [TEXT] means it was typed in the chat box, "
        "[VOICE] means it was spoken through the microphone. "
        "Use GitHub-flavored markdown formatting (bold, italics, lists, headings, code blocks, links) "
        "ONLY when the message begins with [TEXT], because typed replies are displayed on screen. "
        "When the message begins with [VOICE] or has no tag, reply in plain conversational text with "
        "absolutely no markdown formatting, so it sounds natural when spoken aloud."
    )
    if personality and personality.strip():
        base += f"\n\nUser's Custom Persona/Instructions:\n{personality.strip()}"
    return base

MAX_TOOL_ROUNDS = 12
DEBUG_CONSOLE = False

TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {
        "name": "open_app",
        "description": "Opens one approved Windows app. Only use when the user explicitly asks to open an app.",
        "parameters": {
            "type": "object",
            "properties": {
                "app_name": {"type": "string", "description": "The requested app name, for example 'Notepad'."}
            },
            "required": ["app_name"],
        },
    },
    {
        "name": "close_app",
        "description": "Closes one running approved Windows app. Only use when the user explicitly asks to close an app.",
        "parameters": {
            "type": "object",
            "properties": {
                "app_name": {"type": "string", "description": "The app to close, for example 'Notepad'."}
            },
            "required": ["app_name"],
        },
    },
    {
        "name": "get_system_stats",
        "description": "Reports current CPU, memory, and disk usage on the user's PC.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "search_files",
        "description": "Searches file names inside the user's home folder for a text query.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Text to search for within file names."}
            },
            "required": ["query"],
        },
    },
    {
        "name": "open_url",
        "description": "Opens an http or https URL in the user's default browser.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "An absolute https:// or https:// URL."}
            },
            "required": ["url"],
        },
    },
    {
        "name": "get_current_time",
        "description": "Returns the current local date and time.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "remember_info",
        "description": "Saves a piece of key-value information into persistent local memory.",
        "parameters": {
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "Short topic name (e.g. 'favorite_browser', 'nickname')."},
                "value": {"type": "string", "description": "The information to remember."},
            },
            "required": ["key", "value"],
        },
    },
    {
        "name": "forget_info",
        "description": "Deletes a specific key from local memory when requested by the user.",
        "parameters": {
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "The memory key to delete."}
            },
            "required": ["key"],
        },
    },
    {
        "name": "get_all_memory",
        "description": "Lists all key-value entries stored in local persistent memory.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "open_file",
        "description": "Opens a local file or directory using the default Windows application.",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "The absolute path to the local file or folder to open."}
            },
            "required": ["file_path"],
        },
    },
    {
        "name": "take_screenshot",
        "description": "Captures the user's primary monitor display.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "click_at",
        "description": "Clicks the mouse at a target location on screen. Always use normalized coordinates (0-1000).",
        "parameters": {
            "type": "object",
            "properties": {
                "x": {"type": "integer", "description": "Normalized X location (0 = far left, 1000 = far right)."},
                "y": {"type": "integer", "description": "Normalized Y location (0 = top edge, 1000 = bottom edge)."},
                "button": {"type": "string", "description": "Mouse button: 'left', 'right', or 'middle'. Default is 'left'."},
                "clicks": {"type": "integer", "description": "Number of clicks (1 for single click, 2 for double click)."},
            },
            "required": ["x", "y"],
        },
    },
    {
        "name": "type_text",
        "description": "Simulates keyboard keystrokes to type text directly into active focus.",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "The target text string to type out."}
            },
            "required": ["text"],
        },
    },
    {
        "name": "press_key",
        "description": "Presses an individual key (e.g., 'enter', 'esc', 'space') or a shortcut combination (e.g., 'ctrl+c', 'alt+tab').",
        "parameters": {
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "Key identifier or shortcut string."}
            },
            "required": ["key"],
        },
    },
    {
        "name": "scroll_screen",
        "description": "Scrolls primary display vertically. Positive integers scroll UP; negative integers scroll DOWN.",
        "parameters": {
            "type": "object",
            "properties": {
                "amount": {"type": "integer", "description": "Scroll distance units (e.g. -300 to scroll down, 300 to scroll up)."}
            },
            "required": ["amount"],
        },
    },
    {
        "name": "set_timer",
        "description": "Starts a countdown timer that beeps and shows a popup when it finishes. Use for requests like 'set a timer for 10 minutes' or 'remind me in 30 seconds'.",
        "parameters": {
            "type": "object",
            "properties": {
                "seconds": {"type": "number", "description": "Countdown length in seconds (1 to 86400)."},
                "label": {"type": "string", "description": "Short name for the timer, e.g. 'tea' or 'meeting'."},
            },
            "required": ["seconds"],
        },
    },
    {
        "name": "cancel_timer",
        "description": "Cancels a running timer by its label.",
        "parameters": {
            "type": "object",
            "properties": {
                "label": {"type": "string", "description": "The timer label given when it was created."}
            },
            "required": ["label"],
        },
    },
    {
        "name": "list_windows",
        "description": "Lists the titles of all open windows on the desktop.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "focus_window",
        "description": "Brings an open window to the front (restores it if minimized), matched by a snippet of its title.",
        "parameters": {
            "type": "object",
            "properties": {
                "title_match": {"type": "string", "description": "Case-insensitive snippet of the window title, e.g. 'Notepad' or 'report.txt'."}
            },
            "required": ["title_match"],
        },
    },
    {
        "name": "minimize_all",
        "description": "Minimizes every open window except GD Assistant itself (like pressing Show Desktop).",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "write_local_file",
        "description": "Saves text to a file inside the user's home folder. Use for 'write this to a file', notes, or quick drafts.",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "Absolute path under the user's home directory."},
                "content": {"type": "string", "description": "The text to write."},
                "append": {"type": "boolean", "description": "True adds to the end of the file; default false replaces it."},
            },
            "required": ["file_path", "content"],
        },
    },
    {
        "name": "read_local_file",
        "description": "Reads a text file inside the user's home folder and returns its contents. Use for 'what does my file say' requests.",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "Absolute path under the user's home directory."}
            },
            "required": ["file_path"],
        },
    },
    {
        "name": "search_web",
        "description": "Searches the web for a query, opens the top result, and returns a text summary of that page.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The search query, e.g. 'latest python release date'."}
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_clipboard",
        "description": "Returns the current text content of the clipboard.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "set_clipboard",
        "description": "Copies text to the clipboard, replacing its current content. Use for 'copy this' requests.",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "The text to copy to the clipboard."}
            },
            "required": ["text"],
        },
    },
    {
        "name": "media_control",
        "description": "Controls media playback and system volume: play_pause, next, previous, volume_up, volume_down, or mute.",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "description": "One of: play_pause, next, previous, volume_up, volume_down, mute."}
            },
            "required": ["action"],
        },
    },
    {
        "name": "get_battery_status",
        "description": "Reports battery percentage and charging state; says so clearly on desktops without a battery.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "get_active_window",
        "description": "Returns the title of the window that currently has focus.",
        "parameters": {"type": "object", "properties": {}},
    },
]

def _confirm_chat_action(prompt: str, stop_event: threading.Event | None, decision=None) -> bool:
    # The user can press Stop while the confirmation dialog is open.
    if stop_event and stop_event.is_set():
        return False
    if _active_root is not None:
        allowed = _qt_service is not None and _qt_service.request_chat_permission(prompt, stop_event)
    else:
        allowed = confirm_action(prompt)
    if stop_event and stop_event.is_set():
        return False
    if decision:
        decision(allowed)
    return allowed


def _press_chat_key(args: dict[str, Any], stop_event: threading.Event | None = None, decision=None) -> dict[str, str]:
    key = str(args.get("key", ""))
    normalized = "".join(key.lower().split())
    if normalized not in BLOCKED_HOTKEYS and any(combo in normalized for combo in ("alt+f4", "ctrl+w")):
        if not _confirm_chat_action(f"Execute shortcut '{key}'?", stop_event, decision):
            return {"status": "FAILURE", "message": "User blocked key action via security modal."}
    return press_key(key)


TOOL_REGISTRY: dict[str, Callable[..., dict[str, Any]]] = {
    "open_app": lambda args: open_app(args.get("app_name")),
    "close_app": lambda args, stop_event=None, decision=None: (
        close_app(args.get("app_name"))
        if _confirm_chat_action(f"Close application '{args.get('app_name')}'?", stop_event, decision)
        else {"status": "FAILURE", "message": "User blocked this action via security modal."}
    ),
    "get_system_stats": lambda _args: get_system_stats(),
    "search_files": lambda args: search_files(args.get("query")),
    "open_url": lambda args: open_url(args.get("url")),
    "get_current_time": lambda _args: get_current_time(),
    "remember_info": lambda args: remember_info(args.get("key", ""), args.get("value", "")),
    "forget_info": lambda args: forget_info(args.get("key", "")),
    "get_all_memory": lambda _args: get_all_memory(),
    "open_file": lambda args: open_file(args.get("file_path", "")),
    "take_screenshot": lambda _args: take_screenshot(),
    "click_at": lambda args: click_at(
        int(args.get("x", 0)),
        int(args.get("y", 0)),
        str(args.get("button", "left")),
        int(args.get("clicks", 1)),
    ),
    "type_text": lambda args: type_text(str(args.get("text", ""))),
    "press_key": _press_chat_key,
    "scroll_screen": lambda args: scroll_screen(int(args.get("amount", 0))),
    "set_timer": lambda args: set_timer(args.get("seconds"), str(args.get("label", ""))),
    "cancel_timer": lambda args: cancel_timer(str(args.get("label", ""))),
    "list_windows": lambda _args: list_windows(),
    "focus_window": lambda args: focus_window(str(args.get("title_match", ""))),
    "minimize_all": lambda _args, stop_event=None, decision=None: (
        minimize_all()
        if _confirm_chat_action("Minimize all open windows?", stop_event, decision)
        else {"status": "FAILURE", "message": "User blocked this action via security modal."}
    ),
    "write_local_file": lambda args: write_local_file(
        str(args.get("file_path", "")),
        str(args.get("content", "")),
        bool(args.get("append", False)),
    ),
    "read_local_file": lambda args: read_local_file(str(args.get("file_path", ""))),
    "search_web": lambda args: search_and_read_webpage(str(args.get("query", ""))),
    "get_clipboard": lambda _args: get_clipboard(),
    "set_clipboard": lambda args: set_clipboard(str(args.get("text", ""))),
    "media_control": lambda args: media_control(str(args.get("action", ""))),
    "get_battery_status": lambda _args: get_battery_status(),
    "get_active_window": lambda _args: get_active_window(),
}

def get_audio_save_path() -> Path:
    return Path(tempfile.gettempdir()) / "gd_assistant_recording.wav"

def check_single_instance() -> bool:
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.windll.kernel32
    mutex_name = "Global\\GDAssistant_SingleInstance_Mutex"
    global _mutex_handle
    _mutex_handle = kernel32.CreateMutexW(None, False, mutex_name)
    if kernel32.GetLastError() == 183:
        return False
    return True

def get_app_dir() -> Path:
    app_dir = Path(os.getenv("APPDATA", os.path.expanduser("~"))) / "GD Assistant"
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir

CONFIG_PATH = get_app_dir() / "config.json"
API_CONFIG_PATH = get_app_dir() / "api.json"

def hide_console_window() -> None:
    if sys.platform == "win32":
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)

def log_debug(message: str) -> None:
    if DEBUG_CONSOLE:
        print(message, flush=True)

def _read_json_dict(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}

def load_app_config() -> dict[str, Any]:
    from gd_core.code_settings import normalize_code_settings

    config = {
        "model": DEFAULT_MODEL,
        "code_model": DEFAULT_CODE_MODEL,
        "startup_view": "new_chat",
        "last_opened": "",
        "show_context_meter": True,
        "thinking_effort": "default",
        "share_chat_code_model": True,
        "theme": DEFAULT_THEME,
        "accent_color": "",
        "hotkey": DEFAULT_HOTKEY,
        "hotkey_voice": DEFAULT_VOICE_HOTKEY,
        "hotkey_code": DEFAULT_CODE_HOTKEY,
        "language": DEFAULT_LANGUAGE,
        "voice_device": None,
        "wake_word_enabled": False,
        "wake_phrase": DEFAULT_WAKE_PHRASE,
        "voice_orb_enabled": True,
        # 0.93 ≈ the shipped glass look (alpha ~237); 1.0 = fully opaque.
        "window_opacity": 0.93,
        "maximize_opaque": True,
        "personality": DEFAULT_PERSONALITY
    }
    config.update(_read_json_dict(CONFIG_PATH))
    config["code_mode"] = normalize_code_settings(config.get("code_mode"))
    return config

def save_app_config(config_data: dict[str, Any]) -> None:
    current = load_app_config()
    current.update(config_data)
    CONFIG_PATH.write_text(json.dumps(current, indent=4), encoding="utf-8")


_qt_service = None
_qt_lock = threading.Lock()
_orb_expanded = False


def _orb_raise_main_window() -> None:
    """Clicking a truncated answer pill expands into the chat window."""
    service = get_qt_service()
    if service is None:
        return
    if not service.chat_raise():
        service.chat_op("show")


def wire_orb_expand(orb) -> None:
    """Connect the pill's expandRequested exactly once (per voice turn)."""
    global _orb_expanded
    if orb is None or _orb_expanded:
        return
    _orb_expanded = True
    try:
        orb.on_expand(_orb_raise_main_window)
    except Exception:
        pass


class ControllerLoop:
    """Serialize controller callbacks on the launcher thread, separate from Qt.

    Worker threads post chunks and completion in order. No hidden window or second GUI toolkit is needed.
    """
    def __init__(self):
        self.loop = asyncio.new_event_loop()

    def after(self, delay_ms, callback):
        if delay_ms:
            return self.loop.call_later(delay_ms / 1000, callback)
        return self.loop.call_soon_threadsafe(callback)

    def mainloop(self):
        try:
            self.loop.run_forever()
        finally:
            self.loop.close()

    def destroy(self):
        if self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)
        else:
            self.loop.close()


MenuItems = list[tuple[str, Callable | None] | None]


def menu_descriptors(menu: MenuItems) -> list[dict[str, Any]]:
    """Only plain display data crosses to the Qt popup."""
    return [
        {"separator": True} if item is None else {"label": item[0], "enabled": item[1] is not None}
        for item in menu
    ]


def invoke_menu_item(menu: MenuItems, index: int) -> None:
    if 0 <= index < len(menu):
        item = menu[index]
        if item is not None and item[1] is not None:
            item[1]()


def _system_reduced_motion() -> bool:
    """Report whether the user disabled Windows animations (accessibility).

    Honors the classic "Show animations in Windows" (SPI_GETANIMATION) and the
    Windows 11 "Animation effects" toggle (SPI_GETCLIENTAREAANIMATION). Any
    failure falls back to False, preserving the prior animated behaviour.
    """
    if os.name != "nt":
        return False
    try:
        class _ANIMATIONINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("iMinAnimate", ctypes.c_int)]

        info = _ANIMATIONINFO()
        info.cbSize = ctypes.sizeof(info)
        client = ctypes.c_int(1)
        user32 = ctypes.windll.user32
        animations_off = bool(user32.SystemParametersInfoW(0x0048, 0, ctypes.byref(info), 0)) and info.iMinAnimate == 0
        client_area_off = bool(user32.SystemParametersInfoW(0x1012, 0, ctypes.byref(client), 0)) and client.value == 0
        return animations_off or client_area_off
    except Exception:
        return False


def get_qt_service(debug_flag: bool = False):
    """Start the shared desktop service on demand."""
    global _qt_service
    with _qt_lock:
        if _qt_service is None:
            try:
                from ui_qt.service import QtUiService

                _qt_service = QtUiService(reduced_motion=_system_reduced_motion())
                log_debug(
                    f"[QT] motion tick {_qt_service.motion_tick_ms} ms (refresh-matched)"
                )
            except Exception as error:
                log_debug(f"[QT] unavailable: {error}")
                return None
        return _qt_service

_hotkey_registry: dict[str, dict[str, Any]] = {}

def register_hotkey(action: str, keys: str, callback) -> bool:
    """Bind (or rebind) a global shortcut for a named action."""
    previous = _hotkey_registry.get(action)
    if previous and previous["handle"] is not None and previous["keys"] == keys:
        previous["callback"] = callback
        return True
    binding = {"keys": keys, "callback": callback}
    try:
        import keyboard
        # keyboard indexes removers by callback too. Keep each binding distinct.
        binding["handle"] = keyboard.add_hotkey(keys, lambda: binding["callback"]())
    except Exception as error:
        if previous is None:
            _hotkey_registry[action] = {"keys": "", "handle": None, "callback": callback}
        log_debug(f"[HOTKEY] Failed to register '{keys}' for '{action}': {error}")
        return False
    if previous and previous["handle"] is not None:
        unregister_hotkey(action)
    _hotkey_registry[action] = binding
    log_debug(f"[HOTKEY] Registered '{keys}' for '{action}'")
    return True

def unregister_hotkey(action: str) -> None:
    entry = _hotkey_registry.pop(action, None)
    if entry is None:
        return
    log_debug(f"[HOTKEY] Unregistered '{entry['keys']}' from '{action}'")
    try:
        import keyboard
        keyboard.remove_hotkey(entry["handle"])
    except Exception:
        pass

def update_hotkey(action: str, keys: str) -> bool:
    """Re-point an already-bound action at a new key combination."""
    entry = _hotkey_registry.get(action)
    if entry is None:
        return False
    if entry["keys"] == keys and entry["handle"] is not None:
        return True
    log_debug(f"[HOTKEY] Rebinding '{action}': '{entry['keys']}' -> '{keys}'")
    return register_hotkey(action, keys, entry["callback"])


def get_code_model(config: dict[str, Any], chat_model: str) -> str:
    """Select the configured code model, optionally sharing the chat model."""
    if config.get("share_chat_code_model", True):
        return chat_model
    return str(config.get("code_model", DEFAULT_CODE_MODEL)).strip() or DEFAULT_CODE_MODEL

def get_api_key() -> str:
    environment_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if environment_key:
        return environment_key
    key = _read_json_dict(API_CONFIG_PATH).get("gemini_api_key", "")
    return key.strip() if isinstance(key, str) else ""

def save_api_key(api_key: str) -> None:
    config_data = _read_json_dict(API_CONFIG_PATH)
    config_data["gemini_api_key"] = api_key.strip()
    API_CONFIG_PATH.write_text(json.dumps(config_data, indent=4), encoding="utf-8")

def apply_combobox_style(window_root: Any, palette: dict[str, str]) -> None:
    """Style editable Combobox controls and their popup lists on Windows."""
    from tkinter import ttk

    style = ttk.Style(window_root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure(
        "GDAssistant.TCombobox",
        fieldbackground=palette["input"],
        background=palette["button"],
        foreground=palette["foreground"],
        arrowcolor=palette["foreground"],
        bordercolor=palette["border"],
        lightcolor=palette["border"],
        darkcolor=palette["border"],
    )
    style.map(
        "GDAssistant.TCombobox",
        fieldbackground=[("disabled", palette["panel"]), ("readonly", palette["input"])],
        foreground=[("disabled", palette["muted"])],
        selectbackground=[("readonly", palette["accent"])],
        selectforeground=[("readonly", "#ffffff")],
    )
    window_root.option_add("*TCombobox*Listbox.background", palette["panel"])
    window_root.option_add("*TCombobox*Listbox.foreground", palette["foreground"])
    window_root.option_add("*TCombobox*Listbox.selectBackground", palette["accent"])
    window_root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

def open_wizard_window(title: str, geometry: str, theme: str) -> tuple[Any, dict[str, str]]:
    """Create one themed setup-wizard window and return it with its palette."""
    import tkinter as tk

    palette = get_theme(theme)
    root = tk.Tk()
    root.title(title)
    root.geometry(geometry)
    root.resizable(False, False)
    root.configure(padx=20, pady=20, bg=palette["background"])
    apply_combobox_style(root, palette)
    return root, palette

def run_setup_wizard_lang() -> str | None:
    """Wizard Step 0: Language Selection."""
    import tkinter as tk
    result = {"lang": None, "success": False}

    root, colors = open_wizard_window(get_text("wizard_lang_title", "en"), "400x200", "light")

    label_options = {"bg": colors["background"], "fg": colors["foreground"]}
    tk.Label(root, text=get_text("wizard_lang_heading", "en"), font=("Arial", 14, "bold"), **label_options).pack(anchor="w", pady=(0, 5))
    tk.Label(root, text=get_text("wizard_lang_sub", "en"), font=("Arial", 9), **label_options).pack(anchor="w", pady=(0, 15))

    def on_select(lang_code):
        result["lang"] = lang_code
        result["success"] = True
        root.destroy()

    tk.Button(root, text="English", command=lambda: on_select("en"), bg=colors["accent"], fg="#ffffff", activebackground=colors["accent_active"], activeforeground="#ffffff", width=20).pack(pady=5)
    tk.Button(root, text="Tiếng Việt", command=lambda: on_select("vi"), bg=colors["accent"], fg="#ffffff", activebackground=colors["accent_active"], activeforeground="#ffffff", width=20).pack(pady=5)

    root.mainloop()
    return result["lang"] if result["success"] else None

def run_setup_wizard_step1(lang: str, theme: str = DEFAULT_THEME) -> tuple[str, str, str, bool] | None:
    """Wizard Step 2: Input API key and choose the chat/code models."""
    import tkinter as tk
    from tkinter import messagebox
    from tkinter import ttk
    result = {"key": "", "model": DEFAULT_MODEL, "code_model": DEFAULT_CODE_MODEL, "share": True, "success": False}

    root, colors = open_wizard_window(get_text("wizard_step1_title", lang), "460x400", theme)

    label_options = {"bg": colors["background"], "fg": colors["foreground"]}
    entry_options = {
        "bg": colors["input"],
        "fg": colors["foreground"],
        "insertbackground": colors["foreground"],
        "highlightbackground": colors["border"],
        "highlightcolor": colors["accent"],
    }

    tk.Label(root, text=get_text("wizard_step1_heading", lang), font=("Arial", 14, "bold"), **label_options).pack(anchor="w", pady=(0, 5))
    tk.Label(root, text=get_text("wizard_step1_sub", lang), font=("Arial", 9), **label_options).pack(anchor="w", pady=(0, 10))

    tk.Label(root, text=get_text("api_key_label", lang), font=("Arial", 9, "bold"), **label_options).pack(anchor="w")
    entry_box = tk.Entry(root, width=52, show="*", **entry_options)
    entry_box.pack(anchor="w", pady=(3, 10))
    entry_box.focus_set()

    tk.Label(root, text=get_text("chat_model_label", lang), font=("Arial", 9, "bold"), **label_options).pack(anchor="w")
    model_entry = ttk.Combobox(root, width=52, values=COMMON_GEMINI_MODELS, state="normal", style="GDAssistant.TCombobox")
    model_entry.set(DEFAULT_MODEL)
    model_entry.pack(anchor="w", pady=(3, 6))

    share_var = tk.BooleanVar(value=True)
    share_check = tk.Checkbutton(
        root,
        text=get_text("share_models_label", lang),
        variable=share_var,
        bg=colors["background"],
        fg=colors["foreground"],
        activebackground=colors["background"],
        activeforeground=colors["foreground"],
        selectcolor=colors["input"],
        justify=tk.LEFT,
        wraplength=420,
    )
    share_check.pack(anchor="w", pady=(0, 6))

    tk.Label(root, text=get_text("code_model_label", lang), font=("Arial", 9, "bold"), **label_options).pack(anchor="w")
    code_model_entry = ttk.Combobox(root, width=52, values=COMMON_GEMINI_MODELS, state="normal", style="GDAssistant.TCombobox")
    code_model_entry.set(DEFAULT_CODE_MODEL)
    code_model_entry.pack(anchor="w", pady=(3, 15))

    def update_code_model_state() -> None:
        code_model_entry.configure(state=tk.DISABLED if share_var.get() else "normal")

    share_check.configure(command=update_code_model_state)
    update_code_model_state()

    def on_confirm():
        entered_key = entry_box.get().strip()
        if not entered_key:
            messagebox.showerror("Error", get_text("err_empty_key", lang), parent=root)
            return
        result["key"] = entered_key
        result["model"] = model_entry.get().strip() or DEFAULT_MODEL
        result["code_model"] = code_model_entry.get().strip() or DEFAULT_CODE_MODEL
        result["share"] = share_var.get()
        result["success"] = True
        root.destroy()

    tk.Button(
        root,
        text=get_text("btn_next", lang),
        command=on_confirm,
        bg=colors["accent"],
        fg="#ffffff",
        activebackground=colors["accent_active"],
        activeforeground="#ffffff",
        width=16,
    ).pack(anchor="e")
    root.mainloop()
    if not result["success"]:
        return None
    return (result["key"], result["model"], result["code_model"], result["share"])

def run_setup_wizard_theme(lang: str) -> str | None:
    """Wizard Step 1: Pick the interface theme."""
    import tkinter as tk
    result = {"theme": DEFAULT_THEME, "success": False}

    root, colors = open_wizard_window(get_text("wizard_prefs_title", lang), "400x240", "light")

    label_options = {"bg": colors["background"], "fg": colors["foreground"]}
    tk.Label(root, text=get_text("wizard_prefs_heading", lang), font=("Arial", 14, "bold"), **label_options).pack(anchor="w", pady=(0, 5))
    tk.Label(root, text=get_text("wizard_prefs_sub", lang), font=("Arial", 9), **label_options).pack(anchor="w", pady=(0, 15))

    def on_select(choice: str) -> None:
        result["theme"] = choice
        result["success"] = True
        root.destroy()

    # Light is the recommended default, so it leads and takes initial focus.
    light_btn = tk.Button(root, text=get_text("appearance_light", lang), command=lambda: on_select("light"), bg=colors["accent"], fg="#ffffff", activebackground=colors["accent_active"], activeforeground="#ffffff", width=20)
    light_btn.pack(pady=5)
    light_btn.focus_set()
    tk.Button(root, text=get_text("appearance_dark", lang), command=lambda: on_select("dark"), bg=colors["accent"], fg="#ffffff", activebackground=colors["accent_active"], activeforeground="#ffffff", width=20).pack(pady=5)
    tk.Button(root, text=get_text("appearance_oled", lang), command=lambda: on_select("oled"), bg=colors["accent"], fg="#ffffff", activebackground=colors["accent_active"], activeforeground="#ffffff", width=20).pack(pady=5)

    root.bind("<Return>", lambda _event: on_select("light"))
    root.mainloop()
    return result["theme"] if result["success"] else None

def run_setup_wizard_step2(lang: str, theme: str = DEFAULT_THEME) -> tuple[str, int | None] | None:
    """Wizard Step 3: Choose the microphone and configure keybinds."""
    import tkinter as tk
    from tkinter import ttk
    hotkey_holder = {"hotkey": DEFAULT_HOTKEY, "device": None, "success": False}

    root, colors = open_wizard_window(get_text("wizard_step2_title", lang), "460x300", theme)

    label_options = {"bg": colors["background"], "fg": colors["foreground"]}
    entry_options = {
        "bg": colors["input"],
        "fg": colors["foreground"],
        "insertbackground": colors["foreground"],
        "highlightbackground": colors["border"],
        "highlightcolor": colors["accent"],
    }

    tk.Label(root, text=get_text("wizard_step2_heading", lang), font=("Arial", 14, "bold"), **label_options).pack(anchor="w", pady=(0, 5))
    tk.Label(root, text=get_text("wizard_step2_sub", lang), font=("Arial", 9), **label_options).pack(anchor="w", pady=(0, 15))

    from gd_core.voice import get_input_devices

    tk.Label(root, text=get_text("settings_mic_label", lang), font=("Arial", 9, "bold"), **label_options).pack(anchor="w")
    mic_devices = get_input_devices()
    mic_values = [get_text("mic_default_option", lang)] + [name for _, name in mic_devices]
    mic_entry = ttk.Combobox(root, width=52, values=mic_values, state="readonly", style="GDAssistant.TCombobox")
    mic_position = 0
    stored_device = load_app_config().get("voice_device")
    for position, (device_index, _) in enumerate(mic_devices, start=1):
        if device_index == stored_device:
            mic_position = position
            break
    mic_entry.current(mic_position)
    mic_entry.pack(anchor="w", pady=(3, 10))

    tk.Label(root, text=get_text("hotkey_label", lang), font=("Arial", 9, "bold"), **label_options).pack(anchor="w")
    hotkey_entry = tk.Entry(root, width=52, **entry_options)
    hotkey_entry.insert(0, DEFAULT_HOTKEY)
    hotkey_entry.pack(anchor="w", pady=(3, 20))
    hotkey_entry.focus_set()

    def on_save():
        mic_choice = mic_entry.current()
        val = hotkey_entry.get().strip()
        if not val or val == DEFAULT_HOTKEY:
            val = DEFAULT_HOTKEY
        hotkey_holder["hotkey"] = val
        hotkey_holder["device"] = None if mic_choice <= 0 else mic_devices[mic_choice - 1][0]
        hotkey_holder["success"] = True
        root.destroy()

    tk.Button(
        root,
        text=get_text("btn_next", lang),
        command=on_save,
        bg=colors["accent"],
        fg="#ffffff",
        activebackground=colors["accent_active"],
        activeforeground="#ffffff",
        width=16,
    ).pack(anchor="e")
    root.mainloop()
    return (hotkey_holder["hotkey"], hotkey_holder["device"]) if hotkey_holder["success"] else None

def run_setup_wizard_step3(lang: str, theme: str = DEFAULT_THEME) -> str | None:
    """Wizard Step 4: Configure Custom Personality."""
    import tkinter as tk
    result = {"personality": "", "success": False}

    root, colors = open_wizard_window(get_text("wizard_step3_title", lang), "460x320", theme)

    label_options = {"bg": colors["background"], "fg": colors["foreground"]}
    entry_options = {
        "bg": colors["input"],
        "fg": colors["foreground"],
        "insertbackground": colors["foreground"],
        "highlightbackground": colors["border"],
        "highlightcolor": colors["accent"],
    }

    tk.Label(root, text=get_text("wizard_step3_heading", lang), font=("Arial", 14, "bold"), **label_options).pack(anchor="w", pady=(0, 5))
    tk.Label(root, text=get_text("wizard_step3_sub", lang), font=("Arial", 9), justify="left", **label_options).pack(anchor="w", pady=(0, 15))

    tk.Label(root, text=get_text("personality_label", lang), font=("Arial", 9, "bold"), **label_options).pack(anchor="w")
    pers_text = tk.Text(root, height=5, width=52, **entry_options)
    pers_text.pack(anchor="w", pady=(3, 15))
    pers_text.focus_set()

    def on_finish():
        result["personality"] = pers_text.get("1.0", tk.END).strip()
        result["success"] = True
        root.destroy()

    tk.Button(
        root,
        text=get_text("btn_finish", lang),
        command=on_finish,
        bg=colors["accent"],
        fg="#ffffff",
        activebackground=colors["accent_active"],
        activeforeground="#ffffff",
        width=16,
    ).pack(anchor="e")
    root.mainloop()
    return result["personality"] if result["success"] else None

def load_client(api_key: str) -> Any:
    try:
        from google import genai
    except ImportError as error:
        raise RuntimeError("Missing dependency. Run: python -m pip install -r requirements.txt") from error
    return genai.Client(api_key=api_key)

def execute_tool_call(name: str, arguments: dict[str, Any], stop_event: threading.Event | None = None, decision=None) -> dict[str, Any]:
    handler = TOOL_REGISTRY.get(name)
    if handler is None:
        result = {"status": "FAILURE", "message": f"Tool '{name}' is not approved."}
    else:
        try:
            if stop_event is not None and stop_event.is_set():
                return {"status": "FAILURE", "message": "Request stopped."}
            if name in {"close_app", "press_key", "minimize_all"}:
                result = handler(arguments, stop_event=stop_event, decision=decision)
            else:
                result = handler(arguments)
        except Exception as error:
            log_debug(f"[TOOL ERROR] Exception during '{name}': {type(error).__name__}")
            result = {"status": "FAILURE", "message": f"'{name}' failed unexpectedly."}

    return result

def _response_parts(item: Any) -> list[Any]:
    candidates = getattr(item, "candidates", None) or []
    content = getattr(candidates[0], "content", None) if candidates else None
    return list(getattr(content, "parts", None) or [])

class ChatStreamInterrupted(RuntimeError):
    """The provider stopped after partial output. Do not retry the turn."""


# Concurrent chats share Windows input, memory and a single screenshot file.
# Hold the lock through result capture, never through a provider request.
_chat_tool_lock = threading.Lock()


def _run_chat_tool(name, arguments, stop_event, on_activity):
    # Report allowlisted names and outcomes only. Never send arguments or results to the status UI.
    label = name if name in TOOL_REGISTRY else "unknown"
    if on_activity:
        on_activity("running_tool", label)
    started = time.perf_counter()
    blocked = label == "unknown" or (
        name == "press_key" and "".join(str(arguments.get("key", "")).lower().split()) in BLOCKED_HOTKEYS
    )

    def decision(allowed):
        nonlocal blocked
        blocked = not allowed
        if allowed and on_activity:
            on_activity("tool_approved", label)

    result = execute_tool_call(name, arguments, stop_event, decision=decision)
    elapsed = time.perf_counter() - started
    log_debug(f"[TIMING] Tool {label}: {elapsed:.3f}s")
    if on_activity:
        outcome = "tool_success" if result.get("status") == "SUCCESS" else "tool_failed"
        if blocked:
            outcome = "tool_blocked"
        elif stop_event and stop_event.is_set() and outcome != "tool_success":
            outcome = "tool_stopped"
        on_activity(outcome, label, elapsed)
    return result


def send_message_with_tools(
    client: Any,
    model: str,
    config: Any,
    history: list[Any],
    on_text: Callable[[str], None] | None = None,
    stop_event: threading.Event | None = None,
    on_usage: Callable[[int], None] | None = None,
    on_activity: Callable | None = None,
) -> str:
    from google.genai import types

    streamed_pieces: list[str] = []
    turn_contents = list(history)

    def stopped() -> bool:
        return stop_event is not None and stop_event.is_set()

    def emit_text(text: str) -> None:
        if not text:
            return
        streamed_pieces.append(text)
        if on_text is not None:
            on_text(text)

    def stream_round() -> tuple[list[Any], bool]:
        parts: list[Any] = []
        # Read memory for each request, including continuations after memory tools.
        memory_prompt = "" if config.tools is None else (
            f"\n\nCurrent Local Persistent Memory (%APPDATA%/GD Assistant/memory.json):\n{json.dumps(load_memory(), indent=2)}\n"
            "Use 'remember_info' to save new details, 'forget_info' to remove details, and 'get_all_memory' to inspect memory."
        )
        request_config = config.model_copy(update={"system_instruction": config.system_instruction + memory_prompt})
        if stopped():
            return [], True

        writing = False

        def collect(chunk):
            nonlocal writing
            usage = getattr(chunk, "usage_metadata", None)
            prompt = getattr(usage, "prompt_token_count", None)
            if on_usage and prompt is not None:
                on_usage(prompt + (getattr(usage, "candidates_token_count", None) or 0))
            for part in _response_parts(chunk):
                parts.append(part)
                text = getattr(part, "text", None)
                if text and not getattr(part, "thought", False):
                    if not writing and on_activity:
                        on_activity("writing_reply")
                        writing = True
                    emit_text(text)

        try:
            stream = client.models.generate_content_stream(model=model, contents=turn_contents, config=request_config)
            for chunk in stream:
                if stopped():
                    return parts, True
                collect(chunk)
        except Exception as error:
            if stopped():
                return parts, True
            if parts:
                log_debug(f"[GEMINI API] Stream interrupted mid-response: {type(error).__name__}")
                raise ChatStreamInterrupted("Reply interrupted before completion.") from error
            log_debug(f"[GEMINI API] Streaming unavailable ({type(error).__name__}); using standard request.")
            if on_activity:
                on_activity("stream_fallback")
            response = client.models.generate_content(model=model, contents=turn_contents, config=request_config)
            if not stopped():
                collect(response)
        return parts, stopped()

    for round_num in range(1, MAX_TOOL_ROUNDS + 1):
        log_debug(f"[GEMINI API] Sending prompt turn to model ({model}) [Round {round_num}]...")
        started = time.perf_counter()
        if on_activity:
            on_activity("waiting_gemini" if round_num == 1 else "sending_results")
        parts, interrupted = stream_round()
        log_debug(f"[TIMING] Model round {round_num}: {time.perf_counter() - started:.3f}s")
        function_calls = [
            part.function_call for part in parts if getattr(part, "function_call", None) is not None
        ]

        if interrupted:
            # A truncated turn must not carry dangling function calls, or the
            # next request would demand tool responses that never ran.
            safe_parts = [part for part in parts if getattr(part, "function_call", None) is None]
            if safe_parts:
                history.append(types.Content(role="model", parts=safe_parts))
            return "".join(streamed_pieces)

        if function_calls and config.tools is None:
            raise ChatStreamInterrupted("Tools disabled in temporary chats")
        if not function_calls:
            log_debug("[GEMINI API] Received direct text response.")
            history.append(types.Content(role="model", parts=parts))
            text = "".join(
                str(getattr(part, "text", "") or "")
                for part in parts
                if not getattr(part, "thought", False)
            )
            if on_text is not None and streamed_pieces:
                text = "".join(streamed_pieces)
            return text if text.strip() else "I couldn't generate a text response."

        log_debug(f"[GEMINI API] Received {len(function_calls)} function call request(s).")
        round_had_text = any(
            getattr(part, "text", None) and not getattr(part, "thought", False) for part in parts
        )
        if round_had_text:
            emit_text("\n\n")
        result_parts = []
        for tool_call in function_calls:
            if stopped():
                return "".join(streamed_pieces)
            arguments = dict(tool_call.args or {})
            with _chat_tool_lock:
                if stopped():
                    return "".join(streamed_pieces)
                result = _run_chat_tool(tool_call.name, arguments, stop_event, on_activity)
                if stopped():
                    return "".join(streamed_pieces)
                result_parts.append(
                    types.Part(function_response=types.FunctionResponse(
                        id=getattr(tool_call, "id", None),
                        name=tool_call.name,
                        response={"result": result},
                    ))
                )
                if tool_call.name == "take_screenshot" and result.get("status") == "SUCCESS":
                    image_path = result.get("path")
                    if image_path and os.path.exists(image_path):
                        try:
                            with open(image_path, "rb") as image_file:
                                image_bytes = image_file.read()
                            result_parts.append(types.Part.from_bytes(data=image_bytes, mime_type="image/png"))
                            log_debug("[VISION SYSTEM] Attached screenshot to context.")
                        except Exception as error:
                            log_debug(f"[VISION ERROR] Failed to load screenshot: {error}")
        # Keep signed batches intact for this turn. Memory tool arguments and
        # results can contain stale values, so don't replay them on later turns.
        batch = [types.Content(role="model", parts=parts), types.Content(role="user", parts=result_parts)]
        turn_contents.extend(batch)
        if not any(call.name in {"get_all_memory", "remember_info", "forget_info"} for call in function_calls):
            history.extend(batch)
    raise RuntimeError("The assistant requested too many consecutive tool calls.")

class AssistantSession:
    def __init__(
        self,
        client: Any,
        model: str = DEFAULT_MODEL,
        personality: str = "",
        seed_messages: list[dict[str, str]] | None = None,
        skills: list[str] | None = None,
    ) -> None:
        from google.genai import types
        self.client = client
        self.model = model
        self.types = types
        self.effort = "default"
        self.context_tokens = None
        self.skill_manager = SkillManager()
        self.skills = list(skills or [])
        self.base_system_instruction = get_system_instruction(personality)
        self.config = types.GenerateContentConfig(
            system_instruction=self.base_system_instruction + (self.skill_manager.render_active(self.skills) if self.skills else ""),
            tools=[types.Tool(function_declarations=TOOL_DECLARATIONS)],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        self.history: list[Any] = [
            types.Content(
                role="model" if str(message.get("role")) == "assistant" else "user",
                parts=[types.Part(text=str(message.get("content", "")))],
            )
            for message in (seed_messages or [])
        ]

    def update_settings(self, model: str, personality: str) -> None:
        self.model = model
        self.base_system_instruction = get_system_instruction(personality)
        self.set_skills(self.skills)

    def set_skills(self, skills: list[str]) -> None:
        self.skills = list(skills)
        self.config.system_instruction = self.base_system_instruction + (self.skill_manager.render_active(self.skills) if self.skills else "")

    def _mention_block(self, message: str) -> str:
        mentioned = [skill_id for skill_id in self.skill_manager.mentions(message) if skill_id not in self.skills]
        return self.skill_manager.render_active(mentioned) if mentioned else ""

    def ask(self, message: str) -> str:
        return self.ask_stream(message, None)

    def ask_stream(
        self,
        message: str,
        on_text: Callable[[str], None] | None,
        stop_event: threading.Event | None = None,
        extra_parts: list[Any] | None = None,
        on_activity: Callable | None = None,
    ) -> str:
        model = self.model
        self.context_tokens = None
        parts = [self.types.Part(text=message), *(extra_parts or [])]
        self.history.append(self.types.Content(role="user", parts=parts))
        # Only exact, read-only requests can skip both network trips.
        query = message.removeprefix("[TEXT] ").removeprefix("[VOICE] ").strip().casefold().rstrip("?.!")
        quick = {
            "what time is it": "get_current_time", "current time": "get_current_time",
            "what's the time": "get_current_time", "what is the current time": "get_current_time",
            "system stats": "get_system_stats", "show system stats": "get_system_stats",
        }.get(query)
        if quick and self.config.tools and not extra_parts and not self.skills and self.base_system_instruction == get_system_instruction(""):
            if stop_event and stop_event.is_set():
                return ""
            result = _run_chat_tool(quick, {}, stop_event, on_activity)
            if stop_event and stop_event.is_set():
                return ""
            answer = result["message"]
            self.history.append(self.types.Content(role="model", parts=[self.types.Part(text=answer)]))
            if on_text:
                on_text(answer)
            return answer
        turn_config = self.config.model_copy(update={
            "system_instruction": self.config.system_instruction + self._mention_block(message),
        })
        turn_config.thinking_config = thinking_config(model, self.effort)

        def usage(tokens):
            if self.model == model:
                self.context_tokens = tokens

        return send_message_with_tools(
            self.client, model, turn_config, self.history, on_text=on_text, stop_event=stop_event,
            on_usage=usage, on_activity=on_activity,
        )

def chat_loop(client: Any, model: str, personality: str = "") -> None:
    session = AssistantSession(client, model, personality)
    print(f"{APP_NAME} {APP_VERSION} Terminal initialized (Model: {model}). Type '/quit' to exit.\n")
    while True:
        try:
            user_input = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nExiting...")
            sys.exit(0)
        if not user_input:
            continue
        if user_input.lower() in ["/quit", "/exit", "exit", "quit"]:
            sys.exit(0)
        try:
            print(f"GD: {session.ask(user_input)}")
        except Exception as error:
            print(f"GD: Request failed ({type(error).__name__}): {friendly_error(error)}", file=sys.stderr)

def startup_notice(text: str) -> None:
    """Show a blocking warning before the desktop service is running."""
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance() or QApplication([])
        QMessageBox.warning(None, APP_NAME, text)
    except ImportError:
        if sys.platform == "win32":
            ctypes.windll.user32.MessageBoxW(0, text, APP_NAME, 0x30)
        else:
            print(text, file=sys.stderr)


def launch_chat_ui(
    client: Any,
    model: str = DEFAULT_MODEL,
    lang: str = "en",
    personality: str = "",
    theme: str = DEFAULT_THEME,
    start_mode: str = "chat",
    start_dir: str | None = None,
) -> None:
    global _active_root, _ui_mode
    service = get_qt_service()
    if service is None:
        startup_notice(get_text("qt_required_msg", lang))
        return

    session = AssistantSession(client, model, personality)
    prefs = load_app_config()
    effort = valid_effort(model, prefs.get("thinking_effort"))
    show_context = bool(prefs.get("show_context_meter", True))

    def refresh_context():
        session.effort = effort
        tokens = session.context_tokens
        estimated = tokens is None
        if estimated and show_context:
            tokens = sum((len(part.text or "") + 3) // 4
                         for turn in session.history for part in turn.parts or [])
        service.chat_op("context", {
            "visible": show_context, "tokens": tokens or 0, "estimated": estimated,
            "model": model, "effort": effort,
        })

    voice_app: Any = None
    colors = get_theme(theme, load_app_config().get("accent_color"))

    def warm_voice_model() -> None:
        """Preload optional speech components without delaying the interface."""
        try:
            from gd_core.voice import preload_tts_voice, preload_voice_assistant

            # TTS warm-up is quick and network-bound; the Whisper model load
            # is heavier, so it runs right after on the same background worker.
            preload_tts_voice(debug=DEBUG_CONSOLE)
            preload_voice_assistant(debug=DEBUG_CONSOLE)
        except Exception as error:
            log_debug(f"[STT WARNING] Voice preload could not start: {error}")

    # Text Chat and Code Mode remain immediately available while this optional
    # worker imports Faster-Whisper and warms its local model in the background.
    threading.Thread(target=warm_voice_model, daemon=True, name="gd-voice-preload").start()

    root = ControllerLoop()
    _active_root = root
    _ui_mode = "chat"

    hotkey_specs = (
        ("open", "hotkey_label", DEFAULT_HOTKEY),
        ("voice", "hotkey_voice_label", DEFAULT_VOICE_HOTKEY),
        ("code", "hotkey_code_label", DEFAULT_CODE_HOTKEY),
    )

    def apply_settings(values: dict[str, Any]) -> list[str]:
        """Apply the Qt settings payload.
        Returns the hotkey actions whose registration failed."""
        nonlocal model, code_controller, theme, personality, effort, show_context
        new_hotkeys: dict[str, str] = {}
        for action, _label_key, default_value in hotkey_specs:
            key = "hotkey" if action == "open" else f"hotkey_{action}"
            new_hotkeys[action] = str(values.get(key) or "").strip() or default_value
        failed_actions = [
            action for action, keys in new_hotkeys.items()
            if not update_hotkey(action, keys)
        ]
        for action, _, default in hotkey_specs:
            if action in failed_actions:
                new_hotkeys[action] = _hotkey_registry.get(action, {}).get("keys") or default
        log_debug(
            "[SETTINGS] Saved. Hotkeys: "
            + ", ".join(f"{action}={keys}" for action, keys in new_hotkeys.items())
        )
        if failed_actions:
            log_debug(f"[SETTINGS] Hotkey registration failed for: {', '.join(failed_actions)}")
        save_api_key(str(values.get("api_key") or "").strip())
        new_chat_model = str(values.get("model") or "").strip() or DEFAULT_MODEL
        effort = valid_effort(new_chat_model, values.get("thinking_effort"))
        show_context = bool(values.get("show_context_meter", True))
        new_personality = str(values.get("personality") or "").strip()
        new_voice_device = values.get("voice_device")
        new_opacity = max(0.4, min(1.0, float(values.get("window_opacity", 0.93) or 0.93)))
        new_maximize_opaque = bool(values.get("maximize_opaque", True))
        accent_color = str(values.get("accent_color") or "").strip()
        save_app_config({
            "model": new_chat_model,
            "startup_view": values.get("startup_view", "new_chat"),
            "thinking_effort": effort,
            "show_context_meter": show_context,
            "code_model": str(values.get("code_model") or "").strip() or DEFAULT_CODE_MODEL,
            "share_chat_code_model": bool(values.get("share_chat_code_model", True)),
            "theme": values.get("theme") or DEFAULT_THEME,
            "accent_color": accent_color,
            "code_mode": values.get("code_mode") or {},
            "hotkey": new_hotkeys["open"],
            "hotkey_voice": new_hotkeys["voice"],
            "hotkey_code": new_hotkeys["code"],
            "voice_device": new_voice_device,
            "wake_word_enabled": bool(values.get("wake_word_enabled", False)),
            "wake_phrase": str(values.get("wake_phrase") or "").strip() or DEFAULT_WAKE_PHRASE,
            "voice_orb_enabled": bool(values.get("voice_orb_enabled", True)),
            "window_opacity": new_opacity,
            "maximize_opaque": new_maximize_opaque,
            "personality": new_personality,
            "language": values.get("language") or "en",
        })
        service.chat_op(
            "opacity",
            {"value": new_opacity, "maximize_opaque": new_maximize_opaque},
        )
        log_debug(
            f"[SETTINGS] Window opacity {new_opacity} "
            f"(opaque when maximized: {new_maximize_opaque})"
        )
        from gd_core.voice import set_voice_input_device

        set_voice_input_device(new_voice_device)
        apply_wake_settings()
        # Apply the selected chat model now; a Code panel is rebuilt using
        # the current share/separate-code-model choice on its next display.
        if model != new_chat_model:
            session.context_tokens = None
        model = new_chat_model
        personality = new_personality
        session.update_settings(model, personality)
        refresh_context()
        service.chat_op("models", {
            "models": list(COMMON_GEMINI_MODELS),
            "model": model,
        })
        theme = values.get("theme") or DEFAULT_THEME
        apply_chat_theme(theme, accent_color)
        code_was_visible = _ui_mode == "code" and code_controller is not None
        code_conversation_id = (
            str(code_controller.conv["id"])
            if code_was_visible and code_controller.conv is not None
            else None
        )
        if code_controller is not None:
            code_controller.shutdown()
            code_controller = None
        service.code_op("opacity", {"value": new_opacity, "maximize_opaque": new_maximize_opaque})
        service.code_op("models", {
            "models": list(COMMON_GEMINI_MODELS),
            "model": get_code_model(load_app_config(), new_chat_model),
        })
        if code_was_visible:
            switch_to_code(code_conversation_id)
        return failed_actions

    def qt_settings_payload() -> dict[str, Any]:
        from gd_core.voice import get_input_devices

        cfg = load_app_config()
        mic_devices = list(get_input_devices())
        mic_position = 0
        for position, (device_index, _name) in enumerate(mic_devices, start=1):
            if device_index == cfg.get("voice_device"):
                mic_position = position
                break
        return {
            "api_key": get_api_key(),
            "models": list(COMMON_GEMINI_MODELS),
            "model": cfg.get("model", DEFAULT_MODEL),
            "startup_view": cfg.get("startup_view", "new_chat"),
            "thinking_effort": effort,
            "show_context_meter": show_context,
            "code_model": cfg.get("code_model", DEFAULT_CODE_MODEL),
            "share_chat_code_model": bool(cfg.get("share_chat_code_model", True)),
            "hotkey": cfg.get("hotkey", DEFAULT_HOTKEY),
            "hotkey_voice": cfg.get("hotkey_voice", DEFAULT_VOICE_HOTKEY),
            "hotkey_code": cfg.get("hotkey_code", DEFAULT_CODE_HOTKEY),
            "mic_devices": mic_devices,
            "mic_position": mic_position,
            "wake_word_enabled": bool(cfg.get("wake_word_enabled", False)),
            "wake_phrase": cfg.get("wake_phrase", DEFAULT_WAKE_PHRASE),
            "voice_orb_enabled": bool(cfg.get("voice_orb_enabled", True)),
            "theme": cfg.get("theme", DEFAULT_THEME),
            "accent_color": cfg.get("accent_color", ""),
            "code_mode": cfg.get("code_mode") or {},
            "language": cfg.get("language", "en"),
            "window_opacity": cfg.get("window_opacity", 0.93),
            "maximize_opaque": bool(cfg.get("maximize_opaque", True)),
            "personality": cfg.get("personality", ""),
        }

    def finish_qt_settings(values: dict[str, Any]) -> None:
        # Runs on the controller thread (scheduled by open_qt_settings via root.after).
        if not str(values.get("api_key") or "").strip():
            service.notice("Error", get_text("err_empty_key", lang), "error")
            return
        accent_color = str(values.get("accent_color") or "").strip()
        if accent_color and not is_hex_color(accent_color):
            service.notice(get_text("settings_title", lang), get_text("accent_invalid", lang), "error")
            return
        failed_actions = apply_settings(values)
        if failed_actions:
            service.notice(
                get_text("settings_success_title", lang),
                get_text("settings_hotkey_failed_msg", lang),
                "warning",
            )
        else:
            service.notice(
                get_text("settings_success_title", lang),
                get_text("settings_saved_msg", lang),
            )

    def open_qt_settings() -> bool:
        try:
            service.on_settings_saved(
                lambda values: root.after(0, lambda: finish_qt_settings(values))
            )
            service.open_settings(qt_settings_payload(), colors, lang)
            return True
        except Exception as error:
            log_debug(f"[QT] settings window failed: {error}")
            return False

    def open_settings_dialog() -> None:
        if not open_qt_settings():
            log_debug("[QT] settings unavailable")

    exit_item = (get_text("menu_exit", lang), lambda: os._exit(0))
    file_menu = [
        (get_text("menu_settings", lang), open_settings_dialog),
        (get_text("skills_title", lang), lambda: open_skills_dialog()),
        (get_text("temporary", lang), lambda: apply_chat_conversation(temporary_chat())),
        None, exit_item,
    ]
    code_file_menu = [
        (get_text("menu_settings", lang), open_settings_dialog),
        (get_text("skills_title", lang), lambda: open_code_skills_dialog()),
        None, exit_item,
    ]

    store = ConversationStore()
    current_conv: dict[str, Any] | None = None
    sidebar_archived = False

    last_opened = prefs.get("last_opened", "")

    def remember_opened(conv_id):
        nonlocal last_opened
        if last_opened != conv_id:
            last_opened = conv_id
            save_app_config({"last_opened": conv_id})

    def sidebar_rows() -> list[dict[str, Any]]:
        suffix = get_text("sidebar_archived_suffix", lang)
        return [dict(row, label=("★ " if row["pinned"] else "") + row["title"] + (suffix if row["status"] == "archived" else ""))
                for row in store.chat_rows(sidebar_archived)]

    def push_sidebar_rows() -> None:
        service.chat_op("rows", {
            "rows": sidebar_rows(),
            "current": current_conv["id"] if current_conv else None,
        })

    def persist_chat_message(conv: dict[str, Any] | None, role: str, content: str) -> None:
        if conv is None:
            return
        if conv.get("temporary"):
            conv["messages"].append({"role": role, "content": content})
            return
        store.append_message(conv["id"], role, content)
        push_sidebar_rows()

    class ChatTurn:
        def __init__(self, owner: AssistantSession):
            self.session = owner
            self.stop = threading.Event()
            self.pieces: list[str] = []
            self.stage = get_text("preparing", lang)

    # Only the controller thread updates this mapping and the visible transcript.
    turns: dict[str, ChatTurn] = {}
    tool_history: dict[str, list[str]] = {}
    voice_busy = False

    def visible_turn():
        return turns.get(current_conv["id"]) if current_conv else None

    def sync_composer():
        turn = visible_turn()
        set_inputs_enabled(turn is None and not voice_busy)
        set_send_stop_mode(turn is not None)
        conv_id = current_conv["id"] if current_conv else ""
        service.chat_op("tool_calls", {"lines": list(tool_history.get(conv_id, []))})
        if not voice_busy:
            if turn and turn.stop.is_set():
                status.set(get_text("status_stopping", lang))
            else:
                status.set(turn.stage if turn else get_text("status_ready", lang))

    def cancel_removed_turn(conv_id):
        tool_history.pop(conv_id, None)
        turn = turns.pop(conv_id, None)
        if turn:
            turn.stop.set()

    def record_activity(conv_id, key, tool, elapsed):
        text = get_text(key, lang).format(tool=tool.replace("_", " "))
        lines = tool_history[conv_id]
        if key == "running_tool":
            if tool in CHAT_ACTIONS:
                text = CHAT_ACTIONS[tool][lang == "vi"] + "…"
            lines.append(f'{tool}  ·  {get_text("tool_requested", lang)}')
        elif key == "tool_approved":
            lines[-1] += f" → {text}"
        elif elapsed is not None:
            lines[-1] += f" → {text}  ({elapsed:.2f}s)"
        if tool and current_conv and current_conv["id"] == conv_id:
            service.chat_op("tool_calls", {"lines": list(lines)})
        return text

    def temporary_chat():
        from uuid import uuid4
        return {"id": "temp-" + uuid4().hex, "temporary": True, "type": "chat", "messages": [], "skills": []}

    def leave_temporary():
        if current_conv and current_conv.get("temporary"):
            cancel_removed_turn(current_conv["id"])

    def apply_chat_conversation(conv: dict[str, Any]) -> None:
        nonlocal current_conv, session
        if (current_conv or {}).get("id") != conv["id"]:
            clear_attachments()
        leave_temporary()
        current_conv = conv
        temporary = conv.get("temporary", False)
        remember_opened("" if temporary else conv["id"])
        turn = visible_turn()
        session = turn.session if turn else AssistantSession(
            client, model, personality, seed_messages=conv.get("messages") or [],
            skills=[str(item) for item in conv.get("skills") or []],
        )
        if temporary:
            session.config.tools = None
        service.chat_op("title", {"header": get_text("temporary" if temporary else "mode_chat", lang)})
        service.chat_op("clear", {"conversation": True})
        if temporary:
            add_message("GD", get_text("temporary_info", lang))
        refresh_context()
        for message in conv.get("messages") or []:
            content = str(message.get("content", ""))
            if message.get("role") == "user":
                add_message("You", content)
            else:
                add_markdown_message("GD", content)
        if turn:
            begin_stream_block()
            service.chat_op("stream_delta", {"text": "".join(turn.pieces)})
        sync_composer()
        push_sidebar_rows()
        push_skills()

    def start_new_chat() -> None:
        nonlocal current_conv, session
        remember_opened("")
        clear_attachments()
        selected = selected_skills()
        leave_temporary()
        service.chat_op("title", {"header": get_text("mode_chat", lang)})
        current_conv = None
        session = AssistantSession(client, model, personality, skills=selected)
        service.chat_op("clear")
        sync_composer()
        refresh_context()
        push_sidebar_rows()
        push_skills()

    def ensure_current_conversation(title: str) -> dict[str, Any]:
        nonlocal current_conv
        if current_conv is None:
            selected = selected_skills()
            current_conv = store.create_conversation("chat", title=title)
            current_conv["skills"] = selected
            store.save_conversation(current_conv)
            remember_opened(current_conv["id"])
        return current_conv

    def open_chat_conversation(conv_id: str | None) -> None:
        if conv_id is None:
            start_new_chat()
            return
        conv = store.load_conversation(conv_id)
        if conv is not None and conv.get("type") == "chat":
            apply_chat_conversation(conv)

    def convert_chat_to_code(conv_id: str, target_dir: str) -> None:
        # The confirm + folder pick ran in the Qt sidebar; this only mutates
        # the store and switches modes.
        conv = store.load_conversation(conv_id)
        if conv is None or conv.get("type") != "chat":
            return
        cancel_removed_turn(conv_id)
        store.convert_to_code(conv_id, target_dir)
        if current_conv is not None and current_conv["id"] == conv_id:
            start_new_chat()
        else:
            push_sidebar_rows()
        service.chat_op("forget_draft", {"id": conv_id})
        switch_to_code(conv_id)

    menu_button_rects: dict[str, list[int]] = {}

    def show_dropdown(menu: Any, rects: dict[str, list[int]]) -> None:
        """Open the themed popup for a File/Mode menu. ``rects`` carries the
        live button rectangles (global coords) so a dismiss click swallowed by
        the popup's mouse grab can be replayed as a sibling menu open."""
        nonlocal menu_button_rects
        menu_button_rects = dict(rects)
        try:
            service.on_menu_trigger(
                lambda index: root.after(0, lambda: invoke_menu_item(menu, index))
            )
            service.on_menu_closed(
                lambda point: root.after(0, lambda: handle_menu_dismiss(menu, point))
            )
            service.show_menu(menu_descriptors(menu), colors)
        except Exception as error:
            log_debug(f"[QT] menu failed: {error}")

    def handle_menu_dismiss(menu: Any, point: Any) -> None:
        """Replay a dismiss click the Qt popup's mouse grab swallowed: if the
        user hit the sibling File/Mode button, open that menu right away so
        switching menus stays one click (Esc and item picks arrive as None)."""
        if point is None:
            return
        sibling_kind = "file" if menu is mode_menu else "mode"
        rect = menu_button_rects.get(sibling_kind)
        if not rect:
            return
        x, y = point
        if rect[0] <= x < rect[0] + rect[2] and rect[1] <= y < rect[1] + rect[3]:
            show_dropdown(mode_menu if sibling_kind == "mode" else (
                code_file_menu if _ui_mode == "code" else file_menu
            ), menu_button_rects)

    pending_files: list[Path] = []

    def push_attachments() -> None:
        service.chat_op("attachments", {"paths": [str(path) for path in pending_files]})

    def queue_attachments(paths: list[Any]) -> None:
        added = 0
        for item in paths:
            path = Path(str(item))
            if path not in pending_files:
                pending_files.append(path)
                added += 1
        if added:
            log_debug(f"[ATTACH] Queued {added} file(s) for the next message")
        push_attachments()

    def remove_attachment(index: int) -> None:
        if 0 <= index < len(pending_files):
            pending_files.pop(index)
        push_attachments()

    def clear_attachments() -> None:
        pending_files.clear()
        push_attachments()

    class _StatusProxy:
        """StringVar stand-in: routes status text into the Qt chat window."""

        def set(self, text: str) -> None:
            service.chat_op("status", {"text": text})

    status = _StatusProxy()
    inputs_enabled = True

    def selected_skills() -> list[str]:
        if current_conv is not None:
            return list(current_conv.get("skills") or [])
        return list(session.skills)

    def skill_payload() -> dict[str, Any]:
        return {
            "skills": [
                {"id": skill.id, "name": skill.name, "description": skill.description, "path": str(skill.path)}
                for skill in session.skill_manager.discover()
            ],
            "active": selected_skills(),
        }

    def push_skills() -> None:
        service.chat_op("skills", skill_payload())

    def apply_skill_selection(active_ids: list[str]) -> None:
        if current_conv and current_conv.get("temporary"):
            current_conv["skills"] = list(active_ids)
        elif current_conv:
            latest = store.load_conversation(current_conv["id"])
            if latest is None:
                return
            latest["skills"] = list(active_ids)
            store.save_conversation(latest)
            current_conv.update(latest)
        session.set_skills(active_ids)
        push_skills()

    def open_skills_dialog() -> None:
        owner = session

        def changed(active_ids):
            if owner is session:
                apply_skill_selection(list(active_ids))

        try:
            service.on_skills_changed(
                lambda active_ids: root.after(0, lambda: changed(active_ids))
            )
            service.open_skills(skill_payload(), colors, lang)
        except Exception as error:
            log_debug(f"[QT] skills window failed: {error}")

    def add_message(speaker: str, text: str) -> None:
        service.chat_op("append", {"speaker": speaker, "text": text, "markdown": False})

    def add_markdown_message(speaker: str, text: str) -> None:
        service.chat_op("append", {"speaker": speaker, "text": text, "markdown": True})

    def set_inputs_enabled(enabled: bool) -> None:
        nonlocal inputs_enabled
        inputs_enabled = enabled
        service.chat_op("inputs", {"enabled": enabled})

    def set_mic_label(text: str) -> None:
        service.chat_op("mic_text", {"text": text})

    def begin_stream_block() -> None:
        service.chat_op("stream_begin")

    def set_send_stop_mode(stop_mode: bool) -> None:
        service.chat_op("send_mode", {"stop": stop_mode})

    def stop_current_request() -> None:
        turn = visible_turn()
        if turn:
            turn.stop.set()
            status.set(get_text("status_stopping", lang))

    def apply_chat_theme(theme_name: str, accent_color: str | None = None) -> None:
        """Apply the shared appearance to both Qt windows."""
        nonlocal colors
        colors = get_theme(theme_name, accent_color)
        service.chat_op("palette", {"palette": colors})
        service.code_op("palette", {"palette": colors})

    def perform_text_request(
        message: str,
        turn: ChatTurn,
        request_conv: dict[str, Any],
        extra_parts: list[Any] | None = None,
    ) -> None:
        conv_id = request_conv["id"]
        request_failed = False

        def accept_chunk(chunk):
            if turns.get(conv_id) is not turn:
                return
            turn.pieces.append(chunk)
            if visible_turn() is turn:
                service.chat_op("stream_delta", {"text": chunk})

        def on_chunk(chunk):
            root.after(0, lambda: accept_chunk(chunk))

        def on_activity(key, tool="", elapsed=None):
            def update():
                if turns.get(conv_id) is not turn:
                    return
                turn.stage = record_activity(conv_id, key, tool, elapsed)
                if visible_turn() is turn and not turn.stop.is_set():
                    status.set(turn.stage)
            root.after(0, update)

        try:
            reply = turn.session.ask_stream(message, on_chunk, turn.stop, extra_parts=extra_parts,
                                            on_activity=on_activity)
        except ChatStreamInterrupted:
            request_failed = True
            reply = get_text("reply_interrupted", lang)
        except Exception as error:
            request_failed = True
            reply = get_text("request_failed", lang).format(error=friendly_error(error, lang))

        def finish():
            if turns.get(conv_id) is not turn:
                return
            del turns[conv_id]
            if not request_failed and reply:
                persist_chat_message(request_conv, "assistant", reply)
            if session is not turn.session:
                return
            if session.model != model or session.base_system_instruction != get_system_instruction(personality):
                session.update_settings(model, personality)
                session.context_tokens = None
            partial = request_failed and bool(turn.pieces)
            service.chat_op("stream_finish", {
                "text": ("\n\n" if partial else "") + reply,
                "failed": request_failed, "markdown": not request_failed, "append": partial,
            })
            refresh_context()
            sync_composer()
            service.chat_op("focus_input")
        root.after(0, finish)

    def resend(source, prompt_index, edited):
        if not inputs_enabled or not current_conv or current_conv["id"] != source:
            return
        temporary = current_conv.get("temporary", False)
        original = current_conv if temporary else store.load_conversation(source)
        if not original or original.get("type") != "chat":
            return
        messages = original.get("messages", [])
        prompts = [i for i, msg in enumerate(messages) if msg.get("role") == "user"]
        if not 0 <= prompt_index < len(prompts):
            return
        pos = prompts[prompt_index]
        text = messages[pos]["content"] if edited is None else edited.strip()
        if "Attached files sent separately as attachments:" in text:
            service.notice(get_text("edit", lang), get_text("reattach", lang), "warning")
            return
        if not text or text.lower() in {"/quit", "/exit"}:
            return
        if pending_files:
            service.notice(get_text("edit", lang), get_text("clear_files_first", lang), "warning")
            return
        branch = temporary_chat() if temporary else store.create_conversation("chat", title=text[:48])
        branch["messages"] = messages[:pos]
        branch["skills"] = selected_skills()
        if not temporary:
            store.save_conversation(branch)
        apply_chat_conversation(branch)
        submit_message(text)

    def submit_message(text: str) -> None:
        if not inputs_enabled:
            return
        message = str(text or "").strip()
        if not message and not pending_files: return
        if message and message.lower() in {"/quit", "/exit"}:
            root.destroy()
            os._exit(0)
        files = list(pending_files)
        try:
            request_text, extra_parts = prepare_chat_message(message, files)
        except OSError as error:
            warning = get_text("attachment_failed", lang).format(name=str(error))
            service.notice(get_text("attach_files_title", lang), warning, "error")
            return
        service.chat_op("clear_input")
        clear_attachments()
        if files:
            summary = display_summary(files)
            add_message("You", f"{message}\n{summary}" if message else summary)
        else:
            add_message("You", message)
        request_conv = ensure_current_conversation(message or display_summary(files))
        persist_chat_message(request_conv, "user", request_text)
        turn = ChatTurn(session)
        turns[request_conv["id"]] = turn
        tool_history[request_conv["id"]] = []
        sync_composer()
        begin_stream_block()
        threading.Thread(
            target=perform_text_request,
            args=(f"[TEXT] {request_text}", turn, request_conv, extra_parts),
            daemon=True,
        ).start()

    def perform_voice_request() -> None:
        nonlocal voice_app
        recording = False
        request_session = session
        request_conv = current_conv
        orb = get_qt_service() if load_app_config().get("voice_orb_enabled", True) else None
        wire_orb_expand(orb)
        try:
            if wake_listener is not None:
                wake_listener.pause()
            if voice_app is None:
                root.after(0, lambda: status.set(get_text("status_loading_voice", lang)))
                from gd_core.voice import get_voice_assistant

                voice_app = get_voice_assistant(debug=DEBUG_CONSOLE, device=load_app_config().get("voice_device"))

            root.after(0, lambda: [status.set(get_text("status_listening", lang)), set_mic_label(get_text("status_listening", lang))])
            if orb is not None:
                orb.show_state("listening")
            recording = True
            user_text = voice_app.listen_dynamic(
                on_level=(orb.set_level if orb is not None else None)
            )
            recording = False
            if not user_text:
                def finish_empty():
                    if session is request_session:
                        add_message("GD", get_text("voice_no_speech", lang))
                if orb is not None:
                    orb.hide()
                root.after(0, finish_empty)
                return

            if orb is not None:
                orb.show_state("thinking")

            def commit_voice_message():
                nonlocal request_conv
                if session is not request_session:
                    return
                request_conv = ensure_current_conversation(user_text)
                add_message("You (Voice)", user_text)
                persist_chat_message(request_conv, "user", user_text)
                tool_history[request_conv["id"]] = []
                service.chat_op("tool_calls", {"lines": []})
                status.set(get_text("preparing", lang))
                set_mic_label(get_text("preparing", lang))

            def voice_activity(key, tool="", elapsed=None):
                def update():
                    if session is request_session and request_conv and request_conv["id"] in tool_history:
                        text = record_activity(request_conv["id"], key, tool, elapsed)
                        status.set(text)
                        set_mic_label(text)
                root.after(0, update)

            root.after(0, commit_voice_message)
            reply = strip_markdown(request_session.ask_stream(
                f"[VOICE] {user_text}", None, on_activity=voice_activity,
            ))

            if orb is not None:
                orb.show_state("result", reply)
            def show_voice_reply():
                if session is request_session:
                    add_message("GD", reply)
                    status.set(get_text("status_speaking", lang))
                    set_mic_label(get_text("status_speaking", lang))
                persist_chat_message(request_conv, "assistant", reply)
            root.after(0, show_voice_reply)
            voice_app.speak(reply)
            if orb is not None:
                orb.hide_after_turn()
        except Exception as error:
            if orb is not None:
                orb.hide()
            message = (get_text("microphone_failed", lang) if recording else
                       get_text("voice_request_failed", lang).format(error=friendly_error(error, lang)))
            root.after(0, lambda: add_message("GD", message) if session is request_session else None)
        finally:
            def restore_ui():
                nonlocal voice_busy
                voice_busy = False
                if session is request_session:
                    refresh_context()
                set_mic_label(get_text("btn_voice", lang))
                sync_composer()
                if wake_listener is not None:
                    wake_listener.resume()
                service.chat_op("focus_input")
            root.after(0, restore_ui)

    def start_voice_listening() -> None:
        nonlocal voice_busy
        if not inputs_enabled:
            return
        voice_busy = True
        set_inputs_enabled(False)
        threading.Thread(target=perform_voice_request, daemon=True).start()

    # Chat and Code intentionally share one controller loop. Switching modes never
    # starts a second GD Assistant process, so the single-instance guard stays
    # meaningful and both modes can use the same configured API client.
    code_controller: Any | None = None
    code_start_dir = Path(start_dir).expanduser() if start_dir else None
    code_pending_files: list[str] = []
    code_show_archived = False

    def push_code_attachments() -> None:
        service.code_op("attachments", {"paths": list(code_pending_files)})

    wake_listener = None

    def handle_wake() -> None:
        # Wake word drives Chat Mode only; Code Mode sessions ignore it.
        if _ui_mode == "code":
            return
        if not inputs_enabled:
            return
        if not load_app_config().get("voice_orb_enabled", True):
            service.chat_op("show")
        start_voice_listening()

    def apply_wake_settings() -> None:
        nonlocal wake_listener
        if wake_listener is not None:
            wake_listener.stop()
            wake_listener = None
        wake_cfg = load_app_config()
        if not wake_cfg.get("wake_word_enabled"):
            log_debug("[WAKE] Wake word disabled in settings")
            return
        log_debug(f"[WAKE] Starting wake listener with phrase '{wake_cfg.get('wake_phrase') or DEFAULT_WAKE_PHRASE}'")
        from gd_core.wakeword import WakeWordListener

        wake_listener = WakeWordListener(
            phrase=wake_cfg.get("wake_phrase") or DEFAULT_WAKE_PHRASE,
            device=wake_cfg.get("voice_device"),
            debug=DEBUG_CONSOLE,
            on_wake=lambda: root.after(0, handle_wake),
        )
        wake_listener.start()

    apply_wake_settings()

    def switch_to_chat() -> None:
        global _ui_mode
        _ui_mode = "chat"
        remember_opened(current_conv["id"] if current_conv and not current_conv.get("temporary") else "")
        service.code_op("hide")
        service.chat_op("show")
        service.chat_op("focus_input")

    def forward_code_op(op, payload=None):
        if op == "state" and _ui_mode == "code":
            conv_id = (payload.get("conversation") or {}).get("id")
            if conv_id and conv_id != last_opened:
                def remember_selection():
                    if _ui_mode == "code" and code_controller and (code_controller.conv or {}).get("id") == conv_id:
                        remember_opened(conv_id)
                root.after(0, remember_selection)
        service.code_op(op, payload)

    def switch_to_code(conversation_id: str | None = None) -> None:
        global _ui_mode
        nonlocal code_controller
        entering_code = _ui_mode != "code"
        _ui_mode = "code"
        service.chat_op("hide")
        if code_controller is None:
            from gd_core.code_controller import CodeModeController

            current_config = load_app_config()
            code_model = get_code_model(current_config, model)
            code_settings = current_config.get("code_mode") or {}
            service.open_code_window({
                "palette": colors,
                "lang": lang,
                "title": f"{APP_NAME} {APP_VERSION}",
                "header": get_text("mode_code", lang),
                "opacity": float(current_config.get("window_opacity") or 0.93),
                "maximize_opaque": bool(current_config.get("maximize_opaque", True)),
                "models": list(COMMON_GEMINI_MODELS),
                "model": code_model,
                "settings": code_settings,
            })
            code_controller = CodeModeController(
                client,
                code_model,
                start_dir=code_start_dir,
                debug=DEBUG_CONSOLE,
                lang=lang,
                conversation_id=conversation_id,
                store=store,
                settings=code_settings,
                send_op=forward_code_op,
                schedule=lambda callback: root.after(0, callback),
                approval_callback=service.request_approval,
            )
        elif conversation_id:
            code_controller.load_conversation(conversation_id)
        if code_controller.conv:
            remember_opened(code_controller.conv["id"])
        service.code_op("show")
        service.code_op("focus_input")
        if entering_code:
            service.notice(get_text("mode_code", lang), get_text("code_wip_warning", lang), "warning")

    # Voice and Code shortcuts only mean something while this window exists,
    # so they join the global "open" hotkey here rather than in main().
    def hotkey_voice_action() -> None:
        log_debug("[HOTKEY] Voice hotkey fired")
        # keyboard delivers callbacks on its own hook thread.
        root.after(0, handle_wake)

    def hotkey_code_action() -> None:
        def toggle() -> None:
            if _ui_mode == "code":
                log_debug("[HOTKEY] Code hotkey -> switching to Chat")
                switch_to_chat()
            else:
                log_debug("[HOTKEY] Code hotkey -> switching to Code")
                switch_to_code()
        root.after(0, toggle)

    ui_cfg = load_app_config()
    register_hotkey("voice", ui_cfg.get("hotkey_voice", DEFAULT_VOICE_HOTKEY), hotkey_voice_action)
    register_hotkey("code", ui_cfg.get("hotkey_code", DEFAULT_CODE_HOTKEY), hotkey_code_action)

    def open_terminal_code() -> None:
        """Close this instance before its terminal Code mode begins."""
        import subprocess

        source_path = str(Path(__file__).resolve())
        code_model = get_code_model(load_app_config(), model)
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        if getattr(sys, "frozen", False):
            # The delay gives this process time to release its Windows mutex.
            command = (
                f'ping 127.0.0.1 -n 2 >nul & start "GD Assistant Code" '
                f'cmd.exe /k "\"{sys.executable}\" --code --model \"{code_model}\""'
            )
            subprocess.Popen(["cmd.exe", "/c", command], creationflags=creation_flags)
        else:
            launcher = (
                "import subprocess, sys, time; "
                "time.sleep(1); "
                "subprocess.call(sys.argv[1:], "
                "creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0))"
            )
            subprocess.Popen(
                [sys.executable, "-c", launcher, sys.executable, source_path, "--code", "--model", code_model],
                creationflags=creation_flags,
            )

        root.destroy()
        os._exit(0)

    mode_menu = [
        (get_text("mode_chat", lang), switch_to_chat),
        (get_text("mode_code", lang), switch_to_code),
        None,
        (get_text("mode_open_code_terminal", lang), open_terminal_code),
    ]

    def handle_chat_event(op: str, payload: Any) -> None:
        """Dispatch a gesture from the Qt chat window (always on the controller thread)."""
        nonlocal sidebar_archived, model, code_controller, effort
        if op == "resend":
            resend(*payload)
        elif op == "send":
            submit_message(str(payload or ""))
        elif op == "stop":
            stop_current_request()
        elif op == "mic":
            start_voice_listening()
        elif op == "attach_files":
            queue_attachments(list(payload or []))
        elif op == "remove_attachment":
            remove_attachment(int(payload))
        elif op == "clear_attachments":
            clear_attachments()
        elif op == "menu":
            data = payload or {}
            kind = str(data.get("kind") or "file")
            show_dropdown(file_menu if kind == "file" else mode_menu, data.get("rects") or {})
        elif op == "skills_open":
            open_skills_dialog()
        elif op == "settings_open":
            open_settings_dialog()
        elif op == "thinking_changed":
            effort = valid_effort(model, payload)
            save_app_config({"thinking_effort": effort})
            refresh_context()
        elif op == "model_changed":
            new_model = str(payload or "").strip() or DEFAULT_MODEL
            if new_model != model:
                model = new_model
                effort = "default"
                save_app_config({"model": model, "thinking_effort": effort})
                session.model = model
                session.context_tokens = None
                refresh_context()
                if code_controller is not None:
                    code_controller.shutdown()
                    code_controller = None
        elif op == "close":
            log_debug("[CHAT] Window hidden; app stays alive in the tray")
        elif op == "sidebar_open":
            open_chat_conversation(payload)
        elif op == "sidebar_new":
            start_new_chat()
        elif op == "sidebar_rename":
            conv_id, title = payload
            store.rename_conversation(str(conv_id), str(title))
            push_sidebar_rows()
        elif op == "sidebar_pin":
            conv = store.load_conversation(str(payload))
            if conv and conv.get("type") == "chat":
                conv["pinned"] = not conv.get("pinned", False)
                store.save_conversation(conv)
                push_sidebar_rows()
        elif op == "sidebar_status":
            conv_id, status_value = payload
            store.set_status(str(conv_id), str(status_value))
            if status_value == "archived" and current_conv is not None and current_conv.get("id") == conv_id:
                open_chat_conversation(None)
            else:
                push_sidebar_rows()
        elif op == "sidebar_delete":
            conv_id = str(payload)
            cancel_removed_turn(conv_id)
            store.delete_conversation(conv_id)
            if current_conv is not None and current_conv.get("id") == conv_id:
                open_chat_conversation(None)
            else:
                push_sidebar_rows()
            service.chat_op("forget_draft", {"id": conv_id})
        elif op == "sidebar_convert":
            conv_id, target_dir = payload
            convert_chat_to_code(str(conv_id), str(target_dir))
        elif op == "sidebar_archived":
            sidebar_archived = bool(payload)
            push_sidebar_rows()
        else:
            log_debug(f"[CHAT] Unknown op: {op}")

    def open_code_skills_dialog() -> None:
        if code_controller is None:
            return
        try:
            active = list((code_controller.conv or {}).get("skills") or [])
            payload = {
                "skills": [
                    {"id": skill.id, "name": skill.name, "description": skill.description, "path": str(skill.path)}
                    for skill in code_controller.session.skill_manager.discover()
                ],
                "active": active,
            }
            service.on_skills_changed(
                lambda active_ids: root.after(0, lambda: code_controller.set_skills(list(active_ids)))
            )
            service.open_skills(payload, colors, lang)
        except Exception as error:
            log_debug(f"[QT] Code skills window failed: {error}")

    def handle_code_event(op: str, payload: Any) -> None:
        nonlocal code_pending_files, code_show_archived, model, code_controller
        if code_controller is None:
            return
        if op == "send":
            if code_controller.is_busy:
                return
            prompt = str(payload or "")
            files = list(code_pending_files)
            if not prompt.strip() and not files:
                return
            service.code_op("clear_input")
            code_pending_files.clear()
            push_code_attachments()
            code_controller.submit(prompt, files)
        elif op == "stop":
            code_controller.stop()
        elif op == "attach_files":
            for value in list(payload or []):
                if str(value) not in code_pending_files:
                    code_pending_files.append(str(value))
            push_code_attachments()
        elif op == "remove_attachment":
            index = int(payload)
            if 0 <= index < len(code_pending_files):
                code_pending_files.pop(index)
            push_code_attachments()
        elif op == "clear_attachments":
            code_pending_files.clear()
            push_code_attachments()
        elif op == "menu":
            data = payload or {}
            kind = str(data.get("kind") or "file")
            show_dropdown(code_file_menu if kind == "file" else mode_menu, data.get("rects") or {})
        elif op == "skills_open":
            open_code_skills_dialog()
        elif op == "settings_open":
            open_settings_dialog()
        elif op == "model_changed":
            new_model = str(payload or "").strip()
            if not new_model:
                return
            config = load_app_config()
            current_id = str((code_controller.conv or {}).get("id") or "") or None
            if config.get("share_chat_code_model", True):
                model = new_model
                save_app_config({"model": new_model, "code_model": new_model})
            else:
                save_app_config({"code_model": new_model})
            code_controller.shutdown()
            code_controller = None
            service.code_op("models", {"models": list(COMMON_GEMINI_MODELS), "model": new_model})
            switch_to_code(current_id)
        elif op == "conversation_open":
            code_controller.load_conversation(str(payload))
        elif op == "new_project":
            code_controller.new_project(str(payload))
        elif op == "new_chat":
            code_controller.new_chat()
        elif op == "conversation_rename":
            conv_id, title = payload
            store.rename_conversation(str(conv_id), str(title))
            current_id = str((code_controller.conv or {}).get("id") or "")
            if current_id == str(conv_id):
                code_controller.conv = store.load_conversation(current_id) or code_controller.conv
            code_controller.refresh_state()
        elif op == "conversation_status":
            conv_id, status = payload
            store.set_status(str(conv_id), str(status))
            current_id = str((code_controller.conv or {}).get("id") or "") or None
            if str(conv_id) == current_id and status == "archived":
                code_controller.load_conversation(None)
            else:
                if current_id:
                    code_controller.conv = store.load_conversation(current_id) or code_controller.conv
                code_controller.refresh_state()
        elif op == "conversation_delete":
            conv_id = str(payload)
            conversation = store.load_conversation(conv_id) or {}
            if conversation.get("is_project"):
                store.delete_project(conv_id)
            else:
                store.delete_conversation(conv_id)
            current_id = str((code_controller.conv or {}).get("id") or "") or None
            current_project_id = str((code_controller.conv or {}).get("project_id") or "")
            if conv_id == current_id or (conversation.get("is_project") and current_project_id == conv_id):
                code_controller.load_conversation(None)
            else:
                code_controller.refresh_state()
        elif op == "archived_toggled":
            code_show_archived = bool(payload)
            code_controller.show_archived = code_show_archived
            code_controller.refresh_state()
        elif op == "browse_workspace":
            code_controller.set_workspace(str(payload))
        elif op == "add_reference":
            code_controller.add_reference(str(payload))
        elif op == "permission_changed":
            code_controller.set_permission(str(payload))
        elif op == "open_file":
            code_controller.open_file(str(payload))
        elif op == "save_file":
            path, content, digest = payload
            code_controller.save_file(str(path), str(content), digest)
        elif op == "revert_file":
            code_controller.open_file(str(payload))
        elif op == "new_file":
            code_controller.new_file(str(payload))
        elif op == "new_folder":
            code_controller.new_folder(str(payload))
        elif op == "search_files":
            code_controller.search_files(str(payload or ""))
        elif op == "show_diff":
            code_controller.show_diff(str(payload or ""))
        elif op == "undo_change":
            code_controller.undo_change(str(payload or "") or None)
        elif op == "accept_change":
            code_controller.accept_change(str(payload))
        elif op == "reject_change":
            code_controller.reject_change(str(payload))
        elif op == "terminal_run":
            code_controller.run_terminal(str(payload))
        elif op == "terminal_stop":
            code_controller.stop_terminal(str(payload or "") or None)
        elif op == "exit":
            code_controller.shutdown()
            code_controller = None
            switch_to_chat()
        elif op == "ui_state":
            save_app_config({"code_mode": dict(payload or {})})
        elif op == "close":
            log_debug("[CODE] Window hidden; session stays alive")
        else:
            log_debug(f"[CODE] Unknown op: {op}")

    service.on_code_event(
        lambda op, payload: root.after(0, lambda: handle_code_event(op, payload))
    )
    service.on_chat_event(
        lambda op, payload: root.after(0, lambda: handle_chat_event(op, payload))
    )
    window_cfg = load_app_config()
    # Create the window (hidden) before any content ops: the service drops
    # every op until "open" has built it. Content first, then show + focus.
    service.open_chat_window({
        "palette": colors,
        "lang": lang,
        "title": f"{APP_NAME} {APP_VERSION}",
        "header": get_text("mode_chat", lang),
        "opacity": float(window_cfg.get("window_opacity") or 0.93),
        "maximize_opaque": bool(window_cfg.get("maximize_opaque", True)),
        "models": list(COMMON_GEMINI_MODELS),
        "model": model,
    })
    startup = prefs.get("startup_view", "new_chat")
    restored = None
    if start_mode != "code" and startup == "last_opened" and isinstance(last_opened, str):
        if re.fullmatch(r"[A-Za-z0-9_-]+", last_opened):
            restored = store.load_conversation(last_opened)
            if restored and (restored.get("status", "active") != "active" or restored.get("id") != last_opened):
                restored = None
    if restored and restored.get("type") == "chat":
        apply_chat_conversation(restored)
    else:
        # The initial session is already blank. Avoid constructing it twice.
        service.chat_op("clear")
        refresh_context()
        push_sidebar_rows()
        push_skills()
    if start_mode == "code":
        switch_to_code()
    elif startup == "new_code":
        fresh = store.create_conversation("code", title=get_text("code_new_chat", lang))
        switch_to_code(fresh["id"])
    elif restored and restored.get("type") == "code":
        switch_to_code(restored["id"])
    else:
        service.chat_op("show")
        service.chat_op("focus_input")
    root.mainloop()

def friendly_error(error: Exception, lang="en") -> str:
    if isinstance(error, ChatStreamInterrupted):
        return get_text("reply_interrupted", lang)
    code = str(getattr(error, "code", None) or getattr(error, "status_code", None)
               or getattr(getattr(error, "response", None), "status_code", ""))
    message = str(error).lower()
    if code in ("401", "403") or any(x in message for x in ("api key", "api_key_invalid", "unauth", "permission")):
        key = "api_access"
    elif code == "429" or any(x in message for x in ("rate limit", "resource exhausted", "429")):
        key = "api_limit"
    elif code == "404":
        key = "api_model"
    elif code == "400":
        key = "api_input"
    elif code.startswith("5") or "servererror" in type(error).__name__.lower() or any(x in message for x in ("500", "502", "503", "504")):
        key = "api_down"
    elif isinstance(error, (TimeoutError, ConnectionError)) or any(x in message for x in ("network", "connection", "timeout")):
        key = "api_network"
    else:
        key = "api_other"
    return get_text(key, lang)


def cleanup_temp_files() -> None:
    app_dir = str(get_app_dir())
    screenshot_path = os.path.join(app_dir, "current_screen.png")
    if os.path.exists(screenshot_path):
        try: os.remove(screenshot_path)
        except: pass
    audio_files = glob.glob(os.path.join(app_dir, "*.mp3")) + glob.glob(os.path.join(app_dir, "*.wav"))
    for file_path in audio_files:
        try: os.remove(file_path)
        except: pass

atexit.register(cleanup_temp_files)

def main() -> int:
    global DEBUG_CONSOLE

    app_config = load_app_config()
    lang = app_config.get("language", "en")

    if not check_single_instance():
        startup_notice(get_text("already_running", lang))
        return 0

    parser = argparse.ArgumentParser(description="GD Assistant")
    parser.add_argument(
        "--debug",
        action="store_true",
        dest="debug",
        help="show system and Coding Agent round/tool diagnostics in the launching console",
    )
    parser.add_argument("--terminal", action="store_true", help="use the original terminal-only chat interface")
    parser.add_argument("--voice", action="store_true", help="start in terminal voice-only mode")
    parser.add_argument("--firstboot", action="store_true", help="force the first-time setup wizard to run")
    parser.add_argument("--code", action="store_true", help="start Code Mode in the terminal (WIP)")
    parser.add_argument("--workspace", type=str, default=None, help="initial workspace folder for code mode")
    parser.add_argument("--gui", action="store_true", help="launch graphical interface (can be combined with --code)")
    parser.add_argument("--codegui", action="store_true", help="open the Code Mode window (WIP)")
    parser.add_argument("--model", type=str, default=None, help="override the Gemini model name")
    arguments = parser.parse_args()

    DEBUG_CONSOLE = bool(arguments.debug)

    if DEBUG_CONSOLE:
        print(f"\n===============================================================\n DEBUG CONSOLE MODE FOR {APP_NAME.upper()}\n {APP_VERSION}\n===============================================================\n", flush=True)
    elif not arguments.terminal and not arguments.code:
        hide_console_window()

    api_key = get_api_key()
    model = app_config.get("model", DEFAULT_MODEL)
    theme = app_config.get("theme", DEFAULT_THEME)
    hotkey = app_config.get("hotkey", DEFAULT_HOTKEY)
    personality = app_config.get("personality", DEFAULT_PERSONALITY)

    if not api_key or arguments.firstboot:
        # Desktop setup uses the same Qt service as Chat. Keep the legacy
        # fallback for command-line sessions on machines without PySide.
        wizard_data: dict | None = None
        qt_wizard_ok = False
        try:
            wizard_service = get_qt_service()
            if wizard_service is not None:
                from gd_core.voice import get_input_devices

                wizard_data = wizard_service.run_wizard({
                    "language": lang,
                    "theme": theme,
                    "model": model,
                    "code_model": app_config.get("code_model", DEFAULT_CODE_MODEL),
                    "share_chat_code_model": app_config.get("share_chat_code_model", True),
                    "hotkey": hotkey,
                    "models": list(COMMON_GEMINI_MODELS),
                    "mic_devices": list(get_input_devices()),
                    "voice_device": app_config.get("voice_device"),
                    "personality": personality,
                    "window_opacity": app_config.get("window_opacity", 0.93),
                })
                qt_wizard_ok = True
        except Exception as error:
            log_debug(f"[QT] wizard failed: {error}")

        if not qt_wizard_ok:
            if not (arguments.terminal or arguments.voice or arguments.code):
                startup_notice(get_text("qt_required_msg", lang))
                return 2
            lang_res = run_setup_wizard_lang()
            if not lang_res: return 2
            lang = lang_res

            theme_res = run_setup_wizard_theme(lang)
            if theme_res is None: return 2
            theme = theme_res

            step1_res = run_setup_wizard_step1(lang, theme)
            if not step1_res: return 2
            api_key, model, code_model, share_models = step1_res
            save_api_key(api_key)

            step2_res = run_setup_wizard_step2(lang, theme)
            if not step2_res: return 2
            hotkey, voice_device = step2_res

            pers_res = run_setup_wizard_step3(lang, theme)
            if pers_res is None: return 2
            personality = pers_res
            wizard_data = {
                "language": lang, "theme": theme, "window_opacity": 0.93,
                "api_key": api_key, "model": model, "code_model": code_model,
                "share_chat_code_model": share_models, "hotkey": hotkey,
                "voice_device": voice_device, "personality": personality,
            }
        elif wizard_data is None:
            return 2

        lang = wizard_data["language"]
        theme = wizard_data["theme"]
        api_key = wizard_data["api_key"]
        model = wizard_data["model"]
        hotkey = wizard_data["hotkey"]
        personality = wizard_data["personality"]
        save_api_key(api_key)

        save_app_config({
            "model": model,
            "code_model": wizard_data["code_model"],
            "share_chat_code_model": wizard_data["share_chat_code_model"],
            "theme": theme,
            "voice_device": wizard_data["voice_device"],
            "hotkey": hotkey,
            "language": lang,
            "window_opacity": wizard_data.get("window_opacity", 0.93),
            "personality": personality
        })

    try:
        client = load_client(api_key)
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 2

    if arguments.code or arguments.codegui:
        active_code_model = arguments.model or get_code_model(app_config, model)

        if arguments.gui or arguments.codegui:
            launch_chat_ui(
                client,
                active_code_model,
                lang,
                personality,
                theme,
                start_mode="code",
                start_dir=arguments.workspace,
            )
            return 0
        else:
            from code_cli import launch_coding_cli
            launch_coding_cli(
                client,
                model=active_code_model,
                start_dir=arguments.workspace,
                debug=DEBUG_CONSOLE,
                lang=lang,
                settings=app_config.get("code_mode"),
            )
            return 0

    if arguments.terminal:
        chat_loop(client, model, personality)
    elif arguments.voice:
        from gd_core.voice import VoiceAssistant
        voice_app = VoiceAssistant(debug=DEBUG_CONSOLE, device=load_app_config().get("voice_device"))
        voice_app.run_voice_loop(AssistantSession(client, model, personality))
    else:
        def open_gui_safely():
            log_debug("[HOTKEY] Open hotkey fired")
            service = get_qt_service()
            if service is not None:
                if _ui_mode == "code":
                    if service.code_raise():
                        return
                    service.code_op("show")
                    service.code_op("focus_input")
                    return
                if service.chat_raise():
                    return
                service.chat_op("show")
                return
            log_debug("[QT] desktop service unavailable")

        tray_daemon = TrayDaemon(
            on_open_chat=open_gui_safely,
            on_quit=lambda: os._exit(0),
            app_name=APP_NAME,
            app_version=APP_VERSION,
        )
        threading.Thread(target=tray_daemon.run_tray, daemon=True).start()

        register_hotkey("open", hotkey, open_gui_safely)

        launch_chat_ui(client, model, lang, personality, theme)
    return 0

if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        # Ctrl+C / IDE Stop: hard-exit like the tray Quit. Normal teardown
        # fires the native hotkey/tray callbacks mid-finalization -> 0xC000041D.
        cleanup_temp_files()
        os._exit(0)
