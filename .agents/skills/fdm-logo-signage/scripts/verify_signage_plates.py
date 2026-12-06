#!/usr/bin/env python3
"""
verify_signage_plates.py — Multi-Part Signage Mesh & Build-Plate Layout Gatekeeper

Verifies every mesh referenced in a `plates_manifest.json` (used with
`openscad-fdm-modeling/scripts/build_bambu_multiplate_3mf.py`) BEFORE or AFTER
packaging a multi-plate `.3mf` archive:
  1. 2-manifold watertightness (`non_manifold_edges == 0`)
  2. Connected volume count (`volumes == 1`, or `expected_volumes` override for fitment coupons)
  3. Flush `Z = 0.000` bed seating (`abs(z_min) <= 0.01 mm`)
  4. Bambu Lab X2D envelope fit (`span_x <= 235.5 mm`, `span_y <= 256.0 mm`) & plate margins `[0..256]`
  5. Zero pairwise 2D AABB collisions on multi-item plates (reporting minimum inter-part gap in mm)

Usage:
  python3 .agents/skills/fdm-logo-signage/scripts/verify_signage_plates.py <project_dir>/plates_manifest.json
"""

import argparse
import collections
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
OPENSCAD_SKILL_SCRIPTS = os.path.normpath(
    os.path.join(SCRIPT_DIR, "../../openscad-fdm-modeling/scripts")
)
sys.path.insert(0, OPENSCAD_SKILL_SCRIPTS)
import build_bambu_multiplate_3mf as b3mf  # noqa: E402


def analyze_loaded_mesh(m):
    verts, tris = m["verts"], m["tris"]
    edge_counts = collections.Counter()
    parent = list(range(len(verts)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for v1, v2, v3 in tris:
        for a, b in ((v1, v2), (v2, v3), (v3, v1)):
            edge_counts[(min(a, b), max(a, b))] += 1
        r1, r2, r3 = find(v1), find(v2), find(v3)
        parent[r1] = r2
        parent[find(v2)] = r3

    non_man = sum(1 for c in edge_counts.values() if c != 2)
    used = {v for t in tris for v in t}
    vols = len({find(v) for v in used})
    min_x, max_x, min_y, max_y, min_z, max_z = m["bbox"]
    return {
        "span": (max_x - min_x, max_y - min_y, max_z - min_z),
        "z_min": min_z,
        "non_manifold": non_man,
        "volumes": vols,
        "tris": len(tris),
    }


def main():
    ap = argparse.ArgumentParser(description="Verify multi-part signage meshes and multi-plate AABB non-overlap.")
    ap.add_argument("manifest", help="Path to plates_manifest.json")
    ap.add_argument("--bed-x", type=float, default=256.0, help="Bed X size in mm (default: 256.0)")
    ap.add_argument("--bed-y", type=float, default=256.0, help="Bed Y size in mm (default: 256.0)")
    ap.add_argument("--max-dual-span-x", type=float, default=235.5, help="Max single-item X span for X2D dual-nozzle compatibility (default: 235.5)")
    ap.add_argument("--min-gap", type=float, default=4.0, help="Minimum required XY gap between items on shared plates in mm (default: 4.0)")
    args = ap.parse_args()

    manifest_dir = os.path.dirname(os.path.abspath(args.manifest))
    with open(args.manifest, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    plates = manifest.get("plates", [])
    mesh_cache = {}
    errors = []

    print(f"# Signage Multi-Plate Layout & Topology Verification (`{os.path.basename(args.manifest)}`)")
    print(f"- Plates: **{len(plates)}** | Filaments: `{manifest.get('filaments', [])}`\n")

    for p_idx, plate in enumerate(plates, 1):
        pid = plate.get("id", p_idx)
        pname = plate.get("name", f"Plate {pid}")
        items = plate.get("items", [])
        placed_boxes = []

        for item in items:
            raw_path = item["file"]
            fpath = raw_path if os.path.isabs(raw_path) else os.path.join(manifest_dir, raw_path)
            if fpath not in mesh_cache:
                mesh_cache[fpath] = analyze_loaded_mesh(b3mf.load_mesh(fpath))
            st = mesh_cache[fpath]
            sx, sy, sz = st["span"]
            iname = item.get("name", os.path.basename(fpath))
            exp_vols = item.get("expected_volumes", 3 if "fitment_test" in os.path.basename(fpath) else 1)

            if st["non_manifold"] > 0:
                errors.append(f"Plate {pid} `{iname}`: {st['non_manifold']} non-manifold edges")
            if st["volumes"] != exp_vols:
                errors.append(f"Plate {pid} `{iname}`: volumes={st['volumes']} (expected {exp_vols})")
            if abs(st["z_min"]) > 0.01:
                errors.append(f"Plate {pid} `{iname}`: z_min={st['z_min']:.4f} mm (not seated at Z=0)")
            if sx > args.max_dual_span_x or sy > args.bed_y:
                errors.append(f"Plate {pid} `{iname}`: span {sx:.2f}x{sy:.2f} mm exceeds {args.max_dual_span_x}x{args.bed_y} mm")

            dx, dy = item.get("pos") or item.get("offset", [0.0, 0.0])
            # Plate local coordinates in [0..256] centered at (128, 128)
            x0, x1 = 128.0 + dx - 0.5 * sx, 128.0 + dx + 0.5 * sx
            y0, y1 = 128.0 + dy - 0.5 * sy, 128.0 + dy + 0.5 * sy
            if x0 < 2.0 or x1 > args.bed_x - 2.0 or y0 < 2.0 or y1 > args.bed_y - 2.0:
                errors.append(f"Plate {pid} `{iname}`: plate bounds [{x0:.1f},{x1:.1f}]x[{y0:.1f},{y1:.1f}] too close to bed edge")
            placed_boxes.append((iname, x0, y0, x1, y1, sx, sy, sz))

        min_plate_gap = None
        for i in range(len(placed_boxes)):
            n1, ax0, ay0, ax1, ay1, _, _, _ = placed_boxes[i]
            for j in range(i + 1, len(placed_boxes)):
                n2, bx0, by0, bx1, by1, _, _, _ = placed_boxes[j]
                gx = max(0.0, max(ax0 - bx1, bx0 - ax1))
                gy = max(0.0, max(ay0 - by1, by0 - ay1))
                # Euclidean AABB separation (0 if overlapping)
                overlap = (ax0 < bx1 and bx0 < ax1) and (ay0 < by1 and by0 < ay1)
                gap = -1.0 if overlap else (gx if gy == 0 else (gy if gx == 0 else (gx * gx + gy * gy) ** 0.5))
                if min_plate_gap is None or gap < min_plate_gap:
                    min_plate_gap = gap
                if overlap:
                    errors.append(f"Plate {pid} COLLISION: `{n1}` overlaps `{n2}`!")
                elif gap < args.min_gap:
                    errors.append(f"Plate {pid} TIGHT GAP ({gap:.2f} mm < {args.min_gap} mm): `{n1}` <-> `{n2}`")

        gap_str = f"min AABB gap = {min_plate_gap:.2f} mm" if min_plate_gap is not None else "single item"
        max_sx = max((b[5] for b in placed_boxes), default=0.0)
        max_sy = max((b[6] for b in placed_boxes), default=0.0)
        print(f"- **Plate {pid:2d}** (`{pname}`): {len(placed_boxes):2d} item(s), max span `{max_sx:.1f}x{max_sy:.1f} mm`, {gap_str}")

    if errors:
        print("\n❌ VERIFICATION FAILED:")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)

    print(f"\n✅ ALL {len(plates)} PLATES & {len(mesh_cache)} UNIQUE MESHES PASSED (0 overlaps, 0 non-manifold edges, all spans <= {args.max_dual_span_x}x{args.bed_y} mm)!")


if __name__ == "__main__":
    main()
