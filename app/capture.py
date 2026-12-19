from __future__ import annotations

import threading
from dataclasses import dataclass

import cv2
import mss
import numpy as np


@dataclass(frozen=True)
class CapturedFrame:
    image_bgr: np.ndarray
    origin_x: int  # Physical screen X of top-left pixel
    origin_y: int  # Physical screen Y of top-left pixel
    width: int
    height: int


class ScreenCapturer:
    """Fast thread-safe screen capturer using GDI BitBlt via mss (no game hooking)."""

    def __init__(self) -> None:
        self._local = threading.local()

    def _sct(self) -> mss.mss:
        sct = getattr(self._local, "sct", None)
        if sct is None:
            sct = mss.mss()
            self._local.sct = sct
        return sct

    def get_monitors(self) -> list[dict[str, int]]:
        """Return list of physical monitors (index 1..N in mss)."""
        mons = self._sct().monitors
        return mons[1:] if len(mons) > 1 else mons

    def get_monitor_rect(self, monitor_index: int = 1) -> dict[str, int]:
        mons = self._sct().monitors
        if 1 <= monitor_index < len(mons):
            return dict(mons[monitor_index])
        return dict(mons[1] if len(mons) > 1 else mons[0])

    def capture(
        self,
        monitor_index: int = 1,
        region: list[int] | None = None,
    ) -> CapturedFrame:
        mon = self.get_monitor_rect(monitor_index)
        if region and len(region) == 4:
            rx, ry, rw, rh = (int(v) for v in region)
            # Clamp inside monitor bounds
            left = max(mon["left"], mon["left"] + rx)
            top = max(mon["top"], mon["top"] + ry)
            width = max(16, min(rw, mon["left"] + mon["width"] - left))
            height = max(16, min(rh, mon["top"] + mon["height"] - top))
            box = {"left": left, "top": top, "width": width, "height": height}
        else:
            box = {
                "left": mon["left"],
                "top": mon["top"],
                "width": mon["width"],
                "height": mon["height"],
            }

        raw = self._sct().grab(box)
        # BGRA -> BGR (contiguous for OpenCV / RapidOCR)
        arr = np.asarray(raw, dtype=np.uint8)[:, :, :3].copy()
        return CapturedFrame(
            image_bgr=arr,
            origin_x=box["left"],
            origin_y=box["top"],
            width=box["width"],
            height=box["height"],
        )


class FrameChangeDetector:
    """Ultra-lightweight perceptual frame diff to skip redundant OCR in live mode."""

    def __init__(self, threshold: float = 2.8) -> None:
        self.threshold = threshold
        self._prev_thumb: np.ndarray | None = None

    def reset(self) -> None:
        self._prev_thumb = None

    def has_changed(self, image_bgr: np.ndarray, force: bool = False) -> tuple[bool, float]:
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        thumb = cv2.resize(gray, (192, 108), interpolation=cv2.INTER_AREA).astype(np.float32)
        if force or self._prev_thumb is None or self._prev_thumb.shape != thumb.shape:
            self._prev_thumb = thumb
            return True, 999.0
        mad = float(np.mean(np.abs(thumb - self._prev_thumb)))
        if mad >= self.threshold:
            self._prev_thumb = thumb
            return True, mad
        return False, mad
