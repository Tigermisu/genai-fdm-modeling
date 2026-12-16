#!/usr/bin/env bash
# scripts/render_previews.sh
# Render multi-angle orthographic previews and cross-section for OpenSCAD models.
# Part of the openscad-fdm-modeling skill.
#
# Primary engine: OpenSCAD REST API service (http://localhost:3000) for Manifold speed & pre-loaded BOSL2.
# Fallback engine: Native openscad CLI binary.

set -euo pipefail

SCAD_FILE="${1:-}"
OUTPUT_DIR="${2:-}"

if [ -z "$SCAD_FILE" ]; then
  echo "Usage: $0 <model.scad> [output_dir]"
  echo "Example: $0 project_dir/enclosure.scad project_dir/previews"
  exit 1
fi

if [ ! -f "$SCAD_FILE" ]; then
  echo "Error: File '$SCAD_FILE' does not exist."
  exit 1
fi

if [ -z "$OUTPUT_DIR" ]; then
  SCAD_DIR="$(dirname "$SCAD_FILE")"
  if [ "$SCAD_DIR" = "." ] || [ -z "$SCAD_DIR" ]; then
    OUTPUT_DIR="./previews"
  else
    OUTPUT_DIR="$SCAD_DIR/previews"
  fi
fi

mkdir -p "$OUTPUT_DIR"

API_URL="${OPENSCAD_API_URL:-http://localhost:3000/api}"
API_URL="${API_URL%/}"

# Check if the local REST API service is active (must return OpenSCAD JSON health)
if curl -s -m 2 "$API_URL/health" | grep -q '"status":"ok"'; then
  echo "⚡ OpenSCAD REST API service detected at $API_URL"
  echo "Rendering multi-angle previews via REST API (Manifold engine)..."

  # Read source code and render multi-angle previews
  node -e '
    const fs = require("node:fs");

    const scadCode = fs.readFileSync(process.argv[1], "utf8");
    const outDir = process.argv[2];
    const apiBase = process.argv[3];

    async function run() {
      // 1. Multi-angle previews (ISO, Top, Front, Right)
      const multiRes = await fetch(`${apiBase}/preview/multi`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: scadCode, imgsize: [1024, 1024] })
      });
      const multiData = await multiRes.json();
      if (multiData.success && multiData.views) {
        for (const [angle, view] of Object.entries(multiData.views)) {
          if (view.base64) {
            fs.writeFileSync(`${outDir}/preview_${angle}.png`, Buffer.from(view.base64, "base64"));
          }
        }
      }

      // 2. Bottom view (not included in /api/preview/multi default 4-pack)
      const botRes = await fetch(`${apiBase}/preview`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code: scadCode,
          camera: "0,0,0,180,0,0,0",
          imgsize: [1024, 1024]
        })
      });
      const botData = await botRes.json();
      if (botData.success && botData.base64) {
        fs.writeFileSync(`${outDir}/preview_bottom.png`, Buffer.from(botData.base64, "base64"));
      }

      // 3. Cross-section, fitment_test, and print_all previews if supported
      const extraModes = [
        { mode: "cross_section", file: "preview_section.png", camera: "0,0,0,75,0,25,0" },
        { mode: "fitment_test", file: "preview_fitment_test.png", camera: "0,0,0,55,0,35,0" },
        { mode: "print_all", file: "preview_print_all.png", camera: "0,0,0,55,0,45,0" }
      ];
      for (const item of extraModes) {
        if (scadCode.includes(`"${item.mode}"`)) {
          const res = await fetch(`${apiBase}/preview`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              code: scadCode,
              vars: { part_to_render: item.mode },
              camera: item.camera,
              imgsize: [1024, 1024]
            })
          });
          const data = await res.json();
          if (data.success && data.base64) {
            fs.writeFileSync(`${outDir}/${item.file}`, Buffer.from(data.base64, "base64"));
          }
        }
      }

      // 4. Syntax check log
      const checkRes = await fetch(`${apiBase}/check`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: scadCode })
      });
      const checkData = await checkRes.json();
      fs.writeFileSync(`${outDir}/syntax_check.log`, JSON.stringify(checkData, null, 2));
      if (!checkData.valid) {
        console.error("❌ OpenSCAD syntax/geometry check failed:", checkData.errors || checkData.warnings);
        process.exit(1);
      }
    }

    run().catch(err => {
      console.error("API error:", err.message);
      process.exit(1);
    });
  ' "$SCAD_FILE" "$OUTPUT_DIR" "$API_URL"

  echo "Done! Rendered previews saved to $OUTPUT_DIR:"
  ls -lh "$OUTPUT_DIR"/preview_*.png 2>/dev/null || true
  exit 0
fi

echo "⚠️  REST API not reachable at $API_URL (or blocked by sandbox). Falling back to local OpenSCAD CLI."

# Auto-detect local workspace BOSL2 library if OPENSCADPATH is unset
if [ -z "${OPENSCADPATH:-}" ]; then
  SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
  REPO_ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
  _PATHS=""
  [ -d "$HOME/Documents/OpenSCAD/libraries" ] && _PATHS="$HOME/Documents/OpenSCAD/libraries"
  if [ -d "$REPO_ROOT/openscad-playground-api/libs" ]; then
    _PATHS="${_PATHS:+${_PATHS}:}$REPO_ROOT/openscad-playground-api/libs"
  fi
  [ -n "$_PATHS" ] && export OPENSCADPATH="$_PATHS"
fi

# Locate OpenSCAD binary — prefer Manifold-capable OpenSCAD 2025+ (Snapshot/Nightly/CLI) over legacy 2021.01
OPENSCAD_CMD=""
_CANDIDATES=()
[ -n "${OPENSCAD_BIN:-}" ] && _CANDIDATES+=("$OPENSCAD_BIN")
_CANDIDATES+=(
  "/Applications/OpenSCAD-Snapshot.app/Contents/MacOS/OpenSCAD"
  "/Applications/OpenSCAD-Nightly.app/Contents/MacOS/OpenSCAD"
  "openscad"
  "/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD"
)
for _cand in "${_CANDIDATES[@]}"; do
  if command -v "$_cand" >/dev/null 2>&1 || [ -x "$_cand" ]; then
    if "$_cand" --help 2>&1 | grep -q "Manifold"; then
      OPENSCAD_CMD="$_cand"
      break
    elif [ -z "$OPENSCAD_CMD" ]; then
      OPENSCAD_CMD="$_cand"
    fi
  fi
done

if [ -z "$OPENSCAD_CMD" ]; then
  echo "Error: Neither the REST API service nor the local OpenSCAD binary could be found."
  echo "Start the REST API: cd openscad-playground-api && npm start"
  echo "Or install OpenSCAD natively."
  exit 1
fi

# Check if Manifold backend is supported
BACKEND_FLAG=""
if "$OPENSCAD_CMD" --help 2>&1 | grep -q "Manifold"; then
  BACKEND_FLAG="--backend=Manifold"
fi

echo "Using OpenSCAD CLI: $OPENSCAD_CMD (OPENSCADPATH=${OPENSCADPATH:-unset})"
echo "Rendering previews for: $SCAD_FILE"
echo "Output directory: $OUTPUT_DIR"

# 1. Syntax & geometry verification (fail fast on missing includes, unknown modules, or warnings)
echo "==> Running syntax and geometry check..."
CHECK_LOG="$OUTPUT_DIR/syntax_check.log"
CHECK_ECHO="$OUTPUT_DIR/check.echo"
if ! "$OPENSCAD_CMD" ${BACKEND_FLAG} -o "$CHECK_ECHO" "$SCAD_FILE" >"$CHECK_LOG" 2>&1; then
  rm -f "$CHECK_ECHO"
  echo "❌ OpenSCAD exited with non-zero status. Log:"
  cat "$CHECK_LOG"
  exit 1
fi
rm -f "$CHECK_ECHO"
if grep -q -E "WARNING:|ERROR:" "$CHECK_LOG"; then
  echo "❌ OpenSCAD emitted WARNING/ERROR during check (refusing to render blank/broken previews):"
  grep -E "WARNING:|ERROR:" "$CHECK_LOG"
  exit 1
fi
echo "    Syntax check passed (0 warnings, 0 errors)."

# 2. Isometric Overview
echo "==> Rendering Isometric Overview..."
"$OPENSCAD_CMD" ${BACKEND_FLAG} --preview --projection=o --autocenter --viewall \
  --camera=0,0,0,55,0,45,0 --imgsize=1024,1024 \
  -o "$OUTPUT_DIR/preview_iso.png" "$SCAD_FILE" 2>/dev/null

# 3. Front View (Check Z=0 bed seating and heights)
echo "==> Rendering Front Profile..."
"$OPENSCAD_CMD" ${BACKEND_FLAG} --preview --projection=o --autocenter --viewall \
  --camera=0,0,0,90,0,0,0 --imgsize=1024,1024 \
  -o "$OUTPUT_DIR/preview_front.png" "$SCAD_FILE" 2>/dev/null

# 4. Right View (Check overhang angles and profiles)
echo "==> Rendering Right Profile..."
"$OPENSCAD_CMD" ${BACKEND_FLAG} --preview --projection=o --autocenter --viewall \
  --camera=0,0,0,90,0,90,0 --imgsize=1024,1024 \
  -o "$OUTPUT_DIR/preview_right.png" "$SCAD_FILE" 2>/dev/null

# 5. Top View (Check hole alignment and clearances)
echo "==> Rendering Top View..."
"$OPENSCAD_CMD" ${BACKEND_FLAG} --preview --projection=o --autocenter --viewall \
  --camera=0,0,0,0,0,0,0 --imgsize=1024,1024 \
  -o "$OUTPUT_DIR/preview_top.png" "$SCAD_FILE" 2>/dev/null

# 6. Bottom View (Check first-layer footprint and bed contact)
echo "==> Rendering Bottom View..."
"$OPENSCAD_CMD" ${BACKEND_FLAG} --preview --projection=o --autocenter --viewall \
  --camera=0,0,0,180,0,0,0 --imgsize=1024,1024 \
  -o "$OUTPUT_DIR/preview_bottom.png" "$SCAD_FILE" 2>/dev/null

# 7. Internal Cross-Section (if cross_section is supported by the model)
if grep -q '"cross_section"' "$SCAD_FILE"; then
  echo "==> Rendering Internal Cross-Section..."
  "$OPENSCAD_CMD" ${BACKEND_FLAG} --preview --projection=o --autocenter --viewall \
    -D 'part_to_render="cross_section"' --camera=0,0,0,75,0,25,0 --imgsize=1024,1024 \
    -o "$OUTPUT_DIR/preview_section.png" "$SCAD_FILE" 2>/dev/null || true
fi

# 8. Fitment Test Preview (if fitment_test is supported by the model)
if grep -q '"fitment_test"' "$SCAD_FILE"; then
  echo "==> Rendering Fitment Test Preview..."
  "$OPENSCAD_CMD" ${BACKEND_FLAG} --preview --projection=o --autocenter --viewall \
    -D 'part_to_render="fitment_test"' --camera=0,0,0,55,0,35,0 --imgsize=1024,1024 \
    -o "$OUTPUT_DIR/preview_fitment_test.png" "$SCAD_FILE" 2>/dev/null || true
fi

# 9. Print-All Assembly Preview (if print_all is supported by the model)
if grep -q '"print_all"' "$SCAD_FILE"; then
  echo "==> Rendering Print-All Preview..."
  "$OPENSCAD_CMD" ${BACKEND_FLAG} --preview --projection=o --autocenter --viewall \
    -D 'part_to_render="print_all"' --camera=0,0,0,55,0,45,0 --imgsize=1024,1024 \
    -o "$OUTPUT_DIR/preview_print_all.png" "$SCAD_FILE" 2>/dev/null || true
fi

echo "Done! Rendered previews saved to $OUTPUT_DIR:"
ls -lh "$OUTPUT_DIR"/preview_*.png 2>/dev/null || true
