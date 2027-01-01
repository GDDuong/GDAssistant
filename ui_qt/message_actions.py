"""Chat transcript buttons anchored to the spacer after each message."""
import re

from PySide6.QtCore import QPoint, QTimer, Qt
from PySide6.QtGui import QTextBlockFormat, QTextCursor
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMenu, QPushButton, QWidget

from gd_core.translations import get_text


def code_blocks(text):
    """Keep original code whitespace and ignore shorter fences inside a block."""
    fence = None
    for line in text.splitlines(keepends=True):
        if fence is None:
            match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)", line)
            if match:
                fence = match[1]
                language = match[2].strip().split()
                code = []
        elif re.fullmatch(r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*", line):
            yield language[0] if language else "", "".join(code).removesuffix("\n")
            fence = None
        else:
            code.append(line)


class MessageActions:
    def __init__(self, chat):
        self.chat = chat
        self.view = chat.transcript
        self.rows = []
        self.refresh = QTimer(self.view)
        self.refresh.setSingleShot(True)
        self.refresh.timeout.connect(self.position)
        self.view.document().documentLayout().documentSizeChanged.connect(self.schedule)
        self.view.verticalScrollBar().valueChanged.connect(self.schedule)

    def schedule(self, *_):
        if not self.refresh.isActive():
            self.refresh.start(0)

    def clear(self):
        for block, row, right in self.rows:
            row.hide()
            row.deleteLater()
        self.rows.clear()

    def position(self):
        viewport = self.view.viewport()
        for block, row, right in self.rows:
            if not block.isValid():
                row.hide()
                continue
            y = self.view.cursorRect(QTextCursor(block)).top()
            x = max(0, viewport.width() - row.width() - 4) if right else 0
            row.move(x, y)
            row.setVisible(-row.height() < y < viewport.height())

    def add(self, text, user=False):
        if user or not text:
            return
        row = QWidget(self.view.viewport())
        row.hide()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        def button(key, callback):
            btn = QPushButton(get_text(key, self.chat._lang))
            btn.setObjectName("messageAction")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda: callback(btn))
            layout.addWidget(btn)
            return btn

        def copy(btn, value):
            QApplication.clipboard().setText(value)
            if not btn.property("original"):
                btn.setProperty("original", btn.text())
            btn.setText(get_text("copied", self.chat._lang))
            QTimer.singleShot(1100, btn, lambda: btn.setText(btn.property("original")))

        def choose_code(btn):
            if len(blocks) == 1:
                copy(btn, blocks[0][1])
                return
            menu = QMenu(btn)
            menu.aboutToHide.connect(menu.deleteLater)
            for index, (language, content) in enumerate(blocks, 1):
                title = f"{index}. {language}  {content.strip().split(chr(10))[0][:32]}"
                menu.addAction(title).triggered.connect(lambda checked, value=content: copy(btn, value))
            menu.popup(btn.mapToGlobal(QPoint(0, btn.height())))

        button("copy_reply", lambda btn: copy(btn, text))
        blocks = list(code_blocks(text))
        if blocks:
            button("copy_code", choose_code)
        row.adjustSize()
        block = self.view.document().lastBlock().previous()
        fmt = QTextBlockFormat()
        fmt.setLineHeight(row.height() + 8, QTextBlockFormat.FixedHeight.value)
        QTextCursor(block).setBlockFormat(fmt)
        self.rows.append((block, row, user))
        self.schedule()
