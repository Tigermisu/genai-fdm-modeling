"""
manifold_fdm_kit.py — Reusable Python + manifold3d FDM Design Kit.

Provides:
1. Auto-CCW CrossSection winding guard (prevents silent CW exclusions).
2. Float32-sliver-free STL exporter with post-strip float32 closed-manifold verification.
3. Profile-shifted involute spur gear & matching rack generators.
4. BOSL2-inspired positioning and DFM primitives (ground_z0, center_xy, polar_union,
   chamfered_cylinder, rounded_rect_cs, teardrop_bore).
5. Snap-fit strain budgeting (`cantilever_strain`), 3-pose boolean snap sweep,
   24-phase gear mesh sweep, pairwise clash checker, and exact tetrahedral physics.
"""

from collections import Counter
import math
import struct
import warnings
import numpy as np
import manifold3d as m3d


PLA_DENSITY_G_MM3 = 0.00124


def ccw_poly(pts):
    """Ensure 2D polygon points [(x, y), ...] are ordered CCW (positive signed area)."""
    pts_list = [(float(x), float(y)) for x, y in pts]
    n = len(pts_list)
    if n < 3:
        return pts_list
    area2 = sum(
        pts_list[i][0] * pts_list[(i + 1) % n][1] - pts_list[(i + 1) % n][0] * pts_list[i][1]
        for i in range(n)
    )
    return pts_list if area2 >= 0.0 else list(reversed(pts_list))


def ground_z0(m: m3d.Manifold) -> m3d.Manifold:
    """Translate manifold so its bounding-box min Z sits cleanly at Z = 0.0."""
    bb = m.bounding_box()
    return m.translate([0.0, 0.0, -float(bb[2])])


def center_xy(m: m3d.Manifold) -> m3d.Manifold:
    """Center manifold XY bounding box around (0, 0)."""
    bb = m.bounding_box()
    cx = 0.5 * (float(bb[0]) + float(bb[3]))
    cy = 0.5 * (float(bb[1]) + float(bb[4]))
    return m.translate([-cx, -cy, 0.0])


def polar_union(part: m3d.Manifold, count: int, step_deg: float = None) -> m3d.Manifold:
    """Replicate a manifold around the Z axis using boolean union."""
    if step_deg is None:
        step_deg = 360.0 / count
    out = part
    for i in range(1, count):
        out = out + part.rotate([0.0, 0.0, i * step_deg])
    return out


def chamfered_cylinder(
    h: float,
    r: float,
    chamfer_bot: float = 0.0,
    chamfer_top: float = 0.0,
    segments: int = 64,
) -> m3d.Manifold:
    """Create a revolved cylinder with optional 45-deg bottom/top chamfers."""
    pts = [(0.0, 0.0)]
    if chamfer_bot > 0.0:
        pts.append((max(0.05, r - chamfer_bot), 0.0))
        pts.append((r, chamfer_bot))
    else:
        pts.append((r, 0.0))
    if chamfer_top > 0.0:
        pts.append((r, h - chamfer_top))
        pts.append((max(0.05, r - chamfer_top), h))
    else:
        pts.append((r, h))
    pts.append((0.0, h))
    cs = m3d.CrossSection([ccw_poly(pts)])
    return m3d.Manifold.revolve(cs, circular_segments=segments)


def rounded_rect_cs(w: float, d: float, r: float, seg_per_corner: int = 10) -> m3d.CrossSection:
    """Centered 2D rounded rectangle CrossSection."""
    r = min(r, 0.49 * min(w, d))
    hw, hd = 0.5 * w - r, 0.5 * d - r
    pts = []
    corners = [(hw, hd, 0.0), (-hw, hd, math.pi * 0.5), (-hw, -hd, math.pi), (hw, -hd, math.pi * 1.5)]
    for cx, cy, a0 in corners:
        for k in range(seg_per_corner + 1):
            a = a0 + (math.pi * 0.5) * k / seg_per_corner
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return m3d.CrossSection([ccw_poly(pts)])


def teardrop_bore(r: float, length: float, segments: int = 48) -> m3d.Manifold:
    """Horizontal Y-axis teardrop bore (45-deg self-supporting crown along +Z), centered at origin."""
    pts = []
    # Lower 270-deg arc from 135 deg to 405 deg in XY; 45-deg gable peak sits at (0, +r*sqrt(2)).
    a_start = math.radians(135.0)
    a_end = math.radians(405.0)
    for i in range(segments + 1):
        a = a_start + (a_end - a_start) * i / segments
        pts.append((r * math.cos(a), r * math.sin(a)))
    pts.append((0.0, r * math.sqrt(2.0)))
    cs = m3d.CrossSection([ccw_poly(pts)])
    # Rotate +90 deg around X so 2D +Y maps to +Z (crown up) and extrusion Z maps to -Y..+Y.
    return m3d.Manifold.extrude(cs, length).translate([0.0, 0.0, -0.5 * length]).rotate([90.0, 0.0, 0.0])


def auto_profile_shift(z_teeth: int, pressure_angle_deg: float = 20.0) -> float:
    """Minimum profile shift x to eliminate involute undercut for small tooth counts."""
    s = math.sin(math.radians(pressure_angle_deg))
    z_min = 2.0 / (s * s)  # ~17.097 for 20 deg
    if z_teeth >= z_min:
        return 0.0
    return (z_min - z_teeth) / z_min


def involute_gear_2d(
    m: float,
    z_teeth: int,
    pressure_angle_deg: float = 20.0,
    profile_shift: float = None,
    backlash_tangential: float = 0.0,
    involute_steps: int = 10,
) -> tuple:
    """
    Generate involute spur gear 2D polygon with optional profile shift & backlash.
    Uses exact involute flanks above the base circle `rb` and radial root transitions
    down to `rf` (no trochoidal root fillet; keep `profile_shift > 0` for `z_teeth < 17`).
    Returns (ccw_points, info_dict).
    """
    if profile_shift is None:
        profile_shift = auto_profile_shift(z_teeth, pressure_angle_deg)
    elif profile_shift <= 0.0 and z_teeth < 17:
        warnings.warn(
            f"involute_gear_2d: z_teeth={z_teeth} < 17 with profile_shift={profile_shift} "
            "omits trochoidal undercut relief and risks tooth-root interference.",
            UserWarning,
            stacklevel=2,
        )

    alpha = math.radians(pressure_angle_deg)
    rp = 0.5 * m * z_teeth
    rb = rp * math.cos(alpha)
    ra = rp + m * (1.0 + profile_shift)
    rf = rp - m * (1.25 - profile_shift)

    # Tooth half-thickness angle at pitch circle
    inv_alpha = math.tan(alpha) - alpha
    half_tooth_pitch = (0.5 * math.pi + 2.0 * profile_shift * math.tan(alpha)) / z_teeth
    if backlash_tangential > 0.0:
        half_tooth_pitch -= (0.5 * backlash_tangential) / rp
    half_tooth_base = half_tooth_pitch + inv_alpha

    pts = []
    pitch_angle = 2.0 * math.pi / z_teeth
    r_start = max(rb, rf)

    for k in range(z_teeth):
        center_ang = k * pitch_angle
        # Right flank: root -> tip
        right_flank = []
        left_flank = []
        for s in range(involute_steps + 1):
            r = r_start + (ra - r_start) * s / involute_steps
            if r <= rb + 1e-9:
                inv_p = 0.0
            else:
                phi = math.acos(min(1.0, rb / r))
                inv_p = math.tan(phi) - phi
            theta_rel = half_tooth_base - inv_p
            right_flank.append((r * math.cos(center_ang - theta_rel), r * math.sin(center_ang - theta_rel)))
            left_flank.append((r * math.cos(center_ang + theta_rel), r * math.sin(center_ang + theta_rel)))

        # Root fillet/arc before right flank if rf < rb
        ang_root_start = center_ang - 0.5 * pitch_angle
        ang_rf_right = center_ang - half_tooth_base
        if rf < rb:
            pts.append((rf * math.cos(ang_root_start), rf * math.sin(ang_root_start)))
            pts.append((rf * math.cos(ang_rf_right), rf * math.sin(ang_rf_right)))
        else:
            pts.append((rf * math.cos(ang_root_start), rf * math.sin(ang_root_start)))

        pts.extend(right_flank)
        # Tip arc midpoint for smoothness
        ang_tip_r = math.atan2(right_flank[-1][1], right_flank[-1][0])
        ang_tip_l = math.atan2(left_flank[-1][1], left_flank[-1][0])
        # Wrap difference cleanly
        da = (ang_tip_l - ang_tip_r) % (2.0 * math.pi)
        ang_mid = ang_tip_r + 0.5 * da
        pts.append((ra * math.cos(ang_mid), ra * math.sin(ang_mid)))
        pts.extend(reversed(left_flank))

        if rf < rb:
            ang_rf_left = center_ang + half_tooth_base
            pts.append((rf * math.cos(ang_rf_left), rf * math.sin(ang_rf_left)))

    info = {
        "module": m,
        "z_teeth": z_teeth,
        "profile_shift": round(profile_shift, 4),
        "pitch_radius": round(rp, 4),
        "outer_radius": round(ra, 4),
        "root_radius": round(rf, 4),
        "circular_pitch": round(math.pi * m, 4),
    }
    return ccw_poly(pts), info


def involute_rack_profile_2d(
    m: float,
    z_teeth: int,
    spine_thickness: float,
    pressure_angle_deg: float = 20.0,
    backlash_tangential: float = 0.0,
    x_start: float = 0.0,
    lead_in_len: float = 12.0,
) -> tuple:
    """
    Generate closed 2D rack polygon lying along +X with teeth facing +Y.
    Pitch line sits at y = 0.0! Spine extends downward to y = -(1.25*m + spine_thickness).
    Returns (ccw_points, info_dict).
    """
    alpha = math.radians(pressure_angle_deg)
    p = math.pi * m
    ha = 1.0 * m
    hf = 1.25 * m
    y_bot = -(hf + spine_thickness)

    # Tooth width along pitch line (y=0) is p/2 - backlash
    w_pitch = 0.5 * p - backlash_tangential
    dx_a = ha * math.tan(alpha)
    dx_f = hf * math.tan(alpha)
    raw_half_top = 0.5 * w_pitch - dx_a
    if raw_half_top < 0.15:
        warnings.warn(
            f"involute_rack_profile_2d: tooth tip half-width ({raw_half_top:.4f} mm) clamped to 0.15 mm "
            f"(backlash_tangential={backlash_tangential} mm).",
            UserWarning,
            stacklevel=2,
        )
        half_top = 0.15
    else:
        half_top = raw_half_top
    half_bot = 0.5 * w_pitch + dx_f

    pts = []
    # Lead-in nose at x_start - lead_in_len
    if lead_in_len > 0:
        pts.append((x_start - lead_in_len, y_bot))
        pts.append((x_start - lead_in_len, y_bot + max(1.8, 0.55 * spine_thickness)))
        pts.append((x_start - 0.5 * p, -hf))
    else:
        pts.append((x_start - 0.5 * p, y_bot))
        pts.append((x_start - 0.5 * p, -hf))

    for k in range(z_teeth):
        xc = x_start + k * p
        pts.append((xc - half_bot, -hf))
        pts.append((xc - half_top, ha))
        pts.append((xc + half_top, ha))
        pts.append((xc + half_bot, -hf))

    x_end = x_start + (z_teeth - 0.5) * p
    pts.append((x_end, -hf))
    pts.append((x_end, y_bot))

    info = {
        "module": m,
        "z_teeth": z_teeth,
        "circular_pitch": round(p, 4),
        "pitch_line_y": 0.0,
        "tip_y": round(ha, 4),
        "root_y": round(-hf, 4),
        "bottom_y": round(y_bot, 4),
        "active_stroke_mm": round(z_teeth * p, 4),
    }
    return ccw_poly(pts), info


def verify_float32_triangles_closed(tris: np.ndarray) -> dict:
    """Verify every undirected edge in float32 triangle array is shared by 2 opposite half-edges."""
    if tris.shape[0] == 0:
        return {"float32_watertight": False, "open_edges": 0, "non_manifold_edges": 0, "winding_errors": 0}
    pts = tris.reshape(-1, 3)
    _, inv = np.unique(pts, axis=0, return_inverse=True)
    tri_idx = inv.reshape(-1, 3)

    undirected = Counter()
    directed = Counter()
    for a, b, c in tri_idx:
        a, b, c = int(a), int(b), int(c)
        if a == b or b == c or c == a:
            continue
        for u, v in ((a, b), (b, c), (c, a)):
            directed[(u, v)] += 1
            undirected[(u, v) if u < v else (v, u)] += 1

    open_edges = sum(1 for cnt in undirected.values() if cnt == 1)
    non_manifold_edges = sum(1 for cnt in undirected.values() if cnt > 2)
    winding_errors = sum(
        1 for (u, v), cnt in undirected.items()
        if cnt == 2 and (directed[(u, v)] != 1 or directed[(v, u)] != 1)
    )
    return {
        "float32_watertight": (open_edges == 0 and non_manifold_edges == 0 and winding_errors == 0),
        "open_edges": int(open_edges),
        "non_manifold_edges": int(non_manifold_edges),
        "winding_errors": int(winding_errors),
    }


def check_mesh_float32_clean(m: m3d.Manifold, name: str = "part") -> tuple:
    """
    Convert manifold to float32 triangle array, strip any float32-collapsed
    degenerate triangles, and verify the post-strip float32 mesh remains closed/2-manifold.
    """
    mesh = m.to_mesh()
    verts = np.asarray(mesh.vert_properties[:, :3], dtype=np.float32)
    tri_idx = np.asarray(mesh.tri_verts, dtype=np.int32)
    tris = verts[tri_idx]  # (N, 3, 3)

    # Check exact float32 coordinate collapse & near-zero area
    v0, v1, v2 = tris[:, 0, :], tris[:, 1, :], tris[:, 2, :]
    e1 = v1.astype(np.float64) - v0.astype(np.float64)
    e2 = v2.astype(np.float64) - v0.astype(np.float64)
    cross = np.cross(e1, e2)
    area2 = np.linalg.norm(cross, axis=1)

    same01 = np.all(v0 == v1, axis=1)
    same12 = np.all(v1 == v2, axis=1)
    same20 = np.all(v2 == v0, axis=1)
    keep = (~same01) & (~same12) & (~same20) & (area2 > 1e-10)
    dropped = int(np.sum(~keep))
    tris_clean = tris[keep]
    normals = np.divide(cross[keep], np.maximum(area2[keep, None], 1e-12)).astype(np.float32)
    topo = verify_float32_triangles_closed(tris_clean)

    return tris_clean, normals, {
        "name": name,
        "triangles": int(tris_clean.shape[0]),
        "dropped_slivers": dropped,
        "manifold_status": str(m.status()),
        "volume_mm3": round(float(m.volume()), 3),
        "shells": int(len(m.decompose())),
        **topo,
    }


def write_stl_clean(
    m: m3d.Manifold,
    path: str,
    name: str = "part",
    assert_single_shell: bool = True,
    assert_watertight: bool = True,
) -> dict:
    """Export binary STL after verifying single shell and closed float32 manifoldness post-strip."""
    tris, normals, rep = check_mesh_float32_clean(m, name=name)
    if assert_single_shell and rep["shells"] != 1:
        raise RuntimeError(f"{name}: expected 1 connected shell, got {rep['shells']}")
    if assert_watertight and not rep["float32_watertight"]:
        raise RuntimeError(
            f"{name}: float32 mesh is not closed after stripping {rep['dropped_slivers']} slivers: "
            f"open={rep['open_edges']}, nm={rep['non_manifold_edges']}, wind={rep['winding_errors']}"
        )
    with open(path, "wb") as f:
        header = f"manifold_fdm_kit:{name}".encode("ascii", errors="ignore")[:80].ljust(80, b"\x00")
        f.write(header)
        f.write(struct.pack("<I", len(tris)))
        for n, tri in zip(normals, tris):
            f.write(struct.pack("<12fH", n[0], n[1], n[2], *tri[0], *tri[1], *tri[2], 0))
    return rep


def cantilever_strain(t_mm: float, delta_mm: float, length_mm: float) -> float:
    """Compute rectangular cantilever max bending strain eps = 1.5 * t * delta / L^2."""
    if length_mm <= 0.0:
        raise ValueError("length_mm must be positive")
    return 1.5 * t_mm * delta_mm / (length_mm * length_mm)


def verify_snap_fit_3pose(
    body: m3d.Manifold,
    cap: m3d.Manifold,
    dz_pre: float,
    dz_mid: float,
    dz_seated: float = 0.0,
    tol_mm3: float = 1e-4,
    min_mid_interference_mm3: float = 0.5,
) -> dict:
    """
    Verify 3-pose snap-fit engagement along +Z:
      - pre-entry (dz_pre): 0 interference
      - mid-throat (dz_mid): > min_mid_interference_mm3 (proves real snap deflection)
      - seated (dz_seated): 0 rigid clash
    """
    pre_vol = float((body ^ cap.translate([0.0, 0.0, dz_pre])).volume())
    mid_vol = float((body ^ cap.translate([0.0, 0.0, dz_mid])).volume())
    seated_vol = float((body ^ cap.translate([0.0, 0.0, dz_seated])).volume())
    pre_vol = 0.0 if abs(pre_vol) < 1e-9 else pre_vol
    seated_vol = 0.0 if abs(seated_vol) < 1e-9 else seated_vol
    passed = (pre_vol <= tol_mm3) and (mid_vol >= min_mid_interference_mm3) and (seated_vol <= tol_mm3)
    return {
        "passed": passed,
        "pre_entry_mm3": round(pre_vol, 6),
        "mid_throat_mm3": round(mid_vol, 6),
        "seated_mm3": round(seated_vol, 6),
    }


def compute_mesh_physics(manifolds, density_g_mm3: float = PLA_DENSITY_G_MM3) -> dict:
    """
    Compute exact polyhedral mass, COM, Izz, and k/R for a Manifold or list of Manifolds.
    Note: `radial_com_ecc_mm` measures radial distance from the world Z axis (x=0, y=0),
    assuming rotationally symmetric parts are centered on the origin.
    """
    if not isinstance(manifolds, (list, tuple)):
        manifolds = [manifolds]
    combined = manifolds[0]
    for tm in manifolds[1:]:
        combined = combined + tm
    mesh = combined.to_mesh()
    verts = np.asarray(mesh.vert_properties[:, :3], dtype=np.float64)
    tris = verts[np.asarray(mesh.tri_verts, dtype=np.int32)]
    v0, v1, v2 = tris[:, 0, :], tris[:, 1, :], tris[:, 2, :]

    sv6 = np.einsum("ij,ij->i", v0, np.cross(v1, v2))
    vol = float(sv6.sum() / 6.0)
    com = (sv6[:, None] * (0.25 * (v0 + v1 + v2))).sum(axis=0) / (6.0 * vol)

    a, b, c = v0 - com, v1 - com, v2 - com
    sv = sv6 / 6.0
    C = np.zeros((3, 3), dtype=np.float64)
    for j in range(3):
        for k in range(j, 3):
            term = (
                2.0 * (a[:, j] * a[:, k] + b[:, j] * b[:, k] + c[:, j] * c[:, k])
                + (a[:, j] * b[:, k] + a[:, k] * b[:, j])
                + (a[:, j] * c[:, k] + a[:, k] * c[:, j])
                + (b[:, j] * c[:, k] + b[:, k] * c[:, j])
            )
            val = float(np.sum((sv / 20.0) * term))
            C[j, k] = val
            C[k, j] = val
    I = (np.trace(C) * np.eye(3) - C) * density_g_mm3
    mass_g = vol * density_g_mm3
    r_max = float(np.sqrt(np.max((verts[:, 0] - com[0]) ** 2 + (verts[:, 1] - com[1]) ** 2)))
    h = float(verts[:, 2].max() - verts[:, 2].min())
    zmin = float(verts[:, 2].min())
    k_over_r = math.sqrt(float(I[2, 2]) / (mass_g * r_max * r_max)) if mass_g > 0 and r_max > 0 else 0.0
    return {
        "mass_pla_g": round(mass_g, 3),
        "od_mm": round(2.0 * r_max, 3),
        "height_mm": round(h, 3),
        "radial_com_ecc_mm": round(math.hypot(float(com[0]), float(com[1])), 5),
        "z_cg_ratio": round(float((com[2] - zmin) / h), 4),
        "Izz_g_mm2": round(float(I[2, 2]), 2),
        "flywheel_k_over_R": round(k_over_r, 4),
    }


# Backwards-compatible alias kept for scripts referencing spinning-top nomenclature.
compute_top_physics = compute_mesh_physics


def verify_pairwise_interferences(named_manifolds: dict, tol_mm3: float = 1e-4) -> dict:
    """Check every unique pair in named_manifolds for 3D boolean interference."""
    names = list(named_manifolds.keys())
    pairs = {}
    max_inter = 0.0
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            na, nb = names[i], names[j]
            ma, mb = named_manifolds[na], named_manifolds[nb]
            iv = float((ma ^ mb).volume())
            iv_clean = 0.0 if abs(iv) < 1e-9 else iv
            gap = None
            gap_err = None
            try:
                gap = round(float(ma.min_gap(mb, 2.0)), 4)
            except (AttributeError, RuntimeError, TypeError) as exc:
                gap_err = str(exc)
            max_inter = max(max_inter, iv_clean)
            entry = {"interference_mm3": round(iv_clean, 6), "min_gap_mm": gap}
            if gap_err is not None:
                entry["min_gap_error"] = gap_err
            pairs[f"{na} ^ {nb}"] = entry
    return {
        "passed": max_inter <= tol_mm3,
        "max_interference_mm3": round(max_inter, 6),
        "pairs": pairs,
    }


def verify_gear_mesh_sweep(
    pinion_at_origin: m3d.Manifold,
    rack_aligned: m3d.Manifold,
    z_teeth: int,
    circular_pitch: float,
    steps: int = 24,
    rack_side: str = "-Y",
) -> dict:
    """
    Sweep pinion through 1 tooth pitch while translating rack synchronously; assert 0 interference.
    If rack_side == '-Y' (rack at -Y, teeth pointing +Y), moving rack +X rolls pinion CCW (+dtheta).
    If rack_side == '+Y' (rack at +Y, teeth pointing -Y), moving rack +X rolls pinion CW (-dtheta).
    """
    max_vol = 0.0
    min_gap_val = float("inf")
    gap_errors = []
    dtheta = 360.0 / z_teeth
    sign = 1.0 if rack_side == "-Y" else -1.0
    for i in range(steps):
        frac = i / steps
        p_rot = pinion_at_origin.rotate([0.0, 0.0, sign * frac * dtheta])
        r_shift = rack_aligned.translate([frac * circular_pitch, 0.0, 0.0])
        inter_vol = float((p_rot ^ r_shift).volume())
        inter_vol = 0.0 if abs(inter_vol) < 1e-9 else inter_vol
        max_vol = max(max_vol, inter_vol)
        try:
            gap = float(p_rot.min_gap(r_shift, 2.0))
            min_gap_val = min(min_gap_val, gap)
        except (AttributeError, RuntimeError, TypeError) as exc:
            gap_errors.append(str(exc))
    out = {
        "phases_checked": steps,
        "max_interference_mm3": round(max_vol, 6),
        "min_gap_mm": round(min_gap_val, 4) if min_gap_val < float("inf") else None,
        "passed": max_vol <= 1e-4,
    }
    if gap_errors:
        out["min_gap_error"] = gap_errors[0]
    return out
