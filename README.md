# GenAI FDM Modeling — Agent Skills for OpenSCAD, Python Manifold3D & Bambu Studio

A collection of modular [Agent Skills](https://agentskills.io) and engineering scripts for designing, validating, texturing, documenting, and exporting 3D-printable parametric CAD models in **OpenSCAD + BOSL2** or **Python + `manifold3d`** — tuned for enclosed CoreXY / dual-nozzle FDM printers (with Bambu Lab X2D / Bambu Studio `.3mf` automation).

---

## Included Skills

### 1. [`openscad-fdm-modeling`](.agents/skills/openscad-fdm-modeling/SKILL.md)
End-to-end parametric CAD, Design for Additive Manufacturing (DFM), mesh/slicer auditing, and documentation toolkit:
- **Parametric OpenSCAD + BOSL2 Architecture**: Anchor-based geometry, layer-height quantization, teardrop horizontal bores, sequential counterbore bridging, and high-temp thermal shrinkage rules (`ABS`, `ASA`, `PC`, `PA`, `PAHT-CF`, `PPA-CF`).
- **Snap-Fit Solid Mechanics & Clocked Screw Enclosures** ([`references/snap_fits_and_clocked_threads.md`](.agents/skills/openscad-fdm-modeling/references/snap_fits_and_clocked_threads.md)): Cantilever strain budgeting ($\varepsilon_{\max} = \frac{1.5\,t\,\delta}{L^2}$ across Z layers vs. XY perimeters), 3-pose boolean interference checks, and a 4-element clocked screw-lock architecture (`360°` concentric pilot + `90°` square radial hard-stop dog + `< d_minor_female` conical preload crown + click-detent).
- **Native Bambu Studio Multi-Plate `.3mf` & 3D Assembly View** ([`scripts/build_bambu_multiplate_3mf.py`](.agents/skills/openscad-fdm-modeling/scripts/build_bambu_multiplate_3mf.py), [`scripts/render_3mf_assembly_view.py`](.agents/skills/openscad-fdm-modeling/scripts/render_3mf_assembly_view.py)): Builds multi-plate `.3mf` projects with official system filament profiles, per-object Variable Layer Height, `ceil(sqrt(N)) × 307.2 mm` plate grids, and native 3D `<assemble_item>` poses.
- **LEGO-Style Visual PDF Assembly Manuals** ([`scripts/build_lego_assembly_manual.py`](.agents/skills/openscad-fdm-modeling/scripts/build_lego_assembly_manual.py), [`references/lego_assembly_manual.md`](.agents/skills/openscad-fdm-modeling/references/lego_assembly_manual.md)): Compiles any `.3mf` with 3D assembly transforms + a declarative `manual_spec.json` into a print-ready `11" × 8.5"` illustrated PDF booklet (cel-shaded WebGL + Sobel ink outlines + 3D-projected SVG arrows).
- **Automated Mesh/Overhang Auditor & Adversarial Reviewer** ([`scripts/audit_fdm_project.py`](.agents/skills/openscad-fdm-modeling/scripts/audit_fdm_project.py), [`references/subagent_dfm_reviewer.md`](.agents/skills/openscad-fdm-modeling/references/subagent_dfm_reviewer.md)): Checks OpenSCAD syntax, non-manifold edges, `Z = 0` bed seating, full-height `90°` / `> 55°` overhang areas, and `.3mf` slicer settings.

### 2. [`fdm-surface-texturing`](.agents/skills/fdm-surface-texturing/SKILL.md)
Applies procedural or heightmap 3D surface displacement (wood grain, leather, knurling, stone, fabric) in-place to Bambu Studio `.3mf` projects and `.stl` meshes while protecting flat `Z = 0` bases, slicer settings, negative modifiers, MMU painted parts, and mating clearances.
- Includes `.3mf` inspection & preservation scripts ([`inspect_3mf_project.mjs`](.agents/skills/fdm-surface-texturing/scripts/inspect_3mf_project.mjs), [`verify_3mf_preservation.mjs`](.agents/skills/fdm-surface-texturing/scripts/verify_3mf_preservation.mjs)) and a headless template ([`texture_3mf_template.mjs`](.agents/skills/fdm-surface-texturing/examples/texture_3mf_template.mjs)).

### 3. [`fdm-logo-signage`](.agents/skills/fdm-logo-signage/SKILL.md)
Converts 2D business logos, emblems, badges, and multi-color raster/vector artwork (`PNG`, `JPG`, `WEBP`, `SVG`) into parametric, color-separated 3D-printable signs and marquetry inlays:
- Zero-dependency sub-pixel spectral unmixing vectorizer ([`vectorize_artwork.py`](.agents/skills/fdm-logo-signage/scripts/vectorize_artwork.py)).
- Hidden dovetail splitting for oversized spans, removable spirit-level wall alignment stencils, and multi-plate layout verification ([`verify_signage_plates.py`](.agents/skills/fdm-logo-signage/scripts/verify_signage_plates.py)).

### 4. [`python-manifold-fdm`](.agents/skills/python-manifold-fdm/SKILL.md)
Direct-to-STL parametric mechanical CAD, kinematic clash verification, and physics optimization in Python (`manifold3d` + `numpy`) without OpenSCAD:
- **Reusable CSG & DFM Kit** ([`scripts/manifold_fdm_kit.py`](.agents/skills/python-manifold-fdm/scripts/manifold_fdm_kit.py)): Auto-CCW `CrossSection` guards, BOSL2-style grounding/teardrop/chamfer builders, profile-shifted involute gear & matching rack generators, float32-sliver-free binary STL export (`0` degenerate triangles), multi-phase boolean clash sweeps, and exact tetrahedral inertia/COM physics checks.
- **Vectorized STL Multi-Angle Renderer** ([`scripts/render_stl_views.py`](.agents/skills/python-manifold-fdm/scripts/render_stl_views.py)): Zero-OpenSCAD orthographic + plane-clipped `X-SECTION` PNG preview generator.
- **Reference Assembly** ([`examples/spinning_top_launcher.py`](.agents/skills/python-manifold-fdm/examples/spinning_top_launcher.py)): 5-part ripcord rack-and-pinion spinning top & launcher (`0.138 s` CSG build + 24-phase gear sweep + 7-pair clash checks).

---

## Quick Start

### Option A: Install via `skills` CLI
```bash
npx skills add Tigermisu/genai-fdm-modeling
```

### Option B: Clone or Copy Into Your 3D Project Workspace
```bash
git clone https://github.com/Tigermisu/genai-fdm-modeling.git
cp -R genai-fdm-modeling/.agents/skills/* <your-3d-workspace>/.agents/skills/
# Optional: copy workspace guidelines
cp genai-fdm-modeling/AGENTS.md <your-3d-workspace>/AGENTS.md
```

---

## Prerequisites

- **OpenSCAD** (2024/2025 snapshot with `--backend=Manifold` recommended) + **[BOSL2](https://github.com/BelfrySCAD/BOSL2)** installed on your `OPENSCADPATH` (or via a local OpenSCAD REST API server).
- **Python 3.9+** (standard library only for `audit_fdm_project.py`, `build_bambu_multiplate_3mf.py`, `render_3mf_assembly_view.py`, and `build_lego_assembly_manual.py`; `manifold3d`, `numpy`, and `Pillow` for `python-manifold-fdm` or image vectorization).
- **Bambu Studio** (optional, for slicing exported `.3mf` plates and resolving official system filament presets on macOS/Linux/Windows).
- **Google Chrome / Chromium** (optional, headless `--print-to-pdf` backend for `build_lego_assembly_manual.py`).
- **Node.js 18+** (optional, for `fdm-surface-texturing` / `stlTexturizer` scripts).

---

## Adapting to Other Printers

While defaults target the **Bambu Lab X2D** (`256 × 256 × 260 mm` single-nozzle / `235.5 × 256 × 256 mm` dual-nozzle, textured PEI, 65 °C heated chamber), all OpenSCAD DFM rules, snap-fit strain formulas, clocked screw patterns, and PDF manual tooling apply broadly to any modern FDM printer (Bambu P1/X1/A1/H2D, Prusa Core One/MK4S, Voron, etc.) by adjusting build volume and printer preset names in `AGENTS.md` and `SKILL.md`.

## License

MIT — see [LICENSE](LICENSE).
