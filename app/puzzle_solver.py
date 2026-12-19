from __future__ import annotations

import logging
import math
import re
import time
from dataclasses import dataclass, field

import cv2
import numpy as np

from app.ocr_engine import OcrEngine

logger = logging.getLogger(__name__)

# Standard HSV hue ranges (OpenCV H in [0, 180)) and RGB draw colors for ShuFa Training nodes
COLOR_PALETTE: dict[str, tuple[int, int, int]] = {
    "red":    (244, 63, 94),
    "orange": (255, 159, 28),
    "yellow": (250, 204, 21),
    "green":  (52, 211, 88),
    "cyan":   (56, 224, 232),
    "blue":   (59, 130, 246),
    "purple": (178, 92, 255),
    "pink":   (244, 114, 182),
}

COLOR_VI_NAMES: dict[str, str] = {
    "red":    "Đỏ",
    "orange": "Cam",
    "yellow": "Vàng",
    "green":  "Xanh lá",
    "cyan":   "Xanh ngọc",
    "blue":   "Xanh dương",
    "purple": "Tím",
    "pink":   "Hồng",
}

ZH_TO_COLOR: dict[str, str] = {
    "红": "red",
    "赤": "red",
    "橙": "orange",
    "橘": "orange",
    "黄": "yellow",
    "金": "yellow",
    "绿": "green",
    "青": "cyan",
    "蓝": "blue",
    "紫": "purple",
    "粉": "pink",
}

DIRS = [(-1, 0), (1, 0), (0, -1), (0, 1)]


@dataclass
class PuzzleObjectives:
    require_all_white: bool = True
    require_all_special: bool = False
    # color_name -> exact required count of special (Bagua/Prism) nodes
    color_special_exact: dict[str, int] = field(default_factory=dict)
    # color_name -> minimum required count of special nodes
    color_special_min: dict[str, int] = field(default_factory=dict)
    raw_lines: list[str] = field(default_factory=list)


@dataclass
class DetectedBoard:
    rows: int
    cols: int
    col_xs: list[float]  # Physical X coordinates relative to screen origin
    row_ys: list[float]  # Physical Y coordinates relative to screen origin
    origin_x: int
    origin_y: int
    endpoints: dict[str, tuple[tuple[int, int], tuple[int, int]]]
    special_nodes: set[tuple[int, int]]  # Bagua / Prism nodes
    white_nodes: set[tuple[int, int]]
    blocked_nodes: set[tuple[int, int]]
    color_rgb: dict[str, tuple[int, int, int]]


@dataclass
class SolvedPuzzle:
    board: DetectedBoard
    objectives: PuzzleObjectives
    # color_name -> ordered list of physical (x, y) coordinates along the solved path
    paths_xy: dict[str, list[tuple[float, float]]]
    paths_rc: dict[str, list[tuple[int, int]]]
    special_xy: list[tuple[float, float]]
    color_rgb: dict[str, tuple[int, int, int]]
    stars_satisfied: bool
    summary: str
    elapsed_ms: int


def classify_hue(hue: float) -> str:
    h = hue % 180.0
    if h < 9.0 or h >= 165.0:
        return "red"
    if h < 25.0:
        return "orange"
    if h < 42.0:
        return "yellow"
    if h < 78.0:
        return "green"
    if h < 103.0:
        return "cyan"
    if h < 118.0:
        return "blue"
    if h < 150.0:
        return "purple"
    return "pink"


def _circular_hue_dist(h1: float, h2: float) -> float:
    d = abs((h1 % 180.0) - (h2 % 180.0))
    return min(d, 180.0 - d)


def _cluster_1d_grid(vals: list[float], tol: float) -> list[float]:
    if not vals:
        return []
    s = sorted(vals)
    clusters: list[list[float]] = []
    for v in s:
        if not clusters or v - clusters[-1][-1] > tol:
            clusters.append([v])
        else:
            clusters[-1].append(v)
    # Keep clusters with at least 2 dots (filters stray UI specks)
    centers = [sum(c) / len(c) for c in clusters if len(c) >= 2]
    if len(centers) < 3:
        centers = [sum(c) / len(c) for c in clusters]
    return centers


def _regularize_axis(centers: list[float]) -> list[float]:
    """Infer uniform grid pitch and fill any skipped row/column cleanly."""
    if len(centers) < 2:
        return centers
    diffs = [centers[i + 1] - centers[i] for i in range(len(centers) - 1)]
    # Median of smaller diffs corresponds to single-cell pitch
    sorted_d = sorted(diffs)
    pitch = sorted_d[min(len(sorted_d) - 1, max(0, len(sorted_d) // 3))]
    if pitch <= 10:
        return centers

    # Snap centers to integer multiples of pitch relative to first center
    origin = centers[0]
    indices = [round((v - origin) / pitch) for v in centers]
    min_i, max_i = min(indices), max(indices)
    span = max_i - min_i + 1
    if span > 12 or span < 3:
        return centers

    # Refine pitch via least squares over matched dots
    pts = [(idx - min_i, val) for idx, val in zip(indices, centers)]
    if len(pts) >= 2:
        xs = np.array([p[0] for p in pts], dtype=np.float64)
        ys = np.array([p[1] for p in pts], dtype=np.float64)
        slope, intercept = np.polyfit(xs, ys, 1)
        return [float(intercept + slope * k) for k in range(span)]
    return [origin + pitch * k for k in range(span)]


def detect_board(image_bgr: np.ndarray, origin_x: int = 0, origin_y: int = 0) -> DetectedBoard | None:
    """Detect arbitrary RxC ShuFa Training puzzle grid, colored endpoints, Bagua nodes, and obstacles."""
    h_img, w_img = image_bgr.shape[:2]
    # Puzzle grid lives in the center region of the game screen
    bx1, by1 = int(w_img * 0.24), int(h_img * 0.14)
    bx2, by2 = int(w_img * 0.79), int(h_img * 0.89)
    sub_bgr = image_bgr[by1:by2, bx1:bx2]
    sub_gray = cv2.cvtColor(sub_bgr, cv2.COLOR_BGR2GRAY)

    # Detect bright white circular dots (white nodes + colored endpoint white cores)
    _, thresh = cv2.threshold(sub_gray, 225, 255, cv2.THRESH_BINARY)
    num_labels, _, stats, centroids = cv2.connectedComponentsWithStats(thresh)

    scale = min(w_img / 1920.0, h_img / 1200.0)
    min_area = max(12, int(25 * scale * scale))
    max_area = max(400, int(1800 * scale * scale))

    dot_pts: list[tuple[float, float]] = []
    for i in range(1, num_labels):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        if not (min_area <= area <= max_area):
            continue
        aspect = bw / max(1, bh)
        if not (0.55 <= aspect <= 1.8):
            continue
        cx = bx1 + float(centroids[i][0])
        cy = by1 + float(centroids[i][1])
        dot_pts.append((cx, cy))

    if len(dot_pts) < 9:
        return None

    tol = max(18.0, 32.0 * scale)
    col_xs = _regularize_axis(_cluster_1d_grid([p[0] for p in dot_pts], tol))
    row_ys = _regularize_axis(_cluster_1d_grid([p[1] for p in dot_pts], tol))

    cols = len(col_xs)
    rows = len(row_ys)
    if not (3 <= rows <= 10 and 3 <= cols <= 10):
        return None

    pitch_x = (col_xs[-1] - col_xs[0]) / max(1, cols - 1)
    pitch_y = (row_ys[-1] - row_ys[0]) / max(1, rows - 1)
    pitch = (pitch_x + pitch_y) * 0.5
    if pitch < 30.0:
        return None

    hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)

    rad = max(18, int(round(pitch * 0.34)))
    yy, xx = np.ogrid[-rad : rad + 1, -rad : rad + 1]
    dist = np.sqrt(xx * xx + yy * yy)

    r_center = pitch * 0.06
    r_core = pitch * 0.08
    r_ring_in = pitch * 0.105
    r_ring_out = pitch * 0.225
    r_bg_in = pitch * 0.26
    r_bg_out = pitch * 0.34
    r_bagua_in = pitch * 0.15
    r_bagua_out1 = pitch * 0.19
    r_bagua_out2 = pitch * 0.29

    center_mask = dist <= r_center
    core_mask = dist <= r_core
    ring_mask = (dist >= r_ring_in) & (dist <= r_ring_out)
    bg_mask = (dist >= r_bg_in) & (dist <= r_bg_out)
    bagua_in_mask = dist <= r_bagua_in
    bagua_out_mask = (dist >= r_bagua_out1) & (dist <= r_bagua_out2)

    raw_colored: list[tuple[tuple[int, int], float, tuple[int, int, int]]] = []
    special_nodes: set[tuple[int, int]] = set()
    white_nodes: set[tuple[int, int]] = set()
    blocked_nodes: set[tuple[int, int]] = set()

    for r in range(rows):
        for c in range(cols):
            cx = int(round(col_xs[c]))
            cy = int(round(row_ys[r]))
            if cx - rad < 0 or cy - rad < 0 or cx + rad >= w_img or cy + rad >= h_img:
                blocked_nodes.add((r, c))
                continue

            patch_hsv = hsv[cy - rad : cy + rad + 1, cx - rad : cx + rad + 1]
            patch_gray = gray[cy - rad : cy + rad + 1, cx - rad : cx + rad + 1]
            patch_bgr = image_bgr[cy - rad : cy + rad + 1, cx - rad : cx + rad + 1]

            cen_v = float(np.mean(patch_gray[center_mask]))
            cen_max = float(np.max(patch_gray[core_mask]))

            ring_s = patch_hsv[:, :, 1][ring_mask]
            ring_v = patch_hsv[:, :, 2][ring_mask]
            ring_h = patch_hsv[:, :, 0][ring_mask]
            bg_v = patch_hsv[:, :, 2][bg_mask]

            # A real colored endpoint has a bright glowing ring well above its surrounding background
            bg_med_v = float(np.median(bg_v))
            ring_p90_v = float(np.percentile(ring_v, 90))
            ring_contrast = ring_p90_v - bg_med_v

            vivid = (ring_s > 80) & (ring_v > max(115.0, bg_med_v + 18.0))
            vivid_ratio = float(np.mean(vivid))

            in_br = float(np.mean(patch_gray[bagua_in_mask] > 135))
            out_c = float(np.mean(patch_gray[bagua_out_mask] > 72))

            # 1. Colored endpoint: bright white core + glowing vivid ring clearly brighter than background
            if cen_max >= 215.0 and vivid_ratio >= 0.30 and ring_p90_v >= 155.0 and ring_contrast >= 45.0:
                # Sample hue & RGB from the brightest vivid ring pixels (avoids ambient tint)
                strong_vivid = (ring_s > 80) & (ring_v >= max(130.0, ring_p90_v - 45.0))
                use_mask = strong_vivid if np.any(strong_vivid) else vivid
                med_h = float(np.median(ring_h[use_mask]))
                vivid_bgr = patch_bgr[ring_mask][use_mask]
                med_bgr = np.median(vivid_bgr, axis=0)
                rgb = (int(med_bgr[2]), int(med_bgr[1]), int(med_bgr[0]))
                raw_colored.append(((r, c), med_h, rgb))
            # 2. Bagua / Special node: dark circular emblem with internal white trigram bars + outer ring
            elif vivid_ratio < 0.25 and in_br >= 0.42 and out_c >= 0.10 and 70.0 <= cen_v <= 205.0:
                special_nodes.add((r, c))
            # 3. Normal white node (including white node with a partial user line drawn over it)
            elif cen_max >= 140.0 and in_br >= 0.14:
                white_nodes.add((r, c))
            # 4. Empty / blocked grid cell (no node present)
            else:
                blocked_nodes.add((r, c))

    if len(raw_colored) < 2 or len(raw_colored) % 2 != 0:
        logger.warning("Unexpected colored endpoint count: %d", len(raw_colored))
        return None

    # Pair endpoints by hue similarity and map to canonical color names
    endpoints: dict[str, tuple[tuple[int, int], tuple[int, int]]] = {}
    color_rgb: dict[str, tuple[int, int, int]] = {}
    used = [False] * len(raw_colored)

    # Greedily match closest hue pairs
    pairs_with_hue: list[tuple[tuple[int, int], tuple[int, int], float, tuple[int, int, int]]] = []
    remaining = list(range(len(raw_colored)))
    while len(remaining) >= 2:
        best_dist = 999.0
        best_pair = (remaining[0], remaining[1])
        for ii in range(len(remaining)):
            for jj in range(ii + 1, len(remaining)):
                a, b = remaining[ii], remaining[jj]
                d = _circular_hue_dist(raw_colored[a][1], raw_colored[b][1])
                if d < best_dist:
                    best_dist = d
                    best_pair = (a, b)
        a, b = best_pair
        remaining.remove(a)
        remaining.remove(b)
        pos_a, h_a, rgb_a = raw_colored[a]
        pos_b, h_b, rgb_b = raw_colored[b]
        # Circular mean hue
        rad_a, rad_b = math.radians(h_a * 2.0), math.radians(h_b * 2.0)
        mean_h = (math.degrees(math.atan2(math.sin(rad_a) + math.sin(rad_b), math.cos(rad_a) + math.cos(rad_b))) % 360.0) / 2.0
        avg_rgb = (
            min(255, int((rgb_a[0] + rgb_b[0]) * 0.55 + 30)),
            min(255, int((rgb_a[1] + rgb_b[1]) * 0.55 + 30)),
            min(255, int((rgb_a[2] + rgb_b[2]) * 0.55 + 30)),
        )
        pairs_with_hue.append((pos_a, pos_b, mean_h, avg_rgb))

    for idx, (pos_a, pos_b, mean_h, avg_rgb) in enumerate(pairs_with_hue):
        cname = classify_hue(mean_h)
        if cname in endpoints:
            cname = f"{cname}_{idx}"
        endpoints[cname] = (pos_a, pos_b)
        base_name = cname.split("_")[0]
        color_rgb[cname] = COLOR_PALETTE.get(base_name, avg_rgb)

    return DetectedBoard(
        rows=rows,
        cols=cols,
        col_xs=[origin_x + x for x in col_xs],
        row_ys=[origin_y + y for y in row_ys],
        origin_x=origin_x,
        origin_y=origin_y,
        endpoints=endpoints,
        special_nodes=special_nodes,
        white_nodes=white_nodes,
        blocked_nodes=blocked_nodes,
        color_rgb=color_rgb,
    )


def parse_objectives_from_screen(image_bgr: np.ndarray, ocr: OcrEngine) -> PuzzleObjectives:
    """Read the left-side objective panel with GPU OCR and extract 3-star constraints."""
    h_img, w_img = image_bgr.shape[:2]
    panel = image_bgr[int(h_img * 0.20) : int(h_img * 0.72), 0 : int(w_img * 0.28)]
    blocks = ocr.detect(panel, min_score=0.45, merge_paragraphs=False)
    lines = [b.text.strip() for b in blocks if b.text.strip()]
    return parse_objective_lines(lines)


def parse_objective_lines(lines: list[str]) -> PuzzleObjectives:
    obj = PuzzleObjectives(raw_lines=list(lines))
    all_text = "\n".join(lines)

    # Check if visiting all white nodes is required (standard in ShuFa Training)
    if "所有白色" in all_text or "全部白色" in all_text or "所有节点" in all_text:
        obj.require_all_white = True
    if "所有八卦" in all_text or "所有棱彩" in all_text:
        obj.require_all_special = True

    # Match color-specific special node rules, e.g.:
    #   "紫色通路经过1个八卦节点"
    #   "青色通路至少经过2个棱彩节点"
    #   "橙色通路不经过八卦节点"
    pat_neg = re.compile(r"([红赤橙橘黄金绿青蓝紫粉])色?通路?不经过.*?(?:八卦|棱彩|特殊)")
    pat_min = re.compile(r"([红赤橙橘黄金绿青蓝紫粉])色?通路?(?:至少|不少于)经过\s*(\d+)\s*个?(?:八卦|棱彩|特殊)")
    pat_exact = re.compile(r"([红赤橙橘黄金绿青蓝紫粉])色?通路?经过\s*(\d+)\s*个?(?:八卦|棱彩|特殊)")

    for line in lines:
        norm = line.replace(" ", "").replace("一", "1").replace("二", "2").replace("两", "2").replace("三", "3")
        m_neg = pat_neg.search(norm)
        if m_neg:
            col = ZH_TO_COLOR.get(m_neg.group(1))
            if col:
                obj.color_special_exact[col] = 0
            continue

        m_min = pat_min.search(norm)
        if m_min:
            col = ZH_TO_COLOR.get(m_min.group(1))
            if col:
                obj.color_special_min[col] = int(m_min.group(2))
            continue

        m_ex = pat_exact.search(norm)
        if m_ex:
            col = ZH_TO_COLOR.get(m_ex.group(1))
            if col:
                obj.color_special_exact[col] = int(m_ex.group(2))

    return obj


def _is_straight(path: list[tuple[int, int]], idx: int) -> bool:
    if idx <= 0 or idx >= len(path) - 1:
        return True
    r0, c0 = path[idx - 1]
    r1, c1 = path[idx]
    r2, c2 = path[idx + 1]
    return (r0 == r1 == r2) or (c0 == c1 == c2)


def _count_turns(path: list[tuple[int, int]]) -> int:
    return sum(1 for i in range(1, len(path) - 1) if not _is_straight(path, i))


def _solve_pass(
    board: DetectedBoard,
    obj: PuzzleObjectives,
    require_all_white: bool,
    require_all_special: bool,
    straight_special: bool,
    time_limit_s: float = 2.0,
    max_solutions: int = 8,
) -> list[dict[str, list[tuple[int, int]]]]:
    R, C = board.rows, board.cols
    endpoints = board.endpoints
    specials = board.special_nodes
    blocked = board.blocked_nodes

    # Determine per-color allowed min/max special node counts
    min_sp: dict[str, int] = {}
    max_sp: dict[str, int] = {}
    total_exact_assigned = 0
    for col in endpoints:
        base = col.split("_")[0]
        if base in obj.color_special_exact:
            req = obj.color_special_exact[base]
            min_sp[col] = req
            max_sp[col] = req
            total_exact_assigned += req
        elif base in obj.color_special_min:
            min_sp[col] = obj.color_special_min[base]
            max_sp[col] = len(specials)
        else:
            min_sp[col] = 0
            max_sp[col] = len(specials)

    # If exact objectives already consume all available special nodes, other colors must take 0!
    if specials and total_exact_assigned == len(specials):
        for col in endpoints:
            base = col.split("_")[0]
            if base not in obj.color_special_exact and base not in obj.color_special_min:
                max_sp[col] = 0

    # If all special nodes are required to be visited (or exact rules sum to all specials), enforce every non-blocked cell
    all_cells_must_fill = require_all_white and (
        require_all_special or not specials or total_exact_assigned == len(specials)
    )

    # Order colors: shortest Manhattan distance & most constrained first
    def color_priority(col: str) -> tuple[int, int]:
        (r1, c1), (r2, c2) = endpoints[col]
        dist = abs(r1 - r2) + abs(c1 - c2)
        constrained = 0 if max_sp[col] == 0 else (1 if min_sp[col] > 0 else 2)
        return (constrained, dist)

    order = sorted(endpoints.keys(), key=color_priority)

    grid: list[list[str | None]] = [[None] * C for _ in range(R)]
    for br, bc in blocked:
        grid[br][bc] = "__BLOCK__"
    for col, (s, e) in endpoints.items():
        grid[s[0]][s[1]] = col
        grid[e[0]][e[1]] = col

    solutions: list[dict[str, list[tuple[int, int]]]] = []
    paths: dict[str, list[tuple[int, int]]] = {}
    deadline = time.perf_counter() + time_limit_s
    timed_out = False

    def has_dead_end(cur_pos: tuple[int, int], target_pos: tuple[int, int], rem_cols: list[str]) -> bool:
        active = {cur_pos, target_pos}
        for rc in rem_cols:
            active.add(endpoints[rc][0])
            active.add(endpoints[rc][1])

        if require_all_white:
            for r in range(R):
                for c in range(C):
                    if grid[r][c] is not None:
                        continue
                    # Only enforce degree>=2 on cells that MUST be visited
                    if not all_cells_must_fill and (r, c) in specials:
                        continue
                    deg = 0
                    for dr, dc in DIRS:
                        nr, nc = r + dr, c + dc
                        if 0 <= nr < R and 0 <= nc < C and (grid[nr][nc] is None or (nr, nc) in active):
                            deg += 1
                    if deg < 2:
                        return True

        # BFS reachability for current and remaining color pairs
        for s, t in [(cur_pos, target_pos)] + [endpoints[rc] for rc in rem_cols]:
            q = [s]
            seen = {s}
            found = False
            while q:
                r, c = q.pop()
                for dr, dc in DIRS:
                    nr, nc = r + dr, c + dc
                    if 0 <= nr < R and 0 <= nc < C:
                        if (nr, nc) == t:
                            found = True
                            break
                        if grid[nr][nc] is None and (nr, nc) not in seen:
                            seen.add((nr, nc))
                            q.append((nr, nc))
                if found:
                    break
            if not found:
                return True
        return False

    def bt_color(ci: int) -> None:
        nonlocal timed_out
        if len(solutions) >= max_solutions or timed_out:
            return
        if time.perf_counter() > deadline:
            timed_out = True
            return

        if ci == len(order):
            if require_all_white:
                for wr, wc in board.white_nodes:
                    if grid[wr][wc] is None:
                        return
            if require_all_special:
                for sr, sc in specials:
                    if grid[sr][sc] is None:
                        return
            if straight_special:
                for p in paths.values():
                    for idx, pt in enumerate(p):
                        if pt in specials and not _is_straight(p, idx):
                            return
            solutions.append({k: list(v) for k, v in paths.items()})
            return

        col = order[ci]
        start, target = endpoints[col]
        rem = order[ci + 1 :]
        cur_path = [start]
        lo_sp = min_sp[col]
        hi_sp = max_sp[col]

        def dfs(r: int, c: int, sp_cnt: int) -> None:
            nonlocal timed_out
            if len(solutions) >= max_solutions or timed_out:
                return
            if time.perf_counter() > deadline:
                timed_out = True
                return

            # Try target move first if adjacent & special constraint satisfied
            cand_dirs = sorted(
                DIRS,
                key=lambda d: abs((r + d[0]) - target[0]) + abs((c + d[1]) - target[1]),
            )
            for dr, dc in cand_dirs:
                nr, nc = r + dr, c + dc
                if not (0 <= nr < R and 0 <= nc < C):
                    continue

                if (nr, nc) == target:
                    if not (lo_sp <= sp_cnt <= hi_sp):
                        continue
                    # Straight check if previous cell was special
                    if straight_special and len(cur_path) >= 2 and cur_path[-1] in specials:
                        r0, c0 = cur_path[-2]
                        if not ((r0 == r == nr) or (c0 == c == nc)):
                            continue
                    cur_path.append(target)
                    paths[col] = cur_path
                    if ci + 1 < len(order):
                        nxt = order[ci + 1]
                        if not has_dead_end(endpoints[nxt][0], endpoints[nxt][1], order[ci + 2 :]):
                            bt_color(ci + 1)
                    else:
                        bt_color(ci + 1)
                    cur_path.pop()
                    continue

                if grid[nr][nc] is not None:
                    continue

                if straight_special and len(cur_path) >= 2 and cur_path[-1] in specials:
                    r0, c0 = cur_path[-2]
                    if not ((r0 == r == nr) or (c0 == c == nc)):
                        continue

                nsp = sp_cnt + (1 if (nr, nc) in specials else 0)
                if nsp > hi_sp:
                    continue

                grid[nr][nc] = col
                cur_path.append((nr, nc))
                if not has_dead_end((nr, nc), target, rem):
                    dfs(nr, nc, nsp)
                cur_path.pop()
                grid[nr][nc] = None

        dfs(start[0], start[1], 0)

    bt_color(0)
    return solutions


def solve_puzzle_from_screen(
    image_bgr: np.ndarray,
    ocr: OcrEngine,
    origin_x: int = 0,
    origin_y: int = 0,
) -> tuple[SolvedPuzzle | None, str]:
    """Full end-to-end visual solver: Screen -> Board CV -> OCR Objectives -> Exact 3-Star Solution."""
    t0 = time.perf_counter()

    board = detect_board(image_bgr, origin_x=origin_x, origin_y=origin_y)
    if board is None:
        return None, "Không phát hiện được bàn cờ Thuật Pháp (hãy mở màn 术法训练 và bấm Reset trước)"

    objectives = parse_objectives_from_screen(image_bgr, ocr)
    logger.info(
        "Detected %dx%d board: endpoints=%s specials=%s whites=%d blocked=%d obj=%s",
        board.rows,
        board.cols,
        list(board.endpoints.keys()),
        board.special_nodes,
        len(board.white_nodes),
        len(board.blocked_nodes),
        objectives,
    )

    # Multi-tier solver passes: cleanest 3-star straight-Bagua first -> 3-star with turns -> relaxed fallback
    passes = [
        ("3 sao (chuẩn thẳng Bát Quái)", True, objectives.require_all_white, objectives.require_all_special, True, 1.8),
        ("3 sao (đầy đủ mục tiêu)", True, objectives.require_all_white, objectives.require_all_special, False, 2.5),
        ("Qua màn (nới nút Bát Quái)", False, objectives.require_all_white, False, False, 2.0),
    ]

    chosen: dict[str, list[tuple[int, int]]] | None = None
    stars_ok = False
    pass_label = ""

    for label, is_3star, req_w, req_s, straight_sp, budget in passes:
        use_obj = objectives if is_3star else PuzzleObjectives(require_all_white=req_w)
        sols = _solve_pass(
            board,
            use_obj,
            require_all_white=req_w,
            require_all_special=req_s,
            straight_special=straight_sp,
            time_limit_s=budget,
            max_solutions=10,
        )
        if sols:
            chosen = min(sols, key=lambda s: sum(_count_turns(p) for p in s.values()))
            stars_ok = is_3star
            pass_label = label
            break

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    if chosen is None:
        return None, f"Chưa tìm được đường nối ({board.rows}×{board.cols}, {len(board.endpoints)} màu). Hãy thử bấm Reset (重置) trong game rồi nhấn F6 lại."

    paths_xy: dict[str, list[tuple[float, float]]] = {}
    for col, rc_list in chosen.items():
        paths_xy[col] = [(board.col_xs[c], board.row_ys[r]) for r, c in rc_list]

    special_xy = [(board.col_xs[c], board.row_ys[r]) for r, c in sorted(board.special_nodes)]

    summary = f"Giải {pass_label} • {board.rows}×{board.cols} ({len(board.endpoints)} màu) • {elapsed_ms/1000:.2f}s"
    return (
        SolvedPuzzle(
            board=board,
            objectives=objectives,
            paths_xy=paths_xy,
            paths_rc=chosen,
            special_xy=special_xy,
            color_rgb=board.color_rgb,
            stars_satisfied=stars_ok,
            summary=summary,
            elapsed_ms=elapsed_ms,
        ),
        summary,
    )
