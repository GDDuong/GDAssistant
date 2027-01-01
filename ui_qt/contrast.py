"""Choose the more readable foreground for a user-selected solid fill."""
from PySide6.QtGui import QColor


def text_on(fill: str | QColor) -> str:
    """Compare black and white using linear sRGB relative luminance."""
    def linear(value: float) -> float:
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    r, g, b, _ = QColor(fill).getRgbF()
    luminance = 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)
    return "#000000" if (luminance + 0.05) ** 2 > 0.0525 else "#ffffff"
