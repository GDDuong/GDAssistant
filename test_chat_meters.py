"""Offline checks for Chat usage and effort controls."""
import os
import tempfile
import unittest
from unittest.mock import Mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="gd_meters_")

from PySide6.QtWidgets import QApplication, QMenu
from google.genai import types
import main
from gd_core.chat_models import context_limit, efforts, thinking_config
from ui_qt.chat_window import ChatWindow
from ui_qt.settings_window import SettingsWindow
from ui_tk.themes import get_theme


class ChatMeters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_models(self):
        self.assertIsNone(thinking_config("custom", "high"))
        self.assertIsNone(context_limit("custom"))
        self.assertIsNone(thinking_config(main.DEFAULT_MODEL, "default"))
        self.assertNotIn("minimal", efforts("gemini-3.1-pro-preview"))
        self.assertEqual(thinking_config("gemini-2.5-flash-lite", "low").thinking_budget, 1024)
        self.assertEqual(set(main.COMMON_GEMINI_MODELS), {m for m in main.COMMON_GEMINI_MODELS if context_limit(m)})

    def test_usage_and_config(self):
        for fallback in (False, True):
            client = Mock()
            reply = types.GenerateContentResponse(
                candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part(text="OK")]))],
                usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=200, candidates_token_count=7))
            stream = client.models.generate_content_stream
            stream.return_value = [reply]
            if fallback:
                stream.side_effect = RuntimeError("no stream")
                client.models.generate_content.return_value = reply
            session = main.AssistantSession(client)
            session.effort = "low"
            self.assertEqual(session.ask("Reply OK"), "OK")
            self.assertEqual(session.context_tokens, 207)
            call = client.models.generate_content if fallback else stream
            self.assertEqual(call.call_args.kwargs["config"].thinking_config.thinking_level, "LOW")
            self.assertIsNone(session.config.thinking_config)
            session.ask("What time is it?")
            self.assertIsNone(session.context_tokens)

    def test_settings(self):
        for lang in ("en", "vi"):
            w = SettingsWindow(dict(api_key="dummy", model=main.DEFAULT_MODEL,
                                    models=list(main.COMMON_GEMINI_MODELS), thinking_effort="high"),
                               get_theme("light"), lang)
            self.addCleanup(w.deleteLater)
            w.show()
            self.app.processEvents()
            self.assertTrue(w._context_check.isChecked())
            self.assertEqual(w._startup_combo.currentData(), "new_chat")
            w._startup_combo.setCurrentIndex(w._startup_combo.findData("last_opened"))
            self.assertEqual(w._effort_combo.currentData(), "high")
            w._model_combo.setEditText("custom")
            self.assertFalse(w._effort_combo.isEnabled())
            self.assertEqual(w._effort_combo.currentData(), "default")
            w._context_check.setChecked(False)
            out = []
            w.saved.connect(out.append)
            w._save()
            self.assertFalse(out[0]["show_context_meter"])
            self.assertEqual(out[0]["startup_view"], "last_opened")
            self.assertEqual(out[0]["thinking_effort"], "default")

    def test_menu_and_context(self):
        w = ChatWindow(get_theme("dark"), "en", reduced_motion=True)
        self.addCleanup(w.deleteLater)
        w.apply_op("models", dict(models=[main.DEFAULT_MODEL, "custom"], model=main.DEFAULT_MODEL))
        data = dict(visible=True, tokens=524288, model=main.DEFAULT_MODEL, effort="high", estimated=False)
        w.apply_op("context", data)
        self.assertEqual(w.context_bar.value(), 500)
        self.assertIn("1,048,576", w.context_label.toolTip())
        events = []
        w.event.connect(lambda *args: events.append(args))
        w.model_combo.showPopup()
        menu = w.model_combo.findChild(QMenu)
        submenu = menu.actions()[0].menu()
        self.assertIn("High", submenu.title())
        submenu.actions()[0].trigger()
        self.assertIn(("thinking_changed", "default"), events)
        menu.actions()[-1].trigger()
        self.assertIn(("model_changed", "custom"), events)
        menu.close()
        w.apply_op("context", dict(data, estimated=True, model="custom", effort="default"))
        self.assertIn("~524,288", w.context_label.text())
        self.assertTrue(w.context_bar.isHidden())
        w.apply_op("context", dict(data, visible=False))
        self.assertTrue(w.context_label.isHidden())


if __name__ == "__main__":
    unittest.main()
