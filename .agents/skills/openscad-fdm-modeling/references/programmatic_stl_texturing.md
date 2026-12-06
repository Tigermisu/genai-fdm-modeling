# Programmatic 3D Surface Texturing (`stlTexturizer` / BumpMesh)

> [!IMPORTANT]
> **Full `.3mf` & Multi-Surface Texturing Skill Available**: Whenever applying wood grain, leather, knurling, stone, or heightmap displacement to an existing Bambu Studio `.3mf` archive or multi-surface `.stl` model (preserving flat `Z = 0` bottoms, untouched slicer settings, negative cutouts, and MMU painted sub-parts), load the dedicated sibling skill **[`fdm-surface-texturing`](../../fdm-surface-texturing/SKILL.md)** and use its bundled [`inspect_3mf_project.mjs`](../../fdm-surface-texturing/scripts/inspect_3mf_project.mjs), [`verify_3mf_preservation.mjs`](../../fdm-surface-texturing/scripts/verify_3mf_preservation.mjs), and [`texture_3mf_template.mjs`](../../fdm-surface-texturing/examples/texture_3mf_template.mjs) scripts.

This reference summarizes geometric masking rules, planked joinery UV continuity, and headless `stlTexturizer` (`mcp/lib/*` + `js/*`) usage for single-surface OpenSCAD-exported `.stl` tiles.

---

## 1. Core Pitfalls & Mandatory Safeguards

### A. Restoring True CAD Coordinates After `loadModel()` (`originOffset`)
`stlTexturizer`'s `loadModel()` (`parseModelBuffer()`) automatically centers the mesh bounding box at `(0, 0, 0)` and returns `originOffset = { x, y, z }`.
- **Why it matters:** On asymmetric parts (e.g., an interlocking tile with a protruding $+2.2\text{ mm}$ male dovetail tongue on $+X$), centering the bounding box shifts all $(x, y, z)$ coordinates by half the tongue width ($+1.1\text{ mm}$).
- **Rule:** Immediately restore the original OpenSCAD coordinate frame before computing spatial masks or UV coordinates:
  ```js
  const { geometry: rawGeom, originOffset } = loadModel(stlBuffer, 'part.stl');
  rawGeom.translate(originOffset.x, originOffset.y, originOffset.z);
  ```

---

### B. Protecting Functional Geometry in `subdivide()` AND `regularizeMesh()`
Setting the displacement amplitude to `0` on functional surfaces (dovetail tongues/sockets, screw bosses, mating ledges, $Z=0$ build-plate faces, or curved cutouts) is **not sufficient** if `subdivide()` and `regularizeMesh()` run globally across the mesh:
- **What goes wrong:**
  1. When `faceWeights` is `null`, `subdivide()` splits long functional rails into thousands of high-aspect-ratio triangles.
  2. `regularizeMesh()` defaults to `sharpEdgeCos = Math.cos(30°)` and `maxNormalDeltaCos = Math.cos(15°)` / `aggressiveNormalDeltaCos = Math.cos(25°)`. Any functional feature with crease angles $< 30^\circ$ (such as a $15^\circ$ dovetail undercut, a $28^\circ$ overhang roof bevel, or $5^\circ$ cylinder facets) is **not** frozen by default and gets collapsed across creases, visibly rippling and warping functional walls.
- **The 3-Part Fix:**
  1. **Pre-Subdivision `faceWeights` (`Float32Array`):** Before calling `subdivide()`, assign `1.0` (excluded) to every vertex of any triangle that has **any** vertex outside the cosmetic target surface (e.g., $z < z_{\text{top}} - 0.005$), and `0.0` (included) only to triangles lying strictly on the target surface.
  2. **Thread `excludeWeight` to Pass 2:** After `regularizeMesh()`, pass `reg.geometry.attributes.excludeWeight?.array || null` into the second `subdivide()` call so functional faces stay un-subdivided.
  3. **Lock `regularizeMesh()` Crease Angles:** Pass `sharpEdgeCos: Math.cos((1.0 * Math.PI) / 180)` and `maxNormalDeltaCos: Math.cos((0.05 * Math.PI) / 180)` into `regularizeMesh()` so only coplanar cosmetic triangles are flipped/collapsed.

---

### C. Guaranteeing `watertight: true` on Non-Indexed STL Triangle Soup
`loadModel()` returns non-indexed triangle soup (`geom.index === null`), where every triangle owns 3 unshared vertices.
- **Why meshes tear open:** If vertex displacement depends on per-face normals or discontinuous step thresholds, two triangles sharing an edge will displace their coincident vertices by different amounts, creating open boundary cracks and non-manifold edges.
- **Rule:** Make displacement a **purely continuous function of 3D vertex position $(x, y, z)$** using smooth `smoothstep(edge0, edge1, val)` ramps that evaluate to `0.0` at every boundary edge of the textured region. Coincident vertices at identical $(x, y, z)$ coordinates then receive identical $(\Delta x, \Delta y, \Delta z)$ shifts, preserving 100% watertight manifold topology.
- **Verification:** Always validate the exported STL buffer using `inspectMeshAt(outBuffer)` and assert `stats.watertight === true` and `stats.warnings.length === 0`.

---

### D. OpenSCAD Pre-Subdivision Mesh Hygiene
Before running `stlTexturizer`, ensure the OpenSCAD boolean output does not contain near-degenerate slivers:
1. **No Grazing Tangent Slivers ($\le 10\,\mu\text{m}$):** Avoid placing curved cutout boundaries within $10\,\mu\text{m}$ of a V-groove lip. A $5\,\mu\text{m}$ needle triangle subdivided 6 times produces vertices separated by $< 10\,\mu\text{m}$, which merge inside `subdivide()`'s `QuantizedPointMap(1e5)` and create non-manifold edges.
2. **Avoid Collinear Groove-Chamfer Exits:** When 3 or more identical-depth V-grooves exit a sloped perimeter chamfer at the exact same $Z$ height, CGAL's ear-clipping triangulator can connect the 3 collinear apex vertices into a zero-area triangle (`area = 0`), which `stlLoader.js` deletes on import (leaving 3 open edges). Stagger internal groove depths by $0.02\text{ mm}$ (e.g., `0.08 mm` vs. `0.10 mm`) to break collinearity.

---

## 2. Reference Headless Pipeline (`apply_texture.mjs`)

```js
import { readFileSync, writeFileSync } from 'node:fs';
import '../stlTexturizer/mcp/lib/bootstrap.mjs'; // MUST precede js/* imports
import { parseModelBuffer } from '../stlTexturizer/js/stlLoader.js';
import { subdivide } from '../stlTexturizer/js/subdivision.js';
import { regularizeMesh } from '../stlTexturizer/js/regularize.js';
import { buildSTLBytes } from '../stlTexturizer/js/exporter.js';
import { validateMeshAt } from '../stlTexturizer/mcp/lib/pipeline.mjs';

function smoothstep(edge0, edge1, x) {
  const t = Math.max(0.0, Math.min(1.0, (x - edge0) / (edge1 - edge0)));
  return t * t * (3.0 - 2.0 * t);
}

export async function textureTopSurface({ inputStl, outputStl, topZ = 4.0, refineLength = 0.65, sampleDisplacement }) {
  const stlBuf = readFileSync(inputStl);
  const { geometry: rawGeom, originOffset } = parseModelBuffer(
    stlBuf.buffer.slice(stlBuf.byteOffset, stlBuf.byteOffset + stlBuf.byteLength),
    'stl'
  );

  // 1. Keep XY centered near (0, 0) during subdivide/regularize so Float32 ULP stays < 1e-5 mm,
  //    and restore Z to exact OpenSCAD coordinates:
  rawGeom.translate(0, 0, originOffset.z);

  // 2. Build faceWeights: 1.0 = exclude functional geometry, 0.0 = subdivide top surface only
  const rawPos = rawGeom.attributes.position.array;
  const rawVertCount = rawGeom.attributes.position.count;
  const faceWeights = new Float32Array(rawVertCount);
  for (let i = 0; i < rawVertCount; i += 3) {
    const z0 = rawPos[i * 3 + 2];
    const z1 = rawPos[(i + 1) * 3 + 2];
    const z2 = rawPos[(i + 2) * 3 + 2];
    const isTopFace = z0 >= topZ - 0.005 && z1 >= topZ - 0.005 && z2 >= topZ - 0.005;
    const w = isTopFace ? 0.0 : 1.0;
    faceWeights[i] = w;
    faceWeights[i + 1] = w;
    faceWeights[i + 2] = w;
  }

  // 3. Coarse Subdivide -> Crease-Locked Regularize (1 deg creases) -> Fine Subdivide
  const sub1 = await subdivide(rawGeom, refineLength * 1.6, null, faceWeights, { fast: false });
  const reg = regularizeMesh(
    sub1.geometry,
    new Int32Array(sub1.geometry.attributes.position.count / 3),
    refineLength * 1.6,
    {
      sharpEdgeCos: Math.cos((1.0 * Math.PI) / 180),
      maxNormalDeltaCos: Math.cos((0.05 * Math.PI) / 180),
      aggressiveNormalDeltaCos: Math.cos((0.05 * Math.PI) / 180),
    }
  );
  sub1.geometry.dispose();
  const regWeights = reg.geometry.attributes.excludeWeight?.array || null;
  const sub2 = await subdivide(reg.geometry, refineLength, null, regWeights, { fast: false });
  reg.geometry.dispose();
  const geom = sub2.geometry;

  // 4. Restore true XY OpenSCAD coordinates and apply continuous position-based displacement on topZ
  geom.translate(originOffset.x, originOffset.y, 0);
  const posAttr = geom.attributes.position;
  const pos = posAttr.array;
  for (let i = 0; i < posAttr.count; i++) {
    const idx = i * 3;
    const vx = pos[idx];
    const vy = pos[idx + 1];
    const vz = pos[idx + 2];
    if (vz < topZ - 0.02) continue;

    const topMask = smoothstep(topZ - 0.02, topZ - 0.002, vz);
    pos[idx + 2] = vz + sampleDisplacement(vx, vy, vz) * topMask;
  }
  posAttr.needsUpdate = true;
  geom.computeVertexNormals();

  // 5. Export binary STL and verify manifold watertightness
  writeFileSync(outputStl, buildSTLBytes(geom));
  const stats = await validateMeshAt(outputStl);
  if (!stats.watertight) {
    throw new Error(`Non-manifold output on ${outputStl}: ${JSON.stringify(stats)}`);
  }
}
```

---

## 3. Planked / Tiled Joinery UV Continuity

- **Per-Plank & Per-Sub-Column Aperiodic UV Offsets:**
  In real wood joinery, each slat is a separate piece of lumber so cathedral grain arches reset at every V-groove. Compute `plank_index = Math.floor(v_mm / plank_pitch)` and shift $(u, v)$ by incommensurable offsets per plank and per column:
  ```js
  const plankIndex = Math.floor((v_mm + 1e-4) / plankPitch);
  const uOffset = u_mm + plankIndex * 112.87 + subCol * 71.31;
  const vOffset = v_mm + plankIndex * 37.93 + subCol * 29.71;
  ```
- **Symmetric V-Groove Phase Across Columns & Rows:**
  For chevron columns of width $W$, angle $\pm\theta$, and vertical pitch $P_y = p / \cos(\theta)$:
  - Odd columns ($-\theta$, `\`): $y_{\text{offset}}(c) = 0$
  - Even columns ($+\theta$, `/`): $y_{\text{offset}}(c) = +\tan(\theta)\cdot W$ (so at the seam $x = W$, $y = k P_y + \tan(\theta)W - \tan(\theta)W = k P_y$, meeting the odd column's $y = k P_y$ at a $0.000\text{ mm}$ V-apex).
  - Multi-row grids: add `row_idx * H` to the local $Y$ coordinate in both OpenSCAD and the UV mapper, or choose tile height $H = N \cdot P_y$ as an exact integer multiple of $P_y$ so a single tile is 4-way periodic.
