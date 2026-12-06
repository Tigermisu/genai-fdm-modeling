# Architecture & Gotchas: Multi-Color 2D-to-3D Signage (`fdm-logo-signage`)

Deep technical reference for converting raster/vector logos, crests, badges, and typography into large-format multi-part 3D-printed signage on the **Bambu Lab X2D**.

---

## 1. Why Naive Color Clustering Fails on Logos (Spectral Unmixing)

Anti-aliased edges and JPEG `8x8` chroma subsampling blend foreground colors with the background:
$$C_{\text{px}} \approx B - \sum_{k=1}^{N} \alpha_k (B - C_k), \qquad \alpha_k \in [0, 1]$$

- **The False-Color Halo Bug**: Suppose a logo has **Teal** `(11, 109, 125)` and **Purple** `(120, 82, 157)` on **White** `(255, 255, 255)`. Halfway across a Teal-to-White horizontal edge (`alpha_Teal = 0.5`), the blended pixel is `(133, 182, 190)`. Under naive Euclidean nearest-prototype classification, `(133, 182, 190)` can fall closer to medium-light **Purple** than dark **Teal**, spawning 1-pixel purple ghost strips along every teal border!
- **The Solution (`scripts/vectorize_artwork.py`)**: Solving projected **Non-Negative Least Squares (NNLS)** for $(\alpha_1, \dots, \alpha_N)$ unmixes `(133, 182, 190)` to `alpha_Teal = 0.500, alpha_Purple = 0.000`.
- **Corner-Preserving Taubin Smoothing ($\lambda = +0.45, \mu = -0.47$)**: Standard Laplacian averaging shrinks narrow calligraphic stems and rounds sharp tooth/crest cusps. Alternating positive and negative Laplacian steps (with `0.15` weight damping at vertices turning `> 55°`) removes pixel staircases with **zero area shrinkage**.

---

## 2. Foreground White vs. Background White Disambiguation

In 2D graphic design, the white canvas often serves double duty as **empty space** AND **white object fill**:
- **True White Foreground Inlays** (`touches_border = False`, enclosed by outer outline strokes): Molar enamel interiors, eye whites, badge/shield fields, enclosed mirror/clock faces. Note that sometimes a stylized highlight (like an open dental mirror ring or crescent) visually reads as white in 2D — **always highlight ambiguous pockets to the user during interactive scoping (`ask_question`)** before modeling.
- **Open Background Voids** (exclude from 3D solids):
  - Exterior canvas (`touches_border = True`), plus open V-notches / occlusal grooves connected to the exterior.
  - Unenclosed spaces beneath arches (e.g., between the legs of `M` or `A` when no bottom border closes the shape).
  - Interior typography counters (`O, d, o, e, a, g, B, P, R, 8`).
  - Intentional exploded separation gaps between segmented icons (e.g., C-shaped gaps separating handle, ferrule, and stem).

Always render and inspect `<prefix>_overlay_check.png` (which paints candidate foreground white inlays in `#FFFFFF` over a `#DDE1E6` neutral gray canvas) via `read_file` before generating OpenSCAD solids.

---

## 3. Boolean Marquetry CSG at Multi-Color Triple Junctions

Where three colors meet at a point (e.g., White Tooth Fill + Teal Tooth Outline + Purple `M`), independent iso-contours round off by `~0.4 mm` at the triple vertex, leaving a triangular pinhole, OR overlap by `~0.05 mm` where $\alpha_1 + \alpha_2 \approx 1$, causing printed parts to bind.

**Exact OpenSCAD CSG Recipe**:
1. Designate the highest-relief overlapping solid (`letter_M_2d()`, `12 mm`) as the **un-offset master datum**.
2. Extend terminating outline tips `1.2–1.5 mm` into `letter_M_2d()` using tangent circles/pills, then subtract `offset(r = clearance_slip) letter_M_2d()`. The outline tips now conform seamlessly to `M`'s exact curve at `clearance_slip` (`0.18 mm`).
3. Dilate raw enclosed white pockets outward by `offset(r = +1.0)` (strictly less than the `3.5+ mm` surrounding outline width so they never poke through the outer wall!), then subtract `offset(r = clearance_slip)` of **both** the outlines and `M`. Every millimeter of the inlay perimeter is mathematically guaranteed to have `0.18 mm` radial clearance.

---

## 4. Splitting Oversized Spans (`> 235.5 mm`) & Protecting Socket Walls

- **Why `235.5 mm` Instead of `256.0 mm`**: On the Bambu Lab X2D, whenever a multi-plate `.3mf` defines multiple Project Filaments (`extruders = {1, 2, 3}`), `audit_fdm_project.py` and dual-nozzle compatibility enforce `max_x_span <= 235.5 mm`. Keeping every split part `<= 230 mm` in X and `<= 250 mm` in Y guarantees zero clipping in both single-nozzle AMS and dual-nozzle modes.
- **Socket Wall Thickness Rule**: When placing a `puzzle_tenon_2d(neck_w, head_w, length)` across a narrow outline stroke of width $W_{\text{stroke}}$, verify:
  $$\frac{W_{\text{stroke}} - \text{head\_w}}{2} \ge 2 \times \text{line\_width} \approx 0.85\text{ mm} \quad (\text{ideally } \ge 1.5\text{ mm})$$
  Split outline ribbons right at **structural V-junctions or bosses** (where two arches merge and width widens to `6–8 mm`) so the female mortise sits inside the wide boss rather than a thin ribbon!
- **Slenderness Check (`Z / min(X, Y) <= 1.2`)**: Narrow vertical letters like lowercase `l` (`9 x 66 mm` at `Z = 12 mm` has `12 / 9 = 1.33 > 1.2`) trigger `audit_fdm_project.py`'s slenderness warning when oriented axis-aligned. Rotating `letter_l` by `zrot(45)` on its print plate expands its XY bounding box to `~50 x 50 mm` (`slenderness = 0.24`) and aligns top monotonic lines cleanly along the stroke.

---

## 5. Removable Wall Stencil Topology Traps (`vols == 1`)

1. **Counter Islands**: Never pass full `difference()` letter shapes (with holes) into the stencil pocket cutter — subtracting an `O` with its inner hole leaves a floating circular plastic island inside the `O` pocket (`vols > 1`). Always subtract **outer silhouettes only (`PTS_*_OUT`)**.
2. **Clipped Arch Valleys**: When clipping the bottom feet of a large upper assembly (like `M`'s two legs) to anchor it into a compact lower stencil, ensure the clip box ceiling stays **strictly below** any central hanging arch/valley of that letter; clipping the tip of `M`'s central valley creates a disconnected floating pocket in mid-air (`vols = 2`).
3. **Splitting Stencils Between Glyphs**: Route vertical tile split planes (`X = x_split`) through inter-letter kerning gaps so individual letter locator windows stay intact on a single tile, and place twin dovetail tenons inside unobstructed horizontal datum rails (e.g., the `9 mm` bottom spirit-level rail and an `8 mm` upper inter-row tie rail).
4. **Slicer Settings for `1.2 mm` Stencil Tiles**: Set per-object `sparse_infill_density = "100%"` (or `top_shell_layers + bottom_shell_layers >= 6` at `0.20 mm` layers) so stencil struts print as 100% solid continuous extrusions that flex cleanly off the cooled PEI plate without delaminating.
