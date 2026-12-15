#!/usr/bin/env bash
# Run the OpenWrath add-on test tiers.
#
#   blender/tests/run_tests.sh
#
#   1-4.   Pure-python tiers   — system python3, no Blender needed (always run).
#   5-19.  Blender gates       — the decidable gates, under Blender's bundled python.
#                                Skipped (not failed) if `blender` is not on PATH.
#                                Gates 8 + 14's compile step also need the Debug/ compiler +
#                                `dotnet` (else that step skips).
#
# Point the gate at your own locally-decompiled mesh instead of the synthetic cube:
#   OW_MESH_FIXTURE=/path/to/mymesh.xml blender/tests/run_tests.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BLENDER_DIR="$(dirname "$HERE")"

echo "== [1/20] parser tests (system python) =="
python3 "$HERE/test_parser.py"

echo
echo "== [2/20] texture decidable-anchor tests (system python) =="
python3 "$HERE/test_textures.py"

echo
echo "== [3/20] exporter capture/writer tests (system python) =="
python3 "$HERE/test_export.py"

echo
echo "== [4/20] asset-browser thin-front-end tests (system python) =="
python3 "$HERE/test_browser.py"

echo
echo "== [5/20] self-consistency gate (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_self_consistency.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the decidable gate."
fi

echo
echo "== [6/20] exporter round-trip gate: unmodified byte-exact tier + edit detection (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_export_roundtrip.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the exporter gate."
fi

echo
echo "== [7/20] browser self-consistency gate: browser import == CLI import, same scene (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_browser_selfconsistency.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the browser gate."
fi

echo
echo "== [8/20] edited-export compile gate: an EDITED mesh compiles + validates (Blender + compiler) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_edited_export_compiles.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the edited-export compile gate."
fi

echo
echo "== [9/20] multi-export gate: selected stashed meshes -> one <Type>.<id>.xml each (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_export_selected.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the multi-export gate."
fi

echo
echo "== [10/20] edited-skinned-mesh bone-id gate: edited skin keeps varied/correct bone ids (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_edited_skinned_bones.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the edited-skinned-mesh bone-id gate."
fi

echo
echo "== [11/20] edited-export coordinate-frame gate: edited sub-objects export bone-local, not model space (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_edited_rigid_bonelocal.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the edited-export coordinate-frame gate."
fi

echo
echo "== [12/20] edited-mesh UV-seam gate: an edited mesh's UV seam is preserved (not collapsed) on export (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_edited_uv_seam_preserved.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the edited-mesh UV-seam gate."
fi

echo
echo "== [13/20] edited-mesh bounding-volume gate: a GROWN edit recomputes model-space BoundingBox/Sphere (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_edited_bbox_recompute.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the edited-mesh bounding-volume gate."
fi

echo
echo "== [14/20] feature-complete edit gate: one FEATURE-RICH edited mesh — every per-element property reproduced + compiles (Blender + compiler) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_edited_reconstruction_complete.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the feature-complete edit gate."
fi

echo
echo "== [15/20] skeleton no-op round-trip gate: W3DHierarchy readback faithful per-pivot (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_skeleton_roundtrip.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the skeleton round-trip gate."
fi

echo
echo "== [16/20] mesh↔skeleton coupling gate: posing a bone deforms the bound mesh; byte-exact kept (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_mesh_skeleton_coupling.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the mesh↔skeleton coupling gate."
fi

echo
echo "== [17/20] skeleton structural-edit gate: rename/reparent/add/remove/invert all faithful (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_skeleton_structural_edit.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the skeleton structural-edit gate."
fi

echo
echo "== [18/20] pose→skeleton bake gate: a pose bakes into the exported skeleton; idle/mesh byte-exact (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_skeleton_pose_bake.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the pose-bake gate."
fi

echo
echo "== [19/20] skeleton reference-ripple gate: add/remove/reorder renumber pivots + remap container BoneIndex & skin bone ids (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_skeleton_reference_ripple.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the skeleton reference-ripple gate."
fi

echo "== [20/20] tangent-frame gate: carried on a topology-preserving edit, GENERATED for added geometry (Blender) =="
if command -v blender >/dev/null 2>&1; then
  blender --background --python "$HERE/test_tangent_generation.py"
else
  echo "SKIP: 'blender' not on PATH — install Blender 4.1+ to run the tangent-frame gate."
fi
