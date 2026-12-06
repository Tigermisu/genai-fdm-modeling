#!/usr/bin/env node
/**
 * texture_3mf_template.mjs
 *
 * Reusable ES module & template for applying watertight 3D heightmap displacement
 * (wood grain, leather, knurling, stone, or custom relief) in-place to Bambu Studio
 * .3mf projects and .stl meshes.
 *
 * Import directly into `<project_name>/apply_texture.mjs`:
 *   import {
 *     boxSDF, smoothstep, buildHybridWoodHeightmap, loadSingleHeightmap,
 *     processBambu3mfTasks, textureWorldGeometry
 *   } from '../.agents/skills/fdm-surface-texturing/examples/texture_3mf_template.mjs';
 */

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

import '../../../../stlTexturizer/mcp/lib/bootstrap.mjs';
import { THREE } from '../../../../stlTexturizer/js/threeCompat.js';
import { QuantizedPointMap } from '../../../../stlTexturizer/js/meshIndex.js';
import { subdivide } from '../../../../stlTexturizer/js/subdivision.js';
import { regularizeMesh } from '../../../../stlTexturizer/js/regularize.js';
import { buildSTLBytes } from '../../../../stlTexturizer/js/exporter.js';
import { loadTextureImageData } from '../../../../stlTexturizer/mcp/lib/textures.mjs';
import { getCubicBlendWeights } from '../../../../stlTexturizer/js/mapping.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '../../../..');
const req = createRequire(path.join(REPO_ROOT, 'stlTexturizer/package.json'));
export const { unzipSync, zipSync } = req('fflate');

export function smoothstep(edge0, edge1, x) {
  const t = Math.max(0.0, Math.min(1.0, (x - edge0) / (edge1 - edge0)));
  return t * t * (3.0 - 2.0 * t);
}

/**
 * Signed Euclidean distance (mm) to an axis-aligned 3D box (<= 0 inside, > 0 outside).
 * Use with `smoothstep(0.15, 0.90, boxSDF(...))` to mask texture bumps around negative cutouts.
 */
export function boxSDF(x, y, z, minX, maxX, minY, maxY, minZ, maxZ) {
  const cx = (minX + maxX) * 0.5;
  const cy = (minY + maxY) * 0.5;
  const cz = (minZ + maxZ) * 0.5;
  const hx = (maxX - minX) * 0.5;
  const hy = (maxY - minY) * 0.5;
  const hz = (maxZ - minZ) * 0.5;
  const qx = Math.abs(x - cx) - hx;
  const qy = Math.abs(y - cy) - hy;
  const qz = Math.abs(z - cz) - hz;
  const outDist = Math.hypot(Math.max(qx, 0.0), Math.max(qy, 0.0), Math.max(qz, 0.0));
  const inDist = Math.min(Math.max(qx, qy, qz), 0.0);
  return outDist + inDist;
}

export function parse3MFTransform(str) {
  const v = str.trim().split(/\s+/).map(Number);
  if (v.length !== 12 || v.some((n) => !Number.isFinite(n))) {
    throw new Error(`Invalid 3MF transform: "${str}"`);
  }
  const m = new THREE.Matrix4();
  m.set(
    v[0], v[3], v[6], v[9],
    v[1], v[4], v[7], v[10],
    v[2], v[5], v[8], v[11],
    0,    0,    0,    1
  );
  return m;
}

export function extractObjectFromModelXml(xmlText, objectId) {
  const tagNeedle = `<object id="${objectId}"`;
  const tagIdx = xmlText.indexOf(tagNeedle);
  if (tagIdx === -1) throw new Error(`Could not find <object id="${objectId}"> in model XML.`);
  let lineStart = tagIdx;
  while (lineStart > 0 && (xmlText[lineStart - 1] === ' ' || xmlText[lineStart - 1] === '\t')) lineStart--;
  const closeNeedle = '</object>';
  const closeIdx = xmlText.indexOf(closeNeedle, tagIdx);
  if (closeIdx === -1) throw new Error(`Unclosed <object id="${objectId}"> in model XML.`);
  const block = xmlText.slice(lineStart, closeIdx + closeNeedle.length);

  const verts = [];
  const vertRe = /<vertex\s+x="([^"]+)"\s+y="([^"]+)"\s+z="([^"]+)"\s*\/>/g;
  let vm;
  while ((vm = vertRe.exec(block)) !== null) {
    verts.push([parseFloat(vm[1]), parseFloat(vm[2]), parseFloat(vm[3])]);
  }
  const tris = [];
  const triRe = /<triangle\s+v1="(\d+)"\s+v2="(\d+)"\s+v3="(\d+)"[^>]*\/>/g;
  let tm;
  while ((tm = triRe.exec(block)) !== null) {
    tris.push([parseInt(tm[1], 10), parseInt(tm[2], 10), parseInt(tm[3], 10)]);
  }
  return { block, verts, tris };
}

export function replaceMeshInObjectBlock(objectBlock, localVertsFlat, vertCount, indexedTrisFlat, triCount) {
  const chunks = ['   <mesh>\n    <vertices>\n'];
  const BATCH = 4096;
  for (let i = 0; i < vertCount; i += BATCH) {
    const end = Math.min(vertCount, i + BATCH);
    let s = '';
    for (let j = i; j < end; j++) {
      const b = j * 3;
      s += `     <vertex x="${localVertsFlat[b].toFixed(8)}" y="${localVertsFlat[b + 1].toFixed(8)}" z="${localVertsFlat[b + 2].toFixed(8)}"/>\n`;
    }
    chunks.push(s);
  }
  chunks.push('    </vertices>\n    <triangles>\n');
  for (let i = 0; i < triCount; i += BATCH) {
    const end = Math.min(triCount, i + BATCH);
    let s = '';
    for (let j = i; j < end; j++) {
      const b = j * 3;
      s += `     <triangle v1="${indexedTrisFlat[b]}" v2="${indexedTrisFlat[b + 1]}" v3="${indexedTrisFlat[b + 2]}"/>\n`;
    }
    chunks.push(s);
  }
  chunks.push('    </triangles>\n   </mesh>');

  const mStart = objectBlock.indexOf('<mesh>');
  let lineStart = mStart;
  while (lineStart > 0 && (objectBlock[lineStart - 1] === ' ' || objectBlock[lineStart - 1] === '\t')) lineStart--;
  const mEnd = objectBlock.indexOf('</mesh>', mStart);
  if (mStart === -1 || mEnd === -1) throw new Error('Could not locate <mesh>...</mesh> in object block.');
  return objectBlock.slice(0, lineStart) + chunks.join('') + objectBlock.slice(mEnd + '</mesh>'.length);
}

export function transformVertices(verts, matrix) {
  const p = new THREE.Vector3();
  return verts.map(([x, y, z]) => {
    p.set(x, y, z).applyMatrix4(matrix);
    return [p.x, p.y, p.z];
  });
}

export function computeSignedVolume6(verts, tris) {
  let vol6 = 0.0;
  for (let i = 0; i < tris.length; i++) {
    const [ia, ib, ic] = tris[i];
    const a = verts[ia], b = verts[ib], c = verts[ic];
    vol6 +=
      a[0] * (b[1] * c[2] - b[2] * c[1]) -
      a[1] * (b[0] * c[2] - b[2] * c[0]) +
      a[2] * (b[0] * c[1] - b[1] * c[0]);
  }
  return vol6;
}

/**
 * Snap ONLY vertices within `tolMm` (0.008 mm) of the 6 outer assembly bounding planes
 * ([minX, maxX], [minY, maxY], [0.0, maxZ]) — never internal curve vertices!
 */
export function snapToAssemblyOuterBounds(rawPartsWorld, tolMm = 0.008) {
  let minX = Infinity, maxX = -Infinity;
  let minY = Infinity, maxY = -Infinity;
  let minZ = Infinity, maxZ = -Infinity;
  for (const p of rawPartsWorld) {
    for (const [x, y, z] of p.verts) {
      if (x < minX) minX = x; if (x > maxX) maxX = x;
      if (y < minY) minY = y; if (y > maxY) maxY = y;
      if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
    }
  }
  const targetMinZ = Math.abs(minZ) <= 0.02 ? 0.0 : minZ;
  const xPlanes = [minX, maxX];
  const yPlanes = [minY, maxY];
  const zPlanes = [targetMinZ, maxZ];

  return rawPartsWorld.map((p) => ({
    cid: p.cid,
    tris: p.tris,
    verts: p.verts.map(([x, y, z]) => {
      let sx = x, sy = y, sz = z;
      for (const rx of xPlanes) if (Math.abs(sx - rx) <= tolMm) { sx = rx; break; }
      for (const ry of yPlanes) if (Math.abs(sy - ry) <= tolMm) { sy = ry; break; }
      for (const rz of zPlanes) if (Math.abs(sz - rz) <= tolMm) { sz = rz; break; }
      return [sx, sy, sz];
    }),
  }));
}

/**
 * Parse raw 50-byte IEEE-754 binary STL records directly without dropping micro-triangles.
 */
export function parseRawBinarySTL(arrayBuffer, offsetX = 0.0, offsetY = 0.0, offsetZ = 0.0) {
  const dv = new DataView(arrayBuffer);
  const triCount = dv.getUint32(80, true);
  const pos = new Float32Array(triCount * 9);
  for (let t = 0; t < triCount; t++) {
    const rec = 84 + t * 50 + 12;
    const b = t * 9;
    for (let k = 0; k < 3; k++) {
      const vx = dv.getFloat32(rec + k * 12, true) + offsetX;
      const vy = dv.getFloat32(rec + k * 12 + 4, true) + offsetY;
      let vz = dv.getFloat32(rec + k * 12 + 8, true) + offsetZ;
      if (Math.abs(vz) < 5e-4) vz = 0.0;
      pos[b + k * 3]     = vx;
      pos[b + k * 3 + 1] = vy;
      pos[b + k * 3 + 2] = vz;
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geometry.computeVertexNormals();
  return geometry;
}

/**
 * Exact O(E log E) zero-GC half-edge 2-manifold & shell verifier on an indexed mesh.
 */
export function verifyIndexedManifold(vCount, trisFlat, triCount) {
  const heCount = triCount * 3;
  const heKeys = new Float64Array(heCount);
  const parent = new Int32Array(vCount).fill(-1);
  const usedVert = new Uint8Array(vCount);

  const find = (x) => {
    let r = x;
    while (parent[r] >= 0) r = parent[r];
    while (x !== r) { const nxt = parent[x]; parent[x] = r; x = nxt; }
    return r;
  };
  const unite = (a, b) => {
    a = find(a); b = find(b);
    if (a === b) return;
    if (parent[a] > parent[b]) { const t = a; a = b; b = t; }
    parent[a] += parent[b];
    parent[b] = a;
  };

  let degenerateTris = 0;
  for (let t = 0; t < triCount; t++) {
    const b = t * 3;
    const i0 = trisFlat[b], i1 = trisFlat[b + 1], i2 = trisFlat[b + 2];
    if (i0 === i1 || i1 === i2 || i2 === i0) {
      degenerateTris++;
      heKeys[b] = -1; heKeys[b + 1] = -1; heKeys[b + 2] = -1;
      continue;
    }
    usedVert[i0] = 1; usedVert[i1] = 1; usedVert[i2] = 1;
    unite(i0, i1);
    unite(i1, i2);
    heKeys[b]     = i0 < i1 ? (i0 * vCount + i1) * 2 : (i1 * vCount + i0) * 2 + 1;
    heKeys[b + 1] = i1 < i2 ? (i1 * vCount + i2) * 2 : (i2 * vCount + i1) * 2 + 1;
    heKeys[b + 2] = i2 < i0 ? (i2 * vCount + i0) * 2 : (i0 * vCount + i2) * 2 + 1;
  }

  heKeys.sort();
  let openEdges = 0;
  let nonManifoldEdges = 0;
  let k = 0;
  while (k < heCount && heKeys[k] < 0) k++;
  while (k < heCount) {
    const uEdge = Math.floor(heKeys[k] * 0.5);
    let end = k + 1;
    while (end < heCount && Math.floor(heKeys[end] * 0.5) === uEdge) end++;
    const mult = end - k;
    if (mult === 1) openEdges++;
    else if (mult !== 2 || heKeys[k] === heKeys[k + 1]) nonManifoldEdges++;
    k = end;
  }

  let shellCount = 0;
  for (let v = 0; v < vCount; v++) {
    if (usedVert[v] && parent[v] < 0) shellCount++;
  }
  return { shellCount, openEdges, nonManifoldEdges, degenerateTris };
}

/**
 * Union overlapping world-space polyhedra via OpenSCAD 2025.03 Manifold REST API (`binstl`),
 * flipping 3MF CCW winding to OpenSCAD CW winding and centering XY around (0, 0).
 */
export async function manifoldUnionToGeometry(
  meshesWorld,
  label = 'part',
  apiUrl = 'http://localhost:3000/api/render'
) {
  let geometry;
  if (meshesWorld.length === 1) {
    const { verts, tris } = meshesWorld[0];
    const ccwOutward = computeSignedVolume6(verts, tris) >= 0.0;
    const pos = new Float32Array(tris.length * 9);
    for (let i = 0; i < tris.length; i++) {
      const a = tris[i][0];
      const b = ccwOutward ? tris[i][1] : tris[i][2];
      const c = ccwOutward ? tris[i][2] : tris[i][1];
      let z0 = verts[a][2], z1 = verts[b][2], z2 = verts[c][2];
      if (Math.abs(z0) < 5e-4) z0 = 0.0;
      if (Math.abs(z1) < 5e-4) z1 = 0.0;
      if (Math.abs(z2) < 5e-4) z2 = 0.0;
      pos[i * 9]     = verts[a][0]; pos[i * 9 + 1] = verts[a][1]; pos[i * 9 + 2] = z0;
      pos[i * 9 + 3] = verts[b][0]; pos[i * 9 + 4] = verts[b][1]; pos[i * 9 + 5] = z1;
      pos[i * 9 + 6] = verts[c][0]; pos[i * 9 + 7] = verts[c][1]; pos[i * 9 + 8] = z2;
    }
    geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geometry.computeVertexNormals();
  } else {
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const { verts } of meshesWorld) {
      for (const [x, y] of verts) {
        if (x < minX) minX = x; if (x > maxX) maxX = x;
        if (y < minY) minY = y; if (y > maxY) maxY = y;
      }
    }
    const cx = (minX + maxX) * 0.5;
    const cy = (minY + maxY) * 0.5;

    const scadParts = meshesWorld.map(({ verts, tris }, idx) => {
      const flipForScadCW = computeSignedVolume6(verts, tris) > 0.0;
      const ptsStr = verts
        .map(([x, y, z]) => `[${(x - cx).toFixed(7)},${(y - cy).toFixed(7)},${z.toFixed(7)}]`)
        .join(',');
      const fcsStr = tris
        .map(([a, b, c]) => (flipForScadCW ? `[${a},${c},${b}]` : `[${a},${b},${c}]`))
        .join(',');
      return `  // Part ${idx}\n  polyhedron(points=[${ptsStr}], faces=[${fcsStr}], convexity=10);`;
    });

    const res = await fetch(apiUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        code: `union() {\n${scadParts.join('\n')}\n}\n`,
        format: 'binstl',
        binary: true,
      }),
    });
    if (!res.ok) {
      throw new Error(`OpenSCAD Manifold union failed (${res.status}): ${await res.text()}`);
    }
    geometry = parseRawBinarySTL(await res.arrayBuffer(), cx, cy, 0.0);
  }

  // Pre-subdivision manifold check
  const pa = geometry.attributes.position.array;
  const vc = geometry.attributes.position.count;
  const bweld = new QuantizedPointMap(1e5, vc);
  const btris = new Uint32Array(vc);
  let bvCount = 0, btCount = 0;
  for (let t = 0; t < vc; t += 3) {
    let i0 = 0, i1 = 0, i2 = 0;
    for (let k = 0; k < 3; k++) {
      const idx = (t + k) * 3;
      const id = bweld.getOrSet(pa[idx], pa[idx + 1], pa[idx + 2], bvCount);
      if (bweld.inserted) bvCount++;
      if (k === 0) i0 = id; else if (k === 1) i1 = id; else i2 = id;
    }
    if (i0 !== i1 && i1 !== i2 && i2 !== i0) {
      btris[btCount * 3] = i0; btris[btCount * 3 + 1] = i1; btris[btCount * 3 + 2] = i2;
      btCount++;
    }
  }
  const baseTopo = verifyIndexedManifold(bvCount, btris.subarray(0, btCount * 3), btCount);
  console.log(
    `  [base:${label}] BaseTris=${btCount.toLocaleString()}, Shells=${baseTopo.shellCount}, ` +
    `OpenEdges=${baseTopo.openEdges}, NonManifold=${baseTopo.nonManifoldEdges}`
  );
  if (baseTopo.openEdges !== 0 || baseTopo.nonManifoldEdges !== 0) {
    throw new Error(`[base:${label}] Pre-subdivision check failed: ${JSON.stringify(baseTopo)}`);
  }
  return geometry;
}

/**
 * Load a hybrid smoothed cathedral + fine longitudinal wood fiber heightmap normalized to [0, 1].
 */
export async function buildHybridWoodHeightmap(macroWeight = 0.60, macroSigma = 2.2, fiberSigma = 0.6) {
  const wood1Path = path.join(REPO_ROOT, 'stlTexturizer/textures/wood.jpg');
  const wood3Path = path.join(REPO_ROOT, 'stlTexturizer/textures/woodgrain_03.jpg');
  const img1 = await loadTextureImageData(wood1Path, macroSigma);
  const img3 = await loadTextureImageData(wood3Path, fiberSigma);

  const width = img1.width, height = img1.height, n = width * height;
  let min3 = 255, max3 = 0;
  for (let i = 0; i < n; i++) {
    const v = img3.data[i * 4];
    if (v < min3) min3 = v;
    if (v > max3) max3 = v;
  }
  const range3 = Math.max(1, max3 - min3);
  const raw = new Float32Array(n);
  let minAll = Infinity, maxAll = -Infinity;
  for (let i = 0; i < n; i++) {
    const blended = macroWeight * (img1.data[i * 4] / 255.0) + (1.0 - macroWeight) * ((img3.data[i * 4] - min3) / range3);
    raw[i] = blended;
    if (blended < minAll) minAll = blended;
    if (blended > maxAll) maxAll = blended;
  }
  const rangeAll = Math.max(1e-5, maxAll - minAll);
  const floatMap = new Float32Array(n);
  for (let i = 0; i < n; i++) floatMap[i] = (raw[i] - minAll) / rangeAll;
  return { data: floatMap, width, height };
}

/**
 * Load any single grayscale texture image normalized to [0, 1].
 */
export async function loadSingleHeightmap(imagePath, smoothingSigma = 1.0) {
  const img = await loadTextureImageData(imagePath, smoothingSigma);
  const width = img.width, height = img.height, n = width * height;
  let minV = 255, maxV = 0;
  for (let i = 0; i < n; i++) {
    const v = img.data[i * 4];
    if (v < minV) minV = v;
    if (v > maxV) maxV = v;
  }
  const range = Math.max(1, maxV - minV);
  const floatMap = new Float32Array(n);
  for (let i = 0; i < n; i++) floatMap[i] = (img.data[i * 4] - minV) / range;
  return { data: floatMap, width, height };
}

export function sampleBilinearTiled(data, width, height, u, v) {
  const uw = ((u % 1.0) + 1.0) % 1.0;
  const vw = ((v % 1.0) + 1.0) % 1.0;
  const fx = uw * width, fy = vw * height;
  const x0 = Math.floor(fx) % width, y0 = Math.floor(fy) % height;
  const x1 = (x0 + 1) % width, y1 = (y0 + 1) % height;
  const dx = fx - Math.floor(fx), dy = fy - Math.floor(fy);
  return (
    (1.0 - dx) * (1.0 - dy) * data[y0 * width + x0] +
    dx * (1.0 - dy) * data[y0 * width + x1] +
    (1.0 - dx) * dy * data[y1 * width + x0] +
    dx * dy * data[y1 * width + x1]
  );
}

/**
 * XY-centered 2-pass subdivision + crease-locked regularization + Float64 triplanar displacement.
 *
 * @param {THREE.BufferGeometry} baseGeom - World-space watertight mesh
 * @param {object} opts
 *   label            string
 *   heightmap        { data: Float32Array, width: number, height: number }
 *   refineLength     number (mm, e.g. 1.25)
 *   amplitudeMm      number (peak-to-trough mm, default 0.22)
 *   minOffsetMm      number (trough offset mm, default -0.05)
 *   uPeriodMm        number (default 135.0)
 *   vPeriodMm        number (default 88.0)
 *   zGrainAlongY     boolean (default false)
 *   uvSeed           number (default 0)
 *   excludeFaceFn    optional (v0, v1, v2, unitNormal) => boolean (excludes triangles from subdivision)
 *   customMaskFn     optional (wx, wy, wz) => number in [0..1] (e.g. boxSDF cutout / tab smoothstep mask)
 */
export async function textureWorldGeometry(baseGeom, opts) {
  const {
    label = 'part',
    heightmap,
    refineLength = 1.20,
    amplitudeMm = 0.22,
    minOffsetMm = -0.05,
    uPeriodMm = 135.0,
    vPeriodMm = 88.0,
    zGrainAlongY = false,
    uvSeed = 0,
    excludeFaceFn = null,
    customMaskFn = null,
  } = opts;

  baseGeom.computeBoundingBox();
  const cxOff = (baseGeom.boundingBox.min.x + baseGeom.boundingBox.max.x) * 0.5;
  const cyOff = (baseGeom.boundingBox.min.y + baseGeom.boundingBox.max.y) * 0.5;
  baseGeom.translate(-cxOff, -cyOff, 0.0);
  baseGeom.computeBoundingBox();

  const initPos = baseGeom.attributes.position.array;
  const initVertCount = baseGeom.attributes.position.count;
  const faceWeights = new Float32Array(initVertCount);
  for (let t = 0; t < initVertCount; t += 3) {
    const x0 = initPos[t * 3] + cxOff,     y0 = initPos[t * 3 + 1] + cyOff,     z0 = initPos[t * 3 + 2];
    const x1 = initPos[t * 3 + 3] + cxOff, y1 = initPos[t * 3 + 4] + cyOff,     z1 = initPos[t * 3 + 5];
    const x2 = initPos[t * 3 + 6] + cxOff, y2 = initPos[t * 3 + 7] + cyOff,     z2 = initPos[t * 3 + 8];
    const ux = x1 - x0, uy = y1 - y0, uz = z1 - z0;
    const vx = x2 - x0, vy = y2 - y0, vz = z2 - z0;
    const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    const nLen = Math.hypot(nx, ny, nz) || 1.0;

    const isBottomZ0 = z0 <= 0.015 && z1 <= 0.015 && z2 <= 0.015 && (nz / nLen) < -0.9;
    const isCustomExcl = excludeFaceFn
      ? excludeFaceFn([x0, y0, z0], [x1, y1, z1], [x2, y2, z2], [nx / nLen, ny / nLen, nz / nLen])
      : false;
    const w = (isBottomZ0 || isCustomExcl) ? 1.0 : 0.0;
    faceWeights[t] = w; faceWeights[t + 1] = w; faceWeights[t + 2] = w;
  }

  const { geometry: sub1 } = await subdivide(baseGeom, refineLength * 1.6, null, faceWeights, { fast: false });
  const reg = regularizeMesh(sub1, new Int32Array(sub1.attributes.position.count / 3), refineLength * 1.6, {
    aspectThreshold: 4,
    slack: 2.5,
    aggressiveSlack: 5.0,
    extremeSliverAspect: 6,
    sharpEdgeCos: Math.cos((1.0 * Math.PI) / 180.0),
    maxNormalDeltaCos: Math.cos((0.05 * Math.PI) / 180.0),
    aggressiveNormalDeltaCos: Math.cos((0.05 * Math.PI) / 180.0),
  });
  sub1.dispose();

  const secondWeights = reg.geometry.attributes.excludeWeight?.array || null;
  const { geometry: sub2 } = await subdivide(reg.geometry, refineLength, null, secondWeights, { fast: false });
  reg.geometry.dispose();

  const posAttr = sub2.attributes.position;
  const pos = posAttr.array;
  const vertCount = posAttr.count;
  const dedup = new QuantizedPointMap(1e5, Math.min(vertCount, 1 << 22));
  const vertexId = new Uint32Array(vertCount);
  const uxArr = new Float64Array(vertCount);
  const uyArr = new Float64Array(vertCount);
  const uzArr = new Float64Array(vertCount);
  let uniqueCount = 0;

  for (let i = 0; i < vertCount; i++) {
    const lx = pos[i * 3], ly = pos[i * 3 + 1], lz = pos[i * 3 + 2];
    const id = dedup.getOrSet(lx, ly, lz, uniqueCount);
    if (dedup.inserted) {
      uxArr[id] = lx + cxOff;
      uyArr[id] = ly + cyOff;
      uzArr[id] = lz;
      uniqueCount++;
    }
    vertexId[i] = id;
  }

  // Area-weighted smooth normals excluding Z=0 bottom faces
  const snx = new Float64Array(uniqueCount), sny = new Float64Array(uniqueCount), snz = new Float64Array(uniqueCount);
  const allNx = new Float64Array(uniqueCount), allNy = new Float64Array(uniqueCount), allNz = new Float64Array(uniqueCount);
  for (let t = 0; t < vertCount; t += 3) {
    const i0 = vertexId[t], i1 = vertexId[t + 1], i2 = vertexId[t + 2];
    const ax = uxArr[i0], ay = uyArr[i0], az = uzArr[i0];
    const e1x = uxArr[i1] - ax, e1y = uyArr[i1] - ay, e1z = uzArr[i1] - az;
    const e2x = uxArr[i2] - ax, e2y = uyArr[i2] - ay, e2z = uzArr[i2] - az;
    const fnx = e1y * e2z - e1z * e2y, fny = e1z * e2x - e1x * e2z, fnz = e1x * e2y - e1y * e2x;
    const len = Math.hypot(fnx, fny, fnz);
    if (len < 1e-12) continue;
    allNx[i0] += fnx; allNy[i0] += fny; allNz[i0] += fnz;
    allNx[i1] += fnx; allNy[i1] += fny; allNz[i1] += fnz;
    allNx[i2] += fnx; allNy[i2] += fny; allNz[i2] += fnz;
    if (!(az <= 0.015 && uzArr[i1] <= 0.015 && uzArr[i2] <= 0.015 && (fnz / len) < -0.9)) {
      snx[i0] += fnx; sny[i0] += fny; snz[i0] += fnz;
      snx[i1] += fnx; sny[i1] += fny; snz[i1] += fnz;
      snx[i2] += fnx; sny[i2] += fny; snz[i2] += fnz;
    }
  }
  for (let id = 0; id < uniqueCount; id++) {
    let lx = snx[id], ly = sny[id], lz = snz[id];
    let len = Math.hypot(lx, ly, lz);
    if (len < 1e-12) { lx = allNx[id]; ly = allNy[id]; lz = allNz[id]; len = Math.hypot(lx, ly, lz) || 1.0; }
    snx[id] = lx / len; sny[id] = ly / len; snz[id] = lz / len;
  }

  // CSR neighbor smoothing for UV blend normals
  const degree = new Uint32Array(uniqueCount);
  for (let t = 0; t < vertCount; t += 3) {
    const a = vertexId[t], b = vertexId[t + 1], c = vertexId[t + 2];
    if (a !== b) { degree[a]++; degree[b]++; }
    if (b !== c) { degree[b]++; degree[c]++; }
    if (c !== a) { degree[c]++; degree[a]++; }
  }
  const csrStart = new Uint32Array(uniqueCount + 1);
  for (let id = 0; id < uniqueCount; id++) csrStart[id + 1] = csrStart[id] + degree[id];
  const neighbors = new Uint32Array(csrStart[uniqueCount]);
  const cursor = new Uint32Array(uniqueCount);
  for (let t = 0; t < vertCount; t += 3) {
    const a = vertexId[t], b = vertexId[t + 1], c = vertexId[t + 2];
    if (a !== b) { neighbors[csrStart[a] + cursor[a]++] = b; neighbors[csrStart[b] + cursor[b]++] = a; }
    if (b !== c) { neighbors[csrStart[b] + cursor[b]++] = c; neighbors[csrStart[c] + cursor[c]++] = b; }
    if (c !== a) { neighbors[csrStart[c] + cursor[c]++] = a; neighbors[csrStart[a] + cursor[a]++] = c; }
  }

  let bnx = new Float64Array(snx), bny = new Float64Array(sny), bnz = new Float64Array(snz);
  let nnx = new Float64Array(uniqueCount), nny = new Float64Array(uniqueCount), nnz = new Float64Array(uniqueCount);
  for (let iter = 0; iter < 12; iter++) {
    for (let id = 0; id < uniqueCount; id++) {
      let ax = bnx[id], ay = bny[id], az = bnz[id];
      for (let k = csrStart[id]; k < csrStart[id + 1]; k++) {
        const nb = neighbors[k];
        ax += bnx[nb]; ay += bny[nb]; az += bnz[nb];
      }
      const l = Math.hypot(ax, ay, az) || 1.0;
      nnx[id] = ax / l; nny[id] = ay / l; nnz[id] = az / l;
    }
    [bnx, nnx] = [nnx, bnx]; [bny, nny] = [nny, bny]; [bnz, nnz] = [nnz, bnz];
  }

  const uSeedOff = uvSeed * 0.3719, vSeedOff = uvSeed * 0.6180;
  const outUx = new Float64Array(uniqueCount);
  const outUy = new Float64Array(uniqueCount);
  const outUz = new Float64Array(uniqueCount);

  for (let id = 0; id < uniqueCount; id++) {
    const wx = uxArr[id], wy = uyArr[id], wz = uzArr[id];
    const bottomMask = smoothstep(0.03, 0.55, wz);
    if (bottomMask <= 1e-6) {
      outUx[id] = wx; outUy[id] = wy; outUz[id] = wz <= 0.005 ? 0.0 : wz;
      continue;
    }
    const extraMask = customMaskFn ? customMaskFn(wx, wy, wz) : 1.0;
    const totalMask = bottomMask * extraMask;
    if (totalMask <= 1e-6) {
      outUx[id] = wx; outUy[id] = wy; outUz[id] = wz;
      continue;
    }

    const w = getCubicBlendWeights({ x: bnx[id], y: bny[id], z: bnz[id] }, 0.45, 0.35);
    let grey = 0.0;
    if (w.x > 0) grey += w.x * sampleBilinearTiled(heightmap.data, heightmap.width, heightmap.height, wy / uPeriodMm + uSeedOff + 0.13, wz / vPeriodMm + vSeedOff + 0.29);
    if (w.y > 0) grey += w.y * sampleBilinearTiled(heightmap.data, heightmap.width, heightmap.height, wx / uPeriodMm + uSeedOff + 0.47, wz / vPeriodMm + vSeedOff + 0.71);
    if (w.z > 0) {
      const uC = zGrainAlongY ? wy : wx, vC = zGrainAlongY ? wx : wy;
      grey += w.z * sampleBilinearTiled(heightmap.data, heightmap.width, heightmap.height, uC / uPeriodMm + uSeedOff, vC / vPeriodMm + vSeedOff);
    }

    const disp = (minOffsetMm + amplitudeMm * grey) * totalMask;
    outUx[id] = wx + snx[id] * disp;
    outUy[id] = wy + sny[id] * disp;
    outUz[id] = Math.max(0.0, wz + snz[id] * disp);
  }

  for (let i = 0; i < vertCount; i++) {
    const id = vertexId[i];
    pos[i * 3] = outUx[id]; pos[i * 3 + 1] = outUy[id]; pos[i * 3 + 2] = outUz[id];
  }
  posAttr.needsUpdate = true;
  sub2.computeVertexNormals();
  sub2.computeBoundingBox();

  const outVCount = uniqueCount;
  const worldVertsFlat = new Float64Array(outVCount * 3);
  let minZ = Infinity, maxZ = -Infinity;
  for (let id = 0; id < outVCount; id++) {
    const vb = id * 3, z = outUz[id];
    worldVertsFlat[vb] = outUx[id]; worldVertsFlat[vb + 1] = outUy[id]; worldVertsFlat[vb + 2] = z;
    if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
  }

  const indexedTrisBuf = new Uint32Array(vertCount);
  let outTCount = 0;
  for (let t = 0; t < vertCount; t += 3) {
    const i0 = vertexId[t], i1 = vertexId[t + 1], i2 = vertexId[t + 2];
    if (i0 !== i1 && i1 !== i2 && i2 !== i0) {
      const tb = outTCount * 3;
      indexedTrisBuf[tb] = i0; indexedTrisBuf[tb + 1] = i1; indexedTrisBuf[tb + 2] = i2;
      outTCount++;
    }
  }
  const indexedTrisFlat = indexedTrisBuf.subarray(0, outTCount * 3);

  const topo = verifyIndexedManifold(outVCount, indexedTrisFlat, outTCount);
  console.log(
    `  [${label}] Verts=${outVCount.toLocaleString()}, Tris=${outTCount.toLocaleString()}, ` +
    `Shells=${topo.shellCount}, OpenEdges=${topo.openEdges}, NonManifold=${topo.nonManifoldEdges}, ` +
    `WorldZ=[${minZ.toFixed(5)}, ${maxZ.toFixed(4)}]`
  );
  if (topo.openEdges !== 0 || topo.nonManifoldEdges !== 0 || topo.shellCount < 1) {
    throw new Error(`[${label}] Manifold verification failed: ${JSON.stringify(topo)}`);
  }
  if (Math.abs(minZ) > 1e-4) {
    throw new Error(`[${label}] Bottom face is not flat at Z=0: minZ=${minZ}`);
  }
  return { geometry: sub2, worldVertsFlat, outVCount, indexedTrisFlat, outTCount };
}

/**
 * High-level runner for patching multiple objects inside a Bambu Studio .3mf archive
 * while preserving all slicer settings, negative modifiers, and painted sub-parts untouched.
 */
export async function processBambu3mfTasks({ input3mf, output3mf, meshDebugDir, heightmap, tasks }) {
  const archive = unzipSync(new Uint8Array(fs.readFileSync(input3mf)));
  const dec = new TextDecoder('utf-8');
  const enc = new TextEncoder();
  if (meshDebugDir) fs.mkdirSync(meshDebugDir, { recursive: true });

  let updatedRootXml = dec.decode(archive['3D/3dmodel.model']);
  let updatedMsXml = dec.decode(archive['Metadata/model_settings.config']);

  const itemTransforms = new Map();
  for (const im of updatedRootXml.matchAll(/<item\s+[^>]*\bobjectid="(\d+)"[^>]*\btransform="([^"]+)"/g)) {
    itemTransforms.set(im[1], parse3MFTransform(im[2]));
  }
  const compTransforms = new Map();
  for (const om of updatedRootXml.matchAll(/<object\s+id="(\d+)"[^>]*>([\s\S]*?)<\/object>/g)) {
    for (const cm of om[2].matchAll(/<component\s+[^>]*\bobjectid="(\d+)"[^>]*\btransform="([^"]+)"/g)) {
      compTransforms.set(`${om[1]}:${cm[1]}`, parse3MFTransform(cm[2]));
    }
  }
  const getWorldMatrix = (pOid, cOid) => {
    const mI = itemTransforms.get(String(pOid));
    const mC = compTransforms.get(`${pOid}:${cOid}`);
    if (!mI || !mC) throw new Error(`Missing transform for ${pOid}:${cOid}`);
    return mI.clone().multiply(mC);
  };

  for (const t of tasks) {
    console.log(`\nProcessing Object ${t.parentOid} (${t.name}) from ${t.modelFile}...`);
    const modelXml = dec.decode(archive[t.modelFile]);
    const rawPartsWorld = t.unionCompOids.map((cid) => {
      const { verts, tris } = extractObjectFromModelXml(modelXml, cid);
      return { cid, verts: transformVertices(verts, getWorldMatrix(t.parentOid, cid)), tris };
    });

    const snapped = snapToAssemblyOuterBounds(rawPartsWorld, 0.008);
    const baseGeom = await manifoldUnionToGeometry(snapped, t.name);
    const { geometry: texGeom, worldVertsFlat, outVCount, indexedTrisFlat, outTCount } =
      await textureWorldGeometry(baseGeom, { ...t, label: t.name, heightmap });
    baseGeom.dispose();

    if (meshDebugDir) {
      fs.writeFileSync(path.join(meshDebugDir, `${t.name}_world.stl`), buildSTLBytes(texGeom));
      for (const ucid of t.unmodifiedCompOids || []) {
        const { verts: uV, tris: uT } = extractObjectFromModelXml(modelXml, ucid);
        const uW = transformVertices(uV, getWorldMatrix(t.parentOid, ucid));
        const uPos = new Float32Array(uT.length * 9);
        for (let i = 0; i < uT.length; i++) {
          const [a, b, c] = uT[i];
          uPos.set(uW[a], i * 9); uPos.set(uW[b], i * 9 + 3); uPos.set(uW[c], i * 9 + 6);
        }
        const uG = new THREE.BufferGeometry();
        uG.setAttribute('position', new THREE.BufferAttribute(uPos, 3));
        uG.computeVertexNormals();
        fs.writeFileSync(path.join(meshDebugDir, `part_${ucid}_unmodified_world.stl`), buildSTLBytes(uG));
        uG.dispose();
      }
    }
    texGeom.dispose();

    const mKeepWorld = getWorldMatrix(t.parentOid, t.keepCompOid);
    const mKeepInv = mKeepWorld.clone().invert();
    const localVertsFlat = new Float64Array(outVCount * 3);
    const tmpV = new THREE.Vector3();
    for (let i = 0; i < outVCount; i++) {
      const b = i * 3;
      tmpV.set(worldVertsFlat[b], worldVertsFlat[b + 1], worldVertsFlat[b + 2]).applyMatrix4(mKeepInv);
      localVertsFlat[b] = tmpV.x; localVertsFlat[b + 1] = tmpV.y; localVertsFlat[b + 2] = tmpV.z;
    }
    if (mKeepInv.determinant() < 0.0) {
      for (let i = 0; i < outTCount; i++) {
        const b = i * 3, tmp = indexedTrisFlat[b + 1];
        indexedTrisFlat[b + 1] = indexedTrisFlat[b + 2]; indexedTrisFlat[b + 2] = tmp;
      }
    }

    const { block: origKeepBlock } = extractObjectFromModelXml(modelXml, t.keepCompOid);
    const updatedKeepBlock = replaceMeshInObjectBlock(origKeepBlock, localVertsFlat, outVCount, indexedTrisFlat, outTCount);
    let newModelXml = modelXml.replace(origKeepBlock, () => updatedKeepBlock);

    const removeIds = Array.isArray(t.removeCompOids) ? t.removeCompOids : (t.removeCompOid ? [t.removeCompOid] : []);
    for (const rcid of removeIds) {
      const { block: rBlk } = extractObjectFromModelXml(newModelXml, rcid);
      const rIdx = newModelXml.indexOf(rBlk);
      if (rIdx !== -1) {
        let rEnd = rIdx + rBlk.length;
        if (newModelXml[rEnd] === '\r') rEnd++;
        if (newModelXml[rEnd] === '\n') rEnd++;
        newModelXml = newModelXml.slice(0, rIdx) + newModelXml.slice(rEnd);
      }

      // Remove <component> from 3D/3dmodel.model via exact slicing
      const cNeedle = `objectid="${rcid}"`;
      const cHit = updatedRootXml.indexOf(cNeedle);
      if (cHit === -1 || cHit > updatedRootXml.indexOf('<build')) {
        throw new Error(`Missing <component ... ${cNeedle} .../> in 3D/3dmodel.model`);
      }
      let cStart = updatedRootXml.lastIndexOf('<component', cHit);
      while (cStart > 0 && (updatedRootXml[cStart - 1] === ' ' || updatedRootXml[cStart - 1] === '\t')) cStart--;
      let cEnd = updatedRootXml.indexOf('/>', cHit) + 2;
      if (updatedRootXml[cEnd] === '\r') cEnd++;
      if (updatedRootXml[cEnd] === '\n') cEnd++;
      updatedRootXml = updatedRootXml.slice(0, cStart) + updatedRootXml.slice(cEnd);

      // Remove <part> from Metadata/model_settings.config
      const pTag = `<part id="${rcid}"`;
      const pIdx = updatedMsXml.indexOf(pTag);
      if (pIdx === -1) throw new Error(`Missing ${pTag} in model_settings.config`);
      let pStart = pIdx;
      while (pStart > 0 && (updatedMsXml[pStart - 1] === ' ' || updatedMsXml[pStart - 1] === '\t')) pStart--;
      let pEnd = updatedMsXml.indexOf('</part>', pIdx) + 7;
      if (updatedMsXml[pEnd] === '\r') pEnd++;
      if (updatedMsXml[pEnd] === '\n') pEnd++;
      updatedMsXml = updatedMsXml.slice(0, pStart) + updatedMsXml.slice(pEnd);
    }

    if (removeIds.length > 0 && t.keepVolumeTransform) {
      const vol0Re = new RegExp(`(<assemble_item\\s+object_id="${t.parentOid}"\\s+volume_id="0"\\s+transform=")[^"]+("\\s*\\/>)`);
      updatedMsXml = updatedMsXml.replace(vol0Re, `$1${t.keepVolumeTransform}$2`);
      for (let v = 1; v <= removeIds.length; v++) {
        const volRe = new RegExp(`[ \\t]*<assemble_item\\s+object_id="${t.parentOid}"\\s+volume_id="${v}"\\s+transform="[^"]+"\\s*\\/>\\r?\\n?`);
        updatedMsXml = updatedMsXml.replace(volRe, '');
      }
    }

    // Verify unmodified blocks are 100% character-identical
    for (const ucid of t.unmodifiedCompOids || []) {
      if (extractObjectFromModelXml(modelXml, ucid).block !== extractObjectFromModelXml(newModelXml, ucid).block) {
        throw new Error(`CRITICAL: Unmodified object id="${ucid}" changed!`);
      }
    }
    archive[t.modelFile] = enc.encode(newModelXml);

    // Update face_count metadata bounded strictly to keepCompOid and parentOid header
    const kpIdx = updatedMsXml.indexOf(`<part id="${t.keepCompOid}"`);
    const kpEnd = updatedMsXml.indexOf('</part>', kpIdx);
    updatedMsXml =
      updatedMsXml.slice(0, kpIdx) +
      updatedMsXml.slice(kpIdx, kpEnd).replace(/(<mesh_stat\s+face_count=")\d+(")/, `$1${outTCount}$2`) +
      updatedMsXml.slice(kpEnd);

    const totalParentFaces = outTCount + (t.extraNormalFaces || 0);
    const objIdx = updatedMsXml.indexOf(`<object id="${t.parentOid}">`);
    const firstPartIdx = updatedMsXml.indexOf('<part ', objIdx);
    updatedMsXml =
      updatedMsXml.slice(0, objIdx) +
      updatedMsXml.slice(objIdx, firstPartIdx).replace(/(<metadata\s+face_count=")\d+("\/>)/, `$1${totalParentFaces}$2`) +
      updatedMsXml.slice(firstPartIdx);
  }

  archive['3D/3dmodel.model'] = enc.encode(updatedRootXml);
  archive['Metadata/model_settings.config'] = enc.encode(updatedMsXml);
  const outBytes = zipSync(archive, { level: 6 });
  fs.writeFileSync(output3mf, outBytes);
  console.log(`\nWrote ${(outBytes.byteLength / (1024 * 1024)).toFixed(2)} MB -> ${output3mf}`);
}
