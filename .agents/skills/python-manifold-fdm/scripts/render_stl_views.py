#!/usr/bin/env python3
"""
render_stl_views.py — Multi-angle orthographic numpy/PIL Z-buffer renderer
for STL directories (supports both Binary and ASCII STL, including binary files
whose 80-byte header begins with 'solid').

Generates inside <target_dir>/previews/:
  - <stem>_views.png : 2x3 grid (ISO, FRONT, RIGHT, TOP, BOTTOM, X-SECTION)
                       with bounding-box dimensions, triangle count, min_z.
  - all_parts_overview.png : Scaled side-by-side overview of all parts on a
                             virtual build plate.

Usage:
  .venv/bin/python .agents/skills/python-manifold-fdm/scripts/render_stl_views.py <target_dir>
"""

import glob
import math
import os
import struct
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def load_stl_triangles(path: str) -> np.ndarray:
    """Return float32 array of shape (N, 3, 3) containing triangle vertices."""
    with open(path, "rb") as f:
        data = f.read()

    if len(data) < 15:
        raise ValueError(f"STL file too small: {path}")

    # Disambiguate binary vs ASCII: exact binary byte length check FIRST
    if len(data) >= 84:
        tri_count = struct.unpack_from("<I", data, 80)[0]
        if len(data) == 84 + 50 * tri_count:
            if tri_count == 0:
                return np.zeros((0, 3, 3), dtype=np.float32)
            dt = np.dtype([
                ("normal", "<f4", (3,)),
                ("v", "<f4", (3, 3)),
                ("attr", "<u2"),
            ])
            arr = np.frombuffer(data, dtype=dt, count=tri_count, offset=84)
            return np.array(arr["v"], dtype=np.float32)

    # ASCII STL parse
    text = data.decode("utf-8", errors="replace")
    verts = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("vertex "):
            parts = s.split()
            if len(parts) >= 4:
                verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
    if len(verts) % 3 != 0:
        verts = verts[: len(verts) - (len(verts) % 3)]
    if not verts:
        return np.zeros((0, 3, 3), dtype=np.float32)
    return np.array(verts, dtype=np.float32).reshape(-1, 3, 3)


def normalize(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def compute_view_basis(eye_dir: np.ndarray, up_hint: np.ndarray):
    fwd = normalize(eye_dir)  # points from center toward camera
    right = np.cross(up_hint, fwd)
    if np.linalg.norm(right) < 1e-8:
        right = np.cross(np.array([0.0, 1.0, 0.0]), fwd)
    right = normalize(right)
    up = normalize(np.cross(fwd, right))
    return right, up, fwd


def clip_triangles_y_ge(tris: np.ndarray, y_cut: float) -> np.ndarray:
    """Exact triangle clipping against half-space y >= y_cut (removes front half so -Y camera sees interior)."""
    y = tris[:, :, 1]
    inside = y >= y_cut - 1e-6
    n_in = inside.sum(axis=1)

    out_tris = []
    # 3 vertices inside: keep as-is
    m3 = n_in == 3
    if np.any(m3):
        out_tris.append(tris[m3])

    # 1 or 2 vertices inside: clip edge-by-edge per triangle
    for idx in np.flatnonzero((n_in == 1) | (n_in == 2)):
        pts = tris[idx]
        poly = []
        for k in range(3):
            a = pts[k]
            b = pts[(k + 1) % 3]
            a_in = a[1] >= y_cut - 1e-6
            b_in = b[1] >= y_cut - 1e-6
            if a_in:
                poly.append(a)
            if a_in != b_in:
                dy = b[1] - a[1]
                t = (y_cut - a[1]) / dy if abs(dy) > 1e-12 else 0.0
                t = max(0.0, min(1.0, float(t)))
                poly.append(a + t * (b - a))
        if len(poly) == 3:
            out_tris.append(np.array([poly], dtype=np.float32))
        elif len(poly) == 4:
            out_tris.append(np.array([[poly[0], poly[1], poly[2]], [poly[0], poly[2], poly[3]]], dtype=np.float32))

    if not out_tris:
        return np.zeros((0, 3, 3), dtype=np.float32)
    return np.concatenate(out_tris, axis=0)


def rasterize_orthographic(
    tris: np.ndarray,
    center: np.ndarray,
    span: float,
    eye_dir: np.ndarray,
    up_hint: np.ndarray,
    width: int = 420,
    height: int = 360,
    base_color=(82, 168, 120),
    bg_color=(244, 246, 249),
    clip_y_lt: float = None,
) -> Image.Image:
    """Scanline/bounding-box barycentric numpy/PIL Z-buffer rasterizer."""
    if tris.shape[0] == 0:
        return Image.new("RGB", (width, height), bg_color)

    t = tris
    if clip_y_lt is not None:
        t = clip_triangles_y_ge(t, clip_y_lt)
        if t.shape[0] == 0:
            return Image.new("RGB", (width, height), bg_color)

    right, up, fwd = compute_view_basis(eye_dir, up_hint)

    # Triangle face normals & lighting (use float64 einsum to avoid macOS Accelerate matmul warnings)
    e1 = t[:, 1, :].astype(np.float64) - t[:, 0, :].astype(np.float64)
    e2 = t[:, 2, :].astype(np.float64) - t[:, 0, :].astype(np.float64)
    normals = np.cross(e1, e2)
    nlen = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, np.maximum(nlen, 1e-12))

    # Two-light + rim shading relative to camera
    light1 = normalize(fwd * 0.65 + right * 0.45 + up * 0.60).astype(np.float64)
    light2 = normalize(fwd * 0.40 - right * 0.60 - up * 0.25).astype(np.float64)
    fwd64 = fwd.astype(np.float64)
    d1 = np.maximum(0.0, np.einsum("ij,j->i", normals, light1))
    d2 = np.maximum(0.0, np.einsum("ij,j->i", normals, light2))
    # Also subtle two-sided highlight if interior cutaway
    back_facing = np.einsum("ij,j->i", normals, fwd64) < 0
    if clip_y_lt is not None:
        d_back = np.maximum(0.0, np.einsum("ij,j->i", -normals, light1)) * 0.45
        intensity = np.where(back_facing, 0.22 + d_back, 0.26 + 0.62 * d1 + 0.22 * d2)
    else:
        intensity = 0.26 + 0.62 * d1 + 0.22 * d2
    intensity = np.clip(intensity, 0.12, 1.15)

    # Project vertices
    rel = (t - center[None, None, :]).astype(np.float64)
    px_x = np.einsum("ijk,k->ij", rel, right.astype(np.float64)).astype(np.float32)
    px_y = np.einsum("ijk,k->ij", rel, up.astype(np.float64)).astype(np.float32)
    px_z = np.einsum("ijk,k->ij", rel, fwd64).astype(np.float32)  # larger = closer to camera

    # Scale to fit viewport with 12% margin
    scale = min(width, height) * 0.84 / max(span, 1e-4)
    sx = px_x * scale + width * 0.5
    sy = -px_y * scale + height * 0.5

    # Backface cull unless cross-section
    if clip_y_lt is None:
        # Screen-space signed area (remember sy is flipped)
        area2 = (sx[:, 1] - sx[:, 0]) * (sy[:, 2] - sy[:, 0]) - (sy[:, 1] - sy[:, 0]) * (sx[:, 2] - sx[:, 0])
        vis = area2 < -1e-4  # CCW in (px_x, px_y) => negative in flipped screen coords
        # Also keep degenerate-in-screen triangles? No, skip zero-area
        sx = sx[vis]
        sy = sy[vis]
        pz = px_z[vis]
        inten = intensity[vis]
        is_bf = np.zeros(sx.shape[0], dtype=bool)
    else:
        pz = px_z
        inten = intensity
        is_bf = back_facing

    img_buf = np.full((height, width, 3), bg_color, dtype=np.uint8)
    z_buf = np.full((height, width), -1e30, dtype=np.float32)

    if sx.shape[0] == 0:
        return Image.fromarray(img_buf)

    # Precompute base RGB per triangle
    col_front = np.array(base_color, dtype=np.float32)
    col_back = np.array([210, 120, 95], dtype=np.float32)  # terracotta interior cutaway
    tri_cols = np.where(is_bf[:, None], col_back[None, :], col_front[None, :]) * inten[:, None]
    tri_cols = np.clip(tri_cols, 0, 255).astype(np.uint8)

    # Rasterize triangle by triangle using tight numpy slice
    x0 = sx[:, 0]; y0 = sy[:, 0]; z0 = pz[:, 0]
    x1 = sx[:, 1]; y1 = sy[:, 1]; z1 = pz[:, 1]
    x2 = sx[:, 2]; y2 = sy[:, 2]; z2 = pz[:, 2]

    minx = np.maximum(0, np.floor(np.minimum(np.minimum(x0, x1), x2)).astype(np.int32))
    maxx = np.minimum(width - 1, np.ceil(np.maximum(np.maximum(x0, x1), x2)).astype(np.int32))
    miny = np.maximum(0, np.floor(np.minimum(np.minimum(y0, y1), y2)).astype(np.int32))
    maxy = np.minimum(height - 1, np.ceil(np.maximum(np.maximum(y0, y1), y2)).astype(np.int32))

    # Precompute edge equations
    denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
    valid = np.abs(denom) > 1e-6

    for i in np.flatnonzero(valid):
        x_a, x_b = int(minx[i]), int(maxx[i])
        y_a, y_b = int(miny[i]), int(maxy[i])
        if x_a > x_b or y_a > y_b:
            continue
        inv_d = 1.0 / denom[i]
        xs = np.arange(x_a, x_b + 1, dtype=np.float32) + 0.5
        ys = np.arange(y_a, y_b + 1, dtype=np.float32) + 0.5
        gx, gy = np.meshgrid(xs, ys)

        w0 = ((y1[i] - y2[i]) * (gx - x2[i]) + (x2[i] - x1[i]) * (gy - y2[i])) * inv_d
        w1 = ((y2[i] - y0[i]) * (gx - x2[i]) + (x0[i] - x2[i]) * (gy - y2[i])) * inv_d
        w2 = 1.0 - w0 - w1

        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not np.any(inside):
            continue
        zz = w0 * z0[i] + w1 * z1[i] + w2 * z2[i]
        sub_z = z_buf[y_a : y_b + 1, x_a : x_b + 1]
        hit = inside & (zz > sub_z)
        if np.any(hit):
            sub_z[hit] = zz[hit]
            sub_img = img_buf[y_a : y_b + 1, x_a : x_b + 1]
            sub_img[hit] = tri_cols[i]

    return Image.fromarray(img_buf)


def draw_label(draw: ImageDraw.ImageDraw, xy, text: str, fill=(30, 41, 59)):
    draw.text(xy, text, fill=fill)


def render_part_grid(stl_path: str, out_png: str):
    tris = load_stl_triangles(stl_path)
    name = os.path.basename(stl_path)
    if tris.shape[0] == 0:
        img = Image.new("RGB", (1260, 780), (255, 240, 240))
        d = ImageDraw.Draw(img)
        d.text((20, 20), f"{name}: EMPTY STL (0 triangles)", fill=(180, 20, 20))
        img.save(out_png)
        return None

    flat_v = tris.reshape(-1, 3)
    vmin = flat_v.min(axis=0)
    vmax = flat_v.max(axis=0)
    dims = vmax - vmin
    center = 0.5 * (vmin + vmax)
    diag = float(np.linalg.norm(dims))

    views = [
        ("ISO (3/4)", np.array([1.0, -1.1, 0.85]), np.array([0.0, 0.0, 1.0]), None),
        ("FRONT (+Y view)", np.array([0.0, -1.0, 0.0]), np.array([0.0, 0.0, 1.0]), None),
        ("RIGHT (-X view)", np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0]), None),
        ("TOP (-Z view)", np.array([0.0, 0.0, 1.0]), np.array([0.0, 1.0, 0.0]), None),
        ("BOTTOM (+Z view)", np.array([0.0, 0.0, -1.0]), np.array([0.0, -1.0, 0.0]), None),
        ("X-SECTION (Y >= mid)", np.array([0.25, -1.0, 0.40]), np.array([0.0, 0.0, 1.0]), float(center[1])),
    ]

    vw, vh = 420, 350
    header_h = 56
    canvas = Image.new("RGB", (vw * 3, vh * 2 + header_h), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)

    # Header bar
    draw.rectangle([0, 0, vw * 3, header_h], fill=(24, 34, 48))
    header_txt = (
        f"{name}   |   Tris: {tris.shape[0]:,}   |   "
        f"Size: {dims[0]:.2f} x {dims[1]:.2f} x {dims[2]:.2f} mm   |   "
        f"Z: [{vmin[2]:.3f}, {vmax[2]:.3f}] mm"
    )
    draw.text((16, 18), header_txt, fill=(240, 248, 255))

    for idx, (label, eye, up, clip_y) in enumerate(views):
        c = idx % 3
        r = idx // 3
        span = float(max(dims[0], dims[1], dims[2]) * 1.15) if idx in (0, 5) else float(max(dims) * 1.05)
        tile = rasterize_orthographic(
            tris, center, max(span, 1.0), eye, up, width=vw, height=vh, clip_y_lt=clip_y
        )
        x_off = c * vw
        y_off = header_h + r * vh
        canvas.paste(tile, (x_off, y_off))
        draw.rectangle([x_off, y_off, x_off + vw - 1, y_off + vh - 1], outline=(205, 213, 224), width=1)
        draw.rectangle([x_off + 8, y_off + 8, x_off + 160, y_off + 28], fill=(255, 255, 255))
        draw.text((x_off + 12, y_off + 11), label, fill=(30, 41, 59))

    canvas.save(out_png)
    return {
        "file": name,
        "tris": int(tris.shape[0]),
        "vmin": vmin.tolist(),
        "vmax": vmax.tolist(),
        "dims": dims.tolist(),
        "tris_arr": tris,
    }


def render_overview(parts_info, out_png: str):
    if not parts_info:
        return
    n = len(parts_info)
    cols = min(3, n)
    rows = math.ceil(n / cols)
    tw, th = 440, 380
    header_h = 56
    canvas = Image.new("RGB", (cols * tw, rows * th + header_h), (248, 250, 252))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([0, 0, cols * tw, header_h], fill=(24, 34, 48))
    draw.text((16, 18), f"ALL PARTS OVERVIEW ({n} STL files — common scale per tile)", fill=(240, 248, 255))

    # Use common global span for comparable sizing across parts
    max_dim = max(max(p["dims"]) for p in parts_info)
    palette = [
        (76, 165, 118),
        (74, 138, 204),
        (216, 142, 62),
        (146, 108, 194),
        (68, 175, 178),
        (196, 92, 118),
    ]
    for idx, p in enumerate(parts_info):
        c = idx % cols
        r = idx // cols
        tris = p["tris_arr"]
        vmin = np.array(p["vmin"], dtype=np.float32)
        vmax = np.array(p["vmax"], dtype=np.float32)
        center = 0.5 * (vmin + vmax)
        tile = rasterize_orthographic(
            tris,
            center,
            max(max_dim * 1.05, 1.0),
            np.array([1.0, -1.1, 0.85]),
            np.array([0.0, 0.0, 1.0]),
            width=tw,
            height=th,
            base_color=palette[idx % len(palette)],
        )
        xo, yo = c * tw, header_h + r * th
        canvas.paste(tile, (xo, yo))
        draw.rectangle([xo, yo, xo + tw - 1, yo + th - 1], outline=(205, 213, 224), width=1)
        d = p["dims"]
        lbl = f"{p['file']} ({d[0]:.1f}x{d[1]:.1f}x{d[2]:.1f} mm, {p['tris']:,}T)"
        draw.rectangle([xo + 8, yo + 8, xo + tw - 10, yo + 28], fill=(255, 255, 255))
        draw.text((xo + 12, yo + 11), lbl, fill=(24, 34, 48))

    canvas.save(out_png)


def main():
    if len(sys.argv) < 2:
        print("Usage: render_stl_views.py <target_dir>")
        sys.exit(1)

    target_dir = os.path.abspath(sys.argv[1])
    if not os.path.isdir(target_dir):
        print(f"Error: not a directory: {target_dir}")
        sys.exit(1)

    stl_files = sorted(glob.glob(os.path.join(target_dir, "*.stl")))
    if not stl_files:
        print(f"No .stl files found in {target_dir}")
        sys.exit(1)

    prev_dir = os.path.join(target_dir, "previews")
    os.makedirs(prev_dir, exist_ok=True)

    parts_info = []
    for stl_path in stl_files:
        stem = os.path.splitext(os.path.basename(stl_path))[0]
        out_png = os.path.join(prev_dir, f"{stem}_views.png")
        info = render_part_grid(stl_path, out_png)
        if info:
            parts_info.append(info)
        print(f"Rendered {out_png}")

    overview_png = os.path.join(prev_dir, "all_parts_overview.png")
    render_overview(parts_info, overview_png)
    print(f"Rendered {overview_png}")


if __name__ == "__main__":
    main()
