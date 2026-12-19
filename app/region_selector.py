from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QScreen
from PySide6.QtWidgets import QApplication, QWidget


class RegionSelector(QWidget):
    """Interactive crosshair overlay allowing the user to drag-select a game subtitle/UI zone."""

    region_selected = Signal(object)  # Emits [x, y, w, h] in physical pixels relative to monitor, or None for full screen
    cancelled = Signal()

    def __init__(self, mon_rect: dict[str, int]) -> None:
        super().__init__(None)
        self._mon_rect = dict(mon_rect)
        self._start: QPoint | None = None
        self._current: QPoint | None = None
        self._screen: QScreen | None = QApplication.primaryScreen()

        for scr in QApplication.screens():
            dpr = scr.devicePixelRatio()
            g = scr.geometry()
            if abs(round(g.x() * dpr) - mon_rect["left"]) <= 8 and abs(round(g.y() * dpr) - mon_rect["top"]) <= 8:
                self._screen = scr
                break

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        if self._screen is not None:
            self.setGeometry(self._screen.geometry())
        else:
            self.setGeometry(0, 0, mon_rect["width"], mon_rect["height"])

    def _dpr(self) -> float:
        if self._screen is not None:
            return max(0.5, float(self._screen.devicePixelRatio()))
        return max(0.5, float(self.devicePixelRatioF()))

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            self.cancelled.emit()
        elif event.key() == Qt.Key.Key_Space:
            self.close()
            self.region_selected.emit(None)  # Reset to full screen

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = event.position().toPoint()
            self._current = self._start
            self.update()
        elif event.button() == Qt.MouseButton.RightButton:
            self.close()
            self.cancelled.emit()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._start is not None:
            self._current = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton and self._start is not None and self._current is not None:
            rect = QRect(self._start, self._current).normalized()
            self.close()
            if rect.width() >= 30 and rect.height() >= 20:
                dpr = self._dpr()
                phys = [
                    int(round(rect.x() * dpr)),
                    int(round(rect.y() * dpr)),
                    int(round(rect.width() * dpr)),
                    int(round(rect.height() * dpr)),
                ]
                self.region_selected.emit(phys)
            else:
                self.cancelled.emit()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(8, 12, 20, 128))

        # Banner hint at top
        hint = "Kéo chuột khoanh vùng cần dịch (vd: khung phụ đề / bảng chiêu thức)  •  SPACE: Toàn màn hình  •  ESC: Hủy"
        font = QFont("Segoe UI", 11)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        banner_w = min(self.width() - 40, 860)
        banner = QRect((self.width() - banner_w) // 2, 28, banner_w, 42)
        painter.setBrush(QColor(15, 23, 42, 235))
        painter.setPen(QPen(QColor(56, 189, 248, 190), 1.2))
        painter.drawRoundedRect(banner, 10, 10)
        painter.setPen(QColor(241, 245, 249))
        painter.drawText(banner, int(Qt.AlignmentFlag.AlignCenter), hint)

        if self._start is not None and self._current is not None:
            sel = QRect(self._start, self._current).normalized()
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            painter.fillRect(sel, Qt.GlobalColor.transparent)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

            painter.setPen(QPen(QColor(56, 189, 248, 255), 2.0))
            painter.setBrush(QColor(56, 189, 248, 22))
            painter.drawRect(sel)

            dpr = self._dpr()
            pw = int(round(sel.width() * dpr))
            ph = int(round(sel.height() * dpr))
            tag = f"{pw} × {ph} px"
            tag_rect = QRect(sel.left(), max(4, sel.top() - 28), 116, 24)
            painter.setBrush(QColor(15, 23, 42, 230))
            painter.setPen(QPen(QColor(56, 189, 248, 180), 1.0))
            painter.drawRoundedRect(tag_rect, 6, 6)
            painter.setPen(QColor(224, 242, 254))
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
            painter.drawText(tag_rect, int(Qt.AlignmentFlag.AlignCenter), tag)

        painter.end()
