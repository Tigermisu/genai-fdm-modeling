---
name: fdm-logo-signage
description: >-
  Convert 2D business logos, emblems, badges, crests, and multi-color raster/vector artwork (JPG, PNG, BMP, WEBP, SVG) into parametric, multi-part, color-separated 3D-printable signs and marquetry inlays in OpenSCAD + BOSL2 for the Bambu Lab X2D — including foreground-vs-background disambiguation, zero-dependency sub-pixel spectral unmixing, stepped layer-quantized relief, hidden dovetail splits for oversized (>235.5 mm) spans, removable spirit-level wall alignment stencils, and multi-plate color-grouped .3mf packaging. Use whenever the user asks to 3D print a logo, sign, wall lettering, badge, emblem, or multi-color 2D image.
compatibility: Python 3 stdlib (+ macOS sips or ImageMagick for compressed images), OpenSCAD REST API (Manifold) or CLI with BOSL2
metadata:
  category: 3d-printing
  standard: agentskills.io
---

# 2D-to-3D Multi-Part Logo & Signage Modeling — Bambu Lab X2D

Turn 2D logos, typography, and multi-color illustrations into precision-fitting, support-free, multi-part 3D signs with stepped architectural relief, zero-purge single-color build plates, and removable spirit-level wall mounting stencils.

> **Companion Skill**: Always use alongside [`openscad-fdm-modeling`](../openscad-fdm-modeling/SKILL.md), which provides the OpenSCAD REST API lifecycle, [`render_previews.sh`](../openscad-fdm-modeling/scripts/render_previews.sh), [`build_bambu_multiplate_3mf.py`](../openscad-fdm-modeling/scripts/build_bambu_multiplate_3mf.py), [`audit_fdm_project.py`](../openscad-fdm-modeling/scripts/audit_fdm_project.py), and the adversarial [`fdm-reviewer`](../openscad-fdm-modeling/references/subagent_dfm_reviewer.md).

## Bundled Scripts, Patterns & References

- **[`scripts/vectorize_artwork.py`](./scripts/vectorize_artwork.py)**: Zero-dependency Python 3 CLI (`--inspect` and `--extract`) performing $N$-color Non-Negative Least Squares (NNLS) spectral unmixing, sub-pixel Marching Squares, corner-preserving Taubin ($\lambda/\mu$) smoothing, outer/counter hole nesting, enclosed-pocket detection, OpenSCAD `PTS_*` emission, and a 2-panel verification PNG.
- **[`scripts/verify_signage_plates.py`](./scripts/verify_signage_plates.py)**: Pre/post-packaging gatekeeper for `plates_manifest.json` — verifies `0` non-manifold edges, `Volumes == 1` (`3` on `fitment_test`), `Z = 0.000` seating, `<= 235.5 x 256 mm` X2D envelope compliance, and `0` pairwise 2D AABB collisions across multi-item plates.
- **[`examples/signage_csg_patterns.scad`](./examples/signage_csg_patterns.scad)**: Reusable BOSL2 modules (`puzzle_tenon_2d`, `marquetry_pocket_inlay_2d`, `skeletal_wall_stencil_2d`, `signage_fitment_test_coupon`).
- **[`references/architecture_and_gotchas.md`](./references/architecture_and_gotchas.md)**: Deep dive on spectral unmixing math, triple-junction boolean marquetry, socket wall thickness math, calligraphy stroke survival, and stencil island prevention.

---

## End-to-End Workflow

### Step 1: Artwork Study & Foreground/Background Audit (`--inspect`)

Before asking questions or writing `.scad` code, visually inspect the uploaded image AND run `--inspect` at the target overall width (in `mm`, e.g., `600` for a `60 cm` sign):

```bash
python3 .agents/skills/fdm-logo-signage/scripts/vectorize_artwork.py \
  --inspect "<uploaded_image>" --target-width 600
```

Classify every region of the artwork:
1. **Foreground Ink Solids**: Primary brand shapes, outlines, icons, and individual letters/accents.
2. **Foreground White / Enclosed Inlays**: Enclosed background-colored pockets (`touches_border = False`) that represent physical object surfaces (e.g., white teeth enamel, eye whites, shield interiors, or optional mirror/dial inserts).
3. **True Background Voids (Excluded)**: Exterior canvas, unenclosed arches (e.g., under `M` or `A`), letter counters (`O, d, e, g, a`), and intentional exploded gaps between icon segments.
4. **Oversized Spans (`> 235.5 mm`)**: Identify any single shape exceeding `235.5 x 256 mm` (dual/multi-filament X2D envelope) so you can propose clean puzzle-joint splits.

### Step 2: Interactive Scoping (`ask_question`)

Present your foreground-vs-background breakdown briefly, then invoke `ask_question` to confirm:
- **Ambiguous elements**: Small taglines/subtitles (include as individual letters vs. omit) and open rings/bezels (hollow vs. solid inlay insert).
- **Oversized part splitting**: Hidden dovetail puzzle joints (`<= 230 x 250 mm` per piece so every plate prints natively on the X2D) vs. unsplit reference meshes.
- **Z-Height relief profile** (quantized to `0.20 mm` layer multiples — see table below).
- **Wall mounting & alignment**: Flat `Z = 0` backs (for 3M VHB tape / adhesive) + removable `1.2 mm` interlocking spirit-level wall alignment stencil vs. keyhole slots.
- **Project subfolder, material & nozzle**: Dedicated `<project_name>/` folder; **PLA Basic/Matte** (`0.4 mm` nozzle, chamber heater OFF) for indoor signs, or **ASA** (`0.4 mm` nozzle, `65 °C` chamber, `shrinkage_comp = 1.005`) for outdoor UV exposure.

| Signage Tier / Element | Indoor Standard (`0.20 mm` layers) | Lightweight Wall Sign (`0.20 mm` layers) | Notes |
| :--- | :---: | :---: | :--- |
| **Inlay Fill / Recessed Face** (White / Accent) | `8.0 mm` (`40` layers) | `4.0 mm` (`20` layers) | Recessed `2 mm` below surrounding bezel/outlines |
| **Fine Italic Tagline Letters** | `8.0 mm` (`40` layers) | `4.0 mm` (`20` layers) | Keeps slenderness `Z / min(X,Y) <= 1.1` on small accents (`´`, `.`) |
| **Main Outlines & Icon Segments** | `10.0 mm` (`50` layers) | `6.0 mm` (`30` layers) | Intermediate relief tier |
| **Primary Brand Letters** | `12.0 mm` (`60` layers) | `8.0 mm` (`40` layers) | Highest proud relief tier |
| **Wall Alignment Stencil Tiles** | `1.2 mm` (`6` layers) | `1.2 mm` (`6` layers) | `100%` solid infill; stiff enough to pop cleanly off PEI |

### Step 3: Sub-Pixel Vectorization & 2-Panel Visual Verification (`--extract`)

Extract smooth, corner-preserving polygons and render the 2-panel verification image:

```bash
python3 .agents/skills/fdm-logo-signage/scripts/vectorize_artwork.py \
  --extract "<uploaded_image>" \
  --target-width 600 \
  --colors "teal:#0B6D7D" "purple:#78529D" \
  --out-dir "<scratch_dir>" --prefix logo
```

- **Fine Calligraphy Tuning**: If a small serif/script tagline has thin `1.2–1.5 px` bridges, extract that ROI with a slightly lower threshold (`--iso 0.38 --sigma 0.35`) and apply a subtle `offset(r = +0.06)` (`tagline_bold_comp`) in OpenSCAD so hairlines stay `>= 0.90 mm` (`2–3` Arachne walls on a `0.4 mm` nozzle).
- **Mandatory Visual Gate**: Call `read_file` on `<scratch_dir>/logo_overlay_check.png` (which renders foreground white pockets in `#FFFFFF` against `#DDE1E6` gray) to verify 1:1 fidelity, un-mirrored orientation, intact cursive bridges, and open letter counters before writing `.scad` code.

### Step 4: Self-Contained BOSL2 OpenSCAD Modeling

Create `<project_name>/<project_name>.scad` (embedding the `PTS_*` arrays at the bottom of the single `.scad` file so REST API `/api/check` and `/api/preview/multi` work without external file mounts) using the CSG patterns in [`examples/signage_csg_patterns.scad`](./examples/signage_csg_patterns.scad):

1. **Boolean Marquetry Clearances (`clearance_slip = 0.18 mm`)**:
   - Never rely on raw adjacent traces to mate directly. Keep the proudest shape (`letter_M_2d()`) at `0` offset, extend mating outline tips `+1.4 mm` into it before subtracting `offset(r = clearance_slip) letter_M_2d()`, and expand enclosed inlays `+1.0 mm` into surrounding walls before subtracting `offset(r = clearance_slip)` of all bordering shapes.
2. **Dovetail Puzzle Splits (`clearance_tight = 0.12 mm`)**:
   - Split any part `> 235.5 mm` using `puzzle_tenon_2d()`. On narrow outline strokes, place the split across a wider V-junction/saddle boss (`>= 6 mm` wide) so female socket side-walls remain `>= 0.9–1.8 mm` thick.
3. **Slenderness Orientation**:
   - Rotate narrow standalone bars (e.g., lowercase `l`) by `zrot(45)` in their single-part print mode so `Z / min(X_span, Y_span) <= 1.2`.
4. **Skeletal Spirit-Level Wall Stencil (`clearance_loose = 0.25 mm`, `1.2 mm` thick)**:
   - Subtract **outer hole-free silhouettes only (`PTS_*_OUT`)** so letter counters never spawn loose islands (`Volumes == 1`).
   - Tie pockets to a continuous straight `9 mm` bottom **spirit-level datum rail**, clip upper-assembly anchor feet strictly below central letter valleys, and place tile split planes (`<= 230 mm` per tile) through inter-letter gaps.
5. **Fitment Test Coupon (`part_to_render = "fitment_test"`)**:
   - Include `signage_fitment_test_coupon()` (`69 x 28 x 4 mm`, ~8 min print) so the user can test both `clearance_tight` and `clearance_slip` on their exact filament spools before printing full plates.

### Step 5: Export, Single-Color-Per-Plate `.3mf` Packaging & Arachne Setup

1. Start the OpenSCAD REST API daemon (`openscad-playground-api`) if not running, export binary STLs (`format: "binstl", binary: true`) for all printable modes into `<project_name>/parts/`, and render all orthographic + `exploded` + `jig_assembled` + `cross_section` + `fitment_test` PNGs into `<project_name>/previews/`. Inspect every PNG via `read_file`.
2. Build standalone `.3mf` files in `<project_name>/parts/` AND a master multi-plate `<project_name>/<project_name>_all_plates.3mf` via [`build_bambu_multiplate_3mf.py`](../openscad-fdm-modeling/scripts/build_bambu_multiplate_3mf.py):
   - **Group strictly 1 filament color per plate** (`Main Left Direct-Drive` + AMS slot mapping) for **zero purge/wipe-tower waste** and full `1 000 mm/s` print speed.
   - Arrange multi-glyph tagline plates in **left-to-right reading order** on a grid (`>= 8–10 mm` gap) so identical letters (`o`, `a`, `g`, `l`, `t`, `n`) never get mixed up during installation.
   - Pre-set `"wall_generator": "arachne"`, `"sparse_infill_pattern": "gyroid"`, `"sparse_infill_density": "15%"` (`"100%"` per-object override on `1.2 mm` stencil tiles), `"brim_type": "no_brim"`, and `"enable_support": "0"`.

### Step 6: Layout Verification, Slicer Audit & Adversarial Review

1. Verify `0` plate collisions, `0` non-manifold edges, `Volumes == 1`, `Z = 0.000`, and `<= 235.5 x 256 mm` spans across the manifest:
   ```bash
   python3 .agents/skills/fdm-logo-signage/scripts/verify_signage_plates.py <project_name>/plates_manifest.json
   ```
2. Run [`audit_fdm_project.py`](../openscad-fdm-modeling/scripts/audit_fdm_project.py) on `<project_name>`, stop the port `3000` REST daemon when finished, and launch the adversarial `fdm-reviewer` subagent ([`subagent_dfm_reviewer.md`](../openscad-fdm-modeling/references/subagent_dfm_reviewer.md)) to cross-check artwork fidelity, clearances, and `.3mf` slicer settings before final handoff.
