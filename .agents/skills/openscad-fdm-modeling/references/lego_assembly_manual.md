# LEGO-Creator-Style Visual PDF Assembly Manual (`build_lego_assembly_manual.py`)

Use `.agents/skills/openscad-fdm-modeling/scripts/build_lego_assembly_manual.py` to compile any Bambu Studio `.3mf` archive containing 3D `<assemble_item>` poses (`assemble_transform`) plus a declarative `manual_spec.json` into a print-ready `11in × 8.5in` landscape PDF booklet.

---

## 1. End-to-End Command

```bash
python3 .agents/skills/openscad-fdm-modeling/scripts/build_lego_assembly_manual.py \
  --3mf <project_dir>/<complete_project>.3mf \
  --spec <project_dir>/manual_spec.json \
  --output <project_dir>/<project>_assembly_manual.pdf
```

After generating the PDF, **always** call `read_file` on `<project>_assembly_manual.pdf` to visually audit every page for occluded vector arrows, clipped callouts, page-count hygiene, and right-hand screw-thread chirality.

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
