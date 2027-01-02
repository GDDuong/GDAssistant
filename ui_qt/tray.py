"""Desktop tray, owned by the same Qt event loop as Chat."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from gd_core.translations import get_text


class AssistantTray(QSystemTrayIcon):
    def __init__(self, title, lang, restore, quit_app):
        image = QPixmap(64, 64)
        image.fill(Qt.transparent)
        with QPainter(image) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#0078d4"))
            painter.drawRoundedRect(1, 1, 62, 62, 14, 14)
            painter.setPen(Qt.white)
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(32)
            painter.setFont(font)
            painter.drawText(image.rect(), Qt.AlignCenter, "GD")
        super().__init__(QIcon(image))
        self.setToolTip(title)
        self.menu = QMenu()
        self.open_action = self.menu.addAction(get_text("tray_open", lang), restore)
        self.menu.setDefaultAction(self.open_action)
        self.menu.addSeparator()
        self.quit_action = self.menu.addAction(get_text("menu_exit", lang))
        self.quit_action.triggered.connect(self.hide)
        self.quit_action.triggered.connect(quit_app)
        self.setContextMenu(self.menu)
        self.activated.connect(self._activate)

    def _activate(self, reason):
        if reason in (self.ActivationReason.Trigger, self.ActivationReason.DoubleClick):
            self.open_action.trigger()
