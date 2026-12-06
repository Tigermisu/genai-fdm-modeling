#!/usr/bin/env node
/**
 * inspect_3mf_project.mjs
 *
 * Structural & DFM inspector for Bambu Studio .3mf archives prior to 3D surface texturing.
 * Reports:
 *  - Active printer, nozzle sizes, layer height, wall generator, infill, and filaments
 *  - Multi-plate object assignments (`<plate>`)
 *  - 2-level world transforms (`M_world = M_build_item * M_component`) & true world bounds
 *  - Sub-part subtypes (`normal_part`, `negative_part`, `modifier_part`) & MMU `paint_color` counts
 *  - Overlapping `normal_part` union recommendations + unrotated `keepCompOid` / `keepVolumeTransform`
 *  - Ready-to-paste `boxSDF` coordinates for `negative_part` cutouts with tight Z/XY headroom
 *  - Embed depth of `paint_color` sub-parts for safe trough offset (`minOffset`) calibration
 *
 * Usage:
 *   node .agents/skills/fdm-surface-texturing/scripts/inspect_3mf_project.mjs <input.3mf>
 */

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '../../../..');
const req = createRequire(path.join(REPO_ROOT, 'stlTexturizer/package.json'));
const { unzipSync } = req('fflate');
const THREE = req('three');

function parse3MFTransform(str) {
  if (!str) return new THREE.Matrix4();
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

function isPositiveDiagonalTransform(str) {
  if (!str) return true;
  const v = str.trim().split(/\s+/).map(Number);
  if (v.length !== 12) return false;
  const offDiag = [v[1], v[2], v[3], v[5], v[6], v[7]];
  return v[0] > 0.1 && v[4] > 0.1 && v[8] > 0.1 && offDiag.every((x) => Math.abs(x) < 1e-6);
}

function extractObjectMeshSummary(xmlText, objectId, mWorld) {
  const tagNeedle = `<object id="${objectId}"`;
  const tagIdx = xmlText.indexOf(tagNeedle);
  if (tagIdx === -1) return null;
  const closeIdx = xmlText.indexOf('</object>', tagIdx);
  const block = xmlText.slice(tagIdx, closeIdx + 9);

  let minX = Infinity, maxX = -Infinity;
  let minY = Infinity, maxY = -Infinity;
  let minZ = Infinity, maxZ = -Infinity;
  let vCount = 0;
  const p = new THREE.Vector3();
  const vertRe = /<vertex\s+x="([^"]+)"\s+y="([^"]+)"\s+z="([^"]+)"\s*\/>/g;
  let vm;
  while ((vm = vertRe.exec(block)) !== null) {
    p.set(parseFloat(vm[1]), parseFloat(vm[2]), parseFloat(vm[3])).applyMatrix4(mWorld);
    if (p.x < minX) minX = p.x;
    if (p.x > maxX) maxX = p.x;
    if (p.y < minY) minY = p.y;
    if (p.y > maxY) maxY = p.y;
    if (p.z < minZ) minZ = p.z;
    if (p.z > maxZ) maxZ = p.z;
    vCount++;
  }

  let tCount = 0;
  let paintCount = 0;
  const triRe = /<triangle\s+v1="\d+"\s+v2="\d+"\s+v3="\d+"([^>]*)\/>/g;
  let tm;
  while ((tm = triRe.exec(block)) !== null) {
    tCount++;
    if (tm[1].includes('paint_color=')) paintCount++;
  }

  // Also detect disconnected shells if few triangles (e.g., negative_part slot boxes)
  let shellBoxes = [];
  if (tCount > 0 && tCount <= 400) {
    const verts = [];
    vertRe.lastIndex = 0;
    while ((vm = vertRe.exec(block)) !== null) {
      const q = new THREE.Vector3(parseFloat(vm[1]), parseFloat(vm[2]), parseFloat(vm[3])).applyMatrix4(mWorld);
      verts.push([q.x, q.y, q.z]);
    }
    const parent = new Int32Array(verts.length).fill(-1);
    const find = (x) => { while (parent[x] >= 0) x = parent[x]; return x; };
    const unite = (a, b) => { a = find(a); b = find(b); if (a !== b) parent[b] = a; };
    const triRe2 = /<triangle\s+v1="(\d+)"\s+v2="(\d+)"\s+v3="(\d+)"/g;
    let m2;
    while ((m2 = triRe2.exec(block)) !== null) {
      unite(+m2[1], +m2[2]);
      unite(+m2[2], +m2[3]);
    }
    const groups = new Map();
    for (let i = 0; i < verts.length; i++) {
      const r = find(i);
      if (!groups.has(r)) {
        groups.set(r, { minX: Infinity, maxX: -Infinity, minY: Infinity, maxY: -Infinity, minZ: Infinity, maxZ: -Infinity });
      }
      const g = groups.get(r);
      const [vx, vy, vz] = verts[i];
      if (vx < g.minX) g.minX = vx; if (vx > g.maxX) g.maxX = vx;
      if (vy < g.minY) g.minY = vy; if (vy > g.maxY) g.maxY = vy;
      if (vz < g.minZ) g.minZ = vz; if (vz > g.maxZ) g.maxZ = vz;
    }
    shellBoxes = [...groups.values()];
  }

  return { vCount, tCount, paintCount, bounds: { minX, maxX, minY, maxY, minZ, maxZ }, shellBoxes };
}

function boxesOverlap3D(a, b, eps = -1e-3) {
  return (
    Math.min(a.maxX, b.maxX) - Math.max(a.minX, b.minX) > eps &&
    Math.min(a.maxY, b.maxY) - Math.max(a.minY, b.minY) > eps &&
    Math.min(a.maxZ, b.maxZ) - Math.max(a.minZ, b.minZ) > eps
  );
}

function main() {
  const inputPath = process.argv[2];
  if (!inputPath || !fs.existsSync(inputPath)) {
    console.error('Usage: node inspect_3mf_project.mjs <input.3mf>');
    process.exit(1);
  }

  const archive = unzipSync(new Uint8Array(fs.readFileSync(inputPath)));
  const dec = new TextDecoder('utf-8');

  console.log(`# 3MF Structural & Texturing Inspection: ${path.basename(inputPath)}\n`);

  // 1. Slicer settings summary
  if (archive['Metadata/project_settings.config']) {
    const cfg = JSON.parse(dec.decode(archive['Metadata/project_settings.config']));
    console.log('## 1. Active Bambu Studio Slicer Settings');
    console.log(`- Printer / Preset : ${cfg.printer_model || '?'} (${cfg.printer_settings_id || '?'})`);
    console.log(`- Nozzle / Layer   : nozzles=${JSON.stringify(cfg.nozzle_diameter)} mm, layer_height=${cfg.layer_height} mm, initial=${cfg.initial_layer_print_height} mm`);
    console.log(`- Walls & Infill   : wall_loops=${cfg.wall_loops}, wall_generator=${cfg.wall_generator}, infill=${cfg.sparse_infill_density} ${cfg.sparse_infill_pattern}`);
    console.log(`- Filaments        : ${JSON.stringify(cfg.filament_settings_id)} | colours=${JSON.stringify(cfg.filament_colour)}`);
    console.log(`- Bed & Supports   : bed="${cfg.curr_bed_type}", brim=${cfg.brim_type} (${cfg.brim_width} mm), support=${cfg.enable_support}\n`);
  }

  const rootXml = dec.decode(archive['3D/3dmodel.model']);
  const msXml = archive['Metadata/model_settings.config']
    ? dec.decode(archive['Metadata/model_settings.config'])
    : '';

  // Parse part metadata from model_settings.config
  const partMeta = new Map();
  const partRe = /<part\s+id="(\d+)"\s+subtype="([^"]+)"[^>]*>([\s\S]*?)<\/part>/g;
  let pm;
  while ((pm = partRe.exec(msXml)) !== null) {
    const pid = pm[1];
    const subtype = pm[2];
    const nameMatch = pm[3].match(/<metadata\s+key="name"\s+value="([^"]*)"/);
    partMeta.set(pid, { subtype, name: nameMatch ? nameMatch[1] : `part_${pid}` });
  }

  // Parse plates
  console.log('## 2. Plate Layout');
  const plateRe = /<plate>([\s\S]*?)<\/plate>/g;
  let plm;
  while ((plm = plateRe.exec(msXml)) !== null) {
    const plId = plm[1].match(/key="plater_id"\s+value="([^"]+)"/)?.[1] || '?';
    const fMaps = plm[1].match(/key="filament_maps"\s+value="([^"]+)"/)?.[1] || '';
    const oids = [...plm[1].matchAll(/key="object_id"\s+value="(\d+)"/g)].map((m) => m[1]);
    console.log(`- Plate ${plId}: Objects [${oids.join(', ')}] (filament_maps="${fMaps}")`);
  }
  console.log('');

  // Parse assemble_item volume transforms
  const assembleVols = new Map();
  for (const am of msXml.matchAll(/<assemble_item\s+object_id="(\d+)"\s+volume_id="(\d+)"\s+transform="([^"]+)"/g)) {
    assembleVols.set(`${am[1]}:${am[2]}`, am[3]);
  }

  // Parse build items
  const itemTransforms = new Map();
  for (const im of rootXml.matchAll(/<item\s+[^>]*\bobjectid="(\d+)"[^>]*\btransform="([^"]*)"/g)) {
    itemTransforms.set(im[1], im[2]);
  }

  // Decode child model XMLs lazily
  const modelXmlCache = new Map();
  const getModelXml = (relPath) => {
    const clean = relPath.replace(/^\/+/, '');
    if (!modelXmlCache.has(clean) && archive[clean]) {
      modelXmlCache.set(clean, dec.decode(archive[clean]));
    }
    return modelXmlCache.get(clean) || '';
  };

  console.log('## 3. Build Objects, Components & Texturing Diagnostics');
  const objBlockRe = /<object\s+id="(\d+)"[^>]*>([\s\S]*?)<\/object>/g;
  let om;
  while ((om = objBlockRe.exec(rootXml)) !== null) {
    const parentOid = om[1];
    const body = om[2];
    const itemTfStr = itemTransforms.get(parentOid);
    if (!itemTfStr) continue;
    const mItem = parse3MFTransform(itemTfStr);

    console.log(`\n### Object ${parentOid}`);
    const comps = [];
    let volIdx = 0;
    for (const cm of body.matchAll(/<component\s+[^>]*p:path="([^"]+)"[^>]*\bobjectid="(\d+)"[^>]*\btransform="([^"]+)"/g)) {
      const modelFile = cm[1].replace(/^\/+/, '');
      const cid = cm[2];
      const compTfStr = cm[3];
      const mComp = parse3MFTransform(compTfStr);
      const mWorld = mItem.clone().multiply(mComp);
      const meta = partMeta.get(cid) || { subtype: 'normal_part', name: `part_${cid}` };
      const summary = extractObjectMeshSummary(getModelXml(modelFile), cid, mWorld);
      const diagFrame = isPositiveDiagonalTransform(compTfStr);
      const volTf = meta.subtype === 'normal_part' ? assembleVols.get(`${parentOid}:${volIdx++}`) : null;
      comps.push({ cid, modelFile, compTfStr, volTf, mWorld, meta, summary, diagFrame });

      if (summary) {
        const b = summary.bounds;
        console.log(
          `- Part ${cid} ("${meta.name}", subtype=${meta.subtype}${summary.paintCount ? `, paint_color_tris=${summary.paintCount}` : ''}): ` +
          `${summary.vCount} V / ${summary.tCount} T | diagFrame=${diagFrame} | det=${mWorld.determinant().toFixed(1)}\n` +
          `  World Bounds: X=[${b.minX.toFixed(4)}, ${b.maxX.toFixed(4)}] (${(b.maxX - b.minX).toFixed(2)} mm), ` +
          `Y=[${b.minY.toFixed(4)}, ${b.maxY.toFixed(4)}] (${(b.maxY - b.minY).toFixed(2)} mm), ` +
          `Z=[${b.minZ.toFixed(4)}, ${b.maxZ.toFixed(4)}] (${(b.maxZ - b.minZ).toFixed(2)} mm)`
        );
      }
    }

    // Diagnostics:
    const normalUnpainted = comps.filter((c) => c.meta.subtype === 'normal_part' && (!c.summary || c.summary.paintCount === 0));
    const paintedParts = comps.filter((c) => c.summary && c.summary.paintCount > 0);
    const negParts = comps.filter((c) => c.meta.subtype !== 'normal_part');

    if (normalUnpainted.length > 1) {
      let overlaps = false;
      for (let i = 0; i < normalUnpainted.length; i++) {
        for (let j = i + 1; j < normalUnpainted.length; j++) {
          if (boxesOverlap3D(normalUnpainted[i].summary.bounds, normalUnpainted[j].summary.bounds)) overlaps = true;
        }
      }
      if (overlaps) {
        const preferred = normalUnpainted.find((c) => c.diagFrame) || normalUnpainted[0];
        const others = normalUnpainted.filter((c) => c.cid !== preferred.cid).map((c) => c.cid);
        console.log(
          `  [ACTION: MANIFOLD UNION] Overlapping normal_part solids [${normalUnpainted.map((c) => c.cid).join(', ')}] -> ` +
          `union in World Space & keepCompOid="${preferred.cid}", removeCompOid=${JSON.stringify(others)}, ` +
          `keepVolumeTransform="${preferred.volTf || preferred.compTfStr}"`
        );
      }
    }

    const hostMaxZ = Math.max(...normalUnpainted.map((c) => c.summary?.bounds.maxZ ?? -Infinity));
    for (const np of negParts) {
      if (!np.summary) continue;
      const nb = np.summary.bounds;
      const zHeadroom = nb.maxZ - hostMaxZ;
      console.log(`  [DO NOT MODIFY] Part ${np.cid} ("${np.meta.name}", ${np.meta.subtype}) — keep XML & <part> byte-identical.`);
      if (nb.maxZ >= hostMaxZ - 0.5 && zHeadroom < 0.35) {
        console.log(
          `  [ACTION: CUTOUT MASK REQUIRED] Part ${np.cid} top Z (${nb.maxZ.toFixed(4)} mm) clears host top (${hostMaxZ.toFixed(4)} mm) ` +
          `by only ${zHeadroom.toFixed(4)} mm! Mask displacement with boxSDF around ${np.summary.shellBoxes.length || 1} shell(s):`
        );
        for (const [idx, sb] of np.summary.shellBoxes.entries()) {
          console.log(
            `    slot_${idx + 1}: boxSDF(wx, wy, wz, ${sb.minX.toFixed(3)}, ${sb.maxX.toFixed(3)}, ${sb.minY.toFixed(3)}, ${sb.maxY.toFixed(3)}, ${sb.minZ.toFixed(3)}, ${sb.maxZ.toFixed(3)})`
          );
        }
      }
    }

    for (const pp of paintedParts) {
      const embedMm = hostMaxZ - pp.summary.bounds.minZ;
      console.log(
        `  [DO NOT MODIFY PAINTED MMU PART] Part ${pp.cid} ("${pp.meta.name}") has ${pp.summary.paintCount} painted triangles; ` +
        `base Z=${pp.summary.bounds.minZ.toFixed(4)} mm vs host top Z=${hostMaxZ.toFixed(4)} mm (embed=${embedMm.toFixed(4)} mm -> keep |minOffset| < ${Math.max(0, embedMm - 0.015).toFixed(3)} mm).`
      );
    }
  }
}

main();
