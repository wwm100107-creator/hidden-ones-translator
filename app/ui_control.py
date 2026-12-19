from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.cache import TranslationCache
from app.config import AppConfig
from app.glossary import EXACT_UI_GLOSSARY, LORE_TERMS, GlossaryManager
from app.translator import HybridTranslator
from app.win32_utils import set_exclude_from_capture

DARK_DIALOG_QSS = """
QDialog, QWidget {
    background-color: #0d111a;
    color: #e2e8f0;
    font-family: "Segoe UI";
    font-size: 10pt;
}
QTabWidget::pane {
    border: 1px solid #1e293b;
    border-radius: 8px;
    background-color: #111827;
    padding: 8px;
}
QTabBar::tab {
    background: #0f172a;
    color: #94a3b8;
    padding: 8px 16px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background: #1e293b;
    color: #38bdf8;
    border-bottom: 2px solid #38bdf8;
}
QGroupBox {
    border: 1px solid #1e293b;
    border-radius: 8px;
    margin-top: 12px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
    color: #7dd3fc;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTableWidget {
    background-color: #0b0f19;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 5px 8px;
    color: #f8fafc;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #38bdf8;
}
QPushButton {
    background-color: #1e293b;
    color: #f1f5f9;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #334155;
    border-color: #38bdf8;
}
QPushButton#primaryBtn {
    background-color: #0284c7;
    border-color: #38bdf8;
    color: #ffffff;
}
QPushButton#primaryBtn:hover {
    background-color: #0369a1;
}
QHeaderView::section {
    background-color: #1e293b;
    color: #cbd5e1;
    padding: 6px;
    border: none;
    font-weight: 600;
}
"""


def make_app_icon() -> QIcon:
    """Create a crisp glowing cyan/gold badge icon for tray and taskbar."""
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setBrush(QColor(14, 23, 38))
    p.setPen(QColor(56, 189, 248))
    p.drawRoundedRect(3, 3, 58, 58, 14, 14)
    p.setPen(QColor(248, 250, 252))
    font = p.font()
    font.setFamily("Segoe UI")
    font.setPointSize(24)
    font.setBold(True)
    p.setFont(font)
    p.drawText(pm.rect(), int(Qt.AlignmentFlag.AlignCenter), "V")
    p.end()
    return QIcon(pm)


class FloatingHud(QWidget):
    """Compact LagoFast-style floating mini control bar that never blocks gameplay or OCR."""

    translate_once_clicked = Signal()
    toggle_live_clicked = Signal()
    solve_puzzle_clicked = Signal()
    select_region_clicked = Signal()
    reset_region_clicked = Signal()
    toggle_dock_clicked = Signal()
    toggle_visibility_clicked = Signal()
    open_settings_clicked = Signal()
    minimize_to_tray_clicked = Signal()
    position_changed = Signal(int, int)

    def __init__(self, config: AppConfig) -> None:
        super().__init__(None)
        self.config = config
        self._drag_offset: QPoint | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.pill = QWidget(self)
        self.pill.setObjectName("hudPill")
        layout = QHBoxLayout(self.pill)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)

        self.dot_label = QLabel("●")
        self.dot_label.setStyleSheet("color: #38bdf8; font-size: 11pt; background: transparent;")
        self.status_label = QLabel("Sẵn sàng")
        self.status_label.setStyleSheet(
            "color: #cbd5e1; font-size: 9pt; font-weight: 600; min-width: 68px; background: transparent;"
        )

        self.btn_once = QPushButton(f"Dịch [{config.hotkey_translate_once}]")
        self.btn_once.setObjectName("btnOnce")
        self.btn_once.setToolTip("Dịch 1 chạm ngay lập tức (nhấn lần nữa để cập nhật)")
        self.btn_once.clicked.connect(self.translate_once_clicked.emit)

        self.btn_live = QPushButton(f"Tự động [{config.hotkey_toggle_live}]")
        self.btn_live.setObjectName("btnLive")
        self.btn_live.setCheckable(True)
        self.btn_live.setToolTip("Bật/Tắt tự động quét & dịch khi chữ trên màn hình thay đổi")
        self.btn_live.clicked.connect(self.toggle_live_clicked.emit)

        self.btn_puzzle = QPushButton(f"Giải Mê [{config.hotkey_solve_puzzle}]")
        self.btn_puzzle.setObjectName("btnPuzzle")
        self.btn_puzzle.setToolTip("Tự động giải 3 sao màn Thuật Pháp (术法训练) và vẽ đường sáng đè trực tiếp lên bàn cờ")
        self.btn_puzzle.clicked.connect(self.solve_puzzle_clicked.emit)

        self.btn_region = QPushButton("Toàn màn")
        self.btn_region.setObjectName("btnSub")
        self.btn_region.setToolTip(
            f"Chuột trái: Khoanh vùng dịch ({config.hotkey_select_region})\nChuột phải: Quay về Toàn màn hình"
        )
        self.btn_region.clicked.connect(self.select_region_clicked.emit)
        self.btn_region.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.btn_region.customContextMenuRequested.connect(lambda _: self.reset_region_clicked.emit())

        self.btn_mode = QPushButton("Đè chữ")
        self.btn_mode.setObjectName("btnSub")
        self.btn_mode.setToolTip("Chuyển nhanh giữa Dịch đè tại chỗ (LagoFast) và Khung phụ đề cạnh dưới")
        self.btn_mode.clicked.connect(self.toggle_dock_clicked.emit)

        self.btn_vis = QPushButton("Hiện")
        self.btn_vis.setObjectName("btnIcon")
        self.btn_vis.setToolTip(f"Ẩn/Hiện lớp phủ tiếng Việt ({config.hotkey_toggle_visibility})")
        self.btn_vis.clicked.connect(self.toggle_visibility_clicked.emit)

        self.btn_cfg = QPushButton("⚙")
        self.btn_cfg.setObjectName("btnIcon")
        self.btn_cfg.setToolTip("Cài đặt AI, tốc độ OCR, phím tắt & Từ điển Dị Nhân Chi Hạ")
        self.btn_cfg.clicked.connect(self.open_settings_clicked.emit)

        self.btn_min = QPushButton("—")
        self.btn_min.setObjectName("btnIcon")
        self.btn_min.setToolTip("Thu gọn xuống khay hệ thống (phím tắt vẫn hoạt động)")
        self.btn_min.clicked.connect(self.minimize_to_tray_clicked.emit)

        for w in (
            self.dot_label,
            self.status_label,
            self.btn_once,
            self.btn_live,
            self.btn_puzzle,
            self.btn_region,
            self.btn_mode,
            self.btn_vis,
            self.btn_cfg,
            self.btn_min,
        ):
            layout.addWidget(w)

        outer.addWidget(self.pill)
        self._apply_style()
        self.refresh_labels()
        self.move(max(0, config.hud_x), max(0, config.hud_y))

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QWidget#hudPill {
                background-color: rgba(13, 18, 28, 232);
                border: 1px solid rgba(56, 189, 248, 110);
                border-radius: 12px;
            }
            QPushButton {
                font-family: "Segoe UI";
                font-size: 9pt;
                font-weight: 600;
                border-radius: 7px;
                padding: 5px 10px;
                color: #f1f5f9;
            }
            QPushButton#btnOnce {
                background-color: #0284c7;
                border: 1px solid #38bdf8;
            }
            QPushButton#btnOnce:hover {
                background-color: #0369a1;
            }
            QPushButton#btnLive {
                background-color: #1e293b;
                border: 1px solid #334155;
            }
            QPushButton#btnLive:hover {
                border-color: #22c55e;
            }
            QPushButton#btnLive:checked {
                background-color: #059669;
                border: 1px solid #34d399;
                color: #ffffff;
            }
            QPushButton#btnPuzzle {
                background-color: #6d28d9;
                border: 1px solid #a78bfa;
                color: #ffffff;
            }
            QPushButton#btnPuzzle:hover {
                background-color: #7c3aed;
                border-color: #facc15;
            }
            QPushButton#btnSub {
                background-color: #162033;
                border: 1px solid #334155;
                color: #cbd5e1;
            }
            QPushButton#btnSub:hover {
                background-color: #1e293b;
                border-color: #38bdf8;
                color: #ffffff;
            }
            QPushButton#btnIcon {
                background-color: #162033;
                border: 1px solid #334155;
                padding: 5px 8px;
                color: #cbd5e1;
            }
            QPushButton#btnIcon:hover {
                background-color: #1e293b;
                border-color: #38bdf8;
                color: #ffffff;
            }
            """
        )

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        set_exclude_from_capture(int(self.winId()), exclude=self.config.exclude_overlay_from_capture)

    def apply_capture_exclusion(self) -> None:
        set_exclude_from_capture(int(self.winId()), exclude=self.config.exclude_overlay_from_capture)

    def refresh_labels(self) -> None:
        self.btn_once.setText(f"Dịch [{self.config.hotkey_translate_once}]")
        self.btn_live.setText(f"Tự động [{self.config.hotkey_toggle_live}]")
        self.btn_puzzle.setText(f"Giải Mê [{self.config.hotkey_solve_puzzle}]")
        self.btn_region.setText("Vùng chọn" if self.config.region else "Toàn màn")
        self.btn_mode.setText("Phụ đề" if self.config.subtitle_dock_mode else "Đè chữ")
        self.adjustSize()

    def set_status(self, text: str, color: str = "#38bdf8") -> None:
        self.dot_label.setStyleSheet(f"color: {color}; font-size: 11pt; background: transparent;")
        self.status_label.setText(text)

    def set_live_checked(self, active: bool) -> None:
        self.btn_live.blockSignals(True)
        self.btn_live.setChecked(active)
        self.btn_live.blockSignals(False)

    def set_visibility_state(self, visible: bool) -> None:
        self.btn_vis.setText("Hiện" if visible else "Đang ẩn")

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_offset is not None:
            self._drag_offset = None
            self.position_changed.emit(self.x(), self.y())
            event.accept()


class SettingsDialog(QDialog):
    """Vietnamese settings & Hidden Ones glossary editor dialog."""

    def __init__(
        self,
        config: AppConfig,
        glossary: GlossaryManager,
        cache: TranslationCache,
        translator: HybridTranslator,
        monitor_count: int,
        ocr_backend_label: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.glossary = glossary
        self.cache = cache
        self.translator = translator
        self.setWindowTitle("Cài đặt — Dịch Màn Hình The Hidden Ones (异人之下)")
        self.setMinimumSize(640, 520)
        self.setStyleSheet(DARK_DIALOG_QSS)

        root = QVBoxLayout(self)
        tabs = QTabWidget(self)
        root.addWidget(tabs)

        tabs.addTab(self._build_provider_tab(), "Nguồn dịch & AI")
        tabs.addTab(self._build_display_tab(monitor_count, ocr_backend_label), "Hiển thị & OCR")
        tabs.addTab(self._build_hotkey_tab(), "Phím tắt")
        tabs.addTab(self._build_glossary_tab(), "Từ điển Dị Nhân")

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("Hủy")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("Lưu & Áp dụng")
        btn_save.setObjectName("primaryBtn")
        btn_save.clicked.connect(self._on_save)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        root.addLayout(btn_row)

    def _build_provider_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        grp = QGroupBox("Chọn bộ dịch")
        form = QFormLayout(grp)

        self.cmb_provider = QComboBox()
        self._provider_keys = ["google", "mymemory", "gemini", "openai", "ollama"]
        self.cmb_provider.addItems(
            [
                "Google Dịch (Miễn phí • Nhanh • Đề xuất sẵn dùng)",
                "MyMemory (Miễn phí • Dịch thiên Hán-Việt)",
                "Gemini AI (Dịch cốt truyện hay nhất • Cần API Key)",
                "OpenAI / DeepSeek / Tương thích OpenAI (Cần API Key)",
                "Ollama (AI chạy cục bộ offline trên máy)",
            ]
        )
        cur_idx = self._provider_keys.index(self.config.provider) if self.config.provider in self._provider_keys else 0
        self.cmb_provider.setCurrentIndex(cur_idx)
        form.addRow("Nguồn dịch:", self.cmb_provider)

        self.chk_glossary = QCheckBox("Bật từ điển chuẩn Dị Nhân Chi Hạ (tên nhân vật, Bát Kỳ Kỹ, chiêu thức)")
        self.chk_glossary.setChecked(self.config.use_glossary)
        form.addRow("", self.chk_glossary)
        lay.addWidget(grp)

        ai_grp = QGroupBox("Cấu hình AI (chỉ cần điền nếu chọn Gemini / OpenAI / Ollama)")
        ai_form = QFormLayout(ai_grp)

        self.ed_gemini_key = QLineEdit(self.config.gemini_api_key)
        self.ed_gemini_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_gemini_key.setPlaceholderText("AIza... (lấy miễn phí tại aistudio.google.com)")
        self.ed_gemini_model = QLineEdit(self.config.gemini_model)
        ai_form.addRow("Gemini API Key:", self.ed_gemini_key)
        ai_form.addRow("Gemini Model:", self.ed_gemini_model)

        self.ed_openai_url = QLineEdit(self.config.openai_base_url)
        self.ed_openai_key = QLineEdit(self.config.openai_api_key)
        self.ed_openai_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_openai_key.setPlaceholderText("sk-... (OpenAI / DeepSeek / OpenRouter)")
        self.ed_openai_model = QLineEdit(self.config.openai_model)
        ai_form.addRow("OpenAI Base URL:", self.ed_openai_url)
        ai_form.addRow("OpenAI API Key:", self.ed_openai_key)
        ai_form.addRow("OpenAI Model:", self.ed_openai_model)

        self.ed_ollama_url = QLineEdit(self.config.ollama_url)
        self.ed_ollama_model = QLineEdit(self.config.ollama_model)
        ai_form.addRow("Ollama URL:", self.ed_ollama_url)
        ai_form.addRow("Ollama Model:", self.ed_ollama_model)
        lay.addWidget(ai_grp)

        act_row = QHBoxLayout()
        btn_test = QPushButton("Thử kết nối & dịch mẫu")
        btn_test.clicked.connect(self._on_test_provider)
        self.lbl_cache = QLabel(f"Bộ nhớ đệm: {self.cache.count()} câu đã lưu")
        btn_clear_cache = QPushButton("Xóa cache")
        btn_clear_cache.clicked.connect(self._on_clear_cache)
        act_row.addWidget(btn_test)
        act_row.addStretch()
        act_row.addWidget(self.lbl_cache)
        act_row.addWidget(btn_clear_cache)
        lay.addLayout(act_row)
        lay.addStretch()
        return w

    def _build_display_tab(self, monitor_count: int, ocr_backend_label: str) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        vis_grp = QGroupBox("Kiểu hiển thị lớp phủ")
        vf = QFormLayout(vis_grp)

        self.chk_dock = QCheckBox("Dùng khung phụ đề cố định cạnh dưới (tắt = dịch đè tại chỗ kiểu LagoFast)")
        self.chk_dock.setChecked(self.config.subtitle_dock_mode)
        vf.addRow("", self.chk_dock)

        self.chk_show_orig = QCheckBox("Hiển thị kèm chữ tiếng Trung gốc trên khung phụ đề")
        self.chk_show_orig.setChecked(self.config.show_original_on_subtitle)
        vf.addRow("", self.chk_show_orig)

        self.sld_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sld_opacity.setRange(120, 255)
        self.sld_opacity.setValue(self.config.overlay_opacity)
        self.lbl_opacity = QLabel(f"{int(self.config.overlay_opacity * 100 / 255)}%")
        self.sld_opacity.valueChanged.connect(lambda v: self.lbl_opacity.setText(f"{int(v * 100 / 255)}%"))
        op_row = QHBoxLayout()
        op_row.addWidget(self.sld_opacity)
        op_row.addWidget(self.lbl_opacity)
        vf.addRow("Độ đậm nền chữ:", op_row)

        font_row = QHBoxLayout()
        self.spn_min_font = QSpinBox()
        self.spn_min_font.setRange(8, 22)
        self.spn_min_font.setValue(self.config.min_font_size)
        self.spn_max_font = QSpinBox()
        self.spn_max_font.setRange(12, 34)
        self.spn_max_font.setValue(self.config.max_font_size)
        font_row.addWidget(QLabel("Nhỏ nhất:"))
        font_row.addWidget(self.spn_min_font)
        font_row.addWidget(QLabel("Lớn nhất:"))
        font_row.addWidget(self.spn_max_font)
        font_row.addStretch()
        vf.addRow("Cỡ chữ tiếng Việt:", font_row)

        self.cmb_monitor = QComboBox()
        for i in range(1, max(1, monitor_count) + 1):
            self.cmb_monitor.addItem(f"Màn hình {i}", i)
        idx = max(0, min(self.config.target_monitor_index - 1, self.cmb_monitor.count() - 1))
        self.cmb_monitor.setCurrentIndex(idx)
        vf.addRow("Màn hình chơi game:", self.cmb_monitor)
        lay.addWidget(vis_grp)

        ocr_grp = QGroupBox(f"Hiệu năng OCR (Hiện tại: {ocr_backend_label})")
        of = QFormLayout(ocr_grp)

        self.chk_gpu = QCheckBox("Tăng tốc OCR bằng GPU (DirectML — khuyên bật, nhanh gấp ~12 lần)")
        self.chk_gpu.setChecked(self.config.use_gpu_dml)
        of.addRow("", self.chk_gpu)

        self.chk_merge = QCheckBox("Gộp các dòng liền kề thành đoạn văn trước khi dịch (dịch tự nhiên hơn)")
        self.chk_merge.setChecked(self.config.merge_paragraphs)
        of.addRow("", self.chk_merge)

        self.chk_exclude = QCheckBox("Chống nhấp nháy bằng WDA_EXCLUDEFROMCAPTURE (Windows 11)")
        self.chk_exclude.setChecked(self.config.exclude_overlay_from_capture)
        of.addRow("", self.chk_exclude)

        self.spn_interval = QSpinBox()
        self.spn_interval.setRange(250, 3000)
        self.spn_interval.setSingleStep(50)
        self.spn_interval.setSuffix(" ms")
        self.spn_interval.setValue(self.config.auto_interval_ms)
        of.addRow("Chu kỳ quét Tự động:", self.spn_interval)

        self.spn_diff = QDoubleSpinBox()
        self.spn_diff.setRange(0.5, 12.0)
        self.spn_diff.setSingleStep(0.5)
        self.spn_diff.setValue(self.config.diff_threshold)
        of.addRow("Ngưỡng đổi khung hình:", self.spn_diff)

        lay.addWidget(ocr_grp)
        lay.addStretch()
        return w

    def _build_hotkey_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        grp = QGroupBox("Phím tắt toàn cục trong game")
        form = QFormLayout(grp)

        self.ed_hk_once = QLineEdit(self.config.hotkey_translate_once)
        self.ed_hk_live = QLineEdit(self.config.hotkey_toggle_live)
        self.ed_hk_puzzle = QLineEdit(self.config.hotkey_solve_puzzle)
        self.ed_hk_region = QLineEdit(self.config.hotkey_select_region)
        self.ed_hk_vis = QLineEdit(self.config.hotkey_toggle_visibility)

        form.addRow("Dịch 1 chạm (Toàn màn / Vùng):", self.ed_hk_once)
        form.addRow("Bật / Tắt Tự động dịch liên tục:", self.ed_hk_live)
        form.addRow("Giải Thuật Pháp 3 sao (术法训练):", self.ed_hk_puzzle)
        form.addRow("Khoanh vùng dịch (phụ đề / kỹ năng):", self.ed_hk_region)
        form.addRow("Ẩn / Hiện nhanh lớp phủ:", self.ed_hk_vis)
        lay.addWidget(grp)

        note = QLabel(
            "Hỗ trợ: F1–F12, Alt+T, Ctrl+Shift+T, Ctrl+F8...\n"
            "• Dùng Win32 RegisterHotKey chuẩn Windows (KHÔNG cài keyboard hook, an toàn với Tencent ACE).\n"
            "• Để lớp phủ hiển thị đè lên The Hidden Ones, hãy đặt chế độ hiển thị trong game là '无边框窗口' (Cửa sổ không viền)."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #94a3b8; padding: 8px;")
        lay.addWidget(note)
        lay.addStretch()
        return w

    def _build_glossary_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        info = QLabel(
            f"Đã tích hợp sẵn {len(EXACT_UI_GLOSSARY)} mục giao diện game và {len(LORE_TERMS)} tên nhân vật / Bát Kỳ Kỹ của Dị Nhân Chi Hạ.\n"
            "Bạn có thể thêm hoặc ghi đè thuật ngữ riêng bên dưới (ưu tiên cao nhất):"
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: #94a3b8;")
        lay.addWidget(info)

        self.tbl_glossary = QTableWidget(0, 2)
        self.tbl_glossary.setHorizontalHeaderLabels(["Tiếng Trung (gốc)", "Tiếng Việt (muốn dịch thành)"])
        self.tbl_glossary.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for zh, vi in sorted(self.glossary.user_terms.items()):
            r = self.tbl_glossary.rowCount()
            self.tbl_glossary.insertRow(r)
            self.tbl_glossary.setItem(r, 0, QTableWidgetItem(zh))
            self.tbl_glossary.setItem(r, 1, QTableWidgetItem(vi))
        lay.addWidget(self.tbl_glossary)

        row = QHBoxLayout()
        btn_add = QPushButton("+ Thêm thuật ngữ")
        btn_add.clicked.connect(self._add_glossary_row)
        btn_del = QPushButton("Xóa dòng chọn")
        btn_del.clicked.connect(self._del_glossary_row)
        row.addWidget(btn_add)
        row.addWidget(btn_del)
        row.addStretch()
        lay.addLayout(row)
        return w

    def _add_glossary_row(self) -> None:
        r = self.tbl_glossary.rowCount()
        self.tbl_glossary.insertRow(r)
        self.tbl_glossary.setItem(r, 0, QTableWidgetItem(""))
        self.tbl_glossary.setItem(r, 1, QTableWidgetItem(""))
        self.tbl_glossary.editItem(self.tbl_glossary.item(r, 0))

    def _del_glossary_row(self) -> None:
        r = self.tbl_glossary.currentRow()
        if r >= 0:
            self.tbl_glossary.removeRow(r)

    def _apply_form_to_config(self, target: AppConfig) -> None:
        target.provider = self._provider_keys[self.cmb_provider.currentIndex()]
        target.use_glossary = self.chk_glossary.isChecked()
        target.gemini_api_key = self.ed_gemini_key.text().strip()
        target.gemini_model = self.ed_gemini_model.text().strip() or "gemini-2.5-flash"
        target.openai_base_url = self.ed_openai_url.text().strip() or "https://api.openai.com/v1"
        target.openai_api_key = self.ed_openai_key.text().strip()
        target.openai_model = self.ed_openai_model.text().strip() or "gpt-4o-mini"
        target.ollama_url = self.ed_ollama_url.text().strip() or "http://127.0.0.1:11434"
        target.ollama_model = self.ed_ollama_model.text().strip() or "qwen2.5:7b"

        target.subtitle_dock_mode = self.chk_dock.isChecked()
        target.show_original_on_subtitle = self.chk_show_orig.isChecked()
        target.overlay_opacity = self.sld_opacity.value()
        target.min_font_size = self.spn_min_font.value()
        target.max_font_size = max(target.min_font_size + 2, self.spn_max_font.value())
        target.target_monitor_index = int(self.cmb_monitor.currentData() or 1)
        target.use_gpu_dml = self.chk_gpu.isChecked()
        target.merge_paragraphs = self.chk_merge.isChecked()
        target.exclude_overlay_from_capture = self.chk_exclude.isChecked()
        target.auto_interval_ms = self.spn_interval.value()
        target.diff_threshold = float(self.spn_diff.value())

        target.hotkey_translate_once = self.ed_hk_once.text().strip().upper() or "F8"
        target.hotkey_toggle_live = self.ed_hk_live.text().strip().upper() or "F9"
        target.hotkey_solve_puzzle = self.ed_hk_puzzle.text().strip().upper() or "F6"
        target.hotkey_select_region = self.ed_hk_region.text().strip().upper() or "F10"
        target.hotkey_toggle_visibility = self.ed_hk_vis.text().strip().upper() or "F7"

    def _on_test_provider(self) -> None:
        self._apply_form_to_config(self.config)
        ok, msg = self.translator.test_connection()
        if ok:
            QMessageBox.information(self, "Kiểm tra bộ dịch", msg)
        else:
            QMessageBox.warning(self, "Kiểm tra bộ dịch", msg)

    def _on_clear_cache(self) -> None:
        self.cache.clear()
        self.lbl_cache.setText("Bộ nhớ đệm: 0 câu đã lưu")

    def _on_save(self) -> None:
        self._apply_form_to_config(self.config)
        custom_terms: dict[str, str] = {}
        for r in range(self.tbl_glossary.rowCount()):
            zh_item = self.tbl_glossary.item(r, 0)
            vi_item = self.tbl_glossary.item(r, 1)
            zh = zh_item.text().strip() if zh_item else ""
            vi = vi_item.text().strip() if vi_item else ""
            if zh and vi:
                custom_terms[zh] = vi
        self.glossary.set_user_terms(custom_terms)
        self.config.save()
        self.accept()


def create_tray_icon(
    parent: QWidget,
    on_show_hud,
    on_translate_once,
    on_toggle_live,
    on_solve_puzzle,
    on_open_settings,
    on_quit,
) -> QSystemTrayIcon:
    tray = QSystemTrayIcon(make_app_icon(), parent)
    tray.setToolTip("Dịch Màn Hình & Giải Thuật Pháp — The Hidden Ones (异人之下)")
    menu = QMenu()
    act_hud = QAction("Hiện / Ẩn thanh điều khiển", menu)
    act_hud.triggered.connect(on_show_hud)
    act_once = QAction("Dịch ngay (1 chạm)", menu)
    act_once.triggered.connect(on_translate_once)
    act_live = QAction("Bật / Tắt Tự động dịch", menu)
    act_live.triggered.connect(on_toggle_live)
    act_puzzle = QAction("Giải Thuật Pháp 3 sao (F6)", menu)
    act_puzzle.triggered.connect(on_solve_puzzle)
    act_cfg = QAction("Cài đặt & Từ điển...", menu)
    act_cfg.triggered.connect(on_open_settings)
    act_quit = QAction("Thoát ứng dụng", menu)
    act_quit.triggered.connect(on_quit)

    menu.addAction(act_hud)
    menu.addSeparator()
    menu.addAction(act_once)
    menu.addAction(act_live)
    menu.addAction(act_puzzle)
    menu.addAction(act_cfg)
    menu.addSeparator()
    menu.addAction(act_quit)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: on_show_hud() if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None
    )
    tray.show()
    return tray
