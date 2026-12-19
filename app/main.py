from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QThread, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication

from app.cache import TranslationCache
from app.capture import FrameChangeDetector, ScreenCapturer
from app.config import AppConfig
from app.glossary import GlossaryManager
from app.ocr_engine import OcrBlock, OcrEngine
from app.overlay import OverlayWindow
from app.puzzle_solver import SolvedPuzzle, solve_puzzle_from_screen
from app.region_selector import RegionSelector
from app.translator import HybridTranslator
from app.ui_control import FloatingHud, SettingsDialog, create_tray_icon, make_app_icon
from app.win32_utils import (
    WM_HOTKEY,
    register_global_hotkey,
    unregister_global_hotkey,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("hidden_ones_translator")

HK_ID_ONCE = 1001
HK_ID_LIVE = 1002
HK_ID_REGION = 1003
HK_ID_VIS = 1004
HK_ID_PUZZLE = 1005


class HotkeyEventFilter(QAbstractNativeEventFilter):
    """Receives standard Win32 WM_HOTKEY events (zero keyboard hooks, ACE-safe)."""

    def __init__(self, on_hotkey) -> None:
        super().__init__()
        self._on_hotkey = on_hotkey

    def nativeEventFilter(self, eventType, message):  # type: ignore[override]
        if eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    self._on_hotkey(int(msg.wParam))
                    return True, 0
            except Exception:
                pass
        return False, 0


class TranslateWorker(QObject):
    """Background worker executing Screen Capture -> Frame Diff -> GPU OCR -> Batch Translate."""

    warmed_up = Signal(str)
    status_update = Signal(str, str)
    translation_ready = Signal(object, int, object, bool)  # blocks, ms, stats, is_manual
    puzzle_ready = Signal(object, str)  # SolvedPuzzle | None, summary/message
    error_occurred = Signal(str)

    def __init__(
        self,
        config: AppConfig,
        capturer: ScreenCapturer,
        ocr: OcrEngine,
        translator: HybridTranslator,
    ) -> None:
        super().__init__()
        self.config = config
        self.capturer = capturer
        self.ocr = ocr
        self.translator = translator
        self.diff = FrameChangeDetector(threshold=config.diff_threshold)
        self._busy = threading.Lock()

    @Slot()
    def warmup(self) -> None:
        try:
            self.status_update.emit("Đang nạp GPU...", "#f59e0b")
            self.ocr.ensure_loaded()
            self.warmed_up.emit(self.ocr.backend_label)
        except Exception as exc:
            logger.exception("OCR warmup failed")
            self.error_occurred.emit(f"Lỗi khởi tạo OCR: {exc}")

    @Slot()
    def reset_diff(self) -> None:
        self.diff.threshold = self.config.diff_threshold
        self.diff.reset()

    @Slot(bool)
    def process_screen(self, force: bool) -> None:
        if not self._busy.acquire(blocking=False):
            return
        try:
            self.diff.threshold = self.config.diff_threshold
            t0 = time.perf_counter()

            frame = self.capturer.capture(
                monitor_index=self.config.target_monitor_index,
                region=self.config.region,
            )

            changed, _mad = self.diff.has_changed(frame.image_bgr, force=force)
            if not changed:
                return

            if force:
                self.status_update.emit("Đang dịch...", "#f59e0b")

            blocks = self.ocr.detect(
                frame.image_bgr,
                origin_x=frame.origin_x,
                origin_y=frame.origin_y,
                min_score=self.config.ocr_min_score,
                merge_paragraphs=self.config.merge_paragraphs,
            )

            if not blocks:
                elapsed_ms = int((time.perf_counter() - t0) * 1000)
                self.translation_ready.emit([], elapsed_ms, {"total": 0, "cached": 0, "fetched": 0}, force)
                return

            vi_list, stats = self.translator.translate_batch([b.text for b in blocks])
            for blk, vi in zip(blocks, vi_list):
                blk.translated = vi

            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            self.translation_ready.emit(blocks, elapsed_ms, stats, force)
        except Exception as exc:
            logger.exception("Translate cycle failed")
            self.error_occurred.emit(str(exc))
        finally:
            self._busy.release()

    @Slot()
    def process_puzzle(self) -> None:
        if not self._busy.acquire(blocking=False):
            return
        try:
            self.status_update.emit("Đang giải...", "#a855f7")
            # Always capture full monitor so both the grid and left-side 3-star objectives are visible
            frame = self.capturer.capture(
                monitor_index=self.config.target_monitor_index,
                region=None,
            )
            solved, msg = solve_puzzle_from_screen(
                frame.image_bgr,
                self.ocr,
                origin_x=frame.origin_x,
                origin_y=frame.origin_y,
            )
            self.puzzle_ready.emit(solved, msg)
        except Exception as exc:
            logger.exception("Puzzle solve failed")
            self.error_occurred.emit(f"Lỗi giải mê cung: {exc}")
        finally:
            self._busy.release()


class TranslatorApp(QObject):
    """Main application coordinator binding Overlay, Floating HUD, Hotkeys, and Worker Thread."""

    request_warmup = Signal()
    request_translate = Signal(bool)
    request_solve_puzzle = Signal()
    request_reset_diff = Signal()

    def __init__(self, qt_app: QApplication) -> None:
        super().__init__()
        self.qt_app = qt_app
        self.config = AppConfig.load()
        self.cache = TranslationCache()
        self.glossary = GlossaryManager()
        self.capturer = ScreenCapturer()
        self.ocr = OcrEngine(use_gpu_dml=self.config.use_gpu_dml)
        self.translator = HybridTranslator(self.config, self.cache, self.glossary)

        self.live_active = False
        self.overlay_visible = True
        self._closed = False
        self._region_selector: RegionSelector | None = None
        self._registered_hwnd: int = 0

        # UI components
        self.overlay = OverlayWindow(self.config)
        self.overlay.sync_to_monitor(self.capturer.get_monitor_rect(self.config.target_monitor_index))
        self.overlay.show()

        self.hud = FloatingHud(self.config)
        self.hud.translate_once_clicked.connect(self.trigger_translate_once)
        self.hud.toggle_live_clicked.connect(self.toggle_live_mode)
        self.hud.solve_puzzle_clicked.connect(self.trigger_solve_puzzle)
        self.hud.select_region_clicked.connect(self.open_region_selector)
        self.hud.reset_region_clicked.connect(self.reset_region_fullscreen)
        self.hud.toggle_dock_clicked.connect(self.toggle_dock_mode)
        self.hud.toggle_visibility_clicked.connect(self.toggle_overlay_visibility)
        self.hud.open_settings_clicked.connect(self.open_settings)
        self.hud.minimize_to_tray_clicked.connect(self.hide_hud_to_tray)
        self.hud.position_changed.connect(self._save_hud_pos)
        self.hud.show()

        self.tray = create_tray_icon(
            self.hud,
            on_show_hud=self.toggle_hud_visible,
            on_translate_once=self.trigger_translate_once,
            on_toggle_live=self.toggle_live_mode,
            on_solve_puzzle=self.trigger_solve_puzzle,
            on_open_settings=self.open_settings,
            on_quit=self.quit_app,
        )

        # Background worker thread
        self.worker_thread = QThread(self)
        self.worker = TranslateWorker(self.config, self.capturer, self.ocr, self.translator)
        self.worker.moveToThread(self.worker_thread)
        self.request_warmup.connect(self.worker.warmup)
        self.request_translate.connect(self.worker.process_screen)
        self.request_solve_puzzle.connect(self.worker.process_puzzle)
        self.request_reset_diff.connect(self.worker.reset_diff)
        self.worker.warmed_up.connect(self._on_warmed_up)
        self.worker.status_update.connect(self.hud.set_status)
        self.worker.translation_ready.connect(self._on_translation_ready)
        self.worker.puzzle_ready.connect(self._on_puzzle_ready)
        self.worker.error_occurred.connect(self._on_worker_error)
        self.worker_thread.start()

        # Live auto-translate timer
        self.live_timer = QTimer(self)
        self.live_timer.timeout.connect(self._on_live_tick)

        # Global ACE-safe Win32 RegisterHotKey filter
        self.hotkey_filter = HotkeyEventFilter(self._on_hotkey)
        self.qt_app.installNativeEventFilter(self.hotkey_filter)
        self._register_hotkeys()

        # Async OCR GPU warmup on launch
        QTimer.singleShot(150, self.request_warmup.emit)

    def _register_hotkeys(self) -> None:
        self._unregister_hotkeys()
        hwnd = int(self.overlay.winId())
        self._registered_hwnd = hwnd
        pairs = [
            (HK_ID_ONCE, self.config.hotkey_translate_once),
            (HK_ID_LIVE, self.config.hotkey_toggle_live),
            (HK_ID_REGION, self.config.hotkey_select_region),
            (HK_ID_VIS, self.config.hotkey_toggle_visibility),
            (HK_ID_PUZZLE, self.config.hotkey_solve_puzzle),
        ]
        for hk_id, spec in pairs:
            ok = register_global_hotkey(hwnd, hk_id, spec)
            if not ok:
                logger.warning("Could not register hotkey %s (id=%d)", spec, hk_id)

    def _unregister_hotkeys(self) -> None:
        if not self._registered_hwnd:
            return
        for hk_id in (HK_ID_ONCE, HK_ID_LIVE, HK_ID_REGION, HK_ID_VIS, HK_ID_PUZZLE):
            unregister_global_hotkey(self._registered_hwnd, hk_id)
        self._registered_hwnd = 0

    def _on_hotkey(self, hk_id: int) -> None:
        if hk_id == HK_ID_ONCE:
            self.trigger_translate_once()
        elif hk_id == HK_ID_LIVE:
            self.toggle_live_mode()
        elif hk_id == HK_ID_REGION:
            self.open_region_selector()
        elif hk_id == HK_ID_VIS:
            self.toggle_overlay_visibility()
        elif hk_id == HK_ID_PUZZLE:
            self.trigger_solve_puzzle()

    @Slot(str)
    def _on_warmed_up(self, backend: str) -> None:
        self.hud.set_status("Sẵn sàng", "#38bdf8")
        self.overlay.show_toast(
            f"Sẵn sàng ({backend}) • {self.config.hotkey_translate_once}: Dịch | {self.config.hotkey_toggle_live}: Tự động | {self.config.hotkey_solve_puzzle}: Giải Thuật Pháp",
            3000,
        )

    @Slot(object, int, object, bool)
    def _on_translation_ready(
        self,
        blocks: list[OcrBlock],
        elapsed_ms: int,
        stats: dict[str, int],
        is_manual: bool,
    ) -> None:
        self.overlay.set_blocks(blocks)
        sec = elapsed_ms / 1000.0
        if self.live_active:
            self.hud.set_status(f"LIVE {sec:.1f}s", "#22c55e")
        else:
            self.hud.set_status(f"{sec:.1f}s", "#38bdf8")

        if is_manual:
            if blocks:
                self.overlay.show_toast(f"Đã dịch {len(blocks)} mục • {sec:.2f}s", 1400)
            else:
                self.overlay.show_toast("Không phát hiện chữ tiếng Trung trên vùng quét", 1600)

    @Slot(object, str)
    def _on_puzzle_ready(self, solved: SolvedPuzzle | None, msg: str) -> None:
        if solved is not None:
            self.overlay.set_puzzle(solved)
            self.hud.set_status(f"★ {solved.elapsed_ms/1000:.1f}s", "#a855f7")
            self.overlay.show_toast(msg, 2800)
        else:
            self.hud.set_status("Chưa thấy", "#f59e0b")
            self.overlay.show_toast(msg, 3200)

    @Slot()
    def trigger_solve_puzzle(self) -> None:
        # Pause live auto-translate so glowing puzzle guide stays rock-steady while tracing
        if self.live_active:
            self.live_active = False
            self.live_timer.stop()
            self.hud.set_live_checked(False)
            self.overlay.set_live_mode(False)

        if not self.overlay_visible:
            self.overlay_visible = True
            self.overlay.set_overlay_visible(True)
            self.hud.set_visibility_state(True)

        if not self.overlay.is_capture_excluded:
            self.overlay.set_overlay_visible(False)
            QApplication.processEvents()
            QTimer.singleShot(40, self._dispatch_puzzle_after_hide)
            return

        self.request_solve_puzzle.emit()

    def _dispatch_puzzle_after_hide(self) -> None:
        self.request_solve_puzzle.emit()
        QTimer.singleShot(140, lambda: self.overlay.set_overlay_visible(self.overlay_visible))

    @Slot(str)
    def _on_worker_error(self, msg: str) -> None:
        self.hud.set_status("Lỗi", "#ef4444")
        self.overlay.show_toast(f"Lỗi: {msg[:80]}", 2600)

    @Slot()
    def trigger_translate_once(self) -> None:
        if not self.overlay_visible:
            self.overlay_visible = True
            self.overlay.set_overlay_visible(True)
            self.hud.set_visibility_state(True)

        # Fallback hide-and-capture only if WDA_EXCLUDEFROMCAPTURE is disabled or unsupported
        if not self.overlay.is_capture_excluded:
            self.overlay.set_overlay_visible(False)
            QApplication.processEvents()
            QTimer.singleShot(40, self._dispatch_force_after_hide)
            return

        self.request_translate.emit(True)

    def _dispatch_force_after_hide(self) -> None:
        self.request_translate.emit(True)
        QTimer.singleShot(140, lambda: self.overlay.set_overlay_visible(self.overlay_visible))

    @Slot()
    def toggle_live_mode(self) -> None:
        self.live_active = not self.live_active
        self.hud.set_live_checked(self.live_active)
        self.overlay.set_live_mode(self.live_active)
        if self.live_active:
            if not self.overlay_visible:
                self.overlay_visible = True
                self.overlay.set_overlay_visible(True)
                self.hud.set_visibility_state(True)
            self.request_reset_diff.emit()
            self.live_timer.start(max(250, int(self.config.auto_interval_ms)))
            self.hud.set_status("LIVE", "#22c55e")
            scope = "vùng chọn" if self.config.region else "toàn màn hình"
            self.overlay.show_toast(f"Bật Tự động dịch ({scope})", 1600)
            self.request_translate.emit(True)
        else:
            self.live_timer.stop()
            self.hud.set_status("Sẵn sàng", "#38bdf8")
            self.overlay.show_toast("Đã tắt Tự động dịch", 1400)

    def _on_live_tick(self) -> None:
        if self.live_active and self.overlay_visible:
            self.request_translate.emit(False)

    @Slot()
    def open_region_selector(self) -> None:
        was_live = self.live_active
        if was_live:
            self.live_timer.stop()
        mon = self.capturer.get_monitor_rect(self.config.target_monitor_index)
        self._region_selector = RegionSelector(mon)

        def on_selected(phys_region) -> None:
            self.config.region = phys_region
            self.config.save()
            self.hud.refresh_labels()
            self.request_reset_diff.emit()
            if phys_region:
                self.overlay.show_toast(f"Đã chọn vùng {phys_region[2]}×{phys_region[3]} px", 1600)
            else:
                self.overlay.show_toast("Đã chuyển về Toàn màn hình", 1600)
            if was_live:
                self.live_timer.start(max(250, int(self.config.auto_interval_ms)))
            self.trigger_translate_once()

        def on_cancel() -> None:
            if was_live:
                self.live_timer.start(max(250, int(self.config.auto_interval_ms)))

        self._region_selector.region_selected.connect(on_selected)
        self._region_selector.cancelled.connect(on_cancel)
        self._region_selector.show()
        self._region_selector.activateWindow()

    @Slot()
    def reset_region_fullscreen(self) -> None:
        self.config.region = None
        self.config.save()
        self.hud.refresh_labels()
        self.request_reset_diff.emit()
        self.overlay.update()
        self.overlay.show_toast("Đã đặt lại: Toàn màn hình", 1500)

    @Slot()
    def toggle_dock_mode(self) -> None:
        self.config.subtitle_dock_mode = not self.config.subtitle_dock_mode
        self.config.save()
        self.hud.refresh_labels()
        self.overlay.update()
        mode_name = "Khung phụ đề cạnh dưới" if self.config.subtitle_dock_mode else "Dịch đè tại chỗ (LagoFast)"
        self.overlay.show_toast(f"Chế độ: {mode_name}", 1500)

    @Slot()
    def toggle_overlay_visibility(self) -> None:
        self.overlay_visible = not self.overlay_visible
        self.overlay.set_overlay_visible(self.overlay_visible)
        self.hud.set_visibility_state(self.overlay_visible)

    @Slot()
    def open_settings(self) -> None:
        prev_gpu = self.config.use_gpu_dml
        prev_mon = self.config.target_monitor_index
        mons = self.capturer.get_monitors()
        dlg = SettingsDialog(
            config=self.config,
            glossary=self.glossary,
            cache=self.cache,
            translator=self.translator,
            monitor_count=len(mons),
            ocr_backend_label=self.ocr.backend_label,
            parent=self.hud,
        )
        if dlg.exec():
            self.hud.refresh_labels()
            self.overlay.apply_capture_exclusion()
            self.hud.apply_capture_exclusion()
            self._register_hotkeys()
            if self.config.target_monitor_index != prev_mon:
                self.config.region = None
                self.config.save()
                self.overlay.sync_to_monitor(self.capturer.get_monitor_rect(self.config.target_monitor_index))
                self.hud.refresh_labels()
            if self.config.use_gpu_dml != prev_gpu:
                self.ocr.use_gpu_dml = self.config.use_gpu_dml
                self.ocr._ocr = None
                self.request_warmup.emit()
            if self.live_active:
                self.live_timer.start(max(250, int(self.config.auto_interval_ms)))
            self.request_reset_diff.emit()
            self.overlay.update()
            self.overlay.show_toast("Đã lưu cài đặt", 1400)

    def _save_hud_pos(self, x: int, y: int) -> None:
        self.config.hud_x = x
        self.config.hud_y = y
        self.config.save()

    def hide_hud_to_tray(self) -> None:
        self.hud.hide()
        self.tray.showMessage(
            "Dịch Màn Hình — The Hidden Ones",
            f"Đã thu gọn xuống khay hệ thống. Nhấn {self.config.hotkey_translate_once} (Dịch) hoặc {self.config.hotkey_toggle_live} (Tự động) trong game.",
            make_app_icon(),
            2500,
        )

    def toggle_hud_visible(self) -> None:
        if self.hud.isVisible():
            self.hud.hide()
        else:
            self.hud.show()
            self.hud.raise_()

    def quit_app(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.live_timer.stop()
        self._unregister_hotkeys()
        self.qt_app.removeNativeEventFilter(self.hotkey_filter)
        self.worker_thread.quit()
        self.worker_thread.wait(2500)
        self.translator.close()
        self.cache.close()
        self.tray.hide()
        self.overlay.close()
        self.hud.close()
        self.qt_app.quit()


def main() -> int:
    # Single-instance guard using a named Windows mutex
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\HiddenOnesScreenTranslatorMutex")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        logger.info("Another instance is already running.")
        return 0

    qt_app = QApplication(sys.argv)
    qt_app.setQuitOnLastWindowClosed(False)
    qt_app.setApplicationName("HiddenOnesTranslator")
    qt_app.setWindowIcon(make_app_icon())

    controller = TranslatorApp(qt_app)
    try:
        return qt_app.exec()
    finally:
        controller.quit_app()
        if mutex:
            ctypes.windll.kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    raise SystemExit(main())
