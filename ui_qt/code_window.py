"""Qt Code Mode shell over the UI-free CodeModeController."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEasingCurve, Qt, Signal
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gd_core.code_settings import normalize_code_settings, permission_mode_from_label, permission_mode_label, permission_mode_options
from gd_core.translations import get_text
from ui_qt.chat_window import (
    COLLAPSE_MS,
    SHADOW_MARGIN,
    ChatWindow,
    HeaderBar,
    chat_stylesheet,
)
from ui_qt.motion import smooth_line

CODE_SIDEBAR_W = 236
CODE_RAIL_W = 44
CODE_RIGHT_W = 336


def _button(text: str, parent: QWidget | None = None) -> QPushButton:
    button = QPushButton(text, parent)
    button.setObjectName("codeButton")
    button.setCursor(Qt.PointingHandCursor)
    return button


def _code_stylesheet(palette: dict[str, str]) -> str:
    return chat_stylesheet(palette) + f"""
    #codeSidebar, #codeRightPanel {{ background: {palette["panel"]}; border: 1px solid {palette["border"]}; border-radius: 12px; }}
    #codeRail {{ background: transparent; }}
    #codeContent {{ background: transparent; }}
    QPushButton#codeButton {{
        background: {palette["button"]}; color: {palette["foreground"]};
        border: 1px solid {palette["border"]}; border-radius: 8px; padding: 6px 10px;
    }}
    QPushButton#codeButton:hover {{ background: {palette["button_active"]}; }}
    QPushButton#codeButton[accent="true"] {{ background: {palette["accent"]}; color: white; border-color: {palette["accent"]}; }}
    QPushButton#codeRailButton {{
        background: {palette["button"]}; color: {palette["foreground"]};
        border: none; border-radius: 8px; min-width: 32px; max-width: 32px; min-height: 30px;
    }}
    QPushButton#codeRailButton:hover {{ background: {palette["button_active"]}; }}
    QLabel#codeSection {{ color: {palette["muted"]}; font-size: 8pt; font-weight: 600; }}
    QLabel#codeTitle {{ color: {palette["foreground"]}; font-weight: 600; }}
    QLabel#codeMuted {{ color: {palette["muted"]}; }}
    QLabel#codeError {{ color: {palette["error"]}; }}
    QListWidget#codeList, QTreeWidget#codeTree {{
        background: transparent; color: {palette["foreground"]}; border: none; outline: none;
    }}
    QListWidget#codeList::item {{ padding: 6px 8px; border-radius: 7px; }}
    QListWidget#codeList::item:selected {{ background: {palette["accent"]}; color: white; }}
    QTreeWidget#codeTree::item {{ padding: 3px 0; }}
    QTreeWidget#codeTree::item:selected {{ background: {palette["accent"]}; color: white; }}
    QTabWidget::pane {{ border: 1px solid {palette["border"]}; border-radius: 8px; }}
    QTabBar::tab {{ background: {palette["button"]}; color: {palette["muted"]}; padding: 5px 6px; border-top-left-radius: 7px; border-top-right-radius: 7px; }}
    QTabBar::tab:selected {{ background: {palette["button_active"]}; color: {palette["foreground"]}; }}
    QPlainTextEdit#codeEditor, QPlainTextEdit#codeOutput, QTextBrowser#codeLog {{
        background: {palette["input"]}; color: {palette["foreground"]};
        border: 1px solid {palette["border"]}; border-radius: 8px;
    }}
    QPlainTextEdit#codeEditor {{ font-family: Consolas; }}
    QPlainTextEdit#codeOutput, QTextBrowser#codeLog {{ font-family: Consolas; font-size: 8pt; }}
    QLineEdit#codeSearch, QLineEdit#codeCommand {{
        background: {palette["input"]}; color: {palette["foreground"]};
        border: 1px solid {palette["border"]}; border-radius: 8px; padding: 5px 8px;
    }}
    QComboBox#codePermission {{ background: {palette["input"]}; color: {palette["foreground"]}; border: 1px solid {palette["border"]}; border-radius: 8px; padding: 5px; }}
    QMenu {{ background: {palette["panel"]}; color: {palette["foreground"]}; border: 1px solid {palette["border"]}; padding: 4px; }}
    QMenu::item {{ padding: 6px 20px; border-radius: 5px; }}
    QMenu::item:selected {{ background: {palette["accent"]}; color: white; }}
    QProgressBar {{ background: {palette["input"]}; border: none; border-radius: 4px; }}
    QProgressBar::chunk {{ background: {palette["accent"]}; border-radius: 4px; }}
    QLabel#codeQuickStart {{ color: {palette["muted"]}; padding: 18px; }}
    """


class CodeSidebar(QWidget):
    openRequested = Signal(str)
    newProjectRequested = Signal()
    newChatRequested = Signal()
    settingsRequested = Signal()
    renameRequested = Signal(str, str)
    statusRequested = Signal(str, str)
    deleteRequested = Signal(str)
    archivedToggled = Signal(bool)

    def __init__(self, palette: dict[str, str], lang: str, *, reduced_motion: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("codeSidebar")
        self._lang = lang
        self._palette = dict(palette)
        self._rows: list[dict] = []
        self._current: str | None = None
        self._reduced_motion = reduced_motion
        self._expanded = True
        self._collapse_start = float(CODE_SIDEBAR_W)
        self._collapse_target = float(CODE_SIDEBAR_W)
        self._collapse = smooth_line(COLLAPSE_MS, self)
        self._collapse.setEasingCurve(QEasingCurve.OutCubic)
        self._collapse.valueChanged.connect(self._apply_collapse)
        self._build()

    def _text(self, key: str) -> str:
        return get_text(key, self._lang)

    def _build(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._rail = QWidget()
        self._rail.setObjectName("codeRail")
        self._rail.setFixedWidth(CODE_RAIL_W)
        rail = QVBoxLayout(self._rail)
        rail.setContentsMargins(6, 8, 6, 8)
        rail.setSpacing(6)
        self.toggle_button = QPushButton("«")
        self.toggle_button.setObjectName("codeRailButton")
        self.toggle_button.setToolTip(self._text("sidebar_collapse"))
        self.toggle_button.clicked.connect(self.toggle)
        rail.addWidget(self.toggle_button)
        self.settings_button = QPushButton("\uE713")
        self.settings_button.setObjectName("codeRailButton")
        self.settings_button.setFont(QFont("Segoe MDL2 Assets"))
        self.settings_button.setToolTip(self._text("menu_settings"))
        self.settings_button.clicked.connect(self.settingsRequested.emit)
        rail.addWidget(self.settings_button)
        rail.addStretch(1)
        outer.addWidget(self._rail)

        self._content = QWidget()
        self._content.setObjectName("codeContent")
        self._content.setMinimumWidth(CODE_SIDEBAR_W - CODE_RAIL_W)
        content = QVBoxLayout(self._content)
        content.setContentsMargins(10, 10, 10, 10)
        content.setSpacing(6)
        self.new_project_button = _button(self._text("sidebar_new_project"))
        self.new_project_button.setProperty("accent", "true")
        self.new_project_button.clicked.connect(self.newProjectRequested.emit)
        content.addWidget(self.new_project_button)
        self.new_chat_button = _button(self._text("code_new_chat"))
        self.new_chat_button.clicked.connect(self.newChatRequested.emit)
        content.addWidget(self.new_chat_button)
        content.addSpacing(4)
        self.list = QListWidget()
        self.list.setObjectName("codeList")
        self.list.itemClicked.connect(self._item_clicked)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_context_menu)
        content.addWidget(self.list, 1)
        self.archived = QCheckBox(self._text("sidebar_show_archived"))
        self.archived.toggled.connect(self.archivedToggled.emit)
        content.addWidget(self.archived)
        outer.addWidget(self._content, 1)
        self._content.setVisible(self._expanded)
        self.setFixedWidth(CODE_SIDEBAR_W)

    def _apply_collapse(self, value: float) -> None:
        width = self._collapse_start + (self._collapse_target - self._collapse_start) * value
        self.setFixedWidth(int(round(width)))

    def toggle(self) -> None:
        self._expanded = not self._expanded
        self._collapse.stop()
        self.toggle_button.setText("«" if self._expanded else "»")
        self._content.setVisible(self._expanded)
        self._collapse_start = float(self.width())
        self._collapse_target = float(CODE_SIDEBAR_W if self._expanded else CODE_RAIL_W)
        if self._reduced_motion:
            self.setFixedWidth(int(self._collapse_target))
            return
        self._collapse.start()

    def set_rows(self, rows: list[dict], current: str | None) -> None:
        self._rows = [dict(row) for row in rows if isinstance(row, dict)]
        self._current = current
        self.list.clear()
        loose = [row for row in self._rows if not row.get("is_project") and not row.get("project_id")]
        projects = [row for row in self._rows if row.get("is_project") and not row.get("project_id")]
        children = [row for row in self._rows if row.get("project_id")]
        self._add_section(self._text("sidebar_chats"), loose)
        project_rows = list(projects)
        known = {str(row.get("id")) for row in projects}
        for child in children:
            if str(child.get("project_id")) not in known:
                project_rows.append(child)
        self._add_section(self._text("sidebar_projects"), project_rows, children)
        for index in range(self.list.count()):
            item = self.list.item(index)
            if item.data(Qt.UserRole) == current:
                self.list.setCurrentItem(item)
                break

    def _add_section(self, title: str, rows: list[dict], nested: list[dict] | None = None) -> None:
        if not rows and not nested:
            return
        header = QListWidgetItem(title.upper())
        header.setForeground(QColor(self._palette["muted"]))
        header.setData(Qt.UserRole + 1, "section")
        header.setFlags(Qt.NoItemFlags)
        self.list.addItem(header)
        by_parent: dict[str, list[dict]] = {}
        for row in nested or []:
            by_parent.setdefault(str(row.get("project_id") or ""), []).append(row)
        emitted: set[str] = set()
        for row in rows:
            self._add_row(row, 0)
            emitted.add(str(row.get("id")))
            for child in by_parent.get(str(row.get("id")), []):
                self._add_row(child, 1)
                emitted.add(str(child.get("id")))
        for row in nested or []:
            if str(row.get("id")) not in emitted:
                self._add_row(row, 1)

    def _add_row(self, row: dict, depth: int) -> None:
        label = str(row.get("label") or row.get("title") or "...")
        item = QListWidgetItem(("    ↳ " if depth else "") + label)
        item.setData(Qt.UserRole, str(row.get("id")))
        item.setData(Qt.UserRole + 2, dict(row))
        self.list.addItem(item)

    def _item_clicked(self, item: QListWidgetItem) -> None:
        conv_id = item.data(Qt.UserRole)
        if conv_id and conv_id != self._current:
            self.openRequested.emit(str(conv_id))

    def _show_context_menu(self, position) -> None:
        item = self.list.itemAt(position)
        if item is None or not item.data(Qt.UserRole):
            return
        conv_id = str(item.data(Qt.UserRole))
        row = item.data(Qt.UserRole + 2) or {}
        menu = QMenu(self)
        open_action = menu.addAction(self._text("ctx_open"))
        rename_action = menu.addAction(self._text("ctx_rename"))
        archive_action = menu.addAction(
            self._text("ctx_unarchive" if row.get("status") == "archived" else "ctx_archive")
        )
        delete_action = menu.addAction(self._text("ctx_delete"))
        chosen = menu.exec(self.list.viewport().mapToGlobal(position))
        if chosen is open_action:
            self.openRequested.emit(conv_id)
        elif chosen is rename_action:
            title, ok = QInputDialog.getText(
                self,
                self._text("rename_project_title" if row.get("is_project") else "rename_chat_title"),
                str(row.get("title") or ""),
                text=str(row.get("title") or ""),
            )
            if ok and title.strip():
                self.renameRequested.emit(conv_id, title.strip())
        elif chosen is archive_action:
            self.statusRequested.emit(conv_id, "active" if row.get("status") == "archived" else "archived")
        elif chosen is delete_action:
            is_project = bool(row.get("is_project") or (not row.get("project_id") and "is_project" not in row))
            key = "delete_code_project_confirm" if is_project else "delete_chat_confirm"
            if QMessageBox.question(self, self._text("ctx_delete"), self._text(key)) == QMessageBox.Yes:
                self.deleteRequested.emit(conv_id)

    def apply_palette(self, palette: dict[str, str]) -> None:
        self._palette = dict(palette)


class CodeRightSidebar(QWidget):
    browseRequested = Signal()
    addReferenceRequested = Signal()
    permissionChanged = Signal(str)
    openFileRequested = Signal(str)
    saveFileRequested = Signal(str, str, object)
    revertFileRequested = Signal(str)
    newFileRequested = Signal(str)
    newFolderRequested = Signal(str)
    searchRequested = Signal(str)
    diffRequested = Signal(str)
    undoRequested = Signal(str)
    acceptRequested = Signal(str)
    rejectRequested = Signal(str)
    terminalRunRequested = Signal(str)
    terminalStopRequested = Signal(str)
    uiStateChanged = Signal(dict)

    def __init__(self, palette: dict[str, str], lang: str, settings: dict, *, reduced_motion: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("codeRightPanel")
        self._lang = lang
        self._palette = dict(palette)
        self._settings = normalize_code_settings(settings)
        self._reduced_motion = reduced_motion
        self._workspace = ""
        self._editor_path = ""
        self._editor_hash: str | None = None
        self._terminal_id = ""
        self._terminal_status = ""
        self._syncing_permission = False
        self._expanded = bool(self._settings.get("activity_visible", True))
        self._collapse_start = float(CODE_RIGHT_W if self._expanded else 34)
        self._collapse_target = self._collapse_start
        self._collapse = smooth_line(COLLAPSE_MS, self)
        self._collapse.setEasingCurve(QEasingCurve.OutCubic)
        self._collapse.valueChanged.connect(self._apply_collapse)
        self._build()
        self.setFixedWidth(CODE_RIGHT_W if self._expanded else 34)

    def _text(self, key: str) -> str:
        return get_text(key, self._lang)

    def _build(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._content = QWidget()
        content = QVBoxLayout(self._content)
        content.setContentsMargins(10, 10, 10, 10)
        content.setSpacing(8)
        self.workspace_label = QLabel(self._text("code_no_project"))
        self.workspace_label.setObjectName("codeTitle")
        self.workspace_label.setWordWrap(True)
        content.addWidget(self.workspace_label)
        row = QHBoxLayout()
        self.browse_button = _button(self._text("code_browse"))
        self.browse_button.clicked.connect(self.browseRequested.emit)
        row.addWidget(self.browse_button)
        self.ref_button = _button(self._text("code_add_ref"))
        self.ref_button.clicked.connect(self.addReferenceRequested.emit)
        row.addWidget(self.ref_button)
        row.addStretch(1)
        content.addLayout(row)
        content.addWidget(QLabel(self._text("code_permissions_label")))
        self.permission_combo = QComboBox()
        self.permission_combo.setObjectName("codePermission")
        self.permission_combo.addItems(permission_mode_options(self._lang))
        self.permission_combo.currentIndexChanged.connect(self._permission_changed)
        content.addWidget(self.permission_combo)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_activity(), self._text("code_activity_tab"))
        self.tabs.addTab(self._build_files(), self._text("code_files_tab"))
        self.tabs.addTab(self._build_changes(), self._text("code_diff_tab"))
        self.tabs.addTab(self._build_plan(), self._text("code_plan_tab"))
        self.tabs.addTab(self._build_terminal(), self._text("code_terminal"))
        content.addWidget(self.tabs, 1)
        outer.addWidget(self._content, 1)

        self._rail = QWidget()
        self._rail.setFixedWidth(34)
        rail = QVBoxLayout(self._rail)
        rail.setContentsMargins(4, 8, 4, 8)
        self.toggle_button = QPushButton("»" if self._expanded else "«")
        self.toggle_button.setObjectName("codeRailButton")
        self.toggle_button.clicked.connect(self.toggle)
        rail.addWidget(self.toggle_button)
        rail.addStretch(1)
        outer.addWidget(self._rail)
        self._content.setVisible(self._expanded)

    def _build_activity(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.task_label = QLabel(self._text("code_no_task"))
        self.task_label.setWordWrap(True)
        layout.addWidget(self.task_label)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        layout.addWidget(self.progress)
        layout.addWidget(QLabel(self._text("code_activity_log")))
        self.log = QTextBrowser()
        self.log.setObjectName("codeLog")
        self.log.setOpenExternalLinks(True)
        layout.addWidget(self.log, 1)
        self.build_label = QLabel(self._text("code_build_test") + ": —")
        self.build_label.setObjectName("codeMuted")
        layout.addWidget(self.build_label)
        layout.addWidget(QLabel(self._text("code_errors")))
        self.errors = QTextBrowser()
        self.errors.setObjectName("codeLog")
        layout.addWidget(self.errors, 0)
        return widget

    def _build_files(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.search = QLineEdit()
        self.search.setObjectName("codeSearch")
        self.search.setPlaceholderText(self._text("code_search_files"))
        self.search.returnPressed.connect(lambda: self.searchRequested.emit(self.search.text().strip()))
        layout.addWidget(self.search)
        splitter = QSplitter(Qt.Vertical)
        self.tree = QTreeWidget()
        self.tree.setObjectName("codeTree")
        self.tree.setHeaderLabels([self._text("code_file")])
        self.tree.itemDoubleClicked.connect(self._tree_open)
        splitter.addWidget(self.tree)
        editor_box = QWidget()
        editor_layout = QVBoxLayout(editor_box)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(4)
        self.editor_label = QLabel("")
        self.editor_label.setObjectName("codeMuted")
        editor_layout.addWidget(self.editor_label)
        self.editor = QPlainTextEdit()
        self.editor.setObjectName("codeEditor")
        editor_font = self.editor.font()
        editor_font.setFamily("Consolas")
        editor_font.setPointSize(int(self._settings.get("editor_font_size", 11)))
        self.editor.setFont(editor_font)
        self.editor.setTabStopDistance(float(self._settings.get("tab_size", 4)) * self.editor.fontMetrics().horizontalAdvance(" "))
        editor_layout.addWidget(self.editor, 1)
        buttons = QHBoxLayout()
        self.new_file_button = _button(self._text("code_new_file"))
        self.new_file_button.clicked.connect(self._new_file)
        buttons.addWidget(self.new_file_button)
        self.new_folder_button = _button(self._text("code_new_folder"))
        self.new_folder_button.clicked.connect(self._new_folder)
        buttons.addWidget(self.new_folder_button)
        self.save_button = _button(self._text("code_save_short"))
        self.save_button.clicked.connect(self._save_editor)
        buttons.addWidget(self.save_button)
        self.revert_button = _button(self._text("code_revert"))
        self.revert_button.clicked.connect(lambda: self.revertFileRequested.emit(self._editor_path))
        buttons.addWidget(self.revert_button)
        editor_layout.addLayout(buttons)
        splitter.addWidget(editor_box)
        splitter.setSizes([220, 260])
        layout.addWidget(splitter, 1)
        return widget

    def _build_changes(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.changes = QListWidget()
        self.changes.itemClicked.connect(self._change_clicked)
        layout.addWidget(self.changes, 1)
        self.diff = QPlainTextEdit()
        self.diff.setObjectName("codeOutput")
        self.diff.setReadOnly(True)
        layout.addWidget(self.diff, 2)
        buttons = QHBoxLayout()
        self.undo_button = _button(self._text("code_undo_last"))
        self.undo_button.clicked.connect(lambda: self.undoRequested.emit(""))
        buttons.addWidget(self.undo_button)
        self.accept_button = _button(self._text("code_accept"))
        self.accept_button.clicked.connect(lambda: self.acceptRequested.emit(self._selected_change()))
        buttons.addWidget(self.accept_button)
        self.reject_button = _button(self._text("code_reject"))
        self.reject_button.clicked.connect(lambda: self.rejectRequested.emit(self._selected_change()))
        buttons.addWidget(self.reject_button)
        layout.addLayout(buttons)
        return widget

    def _build_plan(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.plan_progress = QProgressBar()
        self.plan_progress.setRange(0, 100)
        layout.addWidget(self.plan_progress)
        self.plan_list = QListWidget()
        layout.addWidget(self.plan_list, 1)
        self.overview = QTextBrowser()
        self.overview.setObjectName("codeLog")
        self.overview.setOpenExternalLinks(True)
        layout.addWidget(self.overview, 1)
        return widget

    def _build_terminal(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.terminal_output = QPlainTextEdit()
        self.terminal_output.setObjectName("codeOutput")
        self.terminal_output.setReadOnly(True)
        layout.addWidget(self.terminal_output, 1)
        self.command = QLineEdit()
        self.command.setObjectName("codeCommand")
        self.command.setPlaceholderText(self._text("code_terminal_command"))
        self.command.returnPressed.connect(self._run_command)
        layout.addWidget(self.command)
        buttons = QHBoxLayout()
        self.run_button = _button(self._text("code_run"))
        self.run_button.setProperty("accent", "true")
        self.run_button.clicked.connect(self._run_command)
        buttons.addWidget(self.run_button)
        self.stop_button = _button(self._text("btn_stop"))
        self.stop_button.clicked.connect(lambda: self.terminalStopRequested.emit(self._terminal_id))
        buttons.addWidget(self.stop_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        return widget

    def _permission_changed(self, index: int) -> None:
        if self._syncing_permission:
            return
        modes = list(permission_mode_options(self._lang))
        if 0 <= index < len(modes):
            self.permissionChanged.emit(permission_mode_from_label(modes[index], self._lang))

    def _apply_collapse(self, value: float) -> None:
        width = self._collapse_start + (self._collapse_target - self._collapse_start) * value
        self.setFixedWidth(int(round(width)))

    def toggle(self) -> None:
        self._expanded = not self._expanded
        self._collapse.stop()
        self.toggle_button.setText("»" if self._expanded else "«")
        self._content.setVisible(self._expanded)
        self._collapse_start = float(self.width())
        self._collapse_target = float(CODE_RIGHT_W if self._expanded else 34)
        self._settings["activity_visible"] = self._expanded
        self.uiStateChanged.emit(dict(self._settings))
        if self._reduced_motion:
            self.setFixedWidth(int(self._collapse_target))
            return
        self._collapse.start()

    def reset_session(self) -> None:
        self._editor_path = ""
        self._editor_hash = None
        self.editor.clear()
        self.editor_label.clear()
        self.log.clear()
        self.errors.clear()
        self.terminal_output.clear()
        self._terminal_id = ""
        self._terminal_status = ""
        self.changes.clear()
        self.diff.setPlainText(self._text("code_no_changes"))
        self.search.clear()
        self.tree.clear()

    def apply_settings(self, settings: dict) -> None:
        self._settings = normalize_code_settings(settings)
        self._expanded = bool(self._settings.get("activity_visible", True))
        self._collapse.stop()
        self.toggle_button.setText("»" if self._expanded else "«")
        self._content.setVisible(self._expanded)
        width = CODE_RIGHT_W if self._expanded else 34
        self._collapse_start = float(width)
        self._collapse_target = float(width)
        self.setFixedWidth(width)
        editor_font = self.editor.font()
        editor_font.setPointSize(int(self._settings.get("editor_font_size", 11)))
        self.editor.setFont(editor_font)
        self.editor.setTabStopDistance(
            float(self._settings.get("tab_size", 4))
            * self.editor.fontMetrics().horizontalAdvance(" ")
        )

    def set_state(self, data: dict) -> None:
        self._workspace = str(data.get("workspace") or "")
        workspace_title = self._workspace if data.get("has_project", True) else f"{self._text('code_no_project')} — {Path(self._workspace).name}"
        self.workspace_label.setText(workspace_title or self._text("code_no_project"))
        self.workspace_label.setToolTip(self._workspace)
        mode = str(data.get("permission") or "project_autonomous")
        label = permission_mode_label(mode, self._lang)
        index = self.permission_combo.findText(label)
        if index >= 0:
            self._syncing_permission = True
            try:
                self.permission_combo.setCurrentIndex(index)
            finally:
                self._syncing_permission = False
        plan = data.get("plan") or {}
        steps = plan.get("steps") or []
        self.plan_list.clear()
        for number, step in enumerate(steps, 1):
            note = f" — {step.get('note')}" if step.get("note") else ""
            self.plan_list.addItem(f"{step.get('status', 'pending')}  {number}. {step.get('title', '')}{note}")
        self.plan_progress.setValue(int(round(float(plan.get("progress") or 0.0) * 100)))
        self.task_label.setText(str(plan.get("request") or self._text("code_no_task")))
        self.progress.setValue(self.plan_progress.value())
        self.overview.setPlainText(str(data.get("overview") or ""))
        self.set_changes(data.get("changes") or [])

    def set_files(self, paths: list[str]) -> None:
        self.tree.clear()
        root = QTreeWidgetItem([Path(self._workspace).name or self._text("code_no_project")])
        root.setData(0, Qt.UserRole, self._workspace)
        self.tree.addTopLevelItem(root)
        root.setExpanded(True)
        nodes: dict[str, QTreeWidgetItem] = {}
        for value in paths:
            parts = Path(str(value)).parts
            parent = root
            key = ""
            for part in parts:
                key = f"{key}/{part}" if key else part
                child = nodes.get(key)
                if child is None:
                    child = QTreeWidgetItem([part])
                    child.setData(0, Qt.UserRole, key)
                    parent.addChild(child)
                    nodes[key] = child
                parent = child

    def set_search_results(self, matches: list[str]) -> None:
        self.tree.clear()
        for match in matches:
            item = QTreeWidgetItem([str(match)])
            item.setData(0, Qt.UserRole, str(match))
            self.tree.addTopLevelItem(item)

    def set_editor(self, data: dict) -> None:
        self._editor_path = str(data.get("path") or "")
        self._editor_hash = data.get("hash")
        self.editor.setPlainText(str(data.get("content") or ""))
        self.editor_label.setText(self._editor_path)

    def set_changes(self, items: list[dict]) -> None:
        self.changes.clear()
        for item in items:
            row = QListWidgetItem(f"{item.get('status', '')} · {item.get('operation', '')} · {item.get('path', '')}")
            row.setData(Qt.UserRole, str(item.get("id") or ""))
            row.setData(Qt.UserRole + 1, dict(item))
            self.changes.addItem(row)
        if not items:
            self.diff.setPlainText(self._text("code_no_changes"))

    def append_activity(self, text: str, error: bool = False) -> None:
        cursor = self.log.textCursor()
        cursor.movePosition(QTextCursor.End)
        activity_format = QTextCharFormat()
        if error:
            activity_format.setForeground(QColor(self._palette["error"]))
        cursor.insertText(text + "\n", activity_format)
        self.log.setTextCursor(cursor)
        self.log.ensureCursorVisible()
        if error:
            cursor = self.errors.textCursor()
            cursor.movePosition(QTextCursor.End)
            cursor.insertText(text + "\n")
            self.errors.setTextCursor(cursor)

    def append_terminal(self, data: dict) -> None:
        session_id = str(data.get("session_id") or "")
        if session_id and session_id != self._terminal_id:
            self._terminal_id = session_id
            self._terminal_status = ""
            self.terminal_output.appendPlainText(f"\n[{session_id}]\n")
        text = str(data.get("text") or "")
        if text:
            self.terminal_output.appendPlainText(text.rstrip("\n"))
        status = str(data.get("status") or "")
        if status == "running":
            status = self._text("code_running")
        elif data.get("returncode") is not None:
            status = f"{self._text('code_exit')} {data.get('returncode')}"
        if status and status != self._terminal_status:
            self.terminal_output.appendPlainText(status)
            self._terminal_status = status

    def _selected_change(self) -> str:
        item = self.changes.currentItem()
        return str(item.data(Qt.UserRole) or "") if item else ""

    def _change_clicked(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.UserRole + 1) or {}
        self.diff.setPlainText(str(data.get("diff") or self._text("code_binary_change")))
        self.diffRequested.emit(str(item.data(Qt.UserRole) or ""))

    def _tree_open(self, item: QTreeWidgetItem, _column: int) -> None:
        value = str(item.data(Qt.UserRole) or "")
        if not value:
            return
        path = Path(value)
        if not path.is_absolute() and self._workspace:
            path = Path(self._workspace) / path
        if path.is_file():
            self.openFileRequested.emit(str(path))

    def _save_editor(self) -> None:
        if self._editor_path:
            self.saveFileRequested.emit(
                self._editor_path, self.editor.toPlainText(), self._editor_hash
            )

    def _new_file(self) -> None:
        name, ok = QInputDialog.getText(self, self._text("code_new_file"), self._text("code_file"))
        if ok and name.strip():
            self.newFileRequested.emit(name.strip())

    def _new_folder(self) -> None:
        name, ok = QInputDialog.getText(self, self._text("code_new_folder"), self._text("code_file"))
        if ok and name.strip():
            self.newFolderRequested.emit(name.strip())

    def _run_command(self) -> None:
        command = self.command.text().strip()
        if command:
            self.command.clear()
            self.terminalRunRequested.emit(command)

    def apply_palette(self, palette: dict[str, str]) -> None:
        self._palette = dict(palette)


class CodeWindow(ChatWindow):
    """Qt Code Mode presentation; all agent state lives in CodeModeController."""

    def __init__(self, palette: dict[str, str], lang: str = "en", *, settings=None, **kwargs) -> None:
        self._code_settings = dict(settings or {})
        self._model_names: list[str] = []
        self._code_session_key: tuple[str, str] | None = None
        super().__init__(palette, lang, **kwargs)
        self.setMinimumSize(980, 600)
        self._home = False

    def _set_models(self, payload: dict) -> None:
        self._model_names = [str(name).strip() for name in payload.get("models") or [] if str(name).strip()]
        super()._set_models(payload)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        self._root_layout = root
        root.setContentsMargins(
            SHADOW_MARGIN + 16, SHADOW_MARGIN + 12,
            SHADOW_MARGIN + 16, SHADOW_MARGIN + 10,
        )
        root.setSpacing(10)
        self._header = HeaderBar(self._lang)
        self._header.menuRequested.connect(
            lambda kind, rects: self.event.emit("menu", {"kind": kind, "rects": rects})
        )
        root.addWidget(self._header)

        body = QHBoxLayout()
        body.setSpacing(10)
        self.sidebar = CodeSidebar(self._palette, self._lang, reduced_motion=self._reduced_motion)
        self.sidebar.openRequested.connect(lambda conv_id: self.event.emit("conversation_open", conv_id))
        self.sidebar.newProjectRequested.connect(self._new_project)
        self.sidebar.newChatRequested.connect(lambda: self.event.emit("new_chat", None))
        self.sidebar.settingsRequested.connect(lambda: self.event.emit("settings_open", None))
        self.sidebar.renameRequested.connect(lambda conv_id, title: self.event.emit("conversation_rename", (conv_id, title)))
        self.sidebar.statusRequested.connect(lambda conv_id, status: self.event.emit("conversation_status", (conv_id, status)))
        self.sidebar.deleteRequested.connect(lambda conv_id: self.event.emit("conversation_delete", conv_id))
        self.sidebar.archivedToggled.connect(lambda value: self.event.emit("archived_toggled", bool(value)))
        body.addWidget(self.sidebar)

        center = QWidget()
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(8)
        self.transcript = QTextBrowser()
        self.transcript.setObjectName("transcript")
        self.transcript.setOpenExternalLinks(True)
        self.transcript.viewport().installEventFilter(self)
        center_layout.addWidget(self.transcript, 1)
        self._at_bottom = True
        scrollbar = self.transcript.verticalScrollBar()
        scrollbar.valueChanged.connect(self._track_bottom)
        scrollbar.rangeChanged.connect(self._stick_bottom)
        self.quick_start = QLabel(get_text("code_welcome", self._lang))
        self.quick_start.setObjectName("codeQuickStart")
        self.quick_start.setWordWrap(True)
        center_layout.addWidget(self.quick_start)
        self.composer = self._build_composer()
        self.composer.setMaximumWidth(960)
        self.input_box.setPlaceholderText(get_text("code_input_placeholder", self._lang))
        self.mic_button.hide()
        center_layout.addWidget(self.composer)
        body.addWidget(center, 1)

        self.right = CodeRightSidebar(self._palette, self._lang, self._code_settings, reduced_motion=self._reduced_motion)
        self.right.browseRequested.connect(self._browse_workspace)
        self.right.addReferenceRequested.connect(self._add_reference)
        self.right.permissionChanged.connect(lambda mode: self.event.emit("permission_changed", mode))
        self.right.openFileRequested.connect(lambda path: self.event.emit("open_file", path))
        self.right.saveFileRequested.connect(lambda path, content, digest: self.event.emit("save_file", (path, content, digest)))
        self.right.revertFileRequested.connect(lambda path: self.event.emit("revert_file", path))
        self.right.newFileRequested.connect(lambda name: self.event.emit("new_file", name))
        self.right.newFolderRequested.connect(lambda name: self.event.emit("new_folder", name))
        self.right.searchRequested.connect(lambda query: self.event.emit("search_files", query))
        self.right.diffRequested.connect(lambda change_id: self.event.emit("show_diff", change_id))
        self.right.undoRequested.connect(lambda change_id: self.event.emit("undo_change", change_id))
        self.right.acceptRequested.connect(lambda change_id: self.event.emit("accept_change", change_id))
        self.right.rejectRequested.connect(lambda change_id: self.event.emit("reject_change", change_id))
        self.right.terminalRunRequested.connect(lambda command: self.event.emit("terminal_run", command))
        self.right.terminalStopRequested.connect(lambda session_id: self.event.emit("terminal_stop", session_id))
        self.right.uiStateChanged.connect(lambda settings: self.event.emit("ui_state", settings))
        body.addWidget(self.right)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        self._status_label = QLabel(get_text("code_ready", self._lang))
        self._status_label.setObjectName("statusLabel")
        footer.addWidget(self._status_label)
        footer.addStretch(1)
        root.addLayout(body, 1)
        root.addLayout(footer)
        self._resize_input()

    def _pick_directory(self, title_key: str) -> str:
        chosen = QFileDialog.getExistingDirectory(
            self,
            get_text(title_key, self._lang),
            self.right._workspace or str(Path.home()),
        )
        return chosen

    def _new_project(self) -> None:
        path = self._pick_directory("code_select_project_file")
        if path:
            self.event.emit("new_project", path)

    def _browse_workspace(self) -> None:
        path = self._pick_directory("code_select_workspace")
        if path:
            self.event.emit("browse_workspace", path)

    def _add_reference(self) -> None:
        path = self._pick_directory("code_select_workspace")
        if path:
            self.event.emit("add_reference", path)

    def _setup_page_transition(self) -> None:
        self._home_mix = 1.0

    def _show_home(self) -> None:
        return

    def _show_chat(self) -> None:
        return

    def _apply_palette(self, palette: dict[str, str]) -> None:
        super()._apply_palette(palette)
        self.setStyleSheet(_code_stylesheet(self._palette))
        self.sidebar.apply_palette(self._palette)
        self.right.apply_palette(self._palette)
        self._skill_completer.popup().setStyleSheet(_code_stylesheet(self._palette))

    def apply_op(self, op: str, payload: object = None) -> None:
        data = payload if isinstance(payload, dict) else {}
        if op == "open":
            self._code_settings = dict(data.get("settings") or self._code_settings)
            self.right.apply_settings(self._code_settings)
        if op == "state":
            conversation_id = str((data.get("conversation") or {}).get("id") or "")
            session_key = (conversation_id, str(data.get("workspace") or ""))
            if session_key != self._code_session_key:
                self.right.reset_session()
                self._code_session_key = session_key
            self.sidebar.set_rows(list(data.get("rows") or []), conversation_id)
            self.right.set_state(data)
            messages = (data.get("conversation") or {}).get("messages") or []
            self.quick_start.setText(get_text("code_welcome", self._lang).format(
                workspace=data.get("workspace") or "—",
                model=data.get("model") or "—",
            ))
            self.quick_start.setVisible(not messages)
            busy = bool(data.get("busy"))
            self._set_send_mode(busy)
            self.model_combo.setEnabled(not busy)
            self._set_models({"models": self._model_names, "model": str(data.get("model") or "")})
        elif op == "transcript":
            self.transcript.clear()
            for message in data.get("messages") or []:
                role = str(message.get("role") or "assistant")
                self._append_message(
                    "You" if role == "user" else "GD",
                    str(message.get("content") or ""),
                    role != "user",
                )
            self.quick_start.setVisible(not (data.get("messages") or []))
        elif op == "append":
            role = str(data.get("role") or "assistant")
            self._append_message(
                "You" if role == "user" else "GD",
                str(data.get("content") or ""),
                bool(data.get("markdown", role != "user")),
            )
            self.quick_start.hide()
        elif op == "files":
            self.right.set_files(list(data.get("paths") or []))
        elif op == "search_results":
            self.right.set_search_results(list(data.get("matches") or []))
        elif op == "editor":
            self.right.set_editor(data)
        elif op == "changes":
            self.right.set_changes(list(data.get("items") or []))
        elif op == "activity":
            self.right.append_activity(str(data.get("text") or ""), bool(data.get("error")))
        elif op == "terminal":
            self.right.append_terminal(data)
        elif op == "skills":
            self._set_skills(data)
        elif op == "busy":
            busy = bool(data.get("busy"))
            self._set_send_mode(busy)
            self.model_combo.setEnabled(not busy)
        elif op == "exit":
            self.event.emit("exit", None)
        elif op == "clear":
            self.transcript.clear()
        else:
            super().apply_op(op, payload)
