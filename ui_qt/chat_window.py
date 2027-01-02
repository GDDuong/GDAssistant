"""Qt glass chat window — phase 1 of the main-UI Tk → Qt migration.

The controller owns application logic (sessions, ConversationStore, streaming, voice, hotkeys) and drives
this widget through ``apply_op(op, payload)``. User gestures travel back as
``event`` emissions; the controller decides what they mean. No store or session
object ever crosses this boundary — rows, paths, and palettes arrive as plain
data.

The surface is a frameless translucent window (WA_TranslucentBackground +
FramelessWindowHint) whose glass is painted once per paint: stacked soft
shadow, rounded panel with a vertical gradient at near-opaque alpha, hairline
border + top edge highlight — the same material recipe as ``ui_qt.menu`` so
menus and window read as one system. The transcript is a QTextBrowser with a
transparent background; markdown goes in through a temporary QTextDocument
(``MarkdownDialectGitHub``) rendered as a fragment, then a restyle pass walks
the inserted blocks to theme fenced code (``nonBreakableLines()``) and links.
"""

from __future__ import annotations

import ctypes
import math
import random
import re
import sys
from ctypes import wintypes

from PySide6.QtCore import (
    QAbstractAnimation,
    QEvent,
    QEasingCurve,
    QPoint,
    QPointF,
    QRect,
    Qt,
    QStringListModel,
    QPropertyAnimation,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDesktopServices,
    QFont,
    QKeySequence,
    QShortcut,
    QPainter,
    QPainterPath,
    QPixmap,
    QRadialGradient,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextDocumentFragment,
    QTextFormat,
    QTextLength,
    QTextTableCellFormat,
    QTextTable,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QMenu,
    QProgressBar,
    QCompleter,
    QFileDialog,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from ui_qt.contrast import text_on
from ui_qt.greetings import next_greeting
from ui_qt.message_actions import MessageActions

from gd_core.chat_models import context_limit, efforts
from gd_core.translations import get_text
from ui_qt.menu import PopupMenu, paint_glass_panel
from ui_qt.motion import RiseEntrance, smooth_line

# Glass material (mirrors ui_qt.menu so popups and window share one recipe).
SHADOW_MARGIN = 18
SHADOW_OFFSET_Y = 3
SHADOW_STEPS = 10
SHADOW_ALPHA = 7  # per layer; overlapping layers fade toward the edges
PANEL_RADIUS = 16
SIDEBAR_RADIUS = 12
MAXIMIZED_MARGIN = 8

# Entrance motion: MOTION_STANDARD with OutCubic (Qt design skill).
ENTRANCE_MS = 170
ENTRANCE_RISE_PX = 10
COLLAPSE_MS = 150
PAGE_FADE_MS = 240

DEFAULT_SIZE = (840, 620)
MIN_SIZE = (660, 480)
SIDEBAR_W = 216
RAIL_W = 40
CHIP_MAX_CHARS = 26
MENTION_RE = re.compile(r"(?<!\w)@[A-Za-z0-9][A-Za-z0-9_.-]*")
SKILL_TOKEN_RE = re.compile(r"(?<!\S)@([A-Za-z0-9_.-]*)$")

WM_NCHITTEST = 0x0084
WM_NCLBUTTONDOWN = 0x00A1
HTCAPTION = 2
HTMINBUTTON = 8
HTMAXBUTTON = 9
HTCLOSE = 20


def _rgba(color: QColor, alpha: int) -> str:
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alpha})"


def _shorten(name: str) -> str:
    if len(name) <= CHIP_MAX_CHARS:
        return name
    return name[: CHIP_MAX_CHARS - 9] + "…" + name[-8:]


def chat_stylesheet(palette: dict[str, str]) -> str:
    """One stylesheet for the window and its children.

    Every text-bearing rule is id-scoped on purpose: the sheet cascades into
    parented dialogs (QMessageBox/QInputDialog), and a bare ``QLabel`` rule
    would repaint dialog text in the wrong theme colors.
    """
    foreground = QColor(palette["foreground"])
    accent = QColor(palette["accent"])
    error = QColor(palette["error"])
    panel = QColor(palette["panel"])
    light = panel.lightness() > 128
    sidebar_tint = panel.darker(103) if light else panel.darker(112)
    return f"""
    #chatRoot {{ background: transparent; }}
    QLabel#headerTitle {{ color: {palette["foreground"]}; font-size: 10pt; font-weight: 600; }}
    QPushButton#headerButton {{
        background: transparent;
        color: {palette["foreground"]};
        border: none;
        border-radius: 8px;
        padding: 5px 12px;
        font-size: 10pt;
    }}
    QPushButton#headerButton:hover {{ background: {_rgba(foreground, 26)}; }}
    QPushButton#headerButton:pressed {{ background: {_rgba(foreground, 44)}; }}
    QPushButton#windowButton, QPushButton#closeButton {{
        background: transparent;
        color: {palette["muted"]};
        border: none;
        border-radius: 7px;
        min-width: 26px;
        max-width: 26px;
        min-height: 24px;
        font-size: 10pt;
    }}
    QPushButton#windowButton:hover {{ background: {_rgba(foreground, 26)}; color: {palette["foreground"]}; }}
    QPushButton#closeButton:hover {{ background: {_rgba(error, 46)}; color: {palette["error"]}; }}
    #chatSidebar {{ background: {_rgba(sidebar_tint, 150)}; border-radius: {SIDEBAR_RADIUS}px; }}
    QPushButton#railToggle {{
        background: {palette["button"]};
        color: {palette["foreground"]};
        border: none;
        border-radius: 6px;
        font-size: 9pt;
    }}
    QPushButton#railToggle:hover {{ background: {palette["button_active"]}; }}
    QPushButton#newChatButton {{
        background: {palette["accent"]};
        color: {text_on(palette["accent"])};
        border: none;
        border-radius: 8px;
        padding: 6px;
        font-size: 9pt;
        font-weight: 600;
    }}
    QPushButton#newChatButton:hover {{ background: {palette["accent_active"]}; color: {text_on(palette["accent_active"])}; }}
    QLabel#sectionLabel {{ color: {palette["muted"]}; font-size: 8pt; font-weight: 600; }}
    QLineEdit#chatSearch {{
        background: {palette["input"]}; color: {palette["foreground"]};
        border: 1px solid {palette["border"]}; border-radius: 8px; padding: 5px 7px;
    }}
    QLineEdit#chatSearch:focus {{ border-color: {palette["accent"]}; }}
    QListWidget#chatList {{ background: transparent; border: none; outline: none; font-size: 9pt; }}
    QListWidget#chatList::item {{ color: {palette["foreground"]}; padding: 7px 10px; border-radius: 8px; }}
    QListWidget#chatList::item:hover {{ background: {_rgba(foreground, 22)}; }}
    QListWidget#chatList::item:selected {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
            stop:0 {accent.lighter(112).name()}, stop:1 {accent.darker(106).name()});
        color: {text_on(palette["accent"])};
    }}
    QCheckBox#archivedCheck {{ color: {palette["muted"]}; font-size: 8pt; spacing: 6px; }}
    QCheckBox#archivedCheck::indicator {{
        width: 14px;
        height: 14px;
        border: 1px solid {palette["border"]};
        border-radius: 4px;
        background: {_rgba(QColor(palette["input"]), 200)};
    }}
    QCheckBox#archivedCheck::indicator:checked {{ background: {palette["accent"]}; border-color: {palette["accent"]}; }}
    QTextBrowser#transcript {{
        background: transparent;
        border: none;
        padding: 2px 4px;
        color: {palette["foreground"]};
        font-size: 10pt;
    }}
    QWidget#homePage, QWidget#chatPage {{ background: transparent; }}
    QLabel#homeHeading {{
        color: {palette["foreground"]};
        font-size: 22pt;
        font-weight: 500;
    }}
    QWidget#composer {{
        background: {_rgba(panel, 215)};
        border: 1px solid {palette["border"]};
        border-radius: 18px;
    }}
    QWidget#composer QPlainTextEdit#chatInput {{
        background: transparent;
        border: none;
        border-radius: 0px;
        padding: 4px;
    }}
    QWidget#composer QPlainTextEdit#chatInput:focus {{ border: none; }}
    QComboBox#modelCombo {{
        background: transparent;
        color: {palette["muted"]};
        border: none;
        border-radius: 8px;
        padding: 5px 22px 5px 6px;
        min-width: 40px;
        font-size: 9pt;
    }}
    QComboBox#modelCombo:hover {{ background: {_rgba(foreground, 18)}; }}
    QComboBox#modelCombo::drop-down {{ border: none; width: 18px; }}
    QComboBox#modelCombo QAbstractItemView {{
        background: {panel.name()};
        color: {palette["foreground"]};
        border: 1px solid {palette["border"]};
        selection-background-color: {palette["accent"]};
        selection-color: {text_on(palette["accent"])};
        padding: 4px;
        outline: none;
    }}
    QPushButton#settingsButton {{
        background: transparent;
        color: {palette["muted"]};
        border: none;
        border-radius: 8px;
        padding: 0;
    }}
    QPushButton#settingsButton:hover {{
        background: {_rgba(foreground, 20)};
        color: {palette["foreground"]};
    }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {_rgba(foreground, 60)}; border-radius: 4px; min-height: 30px; }}
    QScrollBar::handle:vertical:hover {{ background: {_rgba(foreground, 96)}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QWidget#chipsRow {{ background: transparent; }}
    QWidget#chip {{
        background: {_rgba(QColor(palette["input"]), 170)};
        border: 1px solid {palette["border"]};
        border-radius: 9px;
    }}
    QLabel#chipName {{ color: {palette["foreground"]}; font-size: 8pt; }}
    QPushButton#chipClose {{
        background: transparent;
        border: none;
        color: {palette["muted"]};
        font-size: 8pt;
        padding: 0px 2px;
    }}
    QPushButton#chipClose:hover {{ color: {palette["error"]}; }}
    QScrollArea#chipScroll, QScrollArea#chipScroll > QWidget > QWidget {{
        background: transparent; border: none;
    }}
    QScrollBar:horizontal {{ height: 9px; background: transparent; }}
    QScrollBar::handle:horizontal {{ background: {_rgba(foreground, 85)}; border-radius: 4px; min-width: 28px; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}
    QPushButton#clearChips {{
        background: transparent;
        border: none;
        color: {palette["muted"]};
        font-size: 8pt;
        padding: 0px 6px;
    }}
    QPushButton#clearChips:hover {{ color: {palette["foreground"]}; }}
    QPlainTextEdit#chatInput {{
        background: {_rgba(QColor(palette["input"]), 205)};
        color: {palette["foreground"]};
        border: 1px solid {palette["border"]};
        border-radius: 10px;
        padding: 7px 12px;
        selection-background-color: {palette["accent"]};
        selection-color: {text_on(palette["accent"])};
    }}
    QPlainTextEdit#chatInput:focus {{ border: 1px solid {palette["accent"]}; }}
    QPlainTextEdit#chatInput:disabled {{ color: {palette["muted"]}; }}
    QPushButton#skillsButton {{
        background: {_rgba(QColor(palette["button"]), 205)};
        color: {palette["foreground"]};
        border: 1px solid {palette["border"]};
        border-radius: 10px;
        padding: 6px 8px;
        min-width: 58px;
        font-size: 9pt;
    }}
    QPushButton#skillsButton:hover {{ background: {_rgba(QColor(palette["button_active"]), 225)}; }}
    QPushButton#skillsButton[active="true"] {{
        background: {_rgba(accent, 210)};
        border-color: {palette["accent"]};
        color: {text_on(palette["accent"])};
    }}
    QPushButton#skillsButton[active="true"]:hover {{ background: {palette["accent_active"]}; color: {text_on(palette["accent_active"])}; }}
    QPushButton#attachButton {{
        background: {_rgba(QColor(palette["button"]), 205)};
        color: {palette["foreground"]};
        border: none;
        border-radius: 10px;
        font-size: 13pt;
        padding-bottom: 3px;
        min-width: 38px;
        max-width: 38px;
        min-height: 32px;
    }}
    QPushButton#attachButton:hover {{ background: {_rgba(QColor(palette["button_active"]), 225)}; }}
    QPushButton#attachButton:disabled {{ color: {palette["muted"]}; }}
    QPushButton#sendButton {{
        background: {palette["accent"]};
        color: {text_on(palette["accent"])};
        border: none;
        border-radius: 10px;
        padding: 7px 18px;
        font-weight: 600;
    }}
    QPushButton#sendButton:hover {{ background: {accent.lighter(112).name()}; color: {text_on(accent.lighter(112))}; }}
    QPushButton#sendButton[stop="true"] {{ background: {palette["error"]}; color: {text_on(error)}; }}
    QPushButton#sendButton[stop="true"]:hover {{ background: {error.lighter(110).name()}; color: {text_on(error.lighter(110))}; }}
    QPushButton#micButton {{
        background: {_rgba(QColor(palette["button"]), 205)};
        color: {palette["foreground"]};
        border: none;
        border-radius: 10px;
        padding: 0px;
        min-width: 38px;
        max-width: 38px;
        min-height: 32px;
    }}
    QPushButton#micButton:hover {{ background: {_rgba(QColor(palette["button_active"]), 225)}; }}
    QPushButton#micButton:disabled {{ color: {palette["muted"]}; }}
    QListView#skillPopup {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
            stop:0 {panel.lighter(106).name()}, stop:1 {panel.darker(104).name()});
        color: {palette["foreground"]};
        border: 1px solid {palette["border"]};
        border-radius: 9px;
        padding: 3px;
        outline: none;
        font-size: 9pt;
    }}
    QListView#skillPopup::item {{ padding: 6px 9px; border-radius: 6px; }}
    QListView#skillPopup::item:hover {{ background: {_rgba(foreground, 22)}; }}
    QListView#skillPopup::item:selected {{ background: {palette["accent"]}; color: {text_on(palette["accent"])}; }}
    QPushButton#messageAction {{
        color: {palette["muted"]}; border: none; border-radius: 6px;
        background: transparent; padding: 3px 6px; font-size: 9pt;
    }}
    QPushButton#messageAction:hover, QPushButton#messageAction:focus {{ background: {palette["button_active"]}; }}
    QPushButton#toolCalls {{
        background: {palette["button"]}; color: {palette["muted"]};
        border-radius: 7px; padding: 4px 8px; font-size: 9pt;
    }}
    QPushButton#toolCalls:hover {{ background: {palette["button_active"]}; }}
    QLabel#statusLabel {{ color: {palette["muted"]}; font-size: 9pt; }}
    QWidget#chatRoot QPushButton:focus, QWidget#chatRoot QCheckBox:focus,
    QWidget#chatRoot QListWidget:focus, QWidget#chatRoot QComboBox:focus,
    QWidget#chatRoot QTextBrowser:focus, QWidget#chatRoot QWidget#composer QPlainTextEdit#chatInput:focus {{
        border: 2px solid {palette["accent"]};
    }}
    """


class HeaderBar(QWidget):
    """Draggable header strip: File/Mode buttons, centred title, window buttons.

    Presses on the strip itself (or its QLabel, which ignores mouse events)
    drag the frameless window; the buttons consume their own clicks. The
    File/Mode buttons report their global rects along with each request so
    the controller can replay menu-dismiss clicks that the popup's mouse grab
    swallows (one-click menu switching).
    """

    fileRequested = Signal()
    modeRequested = Signal()
    menuRequested = Signal(str, dict)

    def __init__(self, lang: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._lang = lang
        self._drag_offset: QPoint | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.file_button = QPushButton(get_text("menu_file", lang))
        self.file_button.setObjectName("headerButton")
        self.file_button.clicked.connect(lambda _checked=False: self._request_menu("file"))
        self.mode_button = QPushButton(get_text("menu_mode", lang))
        self.mode_button.setObjectName("headerButton")
        self.mode_button.clicked.connect(lambda _checked=False: self._request_menu("mode"))

        self.title_label = QLabel(get_text("mode_chat", lang))
        self.title_label.setObjectName("headerTitle")
        self.title_label.setAlignment(Qt.AlignCenter)

        self.minimize_button = QPushButton("\u2014")
        self.minimize_button.setObjectName("windowButton")
        self.minimize_button.clicked.connect(lambda _checked=False: self.window().showMinimized())
        self.maximize_button = QPushButton("\u25A1")
        self.maximize_button.setObjectName("windowButton")
        self.maximize_button.clicked.connect(
            lambda _checked=False: self.window().toggle_maximize()
        )
        self.close_button = QPushButton("\u2715")
        self.close_button.setObjectName("closeButton")
        self.close_button.clicked.connect(lambda _checked=False: self.window().close())

        for button, key in ((self.minimize_button, "tip_minimize"),
                            (self.maximize_button, "tip_maximize"), (self.close_button, "tip_tray")):
            button.setAccessibleName(get_text(key, lang))
            button.setToolTip(button.accessibleName())
        layout.addWidget(self.file_button)
        layout.addWidget(self.mode_button)
        layout.addStretch(1)
        layout.addWidget(self.title_label)
        layout.addStretch(1)
        layout.addWidget(self.minimize_button)
        layout.addWidget(self.maximize_button)
        layout.addWidget(self.close_button)

    def set_title(self, text: str) -> None:
        self.title_label.setText(text)

    def set_maximized(self, maximized: bool) -> None:
        self.maximize_button.setText("\u2750" if maximized else "\u25A1")
        self.maximize_button.setToolTip(
            get_text("tip_restore" if maximized else "tip_maximize", self._lang)
        )

        self.maximize_button.setAccessibleName(self.maximize_button.toolTip())

    def _request_menu(self, kind: str) -> None:
        self.menuRequested.emit(kind, {
            "file": self._global_rect(self.file_button),
            "mode": self._global_rect(self.mode_button),
        })

    @staticmethod
    def _global_rect(button: QPushButton) -> list[int]:
        top_left = button.mapToGlobal(QPoint(0, 0))
        return [top_left.x(), top_left.y(), button.width(), button.height()]

    # -- window drag ---------------------------------------------------------

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_offset = (
                event.globalPosition().toPoint() - self.window().frameGeometry().topLeft()
            )
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if (self._drag_offset is not None and event.buttons() & Qt.LeftButton
                and not self.window().isMaximized()):
            self.window().move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.window().toggle_maximize()
        else:
            super().mouseDoubleClickEvent(event)


class SettingsGear(QPushButton):
    """A persistent rail button with a small turn on hover."""

    def __init__(self, lang, reduced_motion):
        super().__init__()
        self.setObjectName("settingsButton")
        self.setFixedSize(32, 32)
        self.setAccessibleName(get_text("menu_settings", lang))
        self.setToolTip(self.accessibleName())
        self.setCursor(Qt.PointingHandCursor)
        self.turn = QVariantAnimation(self)
        self.turn.setDuration(0 if reduced_motion else 210)
        self.turn.setStartValue(0.0)
        self.turn.setEndValue(45.0)
        self.turn.setEasingCurve(QEasingCurve.OutCubic)
        self.turn.valueChanged.connect(lambda _: self.update())

    def enterEvent(self, event):
        super().enterEvent(event)
        self.turn.setDirection(QAbstractAnimation.Forward)
        self.turn.start()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.turn.setDirection(QAbstractAnimation.Backward)
        self.turn.start()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setPen(self.palette().buttonText().color())
        painter.translate(16, 16)
        painter.rotate(self.turn.currentValue())
        painter.setFont(QFont("Segoe MDL2 Assets", 13))
        painter.drawText(QRect(-16, -16, 32, 32), Qt.AlignCenter, "\uE713")


class ReplyActivity(QWidget):
    """Three staggered dots while the assistant is working."""

    def __init__(self, reduced_motion):
        super().__init__()
        self.setFixedSize(28, 18)
        self.hide()
        self.wave = QVariantAnimation(self)
        self.wave.setDuration(1000)
        self.wave.setStartValue(0.0)
        self.wave.setEndValue(math.tau)
        self.wave.setLoopCount(-1)
        self.wave.valueChanged.connect(lambda _: self.update())
        self.reduced_motion = reduced_motion

    def showEvent(self, event):
        super().showEvent(event)
        if not self.reduced_motion:
            self.wave.start()

    def hideEvent(self, event):
        self.wave.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self.palette().windowText())
        for i in range(3):
            lift = 0 if self.reduced_motion else max(0, math.sin(self.wave.currentValue() - i)) * 5
            painter.drawEllipse(QPointF(5 + i * 9, 11 - lift), 2.5, 2.5)


class ChatSidebar(QWidget):
    """Saved-chat rail: list, New button, archived toggle, context menu.

    Projection only — rows arrive as plain data via ``set_rows``; every store
    mutation is reported to the controller, which owns ConversationStore. The
    dialogs run on the Qt thread and belong to the visible sidebar.
    """

    pinRequested = Signal(str)
    openRequested = Signal(object)
    newRequested = Signal()
    renameRequested = Signal(str, str)
    statusRequested = Signal(str, str)
    deleteRequested = Signal(str)
    convertRequested = Signal(str, str)
    archivedToggled = Signal(bool)

    def __init__(
        self,
        palette: dict[str, str],
        lang: str,
        reduced_motion: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("chatSidebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._palette = dict(palette)
        self._lang = lang
        self._reduced_motion = reduced_motion
        self._rows: list[dict] = []
        self._current: str | None = None
        self._expanded = True
        self._ctx_menu: PopupMenu | None = None
        self._collapse_start = float(SIDEBAR_W)
        self._collapse_target = float(SIDEBAR_W)
        self._collapse = smooth_line(COLLAPSE_MS, self)
        self._collapse.setEasingCurve(QEasingCurve.OutCubic)
        self._collapse.valueChanged.connect(self._apply_collapse)
        self._build_ui()
        self.setFixedWidth(SIDEBAR_W)

    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(4, 6, 4, 6)
        outer.setSpacing(4)

        rail = QVBoxLayout()
        rail.setSpacing(6)
        self._toggle_button = QPushButton("\u00ab")
        self._toggle_button.setObjectName("railToggle")
        self._toggle_button.setToolTip(get_text("sidebar_collapse", self._lang))
        self._toggle_button.setAccessibleName(self._toggle_button.toolTip())
        self._toggle_button.setFixedWidth(RAIL_W - 8)
        self._toggle_button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self._toggle_button.clicked.connect(lambda _checked=False: self.toggle())
        rail.addWidget(self._toggle_button, 1, Qt.AlignHCenter)
        self.settings_button = SettingsGear(self._lang, self._reduced_motion)
        rail.addWidget(self.settings_button)
        outer.addLayout(rail)
        outer.setAlignment(rail, Qt.AlignLeft)

        self._content = QWidget()
        layout = QVBoxLayout(self._content)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(6)

        self._new_button = QPushButton(get_text("sidebar_new_chat", self._lang))
        self._new_button.setObjectName("newChatButton")
        self._new_button.clicked.connect(lambda _checked=False: self.newRequested.emit())
        layout.addWidget(self._new_button)

        self.search = QLineEdit()
        self.search.setObjectName("chatSearch")
        self.search.setPlaceholderText(get_text("search_chats", self._lang))
        self.search.setAccessibleName(self.search.placeholderText())
        self.search.setToolTip(self.search.placeholderText() + " (Ctrl+K)")
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self._focus_search, autoRepeat=False)
        clear_search = QShortcut(QKeySequence("Esc"), self.search)
        clear_search.setContext(Qt.WidgetShortcut)
        clear_search.activated.connect(self.search.clear)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter_rows)
        self.search.returnPressed.connect(self._open_match)
        self._new_button.clicked.connect(self.search.clear)
        layout.addWidget(self.search)
        self._section_label = QLabel(get_text("sidebar_chats", self._lang))
        self._section_label.setObjectName("sectionLabel")
        section = QHBoxLayout()
        section.addWidget(self._section_label, 1)
        self.actions_button = QPushButton("⋯")
        self.actions_button.setFixedSize(32, 26)
        self.actions_button.setAccessibleName(get_text("chat_actions", self._lang))
        self.actions_button.setToolTip(self.actions_button.accessibleName() + " (Shift+F10)")
        self.actions_button.clicked.connect(self._selected_menu)
        self.actions_button.setEnabled(False)
        section.addWidget(self.actions_button)
        layout.addLayout(section)

        self.list = QListWidget()
        self.list.setObjectName("chatList")
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        # Long titles elide with "…" instead of hard-clipping at the edge.
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setAccessibleName(get_text("sidebar_chats", self._lang))
        self.list.currentRowChanged.connect(lambda _: self._update_actions())
        shortcut = QShortcut(QKeySequence("Shift+F10"), self.list)
        shortcut.setContext(Qt.WidgetShortcut)
        shortcut.activated.connect(self._selected_menu)
        self.list.itemClicked.connect(self._row_clicked)
        self.list.itemActivated.connect(self._row_clicked)
        self.list.customContextMenuRequested.connect(self._show_context_menu)
        layout.addWidget(self.list, 1)

        self._archived_check = QCheckBox(get_text("sidebar_show_archived", self._lang))
        self._archived_check.setObjectName("archivedCheck")
        self._archived_check.toggled.connect(
            lambda checked: self.archivedToggled.emit(bool(checked))
        )
        layout.addWidget(self._archived_check)

        outer.addWidget(self._content, 1)

    # -- data in -------------------------------------------------------------

    def set_rows(self, rows: list[dict], current: object) -> None:
        if current == self._current and rows == self._rows:
            return
        self._current = current if isinstance(current, str) else None
        if rows != self._rows:
            self._rows = [dict(row) for row in rows if isinstance(row, dict)]
            self.list.clear()
            for row in self._rows:
                item = QListWidgetItem(str(row.get("label") or "..."))
                item.setData(Qt.UserRole, row.get("id"))
                item.setToolTip(str(row.get("title", "")))
                self.list.addItem(item)
        self._filter_rows()

    def _focus_search(self):
        if not self._expanded:
            self.toggle()
        self.search.setFocus()
        self.search.selectAll()

    def _filter_rows(self):
        query = self.search.text().strip().casefold()
        first = current = -1
        for index, row in enumerate(self._rows):
            item = self.list.item(index)
            match = not query or query in (row.get("search") or item.text().casefold())
            item.setHidden(not match)
            if match:
                if first < 0:
                    first = index
                if row.get("id") == self._current:
                    current = index
        target = current if current >= 0 or not query else first
        if self.list.currentRow() != target:
            self.list.setCurrentRow(target)
        key = "no_matches" if query and first < 0 else "sidebar_chats"
        self._section_label.setText(get_text(key, self._lang))
        self._update_actions()

    def _update_actions(self):
        item = self.list.currentItem()
        self.actions_button.setEnabled(bool(item and not item.isHidden()))

    def _selected_menu(self):
        item = self.list.currentItem()
        if item and not item.isHidden():
            self.list.scrollToItem(item)
            self._show_context_menu(self.list.visualItemRect(item).center(), anchored=True)

    def _open_match(self):
        item = self.list.currentItem()
        if item and not item.isHidden():
            self._row_clicked(item)

    def apply_palette(self, palette: dict[str, str]) -> None:
        self._palette = dict(palette)

    # -- collapse ------------------------------------------------------------

    def toggle(self) -> None:
        self._expanded = not self._expanded
        self._content.setVisible(self._expanded)
        self._toggle_button.setText("\u00ab" if self._expanded else "\u00bb")
        key = "sidebar_collapse" if self._expanded else "sidebar_expand"
        self._toggle_button.setToolTip(get_text(key, self._lang))
        self._toggle_button.setAccessibleName(self._toggle_button.toolTip())
        target = SIDEBAR_W if self._expanded else RAIL_W
        self._collapse.stop()
        if self._reduced_motion:
            self.setFixedWidth(target)
            return
        self._collapse_start = float(self.width())
        self._collapse_target = float(target)
        self._collapse.start()

    def _apply_collapse(self, fraction: float) -> None:
        width = self._collapse_start + (self._collapse_target - self._collapse_start) * fraction
        self.setFixedWidth(int(round(width)))

    # -- row interactions ----------------------------------------------------

    def _row_clicked(self, item: QListWidgetItem) -> None:
        conv_id = item.data(Qt.UserRole)
        if conv_id is None or conv_id == self._current:
            return
        self.openRequested.emit(conv_id)

    def _row_for(self, conv_id: object) -> dict | None:
        for row in self._rows:
            if row.get("id") == conv_id:
                return row
        return None

    def _show_context_menu(self, position, anchored=False) -> None:
        item = self.list.itemAt(position)
        if item is None:
            return
        row = self._row_for(item.data(Qt.UserRole))
        if row is None:
            return
        conv_id = str(row.get("id"))
        archived = row.get("status") == "archived"

        menu = PopupMenu(self._palette, animate=not self._reduced_motion)
        menu.addAction(get_text("ctx_open", self._lang)).triggered.connect(
            lambda _checked=False: self.openRequested.emit(conv_id)
        )
        menu.addAction(get_text("unpin" if row.get("pinned") else "pin", self._lang)).triggered.connect(
            lambda: self.pinRequested.emit(conv_id)
        )
        menu.addAction(get_text("ctx_rename", self._lang)).triggered.connect(
            lambda _checked=False: self._rename(row)
        )
        menu.addAction(
            get_text("ctx_unarchive" if archived else "ctx_archive", self._lang)
        ).triggered.connect(
            lambda _checked=False: self.statusRequested.emit(
                conv_id, "active" if archived else "archived"
            )
        )
        if not archived:
            menu.addSeparator()
            menu.addAction(get_text("ctx_to_code", self._lang)).triggered.connect(
                lambda _checked=False: self._convert(conv_id)
            )
        menu.addSeparator()
        menu.addAction(get_text("ctx_delete", self._lang)).triggered.connect(
            lambda _checked=False: self._delete(conv_id)
        )
        self._ctx_menu = menu
        menu.aboutToHide.connect(lambda m=menu: self._context_menu_closed(m))
        if anchored:
            menu.popup(self.actions_button.mapToGlobal(self.actions_button.rect().bottomLeft()))
        else:
            menu.popup_at_cursor()

    def _context_menu_closed(self, menu: PopupMenu) -> None:
        if self._ctx_menu is not menu:
            menu.deleteLater()
            return
        self._ctx_menu = None
        menu.deleteLater()

    def _rename(self, row: dict) -> None:
        conv_id = str(row.get("id"))
        current = str(row.get("title") or "")
        title, accepted = QInputDialog.getText(
            self, get_text("rename_chat_title", self._lang),
            get_text("rename_chat_title", self._lang), text=current,
        )
        if accepted and title.strip():
            self.renameRequested.emit(conv_id, title.strip())

    def _delete(self, conv_id: str) -> None:
        confirmed = QMessageBox.question(
            self, get_text("ctx_delete", self._lang),
            get_text("delete_chat_confirm", self._lang),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if confirmed == QMessageBox.Yes:
            self.deleteRequested.emit(conv_id)

    def _convert(self, conv_id: str) -> None:
        confirmed = QMessageBox.question(
            self, get_text("ctx_to_code", self._lang),
            get_text("convert_confirm", self._lang),
        )
        if confirmed != QMessageBox.Yes:
            return
        directory = QFileDialog.getExistingDirectory(
            self, get_text("convert_pick_dir", self._lang)
        )
        if directory:
            self.convertRequested.emit(conv_id, directory)


class SkillCompleter(QCompleter):
    """Native completion popup with token-level keyboard acceptance."""

    def eventFilter(self, watched, event) -> bool:
        if (watched is self.widget() and event.type() == QEvent.KeyPress
                and self.popup().isVisible()):
            key = event.key()
            if key in (Qt.Key_Up, Qt.Key_Down):
                popup = self.popup()
                model = self.completionModel()
                current = self.popup().currentIndex()
                row = current.row() if current.isValid() else 0
                row = (row + (1 if key == Qt.Key_Down else -1)) % model.rowCount()
                index = model.index(row, 0)
                popup.setCurrentIndex(index)
                popup.scrollTo(index)
                return True
            if key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Tab):
                if key == Qt.Key_Tab and event.modifiers() & Qt.ShiftModifier:
                    return False
                index = self.popup().currentIndex()
                if not index.isValid():
                    model = self.completionModel()
                    index = model.index(0, 0) if model.rowCount() else index
                if index.isValid():
                    self.activated.emit(str(index.data()))
                return True
            if key == Qt.Key_Escape:
                self.popup().hide()
                return True
        return super().eventFilter(watched, event)


class ChatModelCombo(QComboBox):
    effortChanged = Signal(str)

    def __init__(self, lang):
        super().__init__()
        self.lang = lang
        self.effort = "default"

    def showPopup(self):
        menu = QMenu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        title = get_text("thinking", self.lang) + "  \u00b7  " + get_text("effort_" + self.effort, self.lang)
        thinking = menu.addMenu(title)
        choices = efforts(self.currentData())
        thinking.setEnabled(len(choices) > 1)
        for value in choices:
            action = thinking.addAction(get_text("effort_" + value, self.lang))
            action.setCheckable(True)
            action.setChecked(value == self.effort)
            action.triggered.connect(lambda checked, v=value: self.effortChanged.emit(v))
        menu.addSeparator()
        for i in range(self.count()):
            action = menu.addAction(self.itemText(i))
            action.setCheckable(True)
            action.setChecked(i == self.currentIndex())
            action.triggered.connect(lambda checked, idx=i: self.setCurrentIndex(idx))
        menu.popup(self.mapToGlobal(QPoint(0, self.height())))


class ChatWindow(QWidget):
    """Glass chat window. Ops in via apply_op, user intents out via event."""

    event = Signal(str, object)

    def __init__(
        self,
        palette: dict[str, str],
        lang: str = "en",
        opacity: float = 0.93,
        maximize_opaque: bool = True,
        reduced_motion: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("chatRoot")
        self._lang = lang
        self._reduced_motion = reduced_motion
        self._palette = dict(palette)
        self._streaming = False
        self._stream_pos = 0
        self._stop_mode = False
        self._glass: QPixmap | None = None
        self._glass_key: tuple | None = None
        self._drafts: dict[str | None, str] = {}
        self._chip_widgets: list[QWidget] = []
        self._skills: list[dict[str, str]] = []
        self._active_skill_ids: set[str] = set()
        self._skill_token: tuple[int, int] | None = None
        self._home = True
        self._loading_models = False
        self._opacity = max(0.4, min(1.0, float(opacity or 1.0)))
        self._maximize_opaque = bool(maximize_opaque)
        self._maximized = False
        self._glow_offset = QPointF(0.0, -0.25 if reduced_motion else 0.0)
        self._glow_target: QPointF | None = None
        self._glow_anim = QVariantAnimation(self)
        self._glow_anim.setEasingCurve(QEasingCurve.InOutSine)
        self._glow_anim.valueChanged.connect(self._set_glow_offset)
        self._glow_anim.finished.connect(self._advance_glow)

        # WindowMinimizeButtonHint adds WS_MINIMIZEBOX, which the shell needs
        # for click-taskbar-button-to-minimize on this frameless window.
        self.setWindowFlags(
            Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinimizeButtonHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("GD Assistant")
        self.setFont(QFont("Segoe UI", 10))
        self.setMinimumSize(*MIN_SIZE)
        self.resize(*DEFAULT_SIZE)
        screen = QApplication.primaryScreen()
        if screen is not None:
            geometry = self.frameGeometry()
            geometry.moveCenter(screen.availableGeometry().center())
            self.move(geometry.topLeft())

        self._build_ui()
        self._setup_page_transition()
        self._apply_palette(self._palette)

        self._entrance = RiseEntrance(self, ENTRANCE_MS, ENTRANCE_RISE_PX)

    # -- construction --------------------------------------------------------

    def _build_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        self._root_layout = root_layout
        root_layout.setContentsMargins(
            SHADOW_MARGIN + 16, SHADOW_MARGIN + 12, SHADOW_MARGIN + 16, SHADOW_MARGIN + 10
        )
        root_layout.setSpacing(10)

        self._header = HeaderBar(self._lang)
        self.help_button = QPushButton(get_text("help", self._lang))
        self.help_button.setObjectName("headerButton")
        self.help_button.clicked.connect(self.open_help)
        self._header.layout().insertWidget(2, self.help_button)
        self._header.menuRequested.connect(
            lambda kind, rects: self.event.emit("menu", {"kind": kind, "rects": rects})
        )
        root_layout.addWidget(self._header)

        body = QHBoxLayout()
        body.setSpacing(12)
        self.sidebar = ChatSidebar(self._palette, self._lang, self._reduced_motion)
        self.sidebar.pinRequested.connect(lambda key: self.event.emit("sidebar_pin", key))
        self.sidebar.openRequested.connect(lambda conv_id: self.event.emit("sidebar_open", conv_id))
        self.sidebar.newRequested.connect(lambda: self.event.emit("sidebar_new", None))
        self.sidebar.renameRequested.connect(
            lambda conv_id, title: self.event.emit("sidebar_rename", (conv_id, title))
        )
        self.sidebar.statusRequested.connect(
            lambda conv_id, status: self.event.emit("sidebar_status", (conv_id, status))
        )
        self.sidebar.deleteRequested.connect(
            lambda conv_id: self.event.emit("sidebar_delete", conv_id)
        )
        self.sidebar.convertRequested.connect(
            lambda conv_id, directory: self.event.emit("sidebar_convert", (conv_id, directory))
        )
        self.sidebar.archivedToggled.connect(
            lambda checked: self.event.emit("sidebar_archived", checked)
        )
        body.addWidget(self.sidebar)

        right_column = QVBoxLayout()
        right_column.setSpacing(8)
        self._content_stack = QStackedWidget()
        self._content_stack.setObjectName("contentStack")

        self.home_page = QWidget()
        self.home_page.setObjectName("homePage")
        home_layout = QVBoxLayout(self.home_page)
        home_layout.setContentsMargins(0, 6, 0, 6)
        home_layout.setSpacing(0)
        home_layout.addStretch(1)
        self.home_heading = QLabel()
        self.home_heading.setObjectName("homeHeading")
        self.home_heading.setWordWrap(True)
        self.home_heading.setAlignment(Qt.AlignCenter)
        home_layout.addWidget(self.home_heading)
        home_layout.addSpacing(26)
        self.composer = self._build_composer(chat_controls=True)
        self.home_layout = home_layout
        self.home_composer_layout = QHBoxLayout()
        self.home_composer_layout.setContentsMargins(0, 0, 0, 0)
        self.home_composer_layout.addStretch(0)
        self.home_composer_layout.addWidget(self.composer, 1)
        self.home_composer_layout.addStretch(0)
        home_layout.addLayout(self.home_composer_layout)
        home_layout.addStretch(1)

        self.chat_page = QWidget()
        self.chat_page.setObjectName("chatPage")
        chat_layout = QVBoxLayout(self.chat_page)
        chat_layout.setContentsMargins(0, 0, 0, 0)
        chat_layout.setSpacing(8)
        self.transcript = QTextBrowser()
        self.transcript.setObjectName("transcript")
        self.transcript.setOpenLinks(False)
        self.actions_bar = MessageActions(self)
        self.transcript.anchorClicked.connect(self._open_chat_link)
        self.transcript.viewport().installEventFilter(self)
        chat_layout.addWidget(self.transcript, 1)
        # Re-wraps from resizing or the sidebar collapsing change the scroll
        # range; track whether the view sits at the bottom so the range
        # handler can keep it pinned there (the "chat jumps up" bug).
        self._at_bottom = True
        scrollbar = self.transcript.verticalScrollBar()
        scrollbar.valueChanged.connect(self._track_bottom)
        scrollbar.rangeChanged.connect(self._stick_bottom)
        self.chat_composer_slot = QWidget()
        self.chat_composer_layout = QVBoxLayout(self.chat_composer_slot)
        self.chat_composer_layout.setContentsMargins(0, 0, 0, 0)
        chat_layout.addWidget(self.chat_composer_slot)

        self._content_stack.addWidget(self.home_page)
        self._content_stack.addWidget(self.chat_page)
        right_column.addWidget(self._content_stack, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(4)
        self._status_label = QLabel(get_text("status_ready", self._lang))
        self._status_label.setObjectName("statusLabel")
        self.settings_button = self.sidebar.settings_button
        self.reply_activity = ReplyActivity(self._reduced_motion)
        footer.addWidget(self.reply_activity)
        self.settings_button.clicked.connect(
            lambda _checked=False: self.event.emit("settings_open", None)
        )
        grip = QSizeGrip(self)
        grip.setFixedSize(16, 16)
        self._status_label.setWordWrap(True)
        self._status_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        footer.addWidget(self._status_label, 1)
        self.tool_calls = QPushButton()
        self.tool_calls.setObjectName("toolCalls")
        self.tool_calls.hide()
        self.tool_calls.clicked.connect(self._show_tool_calls)
        chat_layout.insertWidget(1, self.tool_calls, 0, Qt.AlignLeft)
        self.context_label = QLabel()
        self.context_bar = QProgressBar()
        self.context_bar.setAccessibleName(get_text("context", self._lang))
        self.context_bar.setRange(0, 1000)
        self.context_bar.setFixedSize(58, 6)
        self.context_bar.setTextVisible(False)
        for widget in (self.context_label, self.context_bar):
            widget.hide()
            footer.addWidget(widget)
        footer.addWidget(grip, 0, Qt.AlignBottom | Qt.AlignRight)
        right_column.addLayout(footer)

        body.addLayout(right_column, 1)
        root_layout.addLayout(body, 1)
        self._show_home()
        self._resize_input()

    def _build_composer(self, *, chat_controls=False) -> QWidget:
        composer = QWidget()
        composer.setObjectName("composer")
        layout = QVBoxLayout(composer)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        self._chips_row = QWidget()
        self._chips_row.setObjectName("chipsRow")
        row = QHBoxLayout(self._chips_row)
        row.setContentsMargins(0, 0, 0, 0)
        self._chip_scroll = QScrollArea()
        self._chip_scroll.setObjectName("chipScroll")
        self._chip_scroll.setWidgetResizable(True)
        self._chip_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._chip_scroll.setFixedHeight(44)
        strip = QWidget()
        self._chip_scroll.setWidget(strip)
        row.addWidget(self._chip_scroll, 1)
        clear = QPushButton(get_text("attach_clear", self._lang))
        clear.setObjectName("clearChips")
        clear.clicked.connect(lambda: self.event.emit("clear_attachments", None))
        row.addWidget(clear)
        self._chips_layout = QHBoxLayout(strip)
        self._chips_layout.setSizeConstraint(QHBoxLayout.SetMinimumSize)
        self._chips_layout.setContentsMargins(2, 0, 2, 0)
        self._chips_layout.setSpacing(6)
        self._chips_row.hide()
        layout.addWidget(self._chips_row)

        self.attach_button = QPushButton("+")
        self.attach_button.setObjectName("attachButton")
        self.attach_button.setToolTip(get_text("attach_files_title", self._lang))
        self.attach_button.clicked.connect(lambda _checked=False: self._pick_attachments())
        self.input_box = QPlainTextEdit()
        if chat_controls:
            self.input_box.setAccessibleName(get_text("home_input_placeholder", self._lang))
            self.attach_button.setAccessibleName(self.attach_button.toolTip())
            QShortcut(QKeySequence("Ctrl+N"), self, activated=self.sidebar._new_button.click, autoRepeat=False)
            QShortcut(QKeySequence("Ctrl+L"), self, activated=self.input_box.setFocus, autoRepeat=False)
        self.input_box.setObjectName("chatInput")
        self.input_box.setPlaceholderText(get_text("home_input_placeholder", self._lang))
        self.input_box.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.input_box.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.input_box.setTabChangesFocus(True)
        self.input_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.input_box.setMinimumHeight(36)
        self.input_box.document().documentLayout().documentSizeChanged.connect(self._resize_input)
        self._build_skill_completer()
        self.input_box.installEventFilter(self)
        layout.addWidget(self.input_box)

        controls = QHBoxLayout()
        controls.setSpacing(6)
        if chat_controls:
            self.model_combo = ChatModelCombo(self._lang)
            self.model_combo.effortChanged.connect(lambda value: self.event.emit("thinking_changed", value))
        else:
            self.model_combo = QComboBox()
        self.model_combo.setObjectName("modelCombo")
        self.model_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.model_combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.model_combo.setAccessibleName(get_text("chat_model_label", self._lang))
        self.model_combo.currentTextChanged.connect(self.model_combo.setToolTip)
        self.model_combo.setToolTip(get_text("chat_model_label", self._lang))
        self.model_combo.currentIndexChanged.connect(self._model_selected)
        self.skills_button = QPushButton(get_text("skills_title", self._lang))
        self.skills_button.setObjectName("skillsButton")
        self.skills_button.clicked.connect(
            lambda _checked=False: self.event.emit("skills_open", None)
        )
        self.send_button = QPushButton(get_text("btn_send", self._lang))
        self.send_button.setObjectName("sendButton")
        self.send_button.clicked.connect(lambda _checked=False: self._handle_send())
        self.mic_button = QPushButton("\uE720")
        self.mic_button.setObjectName("micButton")
        self.mic_button.setFont(QFont("Segoe MDL2 Assets"))
        self.mic_button.setToolTip(get_text("btn_voice", self._lang))
        if chat_controls:
            self.mic_button.setAccessibleName(self.mic_button.toolTip())
        self.mic_button.clicked.connect(lambda _checked=False: self.event.emit("mic", None))
        self.attach_button.setAccessibleName(self.attach_button.toolTip())
        self.input_box.setAccessibleName(self.input_box.placeholderText())
        self.mic_button.setAccessibleName(self.mic_button.toolTip())
        controls.addWidget(self.attach_button)
        controls.addWidget(self.model_combo, 1)
        controls.addWidget(self.skills_button)
        controls.addWidget(self.send_button)
        controls.addWidget(self.mic_button)
        layout.addLayout(controls)
        return composer

    def _resize_input(self, *_args) -> None:
        # QPlainTextDocumentLayout reports visual lines, not pixels.
        lines = self.input_box.document().documentLayout().documentSize().height()
        height = math.ceil(lines * self.input_box.fontMetrics().lineSpacing()) + 18
        self.input_box.setFixedHeight(max(36, min(140, height)))

    def eventFilter(self, watched, event) -> bool:
        if (hasattr(self, "transcript") and watched is self.transcript.viewport()
                and event.type() == QEvent.Resize):
            self._resize_user_bubbles()
            if hasattr(self, "actions_bar"):
                self.actions_bar.schedule()
        if watched is self.input_box and event.type() == QEvent.KeyPress:
            if self._skill_completer.popup().isVisible():
                return False
            if (event.key() in (Qt.Key_Return, Qt.Key_Enter)
                    and not event.modifiers() & Qt.ShiftModifier and not self._stop_mode):
                self._handle_send()
                return True
        return super().eventFilter(watched, event)

    def _setup_page_transition(self) -> None:
        self._home_mix = 0.0
        self._page_target: str | None = None
        self._page_switched = True
        self._page_effect = QGraphicsOpacityEffect(self._content_stack)
        self._page_effect.setOpacity(1.0)
        self._reveal = QPropertyAnimation(self._page_effect, b"opacity", self)
        self._reveal.setDuration(170)
        self._reveal.setEasingCurve(QEasingCurve.OutCubic)
        self._reveal.setStartValue(0.55)
        self._reveal.setEndValue(1.0)
        self._content_stack.setGraphicsEffect(self._page_effect)
        self._page_anim = QPropertyAnimation(self._page_effect, b"opacity", self)
        self._page_anim.setDuration(PAGE_FADE_MS)
        self._page_anim.setEasingCurve(QEasingCurve.InOutSine)
        self._page_anim.setKeyValueAt(0.0, 1.0)
        self._page_anim.setKeyValueAt(0.45, 0.0)
        self._page_anim.setKeyValueAt(0.55, 0.0)
        self._page_anim.setKeyValueAt(1.0, 1.0)
        self._page_anim.valueChanged.connect(self._update_page_transition)
        self._page_anim.finished.connect(self._finish_page_transition)
        self._glow_page_anim = QVariantAnimation(self)
        self._glow_page_anim.setDuration(PAGE_FADE_MS)
        self._glow_page_anim.setEasingCurve(QEasingCurve.InOutSine)
        self._glow_page_anim.valueChanged.connect(self._set_home_mix)

    def _show_tool_calls(self):
        menu = QMenu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.setStyleSheet(f"QMenu {{background: {self._palette['panel']}; color: {self._palette['foreground']}; padding: 6px;}}")
        for line in self._tool_lines:
            item = QWidgetAction(menu)
            label = QLabel(line)
            label.setMargin(5)
            label.setStyleSheet(f"color: {self._palette['foreground']}")
            item.setDefaultWidget(label)
            menu.addAction(item)
        menu.addSeparator()
        menu.addAction(get_text("tool_stop_note", self._lang)).setEnabled(False)
        menu.popup(self.tool_calls.mapToGlobal(QPoint(0, -menu.sizeHint().height())))

    def _open_transcript(self):
        # History arrives as clear + append operations. Never visit Home in between.
        self._page_anim.stop()
        self._glow_page_anim.stop()
        self._reveal.stop()
        self._page_target = None
        self._switch_page("chat")
        self._set_home_mix(1.0)
        if self.isVisible() and not self._reduced_motion:
            self._reveal.start()
        else:
            self._page_effect.setOpacity(1.0)

    def _refresh_greeting(self):
        self.home_heading.setText(next_greeting(self._lang, self.home_heading.text()))

    def _show_home(self) -> None:
        if self.isVisible():
            self._refresh_greeting()
        self._transition_page("home")

    def _show_chat(self) -> None:
        self._transition_page("chat")

    def _transition_page(self, target: str) -> None:
        if not hasattr(self, "_page_anim"):
            self._switch_page(target)
            return
        if target == self._page_target and self._page_anim.state() == QAbstractAnimation.Running:
            return
        current = "home" if self._home else "chat"
        target_mix = 0.0 if target == "home" else 1.0
        if self._reduced_motion:
            self._page_anim.stop()
            self._glow_page_anim.stop()
            self._page_target = None
            self._page_effect.setOpacity(1.0)
            self._switch_page(target)
            self._set_home_mix(target_mix)
            return
        if target == current and self._page_target is None:
            self._set_home_mix(target_mix)
            return
        self._reveal.stop()
        self._page_target = target
        self._page_switched = False
        self._page_anim.stop()
        self._glow_page_anim.stop()
        self._page_effect.setOpacity(1.0)
        self._glow_page_anim.setStartValue(self._home_mix)
        self._glow_page_anim.setEndValue(target_mix)
        self._page_anim.start()
        self._glow_page_anim.start()

    def _switch_page(self, target: str) -> None:
        restore_focus = self.input_box.hasFocus()
        if target == "home":
            self._home = True
            self._hide_skill_completer()
            if self.composer.parent() is not self.home_page:
                self.chat_composer_layout.removeWidget(self.composer)
                self.home_composer_layout.insertWidget(1, self.composer, 1)
            self._content_stack.setCurrentWidget(self.home_page)
            self.composer.setMaximumWidth(720)
        else:
            self._home = False
            if self.composer.parent() is not self.chat_composer_slot:
                self.home_composer_layout.removeWidget(self.composer)
                self.chat_composer_layout.addWidget(self.composer)
            self._content_stack.setCurrentWidget(self.chat_page)
            self.composer.setMaximumWidth(960)
        self.composer.show()
        if restore_focus:
            self.input_box.setFocus()
        self.update()

    def _update_page_transition(self, value: float) -> None:
        if not self._page_switched and value <= 0.5 and self._page_target is not None:
            self._page_switched = True
            self._switch_page(self._page_target)

    def _finish_page_transition(self) -> None:
        if not self._page_switched and self._page_target is not None:
            self._switch_page(self._page_target)
        self._page_target = None
        self._page_switched = True
        self._page_effect.setOpacity(1.0)

    def _set_home_mix(self, value: float) -> None:
        self._home_mix = max(0.0, min(1.0, float(value)))
        self.update()

    def _set_models(self, payload: dict) -> None:
        self._loading_models = True
        try:
            current = str(payload.get("model") or "").strip()
            names = [str(name).strip() for name in (payload.get("models") or []) if str(name).strip()]
            if current and current not in names:
                names.append(current)
            self.model_combo.clear()
            for name in names:
                self.model_combo.addItem(name, name)
            target = current or (names[0] if names else "")
            index = self.model_combo.findData(target)
            self.model_combo.setCurrentIndex(max(0, index))
        finally:
            self._loading_models = False

    def _model_selected(self, index: int) -> None:
        if self._loading_models:
            return
        model = self.model_combo.itemData(index)
        if isinstance(model, str) and model.strip():
            self.event.emit("model_changed", model.strip())

    # -- skills ---------------------------------------------------------------

    def _build_skill_completer(self) -> None:
        self._skill_model = QStringListModel(self)
        self._skill_completer = SkillCompleter(self._skill_model, self)
        self._skill_completer.setCompletionMode(QCompleter.PopupCompletion)
        self._skill_completer.setCaseSensitivity(Qt.CaseInsensitive)
        self._skill_completer.setFilterMode(Qt.MatchStartsWith)
        self._skill_completer.setMaxVisibleItems(8)
        self._skill_completer.setWrapAround(True)
        self._skill_completer.activated.connect(self._insert_skill_mention)
        popup = self._skill_completer.popup()
        popup.setObjectName("skillPopup")
        popup.setUniformItemSizes(True)
        self.input_box.textChanged.connect(self._refresh_skill_completer)
        self.input_box.cursorPositionChanged.connect(self._refresh_skill_completer)
        self._skill_completer.setWidget(self.input_box)

    def _set_skills(self, payload: dict) -> None:
        self._skills = [
            {
                "id": str(skill.get("id") or ""),
                "name": str(skill.get("name") or ""),
                "description": str(skill.get("description") or ""),
            }
            for skill in (payload.get("skills") or [])
            if isinstance(skill, dict) and skill.get("name")
        ]
        self._active_skill_ids = {
            str(skill_id) for skill_id in (payload.get("active") or [])
        }
        self._skill_model.setStringList([skill["name"] for skill in self._skills])
        count = len(self._active_skill_ids)
        self.skills_button.setText(
            get_text("skills_count", self._lang).format(count=count) if count
            else get_text("skills_title", self._lang)
        )
        self.skills_button.setProperty("active", "true" if count else "false")
        self.skills_button.style().unpolish(self.skills_button)
        self.skills_button.style().polish(self.skills_button)
        active_names = [
            skill["name"] for skill in self._skills
            if skill["id"] in self._active_skill_ids
        ]
        self.skills_button.setToolTip(", ".join(active_names) or get_text("skills_title", self._lang))
        self._refresh_skill_completer()

    def _refresh_skill_completer(self) -> None:
        if not self.input_box.hasFocus() or not self.input_box.isEnabled():
            self._hide_skill_completer()
            return
        text = self.input_box.toPlainText()
        position = self.input_box.textCursor().position()
        match = SKILL_TOKEN_RE.search(text[:position])
        if not match:
            self._hide_skill_completer()
            return
        self._skill_token = (match.start(), position)
        prefix = match.group(1)
        self._skill_model.setStringList([
            skill["name"] for skill in self._skills
            if skill["name"].casefold().startswith(prefix.casefold())
        ][:8])
        self._skill_completer.setCompletionPrefix(prefix)
        if self._skill_completer.completionCount() == 0:
            self._hide_skill_completer()
            return
        popup_rect = self.input_box.cursorRect()
        popup_rect.setWidth(self.input_box.width() - popup_rect.x())
        self._skill_completer.complete(popup_rect)
        self._skill_completer.popup().setCurrentIndex(
            self._skill_completer.completionModel().index(0, 0)
        )

    def _hide_skill_completer(self) -> None:
        self._skill_token = None
        self._skill_completer.popup().hide()

    def _insert_skill_mention(self, name: str) -> None:
        token = self._skill_token
        if token is None:
            return
        start, position = token
        text = self.input_box.toPlainText()
        end = position
        while end < len(text) and re.match(r"[A-Za-z0-9_.-]", text[end]):
            end += 1
        if end < len(text) and text[end].isspace():
            end += 1
        replacement = f"@{name.lstrip('@')} "
        cursor = self.input_box.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        cursor.insertText(replacement)
        self._hide_skill_completer()
        self.input_box.setFocus()

    # -- palette / glass -----------------------------------------------------

    def _apply_palette(self, palette: dict[str, str]) -> None:
        if not palette:
            return
        self._palette = dict(palette)
        self._is_light = QColor(palette["panel"]).lightness() > 128
        base = QColor(palette["panel"])
        accent = QColor(palette["accent"])
        tint = 0.12 if self._is_light else 0.19
        self._bubble_bg = QColor.fromRgbF(*(
            a * tint + b * (1 - tint) for a, b in zip(accent.getRgbF()[:3], base.getRgbF()[:3])
        ))
        self._code_bg = QColor(palette["button_active"])
        inline_bg = QColor(palette["input"])
        inline_bg.setAlpha(180)
        self._inline_code_bg = inline_bg
        self._link_color = QColor(palette["muted"])
        self._mention_color = QColor(palette.get("mention", palette["accent"]))
        self.setStyleSheet(chat_stylesheet(palette))
        if hasattr(self, "actions_bar"):
            self.actions_bar.refresh_icons()
        self._skill_completer.popup().setStyleSheet(chat_stylesheet(palette))
        if isinstance(self.model_combo, ChatModelCombo):
            self.model_combo.setStyleSheet(
                f"QMenu {{background:{palette['panel']}; color:{palette['foreground']}; border:1px solid {palette['border']}}}"
                f"QMenu::item {{padding:6px 24px}} QMenu::item:selected {{background:{palette['button_active']}}}"
            )
            self.context_bar.setStyleSheet(
                f"QProgressBar {{background:{palette['border']}; border:none; border-radius:3px}}"
                f"QProgressBar::chunk {{background:{palette['accent']}; border-radius:3px}}"
            )
        self.sidebar.apply_palette(palette)
        self._restyle_user_bubbles()
        self._restyle_range(0, self.transcript.document().characterCount())
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._glass_pixmap())
        self._paint_ambient_glow(painter)
        painter.end()

    def _set_glow_offset(self, value: QPointF) -> None:
        self._glow_offset = value
        self.update()

    def _advance_glow(self) -> None:
        if self._reduced_motion:
            return
        self._glow_target = QPointF(
            random.uniform(-0.85, 0.85), random.uniform(-0.85, 0.85)
        )
        self._glow_anim.stop()
        self._glow_anim.setDuration(random.randint(12000, 18000))
        self._glow_anim.setStartValue(self._glow_offset)
        self._glow_anim.setEndValue(self._glow_target)
        self._glow_anim.start()

    def _paint_ambient_glow(self, painter: QPainter) -> None:
        if self._maximized:
            panel = self.rect()
            radius = 0
        else:
            panel = self.rect().adjusted(
                SHADOW_MARGIN, SHADOW_MARGIN, -SHADOW_MARGIN - 1, -SHADOW_MARGIN - 1
            )
            radius = PANEL_RADIUS
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(panel, radius, radius)
        painter.setClipPath(clip)
        home_center = QPointF(panel.center()) + QPointF(
            panel.width() * 0.10 * self._glow_offset.x(),
            panel.height() * (-0.06 + 0.08 * self._glow_offset.y()),
        )
        chat_center = QPointF(
            panel.center().x() + panel.width() * 0.07 * self._glow_offset.x(),
            panel.top() + panel.height() * (0.12 + 0.04 * self._glow_offset.y()),
        )
        mix = self._home_mix
        center = home_center + (chat_center - home_center) * mix
        glow_radius = panel.width() * (0.58 + (0.50 - 0.58) * mix)
        light_alpha = 30 + (24 - 30) * mix
        alpha = round(light_alpha if self._is_light else 42 + (34 - 42) * mix)
        accent = QColor(self._palette["accent"])
        accent.setAlpha(alpha)
        glow = QRadialGradient(center, glow_radius)
        glow.setColorAt(0.0, accent)
        glow.setColorAt(1.0, Qt.transparent)
        painter.fillRect(panel, glow)
        painter.restore()

    def _glass_pixmap(self) -> QPixmap:
        # The shadow stack and panel only change with the window size or the
        # palette, but a paint builds ten painter paths every frame — during
        # the collapse/entrance animations that cost lands on every tick.
        # Pre-render once and blit (skill #33: cache static visual assets).
        dpr = self.devicePixelRatioF()
        key = (
            self.width(),
            self.height(),
            dpr,
            self._palette.get("panel"),
            self._palette.get("border"),
            self._is_light,
            self._opacity,
            self._maximize_opaque,
            self._maximized,
        )
        if self._glass is not None and self._glass_key == key:
            return self._glass
        pixmap = QPixmap(
            max(1, int(round(self.width() * dpr))),
            max(1, int(round(self.height() * dpr))),
        )
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        # Slider 100% = alpha 255 (fully opaque); the shipped glass look is the
        # 0.93 config default.
        slider_alpha = int(round(255 * self._opacity))
        if self._maximized:
            # Fullscreen glass: square corners, no shadow. Opacity setting is
            # ignored so the panel reads as a wall — unless the setting is off.
            panel = self.rect()
            radius = 0
            shadow_steps = 0
            alpha = 255 if self._maximize_opaque else slider_alpha
        else:
            panel = self.rect().adjusted(
                SHADOW_MARGIN, SHADOW_MARGIN, -SHADOW_MARGIN - 1, -SHADOW_MARGIN - 1
            )
            radius = PANEL_RADIUS
            shadow_steps = SHADOW_STEPS
            alpha = slider_alpha
        base = QColor(self._palette["panel"])
        base.setAlpha(alpha)
        paint_glass_panel(
            painter, panel, base, QColor(self._palette["border"]), radius,
            shadow_steps, SHADOW_ALPHA, SHADOW_OFFSET_Y,
            gradient_light=106, gradient_dark=104, highlight_alpha=30,
        )
        painter.end()
        self._glass = pixmap
        self._glass_key = key
        return pixmap

    # -- native Windows frame -------------------------------------------------

    def nativeEvent(self, eventType, message):
        if sys.platform == "win32" and eventType in (b"windows_generic_MSG", "windows_generic_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_NCHITTEST:
                x = ctypes.c_short(msg.lParam & 0xFFFF).value
                y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
                hit = self._native_hit_test(x, y)
                if hit is not None:
                    return True, hit
            elif msg.message == WM_NCLBUTTONDOWN and self._native_caption_action(msg.wParam):
                return True, 0
        return super().nativeEvent(eventType, message)

    def _native_hit_test(self, x: int, y: int) -> int | None:
        if not self.isVisible():
            return None
        point = QPoint(x, y)
        for button, hit in (
            (self._header.minimize_button, HTMINBUTTON),
            (self._header.maximize_button, HTMAXBUTTON),
            (self._header.close_button, HTCLOSE),
        ):
            if button.isVisible() and self._global_rect(button).contains(point):
                return hit
        if self._global_rect(self._header).contains(point):
            if any(self._global_rect(button).contains(point) for button in self._header.findChildren(QPushButton)):
                return None
            # Native caption hit tests keep Aero Snap and Snap Layouts in Windows' hands.
            return HTCAPTION
        return None

    def open_help(self):
        from ui_qt.help_window import HelpWindow
        if not getattr(self, "help_window", None):
            self.help_window = HelpWindow(self, self._lang, self._palette)
        self.help_window.show()
        self.help_window.raise_()

    def _native_caption_action(self, hit: int) -> bool:
        if hit == HTMINBUTTON:
            self.showMinimized()
        elif hit == HTMAXBUTTON:
            self.toggle_maximize()
        elif hit == HTCLOSE:
            self.close()
        else:
            return False
        return True

    @staticmethod
    def _global_rect(widget: QWidget) -> QRect:
        return QRect(widget.mapToGlobal(QPoint(0, 0)), widget.size())

    # -- maximize --------------------------------------------------------------

    def toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.WindowStateChange:
            maximized = self.isMaximized()
            if maximized != self._maximized:
                self._maximized = maximized
                self._header.set_maximized(maximized)
                if maximized:
                    self._root_layout.setContentsMargins(
                        MAXIMIZED_MARGIN, MAXIMIZED_MARGIN,
                        MAXIMIZED_MARGIN, MAXIMIZED_MARGIN,
                    )
                else:
                    self._root_layout.setContentsMargins(
                        SHADOW_MARGIN + 16, SHADOW_MARGIN + 12,
                        SHADOW_MARGIN + 16, SHADOW_MARGIN + 10,
                    )
                self.update()
        super().changeEvent(event)

    # -- entrance motion -----------------------------------------------------

    def play_entrance(self) -> None:
        if self._reduced_motion:
            self.setWindowOpacity(1.0)
            return
        self.setWindowOpacity(0.0)
        self._entrance.play()
        if self._page_anim.state() == QAbstractAnimation.Stopped and hasattr(self, "reply_activity"):
            self._reveal.start()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._home and hasattr(self, "home_heading") and (not self.home_heading.text() or not self.input_box.toPlainText()):
            self._refresh_greeting()
        if not self._reduced_motion and self._glow_anim.state() == QAbstractAnimation.Stopped:
            self._advance_glow()

    def hideEvent(self, event) -> None:
        self._glow_anim.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        # Hide, don't die: the window is persistent and the tray/hotkeys
        # bring it back. The controller is notified so its state stays in sync.
        self.hide()
        self.event.emit("close", None)

    # -- ops in --------------------------------------------------------------

    def apply_op(self, op: str, payload: object = None) -> None:
        data = payload if isinstance(payload, dict) else {}
        if op == "open":
            palette = data.get("palette")
            if isinstance(palette, dict) and palette:
                self._apply_palette(palette)
            if data.get("opacity") is not None:
                self._set_opacity(data.get("opacity"))
            if data.get("maximize_opaque") is not None:
                self._set_maximize_opaque(data.get("maximize_opaque"))
            if data.get("title"):
                self.setWindowTitle(str(data["title"]))
            if data.get("header"):
                self._header.set_title(str(data["header"]))
            if data.get("models") is not None:
                self._set_models(data)
        elif op == "context":
            self.model_combo.effort = data["effort"]
            limit = context_limit(data["model"])
            tokens = data["tokens"]
            self.context_label.setVisible(data["visible"])
            self.context_bar.setVisible(data["visible"] and limit is not None)
            prefix = "~" if data["estimated"] else ""
            value = f"{tokens:,}"
            capacity = get_text("unknown_limit", self._lang)
            if limit:
                capacity = f"{limit:,}"
                value = f"{tokens / limit:.1%}" if tokens >= limit / 1000 or not tokens else "<0.1%"
                self.context_bar.setValue(min(1000, round(tokens * 1000 / limit)))
            self.context_label.setText(f"{get_text('context', self._lang)} {prefix}{value}")
            source = get_text("context_estimate" if data["estimated"] else "context_reported", self._lang)
            for widget in (self.context_label, self.context_bar):
                widget.setToolTip(f"{source}\n{prefix}{tokens:,} / {capacity}")
        elif op == "show":
            self._op_show()
        elif op == "hide":
            self.hide()
        elif op == "opacity":
            self._set_opacity(data.get("value", 1.0))
            if data.get("maximize_opaque") is not None:
                self._set_maximize_opaque(data.get("maximize_opaque"))
        elif op == "title":
            if data.get("title"):
                self.setWindowTitle(str(data["title"]))
            if data.get("header"):
                self._header.set_title(str(data["header"]))
        elif op == "models":
            self._set_models(data)
        elif op == "append":
            self._append_message(
                str(data.get("speaker", "")), str(data.get("text", "")),
                bool(data.get("markdown")),
            )
        elif op == "clear":
            self.actions_bar.clear()
            self.transcript.clear()
            self._streaming = False
            if data.get("conversation"):
                self._open_transcript()
            else:
                self._show_home()
        elif op == "stream_begin":
            self._stream_begin()
        elif op == "stream_delta":
            if self._streaming and data.get("text"):
                # Append only new text. Parse Markdown once when the turn ends.
                self._transcript_cursor().insertText(data["text"], QTextCharFormat())
                if self._at_bottom:
                    self._scroll_end()
        elif op == "stream_replace":
            self._stream_replace(str(data.get("text", "")))
        elif op == "stream_finish":
            self._stream_finish(
                str(data.get("text", "")), bool(data.get("markdown")),
                bool(data.get("append")), failed=bool(data.get("failed")),
            )
        elif op == "inputs":
            self.actions_bar.set_enabled(bool(data.get("enabled", True)))
            self._set_inputs(bool(data.get("enabled", True)))
        elif op == "send_mode":
            self._set_send_mode(bool(data.get("stop")))
            self.reply_activity.setVisible(self._stop_mode)
            placeholder = "draft_next" if self._stop_mode else "home_input_placeholder"
            self.input_box.setPlaceholderText(get_text(placeholder, self._lang))
            if self._stop_mode:
                self.input_box.setEnabled(True)
                self.input_box.setFocus()
        elif op == "mic_text":
            self.mic_button.setToolTip(str(data.get("text", "")))
        elif op == "tool_calls":
            lines = self._tool_lines = data.get("lines", [])
            label = get_text("tool_calls", self._lang)
            latest = lines[-1].split("  ·  ")[0] if lines else ""
            self.tool_calls.setText(f"{label} ({len(lines)})  ·  {latest}  ▴")
            self.tool_calls.setToolTip("\n".join(lines))
            self.tool_calls.setVisible(bool(lines))
        elif op == "status":
            self._status_label.setText(str(data.get("text", "")))
            self._status_label.setToolTip(self._status_label.text())
        elif op == "focus_input":
            self.input_box.setFocus()
        elif op == "clear_input":
            self.input_box.clear()
        elif op == "rows":
            current = data.get("current")
            previous = self.sidebar._current
            if current != previous:
                draft = self.input_box.toPlainText()
                if draft and not str(previous).startswith("temp-"):
                    self._drafts[previous] = draft
                self.input_box.setPlainText(self._drafts.pop(current, ""))
                self.input_box.moveCursor(QTextCursor.End)
            self.sidebar.set_rows(list(data.get("rows") or []), current)
        elif op == "forget_draft":
            self._drafts.pop(data["id"], None)
        elif op == "skills":
            self._set_skills(data)
        elif op == "attachments":
            self._set_attachments([str(path) for path in (data.get("paths") or [])])
        elif op == "palette":
            self._apply_palette(data.get("palette") or {})

    def _set_opacity(self, value: object) -> None:
        try:
            self._opacity = max(0.4, min(1.0, float(value)))
        except (TypeError, ValueError):
            return
        self.update()

    def _set_maximize_opaque(self, value: object) -> None:
        self._maximize_opaque = bool(value)
        self.update()

    def _op_show(self) -> None:
        was_visible = self.isVisible()
        if self.isMinimized():
            if self._maximized:
                self.showMaximized()
            else:
                self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
        if was_visible:
            self.setWindowOpacity(1.0)
        else:
            self.play_entrance()

    # -- transcript ----------------------------------------------------------

    def _transcript_cursor(self) -> QTextCursor:
        cursor = QTextCursor(self.transcript.document())
        cursor.movePosition(QTextCursor.End)
        return cursor

    @staticmethod
    def _open_chat_link(url):
        if url.isValid() and url.scheme() in ("http", "https") and url.host():
            QDesktopServices.openUrl(url)

    def _insert_markdown(self, cursor: QTextCursor, text: str) -> None:
        if not text:
            return
        start = cursor.position()
        temporary = QTextDocument()
        temporary.setMarkdown(text, QTextDocument.MarkdownDialectGitHub)
        cursor.insertFragment(QTextDocumentFragment(temporary))
        self._restyle_range(start, cursor.position())

    def _restyle_range(self, start: int, end: int) -> None:
        """Theme the freshly inserted range: fenced code blocks, inline code
        (the importer marks both with a Courier family), and links."""
        document = self.transcript.document()
        block = document.findBlock(start)
        while block.isValid() and block.position() <= end:
            if block.blockFormat().nonBreakableLines():
                block_format = QTextBlockFormat()
                block_format.setBackground(self._code_bg)
                QTextCursor(block).setBlockFormat(block_format)
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid() and fragment.length() > 0:
                    cursor = QTextCursor(document)
                    cursor.setPosition(fragment.position())
                    cursor.setPosition(
                        fragment.position() + fragment.length(), QTextCursor.KeepAnchor
                    )
                    fmt = fragment.charFormat()
                    is_code = self._has_code_family(fmt)
                    if fmt.isAnchor():
                        link_format = QTextCharFormat()
                        link_format.setForeground(self._link_color)
                        link_format.setFontUnderline(True)
                        cursor.mergeCharFormat(link_format)
                    elif is_code:
                        code_format = QTextCharFormat()
                        code_format.setBackground(self._inline_code_bg)
                        code_format.setFontFamilies(["Consolas"])
                        cursor.setCharFormat(code_format)
                iterator += 1
            mention_format = QTextCharFormat()
            mention_format.setForeground(self._mention_color)
            mention_format.setFontWeight(QFont.DemiBold)
            for mention in MENTION_RE.finditer(block.text()):
                mention_cursor = QTextCursor(document)
                mention_cursor.setPosition(block.position() + mention.start())
                mention_cursor.setPosition(
                    block.position() + mention.end(), QTextCursor.KeepAnchor
                )
                if not self._has_code_family(mention_cursor.charFormat()):
                    mention_cursor.mergeCharFormat(mention_format)
            block = block.next()

    @staticmethod
    def _has_code_family(fmt: QTextCharFormat) -> bool:
        families = fmt.fontFamilies()
        if isinstance(families, str):
            families = [families]
        for name in families or []:
            lowered = str(name).lower()
            if "courier" in lowered or "mono" in lowered or "consolas" in lowered:
                return True
        return False

    def _track_bottom(self) -> None:
        scrollbar = self.transcript.verticalScrollBar()
        self._at_bottom = scrollbar.value() >= scrollbar.maximum()

    def _stick_bottom(self, _minimum: int, _maximum: int) -> None:
        if self._at_bottom:
            scrollbar = self.transcript.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())

    def _scroll_end(self) -> None:
        self.transcript.moveCursor(QTextCursor.End)
        scrollbar = self.transcript.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _reset_tail_formats(self) -> None:
        """Paragraph splits inherit the previous block's format, so a message
        ending in a fenced code block would leave its background on the
        separator gap and tint whatever comes next. Reset trailing empty
        paragraphs to the plain defaults."""
        document = self.transcript.document()
        last_frame_end = max(
            (frame.lastPosition() for frame in document.rootFrame().childFrames()),
            default=-1,
        )
        block = document.lastBlock()
        while block.isValid() and not block.text() and block.position() > last_frame_end:
            cursor = QTextCursor(block)
            cursor.setBlockFormat(QTextBlockFormat())
            cursor.setBlockCharFormat(QTextCharFormat())
            cursor.setCharFormat(QTextCharFormat())
            block = block.previous()

    def _append_message(self, speaker: str, text: str, markdown: bool, failed=False) -> None:
        self._show_chat()
        cursor = self._transcript_cursor()
        if speaker.lower().startswith("you"):
            self._insert_user_bubble(cursor, text)
        elif markdown:
            self._insert_markdown(cursor, text)
        else:
            self._insert_mentions(cursor, text)
        cursor.insertText("\n\n")
        self._reset_tail_formats()
        if hasattr(self, "actions_bar"):
            self.actions_bar.add(text, speaker.lower().startswith("you"), failed=failed)
        self._scroll_end()

    def _bubble_max_width(self) -> int:
        available_width = self.transcript.viewport().width()
        if available_width < 240:
            available_width = self.width() - SIDEBAR_W - 100
        return max(160, int(max(240, available_width) * 0.72))

    def _insert_user_bubble(self, cursor: QTextCursor, text: str) -> None:
        metrics = self.transcript.fontMetrics()
        text_width = max(
            (metrics.horizontalAdvance(line) for line in text.splitlines() or [""]),
            default=0,
        )
        natural_width = max(60, text_width + 38)
        bubble_width = min(self._bubble_max_width(), natural_width)

        table = cursor.insertTable(3, 3)
        table_format = table.format()
        table_format.setAlignment(Qt.AlignRight)
        table_format.setWidth(QTextLength(QTextLength.FixedLength, bubble_width))
        table_format.setColumnWidthConstraints([
            QTextLength(QTextLength.FixedLength, 14),
            QTextLength(QTextLength.FixedLength, bubble_width - 28),
            QTextLength(QTextLength.FixedLength, 14),
        ])
        table_format.setCellPadding(0)
        table_format.setBorder(0)
        table_format.clearBackground()
        table_format.setProperty(QTextFormat.UserProperty, "user-bubble")
        table_format.setProperty(QTextFormat.UserProperty + 1, natural_width)
        table.setFormat(table_format)

        background = self._bubble_bg
        for row in range(3):
            for column in range(3):
                cell = table.cellAt(row, column)
                cell_format = QTextTableCellFormat()
                if row in (0, 2) and column in (0, 2):
                    cell_format.setBackground(self._bubble_corner_brush(row, column))
                else:
                    cell_format.setBackground(background)
                cell_format.setPadding(0)
                cell.setFormat(cell_format)
                block_format = QTextBlockFormat()
                if row in (0, 2):
                    block_format.setLineHeight(14, QTextBlockFormat.FixedHeight.value)
                cell.firstCursorPosition().setBlockFormat(block_format)

        content = table.cellAt(1, 1)
        content_format = QTextTableCellFormat()
        content_format.setBackground(background)
        content_format.setTopPadding(0)
        content_format.setBottomPadding(0)
        content_format.setLeftPadding(3)
        content_format.setRightPadding(3)
        content.setFormat(content_format)
        self._insert_mentions(content.firstCursorPosition(), text)
        cursor.setPosition(cursor.document().rootFrame().lastPosition())

    def _resize_user_bubbles(self) -> None:
        max_width = self._bubble_max_width()
        for frame in self.transcript.document().rootFrame().childFrames():
            if (not isinstance(frame, QTextTable)
                    or frame.format().stringProperty(QTextFormat.UserProperty) != "user-bubble"):
                continue
            natural_width = frame.format().property(QTextFormat.UserProperty + 1)
            if not isinstance(natural_width, (int, float)):
                continue
            width = min(max_width, max(60, int(natural_width)))
            if frame.format().width().rawValue() == width:
                continue
            table_format = frame.format()
            table_format.setWidth(QTextLength(QTextLength.FixedLength, width))
            table_format.setColumnWidthConstraints([
                QTextLength(QTextLength.FixedLength, 14),
                QTextLength(QTextLength.FixedLength, width - 28),
                QTextLength(QTextLength.FixedLength, 14),
            ])
            frame.setFormat(table_format)

    def _bubble_corner_brush(self, row: int, column: int) -> QBrush:
        size = 14
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self._bubble_bg)
        center_x = size if column == 0 else 0
        center_y = size if row == 0 else 0
        painter.drawEllipse(center_x - size, center_y - size, size * 2, size * 2)
        painter.end()
        return QBrush(pixmap)

    def _restyle_user_bubbles(self) -> None:
        for frame in self.transcript.document().rootFrame().childFrames():
            if (not isinstance(frame, QTextTable)
                    or frame.format().stringProperty(QTextFormat.UserProperty) != "user-bubble"):
                continue
            for row in range(3):
                for column in range(3):
                    cell = frame.cellAt(row, column)
                    cell_format = QTextTableCellFormat(cell.format())
                    if row in (0, 2) and column in (0, 2):
                        cell_format.setBackground(self._bubble_corner_brush(row, column))
                    else:
                        cell_format.setBackground(self._bubble_bg)
                    cell.setFormat(cell_format)

    def _insert_mentions(self, cursor: QTextCursor, text: str) -> None:
        mention_format = QTextCharFormat()
        mention_format.setForeground(self._mention_color)
        mention_format.setFontWeight(QFont.DemiBold)
        plain_format = QTextCharFormat()
        position = 0
        for match in MENTION_RE.finditer(text):
            if match.start() > position:
                cursor.insertText(text[position:match.start()], plain_format)
            cursor.insertText(match.group(0), mention_format)
            position = match.end()
        if position < len(text):
            cursor.insertText(text[position:], plain_format)

    def _stream_begin(self) -> None:
        self._show_chat()
        cursor = self._transcript_cursor()
        self._stream_pos = cursor.position()
        self._streaming = True
        self._scroll_end()

    def _stream_replace(self, text: str) -> None:
        if not self._streaming:
            return
        cursor = self._transcript_cursor()
        cursor.setPosition(self._stream_pos)
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        cursor.setPosition(self._stream_pos)
        self._insert_markdown(cursor, text)
        self._scroll_end()

    def _stream_finish(self, text: str, markdown: bool, append: bool, failed=False) -> None:
        cursor = self._transcript_cursor()
        if self._streaming:
            if not append:
                cursor.setPosition(self._stream_pos)
                cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
                cursor.removeSelectedText()
                cursor.setPosition(self._stream_pos)
            if text:
                if markdown:
                    self._insert_markdown(cursor, text)
                else:
                    self._insert_mentions(cursor, text)
        elif text:
            self._append_message("GD", text, markdown, failed=failed)
            self._streaming = False
            return
        cursor.insertText("\n\n")
        self._reset_tail_formats()
        if hasattr(self, "actions_bar"):
            self.actions_bar.add(text, failed=failed)
        self._streaming = False
        self._scroll_end()

    # -- inputs / chips ------------------------------------------------------

    def _set_inputs(self, enabled: bool) -> None:
        self.input_box.setEnabled(enabled)
        self.attach_button.setEnabled(enabled)
        self.model_combo.setEnabled(enabled)
        self.skills_button.setEnabled(enabled)
        self.mic_button.setEnabled(enabled)
        self._chips_row.setEnabled(enabled)
        self.send_button.setEnabled(enabled or self._stop_mode)
        if not enabled:
            self._hide_skill_completer()

    def _set_send_mode(self, stop: bool) -> None:
        self._stop_mode = stop
        self.send_button.setEnabled(stop or self.input_box.isEnabled())
        self.send_button.setText(get_text("btn_stop" if stop else "btn_send", self._lang))
        self.send_button.setProperty("stop", "true" if stop else "false")
        self.send_button.style().unpolish(self.send_button)
        self.send_button.style().polish(self.send_button)

    def keyPressEvent(self, event):
        if (event.key() == Qt.Key_Escape and self._stop_mode
                and hasattr(self, "reply_activity") and not event.isAutoRepeat()):
            self.event.emit("stop", None)
            event.accept()
            return
        super().keyPressEvent(event)

    def _handle_send(self) -> None:
        if self._stop_mode:
            self.event.emit("stop", None)
        else:
            self.event.emit("send", self.input_box.toPlainText())

    def _pick_attachments(self) -> None:
        paths, _filter = QFileDialog.getOpenFileNames(
            self, get_text("attach_files_title", self._lang)
        )
        if paths:
            self.event.emit("attach_files", paths)

    def _set_attachments(self, paths: list[str]) -> None:
        while self._chips_layout.count():
            item = self._chips_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._chip_widgets = []
        for index, path in enumerate(paths):
            self._chip_widgets.append(self._make_chip(index, path))
        self._chips_layout.addStretch(1)
        self._chips_row.setVisible(bool(paths))

    def _make_chip(self, index: int, path: str) -> QWidget:
        name = path.replace("\\", "/").rsplit("/", 1)[-1]
        chip = QWidget()
        chip.setObjectName("chip")
        chip.setAttribute(Qt.WA_StyledBackground, True)
        chip.setToolTip(path)
        layout = QHBoxLayout(chip)
        layout.setContentsMargins(8, 2, 4, 2)
        layout.setSpacing(4)
        label = QLabel(_shorten(name))
        label.setTextFormat(Qt.PlainText)
        label.setObjectName("chipName")
        close = QPushButton("\u2715")
        close.setObjectName("chipClose")
        close.setFixedSize(24, 24)
        close.setAccessibleName(get_text("attachment_remove", self._lang).format(name=name))
        close.setToolTip(close.accessibleName())
        close.clicked.connect(
            lambda _checked=False, i=index: self.event.emit("remove_attachment", i)
        )
        layout.addWidget(label)
        layout.addWidget(close)
        self._chips_layout.addWidget(chip)
        return chip
