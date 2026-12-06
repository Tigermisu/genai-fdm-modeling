# Architecture, Numerical Safeguards & Gotchas: In-Place `.3mf` Surface Texturing

This reference documents the subtle geometric, numerical, and XML pitfalls encountered when applying high-density 3D surface displacement to multi-plate Bambu Studio Production Extension `.3mf` archives, together with their exact root causes and verified solutions.

---

## 1. Bambu Studio Production Extension `.3mf` Coordinate Hierarchy

A saved Bambu Studio `.3mf` archive splits object placement across two XML files:
1. **`3D/3dmodel.model`**:
   - `<resources><object id="P" type="model"><components>` lists `<component p:path="/3D/Objects/object_K.model" objectid="C" transform="..."/>` (`M_comp`).
   - `<build><item objectid="P" transform="..." printable="1"/>` places parent assembly `P` on the global multi-plate canvas (`M_item`).
2. **`3D/Objects/object_K.model`**:
   - Stores raw `<object id="C"><mesh><vertices><triangles>` coordinates (often exported from CAD in **centimeters**, so `M_comp` contains a `10×` scale `10 0 0 0 10 0 0 0 10 ...` and/or `90°` axis rotations!).

### Mandatory Transform Rule
True physical world coordinates (in millimeters, with the print bed at `Z = 0.00000`) are:
$$\mathbf{p}_{\text{world}} = M_{\text{item}} \cdot M_{\text{comp}} \cdot \mathbf{p}_{\text{local}}$$

- **Always evaluate `Z = 0` exclusions, spatial masks (`boxSDF`), and physical-mm triplanar UVs in World Space (`\mathbf{p}_{\text{world}}`)**.
- After displacement, map vertices back into the target component's local frame via $M_{\text{keep,world}}^{-1} = (M_{\text{item}} \cdot M_{\text{keep,comp}})^{-1}$.
- Check $\det(M_{\text{keep,world}}^{-1})$: if negative (reflection transform), swap `v2 ↔ v3` (`[i0, i2, i1]`) so 3MF counter-clockwise outward winding is preserved.
- Verify round-trip matrix accuracy (`p.distanceTo(p.clone().applyMatrix4(mInv).applyMatrix4(mWorld)) < 1e-9`) before writing vertices.

---

## 2. Overlapping `normal_part` Solids & The 3 Manifold Union Gotchas

CAD models imported into Bambu Studio frequently decompose a single tray into multiple overlapping `subtype="normal_part"` meshes (e.g., curved chip/coin scoop inserts `curve2.obj` sitting `0.10 mm` inside a rectangular outer frame `money box.obj`, or walls + separate floor slab `bottom 1.obj`).
- **Why you cannot texture them separately**: Displacing an outer wall inward by `-0.05 mm` and an inner cap outward by `+0.17 mm` causes internal faces `0.10 mm` behind the wall to punch right through the exterior, while coplanar exterior walls develop visible seams.
- **Fix**: Boolean-union overlapping `normal_part` solids in World Space via OpenSCAD 2025.03 Manifold (`http://localhost:3000/api/render`), store the unified mesh into the unrotated diagonal-transform component (`keepCompOid`), and remove the redundant fragment (`removeCompOid`).

### Gotcha A: OpenSCAD `polyhedron()` Clockwise Winding Inversion
- **3MF / STL / Three.js convention**: Counter-clockwise (`CCW`) vertex order when viewed from outside (`signedVolume6 > 0`).
- **OpenSCAD `polyhedron()` convention**: **Clockwise (`CW`)** vertex order when viewed from outside!
- Passing `[a, b, c]` directly from 3MF into `polyhedron()` inverts face normals and produces corrupted/inside-out boolean output.
- **Exact Fix**: Compute $6V = \sum \mathbf{a} \cdot (\mathbf{b} \times \mathbf{c})$. Whenever $6V > 0$, emit `[a, c, b]` in `polyhedron(faces=...)`.

### Gotcha B: Never Snap Internal Curve Coordinates (`Outer-Bounds-Only Snap`)
- Adjacent CAD sub-parts sometimes drift by `~6–7 µm` (e.g., `tray.obj` at `Z = [0.0069..22.0069]` vs. `curves.obj` at `Z = [0.0000..22.0138]`).
- If you quantize and snap internal axis coordinates within `0.012 mm`, densely tessellated curved scoops (whose adjacent vertices differ by `0.010 mm` in X or Z) collapse onto each other, creating folded/non-manifold triangles *before* the boolean union!
- **Exact Fix**: Compute the 6 outer assembly bounding planes (`[minX, maxX]`, `[minY, maxY]`, `[0.0, maxZ]`) across all parts being unioned and **only** snap coordinates within `0.008 mm` of those 6 outer planes.

### Gotcha C: Never Parse Manifold `binstl` Output via `stlLoader.js`'s `parseModelBuffer()`
- Manifold boolean unions along near-coplanar CAD boundaries legitimately emit tiny watertightstitching triangles (`area ~ 1e-13`).
- `stlTexturizer/js/stlLoader.js`'s `parseModelBuffer()` deletes triangles below its internal degenerate-area threshold (`degenerateCount > 0`), punching open holes (`48` missing faces on a 10-slot chip tray!).
- **Exact Fix**: Center XY around `(0, 0)` before calling `/api/render` (`format: 'binstl', binary: true`), and read the 50-byte IEEE-754 binary STL records directly with `DataView` (`84 + t * 50 + 12`) so **zero** Manifold triangles are discarded.

---

## 3. The `Float32Array` ULP Trap at Multi-Plate Coordinates (`QuantizedPointMap(1e5)`)

In multi-plate Bambu Studio `.3mf` files, Plate 2 sits around `X ≈ 450–560 mm`.
- Inside `stlTexturizer`, `THREE.BufferGeometry` stores vertex positions in `Float32Array`, while `subdivide()` and `regularizeMesh()` weld shared vertices using `QuantizedPointMap(1e5)` (`10 nm = 1e-5 mm` grid cells).
- At $X = 486\text{ mm}$, 1 IEEE-754 `float32` ULP is:
  $$\text{ulp}(486.0) = 512 \times 2^{-23} \approx 6.10 \times 10^{-5}\text{ mm} = 6.1\text{ grid cells at } 10^5!$$
- Subdividing directly in multi-plate world coordinates causes identical edge midpoints rounded in `float32` to land 1–6 grid cells apart in `QuantizedPointMap(1e5)`, tearing the mesh into hundreds of non-manifold shells!

### Exact Fix
1. Center `baseGeom` in XY around its own bounding-box midpoint `(cxOff, cyOff, 0)` (`baseGeom.translate(-cxOff, -cyOff, 0)`) **before** `subdivide()` and `regularizeMesh()`. Keep `Z` unshifted (`[0..maxZ]`). Now $|x|, |y| \le 120\text{ mm}$, keeping `float32` ULP $< 7.6 \times 10^{-6}\text{ mm} < 10^{-5}\text{ mm}$.
2. Deduplicate `sub2` at `QuantizedPointMap(1e5)` while still in XY-centered space, and immediately reconstruct `Float64Array` world coordinates:
   ```js
   uxArr[id] = lx + cxOff;
   uyArr[id] = ly + cyOff;
   uzArr[id] = lz;
   ```
3. Perform all normal accumulation, CSR neighbor smoothing, spatial masking, triplanar UV sampling, displacement, and 3MF local-space inversion in **`Float64Array`** using the exact Step-3 `vertexId` topology—never re-welding through `Float32` afterward!

---

## 4. Exact Half-Edge Manifold Verification vs. `buildAdjacency(1e4)` False Positives

- `stlTexturizer/js/exclusion.js`'s `buildAdjacency()` welds vertices at `QUANT = 1e4` (`0.0001 mm = 100 nm`). On dense curved fillets after 2-pass subdivision, valid adjacent vertices `< 100 nm` apart collide into the same `1e4` cell inside `buildAdjacency()`, turning `{A, B, C}` into `{A, A, C}` and pushing edge `(A, C)` twice from the same triangle (`nonManifoldEdgeCount++`), even when the actual indexed `<mesh>` satisfies $2V - 4 = F$ with `0` defects!
- **Exact Fix (`verifyIndexedManifold`)**: Verify the actual indexed `<mesh>` `(vCount, indexedTrisFlat, triCount)` directly by encoding every directed half-edge $(u \to v)$ into a `Float64Array(3 * triCount)`:
  $$\text{key}(u, v) = \begin{cases} 2(u \cdot V + v) & u < v \\ 2(v \cdot V + u) + 1 & u > v \end{cases}$$
  (exact in IEEE-754 `float64` up to $V = 4.7 \times 10^7$ since $2V^2 < 2^{53}$). Calling native `.sort()` checks every undirected edge in one zero-GC linear scan (`mult === 1` → open edge; `mult !== 2 || he[k] === he[k+1]` → non-manifold or reversed winding) in ~120 ms for 2.5M half-edges.

---

## 5. Protecting Negative Modifiers (`24 µm` Bridged-Skin Trap), Painted Text & Bottoms

1. **Negative Volume Modifiers (`subtype="negative_part"`)**:
   - Designers often model negative slot cutouts with their top face barely clearing the host tray's top (`+0.024 mm` on `Ready_Set_Bet_New_Insert.3mf`!).
   - If `+0.17 mm` wood grain bumps rise above `Z_neg_max`, Bambu Studio's boolean subtraction leaves a thin floating skin bridging over the slot!
   - Always check `Z_neg_max - Z_host_max` (automated by `inspect_3mf_project.mjs`) and apply `smoothstep(0.15, 0.90, boxSDF(wx, wy, wz, ...))` around any close `negative_part`.
2. **Vertex Normals Near `Z = 0`**:
   - Exclude `Z = 0` bottom triangles (`z ≤ 0.015 && fnz < -0.9`) when accumulating area-weighted smooth displacement normals (`snx, sny, snz`) so perimeter vertices near the bed have purely horizontal normals (`snz = 0`) and never push downward below `Z = 0`.

---

## 6. Surgical `Metadata/model_settings.config` & XML Patching Rules

When unioning two `normal_part` components (`removeCompOid` merged into `keepCompOid`) inside `<object id="P">`:
1. **`3D/Objects/object_K.model`**: Replace `<mesh>...</mesh>` inside `<object id="keepCompOid">` using `4096`-line batched string chunks; slice out `<object id="removeCompOid">...</object>\r?\n?`.
2. **`3D/3dmodel.model`**: Slice out the `<component ... objectid="removeCompOid" .../>\r?\n?` line inside `<object id="P">`.
   - **Regex Gotcha**: Never write `new RegExp('objectid="' + id + '"\\b')`! The character after `id` is `"` (non-word) followed by whitespace (also non-word), so `\b` **never matches** and leaves a dangling `<component>`! Always use `indexOf` + explicit existence assertions.
3. **`Metadata/model_settings.config`**:
   - Note that Bambu Studio writes `model_settings.config` with `\r\n` (CRLF) line endings.
   - Slice out `<part id="removeCompOid" ...>...</part>\r?\n?`.
   - Update `<assemble_item object_id="P" volume_id="0" transform="..."/>` to `keepCompOid`'s original `<component transform="...">`, and remove `<assemble_item object_id="P" volume_id="1" .../>` (note: `negative_part` components do not consume `<assemble_item volume_id>` entries when only 1 `normal_part` + 1 `negative_part` remain).
   - Update `<mesh_stat face_count="..."/>` inside `<part id="keepCompOid">` and `<metadata face_count="..."/>` inside `<object id="P">`'s header (summing any untouched `normal_part` face counts such as `text.obj`, while excluding `negative_part` face counts, matching Bambu Studio's convention).

---

## 7. V8 Memory Scaling & macOS Sandbox Notes

- **V8 Heap**: Multi-object `.3mf` archives with `1.5M–2.5M` total triangles exceed Node's default ~4 GB heap if JS `[x, y, z]` tuple arrays are allocated per vertex. Always use flat `Float64Array` / `Uint32Array` buffers and run Node with `--max-old-space-size=8192`.
- **macOS Terminal Sandbox**: If sandboxed commands fail with `sandbox configuration error: readwrite /private/tmp/*: globs not supported`, run single-purpose commands with `BypassSandbox: true` per terminal execution rules.
