// ============================================================================
// Reusable BOSL2 2D/3D CSG Patterns for Multi-Part FDM Signage & Marquetry
// Part of `.agents/skills/fdm-logo-signage`
// ============================================================================
// Copy or adapt these modules into `<project_name>/<model_name>.scad` (keep final
// `.scad` self-contained when rendering via the OpenSCAD REST API `/api/check`).

include <BOSL2/std.scad>

// 1. Support-Free Vertical Dovetail Puzzle Tenon (+X from X = 0)
//    - Female side: `difference() { half_a_2d(); puzzle_tenon_2d(..., extra = +clearance_tight/2); }`
//    - Male side:   `union()      { half_b_2d(); puzzle_tenon_2d(..., extra = -clearance_tight/2); }`
//    Total perimeter clearance = `clearance_tight` (recommended default: 0.12 mm).
module puzzle_tenon_2d(neck_w = 8.0, head_w = 12.0, length = 9.0, r_fillet = 1.0, extra = 0.0) {
    offset(r = r_fillet + extra)
    offset(r = -r_fillet)
    polygon([
        [-1.5, -neck_w / 2],
        [length, -head_w / 2],
        [length,  head_w / 2],
        [-1.5,  neck_w / 2]
    ]);
}

// 2. Boolean Marquetry Inlay Pattern (Zero Triple-Junction Gaps or Collisions)
//    - Keep the highest-relief overlapping element (`master_2d`, e.g., capital letter M) at 0 offset.
//    - Extend outline stroke terminations +1.2..1.5 mm into `master_2d` before subtracting
//      `offset(r = clearance_slip) master_2d()` so triple-junction corners seat flush.
//    - Expand enclosed pocket fills (`pocket_raw_2d`) by `dilate_into_wall` (~1.0 mm, strictly less
//      than half the surrounding outline wall thickness) before subtracting `offset(r = clearance_slip)`
//      of all surrounding outlines and master shapes.
module marquetry_pocket_inlay_2d(dilate_into_wall = 1.0, clearance_slip = 0.18) {
    // Usage: pass 2 children -> child(0) = raw pocket polygon, child(1) = union of surrounding shapes
    difference() {
        offset(r = dilate_into_wall) children(0);
        offset(r = clearance_slip) children(1);
    }
}

// 3. Island-Free Skeletal Wall Alignment Stencil + Spirit-Level Bottom Datum Rail
//    - IMPORTANT: Pass ONLY outer hole-free silhouettes (`PTS_*_OUT`, omitting interior letter holes)
//      as child(0) so interior letter counters (O, d, e, g, a) never create loose disconnected islands!
//    - Pass structural tie-bars + straight bottom spirit-level rail as child(1).
module skeletal_wall_stencil_2d(clearance_loose = 0.25, rim_w = 5.2) {
    difference() {
        offset(r = 1.2) offset(r = -1.2)
        union() {
            offset(r = clearance_loose + rim_w) children(0);
            children(1);
        }
        offset(r = clearance_loose) children(0);
    }
}

// 4. Compact 3-Piece Fitment Calibration Coupon (~8 min print, 69 x 28 x 4.0 mm, Volumes = 3)
//    Simultaneously calibrates:
//      - `clearance_tight` (same-color puzzle dovetail snap fit)
//      - `clearance_slip`  (multi-color inlay pocket radial clearance)
module signage_fitment_test_coupon(clearance_tight = 0.12, clearance_slip = 0.18, h_base = 4.0, eps = 0.01) {
    // Piece 1: Female dovetail + Ø12 mm inlay pocket
    left(16) difference() {
        offset_sweep(rect([26, 28], rounding = 2.5), height = h_base);
        up(-eps) linear_extrude(height = h_base + 2 * eps) {
            translate([13, 0]) rotate(180)
                puzzle_tenon_2d(neck_w = 6.0, head_w = 9.0, length = 7.0, r_fillet = 0.8, extra = clearance_tight / 2);
            translate([-5, 0]) circle(d = 12.0 + 2 * clearance_slip, $fn = 48);
        }
    }
    // Piece 2: Male dovetail plug
    right(14) linear_extrude(height = h_base, convexity = 6) union() {
        rect([16, 28], rounding = 2.5);
        translate([-8, 0]) rotate(180)
            puzzle_tenon_2d(neck_w = 6.0, head_w = 9.0, length = 7.0, r_fillet = 0.8, extra = -clearance_tight / 2);
    }
    // Piece 3: Stepped circular inlay disc (`h_base - 0.8` = quantized to 0.20 mm layers)
    right(34) cyl(d = 12.0, h = h_base - 0.8, anchor = BOTTOM, $fn = 48);
}
