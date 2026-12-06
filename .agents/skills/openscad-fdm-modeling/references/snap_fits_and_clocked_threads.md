# FDM Snap-Fits, Press-Fits & Clocked Screw-Together Enclosures

Read this reference whenever designing or auditing **glue-free snap-fits**, **press-fit inlays/axles**, **blind/clocked printed threads**, or **mating hardware threads** in OpenSCAD + BOSL2 for the Bambu Lab X2D.

---

## 1. FDM Snap-Fit Solid Mechanics & Strain Budgeting

### 1.1 Why "Bead-in-Groove" Slots Fail in Physical Prints
Two failure modes dominate naive 3D-printed snap joints:
1. **Zero Elastic Interference ("Just Slots")**: Leaving `R_bead <= R_groove_apex` or smooth `+0.20–0.45 mm` clearance channels produces `0` boolean collision at every stage of insertion. Parts slide in smoothly and fall right back out without glue.
2. **Rigid Wall Lock-Out or Brittle Shear**: Placing a `0.5 mm` snap bump onto a solid post (`Ø7–12 mm`) or thick shell (`t = 3.5–4.5 mm`) just `1.2 mm` from a slot root gives no compliant lever arm. Either the part refuses to enter by hand or the hook shears clean off across horizontal Z layer lines on first insertion.

### 1.2 Cantilever Flex-Beam Strain Equation
For a constant-thickness rectangular cantilever snap finger of radial/lateral thickness $t$ (measured along the deflection axis), free bending length $L$ (from the slot root to the barb peak), and interference deflection $\delta$:

$$\varepsilon_{\max} = \frac{1.5\,t\,\delta}{L^2} \quad \Longleftrightarrow \quad L_{\min} = \sqrt{\frac{1.5\,t\,\delta}{\varepsilon_{\text{allow}}}}$$

*(For a root-to-tip linear thickness taper `t_tip = 0.5 * t_root`, the shape factor drops from `1.5` to `~1.09`, allowing ~27% higher deflection for the same peak strain.)*

### 1.3 Anisotropic Allowable Strain Limits ($\varepsilon_{\text{allow}}$)

FDM polymers have dramatically lower tensile strength **across horizontal Z layer lines** than along continuous XY perimeters — especially silk-modified and mineral-filled matte PLAs:

| Material | Bending **Across Z Layers** (Vertical Fingers / Collets) | Bending **Along Continuous XY Perimeters** (Horizontal Beams) | Notes |
| :--- | :---: | :---: | :--- |
| **`PLA Silk` / `PLA Silk+` / `PLA Matte`** | **$\le 1.5\%\text{–}2.0\%$** | $\le 3.0\%\text{–}3.5\%$ | Elastomer/mineral additives weaken interlayer fusion; stiff short Z-fingers snap cleanly. |
| **`PLA Basic` / `PLA+`** | $\le 2.0\%\text{–}2.2\%$ | $\le 3.5\%\text{–}4.0\%$ | Stiffest modulus (`~3.2 GPa`) -> crisp audible click when $L/t \ge 4.5$. |
| **`PETG` / `PETG-HF`** | $\le 2.5\%\text{–}3.0\%$ | $\le 4.5\%\text{–}5.5\%$ | Best general-purpose choice for repeated snap cycles. |
| **`PA / Nylon` (conditioned)** | $\le 3.5\%$ | $\le 6.0\%+$ | Tough, low-friction, high cycle life; account for `shrinkage_comp`. |
| **`PLA-CF` / `PETG-CF` / `PAHT-CF`** | **$\le 1.0\%\text{–}1.2\%$** | $\le 1.5\%\text{–}1.8\%$ | Carbon fibers boost stiffness (`6–9 GPa`) and slash elongation at break — use very long slender beams ($L/t \ge 7$). |

### 1.4 Proven FDM Snap-Fit Patterns

1. **Prefer XY-Perimeter Flexure Whenever Possible**:
   - **Bed-Flat Split Pins / Axles**: Print cylindrical pins/axles flat on the bed (with a tiny flat bottom chord for `Z = 0` contact) and slice a **vertical kerf** through the split head so both tines flex horizontally along continuous XY perimeters (`ε_allow ≈ 3.0–3.5%`).
   - **Horizontal Tenons / Pylons**: Put snap barbs on the **`±X` or `±Y` lateral walls** backed by an internal relief kerf rather than on top/bottom `Z` faces. Cap any horizontal internal kerf with a `<= 42°` gable roof in `+Z` so the relief slot prints 100% support-free without bridging sag fusing the slot shut.
   - **Circumferential Rim Flex Windows**: On wheel rims or round bezels, cut curved through-slots `1.0–1.4 mm` behind `3–4` localized outer snap beads so a `1.1–1.3 mm` rim bridge flexes radially in the XY plane.

2. **Hollow Vertical Collets When Z-Axis Insertion Is Required**:
   - Never put an annular snap bead on a solid vertical post or thick wall. Bore out the center (`t = 1.0–1.5 mm` wall), cut `4–6` axial kerf slots (`1.0–1.4 mm` wide) down to a root fillet, and place the barb near the **free tip** so $L/t \ge 4.0\text{–}5.0$ and $\varepsilon_Z \le 1.5\text{–}2.0\%$.
   - **Barb Ramp Angles**: Use a gentle **`25°–32°` insertion lead-in ramp** (low push-in force) and:
     - **`45°–55°` retention return slope** (`45°` prints 100% support-free on vertical walls!) for permanent/semi-permanent toy-grade snaps.
     - **`30°–35°` return slope** for serviceable battery covers or frequently opened latches.

3. **Separate Axial Snap Retention From Zero-Play Crush-Rib Preload**:
   - A snap hook requires **`0.06–0.12 mm` of axial landing clearance** past the undercut edge so the barb reliably clears the corner and clicks home despite first-layer squish or Z quantization.
   - To prevent that `0.06–0.12 mm` axial clearance (or `0.12–0.18 mm` radial guide clearance) from feeling loose or rattling, add **`3–6` narrow `0.15–0.22 mm` crush ribs** (`0.8–1.2 mm` wide with `0.35 mm` rounded crests) along the *non-flexing* guide walls or bottom landing pads. Small localized ribs deform plastically/elastically under thumb pressure without stalling insertion like a full `360°` interference press-fit would.

### 1.5 Mandatory 3-Pose Boolean Verification
Checking `0` boolean collision **only at the final assembled pose** is a false positive for loose joints! Verify every snap joint at three discrete poses along its insertion vector $\hat{u}$ using OpenSCAD Manifold `intersection()`:
1. **Pre-Entry Pose** (`d = -L_insert - 0.5 mm`): **`vol == 0.000 mm³`** (clean alignment lead-in).
2. **Mid-Throat Peak Deflection Pose** (barb crest aligned with socket throat): **`vol > 0.000 mm³` REQUIRED** (proves physical snap interference exists; compute implied deflection $\delta$ and verify $\varepsilon_{\max} \le \varepsilon_{\text{allow}}$).
3. **Seated Lock Pose** (`d = 0.000 mm`): **`0.000 mm³`** on all rigid walls, floors, and non-compliant shoulders (only intentional crush-rib preload overlap permitted).

### 1.6 Four High-Frequency Snap-Fit CSG Pitfalls
1. **Wide Mouth-Chamfer `hull()` Erasing Narrow Snap Throats**:
   - Wrapping a wide entrance-bevel `cuboid([W_wide, ...])` and a narrower deeper snap-throat `cuboid([W_throat, ...])` inside a single `hull()` connects the wide top corners directly to the bottom corners, slicing away the snap throat walls! Extrude the narrow throat prism separately and `union()` a shallow `1.0–1.5 mm` `45°` mouth chamfer only at the entrance.
2. **Internal Flex-Relief Slots Piercing Curved Cosmetic Skins**:
   - Behind curved visors, nose cones, or sloped enclosures, rectangular relief slots cut to a constant depth will punch unsightly holes through the outer skin where curvature tapers inward. Always boolean-`intersection()` internal relief cutters with an inward-offset (`>= 1.8 mm`) solid copy of the outer hull surface.
3. **Snap C-Cradle Jaws Truncated by Curved Outer Hulls**:
   - A horizontal C-clip axle cradle requires **`215°–230°` of wrap** (`throat ≈ 0.86–0.90 × D_axle`) so both upper and lower retention lips capture the axle. When placing a cradle near a curved belly or chin, verify in `preview_front.png` / `preview_right.png` that the outer hull/sponson solid extends at least `1.5 mm` past the outer jaw tip — otherwise `intersection()` or hull clipping turns the C-cradle into a `< 180°` open U-trough with zero retention.
4. **Coplanar Cone Subtraction (`d2 == d_outer`) Non-Manifold Knife-Edges**:
   - Subtracting `cyl(d1=D_in, d2=D_out)` from `cyl(d=D_out)` inside `difference()` pinches to a zero-thickness circle along `d == D_out`, creating `4–12` non-manifold edges in exported `.3mf` meshes. Model chamfered annular relief grooves as a **single convex 2D `polygon(...)` inside `rotate_extrude()`** (or overshoot `d2 = D_out + 2*eps` when cutting through an outer wall).
5. **BOSL2 `cuboid()` Small-Thickness Rounding Assertion**:
   - Calling `cuboid([w, t, h], rounding=r, edges="Z")` or `chamfer=c` fails with `Assertion '(miny <= size.y)' failed` whenever `t < 2*r` (or `t <= 2*c`). On thin `0.15–0.40 mm` crush ribs or barbs, increase `t >= 2*r + 0.15 mm` and bury the inner portion inside the parent wall so only the desired `0.15–0.22 mm` crest protrudes.

---

## 2. Clocked Screw-Together Enclosures (`0.0°` Upright Lock + Preload)

When two threaded halves have asymmetric exterior features (fuselages, aligned stripes, hinged/indexed housings, sculptural containers) that must **both** stop upright at `0.0°` **and** lock tightly without unscrewing or camming sideways:

### 2.1 Why Axial Shoulders & Single Radial Lugs Fail
1. **Axial Shoulder / Cone Coupling ($\Delta\theta = 360^\circ \cdot \frac{\Delta Z}{P}$)**:
   - On a fast multi-turn thread (`P = 3.0–4.0 mm`), just `0.35 mm` of axial clearance or Z-layer tolerance shifts the tightening angle by `31°–42°` (`~1/10` turn)! If the CAD leaves an axial gap so `0.0°` has zero boolean collision, the threads are completely unloaded at `0.0°` (unscrewing at the slightest touch) and crooked when tightened.
2. **Single-Lug Radial Walk & Shell Ovalization**:
   - Putting a **single** radial stop lug (especially with beveled faces) inside a thin (`1.8–2.4 mm`) cylindrical shell reacts all wrist torque at one azimuth. The male spigot shifts sideways across `$slop` (`0.25–0.40 mm`) and ovalizes the thin female wall outward, riding right past `0.0°`.

### 2.2 The 4-Element Separation-of-Functions Architecture

Decouple coaxial alignment, over-rotation stop, axial flank preload, and anti-backoff click into four dedicated features:

| Element | Geometry & Sizing Rule | Mechanical Role |
| :--- | :--- | :--- |
| **1. `360°` Concentric Pilot Bearing** | Smooth cylindrical land (`~3–4 mm` tall, axially separated from the thread root) with **`0.12–0.15 mm` radial clearance** (`0.24–0.30 mm` diametral). | Locks coaxiality across `360°` so wrist torque against the radial stop dog cannot push the spigot sideways or ovalize a thin outer shell. |
| **2. Square-Faced Radial Hard-Stop Dog** | Solid-backed lug with **`>= 1.2–1.5 mm` radial overlap**, **`90°` square tangential stop face** at `θ = 0.0°`, and axial height **`h <= pitch - 1.5 mm`** (so Turn `-1` clears axially by `>= 1.5 mm`). *(If retrofitting an unpiloted shell, add a `180°`-opposite curved reaction shoe whose height clears Turn `-1`!)* | Physically blocks rotation past `0.0°` (`< 0.25°` repeatability) without camming outward. |
| **3. Slotted Conical Preload Crown (`OD < d_minor_female`)** | `6–8` compliant axial spring petals at the top of the male spigot with **`OD <= d_minor_female - 0.12 mm`** (`t_petal ≈ 1.1–1.3 mm`, `L ≈ 3.5–4.5 mm`) engaging an internal `45°` female funnel over the **final `15°–25°`** (`0.25–0.35 mm` axial interference at `0.0°`). | Keeping `OD < d_minor_female` guarantees **`0.000 mm³` thread-scraping drag** on turns `0 .. N-0.1`, then smoothly wedges all thread flanks into tight axial tension right at `0.0°`. |
| **4. Slotted Cantilever Click-Detent** | Circumferential flex arm (`t ≈ 1.2–1.4 mm`, `L ≈ 8–10 mm`) with a `0.45–0.55 mm` radial bead dropping into a female pocket at `0.0°` (keep outer wall behind pocket **`>= 1.50 mm`**; use `~30°` release slope so firm hand torque can still unscrew). | Gives a tactile/audible click at `0.0°` and resists vibration or gravity back-off without requiring overtightening. |

### 2.3 Blind Internal Thread & Helical Phase Rules in BOSL2
- **Blind Female Thread Top Cap**: Never set `bevel2 = true` or `"reverse"` on a blind vertical `internal = true` BOSL2 `trapezoidal_threaded_rod` / `generic_threaded_rod` — it flares outward into an unprintable `90°` mid-air overhang ring! Instead, omit `bevel2`, extend the female cutter upward, and `intersection()` its top with a **`45°` self-supporting cone** (`cyl(d1 = major_d + 2*pitch, d2 = 0, h = major_d/2 + pitch, anchor = BOTTOM)`).
- **`anchor = CENTER` Helical Phase Shift**: In BOSL2, changing the length `l` of a `CENTER`-anchored threaded rod shifts the helix phase at `Z = 0` by `180° × Δl / pitch` (in addition to `internal = true`'s crest/trough offset). Either keep `l_female - l_male = 2 * k * pitch` (`k ∈ ℤ`) or verify phase alignment explicitly via boolean `intersection()`!
- **Multi-Angle Rotational Sweep Verification**: Always run an automated boolean `intersection()` sweep across rotation angles $\theta$ coupled with axial travel $\Delta Z = P \cdot \theta / 360^\circ$:
  - $\theta \in \{-360^\circ, -180^\circ, -90^\circ, -30^\circ\}$: **`0.000 mm³`** (confirms preload crown and stop dog do not scrape female threads on earlier turns).
  - $\theta \in \{-15^\circ, -5^\circ\}$: small controlled interference **only** on the preload crown / detent ramp (`0.000 mm³` rigid thread clash).
  - $\theta = 0.0^\circ$: **`0.000 mm³`** rigid body/thread/pilot collision **plus** positive preload-crown compression (`> 0 mm³` against the `45°` seat).
  - $\theta \in \{+2^\circ, +5^\circ\}$: **substantial positive collision (`> 1 mm³`)** on the radial hard-stop dog (confirms overtightening past `0.0°` is physically blocked).

---

## 3. BOSL2 Threads Mating to Metal Hardware & Photogrammetry

- **Printed Thread Size Floor**: Avoid printing fine threads smaller than `M8` vertically or `M12` horizontally; for `M2–M5` fasteners, use clearance/tap holes, captive hex nuts (`flats + 0.15..0.20 mm`), or heat-set inserts (CNC Kitchen / Ruthex tapered bores).
- **BOSL2 `threaded_rod()` Asymmetric `$slop` Scaling**:
  - **Female Socket (`internal = true`)**: Expands `d_minor`, `d_pitch`, and `d_major` by **`4 * $slop`** (`2 * $slop` radially per side). Default `blunt_start = true` leaves an unthreaded choke ring that blocks metal threads from catching — set **`blunt_start2 = false`** (or `blunt_start = false` on through-holes) and **`bevel2 = 0.8–1.0`**, and size bottom relief undercuts to `d + 4 * get_slop()` with `bevel1 = true`.
  - **Male External Thread (`internal = false`) Into Metal Nut/Socket**: Adds **`0 * $slop`** (`$slop` has zero effect on external `threaded_rod()`!). Explicitly reduce male `d` by `0.20–0.30 mm` (`d = major_od - 2 * clearance_male`) to compensate for perimeter squish, and if starting at `Z = 0`, set `blunt_start1 = false, bevel1 = 0.6–0.8`.
  - **Local `$slop` Scoping**: `BOSL2/threading.scad` scales internal threads by `4 * $slop`, whereas `BOSL2/screws.scad` (`screw_hole()`, `nut_trap_inline()`) scales by `2 * $slop`. Bind `$slop` locally inside each thread module rather than globally.
  - **`diff()` Positive Boss Overlap**: Inside a BOSL2 `diff()` block, overlap any positive `tag("keep")` child collar/boss into its parent by `eps` (`up(flange_h - eps) cyl(..., l = boss_h + eps)`) so coplanar faces never export `Volumes: 2` disjoint shells.
- **Compact 3-Nut `fitment_test` Coupons**: Never print a bulky multi-hole block to test hardware threads. Export **3 independent open-ended hex test nuts** (`~4` pitches tall, `~2.2 mm` wall, `no_brim`) bracketed across `$slop` (e.g., `0.08, 0.12, 0.16 mm`) with **1, 2, and 3 vertical indicator notches** on the front hex flat (`regular_ngon(n=6, id=nut_flats, spin=0)`).
- **Photogrammetry $D / P$ Pitch/OD Verification**: If a physical test print catches `< 1` turn and binds, do **not** blindly inflate `$slop`. Measure the scale-invariant ratio $D / P$ (thread pitches per outer diameter) directly from user photos (using the printed gauge's known CAD width/height in the same plane as `px/mm`) to verify whether the real hardware uses a different standard (e.g., NPT vs. BSP vs. SAE flare/compression).
