# Agent Guidelines: GenAI FDM Modeling (Bambu Lab X2D)

This repository provides modular `agentskills.io` workflows for designing, validating, texturing, and exporting parametric 3D-printable parts for **Bambu Lab X2D** (and other modern FDM printers) using **OpenSCAD + BOSL2** or **Python + `manifold3d`**.

> **Scope of this file**: `AGENTS.md` (symlinked as `GEMINI.md`) covers **first-time orientation, skill routing, environment setup, and repo-wide invariants**. Recurring modeling formulas, DFM deep dives, and per-part workflows live inside each skill's `SKILL.md` and `references/` — always load the relevant `SKILL.md` before modeling.

---

## Active Skills & Routing

| Skill | Load When... | Entry Point |
| :--- | :--- | :--- |
| **`openscad-fdm-modeling`** | Designing `.scad` models, using BOSL2 standard hardware (`screws.scad`, `threading.scad`, `gears.scad`), Customizer kits, or running shared `.3mf`/audit/manual scripts | [`.agents/skills/openscad-fdm-modeling/SKILL.md`](.agents/skills/openscad-fdm-modeling/SKILL.md) |
| **`python-manifold-fdm`** | Designing directly to STL in Python (`manifold3d` + `numpy`) without OpenSCAD, optimizing spin/inertia physics, or running multi-phase boolean clash sweeps | [`.agents/skills/python-manifold-fdm/SKILL.md`](.agents/skills/python-manifold-fdm/SKILL.md) |
| **`fdm-surface-texturing`** | Applying procedural or heightmap 3D surface displacement (wood, leather, knurling, stone) in-place to existing `.3mf` or `.stl` files | [`.agents/skills/fdm-surface-texturing/SKILL.md`](.agents/skills/fdm-surface-texturing/SKILL.md) |
| **`fdm-logo-signage`** | Converting 2D logos, emblems, or artwork (`PNG`/`JPG`/`WEBP`/`SVG`) into multi-part color-separated signs, inlays, and wall stencils | [`.agents/skills/fdm-logo-signage/SKILL.md`](.agents/skills/fdm-logo-signage/SKILL.md) |
| **`playforever-vehicle-design`** | Designing Playforever-inspired heirloom toy vehicles (cars, open-wheel racers, trucks, vans, aircraft, watercraft) in OpenSCAD + BOSL2 | [`.agents/skills/playforever-vehicle-design/SKILL.md`](.agents/skills/playforever-vehicle-design/SKILL.md) |

---

## How to Use It (Deeply)

### OpenSCAD vs. Python (`openscad-fdm-modeling` vs. `python-manifold-fdm`)

Choose the CAD backend based on **(1) the user's available environment**, **(2) explicit user preference**, and **(3) the geometry/physics requirements**:

| Dimension | Prefer `openscad-fdm-modeling` (OpenSCAD + BOSL2) | Prefer `python-manifold-fdm` (Python + `manifold3d`) |
| :--- | :--- | :--- |
| **Environment Availability** | OpenSCAD 2024+ Snapshot (`--backend=Manifold`) + BOSL2 (or OpenSCAD REST API) is installed | OpenSCAD/BOSL2 is missing, or running headless in a pure Python `.venv` (`manifold3d` + `numpy`) |
| **User Preference** | User wants `.scad` source or Thingiverse/MakerWorld Customizer sliders | User prefers Python scripts, fast programmatic iteration, or direct binary STL generation |
| **Geometry & Hardware** | Standard metric/imperial fasteners (`screws.scad`, `threading.scad`), 2D signage marquetry, anchor-based enclosures (`attach()`) | Custom involute gears/racks, multi-part kinematic mechanisms, sculpted boolean profiles via `numpy` arrays |
| **Iteration & Verification** | Multi-angle OpenSCAD renders + 3D `intersection()` checks via CLI or REST API | Sub-`0.2 s` rebuilds, in-memory 24-phase `(A ^ B).volume()` clash sweeps, and exact tetrahedral inertia/COM optimization (`k/R`, `Izz`, `e_xy`) before writing STLs |

*If neither tool is requested explicitly and both environments are installed, choose the best fit from the table above (or ask via `ask_question` during project scoping).*

---

### First-Time Agent Orientation & Cross-Skill Verification

1. **Dedicated Subfolders Only (Never Root)**:
   - Place every project's source files, `.stl`s, `.3mf`s, `DESIGN_NOTES.md`, and `previews/*.png` inside `<project_name>/`. Never leave loose modeling artifacts in the repository root.
   - If the target subfolder is unclear, confirm with `ask_question` before creating files.
2. **Interactive Scoping First (`ask_question`)**:
   - Before writing geometry, clarify missing specs: subfolder name, critical dimensions, fit clearances (`0.12` press / `0.25` slip / `0.40` loose), fasteners vs. snap-fits/clocked threads, nozzle size (`0.2`/`0.4`/`0.6`/`0.8 mm`), material, dual-nozzle needs, and assembly guide format (for multi-part prints: compact single-sheet PNG card vs. full LEGO-style PDF booklet, recommended by complexity).
3. **Unified Cross-Skill Verification Contract**:
   - Regardless of whether meshes originate from OpenSCAD or Python `manifold3d`, run the full verification loop before finalizing:
     1. **Visual Render & Inspection**: `render_previews.sh` (`.scad`) or `render_stl_views.py` (`.stl`) → inspect **every** PNG via `read_file` (check `Z = 0` seating, overhangs, bores in X-section, proportions).
     2. **Bambu `.3mf` Packaging & Assembly View**: `build_bambu_multiplate_3mf.py` (with `--manifest` and `4×4` `assemble_transform` for multi-part kits) → `render_3mf_assembly_view.py` → inspect via `read_file`.
     3. **Automated Slicer & Mesh Audit**: `python3 .agents/skills/openscad-fdm-modeling/scripts/audit_fdm_project.py <project_name>` → resolve all critical issues and slicing warnings.
     4. **Adversarial Review** *(for complex/hardware OpenSCAD and Python mechanical builds)*: Invoke `fdm-reviewer` ([`.agents/skills/openscad-fdm-modeling/references/subagent_dfm_reviewer.md`](.agents/skills/openscad-fdm-modeling/references/subagent_dfm_reviewer.md)).
4. **First-Run Environment Traps to Check Early**:
   - **Legacy OpenSCAD on `$PATH`**: On macOS, `openscad` on `$PATH` may be `2021.01` (which lacks `--backend=Manifold`), while modern snapshots live at `/Applications/OpenSCAD-Snapshot.app/Contents/MacOS/OpenSCAD`. Always verify `--version` first.
   - **Port `3000` Collision**: Never assume `localhost:3000` is the OpenSCAD REST API or run `kill -9` on port `3000`. Verify `curl -s -m 2 http://localhost:3000/api/health | grep -q '"status":"ok"'`; if occupied by another app, leave port `3000` untouched and use `PORT=3099 npm start` + `OPENSCAD_API_URL="http://localhost:3099/api"` (or fall back to Snapshot CLI).
   - **Python 3.9 `numpy` Pin**: On Python `3.9.x`, install `"numpy<2.1"` alongside `manifold3d` and `pillow` (`numpy>=2.1` requires Python 3.10+).

---

## Environment Setup / First-Time Setup

Run the setup block(s) matching the skills you plan to use:

### 1. Python `manifold3d` & Shared Tooling (`.venv`)

```bash
# Required for python-manifold-fdm and render_stl_views.py
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install manifold3d "numpy<2.1" pillow   # use unpinned numpy on Python 3.10+

# Verify imports
.venv/bin/python -c "import manifold3d, numpy, PIL; print('VENV OK', numpy.__version__, PIL.__version__)"
```

*(Repo-level packaging/audit scripts `build_bambu_multiplate_3mf.py`, `render_3mf_assembly_view.py`, `audit_fdm_project.py`, and `vectorize_artwork.py` also run on standard library Python 3.9+.)*

### 2. OpenSCAD Snapshot + BOSL2 (for `openscad-fdm-modeling` & `fdm-logo-signage`)

```bash
# Check native OpenSCAD version (2024+ snapshot required for --backend=Manifold)
/Applications/OpenSCAD-Snapshot.app/Contents/MacOS/OpenSCAD --version 2>/dev/null || openscad --version

# Verify BOSL2 installation (set OPENSCADPATH if not in default OpenSCAD library dir)
ls -la ~/Documents/OpenSCAD/libraries/BOSL2/std.scad
```

If using the optional `openscad-playground-api` REST daemon, check `http://localhost:3000/api/health` for `"status":"ok"` before starting it, and stop only the daemon PID you spawned when finished.

### 3. Optional Integrations

- **Bambu Studio** (`/Applications/BambuStudio.app` on macOS): Used automatically by `build_bambu_multiplate_3mf.py` to resolve official system filament presets and by `audit_fdm_project.py` for live multi-color `--slice` validation (plus `--export-png 0` plate checks).
- **Node.js 18–20+**: Required for `fdm-surface-texturing` scripts (`inspect_3mf_project.mjs`, `verify_3mf_preservation.mjs`).
- **Google Chrome / Chromium**: Optional headless `--print-to-pdf` / `--screenshot` backend for `build_lego_assembly_manual.py` (full PDF booklets & single-sheet PNG assembly cards).

---

## Core Workspace Defaults (Bambu Lab X2D)

- **Build Envelope**: `256 × 256 × 260 mm` (Main Left single-nozzle) · `235.5 × 256 × 256 mm` (Dual-nozzle mode; avoid local plate `X < 22 mm` when Aux compatibility is needed).
- **Extruder Roles**: **Main (Left)** = direct-drive for primary rigid body + **all TPU**; **Aux (Right)** = Bowden (`<= 200 mm/s`) for supports or secondary rigid body. Never assign soft TPU to Aux, and never mix nozzle diameters across extruders in Bambu Studio.
- **Universal FDM Rules**: Flat `Z = 0` bases on textured PEI (no glue/mouse ears); Arachne wall engine; quantize horizontal floors/roofs to `layer_height` multiples (`0.20 mm` default); teardrop bores for horizontal holes `> 4 mm`; `gyroid` / `crosshatch` / `cubic` infill (never `grid` or `triangles`); apply `shrinkage_comp` and `r >= 3 mm` bed corners for high-temp `ABS`/`ASA`/`PC`/`PA`.
- **Full Design Rules**: Consult each active `SKILL.md` for complete solid-mechanics strain formulas, 4-element clocked thread patterns, part-specific brim matrices, and `.3mf` assembly transforms.
