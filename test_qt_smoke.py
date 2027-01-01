"""Smoke test for the Qt menu + settings + chat window migration (qt branch).

Renders the Qt settings window, the popup menus, and the glass chat window
for both palettes to PNG (visual check) and asserts the save payload,
validation, menu-descriptor, and chat op/event contracts. Widgets use
WA_DontShowOnScreen, so they lay out with real Windows fonts but never pop
over the desktop.
"""
import os
import sys
import tempfile
from pathlib import Path

# Sandbox before importing main: CONFIG_PATH/API_CONFIG_PATH resolve %APPDATA%.
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="gd_qt_")
sys.path.insert(0, str(Path(__file__).parent))

from PySide6.QtCore import QEasingCurve, Qt
from PySide6.QtWidgets import QApplication

import main
from gd_core.translations import get_text
from ui_tk.themes import get_theme
from ui_qt.settings_window import CATEGORIES, SettingsWindow

VALUES = {
    "api_key": "test-key-123",
    "models": ["gemini-3.5-flash-lite", "gemini-3.5-pro"],
    "model": "gemini-3.5-flash-lite",
    "code_model": "gemini-3.5-pro",
    "share_chat_code_model": False,
    "hotkey": "ctrl+alt+g",
    "hotkey_voice": "ctrl+alt+v",
    "hotkey_code": "ctrl+alt+c",
    "mic_devices": [(3, "Headset Mic"), (7, "USB Mic")],
    "mic_position": 2,
    "wake_word_enabled": True,
    "wake_phrase": "hey assistant",
    "voice_orb_enabled": True,
    "theme": "dark",
    "accent_color": "#7c3aed",
    "code_mode": {
        "permission_mode": "supervised",
        "max_iterations": 12,
        "command_timeout": 90,
        "checkpoint_retention": 8,
        "editor_font_size": 12,
        "tab_size": 2,
        "auto_index": False,
        "allow_dependency_install": False,
        "ignored_dirs": ["build", "dist"],
        "approved_patterns": ["pytest"],
        "default_project_dir": tempfile.gettempdir(),
    },
    "language": "en",
    "window_opacity": 0.8,
    "maximize_opaque": False,
    "personality": "Be concise.",
}


def test_settings_render():
    app = QApplication.instance()
    for theme_name in ("dark", "light", "oled"):
        palette = get_theme(theme_name)
        window = SettingsWindow(dict(VALUES, theme=theme_name), palette, "en")
        assert window._theme_oled.isChecked() is (theme_name == "oled")
        if theme_name == "oled":
            assert palette["background"] == "#000000" and palette["panel"] == "#000000"
        assert window._rail.count() == len(CATEGORIES)
        window._share_check.setChecked(True)
        assert not window._code_combo.isEnabled(), "shared models must lock the code combobox"
        window._share_check.setChecked(False)
        assert window._code_combo.isEnabled()
        window._wake_check.setChecked(False)
        assert not window._wake_edit.isEnabled(), "wake phrase must lock when the listener is off"
        window._wake_check.setChecked(True)
        window.setAttribute(Qt.WA_DontShowOnScreen)
        window.show()
        for row in range(len(CATEGORIES)):
            window._rail.setCurrentRow(row)
            app.processEvents()
            path = Path(tempfile.gettempdir()) / f"gd_qt_settings_{theme_name}_{row}.png"
            assert window.grab().save(str(path))
        window.close()
        print(f"OK  settings render {theme_name} ({len(CATEGORIES)} pages)")


def test_menu_render():
    import time

    from PySide6.QtCore import QPoint

    from ui_qt.menu import PopupMenu

    app = QApplication.instance()
    for theme_name in ("dark", "light"):
        menu = PopupMenu(get_theme(theme_name), animate=False)
        settings = menu.addAction("Settings")
        menu.addSeparator()
        exit_action = menu.addAction("Exit")
        exit_action.setEnabled(False)
        menu.setAttribute(Qt.WA_DontShowOnScreen)
        menu.show()
        menu.setActiveAction(settings)
        app.processEvents()
        assert menu.width() > 80 and menu.height() > 80, (menu.width(), menu.height())
        path = Path(tempfile.gettempdir()) / f"gd_qt_menu_{theme_name}.png"
        assert menu.grab().save(str(path))
        menu.close()
        print(f"OK  menu render {theme_name} ({path})")

    animated = PopupMenu(get_theme("dark"), animate=True)
    animated.addAction("Settings")
    animated.setAttribute(Qt.WA_DontShowOnScreen)
    animated.show()
    animated.move(100, 100)
    animated._play_entrance()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and animated.windowOpacity() < 0.99:
        app.processEvents()
        time.sleep(0.01)
    assert animated.windowOpacity() > 0.98, animated.windowOpacity()
    assert animated.pos() == QPoint(100, 100), animated.pos()
    animated.close()
    print("OK  menu entrance animation settles at full opacity + final pos")


def test_menu_dismiss_click():
    from PySide6.QtCore import QEvent, QPoint, QPointF
    from PySide6.QtGui import QMouseEvent

    from ui_qt.menu import PopupMenu

    menu = PopupMenu(get_theme("dark"), animate=False)
    menu.addAction("Settings")
    menu.resize(160, 100)

    assert menu.dismiss_click_pos() is None
    outside = QMouseEvent(
        QEvent.MouseButtonPress, QPointF(-5, -5), QPointF(500, 500),
        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier,
    )
    menu._note_outside_click(outside)
    assert menu.dismiss_click_pos() == QPoint(500, 500), menu.dismiss_click_pos()

    inside_menu = PopupMenu(get_theme("dark"), animate=False)
    inside_menu.addAction("Settings")
    inside_menu.resize(160, 100)
    inside = QMouseEvent(
        QEvent.MouseButtonPress, QPointF(20, 20), QPointF(620, 620),
        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier,
    )
    inside_menu._note_outside_click(inside)
    assert inside_menu.dismiss_click_pos() is None, "item clicks must not be replayed"
    print("OK  dismiss-click recording (outside recorded, inside ignored)")


def test_save_payload():
    window = SettingsWindow(VALUES, get_theme("dark"), "en")
    captured: list[dict] = []
    window.saved.connect(captured.append)

    window._key_edit.setText("   ")
    window._save()
    assert captured == [], "empty API key must not emit a save"
    assert not window._key_error.isHidden(), "empty API key must show the inline error"

    window._key_edit.setText(" new-key ")
    window._model_combo.setCurrentText("gemini-3.5-pro")
    window._save()
    assert len(captured) == 1
    payload = captured[0]
    assert payload["api_key"] == "new-key"
    assert payload["model"] == "gemini-3.5-pro"
    assert payload["code_model"] == "gemini-3.5-pro"
    assert payload["voice_device"] == 7, "mic position 2 must map to device index 7"
    assert payload["theme"] == "dark"
    assert payload["language"] == "en"
    assert payload["personality"] == "Be concise."
    assert payload["wake_word_enabled"] is True
    assert payload["window_opacity"] == 0.8, "the opacity slider must round-trip"
    assert window._opacity_slider.value() == 80
    assert payload["maximize_opaque"] is False, "the maximize-opaque toggle must round-trip"

    window._theme_oled.setChecked(True)
    window._save()
    assert captured[-1]["theme"] == "oled"
    print("OK  save payload round-trip")


def test_chat_home_and_model():
    from PySide6.QtCore import Qt
    from ui_qt.chat_window import ChatWindow

    app = QApplication.instance()
    window = ChatWindow(get_theme("dark"), "vi", reduced_motion=True)
    events: list[tuple[str, object]] = []
    window.event.connect(lambda op, payload: events.append((op, payload)))
    window.apply_op("models", {
        "models": ["gemini-3.5-flash-lite", "gemini-4-neon"],
        "model": "gemini-3.5-flash-lite",
    })
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    app.processEvents()

    assert window._home
    assert window._content_stack.currentWidget() is window.home_page
    assert window.composer.parent() is window.home_page
    assert window.skills_button.isVisible(), "Skills must be available before the first turn"
    assert window.send_button.isVisible(), "Home needs a pointer-accessible Send action"
    assert window.model_combo.currentText() == "gemini-3.5-flash-lite"
    assert window.model_combo.count() == 2
    assert all(window.model_combo.itemData(i) for i in range(window.model_combo.count()))
    assert window.model_combo.currentData() == "gemini-3.5-flash-lite"

    window.model_combo.setCurrentIndex(window.model_combo.findData("gemini-4-neon"))
    assert events[-1] == ("model_changed", "gemini-4-neon"), events
    window.settings_button.click()
    assert events[-1] == ("settings_open", None), events

    assert window.mic_button.text() == "\uE720"
    assert window.mic_button.toolTip() == get_text("btn_voice", "vi")
    window.apply_op("mic_text", {"text": "Listening..."})
    assert window.mic_button.text() == "\uE720", "status text must not replace the mic icon"
    assert window.mic_button.toolTip() == "Listening..."
    window.mic_button.click()
    assert events[-1] == ("mic", None), events

    path = Path(tempfile.gettempdir()) / "gd_qt_home_vi.png"
    assert window.grab().save(str(path))
    window.apply_op("append", {"speaker": "You", "text": "Xin chào", "markdown": False})
    assert not window._home
    assert window.composer.parent() is window.chat_composer_slot
    assert window.skills_button.isVisible() and window.send_button.isVisible()
    window.apply_op("clear")
    assert window._home
    assert window.composer.parent() is window.home_page
    assert window.transcript.toPlainText() == ""
    window.close()
    print(f"OK  Qt home + chat model picker + bottom-right settings ({path})")


def test_chat_window_render():
    from PySide6.QtGui import QTextTable

    from ui_qt.chat_window import ChatWindow

    app = QApplication.instance()
    for theme_name in ("dark", "light", "oled"):
        window = ChatWindow(get_theme(theme_name), "en", reduced_motion=True)
        events: list[tuple[str, object]] = []
        window.event.connect(lambda op, payload: events.append((op, payload)))

        window.apply_op("title", {"title": "GD Assistant", "header": "Chat Mode"})
        window.apply_op("append", {"speaker": "You", "text": "plain question", "markdown": False})
        window.apply_op("append", {
            "speaker": "GD",
            "text": "# Heading\n\nwith `code` and [link](https://example.com)\n\n```py\nprint('x')\n```",
            "markdown": True,
        })
        window.apply_op("stream_begin")
        window.apply_op("stream_replace", {"text": "working on it..."})
        window.apply_op("stream_finish", {"text": "streamed piece done", "markdown": True})
        window.apply_op("rows", {
            "rows": [
                {"id": "c1", "label": "First chat", "title": "First chat"},
                {"id": "c2", "label": "Second chat", "title": "Second chat"},
            ],
            "current": "c1",
        })
        window.apply_op("attachments", {"paths": ["C:/tmp/shot.png", "C:/tmp/notes.txt"]})
        window.apply_op("status", {"text": "Thinking..."})
        window.setAttribute(Qt.WA_DontShowOnScreen)
        window.show()
        app.processEvents()

        text = window.transcript.toPlainText()
        assert "plain question" in text, text
        assert "streamed piece done" in text, text
        assert "Heading" in text and "print('x')" in text
        assert "You:" not in text and "GD:" not in text, "messages should not show speaker labels"

        # A fenced block used to leak its background into the paragraph
        # separator and tint the next message (see _reset_tail_formats).
        document = window.transcript.document()
        bubble = next(
            frame for frame in document.rootFrame().childFrames()
            if isinstance(frame, QTextTable)
        )
        assert document.find("Heading").block().position() > bubble.lastPosition(), (
            "assistant replies must continue after the bubble, not inside its corner cell"
        )
        streamed_block = document.find("streamed piece done").block()
        assert streamed_block.blockFormat().background().style() == Qt.NoBrush, (
            "streamed reply must not inherit the code block background"
        )
        assert document.lastBlock().blockFormat().background().style() == Qt.NoBrush, (
            "the separator gap must not inherit the code block background"
        )

        window.input_box.setPlainText("hello")
        window._handle_send()
        assert events[-1] == ("send", "hello"), events[-1]

        window._header.file_button.click()
        assert events[-1][0] == "menu" and events[-1][1]["kind"] == "file", events[-1]
        assert len(events[-1][1]["rects"]["file"]) == 4, events[-1]

        path = Path(tempfile.gettempdir()) / f"gd_qt_chat_{theme_name}.png"
        assert window.grab().save(str(path))
        window.close()
        print(f"OK  chat window render {theme_name} ({path})")


def test_chat_bubble_widths():
    from PySide6.QtGui import QTextLength, QTextTable
    from ui_qt.chat_window import ChatWindow

    app = QApplication.instance()
    window = ChatWindow(get_theme("dark"), "en", reduced_motion=True)
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    app.processEvents()
    messages = (
        "Hi",
        "First line\nA somewhat longer second line",
        "This is a long user message that should wrap instead of forcing the bubble wider. " * 4,
    )
    for text in messages:
        window.apply_op("append", {"speaker": "You", "text": text, "markdown": False})
    app.processEvents()

    tables = [
        frame for frame in window.transcript.document().rootFrame().childFrames()
        if isinstance(frame, QTextTable)
    ]
    widths = [table.format().width().rawValue() for table in tables]
    assert len(widths) == 3
    assert widths[0] == max(60, window.transcript.fontMetrics().horizontalAdvance("Hi") + 38)
    assert widths[0] < widths[1] < widths[2]
    assert widths[2] <= window.transcript.viewport().width()
    assert tables[2].cellAt(1, 1).firstCursorPosition().block().layout().lineCount() > 1
    assert all(table.format().width().type() == QTextLength.FixedLength for table in tables)

    original_size = window.size()
    window.resize(original_size.width() - 200, original_size.height())
    app.processEvents()
    assert tables[2].format().width().rawValue() < widths[2], "long bubbles must shrink on resize"
    window.resize(original_size)
    app.processEvents()
    assert tables[2].format().width().rawValue() == widths[2], "long bubbles must restore their cap"

    path = Path(tempfile.gettempdir()) / "gd_qt_chat_bubbles.png"
    assert window.grab().save(str(path))
    window.close()
    print(f"OK  short/multiline/wrapped user bubble widths ({path})")


def test_code_window_render():
    from PySide6.QtGui import QTextTable
    from ui_qt.chat_window import COLLAPSE_MS
    from ui_qt.code_window import CODE_RAIL_W, CodeWindow

    app = QApplication.instance()
    window = CodeWindow(get_theme("dark"), "en", settings={"activity_visible": True}, reduced_motion=True)
    events: list[tuple[str, object]] = []
    window.event.connect(lambda op, payload: events.append((op, payload)))
    window.apply_op("open", {
        "header": "Code Mode",
        "models": ["gemini-3.5-flash-lite", "gemini-3.5-pro"],
        "model": "gemini-3.5-flash-lite",
    })
    rows = [
        {"id": "chat-1", "title": "Parser chat", "label": "Parser chat", "is_project": False},
        {"id": "project-1", "title": "GD Assistant", "label": "GD Assistant", "is_project": True},
        {"id": "chat-2", "title": "Qt work", "label": "Qt work", "is_project": False, "project_id": "project-1"},
    ]
    window.apply_op("state", {
        "conversation": {"id": "chat-1", "messages": []},
        "rows": rows,
        "workspace": "D:/AI Assistant",
        "permission": "project_autonomous",
        "model": "gemini-3.5-flash-lite",
        "settings": {"activity_visible": True},
        "plan": {"request": "", "steps": [], "progress": 0.0},
        "overview": "Python project",
        "changes": [],
        "busy": False,
    })
    window.apply_op("transcript", {"messages": [
        {"role": "user", "content": "Fix the parser"},
        {"role": "assistant", "content": "## Done\n- Fixed **parser**"},
    ]})
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.resize(1100, 720)
    window.show()
    app.processEvents()

    sections = [
        window.sidebar.list.item(index).text()
        for index in range(window.sidebar.list.count())
        if window.sidebar.list.item(index).data(Qt.UserRole + 1) == "section"
    ]
    assert sections == ["CHATS", "PROJECTS"], sections
    assert any("↳" in window.sidebar.list.item(index).text() for index in range(window.sidebar.list.count()))
    assert window.right.tabs.count() == 5
    assert window.mic_button.isHidden()
    assert window.model_combo.isEnabled()
    window.apply_op("open", {
        "settings": {"activity_visible": False, "editor_font_size": 17, "tab_size": 8},
    })
    assert window.right.width() == 34
    assert window.right.editor.font().pointSize() == 17
    assert window.right.editor.tabStopDistance() == 8 * window.right.editor.fontMetrics().horizontalAdvance(" ")
    window.apply_op("open", {"settings": {"activity_visible": True}})
    assert window.right.width() == 336
    window.apply_op("busy", {"busy": True})
    assert not window.model_combo.isEnabled()
    window.apply_op("busy", {"busy": False})
    assert window.model_combo.isEnabled()
    assert not window.transcript.document().find("Fixed").isNull()
    assert any(isinstance(frame, QTextTable) for frame in window.transcript.document().rootFrame().childFrames())

    window.sidebar.settings_button.click()
    assert events[-1] == ("settings_open", None)
    window.sidebar.toggle()
    window.sidebar._collapse.setCurrentTime(COLLAPSE_MS)
    app.processEvents()
    assert window.sidebar.width() == CODE_RAIL_W
    assert window.sidebar.settings_button.isVisible()
    window.right.toggle()
    window.right._collapse.setCurrentTime(COLLAPSE_MS)
    app.processEvents()
    assert window.right.width() == 34

    window.input_box.setPlainText("Run the tests")
    window._handle_send()
    assert events[-1] == ("send", "Run the tests")

    path = Path(tempfile.gettempdir()) / "gd_qt_code_collapsed.png"
    assert window.grab().save(str(path))
    window.right.set_editor({"path": "old.py", "content": "old", "hash": "old"})
    window.right.append_activity("old activity")
    window.right.append_terminal({"session_id": "old", "text": "old output", "status": "running"})
    window.apply_op("state", {
        "conversation": {"id": "chat-2", "messages": []},
        "rows": rows,
        "workspace": "D:/Other",
        "has_project": True,
        "permission": "project_autonomous",
        "model": "gemini-3.5-flash-lite",
        "plan": {"steps": [], "progress": 0.0},
        "changes": [],
    })
    assert window.right.editor.toPlainText() == ""
    assert window.right.log.toPlainText() == ""
    assert window.right.terminal_output.toPlainText() == ""
    window.close()
    print(f"OK  Qt Code shell + grouped sidebar + persistent Settings + collapse rails ({path})")


def test_code_window_themes():
    from ui_qt.code_window import CodeWindow

    app = QApplication.instance()
    for theme_name in ("dark", "light", "oled"):
        for lang in ("en", "vi"):
            window = CodeWindow(
                get_theme(theme_name), lang,
                settings={"activity_visible": True, "editor_font_size": 13, "tab_size": 2},
                reduced_motion=True,
            )
            window.apply_op("open", {
                "header": "Code Mode",
                "models": ["gemini-3.5-flash-lite", "gemini-3.5-pro"],
                "model": "gemini-3.5-flash-lite",
            })
            window.apply_op("state", {
                "conversation": {"id": "code-1", "messages": []},
                "rows": [{"id": "code-1", "title": "Code chat", "is_project": False}],
                "workspace": "D:/AI Assistant",
                "has_project": True,
                "permission": "project_autonomous",
                "model": "gemini-3.5-flash-lite",
                "plan": {"steps": [], "progress": 0.0},
                "overview": "Python project",
                "changes": [],
            })
            window.apply_op("transcript", {"messages": [
                {"role": "user", "content": "Fix the parser"},
                {"role": "assistant", "content": "## Done\n- Fixed **parser**"},
            ]})
            window.setAttribute(Qt.WA_DontShowOnScreen)
            window.resize(1100, 720)
            window.show()
            app.processEvents()
            assert window.right.tabs.count() == 5
            assert window.right.editor.font().pointSize() == 13
            assert window.right.editor.tabStopDistance() == 2 * window.right.editor.fontMetrics().horizontalAdvance(" ")
            path = Path(tempfile.gettempdir()) / f"gd_qt_code_{theme_name}_{lang}.png"
            assert window.grab().save(str(path))
            window.close()
    print("OK  Code Mode renders in Dark/Light/OLED and English/Vietnamese")


def test_chat_page_transition():
    import time

    from PySide6.QtCore import QAbstractAnimation

    from ui_qt.chat_window import ChatWindow

    app = QApplication.instance()
    window = ChatWindow(get_theme("dark"), "en")
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    app.processEvents()

    for target in ("chat", "home"):
        previous_home = window._home
        window._transition_page(target)
        assert window._home is previous_home, "the old page must remain until the fade-out midpoint"
        assert window._page_anim.state() == QAbstractAnimation.Running
        lowest_opacity = 1.0
        deadline = time.monotonic() + 2.0
        while window._page_anim.state() == QAbstractAnimation.Running:
            app.processEvents()
            lowest_opacity = min(lowest_opacity, window._page_effect.opacity())
            assert time.monotonic() < deadline, "page fade did not finish"
            time.sleep(0.005)
        assert lowest_opacity <= 0.05, lowest_opacity
        assert window._page_effect.opacity() > 0.99
        assert window._home is (target == "home")
        assert window._home_mix == (0.0 if target == "home" else 1.0)
        expected_page = window.home_page if target == "home" else window.chat_page
        assert window._content_stack.currentWidget() is expected_page
    window.close()

    reduced = ChatWindow(get_theme("dark"), "en", reduced_motion=True)
    reduced._show_chat()
    assert not reduced._home and reduced._home_mix == 1.0
    assert reduced._page_anim.state() == QAbstractAnimation.Stopped
    assert reduced._page_effect.opacity() == 1.0
    reduced._show_home()
    assert reduced._home and reduced._home_mix == 0.0
    reduced.close()
    print("OK  Home/chat content crossfade + moving glow + reduced-motion bypass")


def test_chat_composer_resize():
    from PySide6.QtGui import QTextCursor
    from PySide6.QtTest import QTest

    from ui_qt.chat_window import ChatWindow

    app = QApplication.instance()
    window = ChatWindow(get_theme("dark"), "en", reduced_motion=True)
    events: list[tuple[str, object]] = []
    window.event.connect(lambda op, payload: events.append((op, payload)))
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    app.processEvents()

    compact_height = window.input_box.height()
    window.input_box.setPlainText("\n".join(f"line {index}" for index in range(30)))
    app.processEvents()
    assert window.input_box.height() > compact_height
    assert window.input_box.height() <= 140
    assert window.input_box.verticalScrollBar().maximum() > 0
    path = Path(tempfile.gettempdir()) / "gd_qt_composer_multiline.png"
    assert window.grab().save(str(path))

    window.input_box.setPlainText("short")
    app.processEvents()
    assert window.input_box.height() == compact_height
    window.input_box.moveCursor(QTextCursor.End)
    QTest.keyClick(window.input_box, Qt.Key_Return, Qt.ShiftModifier)
    assert window.input_box.toPlainText() == "short\n", repr(window.input_box.toPlainText())
    assert events == [], "Shift+Enter must insert a newline instead of sending"
    QTest.keyClick(window.input_box, Qt.Key_Return)
    assert events[-1] == ("send", "short\n"), events
    window.input_box.clear()

    window.resize(1000, 620)
    app.processEvents()
    expanded_width = window.composer.width()
    window.sidebar.toggle()
    app.processEvents()
    assert window.composer.width() > expanded_width, "collapsing the sidebar must widen the composer"

    window.apply_op("append", {"speaker": "You", "text": "Chat", "markdown": False})
    window.resize(660, 480)
    app.processEvents()
    for control in (
        window.attach_button, window.model_combo, window.skills_button,
        window.send_button, window.mic_button,
    ):
        assert control.geometry().right() <= window.composer.contentsRect().right(), (
            control.objectName(), control.geometry(), window.composer.contentsRect()
        )
    window.close()
    print(f"OK  multiline composer grows, wraps, and keeps controls in bounds ({path})")


def test_v06_settings_payload():
    from gd_core.code_settings import permission_mode_label

    window = SettingsWindow(dict(VALUES), get_theme("dark"), "en")
    captured: list[dict] = []
    window.saved.connect(captured.append)

    window._accent_combo.setCurrentText("not-a-color")
    window._save()
    assert captured == [] and not window._accent_error.isHidden()

    window._accent_combo.setCurrentText("#16a34a")
    window._code_permission_combo.setCurrentText(permission_mode_label("advanced", "en"))
    window._code_max_iterations_spin.setValue(33)
    window._code_ignored_dirs_edit.setPlainText("build\n\nnode_modules")
    window._save()
    assert len(captured) == 1
    payload = captured[0]
    assert payload["accent_color"] == "#16a34a"
    assert payload["code_mode"]["permission_mode"] == "advanced"
    assert payload["code_mode"]["max_iterations"] == 33
    assert payload["code_mode"]["ignored_dirs"] == ["build", "node_modules"]
    assert payload["code_mode"]["auto_index"] is False
    window.close()
    print("OK  accent validation + Code Mode settings payload")


def test_chat_skills_and_mentions():
    from PySide6.QtGui import QColor, QTextCursor, QTextFormat, QTextLength, QTextTable
    from ui_qt.chat_window import ChatWindow

    app = QApplication.instance()
    window = ChatWindow(get_theme("dark"), "en", reduced_motion=True)
    events: list[tuple[str, object]] = []
    window.event.connect(lambda op, payload: events.append((op, payload)))
    window.apply_op("skills", {
        "skills": [
            {"id": "project:helper", "name": "helper", "description": "Inspect errors"},
            {"id": "project:reviewer", "name": "reviewer", "description": "Review changes"},
        ],
        "active": ["project:helper"],
    })
    window.apply_op("append", {"speaker": "You", "text": "Use @helper now", "markdown": False})
    window.apply_op("append", {"speaker": "GD", "text": "Use @reviewer now", "markdown": True})
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    window.input_box.setFocus()
    app.processEvents()

    assert "1" in window.skills_button.text()
    window.apply_op("inputs", {"enabled": False})
    assert not window.skills_button.isEnabled()
    window.apply_op("inputs", {"enabled": True})
    window.skills_button.click()
    assert events[-1] == ("skills_open", None)

    document = window.transcript.document()
    tables = [frame for frame in document.rootFrame().childFrames() if isinstance(frame, QTextTable)]
    assert len(tables) == 1, "user messages should render as one rounded bubble table"
    assert tables[0].rows() == 3 and tables[0].columns() == 3
    assert tables[0].format().background().style() == Qt.NoBrush
    assert tables[0].format().border() == 0
    assert tables[0].format().stringProperty(QTextFormat.UserProperty) == "user-bubble"
    width = tables[0].format().width()
    assert width.type() == QTextLength.FixedLength
    assert 128 <= width.rawValue() <= max(160, int(window.transcript.viewport().width() * 0.72))
    constraints = tables[0].format().columnWidthConstraints()
    assert all(item.type() == QTextLength.FixedLength for item in constraints)
    assert sum(item.rawValue() for item in constraints) == width.rawValue()
    bubble = tables[0].cellAt(1, 1).format().background().color()
    assert bubble == window._bubble_bg
    assert bubble.blue() > bubble.red(), "default dark bubbles should carry the blue accent"
    outer_inner = {
        (0, 0): ((0, 0), (13, 13)),
        (0, 2): ((13, 0), (0, 13)),
        (2, 0): ((0, 13), (13, 0)),
        (2, 2): ((13, 13), (0, 0)),
    }
    for corner, (outer, inner) in outer_inner.items():
        brush = tables[0].cellAt(*corner).format().background()
        assert brush.style() == Qt.TexturePattern, "tail cleanup must preserve rounded corners"
        image = brush.texture().toImage()
        assert image.size().width() == image.size().height() == 14
        assert image.pixelColor(*outer).alpha() == 0
        assert image.pixelColor(*inner).alpha() > 240
    for name in ("@helper", "@reviewer"):
        position = window.transcript.toPlainText().index(name)
        cursor = QTextCursor(document)
        cursor.setPosition(position + 1)
        assert cursor.charFormat().foreground().color() == QColor(get_theme("dark")["mention"])

    window.input_box.hasFocus = lambda: True
    window.input_box.setPlainText("Use @hel")
    window.input_box.moveCursor(QTextCursor.End)
    app.processEvents()
    window._refresh_skill_completer()
    app.processEvents()
    assert window._skill_completer.popup().isVisible()
    assert window._skill_completer.completionCount() == 1
    window._skill_completer.activated.emit("helper")
    assert window.input_box.toPlainText() == "Use @helper "

    window.input_box.setPlainText("mail@helper")
    window.input_box.moveCursor(QTextCursor.End)
    app.processEvents()
    assert not window._skill_completer.popup().isVisible(), "mentions inside words must not trigger"

    window.apply_op("palette", {"palette": get_theme("light")})
    light_bubble = tables[0].cellAt(1, 1).format().background().color()
    assert light_bubble == window._bubble_bg
    assert light_bubble.lightness() > 190 and light_bubble != bubble, "bubble must adapt to Light"
    window.close()
    print("OK  Qt @ autocomplete + skills event + blue mention formatting")


def test_chat_rail_and_scroll():
    from ui_qt.chat_window import ChatWindow

    app = QApplication.instance()
    from PySide6.QtCore import QAbstractAnimation

    window = ChatWindow(get_theme("dark"), "en", reduced_motion=True)
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    app.processEvents()
    assert window._glow_anim.state() == QAbstractAnimation.Stopped
    assert window._glow_target is None
    assert window._glow_offset.x() == 0.0 and window._glow_offset.y() == -0.25

    # Taskbar click-to-minimize needs WS_MINIMIZEBOX on the frameless window.
    assert window.windowFlags() & Qt.WindowMinimizeButtonHint, (
        "the chat window must keep WindowMinimizeButtonHint for taskbar minimize"
    )

    # The rail handle used to float to the vertical middle when the sidebar
    # collapsed (lone layout item absorbing free space).
    handle = window.sidebar._toggle_button
    expanded_geom = handle.geometry()
    window.sidebar.toggle()
    app.processEvents()
    assert handle.geometry() == expanded_geom, (
        "the rail handle must stay anchored when collapsing", handle.geometry(), expanded_geom
    )
    assert handle.height() > 200, "the rail handle should span the sidebar height"
    path = Path(tempfile.gettempdir()) / "gd_qt_chat_rail_closed.png"
    assert window.grab().save(str(path))
    window.sidebar.toggle()
    app.processEvents()

    assert window.sidebar.list.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
    assert window.sidebar.list.textElideMode() == Qt.ElideRight

    # Re-wraps used to drag the transcript view away from the bottom.
    for index in range(60):
        window.apply_op(
            "append", {"speaker": "GD", "text": f"line {index} " + "word " * 20, "markdown": False}
        )
    app.processEvents()
    bar = window.transcript.verticalScrollBar()
    assert bar.value() == bar.maximum(), (bar.value(), bar.maximum())

    window.resize(window.width() - 120, window.height() - 60)
    app.processEvents()
    assert bar.value() == bar.maximum(), "resize must keep the view at the bottom"
    window.resize(window.width() + 200, window.height() + 80)
    app.processEvents()
    assert bar.value() == bar.maximum(), "resize must keep the view at the bottom"

    bar.setValue(200)
    app.processEvents()
    window.resize(window.width() - 200, window.height())
    app.processEvents()
    assert bar.value() == 200, "a scrolled-up view must not be yanked down"
    window.close()
    print(f"OK  rail handle anchored + transcript pinned to bottom ({path})")


def test_chat_motion_tracking():
    import time

    from PySide6.QtCore import QAbstractAnimation
    from ui_qt.chat_window import ChatWindow
    from ui_qt.motion import tick_interval_ms

    app = QApplication.instance()
    window = ChatWindow(get_theme("dark"), "en")
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    app.processEvents()
    assert window._glow_anim.state() == QAbstractAnimation.Running
    assert 12000 <= window._glow_anim.duration() <= 18000
    assert window._glow_anim.easingCurve().type() == QEasingCurve.InOutSine
    assert -0.85 <= window._glow_target.x() <= 0.85
    assert -0.85 <= window._glow_target.y() <= 0.85
    offset_before = window._glow_offset
    deadline = time.monotonic() + 0.6
    while time.monotonic() < deadline and window._glow_offset == offset_before:
        app.processEvents()
        time.sleep(0.005)
    assert window._glow_offset != offset_before, "idle ambient glow should drift slowly"

    sidebar = window.sidebar
    handle = sidebar._toggle_button

    # Timelines must be paced at one tick per monitor refresh, not Qt's 16ms.
    assert sidebar._collapse.updateInterval() == tick_interval_ms(), (
        "the collapse timeline must use the refresh-matched interval"
    )
    screen = app.primaryScreen()
    hz = float(screen.refreshRate()) if screen else 0.0
    expected = max(4, min(16, int(1000.0 / hz))) if hz > 0 else 16
    assert tick_interval_ms() == expected, (tick_interval_ms(), expected, hz)

    # Deterministic replay of the drift: with the content hidden, shrinking
    # the sidebar used to centre the lone handle (it slid from x=4 toward the
    # bar's middle). Every sampled width must keep it at the left edge.
    sidebar._content.setVisible(False)
    from ui_qt.chat_window import RAIL_W, SIDEBAR_W
    for width in range(SIDEBAR_W, RAIL_W - 1, -8):
        sidebar.setFixedWidth(width)
        app.processEvents()
        assert handle.x() == 4, ("handle drifted mid-collapse", width, handle.x())
    sidebar.setFixedWidth(216)
    sidebar._content.setVisible(True)
    app.processEvents()

    # Live animated collapse: sample the real timeline; the handle must stay
    # pinned the whole run, and ticks must keep up with the monitor.
    sidebar.toggle()
    changes: list[float] = []
    last_width = None
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and sidebar.width() != RAIL_W:
        app.processEvents()
        assert handle.x() == 4, ("handle drifted during live collapse", handle.x())
        if sidebar.width() != last_width:
            changes.append(time.monotonic())
            last_width = sidebar.width()
        time.sleep(0.002)
    assert sidebar.width() == RAIL_W, sidebar.width()
    assert len(changes) >= 5, ("collapse should be sampled mid-flight", len(changes))
    deltas = [b - a for a, b in zip(changes, changes[1:])]
    mean_delta = sum(deltas) / len(deltas)
    print(f"OK  collapse ticks: {len(changes)} frames, mean {mean_delta * 1000:.1f} ms")
    assert mean_delta < 0.030, ("animation stutters beyond 30ms/frame", mean_delta)
    sidebar.toggle()
    app.processEvents()

    # Entrance slide must settle exactly at the recorded target position.
    target = window.pos()
    window.play_entrance()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and window.windowOpacity() < 0.99:
        app.processEvents()
        time.sleep(0.01)
    assert window.windowOpacity() > 0.98, window.windowOpacity()
    assert window.pos() == target, (window.pos(), target)
    window.close()
    print("OK  entrance slide settles at target pos + full opacity")


def test_orb_motion():
    from ui_qt.overlay import VoiceBubble

    app = QApplication.instance()
    orb = VoiceBubble(reduced_motion=False)
    orb.setAttribute(Qt.WA_DontShowOnScreen)
    orb.set_state("listening")
    app.processEvents()

    import time

    # The braid phase loop must keep advancing on the refresh-matched ticks.
    phase = orb._phase
    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline and orb._phase <= phase:
        app.processEvents()
        time.sleep(0.01)
    assert orb._phase > phase, "the phase loop must keep running"

    # State change eases to a settled pop/morph (OutBack overshoots, ends 1.0).
    orb.set_state("result", "hello there")
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and (orb._pop < 0.999 or orb._morph < 0.999):
        app.processEvents()
        time.sleep(0.01)
    assert orb._pop >= 0.999 and orb._morph >= 0.999, (orb._pop, orb._morph)

    # Fade-out finishes by hiding; a stopped fade must not hide mid-run.
    orb.set_state("hidden")
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and orb.isVisible():
        app.processEvents()
        time.sleep(0.01)
    assert not orb.isVisible(), "fade-out must hide the orb"
    orb.close()

    # Reduced motion: state changes land instantly (no pop/morph animation)
    # and the decorative phase loop never starts.
    still = VoiceBubble(reduced_motion=True)
    still.setAttribute(Qt.WA_DontShowOnScreen)
    still.set_state("listening")
    app.processEvents()
    assert still._pop == 1.0 and still._morph == 1.0, (still._pop, still._morph)
    assert still._phase == 0.0, "the braid loop must not run under reduced motion"
    still.close()
    print("OK  orb phase loop + state easing + fade-out hide + reduced motion")


def test_menu_descriptors():
    fired = []
    menu = [("Settings", lambda: fired.append(True)), None, ("Exit", None)]
    assert main.menu_descriptors(menu) == [
        {"label": "Settings", "enabled": True},
        {"separator": True},
        {"label": "Exit", "enabled": False},
    ]
    assert main.menu_descriptors([]) == []
    for index in (-1, 0, 1, 2, 3):
        main.invoke_menu_item(menu, index)
    assert fired == [True], "only enabled menu commands can run"
    print("OK  menu descriptors + invoke")


def test_opacity_and_maximize():
    from ui_qt.chat_window import ChatWindow

    def center_alpha(target) -> int:
        image = target._glass_pixmap().toImage()
        return image.pixelColor(image.width() // 2, image.height() // 2).alpha()

    app = QApplication.instance()
    window = ChatWindow(get_theme("dark"), "en", opacity=1.0, reduced_motion=True)
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    app.processEvents()
    assert center_alpha(window) == 255, "100% opacity must be fully opaque"

    key_before = window._glass_key
    window.apply_op("opacity", {"value": 0.5})
    app.processEvents()
    assert window._opacity == 0.5, window._opacity
    window._glass_pixmap()
    assert window._glass_key != key_before, "opacity change must invalidate the glass cache"
    half = center_alpha(window)
    assert half < 255, "opacity below 100% must stay translucent"
    window.apply_op("opacity", {"value": 0.93})
    assert center_alpha(window) > half, "a higher opacity must be more opaque"

    window.apply_op("opacity", {"value": 0.1})
    assert window._opacity == 0.4, "opacity must clamp to the slider floor"
    window.apply_op("opacity", {"value": "junk"})
    assert window._opacity == 0.4, "non-numeric opacity must be ignored"

    normal_margins = window._root_layout.contentsMargins()
    window.toggle_maximize()
    app.processEvents()
    assert window.isMaximized()
    assert window._maximized, "changeEvent must track the maximized state"
    assert window._header.maximize_button.text() == "\u2750"
    margins = window._root_layout.contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (8, 8, 8, 8)
    glass = window._glass_pixmap()
    assert glass.width() == window.width(), "maximized glass must fill the window (no shadow margin)"
    assert center_alpha(window) == 255, "maximized is fully opaque by default"
    path = Path(tempfile.gettempdir()) / "gd_qt_chat_maximized.png"
    assert window.grab().save(str(path))

    window.apply_op("opacity", {"value": 0.5, "maximize_opaque": False})
    app.processEvents()
    assert not window._maximize_opaque, "the setting must turn off via the opacity op"
    assert center_alpha(window) < 255, "with the setting off, maximized follows the slider"

    window.toggle_maximize()
    app.processEvents()
    assert not window.isMaximized() and not window._maximized
    assert window._root_layout.contentsMargins() == normal_margins
    assert window._header.maximize_button.text() == "\u25A1"
    assert center_alpha(window) < 255, "restoring keeps the slider opacity"
    window.close()
    print(f"OK  opacity op + clamp + maximize thin-margin round-trip ({path})")


def test_native_window_hit_testing():
    import ctypes
    from ctypes import wintypes

    from ui_qt.chat_window import (
        HTCAPTION, HTCLOSE, HTMAXBUTTON, HTMINBUTTON, WM_NCHITTEST, ChatWindow,
    )

    app = QApplication.instance()
    window = ChatWindow(get_theme("dark"), "en", reduced_motion=True)
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    app.processEvents()

    def center(widget):
        point = widget.mapToGlobal(widget.rect().center())
        return point.x(), point.y()

    for widget, expected in (
        (window._header.minimize_button, HTMINBUTTON),
        (window._header.maximize_button, HTMAXBUTTON),
        (window._header.close_button, HTCLOSE),
        (window._header.title_label, HTCAPTION),
        (window._header.file_button, None),
        (window.transcript, None),
    ):
        assert window._native_hit_test(*center(widget)) == expected, widget.objectName()

    x, y = center(window._header.maximize_button)
    msg = wintypes.MSG()
    msg.hwnd = int(window.winId())
    msg.message = WM_NCHITTEST
    msg.lParam = (x & 0xFFFF) | ((y & 0xFFFF) << 16)
    handled, result = window.nativeEvent(b"windows_generic_MSG", ctypes.addressof(msg))
    assert handled and result == HTMAXBUTTON, (handled, result)

    assert window._native_caption_action(HTMAXBUTTON) and window.isMaximized()
    window._native_caption_action(HTMAXBUTTON)
    assert not window.isMaximized()
    assert window._native_caption_action(HTMINBUTTON) and window.isMinimized()
    window.showNormal()
    app.processEvents()
    assert window._native_caption_action(HTCLOSE) and not window.isVisible()
    print("OK  native caption hit tests + maximize/minimize/close actions")


def test_toggle_switch():
    from ui_qt.settings_window import ToggleSwitch

    app = QApplication.instance()
    for theme_name in ("dark", "light"):
        toggle = ToggleSwitch(get_text("share_models_label", "en"), get_theme(theme_name))
        toggle.setAttribute(Qt.WA_DontShowOnScreen)
        toggle.show()
        app.processEvents()
        toggle.resize(toggle.sizeHint())
        for state in (False, True):
            toggle.setChecked(state)
            app.processEvents()
            path = Path(tempfile.gettempdir()) / f"gd_qt_toggle_{theme_name}_{int(state)}.png"
            assert toggle.grab().save(str(path)), path
        assert toggle.isChecked() is True
        toggle.click()
        assert toggle.isChecked() is False, "clicking must flip the toggle"
        toggle.close()
    print("OK  toggle switch paints off/on for both palettes")


def test_wizard():
    from PySide6.QtWidgets import QPushButton

    from ui_qt.wizard import WizardDialog

    app = QApplication.instance()
    payload = {
        "language": "en",
        "theme": "light",
        "model": "gemini-3.5-flash-lite",
        "code_model": "gemini-3.5-pro",
        "share_chat_code_model": False,
        "hotkey": "ctrl+alt+g",
        "models": ["gemini-3.5-flash-lite", "gemini-3.5-pro"],
        "mic_devices": [(3, "Headset Mic"), (7, "USB Mic")],
        "voice_device": 7,
        "personality": "",
        "window_opacity": 1.0,
    }
    dialog = WizardDialog(payload)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    dialog.show()
    app.processEvents()

    buttons = {b.text(): b for b in dialog.findChildren(QPushButton)}
    buttons["English"].click()
    app.processEvents()
    assert dialog._step == 1, "picking a language must advance to the theme step"
    assert dialog.windowTitle().startswith("GD Assistant")

    dialog._theme_oled.setChecked(True)
    dialog._apply_theme("oled")
    dialog._opacity_slider.setValue(60)
    dialog._next()
    assert dialog._step == 2
    dialog._next()  # empty API key must not advance
    assert dialog._step == 2, "empty API key must stay on the step"
    assert not dialog._key_error.isHidden()
    dialog._key_edit.setText("  wizard-key  ")
    dialog._next()
    assert dialog._step == 3
    dialog._mic_combo.setCurrentIndex(2)
    dialog._hotkey_edit.setText("ctrl+alt+x")
    dialog._next()
    assert dialog._step == 4
    dialog._pers_edit.setPlainText("Be witty.")
    dialog._next()
    app.processEvents()
    result = dialog.wizard_result()
    assert result is not None and dialog.isVisible() is False
    assert result["api_key"] == "wizard-key"
    assert result["language"] == "en"
    assert result["theme"] == "oled"
    assert result["window_opacity"] == 0.6
    assert result["model"] == "gemini-3.5-flash-lite"
    assert result["share_chat_code_model"] is False
    assert result["hotkey"] == "ctrl+alt+x"
    assert result["voice_device"] == 7, "mic position 2 must map to device index 7"
    assert result["personality"] == "Be witty."

    cancelled = WizardDialog(payload)
    cancelled.reject()
    assert cancelled.wizard_result() is None, "cancel must yield no result"
    print("OK  wizard full walk (lang -> theme+opacity -> api -> mic -> persona) + cancel")


def test_skills_window():
    from PySide6.QtCore import Qt

    from ui_qt.skills_window import SkillsWindow

    app = QApplication.instance()
    skills = [
        {"id": "project:reviewer", "name": "reviewer", "description": "Review changes", "path": "C:/tmp/reviewer/SKILL.md"},
        {"id": "user:helper", "name": "helper", "description": "Inspect errors", "path": "C:/tmp/helper/SKILL.md"},
    ]
    window = SkillsWindow(skills, ["project:reviewer"], "en", get_theme("dark"))
    captured: list[list[str]] = []
    window.skills_changed.connect(captured.append)
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    app.processEvents()

    assert window.tree.topLevelItemCount() == 2
    assert window.tree.topLevelItem(0).checkState(0) == Qt.Checked
    assert window.tree.topLevelItem(1).checkState(0) == Qt.Unchecked
    path = Path(tempfile.gettempdir()) / "gd_qt_skills.png"
    assert window.grab().save(str(path))
    window.tree.topLevelItem(0).setCheckState(0, Qt.Unchecked)
    window.tree.topLevelItem(1).setCheckState(0, Qt.Checked)
    window._save()
    assert captured == [["user:helper"]], captured

    cancelled = SkillsWindow(skills, [], "en", get_theme("dark"))
    cancelled.skills_changed.connect(captured.append)
    cancelled.reject()
    assert captured == [["user:helper"]], "Cancel must not emit skill changes"

    print(f"OK  Qt skills manager selection + cancel ({path})")


def test_launch_chat_ui_smoke():
    import main
    import gd_core.wakeword as wakeword

    class FakeService:
        def __init__(self):
            self.ops = []

        def __getattr__(self, _name):
            return lambda *_args, **_kwargs: None

        def chat_op(self, op, payload=None):
            self.ops.append((op, payload))

    class FakeWakeListener:
        callback = None

        def __init__(self, *, on_wake, **_kwargs):
            type(self).callback = on_wake

        def start(self):
            pass

        def stop(self):
            pass

    class DummyThread:
        def __init__(self, *_args, **_kwargs):
            pass

        def start(self):
            pass

    original_service = main.get_qt_service
    original_hotkey = main.register_hotkey
    original_thread = main.threading.Thread
    original_mainloop = main.ControllerLoop.mainloop
    original_config = main.load_app_config
    original_wake_listener = wakeword.WakeWordListener
    try:
        service = FakeService()
        main.get_qt_service = lambda: service
        main.register_hotkey = lambda *_args: True
        main.threading.Thread = DummyThread
        main.ControllerLoop.mainloop = lambda _self: None
        wakeword.WakeWordListener = FakeWakeListener
        for bubble_enabled in (True, False):
            main.load_app_config = lambda enabled=bubble_enabled: dict(
                original_config(), wake_word_enabled=True, voice_orb_enabled=enabled
            )
            main.launch_chat_ui(object(), model=main.DEFAULT_MODEL, lang="en")
            service.ops.clear()
            scheduled = []
            main._active_root.after = lambda _delay, callback: scheduled.append(callback)
            FakeWakeListener.callback()
            scheduled.pop()()
            assert (("show", None) in service.ops) is (not bubble_enabled), service.ops
            assert ("inputs", {"enabled": False}) in service.ops, service.ops
            main._active_root.destroy()
            main._active_root = None
    finally:
        main.get_qt_service = original_service
        main.register_hotkey = original_hotkey
        main.threading.Thread = original_thread
        main.ControllerLoop.mainloop = original_mainloop
        main.load_app_config = original_config
        wakeword.WakeWordListener = original_wake_listener
        if main._active_root is not None:
            main._active_root.destroy()
            main._active_root = None
    print("OK  Qt launch wiring + bubble-only wake activation (Skills callback regression)")


def test_lazy_new_chat():

    from unittest.mock import patch
    import main
    from gd_core.conversations import ConversationStore

    class FakeService:
        def __init__(self):
            self.ops = []
            self.chat_event = None
            self.skills_changed = None

        def __getattr__(self, _name):
            return lambda *_args, **_kwargs: None

        def chat_op(self, op, payload=None):
            self.ops.append((op, payload))

        def on_chat_event(self, callback):
            self.chat_event = callback

        def on_skills_changed(self, callback):
            self.skills_changed = callback

    requests = []

    class DummyThread:
        def __init__(self, *, target, args=(), **_kwargs):
            self.target = target
            self.args = args

        def start(self):
            if self.target.__name__ == "perform_text_request":
                requests.append((self.target, self.args))

    service = FakeService()
    store = ConversationStore(Path(tempfile.mkdtemp(prefix="gd_lazy_chat_")))
    original_service = main.get_qt_service
    original_store = main.ConversationStore
    original_thread = main.threading.Thread
    original_mainloop = main.ControllerLoop.mainloop
    original_config = main.load_app_config
    original_hotkey = main.register_hotkey
    try:
        main.get_qt_service = lambda: service
        main.ConversationStore = lambda: store
        main.threading.Thread = DummyThread
        main.register_hotkey = lambda *_args: True
        main.load_app_config = lambda: dict(original_config(), wake_word_enabled=False)
        main.ControllerLoop.mainloop = lambda _self: None
        main.launch_chat_ui(object(), model=main.DEFAULT_MODEL, lang="en")

        assert store.list_conversations("chat") == [], "startup must not save an empty conversation"
        assert ("clear", None) in service.ops
        assert any(op == "rows" and payload["current"] is None for op, payload in service.ops)

        scheduled = []
        main._active_root.after = lambda _delay, callback: scheduled.append(callback)

        def run_pending():
            while scheduled:
                scheduled.pop(0)()

        service.chat_event("sidebar_new", None)
        run_pending()
        assert store.list_conversations("chat") == [], "New Chat must open Home without creating a row"

        service.chat_event("skills_open", None)
        run_pending()
        service.skills_changed(["skill-1"])
        run_pending()
        assert store.list_conversations("chat") == [], "selecting Skills on Home must stay unsaved"
        assert service.ops[-1][0] == "skills"
        assert service.ops[-1][1]["active"] == ["skill-1"]

        service.chat_event("send", "First prompt")
        run_pending()
        conversations = store.list_conversations("chat")
        assert len(conversations) == 1
        assert conversations[0]["title"] == "First prompt"
        assert conversations[0]["skills"] == ["skill-1"]
        assert conversations[0]["messages"] == [{"role": "user", "content": "First prompt"}]

        # Finish the mocked turn before submitting another message.
        worker, args = requests.pop()
        with patch.object(main.AssistantSession, "ask_stream", return_value="First answer"):
            worker(*args)
        run_pending()
        assert store.list_conversations("chat")[0]["messages"][-1]["content"] == "First answer"
        assert ("inputs", {"enabled": True}) in service.ops

        service.chat_event("sidebar_new", None)
        run_pending()
        assert len(store.list_conversations("chat")) == 1
        service.chat_event("send", "Second prompt")
        run_pending()
        conversations = store.list_conversations("chat")
        assert len(conversations) == 2
        second = next(conv for conv in conversations if conv["title"] == "Second prompt")
        assert second["skills"] == ["skill-1"], "selected Skills must carry into the next chat"
    finally:
        main.get_qt_service = original_service
        main.ConversationStore = original_store
        main.threading.Thread = original_thread
        main.register_hotkey = original_hotkey
        main.load_app_config = original_config
        main.ControllerLoop.mainloop = original_mainloop
        if main._active_root is not None:
            main._active_root.destroy()
            main._active_root = None
    print("OK  New Chat stays on Home + first message creates a titled conversation with Skills")


def test_code_launch_wiring():

    import gd_core.code_controller as controller_module
    import main
    from gd_core.conversations import ConversationStore

    class FakeService:
        def __init__(self):
            self.ops = []
            self.chat_ops = []
            self.menus = []
            self.code_event = None
            self.code_open = None

        def __getattr__(self, _name):
            return lambda *_args, **_kwargs: None

        def open_chat_window(self, payload):
            self.chat_ops.append(("open", payload))

        def chat_op(self, op, payload=None):
            self.chat_ops.append((op, payload))

        def open_code_window(self, payload):
            self.code_open = payload
            self.ops.append(("open", payload))

        def notice(self, title, text, level):
            self.ops.append(("notice", (title, text, level)))

        def code_op(self, op, payload=None):
            self.ops.append((op, payload))

        def on_code_event(self, callback):
            self.code_event = callback

        def show_menu(self, items, _palette):
            self.menus.append(items)

    class DummyThread:
        def __init__(self, *_args, **_kwargs):
            pass

        def start(self):
            pass

    original_service = main.get_qt_service
    original_store = main.ConversationStore
    original_thread = main.threading.Thread
    original_mainloop = main.ControllerLoop.mainloop
    original_config = main.load_app_config
    original_hotkey = main.register_hotkey
    original_controller = controller_module.CodeModeController
    original_mode = main._ui_mode
    controllers = []

    class TrackingController(original_controller):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            controllers.append(self)

    with tempfile.TemporaryDirectory(prefix="gd_code_launch_") as folder:
        project = Path(folder) / "project"
        project.mkdir()
        attachment = project / "notes.txt"
        attachment.write_text("notes", encoding="utf-8")
        store = ConversationStore(Path(folder) / "history")
        service = FakeService()
        config = dict(
            original_config(),
            wake_word_enabled=False,
            voice_orb_enabled=False,
            share_chat_code_model=False,
            code_model="gemini-3.5-pro",
            code_mode={"auto_index": False},
        )
        try:
            main.get_qt_service = lambda: service
            main.ConversationStore = lambda: store
            main.threading.Thread = DummyThread
            main.register_hotkey = lambda *_args: True
            main.load_app_config = lambda: dict(config)
            main.ControllerLoop.mainloop = lambda _self: None
            controller_module.CodeModeController = TrackingController
            main.launch_chat_ui(object(), model=main.DEFAULT_MODEL, lang="en", start_mode="code", start_dir=str(project))

            assert main._ui_mode == "code"
            warning = (get_text("mode_code", "en"), get_text("code_wip_warning", "en"), "warning")
            assert "WIP" in service.code_open["header"]
            assert [payload for op, payload in service.ops if op == "notice"] == [warning]
            assert service.code_open["model"] == "gemini-3.5-pro"
            conversations = store.list_conversations("code")
            assert len(conversations) == 1, "Code startup must not create a duplicate empty chat"
            assert conversations[0]["is_project"] is True
            assert any(op == "state" for op, _payload in service.ops)
            assert any(op == "transcript" for op, _payload in service.ops)
            assert any(op == "files" for op, _payload in service.ops)

            scheduled = []
            main._active_root.after = lambda _delay, callback: scheduled.append(callback)

            def run_pending():
                while scheduled:
                    scheduled.pop(0)()

            service.code_event("attach_files", [str(attachment)])
            run_pending()
            assert service.ops[-1] == ("attachments", {"paths": [str(attachment)]})

            service.code_event("menu", {"kind": "file", "rects": {}})
            run_pending()
            assert service.menus[-1][0]["label"] == get_text("menu_settings", "en")
            assert service.menus[-1][1]["label"] == get_text("skills_title", "en")

            archived = store.create_conversation("code", title="Archived", is_project=False)
            store.set_status(archived["id"], "archived")
            transcript_count = sum(op == "transcript" for op, _payload in service.ops)
            service.code_event("archived_toggled", True)
            run_pending()
            state = next(payload for op, payload in reversed(service.ops) if op == "state")
            assert archived["id"] in {row["id"] for row in state["rows"]}
            assert sum(op == "transcript" for op, _payload in service.ops) == transcript_count

            current_id = controllers[0].conv["id"]
            service.code_event("conversation_rename", (current_id, "Renamed project"))
            run_pending()
            assert controllers[0].conv["title"] == "Renamed project"
            assert sum(op == "transcript" for op, _payload in service.ops) == transcript_count

            service.code_event("send", "/status")
            run_pending()
            assert ("clear_input", None) in service.ops
            assert ("attachments", {"paths": []}) in service.ops
            assert any(op == "append" and payload["role"] == "system" for op, payload in service.ops)

            service.code_event("new_chat", None)
            run_pending()
            assert controllers[0].conv["project_id"] == current_id
            assert controllers[0].conv["workspace"] == str(project.resolve())
        finally:
            for controller in controllers:
                controller.shutdown()
            main.get_qt_service = original_service
            main.ConversationStore = original_store
            main.threading.Thread = original_thread
            main.register_hotkey = original_hotkey
            main.load_app_config = original_config
            main.ControllerLoop.mainloop = original_mainloop
            controller_module.CodeModeController = original_controller
            main._ui_mode = original_mode
            if main._active_root is not None:
                main._active_root.destroy()
                main._active_root = None
    print("OK  Code Mode startup + attachments + Settings-first menu + session events")


def test_file_approval():
    from threading import Event
    from types import SimpleNamespace
    from unittest.mock import patch
    from PySide6.QtWidgets import QMessageBox
    from ui_qt.service import QtUiService

    service = SimpleNamespace(_code_window=None, _chat_window=None)
    diff = "--- a/x.py\n+++ b/x.py\n-<old>\n+<new>\n"
    for choice in (QMessageBox.No, QMessageBox.Yes):
        completion = {"event": Event()}

        def inspect_dialog(box):
            assert box.textFormat() == Qt.PlainText and box.text() == "x.py"
            assert box.detailedText() == diff
            assert box.defaultButton() == box.button(QMessageBox.No)
            return choice

        with patch.object(QMessageBox, "exec", inspect_dialog):
            QtUiService._apply_approval(service, "File change: edit_file", "x.py\n\n" + diff, completion)
        assert completion["event"].is_set()
        assert completion["value"] == (choice == QMessageBox.Yes)
    print("OK  Qt file approval and rejection")


def test_service_module():
    import inspect

    from ui_qt.service import QtUiService

    for method in (
        "show_menu", "open_settings", "on_menu_trigger", "on_menu_closed", "on_settings_saved",
        "open_chat_window", "chat_op", "chat_raise", "on_chat_event", "notice",
        "open_code_window", "code_op", "code_raise", "on_code_event", "request_approval",
        "open_skills", "on_skills_changed",
    ):
        assert callable(getattr(QtUiService, method)), method
    # Closing the settings window used to quit the Qt loop (QApplication's
    # quit-on-last-window-closed default; the orb is a Qt.Tool), which made
    # every later menu click do nothing. Guard the one-line fix.
    assert "setQuitOnLastWindowClosed(False)" in inspect.getsource(QtUiService._run), (
        "the Qt service loop must survive all Qt windows closing"
    )
    print("OK  service module exposes the menu + settings API")


def run() -> None:
    app = QApplication.instance() or QApplication([])
    test_settings_render()
    test_menu_render()
    test_menu_dismiss_click()
    test_save_payload()
    test_v06_settings_payload()
    test_chat_home_and_model()
    test_chat_window_render()
    test_chat_bubble_widths()
    test_code_window_render()
    test_code_window_themes()
    test_chat_page_transition()
    test_chat_composer_resize()
    test_chat_skills_and_mentions()
    test_chat_rail_and_scroll()
    test_chat_motion_tracking()
    test_opacity_and_maximize()
    test_native_window_hit_testing()
    test_toggle_switch()
    test_wizard()
    test_orb_motion()
    test_skills_window()
    test_service_module()
    test_file_approval()
    print("Qt widget and service checks passed")
    if "--qt-only" in sys.argv:
        print("SKIP  4 controller integration checks (--qt-only)")
        return
    test_menu_descriptors()
    test_launch_chat_ui_smoke()
    test_lazy_new_chat()
    test_code_launch_wiring()
    print("Qt smoke checks passed")


if __name__ == "__main__":
    run()
