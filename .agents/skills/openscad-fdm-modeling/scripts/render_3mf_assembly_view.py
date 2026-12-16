#!/usr/bin/env python3
"""
render_3mf_assembly_view.py — Zero-dependency Z-buffered 2x2 multi-angle renderer
for Bambu Studio `.3mf` Assembly View (`<assemble_item>` in `Metadata/model_settings.config`).

Uses pure Python standard library (`zlib` + `struct` PNG encoder; no numpy/Pillow/sips)
to verify the exact 3D geometry and filament colors rendered by Bambu Studio's Assembly View.

Usage:
  python3 .agents/skills/openscad-fdm-modeling/scripts/render_3mf_assembly_view.py \
    <project.3mf> <output.png>
"""

import json
import math
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib


def hex_to_rgb(h):
    h = h.lstrip("#")
    if len(h) >= 6:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    return (160, 160, 160)


def v_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def v_norm(a):
    ln = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    if ln < 1e-12:
        return (0.0, 0.0, 0.0)
    return (a[0] / ln, a[1] / ln, a[2] / ln)


def write_png_rgb(path, width, height, rgb_bytes):
    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)  # Filter type 0 (None)
        raw.extend(rgb_bytes[y * stride : (y + 1) * stride])

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", ihdr))
        f.write(chunk(b"IDAT", zlib.compress(bytes(raw), level=6)))
        f.write(chunk(b"IEND", b""))


def rasterize_view(tris, center, eye_dir, up_vec, width=640, height=460, bg=(242, 245, 248)):
    fwd = v_norm(eye_dir)
    right = v_cross(fwd, up_vec)
    if v_dot(right, right) < 1e-10:
        right = (1.0, 0.0, 0.0)
    else:
        right = v_norm(right)
    true_up = v_cross(right, fwd)
    view_dir = (-fwd[0], -fwd[1], -fwd[2])

    key_l = v_norm((-0.45, -0.55, 0.72))
    fill_l = v_norm((0.60, -0.25, 0.45))
    half_v = v_norm((key_l[0] + view_dir[0], key_l[1] + view_dir[1], key_l[2] + view_dir[2]))

    proj_tris = []
    min_x, max_x = 1e9, -1e9
    min_y, max_y = 1e9, -1e9

    for p0, p1, p2, col in tris:
        nrm = v_norm(v_cross(v_sub(p1, p0), v_sub(p2, p0)))
        if v_dot(nrm, view_dir) < -0.05:
            continue
        r0 = v_sub(p0, center)
        r1 = v_sub(p1, center)
        r2 = v_sub(p2, center)
        x0, y0, z0 = v_dot(r0, right), v_dot(r0, true_up), v_dot(r0, fwd)
        x1, y1, z1 = v_dot(r1, right), v_dot(r1, true_up), v_dot(r1, fwd)
        x2, y2, z2 = v_dot(r2, right), v_dot(r2, true_up), v_dot(r2, fwd)
        min_x = min(min_x, x0, x1, x2)
        max_x = max(max_x, x0, x1, x2)
        min_y = min(min_y, y0, y1, y2)
        max_y = max(max_y, y0, y1, y2)

        kd1 = max(0.0, v_dot(nrm, key_l))
        kd2 = max(0.0, v_dot(nrm, fill_l))
        spec = max(0.0, v_dot(nrm, half_v)) ** 24.0
        sh = 0.34 + 0.52 * kd1 + 0.20 * kd2
        rc = min(255, int(col[0] * sh + 42.0 * spec))
        gc = min(255, int(col[1] * sh + 42.0 * spec))
        bc = min(255, int(col[2] * sh + 42.0 * spec))
        proj_tris.append((x0, y0, z0, x1, y1, z1, x2, y2, z2, (rc, gc, bc)))

    scale = 0.85 * min(width / max(1e-3, max_x - min_x), height / max(1e-3, max_y - min_y))
    mid_x = 0.5 * (min_x + max_x)
    mid_y = 0.5 * (min_y + max_y)

    zbuf = [1e18] * (width * height)
    cbuf = bytearray(bytes(bg) * (width * height))

    for x0, y0, z0, x1, y1, z1, x2, y2, z2, rgb in proj_tris:
        sx0 = (x0 - mid_x) * scale + width * 0.5
        sy0 = height * 0.5 - (y0 - mid_y) * scale
        sx1 = (x1 - mid_x) * scale + width * 0.5
        sy1 = height * 0.5 - (y1 - mid_y) * scale
        sx2 = (x2 - mid_x) * scale + width * 0.5
        sy2 = height * 0.5 - (y2 - mid_y) * scale

        denom = (sy1 - sy2) * (sx0 - sx2) + (sx2 - sx1) * (sy0 - sy2)
        if abs(denom) < 1e-6:
            continue
        inv_d = 1.0 / denom

        ix0 = max(0, int(min(sx0, sx1, sx2)))
        ix1 = min(width - 1, int(math.ceil(max(sx0, sx1, sx2))))
        iy0 = max(0, int(min(sy0, sy1, sy2)))
        iy1 = min(height - 1, int(math.ceil(max(sy0, sy1, sy2))))

        r_b, g_b, b_b = rgb
        for py in range(iy0, iy1 + 1):
            cy = py + 0.5
            row_off = py * width
            for px in range(ix0, ix1 + 1):
                cx = px + 0.5
                w0 = ((sy1 - sy2) * (cx - sx2) + (sx2 - sx1) * (cy - sy2)) * inv_d
                if w0 < -1e-4:
                    continue
                w1 = ((sy2 - sy0) * (cx - sx2) + (sx0 - sx2) * (cy - sy2)) * inv_d
                if w1 < -1e-4:
                    continue
                w2 = 1.0 - w0 - w1
                if w2 < -1e-4:
                    continue
                z = w0 * z0 + w1 * z1 + w2 * z2
                idx = row_off + px
                if z < zbuf[idx]:
                    zbuf[idx] = z
                    c_idx = idx * 3
                    cbuf[c_idx] = r_b
                    cbuf[c_idx + 1] = g_b
                    cbuf[c_idx + 2] = b_b
    return cbuf


def main():
    if len(sys.argv) < 3:
        print("Usage: render_3mf_assembly_view.py <project.3mf> <output.png>")
        sys.exit(1)

    path_3mf = sys.argv[1]
    out_png = sys.argv[2]

    with zipfile.ZipFile(path_3mf, "r") as z:
        ns = {
            "m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
            "p": "http://schemas.microsoft.com/3dmanufacturing/production/2015/06",
        }
        p_path_key = "{" + ns["p"] + "}path"
        cfg = json.loads(z.read("Metadata/project_settings.config").decode("utf-8"))
        fil_colors = [hex_to_rgb(c) for c in cfg.get("filament_colour", ["#808080"])]

        r3d = ET.fromstring(z.read("3D/3dmodel.model"))
        ms = ET.fromstring(z.read("Metadata/model_settings.config"))

        obj_to_comps = {}
        for obj_el in r3d.findall(".//m:resources/m:object", ns):
            comps = obj_el.findall(".//m:component", ns)
            if comps:
                obj_to_comps[obj_el.attrib["id"]] = [
                    (c.attrib.get("objectid", ""), c.attrib[p_path_key].lstrip("/"))
                    for c in comps
                    if p_path_key in c.attrib
                ]

        obj_extruder = {}
        part_extruder = {}
        for obj_el in ms.findall("./object"):
            oid = obj_el.attrib["id"]
            ext_el = obj_el.find("./metadata[@key='extruder']")
            default_ext = int(ext_el.attrib["value"]) if ext_el is not None else 1
            obj_extruder[oid] = default_ext
            for p_idx, p_el in enumerate(obj_el.findall("./part")):
                pid = p_el.attrib.get("id", str(p_idx + 1))
                p_ext_el = p_el.find("./metadata[@key='extruder']")
                p_ext = int(p_ext_el.attrib["value"]) if p_ext_el is not None else default_ext
                part_extruder[(oid, pid)] = p_ext
                part_extruder[(oid, f"idx_{p_idx}")] = p_ext

        all_tris = []
        g_min = [1e9, 1e9, 1e9]
        g_max = [-1e9, -1e9, -1e9]

        for ai in ms.findall("./assemble/assemble_item"):
            if "instance_id" not in ai.attrib:
                continue
            oid = ai.attrib["object_id"]
            if oid not in obj_to_comps:
                continue
            vals = [float(x) for x in ai.attrib["transform"].split()]
            r00, r10, r20, r01, r11, r21, r02, r12, r22, tx, ty, tz = vals

            comp_meshes = []
            u_xs, u_ys, u_zs = [], [], []
            for c_pos, (c_oid, c_path) in enumerate(obj_to_comps[oid]):
                c_xml = ET.fromstring(z.read(c_path))
                f_verts = [
                    (float(v.attrib["x"]), float(v.attrib["y"]), float(v.attrib["z"]))
                    for v in c_xml.findall(".//m:vertex", ns)
                ]
                f_tris = [
                    (int(t_el.attrib["v1"]), int(t_el.attrib["v2"]), int(t_el.attrib["v3"]))
                    for t_el in c_xml.findall(".//m:triangle", ns)
                ]
                if not f_verts:
                    continue
                u_xs.extend(p[0] for p in f_verts)
                u_ys.extend(p[1] for p in f_verts)
                u_zs.extend(p[2] for p in f_verts)
                ext_num = (
                    part_extruder.get((oid, c_oid))
                    or part_extruder.get((oid, f"idx_{c_pos}"))
                    or obj_extruder.get(oid, 1)
                )
                comp_meshes.append((f_verts, f_tris, ext_num))

            if not comp_meshes:
                continue
            cx_m = 0.5 * (min(u_xs) + max(u_xs))
            cy_m = 0.5 * (min(u_ys) + max(u_ys))
            cz_m = 0.5 * (min(u_zs) + max(u_zs))

            for f_verts, f_tris, ext_num in comp_meshes:
                t_verts = []
                for vx, vy, vz in f_verts:
                    mx, my, mz = vx - cx_m, vy - cy_m, vz - cz_m
                    ax = r00 * mx + r01 * my + r02 * mz + tx
                    ay = r10 * mx + r11 * my + r12 * mz + ty
                    az = r20 * mx + r21 * my + r22 * mz + tz
                    t_verts.append((ax, ay, az))
                    if ax < g_min[0]: g_min[0] = ax
                    if ax > g_max[0]: g_max[0] = ax
                    if ay < g_min[1]: g_min[1] = ay
                    if ay > g_max[1]: g_max[1] = ay
                    if az < g_min[2]: g_min[2] = az
                    if az > g_max[2]: g_max[2] = az

                ext_idx = max(0, min(len(fil_colors) - 1, ext_num - 1))
                col = fil_colors[ext_idx]
                for i0, i1, i2 in f_tris:
                    all_tris.append((t_verts[i0], t_verts[i1], t_verts[i2], col))

    center = (0.5 * (g_min[0] + g_max[0]), 0.5 * (g_min[1] + g_max[1]), 0.5 * (g_min[2] + g_max[2]))
    w, h = 640, 460
    views = [
        ((-0.65, 0.68, -0.42), (0.0, 0.0, 1.0)),  # Hero 3/4 Isometric
        ((0.0, 1.0, -0.06), (0.0, 0.0, 1.0)),     # Front Head-On
        ((1.0, 0.0, -0.06), (0.0, 0.0, 1.0)),     # Side Profile
        ((0.0, 0.01, -1.0), (0.0, -1.0, 0.0)),    # Top Planform
    ]
    tiles = [rasterize_view(all_tris, center, ed, uv, width=w, height=h) for ed, uv in views]

    gw, gh = w * 2, h * 2
    grid = bytearray(gw * gh * 3)
    for idx, tile in enumerate(tiles):
        tx_off = (idx % 2) * w
        ty_off = (idx // 2) * h
        for row in range(h):
            dst = ((ty_off + row) * gw + tx_off) * 3
            src = row * w * 3
            grid[dst : dst + w * 3] = tile[src : src + w * 3]

    write_png_rgb(out_png, gw, gh, grid)
    print(f"Rendered Z-buffered .3mf Assembly View 2x2 PNG to {out_png}")


if __name__ == "__main__":
    main()
