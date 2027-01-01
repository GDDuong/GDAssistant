"""Qt-native skills manager and skill creator."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ui_qt.contrast import text_on

from gd_core.skills import Skill, SkillManager
from gd_core.translations import get_text


def build_stylesheet(colors: dict[str, str]) -> str:
    return f"""
    #skillsRoot {{ background: {colors["background"]}; }}
    QLabel, QTreeWidget {{ color: {colors["foreground"]}; }}
    QLabel#hint {{ color: {colors["muted"]}; }}
    QLabel#error {{ color: {colors["error"]}; }}
    QTreeWidget {{
        background: {colors["input"]};
        border: 1px solid {colors["border"]};
        border-radius: 8px;
        selection-background-color: {colors["button_active"]};
    }}
    QTreeWidget::item {{ padding: 6px 4px; }}
    QLineEdit, QPlainTextEdit {{
        background: {colors["input"]};
        color: {colors["foreground"]};
        border: 1px solid {colors["border"]};
        border-radius: 8px;
        padding: 6px 8px;
        selection-background-color: {colors["accent"]};
        selection-color: {text_on(colors["accent"])};
    }}
    QLineEdit:focus, QPlainTextEdit:focus {{ border: 1px solid {colors["accent"]}; }}
    QPushButton {{
        background: {colors["button"]};
        color: {colors["foreground"]};
        border: none;
        border-radius: 8px;
        padding: 8px 18px;
    }}
    QPushButton:hover {{ background: {colors["button_active"]}; }}
    QPushButton#accent {{ background: {colors["accent"]}; color: {text_on(colors["accent"])}; font-weight: 600; }}
    QPushButton#accent:hover {{ background: {colors["accent_active"]}; color: {text_on(colors["accent_active"])}; }}
    """


class SkillCreateDialog(QDialog):
    """Modal form for creating a portable SKILL.md package."""

    def __init__(self, lang: str, colors: dict[str, str],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("skillsRoot")
        self._lang = lang
        self.setWindowTitle(get_text("skills_create", lang))
        self.setModal(True)
        self.resize(560, 430)
        self.setMinimumSize(460, 360)
        self.setStyleSheet(build_stylesheet(colors))
        self.skill: Skill | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 14)
        layout.setSpacing(8)

        name_label = QLabel(get_text("skills_name", lang))
        self.name_edit = QLineEdit()
        name_label.setBuddy(self.name_edit)
        layout.addWidget(name_label)
        layout.addWidget(self.name_edit)

        description_label = QLabel(get_text("skills_description", lang))
        self.description_edit = QLineEdit()
        description_label.setBuddy(self.description_edit)
        layout.addWidget(description_label)
        layout.addWidget(self.description_edit)

        instructions_label = QLabel(get_text("skills_instructions", lang))
        self.instructions_edit = QPlainTextEdit()
        self.instructions_edit.setTabChangesFocus(True)
        instructions_label.setBuddy(self.instructions_edit)
        layout.addWidget(instructions_label)
        layout.addWidget(self.instructions_edit, 1)

        self.error_label = QLabel()
        self.error_label.setObjectName("error")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel_button = QPushButton(get_text("skills_cancel", lang))
        cancel_button.clicked.connect(self.reject)
        self.save_button = QPushButton(get_text("skills_save", lang))
        self.save_button.setObjectName("accent")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._save)
        buttons.addWidget(cancel_button)
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)

        self.name_edit.setFocus()
        self.save_button.setAutoDefault(False)

    def _save(self) -> None:
        name = self.name_edit.text().strip()
        instructions = self.instructions_edit.toPlainText().strip()
        if not name or not instructions:
            self.error_label.setText(
                "Tên và hướng dẫn không được để trống."
                if self._lang == "vi"
                else "Name and instructions are required."
            )
            self.error_label.show()
            (self.name_edit if not name else self.instructions_edit).setFocus()
            return
        try:
            self.skill = SkillManager().create(
                name, self.description_edit.text().strip(), instructions
            )
        except (OSError, ValueError) as error:
            self.error_label.setText(str(error))
            self.error_label.show()
            self.name_edit.setFocus()
            return
        self.accept()


class SkillsWindow(QDialog):
    """Choose which discovered skills the assistant may use when named."""

    skills_changed = Signal(list)

    def __init__(self, skills: list[dict], active_ids: list[str], lang: str,
                 colors: dict[str, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("skillsRoot")
        self._lang = lang
        self._colors = dict(colors)
        self._skills = [dict(skill) for skill in skills]
        self._active_ids = list(active_ids)
        self.setWindowTitle(get_text("skills_title", lang))
        self.resize(720, 520)
        self.setMinimumSize(560, 400)
        self.setStyleSheet(build_stylesheet(colors))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 14)
        layout.setSpacing(10)

        toolbar = QHBoxLayout()
        self.create_button = QPushButton(get_text("skills_create", lang))
        self.create_button.setObjectName("accent")
        self.create_button.clicked.connect(self._create_skill)
        toolbar.addWidget(self.create_button)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([
            get_text("skills_active", lang),
            get_text("skills_name", lang),
            get_text("skills_description", lang),
        ])
        self.tree.setAlternatingRowColors(False)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tree.setWordWrap(True)
        self.tree.setColumnWidth(0, 90)
        self.tree.setColumnWidth(1, 170)
        self.tree.setColumnWidth(2, 390)
        self.tree.header().setStretchLastSection(True)
        layout.addWidget(self.tree, 1)

        self.empty_label = QLabel(get_text("skills_empty", lang))
        self.empty_label.setObjectName("hint")
        self.empty_label.setWordWrap(True)
        layout.addWidget(self.empty_label)

        hint = QLabel(get_text("skills_hint", lang))
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_button = QPushButton(get_text("skills_cancel", lang))
        cancel_button.clicked.connect(self.reject)
        self.save_button = QPushButton(get_text("btn_save", lang))
        self.save_button.setObjectName("accent")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._save)
        footer.addWidget(cancel_button)
        footer.addWidget(self.save_button)
        layout.addLayout(footer)

        self._refresh(self._skills)
        self.tree.setFocus()
        self.save_button.setAutoDefault(False)

    def _refresh(self, skills: list | None = None) -> None:
        if skills is None:
            skills = [
                {"id": skill.id, "name": skill.name,
                 "description": skill.description, "path": skill.path}
                for skill in SkillManager().discover()
            ]
        self._skills = [dict(skill) for skill in skills]
        self.tree.clear()
        for skill in self._skills:
            skill_id = str(skill.get("id", ""))
            item = QTreeWidgetItem([
                "",
                str(skill.get("name") or ""),
                str(skill.get("description") or ""),
            ])
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(
                0, Qt.Checked if skill_id in self._active_ids else Qt.Unchecked
            )
            item.setData(0, Qt.UserRole, skill_id)
            if skill.get("path"):
                item.setToolTip(0, str(skill["path"]))
            self.tree.addTopLevelItem(item)
        self.empty_label.setVisible(not self._skills)

    def _create_skill(self) -> None:
        dialog = SkillCreateDialog(self._lang, self._colors, self)
        if dialog.exec() == QDialog.Accepted and dialog.skill is not None:
            skill_id = str(dialog.skill.id)
            if skill_id not in self._active_ids:
                self._active_ids.append(skill_id)
            self._refresh()

    def _save(self) -> None:
        active_ids = []
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            if item.checkState(0) == Qt.Checked:
                active_ids.append(str(item.data(0, Qt.UserRole)))
        self._active_ids = active_ids
        self.skills_changed.emit(list(active_ids))
        self.accept()
