"""Offline Chat regressions. Use a temporary profile, scripted Gemini and hidden widgets."""
import os
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from google.genai import types

_PROFILE = tempfile.TemporaryDirectory(prefix="gd_chat_tests_")
os.environ["APPDATA"] = _PROFILE.name
import main
from gd_core.conversations import ConversationStore


def response(*parts):
    return SimpleNamespace(candidates=[SimpleNamespace(content=types.Content(role="model", parts=list(parts)))])


def tool(name, **args):
    return types.Part(function_call=types.FunctionCall(name=name, args=args))


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.client = MagicMock()
        self.models = self.client.models
        self.stop = threading.Event()
        self.session = main.AssistantSession(self.client)

    def test_simple_read_only_questions_skip_network(self):
        client = MagicMock()
        session = main.AssistantSession(client)
        chunks = []
        answer = session.ask_stream("[TEXT] What time is it?", chunks.append)
        self.assertEqual(chunks, [answer])
        self.assertEqual(session.history[-1].parts[0].text, answer)
        self.assertIn("CPU", session.ask("[VOICE] System stats"))
        client.models.generate_content_stream.assert_not_called()
        client.models.generate_content.assert_not_called()
        with patch.object(main, "send_message_with_tools", return_value="model") as send:
            self.assertEqual(session.ask("What time is it in Tokyo?"), "model")
            session.ask_stream("Current time", None, extra_parts=[types.Part(text="file")])
            session.set_skills(["example"])
            session.ask("Current time")
            self.assertEqual(send.call_count, 3)

    def test_fallback_after_tool_preamble_keeps_final_text_and_ids(self):
        calls = [types.Part(function_call=types.FunctionCall(name="get_current_time", id=ident),
                            thought_signature=b"signed") for ident in ("one", "two", None)]
        self.models.generate_content_stream.side_effect = [
            [response(types.Part(text="Checking"), *calls)], OSError("stream unavailable")
        ]
        self.models.generate_content.return_value = response(
            types.Part(text="internal", thought=True), types.Part(text="Done"))
        visible = []
        answer = self.session.ask_stream("test", visible.append)
        self.assertEqual(answer, "Checking\n\nDone")
        self.assertEqual("".join(visible), answer)
        contents = self.models.generate_content.call_args.kwargs["contents"]
        self.assertEqual(contents[-2].parts[1:], calls)
        self.assertEqual([part.function_response.id for part in contents[-1].parts], ["one", "two", None])

    def test_stop_at_stream_end_skips_dispatch_and_continuation(self):
        def chunks():
            yield response(tool("get_current_time"))
            self.stop.set()

        self.models.generate_content_stream.side_effect = [chunks(), []]
        with patch.object(main, "execute_tool_call") as run:
            self.session.ask_stream("time", lambda _: None, self.stop)
        run.assert_not_called()
        self.assertEqual(self.models.generate_content_stream.call_count, 1)
        self.assertFalse(any(p.function_call for c in self.session.history for p in c.parts))

    def test_stop_prevents_fallback(self):
        def fail(**kwargs):
            self.stop.set()
            raise OSError("interrupted")

        self.models.generate_content_stream.side_effect = fail
        self.session.ask_stream("hi", lambda _: None, self.stop)
        self.models.generate_content.assert_not_called()

    def test_stop_before_start_and_during_fallback(self):
        self.stop.set()
        self.session.ask_stream("cancelled", lambda _: None, self.stop)
        self.models.generate_content_stream.assert_not_called()
        self.stop.clear()

        def fallback(**kwargs):
            self.stop.set()
            return response(tool("get_current_time"))

        self.models.generate_content_stream.side_effect = OSError("no stream")
        self.models.generate_content.side_effect = fallback
        with patch.object(main, "execute_tool_call") as run:
            self.session.ask_stream("cancel fallback", lambda _: None, self.stop)
        run.assert_not_called()
        self.models.generate_content.assert_called_once()

    def test_denied_confirmations_never_dispatch(self):
        for name, args in (("close_app", {"app_name": "test"}), ("minimize_all", {}),
                           ("press_key", {"key": "ctrl+w"}), ("press_key", {"key": "Ctrl + W"})):
            with self.subTest(name=name, args=args), patch.object(main, name) as run, \
                    patch.object(main, "confirm_action", return_value=False) as confirm:
                result = main.execute_tool_call(name, args)
                confirm.assert_called_once()
                run.assert_not_called()
                self.assertEqual(result["status"], "FAILURE")

    def test_blocked_keys_never_offer_approval_or_reach_keyboard(self):
        with patch.object(main, "confirm_action") as confirm, patch("gd_core.local_tools.pyautogui.hotkey") as send:
            for key in ("alt+f4", "Alt + F4", "ctrl+alt+del", "win+l"):
                self.assertEqual(main.execute_tool_call("press_key", {"key": key})["status"], "FAILURE")
            confirm.assert_not_called()
            send.assert_not_called()

    def test_stop_between_tools_keeps_history_valid(self):
        self.models.generate_content_stream.side_effect = [
            [response(tool("get_current_time"), tool("get_current_time"))], []
        ]

        def first():
            self.stop.set()
            return {"status": "SUCCESS"}

        with patch.object(main, "get_current_time", side_effect=first) as run:
            self.session.ask_stream("time", lambda _: None, self.stop)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(self.models.generate_content_stream.call_count, 1)
        self.assertFalse(any(p.function_call for c in self.session.history for p in c.parts))

    def test_stop_during_confirmation(self):
        def approve(_prompt):
            self.stop.set()
            return True

        self.models.generate_content_stream.side_effect = [[response(tool("minimize_all"))], []]
        with patch.object(main, "confirm_action", side_effect=approve), patch.object(main, "minimize_all") as run:
            stages = []
            self.session.ask_stream("minimize", lambda _: None, self.stop,
                                    on_activity=lambda key, *_: stages.append(key))
        run.assert_not_called()
        self.assertIn("tool_stopped", stages)
        self.assertNotIn("tool_approved", stages)

    def test_completed_action_is_not_reported_as_cancelled(self):
        def finish():
            self.stop.set()
            return {"status": "SUCCESS"}

        stages = []
        with patch.object(main, "get_current_time", side_effect=finish):
            main._run_chat_tool("get_current_time", {}, self.stop, lambda key, *_: stages.append(key))
        self.assertEqual(stages, ["running_tool", "tool_success"])

    def test_old_memory_tool_payload_is_not_replayed_in_later_turns(self):
        main.remember_info("animal", "old-sentinel")
        self.addCleanup(main.forget_info, "animal")
        self.models.generate_content_stream.side_effect = [
            [response(tool("get_all_memory"))], [response(types.Part(text="looked up"))],
            [response(tool("forget_info", key="animal"))], [response(types.Part(text="forgotten"))],
        ]
        self.session.ask("look up")
        self.session.ask("forget")
        requests = self.models.generate_content_stream.call_args_list
        first = requests[1].kwargs["contents"][-1].parts[0].function_response
        self.assertEqual(first.response["result"]["data"]["animal"], "old-sentinel")
        last = [item.model_dump_json() for item in requests[-1].kwargs["contents"]]
        self.assertNotIn("old-sentinel", "".join(last))
        self.assertIn("looked up", "".join(last))

    def test_memory_refreshes_on_continuation_and_next_turn(self):
        main.remember_info("animal", "old-sentinel")
        self.addCleanup(main.forget_info, "animal")
        session = main.AssistantSession(self.client, personality="persona-marker")
        self.models.generate_content_stream.side_effect = [
            [response(tool("forget_info", key="animal"), tool("remember_info", key="animal", value="new-sentinel"))],
            OSError("use fallback"), [response(types.Part(text="next"))],
        ]
        self.models.generate_content.return_value = response(types.Part(text="done"))
        self.assertEqual(session.ask("replace"), "done")
        session.ask_stream("again", lambda _: None)
        first, continuation, second = self.models.generate_content_stream.call_args_list
        self.assertIn("old-sentinel", first.kwargs["config"].system_instruction)
        for call in (continuation, self.models.generate_content.call_args, second):
            prompt = call.kwargs["config"].system_instruction
            self.assertNotIn("old-sentinel", prompt)
            self.assertIn("new-sentinel", prompt)
            self.assertIn("persona-marker", prompt)


class ChatWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from PySide6.QtCore import Qt
        from ui_qt.chat_window import ChatWindow

        folder = tempfile.TemporaryDirectory(prefix="gd_chat_ui_")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.store = ConversationStore(self.folder / "history")
        self.client = MagicMock()
        self.root = main.ControllerLoop()
        self.addCleanup(self.root.destroy)
        self.enterContext(patch.object(main, "_active_root", None))
        self.enterContext(patch.object(main, "ConversationStore", return_value=self.store))
        self.enterContext(patch.object(main, "register_hotkey"))
        self.enterContext(patch.object(main, "ControllerLoop", return_value=self.root))
        self.enterContext(patch.object(self.root, "mainloop"))
        self.thread = self.enterContext(patch.object(main.threading, "Thread"))
        self.stream = self.client.models.generate_content_stream
        self.stream.return_value = [response(types.Part(text="first answer"))]
        self.ui = self.enterContext(patch.object(main, "get_qt_service")).return_value
        self.window = ChatWindow(main.get_theme("light"), "en", reduced_motion=True)
        self.window.setAttribute(Qt.WA_DontShowOnScreen)
        self.addCleanup(self.window.deleteLater)
        self.ui.open_chat_window.side_effect = lambda data: self.window.apply_op("open", data)
        self.ui.chat_op.side_effect = lambda op, data=None: self.window.apply_op(op, data) if op != "show" else None
        main.launch_chat_ui(self.client)
        self.root.after = lambda delay, cb: cb()
        self.event = self.ui.on_chat_event.call_args.args[0]
        self.window.event.connect(self.event)

    def submit(self, text):
        self.window.input_box.setPlainText(text)
        self.window.send_button.click()
        work = self.thread.call_args.kwargs
        work["target"](*work["args"])

    def test_temporary_chat_is_memory_only(self):
        self.event("menu", {"kind": "file", "rects": {}})
        self.ui.on_menu_trigger.call_args.args[0](2)
        key = self.window.sidebar._current
        self.assertTrue(key.startswith("temp-"))
        with patch.object(main, "load_memory") as memory:
            self.submit("private question")
            self.submit("follow up")
            memory.assert_not_called()
        self.assertIsNone(self.stream.call_args.kwargs["config"].tools)
        self.assertIn("private question", str(self.stream.call_args.kwargs["contents"]))
        self.window.input_box.setPlainText("private draft")
        self.event("sidebar_new", None)
        self.assertNotIn(key, self.window._drafts)
        self.assertEqual(self.store.list_conversations("chat"), [])
        self.submit("saved question")
        self.assertNotIn("private question", str(self.stream.call_args.kwargs["contents"]))
        self.assertEqual(len(self.store.list_conversations("chat")), 1)

    def test_retry_after_quota_error(self):
        from PySide6.QtWidgets import QPushButton
        error = RuntimeError("sensitive-detail")
        error.code = 429
        self.stream.side_effect = self.client.models.generate_content.side_effect = error
        self.submit("try again")
        text = self.window.transcript.toPlainText()
        self.assertIn("quota", text)
        self.assertNotIn("sensitive-detail", text)
        buttons = self.window.actions_bar.rows[-1][1].findChildren(QPushButton)
        self.assertIn("Retry", [b.text() for b in buttons])

    def test_regenerate_in_new_branch(self):
        self.submit("again")
        source = self.window.sidebar._current
        self.event("resend", (source, 0, None))
        work = self.thread.call_args.kwargs
        work["target"](*work["args"])
        branch = self.window.sidebar._current
        self.assertNotEqual(source, branch)
        for key in (source, branch):
            messages = self.store.load_conversation(key)["messages"]
            self.assertEqual([m["content"] for m in messages], ["again", "first answer"])

    def test_edit_branches_without_losing_history_or_draft(self):
        self.submit("keep")
        self.submit("replace")
        self.submit("later")
        original = self.window.sidebar._current
        self.window.input_box.setPlainText("draft")
        with patch("ui_qt.message_actions.QInputDialog.getMultiLineText", return_value=("edited", True)):
            self.window.actions_bar.edit(1, "replace")
        work = self.thread.call_args.kwargs
        work["target"](*work["args"])
        branch = self.store.load_conversation(self.window.sidebar._current)
        self.assertEqual([m["content"] for m in branch["messages"]], ["keep", "first answer", "edited", "first answer"])
        self.assertEqual(len(self.store.load_conversation(original)["messages"]), 6)
        self.event("sidebar_open", original)
        self.assertEqual(self.window.input_box.toPlainText(), "draft")

    def test_pins_persist_and_sort_first(self):
        a = self.store.create_conversation("chat", "Chat A")
        b = self.store.create_conversation("chat", "Chat B")
        self.event("sidebar_pin", b["id"])
        self.store.append_message(a["id"], "user", "updated")
        self.assertEqual(ConversationStore(self.store.dir_path).chat_rows()[0]["id"], b["id"])
        self.assertTrue(self.window.sidebar.list.item(0).text().startswith("★"))
        self.event("sidebar_pin", b["id"])
        self.assertFalse(self.store.load_conversation(b["id"])["pinned"])

    def test_search_titles_messages_archive_and_refresh(self):
        first = self.store.create_conversation("chat", "Travel")
        self.store.append_message(first["id"], "assistant", "Đà Nẵng")
        other = self.store.create_conversation("chat", "Books")
        self.store.create_conversation("code", "Travel code")
        self.event("sidebar_new", None)
        sidebar = self.window.sidebar

        def matches(query):
            sidebar.search.setText(query)
            return [sidebar.list.item(i).text() for i in range(sidebar.list.count())
                    if not sidebar.list.item(i).isHidden()]

        self.assertEqual(matches("travel"), ["Travel"])
        self.assertEqual(matches(" ĐÀ NẴNG "), ["Travel"])
        sidebar.search.returnPressed.emit()
        self.assertEqual(sidebar._current, first["id"])
        self.assertEqual(matches("missing"), [])
        self.event("sidebar_status", (first["id"], "archived"))
        self.assertEqual(matches("travel"), [])
        self.event("sidebar_archived", True)
        self.assertEqual(len(matches("travel")), 1)
        with patch.object(self.store, "load_conversation", wraps=self.store.load_conversation) as load:
            self.store.chat_rows(True)
            load.assert_not_called()
            self.store.save_conversation(dict(other, title="Renamed"))
            self.assertIn("Renamed", [r["title"] for r in self.store.chat_rows()])
            load.assert_called_once_with(other["id"])
        self.store.delete_conversation(other["id"])
        self.assertEqual(self.store.chat_rows(), [])

    def test_startup_new_or_last_opened_not_last_modified(self):
        first = self.store.create_conversation("chat", "Selected")
        self.store.append_message(first["id"], "assistant", "Saved answer")
        other = self.store.create_conversation("chat", "Newer")
        self.event("sidebar_open", first["id"])
        self.store.append_message(other["id"], "user", "Later message")
        self.assertEqual(main.load_app_config()["last_opened"], first["id"])
        with patch.object(main, "load_app_config", return_value=dict(main.load_app_config(), startup_view="new_chat")):
            main.launch_chat_ui(self.client)
            self.assertTrue(self.window._home)
            self.assertIsNone(self.window.sidebar._current)
        with patch.object(main, "load_app_config", return_value=dict(main.load_app_config(), startup_view="last_opened")):
            main.launch_chat_ui(self.client)
            self.assertEqual(self.window.sidebar._current, first["id"])
            self.assertIn("Saved answer", self.window.transcript.toPlainText())
            self.store.delete_conversation(first["id"])
            main.launch_chat_ui(self.client)
            self.assertTrue(self.window._home)
        self.assertEqual(len(self.store.list_conversations("chat")), 1)

    def test_new_code_startup_preserves_existing_and_warns(self):
        old = self.store.create_conversation("code", "Existing")
        config = dict(main.load_app_config(), startup_view="new_code")
        with patch.object(main, "load_app_config", return_value=config), \
                patch("gd_core.code_controller.CodeModeController") as controller:
            controller.return_value.conv = None
            main.launch_chat_ui(self.client)
            fresh = self.store.load_conversation(controller.call_args.kwargs["conversation_id"])
            self.assertNotEqual(fresh["id"], old["id"])
            self.assertEqual(fresh["type"], "code")
            self.assertEqual(fresh["messages"], [])
            self.assertEqual(self.ui.notice.call_args.args[1], main.get_text("code_wip_warning"))
            self.assertEqual(self.store.list_conversations("chat"), [])

    def test_voice_reports_local_tool_and_result(self):
        with patch("gd_core.voice.get_voice_assistant") as voice:
            voice.return_value.listen_dynamic.return_value = "What time is it?"
            self.event("mic", None)
            self.thread.call_args.kwargs["target"]()
        self.assertIn("get_current_time", self.window.tool_calls.toolTip())
        self.assertIn("Completed", self.window.tool_calls.toolTip())
        self.stream.assert_not_called()

    def test_failed_tool_and_fallback_activity(self):
        self.stream.side_effect = [OSError("unavailable"), [response(types.Part(text="finished"))]]
        self.client.models.generate_content.return_value = response(tool("read_local_file", file_path="secret.txt"))
        with patch.object(main, "execute_tool_call", return_value={"status":"FAILURE", "message":"secret"}):
            self.submit("read")
        labels = [c.args[1]["text"] for c in self.ui.chat_op.call_args_list if c.args[0] == "status"]
        self.assertIn(main.get_text("stream_fallback"), labels)
        self.assertIn("Failed", self.window.tool_calls.toolTip())
        self.assertNotIn("secret", self.window.tool_calls.toolTip())

    def test_tool_decisions_and_redaction(self):
        self.enterContext(patch.object(main, "_qt_service", self.ui))
        for allowed, expected in ((True, "Approved → Completed"), (False, "Blocked")):
            self.stream.side_effect = [[response(tool("close_app", app_name="private-sentinel"))],
                                       [response(types.Part(text="done"))]]
            self.ui.request_chat_permission.return_value = allowed
            with patch.object(main, "close_app", return_value={"status": "SUCCESS", "message": "private-result"}) as close, patch.object(main, "log_debug") as log:
                self.submit("close")
                self.assertEqual(close.called, allowed)
                self.assertNotIn("private-", str(log.call_args_list))
            details = self.window.tool_calls.toolTip()
            self.assertIn("Requested", details)
            self.assertIn(expected, details)
            self.assertNotIn("private-", details)

    def test_tool_activity_safe_and_per_conversation(self):
        self.assertEqual(set(main.TOOL_REGISTRY), set(main.CHAT_ACTIONS))
        self.stream.side_effect = [
            [response(tool("search_files", query="private-sentinel"))],
            [response(types.Part(text="done"))],
        ]
        with patch.object(main, "execute_tool_call", return_value={"status":"SUCCESS", "message":"hidden-result"}):
            self.submit("find it")
        labels = [c.args[1]["text"] for c in self.ui.chat_op.call_args_list if c.args[0] == "status"]
        self.assertIn("Finding files…", labels)
        self.assertIn("Sending tool results…", labels)
        self.assertIn("Writing reply…", labels)
        details = self.window.tool_calls.toolTip()
        self.assertIn("search_files", details)
        self.assertIn("Completed", details)
        self.assertNotIn("private-sentinel", details)
        self.assertNotIn("hidden-result", details)
        original = self.window.sidebar._current
        self.event("sidebar_new", None)
        self.assertTrue(self.window.tool_calls.isHidden())
        self.submit("What time is it?")
        self.assertIn("get_current_time", self.window.tool_calls.toolTip())
        self.event("sidebar_open", original)
        self.assertEqual(self.window.tool_calls.toolTip(), details)

    def test_effort_and_usage_follow_the_active_chat(self):
        reply = response(types.Part(text="finished"))
        reply.usage_metadata = SimpleNamespace(prompt_token_count=5000, candidates_token_count=12)
        self.stream.return_value = [reply]
        self.window.model_combo.effortChanged.emit("low")
        self.assertEqual(main.load_app_config()["thinking_effort"], "low")
        self.submit("Hello")
        self.assertEqual(self.stream.call_args.kwargs["config"].thinking_config.thinking_level, "LOW")
        self.assertIn("5,012", self.window.context_label.toolTip())
        self.event("sidebar_new", None)
        self.assertIn("~0", self.window.context_label.toolTip())
        self.assertEqual(self.window.model_combo.effort, "low")
        self.event("model_changed", "custom-model")
        self.assertEqual(main.load_app_config()["thinking_effort"], "default")
        self.assertTrue(self.window.context_bar.isHidden())
        self.submit("Hello again")
        self.assertIsNone(self.stream.call_args.kwargs["config"].thinking_config)

    def test_interrupted_reply_is_marked_and_not_saved_as_success(self):
        def chunks():
            yield response(types.Part(text="partial text"), tool("get_current_time"))
            raise OSError("dropped")

        self.stream.return_value = chunks()
        with patch.object(main, "execute_tool_call") as run:
            self.submit("hello")
        run.assert_not_called()
        self.client.models.generate_content.assert_not_called()
        visible = self.window.transcript.toPlainText()
        self.assertIn("partial text", visible)
        self.assertIn("interrupted", visible.lower())
        conv, = self.store.list_conversations("chat")
        self.assertEqual([msg["role"] for msg in conv["messages"]], ["user"])

    def queue(self, path):
        self.event("attach_files", [str(path)])

    def test_missing_attachment_keeps_draft_and_does_not_send(self):
        path = self.folder / "missing.pdf"
        self.queue(path)
        self.window.input_box.setPlainText("draft")
        self.window.send_button.click()
        self.assertEqual(self.window.input_box.toPlainText(), "draft")
        self.assertIn(path.name, str(self.ui.notice.call_args))
        self.stream.assert_not_called()
        self.assertFalse(any(c["messages"] for c in self.store.list_conversations("chat")))

    def test_ascii_pdf_is_binary_and_rich_xlsx_cells_stay_together(self):
        pdf = self.folder / "doc.PDF"
        pdf.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF")
        sheet = self.folder / "data.xlsx"
        with zipfile.ZipFile(sheet, "w") as z:
            z.writestr("xl/sharedStrings.xml", '<sst><si><r><t>First </t></r><r><t>label</t></r></si><si><t>Second</t></si></sst>')
            z.writestr("xl/worksheets/sheet1.xml", '<worksheet><row><c t="s"><v>0</v></c><c t="s"><v>1</v></c></row></worksheet>')
        self.queue(pdf)
        self.queue(sheet)
        self.submit("read")
        parts = self.stream.call_args.kwargs["contents"][0].parts
        self.assertIn("First label | Second", parts[0].text)
        self.assertNotIn("%PDF", parts[0].text)
        self.assertEqual(parts[1].inline_data.mime_type, "application/pdf")
        self.assertEqual(parts[1].inline_data.data, pdf.read_bytes())

    def test_delayed_microphone_error_restores_ui(self):
        self.window.mic_button.click()
        pending = []
        self.root.after = lambda delay, callback: pending.append(callback)
        with patch("gd_core.voice.get_voice_assistant") as get_voice:
            get_voice.return_value.listen_dynamic.side_effect = OSError("disconnected")
            self.thread.call_args.kwargs["target"]()
        for cb in pending:
            cb()
        visible = self.window.transcript.toPlainText()
        self.assertIn("microphone", visible.lower())
        self.assertTrue(self.window.input_box.isEnabled())

    def test_skills_preserve_messages_and_rename(self):
        self.submit("hello")
        conv, = self.store.list_conversations("chat")
        self.store.rename_conversation(conv["id"], "renamed")
        self.event("skills_open", None)
        self.ui.on_skills_changed.call_args.args[0](["user:sample"])
        saved = self.store.load_conversation(conv["id"])
        self.assertEqual(saved["messages"], conv["messages"])
        self.assertEqual(saved["title"], "renamed")
        self.assertEqual(saved["skills"], ["user:sample"])

    def test_chat_file_menu_opens_settings(self):
        self.event("menu", {"kind": "file", "rects": {}})
        items = self.ui.show_menu.call_args.args[0]
        self.assertEqual(items[0]["label"], main.get_text("menu_settings", "en"))
        self.assertEqual(items[1]["label"], main.get_text("skills_title", "en"))
        with patch.object(main, "get_api_key", return_value="dummy"), patch("gd_core.voice.get_input_devices", return_value=[]):
            self.ui.on_menu_trigger.call_args.args[0](0)
            self.ui.open_settings.assert_called_once()

    def test_failed_voice_hotkey_save_preserves_working_binding(self):
        previous = {"voice": {"keys": "ctrl+alt+9", "handle": "old", "callback": lambda: None}}
        with patch.object(main, "get_api_key", return_value="dummy"), patch("gd_core.voice.get_input_devices", return_value=[]), \
                patch.object(main, "_hotkey_registry", previous), \
                patch.object(main, "update_hotkey", side_effect=lambda action, keys: action != "voice"):
            self.event("settings_open", None)
            values = self.ui.open_settings.call_args.args[0]
            self.ui.on_settings_saved.call_args.args[0](dict(values, hotkey_voice="wrong"))
            self.assertEqual(self.ui.notice.call_args.args[2], "warning")
        self.assertEqual(main.load_app_config()["hotkey_voice"], "ctrl+alt+9")

    def test_fallback_is_shown_and_saved_exactly_once(self):
        self.stream.side_effect = [[response(types.Part(text="One"), tool("get_current_time"))], OSError("offline")]
        self.client.models.generate_content.return_value = response(types.Part(text="Final answer"))
        self.submit("hello")
        visible = self.window.transcript.toPlainText()
        self.assertEqual(visible.count("Final answer"), 1)
        conv, = self.store.list_conversations("chat")
        self.assertEqual(conv["messages"][-1]["content"], "One\n\nFinal answer")

    def test_model_keeps_exchange(self):
        self.submit("hello")
        self.window.model_combo.setCurrentIndex(1)
        self.submit("next")
        request = self.stream.call_args.kwargs
        self.assertEqual(request["model"], main.COMMON_GEMINI_MODELS[1])
        self.assertEqual([m.parts[0].text for m in request["contents"][:3]],
                         ["[TEXT] hello", "first answer", "[TEXT] next"])

    def test_archived_row_offers_working_restore(self):
        from ui_qt.menu import PopupMenu
        self.submit("Archive this")
        conv, = self.store.list_conversations("chat")
        self.event("sidebar_status", (conv["id"], "archived"))
        self.assertFalse(self.store.list_conversations("chat"))
        self.event("sidebar_archived", True)
        sidebar = self.window.sidebar
        item = sidebar.list.item(0)
        with patch.object(PopupMenu, "popup_at_cursor"):
            sidebar._show_context_menu(sidebar.list.visualItemRect(item).center())
        actions = {a.text(): a for a in sidebar._ctx_menu.actions()}
        restore = main.get_text("ctx_unarchive", "en")
        self.assertIn(restore, actions)
        self.assertNotIn(main.get_text("ctx_to_code", "en"), actions)
        actions[restore].trigger()
        self.assertEqual(self.store.list_conversations("chat")[0]["id"], conv["id"])

    def test_deleting_chat_removes_private_draft(self):
        self.submit("Example")
        conv, = self.store.list_conversations("chat")
        self.window.input_box.setPlainText("private draft")
        self.event("sidebar_delete", conv["id"])
        self.assertEqual(self.window.input_box.toPlainText(), "")
        self.assertNotIn(conv["id"], self.window._drafts)

    def test_duplicate_send_before_ui_update_is_ignored(self):
        self.event("send", "first")
        self.event("send", "second")
        conv, = self.store.list_conversations("chat")
        self.assertEqual([m["content"] for m in conv["messages"]], ["first"])

    def test_new_chat_drops_queued_file(self):
        path = self.folder / "sample.txt"
        path.write_text("private-sentinel")
        self.event("attach_files", [str(path)])
        self.assertEqual(len(self.window._chip_widgets), 1)
        self.event("sidebar_new", None)
        self.assertFalse(self.window._chip_widgets)
        self.submit("unrelated")
        self.assertNotIn("private-sentinel", str(self.stream.call_args.kwargs["contents"]))

    def test_parallel_chats_keep_drafts_and_stream_separate(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.event("send", "first question")
        first = self.thread.call_args.kwargs
        a = self.store.list_conversations("chat")[0]["id"]
        box = self.window.input_box
        self.assertTrue(box.isEnabled())
        QTest.keyClicks(box, "follow up")
        QTest.keyClick(box, Qt.Key_Return)
        self.assertEqual(box.toPlainText(), "follow up\n")
        self.event("sidebar_new", None)
        self.assertFalse(self.window._stop_mode)
        self.assertEqual(box.toPlainText(), "")
        self.event("send", "second question")
        second = self.thread.call_args.kwargs
        b = next(c["id"] for c in self.store.list_conversations("chat") if c["id"] != a)
        box.setPlainText("draft B")

        def chunks():
            yield response(types.Part(text="alpha"))
            self.assertNotIn("alpha", self.window.transcript.toPlainText())
            self.event("sidebar_open", a)
            self.assertIn("alpha", self.window.transcript.toPlainText())
            self.assertEqual(box.toPlainText(), "follow up\n")
            yield response(types.Part(text=" beta"))
            self.assertIn("alpha beta", self.window.transcript.toPlainText())
            self.assertTrue(self.window._stop_mode)
            self.event("sidebar_open", b)

        self.stream.return_value = chunks()
        first["target"](*first["args"])
        self.assertTrue(self.window._stop_mode)
        self.assertEqual(box.toPlainText(), "draft B")
        self.assertNotIn("alpha", self.window.transcript.toPlainText())
        self.stream.return_value = [response(types.Part(text="other answer"))]
        second["target"](*second["args"])
        self.assertFalse(self.window._stop_mode)
        self.assertEqual(box.toPlainText(), "draft B")
        self.assertEqual(self.store.load_conversation(a)["messages"][-1]["content"], "alpha beta")
        self.assertEqual(self.store.load_conversation(b)["messages"][-1]["content"], "other answer")

    def test_deleting_inflight_chat_discards_late_chunks(self):
        def chunks():
            yield response(types.Part(text="partial"))
            conv, = self.store.list_conversations("chat")
            self.event("sidebar_delete", conv["id"])
            yield response(types.Part(text="late"))
        self.stream.return_value = chunks()
        self.submit("delete this")
        self.assertEqual(self.store.list_conversations("chat"), [])
        self.assertFalse(self.window._stop_mode)
        self.assertEqual(self.window.transcript.toPlainText(), "")

    def test_stop_only_affects_the_visible_chat(self):
        self.event("send", "first")
        first = self.thread.call_args.kwargs
        self.event("sidebar_new", None)
        self.event("send", "second")
        second = self.thread.call_args.kwargs
        self.window.send_button.click()
        self.assertFalse(first["args"][1].stop.is_set())
        self.assertTrue(second["args"][1].stop.is_set())
        second["target"](*second["args"])
        self.assertFalse(self.window._stop_mode)
        first["target"](*first["args"])
        self.assertNotIn("first answer", self.window.transcript.toPlainText())

    def test_switch_during_stream_keeps_reply_in_original_chat(self):
        other = self.store.create_conversation("chat", title="other")

        def chunks():
            yield response(types.Part(text="private"))
            self.event("sidebar_open", other["id"])
            self.ui.chat_op.reset_mock()
            yield response(types.Part(text=" answer"))

        self.stream.return_value = chunks()
        self.submit("first")
        self.assertFalse(any(c.args[0] in ("stream_finish", "stream_replace", "stream_delta") for c in self.ui.chat_op.call_args_list))
        self.assertNotIn("private", self.window.transcript.toPlainText())
        self.assertEqual(self.store.load_conversation(other["id"])["messages"], [])
        original = next(c for c in self.store.list_conversations("chat") if c["id"] != other["id"])
        self.assertEqual(original["messages"][-1]["content"], "private answer")

    def test_switch_to_existing_chat_clears_attachment(self):
        self.submit("first")
        conv_id = self.store.create_conversation("chat", title="other")["id"]
        path = self.folder / "queued.txt"
        path.write_text("private-sentinel")
        self.event("attach_files", [str(path)])
        self.event("sidebar_open", conv_id)
        self.submit("second")
        self.assertNotIn("private-sentinel", str(self.stream.call_args.kwargs["contents"]))

    def test_reopen_before_finish_restores_reply_once_and_keeps_context(self):
        self.submit("first")
        original, = self.store.list_conversations("chat")
        other = self.store.create_conversation("chat", title="other")

        def chunks():
            yield response(types.Part(text="late"))
            for conv_id in [other["id"], original["id"]]:
                self.event("sidebar_open", conv_id)
            yield response(types.Part(text=" reply"))

        self.stream.return_value = chunks()
        self.submit("second")
        self.assertEqual(self.window.transcript.toPlainText().count("late reply"), 1)
        self.stream.return_value = [response(types.Part(text="ok"))]
        self.submit("third")
        sent = self.stream.call_args.kwargs["contents"]
        # Resuming the worker preserves the original provider chunk boundaries.
        replies = ["".join(p.text or "" for p in c.parts) for c in sent if c.role == "model"]
        self.assertEqual(replies.count("late reply"), 1)

    def test_stop_button_during_stream_cancels_tool(self):
        def chunks():
            yield response(tool("get_current_time"))
            self.window.send_button.click()

        self.stream.return_value = chunks()
        with patch.object(main, "execute_tool_call") as run:
            self.submit("time")
        run.assert_not_called()
        self.stream.assert_called_once()


if __name__ == "__main__":
    unittest.main()
