"""Offline Chat regressions. Use a temporary profile, scripted Gemini and hidden widgets."""
import os
import tempfile
import threading
import tkinter as tk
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
            self.session.ask_stream("minimize", lambda _: None, self.stop)
        run.assert_not_called()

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
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="gd_chat_ui_")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.store = ConversationStore(self.folder / "history")
        self.client = MagicMock()
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.enterContext(patch.object(main, "_active_root", None))
        self.enterContext(patch.object(main, "ConversationStore", return_value=self.store))
        self.enterContext(patch.object(main, "register_hotkey"))
        self.enterContext(patch.object(tk, "Tk", return_value=self.root))
        self.enterContext(patch.object(self.root, "mainloop"))
        self.thread = self.enterContext(patch.object(main.threading, "Thread"))
        self.stream = self.client.models.generate_content_stream
        self.stream.return_value = [response(types.Part(text="first answer"))]
        self.enterContext(patch.object(main, "bring_to_foreground"))
        main.launch_chat_ui(self.client)
        self.root.after = lambda delay, cb: cb()
        self.sidebar = next(w for w in self.root.winfo_children() if isinstance(w, main.ConversationSidebar))
        self.frame = next(w for w in self.root.winfo_children() if w.grid_slaves(row=1, column=4))
        self.entry = self.button(1)
        self.transcript = next(w for w in self.frame.winfo_children() if w.grid_info().get("row") == 0).winfo_children()
        self.transcript = next(w for w in self.transcript if isinstance(w, tk.Text))

    def button(self, column):
        return self.frame.grid_slaves(row=1, column=column)[0]

    def submit(self, text):
        self.entry.insert(0, text)
        self.button(2).invoke()
        work = self.thread.call_args.kwargs
        work["target"](*work["args"])

    def test_interrupted_reply_is_marked_and_not_saved_as_success(self):
        def chunks():
            yield response(types.Part(text="partial text"), tool("get_current_time"))
            raise OSError("dropped")

        self.stream.return_value = chunks()
        with patch.object(main, "execute_tool_call") as run:
            self.submit("hello")
        run.assert_not_called()
        self.client.models.generate_content.assert_not_called()
        visible = self.transcript.get("1.0", "end")
        self.assertIn("partial text", visible)
        self.assertIn("interrupted", visible.lower())
        conv, = self.store.list_conversations("chat")
        self.assertEqual([msg["role"] for msg in conv["messages"]], ["user"])

    def queue(self, path):
        with patch("tkinter.filedialog.askopenfilenames", return_value=[str(path)]):
            self.button(0).invoke()

    def test_missing_attachment_keeps_draft_and_does_not_send(self):
        path = self.folder / "missing.pdf"
        self.queue(path)
        with patch("tkinter.messagebox.showerror") as error:
            self.entry.insert(0, "draft")
            self.button(2).invoke()
            self.assertEqual(self.entry.get(), "draft")
            self.assertIn(path.name, str(error.call_args))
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
        self.button(4).invoke()
        pending = []
        self.root.after = lambda delay, callback: pending.append(callback)
        with patch("gd_core.voice.get_voice_assistant") as get_voice:
            get_voice.return_value.listen_dynamic.side_effect = OSError("disconnected")
            self.thread.call_args.kwargs["target"]()
        for cb in pending:
            cb()
        visible = self.transcript.get("1.0", "end")
        self.assertIn("microphone", visible.lower())
        self.assertEqual(str(self.entry["state"]), "normal")

    def test_skills_preserve_messages_and_rename(self):
        self.submit("hello")
        conv, = self.store.list_conversations("chat")
        self.store.rename_conversation(conv["id"], "renamed")
        with patch("ui_tk.skill_dialog.SkillDialog") as dialog:
            self.button(3).invoke()
            dialog.call_args.args[4](["user:sample"])
        saved = self.store.load_conversation(conv["id"])
        self.assertEqual(saved["messages"], conv["messages"])
        self.assertEqual(saved["title"], "renamed")
        self.assertEqual(saved["skills"], ["user:sample"])

    def test_failed_voice_hotkey_save_preserves_working_binding(self):
        previous = {"voice": {"keys": "ctrl+alt+9", "handle": "old", "callback": lambda: None}}
        with patch.object(main, "get_api_key", return_value="dummy"), patch("gd_core.voice.get_input_devices", return_value=[]), \
                patch.object(main, "_hotkey_registry", previous), \
                patch.object(main, "update_hotkey", side_effect=lambda action, keys: action != "voice"):
            menu = next(w for w in self.root.winfo_children() if isinstance(w, tk.Menu)
                        and w.entrycget(0, "label") == main.get_text("menu_settings", "en"))
            menu.invoke(0)
            dialog = next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)
                          and w.title() == main.get_text("settings_title", "en"))
            with patch("tkinter.messagebox.showwarning") as warning:
                for frame in dialog.winfo_children():
                    for button in frame.winfo_children():
                        if isinstance(button, tk.Button) and button["text"] == main.get_text("btn_save", "en"):
                            button.invoke()
                warning.assert_called_once()
        self.assertEqual(main.load_app_config()["hotkey_voice"], "ctrl+alt+9")

    def test_fallback_is_shown_and_saved_exactly_once(self):
        self.stream.side_effect = [[response(types.Part(text="One"), tool("get_current_time"))], OSError("offline")]
        self.client.models.generate_content.return_value = response(types.Part(text="Final answer"))
        self.submit("hello")
        visible = self.transcript.get("1.0", "end")
        self.assertEqual(visible.count("Final answer"), 1)
        conv, = self.store.list_conversations("chat")
        self.assertEqual(conv["messages"][-1]["content"], "One\n\nFinal answer")

    def test_model_keeps_exchange(self):
        from tkinter import ttk

        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)

        self.submit("hello")
        menu = next(w for w in self.root.winfo_children() if isinstance(w, tk.Menu)
                    and w.entrycget(0, "label") == main.get_text("menu_settings", "en"))
        with patch.object(main, "get_api_key", return_value="dummy"), patch("gd_core.voice.get_input_devices", return_value=[]), \
                patch.object(main, "update_hotkey", return_value=True), \
                patch("tkinter.messagebox.showinfo"), patch("tkinter.messagebox.showerror") as error:
            menu.invoke(0)
            dialog = next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)
                          and w.title() == main.get_text("settings_title", "en"))
            next(w for w in widgets(dialog) if isinstance(w, ttk.Combobox)).set("new-model")
            next(w for w in widgets(dialog) if isinstance(w, tk.Button)
                 and w["text"] == main.get_text("btn_save", "en")).invoke()
            error.assert_not_called()
        self.submit("next")
        request = self.stream.call_args.kwargs
        self.assertEqual(request["model"], "new-model")
        self.assertEqual([m.parts[0].text for m in request["contents"][:3]],
                         ["[TEXT] hello", "first answer", "[TEXT] next"])

    def test_new_chat_drops_queued_file(self):
        path = self.folder / "sample.txt"
        path.write_text("private-sentinel")
        with patch("tkinter.filedialog.askopenfilenames", return_value=[str(path)]):
            self.button(0).invoke()
        self.sidebar.on_new()
        self.submit("unrelated")
        self.assertNotIn("private-sentinel", str(self.stream.call_args.kwargs["contents"]))

    def test_switch_during_stream_keeps_reply_in_original_chat(self):
        other = self.store.create_conversation("chat", title="other")
        self.store.append_message(other["id"], "user", "unrelated")

        def chunks():
            yield response(types.Part(text="private"))
            self.sidebar.on_open(other["id"])
            yield response(types.Part(text=" answer"))

        self.stream.return_value = chunks()
        self.submit("first")
        visible = self.transcript.get("1.0", "end")
        self.assertIn("unrelated", visible)
        self.assertNotIn("private", visible)
        original = next(c for c in self.store.list_conversations("chat") if c["id"] != other["id"])
        self.assertEqual(original["messages"][-1]["content"], "private answer")

    def test_switch_to_existing_chat_clears_attachment(self):
        self.submit("first")
        conv_id = self.store.create_conversation("chat", title="other")["id"]
        path = self.folder / "queued.txt"
        path.write_text("private-sentinel")
        with patch("tkinter.filedialog.askopenfilenames", return_value=[str(path)]):
            self.button(0).invoke()
        self.sidebar.on_open(conv_id)
        self.submit("second")
        self.assertNotIn("private-sentinel", str(self.stream.call_args.kwargs["contents"]))

    def test_reopen_before_finish_restores_reply_once_and_keeps_context(self):
        self.submit("first")
        original, = self.store.list_conversations("chat")
        other = self.store.create_conversation("chat", title="other")

        def chunks():
            yield response(types.Part(text="late"))
            for conv_id in [other["id"], original["id"]]:
                self.sidebar.on_open(conv_id)
            yield response(types.Part(text=" reply"))

        self.stream.return_value = chunks()
        self.submit("second")
        self.assertEqual(self.transcript.get("1.0", "end").count("late reply"), 1)
        self.stream.return_value = [response(types.Part(text="ok"))]
        self.submit("third")
        sent = self.stream.call_args.kwargs["contents"]
        self.assertEqual([c.parts[0].text for c in sent].count("late reply"), 1)

    def test_stop_button_during_stream_cancels_tool(self):
        def chunks():
            yield response(tool("get_current_time"))
            self.button(2).invoke()

        self.stream.return_value = chunks()
        with patch.object(main, "execute_tool_call") as run:
            self.submit("time")
        run.assert_not_called()
        self.stream.assert_called_once()


if __name__ == "__main__":
    unittest.main()
