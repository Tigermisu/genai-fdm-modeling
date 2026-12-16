#!/usr/bin/env python3
"""
build_bambu_multiplate_3mf.py

Compiles multiple 3MF or STL mesh files into a native Bambu Studio multi-plate
project (.3mf) archive with pre-configured build plates and slicer settings
(infill, layer height, supports, temperatures, nozzle diameters).

Usage:
  python3 build_bambu_multiplate_3mf.py --manifest plates.json --output project.3mf
  python3 build_bambu_multiplate_3mf.py --input-files part1.3mf part2.3mf --output project.3mf
"""

import os
import sys
import glob
import math
import argparse
import struct
import uuid
import zipfile
import json
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as xml_escape

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS_DIR = os.path.join(SKILL_DIR, 'assets')
DEFAULT_SETTINGS_JSON = os.path.join(ASSETS_DIR, 'default_bambu_project_settings.json')
BAMBU_APP_PROFILES_DIR = '/Applications/BambuStudio.app/Contents/Resources/profiles/BBL'

FILAMENT_META_SKIP_KEYS = {
    'type', 'name', 'from', 'instantiation', 'inherits', 'include',
    'compatible_printers', 'setting_id', 'description', 'filament_id',
    'filament_settings_id',
    'filament_contact_safe', 'filament_emission_safe', 'filament_ingredients_safe',
    'filament_long_retractions_when_ec', 'filament_retraction_distances_when_ec'
}

SHORTHAND_FILAMENT_MAP = {
    'pla': 'Bambu PLA Basic',
    'petg': 'Bambu PETG Basic',
    'tpu': 'Bambu TPU 95A',
    'abs': 'Bambu ABS',
    'asa': 'Bambu ASA',
    'pc': 'Bambu PC',
    'pa': 'Generic PA',
    'nylon': 'Generic PA',
    'paht-cf': 'Bambu PAHT-CF',
    'ppa-cf': 'Bambu PPA-CF',
    'petg-cf': 'Bambu PETG-CF',
    'pla-cf': 'Bambu PLA-CF',
}

PROC_PER_FILAMENT_SINGLE_KEYS = {
    'enable_overhang_bridge_fan',
    'enable_pressure_advance',
    'pressure_advance',
    'overhang_threshold_participating_cooling',
    'pre_start_fan_time',
    'ironing_fan_speed',
    'first_x_layer_part_fan_speed',
}

DEFAULT_FILAMENT_COLORS = {
    'PLA': '#C1C1C1',
    'PETG': '#4F2C1D',
    'TPU': '#161616',
    'ABS': '#2B2B2B',
    'ASA': '#E8E8E8',
    'PC': '#D0E0E3',
    'PA': '#333333',
    'PA-CF': '#222222',
    'PET-CF': '#222222',
}

def _norm_num_str(s):
    if isinstance(s, str) and s.endswith('.0'):
        try:
            float(s)
            return s[:-2]
        except ValueError:
            pass
    return s

def _load_bambu_raw_json(subdir, name):
    subdir_path = os.path.join(BAMBU_APP_PROFILES_DIR, subdir)
    p1 = os.path.join(subdir_path, name + '.json')
    p2 = os.path.join(subdir_path, name.replace('/', '-') + '.json')
    path = p1 if os.path.exists(p1) else (p2 if os.path.exists(p2) else None)
    if not path:
        return None
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)

def _get_6_per_filament_keys():
    tpl = _load_bambu_raw_json('filament', 'fdm_filament_template_direct_bowden_e3d') or {}
    keys = {k for k, v in tpl.items() if isinstance(v, list) and len(v) == 6}
    keys.update({
        'nozzle_temperature', 'nozzle_temperature_initial_layer',
        'filament_flow_ratio', 'filament_max_volumetric_speed'
    })
    return keys

def resolve_bambu_system_profile(subdir, name):
    """Recursively resolve a Bambu Studio system profile (inherits -> include -> self)."""
    d = _load_bambu_raw_json(subdir, name)
    if not d:
        return None
    res = {}
    parent = d.get('inherits')
    if parent:
        parent_d = resolve_bambu_system_profile(subdir, parent)
        if parent_d:
            res.update(parent_d)
    for inc in d.get('include', []):
        inc_d = resolve_bambu_system_profile(subdir, inc)
        if inc_d:
            res.update(inc_d)
    for k, v in d.items():
        if k in ('inherits', 'include'):
            continue
        res[k] = v
    if subdir == 'filament':
        keys_6 = _get_6_per_filament_keys()
        for k in keys_6:
            if k in res and isinstance(res[k], list) and len(res[k]) == 1:
                res[k] = res[k] * 6
    for k, v in list(res.items()):
        if isinstance(v, list):
            res[k] = [_norm_num_str(x) for x in v]
        elif isinstance(v, str):
            res[k] = _norm_num_str(v)
    return res

def find_bambu_x2d_filament_preset(query, nozzle_str='0.4'):
    """
    Find the official Bambu Lab X2D filament preset name for the requested filament and nozzle size.
    Handles Bambu Studio's naming quirk where 0.6mm nozzle presets are named 'Bambu <Mat> @BBL X2D'
    (without '0.6 nozzle') for all materials except Bambu PLA Basic, and 0.8mm nozzle presets use
    '@BBL X2D' for TPU 95A, PPA-CF, and Generic profiles.
    """
    q = query.strip()
    if '@BBL X2D' in q:
        # Check if exact preset exists and is compatible with target nozzle
        raw = _load_bambu_raw_json('filament', q)
        if raw:
            compat = raw.get('compatible_printers', [])
            target_printer = f"Bambu Lab X2D {nozzle_str} nozzle"
            if not compat or target_printer in compat:
                return raw.get('name', q)
        # Strip @BBL X2D suffix and re-resolve for target nozzle
        q = q.split('@BBL X2D')[0].strip()

    if q.lower() in SHORTHAND_FILAMENT_MAP:
        q = SHORTHAND_FILAMENT_MAP[q.lower()]

    if not q.lower().startswith(('bambu ', 'generic ')):
        q_candidates = [f"Bambu {q}", q, f"Generic {q}"]
    else:
        q_candidates = [q]

    target_printer = f"Bambu Lab X2D {nozzle_str} nozzle"
    fil_dir = os.path.join(BAMBU_APP_PROFILES_DIR, 'filament')
    if os.path.isdir(fil_dir):
        best_incompatible_fallback = None
        for cand in q_candidates:
            # Try nozzle-specific and base X2D filenames first
            for suffix in (f"@BBL X2D {nozzle_str} nozzle", "@BBL X2D", "@BBL X2D 0.4 nozzle"):
                full_name = f"{cand} {suffix}"
                raw = _load_bambu_raw_json('filament', full_name)
                if raw:
                    compat = raw.get('compatible_printers', [])
                    if target_printer in compat:
                        return raw.get('name', full_name)
                    if best_incompatible_fallback is None:
                        best_incompatible_fallback = raw.get('name', full_name)
        # Case-insensitive scan across all @BBL X2D filament profiles
        q_low = q.lower().replace('/', '-')
        for path in sorted(glob.glob(os.path.join(fil_dir, '*@BBL X2D*.json'))):
            bname = os.path.splitext(os.path.basename(path))[0].lower()
            if q_low in bname:
                with open(path, 'r', encoding='utf-8') as f:
                    raw = json.load(f)
                compat = raw.get('compatible_printers', [])
                if target_printer in compat:
                    return raw.get('name')
                if best_incompatible_fallback is None:
                    best_incompatible_fallback = raw.get('name')
        if best_incompatible_fallback:
            print(
                f"Warning: Filament preset '{best_incompatible_fallback}' is not officially compatible "
                f"with '{target_printer}' in Bambu Studio (e.g. CF/TPU on 0.2mm nozzle)."
            )
            return best_incompatible_fallback

    # Fallback if BambuStudio.app is not installed
    if 'pla basic' in q.lower():
        return f"Bambu PLA Basic @BBL X2D {nozzle_str} nozzle"
    base_q = q if q.lower().startswith(('bambu ', 'generic ')) else f"Bambu {q}"
    if nozzle_str == '0.6':
        return f"{base_q} @BBL X2D"
    if nozzle_str == '0.8' and (
        base_q.lower().startswith('generic ')
        or 'tpu' in base_q.lower()
        or 'ppa-cf' in base_q.lower()
    ):
        return f"{base_q} @BBL X2D"
    return f"{base_q} @BBL X2D {nozzle_str} nozzle"

def compute_adaptive_layer_height_profile(mesh, first_layer_h=0.20, min_h=0.08, max_h=0.28, default_h=0.20, quality_factor=0.0, smooth_radius=1, smooth_passes=6):
    """
    Exact Python implementation of Bambu Studio / Slic3r's C++:
      - Slic3r::layer_height_profile_adaptive (SlicingAdaptive::next_layer_height)
      - Slic3r::smooth_height_profile (6-pass detail-weighted Gaussian filter)
    Returns a list of (z, h) pairs formatted for Metadata/layer_heights_profile.txt.
    """
    verts, tris = mesh['verts'], mesh['tris']
    min_z_mesh, max_z_mesh = mesh['bbox'][4], mesh['bbox'][5]
    obj_h = max_z_mesh - min_z_mesh
    if obj_h <= first_layer_h + 1e-4:
        return [(0.0, first_layer_h), (obj_h, first_layer_h)]

    faces = []
    for v1, v2, v3 in tris:
        p1, p2, p3 = verts[v1], verts[v2], verts[v3]
        z1, z2, z3 = p1[2] - min_z_mesh, p2[2] - min_z_mesh, p3[2] - min_z_mesh
        fz_min, fz_max = min(z1, z2, z3), max(z1, z2, z3)
        ux, uy, uz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
        vx, vy, vz = p3[0] - p1[0], p3[1] - p1[1], p3[2] - p1[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        norm = math.hypot(nx, ny, nz)
        if norm < 1e-9:
            continue
        n_cos = abs(nz) / norm
        n_sin = math.hypot(nx, ny) / norm
        faces.append((fz_min, fz_max, n_cos, n_sin))
    faces.sort(key=lambda x: (x[0], x[1]))

    if quality_factor < 0.5:
        t = 2.0 * quality_factor
        base_h = (1.0 - t) * min_h + t * default_h
    else:
        t = 2.0 * (1.0 - quality_factor)
        base_h = (1.0 - t) * max_h + t * default_h

    scale = base_h * 1.44
    cap = base_h / 0.184
    n_faces = len(faces)

    def next_h(print_z, cur_idx):
        h = max_h
        first_hit = False
        i = cur_idx
        while i < n_faces:
            fz_min, fz_max, n_cos, n_sin = faces[i]
            if fz_min >= print_z + h:
                break
            if fz_max > print_z:
                if not first_hit:
                    cur_idx = i
                    first_hit = True
                if print_z + 1e-4 <= fz_max:
                    if n_cos > 1e-5:
                        fh = scale * math.sqrt(n_sin / n_cos)
                        if fh > cap:
                            fh = cap
                    else:
                        fh = 1e38
                    if fz_min > print_z:
                        fh = max(fh, fz_min - print_z)
                    if fh < h:
                        h = fh
            i += 1
        if h < min_h:
            h = min_h
        if h > max_h:
            h = max_h
        return h, cur_idx

    max_delta = 0.04
    z_arr = [0.0, first_layer_h]
    h_arr = [first_layer_h, first_layer_h]
    cur_z = first_layer_h
    cur_facet = 0
    prev_h = first_layer_h

    while cur_z + 1e-4 < obj_h:
        nh, cur_facet = next_h(cur_z, cur_facet)
        if nh - prev_h > max_delta:
            nh = prev_h + max_delta
        elif prev_h - nh > max_delta:
            nh = prev_h - max_delta
        nh = min(max(nh, min_h), max_h)
        z_arr.append(cur_z)
        h_arr.append(nh)
        cur_z += nh
        prev_h = nh

    # Match Slic3r tail adjustment at top of object
    if len(z_arr) > 2:
        rem = obj_h - z_arr[-1]
        if rem < min_h and len(z_arr) >= 3:
            z_arr[-1] = obj_h
        else:
            z_arr.append(obj_h)
            h_arr.append(prev_h)

    if smooth_radius and smooth_radius > 0 and len(h_arr) > 6:
        r = max(int(smooth_radius), 1)
        sigma = 0.3 * (r - 1) + 0.8
        gauss = [math.exp(-(i * i) / (2.0 * sigma * sigma)) / math.sqrt(2.0 * math.pi * sigma * sigma) for i in range(-r, r + 1)]
        inv_range = 1.0 / (max_h - min_h) if max_h > min_h else 1.0
        h_cur = list(h_arr)
        for _ in range(smooth_passes):
            h_next = list(h_cur)
            for i in range(2, len(h_cur)):
                w_sum = 0.0
                val_sum = 0.0
                for j in range(max(2, i - r), min(len(h_cur) - 1, i + r) + 1):
                    w = gauss[j - i + r] * math.sqrt(abs(max_h - h_cur[j]) * inv_range)
                    val_sum += w * h_cur[j]
                    w_sum += w
                if w_sum > 0.0:
                    h_next[i] = min(max(val_sum / w_sum, min_h), max_h)
            h_cur = h_next
        h_arr = h_cur

    return list(zip(z_arr, h_arr))


def load_mesh_3mf(filepath):
    """Extract vertices, triangles, and bounding box from a 3MF file (supports both raw OpenSCAD 3MF and Bambu Production Extension 3MF)."""
    with zipfile.ZipFile(filepath, 'r') as z:
        # Prefer 3D/Objects/*.model (Bambu Production Extension) if present, else 3D/3dmodel.model
        names = z.namelist()
        candidate_models = [n for n in names if n.startswith('3D/Objects/') and n.endswith('.model')]
        for n in names:
            if n.endswith('.model') and n not in candidate_models:
                candidate_models.append(n)
        if not candidate_models:
            raise ValueError(f"No .model file found in 3MF archive: {filepath}")

        verts = []
        tris = []
        for model_name in candidate_models:
            with z.open(model_name) as f:
                root = ET.fromstring(f.read())
                ns = {'m': 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'}
                objs = root.findall('.//m:object', ns)
                if not objs:
                    objs = root.findall('.//object')
                    ns = {}
                for obj in objs:
                    mesh = obj.find('m:mesh', ns) if ns else obj.find('mesh')
                    if mesh is None:
                        continue
                    verts_el = mesh.find('m:vertices', ns).findall('m:vertex', ns) if ns else mesh.find('vertices').findall('vertex')
                    tris_el = mesh.find('m:triangles', ns).findall('m:triangle', ns) if ns else mesh.find('triangles').findall('triangle')
                    v_offset = len(verts)
                    for v in verts_el:
                        verts.append((float(v.get('x')), float(v.get('y')), float(v.get('z'))))
                    for t in tris_el:
                        tris.append((int(t.get('v1')) + v_offset, int(t.get('v2')) + v_offset, int(t.get('v3')) + v_offset))
            if verts:
                break

        if not verts:
            raise ValueError(f"No <mesh> found in any .model inside {filepath}")

        min_x = min(v[0] for v in verts)
        max_x = max(v[0] for v in verts)
        min_y = min(v[1] for v in verts)
        max_y = max(v[1] for v in verts)
        min_z = min(v[2] for v in verts)
        max_z = max(v[2] for v in verts)

        return {
            'verts': verts,
            'tris': tris,
            'bbox': (min_x, max_x, min_y, max_y, min_z, max_z),
            'size': (max_x - min_x, max_y - min_y, max_z - min_z)
        }

def load_mesh_stl(filepath):
    """Load vertices and triangles from a binary or ASCII STL file with vertex deduplication."""
    with open(filepath, 'rb') as f:
        header = f.read(80)
        tri_bytes = f.read(4)
        if len(tri_bytes) < 4:
            raise ValueError(f"STL file too short: {filepath}")
        num_tris = struct.unpack('<I', tri_bytes)[0]
        expected_size = 84 + num_tris * 50
        file_size = os.path.getsize(filepath)

        is_binary = (file_size == expected_size)
        if not is_binary:
            # Check if header is ASCII 'solid'
            f.seek(0)
            prefix = f.read(5)
            if prefix.lower() == b'solid':
                is_binary = False
            else:
                is_binary = True

        v_map = {}
        verts = []
        tris = []

        if is_binary:
            f.seek(84)
            for _ in range(num_tris):
                data = f.read(50)
                if len(data) < 50:
                    break
                floats = struct.unpack('<12fH', data)
                tri_indices = []
                for i in range(3):
                    vx, vy, vz = floats[3 + i * 3], floats[4 + i * 3], floats[5 + i * 3]
                    key = (vx, vy, vz)
                    if key not in v_map:
                        v_map[key] = len(verts)
                        verts.append((vx, vy, vz))
                    tri_indices.append(v_map[key])
                if tri_indices[0] != tri_indices[1] and tri_indices[1] != tri_indices[2] and tri_indices[0] != tri_indices[2]:
                    tris.append(tuple(tri_indices))
        else:
            # ASCII STL
            f.seek(0)
            text = f.read().decode('utf-8', errors='ignore')
            current_tri = []
            for line in text.splitlines():
                parts = line.strip().split()
                if len(parts) >= 4 and parts[0] == 'vertex':
                    vx, vy, vz = float(parts[1]), float(parts[2]), float(parts[3])
                    key = (round(vx, 6), round(vy, 6), round(vz, 6))
                    if key not in v_map:
                        v_map[key] = len(verts)
                        verts.append((vx, vy, vz))
                    current_tri.append(v_map[key])
                    if len(current_tri) == 3:
                        if current_tri[0] != current_tri[1] and current_tri[1] != current_tri[2] and current_tri[0] != current_tri[2]:
                            tris.append(tuple(current_tri))
                        current_tri = []

        if not verts:
            raise ValueError(f"No vertices found in STL: {filepath}")

        min_x = min(v[0] for v in verts)
        max_x = max(v[0] for v in verts)
        min_y = min(v[1] for v in verts)
        max_y = max(v[1] for v in verts)
        min_z = min(v[2] for v in verts)
        max_z = max(v[2] for v in verts)

        return {
            'verts': verts,
            'tris': tris,
            'bbox': (min_x, max_x, min_y, max_y, min_z, max_z),
            'size': (max_x - min_x, max_y - min_y, max_z - min_z)
        }

def load_mesh(filepath):
    """Load mesh from either .3mf or .stl."""
    ext = os.path.splitext(filepath)[1].lower()
    if ext == '.3mf':
        return load_mesh_3mf(filepath)
    elif ext == '.stl':
        return load_mesh_stl(filepath)
    else:
        raise ValueError(f"Unsupported mesh format '{ext}'. Must be .3mf or .stl")

def build_multiplate_3mf(manifest, output_path, slicer_overrides=None, base_settings_path=None):
    """
    Constructs a Bambu Studio native multi-plate .3mf project file.
    
    Manifest schema:
    {
      "project_name": "My Project",
      "slicer_settings": { ...optional overrides... },
      "plates": [
        {
          "id": 1,
          "name": "Plate 1 - Base",
          "grid": [0, 0], # optional, auto-computed if omitted (col, row)
          "items": [
            {
              "file": "path/to/part.3mf",
              "name": "Part Base",
              "offset": [0, 0] # mm offset from plate center
            }
          ]
        }
      ]
    }
    """
    plates = manifest.get('plates', [])
    if not plates:
        raise ValueError("Manifest must contain at least one plate in 'plates'.")

    # 1. Collect all mesh entries (supporting both single `file` items and multi-color `subparts` items)
    # Each entry in `comp_entries` gets its own unique `/3D/Objects/object_{idx}.model` ID so multi-part
    # groups can share their union bounding-box shift `(cx_u, cy_u, min_z_u)` cleanly.
    raw_mesh_cache = {}

    def _resolve_item_path(rel_or_abs):
        p = rel_or_abs
        if not os.path.isabs(p) and 'manifest_dir' in manifest:
            p = os.path.join(manifest['manifest_dir'], p)
        if not os.path.exists(p):
            raise FileNotFoundError(f"Mesh file not found: {p}")
        if p not in raw_mesh_cache:
            raw_mesh_cache[p] = load_mesh(p)
        return p

    comp_entries = []  # list of dicts: {'idx': int, 'fpath': str, 'mesh': dict, 'shift': (cx, cy, cz)}
    item_comp_map = {}  # id(item) -> {'sub_entries': [...], 'union_mesh': dict}

    next_comp_idx = 1
    for plate in plates:
        for item in plate.get('items', []):
            if item.get('subparts'):
                sub_specs = item['subparts']
                resolved = [(_resolve_item_path(sp['file']), sp) for sp in sub_specs]
                u_min_x = min(raw_mesh_cache[fp]['bbox'][0] for fp, _ in resolved)
                u_max_x = max(raw_mesh_cache[fp]['bbox'][1] for fp, _ in resolved)
                u_min_y = min(raw_mesh_cache[fp]['bbox'][2] for fp, _ in resolved)
                u_max_y = max(raw_mesh_cache[fp]['bbox'][3] for fp, _ in resolved)
                u_min_z = min(raw_mesh_cache[fp]['bbox'][4] for fp, _ in resolved)
                u_max_z = max(raw_mesh_cache[fp]['bbox'][5] for fp, _ in resolved)
                cx_u = 0.5 * (u_min_x + u_max_x)
                cy_u = 0.5 * (u_min_y + u_max_y)
                cz_u = u_min_z

                # Combined mesh summary for adaptive layer height & assembly bbox centering
                comb_verts = []
                comb_tris = []
                sub_entries = []
                for fp, sp in resolved:
                    m_sub = raw_mesh_cache[fp]
                    v_off = len(comb_verts)
                    comb_verts.extend(m_sub['verts'])
                    comb_tris.extend((a + v_off, b + v_off, c + v_off) for a, b, c in m_sub['tris'])
                    entry = {
                        'idx': next_comp_idx,
                        'fpath': fp,
                        'mesh': m_sub,
                        'shift': (cx_u, cy_u, cz_u),
                        'name': sp.get('name', os.path.splitext(os.path.basename(fp))[0]),
                        'extruder': str(sp.get('extruder', item.get('extruder', 1))),
                    }
                    next_comp_idx += 1
                    comp_entries.append(entry)
                    sub_entries.append(entry)

                union_mesh = {
                    'verts': comb_verts,
                    'tris': comb_tris,
                    'bbox': (u_min_x, u_max_x, u_min_y, u_max_y, u_min_z, u_max_z),
                    'size': (u_max_x - u_min_x, u_max_y - u_min_y, u_max_z - u_min_z),
                }
                item_comp_map[id(item)] = {'sub_entries': sub_entries, 'union_mesh': union_mesh}
            else:
                fp = _resolve_item_path(item['file'])
                m_single = raw_mesh_cache[fp]
                b0, b1, b2, b3, b4, b5 = m_single['bbox']
                entry = {
                    'idx': next_comp_idx,
                    'fpath': fp,
                    'mesh': m_single,
                    'shift': (0.5 * (b0 + b1), 0.5 * (b2 + b3), b4),
                    'name': item.get('name', os.path.splitext(os.path.basename(fp))[0]),
                    'extruder': str(item.get('extruder', 1)),
                }
                next_comp_idx += 1
                comp_entries.append(entry)
                item_comp_map[id(item)] = {'sub_entries': [entry], 'union_mesh': m_single}

    # 3. Generate component models: /3D/Objects/object_{idx}.model
    # Crucial Bambu Studio Invariant:
    # Each component file must define <object id="{idx}"> matching its index
    obj_models = {}
    for entry in comp_entries:
        idx = entry['idx']
        m = entry['mesh']
        cx, cy, cz = entry['shift']

        verts_xml = [f'<vertex x="{x - cx:.6f}" y="{y - cy:.6f}" z="{z - cz:.6f}" />' for x, y, z in m['verts']]
        tris_xml = [f'<triangle v1="{v1}" v2="{v2}" v3="{v3}" />' for v1, v2, v3 in m['tris']]

        obj_uuid = str(uuid.uuid4())
        item_uuid = str(uuid.uuid4())

        model_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">
 <metadata name="BambuStudio:3mfVersion">1</metadata>
 <resources>
  <object id="{idx}" p:UUID="{obj_uuid}" type="model">
   <mesh>
    <vertices>
     {"".join(verts_xml)}
    </vertices>
    <triangles>
     {"".join(tris_xml)}
    </triangles>
   </mesh>
  </object>
 </resources>
 <build p:UUID="{str(uuid.uuid4())}">
  <item objectid="{idx}" p:UUID="{item_uuid}" transform="1 0 0 0 1 0 0 0 1 0 0 0" printable="1"/>
 </build>
</model>'''
        obj_models[idx] = model_xml

    # 4. Pre-compute per-plate active filaments, bounding boxes & intelligent "No Sparse Layers" clearance
    raw_overrides = {}
    if 'slicer_settings' in manifest and isinstance(manifest['slicer_settings'], dict):
        raw_overrides.update(manifest['slicer_settings'])
    if slicer_overrides and isinstance(slicer_overrides, dict):
        raw_overrides.update(slicer_overrides)

    # Warn if any manifest item uses "position" instead of "offset"
    for plate in plates:
        for item in plate.get('items', []):
            if 'position' in item and 'offset' not in item and 'pos' not in item:
                print(
                    f"Warning: Item '{item.get('name', item.get('file', '?'))}' uses 'position' instead of 'offset' "
                    f"(will default to plate-center (0, 0) offset stacking). Use 'offset': [dx, dy]."
                )

    # Analyze per-plate active extruders, monochrome Z-spans, and local bounding boxes (256x256 plate)
    plate_analysis = []
    multicolor_plate_indices = set()
    for p_idx, plate in enumerate(plates, start=1):
        ext_z_ranges = {}
        px0, py0, px1, py1, pz_max = 1e9, 1e9, -1e9, -1e9, 0.0
        for item in plate.get('items', []):
            comp_bundle = item_comp_map[id(item)]
            sub_entries = comp_bundle['sub_entries']
            u_mesh = comp_bundle['union_mesh']
            dx, dy = item['pos'] if 'pos' in item else item.get('offset', (0, 0))
            sx, sy, sz = u_mesh['size']
            lx, ly = 128.0 + float(dx), 128.0 + float(dy)
            px0 = min(px0, lx - sx / 2.0)
            px1 = max(px1, lx + sx / 2.0)
            py0 = min(py0, ly - sy / 2.0)
            py1 = max(py1, ly + sy / 2.0)
            pz_max = max(pz_max, sz)
            item_z0 = u_mesh['bbox'][4]
            for se in sub_entries:
                ex_id = str(se['extruder'])
                se_z0 = max(0.0, se['mesh']['bbox'][4] - item_z0)
                se_z1 = max(se_z0, se['mesh']['bbox'][5] - item_z0)
                if ex_id not in ext_z_ranges:
                    ext_z_ranges[ex_id] = [se_z0, se_z1]
                else:
                    ext_z_ranges[ex_id][0] = min(ext_z_ranges[ex_id][0], se_z0)
                    ext_z_ranges[ex_id][1] = max(ext_z_ranges[ex_id][1], se_z1)

        is_mc = len(ext_z_ranges) >= 2
        if is_mc:
            multicolor_plate_indices.add(p_idx)
        has_mono_span = False
        if is_mc and pz_max > 0.0:
            # Check if >= 3.0 mm of plate height is monochrome (below second color start or above second-highest color end)
            starts = sorted(r[0] for r in ext_z_ranges.values())
            ends = sorted(r[1] for r in ext_z_ranges.values())
            bottom_mono = starts[1]
            top_mono = max(0.0, pz_max - ends[-2])
            has_mono_span = (bottom_mono + top_mono) >= 3.0

        plate_analysis.append({
            'p_idx': p_idx,
            'plate_id': plate.get('id', p_idx),
            'is_mc': is_mc,
            'has_mono_span': has_mono_span,
            'n_items': len(plate.get('items', [])),
            'bbox': (px0, py0, px1, py1, pz_max),
        })

    # Intelligent global "No Sparse Layers" clearance solver (X2D rear-zone prime tower)
    # Bambu Studio wipe_tower_no_sparse_layers is a single global scalar, so "auto" requires
    # EVERY multi-color plate to pass clearance & compatibility checks (never placing tower in front of taller objects).
    raw_nsl = raw_overrides.get('_no_sparse_layers', raw_overrides.get('wipe_tower_no_sparse_layers'))
    nsl_mode = None
    if raw_nsl is not None:
        s_nsl = str(raw_nsl).strip().lower()
        nsl_mode = 'auto' if s_nsl == 'auto' else ('1' if s_nsl in ('1', 'true') else '0')

    auto_plate_dy_shifts = {}
    resolved_nsl_override = None
    if nsl_mode in ('auto', '1'):
        # Conservative X2D rear-right prime tower box (default tower center ~(182.5, 210.2), 35x35mm + brim margin)
        tx0, tx1, ty0, ty1 = 165.0, 205.0, 190.0, 232.0
        clearance_r = 62.0   # X2D extruder_clearance_max_radius = 60 mm + 2 mm margin
        rod_h = 32.8         # X2D extruder_clearance_height_to_rod
        lid_h = 133.0        # X2D extruder_clearance_height_to_lid
        left_excl_x = 22.0   # X2D Left-nozzle-only strip is X in [0..20.5]
        min_front_y = 16.0

        timelapse_smooth = str(raw_overrides.get('timelapse_type', '0')) == '1'
        by_object = str(raw_overrides.get('print_sequence', 'by layer')).strip().lower() == 'by object'
        mc_plates = [pa for pa in plate_analysis if pa['is_mc']]

        if nsl_mode == 'auto':
            fail_reason = None
            if not mc_plates:
                fail_reason = "no multi-color plates"
            elif not any(pa['has_mono_span'] for pa in mc_plates):
                fail_reason = "no monochrome Z-span >= 3 mm to benefit from skipping sparse layers"
            elif timelapse_smooth:
                fail_reason = "incompatible with Smooth Timelapse (timelapse_type=1)"
            elif by_object:
                fail_reason = "incompatible with print_sequence='by object'"
            else:
                proposed_shifts = {}
                for pa in mc_plates:
                    px0, py0, px1, py1, pz_max = pa['bbox']
                    if pz_max > lid_h:
                        fail_reason = f"Plate {pa['plate_id']} height {pz_max:.1f} mm exceeds X2D lid clearance ({lid_h} mm)"
                        break
                    if px0 < left_excl_x:
                        fail_reason = f"Plate {pa['plate_id']} X_min={px0:.1f} mm intrudes into X2D left-nozzle-only strip (< {left_excl_x} mm)"
                        break
                    dx_gap = max(0.0, tx0 - px1, px0 - tx1)
                    dy_gap = max(0.0, ty0 - py1, py0 - ty1)
                    euc_gap = math.hypot(dx_gap, dy_gap)
                    needs_rod_y = pz_max > rod_h
                    already_clear = (euc_gap >= clearance_r) and (not needs_rod_y or py1 <= ty0 - clearance_r)
                    if not already_clear:
                        target_py1 = ty0 - clearance_r
                        shift_y = target_py1 - py1
                        if shift_y < 0.0 and (py0 + shift_y) >= min_front_y:
                            proposed_shifts[pa['p_idx']] = round(shift_y, 2)
                        else:
                            fail_reason = (
                                f"Plate {pa['plate_id']} footprint (Y=[{py0:.1f}..{py1:.1f}], Z={pz_max:.1f} mm) "
                                f"cannot shift clear of rear Prime Tower without leaving build plate"
                            )
                            break
                if fail_reason is None:
                    auto_plate_dy_shifts = proposed_shifts
                    resolved_nsl_override = "1"
                    for p_i, sy_val in sorted(auto_plate_dy_shifts.items()):
                        print(f"  [No Sparse Layers auto] Shifted Plate {p_i} items by dY={sy_val:+.1f} mm to clear rear Prime Tower.")
            if fail_reason is not None:
                resolved_nsl_override = "0"
                print(f"  [No Sparse Layers auto] Kept wipe_tower_no_sparse_layers='0' ({fail_reason}).")
        else:
            # Explicit force-on ("1"): still auto-shift if safe, else warn loudly
            resolved_nsl_override = "1"
            for pa in mc_plates:
                px0, py0, px1, py1, pz_max = pa['bbox']
                dx_gap = max(0.0, tx0 - px1, px0 - tx1)
                dy_gap = max(0.0, ty0 - py1, py0 - ty1)
                euc_gap = math.hypot(dx_gap, dy_gap)
                needs_rod_y = pz_max > rod_h
                already_clear = (euc_gap >= clearance_r) and (not needs_rod_y or py1 <= ty0 - clearance_r) and (pz_max <= lid_h)
                if not already_clear:
                    target_py1 = ty0 - clearance_r
                    shift_y = target_py1 - py1
                    if pz_max <= lid_h and shift_y < 0.0 and (py0 + shift_y) >= min_front_y:
                        auto_plate_dy_shifts[pa['p_idx']] = round(shift_y, 2)
                        print(f"  [No Sparse Layers] Shifted Plate {pa['p_idx']} items by dY={shift_y:+.1f} mm to clear rear Prime Tower.")
                    else:
                        print(
                            f"Warning: wipe_tower_no_sparse_layers='1' forced, but Plate {pa['plate_id']} "
                            f"(Y=[{py0:.1f}..{py1:.1f}], Z={pz_max:.1f} mm) may collide with X2D Prime Tower exclusion zone!"
                        )
    elif nsl_mode == '0':
        resolved_nsl_override = "0"

    # Construct root model and layout plates on virtual canvas (ceil(sqrt(N)) cols x 307.2 mm pitch)
    root_resources_xml = []
    root_build_xml = []
    model_settings_objects_xml = []
    model_settings_plates_xml = []
    assemble_items_xml = []
    placed_object_meshes = []  # (1-based object index, mesh_dict, item_dict, p_idx)

    global_item_counter = len(comp_entries) + 1  # Start right after component mesh IDs
    identify_id_counter = 79

    # Determine number of project filaments for plate metadata
    req_filaments = (slicer_overrides or {}).get('_filaments') or manifest.get('filaments') or []
    num_filaments_for_plates = max(1, len(req_filaments))
    fil_maps_str = " ".join(["1"] * num_filaments_for_plates)
    fil_vol_maps_str = " ".join(["0"] * num_filaments_for_plates)

    # Bambu Studio PartPlateList::update_plate_cols() uses ceil(sqrt(plate_count)) columns
    # and spaces 256x256 plates at 1.2 * 256.0 = 307.2 mm pitch:
    cols_per_row = max(1, math.ceil(math.sqrt(len(plates))))
    plate_pitch = 307.2
    for p_idx, plate in enumerate(plates, start=1):
        plate_id = plate.get('id', p_idx)
        plate_name = plate.get('name', f"Plate {plate_id}")
        
        # Grid position
        if 'grid' in plate:
            col, row = plate['grid']
        else:
            col = (p_idx - 1) % cols_per_row
            row = (p_idx - 1) // cols_per_row

        plate_cx = 128.0 + col * plate_pitch
        plate_cy = 128.0 - row * plate_pitch

        plate_instances_xml = []

        for item in plate.get('items', []):
            item_id = global_item_counter
            global_item_counter += 1

            identify_id = identify_id_counter
            identify_id_counter += 22

            comp_bundle = item_comp_map[id(item)]
            sub_entries = comp_bundle['sub_entries']
            u_mesh = comp_bundle['union_mesh']
            placed_object_meshes.append((len(placed_object_meshes) + 1, u_mesh, item, p_idx))

            default_base = os.path.splitext(os.path.basename(sub_entries[0]['fpath']))[0]
            item_name = item.get('name', default_base)
            item_extruder = str(item.get('extruder', sub_entries[0]['extruder']))

            if 'pos' in item:
                dx, dy = item['pos']
            else:
                dx, dy = item.get('offset', (0, 0))

            dy = float(dy) + auto_plate_dy_shifts.get(p_idx, 0.0)
            world_x = plate_cx + float(dx)
            world_y = plate_cy + dy
            world_z = 0.0

            top_obj_uuid = str(uuid.uuid4())
            item_uuid = str(uuid.uuid4())
            total_face_cnt = sum(len(se['mesh']['tris']) for se in sub_entries)
            half_z = u_mesh['size'][2] / 2.0

            comp_xml_lines = []
            parts_xml_lines = []
            for se in sub_entries:
                se_idx = se['idx']
                se_path = f"/3D/Objects/object_{se_idx}.model"
                se_comp_uuid = str(uuid.uuid4())
                se_part_uuid = str(uuid.uuid4())
                se_faces = len(se['mesh']['tris'])
                se_half_z = se['mesh']['size'][2] / 2.0
                comp_xml_lines.append(
                    f'    <component p:path="{se_path}" objectid="{se_idx}" p:UUID="{se_comp_uuid}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>'
                )
                ext_meta_line = (
                    f'      <metadata key="extruder" value="{xml_escape(se["extruder"])}"/>\n'
                    if len(sub_entries) > 1 or se['extruder'] != item_extruder
                    else ''
                )
                part_id_attr = se_idx if len(sub_entries) > 1 else 1
                parts_xml_lines.append(f'''    <part id="{part_id_attr}" subtype="normal_part" uuid="{se_part_uuid}">
      <metadata key="name" value="{xml_escape(se['name'])}"/>
{ext_meta_line}      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>
      <metadata key="source_file" value="{xml_escape(os.path.basename(se['fpath']))}"/>
      <metadata key="source_object_id" value="-1"/>
      <metadata key="source_volume_id" value="-1"/>
      <metadata key="source_offset_x" value="0"/>
      <metadata key="source_offset_y" value="0"/>
      <metadata key="source_offset_z" value="{se_half_z:.6f}"/>
      <mesh_stat face_count="{se_faces}" edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>
    </part>''')

            root_resources_xml.append(f'''  <object id="{item_id}" p:UUID="{top_obj_uuid}" type="model">
   <components>
{chr(10).join(comp_xml_lines)}
   </components>
  </object>''')

            root_build_xml.append(f'  <item objectid="{item_id}" p:UUID="{item_uuid}" transform="1 0 0 0 1 0 0 0 1 {world_x:.4f} {world_y:.4f} {world_z:.4f}" printable="1"/>')

            item_slicer_meta_lines = []
            if isinstance(item.get('slicer_settings'), dict):
                for sk, sv in item['slicer_settings'].items():
                    if isinstance(sv, bool):
                        sv_str = "1" if sv else "0"
                    elif isinstance(sv, (int, float)):
                        sv_str = f"{sv:g}"
                    else:
                        sv_str = str(sv)
                    item_slicer_meta_lines.append(
                        f'    <metadata key="{xml_escape(str(sk))}" value="{xml_escape(sv_str)}"/>\n'
                    )

            model_settings_objects_xml.append(f'''  <object id="{item_id}">
    <metadata key="name" value="{xml_escape(item_name)}"/>
    <metadata key="extruder" value="{xml_escape(item_extruder)}"/>
    <metadata face_count="{total_face_cnt}"/>
{"".join(item_slicer_meta_lines)}{chr(10).join(parts_xml_lines)}
  </object>''')

            plate_instances_xml.append(f'''    <model_instance>
      <metadata key="object_id" value="{item_id}"/>
      <metadata key="instance_id" value="0"/>
      <metadata key="identify_id" value="{identify_id}"/>
    </model_instance>''')

            # Bambu Studio Assembly View (<assemble_item>):
            # Bambu Studio centers each loaded object assembly in memory around its union 3D bbox midpoint c_src,
            # so v_mem = v_src - c_src. To map source CAD vertices v_src -> R * v_src + t in
            # Assembly View, we set t_inst = R * c_src + t!
            asm_tf_spec = item.get('assemble_transform')
            asm_off_spec = item.get('assemble_offset', (0.0, 0.0, 0.0))
            asm_off_str = f"{float(asm_off_spec[0]):.6g} {float(asm_off_spec[1]):.6g} {float(asm_off_spec[2]):.6g}"
            if asm_tf_spec is not None:
                b_min_x, b_max_x, b_min_y, b_max_y, b_min_z, b_max_z = u_mesh['bbox']
                c_src_x = 0.5 * (b_min_x + b_max_x)
                c_src_y = 0.5 * (b_min_y + b_max_y)
                c_src_z = 0.5 * (b_min_z + b_max_z)
                if isinstance(asm_tf_spec, str):
                    vals = [float(v) for v in asm_tf_spec.split()]
                    if len(vals) != 12:
                        raise ValueError(f"assemble_transform string must have 12 floats, got {len(vals)}")
                    r00, r10, r20, r01, r11, r21, r02, r12, r22, tx, ty, tz = vals
                else:
                    # 4x4 or 3x4 row-major CAD matrix [[r00, r01, r02, tx], [r10, r11, r12, ty], [r20, r21, r22, tz], ...]
                    r00, r01, r02, tx = [float(v) for v in asm_tf_spec[0]]
                    r10, r11, r12, ty = [float(v) for v in asm_tf_spec[1]]
                    r20, r21, r22, tz = [float(v) for v in asm_tf_spec[2]]
                tx_inst = r00 * c_src_x + r01 * c_src_y + r02 * c_src_z + tx
                ty_inst = r10 * c_src_x + r11 * c_src_y + r12 * c_src_z + ty
                tz_inst = r20 * c_src_x + r21 * c_src_y + r22 * c_src_z + tz
                asm_tf_str = (
                    f"{r00:.8g} {r10:.8g} {r20:.8g} "
                    f"{r01:.8g} {r11:.8g} {r21:.8g} "
                    f"{r02:.8g} {r12:.8g} {r22:.8g} "
                    f"{tx_inst:.6f} {ty_inst:.6f} {tz_inst:.6f}"
                )
            else:
                asm_tf_str = f"1 0 0 0 1 0 0 0 1 {world_x:.4f} {world_y:.4f} {half_z:.4f}"

            assemble_items_xml.append(f'   <assemble_item object_id="{item_id}" instance_id="0" transform="{asm_tf_str}" offset="{asm_off_str}" />')
            for vol_i in range(len(sub_entries)):
                assemble_items_xml.append(f'   <assemble_item object_id="{item_id}" volume_id="{vol_i}" transform="1 0 0 0 1 0 0 0 1 0 0 0" />')

        model_settings_plates_xml.append(f'''  <plate>
    <metadata key="plater_id" value="{plate_id}"/>
    <metadata key="plater_name" value="{xml_escape(plate_name)}"/>
    <metadata key="locked" value="false"/>
    <metadata key="filament_map_mode" value="Auto For Flush"/>
    <metadata key="filament_maps" value="{fil_maps_str}"/>
    <metadata key="filament_volume_maps" value="{fil_vol_maps_str}"/>
{"".join(plate_instances_xml)}
  </plate>''')

    # Construct root 3D/3dmodel.model
    proj_title = xml_escape(manifest.get('project_name', 'Bambu Studio Multi-Plate Project'))
    root_3dmodel_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">
 <metadata name="Application">BambuStudio-02.08.02.61</metadata>
 <metadata name="BambuStudio:3mfVersion">1</metadata>
 <metadata name="Title">{proj_title}</metadata>
 <resources>
{"".join(root_resources_xml)}
 </resources>
 <build p:UUID="{str(uuid.uuid4())}">
{"".join(root_build_xml)}
 </build>
</model>'''

    # Construct 3D/_rels/3dmodel.model.rels
    rels_lines = [f' <Relationship Target="/3D/Objects/object_{se["idx"]}.model" Id="rel-{se["idx"]}" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>' for se in comp_entries]
    model_rels_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
{"".join(rels_lines)}
</Relationships>'''

    # Construct Metadata/model_settings.config
    model_settings_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<config>
{"".join(model_settings_objects_xml)}
{"".join(model_settings_plates_xml)}
  <assemble>
{"".join(assemble_items_xml)}
  </assemble>
</config>'''

    # 5. Load and patch Metadata/project_settings.config
    settings_file = base_settings_path or DEFAULT_SETTINGS_JSON
    settings_dict = {}
    if os.path.exists(settings_file):
        with open(settings_file, 'r') as f:
            try:
                settings_dict = json.load(f)
            except Exception as e:
                print(f"Warning: Failed to load base settings from {settings_file}: {e}")

    # Apply slicer overrides from manifest and arguments
    combined_overrides = {}
    if 'slicer_settings' in manifest and isinstance(manifest['slicer_settings'], dict):
        combined_overrides.update(manifest['slicer_settings'])
    if slicer_overrides and isinstance(slicer_overrides, dict):
        combined_overrides.update(slicer_overrides)

    # Extract special internal keys before applying raw overrides
    filaments_spec = combined_overrides.pop('_filaments', None) or manifest.get('filaments')
    filament_colors_spec = combined_overrides.pop('_filament_colors', None) or manifest.get('filament_colors')
    process_preset_spec = combined_overrides.pop('_process_preset', None) or manifest.get('process_preset')
    var_lh_enabled = combined_overrides.pop('_variable_layer_height', False) or manifest.get('variable_layer_height', False)
    var_lh_quality = float(combined_overrides.pop('_adaptive_quality', manifest.get('adaptive_quality', 0.0)))
    var_lh_smooth_r = int(combined_overrides.pop('_adaptive_smooth_radius', manifest.get('adaptive_smooth_radius', 1)))
    combined_overrides.pop('_no_sparse_layers', None)
    if resolved_nsl_override is not None:
        combined_overrides['wipe_tower_no_sparse_layers'] = resolved_nsl_override

    # Bed type normalization:
    BED_UI_MAP = {
        'textured_plate': 'Textured PEI Plate',
        'textured pei plate': 'Textured PEI Plate',
        'high_temp_plate': 'Smooth PEI Plate / High Temp Plate',
        'smooth pei plate / high temp plate': 'Smooth PEI Plate / High Temp Plate',
        'engineering_plate': 'Engineering Plate',
        'engineering plate': 'Engineering Plate',
        'cool_plate': 'Cool Plate',
        'cool plate': 'Cool Plate',
    }
    BED_JSON_MAP = {
        'textured pei plate': 'textured_plate',
        'textured_plate': 'textured_plate',
        'smooth pei plate / high temp plate': 'high_temp_plate',
        'high_temp_plate': 'high_temp_plate',
        'engineering plate': 'engineering_plate',
        'engineering_plate': 'engineering_plate',
        'cool plate': 'cool_plate',
        'cool_plate': 'cool_plate',
    }

    raw_bed = combined_overrides.get('curr_bed_type') or combined_overrides.get('bed_type') or 'Textured PEI Plate'
    clean_ui_bed = BED_UI_MAP.get(str(raw_bed).strip().lower(), 'Textured PEI Plate')
    clean_json_bed = BED_JSON_MAP.get(str(raw_bed).strip().lower(), 'textured_plate')

    # Nozzle diameter & official Machine + Process profile loading:
    raw_nozzle = combined_overrides.get('nozzle_diameter')
    if raw_nozzle is not None:
        if isinstance(raw_nozzle, list):
            nozzle_str_list = [f"{float(x):g}" for x in raw_nozzle]
            n_str = nozzle_str_list[0]
        else:
            n_str = f"{float(raw_nozzle):g}"
            nozzle_str_list = [n_str, n_str]
    else:
        cur_nd = settings_dict.get('nozzle_diameter', ['0.4', '0.4'])
        n_str = cur_nd[0] if isinstance(cur_nd, list) and cur_nd else str(cur_nd)
        nozzle_str_list = [n_str, n_str]

    machine_preset_name = f"Bambu Lab X2D {n_str} nozzle"
    default_pla_preset = f"Bambu PLA Basic @BBL X2D {n_str} nozzle"

    # Choose official Bambu Studio process preset for the nozzle
    if process_preset_spec:
        target_proc_preset = process_preset_spec
    elif n_str == '0.6':
        req_lh = combined_overrides.get('layer_height')
        if req_lh and float(req_lh) <= 0.19:
            target_proc_preset = '0.18mm Balanced Quality @BBL X2D 0.6 nozzle'
        elif req_lh and float(req_lh) <= 0.25:
            target_proc_preset = '0.24mm Balanced Quality @BBL X2D 0.6 nozzle'
        else:
            target_proc_preset = '0.30mm Standard @BBL X2D 0.6 nozzle'
    elif n_str == '0.2':
        target_proc_preset = '0.10mm Standard @BBL X2D 0.2 nozzle'
    elif n_str == '0.8':
        target_proc_preset = '0.40mm Standard @BBL X2D 0.8 nozzle'
    else:
        req_lh = combined_overrides.get('layer_height')
        if req_lh and float(req_lh) <= 0.13:
            target_proc_preset = '0.12mm High Quality @BBL X2D'
        elif req_lh and float(req_lh) <= 0.17:
            target_proc_preset = '0.16mm High Quality @BBL X2D'
        else:
            target_proc_preset = '0.20mm Standard @BBL X2D'

    # Load official machine and process profiles from BambuStudio.app if available
    resolved_mach = resolve_bambu_system_profile('machine', machine_preset_name)
    resolved_proc = resolve_bambu_system_profile('process', target_proc_preset)

    MACH_SKIP = {'type', 'name', 'from', 'instantiation', 'inherits', 'include', 'setting_id', 'description', 'printer_model', 'default_materials'}
    PROC_SKIP = {'type', 'name', 'from', 'instantiation', 'inherits', 'include', 'setting_id', 'description', 'compatible_printers', 'compatible_printers_condition'}

    if resolved_mach:
        for k, v in resolved_mach.items():
            if k not in MACH_SKIP and k in settings_dict:
                settings_dict[k] = v
        if 'default_print_profile' in resolved_mach:
            dp = resolved_mach['default_print_profile']
            settings_dict['default_print_profile'] = dp[0] if isinstance(dp, list) else dp

    if resolved_proc:
        for k, v in resolved_proc.items():
            if k not in PROC_SKIP and k in settings_dict:
                settings_dict[k] = v
        if 'compatible_printers' in resolved_proc:
            settings_dict['print_compatible_printers'] = resolved_proc['compatible_printers']

    # Default wall_generator to Arachne for variable-width thin walls/ribs/threads unless overridden
    if 'wall_generator' not in combined_overrides:
        settings_dict['wall_generator'] = 'arachne'
    settings_dict['nozzle_diameter'] = nozzle_str_list
    settings_dict['printer_variant'] = n_str
    settings_dict['printer_settings_id'] = machine_preset_name
    settings_dict['print_settings_id'] = target_proc_preset
    # CRITICAL: Keep default_filament_profile on the machine's default PLA Basic preset
    # so Bambu Studio never flags the printer profile as customized!
    settings_dict['default_filament_profile'] = [default_pla_preset]

    # Fallback nozzle adjustments if BambuStudio.app is not installed
    if not resolved_proc:
        settings_dict['print_compatible_printers'] = [machine_preset_name]
        settings_dict['upward_compatible_machine'] = [
            f"Bambu Lab A1 {n_str} nozzle",
            f"Bambu Lab P2S {n_str} nozzle",
            f"Bambu Lab H2S {n_str} nozzle",
            f"Bambu Lab H2D {n_str} nozzle",
            f"Bambu Lab H2D Pro {n_str} nozzle",
            f"Bambu Lab H2C {n_str} nozzle",
            f"Bambu Lab A2L {n_str} nozzle",
        ]
        if n_str == '0.6':
            settings_dict['default_print_profile'] = '0.30mm Standard @BBL X2D 0.6 nozzle'
            settings_dict['max_layer_height'] = ['0.42', '0.42']
            settings_dict['min_layer_height'] = ['0.12', '0.12']
            for lw_key in (
                'line_width', 'initial_layer_line_width', 'inner_wall_line_width',
                'outer_wall_line_width', 'internal_solid_infill_line_width',
                'sparse_infill_line_width', 'skin_infill_line_width',
                'skeleton_infill_line_width', 'support_line_width', 'top_surface_line_width'
            ):
                settings_dict[lw_key] = '0.62'
            settings_dict['ironing_inset'] = '0.31'
        elif n_str == '0.2':
            settings_dict['default_print_profile'] = '0.10mm Standard @BBL X2D 0.2 nozzle'
            settings_dict['max_layer_height'] = ['0.14', '0.14']
            settings_dict['min_layer_height'] = ['0.06', '0.06']
        elif n_str == '0.8':
            settings_dict['default_print_profile'] = '0.40mm Standard @BBL X2D 0.8 nozzle'
            settings_dict['max_layer_height'] = ['0.56', '0.56']
            settings_dict['min_layer_height'] = ['0.16', '0.16']
        else:
            settings_dict['default_print_profile'] = '0.20mm Standard @BBL X2D'
            settings_dict['max_layer_height'] = ['0.28', '0.28']
            settings_dict['min_layer_height'] = ['0.08', '0.08']

    # Resolve Project Filaments (shown at the top of the Prepare tab in Bambu Studio)
    if not filaments_spec:
        filaments_spec = [default_pla_preset]
    elif isinstance(filaments_spec, str):
        filaments_spec = [filaments_spec]

    resolved_fil_names = []
    resolved_fil_dicts = []
    resolved_fil_colors = []

    for idx_f, f_item in enumerate(filaments_spec):
        if isinstance(f_item, dict):
            f_query = f_item.get('name') or f_item.get('preset') or default_pla_preset
            f_color = f_item.get('color') or f_item.get('colour')
        else:
            f_query = str(f_item)
            f_color = None
        if not f_color and filament_colors_spec and idx_f < len(filament_colors_spec):
            f_color = filament_colors_spec[idx_f]

        preset_name = find_bambu_x2d_filament_preset(f_query, n_str)
        resolved_fil_names.append(preset_name)
        f_dict = resolve_bambu_system_profile('filament', preset_name)
        if f_dict:
            resolved_fil_dicts.append(f_dict)
            ftype = (f_dict.get('filament_type') or ['PLA'])[0]
        else:
            ftype = 'PETG' if 'petg' in preset_name.lower() else ('TPU' if 'tpu' in preset_name.lower() else 'PLA')
        if not f_color:
            f_color = DEFAULT_FILAMENT_COLORS.get(ftype, '#C1C1C1')
        if not f_color.startswith('#'):
            f_color = '#' + f_color
        resolved_fil_colors.append(f_color.upper())

    num_fils = len(resolved_fil_names)
    settings_dict['filament_settings_id'] = resolved_fil_names
    settings_dict['filament_colour'] = resolved_fil_colors
    settings_dict['filament_multi_colour'] = list(resolved_fil_colors)
    settings_dict['default_filament_colour'] = [''] * num_fils
    settings_dict['filament_colour_type'] = ['1'] * num_fils
    settings_dict['filament_map'] = ['1'] * num_fils
    settings_dict['filament_nozzle_map'] = ['0'] * num_fils
    settings_dict['filament_volume_map'] = ['0'] * num_fils
    settings_dict['filament_is_mixed'] = ['0'] * num_fils
    settings_dict['filament_mixed_components'] = [''] * num_fils
    settings_dict['filament_mixed_gradient'] = ['0'] * num_fils
    settings_dict['filament_mixed_gradient_curve'] = [''] * num_fils
    settings_dict['filament_mixed_gradient_per_part'] = ['0'] * num_fils
    settings_dict['filament_mixed_gradient_range'] = [''] * num_fils
    settings_dict['filament_mixed_sublayer_ratios'] = [''] * num_fils
    settings_dict['filament_self_index'] = [str(i) for i in range(1, num_fils + 1) for _ in range(6)]

    if len(resolved_fil_dicts) == num_fils and num_fils > 0:
        settings_dict['filament_ids'] = [d.get('filament_id', 'GFA00') for d in resolved_fil_dicts]
        all_fil_keys = []
        seen_fil_keys = set()
        for d in resolved_fil_dicts:
            for k in d.keys():
                if k not in seen_fil_keys:
                    seen_fil_keys.add(k)
                    all_fil_keys.append(k)
        for k in all_fil_keys:
            if k in FILAMENT_META_SKIP_KEYS or k not in settings_dict:
                continue
            default_val = next((d[k] for d in resolved_fil_dicts if k in d), settings_dict.get(k, ['0']))
            combined_arr = []
            for d in resolved_fil_dicts:
                val = d.get(k, default_val)
                combined_arr.extend(val if isinstance(val, list) else [val])
            settings_dict[k] = combined_arr
        for pk in PROC_PER_FILAMENT_SINGLE_KEYS:
            if pk in settings_dict and isinstance(settings_dict[pk], list) and len(settings_dict[pk]) == 1 and num_fils > 1:
                settings_dict[pk] = settings_dict[pk] * num_fils

    # Snapshot baseline process settings before applying user process overrides
    baseline_proc_snapshot = dict(settings_dict)

    # Default sparse_infill_pattern to 'gyroid' when the base preset uses 'grid'
    if 'sparse_infill_pattern' not in combined_overrides and settings_dict.get('sparse_infill_pattern') == 'grid':
        combined_overrides['sparse_infill_pattern'] = 'gyroid'

    # If variable layer height is enabled and no explicit layer_height override was forced
    # besides the process preset's own default, keep the process preset's native layer_height
    # (e.g. 0.30mm on 0.6 nozzle) so only the true process overrides appear in different_settings_to_system
    for k, v in combined_overrides.items():
        if k in ('curr_bed_type', 'bed_type', 'nozzle_diameter'):
            continue
        if isinstance(v, bool):
            settings_dict[k] = "1" if v else "0"
        elif isinstance(v, (int, float)):
            settings_dict[k] = f"{v:g}"
        else:
            settings_dict[k] = v

    settings_dict['curr_bed_type'] = clean_ui_bed

    # Ensure X2D dual-nozzle flush matrix (2 * N * N) & vector (2 * N) and wipe_tower_x/y plate arrays match project size
    # (default_bambu_project_settings.json ships with 2-element ["0","0"] placeholders that fail Bambu Studio CLI slicing when N >= 2)
    if num_fils >= 2:
        fm = settings_dict.get('flush_volumes_matrix')
        if not isinstance(fm, list) or len(fm) != 2 * num_fils * num_fils:
            settings_dict['flush_volumes_matrix'] = [
                "0" if i == j else "280"
                for _ in range(2) for i in range(num_fils) for j in range(num_fils)
            ]
        fv = settings_dict.get('flush_volumes_vector')
        if not isinstance(fv, list) or len(fv) != 2 * num_fils:
            settings_dict['flush_volumes_vector'] = ["140"] * (2 * num_fils)
    min_tower_slots = max(8, len(plates))
    for tw_key, tw_def in (('wipe_tower_x', '165'), ('wipe_tower_y', '210.235')):
        arr = settings_dict.get(tw_key)
        if isinstance(arr, list) and len(arr) < min_tower_slots:
            fill_v = arr[-1] if arr else tw_def
            settings_dict[tw_key] = arr + [fill_v] * (min_tower_slots - len(arr))

    # Compute different_settings_to_system so Bambu Studio recognizes all filament & machine
    # presets as 100% unmodified system presets (preventing any "Customized Preset" popup!)
    _NON_PROC_DIFF_KEYS = {
        'curr_bed_type', 'different_settings_to_system',
        'flush_volumes_matrix', 'flush_volumes_vector',
        'wipe_tower_x', 'wipe_tower_y',
    }
    proc_diff_keys = sorted(
        k for k, v in settings_dict.items()
        if k not in _NON_PROC_DIFF_KEYS and baseline_proc_snapshot.get(k) != v
    )
    settings_dict['different_settings_to_system'] = [";".join(proc_diff_keys)] + ([""] * num_fils) + [""]

    project_settings_content = json.dumps(settings_dict, indent=2)

    # 6. Construct Metadata/filament_sequence.json and Metadata/cut_information.xml
    fil_seq = {f"plate_{p.get('id', i)}": {"nozzle_sequence": [], "optimal_assignment": [], "sequence": []}
               for i, p in enumerate(plates, start=1)}
    filament_sequence_json = json.dumps(fil_seq)

    cut_objs_xml = "\n".join(
        f' <object id="{obj_idx}">\n  <cut_id id="0" check_sum="1" connectors_cnt="0"/>\n </object>'
        for obj_idx, _, _, _ in placed_object_meshes
    )
    cut_info_xml = f'''<?xml version="1.0" encoding="utf-8"?>
<objects>
{cut_objs_xml}
</objects>'''

    # Generate Metadata/layer_heights_profile.txt if Variable Layer Height is requested
    # Guard against Bambu Studio's restriction: multi-object multi-color plates sharing a prime tower
    # require uniform layer heights across all objects on that plate.
    vlh_skip_plates = set()
    if var_lh_enabled:
        mc_vlh_counts = {}
        for _, _, item_dict, p_i in placed_object_meshes:
            if p_i in multicolor_plate_indices and item_dict.get('variable_layer_height', True) is not False:
                mc_vlh_counts[p_i] = mc_vlh_counts.get(p_i, 0) + 1
        for p_i, cnt in mc_vlh_counts.items():
            if cnt >= 2:
                vlh_skip_plates.add(p_i)
                print(
                    f"Warning: Skipping per-object Variable Layer Height on Plate {p_i} "
                    f"({cnt} objects share a multi-color prime tower; Bambu Studio requires uniform layer heights across objects)."
                )

    layer_heights_profile_lines = []
    if var_lh_enabled:
        first_lh = float(settings_dict.get('initial_layer_print_height', settings_dict.get('layer_height', 0.20)))
        default_lh = float(settings_dict.get('layer_height', 0.20))
        min_lh_cfg = settings_dict.get('min_layer_height', ['0.08'])
        max_lh_cfg = settings_dict.get('max_layer_height', ['0.28'])
        min_lh = float(min_lh_cfg[0] if isinstance(min_lh_cfg, list) else min_lh_cfg)
        max_lh = float(max_lh_cfg[0] if isinstance(max_lh_cfg, list) else max_lh_cfg)

        for obj_idx, m_dict, item_dict, p_i in placed_object_meshes:
            if item_dict.get('variable_layer_height', True) is False or p_i in vlh_skip_plates:
                continue
            pairs = compute_adaptive_layer_height_profile(
                m_dict,
                first_layer_h=first_lh,
                min_h=min_lh,
                max_h=max_lh,
                default_h=default_lh,
                quality_factor=var_lh_quality,
                smooth_radius=var_lh_smooth_r
            )
            pairs_str = ";".join(f"{z_val:.6f};{h_val:.6f}" for z_val, h_val in pairs)
            layer_heights_profile_lines.append(f"object_id={obj_idx}|{pairs_str}")

    # 7. Standard slice_info.config
    slice_info_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<config>
  <header>
    <header_item key="X-BBL-Client-Type" value="slicer"/>
    <header_item key="X-BBL-Client-Version" value="02.08.02.61"/>
  </header>
</config>'''

    content_types_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
 <Default Extension="png" ContentType="image/png"/>
 <Default Extension="gcode" ContentType="text/x.gcode"/>
</Types>'''

    package_rels_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>'''

    # 8. Write ZIP archive
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with zipfile.ZipFile(output_path, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', content_types_xml)
        z.writestr('_rels/.rels', package_rels_xml)
        z.writestr('3D/3dmodel.model', root_3dmodel_xml)
        z.writestr('3D/_rels/3dmodel.model.rels', model_rels_xml)

        for se in comp_entries:
            idx = se['idx']
            z.writestr(f'3D/Objects/object_{idx}.model', obj_models[idx])

        if layer_heights_profile_lines:
            z.writestr('Metadata/layer_heights_profile.txt', "\n".join(layer_heights_profile_lines) + "\n")

        z.writestr('Metadata/model_settings.config', model_settings_xml)
        z.writestr('Metadata/project_settings.config', project_settings_content)
        z.writestr('Metadata/cut_information.xml', cut_info_xml)
        z.writestr('Metadata/slice_info.config', slice_info_xml)
        z.writestr('Metadata/filament_sequence.json', filament_sequence_json)

        nozzle_cfg = settings_dict.get('nozzle_diameter', ['0.4'])
        nozzle_val = float(nozzle_cfg[0]) if isinstance(nozzle_cfg, list) and nozzle_cfg else float(nozzle_cfg)
        bed_type_val = clean_json_bed

        for i, plate in enumerate(plates, start=1):
            p_id = plate.get('id', i)
            plate_json = {
                "bed_type": bed_type_val,
                "filament_colors": list(resolved_fil_colors),
                "filament_ids": list(range(num_fils)),
                "first_extruder": 0,
                "is_seq_print": False,
                "nozzle_diameter": nozzle_val,
                "version": 2
            }
            z.writestr(f"Metadata/plate_{p_id}.json", json.dumps(plate_json, indent=2))

    print(f"Successfully generated Bambu Studio multi-plate project: {output_path}")
    print(f"  Plates: {len(plates)}, Placed Items: {len(placed_object_meshes)}, Filaments: {resolved_fil_names}, Variable LH: {bool(layer_heights_profile_lines)}, Size: {os.path.getsize(output_path):,} bytes")

def main():
    parser = argparse.ArgumentParser(description="Assemble multi-part 3MF/STL meshes into a native Bambu Studio multi-plate project.")
    parser.add_argument('--manifest', '-m', type=str, help="Path to JSON manifest file defining plates and items.")
    parser.add_argument('--input-files', '-i', nargs='+', help="Input .3mf or .stl files (placed on individual plates if no manifest).")
    parser.add_argument('--output', '-o', type=str, help="Destination .3mf project file path.")
    parser.add_argument('--upgrade-in-place', nargs='+', help="Upgrade bare OpenSCAD/STL .3mf files in-place into complete Bambu Studio .3mf project archives.")
    parser.add_argument('--base-settings', type=str, default=None, help="Base JSON slicer settings file (defaults to skill template).")
    parser.add_argument('--layer-height', type=float, default=None, help="Override layer height (e.g. 0.20)")
    parser.add_argument('--initial-layer-height', type=float, default=None, help="Override initial layer print height (defaults to the process preset's native initial layer height, e.g. 0.20mm on 0.4 nozzle or 0.30mm on 0.6 nozzle)")
    parser.add_argument('--infill-density', type=str, default=None, help="Override infill density (e.g. '15%%')")
    parser.add_argument('--infill-pattern', type=str, default=None, help="Override infill pattern (e.g. 'gyroid', 'crosshatch')")
    parser.add_argument('--infill-combination', type=str, choices=['0', '1'], default=None, help="Combine infill every 2 layers (1=ON for rigid PLA/PETG with fine/variable layers; 0=OFF for TPU/engineering/thick nozzles)")
    parser.add_argument('--no-sparse-layers', type=str, choices=['auto', '0', '1'], default=None, help="Prime tower 'No sparse layers' ('auto'=enable globally only if all multi-color plates safely clear rear Prime Tower, else fallback to 0; '0'=off; '1'=force on)")
    parser.add_argument('--enable-support', type=str, choices=['0', '1'], default=None, help="Override support (0=disabled, 1=enabled)")
    parser.add_argument('--wall-loops', type=str, default=None, help="Override wall loops count (e.g. '6')")
    parser.add_argument('--wall-generator', type=str, choices=['arachne', 'classic'], default=None, help="Override wall generator ('arachne' [default] or 'classic')")
    parser.add_argument('--brim-type', type=str, choices=['auto_brim', 'no_brim', 'outer_only', 'inner_only', 'outer_and_inner'], default=None, help="Override brim type (e.g. 'inner_only' for hollow parts with external bottom threads)")
    parser.add_argument('--brim-width', type=float, default=None, help="Override brim width in mm (e.g. 5)")
    parser.add_argument('--nozzle-diameter', type=float, default=None, help="Override nozzle diameter in mm (e.g. 0.4 or 0.6)")
    parser.add_argument('--process-preset', type=str, default=None, help="Explicit Bambu Studio process preset (e.g. '0.30mm Standard @BBL X2D 0.6 nozzle')")
    parser.add_argument('--filament', nargs='+', default=None, help="Project Filament preset(s) to add at top of Prepare tab (e.g. 'PETG Basic' or 'PETG Basic' 'Support For PLA/PETG' 'PLA Wood')")
    parser.add_argument('--filament-color', nargs='+', default=None, help="Hex color(s) for Project Filaments (e.g. '#4F2C1D' '#161616' '#D6CCA3')")
    parser.add_argument('--variable-layer-height', action='store_true', help="Compute and embed per-object adaptive Variable Layer Height (Metadata/layer_heights_profile.txt)")
    parser.add_argument('--adaptive-quality', type=float, default=0.0, help="Variable layer height quality factor (0.0 = Max Quality, 0.5 = Balanced, 1.0 = Max Speed; default: 0.0)")
    parser.add_argument('--adaptive-smooth-radius', type=int, default=1, help="Variable layer height smoothing radius r (default: 1)")
    parser.add_argument('--project-name', type=str, default=None, help="Name of the project")

    args = parser.parse_args()

    slicer_overrides = {}
    if args.layer_height is not None:
        slicer_overrides['layer_height'] = f"{args.layer_height:g}"
    if args.initial_layer_height is not None:
        slicer_overrides['initial_layer_print_height'] = f"{args.initial_layer_height:g}"
    if args.infill_density is not None:
        slicer_overrides['sparse_infill_density'] = args.infill_density if args.infill_density.endswith('%') else f"{args.infill_density}%"
    if args.infill_pattern is not None:
        slicer_overrides['sparse_infill_pattern'] = args.infill_pattern
    if args.infill_combination is not None:
        slicer_overrides['infill_combination'] = args.infill_combination
    if args.no_sparse_layers is not None:
        slicer_overrides['_no_sparse_layers'] = args.no_sparse_layers
    if args.enable_support is not None:
        slicer_overrides['enable_support'] = args.enable_support
    if args.wall_loops is not None:
        slicer_overrides['wall_loops'] = args.wall_loops
    if args.wall_generator is not None:
        slicer_overrides['wall_generator'] = args.wall_generator
    if args.brim_type is not None:
        slicer_overrides['brim_type'] = args.brim_type
    if args.brim_width is not None:
        slicer_overrides['brim_width'] = f"{args.brim_width:g}"
    if args.nozzle_diameter is not None:
        n_str = f"{args.nozzle_diameter:g}"
        slicer_overrides['nozzle_diameter'] = [n_str, n_str]
    if args.process_preset is not None:
        slicer_overrides['_process_preset'] = args.process_preset
    if args.filament is not None:
        slicer_overrides['_filaments'] = args.filament
    if args.filament_color is not None:
        slicer_overrides['_filament_colors'] = args.filament_color
    if args.variable_layer_height:
        slicer_overrides['_variable_layer_height'] = True
        slicer_overrides['_adaptive_quality'] = args.adaptive_quality
        slicer_overrides['_adaptive_smooth_radius'] = args.adaptive_smooth_radius

    if args.upgrade_in_place:
        for fpath in args.upgrade_in_place:
            abs_path = os.path.abspath(fpath)
            base_name = os.path.splitext(os.path.basename(abs_path))[0]
            single_manifest = {
                'project_name': args.project_name or base_name,
                'plates': [{
                    'id': 1,
                    'name': f"1. {base_name}",
                    'items': [{
                        'file': abs_path,
                        'name': base_name,
                        'offset': [0, 0]
                    }]
                }]
            }
            build_multiplate_3mf(
                manifest=single_manifest,
                output_path=abs_path,
                slicer_overrides=dict(slicer_overrides),
                base_settings_path=args.base_settings
            )
        return

    if not args.output:
        print("Error: --output is required unless --upgrade-in-place is used.")
        sys.exit(1)

    manifest = {}
    if args.manifest:
        with open(args.manifest, 'r') as f:
            manifest = json.load(f)
        manifest['manifest_dir'] = os.path.dirname(os.path.abspath(args.manifest))
    elif args.input_files:
        plates = []
        for i, fpath in enumerate(args.input_files, start=1):
            base_name = os.path.splitext(os.path.basename(fpath))[0]
            plates.append({
                'id': i,
                'name': f"{i}. {base_name}",
                'items': [{
                    'file': os.path.abspath(fpath),
                    'name': base_name,
                    'offset': [0, 0]
                }]
            })
        manifest = {
            'project_name': args.project_name or 'Bambu Project',
            'plates': plates
        }
    else:
        print("Error: Either --manifest, --input-files, or --upgrade-in-place must be provided.")
        sys.exit(1)

    if args.project_name:
        manifest['project_name'] = args.project_name

    build_multiplate_3mf(
        manifest=manifest,
        output_path=args.output,
        slicer_overrides=dict(slicer_overrides),
        base_settings_path=args.base_settings
    )

if __name__ == '__main__':
    main()
