from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QPainter, QColor, QFont
from PySide6.QtWidgets import QWidget


class LevelMeterWidget(QWidget):
    """Classic vertical studio dB peak/RMS level meter (Midnight Indigo + Violet)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(38)
        self.setMinimumHeight(180)
        self._peak_db = -60.0
        self._rms_db = -60.0

    def set_levels(self, peak_db: float, rms_db: float):
        self._peak_db = max(-60.0, min(0.0, peak_db))
        self._rms_db = max(-60.0, min(0.0, rms_db))
        self.update()

    def _db_to_ratio(self, db: float) -> float:
        return max(0.0, min(1.0, (db + 60.0) / 60.0))

    def paintEvent(self, event):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#110F1A"))

        bar_x = 6
        bar_w = 14
        bar_top = 8
        bar_h = h - 24

        p.fillRect(bar_x, bar_top, bar_w, bar_h, QColor("#1B1729"))

        rms_r = self._db_to_ratio(self._rms_db)
        rms_px = int(rms_r * bar_h)
        if rms_px > 0:
            y = bar_top + bar_h - rms_px
            color = QColor("#8B5CF6")
            if self._rms_db > -6.0:
                color = QColor("#F59E0B")
            if self._rms_db > -1.5:
                color = QColor("#EF4444")
            p.fillRect(bar_x + 2, y, bar_w - 4, rms_px, color)

        pk_r = self._db_to_ratio(self._peak_db)
        if pk_r > 0.01:
            py = int(bar_top + bar_h - pk_r * bar_h)
            pk_col = QColor("#EF4444") if self._peak_db > -1.0 else QColor("#F59E0B")
            p.fillRect(bar_x, py, bar_w, 2, pk_col)

        p.setFont(QFont("Segoe UI", 7))
        p.setPen(QColor("#7E7499"))
        for db in (0, -6, -14, -24, -40):
            r = self._db_to_ratio(db)
            ty = int(bar_top + bar_h - r * bar_h)
            p.drawText(bar_x + bar_w + 2, ty + 3, f"{db}")

        p.setPen(QColor("#C4B5FD"))
        p.drawText(QRectF(0, h - 15, w, 14), Qt.AlignCenter, f"{self._peak_db:.0f}")
