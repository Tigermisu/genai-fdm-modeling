---
name: openscad-fdm-modeling
description: Design, render, visually inspect, and export parametric 3D-printable parts and mechanical components in OpenSCAD using BOSL2 — optimized for the Bambu Lab X2D dual-nozzle enclosed CoreXY printer. Organizes projects into dedicated subfolders and uses interactive clarification before modeling. Use when designing 3D models, functional parts, enclosures, organizers, brackets, snap-fit/threaded assemblies, or mechanical components in OpenSCAD (.scad), or requesting printability optimization, DFM validation, multi-angle rendering, or STL/3MF export for FDM 3D printing.
compatibility: Requires OpenSCAD (Manifold backend recommended) and BOSL2 library
metadata:
  category: 3d-printing
  standard: agentskills.io
---

# OpenSCAD FDM Modeling — Bambu Lab X2D

Design robust, parametric, print-ready 3D models in OpenSCAD and validate them through automated multi-angle visual rendering, solid-mechanics audits, and mesh verification before exporting for Bambu Studio.

## Target Printer: Bambu Lab X2D

| Specification | Value |
| :--- | :--- |
| **Kinematics** | CoreXY enclosed (stationary bed) |
| **Max Speed / Accel** | 1 000 mm/s, 20 000 mm/s² (Main); 200 mm/s, 1 000 mm/s² (Aux) |
| **Build Volume (Main)** | 256 × 256 × 260 mm (single-nozzle / Main-only prints) |
| **Build Volume (Dual)** | 235.5 × 256 × 256 mm (dual-nozzle mode — wiper zone reduces X) |
| **Main Nozzle (Left)** | Direct-drive PMSM servo extruder, hardened steel, up to 300 °C |
| **Aux Nozzle (Right)** | Bowden extruder (rear motor), hardened steel, up to 300 °C |
| **Available Nozzles** | 0.2, 0.4 (default), 0.6, 0.8 mm *(both extruders must match in Bambu Studio)* |
| **Layer Height Range** | 0.04–0.28 mm (adaptive/variable layer height supported) |
| **Chamber / Bed** | Active 65 °C heated chamber; up to 120 °C textured PEI magnetic flex plate |
| **Filtration** | Internal activated-carbon VOC filter + chamber exhaust fan |
| **Slicer & AMS** | Bambu Studio (Arachne engine, pressure advance, input shaping) + AMS 2 Pro |

### Material Compatibility

| Category | Materials | Nozzle & Chamber Notes |
| :--- | :--- | :--- |
| **Low-Temp (ambient chamber)** | PLA / PLA+ / Silk / Matte, PETG, TPU, PVA | Stock 0.4 mm hardened steel; **disable chamber heater for PLA** |
| **Fiber-Reinforced (abrasive)** | PLA-CF, PETG-CF, PAHT-CF, PPA-CF | Hardened steel nozzle required (`0.4–0.6 mm` recommended) |
| **High-Temp Engineering** | ABS, ASA, PC, PA / Nylon | 65 °C chamber + 100–120 °C bed + `shrinkage_comp` (§12) |

---

## Project Organization & Interactive Requirements

### 1. Dedicated Project Subfolders
Every modeling task **must live in its own subfolder** (e.g., `<project_name>/`). Never create `.scad`, `.stl`, `.3mf`, or preview images in the repository root:

```text
<project_name>/
├── <model_name>.scad        # Parametric OpenSCAD source script
├── previews/                # Multi-angle inspection PNGs (iso, front, right, top, bottom, section)
├── <model_name>_<part>.3mf  # Upgraded print-ready Bambu Studio .3mf plates
└── README.md (optional)     # BOM, slicer presets, or assembly notes
```

### 2. Interactive Clarification via `ask_question`
Before writing OpenSCAD geometry, prompt the user with `ask_question` whenever requirements are missing or ambiguous:
- **Project subfolder name** (if none exists yet).
- **Mating dimensions, clearances & spatial/fastening vectors** (drive plane, orientation relative to ribs/wires).
- **Joint & fastener types**: `M3/M4/M5` heat-set inserts vs. captive nuts vs. **glue-free snap-fits** (serviceable vs. permanent toy-grade) vs. **clocked screw locks**.
- **Fit tolerances**: Press fit (`0.12 mm`), sliding fit (`0.25 mm`), or loose drop-in (`0.40 mm`).
- **Nozzle diameter (`0.2 / 0.4 / 0.6 / 0.8 mm`), material choice, chamber temp, and dual-nozzle assignment** (TPU **must** use Main/Left).
- **Assembly guide format** *(for any multi-part print requiring assembly)*: Ask whether the user wants a **compact single-sheet PNG assembly card** *(recommended for simple 2–4 part / 1–2 step builds)*, a **full multi-page LEGO-style PDF booklet** *(recommended for complex 5+ part / 3+ step builds)*, or to skip.

---

## Core Engineering & Code Architecture

### 1. Default to BOSL2
Use `include <BOSL2/std.scad>` (plus `screws.scad`, `gears.scad`, `threading.scad` as needed):
- Prefer anchor-based positioning (`attach()`, `position()`, `up()`, `down()`, `left()`, `right()`, `fwd()`, `back()`) over fragile coordinate chains.
- Use `cuboid(..., rounding=r, edges=...)` or `cyl(..., chamfer=c)` instead of `minkowski()`.
- **Smooth Curved Lofting**: For any smooth curved lofted surface (enclosures, ergonomic grips, shrouds, ducts, organic bodies, vehicles — horizontal or vertical loft axes), densify sparse stations with monotone cubic Hermite (PCHIP) interpolation (prevents overshoot past flat plateaus, mating collars, and `Z = 0` bases) and round transverse sections with `round_corners(..., method="smooth", joint=..., k=0.65, $fn=8)` (`joint = 0` on sharp seating edges).

### 2. Parametric & Customizer-Ready Header
Group dimensions, tolerances, thermal compensation, and `part_to_render` at the top of every `.scad` file:

```openscad
/* [Primary Dimensions] */
width  = 60;  // [10:1:256] — max 256 (Main) or 235.5 (Dual-nozzle)
depth  = 40;  // [10:1:256]
height = 25;  // [5:1:260]
wall_thickness = 2.4;

/* [Printer & Nozzle] */
nozzle_diam  = 0.40;  // [0.20, 0.40, 0.60, 0.80]
layer_height = 0.20;  // [0.08:0.02:0.28]

/* [Fit Tolerances & Thermal Compensation] */
clearance_tight = 0.12;
clearance_slip  = 0.25;
clearance_loose = 0.40;
shrinkage_comp  = 1.000; // PLA/PETG/CF: 1.000 | ABS/ASA: 1.004–1.006 | PC: 1.005–1.007 | PA: 1.005–1.008

/* [Render Settings] */
part_to_render = "all"; // [all, body, lid, cross_section, fitment_test, fitment_test_gauge, print_all]
$fa = 1;
$fs = 0.4;
eps = 0.01;
```

### 3. Prevent Z-Fighting, Non-Manifolds & Clobbered Parameters
- Never subtract coplanar faces — use BOSL2 `diff()` with `tag("remove")` or overshoot cuts by `eps = 0.01`; overlap positive `tag("keep")` bosses into parents by `eps` (`up(h - eps) cyl(..., l = boss_h + eps)`).
- **Preserve user-tuned measurements**: Always read the `.scad` parameter header before editing an existing project so hands-on calibration tweaks are never reverted.

---

## Design for FDM — Bambu Lab X2D

### 1. Orientation & Anisotropic Strength
- Orient primary tensile and bending loads parallel to the build plate (**XY perimeters**), never across weak Z-axis layer lines.
- Export printable parts already rotated so their bottom face sits flush at `Z = 0` (`anchor = BOTTOM`).
- Split multi-axis parts into interlocking sub-components (§10) rather than printing weak, support-heavy monoliths.

### 2. Line-Width & Layer-Height Quantization
- **Walls (Arachne)**: Bambu Studio's Arachne engine adapts perimeter widths dynamically — size walls for structural load (`1.2–2.4 mm`), not strict nozzle multiples.
- **Horizontal floors & roofs**: Quantize to exact multiples of `layer_height` (`0.8, 1.0, 1.2, 1.6 mm` at `0.20 mm` layers) so pocket depths and fit clearances don't shift when sliced.

### 3. Support-Free Overhang & Hole Tricks (Primary Default)
Support-free geometry maximizes speed, avoids surface witness marks, and preserves the full `256 mm` X-width:
- **45° Rule**: Replace `90°` mid-air ledges with `<= 45°` chamfers or ramps.
- **Edges**: Use vertical fillets (`rounding`) on XY corners; keep **flat `Z = 0` bottoms** by default (Bambu Studio's elephant foot compensation handles first-layer squish).
- **Horizontal bores (`> 4 mm`)**: Use BOSL2 `teardrop()` or a `<= 45°` gable roof; cap horizontal internal flex-relief kerfs with `<= 42°` gable roofs so bridge sag never fuses the slot shut.
- **Bottom-facing counterbores**: Use two-stage sequential `0.20 mm` sacrificial bridge slots (or a `0.20 mm` poke-through membrane) instead of mid-air circular rings.

### 4. Dual-Nozzle Support & Auxiliary Nozzle Strategy
Use the Auxiliary (Right) Bowden nozzle for breakaway/soluble supports (`PVA`, `HIPS`, or dedicated support filament) **only** when support-free geometry (§3) would compromise function:
- **Dual-nozzle X limit**: Engaging Aux reduces usable X from `256 mm` to **`235.5 mm`** (`width <= 235.5`, or orient `236–256 mm` parts along Y).
- **Nozzle Assignment**:
  - **Main (Left — Direct Drive, 1 000 mm/s)**: Primary rigid body **and ALL flexible `TPU 85A–95A`** (fed via external spool, bypassing AMS). **TPU on the Aux Bowden nozzle is strictly forbidden.**
  - **Auxiliary (Right — Bowden, <= 200 mm/s)**: Breakaway/soluble supports or secondary rigid body (including rigid body co-printed with Main-nozzle TPU).

### 5. Rigid + Flexible TPU Co-Printing
- Assign **TPU → Main (Left)** and **Rigid (PLA/PETG/ABS) → Aux (Right)**; export as separate bodies sharing a global origin so Bambu Studio aligns them automatically.
- Because TPU does not chemically fuse reliably to PLA/PETG/ABS, design **mechanical interlocks**: trapezoidal dovetails (`5°–10°`), T-slots, through-hole mushroom rivets, or `0.3–0.5 mm` re-entrant undercuts.

### 6. Bed Adhesion — Textured PEI Flex Plate
- No glue, tape, or mouse ears needed; allow full cool-down (`< 35 °C`) for effortless auto-release (especially critical for TPU and high-temp ABS/ASA/PC/PA at `100–120 °C` bed temp).

### 7. Fasteners, Snap-Fits & Clocked Screw-Together Enclosures

> [!IMPORTANT]
> Whenever designing **glue-free snap-fits, press-fit inlays/axles, clocked screw-together housings, or BOSL2 hardware threads**, read [`references/snap_fits_and_clocked_threads.md`](references/snap_fits_and_clocked_threads.md) before writing geometry.

- **Metal Fasteners &BOSL2 Threads**:
  - Use clearance/tap holes, captive hex nuts (`flats + 0.15..0.20 mm`), or heat-set inserts for `M2–M5`. Avoid printed threads `< M8` vertical / `< M12` horizontal.
  - In BOSL2 `threaded_rod()`, `internal = true` expands diameters by **`4 * $slop`** (set `blunt_start2 = false, bevel2 = 0.8..1.0`), whereas `internal = false` adds **`0 * $slop`** (explicitly reduce male `d` by `0.20–0.30 mm` when mating into metal). Scope `$slop` locally per module.
  - Use **3 independent notched open-ended hex test nuts** (`fitment_test`, `no_brim`) rather than bulky multi-hole blocks, and verify hardware thread standards from user photos via scale-invariant $D / P$ photogrammetry.
- **True FDM Snap-Fits (Zero-Glue Retention + Strain Safety)**:
  - **Never rely on rigid "bead-in-groove" bumps** (`t > 2.5 mm`) or zero-interference clearance slots. Every snap joint requires a compliant cantilever/collet finger satisfying $\varepsilon_{\max} = \frac{1.5\,t\,\delta}{L^2} \le \varepsilon_{\text{allow}}$:
    - **Across Z layers (`PLA Silk+` / `PLA Matte`)**: $\varepsilon_Z \le 1.5\%\text{–}2.0\%$ (hollow vertical stems to `t = 1.0–1.5 mm`, put barb near free tip so $L/t \ge 4.0$).
    - **Along XY perimeters**: $\varepsilon_{XY} \le 3.0\%\text{–}3.5\%$ for PLA (`<= 4.5%` PETG) — **always prefer XY-plane flex beams** (bed-flat vertical-kerf split pins, `±X`/`±Y` horizontal barbs, rim flex windows).
  - Pair snap hooks (`0.06–0.12 mm` axial landing clearance) with **`3–6` narrow `0.15–0.22 mm` crush ribs** on non-flexing guide walls to eliminate rattle.
  - **Mandatory 3-Pose Boolean Check**: Verify `vol == 0` at pre-entry, **`vol > 0` at mid-throat peak deflection** (proving real snap interference exists!), and `0` rigid clash at seated lock.
- **Clocked Screw-Together Enclosures (`0.0°` Upright Stop + High Holding Torque)**:
  - Never rely on an axial cone/shoulder alone ($\Delta\theta = 360^\circ \cdot \Delta Z / P$ turns `0.40 mm` of Z tolerance into `36°` of crookedness on a `4 mm` pitch!) or a single beveled radial lug (which pushes thin shells sideways across `$slop`).
  - Use the **4-Element Separation-of-Functions Pattern** ([`references/snap_fits_and_clocked_threads.md`](references/snap_fits_and_clocked_threads.md)): **(1)** `360°` concentric pilot bearing (`0.12–0.15 mm` radial gap), **(2)** solid-backed `90°` square-faced radial hard-stop dog (`>= 1.2 mm` overlap, `h <= pitch - 1.5 mm`), **(3)** internal slotted conical preload crown strictly **`OD < d_minor_female`** (`0.000 mm³` drag on earlier turns, compressing `0.25–0.35 mm` into a `45°` seat over the final `15°–25°`), and **(4)** slotted cantilever click-detent (`>= 1.50 mm` outer pocket wall) at `0.0°`.

### 8–11. Structural Load Paths, Tool Access, Partitioning & Calibration Coupons
- **Load paths & buckling (§8)**: Place tensile fasteners at maximum moment leverage and shear locators at the compression heel; never cut holes/notches through the midpoint of slender compression struts ($P_{\text{cr}} \propto I/L^2$).
- **Fastener seating & coaxial tool corridors (§9)**: Terminate counterbores/countersinks on flat perpendicular faces with straight-line driver clearance (`>= head_d + 1.0 mm` for Allen/screwdriver; `>= 11–12 mm` for 1/4" hex bit holders).
- **Modular support-free partitioning (§10)**: Split orthogonal multi-axis features into flat-printing interlocking parts (`Z = 0`) and provide a `print_all` single-bed layout (`<= 256 × 256 mm` Main, `<= 235.5 × 256 mm` Dual).
- **Two-tier fitment calibration (§11)**: Pair a compact 3D `fitment_test` coupon (~10 min) with a `1.0–1.2 mm`-thick full-span `fitment_test_gauge` strip (~3 min, `< 3 g` — thick enough not to tear on textured PEI).

### 12–14. High-Temp Warpage, Material Rules & CoreXY Airflow
- **High-temp geometry (`ABS`, `ASA`, `PC`, `PA`, `PAHT-CF`, `PPA-CF`)**: Multiply critical datums by `shrinkage_comp`; round bed-footprint corners **`r >= 3 mm`**; maintain uniform `2.0–3.0 mm` ribbed walls (tapering thickness changes over `>= 3x Δt`); activate the 65 °C chamber + carbon/HEPA exhaust filtration; pair `ABS/ASA/PC` with `HIPS` or `PVA` on Aux when soluble/breakaway support is needed.
- **CoreXY & Dual `±X` Cooling Intakes**: Stationary bed eliminates bedslinger Y-whipping on tall parts; face steep overhangs toward **`±X`** and align long bridges along **X** for direct dual-intake cross-flow; place single-nozzle parts up to `~340 mm` at `45°` diagonally across `256 × 256 mm`.

---

## Execution Engine: REST API Service vs. Local CLI

### 1. OpenSCAD REST API Service (`openscad-playground-api/`, Recommended)
Runs headless **OpenSCAD 2025.03 WASM (`--backend=manifold`)** (`< 0.3 s` evaluations, structured `/api/check` JSON, 1-shot `/api/preview/multi`, and in-memory BOSL2).

#### Port-Safe Daemon Lifecycle
Always verify **what** is listening on port `3000` before starting or stopping any process — never kill an unrelated user server (e.g., Vite/Next.js) occupying port `3000`:

```bash
# 1. Verify OpenSCAD JSON health (NOT just HTTP 200)
if curl -s -m 2 http://localhost:3000/api/health | grep -q '"status":"ok"'; then
  export OPENSCAD_API_URL="http://localhost:3000/api"
elif lsof -ti:3000 >/dev/null 2>&1; then
  # Port 3000 belongs to another user app — leave it untouched and pick a free port!
  cd openscad-playground-api && PORT=3099 npm start   # run with IsDaemon=true
  export OPENSCAD_API_URL="http://localhost:3099/api"
else
  cd openscad-playground-api && npm start             # run with IsDaemon=true
  export OPENSCAD_API_URL="http://localhost:3000/api"
fi

# Clean-up when finished: stop ONLY the background daemon task/PID you started (via manage_task kill),
# or verify `curl -s http://localhost:<port>/api/health | grep -q '"status":"ok"'` before killing that port.
```

### 2. Native OpenSCAD `2025+` CLI (`--backend=Manifold`)
Prefer native OpenSCAD `2025+` CLI (`--backend=Manifold`, auto-detected by `render_previews.sh` and `audit_fdm_project.py`) over the WASM service when:
1. Evaluating high-poly spline lofts, complex `hull()` chains, or meshes exceeding WASM's 4 GB 32-bit memory ceiling.
2. Running inside a sandbox where loopback TCP is blocked, or for quick 1-off syntax checks.
3. Importing local disk assets (`import("scan.stl")`, `surface("map.png")`) without `extraFiles`.

---

## Closed-Loop Workflow: Setup, Render, Audit & Export

### Step 0–1: Interactive Setup & Modular `.scad` Code
1. Clarify specs via `ask_question` and `mkdir -p <project_name>/previews`.
2. Structure `<project_name>/<model_name>.scad` with clean modules per part plus `part_to_render` modes (`"all"`, per-part print-oriented modes sitting flat on `Z = 0`, `"cross_section"` using `back_half(s = ceil(total_h * 2.2))`, and `"fitment_test"`).

### Step 2: Syntax, Manifold & Multi-Part Interference Checks
- **Syntax/Check**: Query `POST $OPENSCAD_API_URL/check` (`"valid": true`, zero errors/warnings) or run `openscad --backend=Manifold -o check.echo <file>.scad`.
- **Multi-Part Boolean Audits**:
  - Run pairwise 3D `intersection()` across all mating parts (`0` rigid overlap).
  - For **snap-fits**, run the **3-pose sweep** (`0` pre-entry, **`vol > 0` mid-throat**, `0` seated rigid clash) and verify $\varepsilon_{\max} = \frac{1.5\,t\,\delta}{L^2} \le \varepsilon_{\text{allow}}$.
  - For **clocked screw joints**, run the **rotational sweep** (`-360°, -180°, -90°` = `0 mm³`; `0.0°` = `0` rigid clash + positive preload crown compression; `+2°..+5°` = hard-stop dog engagement).

### Step 3–4: Multi-Angle Visual Rendering & Inspection
Render all orthographic views (`iso`, `front`, `right`, `top`, `bottom`, `section`, plus `fitment_test` / `print_all` if defined):

```bash
OPENSCAD_API_URL="${OPENSCAD_API_URL:-http://localhost:3000/api}" \
  .agents/skills/openscad-fdm-modeling/scripts/render_previews.sh <project_name>/<model_name>.scad <project_name>/previews
```

Visually inspect every PNG with `read_file` to confirm: **(1)** flush `Z = 0` seating, **(2)** clean boolean pierce/blind-slot skin margins (no flex slots poking through curved cosmetic walls, full `> 215°` jaw wrap on C-cradles), **(3)** visible clearance gaps & engagement in `preview_section.png`, **(4)** `<= 45°` overhangs (`0` unsupported `90°` ledges), and **(5)** `<= 235.5 mm` X-span on dual-nozzle parts.

### Step 5: Print-Ready `.3mf` Export, Slicer Presets, Assembly View & Optional Manual
Export each printable component via `POST $OPENSCAD_API_URL/render` (`"format": "3mf"` or `"stl"`) or `openscad --backend=Manifold`, then **upgrade every `.3mf` per part** (raw OpenSCAD `.3mf` files lack `Metadata/project_settings.config` and trigger Bambu Studio `02.08.02+`'s `"invalid config"` popup):

```bash
python3 .agents/skills/openscad-fdm-modeling/scripts/build_bambu_multiplate_3mf.py \
  --nozzle-diameter 0.4 --filament "PLA Silk+" --filament-color "#E8AFC0" \
  --wall-loops 4 --infill-density 15% --infill-pattern gyroid \
  --brim-type outer_only --brim-width 5 \
  --variable-layer-height --adaptive-quality 0.0 --adaptive-smooth-radius 1 \
  --upgrade-in-place <project_name>/<part>.3mf
```

#### Part-Specific Slicer Decision Matrix

| Part Archetype | Recommended `--filament` | `--wall-loops` | `--infill-pattern` | `--brim-type` (`width`) | Layer Height Strategy |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **Hollow Adapter (Ext. Thread @ `Z=0`)** | `"PETG Basic"` / `"ASA"` / `"PAHT-CF"` | `6` | `gyroid` (`25%`) | `inner_only` (`5 mm`) | `--variable-layer-height --adaptive-quality 0.0 --adaptive-smooth-radius 1` |
| **Cap / Nut / Ring (Int. Thread @ `Z=0`)** | `"PETG Basic"` / `"PLA Silk"` | `4`–`6` | `gyroid` (`20–25%`) | `no_brim` (`0`) or `outer_only` (`4–5 mm`) | `--variable-layer-height` (`r=1`) or fine `0.12–0.16 mm` |
| **3-Nut `fitment_test` Coupon** | Match main body | `6` | `gyroid` (`25%`) | `no_brim` (`0`) | Match main body |
| **Flat Sealing Gasket / Tire** | `"TPU 95A"` (**Main Left ONLY**) | `4` | `gyroid` (`25–100%`, `infill_combination=0`) | `no_brim` (`0`) | Uniform `--layer-height 0.20` |
| **Curved-Z Solid / Multi-Plate Rigid PLA/PETG** | Match functional/aesthetic spec | `3`–`4` | `crosshatch` (`15–20%`, `infill_combination=1` on `0.2–0.4 mm` nozzles) | `outer_only` (`5 mm` if any object `Z/min_XY > 1.2`) | `--variable-layer-height` (`quality=0.0, r=1`) for any curved/shallow-sloped Z surfaces |

- **Proactive Slicer Rules**: Never use `grid` or `triangles` infill (self-crossing nozzle collisions). Pair `crosshatch` + `--infill-combination 1` with Variable Layer Height on rigid PLA/PETG (`0.2–0.4 mm` nozzles), but keep `infill_combination = "0"` on `TPU`, high-warp engineering polymers (`PA/PC/ABS/ASA`), thick `0.6–0.8 mm` layers, and pressurized isotropic parts (`gyroid`). For multi-color plates with monochrome Z-spans, pass `--no-sparse-layers auto` (enables `wipe_tower_no_sparse_layers = "1"` globally only when every multi-color plate safely clears the rear Prime Tower, otherwise falls back to `"0"` — see [`references/bambu_multiplate_3mf.md`](references/bambu_multiplate_3mf.md)). Keep `default_filament_profile` on the machine default (`"Bambu PLA Basic @BBL X2D <nozzle> nozzle"`) while setting project filaments via `--filament` / `--filament-color` (zero `"Customized Preset"` popup). On multi-plate master `.3mf` files containing any tall slender object (`Z / min_XY > 1.2`), set global `--brim-type outer_only --brim-width 5` rather than `auto_brim`.
- **Multi-Plate Projects, Native 3D Assembly View & LEGO PDF Manuals**:
  - For multi-part kits (`>= 2` parts), export each physical piece as an **unshifted raw OpenSCAD `.stl`** (one connected component per `<object>`, `det(R) = +1`), build the multi-plate `.3mf` via `--manifest` with `"assemble_transform"` (`4×4` row-major CAD pose), and verify with `render_3mf_assembly_view.py` -> `preview_bambu_assembly_view.png` (see [`references/bambu_multiplate_3mf.md`](references/bambu_multiplate_3mf.md)).
  - **Visual Assembly Guides (All Multi-Part Prints)**: For any multi-part FDM print requiring assembly (matching the user's chosen format from scoping), inspect [`assets/assembly_manual_style_reference.png`](assets/assembly_manual_style_reference.png) and generate either `<project>_assembly_guide.png` (compact single-sheet PNG card) or `<project>_assembly_manual.pdf` (full multi-page PDF booklet) via `scripts/build_lego_assembly_manual.py`, then inspect every page/panel with `read_file` (see [`references/lego_assembly_manual.md`](references/lego_assembly_manual.md)).
- **Programmatic Surface Texturing (`stlTexturizer`)**: Protect functional mating faces/threads/`Z=0` via `faceWeights = 1.0` and lock `sharpEdgeCos = Math.cos(1°)` (see [`references/programmatic_stl_texturing.md`](references/programmatic_stl_texturing.md)).

### Step 6: Automated Audit & Adversarial Subagent Review (`fdm-reviewer`)
1. Run `python3 .agents/skills/openscad-fdm-modeling/scripts/audit_fdm_project.py <project_name>` and resolve **all** critical issues, stale previews/exports, and overhang/slicer warnings.
2. Define and invoke the adversarial `fdm-reviewer` subagent per [`references/subagent_dfm_reviewer.md`](references/subagent_dfm_reviewer.md) to independently audit hardware standards, 3-pose snap strain & interference, rotational screw sweeps, full-height overhangs, `.3mf` slicer settings, and all rendered PNG/PDF previews until **`✅ LGTM`**.

---

## Gotchas

- **Dummy Snap-Fits, Brittle Z-Layer Hooks & Unloaded `0°` Screw Joints**: Checking `0` collision only at the assembled pose passes loose zero-interference slots and unloaded screw rings! Always enforce mid-throat `vol > 0` + $\varepsilon_Z \le 1.5\text{–}2.0\%$ on Silk/Matte PLA snaps, and use the 4-element clocked screw architecture (`360°` pilot + square radial dog + `OD < d_minor_female` preload crown + click-detent) in [`references/snap_fits_and_clocked_threads.md`](references/snap_fits_and_clocked_threads.md).
- **Annular Cone `difference()` Knife-Edge Non-Manifolds (`d2 == d_outer`)**: Subtracting `cyl(d1=D_in, d2=D_out)` from `cyl(d=D_out)` creates `4–12` non-manifold edges along the zero-thickness pinch circle. Model chamfered annular grooves as a single convex 2D `polygon(...)` inside `rotate_extrude()`.
- **Wide Mouth-Chamfer `hull()` Erasing Snap Throats**: Wrapping a wide entrance chamfer `cuboid` and a narrow snap throat `cuboid` inside one `hull()` slices away the snap throat walls; model the narrow throat separately from the shallow mouth bevel.
- **BOSL2 `cuboid()` & `round_corners()` Assertions**: `cuboid()` asserts when any dimension `< 2 * rounding` (set thin crush-rib thickness `>= 2 * rounding + 0.15 mm` and bury the base inside the parent wall). In `round_corners(..., method="smooth")`, pass `joint` or `cut` — never `radius` (which is restricted to `method="circle"`).
- **REST API `/api/render` Returning ASCII STL (`solid OpenSCAD_Model`)**: Even with `"binary": true`, `/api/render` with `"format": "stl"` may return ASCII STL text. Any custom Python STL parser must check `raw[:6] == b"solid "` alongside 84-byte binary STL parsing.
- **Killing Unrelated User Apps on Port `3000`**: Never run `lsof -ti:3000 | xargs kill -9` without confirming `localhost:3000/api/health` is OpenSCAD (`"status":"ok"`). Use `PORT=<free_port>` + `OPENSCAD_API_URL` if port `3000` is occupied.
- **Bambu Studio `.3mf` Config, Filament Preset, Bed-Key & Multi-Plate Grid Bugs**:
  - Bare OpenSCAD `.3mf` files trigger `"invalid config"` on dual-nozzle X2D (`extruder_type` array mismatch); always upgrade via `build_bambu_multiplate_3mf.py`.
  - Keep `default_filament_profile` on `"Bambu PLA Basic @BBL X2D <nozzle> nozzle"`; on `0.6 mm` X2D, non-PLA system presets omit the `0.6 nozzle` suffix (`"Bambu PETG Basic @BBL X2D"`).
  - Multi-plate world grids use `ceil(sqrt(N))` columns × `307.2 mm` pitch (`curr_bed_type = "Textured PEI Plate"` vs. `plate_N.json` `"bed_type": "textured_plate"`), unique `<object id="N">`, XML-escaped `&amp;`, and unshifted `.stl` inputs for `assemble_transform` (see [`references/bambu_multiplate_3mf.md`](references/bambu_multiplate_3mf.md)).
- **BOSL2 Hex-to-Cylinder Transitions & `back_half()` Sizing**: In BOSL2 `cyl()`, `rounding` rounds end caps, not vertical `$fn=6` corners — use `offset_sweep(regular_ngon(n=6, id=hex_flats, rounding=r), ...)` intersected with a `45°` lathe-chamfered bounding cylinder. Size `back_half(s = ceil(total_height * 2.2))` so `cross_section` neither clips `+Z` nor zooms way out.
- **Variable Scoping & `$fa`/`$fs`**: Never place `var = ...;` inside OpenSCAD geometry child blocks (declare at top of module); prefer `$fa = 1; $fs = 0.4;` over high global `$fn`.
