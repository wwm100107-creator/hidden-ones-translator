from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass

import numpy as np
from rapidocr_onnxruntime import RapidOCR

logger = logging.getLogger(__name__)

CJK_RE = re.compile(r"[\u4e00-\u9fff]")


@dataclass
class OcrBlock:
    x1: int
    y1: int
    x2: int
    y2: int
    text: str
    score: float
    bg_rgb: tuple[int, int, int] = (15, 18, 26)
    is_light_bg: bool = False
    line_count: int = 1
    translated: str = ""

    @property
    def width(self) -> int:
        return max(1, self.x2 - self.x1)

    @property
    def height(self) -> int:
        return max(1, self.y2 - self.y1)


@dataclass
class _RawLine:
    x1: int
    y1: int
    x2: int
    y2: int
    text: str
    score: float

    @property
    def w(self) -> int:
        return max(1, self.x2 - self.x1)

    @property
    def h(self) -> int:
        return max(1, self.y2 - self.y1)

    @property
    def cx(self) -> float:
        return (self.x1 + self.x2) * 0.5

    @property
    def cy(self) -> float:
        return (self.y1 + self.y2) * 0.5


def has_cjk(text: str) -> bool:
    return bool(CJK_RE.search(text))


def _sample_bg_rgb(image_bgr: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> tuple[tuple[int, int, int], bool]:
    """Sample median border pixels around a text box to match game panel tone."""
    h_img, w_img = image_bgr.shape[:2]
    pad = 4
    top_y = max(0, y1 - pad)
    bot_y = min(h_img - 1, y2 + pad)
    left_x = max(0, x1 - pad)
    right_x = min(w_img - 1, x2 + pad)

    samples = []
    if top_y < y1:
        samples.append(image_bgr[top_y:y1, left_x:right_x].reshape(-1, 3))
    if y2 < bot_y:
        samples.append(image_bgr[y2:bot_y, left_x:right_x].reshape(-1, 3))
    if left_x < x1:
        samples.append(image_bgr[y1:y2, left_x:x1].reshape(-1, 3))
    if x2 < right_x:
        samples.append(image_bgr[y1:y2, x2:right_x].reshape(-1, 3))

    if not samples:
        return (15, 18, 26), False

    pixels = np.concatenate([s for s in samples if s.size > 0], axis=0)
    if pixels.size == 0:
        return (15, 18, 26), False

    med_bgr = np.median(pixels, axis=0)
    r, g, b = int(med_bgr[2]), int(med_bgr[1]), int(med_bgr[0])
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    return (r, g, b), lum > 165.0


def _join_chinese_fragments(a: str, b: str) -> str:
    if not a:
        return b
    if not b:
        return a
    # No space between two CJK characters; keep space if Latin/number boundary
    if CJK_RE.match(a[-1]) and CJK_RE.match(b[0]):
        return a + b
    return f"{a} {b}"


def _merge_same_row(lines: list[_RawLine]) -> list[_RawLine]:
    """Join broken fragments on the same horizontal text line."""
    if len(lines) <= 1:
        return lines
    lines_sorted = sorted(lines, key=lambda l: (l.y1, l.x1))
    merged: list[_RawLine] = []
    used = [False] * len(lines_sorted)

    for i, base in enumerate(lines_sorted):
        if used[i]:
            continue
        used[i] = True
        row = [base]
        # Collect fragments aligned on the same baseline
        changed = True
        while changed:
            changed = False
            cur_last = row[-1]
            avg_h = sum(r.h for r in row) / len(row)
            for j, cand in enumerate(lines_sorted):
                if used[j]:
                    continue
                if abs(cand.cy - cur_last.cy) > avg_h * 0.42:
                    continue
                ratio = cand.h / max(1.0, avg_h)
                if not (0.65 <= ratio <= 1.55):
                    continue
                gap_x = cand.x1 - cur_last.x2
                if -avg_h * 0.3 <= gap_x <= avg_h * 0.95:
                    row.append(cand)
                    used[j] = True
                    changed = True
                    break

        if len(row) == 1:
            merged.append(base)
        else:
            row.sort(key=lambda r: r.x1)
            text = ""
            for frag in row:
                text = _join_chinese_fragments(text, frag.text)
            merged.append(
                _RawLine(
                    x1=min(r.x1 for r in row),
                    y1=min(r.y1 for r in row),
                    x2=max(r.x2 for r in row),
                    y2=max(r.y2 for r in row),
                    text=text,
                    score=sum(r.score for r in row) / len(row),
                )
            )
    return merged


def _merge_paragraphs(lines: list[_RawLine]) -> list[tuple[_RawLine, int]]:
    """Group multi-line skill descriptions and dialogue subtitles into unified blocks."""
    if not lines:
        return []
    row_lines = _merge_same_row(lines)
    row_lines.sort(key=lambda l: (l.y1, l.x1))

    groups: list[list[_RawLine]] = []
    for line in row_lines:
        placed = False
        for grp in groups:
            last = grp[-1]
            avg_h = sum(r.h for r in grp) / len(grp)
            h_ratio = line.h / max(1.0, avg_h)
            if not (0.78 <= h_ratio <= 1.28):
                continue

            gap_y = line.y1 - last.y2
            if not (-avg_h * 0.25 <= gap_y <= max(8.0, avg_h * 0.62)):
                continue

            grp_x1 = min(r.x1 for r in grp)
            grp_x2 = max(r.x2 for r in grp)
            overlap_x = min(grp_x2, line.x2) - max(grp_x1, line.x1)
            min_w = min(grp_x2 - grp_x1, line.w)

            left_aligned = abs(line.x1 - grp_x1) <= avg_h * 1.8
            center_aligned = abs(line.cx - (grp_x1 + grp_x2) * 0.5) <= avg_h * 2.6
            good_overlap = overlap_x >= min_w * 0.35

            # Avoid merging short distinct vertical menu items (e.g. "画面", "声音", "操作")
            if len(last.text) <= 4 and len(line.text) <= 4 and gap_y > avg_h * 0.35:
                continue

            if good_overlap and (left_aligned or center_aligned):
                grp.append(line)
                placed = True
                break

        if not placed:
            groups.append([line])

    out: list[tuple[_RawLine, int]] = []
    for grp in groups:
        if len(grp) == 1:
            out.append((grp[0], 1))
        else:
            text = ""
            for frag in grp:
                text = _join_chinese_fragments(text, frag.text)
            combined = _RawLine(
                x1=min(r.x1 for r in grp),
                y1=min(r.y1 for r in grp),
                x2=max(r.x2 for r in grp),
                y2=max(r.y2 for r in grp),
                text=text,
                score=sum(r.score for r in grp) / len(grp),
            )
            out.append((combined, len(grp)))
    return out


class OcrEngine:
    """RapidOCR wrapper accelerated via DirectML GPU with automatic CPU fallback."""

    def __init__(self, use_gpu_dml: bool = True) -> None:
        self.use_gpu_dml = use_gpu_dml
        self.backend_label = "Đang khởi tạo..."
        self._lock = threading.Lock()
        self._ocr: RapidOCR | None = None

    def ensure_loaded(self) -> None:
        with self._lock:
            if self._ocr is not None:
                return
            if self.use_gpu_dml:
                try:
                    self._ocr = RapidOCR(
                        det_use_dml=True,
                        rec_use_dml=True,
                        use_cls=False,
                        use_angle_cls=False,
                    )
                    self.backend_label = "GPU (DirectML)"
                    return
                except Exception as exc:
                    logger.warning("DirectML OCR init failed, falling back to CPU: %s", exc)
            self._ocr = RapidOCR(
                det_use_dml=False,
                rec_use_dml=False,
                use_cls=False,
                use_angle_cls=False,
                intra_op_num_threads=8,
            )
            self.backend_label = "CPU (ONNX)"

    def detect(
        self,
        image_bgr: np.ndarray,
        origin_x: int = 0,
        origin_y: int = 0,
        min_score: float = 0.55,
        merge_paragraphs: bool = True,
    ) -> list[OcrBlock]:
        self.ensure_loaded()
        assert self._ocr is not None

        with self._lock:
            res, _ = self._ocr(image_bgr)

        if not res:
            return []

        h_img, w_img = image_bgr.shape[:2]
        raw_lines: list[_RawLine] = []
        for entry in res:
            box, text, score = entry
            score_f = float(score)
            clean_text = str(text).strip()
            if score_f < min_score or not clean_text or not has_cjk(clean_text):
                continue
            xs = [int(pt[0]) for pt in box]
            ys = [int(pt[1]) for pt in box]
            x1 = max(0, min(xs))
            y1 = max(0, min(ys))
            x2 = min(w_img, max(xs))
            y2 = min(h_img, max(ys))
            if x2 - x1 < 8 or y2 - y1 < 8:
                continue
            raw_lines.append(_RawLine(x1=x1, y1=y1, x2=x2, y2=y2, text=clean_text, score=score_f))

        if not raw_lines:
            return []

        if merge_paragraphs:
            grouped = _merge_paragraphs(raw_lines)
        else:
            grouped = [(ln, 1) for ln in raw_lines]

        blocks: list[OcrBlock] = []
        for ln, line_count in grouped:
            bg_rgb, is_light = _sample_bg_rgb(image_bgr, ln.x1, ln.y1, ln.x2, ln.y2)
            blocks.append(
                OcrBlock(
                    x1=origin_x + ln.x1,
                    y1=origin_y + ln.y1,
                    x2=origin_x + ln.x2,
                    y2=origin_y + ln.y2,
                    text=ln.text,
                    score=ln.score,
                    bg_rgb=bg_rgb,
                    is_light_bg=is_light,
                    line_count=line_count,
                )
            )
        return blocks
