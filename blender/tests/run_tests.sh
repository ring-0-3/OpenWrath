#!/usr/bin/env bash
# Run the OpenWrath add-on test tiers.
#
#   blender/tests/run_tests.sh
#
#   1-4.  Pure-python tiers    — system python3, no Blender needed (always run).
#   5-13. Blender gates        — the decidable gates, under Blender's bundled python.
#                                Skipped (not failed) if `blender` is not on PATH.
#                                Gate 8 also needs the Debug/ compiler + `dotnet` (else it skips).
#
# Point the gate at your own locally-decompiled mesh instead of the synthetic cube:
#   OW_MESH_FIXTURE=/path/to/mymesh.xml blender/tests/run_tests.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BLENDER_DIR="$(dirname "$HERE")"

echo "== [1/13] parser tests (system python) =="
python3 "$HERE/test_parser.py"

echo
echo "== [2/13] texture decidable-anchor tests (system python) =="
python3 "$HERE/test_textures.py"

echo
echo "== [3/13] exporter capture/writer tests (system python) =="
python3 "$HERE/test_export.py"

echo
echo "== [4/13] asset-browser thin-front-end tests (system python) =="
python3 "$HERE/test_browser.py"

echo
echo "== [5/13] self-consistency gate (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_self_consistency.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the decidable gate."
fi

echo
echo "== [6/13] exporter round-trip gate: unmodified byte-exact tier + edit detection (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_export_roundtrip.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the exporter gate."
fi

echo
echo "== [7/13] browser self-consistency gate: browser import == CLI import, same scene (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_browser_selfconsistency.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the browser gate."
fi

echo
echo "== [8/13] edited-export compile gate: an EDITED mesh compiles + validates (Blender + compiler) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_edited_export_compiles.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the edited-export compile gate."
fi

echo
echo "== [9/13] multi-export gate: selected stashed meshes -> one <Type>.<id>.xml each (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_export_selected.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the multi-export gate."
fi

echo
echo "== [10/13] edited-skinned-mesh bone-id gate: edited skin keeps varied/correct bone ids (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_edited_skinned_bones.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the edited-skinned-mesh bone-id gate."
fi

echo
echo "== [11/13] edited-export coordinate-frame gate: edited sub-objects export bone-local, not model space (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_edited_rigid_bonelocal.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the edited-export coordinate-frame gate."
fi

echo
echo "== [12/13] edited-mesh UV-seam gate: an edited mesh's UV seam is preserved (not collapsed) on export (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_edited_uv_seam_preserved.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the edited-mesh UV-seam gate."
fi

echo
echo "== [13/13] edited-mesh bounding-volume gate: a GROWN edit recomputes model-space BoundingBox/Sphere (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_edited_bbox_recompute.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the edited-mesh bounding-volume gate."
fi
