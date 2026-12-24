# Check hole spacing on a watertight STL

Two 5 mm bores on a 60 × 40 × 6 mm plate have nominal centers at (−20, 0) and (20, 0) mm.
The drawing allows 0.05 mm of center error per bore and **separately** specifies a pitch of 40.00 ± 0.05 mm.
Move each bore outward by 0.04 mm. Both centers pass, but the pitch grows by 0.08 mm.

## Export the two cases

Run from the repository root with the [Python modeling environment](../SKILL.md#environment-setup) active and a fresh `pitch-test/` path.
Both cases should pass the exporter's single-shell and watertightness checks.

```bash
python - <<'PY'
from pathlib import Path
import sys

from manifold3d import Manifold

sys.path.insert(0, ".agents/skills/python-manifold-fdm/scripts")
from manifold_fdm_kit import write_stl_clean

out = Path("pitch-test")
out.mkdir()
for name, half_pitch in [("nominal", 20.00), ("shifted", 20.04)]:
    plate = Manifold.cube([60, 40, 6]).translate([-30, -20, 0])
    for x in (-half_pitch, half_pitch):
        bore = Manifold.cylinder(8, 2.5, 2.5, 96)
        plate -= bore.translate([x, 0, -1])
    print(write_stl_clean(plate, str(out / f"{name}.stl"), name))
PY
```

## Measure the saved files

Keep the drawing fixed across both exports. Deriving the target spacing from
`half_pitch` would let the same mistake into the model and its test.

```bash
cat > pitch-test/drawing.json <<'JSON'
{
  "expected_holes": [
    {"center": [-20, 0], "diameter": 5, "tolerance": 0.05},
    {"center": [ 20, 0], "diameter": 5, "tolerance": 0.05}
  ],
  "expected_hole_spacing": {"distance": 40, "tolerance": 0.05}
}
JSON
```

One optional reader is the [Mesh Repair MCP CLI](https://github.com/alphadl/mesh-repair-mcp).
The following commands use a separate Python 3.10+ environment and read the STLs without modifying them.

```bash
python3 -m venv pitch-test/env
pitch-test/env/bin/python -m pip install mesh-repair-mcp==0.7.1
pitch-test/env/bin/mesh-repair check pitch-test/nominal.stl --contract pitch-test/drawing.json --json
pitch-test/env/bin/mesh-repair check pitch-test/shifted.stl --contract pitch-test/drawing.json --json
```

| Export | Individual bores | Measured pitch | `checks.holes.spacing_status` | Exit |
| --- | --- | ---: | --- | ---: |
| nominal | Both pass | 40.00 mm | `pass` | 0 |
| shifted | Both pass | 40.08 mm | `fail` | 1 |

The last command intentionally fails. Check the spacing result in the JSON to distinguish the expected failure from a tool error.
Correct the bore positions in the CAD source before packaging.
This example covers straight, circular Z-axis through-holes in a flat plate. Keep the usual visual inspection, 3MF audit and slicer checks for printable parts.
