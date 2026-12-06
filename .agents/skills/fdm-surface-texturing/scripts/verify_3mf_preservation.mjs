#!/usr/bin/env node
/**
 * verify_3mf_preservation.mjs
 *
 * Automated post-texturing verification gatekeeper for Bambu Studio .3mf archives.
 * Asserts:
 *  1. Byte-for-byte identity of `Metadata/project_settings.config`, plate JSONs, slice_info,
 *     filament_sequence, Auxiliaries/thumbnails, `<build>` items, and `<plate>` layouts.
 *  2. Byte-for-byte identity of every `negative_part`, `modifier_part`, and `paint_color`-annotated
 *     `<object>` mesh block in `3D/Objects/*.model` and `<part>` block in `Metadata/model_settings.config`.
 *  3. Zero dangling `<component objectid="...">` references in `3D/3dmodel.model`.
 *  4. Exact O(E log E) half-edge 2-manifoldness (`openEdges === 0`, `nonManifoldEdges === 0`)
 *     on every textured mesh, plus world-space `Z_min = 0.00000` (`|Z_min| <= 1e-4 mm`) bed seating
 *     across every build object (`M_world = M_build_item * M_component`).
 *
 * Usage:
 *   node .agents/skills/fdm-surface-texturing/scripts/verify_3mf_preservation.mjs <original.3mf> <textured.3mf>
 */

import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { createRequire } from 'node:module';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '../../../..');
const req = createRequire(path.join(REPO_ROOT, 'stlTexturizer/package.json'));
const { unzipSync } = req('fflate');
const THREE = req('three');

function parse3MFTransform(str) {
  const v = str.trim().split(/\s+/).map(Number);
  const m = new THREE.Matrix4();
  m.set(
    v[0], v[3], v[6], v[9],
    v[1], v[4], v[7], v[10],
    v[2], v[5], v[8], v[11],
    0,    0,    0,    1
  );
  return m;
}

function getXmlBlock(xml, openPrefix, closeTag) {
  const i = xml.indexOf(openPrefix);
  if (i === -1) return null;
  const e = xml.indexOf(closeTag, i);
  if (e === -1) return null;
  return xml.slice(i, e + closeTag.length);
}

function verifyIndexedManifold(vCount, trisFlat, triCount) {
  const heCount = triCount * 3;
  const heKeys = new Float64Array(heCount);
  const parent = new Int32Array(vCount).fill(-1);
  const usedVert = new Uint8Array(vCount);

  const find = (x) => {
    let r = x;
    while (parent[r] >= 0) r = parent[r];
    while (x !== r) { const n = parent[x]; parent[x] = r; x = n; }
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

function main() {
  const [origPath, outPath] = process.argv.slice(2);
  if (!origPath || !outPath || !fs.existsSync(origPath) || !fs.existsSync(outPath)) {
    console.error('Usage: node verify_3mf_preservation.mjs <original.3mf> <textured.3mf>');
    process.exit(1);
  }

  const orig = unzipSync(new Uint8Array(fs.readFileSync(origPath)));
  const out = unzipSync(new Uint8Array(fs.readFileSync(outPath)));
  const dec = new TextDecoder('utf-8');
  const errors = [];

  console.log(`# Verifying 3MF Preservation & Manifoldness\n- Original: ${origPath}\n- Textured: ${outPath}\n`);

  // 1. Check all non-mesh, non-model_settings archive entries are byte-for-byte identical
  const allowedModified = (k) =>
    k === '3D/3dmodel.model' || k === 'Metadata/model_settings.config' || /^3D\/Objects\/.*\.model$/.test(k);

  for (const k of Object.keys(orig).sort()) {
    if (!out[k]) {
      errors.push(`Missing archive entry in output: ${k}`);
      continue;
    }
    const eq = Buffer.compare(Buffer.from(orig[k]), Buffer.from(out[k])) === 0;
    if (!eq && !allowedModified(k)) {
      errors.push(`Forbidden modification to preserved entry: ${k} (${orig[k].length} -> ${out[k].length} bytes)`);
    }
  }
  console.log(`- Metadata/project_settings.config byte-identical: ${!errors.some((e) => e.includes('project_settings'))}`);

  const origRoot = dec.decode(orig['3D/3dmodel.model']);
  const outRoot = dec.decode(out['3D/3dmodel.model']);
  const origMS = orig['Metadata/model_settings.config'] ? dec.decode(orig['Metadata/model_settings.config']) : '';
  const outMS = out['Metadata/model_settings.config'] ? dec.decode(out['Metadata/model_settings.config']) : '';

  // 2. Verify <build> and <plate> preservation
  const origBuild = origRoot.slice(origRoot.indexOf('<build'));
  const outBuild = outRoot.slice(outRoot.indexOf('<build'));
  if (origBuild !== outBuild) errors.push('<build> section in 3D/3dmodel.model was modified!');
  console.log(`- <build> item transforms byte-identical: ${origBuild === outBuild}`);

  const p0Orig = origMS.indexOf('<plate>');
  const p1Orig = origMS.lastIndexOf('</plate>');
  const p0Out = outMS.indexOf('<plate>');
  const p1Out = outMS.lastIndexOf('</plate>');
  const origPlates = p0Orig !== -1 && p1Orig !== -1 ? origMS.slice(p0Orig, p1Orig + 8) : '';
  const outPlates = p0Out !== -1 && p1Out !== -1 ? outMS.slice(p0Out, p1Out + 8) : '';
  if (origPlates !== outPlates) errors.push('<plate> definitions in Metadata/model_settings.config were modified!');
  console.log(`- <plate> definitions byte-identical: ${origPlates === outPlates}`);

  // 3. Identify all negative/modifier/painted parts in original archive and assert byte-identity
  const mustPreserveIds = new Set();
  for (const pm of origMS.matchAll(/<part\s+[^>]*\bid="(\d+)"[^>]*\bsubtype="([^"]+)"/g)) {
    if (pm[2] !== 'normal_part') mustPreserveIds.add(pm[1]);
  }
  const modelEntries = Object.keys(orig).filter((x) => x === '3D/3dmodel.model' || /^3D\/Objects\/.*\.model$/.test(x));
  for (const k of modelEntries) {
    const xml = dec.decode(orig[k]);
    for (const om of xml.matchAll(/<object\s+id="(\d+)"/g)) {
      const blk = getXmlBlock(xml, `<object id="${om[1]}"`, '</object>');
      if (blk && blk.includes('paint_color=')) mustPreserveIds.add(om[1]);
    }
  }

  for (const pid of mustPreserveIds) {
    const origPartBlk = getXmlBlock(origMS, `<part id="${pid}"`, '</part>');
    const outPartBlk = getXmlBlock(outMS, `<part id="${pid}"`, '</part>');
    if (origPartBlk !== outPartBlk) {
      errors.push(`Protected <part id="${pid}"> in Metadata/model_settings.config changed!`);
    }
  }

  // 4. Verify component integrity, protected mesh blocks, 2-manifold topology & Z=0 bed seating
  const getAttr = (tag, name) => {
    const m = tag.match(new RegExp(`(?:^|\\s)${name}="([^"]+)"`));
    return m ? m[1] : null;
  };

  const itemTransforms = new Map();
  for (const im of outRoot.matchAll(/<item\b[^>]*>/g)) {
    const oid = getAttr(im[0], 'objectid');
    const tr = getAttr(im[0], 'transform');
    if (oid) itemTransforms.set(oid, tr ? parse3MFTransform(tr) : new THREE.Matrix4());
  }
  const outSubtypes = new Map();
  for (const pm of outMS.matchAll(/<part\s+[^>]*\bid="(\d+)"[^>]*\bsubtype="([^"]+)"/g)) {
    outSubtypes.set(pm[1], pm[2]);
  }

  const origXmlCache = new Map();
  const outXmlCache = new Map();
  const getXml = (cache, z, rel) => {
    const clean = rel.replace(/^\/+/, '');
    if (!cache.has(clean) && z[clean]) cache.set(clean, dec.decode(z[clean]));
    return cache.get(clean) || '';
  };

  console.log('\n## Per-Object Manifold & World Z=0 Verification');
  for (const om of outRoot.matchAll(/<object\s+id="(\d+)"[^>]*>([\s\S]*?)<\/object>/g)) {
    const parentOid = om[1];
    const mItem = itemTransforms.get(parentOid);
    if (!mItem) continue;

    // Support both split Bambu <component> assemblies and direct inline <mesh> objects
    const compSpecs = [];
    for (const cm of om[2].matchAll(/<component\b[^>]*>/g)) {
      const modelPath = getAttr(cm[0], 'p:path') || getAttr(cm[0], 'path') || '3D/3dmodel.model';
      const cid = getAttr(cm[0], 'objectid');
      const tr = getAttr(cm[0], 'transform');
      if (cid) compSpecs.push({ modelPath, cid, mComp: tr ? parse3MFTransform(tr) : new THREE.Matrix4() });
    }
    if (compSpecs.length === 0 && om[2].includes('<mesh>')) {
      compSpecs.push({ modelPath: '3D/3dmodel.model', cid: parentOid, mComp: new THREE.Matrix4() });
    }

    let objMinZ = Infinity;
    let objMaxZ = -Infinity;
    for (const { modelPath, cid, mComp } of compSpecs) {
      const mWorld = mItem.clone().multiply(mComp);
      const outModelXml = getXml(outXmlCache, out, modelPath);
      const outBlk = getXmlBlock(outModelXml, `<object id="${cid}"`, '</object>');
      if (!outBlk) {
        errors.push(`Dangling <component objectid="${cid}"> in 3D/3dmodel.model (missing from ${modelPath})!`);
        continue;
      }

      if (mustPreserveIds.has(cid)) {
        const origBlk = getXmlBlock(getXml(origXmlCache, orig, modelPath), `<object id="${cid}"`, '</object>');
        const identical = origBlk === outBlk;
        console.log(`- Object ${parentOid} / Protected Part ${cid}: byte-identical=${identical}`);
        if (!identical) errors.push(`Protected mesh <object id="${cid}"> in ${modelPath} was modified!`);
        continue;
      }

      // Parse vertices & triangles of modified normal_part
      const p = new THREE.Vector3();
      let vCount = 0;
      let cMinZ = Infinity, cMaxZ = -Infinity;
      const vertRe = /<vertex\s+x="([^"]+)"\s+y="([^"]+)"\s+z="([^"]+)"\s*\/>/g;
      let vm;
      while ((vm = vertRe.exec(outBlk)) !== null) {
        p.set(parseFloat(vm[1]), parseFloat(vm[2]), parseFloat(vm[3])).applyMatrix4(mWorld);
        if (p.z < cMinZ) cMinZ = p.z;
        if (p.z > cMaxZ) cMaxZ = p.z;
        vCount++;
      }

      const trisArr = [];
      const triRe = /<triangle\s+v1="(\d+)"\s+v2="(\d+)"\s+v3="(\d+)"/g;
      let tm;
      while ((tm = triRe.exec(outBlk)) !== null) {
        trisArr.push(+tm[1], +tm[2], +tm[3]);
      }
      const tCount = trisArr.length / 3;
      const topo = verifyIndexedManifold(vCount, new Uint32Array(trisArr), tCount);

      const st = outSubtypes.get(cid) || 'normal_part';
      if (st === 'normal_part') {
        if (cMinZ < objMinZ) objMinZ = cMinZ;
        if (cMaxZ > objMaxZ) objMaxZ = cMaxZ;
      }

      console.log(
        `- Object ${parentOid} / Textured Part ${cid}: ${vCount.toLocaleString()} V / ${tCount.toLocaleString()} T | ` +
        `shells=${topo.shellCount}, open=${topo.openEdges}, nonManifold=${topo.nonManifoldEdges}, ` +
        `WorldZ=[${cMinZ.toFixed(5)}, ${cMaxZ.toFixed(4)}]`
      );
      if (topo.openEdges !== 0 || topo.nonManifoldEdges !== 0 || topo.degenerateTris !== 0) {
        errors.push(`Object ${parentOid} Part ${cid} failed manifold check: ${JSON.stringify(topo)}`);
      }
    }

    if (Number.isFinite(objMinZ) && Math.abs(objMinZ) > 1e-4) {
      errors.push(`Object ${parentOid} is not seated at Z=0: World Z_min=${objMinZ.toFixed(6)} mm`);
    }
  }

  if (errors.length > 0) {
    console.error('\n❌ VERIFICATION FAILED:');
    for (const e of errors) console.error(`  - ${e}`);
    process.exit(1);
  }
  console.log('\n✅ ALL PRESERVATION, MANIFOLD & Z=0 BED SEATING CHECKS PASSED!');
}

main();
