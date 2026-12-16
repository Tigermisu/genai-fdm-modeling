# Bambu Studio Native Multi-Plate `.3mf` Project Reference

This reference details how to construct native, multi-plate `.3mf` project files for **Bambu Studio** with pre-configured build plates and programmatic slicer settings (infill, layer height, supports, temperatures).

---

## 1. Archive Structure

A Bambu Studio project `.3mf` is a ZIP archive containing:

```text
project.3mf
├── [Content_Types].xml          # OPC content types
├── _rels/.rels                  # Package relationships pointing to /3D/3dmodel.model
├── 3D/
│   ├── 3dmodel.model            # Root model assembly; places items in world coordinates
│   ├── _rels/
│   │   └── 3dmodel.model.rels   # Relationship entries for each component model file
│   └── Objects/
│       ├── object_1.model       # Individual component mesh with globally unique ID
│       ├── object_2.model
│       └── ...
└── Metadata/
    ├── project_settings.config  # JSON: Complete slicer presets (infill, speeds, supports)
    ├── model_settings.config    # XML: Plate definitions, item-to-plate mappings, transforms
    ├── slice_info.config        # XML: Slicer client signature (X-BBL-Client-Version)
    ├── filament_sequence.json   # JSON: Nozzle/filament mapping per plate
    └── plate_N.json             # JSON per plate: Bed type, nozzle size, filament color
```

---

## 2. Core Metadata Files

### A. `Metadata/project_settings.config` (JSON)
Defines the full slicer configuration (printer profile, process profile, infill, speeds, temperatures). Bambu Studio requires this file whenever `model_settings.config` is present.

#### Key Slicer Configuration Parameters:

| Category | Parameter Key | Example Value | Description |
| :--- | :--- | :--- | :--- |
| **Printer** | `"printer_model"` | `"Bambu Lab X2D"` | Target machine identifier |
| | `"printer_settings_id"` | `"Bambu Lab X2D 0.6 nozzle"` | Preset profile name (must match `printer_variant`) |
| | `"printer_variant"` | `"0.6"` | Installed nozzle variant string (`"0.2"`, `"0.4"`, `"0.6"`, `"0.8"`) |
| | `"nozzle_diameter"` | `["0.6", "0.6"]` | Installed nozzle diameter per extruder |
| | `"extruder_type"` | `["Direct Drive", "Bowden"]` | Must have exact same array length as `"nozzle_diameter"` (`2` for X2D) |
| **Filament** | `"default_filament_profile"` | `["Bambu PLA Basic @BBL X2D 0.6 nozzle"]` | Printer-level default filament preset; always keep on `Bambu PLA Basic @BBL X2D <nozzle> nozzle` so Bambu Studio never flags the printer profile as customized |
| | `"filament_settings_id"` | `["Bambu PETG Basic @BBL X2D"]` | Project Filaments list shown at the top of the Prepare tab; populate via `--filament` so the full official system profile and `different_settings_to_system` are resolved automatically |
| **Layer Height** | `"layer_height"` | `"0.15"` or `"0.2"` | Primary layer height in mm (use `0.12–0.15` or Variable Layer Height with max quality & `r=1` smoothing for fine threads) |
| | `"initial_layer_print_height"` | `"0.2"` | First layer height in mm (string) |
| **Infill** | `"sparse_infill_density"` | `"15%"` | Infill percentage |
| | `"sparse_infill_pattern"` | `"gyroid"` | `gyroid`, `crosshatch`, `cubic`, `honeycomb` (never `grid` or `triangles`) |
| **Walls & Shells** | `"wall_loops"` | `"3"` or `"6"` | Perimeter loop count (`"6"` recommended for pressurized/threaded mechanical fittings) |
| | `"top_shell_layers"` | `"4"` | Number of solid top layers |
| | `"bottom_shell_layers"` | `"4"` | Number of solid bottom layers |
| | `"top_surface_pattern"` | `"monotonicline"` | Top layer toolpath pattern |
| **Brim** | `"brim_type"` | `"inner_only"` or `"auto_brim"` | Use `"inner_only"` with `"brim_width": "5"` on hollow parts with external bottom threads at `Z = 0` |
| | `"brim_width"` | `"5"` | Brim width in mm |
| **Supports** | `"enable_support"` | `"0"` or `"1"` | Global support toggle (`"0"` = OFF, `"1"` = ON) |
| | `"support_type"` | `"tree(auto)"` | `tree(auto)`, `normal(auto)`, `tree(manual)` |
| | `"support_on_build_plate_only"` | `"0"` or `"1"` | Restrict supports to build plate only |
| **Bed Temps** | `"textured_plate_temp"` | `["55"]` | Bed temp for textured PEI sheet (°C) |
| | `"textured_plate_temp_initial_layer"` | `["55"]` | First layer bed temp (°C) |
| **Bed Surface** | `"curr_bed_type"` | `"Textured PEI Plate"` | Active plate display name in `project_settings.config` (do not use `"textured_plate"`) |
| **Engine** | `"version"` | `"02.08.02.61"` | Bambu Studio version signature |

---

### B. `Metadata/model_settings.config` (XML)
Maps top-level objects to specific build plates and defines human-readable plate names:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<config>
  <object id="101">
    <metadata key="name" value="Drawer 1 - Left Tile"/>
    <metadata key="extruder" value="1"/>
    <part id="1" subtype="normal_part">
      <metadata key="name" value="Drawer 1 - Left Tile"/>
      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>
      <metadata key="source_file" value="tile_left.stl"/>
    </part>
  </object>

  <plate>
    <metadata key="plater_id" value="1"/>
    <metadata key="plater_name" value="1. Drawer Front 1"/>
    <metadata key="locked" value="false"/>
    <metadata key="filament_map_mode" value="Auto For Flush"/>
    <model_instance>
      <metadata key="object_id" value="101"/>
      <metadata key="instance_id" value="0"/>
      <metadata key="identify_id" value="1000"/>
    </model_instance>
  </plate>

  <assemble>
   <assemble_item object_id="101" instance_id="0" transform="1 0 0 0 1 0 0 0 1 X Y Z" offset="0 0 0" />
   <assemble_item object_id="101" volume_id="0" transform="1 0 0 0 1 0 0 0 1 0 0 0" />
  </assemble>
</config>
```

> [!NOTE]
> Always XML-escape special characters in plate names (e.g. use `&amp;` for ampersands, such as `Calibration &amp; Gauge`).

---

### C. `Metadata/slice_info.config` (XML)
Includes client signature headers:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<config>
  <header>
    <header_item key="X-BBL-Client-Type" value="slicer"/>
    <header_item key="X-BBL-Client-Version" value="02.08.02.61"/>
  </header>
</config>
```

---

### D. `Metadata/filament_sequence.json` (JSON)
Required map for all plates:

```json
{
  "plate_1": {"nozzle_sequence":[], "optimal_assignment":[], "sequence":[]},
  "plate_2": {"nozzle_sequence":[], "optimal_assignment":[], "sequence":[]}
}
```

---

### E. `Metadata/plate_N.json` (JSON)
One file per plate $N$:

```json
{
  "bed_type": "textured_plate",
  "filament_colors": ["#8B5A2B"],
  "filament_ids": [0],
  "first_extruder": 0,
  "is_seq_print": false,
  "nozzle_diameter": 0.40
}
```

> [!NOTE]
> Note the bed naming convention difference: `Metadata/plate_N.json` uses the lowercase enum `"bed_type": "textured_plate"`, while `Metadata/project_settings.config` requires the UI display string `"curr_bed_type": "Textured PEI Plate"`. Passing `"textured_plate"` to `curr_bed_type` causes Bambu Studio to display a warning and fall back to "Engineering Plate".

---

## 3. Geometric Model Hierarchy & Component ID Rules

### The Globally Unique Object ID Invariant
In 3MF archives using the Production Extension (`3D/Objects/object_N.model`):
- Every file `3D/Objects/object_K.model` must declare `<object id="K">` with a **unique integer ID**.
- In `3D/3dmodel.model`, the top-level assembly links to it via:
  ```xml
  <object id="101" type="model">
    <components>
      <component p:path="/3D/Objects/object_K.model" objectid="K" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>
    </components>
  </object>
  ```
- If all `.model` files define `<object id="1">`, Bambu Studio's component resolver collapses all parts into the first mesh.

---

## 4. Multi-Plate Coordinate Grid (`ceil(sqrt(N))` Columns × `307.2 mm` Pitch)

In Bambu Studio (`PartPlateList::update_plate_cols()`), `256 × 256 mm` build plates are arranged on a virtual canvas using **dynamic square-root column wrapping** and an exact **$307.2\text{ mm}$ ($1.2 \times 256.0\text{ mm}$) center-to-center pitch**:

- **Dynamic Column Count ($C$)**: For $N$ total plates in the project, Bambu Studio computes:
  $$C = \lceil \sqrt{N} \rceil \quad (N=1 \Rightarrow 1,\; N \in \{2..4\} \Rightarrow 2,\; N \in \{5..9\} \Rightarrow 3,\; N \in \{10..16\} \Rightarrow 4)$$
- **0-Based Plate Indices $(c, r)$** for 1-based plate index $p \in \{1 \dots N\}$:
  $$c = (p - 1) \bmod C, \qquad r = \lfloor (p - 1) / C \rfloor$$
- **Plate Origin & Center Coordinates**:
  $$X_{\text{origin}} = c \times 307.2, \qquad Y_{\text{origin}} = -r \times 307.2$$
  $$X_{\text{plate}} = 128.0 + c \times 307.2, \qquad Y_{\text{plate}} = 128.0 - r \times 307.2$$

Item placement within Plate $(c, r)$ with local plate offset $(\Delta X, \Delta Y)$:
$$X_{\text{world}} = X_{\text{plate}} + \Delta X, \quad Y_{\text{world}} = Y_{\text{plate}} + \Delta Y, \quad Z_{\text{world}} = 0.0$$

> [!WARNING]
> Never hardcode $C = 4$ columns or a $310\text{ mm}$ pitch! Because Bambu Studio assigns `<item>` transforms to plates by testing which plate's $[X_{\text{origin}}, X_{\text{origin}} + 256] \times [Y_{\text{origin}}, Y_{\text{origin}} + 256]$ box contains the object, using $C = 4$ on a 5-plate project places Plate 4 off-canvas at $X = 1050\text{ mm}$ and drops Plate 5's items onto Plate 4, leaving Plate 5 empty!
>
> **X2D Left-Edge Exclusion Zone**: On the Bambu Lab X2D, local plate $X \in [0, 20.5]\text{ mm}$ ($\Delta X < -107.5\text{ mm}$) is the shaded *"Left nozzle only area"*. Keep parts within local $X \in [22, 254]\text{ mm}$ ($\Delta X \in [-106 + W/2,\; +126 - W/2]$) whenever Auxiliary nozzle compatibility or clean visual margins are desired.
>
> **Headless Bambu Studio CLI Plate Verification (~0.3 s)**:
> ```bash
> /Applications/BambuStudio.app/Contents/MacOS/BambuStudio --camera-view 1 --export-png 0 --outputdir /tmp/plate_check <project.3mf>
> ```
> Exports `plate_1.png .. plate_N.png` directly from Bambu Studio's native C++ plater so you can visually verify zero empty plates and clean bed margins.

---

## 5. Automated Multi-Plate & Single-Part Project Generation Script

Use `.agents/skills/openscad-fdm-modeling/scripts/build_bambu_multiplate_3mf.py` to compile multi-part OpenSCAD exports into a native Bambu Studio project OR upgrade bare single-part OpenSCAD `.3mf` files in-place:

- **Why Bare OpenSCAD `.3mf` Files Must Be Upgraded**:
  In Bambu Studio `02.08.02.61`, `Slic3r::GUI::Plater::priv::load_files` checks `config.option("nozzle_diameter")` **before** checking `is_bbs_3mf`. Because raw `.3mf` files exported directly by OpenSCAD only contain `3D/3dmodel.model` and lack `Metadata/project_settings.config`, opening a bare OpenSCAD `.3mf` triggers the popup `"The 3mf file has invalid config, load geometry data only"`.
- **Upgrade Single-Part `.3mf` Files In-Place (with Project Filaments & Variable Layer Height)**:
  ```bash
  python3 .agents/skills/openscad-fdm-modeling/scripts/build_bambu_multiplate_3mf.py \
    --nozzle-diameter 0.6 \
    --filament "PETG Basic" \
    --filament-color "#4F2C1D" \
    --wall-loops 6 \
    --infill-density 25% \
    --infill-pattern gyroid \
    --brim-type inner_only \
    --brim-width 5 \
    --variable-layer-height \
    --adaptive-quality 0.0 \
    --adaptive-smooth-radius 1 \
    --upgrade-in-place <project_name>/<part>.3mf
  ```

---

## 6. Project Filaments vs. Machine Default Filament (Zero-Popup Rule)

Why did earlier attempts to change the filament preset trigger Bambu Studio's `"The 3mf contains a customized preset ..."` G-code security dialog?
1. **`default_filament_profile` is a Printer-Level Property**:
   In `Metadata/project_settings.config`, `default_filament_profile` must always stay set to the machine's default (`["Bambu PLA Basic @BBL X2D <nozzle> nozzle"]`). Modifying `default_filament_profile` makes Bambu Studio think the **printer definition itself** was modified.
2. **`filament_settings_id` Controls the "Project Filaments" Bar (Top of Prepare Tab)**:
   - You can add one or more Bambu presets (with custom hex colors in `filament_colour` and `filament_multi_colour`) to `filament_settings_id`!
   - **Project Filament Color Slot (`extruder`) vs. Physical X2D Nozzle (`filament_map`)**: In `Metadata/model_settings.config`, `<metadata key="extruder" value="K"/>` on each `<object>` selects the **1-based Project Filament slot** (`1..M`) so each plate/part renders in its true filament color in Bambu Studio. Meanwhile, `"filament_map": ["1", "1", ...]` in `Metadata/project_settings.config` maps each Project Filament slot to physical **Nozzle 1** (Main Left Direct-Drive) or **Nozzle 2** (Aux Right Bowden). For single-color-per-plate multi-plate projects, keep `"filament_map"` all `"1"` while setting each object's `extruder` metadata to `1..M`.
   - **Bambu Lab X2D 0.6 mm & 0.8 mm Nozzle Naming Quirks**: In `/Applications/BambuStudio.app/Contents/Resources/profiles/BBL/filament/`, for the `0.6 mm` nozzle, only `Bambu PLA Basic` has a `0.6 nozzle` suffix (`Bambu PLA Basic @BBL X2D 0.6 nozzle`) — **every other Bambu filament on the X2D** (`Bambu PETG Basic`, `Bambu PETG HF`, `Bambu ABS`, `Bambu ASA`, `Bambu TPU 95A`, `Bambu TPU 95A HF`, `Bambu PAHT-CF`, `Bambu PC`, `Bambu Support For PLA/PETG`, `Bambu PLA Wood`) uses **`Bambu <Material> @BBL X2D`** (with **no** `0.6 nozzle` suffix). Similarly, on the `0.8 mm` nozzle, `Bambu TPU 95A`, `Bambu PPA-CF`, and `Generic` profiles share the unsuffixed `@BBL X2D` preset, while `PLA Basic`, `PETG Basic`, `ABS`, `ASA`, `PC`, `PAHT-CF`, `PETG-CF`, and `PLA-CF` use `@BBL X2D 0.8 nozzle`.
   - **Full Profile Resolution & `different_settings_to_system`**: Every per-filament array in `Metadata/project_settings.config` (`filament_ids`, `filament_type`, `nozzle_temperature`, `hot_plate_temp`, `textured_plate_temp`, `fan_max_speed`, `filament_flow_ratio`, `filament_max_volumetric_speed`, etc.) must match the resolved inheritance tree (`inherits` $\to$ `include` $\to$ `self`) of that preset from `/Applications/BambuStudio.app/Contents/Resources/profiles/BBL/filament/`, and `different_settings_to_system` must contain `[process_diff_keys, "", ..., ""]` (empty string `""` for each filament slot and the machine slot). `build_bambu_multiplate_3mf.py` resolves this automatically via `--filament` and `--filament-color`.

---

## 7. Per-Object Variable Layer Height (`Metadata/layer_heights_profile.txt`)

Bambu Studio stores per-object Variable Layer Height in **`Metadata/layer_heights_profile.txt`** inside the `.3mf` ZIP archive:
```text
object_id=1|0.000000;0.300000;0.300000;0.300000;0.300000;0.213381;0.560000;0.201031;...;20.600000;0.127803
```
- `object_id=<1-based-index>` is the 1-based index of the top-level object in `model.objects`.
- Passing `--variable-layer-height` (with `--adaptive-quality 0.0` for Max Quality and `--adaptive-smooth-radius 1` for `r=1` smoothing) runs Slic3r/BambuStudio's exact C++ adaptive facet-normal algorithm ($h = 1.44 \cdot h_{\text{base}} \sqrt{n_{\sin} / n_{\cos}}$ with max step delta $0.04\,\text{mm}$) followed by 6 passes of detail-weighted Gaussian smoothing ($\sigma = 0.3(r - 1) + 0.8$, weighted by $\sqrt{|h_{\max} - h_j| / (h_{\max} - h_{\min})}$), dropping layer height to `min_layer_height` (`0.12 mm` on a `0.6 mm` nozzle) across threaded/sloped regions while accelerating vertical walls up toward `max_layer_height`.

---

## 8. Native Bambu Studio 3D Assembly View (`<assemble>` / `assemble_transform`)

Bambu Studio's **Assembly View** (`open_assembly_view` / `derive_assemble_model`) lets a single `.3mf` archive keep all parts flat and support-free across multiple **Prepare** plates (`<build><item>` in `3D/3dmodel.model`) while simultaneously storing each object's **3D assembled pose** in `<assemble>` inside `Metadata/model_settings.config`:

- **Separate Printable Objects Requirement**: Any multi-part plate whose sub-parts rotate differently between print orientation and assembled orientation (e.g., Port & Starboard wings, tires, rims, axles) must place each physical piece as its own `<object>` on the plate so each `<object>` has an independent `<assemble_item>`.
  - When splitting a multi-volume OpenSCAD batch export (e.g., `wings_pair` or `white_accents`) into individual connected-component STLs:
    1. Shift each sub-mesh's vertices back by $(-\Delta x_{\text{batch}}, -\Delta y_{\text{batch}}, 0)$ to restore its local OpenSCAD module origin $(0, 0, 0)$.
    2. Preserve the exact Prepare-plate layout by setting each item's plate `"offset"` to:
       $$\text{offset}_{\text{sub}} = \text{offset}_{\text{batch}} + \left(c_{x,\text{sub}} - c_{x,\text{batch}},\; c_{y,\text{sub}} - c_{y,\text{batch}}\right)$$
- **Centered In-Memory Mesh Compensation**: When Bambu Studio loads `3D/Objects/object_K.model`, it centers the `TriangleMesh` around its 3D bounding-box midpoint $\mathbf{c}_{\text{src}} = \frac{1}{2}(\mathbf{v}_{\min} + \mathbf{v}_{\max})$, so in memory $\mathbf{v}_{\text{mem}} = \mathbf{v}_{\text{src}} - \mathbf{c}_{\text{src}}$. To map raw CAD vertices $\mathbf{v}_{\text{src}}$ to assembled CAD coordinates $\mathbf{v}_{\text{asm}} = R \cdot \mathbf{v}_{\text{src}} + \mathbf{t}$, pass `"assemble_transform"` (`4×4` row-major matrix `[[r00, r01, r02, tx], ...]` or `12`-float 3MF string) on each item in the `build_bambu_multiplate_3mf.py` manifest — the script automatically computes $\mathbf{t}_{\text{inst}} = R \cdot \mathbf{c}_{\text{src}} + \mathbf{t}$ and writes `<assemble_item object_id="K" instance_id="0" transform="..." offset="0 0 0" />`.
- **Raw Unshifted STL Rule & Proper Rotation (`det(R) = +1`)**:
  - Always pass **raw unshifted OpenSCAD `.stl` meshes** (not `.3mf` files previously centered in-place by `--upgrade-in-place`) when supplying `"assemble_transform"`, otherwise asymmetric parts (`c_x != 0` or `c_y != 0`) will shift by `(c_x, c_y)` in Assembly View.
  - Keep $\det(R) = +1$ (proper rigid rotation): bake `mirror([1,0,0])` into the left/right STL mesh itself rather than putting a negative-determinant reflection in `"assemble_transform"`.
- **Manifest Item Schema Example**:
  ```json
  {
    "file": "raw_fuselage_front.stl",
    "name": "Front Fuselage Hull",
    "extruder": 1,
    "offset": [-40.0, 0.0],
    "assemble_transform": [
      [1.0,  0.0, 0.0, 128.0],
      [0.0,  0.0, -1.0, 124.0],
      [0.0,  1.0, 0.0,  35.5],
      [0.0,  0.0, 0.0,   1.0]
    ]
  }
  ```
- **Headless Verification (CLI Roundtrip + 4-Angle Shaded Z-Buffer Render)**:
  Because `BambuStudio --export-png 0` only renders flat Prepare plates, verify Assembly View alignment directly from the `.3mf` archive using:
  ```bash
  python3 .agents/skills/openscad-fdm-modeling/scripts/render_3mf_assembly_view.py \
    <project_name>/<complete_project>.3mf \
    <project_name>/previews/preview_bambu_assembly_view.png
  ```

---

## 9. Prime-Tower Clearance (`No Sparse Layers`), VLH Constraints, X2D Flush Matrix & Headless Slice Validation

### A. Intelligent `"No Sparse Layers"` (`wipe_tower_no_sparse_layers`)
Enabling `wipe_tower_no_sparse_layers = "1"` skips prime-tower extrusion on monochrome Z-layers, saving print time and purge filament — **but** because the toolhead descends to a shorter compacted tower on later color swaps, Bambu Studio enforces strict gantry/shroud clearance checks across the entire `.3mf`:
- **Global Scalar Rule**: `wipe_tower_no_sparse_layers` is a single global flag in `project_settings.config`, not per-plate. `--no-sparse-layers auto` enables `"1"` **only** when **every** multi-color plate passes all safety gates (otherwise safely falls back to `"0"`):
  1. **Real Monochrome Savings**: At least one multi-color plate has `>= 3.0 mm` of monochrome Z-span (below the 2nd filament's start or above its end).
  2. **Mode Compatibility**: Incompatible with Smooth Timelapse (`timelapse_type = "1"`) and `print_sequence = "by object"`.
  3. **X2D Toolhead & Gantry-Rod Clearance Envelope**:
     - `extruder_clearance_max_radius = 60 mm` (radial toolhead shroud halo around the rear-right prime tower at default `wipe_tower_x = 165`, `wipe_tower_y = 210.235`, `prime_tower_width = 35 mm`).
     - `extruder_clearance_height_to_rod = 32.8 mm` and `extruder_clearance_dist_to_rod = 33 mm` (never place the prime tower in front of taller objects where the X-gantry rod could collide during descent).
     - `extruder_clearance_height_to_lid = 133 mm` and X2D left-nozzle-only exclusion strip `X < 20.5 mm` (`keep X_min >= 22 mm`).
     - When a multi-color plate's objects sit inside the rear prime tower's exclusion halo, `build_bambu_multiplate_3mf.py` shifts that plate's items rigidly forward (`-Y`) if they still fit with `>= 16 mm` front bed margin; if the model is too tall or too wide in XY, `--no-sparse-layers auto` falls back cleanly to `"0"`.

### B. Variable Layer Height + Prime Tower Multi-Object Constraint
Bambu Studio requires **all objects sharing a multi-color prime tower on the same plate to have uniform layer heights**. Single-object multi-color plates (including multi-part `subparts` inside one `<object>`) work cleanly with Variable Layer Height (`Metadata/layer_heights_profile.txt`), whereas multi-color plates with `>= 2` distinct top-level `<object>` items must omit differing per-object VLH profiles (`build_bambu_multiplate_3mf.py` guards this automatically).

### C. X2D Dual-Nozzle Flush Matrix (`2 × N × N`) & Tower Array Sizing
- On the dual-nozzle Bambu Lab X2D, `flush_volumes_matrix` stores two `N × N` matrices (Standard + High-Flow `nozzle_flush_dataset` modes) — exact length **`2 * N * N`** (`"0"` on diagonals, e.g. `"280"` off-diagonals) — and `flush_volumes_vector` has length **`2 * N`**. Leaving the 2-element `["0", "0"]` template default on an $N \ge 2$ filament project causes Bambu Studio CLI slicing to fail with `"Flush volumes matrix do not match to the correct size!"`.
- Ensure `wipe_tower_x` and `wipe_tower_y` have at least `max(8, num_plates)` entries.

### D. Headless Bambu Studio CLI Slice Oracle
`audit_fdm_project.py` automatically runs Bambu Studio's real C++ validator/slicer on every multi-color plate when installed:
```bash
/Applications/BambuStudio.app/Contents/MacOS/BambuStudio --slice <plate_id> --outputdir /tmp/slice_check <project.3mf>
```
Any non-zero exit code (such as `"No sparse layers"` collision, VLH prime-tower mismatch, or flush-matrix size mismatch) is flagged as a `CRITICAL` audit failure.
