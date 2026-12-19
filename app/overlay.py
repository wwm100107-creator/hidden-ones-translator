from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QScreen
from PySide6.QtWidgets import QApplication, QWidget

from app.config import AppConfig
from app.ocr_engine import OcrBlock
from app.puzzle_solver import COLOR_VI_NAMES, SolvedPuzzle
from app.win32_utils import make_window_click_through, set_exclude_from_capture


class OverlayWindow(QWidget):
    """Full-screen transparent click-through overlay rendering in-place Vietnamese pills or subtitle dock."""

    def __init__(self, config: AppConfig) -> None:
        super().__init__(None)
        self.config = config
        self._blocks: list[OcrBlock] = []
        self._puzzle: SolvedPuzzle | None = None
        self._monitor_rect: dict[str, int] = {"left": 0, "top": 0, "width": 1920, "height": 1080}
        self._target_screen: QScreen | None = None
        self._overlay_visible: bool = True
        self._live_mode: bool = False
        self._toast_text: str = ""
        self._capture_excluded: bool = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._clear_toast)

        self.sync_to_monitor(self._monitor_rect)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        hwnd = int(self.winId())
        make_window_click_through(hwnd)
        self._capture_excluded = set_exclude_from_capture(
            hwnd, exclude=self.config.exclude_overlay_from_capture
        )

    @property
    def is_capture_excluded(self) -> bool:
        return self._capture_excluded

    def apply_capture_exclusion(self) -> bool:
        hwnd = int(self.winId())
        self._capture_excluded = set_exclude_from_capture(
            hwnd, exclude=self.config.exclude_overlay_from_capture
        )
        return self._capture_excluded

    def sync_to_monitor(self, mon_rect: dict[str, int]) -> None:
        """Align overlay geometry cleanly with the chosen physical monitor across DPI scales."""
        self._monitor_rect = dict(mon_rect)
        screens = QApplication.screens()
        chosen: QScreen | None = QApplication.primaryScreen()

        # Match QScreen whose physical origin matches mss monitor rect
        for scr in screens:
            dpr = scr.devicePixelRatio()
            g = scr.geometry()
            px = round(g.x() * dpr)
            py = round(g.y() * dpr)
            if abs(px - mon_rect["left"]) <= 8 and abs(py - mon_rect["top"]) <= 8:
                chosen = scr
                break

        self._target_screen = chosen
        if chosen is not None:
            self.setGeometry(chosen.geometry())
        else:
            self.setGeometry(0, 0, mon_rect["width"], mon_rect["height"])
        self.update()

    def set_blocks(self, blocks: list[OcrBlock]) -> None:
        self._puzzle = None
        self._blocks = blocks
        self.update()

    def set_puzzle(self, puzzle: SolvedPuzzle | None) -> None:
        self._blocks = []
        self._puzzle = puzzle
        self.update()

    def clear_blocks(self) -> None:
        self._blocks = []
        self._puzzle = None
        self.update()

    def set_overlay_visible(self, visible: bool) -> None:
        self._overlay_visible = visible
        self.update()

    def set_live_mode(self, active: bool) -> None:
        self._live_mode = active
        self.update()

    def show_toast(self, text: str, duration_ms: int = 1600) -> None:
        self._toast_text = text
        self._toast_timer.start(duration_ms)
        self.update()

    def _clear_toast(self) -> None:
        self._toast_text = ""
        self.update()

    def _dpr(self) -> float:
        if self._target_screen is not None:
            return max(0.5, float(self._target_screen.devicePixelRatio()))
        return max(0.5, float(self.devicePixelRatioF()))

    def _phys_to_local_rect(self, x1: int, y1: int, x2: int, y2: int) -> QRect:
        dpr = self._dpr()
        lx = int(round((x1 - self._monitor_rect["left"]) / dpr))
        ly = int(round((y1 - self._monitor_rect["top"]) / dpr))
        lw = max(16, int(round((x2 - x1) / dpr)))
        lh = max(14, int(round((y2 - y1) / dpr)))
        return QRect(lx, ly, lw, lh)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        if self._overlay_visible:
            if self._puzzle is not None:
                self._paint_puzzle_solution(painter)
            else:
                if self._live_mode and self.config.region:
                    self._paint_region_frame(painter)

                if self._blocks:
                    if self.config.subtitle_dock_mode:
                        self._paint_subtitle_dock(painter)
                    else:
                        self._paint_in_place_blocks(painter)

        if self._toast_text:
            self._paint_toast(painter)

        painter.end()

    def _phys_to_local_pt(self, x: float, y: float) -> QPointF:
        dpr = self._dpr()
        return QPointF(
            (x - self._monitor_rect["left"]) / dpr,
            (y - self._monitor_rect["top"]) / dpr,
        )

    def _paint_puzzle_solution(self, painter: QPainter) -> None:
        puzzle = self._puzzle
        if puzzle is None:
            return

        # Draw each solved color path with dark halo + bright glowing core
        for cname, xy_list in puzzle.paths_xy.items():
            if len(xy_list) < 2:
                continue
            r, g, b = puzzle.color_rgb.get(cname, (56, 224, 232))
            pts = [self._phys_to_local_pt(x, y) for x, y in xy_list]

            path = QPainterPath(pts[0])
            for pt in pts[1:]:
                path.lineTo(pt)

            # Dark contrast outline
            halo_pen = QPen(QColor(8, 12, 22, 185), 14.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(halo_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)

            # Soft glow
            glow_pen = QPen(QColor(r, g, b, 95), 11.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(glow_pen)
            painter.drawPath(path)

            # Main crisp line
            line_pen = QPen(QColor(r, g, b, 240), 6.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(line_pen)
            painter.drawPath(path)

            # Subtle dots at each visited node + emphasized rings at start/end
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(r, g, b, 245))
            for pt in pts[1:-1]:
                painter.drawEllipse(pt, 4.2, 4.2)

            end_pen = QPen(QColor(r, g, b, 255), 3.0)
            painter.setPen(end_pen)
            painter.setBrush(QColor(255, 255, 255, 235))
            for pt in (pts[0], pts[-1]):
                painter.drawEllipse(pt, 7.5, 7.5)

        # Gold ring highlight around special Bagua/Prism nodes
        if puzzle.special_xy:
            gold_pen = QPen(QColor(250, 204, 21, 245), 3.0)
            painter.setPen(gold_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for sx, sy in puzzle.special_xy:
                painter.drawEllipse(self._phys_to_local_pt(sx, sy), 21.0, 21.0)

        # Compact bottom-right legend card
        legend_lines = [
            f"★ {puzzle.summary}",
            "Kéo chuột nối theo các đường sáng • Nhấn F7 để ẩn",
        ]
        # List detected colors and lengths concisely
        parts = []
        for cname, rc_list in puzzle.paths_rc.items():
            base = cname.split("_")[0]
            vi_name = COLOR_VI_NAMES.get(base, base)
            parts.append(f"{vi_name} ({len(rc_list)})")
        if parts:
            legend_lines.append("Các đường: " + " • ".join(parts))

        font_title = QFont(self.config.font_family, 10, QFont.Weight.Bold)
        font_sub = QFont(self.config.font_family, 9)
        card_w = 430
        card_h = 84
        cx = max(12, self.width() - card_w - 22)
        cy = max(12, self.height() - card_h - 24)
        card_rect = QRect(cx, cy, card_w, card_h)

        cpath = QPainterPath()
        cpath.addRoundedRect(QRectF(card_rect), 10.0, 10.0)
        painter.fillPath(cpath, QColor(10, 15, 26, 232))
        painter.setPen(QPen(QColor(250, 204, 21, 195), 1.3))
        painter.drawPath(cpath)

        painter.setFont(font_title)
        painter.setPen(QColor(250, 204, 21, 255))
        painter.drawText(QRect(cx + 14, cy + 10, card_w - 28, 22), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), legend_lines[0])

        painter.setFont(font_sub)
        painter.setPen(QColor(226, 232, 240, 240))
        painter.drawText(QRect(cx + 14, cy + 34, card_w - 28, 20), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), legend_lines[1])
        if len(legend_lines) > 2:
            painter.setPen(QColor(148, 163, 184, 235))
            painter.drawText(QRect(cx + 14, cy + 55, card_w - 28, 20), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), legend_lines[2])

    def _paint_region_frame(self, painter: QPainter) -> None:
        assert self.config.region is not None
        rx, ry, rw, rh = self.config.region
        rect = self._phys_to_local_rect(
            self._monitor_rect["left"] + rx,
            self._monitor_rect["top"] + ry,
            self._monitor_rect["left"] + rx + rw,
            self._monitor_rect["top"] + ry + rh,
        )
        pen = QPen(QColor(56, 189, 248, 130), 1.5, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 8, 8)

    def _fit_font_and_rect(
        self,
        text: str,
        orig_rect: QRect,
        line_count: int,
    ) -> tuple[QFont, QRect]:
        """Compute clean font size & mildly expanded pill rect so Vietnamese text never clips."""
        win_w = self.width()
        win_h = self.height()
        pad_x = 8
        pad_y = 4

        est_line_h = orig_rect.height() / max(1, line_count)
        start_pt = int(round(est_line_h * 0.62))
        start_pt = max(self.config.min_font_size, min(self.config.max_font_size, start_pt))

        # Allow Vietnamese text slightly more horizontal room when needed (Chinese is denser)
        max_w = min(win_w - 16, max(orig_rect.width() + 72, int(orig_rect.width() * 1.52)))
        if line_count == 1 and len(text) <= 22:
            max_w = min(win_w - 16, max(max_w, 270))

        chosen_font = QFont(self.config.font_family, start_pt)
        chosen_font.setWeight(QFont.Weight.DemiBold)
        chosen_text_rect = QRect(0, 0, orig_rect.width(), orig_rect.height())

        for pt in range(start_pt, self.config.min_font_size - 1, -1):
            font = QFont(self.config.font_family, pt)
            font.setWeight(QFont.Weight.DemiBold)
            fm = QFontMetrics(font)
            flags = int(Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap)
            bounds = fm.boundingRect(QRect(0, 0, max_w - pad_x * 2, 1000), flags, text)
            chosen_font = font
            chosen_text_rect = bounds
            # Stop shrinking once it comfortably fits height budget
            if bounds.height() <= max(orig_rect.height() + 14, int(orig_rect.height() * 1.38)):
                break

        pill_w = max(orig_rect.width() + 8, chosen_text_rect.width() + pad_x * 2)
        pill_h = max(orig_rect.height() + 6, chosen_text_rect.height() + pad_y * 2)

        # Anchor cleanly to original left edge so stacked menus and titles stay aligned
        px = orig_rect.left() - 4
        py = orig_rect.top() - 3
        # Clamp strictly inside screen bounds
        px = max(6, min(px, win_w - pill_w - 6))
        py = max(6, min(py, win_h - pill_h - 6))
        return chosen_font, QRect(px, py, pill_w, pill_h)

    def _paint_in_place_blocks(self, painter: QPainter) -> None:
        alpha = max(80, min(255, int(self.config.overlay_opacity)))

        for blk in self._blocks:
            text = blk.translated or blk.text
            if not text:
                continue
            orig_rect = self._phys_to_local_rect(blk.x1, blk.y1, blk.x2, blk.y2)
            font, pill_rect = self._fit_font_and_rect(text, orig_rect, blk.line_count)

            # Adaptive pill theme matching game background behind the text
            r, g, b = blk.bg_rgb
            if blk.is_light_bg:
                bg_color = QColor(
                    min(255, int(r * 0.35 + 245 * 0.65)),
                    min(255, int(g * 0.35 + 242 * 0.65)),
                    min(255, int(b * 0.35 + 234 * 0.65)),
                    alpha,
                )
                border_color = QColor(40, 48, 65, 95)
                text_color = QColor(18, 22, 32, 250)
            else:
                bg_color = QColor(
                    int(r * 0.25 + 12 * 0.75),
                    int(g * 0.25 + 15 * 0.75),
                    int(b * 0.25 + 24 * 0.75),
                    alpha,
                )
                border_color = QColor(125, 211, 252, 75)
                text_color = QColor(248, 250, 252, 255)

            path = QPainterPath()
            path.addRoundedRect(QRectF(pill_rect), 6.0, 6.0)
            painter.fillPath(path, bg_color)
            painter.setPen(QPen(border_color, 1.0))
            painter.drawPath(path)

            painter.setFont(font)
            painter.setPen(text_color)
            inner = pill_rect.adjusted(8, 3, -8, -3)
            align = (
                Qt.AlignmentFlag.AlignCenter
                if blk.line_count == 1 and len(text) <= 24
                else (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            )
            painter.drawText(inner, int(align | Qt.TextFlag.TextWordWrap), text)

    def _paint_subtitle_dock(self, painter: QPainter) -> None:
        vi_lines = [b.translated or b.text for b in self._blocks if (b.translated or b.text)]
        if not vi_lines:
            return
        vi_text = "\n".join(vi_lines)
        zh_text = " ".join(b.text for b in self._blocks if b.text)

        bar_w = min(int(self.width() * 0.78), 1160)
        pad_x, pad_y = 22, 14

        vi_font = QFont(self.config.font_family, max(14, self.config.max_font_size - 2))
        vi_font.setWeight(QFont.Weight.DemiBold)
        fm_vi = QFontMetrics(vi_font)
        vi_rect = fm_vi.boundingRect(
            QRect(0, 0, bar_w - pad_x * 2, 420),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap),
            vi_text,
        )

        zh_h = 0
        zh_font = QFont(self.config.font_family, max(10, self.config.min_font_size + 1))
        if self.config.show_original_on_subtitle and zh_text:
            fm_zh = QFontMetrics(zh_font)
            zh_rect = fm_zh.boundingRect(
                QRect(0, 0, bar_w - pad_x * 2, 160),
                int(Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap),
                zh_text,
            )
            zh_h = zh_rect.height() + 6

        bar_h = vi_rect.height() + zh_h + pad_y * 2
        bx = (self.width() - bar_w) // 2
        by = self.height() - bar_h - 42
        dock_rect = QRect(bx, by, bar_w, bar_h)

        alpha = max(140, min(250, int(self.config.overlay_opacity)))
        path = QPainterPath()
        path.addRoundedRect(QRectF(dock_rect), 12.0, 12.0)
        painter.fillPath(path, QColor(10, 13, 21, alpha))
        painter.setPen(QPen(QColor(56, 189, 248, 120), 1.2))
        painter.drawPath(path)

        cur_y = by + pad_y
        if zh_h > 0:
            painter.setFont(zh_font)
            painter.setPen(QColor(156, 163, 175, 220))
            painter.drawText(
                QRect(bx + pad_x, cur_y, bar_w - pad_x * 2, zh_h),
                int(Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap),
                zh_text,
            )
            cur_y += zh_h

        painter.setFont(vi_font)
        painter.setPen(QColor(250, 252, 255, 255))
        painter.drawText(
            QRect(bx + pad_x, cur_y, bar_w - pad_x * 2, vi_rect.height() + 4),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap),
            vi_text,
        )

    def _paint_toast(self, painter: QPainter) -> None:
        font = QFont(self.config.font_family, 10)
        font.setWeight(QFont.Weight.DemiBold)
        fm = QFontMetrics(font)
        tw = fm.horizontalAdvance(self._toast_text) + 28
        th = fm.height() + 14
        tx = (self.width() - tw) // 2
        ty = 68
        rect = QRect(tx, ty, tw, th)

        path = QPainterPath()
        path.addRoundedRect(QRectF(rect), th / 2.0, th / 2.0)
        painter.fillPath(path, QColor(15, 23, 42, 225))
        painter.setPen(QPen(QColor(56, 189, 248, 160), 1.0))
        painter.drawPath(path)

        painter.setFont(font)
        painter.setPen(QColor(224, 242, 254, 255))
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), self._toast_text)
