#!/usr/bin/env bash
# Run the OpenWrath add-on test tiers.
#
#   blender/tests/run_tests.sh
#
#   1-4. Pure-python tiers     — system python3, no Blender needed (always run).
#   5-7. Blender gates         — the decidable gates, under Blender's bundled python.
#                                Skipped (not failed) if `blender` is not on PATH.
#
# Point the gate at your own locally-decompiled mesh instead of the synthetic cube:
#   OW_MESH_FIXTURE=/path/to/mymesh.xml blender/tests/run_tests.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BLENDER_DIR="$(dirname "$HERE")"

echo "== [1/7] parser tests (system python) =="
python3 "$HERE/test_parser.py"

echo
echo "== [2/7] texture decidable-anchor tests (system python) =="
python3 "$HERE/test_textures.py"

echo
echo "== [3/7] exporter capture/writer tests (system python) =="
python3 "$HERE/test_export.py"

echo
echo "== [4/7] asset-browser thin-front-end tests (system python) =="
python3 "$HERE/test_browser.py"

echo
echo "== [5/7] self-consistency gate (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_self_consistency.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the decidable gate."
fi

echo
echo "== [6/7] exporter round-trip gate: unmodified byte-exact tier + edit detection (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_export_roundtrip.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the exporter gate."
fi

echo
echo "== [7/7] browser self-consistency gate: browser import == CLI import, same scene (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_browser_selfconsistency.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the browser gate."
fi
