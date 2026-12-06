#!/usr/bin/env python3
"""
build_lego_assembly_manual.py — Compile any Bambu Studio `.3mf` archive (with 3D
`<assemble_item>` poses) + a declarative `manual_spec.json` into a print-ready
`11in x 8.5in` landscape LEGO-Creator-style visual PDF assembly booklet.

Uses a single offscreen 2x supersampled WebGL context (32-deg crease-split smooth
normals, Normal+Depth Sobel ink outlines, satin cel-shading) + exact 3D-projected
SVG vector linear & helical arrows, printed via headless Google Chrome (`--print-to-pdf`).

Usage:
  python3 .agents/skills/openscad-fdm-modeling/scripts/build_lego_assembly_manual.py \
    --3mf <project_dir>/<complete_project>.3mf \
    --spec <project_dir>/manual_spec.json \
    --output <project_dir>/<project>_assembly_manual.pdf
"""

import argparse
import base64
import json
import math
import os
import shutil
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile


def find_chrome_binary():
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
    ]
    for c in candidates:
        if c and os.path.exists(c):
            return c
    raise FileNotFoundError("Google Chrome / Chromium binary not found for --print-to-pdf.")


def load_3mf_assembly_parts(path_3mf):
    """Extract all assembled objects, centered vertices, crease-split normals, and filament colors."""
    with zipfile.ZipFile(path_3mf, "r") as z:
        ns = {
            "m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
            "p": "http://schemas.microsoft.com/3dmanufacturing/production/2015/06",
        }
        p_path_key = "{" + ns["p"] + "}path"
        cfg = json.loads(z.read("Metadata/project_settings.config").decode("utf-8"))
        fil_colors = cfg.get("filament_colour", ["#808080"])

        r3d = ET.fromstring(z.read("3D/3dmodel.model"))
        ms = ET.fromstring(z.read("Metadata/model_settings.config"))

        obj_to_comp = {}
        for obj_el in r3d.findall(".//m:resources/m:object", ns):
            comp = obj_el.find(".//m:component", ns)
            if comp is not None:
                obj_to_comp[obj_el.attrib["id"]] = comp.attrib[p_path_key].lstrip("/")

        obj_meta = {}
        for obj_el in ms.findall("./object"):
            oid = obj_el.attrib["id"]
            nm_el = obj_el.find("./metadata[@key='name']")
            ext_el = obj_el.find("./metadata[@key='extruder']")
            obj_meta[oid] = {
                "name": nm_el.attrib["value"] if nm_el is not None else f"Part {oid}",
                "extruder": int(ext_el.attrib["value"]) if ext_el is not None else 1,
            }

        mesh_cache = {}
        parts = []
        cos_crease = math.cos(math.radians(32.0))
        pack_6f = struct.Struct("<6f").pack

        for ai in ms.findall("./assemble/assemble_item"):
            if "instance_id" not in ai.attrib:
                continue
            oid = ai.attrib["object_id"]
            if oid not in obj_to_comp:
                continue
            comp_path = obj_to_comp[oid]
            if comp_path not in mesh_cache:
                c_xml = ET.fromstring(z.read(comp_path))
                f_verts = [
                    (float(v.attrib["x"]), float(v.attrib["y"]), float(v.attrib["z"]))
                    for v in c_xml.findall(".//m:vertex", ns)
                ]
                f_tris = [
                    (int(t.attrib["v1"]), int(t.attrib["v2"]), int(t.attrib["v3"]))
                    for t in c_xml.findall(".//m:triangle", ns)
                ]
                xs = [p[0] for p in f_verts]
                ys = [p[1] for p in f_verts]
                zs = [p[2] for p in f_verts]
                cx = 0.5 * (min(xs) + max(xs))
                cy = 0.5 * (min(ys) + max(ys))
                cz = 0.5 * (min(zs) + max(zs))
                centered_v = [(vx - cx, vy - cy, vz - cz) for vx, vy, vz in f_verts]
                mesh_cache[comp_path] = (centered_v, f_tris)

            centered_v, f_tris = mesh_cache[comp_path]
            vals = [float(x) for x in ai.attrib["transform"].split()]
            r00, r10, r20, r01, r11, r21, r02, r12, r22, tx, ty, tz = vals

            asm_v = [
                (
                    r00 * mx + r01 * my + r02 * mz + tx,
                    r10 * mx + r11 * my + r12 * mz + ty,
                    r20 * mx + r21 * my + r22 * mz + tz,
                )
                for mx, my, mz in centered_v
            ]

            face_normals = []
            vert_faces = [[] for _ in range(len(asm_v))]
            for fi, (i0, i1, i2) in enumerate(f_tris):
                p0, p1, p2 = asm_v[i0], asm_v[i1], asm_v[i2]
                ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
                vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
                nx = uy * vz - uz * vy
                ny = uz * vx - ux * vz
                nz = ux * vy - uy * vx
                ln = math.sqrt(nx * nx + ny * ny + nz * nz)
                fn = (nx / ln, ny / ln, nz / ln) if ln > 1e-12 else (0.0, 0.0, 1.0)
                face_normals.append(fn)
                vert_faces[i0].append(fi)
                vert_faces[i1].append(fi)
                vert_faces[i2].append(fi)

            buf = bytearray()
            for fi, (i0, i1, i2) in enumerate(f_tris):
                fn = face_normals[fi]
                for vi in (i0, i1, i2):
                    sx_n, sy_n, sz_n = 0.0, 0.0, 0.0
                    for ofi in vert_faces[vi]:
                        ofn = face_normals[ofi]
                        if fn[0] * ofn[0] + fn[1] * ofn[1] + fn[2] * ofn[2] >= cos_crease:
                            sx_n += ofn[0]
                            sy_n += ofn[1]
                            sz_n += ofn[2]
                    nlen = math.sqrt(sx_n * sx_n + sy_n * sy_n + sz_n * sz_n) or 1.0
                    px, py, pz = asm_v[vi]
                    buf.extend(pack_6f(px, py, pz, sx_n / nlen, sy_n / nlen, sz_n / nlen))

            axs = [p[0] for p in asm_v]
            ays = [p[1] for p in asm_v]
            azs = [p[2] for p in asm_v]
            ext_slot = obj_meta[oid]["extruder"]
            color_hex = fil_colors[max(0, min(len(fil_colors) - 1, ext_slot - 1))][:7]

            parts.append({
                "oid": oid,
                "name": obj_meta[oid]["name"],
                "extruder": ext_slot,
                "color": color_hex,
                "bbox": [min(axs), max(axs), min(ays), max(ays), min(azs), max(azs)],
                "b64_pos_nrm": base64.b64encode(bytes(buf)).decode("ascii"),
            })

    return parts, [c[:7] for c in fil_colors]


HTML_SHELL = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>LEGO-Style Visual Assembly Manual</title>
<style>
  @page { size: 11in 8.5in; margin: 0; }
  * { box-sizing: border-box; -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }
  html, body { margin: 0; padding: 0; background: #ffffff; font-family: "Avenir Next", "Helvetica Neue", "Segoe UI", Arial, sans-serif; color: #161b22; }
  .page {
    position: relative; width: 11in; height: 8.5in; overflow: hidden;
    page-break-after: always; break-after: page;
    background: radial-gradient(circle at 55% 46%, #f4fbff 0%, #ddf0fa 58%, #cbe5f5 100%);
  }
  .page:last-child { page-break-after: auto; break-after: auto; }
  .page-cover { background: linear-gradient(142deg, #1b2228 0%, #27323b 48%, #3c3336 100%); color: #ffffff; }
  .cover-stripe-bar { position: absolute; top: 0; left: 0; right: 0; height: 16px; display: flex; }
  .cover-stripe-bar > div { flex: 1; }
  .lego-badge {
    position: absolute; top: 34px; left: 40px; background: #e3000b; color: #ffffff;
    border: 3.5px solid #ffffff; border-radius: 12px; padding: 10px 18px;
    box-shadow: 0 8px 20px rgba(0,0,0,0.32); font-weight: 900; letter-spacing: 0.04em;
    text-transform: uppercase; font-size: 18px; line-height: 1.05;
  }
  .lego-badge span { display: block; font-size: 11px; font-weight: 800; color: #ffd800; margin-top: 3px; letter-spacing: 0.08em; }
  .cover-title-block { position: absolute; top: 34px; left: 215px; right: 44px; }
  .cover-kicker { font-size: 12px; font-weight: 800; letter-spacing: 0.16em; text-transform: uppercase; color: #e2c2c0; margin-bottom: 4px; }
  .cover-title { font-size: 36px; font-weight: 900; letter-spacing: -0.02em; margin: 0; line-height: 1.05; }
  .cover-subtitle { font-size: 14.5px; font-weight: 600; color: #d6e2ea; margin-top: 5px; }
  .cover-hero-wrap { position: absolute; left: 28px; right: 290px; top: 122px; bottom: 56px; display: flex; align-items: center; justify-content: center; }
  .cover-hero-wrap img { width: 100%; height: 100%; object-fit: contain; filter: drop-shadow(0 22px 26px rgba(0,0,0,0.48)); }
  .cover-feature-card {
    position: absolute; right: 38px; bottom: 62px; width: 256px; background: rgba(246, 239, 226, 0.97);
    color: #1a2026; border: 3px solid #ffffff; border-radius: 16px; padding: 14px 16px;
    box-shadow: 0 14px 28px rgba(0,0,0,0.38);
  }
  .cover-feature-card h3 { margin: 0 0 6px 0; font-size: 13px; font-weight: 900; text-transform: uppercase; letter-spacing: 0.06em; color: #b52b1d; }
  .cover-feature-card img { width: 100%; height: 145px; object-fit: contain; display: block; margin: 2px 0 6px 0; }
  .cover-feature-card p { margin: 0; font-size: 11.5px; line-height: 1.35; font-weight: 600; color: #2b333c; }
  .cover-stats-row { position: absolute; right: 38px; top: 142px; width: 256px; display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .stat-pill { background: rgba(255,255,255,0.10); border: 1.5px solid rgba(255,255,255,0.24); border-radius: 12px; padding: 10px 12px; }
  .stat-pill .num { font-size: 22px; font-weight: 900; color: #ffffff; line-height: 1.05; }
  .stat-pill .lbl { font-size: 10px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: #c5d1d9; margin-top: 3px; }
  .page-footer {
    position: absolute; left: 34px; right: 34px; bottom: 14px; display: flex; justify-content: space-between;
    align-items: center; font-size: 11px; font-weight: 800; color: #466073; letter-spacing: 0.04em;
  }
  .page-cover .page-footer { color: rgba(255,255,255,0.72); }
  .page-num-badge { background: #ffffff; color: #161b22; border: 2px solid #161b22; border-radius: 8px; padding: 2px 10px; font-weight: 900; font-size: 12px; }
  .bom-header { padding: 24px 36px 10px 36px; display: flex; justify-content: space-between; align-items: flex-end; }
  .bom-header h2 { margin: 0; font-size: 26px; font-weight: 900; letter-spacing: -0.01em; color: #14212b; }
  .bom-header p { margin: 3px 0 0 0; font-size: 12.5px; font-weight: 600; color: #3d5666; }
  .bom-grid { padding: 4px 36px 0 36px; display: grid; grid-template-columns: repeat(4, 1fr); gap: 11px; }
  .bom-card {
    background: #ffffff; border: 2.5px solid #9ec2d8; border-radius: 13px; padding: 7px 10px;
    display: flex; align-items: center; gap: 9px; box-shadow: 0 4px 10px rgba(18, 52, 77, 0.07); height: 102px;
  }
  .bom-card img { width: 92px; height: 84px; object-fit: contain; flex-shrink: 0; }
  .bom-meta { flex: 1; min-width: 0; }
  .bom-qty { font-size: 20px; font-weight: 900; color: #14212b; line-height: 1; }
  .bom-name { font-size: 11.5px; font-weight: 800; color: #1e2d38; line-height: 1.2; margin-top: 3px; }
  .bom-chip {
    display: inline-flex; align-items: center; gap: 5px; font-size: 9.5px; font-weight: 800;
    color: #496070; margin-top: 5px; background: #eef5f9; padding: 2px 7px; border-radius: 99px;
  }
  .swatch-dot { width: 9px; height: 9px; border-radius: 50%; border: 1px solid rgba(0,0,0,0.35); display: inline-block; }
  .print-tips-bar {
    position: absolute; left: 36px; right: 36px; bottom: 44px; background: #f7efe1;
    border: 2.5px solid #d5c2a3; border-radius: 13px; padding: 10px 18px;
    display: flex; justify-content: space-between; align-items: center; gap: 16px;
    font-size: 11px; font-weight: 700; color: #2c261e;
  }
  .print-tips-bar strong { color: #b52b1d; text-transform: uppercase; letter-spacing: 0.04em; }
  .split-2col { position: absolute; inset: 0 0 38px 0; display: grid; grid-template-columns: 1fr 1fr; }
  .split-col { position: relative; height: 100%; }
  .split-col + .split-col { border-left: 3.5px solid #ffffff; }
  .full-step { position: absolute; inset: 0 0 38px 0; }
  .step-header-cluster { position: absolute; top: 22px; left: 26px; z-index: 10; display: flex; align-items: flex-start; gap: 14px; }
  .parts-box {
    background: #ffffff; border: 3px solid #7cb0cf; border-radius: 14px; padding: 8px 12px;
    display: flex; align-items: center; gap: 12px; box-shadow: 0 6px 14px rgba(17, 54, 80, 0.10);
  }
  .parts-box-item { display: flex; flex-direction: column; align-items: center; min-width: 64px; }
  .parts-box-item img { width: 66px; height: 54px; object-fit: contain; }
  .parts-box-item .p-qty { font-size: 14px; font-weight: 900; color: #14212b; line-height: 1.05; margin-top: 2px; }
  .parts-box-item .p-lbl { font-size: 9px; font-weight: 800; color: #4f6675; max-width: 84px; text-align: center; line-height: 1.1; }
  .step-num { font-size: 54px; font-weight: 900; color: #14212b; line-height: 0.92; letter-spacing: -0.03em; text-shadow: 0 2px 0 #ffffff; }
  .step-caption-pill {
    position: absolute; bottom: 16px; left: 26px; z-index: 10; background: rgba(255, 255, 255, 0.93);
    border: 2.5px solid #7cb0cf; border-radius: 12px; padding: 8px 14px; max-width: 440px;
    box-shadow: 0 5px 12px rgba(17, 54, 80, 0.09);
  }
  .step-caption-pill .cap-title { font-size: 13px; font-weight: 900; color: #14212b; text-transform: uppercase; letter-spacing: 0.04em; }
  .step-caption-pill .cap-desc { font-size: 11.5px; font-weight: 600; color: #344957; margin-top: 2px; line-height: 1.3; }
  .subasm-callout {
    position: absolute; z-index: 12; background: #f8f0df; border: 3.5px solid #d5be95;
    border-radius: 16px; box-shadow: 0 10px 22px rgba(24, 38, 50, 0.14); padding: 10px 14px;
  }
  .subasm-mult {
    position: absolute; top: -15px; left: 14px; background: #14212b; color: #ffffff;
    font-size: 16px; font-weight: 900; padding: 2px 11px; border-radius: 9px; border: 2.5px solid #ffffff;
  }
  .scene-viewport { position: absolute; overflow: hidden; }
  .scene-viewport img.scene-img { width: 100%; height: 100%; display: block; filter: drop-shadow(0 14px 18px rgba(16, 45, 68, 0.17)); }
  .scene-viewport svg.arrow-layer { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: visible; }
  .action-badge {
    position: absolute; z-index: 15; background: #ffd800; color: #14212b; border: 3px solid #14212b;
    border-radius: 999px; padding: 5px 14px; font-size: 13px; font-weight: 900;
    letter-spacing: 0.04em; box-shadow: 0 6px 14px rgba(0,0,0,0.18); text-transform: uppercase;
  }
  .action-badge.red { background: #e3000b; color: #ffffff; border-color: #ffffff; }
</style>
</head>
<body>
<div id="booklet-root"></div>
<script>
const PARTS_DATA = __PARTS_JSON__;
const SPEC = __SPEC_JSON__;
const DEFAULT_COLORS = __COLORS_JSON__;

const PARTS_BY_NAME = {};
for (const p of PARTS_DATA) {
  const bin = atob(p.b64_pos_nrm);
  const u8 = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
  p.vboData = new Float32Array(u8.buffer);
  p.vertCount = p.vboData.length / 6;
  const h = p.color.replace("#", "");
  p.rgb = [parseInt(h.slice(0,2),16)/255, parseInt(h.slice(2,4),16)/255, parseInt(h.slice(4,6),16)/255];
  PARTS_BY_NAME[p.name] = p;
}

const glCanvas = document.createElement("canvas");
const gl = glCanvas.getContext("webgl", { alpha: true, antialias: false, depth: true, preserveDrawingBuffer: true });

function compileShader(type, src) {
  const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
  return s;
}
function createProg(vs, fs) {
  const p = gl.createProgram();
  gl.attachShader(p, compileShader(gl.VERTEX_SHADER, vs));
  gl.attachShader(p, compileShader(gl.FRAGMENT_SHADER, fs));
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
  return p;
}

const VS_MESH = `
  attribute vec3 aPos; attribute vec3 aNrm;
  uniform mat4 uView; uniform mat4 uProj; uniform vec3 uOffset;
  varying vec3 vNrmView; varying float vDepth01;
  void main() {
    vec4 vPos = uView * vec4(aPos + uOffset, 1.0);
    gl_Position = uProj * vPos;
    vNrmView = normalize(mat3(uView) * aNrm);
    vDepth01 = gl_Position.z * 0.5 + 0.5;
  }
`;
const FS_NRM = `precision highp float; varying vec3 vNrmView; void main() { gl_FragColor = vec4(normalize(vNrmView)*0.5+0.5, 1.0); }`;
const FS_DEPTH = `
  precision highp float; varying float vDepth01;
  void main() {
    float d = clamp(vDepth01, 0.0, 0.999999);
    vec3 enc = fract(vec3(1.0, 255.0, 65025.0) * d);
    enc.xy -= enc.yz / 255.0;
    gl_FragColor = vec4(enc, 1.0);
  }
`;
const FS_COLOR = `
  precision highp float; varying vec3 vNrmView;
  uniform vec3 uColor; uniform float uDim;
  void main() {
    vec3 n = normalize(vNrmView);
    if (!gl_FrontFacing) n = -n;
    vec3 keyL = normalize(vec3(-0.42, 0.62, 0.66));
    vec3 fillL = normalize(vec3(0.62, 0.22, 0.75));
    vec3 rimL = normalize(vec3(0.05, 0.85, -0.52));
    float kd1 = max(0.0, dot(n, keyL));
    float kd2 = max(0.0, dot(n, fillL));
    float rim = pow(max(0.0, dot(n, rimL)), 2.6);
    float cel = mix(kd1, floor(kd1 * 4.5 + 0.35) / 4.5, 0.32);
    float shade = 0.38 + 0.54 * cel + 0.18 * kd2;
    vec3 halfV = normalize(keyL + vec3(0.0, 0.0, 1.0));
    float spec = pow(max(0.0, dot(n, halfV)), 26.0);
    vec3 lifted = max(uColor, vec3(0.16, 0.175, 0.195));
    vec3 col = lifted * shade + vec3(0.22) * spec + lifted * 0.11 * rim;
    if (uDim > 0.5) {
      float luma = dot(col, vec3(0.299, 0.587, 0.114));
      col = mix(col, vec3(luma) * 1.06 + vec3(0.05, 0.07, 0.09), 0.26);
    }
    gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
  }
`;
const VS_QUAD = `attribute vec2 aQuad; varying vec2 vUv; void main() { vUv = aQuad*0.5+0.5; gl_Position = vec4(aQuad,0.0,1.0); }`;
const FS_COMP = `
  precision highp float; varying vec2 vUv;
  uniform sampler2D uTexCol; uniform sampler2D uTexNrm; uniform sampler2D uTexDep;
  uniform vec2 uTexel; uniform float uLineScale;
  float unpackDepth(vec4 c) {
    if (c.a < 0.5) return 1.5;
    return dot(c.rgb, vec3(1.0, 1.0/255.0, 1.0/65025.0));
  }
  float edgeAt(vec2 uv) {
    vec2 t = uTexel * uLineScale;
    vec4 nC = texture2D(uTexNrm, uv);
    float dL = unpackDepth(texture2D(uTexDep, uv + vec2(-t.x, 0.0)));
    float dR = unpackDepth(texture2D(uTexDep, uv + vec2( t.x, 0.0)));
    float dD = unpackDepth(texture2D(uTexDep, uv + vec2(0.0, -t.y)));
    float dU = unpackDepth(texture2D(uTexDep, uv + vec2(0.0,  t.y)));
    float dLD = unpackDepth(texture2D(uTexDep, uv + vec2(-t.x, -t.y)));
    float dRU = unpackDepth(texture2D(uTexDep, uv + vec2( t.x,  t.y)));
    float dLU = unpackDepth(texture2D(uTexDep, uv + vec2(-t.x,  t.y)));
    float dRD = unpackDepth(texture2D(uTexDep, uv + vec2( t.x, -t.y)));
    float gxD = (dR - dL)*2.0 + (dRU - dLD) + (dRD - dLU);
    float gyD = (dU - dD)*2.0 + (dRU - dLD) + (dLU - dRD);
    float silEdge = smoothstep(0.014, 0.032, length(vec2(gxD, gyD)));
    float nrmEdge = 0.0;
    if (nC.a > 0.5) {
      vec3 n0 = nC.rgb*2.0 - 1.0;
      vec4 s1 = texture2D(uTexNrm, uv + vec2( t.x, 0.0));
      vec4 s2 = texture2D(uTexNrm, uv + vec2(-t.x, 0.0));
      vec4 s3 = texture2D(uTexNrm, uv + vec2(0.0,  t.y));
      vec4 s4 = texture2D(uTexNrm, uv + vec2(0.0, -t.y));
      float md = 0.0;
      if (s1.a > 0.5) md = max(md, 1.0 - dot(n0, s1.rgb*2.0 - 1.0));
      if (s2.a > 0.5) md = max(md, 1.0 - dot(n0, s2.rgb*2.0 - 1.0));
      if (s3.a > 0.5) md = max(md, 1.0 - dot(n0, s3.rgb*2.0 - 1.0));
      if (s4.a > 0.5) md = max(md, 1.0 - dot(n0, s4.rgb*2.0 - 1.0));
      nrmEdge = smoothstep(0.16, 0.34, md) * 0.88;
    }
    return clamp(max(silEdge, nrmEdge), 0.0, 1.0);
  }
  void main() {
    vec2 q = uTexel * 0.5;
    vec2 o0 = vUv + vec2(-q.x, -q.y), o1 = vUv + vec2(q.x, -q.y), o2 = vUv + vec2(-q.x, q.y), o3 = vUv + vec2(q.x, q.y);
    vec4 c0 = texture2D(uTexCol, o0), c1 = texture2D(uTexCol, o1), c2 = texture2D(uTexCol, o2), c3 = texture2D(uTexCol, o3);
    float e0 = edgeAt(o0), e1 = edgeAt(o1), e2 = edgeAt(o2), e3 = edgeAt(o3);
    vec3 ink = vec3(0.07, 0.09, 0.12);
    float aSum = 0.0; vec3 rgbSum = vec3(0.0);
    float a0 = max(c0.a, e0); rgbSum += mix(c0.rgb, ink, e0)*a0; aSum += a0;
    float a1 = max(c1.a, e1); rgbSum += mix(c1.rgb, ink, e1)*a1; aSum += a1;
    float a2 = max(c2.a, e2); rgbSum += mix(c2.rgb, ink, e2)*a2; aSum += a2;
    float a3 = max(c3.a, e3); rgbSum += mix(c3.rgb, ink, e3)*a3; aSum += a3;
    gl_FragColor = vec4((aSum > 1e-4) ? (rgbSum / aSum) : vec3(0.0), aSum * 0.25);
  }
`;

const progNrm = createProg(VS_MESH, FS_NRM);
const progDep = createProg(VS_MESH, FS_DEPTH);
const progCol = createProg(VS_MESH, FS_COLOR);
const progComp = createProg(VS_QUAD, FS_COMP);

for (const p of PARTS_DATA) {
  p.vbo = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, p.vbo);
  gl.bufferData(gl.ARRAY_BUFFER, p.vboData, gl.STATIC_DRAW);
}
const quadVbo = gl.createBuffer();
gl.bindBuffer(gl.ARRAY_BUFFER, quadVbo);
gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 1,-1, -1,1, -1,1, 1,-1, 1,1]), gl.STATIC_DRAW);

function makeFbo(w, h) {
  const tex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  const rb = gl.createRenderbuffer();
  gl.bindRenderbuffer(gl.RENDERBUFFER, rb);
  gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT16, w, h);
  const fb = gl.createFramebuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
  gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, rb);
  return { fb, tex, rb, w, h };
}

function vSub(a,b){ return [a[0]-b[0], a[1]-b[1], a[2]-b[2]]; }
function vDot(a,b){ return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]; }
function vCross(a,b){ return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]; }
function vNorm(a){ const l=Math.hypot(a[0],a[1],a[2])||1; return [a[0]/l, a[1]/l, a[2]/l]; }

function buildOrthoCamera(items, eyeDir, upVec, outW, outH, padFactor=1.15) {
  const fwd = vNorm(eyeDir);
  let right = vCross(fwd, upVec);
  right = (Math.hypot(right[0],right[1],right[2]) < 1e-5) ? [1,0,0] : vNorm(right);
  const up = vCross(right, fwd);

  let minX=1e9, maxX=-1e9, minY=1e9, maxY=-1e9, minZ=1e9, maxZ=-1e9;
  const corners = [];
  for (const it of items) {
    const b = it.part.bbox, o = it.offset || [0,0,0];
    for (const x of [b[0]+o[0], b[1]+o[0]])
      for (const y of [b[2]+o[1], b[3]+o[1]])
        for (const z of [b[4]+o[2], b[5]+o[2]]) {
          corners.push([x,y,z]);
          if (x<minX) minX=x; if (x>maxX) maxX=x;
          if (y<minY) minY=y; if (y>maxY) maxY=y;
          if (z<minZ) minZ=z; if (z>maxZ) maxZ=z;
        }
  }
  const center = [0.5*(minX+maxX), 0.5*(minY+maxY), 0.5*(minZ+maxZ)];
  const eye = [center[0]-fwd[0]*450, center[1]-fwd[1]*450, center[2]-fwd[2]*450];
  const uView = new Float32Array([
    right[0], up[0], -fwd[0], 0,
    right[1], up[1], -fwd[1], 0,
    right[2], up[2], -fwd[2], 0,
    -vDot(right, eye), -vDot(up, eye), vDot(fwd, eye), 1
  ]);
  let cxMin=1e9, cxMax=-1e9, cyMin=1e9, cyMax=-1e9, czMin=1e9, czMax=-1e9;
  for (const c of corners) {
    const rel = vSub(c, eye);
    const vx = vDot(rel, right), vy = vDot(rel, up), vz = vDot(rel, fwd);
    if (vx<cxMin) cxMin=vx; if (vx>cxMax) cxMax=vx;
    if (vy<cyMin) cyMin=vy; if (vy>cyMax) cyMax=vy;
    if (vz<czMin) czMin=vz; if (vz>czMax) czMax=vz;
  }
  const aspect = outW / outH;
  let spanX = Math.max(1.0, (cxMax - cxMin) * padFactor);
  let spanY = Math.max(1.0, (cyMax - cyMin) * padFactor);
  if (spanX / spanY > aspect) spanY = spanX / aspect; else spanX = spanY * aspect;
  const midX = 0.5*(cxMin+cxMax), midY = 0.5*(cyMin+cyMax);
  const l = midX-0.5*spanX, r = midX+0.5*spanX, b = midY-0.5*spanY, t = midY+0.5*spanY;
  const n = Math.max(1.0, czMin - 25.0), f = czMax + 25.0;
  const uProj = new Float32Array([
    2/(r-l), 0, 0, 0,
    0, 2/(t-b), 0, 0,
    0, 0, -2/(f-n), 0,
    -(r+l)/(r-l), -(t+b)/(t-b), -(f+n)/(f-n), 1
  ]);
  function projectPt(pt) {
    const rel = vSub(pt, eye);
    return [((vDot(rel,right)-midX)/(0.5*spanX)*0.5+0.5)*100, (0.5-(vDot(rel,up)-midY)/(0.5*spanY)*0.5)*100];
  }
  return { uView, uProj, projectPt };
}

function drawMeshPass(prog, items, uView, uProj, isColorPass) {
  gl.useProgram(prog);
  gl.uniformMatrix4fv(gl.getUniformLocation(prog, "uView"), false, uView);
  gl.uniformMatrix4fv(gl.getUniformLocation(prog, "uProj"), false, uProj);
  const locPos = gl.getAttribLocation(prog, "aPos"), locNrm = gl.getAttribLocation(prog, "aNrm");
  const locOff = gl.getUniformLocation(prog, "uOffset");
  const locCol = isColorPass ? gl.getUniformLocation(prog, "uColor") : null;
  const locDim = isColorPass ? gl.getUniformLocation(prog, "uDim") : null;
  gl.enableVertexAttribArray(locPos); gl.enableVertexAttribArray(locNrm);
  for (const it of items) {
    gl.bindBuffer(gl.ARRAY_BUFFER, it.part.vbo);
    gl.vertexAttribPointer(locPos, 3, gl.FLOAT, false, 24, 0);
    gl.vertexAttribPointer(locNrm, 3, gl.FLOAT, false, 24, 12);
    const o = it.offset || [0,0,0];
    gl.uniform3f(locOff, o[0], o[1], o[2]);
    if (isColorPass) {
      gl.uniform3f(locCol, it.part.rgb[0], it.part.rgb[1], it.part.rgb[2]);
      gl.uniform1f(locDim, it.dim ? 1.0 : 0.0);
    }
    gl.drawArrays(gl.TRIANGLES, 0, it.part.vertCount);
  }
}

let cachedFbos = null;
function ensureFbos(ssW, ssH) {
  if (cachedFbos && cachedFbos.w === ssW && cachedFbos.h === ssH) return cachedFbos;
  cachedFbos = { w: ssW, h: ssH, nrm: makeFbo(ssW, ssH), dep: makeFbo(ssW, ssH), col: makeFbo(ssW, ssH) };
  return cachedFbos;
}

function renderScene(items, eyeDir, upVec, outW, outH, padFactor=1.15, lineScale=1.2) {
  const ssW = outW * 2, ssH = outH * 2;
  const fbos = ensureFbos(ssW, ssH);
  const cam = buildOrthoCamera(items, eyeDir, upVec || [0,0,1], outW, outH, padFactor);
  gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL);
  gl.bindFramebuffer(gl.FRAMEBUFFER, fbos.nrm.fb); gl.viewport(0,0,ssW,ssH);
  gl.clearColor(0.5,0.5,1.0,0.0); gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  drawMeshPass(progNrm, items, cam.uView, cam.uProj, false);

  gl.bindFramebuffer(gl.FRAMEBUFFER, fbos.dep.fb); gl.viewport(0,0,ssW,ssH);
  gl.clearColor(1,1,1,0); gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  drawMeshPass(progDep, items, cam.uView, cam.uProj, false);

  gl.bindFramebuffer(gl.FRAMEBUFFER, fbos.col.fb); gl.viewport(0,0,ssW,ssH);
  gl.clearColor(0,0,0,0); gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  drawMeshPass(progCol, items, cam.uView, cam.uProj, true);

  glCanvas.width = outW; glCanvas.height = outH;
  gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0,0,outW,outH);
  gl.disable(gl.DEPTH_TEST); gl.clearColor(0,0,0,0); gl.clear(gl.COLOR_BUFFER_BIT);
  gl.useProgram(progComp);
  gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, fbos.col.tex);
  gl.uniform1i(gl.getUniformLocation(progComp, "uTexCol"), 0);
  gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, fbos.nrm.tex);
  gl.uniform1i(gl.getUniformLocation(progComp, "uTexNrm"), 1);
  gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, fbos.dep.tex);
  gl.uniform1i(gl.getUniformLocation(progComp, "uTexDep"), 2);
  gl.uniform2f(gl.getUniformLocation(progComp, "uTexel"), 1.0/ssW, 1.0/ssH);
  gl.uniform1f(gl.getUniformLocation(progComp, "uLineScale"), lineScale);
  const locQ = gl.getAttribLocation(progComp, "aQuad");
  gl.bindBuffer(gl.ARRAY_BUFFER, quadVbo);
  gl.enableVertexAttribArray(locQ); gl.vertexAttribPointer(locQ, 2, gl.FLOAT, false, 0, 0);
  gl.drawArrays(gl.TRIANGLES, 0, 6);
  return { dataUrl: glCanvas.toDataURL("image/png"), projectPt: cam.projectPt };
}

function renderSvgOverlays(svgEl, wPx, hPx, projectPt, arrows, arcs) {
  svgEl.setAttribute("viewBox", `0 0 ${wPx} ${hPx}`);
  let html = "";
  for (const ar of (arrows || [])) {
    const p1 = projectPt(ar.from), p2 = projectPt(ar.to);
    const x1 = p1[0]*0.01*wPx, y1 = p1[1]*0.01*hPx, x2 = p2[0]*0.01*wPx, y2 = p2[1]*0.01*hPx;
    const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy);
    if (len < 6) continue;
    const ux = dx/len, uy = dy/len, nx = -uy, ny = ux;
    const headLen = ar.head_len || 16, headHalfW = ar.head_half_w || 8.5;
    const sx = x2 - ux*(headLen-2), sy = y2 - uy*(headLen-2);
    const bx = x2 - ux*headLen, by = y2 - uy*headLen;
    const pts = `${x2.toFixed(1)},${y2.toFixed(1)} ${(bx+nx*headHalfW).toFixed(1)},${(by+ny*headHalfW).toFixed(1)} ${(bx-nx*headHalfW).toFixed(1)},${(by-ny*headHalfW).toFixed(1)}`;
    const col = ar.color || "#e3000b";
    if (ar.dashed_guide) {
      html += `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke="#ffffff" stroke-width="4.5" stroke-dasharray="6,5" opacity="0.85"/>`;
      html += `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke="#14212b" stroke-width="2" stroke-dasharray="6,5" opacity="0.75"/>`;
    }
    html += `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${sx.toFixed(1)}" y2="${sy.toFixed(1)}" stroke="#ffffff" stroke-width="8.5" stroke-linecap="round"/>`;
    html += `<polygon points="${pts}" fill="#ffffff" stroke="#ffffff" stroke-width="4.5" stroke-linejoin="round"/>`;
    html += `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${sx.toFixed(1)}" y2="${sy.toFixed(1)}" stroke="${col}" stroke-width="4.8" stroke-linecap="round"/>`;
    html += `<polygon points="${pts}" fill="${col}"/>`;
  }
  for (const arc of (arcs || [])) {
    const [cx, cy, cz] = arc.center;
    const r = arc.radius || 32, a0 = arc.start_deg, a1 = arc.end_deg;
    const steps = 24;
    const pts = [];
    for (let i = 0; i <= steps; i++) {
      const deg = a0 + (a1 - a0) * (i / steps);
      const rad = deg * Math.PI / 180;
      let p3 = [cx, cy, cz];
      const ax = (arc.axis || "y").toLowerCase();
      if (ax === "y") p3 = [cx + r*Math.cos(rad), cy, cz + r*Math.sin(rad)];
      else if (ax === "x") p3 = [cx, cy + r*Math.cos(rad), cz + r*Math.sin(rad)];
      else p3 = [cx + r*Math.cos(rad), cy + r*Math.sin(rad), cz];
      const uv = projectPt(p3);
      pts.push([uv[0]*0.01*wPx, uv[1]*0.01*hPx]);
    }
    const dStr = pts.map((p, i) => `${i===0?'M':'L'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
    const last = pts[pts.length - 1], prev = pts[pts.length - 2];
    const lSeg = Math.hypot(last[0]-prev[0], last[1]-prev[1]) || 1;
    const ux = (last[0]-prev[0])/lSeg, uy = (last[1]-prev[1])/lSeg, nx = -uy, ny = ux;
    const tipX = last[0] + ux*8, tipY = last[1] + uy*8;
    const hPts = `${tipX.toFixed(1)},${tipY.toFixed(1)} ${(last[0]-ux*6+nx*8).toFixed(1)},${(last[1]-uy*6+ny*8).toFixed(1)} ${(last[0]-ux*6-nx*8).toFixed(1)},${(last[1]-uy*6-ny*8).toFixed(1)}`;
    const col = arc.color || "#ffd800";
    html += `<path d="${dStr}" fill="none" stroke="#ffffff" stroke-width="8" stroke-linecap="round"/>`;
    html += `<polygon points="${hPts}" fill="#ffffff" stroke="#ffffff" stroke-width="4" stroke-linejoin="round"/>`;
    html += `<path d="${dStr}" fill="none" stroke="${col}" stroke-width="4.5" stroke-linecap="round"/>`;
    html += `<polygon points="${hPts}" fill="${col}" stroke="#14212b" stroke-width="1.5" stroke-linejoin="round"/>`;
  }
  svgEl.innerHTML = html;
}

function makeThumb(partName, eyeDir, upVec, w=240, h=195) {
  return renderScene([{ part: PARTS_BY_NAME[partName], offset: [0,0,0] }], eyeDir || [-0.62, 0.65, -0.48], upVec || [0,0,1], w, h, 1.18, 1.35).dataUrl;
}

function resolveSceneItems(sceneSpec) {
  if (sceneSpec.all_parts) {
    const offs = sceneSpec.offsets || {};
    const dims = new Set(sceneSpec.dim_parts || []);
    return PARTS_DATA.map(p => ({ part: p, offset: offs[p.name] || [0,0,0], dim: dims.has(p.name) }));
  }
  return (sceneSpec.items || []).map(it => ({
    part: PARTS_BY_NAME[it.part],
    offset: it.offset || [0,0,0],
    dim: Boolean(it.dim),
  }));
}

// Build DOM pages from SPEC
const root = document.getElementById("booklet-root");
const totalPages = 2 + (SPEC.pages || []).length;
const stripes = SPEC.stripe_colors || DEFAULT_COLORS;
const statsHtml = (SPEC.stats || []).map(s => `<div class="stat-pill"><div class="num">${s.num}</div><div class="lbl">${s.label}</div></div>`).join("");

let pagesHtml = `
<div class="page page-cover">
  <div class="cover-stripe-bar">${stripes.map(c => `<div style="background:${c}"></div>`).join("")}</div>
  <div class="lego-badge">${SPEC.badge_top || "X2D BUILD"}<span>${SPEC.badge_sub || "MANUAL"}</span></div>
  <div class="cover-title-block">
    <div class="cover-kicker">${SPEC.kicker || ""}</div>
    <h1 class="cover-title">${SPEC.title || "Assembly Manual"}</h1>
    <div class="cover-subtitle">${SPEC.subtitle || ""}</div>
  </div>
  <div class="cover-hero-wrap"><img id="img-cover-hero" alt="Cover Hero"></div>
  <div class="cover-stats-row">${statsHtml}</div>
  <div class="cover-feature-card">
    <h3>${(SPEC.cover_feature && SPEC.cover_feature.heading) || "Feature"}</h3>
    <img id="img-cover-feature" alt="Feature">
    <p>${(SPEC.cover_feature && SPEC.cover_feature.text) || ""}</p>
  </div>
  <div class="page-footer"><span>${SPEC.footer_left || ""}</span><span class="page-num-badge">1 / ${totalPages}</span></div>
</div>

<div class="page">
  <div class="bom-header">
    <div><h2>${(SPEC.bom && SPEC.bom.heading) || "Parts Inventory &amp; Color Plates"}</h2><p>${(SPEC.bom && SPEC.bom.subtitle) || ""}</p></div>
    <div style="font-size:13px;font-weight:900;color:#14212b;background:#ffffff;border:2.5px solid #7cb0cf;padding:6px 14px;border-radius:10px;">${(SPEC.bom && SPEC.bom.summary_badge) || ""}</div>
  </div>
  <div class="bom-grid" id="bom-grid"></div>
  <div class="print-tips-bar">${((SPEC.bom && SPEC.bom.tips) || []).map(t => `<div>${t}</div>`).join("")}</div>
  <div class="page-footer"><span>${(SPEC.bom && SPEC.bom.footer) || "BILL OF MATERIALS"}</span><span class="page-num-badge">2 / ${totalPages}</span></div>
</div>
`;

const pendingViewports = [];
const pendingPartsBoxes = [];

(SPEC.pages || []).forEach((pg, pgIdx) => {
  const pageNo = pgIdx + 3;
  if (pg.layout === "split") {
    const colsHtml = (pg.steps || []).map((st, sIdx) => {
      const uid = `p${pageNo}_s${sIdx}`;
      pendingPartsBoxes.push({ id: `pbox_${uid}`, entries: st.parts_box || [] });
      pendingViewports.push({ id: `vp_${uid}`, spec: st.scene });
      const badgeHtml = st.badge ? `<div class="action-badge ${st.badge.variant || ''}" style="${st.badge.style || 'right:26px;top:128px;'}">${st.badge.text}</div>` : "";
      return `<div class="split-col">
        <div class="step-header-cluster"><div class="step-num">${st.num}</div><div class="parts-box" id="pbox_${uid}"></div></div>
        ${badgeHtml}
        <div class="scene-viewport" id="vp_${uid}" style="${st.viewport_style || 'left:10px;right:10px;top:114px;bottom:84px;'}"><img class="scene-img"><svg class="arrow-layer"></svg></div>
        <div class="step-caption-pill"><div class="cap-title">${st.title}</div><div class="cap-desc">${st.desc}</div></div>
      </div>`;
    }).join("");
    pagesHtml += `<div class="page"><div class="split-2col">${colsHtml}</div><div class="page-footer"><span>${pg.footer || ""}</span><span class="page-num-badge">${pageNo} / ${totalPages}</span></div></div>`;
  } else {
    const st = (pg.steps || [])[0];
    const uid = `p${pageNo}_full`;
    if (st.parts_box && st.parts_box.length > 0) {
      pendingPartsBoxes.push({ id: `pbox_${uid}`, entries: st.parts_box });
    }
    pendingViewports.push({ id: `vp_${uid}`, spec: st.scene });
    const pboxInner = (st.parts_box && st.parts_box.length > 0)
      ? ""
      : `<div style="font-size:13px;font-weight:900;color:#14212b;text-transform:uppercase;letter-spacing:0.04em;padding:2px 6px;">${st.header_banner || st.title}</div>`;
    const badgesHtml = (st.badges || (st.badge ? [st.badge] : [])).map(b =>
      `<div class="action-badge ${b.variant || ''}" style="${b.style || 'right:38px;top:34px;'}">${b.text}</div>`
    ).join("");
    const calloutsHtml = (st.callouts || []).map((co, cIdx) => {
      const cid = `vp_${uid}_co${cIdx}`;
      pendingViewports.push({ id: cid, spec: co.scene });
      const foot = co.caption ? `<div style="position:absolute;bottom:10px;left:12px;right:12px;text-align:center;font-size:11px;font-weight:800;color:#14212b;">${co.caption}</div>` : "";
      const vpInset = co.caption ? "inset:14px 8px 38px 8px;" : "inset:8px;";
      return `<div class="subasm-callout" style="${co.style || 'right:34px;top:24px;width:340px;height:210px;'}">
        <div class="subasm-mult" style="${co.mult_style || ''}">${co.mult || '1×'}</div>
        <div class="scene-viewport" id="${cid}" style="${vpInset}"><img class="scene-img"><svg class="arrow-layer"></svg></div>
        ${foot}
      </div>`;
    }).join("");
    pagesHtml += `<div class="page"><div class="full-step">
      <div class="step-header-cluster"><div class="step-num">${st.num}</div><div class="parts-box" id="pbox_${uid}">${pboxInner}</div></div>
      ${badgesHtml}
      ${calloutsHtml}
      <div class="scene-viewport" id="vp_${uid}" style="${st.viewport_style || 'left:28px;right:28px;top:106px;bottom:78px;'}"><img class="scene-img"><svg class="arrow-layer"></svg></div>
      <div class="step-caption-pill" style="${st.caption_style || 'max-width:620px;'}"><div class="cap-title">${st.title}</div><div class="cap-desc">${st.desc}</div></div>
    </div><div class="page-footer"><span>${pg.footer || ""}</span><span class="page-num-badge">${pageNo} / ${totalPages}</span></div></div>`;
  }
});

root.innerHTML = pagesHtml;

// Render Cover
const heroCfg = SPEC.cover_hero || {};
document.getElementById("img-cover-hero").src = renderScene(
  PARTS_DATA.map(p => ({ part: p, offset: [0,0,0] })),
  heroCfg.eye || [-0.66, 0.66, -0.38], heroCfg.up || [0,0,1], 1500, 1020, heroCfg.pad || 1.10, 1.25
).dataUrl;

if (SPEC.cover_feature) {
  const fCfg = SPEC.cover_feature;
  document.getElementById("img-cover-feature").src = renderScene(
    resolveSceneItems({ all_parts: true, offsets: fCfg.offsets || {} }),
    fCfg.eye || [-0.72, 0.56, -0.40], fCfg.up || [0,0,1], 680, 400, fCfg.pad || 1.10, 1.3
  ).dataUrl;
}

// Render BOM
const bomGrid = document.getElementById("bom-grid");
bomGrid.innerHTML = ((SPEC.bom && SPEC.bom.items) || []).map(b => {
  const p = PARTS_BY_NAME[b.part];
  const url = makeThumb(b.part, b.eye, b.up, 250, 210);
  return `<div class="bom-card">
    <img src="${url}" alt="${b.label}">
    <div class="bom-meta">
      <div class="bom-qty">${b.qty}×</div>
      <div class="bom-name">${b.label}</div>
      <div class="bom-chip"><span class="swatch-dot" style="background:${p.color}"></span>${b.plate || ""}</div>
    </div>
  </div>`;
}).join("");

// Render Step Parts Boxes
for (const pb of pendingPartsBoxes) {
  document.getElementById(pb.id).innerHTML = pb.entries.map(e => {
    const url = makeThumb(e.part, e.eye, e.up, 220, 180);
    return `<div class="parts-box-item"><img src="${url}" alt="${e.label}"><div class="p-qty">${e.qty}×</div><div class="p-lbl">${e.label}</div></div>`;
  }).join("");
}

// Render Step & Callout Viewports
for (const pv of pendingViewports) {
  const vp = document.getElementById(pv.id);
  const rect = vp.getBoundingClientRect();
  const wPx = Math.max(200, Math.round(rect.width)), hPx = Math.max(140, Math.round(rect.height));
  const sc = pv.spec;
  const items = resolveSceneItems(sc);
  const res = renderScene(items, sc.eye || [-0.65, 0.65, -0.40], sc.up || [0,0,1], Math.round(wPx*1.75), Math.round(hPx*1.75), sc.pad || 1.16, 1.2);
  vp.querySelector("img.scene-img").src = res.dataUrl;
  const svg = vp.querySelector("svg.arrow-layer");
  if (svg && ((sc.arrows && sc.arrows.length) || (sc.arcs && sc.arcs.length))) {
    renderSvgOverlays(svg, wPx, hPx, res.projectPt, sc.arrows, sc.arcs);
  }
}

document.title = "MANUAL_RENDER_COMPLETE";
</script>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description="Build a LEGO-Creator-style visual PDF assembly manual from a Bambu Studio .3mf archive.")
    parser.add_argument("--3mf", dest="path_3mf", required=True, help="Input Bambu Studio .3mf file with <assemble_item> 3D poses.")
    parser.add_argument("--spec", required=True, help="JSON specification file defining cover, BOM, and step scenes.")
    parser.add_argument("--output", "-o", required=True, help="Output PDF file path.")
    args = parser.parse_args()

    chrome_bin = find_chrome_binary()
    parts, fil_colors = load_3mf_assembly_parts(args.path_3mf)
    with open(args.spec, "r", encoding="utf-8") as sf:
        spec = json.load(sf)

    html_str = (
        HTML_SHELL
        .replace("__PARTS_JSON__", json.dumps(parts))
        .replace("__SPEC_JSON__", json.dumps(spec))
        .replace("__COLORS_JSON__", json.dumps(fil_colors))
    )

    with tempfile.NamedTemporaryFile(mode="w", suffix=".html", encoding="utf-8", delete=False) as tf:
        html_path = tf.name
        tf.write(html_str)

    try:
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        cmd = [
            chrome_bin,
            "--headless=new",
            "--disable-gpu-sandbox",
            "--no-pdf-header-footer",
            "--print-background",
            "--virtual-time-budget=6000",
            f"--print-to-pdf={os.path.abspath(args.output)}",
            f"file://{html_path}",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if res.returncode != 0 or not os.path.exists(args.output):
            raise RuntimeError(f"Headless Chrome failed ({res.returncode}): {res.stderr[-500:]}")
        print(f"Successfully generated LEGO-style assembly manual: {args.output} ({os.path.getsize(args.output):,} bytes, {len(parts)} parts)")
    finally:
        if os.path.exists(html_path):
            os.remove(html_path)


if __name__ == "__main__":
    main()
