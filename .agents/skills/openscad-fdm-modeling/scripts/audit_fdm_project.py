#!/usr/bin/env python3
"""
Automated Engineering, Mesh Topology & Bambu Studio .3mf Slicer Audit Script.

Usage:
  python3 .agents/skills/openscad-fdm-modeling/scripts/audit_fdm_project.py <project_dir>
"""

import argparse
import collections
import glob
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile


def parse_scad_parameters(scad_path):
    """Extract top-level variable assignments (at brace_depth == 0) and comments from an OpenSCAD file."""
    params = []
    pitches = []
    numeric_vars = {}
    brace_depth = 0
    in_block_comment = False

    with open(scad_path, "r", encoding="utf-8", errors="replace") as f:
        for line_no, raw_line in enumerate(f, start=1):
            # Strip block and line comments for brace counting
            code_part = raw_line
            if in_block_comment:
                end_idx = code_part.find("*/")
                if end_idx == -1:
                    continue
                code_part = code_part[end_idx + 2 :]
                in_block_comment = False
            while "/*" in code_part:
                s_idx = code_part.find("/*")
                e_idx = code_part.find("*/", s_idx + 2)
                if e_idx == -1:
                    code_part = code_part[:s_idx]
                    in_block_comment = True
                    break
                code_part = code_part[:s_idx] + code_part[e_idx + 2 :]
            code_no_comment = code_part.split("//", 1)[0]

            if brace_depth == 0:
                line = raw_line.strip()
                if line and not line.startswith("//") and not line.startswith("/*"):
                    m = re.match(r"^([a-zA-Z0-9_$]+)\s*=\s*([^;]+);(?:\s*//\s*(.*))?$", line)
                    if m:
                        name, expr, comment = m.group(1), m.group(2).strip(), (m.group(3) or "").strip()
                        params.append((line_no, name, expr, comment))
                        val = None
                        try:
                            val = float(expr)
                        except ValueError:
                            div_m = re.match(r"^([a-zA-Z0-9_$.]+)\s*/\s*([a-zA-Z0-9_$.]+)$", expr)
                            if div_m:
                                lhs_s, rhs_s = div_m.group(1), div_m.group(2)
                                lhs = numeric_vars.get(lhs_s)
                                if lhs is None:
                                    try:
                                        lhs = float(lhs_s)
                                    except ValueError:
                                        pass
                                rhs = numeric_vars.get(rhs_s)
                                if rhs is None:
                                    try:
                                        rhs = float(rhs_s)
                                    except ValueError:
                                        pass
                                if lhs is not None and rhs is not None and rhs != 0:
                                    val = lhs / rhs
                        if val is not None:
                            numeric_vars[name] = val
                            if "tpi" in name.lower() and val > 0:
                                pitches.append((name, 25.4 / val, f"{val:g} TPI"))
                            elif "pitch" in name.lower() and val > 0:
                                # Avoid duplicate pitch entry if derived from TPI
                                if not any(abs(existing_p - val) < 1e-4 for _, existing_p, _ in pitches):
                                    pitches.append((name, val, f"{val:.3f} mm"))

            brace_depth += code_no_comment.count("{") - code_no_comment.count("}")
            if brace_depth < 0:
                brace_depth = 0

    return params, pitches


def _find_openscad_cli():
    """Locate OpenSCAD CLI, preferring Manifold-capable OpenSCAD 2025+ installs."""
    candidates = []
    if os.environ.get("OPENSCAD_BIN"):
        candidates.append(os.environ["OPENSCAD_BIN"])
    candidates.extend([
        "/Applications/OpenSCAD-Snapshot.app/Contents/MacOS/OpenSCAD",
        "/Applications/OpenSCAD-Nightly.app/Contents/MacOS/OpenSCAD",
        "openscad",
        "/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD",
    ])
    fallback = None
    for cand in candidates:
        if os.path.isabs(cand) and not os.access(cand, os.X_OK):
            continue
        try:
            res = subprocess.run([cand, "--help"], capture_output=True, text=True, timeout=5)
            help_txt = res.stdout + "\n" + res.stderr
            if "Manifold" in help_txt:
                return cand, True
            if fallback is None:
                fallback = (cand, False)
        except Exception:
            continue
    return fallback if fallback else ("openscad", False)


def check_scad_syntax(scad_path, repo_root):
    """Run OpenSCAD CLI syntax/echo check (preferring Manifold-capable OpenSCAD 2025+)."""
    env = os.environ.copy()
    libs_paths = []
    home_libs = os.path.expanduser("~/Documents/OpenSCAD/libraries")
    if os.path.isdir(home_libs):
        libs_paths.append(home_libs)
    libs_dir = os.path.join(repo_root, "openscad-playground-api", "libs")
    if os.path.isdir(libs_dir):
        libs_paths.append(libs_dir)
    if libs_paths and "OPENSCADPATH" not in env:
        env["OPENSCADPATH"] = ":".join(libs_paths)

    oscad_bin, has_manifold = _find_openscad_cli()
    cmd = [oscad_bin]
    if has_manifold:
        cmd.append("--backend=Manifold")

    with tempfile.NamedTemporaryFile(suffix=".echo", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        proc = subprocess.run(
            cmd + ["-o", tmp_path, scad_path],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        output = (proc.stdout + "\n" + proc.stderr).strip()
        warnings = [
            ln for ln in output.splitlines()
            if "WARNING:" in ln or "ERROR:" in ln
        ]
        return proc.returncode == 0 and not warnings, warnings, output
    except Exception as exc:
        return False, [str(exc)], str(exc)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _parse_3mf_mat4(tf_str):
    """Parse a 12-float 3MF affine transform string into a 4x4 column-vector matrix."""
    IDENTITY = (
        (1.0, 0.0, 0.0, 0.0),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    )
    if not tf_str:
        return IDENTITY
    vals = [float(x) for x in tf_str.split()]
    if len(vals) != 12:
        return IDENTITY
    return (
        (vals[0], vals[3], vals[6], vals[9]),
        (vals[1], vals[4], vals[7], vals[10]),
        (vals[2], vals[5], vals[8], vals[11]),
        (0.0, 0.0, 0.0, 1.0),
    )


def _mat4_mul(a, b):
    return tuple(
        tuple(sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4))
        for r in range(4)
    )


def _mat3_det(m):
    return (
        m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
        - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
        + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
    )


def extract_world_transforms(z_archive):
    """
    Parse 3D/3dmodel.model and Metadata/model_settings.config to compute full 4x4 world
    transforms (M_world = M_build_item * M_component) plus part subtypes and parent IDs
    for both single-level and 2-level Production Extension Bambu Studio .3mf archives.
    """
    info = {}
    names = set(z_archive.namelist())
    part_subtypes = {}
    if "Metadata/model_settings.config" in names:
        try:
            ms_root = ET.fromstring(z_archive.read("Metadata/model_settings.config"))
            for obj_el in ms_root.findall(".//object"):
                for p_el in obj_el.findall("./part"):
                    pid = p_el.attrib.get("id")
                    if pid:
                        part_subtypes[pid] = p_el.attrib.get("subtype", "normal_part")
        except Exception:
            pass

    if "3D/3dmodel.model" not in names:
        return info
    try:
        ns = {
            "m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
            "p": "http://schemas.microsoft.com/3dmanufacturing/production/2015/06",
        }
        root = ET.fromstring(z_archive.read("3D/3dmodel.model"))
        build_mats = {}
        for item in root.findall(".//m:build/m:item", ns):
            oid = item.attrib.get("objectid")
            if oid:
                build_mats[oid] = _parse_3mf_mat4(item.attrib.get("transform", ""))

        for obj in root.findall(".//m:resources/m:object", ns):
            oid = obj.attrib.get("id")
            if not oid:
                continue
            m_item = build_mats.get(oid, _parse_3mf_mat4(""))
            info[("3D/3dmodel.model", oid)] = {
                "matrix": m_item,
                "parent_id": oid,
                "subtype": part_subtypes.get(oid, "normal_part"),
            }
            for comp in obj.findall(".//m:components/m:component", ns):
                c_path = (comp.attrib.get(f"{{{ns['p']}}}path") or comp.attrib.get("path") or "").lstrip("/")
                c_oid = comp.attrib.get("objectid")
                m_comp = _parse_3mf_mat4(comp.attrib.get("transform", ""))
                if c_path and c_oid:
                    info[(c_path, c_oid)] = {
                        "matrix": _mat4_mul(m_item, m_comp),
                        "parent_id": oid,
                        "subtype": part_subtypes.get(c_oid, "normal_part"),
                    }
    except Exception:
        pass
    return info


def analyze_mesh_xml(xml_bytes, model_path="", world_transforms=None):
    """Compute vertex/triangle counts, manifold status, connected components, bounds, and Z=0 contact area."""
    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    root = ET.fromstring(xml_bytes)
    meshes_info = []
    world_transforms = world_transforms or {}

    for obj in root.findall(".//m:object", ns):
        mesh = obj.find("m:mesh", ns)
        if mesh is None:
            continue
        oid = obj.attrib.get("id", "?")
        verts_el = mesh.find("m:vertices", ns)
        tris_el = mesh.find("m:triangles", ns)
        if verts_el is None or tris_el is None:
            continue

        t_meta = world_transforms.get((model_path, oid), {})
        m = t_meta.get("matrix", _parse_3mf_mat4(""))
        parent_id = t_meta.get("parent_id", oid)
        subtype = t_meta.get("subtype", "normal_part")
        flip_winding = _mat3_det(m) < 0.0

        m00, m01, m02, m03 = m[0]
        m10, m11, m12, m13 = m[1]
        m20, m21, m22, m23 = m[2]

        verts = []
        for v in verts_el.findall("m:vertex", ns):
            lx, ly, lz = float(v.attrib["x"]), float(v.attrib["y"]), float(v.attrib["z"])
            verts.append((
                m00 * lx + m01 * ly + m02 * lz + m03,
                m10 * lx + m11 * ly + m12 * lz + m13,
                m20 * lx + m21 * ly + m22 * lz + m23,
            ))

        tris = [
            (int(t.attrib["v1"]), int(t.attrib["v3"]), int(t.attrib["v2"]))
            if flip_winding
            else (int(t.attrib["v1"]), int(t.attrib["v2"]), int(t.attrib["v3"]))
            for t in tris_el.findall("m:triangle", ns)
        ]
        if not verts or not tris:
            continue

        xs = [v[0] for v in verts]
        ys = [v[1] for v in verts]
        zs = [v[2] for v in verts]
        x_min, x_max = min(xs), max(xs)
        y_min, y_max = min(ys), max(ys)
        z_min, z_max = min(zs), max(zs)
        x_span = x_max - x_min
        y_span = y_max - y_min
        z_span = z_max - z_min

        edge_counts = collections.Counter()
        parent = list(range(len(verts)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def union(i, j):
            ri, rj = find(i), find(j)
            if ri != rj:
                parent[ri] = rj

        z0_contact_area = 0.0
        elevated_flat_area = 0.0
        midair_flat_90_area = 0.0
        steep_overhang_gt55_area = 0.0
        z_tol = z_min + 0.02

        for v1, v2, v3 in tris:
            e1 = (min(v1, v2), max(v1, v2))
            e2 = (min(v2, v3), max(v2, v3))
            e3 = (min(v3, v1), max(v3, v1))
            edge_counts[e1] += 1
            edge_counts[e2] += 1
            edge_counts[e3] += 1
            union(v1, v2)
            union(v2, v3)

            p1, p2, p3 = verts[v1], verts[v2], verts[v3]
            ux, uy, uz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
            vx, vy, vz = p3[0] - p1[0], p3[1] - p1[1], p3[2] - p1[2]
            cx = uy * vz - uz * vy
            cy = uz * vx - ux * vz
            cz = ux * vy - uy * vx
            norm = math.sqrt(cx * cx + cy * cy + cz * cz)
            area = 0.5 * norm
            if p1[2] <= z_tol and p2[2] <= z_tol and p3[2] <= z_tol:
                z0_contact_area += area
            elif norm > 1e-9:
                nz = cz / norm
                z_avg = (p1[2] + p2[2] + p3[2]) / 3.0
                z_rel = z_avg - z_min
                if nz < -0.985:
                    if 0.05 < z_rel <= 3.0:
                        elevated_flat_area += area
                    if z_rel > 0.25:
                        midair_flat_90_area += area
                elif nz < -0.8192 and z_rel > 0.60:
                    # > 55 deg overhang from vertical: nz = -sin(theta_from_vertical), sin(55 deg) = 0.8192
                    steep_overhang_gt55_area += area

        non_manifold_edges = sum(1 for c in edge_counts.values() if c != 2)
        used_verts = {v for t in tris for v in t}
        volumes = len({find(v) for v in used_verts})
        bbox_xy_area = max(x_span * y_span, 1e-6)
        min_xy_span = max(min(x_span, y_span), 1e-6)
        slenderness = z_span / min_xy_span

        meshes_info.append({
            "object_id": oid,
            "parent_id": parent_id,
            "subtype": subtype,
            "vertices": len(verts),
            "triangles": len(tris),
            "edges": len(edge_counts),
            "non_manifold_edges": non_manifold_edges,
            "volumes": volumes,
            "x_bounds": (x_min, x_max, x_span),
            "y_bounds": (y_min, y_max, y_span),
            "z_bounds": (z_min, z_max, z_span),
            "z0_contact_area_mm2": z0_contact_area,
            "elevated_flat_area_mm2": elevated_flat_area,
            "midair_flat_90_area_mm2": midair_flat_90_area,
            "steep_overhang_gt55_area_mm2": steep_overhang_gt55_area,
            "bbox_xy_area_mm2": bbox_xy_area,
            "contact_ratio": z0_contact_area / bbox_xy_area,
            "slenderness_ratio": slenderness,
        })
    return meshes_info


def audit_3mf(path, scad_pitches):
    """Inspect a .3mf archive for mesh integrity, Bambu Studio compatibility, and slicing heuristics."""
    report = {
        "file": path,
        "size_bytes": os.path.getsize(path),
        "issues": [],
        "slicing_warnings": [],
        "meshes": [],
        "slicer_summary": {},
        "extra_files": [],
    }

    with zipfile.ZipFile(path, "r") as z:
        names = z.namelist()
        report["entries"] = names
        world_transforms = extract_world_transforms(z)

        for name in names:
            if name.endswith(".model"):
                report["meshes"].extend(analyze_mesh_xml(z.read(name), name, world_transforms))
            elif name.endswith(".txt"):
                report["extra_files"].append(name)

        if "Metadata/project_settings.config" not in names:
            report["issues"].append(
                "CRITICAL: Missing `Metadata/project_settings.config` (will trigger Bambu Studio 'invalid config' popup)."
            )
            return report

        cfg = json.loads(z.read("Metadata/project_settings.config").decode("utf-8"))
        plate_json = {}
        if "Metadata/plate_1.json" in names:
            plate_json = json.loads(z.read("Metadata/plate_1.json").decode("utf-8"))

        nozzle_list = cfg.get("nozzle_diameter", [])
        extruder_list = cfg.get("extruder_type", [])
        n_str = nozzle_list[0] if nozzle_list else "?"
        layer_h = float(cfg.get("layer_height", "0.2"))
        init_layer_h = float(cfg.get("initial_layer_print_height", layer_h))
        wall_loops = int(cfg.get("wall_loops", "2"))
        line_w = float(cfg.get("outer_wall_line_width", "0.42"))
        infill_density = cfg.get("sparse_infill_density", "15%")
        infill_pattern = cfg.get("sparse_infill_pattern", "gyroid")
        infill_combination = str(cfg.get("infill_combination", "0"))
        no_sparse_layers = str(cfg.get("wipe_tower_no_sparse_layers", "0"))
        flush_matrix = cfg.get("flush_volumes_matrix", [])
        flush_vector = cfg.get("flush_volumes_vector", [])
        brim_type = cfg.get("brim_type", "auto_brim")
        brim_width = float(cfg.get("brim_width", "0"))
        fil_id = cfg.get("filament_settings_id", [])
        def_fil = cfg.get("default_filament_profile", [])
        fil_type = cfg.get("filament_type", [])
        curr_bed = cfg.get("curr_bed_type", "")
        plate_bed = plate_json.get("bed_type", "")

        report["slicer_summary"] = {
            "printer_model": cfg.get("printer_model"),
            "printer_settings_id": cfg.get("printer_settings_id"),
            "print_settings_id": cfg.get("print_settings_id"),
            "nozzle_diameter": nozzle_list,
            "extruder_type": extruder_list,
            "filament_type": fil_type,
            "filament_settings_id": fil_id,
            "default_filament_profile": def_fil,
            "layer_height": layer_h,
            "initial_layer_print_height": init_layer_h,
            "min_layer_height": cfg.get("min_layer_height"),
            "max_layer_height": cfg.get("max_layer_height"),
            "variable_layer_profile_files": report["extra_files"],
            "wall_loops": wall_loops,
            "outer_wall_line_width": line_w,
            "total_wall_thickness_mm": round(wall_loops * line_w, 2),
            "top_shell_layers": cfg.get("top_shell_layers"),
            "bottom_shell_layers": cfg.get("bottom_shell_layers"),
            "sparse_infill_density": infill_density,
            "sparse_infill_pattern": infill_pattern,
            "infill_combination": infill_combination,
            "wipe_tower_no_sparse_layers": no_sparse_layers,
            "flush_volumes_matrix_len": len(flush_matrix) if isinstance(flush_matrix, list) else 0,
            "brim_type": brim_type,
            "brim_width": brim_width,
            "enable_support": cfg.get("enable_support"),
            "support_type": cfg.get("support_type"),
            "curr_bed_type": curr_bed,
            "plate_1_bed_type": plate_bed,
            "nozzle_temperature": cfg.get("nozzle_temperature"),
            "textured_plate_temp": cfg.get("textured_plate_temp"),
            "outer_wall_speed": cfg.get("outer_wall_speed"),
            "initial_layer_speed": cfg.get("initial_layer_speed"),
        }

        # 1. Schema & Compatibility Checks
        if len(nozzle_list) != len(extruder_list):
            report["issues"].append(
                f"CRITICAL: `nozzle_diameter` length ({len(nozzle_list)}) != `extruder_type` length ({len(extruder_list)})."
            )
        if len(set(nozzle_list)) > 1:
            report["issues"].append(
                f"CRITICAL: Mixed nozzle diameters {nozzle_list} configured — Bambu Studio does not yet support mixed nozzle sizes across extruders."
            )

        expected_def_fil = f"Bambu PLA Basic @BBL X2D {n_str} nozzle"
        if def_fil and def_fil[0] != expected_def_fil:
            report["slicing_warnings"].append(
                f"Printer Default Filament Warning: `default_filament_profile` is `{def_fil[0]}` instead of `{expected_def_fil}` — modifying the printer's default filament preset triggers Bambu Studio's 'Customized Preset' popup. Set project filaments in `filament_settings_id` instead."
            )

        diff_sys = cfg.get("different_settings_to_system")
        for idx_p, preset in enumerate(fil_id):
            if "@BBL X2D" not in preset:
                report["slicing_warnings"].append(
                    f"Project Filament Warning: `filament_settings_id[{idx_p}]` (`{preset}`) is not a standard `@BBL X2D` system preset."
                )
            elif n_str == "0.6" and "PLA Basic" not in preset and preset.endswith("0.6 nozzle"):
                report["slicing_warnings"].append(
                    f"Project Filament Naming Bug: `{preset}` has a `0.6 nozzle` suffix, but on the X2D only `Bambu PLA Basic` uses `0.6 nozzle` — all other 0.6mm X2D filament presets are named `Bambu <Material> @BBL X2D`."
                )
            if isinstance(diff_sys, list) and len(diff_sys) > idx_p + 1 and diff_sys[idx_p + 1]:
                report["slicing_warnings"].append(
                    f"Modified Filament Preset Warning: `different_settings_to_system[{idx_p + 1}]` is `{diff_sys[idx_p + 1]}` (non-empty) for `{preset}`, which may trigger a modified preset prompt."
                )

        # Parse Metadata/model_settings.config for active object extruders & multi-plate registration
        active_extruders = set()
        obj_extruders = {}
        plate_entries = []
        assemble_entries = []
        if "Metadata/model_settings.config" in names:
            try:
                ms_root = ET.fromstring(z.read("Metadata/model_settings.config"))
                for obj_el in ms_root.findall("./object"):
                    oid = obj_el.attrib.get("id")
                    exts = set()
                    for meta in obj_el.findall(".//metadata[@key='extruder']"):
                        val = meta.attrib.get("value")
                        if val and val.isdigit():
                            exts.add(int(val))
                            active_extruders.add(int(val))
                    if oid:
                        obj_extruders[oid] = exts
                for pl_el in ms_root.findall("./plate"):
                    pl_id_el = pl_el.find("./metadata[@key='plater_id']")
                    pl_name_el = pl_el.find("./metadata[@key='plater_name']")
                    pl_id = int(pl_id_el.attrib["value"]) if (pl_id_el is not None and pl_id_el.attrib.get("value", "").isdigit()) else len(plate_entries) + 1
                    pl_name = pl_name_el.attrib.get("value", f"Plate {pl_id}") if pl_name_el is not None else f"Plate {pl_id}"
                    inst_oids = [
                        m_el.attrib["value"]
                        for m_el in pl_el.findall("./model_instance/metadata[@key='object_id']")
                        if "value" in m_el.attrib
                    ]
                    plate_entries.append((pl_id, pl_name, inst_oids))
                for ai_el in ms_root.findall("./assemble/assemble_item"):
                    if "instance_id" in ai_el.attrib and "transform" in ai_el.attrib:
                        assemble_entries.append((ai_el.attrib.get("object_id", "?"), ai_el.attrib["transform"]))
            except Exception:
                pass

        # Verify Bambu Studio 3D Assembly View (<assemble_item>) matrices
        has_custom_3d_assembly = False
        for oid, tf_s in assemble_entries:
            m_asm = _parse_3mf_mat4(tf_s)
            det_asm = _mat3_det(m_asm)
            if det_asm <= 0.0:
                report["issues"].append(
                    f"CRITICAL: `<assemble_item object_id='{oid}'>` has non-positive rotation determinant ({det_asm:.3f}) — reflected matrix will invert normals in Assembly View!"
                )
            t_build = world_transforms.get(("3D/3dmodel.model", oid))
            if t_build:
                bx, by = t_build["matrix"][0][3], t_build["matrix"][1][3]
                ax, ay = m_asm[0][3], m_asm[1][3]
                is_non_identity_rot = (
                    abs(m_asm[0][0] - 1.0) > 1e-3 or abs(m_asm[1][1] - 1.0) > 1e-3 or abs(m_asm[2][2] - 1.0) > 1e-3
                )
                if is_non_identity_rot or math.hypot(ax - bx, ay - by) > 1.0:
                    has_custom_3d_assembly = True
        report["slicer_summary"]["assembly_view_items"] = len(assemble_entries)
        report["slicer_summary"]["assembly_view_configured"] = has_custom_3d_assembly
        if len(plate_entries) >= 2 and assemble_entries and not has_custom_3d_assembly:
            report["slicing_warnings"].append(
                "Assembly View Warning: Multi-plate `.3mf` leaves `<assemble_item>` at flat Prepare-plate coordinates instead of 3D assembled poses (`assemble_transform`)."
            )

        # Verify Bambu Studio multi-plate world-coordinate registration (ceil(sqrt(N)) cols x 307.2 mm pitch)
        if len(plate_entries) >= 1:
            n_plates = len(plate_entries)
            cols_per_row = max(1, math.ceil(math.sqrt(n_plates)))
            plate_pitch = 307.2
            for idx_pl, (pl_id, pl_name, inst_oids) in enumerate(plate_entries):
                if not inst_oids:
                    report["issues"].append(
                        f"CRITICAL: Plate {pl_id} (`{pl_name}`) has 0 `model_instance` entries (empty plate)!"
                    )
                    continue
                col = idx_pl % cols_per_row
                row = idx_pl // cols_per_row
                x_min_pl, x_max_pl = col * plate_pitch, col * plate_pitch + 256.0
                y_min_pl, y_max_pl = -row * plate_pitch, -row * plate_pitch + 256.0
                for oid in inst_oids:
                    t_meta = world_transforms.get(("3D/3dmodel.model", oid))
                    if not t_meta:
                        continue
                    wx, wy = t_meta["matrix"][0][3], t_meta["matrix"][1][3]
                    if not (x_min_pl <= wx <= x_max_pl and y_min_pl <= wy <= y_max_pl):
                        report["issues"].append(
                            f"CRITICAL: Object {oid} assigned to Plate {pl_id} (`{pl_name}`) is at world XY=({wx:.1f}, {wy:.1f}), outside Bambu Studio's {cols_per_row}-column 307.2 mm grid box [{x_min_pl:.1f}..{x_max_pl:.1f}] x [{y_min_pl:.1f}..{y_max_pl:.1f}] (will shift plates or leave Plate {pl_id} empty)!"
                        )

        fil_map = cfg.get("filament_map", [])
        for ext_idx in sorted(active_extruders):
            if ext_idx >= 2 and len(fil_type) >= ext_idx and "TPU" in str(fil_type[ext_idx - 1]).upper():
                phys_nozzle = str(fil_map[ext_idx - 1]) if len(fil_map) >= ext_idx else str(ext_idx)
                if phys_nozzle != "1":
                    report["issues"].append(
                        f"CRITICAL: TPU (`{fil_id[ext_idx - 1] if len(fil_id) >= ext_idx else 'TPU'}`) in slot {ext_idx} is mapped to physical Nozzle {phys_nozzle} (Auxiliary Bowden). On the Bambu Lab X2D, TPU MUST map to physical Nozzle 1 (Main Left direct-drive)."
                    )

        # Parse Metadata/layer_heights_profile.txt if present
        var_lh_summary = []
        min_var_lh = None
        if "Metadata/layer_heights_profile.txt" in names:
            lhp_text = z.read("Metadata/layer_heights_profile.txt").decode("utf-8", errors="replace").strip()
            for line in lhp_text.splitlines():
                if "|" in line:
                    oid_part, data_part = line.split("|", 1)
                    vals = [float(x) for x in data_part.split(";") if x.strip()]
                    hs = vals[1::2]
                    if hs:
                        min_h_obj = min(hs)
                        if min_var_lh is None or min_h_obj < min_var_lh:
                            min_var_lh = min_h_obj
                        var_lh_summary.append(f"{oid_part}: {min_h_obj:.3f}..{max(hs):.3f}mm ({len(hs)} knots)")
        report["slicer_summary"]["variable_layer_height_details"] = var_lh_summary

        if curr_bed == "textured_plate":
            report["issues"].append(
                "CRITICAL: `curr_bed_type` is `'textured_plate'` instead of UI string `'Textured PEI Plate'`."
            )

        # 2. Slicing Quality & Printability Heuristics
        if infill_pattern in ("grid", "triangles"):
            report["slicing_warnings"].append(
                f"Infill Pattern: `{infill_pattern}` crosses over itself on the same layer, causing nozzle accumulation/collisions. Prefer `gyroid`, `crosshatch`, or `cubic`."
            )

        # TPU infill_combination & gyroid guard
        is_tpu_project = any("TPU" in str(ft).upper() for ft in fil_type)
        if is_tpu_project:
            if infill_combination == "1":
                report["slicing_warnings"].append(
                    "TPU Infill Combination Warning: `infill_combination='1'` is enabled on a TPU project — disable it (`'0'`) to avoid volumetric flow spikes in flexible filament."
                )
            if infill_pattern != "gyroid":
                report["slicing_warnings"].append(
                    f"TPU Infill Pattern Warning: `{infill_pattern}` configured on a TPU project — prefer `gyroid` for uniform 360° compliance."
                )

        # Dual-nozzle X2D flush_volumes_matrix (2 * N * N) & flush_volumes_vector (2 * N) validation
        n_fil_slots = len(fil_id) if isinstance(fil_id, list) else 0
        if n_fil_slots >= 2 and "X2D" in str(cfg.get("printer_model", "")):
            exp_fm = 2 * n_fil_slots * n_fil_slots
            exp_fv = 2 * n_fil_slots
            if not isinstance(flush_matrix, list) or len(flush_matrix) != exp_fm:
                report["slicing_warnings"].append(
                    f"X2D Flush Matrix Size Warning: `flush_volumes_matrix` has {len(flush_matrix) if isinstance(flush_matrix, list) else 0} entries, expected `{exp_fm}` (`2 × {n_fil_slots}²`) for dual-nozzle X2D."
                )
            if not isinstance(flush_vector, list) or len(flush_vector) != exp_fv:
                report["slicing_warnings"].append(
                    f"X2D Flush Vector Size Warning: `flush_volumes_vector` has {len(flush_vector) if isinstance(flush_vector, list) else 0} entries, expected `{exp_fv}` (`2 × {n_fil_slots}`)."
                )

        # Per-plate multi-color checks: VLH uniformity + No Sparse Layers clearance + live Bambu Studio CLI slice oracle
        multicolor_plates = []
        vlh_oid_profiles = {}
        if "Metadata/layer_heights_profile.txt" in names:
            for ln in z.read("Metadata/layer_heights_profile.txt").decode("utf-8", errors="replace").splitlines():
                if "|" in ln:
                    k_oid, v_prof = ln.split("|", 1)
                    vlh_oid_profiles[k_oid.replace("object_id=", "").strip()] = v_prof.strip()

        for pl_id, pl_name, inst_oids in plate_entries:
            pl_exts = set()
            for oid in inst_oids:
                pl_exts.update(obj_extruders.get(oid, set()))
            if len(pl_exts) >= 2:
                multicolor_plates.append((pl_id, pl_name, inst_oids))
                if len(inst_oids) >= 2 and vlh_oid_profiles:
                    profs = {vlh_oid_profiles.get(oid) for oid in inst_oids if oid in vlh_oid_profiles}
                    if len(profs) >= 2:
                        report["slicing_warnings"].append(
                            f"VLH + Prime Tower Warning: Multi-color Plate {pl_id} (`{pl_name}`) has {len(inst_oids)} objects with differing Variable Layer Height profiles — Bambu Studio requires uniform layer heights across objects sharing a prime tower."
                        )

        bambu_cli = "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio"
        if multicolor_plates and os.access(bambu_cli, os.X_OK):
            for pl_id, pl_name, _ in multicolor_plates:
                with tempfile.TemporaryDirectory(prefix="audit_bambu_slice_") as td:
                    try:
                        s_proc = subprocess.run(
                            [bambu_cli, "--slice", str(pl_id), "--outputdir", td, path],
                            capture_output=True,
                            text=True,
                            timeout=60,
                        )
                        s_out = (s_proc.stdout + "\n" + s_proc.stderr).strip()
                        if s_proc.returncode != 0:
                            err_lines = [
                                ln.strip() for ln in s_out.splitlines()
                                if ln.strip() and "Invalid T command" not in ln
                            ]
                            tail_msg = err_lines[-2:] if err_lines else [f"exit code {s_proc.returncode}"]
                            report["issues"].append(
                                f"CRITICAL: Bambu Studio CLI `--slice {pl_id}` (`{pl_name}`) failed (exit={s_proc.returncode}): {' | '.join(tail_msg)}"
                            )
                    except Exception as exc:
                        report["slicing_warnings"].append(
                            f"Bambu Studio CLI slice check skipped on Plate {pl_id}: {exc}"
                        )

        bname_low = os.path.basename(path).lower()
        max_mesh_z = max((m["z_bounds"][2] for m in report["meshes"]), default=0.0)
        is_unthreaded_flat_part = (
            max_mesh_z <= 3.5
            or "washer" in bname_low
            or "gasket" in bname_low
            or "spacer" in bname_low
        )

        if not is_unthreaded_flat_part:
            effective_lh = min_var_lh if min_var_lh is not None else layer_h
            for p_name, p_mm, p_desc in scad_pitches:
                layers_per_turn = p_mm / effective_lh
                if layers_per_turn < 5.5:
                    lh_src = f"min variable layer height={effective_lh:.3f}mm" if min_var_lh is not None else f"layer_height={layer_h}mm"
                    report["slicing_warnings"].append(
                        f"Thread Resolution: `{p_name}` ({p_desc}, {p_mm:.3f} mm pitch) has only {layers_per_turn:.1f} layers/turn at `{lh_src}`. Recommend <= {p_mm/6.5:.2f}mm layer height or Variable Layer Height (max quality, r=1 smoothing)."
                    )

        if brim_type == "inner_only" and ("fitment_test" in bname_low or "washer" in bname_low or "gasket" in bname_low):
            report["slicing_warnings"].append(
                f"Brim Strategy Warning: `brim_type='inner_only'` is enabled on `{os.path.basename(path)}`, which can obstruct internal test threads or seal bores on Z=0. Prefer `no_brim` or `outer_only`."
            )

        is_dual_nozzle_job = len(active_extruders) > 1 or any(e > 1 for e in active_extruders)
        max_x_allowed = 235.5 if is_dual_nozzle_job else 256.0

        assembly_z_mins = {}
        for m in report["meshes"]:
            if m["non_manifold_edges"] > 0:
                report["issues"].append(
                    f"CRITICAL: Mesh object {m['object_id']} has {m['non_manifold_edges']} non-manifold edges!"
                )
            if m.get("subtype", "normal_part") != "normal_part":
                continue

            pid = m.get("parent_id", m["object_id"])
            z_min = m["z_bounds"][0]
            if pid not in assembly_z_mins or z_min < assembly_z_mins[pid]:
                assembly_z_mins[pid] = z_min

            if m["x_bounds"][2] > max_x_allowed or m["y_bounds"][2] > 256.0 or m["z_bounds"][2] > 260.0:
                report["issues"].append(
                    f"CRITICAL: Mesh object {m['object_id']} span ({m['x_bounds'][2]:.1f} x {m['y_bounds'][2]:.1f} x {m['z_bounds'][2]:.1f} mm) exceeds Bambu Lab X2D build volume ({max_x_allowed} x 256 x 260 mm)!"
                )
            if abs(z_min) <= 0.05 and m.get("elevated_flat_area_mm2", 0.0) > max(20.0, 2.0 * m["z0_contact_area_mm2"]):
                report["issues"].append(
                    f"Floating Base / Stray Protrusion: Mesh object {m['object_id']} has {m['elevated_flat_area_mm2']:.1f} mm² of downward-facing horizontal surface suspended 0.05..3.0 mm above Z=0 (while Z=0 contact is only {m['z0_contact_area_mm2']:.1f} mm²). Check for a stray bottom lip or unclipped thread!"
                )
            if abs(z_min) <= 0.05 and m["slenderness_ratio"] > 1.2 and brim_type in ("no_brim", "auto_brim") and brim_width <= 0:
                report["slicing_warnings"].append(
                    f"Adhesion Risk: Mesh has slenderness ratio {m['slenderness_ratio']:.2f} (Z={m['z_bounds'][2]:.1f}mm vs XY={min(m['x_bounds'][2], m['y_bounds'][2]):.1f}mm) with `{brim_type}`. Consider a 5mm brim."
                )
            if abs(z_min) <= 0.05 and m["contact_ratio"] < 0.35 and m["z_bounds"][2] > 10.0 and brim_type == "auto_brim":
                report["slicing_warnings"].append(
                    f"Hollow Base Adhesion: Z=0 contact ratio is only {m['contact_ratio']*100:.1f}% ({m['z0_contact_area_mm2']:.1f} mm²). If external threads are at Z=0, prefer `brim_type='inner_only'` with `brim_width=5`."
                )
            supports_off = str(cfg.get("enable_support", "0")) in ("0", "false", "False", "")
            eff_lh_obj = min_var_lh if min_var_lh is not None else layer_h
            if supports_off and m.get("midair_flat_90_area_mm2", 0.0) > 20.0:
                report["slicing_warnings"].append(
                    f"Mid-Air 90° Overhang Risk: Mesh object {m['object_id']} has {m['midair_flat_90_area_mm2']:.1f} mm² of downward-facing horizontal surface above Z=0.25mm with `enable_support=0`. Chamfer ledges <= 45°, add sacrificial bridges, or verify short-span bridging."
                )
            if supports_off and eff_lh_obj > 0.14 and m.get("steep_overhang_gt55_area_mm2", 0.0) > 80.0:
                report["slicing_warnings"].append(
                    f"Steep Overhang (>55°) Risk: Mesh object {m['object_id']} has {m['steep_overhang_gt55_area_mm2']:.1f} mm² of >55° downward overhang at effective layer height {eff_lh_obj:.2f}mm with `enable_support=0`. Taper ramps <= 45° or enable Variable Layer Height."
                )

        for pid, grp_z_min in assembly_z_mins.items():
            if abs(grp_z_min) > 0.05:
                report["issues"].append(
                    f"Bed Seating: Build object {pid} has Z_min = {grp_z_min:.4f} mm (not flush on Z = 0)!"
                )

    return report


def main():
    parser = argparse.ArgumentParser(description="Audit OpenSCAD project & Bambu Studio .3mf exports.")
    parser.add_argument("project_dir", help="Path to the project subfolder.")
    args = parser.parse_args()

    proj_dir = os.path.abspath(args.project_dir)
    repo_root = os.path.dirname(proj_dir)

    print(f"# Automated Engineering & Slicer Audit: `{os.path.basename(proj_dir)}/`\n")

    scad_files = sorted(glob.glob(os.path.join(proj_dir, "*.scad")))
    all_pitches = []
    print("## 1. OpenSCAD Source & Parameters")
    for scad in scad_files:
        ok, warnings, _ = check_scad_syntax(scad, repo_root)
        status = "PASS (0 warnings/errors)" if ok else f"FAIL ({len(warnings)} warnings/errors)"
        print(f"- **File**: `{os.path.basename(scad)}` — Syntax Check: **{status}**")
        for w in warnings:
            print(f"  - `{w}`")
        params, pitches = parse_scad_parameters(scad)
        all_pitches.extend(pitches)
        print("  - **Top-Level Parameters**:")
        for line_no, name, expr, comment in params:
            c_str = f" // {comment}" if comment else ""
            print(f"    - L{line_no}: `{name} = {expr}`{c_str}")

    print("\n## 2. Multi-Angle Previews Status")
    prev_dir = os.path.join(proj_dir, "previews")
    prev_files = sorted(glob.glob(os.path.join(prev_dir, "*.png")))
    scad_mtime = max((os.path.getmtime(s) for s in scad_files), default=0)
    if not prev_files:
        print("- **WARNING**: No preview PNGs found in `previews/`!")
    else:
        for pf in prev_files:
            pmtime = os.path.getmtime(pf)
            stale = " (STALE vs .scad!)" if pmtime + 2 < scad_mtime else ""
            print(f"- `{os.path.basename(pf)}` ({os.path.getsize(pf):,} bytes){stale}")
    for leftover in glob.glob(os.path.join(prev_dir, "*.echo")) + glob.glob(os.path.join(proj_dir, "*.echo")):
        print(f"- **WARNING**: Leftover temporary file `{os.path.relpath(leftover, proj_dir)}` found — remove it before finalizing.")

    print("\n## 3. Exported `.3mf` Mesh & Slicer Settings Audit")
    tmf_files = sorted(glob.glob(os.path.join(proj_dir, "*.3mf")))
    for tmf in tmf_files:
        rep = audit_3mf(tmf, all_pitches)
        tmf_mtime = os.path.getmtime(tmf)
        if tmf_mtime + 2 < scad_mtime and not tmf.endswith("-petg.3mf"):
            rep["slicing_warnings"].append(
                f"Stale Export Warning: `{os.path.basename(tmf)}` is older than `{os.path.basename(scad_files[0])}` — re-export from OpenSCAD and re-run `build_bambu_multiplate_3mf.py`."
            )
        print(f"\n### `{os.path.basename(tmf)}` ({rep['size_bytes']:,} bytes)")
        for m in rep["meshes"]:
            print(
                f"- **Mesh (Object `{m['object_id']}`)**: `{m['vertices']:,}` V / `{m['triangles']:,}` T / "
                f"`{m['edges']:,}` E | **Non-Manifold Edges**: `{m['non_manifold_edges']}` | **Volumes**: `{m['volumes']}`"
            )
            print(
                f"  - **Bounds (mm)**: X=`[{m['x_bounds'][0]:.3f}, {m['x_bounds'][1]:.3f}]` (span `{m['x_bounds'][2]:.3f}`), "
                f"Y=`[{m['y_bounds'][0]:.3f}, {m['y_bounds'][1]:.3f}]` (span `{m['y_bounds'][2]:.3f}`), "
                f"Z=`[{m['z_bounds'][0]:.3f}, {m['z_bounds'][1]:.3f}]` (span `{m['z_bounds'][2]:.3f}`)"
            )
            print(
                f"  - **Bed Footprint (`Z = 0`)**: Contact Area = `{m['z0_contact_area_mm2']:.1f} mm²` "
                f"(`{m['contact_ratio']*100:.1f}%` of XY bbox) | Slenderness (`Z / min_XY`) = `{m['slenderness_ratio']:.2f}` | "
                f"Mid-Air `90°` Area = `{m.get('midair_flat_90_area_mm2', 0.0):.1f} mm²` | `>55°` Overhang = `{m.get('steep_overhang_gt55_area_mm2', 0.0):.1f} mm²`"
            )
        s = rep["slicer_summary"]
        if s:
            print("- **Active `.3mf` Slicer Settings (`Metadata/project_settings.config`)**:")
            print(f"  - **Printer / Nozzle**: `{s['printer_model']}` (`{s['printer_settings_id']}`), Nozzles=`{s['nozzle_diameter']}`, Extruders=`{s['extruder_type']}`")
            print(f"  - **Process / Filament Profile**: `{s['print_settings_id']}` | Project Filaments=`{s['filament_settings_id']}` (Types=`{s['filament_type']}`) | Machine Default=`{s['default_filament_profile']}`")
            print(f"  - **Layer Heights**: `layer_height={s['layer_height']}mm`, `initial_layer={s['initial_layer_print_height']}mm`, range=`{s['min_layer_height']}..{s['max_layer_height']}mm`, Variable Layer Files=`{s['variable_layer_profile_files']}` ({s.get('variable_layer_height_details', [])})")
            print(f"  - **Walls & Shells**: `wall_loops={s['wall_loops']}` (`{s['total_wall_thickness_mm']}mm` total per side @ `{s['outer_wall_line_width']}mm` width), Top=`{s['top_shell_layers']}` layers, Bottom=`{s['bottom_shell_layers']}` layers")
            print(f"  - **Infill & Prime Tower**: `{s['sparse_infill_density']}` `{s['sparse_infill_pattern']}` | `infill_combination={s.get('infill_combination', '0')}` | `wipe_tower_no_sparse_layers={s.get('wipe_tower_no_sparse_layers', '0')}` | `flush_matrix_len={s.get('flush_volumes_matrix_len', 0)}`")
            print(f"  - **Adhesion & Brim**: Bed=`{s['curr_bed_type']}` (plate JSON=`{s['plate_1_bed_type']}`), `brim_type={s['brim_type']}`, `brim_width={s['brim_width']}mm`")
            print(f"  - **Supports & Speeds**: `enable_support={s['enable_support']}` (`{s['support_type']}`), `initial_layer_speed={s['initial_layer_speed']}`, `outer_wall_speed={s['outer_wall_speed']}`")

        if rep["issues"]:
            print("- **❌ CRITICAL ISSUES**:")
            for iss in rep["issues"]:
                print(f"  - {iss}")
        if rep["slicing_warnings"]:
            print("- **⚠️ SLICING & PRINTABILITY WARNINGS**:")
            for warn in rep["slicing_warnings"]:
                print(f"  - {warn}")
        if not rep["issues"] and not rep["slicing_warnings"]:
            print("- **✅ Status**: All automated mesh, schema, and slicing heuristics passed.")


if __name__ == "__main__":
    main()
