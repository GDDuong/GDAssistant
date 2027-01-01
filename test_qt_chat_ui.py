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
