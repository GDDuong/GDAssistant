"""Qt Chat regression checks. No user profile, live services or desktop input."""
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

_profile = tempfile.TemporaryDirectory(prefix="gd_qt_ui_")
os.environ["APPDATA"] = _profile.name
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main
from gd_core.translations import get_text
from ui_qt.chat_window import ChatWindow
from ui_qt.service import QtUiService
from ui_tk.themes import get_theme


class ChatUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def chat(self, lang="en", theme="dark", width=660):
        w = ChatWindow(get_theme(theme), lang, reduced_motion=True)
        self.addCleanup(w.deleteLater)
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.apply_op("models", {"model": main.DEFAULT_MODEL, "models": [main.DEFAULT_MODEL, "x" * 110]})
        w.resize(width, 480)
        w.show()
        self.app.processEvents()
        return w

    def test_greetings_follow_local_calendar_and_time(self):
        from datetime import datetime
        from ui_qt.greetings import home_greeting
        with patch("ui_qt.greetings.choice", side_effect=lambda options: options[0]) as pick:
            for hour, greeting in [(4, "Still up?"), (5, "Good morning!"),
                                   (12, "Good afternoon!"), (17, "Good evening!"),
                                   (22, "One more thing tonight?")]:
                self.assertEqual(home_greeting("en", now=datetime(2027, 3, 1, hour)), greeting)
                self.assertIn("New week, new goals?", pick.call_args.args[0])
                self.assertIn("New month, new plans?", pick.call_args.args[0])
            home_greeting("en", now=datetime(2027, 3, 6))
            choices = pick.call_args.args[0]
            self.assertIn("Happy weekend!", choices)
            self.assertIn("Plans for Mar 6?", choices)
            self.assertIn("What’s on for Saturday?", choices)
            self.assertEqual(home_greeting("en", "Happy New Year!", datetime(2028, 1, 1)), "Hello, 2028!")
            self.assertIn("Việt Nam", home_greeting("vi", now=datetime(2027, 9, 2)))
            self.assertEqual(home_greeting("en", now=datetime(2027, 12, 25)), "Merry Christmas!")

    def test_recent_greetings_survive_reopening_on_a_holiday(self):
        from datetime import datetime
        from ui_qt.greetings import next_greeting
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, APPDATA=folder), \
                patch("ui_qt.greetings.datetime") as clock:
            clock.now.return_value = datetime(2027, 1, 1, 10)
            for lang in ("en", "vi"):
                seen = []
                for _ in range(160):
                    heading = next_greeting(lang, "")
                    self.assertNotIn(heading, seen[-80:])
                    seen.append(heading)
                self.assertGreaterEqual(len(set(seen)), 81)

    def test_new_chat_changes_heading_without_touching_drafts(self):
        for lang in ("en", "vi"):
            w = self.chat(lang)
            for _ in range(5):
                old = w.home_heading.text()
                w.apply_op("clear")
                self.assertNotEqual(old, w.home_heading.text())
            heading = w.home_heading.text()
            w.input_box.setPlainText("unfinished")
            w.hide()
            w.show()
            self.app.processEvents()
            self.assertEqual(w.home_heading.text(), heading)
            self.assertEqual(w.input_box.toPlainText(), "unfinished")

    def test_sidebar_actions_follow_visible_selection(self):
        w = self.chat()
        side = w.sidebar
        side.set_rows([dict(id="one", label="First"), dict(id="two", label="Second", search="second body")], "one")
        side.search.setText("body")
        self.assertEqual(side._current, "one")
        side.actions_button.click()
        self.assertTrue(side._ctx_menu.isVisible())
        side._ctx_menu.close()
        side.search.setText("absent")
        self.assertFalse(side.actions_button.isEnabled())
        side.search.clear()
        self.assertEqual(side.list.currentRow(), 0)
        self.assertTrue(w.input_box.tabChangesFocus())

    def test_sidebar_search_shortcut_and_tool_details(self):
        w = self.chat()
        if self.app.platformName() == "offscreen":
            # Window shortcuts require an active top-level Qt window.
            w.hide()
            w.setAttribute(Qt.WA_DontShowOnScreen, False)
            w.show()
        w.sidebar.toggle()
        w.activateWindow()
        self.app.processEvents()
        QTest.keyClick(w, Qt.Key_K, Qt.ControlModifier)
        self.app.processEvents()
        self.assertTrue(w.sidebar.search.isVisible())
        w.sidebar.set_rows([dict(id="id", label="Test")], "id")
        w.sidebar.list.setFocus()
        QTest.keyClick(w.sidebar.list, Qt.Key_F10, Qt.ShiftModifier)
        self.app.processEvents()
        self.assertTrue(w.sidebar._ctx_menu.isVisible())
        w.sidebar._ctx_menu.close()
        w.activateWindow()
        self.app.processEvents()
        QTest.keyClick(w, Qt.Key_L, Qt.ControlModifier)
        self.assertTrue(w.input_box.hasFocus())
        events = []
        w.event.connect(lambda op, _: events.append(op))
        QTest.keyClick(w, Qt.Key_N, Qt.ControlModifier)
        self.assertIn("sidebar_new", events)
        w.sidebar.search.setFocus()
        w.sidebar.search.setText("query")
        QTest.keyClick(w.sidebar.search, Qt.Key_Escape)
        self.assertFalse(w.sidebar.search.text())
        w.apply_op("stream_begin")
        w.apply_op("tool_calls", {"lines": ["get_current_time  ·  Completed  (0.01s)"]})
        w.apply_op("status", {"text": "Sending tool results…"})
        w.apply_op("context", dict(visible=True, tokens=100, model=main.DEFAULT_MODEL,
                                   estimated=True, effort="default"))
        self.app.processEvents()
        self.assertTrue(w.tool_calls.isVisible())
        self.assertGreaterEqual(w._status_label.height(), w._status_label.heightForWidth(w._status_label.width()))
        w.tool_calls.click()
        popup = self.app.activePopupWidget()
        self.assertIsNotNone(popup)
        self.assertIn("Completed", popup.actions()[0].defaultWidget().text())
        popup.close()

    def test_escape_stops_only_active_reply(self):
        w = self.chat()
        events = []
        w.event.connect(lambda *args: events.append(args))
        QTest.keyClick(w.input_box, Qt.Key_Escape)
        w.apply_op("send_mode", {"stop": True})
        w.input_box.setPlainText("next")
        QTest.keyClick(w.input_box, Qt.Key_Escape)
        self.assertEqual(events.count(("stop", None)), 1)
        self.assertEqual(w.input_box.toPlainText(), "next")

    def test_help_tabs(self):
        w = self.chat()
        w.help_button.click()
        tabs = w.help_window.tabs
        self.assertEqual(tabs.count(), 4)
        self.assertIn("Shift+Enter", tabs.widget(0).toPlainText())
        self.assertIn("circular arrows", tabs.widget(0).toPlainText())
        vi = self.chat("vi")
        vi.help_button.click()
        self.assertIn("bút chì", vi.help_window.tabs.widget(0).toPlainText())
        vi.help_window.close()
        self.assertIn("get_current_time", tabs.widget(2).toPlainText())
        self.assertIn("MIT License", tabs.widget(3).toPlainText())
        w.help_window.close()

    def test_localized_tray_restore_and_exit(self):
        from ui_qt.tray import AssistantTray
        w = self.chat()
        w.hide()
        exited = []
        tray = AssistantTray("Test", "vi", w.show, lambda: exited.append(True))
        self.addCleanup(tray.hide)
        self.assertEqual(tray.quit_action.text(), get_text("menu_exit", "vi"))
        self.assertEqual(tray.menu.defaultAction().text(), get_text("tray_open", "vi"))
        tray.activated.emit(tray.ActivationReason.Context)
        self.assertFalse(w.isVisible())
        tray.activated.emit(tray.ActivationReason.Trigger)
        self.assertTrue(w.isVisible())
        w.hide()
        tray.open_action.trigger()
        self.assertTrue(w.isVisible())
        tray.quit_action.trigger()
        self.assertEqual(exited, [True])
        self.assertFalse(tray.isVisible())

    def test_vector_message_controls(self):
        for lang, theme in (("vi", "light"), ("en", "dark")):
            w = self.chat(lang, theme)
            w.apply_op("append", dict(speaker="You", text="example"))
            w.apply_op("append", dict(speaker="GD", text="~~~py\n1\n~~~", markdown=True))
            buttons = [b for _, row, _ in w.actions_bar.rows for b in row.findChildren(QPushButton)]
            keys = ["edit", "copy_reply", "copy_code", "regenerate"]
            self.assertEqual([b.property("actionKey") for b in buttons], keys)
            for b, key in zip(buttons, keys):
                self.assertFalse(b.text())
                self.assertFalse(b.icon().isNull())
                self.assertEqual(b.toolTip(), main.get_text(key, lang))
                self.assertEqual(b.accessibleName(), b.toolTip())

    def test_copy_buttons_and_blocks(self):
        from ui_qt.message_actions import code_blocks
        w = self.chat()
        text = "Sample\n~~~py\n  x = 1\n~~~"
        w.apply_op("append", dict(speaker="GD", text=text, markdown=True))
        self.app.processEvents()
        buttons = w.actions_bar.rows[-1][1].findChildren(QPushButton)
        with patch("ui_qt.message_actions.QApplication.clipboard") as clipboard:
            buttons[0].click()
            clipboard.return_value.setText.assert_called_with(text)
            buttons[1].click()
            clipboard.return_value.setText.assert_called_with("  x = 1")
        self.assertEqual(len(list(code_blocks(text + "\n" + text))), 2)
        w.apply_op("clear")
        self.assertFalse(w.actions_bar.rows)

    def test_browser_links_survive_stream_and_theme_change(self):
        from PySide6.QtCore import QUrl
        w = self.chat()
        text = "[Docs](https://example.org/start?q=1) and https://example.com"
        w.apply_op("stream_begin")
        w.apply_op("stream_finish", {"text": text, "markdown": True})
        w._apply_palette(get_theme("light"))
        self.app.processEvents()
        with patch("ui_qt.chat_window.QDesktopServices.openUrl") as launch:
            for label, target in [("Docs", "https://example.org/start?q=1"),
                                  ("example.com", "https://example.com")]:
                cursor = w.transcript.document().find(label)
                self.assertFalse(cursor.isNull())
                cursor.setPosition(cursor.selectionStart() + 1)
                point = w.transcript.cursorRect(cursor).center()
                self.assertEqual(w.transcript.anchorAt(point), target)
                QTest.mouseClick(w.transcript.viewport(), Qt.LeftButton, pos=point)
                launch.assert_called_once_with(QUrl(target))
                launch.reset_mock()
            for url in ("file:///C:/example.txt", "javascript:void(0)", "relative/path"):
                w.transcript.anchorClicked.emit(QUrl(url))
            launch.assert_not_called()

    def test_gear_pinned_and_reply_motion(self):
        from PySide6.QtCore import QAbstractAnimation
        w = self.chat()
        events = []
        w.event.connect(lambda *args: events.append(args))
        gear = w.settings_button
        initial = gear.mapTo(w, gear.rect().center())
        for _ in range(2):
            w.sidebar.toggle()
            self.app.processEvents()
            self.assertTrue(gear.isVisible())
            self.assertEqual(gear.mapTo(w, gear.rect().center()), initial)
            QTest.mouseClick(gear, Qt.LeftButton)
        self.assertEqual(events.count(("settings_open", None)), 2)
        w.apply_op("send_mode", {"stop": True})
        self.assertTrue(w.reply_activity.isVisible())
        self.assertEqual(w.reply_activity.wave.state(), QAbstractAnimation.Stopped)
        w.apply_op("send_mode", {"stop": False})
        self.assertTrue(w.reply_activity.isHidden())
        moving = ChatWindow(get_theme("dark"), "en", reduced_motion=False)
        self.addCleanup(moving.deleteLater)
        moving.setAttribute(Qt.WA_DontShowOnScreen)
        moving.show()
        moving.apply_op("send_mode", {"stop": True})
        self.assertEqual(moving.reply_activity.wave.state(), QAbstractAnimation.Running)
        moving.hide()
        self.assertEqual(moving.reply_activity.wave.state(), QAbstractAnimation.Stopped)

    def test_rapid_switch_ends_on_selected_transcript(self):
        from PySide6.QtCore import QAbstractAnimation
        w = ChatWindow(get_theme("dark"), "en", reduced_motion=False)
        self.addCleanup(w.deleteLater)
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.show()
        w.apply_op("append", {"speaker": "You", "text": "first"})
        for i in range(4):
            w.apply_op("clear")
            w.apply_op("clear", {"conversation": True})
            w.apply_op("append", {"speaker": "GD", "text": f"reply {i}"})
            self.assertIs(w._content_stack.currentWidget(), w.chat_page)
            self.assertEqual(w._page_anim.state(), QAbstractAnimation.Stopped)
            QTest.qWait(15)
        QTest.qWait(300)
        self.assertEqual(w.transcript.toPlainText().strip(), "reply 3")
        self.assertEqual(w._page_effect.opacity(), 1.0)
        self.assertIs(w.composer.parent(), w.chat_composer_slot)

    def test_home_and_conversation_controls_fit(self):
        for lang in ("en", "vi"):
            for theme in ("light", "dark", "oled"):
                with self.subTest(lang=lang, theme=theme):
                    w = self.chat(lang, theme)
                    self.assertTrue(w.home_heading.wordWrap())
                    self.assertGreaterEqual(w.home_heading.height(), w.home_heading.heightForWidth(w.home_heading.width()))
                    for op in ("clear", "append"):
                        w.apply_op(op, {"text": "Test", "speaker": "You"})
                        self.app.processEvents()
                        self.assertLessEqual(w.minimumSizeHint().width(), w.width())
                        for button in (w.attach_button, w.skills_button, w.send_button, w.mic_button, w.model_combo):
                            self.assertTrue(button.isVisible())
                            self.assertTrue(w.composer.rect().contains(button.geometry()))
                    w.hide()

    def test_custom_accent_uses_readable_text(self):
        from ui_qt.contrast import text_on
        from ui_qt.chat_window import chat_stylesheet
        from ui_qt.settings_window import build_stylesheet
        for fill, ink in (("#ffffff", "#000000"), ("#000000", "#ffffff"),
                          ("#ffff00", "#000000"), ("#0000ff", "#ffffff")):
            self.assertEqual(text_on(fill), ink)
            palette = get_theme("light", fill)
            for css, rule in ((chat_stylesheet(palette), "QPushButton#sendButton"),
                              (build_stylesheet(palette), "QPushButton#accent")):
                block = css.split(rule + " {", 1)[1].split("}", 1)[0]
                self.assertIn("color: " + ink, block)

    def test_input_grows_by_visible_lines(self):
        w = self.chat()
        initial = w.input_box.height()
        w.input_box.setPlainText("one\ntwo\nthree\nfour")
        self.app.processEvents()
        self.assertGreater(w.input_box.height(), initial)
        self.assertEqual(w.input_box.verticalScrollBar().maximum(), 0)
        w.input_box.setPlainText("word " * 350)
        self.app.processEvents()
        self.assertLessEqual(w.input_box.height(), 140)
        self.assertGreater(w.input_box.verticalScrollBar().maximum(), 0)

    def test_attachments_scroll_and_remove_last(self):
        w = self.chat("vi")
        events = []
        w.event.connect(lambda *e: events.append(e))
        paths = [f"C:/test/Annual expenses {i} records.xlsx" for i in range(8)]
        w.apply_op("attachments", {"paths": paths})
        for _ in range(4):
            self.app.processEvents()
        self.assertEqual(len(w._chip_widgets), 8)
        self.assertGreater(w._chip_scroll.horizontalScrollBar().maximum(), 0)
        button = w._chip_widgets[-1].findChild(QPushButton)
        w._chip_scroll.ensureWidgetVisible(button)
        self.assertIn("7 records.xlsx", button.accessibleName())
        button.click()
        self.assertEqual(events[-1], ("remove_attachment", 7))
        w.apply_op("inputs", {"enabled": False})
        self.assertFalse(button.isEnabled())
        self.assertFalse(w.send_button.isEnabled())
        w.apply_op("send_mode", {"stop": True})
        self.assertTrue(w.send_button.isEnabled())
        w.send_button.click()
        self.assertEqual(events[-1], ("stop", None))

    def test_switching_chats_isolates_and_forgets_drafts(self):
        w = self.chat()
        def switch(key):
            w.apply_op("rows", {"current": key, "rows": []})
        switch("first")
        w.input_box.setPlainText("first draft")
        switch(None)
        self.assertEqual(w.input_box.toPlainText(), "")
        w.input_box.setPlainText("new draft")
        switch("first")
        self.assertEqual(w.input_box.toPlainText(), "first draft")
        switch(None)
        self.assertEqual(w.input_box.toPlainText(), "new draft")
        w.apply_op("forget_draft", {"id": "first"})
        switch("first")
        self.assertEqual(w.input_box.toPlainText(), "")

    def test_icon_names_follow_state(self):
        w = self.chat("vi")
        for button in (w.attach_button, w.mic_button, w._header.minimize_button,
                       w._header.close_button, w._header.maximize_button, w.sidebar._toggle_button):
            self.assertTrue(button.accessibleName())
            self.assertEqual(button.toolTip(), button.accessibleName())
        w.sidebar.toggle()
        self.assertEqual(w.sidebar._toggle_button.accessibleName(), get_text("sidebar_expand", "vi"))
        w._header.set_maximized(True)
        self.assertEqual(w._header.maximize_button.accessibleName(), get_text("tip_restore", "vi"))

    def test_enter_opens_keyboard_selected_conversation(self):
        w = self.chat()
        rows = [{"id": key, "label": key} for key in ("first", "second")]
        w.apply_op("rows", {"rows": rows, "current": "first"})
        events = []
        w.event.connect(lambda *e: events.append(e))
        QTest.keyClick(w.sidebar.list, Qt.Key_Down)
        QTest.keyClick(w.sidebar.list, Qt.Key_Return)
        self.assertEqual(events, [("sidebar_open", "second")])

    def test_delete_defaults_to_no(self):
        w = self.chat()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No) as question:
            w.sidebar._delete("example")
        self.assertEqual(question.call_args.args[-1], QMessageBox.No)

    def test_permission_prompt_deny_close_stop_allow(self):
        w = self.chat("vi")
        service = QtUiService.__new__(QtUiService)
        service._chat_window = w
        for choice in ("block", "close", "stop", "allow"):
            with self.subTest(choice=choice):
                stop = threading.Event()
                result = {"event": threading.Event(), "value": False}
                service._chat_permission("<b>Example</b>", stop, result)
                box, = [b for b in w.findChildren(QMessageBox) if b.isVisible()]
                from ui_qt.dialog_style import build_stylesheet
                self.assertEqual(box.styleSheet(), build_stylesheet(w._palette))
                self.assertEqual(box.textFormat(), Qt.PlainText)
                self.assertFalse(box.isModal())
                self.assertEqual(box.defaultButton().text(), get_text("chat_block", "vi"))
                if choice == "close":
                    box.close()
                elif choice == "stop":
                    stop.set()
                    QTest.qWait(220)
                else:
                    next(b for b in box.buttons() if b.text() == get_text("chat_" + choice, "vi")).click()
                self.assertTrue(result["event"].is_set())
                self.assertEqual(result["value"], choice == "allow")
                self.app.processEvents()

    def test_permission_route_fails_closed(self):
        stop = threading.Event()
        with patch.object(main, "_active_root", object()), patch.object(main, "_qt_service") as service, \
                patch.object(main, "confirm_action") as legacy:
            service.request_chat_permission.side_effect = lambda *_: (stop.set() or True)
            self.assertFalse(main._confirm_chat_action("Example", stop))
            service.request_chat_permission.assert_called_once_with("Example", stop)
            legacy.assert_not_called()

    def test_controller_runs_workers_and_cancels_delayed_render(self):
        host = main.ControllerLoop()
        self.addCleanup(host.destroy)
        events = []
        def drain():
            events.append(threading.get_ident())
            host.after(1, lambda: events.append("cancelled")).cancel()
            host.after(15, host.destroy)
        host.after(2000, host.destroy)
        thread = threading.Thread(target=lambda: host.after(0, drain))
        thread.start()
        host.mainloop()
        thread.join(1)
        self.assertEqual(events, [threading.get_ident()])


if __name__ == "__main__":
    unittest.main()
