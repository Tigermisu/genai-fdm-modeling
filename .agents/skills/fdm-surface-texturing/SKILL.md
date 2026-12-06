---
name: fdm-surface-texturing
description: >-
  Apply procedural or heightmap 3D surface textures (wood grain, leather, knurling, stone, fabric, or custom relief) in-place to Bambu Studio .3mf projects and .stl meshes using stlTexturizer, OpenSCAD Manifold, and Bambu Studio CLI — while preserving flat Z=0 bed seating, untouched slicer settings, negative volume cutouts, multi-color painted MMU parts, and press-fit mating clearances. Use whenever the user asks to add wood grain, surface texture, displacement relief, or embossing to existing .3mf or .stl 3D-printable models.
compatibility: Requires Node.js 20+, workspace stlTexturizer dependencies, OpenSCAD REST API (Manifold) or CLI, and Bambu Studio CLI (optional slice verification)
metadata:
  category: 3d-printing
  standard: agentskills.io
---

# FDM 3D Surface Texturing (`.3mf` & `.stl`) — Bambu Lab X2D

Apply watertight, print-tuned 3D surface displacement to existing multi-plate Bambu Studio `.3mf` archives or `.stl` models without disturbing slicer profiles, flat `Z = 0` build-plate contact, negative modifiers, multi-color painted MMU sub-parts, or mating tolerances.

## Bundled Scripts & Reusable Modules

- **[`scripts/inspect_3mf_project.mjs`](./scripts/inspect_3mf_project.mjs)**: Structural `.3mf` inspector — parses 2-level `<build><item> × <component>` world transforms, slicer settings, plate assignments, `normal_part` / `negative_part` / `modifier_part` subtypes, `paint_color` MMU counts, overlapping `normal_part` union candidates, and ready-to-paste `boxSDF` cutout mask bounds.
- **[`scripts/verify_3mf_preservation.mjs`](./scripts/verify_3mf_preservation.mjs)**: Post-texturing gatekeeper — verifies byte-for-byte preservation of all slicer configs, `<build>`, `<plate>`, negative modifiers, and painted sub-parts, checks for dangling `<component>` IDs, and runs an exact `O(E log E)` half-edge 2-manifold + world `Z = 0.00000` bed-seating check.
- **[`examples/texture_3mf_template.mjs`](./examples/texture_3mf_template.mjs)**: Reusable ES module & template exporting battle-tested primitives (`manifoldUnionToGeometry`, `textureWorldGeometry`, `verifyIndexedManifold`, `buildHybridWoodHeightmap`, `patchBambu3mfObject`, `boxSDF`, `smoothstep`) so a new project script only needs ~60–100 lines of task definitions.
- **[`references/gotchas_and_architecture.md`](./references/gotchas_and_architecture.md)**: Deep-dive engineering reference on `Float32` ULP precision traps, OpenSCAD `polyhedron()` CW winding, raw `binstl` `DataView` parsing, negative-cutout bridged-skin prevention, V8 heap scaling, and `model_settings.config` `<assemble_item>` volume indexing.

---

## 1. Interactive Scoping & Project Organization

1. **Dedicated Project Subfolder (Never Root)**:
   - Place all scripts, debug meshes (`meshes/`), multi-angle renders (`previews/`), and exported `.3mf`/`.stl` deliverables inside `<project_name>/`.
2. **Inspect the Input Archive First**:
   - Before prompting the user, run the structural inspector so your questions reference the exact objects, active nozzle/layer settings, negative cutouts, and painted parts in their file:
     ```bash
     node .agents/skills/fdm-surface-texturing/scripts/inspect_3mf_project.mjs "<input.3mf>"
     ```
3. **Clarify via `ask_question`**:
   - **Project subfolder & output `.3mf` filename**
   - **Texture character & relief depth** (tuned to the `.3mf`'s active nozzle & layer height — see §2)
   - **Special sub-part handling**: Embossed/painted MMU text (`paint_color`), plug-in stand tabs, dovetails, sliding rails, screw bosses, or internal card/coin chutes.

---

## 2. DFM Relief Sizing for FDM Printing (Bambu Lab X2D)

Calibrate peak-to-trough amplitude and asymmetric offset `[minOffset, maxOffset]` (`disp = (minOffset + amplitude * grey) * mask`) to the active nozzle diameter, layer height, thin-wall thickness, and embedded sub-parts:

| Nozzle Ø | Typical Layer Height | Subtle Texture (`wood`, `matte leather`) | Medium Texture (`coarse grain`, `stone`) | Recommended `refineLength` (Large Trays / Small Parts) |
| :---: | :---: | :---: | :---: | :---: |
| **0.2 mm** | `0.08–0.12 mm` | `0.10–0.14 mm` (`[-0.03, +0.10]`) | `0.16–0.22 mm` (`[-0.05, +0.15]`) | `0.55–0.75 mm` / `0.30–0.45 mm` |
| **0.4 mm** | `0.16–0.20 mm` | `0.16–0.20 mm` (`[-0.04, +0.14]`) | `0.25–0.35 mm` (`[-0.08, +0.22]`) | `0.85–1.10 mm` / `0.45–0.60 mm` |
| **0.6 mm** | `0.20–0.28 mm` | `0.20–0.25 mm` (`[-0.05, +0.17]`) | `0.30–0.45 mm` (`[-0.10, +0.30]`) | `1.05–1.35 mm` / `0.50–0.65 mm` |
| **0.8 mm** | `0.28–0.40 mm` | `0.28–0.35 mm` (`[-0.08, +0.24]`) | `0.45–0.60 mm` (`[-0.12, +0.42]`) | `1.30–1.60 mm` / `0.70–0.90 mm` |

### Why Asymmetric Offset (`minOffset ≈ -0.04 .. -0.06 mm`) Matters
1. **Thin Divider Wall Protection**: Board game inserts and organizers often have `1.50 mm` internal dividers. With `minOffset = -0.05 mm` per side, minimum wall thickness stays `≥ 1.40 mm` (`> 2 × 0.62 mm = 1.24 mm` perimeters on a `0.6 mm` nozzle), preventing wall pinch-through.
2. **Zero Air Gaps Under Embedded Multi-Color Text**: Painted MMU text (`text.obj`) is typically embedded only `0.05–0.08 mm` into the host body. Bounding `minOffset = -0.05 mm` (for `0.065 mm` embed) guarantees the textured host top never dips below the base of the letters!
3. **Support-Free Vertical Walls**: Blending a smoothed macro heightmap (`wood.jpg` at `sigma = 2.2`) with fine longitudinal fibers (`woodgrain_03.jpg` at `sigma = 0.6`) at `≤ 0.25 mm` relief keeps micro-overhangs shallow and 100% support-free.

---

## 3. End-to-End `.3mf` In-Place Texturing Runbook

### Step 1: Inspect & Plan (`inspect_3mf_project.mjs`)
Run `inspect_3mf_project.mjs` on the source `.3mf` and note for each `<object id="P">`:
- **Overlapping `normal_part` fragments**: Whenever an object combines multiple overlapping `normal_part` components (e.g., `curve2.obj` scoops + `money box.obj` outer box, or walls + floor slab), **boolean-union them in World Space via OpenSCAD Manifold** and store the unified solid into the unrotated diagonal-transform component (`keepCompOid`).
- **Untouched sub-parts**: Never modify `subtype="negative_part"`, `subtype="modifier_part"`, or `paint_color`-annotated `normal_part` components (`unmodifiedCompOids`).
- **Required spatial masks**:
  1. **Flat `Z = 0` Bottom**: Always active (`faceWeights = 1.0` on `z ≤ 0.015 && nz < -0.9` + `smoothstep(0.03, 0.55, wz)`).
  2. **Negative Cutout Protection (`boxSDF`)**: Whenever a `negative_part` protrudes past a textured host face by `< 0.30 mm` (e.g., `22.038 mm` slot top vs. `22.014 mm` tray top = only `0.024 mm` headroom!), mask displacement around the negative volume's world bbox (`smoothstep(0.15, 0.90, boxSDF(...))`) so positive texture bumps never bridge across the slot opening!
  3. **Press-Fit Mating Tabs / Rails**: Exclude in `faceWeights` (`1.0`) AND ramp displacement to `0` via `smoothstep` across the shoulder plane.

### Step 2: Start OpenSCAD REST Daemon (When Unioning Multi-Part Solids)
```bash
curl -s http://localhost:3000/api/health
# If not running, start as a background daemon:
cd openscad-playground-api && npm start
```

### Step 3: Author & Run `<project_name>/apply_texture.mjs`
Import the reusable helpers directly from [`examples/texture_3mf_template.mjs`](./examples/texture_3mf_template.mjs) so all 7 numerical/topological safeguards are enforced automatically:
- **Outer-bounds-only snapping (`0.008 mm`)**: Aligns micro-drifted CAD shell planes (e.g., `Z = 0.0069 → 0.0000`) without collapsing `0.010 mm`-spaced curved scoop vertices.
- **OpenSCAD `polyhedron()` CW winding**: Automatically flips 3MF CCW triangles (`signedVolume6 > 0 ? [a, c, b] : [a, b, c]`) and parses raw `binstl` bytes via `DataView` (avoiding `parseModelBuffer()`'s micro-triangle deletion).
- **XY-centered subdivision**: Translates `(-cxOff, -cyOff, 0)` before `subdivide()` / crease-locked `regularizeMesh()` so `Float32Array` ULP stays `< 8e-6 mm` (`< 1e-5` weld cell) even at `X = 486 mm`, then restores exact `Float64` world coordinates.
- **Bounded `indexOf` XML patching**: Updates `<mesh>`, `<component>`, `<part>`, `<assemble_item>`, and `face_count` in `O(N)` time with CRLF preservation and zero catastrophic regex backtracking.

Run with an 8 GB V8 heap ceiling:
```bash
node --max-old-space-size=8192 <project_name>/apply_texture.mjs
```

### Step 4: Stop REST Daemon & Run Automated Verification
1. **Stop Port 3000 Daemon** (frees memory AND lets `render_previews.sh` use native `openscad --preview` for disk `import("meshes/*.stl")`):
   ```bash
   lsof -ti:3000 | xargs kill -9 2>/dev/null || true
   ```
2. **Verify Settings Preservation, Untouched Modifiers & Exact Manifoldness**:
   ```bash
   node .agents/skills/fdm-surface-texturing/scripts/verify_3mf_preservation.mjs "<source.3mf>" "<project_name>/<output.3mf>"
   ```
3. **Verify Load & Slicing in Bambu Studio CLI** (when installed):
   ```bash
   /Applications/BambuStudio.app/Contents/MacOS/BambuStudio --info "<project_name>/<output.3mf>"
   mkdir -p /tmp/bs_slice_check && /Applications/BambuStudio.app/Contents/MacOS/BambuStudio --slice 0 --outputdir /tmp/bs_slice_check "<project_name>/<output.3mf>" && rm -rf /tmp/bs_slice_check
   ```

### Step 5: Multi-Angle Visual Audit, Project Audit & Adversarial `fdm-reviewer`
1. Write `<project_name>/inspect_textured.scad` (using BOSL2 Customizer header, importing `meshes/*_world.stl`, subtracting unmodified `negative_part` STLs via `difference()`, coloring painted MMU STLs, and providing `"all"` + `"cross_section"` modes).
2. Render and **visually inspect every PNG** (`preview_iso.png`, `preview_front.png`, `preview_right.png`, `preview_top.png`, `preview_bottom.png`, `preview_section.png`, plus closeups of text/cutouts) via `read_file`:
   ```bash
   bash .agents/skills/openscad-fdm-modeling/scripts/render_previews.sh <project_name>/inspect_textured.scad <project_name>/previews
   ```
3. Run the automated project audit and invoke the adversarial `fdm-reviewer` subagent ([`../openscad-fdm-modeling/references/subagent_dfm_reviewer.md`](../openscad-fdm-modeling/references/subagent_dfm_reviewer.md)):
   ```bash
   python3 .agents/skills/openscad-fdm-modeling/scripts/audit_fdm_project.py <project_name>
   ```
   - **Important**: If the user requested *"Do not modify any other settings in the 3mf file"*, explicitly inform `fdm-reviewer` that `Metadata/project_settings.config` must remain byte-for-byte untouched, and share Bambu Lab X2D print optimizations (`Arachne` wall generator, keeping `Topmost` ironing on raised text only, `Crosshatch`/`Gyroid` infill, `235.5 mm` dual-nozzle X envelope) as **optional prose notes** in your final response.
