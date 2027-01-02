"""Round-trip check for config.json / api.json handling after the audit refactor.

Asserts the on-disk format is unchanged: same keys, same indent=4 JSON object,
defaults still seeded into config.json, only gemini_api_key in api.json.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

# Sandbox before importing main: CONFIG_PATH, API_CONFIG_PATH and the atexit
# temp-file cleanup all resolve %APPDATA% at import time.
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="gd_cfg_")
sys.path.insert(0, str(Path(__file__).parent))

import main

os.environ.pop("GEMINI_API_KEY", None)

CONFIG_KEYS = {
    "thinking_effort", "show_context_meter", "startup_view", "last_opened",
    "model", "code_model", "share_chat_code_model", "theme", "hotkey",
    "accent_color", "voice_orb_enabled", "window_opacity", "maximize_opaque",
    "hotkey_voice", "hotkey_code", "language", "voice_device",
    "wake_word_enabled", "wake_phrase", "personality", "code_mode",
}


def fresh():
    for path in (main.CONFIG_PATH, main.API_CONFIG_PATH):
        if path.exists():
            path.unlink()


def test_defaults_without_files():
    fresh()
    assert set(main.load_app_config()) == CONFIG_KEYS
    defaults = main.load_app_config()
    assert defaults["startup_view"] == "new_chat" and defaults["last_opened"] == ""
    assert defaults["show_context_meter"] is True and defaults["thinking_effort"] == "default"
    assert defaults["accent_color"] == "" and defaults["voice_orb_enabled"] is True
    assert defaults["window_opacity"] == 0.93 and defaults["maximize_opaque"] is True
    assert main.get_api_key() == ""


def test_config_keeps_every_default_and_the_written_value():
    fresh()
    main.save_app_config({"theme": "light", "extra_key": 1})
    raw = main.CONFIG_PATH.read_text(encoding="utf-8")
    assert raw == json.dumps(main.load_app_config(), indent=4), "config.json drifted"
    on_disk = json.loads(raw)
    assert CONFIG_KEYS <= set(on_disk), "defaults were not seeded"
    assert on_disk["theme"] == "light" and on_disk["extra_key"] == 1


def test_api_key_round_trip_strips_and_isolates():
    fresh()
    main.save_api_key("  secret123  ")
    raw = main.API_CONFIG_PATH.read_text(encoding="utf-8")
    assert raw == json.dumps({"gemini_api_key": "secret123"}, indent=4), raw
    assert main.get_api_key() == "secret123"
    assert set(main.load_app_config()) == CONFIG_KEYS, "api key leaked into config"


def test_corrupt_files_fall_back_without_raising():
    for corrupt in ("not json at all", "[1, 2, 3]", '{"gemini_api_key": 42}'):
        fresh()
        main.CONFIG_PATH.write_text(corrupt, encoding="utf-8")
        main.API_CONFIG_PATH.write_text(corrupt, encoding="utf-8")
        # A config.json that is a dict still merges unknown keys, as before.
        assert CONFIG_KEYS <= set(main.load_app_config()), corrupt
        assert main.get_api_key() == ""


def test_environment_key_wins():
    fresh()
    main.save_api_key("from-file")
    os.environ["GEMINI_API_KEY"] = "  from-env  "
    assert main.get_api_key() == "from-env"
    del os.environ["GEMINI_API_KEY"]


def test_older_profile_and_archived_search():
    from gd_core.conversations import ConversationStore
    fresh()
    legacy = {"language": "vi", "theme": "dark", "voice_device": 3, "extension": {"keep": True}}
    main.CONFIG_PATH.write_text(json.dumps(legacy), encoding="utf-8")
    main.save_app_config({"startup_view": "last_opened"})
    cfg = main.load_app_config()
    assert all(cfg[key] == value for key, value in legacy.items())
    assert cfg["show_context_meter"] and cfg["thinking_effort"] == "default"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "older.json"
        chat = {"type": "chat", "id": "older", "title": "Đồ án",
                "messages": [{"role": "user", "content": "Lịch trình"}], "skills": ["notes"]}
        path.write_text(json.dumps(chat), encoding="utf-8")
        store = ConversationStore(Path(folder))
        row, = store.chat_rows()
        assert not row["pinned"] and "đồ án" in row["search"] and "lịch trình" in row["search"]
        assert json.loads(path.read_text(encoding="utf-8")) == chat
        store.set_status("older", "archived")
        assert not store.chat_rows()
        assert store.chat_rows(True)[0]["id"] == "older"
        assert store.load_conversation("older")["skills"] == ["notes"]


def test_cli_setup_without_qt_or_tk():
    from unittest.mock import patch
    fresh()
    cfg = main.load_app_config()
    with patch.object(sys.stdin, "isatty", return_value=True), patch("getpass.getpass", return_value=" dummy "), patch("builtins.input", return_value=""):
        result = main.console_setup(cfg, "test-model")
        assert result == {**cfg, "model": "test-model", "api_key": "dummy"}
        assert "api_key" not in cfg
    with patch.object(sys.stdin, "isatty", return_value=True), patch("getpass.getpass", side_effect=KeyboardInterrupt):
        assert main.console_setup(cfg, "test-model") is None
    assert not main.API_CONFIG_PATH.exists()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in tests:
        fn()
        print(f"OK  {fn.__name__}")
    print(f"\n{len(tests)} config checks passed")
