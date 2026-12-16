# LEGO-Creator-Style Visual Assembly Guides (`build_lego_assembly_manual.py`)

Use `.agents/skills/openscad-fdm-modeling/scripts/build_lego_assembly_manual.py` to compile any Bambu Studio `.3mf` archive containing 3D `<assemble_item>` poses (`assemble_transform`) plus a declarative `manual_spec.json` into either a **full multi-page `11in × 8.5in` landscape PDF booklet** or a **compact single-sheet PNG assembly card**.

> [!IMPORTANT]
> **Inspect the Style Reference First**: Before authoring `manual_spec.json`, call `read_file` on [`../assets/assembly_manual_style_reference.png`](../assets/assembly_manual_style_reference.png) to calibrate layout rhythm, color hierarchy, dimmed prior-step framing, yellow action pills, and 3D vector arrow clarity.

---

## 0. Interactive Scoping & Complexity-Based Recommendation (All Multi-Part FDM Prints)

Apply this visual assembly guide style to **any multi-part FDM print requiring assembly** — enclosures, brackets, threaded adapters with gaskets/nuts, modular organizers, signage kits, and vehicles (skip only for single-piece monolithic prints that require no assembly).

During project scoping (`ask_question`), ask the user which assembly guide format they want, placing the complexity-matched option first with `(Recommended)`:

| Assembly Complexity | Recommended Default (`(Recommended)` first in `ask_question`) | Other Options |
| :--- | :--- | :--- |
| **Simple (2–4 parts, 1–2 steps)** — e.g., enclosure + lid, adapter + gasket + nut, 2-piece bracket | **Compact single-sheet PNG assembly card** (`<project>_assembly_guide.png`) | Full multi-page PDF booklet · Skip assembly guide |
| **Complex (5+ parts, 3+ steps, or multi-plate kit)** — e.g., multi-stage mechanical builds, dovetail kits, vehicles | **Full multi-page LEGO-style PDF booklet** (`<project>_assembly_manual.pdf`) | Compact single-sheet PNG assembly card · Skip assembly guide |

---

## 1. End-to-End Commands & Visual Design Grammar

```bash
# Full multi-page PDF booklet (complex / 5+ part assemblies):
python3 .agents/skills/openscad-fdm-modeling/scripts/build_lego_assembly_manual.py \
  --3mf <project_dir>/<complete_project>.3mf \
  --spec <project_dir>/manual_spec.json \
  --output <project_dir>/<project>_assembly_manual.pdf

# Compact single-sheet PNG assembly card (simple / 2-4 part assemblies; auto-detected from .png):
python3 .agents/skills/openscad-fdm-modeling/scripts/build_lego_assembly_manual.py \
  --3mf <project_dir>/<complete_project>.3mf \
  --spec <project_dir>/manual_spec.json \
  --output <project_dir>/<project>_assembly_guide.png
```

### Canonical Visual Design Grammar
- **Palette & Cards**: Dark charcoal cover/header with top filament color-stripe bar (`stripe_colors` matching the `.3mf` filaments), red corner set badge (`X2D BUILD`), soft sky-blue step/BOM canvas, rounded white part & step cards, warm-cream tips/`N×` callout panels, and bold yellow action pills (`CLICK ×2`, `PUSH SNAP`, `TWIST LOCK`, `SEAT GASKET`, `PRESS INSERT`, `SLIDE FIT`).
- **Page Rhythm (Full PDF)**: `Page 1` Dark Hero Cover (2×2 KPI `stats` + hero 3D render + warm-cream `cover_feature` exploded card) → `Page 2` Visual BOM & Plate Color Guide (3D thumbnails + color swatches + calibration/hardware `tips` bar) → `Pages 3..N-1` Split 2-step spreads (`layout: "split"`) → `Final Page` Full-width finale (`layout: "full"`) with a top-right warm-cream `N×` `callouts` box whenever a repeating sub-assembly installs multiple times.
- **Single-Sheet PNG Card**: Combines a compact dark header strip (color bar, badge, title, stats), 1 full-width or 2 split step panels (`pages[0]` or top-level `steps`), and a warm-cream bottom tips/hardware bar onto a single `2112 × 1632 px` (`11in × 8.5in` @ 2×) PNG.
- **Progressive Build Clarity**: Always set `"dim": true` on previously installed parts so newly added parts stand out at full saturation; project 3D vector arrows (`dashed_guide: true`) or helical twist arcs along exact insertion/rotation axes.
- **Non-Toy Mechanical Adaptation**: List non-printed hardware (heat-set inserts, M3 bolts, bearings, O-rings, gaskets) in the `tips` bar, use helical arrows for threaded collars/nuts, and sequence **inner/recessed hardware & seals first → outer housings/fascia second → final covers/fasteners/wheels last**.

After generating the PDF or PNG, **always** call `read_file` on the output to visually audit every page/panel for occluded vector arrows, clipped callouts, typography, and right-hand screw-thread chirality.

---

## 2. How the Renderer Works (Zero Python Third-Party Dependencies)

1. **Direct `.3mf` Extraction**: Reads `3D/Objects/object_*.model`, `Metadata/model_settings.config` (`<assemble_item>`), and `Metadata/project_settings.config` (`filament_colour`), centering each mesh at $\mathbf{c}_{\text{mesh}}$ and transforming directly into 3D assembled world space with `32°` crease-split smooth vertex normals.
2. **Single-Context 2× Supersampled WebGL Pipeline**:
   - Browsers cap simultaneous WebGL `<canvas>` contexts at 8–16 per document. The generator reuses **one** offscreen WebGL context (`Normal FBO` + `24-bit Packed Depth FBO` + `Satin Cel-Shaded Color FBO` + `Sobel Silhouette/Crease Ink Composite`) and writes transparent `data:image/png` URLs into `<img>` tags — rendering 25+ Retina illustrations in `< 2 s` with zero context eviction.
3. **Exact 3D-Projected SVG Vector Arrows**:
   - Linear insertion arrows (`{"from": [x1,y1,z1], "to": [x2,y2,z2], "dashed_guide": true}`) and helical twist arcs (`{"center": [cx,cy,cz], "radius": r, "axis": "y", "start_deg": 145, "end_deg": -45}`) are projected through the exact orthographic `viewProj` camera matrix into white-haloed vector SVG overlays.

---

## 3. Declarative `manual_spec.json` Schema

```json
{
  "badge_top": "X2D BUILD",
  "badge_sub": "SET #32121",
  "kicker": "Playforever Heirloom Edition • Airbus A321LR",
  "title": "Secret-Stash Toy Aircraft",
  "subtitle": "Support-Free 4-Color FDM Assembly Manual",
  "footer_left": "BAMBU LAB X2D • 0.4 MM NOZZLE • 5 COLOR-GROUPED PLATES",
  "stripe_colors": ["#BA9594", "#C8C8C8", "#212326", "#F2F2F4"],
  "stats": [
    {"num": "21", "label": "Precision Parts"},
    {"num": "7", "label": "Build Steps"},
    {"num": "235 mm", "label": "Fuselage Span"},
    {"num": "0", "label": "Supports / Screws"}
  ],
  "cover_hero": {
    "eye": [-0.66, 0.66, -0.38],
    "up": [0, 0, 1]
  },
  "cover_feature": {
    "heading": "Hidden Ø45 × 155 mm Vault",
    "text": "Unscrews in <strong>2.5 smooth turns</strong> and re-locks at <strong>0.0°</strong>.",
    "eye": [-0.72, 0.56, -0.40],
    "offsets": {"Front Fuselage Hull": [0, -44, 0]}
  },
  "bom": {
    "subtitle": "Verify all printed pieces before starting assembly.",
    "summary_badge": "TOTAL: 21 PIECES • 4 PLA FILAMENTS",
    "tips": [
      "<strong>Plate 01–02:</strong> Rose Gold PLA Silk+ (#BA9594)",
      "<strong>Plate 03:</strong> Silver PLA Silk (#C8C8C8)",
      "<strong>X2D Tip:</strong> Keep Chamber Heater OFF for PLA"
    ],
    "items": [
      {"part": "Front Fuselage Hull", "qty": 1, "label": "Front Fuselage Hull", "plate": "Plate 01 • Rose Gold", "eye": [-0.65, 0.65, -0.38]}
    ]
  },
  "pages": [
    {
      "layout": "split",
      "footer": "PIECE 1 SUB-ASSEMBLY",
      "steps": [
        {
          "num": 1,
          "title": "Press-Fit Cockpit Visor",
          "desc": "Seat the visor flush into the angled nose pocket.",
          "parts_box": [{"part": "Cockpit Bandit-Mask Visor", "qty": 1, "label": "Visor"}],
          "scene": {
            "eye": [-0.68, 0.64, -0.36],
            "items": [
              {"part": "Front Fuselage Hull", "offset": [0, 0, 0]},
              {"part": "Cockpit Bandit-Mask Visor", "offset": [0, -16, 36]}
            ],
            "arrows": [{"from": [128, 39, 82], "to": [128, 50, 56], "dashed_guide": true}]
          }
        }
      ]
    }
  ]
}
```

---

## 4. Visual Quality & Anti-Occlusion Rules

1. **Avoid Bilateral 2D Arrow Occlusion**: Because SVG arrows render above the 3D raster image, never place a far-side bilateral arrow if the main body hides that socket from a top-down isometric camera. Tilt the camera (e.g., low-belly `eye[2] > 0` for landing gear / underside mounts) so both left and right sockets are unobstructed.
2. **Verify Screw Thread Chirality**: For right-hand threads, turning a part clockwise while pushing along $+\hat{u}$ sweeps $+\hat{z}$ toward $+(\hat{u} \times \hat{z})$ (`start_deg -> end_deg` matching right-hand rule).
3. **Boost Dark Matte Parts Slightly**: Pure `#151515` parts lose internal crease ink lines (`#12161F`); lifting minimum shader albedo to `~0.16` preserves crisp internal detail on black tires, visors, and turbofans.
4. **Ergonomic Assembly-Order & Swept-Path Verification**: Sequence recessed or enclosed inner trim **before** overhanging outer fascia/shrouds so fingers have unobstructed insertion access, and run a swept-path boolean check (`0.000 mm³` interference along the insertion vector) against already-installed parts. Inspect BOM cards for clean line wrapping without missing hyphen glyphs.
