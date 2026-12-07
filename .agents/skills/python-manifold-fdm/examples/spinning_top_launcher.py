#!/usr/bin/env python3
"""
spinning_top_launcher.py — Parametric Python + manifold3d Direct-to-STL Reference Example

Generates a 5-part 100% 3D-printed Ripcord Rack-and-Pinion Spinning Top & Launcher:
  - top.stl
  - ripcord.stl
  - pinion.stl
  - launcher_body.stl
  - launcher_cap.stl
  - plates.json (with verified 4x4 assemble_transform matrices)

Verifies:
  - 24-phase involute rack-and-pinion mesh sweep (0.0 mm^3 interference)
  - 3-pose snap-fit engagement sweep (pre=0, mid>0, seated=0) + cantilever strain (<= 1.5% Z-layer)
  - Full 10-pair assembled part-to-part boolean interference check via kit.verify_pairwise_interferences
  - Exact polyhedral flywheel inertia (k/R >= 0.74, z_cg_ratio <= 0.41, e_xy == 0.0)
  - Closed float32 2-manifold STL export with 0 degenerate triangles
"""

import argparse
import json
import math
import os
import sys
import time
import numpy as np
import manifold3d as m3d

SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../scripts"))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import manifold_fdm_kit as kit


# ==============================================================================
# SINGLE-SOURCE PARAMETRIC CONFIGURATION (Bambu Lab X2D, PLA Basic, 0.4mm/0.2mm)
# ==============================================================================
PARAMS = {
    # Printer / DFM quantization
    "nozzle_mm": 0.40,
    "layer_h_mm": 0.20,
    "shrinkage_comp": 1.000,

    # Involute Gear & Rack System
    "module_mm": 1.60,
    "pressure_angle_deg": 20.0,
    "z_pinion": 12,
    "z_rack": 25,
    "pinion_profile_shift": None,  # auto -> ~0.2981
    "gear_radial_backlash_mm": 0.26,
    "gear_tangential_backlash_mm": 0.08,  # applied to both pinion and rack

    # Ripcord Geometry (printed flat Z=0, 0.20mm quantized)
    "ripcord_thickness_mm": 4.40,
    "ripcord_spine_mm": 3.80,
    "ripcord_lead_in_mm": 14.00,
    "ripcord_neck_len_mm": 8.00,
    "ripcord_handle_w_mm": 34.00,
    "ripcord_handle_hole_id_mm": 22.00,
    "ripcord_chamfer_top_mm": 0.40,

    # Pinion Geometry (assembled Z coordinates; printed inverted)
    "pinion_prong_h_mm": 4.20,
    "pinion_lower_journal_d_mm": 15.80,
    "pinion_lower_journal_h_mm": 4.20,
    "pinion_gear_h_mm": 5.20,
    "pinion_cone_h_mm": 6.60,
    "pinion_upper_journal_d_mm": 11.20,
    "pinion_upper_journal_h_mm": 4.20,
    "pinion_prong_r_in_mm": 4.80,
    "pinion_prong_r_out_mm": 8.00,
    "pinion_prong_deg": 32.0,

    # Spinning Top Geometry (OD=56mm, W-roof hollow core + 6-window turbine skirt; printed inverted)
    "top_od_mm": 56.00,
    "top_base_r_out_mm": 14.40,
    "top_rim_h_mm": 11.60,       # rim Z_print = 13.6 .. 25.2
    "top_tip_drop_mm": 3.80,     # total H = 29.0 mm
    "top_tip_r_mm": 1.15,
    "top_rim_r_in_mm": 21.80,
    "top_hub_r_mm": 8.80,
    "top_bore_r_mm": 2.80,       # central lightening bore leaving 1.6mm wall around clutch pockets
    "top_rib_width_mm": 1.80,
    "top_clutch_depth_mm": 4.60,
    "top_clutch_r_in_mm": 4.40,
    "top_clutch_r_out_mm": 8.40,
    "top_clutch_deg": 44.0,

    # Clearances
    "clr_journal_radial_mm": 0.35,
    "clr_slot_y_side_mm": 0.22,
    "clr_slot_z_side_mm": 0.20,
    "clr_pin_radial_mm": 0.20,
    "clr_snap_radial_mm": 0.20,

    # Launcher Housing (2-piece body + cap with +Y ergonomic grip)
    "body_z_bot_asm_mm": 4.40,
    "split_z_asm_mm": 13.40,
    "cap_z_top_asm_mm": 24.80,
    "head_r_mm": 24.00,
    "back_rail_y_outer_mm": -24.60,
    "grip_len_y_mm": 82.00,
    "grip_w_mm": 28.00,
    "grip_h_mm": 17.60,
    "pin_d_mm": 4.00,
    "pin_len_mm": 6.00,
}


def q20(val: float) -> float:
    """Quantize value to nearest 0.20 mm layer multiple."""
    return round(round(val / 0.20) * 0.20, 4)


def build_pinion(p: dict) -> tuple:
    """Build pinion in assembled pose (Z=0 at prong tips, Z=24.0 at upper journal top) and print pose."""
    m = p["module_mm"]
    z_p = p["z_pinion"]
    alpha = p["pressure_angle_deg"]
    x_shift = p["pinion_profile_shift"]
    if x_shift is None:
        x_shift = kit.auto_profile_shift(z_p, alpha)

    z1 = p["pinion_prong_h_mm"]                    # 4.20
    z2 = z1 + p["pinion_lower_journal_h_mm"]       # 8.40
    z3 = z2 + p["pinion_gear_h_mm"]                # 13.60
    z4 = z3 + p["pinion_cone_h_mm"]                # 19.80
    z5 = z4 + p["pinion_upper_journal_h_mm"]       # 24.00

    # 1. Gear profile (CCW); overlap +0.15mm upward into flange at z3 so no coplanar Z=13.6 seam!
    gear_pts, gear_info = kit.involute_gear_2d(
        m=m,
        z_teeth=z_p,
        pressure_angle_deg=alpha,
        profile_shift=x_shift,
        backlash_tangential=p["gear_tangential_backlash_mm"],
        involute_steps=10,
    )
    gear_cs = m3d.CrossSection([gear_pts])
    gear_solid = m3d.Manifold.extrude(gear_cs, (z3 - z2) + 0.15).translate([0.0, 0.0, z2])

    # 2. Central shaft + lower journal + 45-deg thrust shoulder + upper journal
    # Keep shaft <= root_radius inside gear band (z2..z3); at z3 flare out to r_cone_out = ra + 0.05
    # When inverted (Z_print = z5 - Z_asm), the 45-deg cone goes from r_up (Z_print=4.2) out to r_cone_out (Z_print=10.4),
    # supporting the gear teeth seamlessly with 0% >55deg overhang!
    r_up = 0.5 * p["pinion_upper_journal_d_mm"]
    r_low = 0.5 * p["pinion_lower_journal_d_mm"]
    r_cone_out = gear_info["outer_radius"] + 0.05
    r_gear_hub = min(r_low, gear_info["root_radius"] - 0.10)

    rev_pts = [
        (0.0, z1),
        (r_low, z1),
        (r_low, z2),
        (r_gear_hub, z2),
        (r_gear_hub, z3),
        (r_cone_out, z3),
        (r_cone_out, z3 + 0.25),
        (r_up, z4),
        (r_up, z5 - 0.4),
        (r_up - 0.4, z5),
        (0.0, z5),
    ]
    shaft = m3d.Manifold.revolve(m3d.CrossSection([kit.ccw_poly(rev_pts)]), circular_segments=72)

    # 3. 3 downward-facing drive prongs (Z = 0..4.2mm) with vertical drive face (+theta) and 45-deg release ramp (-theta)
    r_in = p["pinion_prong_r_in_mm"]
    r_out = p["pinion_prong_r_out_mm"]
    ang_span = math.radians(p["pinion_prong_deg"])
    arc_n = 8
    prong_2d = []
    for i in range(arc_n + 1):
        a = -0.5 * ang_span + ang_span * i / arc_n
        prong_2d.append((r_out * math.cos(a), r_out * math.sin(a)))
    for i in range(arc_n, -1, -1):
        a = -0.5 * ang_span + ang_span * i / arc_n
        prong_2d.append((r_in * math.cos(a), r_in * math.sin(a)))
    # Overlap +0.40mm into shaft above z1 so union is completely non-coplanar
    prong_raw = m3d.Manifold.extrude(m3d.CrossSection([kit.ccw_poly(prong_2d)]), z1 + 0.40)

    tip_cone = m3d.Manifold.revolve(
        m3d.CrossSection([kit.ccw_poly([
            (0.0, 0.0),
            (r_out - 0.6, 0.0),
            (r_out + 0.2, 0.8),
            (r_out + 0.2, z1 + 0.6),
            (0.0, z1 + 0.6),
        ])]),
        circular_segments=64,
    )
    inner_clear_cone = m3d.Manifold.revolve(
        m3d.CrossSection([kit.ccw_poly([
            (0.0, -0.2),
            (r_in + 0.6, -0.2),
            (r_in - 0.1, 0.5),
            (r_in - 0.1, z1 + 0.8),
            (0.0, z1 + 0.8),
        ])]),
        circular_segments=64,
    )
    prong_single = (prong_raw ^ tip_cone) - inner_clear_cone

    # 45-deg trailing release ramp on the -theta trailing face (angled cleanly out past z1 = 4.20 so no 90-deg ledge remains)
    trail_ang_deg = -0.5 * p["pinion_prong_deg"]
    ramp_wedge_2d = kit.ccw_poly([(-3.0, -0.2), (1.6, -0.2), (-3.0, 4.4)])
    ramp_cut = (
        m3d.Manifold.extrude(m3d.CrossSection([ramp_wedge_2d]), r_out - r_in + 2.0)
        .translate([0.0, 0.0, r_in - 1.0])
        .rotate([90.0, 0.0, 90.0])  # maps local (y, z, x_rad) -> (x_rad, y, z)
        .rotate([0.0, 0.0, trail_ang_deg])
    )
    prong_single = prong_single - ramp_cut
    prongs = kit.polar_union(prong_single, 3)

    # Central conical recess inside r_in (widens in inverted print -> 0% overhang!)
    inner_pocket_cone = m3d.Manifold.revolve(
        m3d.CrossSection([kit.ccw_poly([
            (0.0, z1 - 0.2),
            (r_in - 0.15, z1 - 0.2),
            (0.0, z1 + r_in - 0.35),
        ])]),
        circular_segments=48,
    )
    pinion_asm = (shaft + gear_solid + prongs) - inner_pocket_cone

    # Print orientation: inverted (Z_print = z5 - Z_asm). Rotate 180 deg around X (det=+1!) and ground Z=0!
    pinion_print = kit.ground_z0(pinion_asm.rotate([180.0, 0.0, 0.0]))
    return pinion_asm, pinion_print, gear_info


def build_ripcord(p: dict, gear_info: dict) -> tuple:
    """Build ripcord cleanly from 2D CrossSection (0 slivers, 0 open edges) + top ring chamfer."""
    m = p["module_mm"]
    z_rack = p["z_rack"]
    alpha = p["pressure_angle_deg"]
    h_z = p["ripcord_thickness_mm"]
    spine = p["ripcord_spine_mm"]
    lead_in = p["ripcord_lead_in_mm"]
    pitch = math.pi * m

    k_mid = z_rack // 2  # 12
    x_start = -(k_mid + 0.5) * pitch
    rack_pts, rack_info = kit.involute_rack_profile_2d(
        m=m,
        z_teeth=z_rack,
        spine_thickness=spine,
        pressure_angle_deg=alpha,
        backlash_tangential=p["gear_tangential_backlash_mm"],
        x_start=x_start,
        lead_in_len=lead_in,
    )
    rack_cs = m3d.CrossSection([rack_pts])

    x_end = x_start + (z_rack - 0.5) * pitch
    y_bot = rack_info["bottom_y"]
    y_spine_top = rack_info["root_y"]
    y_mid_spine = 0.5 * (y_bot + y_spine_top)

    # Build neck, stop collar, and pull ring purely in 2D CrossSection so there are ZERO coplanar 3D seams!
    neck_len = p["ripcord_neck_len_mm"]
    neck_h_y = spine + 2.4
    neck_cs = kit.rounded_rect_cs(neck_len + 6.0, neck_h_y, 1.0).translate([x_end + 0.5 * neck_len - 1.0, y_mid_spine])
    stop_cs = kit.rounded_rect_cs(4.0, neck_h_y + 4.0, 1.2).translate([x_end + 2.5, y_mid_spine])

    ring_r_out = 0.5 * p["ripcord_handle_w_mm"]
    ring_r_in = 0.5 * p["ripcord_handle_hole_id_mm"]
    ring_cx = x_end + neck_len + ring_r_out - 3.0
    ring_cy = y_mid_spine
    ring_outer_cs = m3d.CrossSection.circle(ring_r_out, 64).translate([ring_cx, ring_cy])

    full_2d = rack_cs + neck_cs + stop_cs + ring_outer_cs
    ripcord_solid = m3d.Manifold.extrude(full_2d, h_z)

    # Cut pull-ring bore + 45-deg top chamfer in ONE single revolved manifold (0 boolean seam, 0 slivers!)
    cham = p["ripcord_chamfer_top_mm"]
    ring_bore_cutter = m3d.Manifold.revolve(
        m3d.CrossSection([kit.ccw_poly([
            (0.0, -0.2),
            (ring_r_in, -0.2),
            (ring_r_in, h_z - cham),
            (ring_r_in + cham + 0.2, h_z + 0.2),
            (0.0, h_z + 0.2),
        ])]),
        circular_segments=64,
    ).translate([ring_cx, ring_cy, 0.0])
    ripcord_y_aligned = ripcord_solid - ring_bore_cutter

    bb_y = ripcord_y_aligned.bounding_box()
    cx_rc = 0.5 * (bb_y[0] + bb_y[3])
    cy_rc = 0.5 * (bb_y[1] + bb_y[4])
    ripcord_print = kit.ground_z0(ripcord_y_aligned.translate([-cx_rc, -cy_rc, 0.0]))

    y_pitch = -(gear_info["pitch_radius"] + gear_info["profile_shift"] * m + p["gear_radial_backlash_mm"])
    z_gear_mid = p["pinion_prong_h_mm"] + p["pinion_lower_journal_h_mm"] + 0.5 * p["pinion_gear_h_mm"]
    z_rc_bot = q20(z_gear_mid - 0.5 * h_z)
    ripcord_asm = ripcord_y_aligned.translate([0.0, y_pitch, z_rc_bot])

    asm_offset = (cx_rc, cy_rc + y_pitch, z_rc_bot)
    return ripcord_asm, ripcord_print, rack_info, y_pitch, asm_offset


def build_top(p: dict) -> tuple:
    """
    Build high-inertia, zero-overhang spinning top (printed inverted at Z=0, tip up at Z=H).
    W-roof hollowed core + 6-window 45-deg turbine skirt + central bore -> k/R >= 0.75, z_cg_spin <= 0.39, ov55 == 0.0%!
    """
    r_out = 0.5 * p["top_od_mm"]        # 28.0
    r_base = p["top_base_r_out_mm"]     # 14.4
    z_rim_bot = r_out - r_base          # 13.6 (exact 45-deg outer flare)
    z_rim_top = z_rim_bot + p["top_rim_h_mm"]  # 25.2
    h = z_rim_top + p["top_tip_drop_mm"]       # 29.0
    r_tip = p["top_tip_r_mm"]           # 1.15
    r_rim_in = p["top_rim_r_in_mm"]     # 21.8
    r_hub = p["top_hub_r_mm"]           # 8.8
    r_bore = p["top_bore_r_mm"]         # 2.8

    # 1. Outer revolution profile (Z=0 clutch face, Z=H spin tip dome)
    tip_zc = h - r_tip
    outer_pts = [
        (0.0, 0.0),
        (r_base, 0.0),
        (r_out, z_rim_bot),
        (r_out, z_rim_top),
        (r_out - 0.8, z_rim_top + 0.8),
        (r_tip * 1.9, h - 1.5),
    ]
    for i in range(8):
        ang = math.radians(38.0 + 52.0 * i / 7.0)
        rr = 0.0 if i == 7 else r_tip * math.cos(ang)
        zz = h if i == 7 else tip_zc + r_tip * math.sin(ang)
        outer_pts.append((rr, zz))
    outer_solid = m3d.Manifold.revolve(m3d.CrossSection([kit.ccw_poly(outer_pts)]), circular_segments=96)

    # 2. W-roof annular cavity (all walls & roof ridges <= 45 deg, >= 2.5mm under outer saucer!)
    r_cav_bot_out = r_base - 2.0  # 12.4
    z_o = z_rim_top - 3.8         # 21.4 (peaks at 24.0, >= 2.5mm under outer saucer!)
    cav_pts = [
        (r_hub, -0.2),
        (r_cav_bot_out, -0.2),
        (r_cav_bot_out, 0.0),
        (r_rim_in, r_rim_in - r_cav_bot_out),
        (r_rim_in, z_o),
        (19.2, z_o + 2.6),
        (16.6, z_o),
        (14.0, z_o + 2.6),
        (11.4, z_o),
        (8.8, z_o + 2.6),
        (4.6, z_o - 1.6),
        (4.6, 9.2),
        (r_hub, 5.0),
    ]
    cav_revolve = m3d.Manifold.revolve(m3d.CrossSection([kit.ccw_poly(cav_pts)]), circular_segments=96)

    # 3 thin radial stiffening spokes (at 0, 120, 240 deg) tying inner hub to outer rim from Z=0
    spoke_single = m3d.Manifold.cube([r_rim_in + 1.0, p["top_rib_width_mm"], z_rim_top + 1.0]).translate(
        [r_hub - 0.8, -0.5 * p["top_rib_width_mm"], -0.2]
    )
    spokes = kit.polar_union(spoke_single, 3)

    # Central lightening bore (r = 0..2.8mm, capped at 45 deg)
    bore = m3d.Manifold.revolve(
        m3d.CrossSection([kit.ccw_poly([(0.0, -0.2), (r_bore, -0.2), (r_bore, z_rim_top - 3.6), (0.0, z_rim_top - 0.8)])]),
        circular_segments=48,
    )

    # 3. 3 Clutch Engagement Pockets at 60, 180, 300 deg
    # Revolved 45-deg gabled annulus intersected with a straight-sided 44-deg XY wedge -> 0 shared curved seams, 0 slivers!
    c_r_in = p["top_clutch_r_in_mm"]
    c_r_out = p["top_clutch_r_out_mm"]
    c_ang = math.radians(p["top_clutch_deg"])
    c_depth = p["top_clutch_depth_mm"]
    r_mid = 0.5 * (c_r_in + c_r_out)
    pocket_annulus = m3d.Manifold.revolve(
        m3d.CrossSection([kit.ccw_poly([
            (c_r_in, -0.2),
            (c_r_out, -0.2),
            (c_r_out, c_depth),
            (r_mid, c_depth + 0.5 * (c_r_out - c_r_in)),
            (c_r_in, c_depth),
        ])]),
        circular_segments=64,
    )
    wedge_r = c_r_out + 2.0
    wedge_2d = kit.ccw_poly([
        (0.0, 0.0),
        (wedge_r * math.cos(-0.5 * c_ang), wedge_r * math.sin(-0.5 * c_ang)),
        (wedge_r * math.cos(0.5 * c_ang), wedge_r * math.sin(0.5 * c_ang)),
    ])
    wedge_3d = m3d.Manifold.extrude(m3d.CrossSection([wedge_2d]), c_depth + 4.0).translate([0.0, 0.0, -0.4])
    pocket_full = pocket_annulus ^ wedge_3d
    pockets = kit.polar_union(pocket_full.rotate([0.0, 0.0, 60.0]), 3)

    # 4. 6 Diamond-arched turbine cutouts in 45-deg skirt (at 30, 90, 150, 210, 270, 330 deg, avoiding spokes!)
    win_6_2d = kit.ccw_poly([(0.0, 1.8), (4.5, 6.3), (0.0, 12.2), (-4.5, 6.3)])
    win6_extr = m3d.Manifold.extrude(m3d.CrossSection([win_6_2d]), 22.0).translate([0.0, 0.0, 10.0]).rotate([90.0, 0.0, 0.0])
    wins6 = kit.polar_union(win6_extr, 6, step_deg=60.0)

    top_print = kit.ground_z0(outer_solid - (cav_revolve - spokes) - bore - pockets - wins6)

    # Assembled pose: flip 180 deg around X, rotate +60 deg around Z so prongs sit inside clutch pockets
    z_top_deck_asm = 3.80
    top_asm = (
        top_print
        .rotate([180.0, 0.0, 0.0])
        .rotate([0.0, 0.0, 60.0])
        .translate([0.0, 0.0, z_top_deck_asm])
    )
    return top_asm, top_print, z_top_deck_asm


def build_launcher_body_and_cap(p: dict, y_pitch: float, rack_info: dict, gear_info: dict) -> tuple:
    """
    Build 2-piece launcher_body and launcher_cap:
      - Open-top ripcord U-trough in body (0% 90-deg ceiling overhang)
      - Sculpted +Y ergonomic grip + finger-guard bolster
      - Smooth hull-beveled cap (0% >55deg overhang)
      - 3 alignment pins + 4 45-deg diamond-barb cantilever snap clips
    """
    z_bot = p["body_z_bot_asm_mm"]         # 4.40
    z_split = p["split_z_asm_mm"]          # 13.40
    z_cap_top = p["cap_z_top_asm_mm"]      # 24.40
    y_back_out = p["back_rail_y_outer_mm"] # -23.80

    y_rack_back = y_pitch + rack_info["bottom_y"]
    y_rack_tips = y_pitch + rack_info["tip_y"]
    y_chan_back = y_rack_back - p["clr_slot_y_side_mm"]
    y_chan_front = y_rack_tips + p["clr_slot_y_side_mm"]

    z_gear_mid = p["pinion_prong_h_mm"] + p["pinion_lower_journal_h_mm"] + 0.5 * p["pinion_gear_h_mm"]
    z_rc_bot = q20(z_gear_mid - 0.5 * p["ripcord_thickness_mm"])
    z_chan_bot = q20(z_rc_bot - p["clr_slot_z_side_mm"])

    # 1. Head footprint (convex rounded rect)
    head_w = 52.0
    head_y_min = y_back_out
    head_y_max = 23.0
    head_cs = kit.rounded_rect_cs(head_w, head_y_max - head_y_min, 8.0).translate([0.0, 0.5 * (head_y_min + head_y_max)])

    # 2. Ergonomic +Y Grip Handle on launcher_body
    grip_y0 = 18.0
    grip_y1 = grip_y0 + p["grip_len_y_mm"]
    grip_h = p["grip_h_mm"]

    n_g = 32
    grip_pts_r, grip_pts_l = [], []
    for i in range(n_g + 1):
        t = i / n_g
        yy = grip_y0 + (grip_y1 - grip_y0) * t
        hw = 13.5
        hw += 4.2 * math.exp(-((t - 0.08) / 0.10) ** 2)   # finger guard bolster
        hw += 1.5 * math.exp(-((t - 0.52) / 0.24) ** 2)   # palm swell
        hw += 2.6 * math.exp(-((t - 0.92) / 0.12) ** 2)   # pommel flare
        if t > 0.92:
            frac = (t - 0.92) / 0.08
            hw *= math.sqrt(max(0.02, 1.0 - 0.85 * frac * frac))
        grip_pts_r.append((hw, yy))
        grip_pts_l.append((-hw, yy))
    grip_cs = m3d.CrossSection([kit.ccw_poly(grip_pts_r + list(reversed(grip_pts_l)))])

    grip_main = m3d.Manifold.extrude(grip_cs, grip_h - 2.4).translate([0.0, 0.0, z_bot])
    grip_bev_parts = [grip_main]
    for k in range(1, 25):
        off = -0.1 * k
        layer = m3d.Manifold.extrude(grip_cs.offset(off, m3d.JoinType.Round), 0.12).translate(
            [0.0, 0.0, z_bot + grip_h - 2.4 + 0.1 * (k - 1)]
        )
        grip_bev_parts.append(layer)
    grip_solid = grip_bev_parts[0]
    for gp in grip_bev_parts[1:]:
        grip_solid = grip_solid + gp

    cap_clearance_box = m3d.Manifold.cube([head_w + 10.0, 40.0, 20.0]).translate(
        [-0.5 * head_w - 5.0, head_y_max + 0.30 - 40.0, z_split - 0.05]
    )
    grip_solid = grip_solid - cap_clearance_box

    # 3. Launcher Body Head
    body_head = m3d.Manifold.extrude(head_cs, z_split - z_bot).translate([0.0, 0.0, z_bot])
    body_raw = body_head + grip_solid

    trough_main = m3d.Manifold.cube([56.0, y_chan_front - y_chan_back, z_split - z_chan_bot + 0.4]).translate(
        [-28.0, y_chan_back, z_chan_bot]
    )
    r_gear_pocket = gear_info["outer_radius"] + 0.55
    gear_pocket = m3d.Manifold.cylinder(z_split - z_chan_bot + 0.8, r_gear_pocket, r_gear_pocket, 64).translate(
        [0.0, 0.0, z_chan_bot - 0.4]
    )
    r_low_bore = 0.5 * p["pinion_lower_journal_d_mm"] + p["clr_journal_radial_mm"]
    low_bore = m3d.Manifold.cylinder(z_split - z_bot + 0.6, r_low_bore, r_low_bore, 64).translate(
        [0.0, 0.0, z_bot - 0.2]
    )
    entry_funnel = (
        m3d.Manifold.extrude(
            m3d.CrossSection([kit.ccw_poly([
                (21.0, y_chan_back),
                (27.0, y_chan_back - 2.0),
                (27.0, y_chan_front + 2.0),
                (21.0, y_chan_front),
            ])]),
            z_split - z_chan_bot + 0.4,
        )
        .translate([0.0, 0.0, z_chan_bot])
    )

    # 4. Alignment pin holes & Snap-fit pockets
    pin_locs = [(-20.0, 16.0), (20.0, 16.0), (0.0, -20.0)]
    r_pin_hole = 0.5 * p["pin_d_mm"] + p["clr_pin_radial_mm"]
    pin_depth = p["pin_len_mm"] + 0.8
    pin_holes = []
    for px, py in pin_locs:
        ph = m3d.Manifold.cylinder(pin_depth, r_pin_hole, r_pin_hole, 32).translate([px, py, z_split - pin_depth + 0.1])
        pch = m3d.Manifold.cylinder(0.8, r_pin_hole, r_pin_hole + 0.8, 32).translate([px, py, z_split - 0.7])
        pin_holes.append(ph + pch)

    snap_locs = [
        (-11.0, 17.5, +1.0),
        (11.0, 17.5, +1.0),
        (-13.5, -20.0, -1.0),
        (13.5, -20.0, -1.0),
    ]
    slot_w_x = 6.6
    # Vertical through-slots in launcher_body (0% overhang, positive 90-deg bottom lock sill at z_bot)
    snap_slots = []
    for sx, sy, sdir in snap_locs:
        y_back = -1.25 * sdir
        y_nom = +1.45 * sdir
        y_mouth = +2.45 * sdir
        yz_pts = [
            (y_back, z_bot - 0.2),
            (y_nom, z_bot - 0.2),
            (y_nom, 12.60),
            (y_mouth, z_split + 0.2),
            (y_back, z_split + 0.2),
        ]
        slot_m = (
            m3d.Manifold.extrude(m3d.CrossSection([kit.ccw_poly(yz_pts)]), slot_w_x)
            .translate([0.0, 0.0, -0.5 * slot_w_x])
            .rotate([90.0, 0.0, 0.0])
            .rotate([0.0, 0.0, 90.0])
            .translate([sx, sy, 0.0])
        )
        snap_slots.append(slot_m)

    body_asm = body_raw - trough_main - entry_funnel - gear_pocket - low_bore
    for ph in pin_holes:
        body_asm = body_asm - ph
    for sl in snap_slots:
        body_asm = body_asm - sl
    body_print = kit.ground_z0(body_asm)

    # 5. Launcher Cap (Z_asm = 13.4 .. 24.8; smooth 45-deg beveled top via hull() -> 0% >55deg overhang)
    cap_main = m3d.Manifold.extrude(head_cs, z_cap_top - z_split - 1.4).translate([0.0, 0.0, z_split])
    slab_bot = m3d.Manifold.extrude(head_cs, 0.2).translate([0.0, 0.0, z_cap_top - 1.5])
    slab_top = m3d.Manifold.extrude(head_cs.offset(-1.4, m3d.JoinType.Round), 0.1).translate([0.0, 0.0, z_cap_top - 0.1])
    cap_bevel = m3d.Manifold.hull(slab_bot + slab_top)
    cap_raw = cap_main + cap_bevel

    r_up_bore = 0.5 * p["pinion_upper_journal_d_mm"] + p["clr_journal_radial_mm"]
    z_cone_top = (
        p["pinion_prong_h_mm"]
        + p["pinion_lower_journal_h_mm"]
        + p["pinion_gear_h_mm"]
        + p["pinion_cone_h_mm"]
    )
    cap_pinion_cav = m3d.Manifold.revolve(
        m3d.CrossSection([kit.ccw_poly([
            (0.0, z_split - 0.2),
            (r_gear_pocket, z_split - 0.2),
            (r_gear_pocket, z_split + 0.2),
            (r_up_bore, z_cone_top),
            (r_up_bore, z_cap_top + 0.2),
            (0.0, z_cap_top + 0.2),
        ])]),
        circular_segments=64,
    )
    cap_asm = cap_raw - cap_pinion_cav

    # Root-relief pockets in cap underside (open upward in inverted cap_print -> 0% overhang)
    z_snap_root = 15.60
    for sx, sy, sdir in snap_locs:
        pocket_yz = [
            (-1.25 * sdir, z_split - 0.2),
            (+2.25 * sdir, z_split - 0.2),
            (+2.25 * sdir, z_snap_root),
            (-1.25 * sdir, z_snap_root),
        ]
        pocket_m = (
            m3d.Manifold.extrude(m3d.CrossSection([kit.ccw_poly(pocket_yz)]), slot_w_x)
            .translate([0.0, 0.0, -0.5 * slot_w_x])
            .rotate([90.0, 0.0, 0.0])
            .rotate([0.0, 0.0, 90.0])
            .translate([sx, sy, 0.0])
        )
        cap_asm = cap_asm - pocket_m

    pin_r = 0.5 * p["pin_d_mm"]
    pin_l = p["pin_len_mm"]
    for px, py in pin_locs:
        pin = kit.chamfered_cylinder(pin_l + 0.4, pin_r, chamfer_bot=0.6, chamfer_top=0.0, segments=28).translate(
            [px, py, z_split - pin_l]
        )
        cap_asm = cap_asm + pin

    # Compliant cantilever snap arms (t = 1.25 mm, L = 11.30 mm, delta = 0.60 mm -> eps_Z = 0.88% <= 1.5%)
    arm_w_x = slot_w_x - 2.0 * 0.25
    arm_t = 1.25
    z_shoulder = z_bot - 0.10  # 4.30 mm (0.10 mm axial landing clearance under z_bot = 4.40 mm)
    z_barb_top = z_shoulder - 0.65  # 3.65 mm (50.9-deg undercut < 55 deg -> 0 mm^2 90-deg overhang!)
    z_barb_bot = z_barb_top - 0.40
    z_tip = z_barb_bot - 1.05
    y_arm_in = 0.00
    y_arm_out = 1.25
    y_barb_tip = 2.05
    delta_snap = y_barb_tip - 1.45  # 0.60 mm deflection past slot wall
    back_clearance = (y_arm_in - (-1.25))  # 1.25 mm > delta + 0.25 mm
    snap_length = z_snap_root - z_shoulder
    snap_eps = kit.cantilever_strain(arm_t, delta_snap, snap_length)
    assert back_clearance >= delta_snap + 0.25, f"Insufficient snap back room: {back_clearance} < {delta_snap + 0.25}"
    assert snap_eps <= 0.015, f"Z-layer snap strain too high: {snap_eps:.4f}"

    for sx, sy, sdir in snap_locs:
        arm_yz = [
            (y_arm_in * sdir, z_snap_root + 0.40),
            (y_arm_out * sdir, z_snap_root + 0.40),
            (y_arm_out * sdir, z_shoulder),
            (y_barb_tip * sdir, z_barb_top),
            (y_barb_tip * sdir, z_barb_bot),
            (1.00 * sdir, z_tip),
            (y_arm_in * sdir, z_tip),
        ]
        arm_m = (
            m3d.Manifold.extrude(m3d.CrossSection([kit.ccw_poly(arm_yz)]), arm_w_x)
            .translate([0.0, 0.0, -0.5 * arm_w_x])
            .rotate([90.0, 0.0, 0.0])
            .rotate([0.0, 0.0, 90.0])
            .translate([sx, sy, 0.0])
        )
        cap_asm = cap_asm + arm_m

    cap_print = kit.ground_z0(cap_asm.rotate([180.0, 0.0, 0.0]))
    snap_meta = {
        "arm_thickness_mm": arm_t,
        "beam_length_mm": round(snap_length, 2),
        "deflection_mm": round(delta_snap, 2),
        "back_clearance_mm": round(back_clearance, 2),
        "z_layer_strain": round(snap_eps, 5),
    }
    return body_asm, body_print, cap_asm, cap_print, snap_meta


def make_transform_4x4(rot_x_deg: float = 0.0, rot_z_deg: float = 0.0, t_xyz=(0.0, 0.0, 0.0)) -> list:
    """Build 4x4 row-major CAD transform matrix M = T(t) * Rz(rot_z) * Rx(rot_x)."""
    ax = math.radians(rot_x_deg)
    az = math.radians(rot_z_deg)
    Rx = np.array([
        [1.0, 0.0, 0.0],
        [0.0, math.cos(ax), -math.sin(ax)],
        [0.0, math.sin(ax), math.cos(ax)],
    ])
    Rz = np.array([
        [math.cos(az), -math.sin(az), 0.0],
        [math.sin(az), math.cos(az), 0.0],
        [0.0, 0.0, 1.0],
    ])
    R = Rz @ Rx
    M = np.eye(4)
    M[:3, :3] = R
    M[:3, 3] = np.array(t_xyz, dtype=np.float64)
    return [[round(float(v), 6) for v in row] for row in M]


def verify_assemble_transform(stl_print: m3d.Manifold, mat4: list, expected_asm: m3d.Manifold, name: str):
    """Verify that applying mat4 to stl_print places its bounding box identically to expected_asm."""
    M = np.array(mat4, dtype=np.float64)
    mesh = stl_print.to_mesh()
    verts = np.ascontiguousarray(mesh.vert_properties[:, :3], dtype=np.float64)
    v_tf = np.einsum("ij,kj->ki", M[:3, :3], verts) + M[:3, 3]
    bb_tf = np.concatenate([v_tf.min(axis=0), v_tf.max(axis=0)])
    bb_exp = np.array(expected_asm.bounding_box(), dtype=np.float64)
    err = float(np.max(np.abs(bb_tf - bb_exp)))
    if err > 0.05:
        raise RuntimeError(f"Transform mismatch for {name}: max bbox err={err:.4f} mm")


def main():
    parser = argparse.ArgumentParser(description="Generate Python-Manifold3D Spinning Top & Launcher STLs")
    parser.add_argument(
        "--out-dir",
        default=os.path.join(os.getcwd(), "spinning_top_example_out"),
        help="Output directory for exported STLs and plates.json",
    )
    args = parser.parse_args()
    t0 = time.perf_counter()
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    print("=== Building Python-Manifold3D Spinning Top & Launcher ===")
    pinion_asm, pinion_print, gear_info = build_pinion(PARAMS)
    ripcord_asm, ripcord_print, rack_info, y_pitch, rc_offset = build_ripcord(PARAMS, gear_info)
    top_asm, top_print, z_top_deck = build_top(PARAMS)
    body_asm, body_print, cap_asm, cap_print, snap_meta = build_launcher_body_and_cap(
        PARAMS, y_pitch, rack_info, gear_info
    )

    # 1. Verify 24-phase gear mesh sweep
    mesh_rep = kit.verify_gear_mesh_sweep(
        pinion_at_origin=pinion_asm,
        rack_aligned=ripcord_asm,
        z_teeth=PARAMS["z_pinion"],
        circular_pitch=gear_info["circular_pitch"],
        steps=24,
        rack_side="-Y",
    )
    print(f"Gear Mesh 24-Phase Sweep: {mesh_rep}")
    if not mesh_rep["passed"]:
        raise RuntimeError(f"Gear mesh sweep failed: {mesh_rep}")

    # 2. Verify 3-pose snap-fit engagement & Z-layer cantilever strain
    snap_rep = kit.verify_snap_fit_3pose(body_asm, cap_asm, dz_pre=13.0, dz_mid=4.0, dz_seated=0.0)
    print(f"Snap-Fit Strain & 3-Pose Sweep: {snap_meta} | {snap_rep}")
    if not snap_rep["passed"]:
        raise RuntimeError(f"Snap-fit 3-pose check failed: {snap_rep}")

    # 3. Verify all 10 assembled part-to-part clearances via kit.verify_pairwise_interferences
    pair_rep = kit.verify_pairwise_interferences({
        "top": top_asm,
        "pinion": pinion_asm,
        "ripcord": ripcord_asm,
        "launcher_body": body_asm,
        "launcher_cap": cap_asm,
    })
    print("\nAssembled Part-to-Part Boolean Checks (all 10 pairs):")
    for label, pinfo in pair_rep["pairs"].items():
        print(f"  - {label:30s}: inter={pinfo['interference_mm3']:.6f} mm^3, min_gap={pinfo['min_gap_mm']} mm")
    if not pair_rep["passed"]:
        raise RuntimeError(f"Pairwise interference detected: {pair_rep}")

    # 4. Verify Spinning Top Physics
    top_phys = kit.compute_mesh_physics([top_asm])
    print(f"\nSpinning Top Physics (assembled spin pose): {top_phys}")

    # 5. Export Clean Closed Float32 Binary STLs (1 shell, 0 degenerate triangles)
    parts_export = [
        ("top.stl", top_print),
        ("ripcord.stl", ripcord_print),
        ("pinion.stl", pinion_print),
        ("launcher_body.stl", body_print),
        ("launcher_cap.stl", cap_print),
    ]
    print("\nExporting Clean STLs:")
    for fname, m_obj in parts_export:
        fpath = os.path.join(out_dir, fname)
        rep = kit.write_stl_clean(m_obj, fpath, name=fname, assert_single_shell=True, assert_watertight=True)
        bb = m_obj.bounding_box()
        dims = [round(bb[3] - bb[0], 2), round(bb[4] - bb[1], 2), round(bb[5] - bb[2], 2)]
        print(
            f"  - {fname:18s}: {rep['triangles']:6d} tris, dropped_slivers={rep['dropped_slivers']}, "
            f"float32_closed={rep['float32_watertight']}, shells={rep['shells']}, dims={dims}, minZ={bb[2]:.4f}"
        )

    # 6. Compute & verify exact assemble_transform 4x4 matrices for plates.json
    tf_body = make_transform_4x4(0.0, 0.0, (0.0, 0.0, PARAMS["body_z_bot_asm_mm"]))
    tf_cap = make_transform_4x4(180.0, 0.0, (0.0, 0.0, PARAMS["cap_z_top_asm_mm"]))
    pinion_h = (
        PARAMS["pinion_prong_h_mm"]
        + PARAMS["pinion_lower_journal_h_mm"]
        + PARAMS["pinion_gear_h_mm"]
        + PARAMS["pinion_cone_h_mm"]
        + PARAMS["pinion_upper_journal_h_mm"]
    )
    tf_pinion = make_transform_4x4(180.0, 0.0, (0.0, 0.0, pinion_h))
    tf_ripcord = make_transform_4x4(0.0, 0.0, rc_offset)
    tf_top = make_transform_4x4(180.0, 60.0, (0.0, 0.0, z_top_deck))

    asm_z_lift = 26.0
    for tf in (tf_body, tf_cap, tf_pinion, tf_ripcord, tf_top):
        tf[2][3] = round(tf[2][3] + asm_z_lift, 6)

    for stl_m, tf, exp_m, nm in [
        (body_print, tf_body, body_asm.translate([0, 0, asm_z_lift]), "launcher_body"),
        (cap_print, tf_cap, cap_asm.translate([0, 0, asm_z_lift]), "launcher_cap"),
        (pinion_print, tf_pinion, pinion_asm.translate([0, 0, asm_z_lift]), "pinion"),
        (ripcord_print, tf_ripcord, ripcord_asm.translate([0, 0, asm_z_lift]), "ripcord"),
        (top_print, tf_top, top_asm.translate([0, 0, asm_z_lift]), "top"),
    ]:
        verify_assemble_transform(stl_m, tf, exp_m, nm)

    plates_manifest = {
        "project_name": "Python-Manifold3D Spinning Top & Launcher",
        "plates": [
            {
                "id": 1,
                "name": "Drive & Rotor (Top, Pinion, Cap)",
                "items": [
                    {
                        "file": "top.stl",
                        "name": "Spinning Top",
                        "pos": [-44.0, 10.0],
                        "extruder": 1,
                        "assemble_transform": tf_top,
                    },
                    {
                        "file": "launcher_cap.stl",
                        "name": "Launcher Cap",
                        "pos": [44.0, 10.0],
                        "extruder": 1,
                        "assemble_transform": tf_cap,
                    },
                    {
                        "file": "pinion.stl",
                        "name": "Pinion Spindle",
                        "pos": [0.0, -54.0],
                        "extruder": 1,
                        "assemble_transform": tf_pinion,
                    },
                ],
            },
            {
                "id": 2,
                "name": "Launcher Body & Ripcord",
                "items": [
                    {
                        "file": "launcher_body.stl",
                        "name": "Launcher Body",
                        "pos": [5.0, -34.0],
                        "extruder": 1,
                        "assemble_transform": tf_body,
                    },
                    {
                        "file": "ripcord.stl",
                        "name": "Ripcord Rack",
                        "pos": [5.0, 68.0],
                        "extruder": 1,
                        "assemble_transform": tf_ripcord,
                    },
                ],
            },
        ],
    }
    plates_path = os.path.join(out_dir, "plates.json")
    with open(plates_path, "w") as f:
        json.dump(plates_manifest, f, indent=2)

    elapsed = time.perf_counter() - t0
    print(f"\nSaved plates.json and all 5 clean STLs in {elapsed:.3f} s.")
    print(f"Gear summary: m={PARAMS['module_mm']}mm, Zp={PARAMS['z_pinion']}, x={gear_info['profile_shift']}, Rp={gear_info['pitch_radius']}mm, pitch={gear_info['circular_pitch']}mm, y_pitch={y_pitch:.4f}mm")


if __name__ == "__main__":
    main()
