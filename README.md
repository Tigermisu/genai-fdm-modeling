# GenAI FDM Modeling

Modular [Agent Skills](https://agentskills.io) and engineering scripts for designing, validating, texturing, documenting, and exporting 3D-printable parametric CAD models in **OpenSCAD + BOSL2** or **Python + `manifold3d`** — tuned for enclosed CoreXY / dual-nozzle FDM printers (with native Bambu Lab X2D / Bambu Studio `.3mf` automation).

---

## Human Info

### What This Is

This repository equips coding agents (Antigravity, Gemini CLI, Claude Code, Codex, etc.) with domain-specific FDM 3D printing workflows, solid-mechanics formulas, visual inspection renderers, and Bambu Studio `.3mf` packaging tools across five specialized skills:

1. **[`openscad-fdm-modeling`](.agents/skills/openscad-fdm-modeling/SKILL.md)** — Parametric OpenSCAD + BOSL2 CAD with anchor-based geometry, monotone PCHIP + $C^2$ smooth curved lofting, layer-height quantization, teardrop horizontal bores, strain-budgeted snap-fits, 4-element clocked screw-locks, intelligent multi-plate `.3mf` builds (with `--no-sparse-layers auto` prime-tower clearance & `2 × N × N` X2D flush matrices), LEGO-style PDF booklets & single-sheet PNG assembly cards, and automated overhang/live-slice auditing.
2. **[`python-manifold-fdm`](.agents/skills/python-manifold-fdm/SKILL.md)** — Direct-to-STL parametric CAD in Python (`manifold3d` + `numpy`) **without OpenSCAD**. Provides `< 0.25 s` builds, profile-shifted involute gear & rack generators, BOSL2-style DFM primitives, sliver-stripped closed float32 STL export, 24-phase boolean interference sweeps, snap-fit strain/3-pose checks, polyhedral inertia/COM optimization, and a `numpy`/PIL multi-angle STL renderer (`render_stl_views.py`).
3. **[`playforever-vehicle-design`](.agents/skills/playforever-vehicle-design/SKILL.md)** — Playforever-inspired heirloom toy vehicle design playbook (with 4-archetype visual style reference board, sculptural minimalism, horizontal/vertical/V-hull print orientations, monolithic cabin & undercarriage patterns, print-bed-relative multi-color livery, and ergonomic snap-fit assembly).
4. **[`fdm-surface-texturing`](.agents/skills/fdm-surface-texturing/SKILL.md)** — Applies watertight procedural or heightmap 3D surface displacement (wood grain, leather, knurling, stone, fabric) in-place to `.3mf` projects and `.stl` meshes while preserving flat `Z = 0` bases, slicer configs, negative modifiers, and MMU painted parts.
5. **[`fdm-logo-signage`](.agents/skills/fdm-logo-signage/SKILL.md)** — Converts 2D logos, emblems, and multi-color raster/vector artwork (`PNG`, `JPG`, `WEBP`, `SVG`) into color-separated 3D-printable signs, marquetry inlays, hidden dovetail splits, and removable wall-alignment stencils.

---

### How to Use It (as a Human)

#### 1. Install into Your 3D Workspace

```bash
# Option A: Install skills via the skills CLI
npx skills add Tigermisu/genai-fdm-modeling

# Option B: Clone directly and copy skills + agent instructions
git clone https://github.com/Tigermisu/genai-fdm-modeling.git
cp -R genai-fdm-modeling/.agents/skills/* <your-3d-workspace>/.agents/skills/
cp genai-fdm-modeling/AGENTS.md <your-3d-workspace>/AGENTS.md
```

#### 2. Prompt Your Agent

Describe the functional part, printer/nozzle/material constraints, or existing `.3mf`/image asset you want to work from:

- **Mechanical / Kinematic Assembly (Python `manifold3d`)**:
  > *"Design a 100% 3D-printed ripcord rack-and-pinion spinning top and launcher in PLA (`0.4 mm` nozzle, zero supports) using Python `manifold3d`. Maximize flywheel inertia ($k/R \ge 0.74$), verify zero gear mesh interference across 24 phases, and export STLs + a Bambu `.3mf`."*
- **Threaded / Hardware Enclosure (OpenSCAD + BOSL2)**:
  > *"Create a weather-resistant PETG project box for an ESP32 board with M3 heat-set inserts, teardrop cable ports, and a clocked quarter-turn lid. Render multi-angle previews and build a multi-plate `.3mf`."*
- **Surface Texturing (`.3mf` / `.stl`)**:
  > *"Add subtle wood-grain relief to the outer walls of `tray.3mf` while keeping the `Z = 0` bottom, screw pockets, and slicer settings untouched."*
- **Logo Signage (`PNG` / `SVG`)**:
  > *"Convert `company_logo.png` into a 400 mm multi-plate marquetry wall sign with dovetail splits and a mounting stencil."*

#### 3. Adapting Beyond the Bambu Lab X2D

Defaults target the **Bambu Lab X2D** (`256 × 256 × 260 mm` single-nozzle / `235.5 × 256 × 256 mm` dual-nozzle, textured PEI, `65 °C` heated chamber), but all DFM rules, snap-fit strain math, gear generators, and `.3mf` tooling adapt cleanly to any modern FDM printer (Bambu P1/X1/A1/H2D, Prusa Core One/MK4S, Voron, etc.) by adjusting build volume and profile names in [`AGENTS.md`](AGENTS.md) and each skill's `SKILL.md`.

---

### Output Examples

#### Reference Output: `python-manifold-fdm` Ripcord Spinning Top & Launcher

Built end-to-end in **0.20 s** without OpenSCAD via [`.agents/skills/python-manifold-fdm/examples/spinning_top_launcher.py`](.agents/skills/python-manifold-fdm/examples/spinning_top_launcher.py):

| Bambu `.3mf` 3D Assembly View | Multi-Angle & X-Section Inspection (`top.stl`) |
| :---: | :---: |
| ![Assembled Spinning Top and Launcher](docs/images/spinning_top_assembly.png) | ![Top Multi-Angle and Cross-Section Views](docs/images/spinning_top_multi_view.png) |

**Measured Engineering Output**:
- **5 closed 2-manifold STLs** (`21,354` exported triangles, `0` degenerate triangles, `0` non-manifold edges, all grounded at `min_z = 0.000 mm`)
- **24-phase gear mesh + 3-pose snap-fit + all 10 part-pair boolean checks**: `0.000000 mm³` static/mesh interference (`m = 1.60 mm`, `Z_p = 12` profile-shifted, `Z_rack = 25`), compliant `0.88%` Z-strain snap clips (`mid_throat = 13.82 mm³`, `seated = 0.0 mm³`)
- **Exact polyhedral spin physics (`top.stl`)**: `OD = 56.0 mm`, `31.84 g` PLA, `e_xy = 0.0000 mm`, `k / R = 0.7513`, `z_cg / H = 0.3791`, `0.0 mm²` `>55°` overhangs across all 5 parts (`0` critical issues & `0` warnings in `audit_fdm_project.py`)

#### Run the Example Pipeline Yourself

```bash
# 1. Generate parametric STLs + plates.json (~0.20 s)
.venv/bin/python .agents/skills/python-manifold-fdm/examples/spinning_top_launcher.py \
  --out-dir my_spinning_top

# 2. Render 6-angle + X-section inspection PNGs + part overview
.venv/bin/python .agents/skills/python-manifold-fdm/scripts/render_stl_views.py my_spinning_top

# 3. Package into a native Bambu Studio multi-plate .3mf with 3D Assembly View
python3 .agents/skills/openscad-fdm-modeling/scripts/build_bambu_multiplate_3mf.py \
  --manifest my_spinning_top/plates.json \
  --nozzle-diameter 0.4 --layer-height 0.20 \
  --filament "PLA Basic" --filament-color "#2E7D32" \
  --wall-loops 4 --infill-density 20% --infill-pattern gyroid \
  --brim-type outer_only --brim-width 5 \
  --output my_spinning_top/spinning_top.3mf

# 4. Run automated mesh, overhang, and Bambu slicer audit
python3 .agents/skills/openscad-fdm-modeling/scripts/audit_fdm_project.py my_spinning_top
```

Every modeling project organizes its outputs cleanly in a dedicated subfolder:

```text
my_spinning_top/
├── generate_part.py (or model.scad)   # Parametric source script
├── *.stl                              # Individual print-oriented meshes (min_z = 0.0)
├── plates.json                        # Multi-plate layout & 4x4 assemble_transform poses
├── my_spinning_top.3mf                # Print-ready Bambu Studio project
├── DESIGN_NOTES.md                    # Tolerances, gear/inertia specs, assembly notes
└── previews/                          # *_views.png, all_parts_overview.png, assembly_view.png
```

---

## Agent Info

Coding agents should read **[`AGENTS.md`](AGENTS.md)** (symlinked as [`GEMINI.md`](GEMINI.md)) for deep skill routing, **OpenSCAD vs. Python (`manifold3d`)** selection guidelines, first-time environment setup & verification commands, port-safety rules, and workspace conventions.

---

## Contributing Guidelines

Pull requests are welcome! As this project evolves, more detailed contribution standards will be added. For now, please follow these core practices:

1. **Keep Docs Well-Scoped**:
   - Put recurring modeling patterns, solid-mechanics formulas, and printer-specific DFM rules inside the relevant skill's `SKILL.md` or `references/` directory.
   - Keep `README.md` focused on human onboarding/examples and `AGENTS.md` focused on first-time agent orientation, routing, and workspace-wide invariants.
2. **Document Every Change Clearly**:
   - Update `SKILL.md` / `AGENTS.md` / `README.md` alongside any new script flags, helpers, or workflow steps so agents and humans stay in sync.
3. **Verify That Changes Actually Help**:
   - Include concrete before/after verification in your PR description: e.g., `audit_fdm_project.py` pass output (`0` non-manifold edges, `0` slicing warnings), `render_stl_views.py` / `render_3mf_assembly_view.py` visual checks, boolean interference / polyhedral physics improvements, or comparative rubric scores.
   - Check **[Issue #1](https://github.com/Tigermisu/genai-fdm-modeling/issues/1)** for ongoing benchmark research and upcoming campaigns (pure procedural mesh tooling, Blender MCP, Fusion 360 MCP, and self-routing model guidelines).

---

## License

MIT — see [LICENSE](LICENSE).
