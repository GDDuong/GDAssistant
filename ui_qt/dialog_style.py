"""Shared styles for setup, preferences and Chat consent."""
from ui_qt.contrast import text_on


def build_stylesheet(palette: dict[str, str]) -> str:
    """One stylesheet generated from the app palette (no per-widget colors).

    Qt stylesheet "color" does not inherit into child widgets the way CSS
    does, so every text-bearing class gets an explicit rule — and the
    window background stays on the id selector: a window-wide QWidget
    background would paint over the rail's panel color.
    """
    return f"""
    #settingsRoot, #wizardRoot, #chatPermission {{
        background: {palette["background"]};
    }}
    QLabel, QCheckBox, QRadioButton, QListWidget, QListWidget::item {{
        color: {palette["foreground"]};
    }}
    QLabel#heading {{ font-size: 14pt; font-weight: 700; }}
    QLabel#sub {{ color: {palette["muted"]}; }}
    QPushButton#choice {{ padding: 10px 18px; }}
    QLabel#railTitle {{ font-size: 15pt; font-weight: 700; }}
    QLabel#sectionLabel {{ font-weight: 600; }}
    QLabel#hint {{ color: {palette["muted"]}; font-style: italic; }}
    QLabel#error {{ color: {palette["error"]}; }}
    QFrame#rail {{ background: {palette["panel"]}; border-radius: 12px; }}
    QListWidget {{ background: transparent; border: none; outline: none; }}
    QListWidget::item {{ padding: 8px 12px; border-radius: 8px; }}
    QListWidget::item:hover {{ background: {palette["button"]}; }}
    QListWidget::item:selected {{ background: {palette["accent"]}; color: {text_on(palette["accent"])}; }}
    QLineEdit, QPlainTextEdit, QComboBox, QSpinBox {{
        background: {palette["input"]};
        color: {palette["foreground"]};
        border: 1px solid {palette["border"]};
        border-radius: 8px;
        padding: 6px 8px;
        selection-background-color: {palette["accent"]};
        selection-color: {text_on(palette["accent"])};
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {palette["accent"]}; }}
    QLineEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ color: {palette["muted"]}; }}
    QScrollArea {{ background: transparent; border: none; }}
    QComboBox::drop-down {{ border: none; width: 22px; }}
    QComboBox QLineEdit {{ background: transparent; border: none; padding: 0; }}
    QComboBox QAbstractItemView {{
        background: {palette["input"]};
        color: {palette["foreground"]};
        border: 1px solid {palette["border"]};
        selection-background-color: {palette["accent"]};
        selection-color: {text_on(palette["accent"])};
        outline: none;
    }}
    QCheckBox, QRadioButton {{ spacing: 8px; }}
    QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {palette["border"]}; border-radius: 4px; background: {palette["input"]}; }}
    QCheckBox::indicator:checked {{ background: {palette["accent"]}; border-color: {palette["accent"]}; }}
    QRadioButton::indicator {{ width: 14px; height: 14px; border: 2px solid {palette["border"]}; border-radius: 9px; background: {palette["input"]}; }}
    QRadioButton::indicator:checked {{ background: white; border-color: {palette["accent"]}; }}
    QPushButton {{
        background: {palette["button"]};
        color: {palette["foreground"]};
        border: none;
        border-radius: 8px;
        padding: 8px 18px;
    }}
    QPushButton:focus, QListWidget:focus, QCheckBox:focus, QRadioButton:focus {{
        border: 2px solid {palette["accent"]};
    }}
    QPushButton#accent:focus {{ border: 2px solid {text_on(palette["accent"])}; }}
    QPushButton:hover {{ background: {palette["button_active"]}; }}
    QPushButton#accent {{ background: {palette["accent"]}; color: {text_on(palette["accent"])}; font-weight: 600; }}
    QPushButton#accent:hover {{ background: {palette["accent_active"]}; color: {text_on(palette["accent_active"])}; }}
    """
