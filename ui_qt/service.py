"""Qt widgets live on the service thread. Workers and the controller use
queued signals. Controller callbacks post back to the launcher loop.
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtWidgets import QApplication, QMessageBox

from ui_qt.chat_window import ChatWindow
from ui_qt.code_window import CodeWindow
from ui_qt.menu import PopupMenu
from ui_qt.motion import tick_interval_ms
from ui_qt.overlay import VoiceBubble
from ui_qt.settings_window import SettingsWindow
from ui_qt.tray import AssistantTray
from ui_qt.wizard import WizardDialog

# How long the answer pill stays up after a turn finishes speaking.
RESULT_VISIBLE_MS = 6000


class _Bridge(QObject):
    """Queued-signal relay: emit from any thread, slots run on the Qt thread."""

    stateRequested = Signal(str, str)
    levelRequested = Signal(float)
    hideRequested = Signal()
    hideDelayedRequested = Signal()
    menuRequested = Signal(list, dict)
    settingsRequested = Signal(dict, dict, str)
    skillsRequested = Signal(dict, dict, str)
    chatRequested = Signal(str, object)
    codeRequested = Signal(str, object)
    noticeRequested = Signal(str, str, str)
    chatRaiseRequested = Signal()
    codeRaiseRequested = Signal()
    chatPermissionRequested = Signal(str, object, object)
    approvalRequested = Signal(str, str, object)
    trayRequested = Signal(str, str, object, object)
    wizardRequested = Signal(dict, object)


class QtUiService:
    def __init__(self, reduced_motion: bool = False) -> None:
        self._ready = threading.Event()
        self._bubble = None
        self._reduced_motion = reduced_motion
        # Resolved on the Qt thread (QScreen needs the QApplication); read by
        # the controller for the --debug line after _ready.wait().
        self.motion_tick_ms = 0
        # The bridge must have QT-thread affinity or its queued slots would
        # wait on an event loop that never runs (it was made in the controller thread).
        self._bridge = None
        self._menu = None  # keeps the posted PopupMenu alive until it hides
        self._settings_window = None
        self._skills_window = None
        self._chat_window = None
        self._code_window = None
        self._menu_trigger_cb = None
        self._menu_closed_cb = None
        self._settings_saved_cb = None
        self._skills_changed_cb = None
        self._chat_event_cb = None
        self._code_event_cb = None
        self._thread = threading.Thread(target=self._run, name="gd-qt-service", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5.0)

    def _run(self) -> None:
        app = QApplication.instance() or QApplication([])
        # The controller owns the process lifetime: closing the settings window
        # (or any other Qt window — the orb is a Qt.Tool and never counts)
        # must not end this event loop, or every later menu/settings call
        # silently lands in a queue nobody drains (the "after closing
        # Settings the File/Mode tabs do nothing" bug).
        app.setQuitOnLastWindowClosed(False)
        self.motion_tick_ms = tick_interval_ms()
        bridge = _Bridge()
        bridge.stateRequested.connect(self._apply_state)
        bridge.levelRequested.connect(self._apply_level)
        bridge.hideRequested.connect(self._apply_hide)
        bridge.hideDelayedRequested.connect(self._schedule_hide)
        bridge.menuRequested.connect(self._apply_menu)
        bridge.settingsRequested.connect(self._apply_settings)
        bridge.skillsRequested.connect(self._apply_skills)
        bridge.chatRequested.connect(self._apply_chat)
        bridge.codeRequested.connect(self._apply_code)
        bridge.noticeRequested.connect(self._apply_notice)
        bridge.chatRaiseRequested.connect(self._apply_chat_raise)
        bridge.codeRaiseRequested.connect(self._apply_code_raise)
        bridge.chatPermissionRequested.connect(self._chat_permission)
        bridge.approvalRequested.connect(self._apply_approval)
        bridge.trayRequested.connect(self._apply_tray)
        bridge.wizardRequested.connect(self._apply_wizard)
        self._bridge = bridge
        bubble = VoiceBubble(reduced_motion=self._reduced_motion)
        bubble.set_state("hidden")
        screen = app.primaryScreen().availableGeometry()
        bubble.move(screen.center().x() - bubble.width() // 2, screen.top() + 24)
        self._bubble = bubble
        self._ready.set()
        app.exec()

    # -- orb slots (Qt thread) ----------------------------------------------

    def _apply_state(self, state: str, text: str) -> None:
        if self._bubble is not None:
            self._bubble.set_state(state, text)

    def _apply_level(self, level: float) -> None:
        if self._bubble is not None:
            self._bubble.set_level(level)

    def _apply_hide(self) -> None:
        if self._bubble is not None:
            self._bubble.set_state("hidden")

    def _schedule_hide(self) -> None:
        # Runs on the Qt thread, where a singleShot timer has an event loop.
        QTimer.singleShot(RESULT_VISIBLE_MS, self._apply_hide)

    # -- menu + settings slots (Qt thread) ------------------------------------

    def _apply_menu(self, items: list, palette: dict) -> None:
        # Close-then-open, and clear self._menu first: the superseded menu's
        # aboutToHide then sees itself as stale (no closed-callback, no
        # touching the new menu). The old handler read self._menu inside
        # aboutToHide, so a fast File->Mode reopen deleted the NEW menu —
        # the "sometimes the File/Mode tab does nothing" bug.
        previous = self._menu
        self._menu = None
        if previous is not None:
            previous.close()
            previous.deleteLater()
        menu = PopupMenu(palette, animate=not self._reduced_motion)
        for index, item in enumerate(items):
            if item.get("separator"):
                menu.addSeparator()
                continue
            action = menu.addAction(str(item.get("label", "")))
            action.setEnabled(bool(item.get("enabled", True)))
            action.triggered.connect(lambda _checked=False, i=index: self._menu_chosen(i))
        self._menu = menu
        menu.aboutToHide.connect(lambda m=menu: self._menu_hidden(m))
        menu.popup_at_cursor()

    def _menu_chosen(self, index: int) -> None:
        if self._menu_trigger_cb is not None:
            self._menu_trigger_cb(index)

    def _menu_hidden(self, menu) -> None:
        if self._menu is not menu:
            menu.deleteLater()
            return
        self._menu = None
        point = menu.dismiss_click_pos()
        menu.deleteLater()
        if self._menu_closed_cb is not None:
            self._menu_closed_cb(None if point is None else (point.x(), point.y()))

    def _apply_settings(self, values: dict, palette: dict, lang: str) -> None:
        if self._settings_window is not None:
            self._settings_window.close()
            self._settings_window.deleteLater()
        window = SettingsWindow(values, palette, lang, reduced_motion=self._reduced_motion)
        window.setAttribute(Qt.WA_DeleteOnClose)
        window.saved.connect(self._settings_saved)
        window.destroyed.connect(lambda: self._forget_settings_window(window))
        self._settings_window = window
        window.show()
        window.raise_()
        window.activateWindow()

    def _apply_skills(self, values: dict, palette: dict, lang: str) -> None:
        from ui_qt.skills_window import SkillsWindow

        if self._skills_window is not None:
            self._skills_window.close()
            self._skills_window.deleteLater()
        parent = self._chat_window
        if self._code_window is not None and self._code_window.isVisible():
            parent = self._code_window
        window = SkillsWindow(
            values.get("skills") or [],
            values.get("active") or [],
            lang,
            palette,
            parent=parent,
        )
        window.setAttribute(Qt.WA_DeleteOnClose)
        window.skills_changed.connect(self._skills_changed)
        window.destroyed.connect(lambda: self._forget_skills_window(window))
        self._skills_window = window
        window.show()
        window.raise_()
        window.activateWindow()

    def _skills_changed(self, active_ids: list) -> None:
        if self._skills_changed_cb is not None:
            self._skills_changed_cb(list(active_ids))

    def _forget_skills_window(self, window) -> None:
        if self._skills_window is window:
            self._skills_window = None

    def install_tray(self, title, lang, restore, quit_app):
        self._ensure_running()
        self._bridge.trayRequested.emit(title, lang, restore, quit_app)

    def _apply_tray(self, title, lang, restore, quit_app):
        self._tray = AssistantTray(title, lang, restore, quit_app)
        self._tray.show()

    def _apply_wizard(self, payload: dict, completion: dict) -> None:
        # Runs on the Qt thread; the controller blocks on completion["event"].
        try:
            dialog = WizardDialog(payload)
            dialog.exec()
            completion["value"] = dialog.wizard_result()
        except Exception as error:
            print(f"[QT] wizard failed: {error}", flush=True)
            completion["value"] = None
        finally:
            completion["event"].set()

    def _settings_saved(self, values: dict) -> None:
        if self._settings_saved_cb is not None:
            self._settings_saved_cb(values)

    def _forget_settings_window(self, window) -> None:
        if self._settings_window is window:
            self._settings_window = None

    # -- chat window slots (Qt thread) ---------------------------------------

    def _apply_chat(self, op: str, payload) -> None:
        if self._chat_window is None:
            # Only "open" may create the window: every later op is a gesture
            # from the controller, which can only exist after the window did.
            if op != "open":
                return
            data = payload if isinstance(payload, dict) else {}
            window = ChatWindow(
                data.get("palette") or {},
                str(data.get("lang") or "en"),
                opacity=float(data.get("opacity") or 0.93),
                maximize_opaque=bool(data.get("maximize_opaque", True)),
                reduced_motion=self._reduced_motion,
            )
            window.event.connect(self._chat_forward)
            self._chat_window = window
        self._chat_window.apply_op(op, payload)

    def _chat_forward(self, op: str, payload) -> None:
        if self._chat_event_cb is not None:
            self._chat_event_cb(op, payload)

    def _apply_chat_raise(self) -> None:
        window = self._chat_window
        if window is None:
            return
        if window.isMinimized():
            window.showNormal()
        window.raise_()
        window.activateWindow()

    def _apply_code(self, op: str, payload) -> None:
        if self._code_window is None:
            if op != "open":
                return
            data = payload if isinstance(payload, dict) else {}
            window = CodeWindow(
                data.get("palette") or {},
                str(data.get("lang") or "en"),
                opacity=float(data.get("opacity") or 0.93),
                maximize_opaque=bool(data.get("maximize_opaque", True)),
                reduced_motion=self._reduced_motion,
                settings=data.get("settings") or {},
            )
            window.event.connect(self._code_forward)
            self._code_window = window
        self._code_window.apply_op(op, payload)

    def _code_forward(self, op: str, payload) -> None:
        if self._code_event_cb is not None:
            self._code_event_cb(op, payload)

    def _apply_code_raise(self) -> None:
        window = self._code_window
        if window is None:
            return
        if window.isMinimized():
            window.showNormal()
        window.raise_()
        window.activateWindow()

    def _chat_permission(self, prompt: str, stop_event, completion: dict) -> None:
        from gd_core.translations import get_text
        from ui_qt.skills_window import build_stylesheet

        window = self._chat_window
        if window is None or (stop_event and stop_event.is_set()):
            completion["event"].set()
            return
        lang = window._lang
        box = QMessageBox(window)
        box.setAttribute(Qt.WA_DeleteOnClose)
        box.setObjectName("chatPermission")
        box.setStyleSheet(build_stylesheet(window._palette).replace("#skillsRoot", "#chatPermission"))
        box.setWindowTitle("GD Assistant")
        box.setTextFormat(Qt.PlainText)
        box.setText(get_text("chat_confirm", lang))
        box.setInformativeText(prompt)
        block = box.addButton(get_text("chat_block", lang), QMessageBox.RejectRole)
        allow = box.addButton(get_text("chat_allow", lang), QMessageBox.AcceptRole)
        box.setDefaultButton(block)
        box.setEscapeButton(block)

        def finished(_result):
            completion["value"] = box.clickedButton() is allow and not (stop_event and stop_event.is_set())
            completion["event"].set()

        box.finished.connect(finished)
        # Keep the Chat Stop button reachable during the decision.
        box.setWindowModality(Qt.NonModal)
        if stop_event is not None:
            timer = QTimer(box)
            timer.timeout.connect(lambda: box.reject() if stop_event.is_set() else None)
            timer.start(100)
        QTimer.singleShot(300_000, box, box.reject)
        box.show()

    def request_chat_permission(self, prompt: str, stop_event=None) -> bool:
        if self._bridge is None or not self._thread.is_alive() or threading.current_thread() is self._thread:
            return False
        completion = {"event": threading.Event(), "value": False}
        self._bridge.chatPermissionRequested.emit(prompt, stop_event, completion)
        return completion["event"].wait(timeout=300) and bool(completion["value"])

    def _apply_approval(self, title: str, details: str, completion: dict) -> None:
        try:
            parent = self._code_window if self._code_window is not None and self._code_window.isVisible() else self._chat_window
            box = QMessageBox(parent)
            box.setWindowTitle(title)
            box.setIcon(QMessageBox.Question)
            box.setTextFormat(Qt.PlainText)
            target, _, diff = details.partition("\n\n") if title.startswith("File change:") else (details, "", "")
            box.setText(target)
            if diff:
                box.setDetailedText(diff)
            box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            box.setDefaultButton(QMessageBox.No)
            completion["value"] = box.exec() == QMessageBox.Yes
        finally:
            completion["event"].set()

    def _apply_notice(self, title: str, text: str, level: str) -> None:
        parent = (
            self._code_window
            if self._code_window is not None and self._code_window.isVisible()
            else self._chat_window if self._chat_window is not None and self._chat_window.isVisible()
            else None
        )
        box = QMessageBox(parent)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.PlainText)
        box.setText(text)
        box.setIcon(
            {"error": QMessageBox.Critical, "warning": QMessageBox.Warning}.get(
                level, QMessageBox.Information
            )
        )
        box.setStandardButtons(QMessageBox.Ok)
        box.exec()

    # -- thread-safe API -----------------------------------------------------

    def show_state(self, state: str, text: str = "") -> None:
        if self._bridge is not None:
            self._bridge.stateRequested.emit(state, text)

    def set_level(self, level: float) -> None:
        if self._bridge is not None:
            self._bridge.levelRequested.emit(level)

    def hide(self) -> None:
        if self._bridge is not None:
            self._bridge.hideRequested.emit()

    def hide_after_turn(self) -> None:
        # Let the answer pill linger through TTS, then fade out.
        if self._bridge is not None:
            self._bridge.hideDelayedRequested.emit()

    def on_expand(self, callback) -> None:
        if self._bubble is not None:
            self._bubble.expandRequested.connect(callback)

    def show_menu(self, items: list, palette: dict) -> None:
        self._ensure_running()
        if self._bridge is not None:
            self._bridge.menuRequested.emit(items, palette)

    def open_settings(self, values: dict, palette: dict, lang: str = "en") -> None:
        self._ensure_running()
        if self._bridge is not None:
            self._bridge.settingsRequested.emit(values, palette, lang)

    def open_skills(self, values: dict, palette: dict, lang: str = "en") -> None:
        self._ensure_running()
        if self._bridge is not None:
            self._bridge.skillsRequested.emit(values, palette, lang)

    def on_skills_changed(self, callback) -> None:
        self._skills_changed_cb = callback

    def run_wizard(self, payload: dict) -> dict | None:
        """First-boot wizard, modal on the Qt thread; blocks the caller until
        it closes. Returns the config dict, or None when cancelled/unavailable."""
        self._ensure_running()
        if self._bridge is None:
            return None
        completion: dict = {"event": threading.Event(), "value": None}
        self._bridge.wizardRequested.emit(payload, completion)
        completion["event"].wait()
        return completion.get("value")

    def open_chat_window(self, payload: dict) -> None:
        self._ensure_running()
        if self._bridge is not None:
            self._bridge.chatRequested.emit("open", payload)

    def chat_op(self, op: str, payload=None) -> None:
        if self._bridge is not None:
            self._bridge.chatRequested.emit(op, payload)

    def chat_raise(self) -> bool:
        """Raise the chat window if it is up; False lets the caller fall back."""
        window = self._chat_window
        if window is None or not window.isVisible():
            return False
        if self._bridge is not None:
            self._bridge.chatRaiseRequested.emit()
        return True

    def on_chat_event(self, callback) -> None:
        """Called (Qt thread) with every chat-window gesture: send/stop/mic/
        attach_files/menu/close/sidebar_* — the controller hops with root.after."""
        self._chat_event_cb = callback

    def open_code_window(self, payload: dict) -> None:
        self._ensure_running()
        if self._bridge is not None:
            self._bridge.codeRequested.emit("open", payload)

    def code_op(self, op: str, payload=None) -> None:
        if self._bridge is not None:
            self._bridge.codeRequested.emit(op, payload)

    def code_raise(self) -> bool:
        window = self._code_window
        if window is None or not window.isVisible():
            return False
        if self._bridge is not None:
            self._bridge.codeRaiseRequested.emit()
        return True

    def on_code_event(self, callback) -> None:
        self._code_event_cb = callback

    def request_approval(self, title: str, details: str) -> bool:
        self._ensure_running()
        if self._bridge is None:
            return False
        completion: dict = {"event": threading.Event(), "value": False}
        self._bridge.approvalRequested.emit(title, details, completion)
        return bool(completion["value"]) if completion["event"].wait(timeout=300) else False

    def notice(self, title: str, text: str, level: str = "info") -> None:
        if self._bridge is not None:
            self._bridge.noticeRequested.emit(title, text, level)

    def _ensure_running(self) -> None:
        # A dead loop would swallow the queued signal silently; raising here
        # makes the controller fall back to its own menus/dialog instead.
        if not self._thread.is_alive():
            raise RuntimeError("Qt UI thread is not running")

    def on_menu_trigger(self, callback) -> None:
        # Replacing (not appending) means the last-shown menu owns dispatch.
        self._menu_trigger_cb = callback

    def on_menu_closed(self, callback) -> None:
        """Called (Qt thread) when the posted menu hides on its own, with the
        dismissed click point or None for Esc / item selections."""
        self._menu_closed_cb = callback

    def on_settings_saved(self, callback) -> None:
        self._settings_saved_cb = callback
