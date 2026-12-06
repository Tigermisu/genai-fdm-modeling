# Project Guidelines: 3D Modeling & FDM 3D Printing — Bambu Lab X2D

This project designs, validates, and exports parametric 3D-printable parts and mechanical components for FDM 3D printing on a **Bambu Lab X2D** dual-nozzle enclosed CoreXY printer using **OpenSCAD + BOSL2** or **Python + `manifold3d`**.

## Active Skills

- **`openscad-fdm-modeling`** ([`.agents/skills/openscad-fdm-modeling/SKILL.md`](.agents/skills/openscad-fdm-modeling/SKILL.md)):
  Provides end-to-end guidance for OpenSCAD parametric design with BOSL2, Design for Additive Manufacturing (DFM) rules tuned for the Bambu Lab X2D (CoreXY, dual-nozzle, 65 °C heated chamber), interactive project scoping, automated multi-angle visual inspection rendering, and manifold mesh export.
- **`python-manifold-fdm`** ([`.agents/skills/python-manifold-fdm/SKILL.md`](.agents/skills/python-manifold-fdm/SKILL.md)):
  Provides end-to-end direct-to-STL parametric CAD in Python (`manifold3d` + `numpy`) without OpenSCAD — including involute gear/rack generators, BOSL2-style DFM primitives, float32-sliver-free STL export, multi-phase boolean interference sweeps, polyhedral inertia/COM optimization, and vectorized multi-angle STL preview rendering (`render_stl_views.py`).
- **`fdm-surface-texturing`** ([`.agents/skills/fdm-surface-texturing/SKILL.md`](.agents/skills/fdm-surface-texturing/SKILL.md)):
  Provides the end-to-end pipeline, reusable `.3mf` inspection/verification scripts, and numerical/manifold safeguards for applying 3D surface textures (wood grain, leather, knurling, stone, custom heightmaps) in-place to Bambu Studio `.3mf` projects and `.stl` meshes while preserving flat `Z = 0` bottoms, untouched slicer settings, negative modifiers, MMU painted sub-parts, and mating clearances.
- **`fdm-logo-signage`** ([`.agents/skills/fdm-logo-signage/SKILL.md`](.agents/skills/fdm-logo-signage/SKILL.md)):
  Provides the end-to-end pipeline, zero-dependency multi-color spectral unmixing vectorizer (`vectorize_artwork.py`), boolean marquetry CSG patterns, oversized dovetail splitting, removable spirit-level wall alignment stencils, and multi-plate layout verification (`verify_signage_plates.py`) for converting 2D logos, badges, emblems, and multi-color artwork into 3D-printable signs on the Bambu Lab X2D.

### Agent Directives
1. **Always Follow the Active Skills**:
   - For OpenSCAD CAD modeling (`.scad` / BOSL2 hardware threads & screws / Customizer-ready models), FDM printability auditing, tolerance fitting, or exporting `.stl`/`.3mf` files, pre-load and strictly follow [`.agents/skills/openscad-fdm-modeling/SKILL.md`](.agents/skills/openscad-fdm-modeling/SKILL.md).
   - For direct-to-STL Python CAD (`manifold3d` + `numpy`), high-iteration kinematic assemblies, in-script inertia/physics optimization, or headless workflows without OpenSCAD, pre-load and strictly follow [`.agents/skills/python-manifold-fdm/SKILL.md`](.agents/skills/python-manifold-fdm/SKILL.md).
   - For applying 3D surface displacement/textures (wood grain, leather, knurling, stone, relief) to existing `.3mf` or `.stl` models, pre-load and strictly follow [`.agents/skills/fdm-surface-texturing/SKILL.md`](.agents/skills/fdm-surface-texturing/SKILL.md).
   - For converting 2D business logos, emblems, crests, wall lettering, or multi-color images into multi-part 3D-printable signage or marquetry inlays, pre-load and strictly follow [`.agents/skills/fdm-logo-signage/SKILL.md`](.agents/skills/fdm-logo-signage/SKILL.md) alongside `openscad-fdm-modeling`.
2. **Project Subfolder Organization (Never Root)**:
   - Organize all files (`.scad`, `.stl`, `.3mf`, and `previews/*.png`) into a dedicated project subfolder (e.g. `<project_name>/`). Never create or export loose modeling assets in the repository root.
   - If no project subfolder exists or the destination directory is unclear, use the interactive `ask_question` tool to confirm or choose the subfolder name with the user before creating files.
3. **Interactive Scoping with `ask_question`**:
   - Always prompt the user with `ask_question` before beginning the modeling process whenever requirements, critical dimensions, fit clearances, fastener specs (M3/M4/M5 inserts vs. captive nuts), nozzle selection (0.2 / 0.4 / 0.6 / 0.8 mm), material choice, dual-nozzle needs, or mounting styles are missing or ambiguous.
4. **Default to BOSL2**: Eliminate fragile coordinate math by using BOSL2 (`include <BOSL2/std.scad>`) and anchor-based positioning (`attach()`, `position()`, `up()`, `down()`, standard anchors).
5. **Parametric & Customizer-Ready**: Group dimensions, fit tolerances (`clearance_tight`, `clearance_slip`, `clearance_loose`), `shrinkage_comp`, nozzle/layer parameters, and `part_to_render` at the top of every `.scad` file.
6. **Design for FDM (Bambu X2D)**:
   - Bambu Studio uses the Arachne variable-line engine — strict perimeter-multiple wall sizing is not required; design wall thickness for required strength.
   - Quantize horizontal floors and roofs to discrete layer height multiples (e.g. 0.8, 1.2, 1.6mm for 0.2mm layers) to avoid slicer rounding, altered internal pocket depths, or awkward partial-layer infill.
   - Flat bottoms are the default — Bambu Studio's elephant foot compensation handles first-layer accuracy automatically. No bottom chamfers needed for normal parts.
   - Use teardrop bores for horizontal holes > 4mm.
   - The textured PEI flex plate provides reliable adhesion and effortless auto-release on cool-down — no glue, tape, or mouse ears needed.
   - **Full material range & proactive print recommendations**: Always proactively recommend the best filament (PLA, PETG, TPU, PLA-CF, PETG-CF, ABS, ASA, PC, PA/Nylon, PAHT-CF, PPA-CF), nozzle size (`0.2`, `0.4`, `0.6`, or `0.8 mm` — noting that Bambu Studio does not yet support mixed nozzle sizes across extruders), infill pattern (`gyroid`, `crosshatch`, `cubic`; never `grid`), wall loops (`6` for threaded/high-load parts), fine/variable layer height (max quality + `r=1` smoothing for threads), and part-specific brim strategy (`inner_only` for hollow external-thread-down parts vs. `no_brim`/`outer_only` for internal-thread-down parts or small gaskets).
   - **Dual-nozzle rules**: Main (Left) = direct-drive for model body + TPU; Auxiliary (Right) = Bowden for supports/secondary rigid material. Dual mode reduces X to 235.5 mm. Never assign soft TPU to the Aux nozzle.
   - **High-temp shrinkage**: Apply `shrinkage_comp` for ABS/ASA/PC/PA; round bottom corners ≥ 3 mm; use uniform 2.0–3.0 mm walls with ribs.
7. **Execution, Slicer Audit & Adversarial Subagent Review**:
   - **Prefer the REST API Service (`http://localhost:3000`)**: Use the local service for high-speed Manifold evaluation ($< 0.3\,\text{s}$), structured JSON diagnostics (`/api/check`), pre-loaded BOSL2, and 1-shot multi-angle inspection bundles (`/api/preview/multi`).
   - **Daemon Lifecycle**: Verify `curl -s -m 2 http://localhost:3000/api/health | grep -q '"status":"ok"'` before assuming port `3000` is OpenSCAD; if port `3000` is unused, start `cd openscad-playground-api && npm start` (as daemon), or if occupied by another user process, leave port `3000` untouched and launch on a free port (`PORT=3099 npm start`, setting `OPENSCAD_API_URL="http://localhost:3099/api"`). When finished, stop only the background daemon task/PID you spawned — never blindly `kill -9` port `3000`.
   - **When to Fall Back to Local CLI**: Use the native `openscad` CLI binary if the daemon is stopped for a quick 1-off check, for massive high-poly meshes (>4 GB WASM memory ceiling), or when importing external disk assets directly.
   - **Multi-Angle Visual Audit**: Render multi-angle views (iso, front, right, top, bottom, cross-section) using `.agents/skills/openscad-fdm-modeling/scripts/render_previews.sh <project_name>/<file>.scad <project_name>/previews` (which auto-detects the REST API and falls back to CLI), and visually inspect the PNGs before finalizing any part.
   - **Automated `.3mf` Audit & Adversarial Reviewer (`fdm-reviewer`)**: Run `python3 .agents/skills/openscad-fdm-modeling/scripts/audit_fdm_project.py <project_name>` and invoke the adversarial `fdm-reviewer` subagent ([`.agents/skills/openscad-fdm-modeling/references/subagent_dfm_reviewer.md`](.agents/skills/openscad-fdm-modeling/references/subagent_dfm_reviewer.md)) to verify hardware standards, photogrammetry, multi-angle renders, and part-specific `.3mf` slicing settings.
