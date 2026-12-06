---
name: python-manifold-fdm
description: >-
  Design, verify, visually inspect, and export parametric 3D-printable mechanical assemblies directly to binary STL and Bambu Studio .3mf using Python, manifold3d, and numpy — without requiring OpenSCAD. Includes exact involute gear/rack generators, BOSL2-style DFM primitives, float32-sliver-free STL export, multi-phase boolean interference sweeps, polyhedral inertia/COM optimization, and vectorized multi-angle/X-section STL preview rendering. Use for high-iteration mechanical assemblies, multi-phase kinematics, physics-optimized parts, or when OpenSCAD is unavailable.
compatibility: Python 3.9+ with manifold3d, numpy (<2.1 on Python 3.9), and pillow (venv recommended)
metadata:
  category: 3d-printing
  standard: agentskills.io
---

# Python + `manifold3d` Direct-to-STL FDM Modeling — Bambu Lab X2D

Design parametric, support-free 3D-printable mechanical assemblies directly in Python using the exact **Manifold** CSG kernel (`manifold3d`) + `numpy`, with sub-`0.2 s` rebuilds, in-memory multi-phase boolean clash sweeps, polyhedral inertia/COM optimization, and native Bambu Studio `.3mf` export.

> **Companion Packaging & Audit Tools**: Shares [`build_bambu_multiplate_3mf.py`](../openscad-fdm-modeling/scripts/build_bambu_multiplate_3mf.py), [`render_3mf_assembly_view.py`](../openscad-fdm-modeling/scripts/render_3mf_assembly_view.py), and [`audit_fdm_project.py`](../openscad-fdm-modeling/scripts/audit_fdm_project.py) from [`openscad-fdm-modeling`](../openscad-fdm-modeling/SKILL.md) for Bambu Lab X2D slicing presets and `.3mf` validation.

---

## When to Choose `python-manifold-fdm` vs. `openscad-fdm-modeling`

| Use `python-manifold-fdm` when... | Use `openscad-fdm-modeling` when... |
| :--- | :--- |
| Designing **high-iteration kinematic assemblies** (gears, cams, snap sweeps) that benefit from `< 0.2 s` rebuilds & automated multi-phase `(A ^ B).volume()` checks | You need **BOSL2 standard hardware** (`screws.scad` M2–M8 hex/socket nuts, `threading.scad` metric/ISO threads, `joiners.scad`) out of the box |
| You want **in-script physics optimization** (`numpy` polyhedral inertia $I_{zz}$, $k/R$, COM balance, beam strain sweeps) | The user explicitly wants an **OpenSCAD Customizer-ready `.scad`** file for Thingiverse/MakerWorld |
| Running headless in a lightweight Python environment **without OpenSCAD / REST API** | Converting 2D signs/logos (`fdm-logo-signage`) or texturing existing `.3mf`s (`fdm-surface-texturing`) |

---

## Environment Setup

Ensure a Python 3.9+ virtual environment has `manifold3d`, `numpy`, and `pillow` installed:

```bash
python3 -m venv .venv
.venv/bin/pip install manifold3d "numpy<2.1" pillow   # numpy>=2.1 allowed on Python 3.10+
```

---

## Bundled Scripts & Reference Example

- **[`scripts/manifold_fdm_kit.py`](./scripts/manifold_fdm_kit.py)**: Reusable parametric CAD + DFM + verification toolkit:
  - `ccw_poly(pts)` — enforces CCW winding on custom 2D polygons before `m3d.CrossSection`.
  - `ground_z0(m)` / `center_xy(m)` / `polar_union(m, count)` — BOSL2-style grounding & circular replication.
  - `chamfered_cylinder(...)` / `rounded_rect_cs(...)` / `teardrop_bore(...)` — support-free DFM primitives (`<= 45°` chamfers & gable crowns).
  - `involute_gear_2d(...)` & `involute_rack_profile_2d(...)` — exact profile-shifted (`auto_profile_shift` for $Z_p < 17$) involute spur gear and matching linear rack (`y = 0` pitch line).
  - `verify_gear_mesh_sweep(...)` & `verify_pairwise_interferences(...)` — sweeps kinematic phases and pairwise static poses via exact CSG booleans (`max_interference_mm3 == 0.0`, `min_gap_mm`).
  - `compute_mesh_physics(manifolds, density_g_mm3=0.00124)` — exact divergence-theorem mass, COM, radial eccentricity, $I_{zz}$, and flywheel $k/R$.
  - `write_stl_clean(m, path, name, assert_single_shell=True)` — strips float32-collapsed zero-area sliver triangles (`0` degenerates) and verifies single-shell manifoldness before writing binary STL.
- **[`scripts/render_stl_views.py`](./scripts/render_stl_views.py)**: Zero-OpenSCAD vectorized `numpy` + `PIL` Z-buffer rasterizer producing `<stem>_views.png` (`ISO`, `FRONT`, `RIGHT`, `TOP`, `BOTTOM`, exact plane-clipped `X-SECTION`) and `all_parts_overview.png`.
- **[`examples/spinning_top_launcher.py`](./examples/spinning_top_launcher.py)**: Production reference implementation of a 5-part 100% 3D-printed ripcord rack-and-pinion spinning top & launcher (`0.138 s` build + 24-phase gear sweep + 7-pair clash verification + 4×4 `assemble_transform` generation).

---

## Closed-Loop Workflow (Bambu Lab X2D)

### 1. Project Subfolder & Parametric Script
1. Place all project files inside a dedicated subfolder `<project_name>/` (never repository root).
2. Structure `<project_name>/generate_<model>.py` with a single `PARAMS` dictionary at the top (nozzle `0.40 mm`, layer height `0.20 mm` quantization, fit tolerances `clearance_tight = 0.12`, `clearance_slip = 0.25`, `clearance_loose = 0.40`, `shrinkage_comp`).
3. Import `manifold_fdm_kit`:
   ```python
   import os, sys
   KIT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.agents/skills/python-manifold-fdm/scripts"))
   if KIT_DIR not in sys.path:
       sys.path.insert(0, KIT_DIR)
   import manifold_fdm_kit as kit
   ```

### 2. In-Memory Boolean, Kinematic & Physics Verification
Before writing `.stl` files, assert all engineering checks inside Python:
- Run `kit.verify_pairwise_interferences({...})` across all static assembled parts (`max_interference_mm3 == 0.0`).
- For gears, align the rack pitch line (`y = 0`) at `y = ±(R_p + profile_shift * m + radial_backlash)` with a rack valley centered at `x = 0` (`x_start = -(N + 0.5) * p`), and call `kit.verify_gear_mesh_sweep(..., rack_side="-Y")` (`max_interference_mm3 == 0.0`, `min_gap_mm >= 0.15`).
- For snap-fits, run a 3-pose boolean sweep (`pre-entry == 0`, `mid-throat > 0` confirming real elastic engagement, `seated == 0` rigid clash) and check cantilever strain $\varepsilon_{\max} = \frac{1.5\,t\,\delta}{L^2} \le \varepsilon_{\text{allow}}$ (`<= 1.5–2.0%` across Z layers, `<= 3.5%` along XY perimeters).
- Export every print-oriented STL grounded flat at `Z = 0` via `kit.ground_z0()` and `kit.write_stl_clean(..., assert_single_shell=True)`.

### 3. Multi-Angle Visual Rendering & Inspection
Render orthographic + X-section PNGs and visually inspect **every** image via `read_file`:

```bash
.venv/bin/python .agents/skills/python-manifold-fdm/scripts/render_stl_views.py <project_name>
```

Verify flush `Z = 0` seating, `<= 45°` overhangs (`0` mid-air `90°` ledges), clean gear tooth profiles, and unobstructed internal bores in the `X-SECTION` tiles.

### 4. Multi-Plate `.3mf` Packaging, Assembly View & Slicer Audit
Build a `plates.json` manifest (including `4×4` row-major `"assemble_transform"` matrices verified via vertex bounding-box parity) and package into a native Bambu Studio `.3mf`:

```bash
python3 .agents/skills/openscad-fdm-modeling/scripts/build_bambu_multiplate_3mf.py \
  --manifest <project_name>/plates.json \
  --nozzle-diameter 0.4 --layer-height 0.20 \
  --filament "PLA Basic" --filament-color "#2E7D32" \
  --wall-loops 4 --infill-density 20% --infill-pattern gyroid \
  --brim-type outer_only --brim-width 5 \
  --output <project_name>/<project_name>.3mf

python3 .agents/skills/openscad-fdm-modeling/scripts/render_3mf_assembly_view.py \
  <project_name>/<project_name>.3mf <project_name>/previews/assembly_view.png

python3 .agents/skills/openscad-fdm-modeling/scripts/audit_fdm_project.py <project_name>
```

Inspect `previews/assembly_view.png` via `read_file` and resolve all critical issues or slicing warnings in `audit_fdm_project.py`.

---

## Gotchas & Hard-Won Lessons

- **CW `CrossSection` Silent Exclusion / `InvalidConstruction`**: `manifold3d.CrossSection` requires CCW outer polygons (positive signed area) and CW holes. Always wrap custom point lists with `kit.ccw_poly(pts)`.
- **Float32 Sliver Collapse at Boolean Seams**: `manifold3d` computes CSG in `float64`, but binary STL stores `float32`. Two distinct double-precision vertices `< 1e-6 mm` apart collapse into duplicate `float32` vertices and create `count=4` pseudo-non-manifold edges in downstream STL analyzers. Always export via `kit.write_stl_clean()`, which strips collapsed `float32` slivers while checking `m.decompose()`.
- **Rack-vs-Pinion Roll Sign & Phasing**: With `involute_gear_2d()`, tooth `0` sits at `0°` (`+X`) and for $Z_p = 12$ a tooth also points toward `-Y` (`-90°`). Placing `involute_rack_profile_2d(..., x_start=-(N + 0.5)*p)` puts a rack valley at `x = 0` facing `+Y` when translated to `y = -(R_p + x·m + backlash)`. Translating that `-Y` rack along `+X` rolls the pinion **CCW** (`+dtheta`); pass `rack_side="-Y"` to `verify_gear_mesh_sweep()`.
- **Coplanar Z-Seams & Mismatched Angular Segments**: When subtracting or unioning cylinders/cones of matching diameter (e.g., prong roots or shaft hubs), overlap positive bosses by `0.2–0.4 mm` into the parent body, overshoot cutters past bounding faces by `0.2 mm`, and match `circular_segments` across mating curved cuts to avoid jagged V-notches.
- **Keep Multi-Part `assemble_transform` Rotation Proper ($\det R = +1$)**: Never mirror via negative-determinant matrices in `plates.json`; bake `Manifold.mirror()` into the STL mesh itself before export.
