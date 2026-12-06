// assets/template.scad
// Starter parametric FDM 3D model template using BOSL2 — tuned for Bambu Lab X2D.
// Part of the openscad-fdm-modeling skill.

include <BOSL2/std.scad>

/* [Primary Dimensions] */
box_width = 60;        // [10:1:256] Outer width (X) — max 256 mm (single) / 235.5 mm (dual)
box_depth = 40;        // [10:1:256] Outer depth (Y)
box_height = 25;       // [5:1:260] Outer height (Z)
wall_thickness = 2.4;  // Target wall thickness (Arachne engine adapts line widths)
floor_thickness = 1.6; // Discrete multiple of layer_height (e.g., 0.8, 1.2, 1.6 mm)
corner_radius = 4.0;   // Outer vertical corner radius (>= 3.0 mm for high-temp stress relief)

/* [Print & Fit Tolerances] */
layer_height = 0.20;    // [0.08:0.02:0.28] Default layer height
nozzle_diam = 0.40;     // [0.20, 0.40, 0.60, 0.80] Confirm installed nozzle
clearance_tight = 0.12; // Press fit / friction fit
clearance_slip = 0.25;  // Sliding lid / removable insert
clearance_loose = 0.40; // Free-moving hinge or drop-in bin

/* [Thermal Compensation] */
// Shrinkage multiplier applied to final dimensions for high-temp chamber prints.
// PLA / PETG / CF composites at ambient chamber: 1.000 (no compensation)
// ABS / ASA unfilled at 65 °C chamber: 1.004–1.006
// PA / Nylon unfilled at 65 °C chamber: 1.005–1.008
// PC at 65 °C chamber: 1.005–1.007
shrinkage_comp = 1.000;

/* [Render Settings] */
part_to_render = "all"; // [all, body, lid, tpu_grip, cross_section, fitment_test, fitment_test_gauge]
$fa = 1;
$fs = 0.4;
eps = 0.01; // Epsilon to prevent Z-fighting in boolean cuts

// Inner cavity dimensions derived parametrically
effective_width  = box_width * shrinkage_comp;
effective_depth  = box_depth * shrinkage_comp;
effective_height = box_height * shrinkage_comp;

inner_width = effective_width - 2 * wall_thickness;
inner_depth = effective_depth - 2 * wall_thickness;
inner_height = effective_height - floor_thickness;
// Concentric inner corner radius: outer_radius - wall_thickness
inner_radius = max(0.5, corner_radius - wall_thickness);

module main_body() {
    diff()
    cuboid(
        [effective_width, effective_depth, effective_height],
        rounding = corner_radius,
        edges = "Z",             // Rounded vertical edges for stress relief & shrinkage resistance
        anchor = BOTTOM
    ) {
        // Hollow interior pocket
        tag("remove")
        up(floor_thickness)
        cuboid(
            [inner_width, inner_depth, inner_height + eps],
            rounding = inner_radius,
            edges = "Z",
            anchor = BOTTOM
        );
    }
}

module lid() {
    lid_thickness = 2.0;
    lip_height = 3.0;
    lip_clearance = clearance_slip;

    diff()
    cuboid(
        [effective_width, effective_depth, lid_thickness],
        rounding = corner_radius,
        edges = "Z",
        anchor = BOTTOM
    ) {
        // Alignment lip extending downwards into the box
        tag("keep")
        down(lip_height)
        cuboid(
            [inner_width - 2 * lip_clearance, inner_depth - 2 * lip_clearance, lip_height],
            rounding = max(0.2, inner_radius - lip_clearance),
            edges = "Z",
            anchor = BOTTOM
        );
    }
}

// Example flexible overmold / grip bumper (Main Left Nozzle direct-drive)
module tpu_grip() {
    grip_thick = 1.6;
    // Bumper ring wrapped around lower exterior
    difference() {
        cuboid(
            [effective_width + 2 * grip_thick, effective_depth + 2 * grip_thick, 8],
            rounding = corner_radius + grip_thick,
            edges = "Z",
            anchor = BOTTOM
        );
        down(eps)
        cuboid(
            [effective_width - eps, effective_depth - eps, 8 + 2 * eps],
            rounding = corner_radius,
            edges = "Z",
            anchor = BOTTOM
        );
    }
}

// Quick-print gauge strip to verify span / shrinkage on PEI plate (~3 min print)
module fitment_gauge() {
    cuboid([effective_width, 10, 1.0], rounding=1.5, edges="Z", anchor=BOTTOM);
}

// Render dispatcher
if (part_to_render == "all") {
    // Assembly preview
    main_body();
    up(effective_height + 5) lid();
    tpu_grip();
} else if (part_to_render == "body") {
    // Print orientation: sitting flat at Z = 0 (Main Nozzle or Aux Nozzle)
    main_body();
} else if (part_to_render == "lid") {
    // Print orientation: inverted flat at Z = 0
    yrot(180) down(2.0) lid();
} else if (part_to_render == "tpu_grip") {
    // Co-print body for TPU (Must be printed on Main Left Direct-Drive Nozzle)
    tpu_grip();
} else if (part_to_render == "cross_section") {
    // Visual inspection of internal fit and wall thickness
    back_half(s = ceil(effective_height * 2.5)) {
        main_body();
        up(effective_height) lid();
    }
} else if (part_to_render == "fitment_test_gauge") {
    fitment_gauge();
}
