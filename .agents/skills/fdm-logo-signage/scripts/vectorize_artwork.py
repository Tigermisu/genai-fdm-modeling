#!/usr/bin/env python3
"""
vectorize_artwork.py — Zero-Dependency Multi-Color Raster-to-OpenSCAD Vectorizer

Converts raster business logos, emblems, icons, and multi-color signage artwork
(JPG, PNG, BMP, WEBP, TIFF) into smooth, corner-preserving, sub-pixel 2D OpenSCAD
polygons with automatic outer/hole counter nesting and enclosed-pocket detection.

Requires ONLY Python 3 standard library (+ macOS `sips` or ImageMagick `magick`
when decoding compressed JPG/PNG/WEBP inputs).

Modes:
  1. Inspect artwork palette, scale, & connected components (run BEFORE scoping):
     python3 vectorize_artwork.py --inspect logo.jpg --target-width 600

  2. Extract sub-pixel multi-color vectors + OpenSCAD data + 2-panel overlay PNG:
     python3 vectorize_artwork.py --extract logo.jpg \
       --target-width 600 \
       --colors "teal:#0B6D7D" "purple:#78529D" \
       --out-dir <project>/scratch
"""

import argparse
import collections
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib


def decode_image_to_rgb(image_path):
    """Decode any raster image into (W, H, rows_rgb) using BMP or sips/magick."""
    ext = os.path.splitext(image_path)[1].lower()
    tmp_bmp = None
    bmp_path = image_path
    try:
        if ext != ".bmp":
            fd, tmp_bmp = tempfile.mkstemp(suffix=".bmp")
            os.close(fd)
            if shutil.which("sips"):
                subprocess.check_call(
                    ["sips", "-s", "format", "bmp", image_path, "--out", tmp_bmp],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            elif shutil.which("magick"):
                subprocess.check_call(
                    ["magick", image_path, f"BMP3:{tmp_bmp}"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                raise RuntimeError(
                    "Cannot decode compressed image without `sips` (macOS) or `magick`."
                )
            bmp_path = tmp_bmp

        with open(bmp_path, "rb") as f:
            data = f.read()

        if data[:2] != b"BM":
            raise ValueError(f"Unsupported BMP header in {bmp_path}")

        bf_off = struct.unpack_from("<I", data, 10)[0]
        _, bi_w, bi_h, _, bpp_bits, bi_comp = struct.unpack_from("<IiiHHI", data, 14)
        if bi_comp not in (0, 3) or bpp_bits not in (24, 32):
            raise ValueError(f"Unsupported BMP format: {bpp_bits}-bit, comp={bi_comp}")

        w, h = abs(bi_w), abs(bi_h)
        top_down = bi_h < 0
        bpp = bpp_bits // 8
        stride = ((w * bpp_bits + 31) // 32) * 4

        rows = []
        for y in range(h):
            sy = y if top_down else (h - 1 - y)
            off = bf_off + sy * stride
            row = []
            for x in range(w):
                p = off + x * bpp
                b, g, r = data[p], data[p + 1], data[p + 2]
                if bpp == 4:
                    a = data[p + 3] / 255.0
                    r = int(round(r * a + 255.0 * (1.0 - a)))
                    g = int(round(g * a + 255.0 * (1.0 - a)))
                    b = int(round(b * a + 255.0 * (1.0 - a)))
                row.append((r, g, b))
            rows.append(row)
        return w, h, rows
    finally:
        if tmp_bmp and os.path.exists(tmp_bmp):
            try:
                os.remove(tmp_bmp)
            except OSError:
                pass


def save_png_rgb(path, w, h, rgb_rows):
    """Write a lossless 24-bit RGB PNG using only Python stdlib `zlib` + `struct`."""
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for r, g, b in rgb_rows[y]:
            raw.extend((r, g, b))

    def chunk(tag, payload):
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + chunk(b"IEND", b"")
    )
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)


def parse_hex_rgb(hex_str):
    s = hex_str.strip().lstrip("#")
    if len(s) != 6:
        raise ValueError(f"Expected 6-digit hex color, got '{hex_str}'")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def rgb_to_hex(rgb):
    return f"#{int(rgb[0]):02X}{int(rgb[1]):02X}{int(rgb[2]):02X}"


def detect_background_rgb(w, h, rows):
    """Estimate canvas background RGB from border median."""
    border_px = []
    for x in range(w):
        border_px.append(rows[0][x])
        border_px.append(rows[h - 1][x])
    for y in range(1, h - 1):
        border_px.append(rows[y][0])
        border_px.append(rows[y][w - 1])
    rs = sorted(p[0] for p in border_px)
    gs = sorted(p[1] for p in border_px)
    bs = sorted(p[2] for p in border_px)
    m = len(border_px) // 2
    return (rs[m], gs[m], bs[m])


def auto_discover_palette(w, h, rows, bg_rgb, max_colors=4):
    """Discover dominant saturated/dark foreground ink colors away from anti-aliased edges."""
    # Sample interior pixels (low 3x3 gradient) that differ strongly from background
    core_samples = []
    for y in range(1, h - 1, 2):
        r_prev, r_cur, r_nxt = rows[y - 1], rows[y], rows[y + 1]
        for x in range(1, w - 1, 2):
            c = r_cur[x]
            dist_bg = math.sqrt(sum((c[k] - bg_rgb[k]) ** 2 for k in range(3)))
            if dist_bg < 65.0:
                continue
            # Check local uniformity to reject 50% anti-aliased transition pixels
            nb_diff = max(
                abs(c[0] - r_cur[x - 1][0]) + abs(c[1] - r_cur[x - 1][1]) + abs(c[2] - r_cur[x - 1][2]),
                abs(c[0] - r_cur[x + 1][0]) + abs(c[1] - r_cur[x + 1][1]) + abs(c[2] - r_cur[x + 1][2]),
                abs(c[0] - r_prev[x][0]) + abs(c[1] - r_prev[x][1]) + abs(c[2] - r_prev[x][2]),
                abs(c[0] - r_nxt[x][0]) + abs(c[1] - r_nxt[x][1]) + abs(c[2] - r_nxt[x][2]),
            )
            if nb_diff <= 30:
                core_samples.append(c)

    if not core_samples:
        return []

    # Quantize into 16-level RGB buckets and merge buckets within Euclidean RGB distance 48
    buckets = collections.Counter((r // 16, g // 16, b // 16) for r, g, b in core_samples)
    centers = []
    for ( qr, qg, qb ), cnt in buckets.most_common(60):
        rep = (qr * 16 + 8, qg * 16 + 8, qb * 16 + 8)
        if all(math.sqrt(sum((rep[k] - ex[0][k]) ** 2 for k in range(3))) > 52.0 for ex in centers):
            centers.append([rep, cnt])
        if len(centers) >= max_colors:
            break

    # Refine each center by component-wise median of assigned core_samples
    refined = []
    for idx in range(len(centers)):
        assigned = [
            s for s in core_samples
            if min(range(len(centers)), key=lambda j: sum((s[k] - centers[j][0][k]) ** 2 for k in range(3))) == idx
        ]
        if len(assigned) >= 20:
            rs = sorted(p[0] for p in assigned)
            gs = sorted(p[1] for p in assigned)
            bs = sorted(p[2] for p in assigned)
            m = len(assigned) // 2
            refined.append(((rs[m], gs[m], bs[m]), len(assigned)))
    refined.sort(key=lambda item: -item[1])
    return refined


def unmix_multi_color(w, h, rows, bg_rgb, fg_rgbs):
    """
    Projected Non-Negative Least Squares (NNLS) spectral unmixing for N >= 1 ink colors
    blended over `bg_rgb`. Cached by unique RGB triplet for < 0.2s execution.
    Returns list of N 2D float fields `alphas[k][y][x]` in [0.0, 1.0].
    """
    n_c = len(fg_rgbs)
    deltas = [
        (float(bg_rgb[0] - c[0]), float(bg_rgb[1] - c[1]), float(bg_rgb[2] - c[2]))
        for c in fg_rgbs
    ]
    gram = [
        [sum(deltas[i][m] * deltas[j][m] for m in range(3)) for j in range(n_c)]
        for i in range(n_c)
    ]
    diag = [max(1e-6, gram[i][i]) for i in range(n_c)]

    cache = {}

    def solve_pixel(rgb):
        v = (float(bg_rgb[0] - rgb[0]), float(bg_rgb[1] - rgb[1]), float(bg_rgb[2] - rgb[2]))
        rhs = [v[0] * d[0] + v[1] * d[1] + v[2] * d[2] for d in deltas]
        if all(b <= 0.0 for b in rhs):
            return (0.0,) * n_c
        if n_c == 1:
            return (min(1.0, max(0.0, rhs[0] / diag[0])),)
        if n_c == 2:
            det = gram[0][0] * gram[1][1] - gram[0][1] * gram[1][0]
            if det > 1e-6:
                a0 = (gram[1][1] * rhs[0] - gram[0][1] * rhs[1]) / det
                a1 = (gram[0][0] * rhs[1] - gram[0][1] * rhs[0]) / det
                if a0 >= 0.0 and a1 >= 0.0:
                    return (min(1.0, a0), min(1.0, a1))
                if a0 < 0.0 and a1 < 0.0:
                    return (0.0, 0.0)
                if a0 < 0.0:
                    return (0.0, min(1.0, max(0.0, rhs[1] / diag[1])))
                return (min(1.0, max(0.0, rhs[0] / diag[0])), 0.0)

        # General N >= 3 Gauss-Seidel NNLS (10 iterations)
        a = [0.0] * n_c
        for _ in range(10):
            for i in range(n_c):
                r_i = rhs[i] - sum(gram[i][j] * a[j] for j in range(n_c) if j != i)
                a[i] = max(0.0, min(1.15, r_i / diag[i]))
        return tuple(min(1.0, x) for x in a)

    fields = [[[0.0] * w for _ in range(h)] for _ in range(n_c)]
    for y in range(h):
        row = rows[y]
        for x in range(w):
            px = row[x]
            ans = cache.get(px)
            if ans is None:
                ans = solve_pixel(px)
                cache[px] = ans
            for k in range(n_c):
                fields[k][y][x] = ans[k]
    return fields


def gaussian_blur_2d(field, w, h, sigma=0.55):
    if sigma <= 0.0:
        return field
    rad = max(1, int(math.ceil(3.0 * sigma)))
    weights = [math.exp(-0.5 * (i / sigma) ** 2) for i in range(-rad, rad + 1)]
    wsum = sum(weights)
    weights = [wt / wsum for wt in weights]
    tmp = [[0.0] * w for _ in range(h)]
    for y in range(h):
        src, dst = field[y], tmp[y]
        for x in range(w):
            s = 0.0
            for k, wt in enumerate(weights):
                s += src[min(w - 1, max(0, x + k - rad))] * wt
            dst[x] = s
    out = [[0.0] * w for _ in range(h)]
    for y in range(h):
        dst = out[y]
        for x in range(w):
            s = 0.0
            for k, wt in enumerate(weights):
                s += tmp[min(h - 1, max(0, y + k - rad))][x] * wt
            dst[x] = s
    return out


def marching_squares(field, w, h, iso=0.46, x0=0, y0=0, x1=None, y1=None):
    """Extract closed oriented sub-pixel loops (CCW outer / CW holes after Y-flip)."""
    if x1 is None:
        x1 = w - 1
    if y1 is None:
        y1 = h - 1
    rw = (x1 - x0 + 1) + 2
    rh = (y1 - y0 + 1) + 2
    g = [[0.0] * rw for _ in range(rh)]
    for j in range(y1 - y0 + 1):
        srow = field[y0 + j]
        drow = g[j + 1]
        for i in range(x1 - x0 + 1):
            drow[i + 1] = srow[x0 + i]

    adj = collections.defaultdict(list)
    pts_map = {}

    def edge_pt(i, j, eid, va, vb):
        denom = vb - va
        t = 0.5 if abs(denom) < 1e-9 else max(0.001, min(0.999, (iso - va) / denom))
        if eid == 0:
            px, py, key = (x0 - 1 + i + t) + 0.5, (y0 - 1 + j) + 0.5, (0, i, j)
        elif eid == 1:
            px, py, key = (x0 - 1 + i + 1) + 0.5, (y0 - 1 + j + t) + 0.5, (1, i + 1, j)
        elif eid == 2:
            px, py, key = (x0 - 1 + i + t) + 0.5, (y0 - 1 + j + 1) + 0.5, (0, i, j + 1)
        else:
            px, py, key = (x0 - 1 + i) + 0.5, (y0 - 1 + j + t) + 0.5, (1, i, j)
        pts_map[key] = (px, py)
        return key

    for j in range(rh - 1):
        r0, r1 = g[j], g[j + 1]
        for i in range(rw - 1):
            v0, v1, v2, v3 = r0[i], r0[i + 1], r1[i + 1], r1[i]
            idx = (1 if v0 >= iso else 0) | (2 if v1 >= iso else 0) | (4 if v2 >= iso else 0) | (8 if v3 >= iso else 0)
            if idx in (0, 15):
                continue
            pt = lambda: edge_pt(i, j, 0, v0, v1)
            pr = lambda: edge_pt(i, j, 1, v1, v2)
            pb = lambda: edge_pt(i, j, 2, v3, v2)
            pl = lambda: edge_pt(i, j, 3, v0, v3)

            if idx == 1:    segs = [(pl(), pt())]
            elif idx == 2:  segs = [(pt(), pr())]
            elif idx == 3:  segs = [(pl(), pr())]
            elif idx == 4:  segs = [(pr(), pb())]
            elif idx == 5:
                c = 0.25 * (v0 + v1 + v2 + v3)
                segs = [(pl(), pb()), (pr(), pt())] if c >= iso else [(pl(), pt()), (pr(), pb())]
            elif idx == 6:  segs = [(pt(), pb())]
            elif idx == 7:  segs = [(pl(), pb())]
            elif idx == 8:  segs = [(pb(), pl())]
            elif idx == 9:  segs = [(pb(), pt())]
            elif idx == 10:
                c = 0.25 * (v0 + v1 + v2 + v3)
                segs = [(pt(), pl()), (pb(), pr())] if c >= iso else [(pt(), pr()), (pb(), pl())]
            elif idx == 11: segs = [(pb(), pr())]
            elif idx == 12: segs = [(pr(), pl())]
            elif idx == 13: segs = [(pr(), pt())]
            else:           segs = [(pt(), pl())]

            for a, b in segs:
                adj[a].append(b)

    loops = []
    visited = set()
    for sk in list(adj.keys()):
        for nk in adj[sk]:
            if (sk, nk) in visited:
                continue
            lp = [pts_map[sk]]
            visited.add((sk, nk))
            cur = nk
            while cur != sk:
                lp.append(pts_map[cur])
                chosen = next((c for c in adj.get(cur, []) if (cur, c) not in visited), None)
                if chosen is None:
                    break
                visited.add((cur, chosen))
                cur = chosen
            if len(lp) >= 4:
                loops.append(lp)
    return loops


def polygon_signed_area(pts):
    n = len(pts)
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))


def point_in_poly(px, py, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > py) != (y2 > py):
            if px < x1 + (py - y1) * (x2 - x1) / (y2 - y1):
                inside = not inside
    return inside


def smooth_loop_taubin(pts, passes=8, lam=0.45, mu=-0.47, corner_deg=55.0):
    """Zero-shrinkage Taubin curve smoothing with corner pinning."""
    n = len(pts)
    if n < 6 or passes <= 0:
        return pts
    cos_th = math.cos(math.radians(corner_deg))
    stride = min(3, max(1, n // 8))
    pinned = [False] * n
    for i in range(n):
        pm, p0, pp = pts[(i - stride) % n], pts[i], pts[(i + stride) % n]
        ux, uy = p0[0] - pm[0], p0[1] - pm[1]
        vx, vy = pp[0] - p0[0], pp[1] - p0[1]
        lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
        if lu > 1e-6 and lv > 1e-6 and (ux * vx + uy * vy) / (lu * lv) < cos_th:
            pinned[i] = True

    cur = list(pts)
    for _ in range(passes):
        for factor in (lam, mu):
            nxt = [None] * n
            for i in range(n):
                w_i = 0.15 if pinned[i] else 1.0
                pm, p0, pp = cur[(i - 1) % n], cur[i], cur[(i + 1) % n]
                lx = 0.5 * (pm[0] + pp[0]) - p0[0]
                ly = 0.5 * (pm[1] + pp[1]) - p0[1]
                nxt[i] = (p0[0] + factor * w_i * lx, p0[1] + factor * w_i * ly)
            cur = nxt
    return cur


def rdp_closed(pts, eps=0.07):
    if len(pts) <= 6 or eps <= 0:
        return pts

    def rdp_open(seq):
        if len(seq) <= 2:
            return seq
        x1, y1 = seq[0]
        x2, y2 = seq[-1]
        dx, dy = x2 - x1, y2 - y1
        l2 = dx * dx + dy * dy
        best_d, best_i = -1.0, -1
        for i in range(1, len(seq) - 1):
            px, py = seq[i]
            t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
            d = math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))
            if d > best_d:
                best_d, best_i = d, i
        if best_d > eps:
            return rdp_open(seq[: best_i + 1])[:-1] + rdp_open(seq[best_i:])
        return [seq[0], seq[-1]]

    i0 = min(range(len(pts)), key=lambda i: (pts[i][0], pts[i][1]))
    i1 = max(range(len(pts)), key=lambda i: (pts[i][0], pts[i][1]))
    if i0 == i1:
        i1 = (i0 + len(pts) // 2) % len(pts)
    if i0 > i1:
        i0, i1 = i1, i0
    res = rdp_open(pts[i0 : i1 + 1])[:-1] + rdp_open(pts[i1:] + pts[: i0 + 1])[:-1]
    return res if len(res) >= 3 else pts[:3]


def nest_outer_and_holes(loops_mm, min_area=1.5):
    """Group CCW outer contours (`area > 0`) with their direct CW interior holes (`area < 0`)."""
    outers = []
    holes = []
    for pts in loops_mm:
        area = polygon_signed_area(pts)
        if abs(area) < min_area:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        rec = {
            "pts": pts,
            "area": round(area, 2),
            "bbox": [round(min(xs), 3), round(min(ys), 3), round(max(xs), 3), round(max(ys), 3)],
            "holes": [],
        }
        if area > 0:
            outers.append(rec)
        else:
            holes.append(rec)

    # Assign each hole to the smallest-area enclosing outer polygon
    outers_by_area = sorted(outers, key=lambda d: d["area"])
    for h_rec in holes:
        hx, hy = h_rec["pts"][0]
        for o_rec in outers_by_area:
            b = o_rec["bbox"]
            if b[0] <= hx <= b[2] and b[1] <= hy <= b[3] and point_in_poly(hx, hy, o_rec["pts"]):
                o_rec["holes"].append(list(reversed(h_rec["pts"])))  # CCW for OpenSCAD difference()
                break

    outers.sort(key=lambda d: d["bbox"][0])
    return outers


def run_inspect(args):
    w, h, rows = decode_image_to_rgb(args.image)
    bg_rgb = parse_hex_rgb(args.bg) if args.bg else detect_background_rgb(w, h, rows)
    discovered = auto_discover_palette(w, h, rows, bg_rgb, max_colors=args.max_colors)

    # Content tight bbox (pixels differing from bg by > 40 Euclidean RGB)
    min_x, max_x, min_y, max_y = w, 0, h, 0
    for y in range(h):
        row = rows[y]
        for x in range(w):
            c = row[x]
            if (c[0] - bg_rgb[0]) ** 2 + (c[1] - bg_rgb[1]) ** 2 + (c[2] - bg_rgb[2]) ** 2 > 1600:
                if x < min_x: min_x = x
                if x > max_x: max_x = x
                if y < min_y: min_y = y
                if y > max_y: max_y = y

    cw = max(1, max_x - min_x + 1)
    ch = max(1, max_y - min_y + 1)
    scale = args.target_width / cw

    print(f"# Artwork Inspection: `{os.path.basename(args.image)}`")
    print(f"- **Canvas**: `{w} x {h} px` | **Content BBox**: `x=[{min_x}..{max_x}] ({cw} px)`, `y=[{min_y}..{max_y}] ({ch} px)`")
    print(f"- **Target Scale (`{args.target_width:g} mm` wide)**: `{scale:.5f} mm/px` -> Assembled Height = **`{ch * scale:.2f} mm`**")
    print(f"- **Detected Background**: `{rgb_to_hex(bg_rgb)}` `RGB{bg_rgb}`")
    print(f"- **Auto-Discovered Foreground Ink Colors ({len(discovered)})**:")
    for idx, (col, cnt) in enumerate(discovered, 1):
        print(f"  {idx}. `{rgb_to_hex(col)}` `RGB{col}` (core interior samples: {cnt})")

    if discovered:
        fg_rgbs = [c for c, _ in discovered]
        fields = unmix_multi_color(w, h, rows, bg_rgb, fg_rgbs)
        cx_px = 0.5 * (min_x + max_x + 1)
        cy_px = 0.5 * (min_y + max_y + 1)
        for idx, (col, _) in enumerate(discovered):
            blurred = gaussian_blur_2d(fields[idx], w, h, sigma=0.55)
            lps = marching_squares(blurred, w, h, iso=0.45)
            lps_mm = [[((x - cx_px) * scale, (cy_px - y) * scale) for x, y in lp] for lp in lps]
            shapes = nest_outer_and_holes(lps_mm, min_area=2.0)
            oversized = [s for s in shapes if (s["bbox"][2] - s["bbox"][0]) > 235.5 or (s["bbox"][3] - s["bbox"][1]) > 256.0]
            print(f"\n## Color {idx + 1} (`{rgb_to_hex(col)}`): {len(shapes)} solid shapes ({sum(len(s['holes']) for s in shapes)} interior holes)")
            if oversized:
                print(f"  - ⚠️ **{len(oversized)} oversized shape(s) exceed Bambu Lab X2D 235.5x256 mm envelope** (plan puzzle dovetail splits!):")
            for s_i, s in enumerate(shapes[:25], 1):
                b = s["bbox"]
                sw, sh = b[2] - b[0], b[3] - b[1]
                tag = " [OVERSIZED >235.5mm]" if sw > 235.5 or sh > 256.0 else ""
                print(f"  - Shape #{s_i:2d}: `{sw:6.1f} x {sh:5.1f} mm` | x=`[{b[0]:6.1f}, {b[2]:6.1f}]` y=`[{b[1]:6.1f}, {b[3]:6.1f}]` | holes={len(s['holes'])}{tag}")

        # Enclosed background-colored pockets check (foreground white inlays vs letter counters!)
        bg_field = [[max(0.0, 1.0 - sum(fields[k][y][x] for k in range(len(fg_rgbs)))) for x in range(w)] for y in range(h)]
        bg_blur = gaussian_blur_2d(bg_field, w, h, sigma=0.55)
        w_loops = marching_squares(bg_blur, w, h, iso=0.52)
        enclosed = []
        for lp in w_loops:
            pxs = [p[0] for p in lp]
            pys = [p[1] for p in lp]
            if min(pxs) <= 1.5 or min(pys) <= 1.5 or max(pxs) >= w - 1.5 or max(pys) >= h - 1.5:
                continue
            pmm = [((x - cx_px) * scale, (cy_px - y) * scale) for x, y in lp]
            area = polygon_signed_area(pmm)
            if area >= 6.0:
                xs = [p[0] for p in pmm]
                ys = [p[1] for p in pmm]
                enclosed.append((area, min(xs), min(ys), max(xs), max(ys)))
        enclosed.sort(key=lambda t: -t[0])
        print(f"\n## Enclosed Background-Colored Pockets (`touches_border = False`, count={len(enclosed)})")
        print("  *(Review with user: large pockets bounded by multi-color outlines are often FOREGROUND inlays [e.g. white teeth/eyes/shields], while small pockets inside letters are open counters!)*")
        for p_i, (area, bx0, by0, bx1, by1) in enumerate(enclosed[:20], 1):
            print(f"  - Pocket #{p_i:2d}: area=`{area:8.1f} mm²` | `{bx1 - bx0:6.1f} x {by1 - by0:5.1f} mm` | x=`[{bx0:6.1f}, {bx1:6.1f}]` y=`[{by0:6.1f}, {by1:6.1f}]`")


def run_extract(args):
    w, h, rows = decode_image_to_rgb(args.image)
    bg_rgb = parse_hex_rgb(args.bg) if args.bg else detect_background_rgb(w, h, rows)

    color_specs = []
    if args.colors:
        for spec in args.colors:
            if ":" in spec:
                cname, chex = spec.split(":", 1)
            else:
                cname, chex = f"color_{len(color_specs)+1}", spec
            color_specs.append((cname.strip(), parse_hex_rgb(chex)))
    else:
        for idx, (col, _) in enumerate(auto_discover_palette(w, h, rows, bg_rgb, max_colors=args.max_colors), 1):
            color_specs.append((f"color_{idx}", col))

    if not color_specs:
        raise RuntimeError("No foreground colors found; pass `--colors name:#RRGGBB`.")

    # Compute content bbox
    min_x, max_x, min_y, max_y = w, 0, h, 0
    for y in range(h):
        row = rows[y]
        for x in range(w):
            c = row[x]
            if (c[0] - bg_rgb[0]) ** 2 + (c[1] - bg_rgb[1]) ** 2 + (c[2] - bg_rgb[2]) ** 2 > 1600:
                if x < min_x: min_x = x
                if x > max_x: max_x = x
                if y < min_y: min_y = y
                if y > max_y: max_y = y

    cw = max(1, max_x - min_x + 1)
    scale = args.target_width / cw
    cx_px = 0.5 * (min_x + max_x + 1)
    cy_px = 0.5 * (min_y + max_y + 1)

    fg_rgbs = [c for _, c in color_specs]
    raw_fields = unmix_multi_color(w, h, rows, bg_rgb, fg_rgbs)

    def px_loop_to_mm(lp, passes, rdp_eps):
        pmm = [((x - cx_px) * scale, (cy_px - y) * scale) for x, y in lp]
        sm = smooth_loop_taubin(pmm, passes=passes)
        simp = rdp_closed(sm, eps=rdp_eps)
        return [(round(x, 3), round(y, 3)) for x, y in simp]

    extracted_groups = {}
    blurred_fields = []
    for idx, (cname, crgb) in enumerate(color_specs):
        bfield = gaussian_blur_2d(raw_fields[idx], w, h, sigma=args.sigma)
        blurred_fields.append(bfield)
        lps_px = marching_squares(bfield, w, h, iso=args.iso)
        lps_mm = [px_loop_to_mm(lp, args.smooth_passes, args.rdp_eps) for lp in lps_px]
        shapes = nest_outer_and_holes(lps_mm, min_area=args.min_area)
        extracted_groups[cname] = {
            "color_hex": rgb_to_hex(crgb),
            "color_rgb": list(crgb),
            "shapes": shapes,
        }

    # Enclosed background-colored pockets (candidate foreground white inlays)
    bg_field = [[max(0.0, 1.0 - sum(blurred_fields[k][y][x] for k in range(len(fg_rgbs)))) for x in range(w)] for y in range(h)]
    w_loops_px = marching_squares(bg_field, w, h, iso=0.52)
    enclosed_pockets = []
    for lp in w_loops_px:
        pxs = [p[0] for p in lp]
        pys = [p[1] for p in lp]
        if min(pxs) <= 1.5 or min(pys) <= 1.5 or max(pxs) >= w - 1.5 or max(pys) >= h - 1.5:
            continue
        pmm = px_loop_to_mm(lp, args.smooth_passes, args.rdp_eps)
        area = polygon_signed_area(pmm)
        if area >= args.min_pocket_area:
            xs = [p[0] for p in pmm]
            ys = [p[1] for p in pmm]
            enclosed_pockets.append({
                "pts": pmm,
                "area": round(area, 2),
                "bbox": [round(min(xs), 3), round(min(ys), 3), round(max(xs), 3), round(max(ys), 3)],
            })
    enclosed_pockets.sort(key=lambda d: d["bbox"][0])

    os.makedirs(args.out_dir, exist_ok=True)
    out_json = os.path.join(args.out_dir, f"{args.prefix}_vectors.json")
    out_scad = os.path.join(args.out_dir, f"{args.prefix}_polygons.scad")
    out_png  = os.path.join(args.out_dir, f"{args.prefix}_overlay_check.png")

    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({
            "source_image": os.path.abspath(args.image),
            "target_width_mm": args.target_width,
            "scale_mm_per_px": scale,
            "background_hex": rgb_to_hex(bg_rgb),
            "groups": extracted_groups,
            "enclosed_pockets": enclosed_pockets,
        }, f, indent=2)

    # Emit ready-to-use OpenSCAD polygon definitions
    def fmt_pts(pts):
        return "[" + ", ".join(f"[{x:.3f},{y:.3f}]" for x, y in pts) + "]"

    scad_lines = [
        f"// Auto-generated by vectorize_artwork.py from {os.path.basename(args.image)}",
        f"// Reference width datum: {args.target_width:g} mm ({scale:.6f} mm/px)",
        "",
    ]
    for cname, ginfo in extracted_groups.items():
        safe = "".join(ch if ch.isalnum() else "_" for ch in cname).upper()
        for s_i, s in enumerate(ginfo["shapes"]):
            scad_lines.append(f"PTS_{safe}_{s_i:02d}_OUT = {fmt_pts(s['pts'])};")
            for h_i, hp in enumerate(s["holes"]):
                scad_lines.append(f"PTS_{safe}_{s_i:02d}_HOLE_{h_i} = {fmt_pts(hp)};")
    for p_i, pk in enumerate(enclosed_pockets):
        scad_lines.append(f"PTS_POCKET_{p_i:02d} = {fmt_pts(pk['pts'])};")

    with open(out_scad, "w", encoding="utf-8") as f:
        f.write("\n".join(scad_lines) + "\n")

    # Render 2-panel verification PNG (top = original image, bottom = vectorized shapes on neutral gray #DDE1E6)
    canvas = [[(221, 225, 230) for _ in range(w)] for _ in range(h * 2 + 8)]
    for y in range(h):
        canvas[y] = list(rows[y])
    for y in range(h, h + 8):
        canvas[y] = [(160, 165, 172)] * w

    def scan_fill(loops_mm, col_rgb):
        lps_px = [[(x / scale + cx_px, cy_px - y / scale) for x, y in lp] for lp in loops_mm]
        for y in range(h):
            yv = y + 0.5
            xs_hit = []
            for lp in lps_px:
                n = len(lp)
                for i in range(n):
                    x1, y1 = lp[i]
                    x2, y2 = lp[(i + 1) % n]
                    if (y1 <= yv < y2) or (y2 <= yv < y1):
                        xs_hit.append(x1 + (yv - y1) * (x2 - x1) / (y2 - y1))
            xs_hit.sort()
            dst_row = canvas[y + h + 8]
            for k in range(0, len(xs_hit) - 1, 2):
                xa = max(0, int(math.ceil(xs_hit[k])))
                xb = min(w - 1, int(math.floor(xs_hit[k + 1])))
                for x in range(xa, xb + 1):
                    dst_row[x] = col_rgb

    # Render enclosed candidate foreground pockets in bg_rgb first so user/agent clearly sees them against #DDE1E6 gray!
    if enclosed_pockets:
        scan_fill([pk["pts"] for pk in enclosed_pockets], bg_rgb)
    for cname, ginfo in extracted_groups.items():
        even_odd_loops = []
        for s in ginfo["shapes"]:
            even_odd_loops.append(s["pts"])
            for hp in s["holes"]:
                even_odd_loops.append(hp)
        scan_fill(even_odd_loops, tuple(ginfo["color_rgb"]))

    save_png_rgb(out_png, w, h * 2 + 8, canvas)
    print(f"✅ Extracted vectors -> {out_json}")
    print(f"✅ OpenSCAD tables   -> {out_scad}")
    print(f"✅ 2-Panel Check PNG -> {out_png} (inspect with `read_file` to confirm foreground pockets & counters!)")
    for cname, ginfo in extracted_groups.items():
        n_h = sum(len(s["holes"]) for s in ginfo["shapes"])
        print(f"   - {cname} ({ginfo['color_hex']}): {len(ginfo['shapes'])} shapes, {n_h} counter holes")
    print(f"   - Enclosed background-colored pockets (>={args.min_pocket_area:g} mm²): {len(enclosed_pockets)}")


def main():
    p = argparse.ArgumentParser(description="Multi-color sub-pixel logo vectorizer for OpenSCAD 3D signage.")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--inspect", action="store_true", help="Inspect palette, scale, oversized spans, and enclosed pockets.")
    g.add_argument("--extract", action="store_true", help="Extract sub-pixel vectors, OpenSCAD tables, and verification PNG.")
    p.add_argument("image", help="Path to input image (JPG, PNG, BMP, WEBP, TIFF).")
    p.add_argument("--target-width", type=float, default=600.0, help="Target assembled logo width in mm (default: 600.0).")
    p.add_argument("--bg", type=str, default=None, help="Explicit background hex color (auto-detected from border if omitted).")
    p.add_argument("--colors", nargs="+", default=None, help="Foreground colors as `name:#RRGGBB` (auto-discovered if omitted).")
    p.add_argument("--max-colors", type=int, default=4, help="Max auto-discovered foreground colors (default: 4).")
    p.add_argument("--sigma", type=float, default=0.50, help="Anti-aliasing / JPEG de-ringing Gaussian sigma in px (default: 0.50).")
    p.add_argument("--iso", type=float, default=0.45, help="Marching-squares coverage threshold in [0.30..0.60] (default: 0.45).")
    p.add_argument("--smooth-passes", type=int, default=8, help="Corner-preserving Taubin zero-shrinkage smoothing passes (default: 8).")
    p.add_argument("--rdp-eps", type=float, default=0.07, help="Douglas-Peucker simplification tolerance in mm (default: 0.07).")
    p.add_argument("--min-area", type=float, default=1.5, help="Minimum shape/hole area in mm^2 (default: 1.5).")
    p.add_argument("--min-pocket-area", type=float, default=50.0, help="Minimum enclosed pocket area in mm^2 for foreground inlay candidates (default: 50.0).")
    p.add_argument("--out-dir", type=str, default=".", help="Output directory for JSON, SCAD, and overlay PNG.")
    p.add_argument("--prefix", type=str, default="logo", help="Output filename prefix (default: logo).")
    args = p.parse_args()

    if args.inspect:
        run_inspect(args)
    else:
        run_extract(args)


if __name__ == "__main__":
    main()
