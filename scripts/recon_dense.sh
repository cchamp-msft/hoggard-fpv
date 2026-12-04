#!/usr/bin/env bash
# Dense reconstruction + mesh + texture of the courtyard (in COLMAP model coordinates;
# scripts/align_to_lidar.py gives the similarity applied afterwards in Blender).
#   COLMAP (CUDA): undistort fisheye -> pinhole, PatchMatch stereo, fusion
#   OpenMVS:       Delaunay/graph-cut mesh from fused cloud, texture atlas -> glb
# Usage: [CAMS=<txt model for the crop>] [MIN_PT_DIST=px] scripts/recon_dense.sh [sparse_model_dir]   (run from repo root)
# If work/dense/fused.ply already exists (e.g. from scripts/recon_dense_remote.sh on .35) the COLMAP steps are skipped.
set -euo pipefail
ROOT=$(pwd)
C=$ROOT/tools/colmap/bin/colmap.exe
M=$ROOT/tools/openmvs/vc17/x64/Release
SPARSE=${1:-work/colmap/final}
D=work/dense
mkdir -p "$D"

if [ ! -f "$D/fused.ply" ]; then
if [ ! -d "$D/images" ]; then
  $C image_undistorter --image_path work/images --input_path "$SPARSE" --output_path "$D" \
    --output_type COLMAP --max_image_size 1600 --blank_pixels 0 --min_scale 0.6
fi

# 10 source views per reference image (default 20) and 1200 px keeps PatchMatch ~45 min on a 5060 Ti.
sed -i 's/__auto__, 20/__auto__, 10/' "$D/stereo/patch-match.cfg"
$C patch_match_stereo --workspace_path "$D" --workspace_format COLMAP \
  --PatchMatchStereo.geom_consistency true --PatchMatchStereo.max_image_size 1200

$C stereo_fusion --workspace_path "$D" --workspace_format COLMAP --input_type geometric \
  --output_path "$D/fused.ply" --StereoFusion.min_num_pixels 4 --StereoFusion.max_reproj_error 2
fi

cd "$D"
if [ ! -f mesh.ply ]; then
"$M/InterfaceCOLMAP.exe" -i . -o scene.mvs --image-folder images/
# MIN_PT_DIST thins the fused cloud in image space (px between projections). 2.5 (OpenMVS default) suited the
# 4.5M-point v1 cloud (7.3 GB peak); the 22M-point joint cloud from the GPU box needs ~6 to fit in 32 GB RAM.
"$M/ReconstructMesh.exe" -i scene.mvs -o mesh.mvs --remove-spurious 30 --close-holes 30   --min-point-distance "${MIN_PT_DIST:-2.5}"   # writes mesh.ply
fi
cd "$ROOT"
# Keep 30 m around the flight path, drop floaters (needs work/align.json from georeg_learned.sh).
.venv/Scripts/python.exe scripts/crop_mesh.py "$D/mesh.ply" "$D/mesh_crop.ply" "${CAMS:-work/colmap/txt_final}" work/align.json 30
cd "$D"
# Decimate to ~25% (The Zone builds a trimesh collider for every mesh) and texture with 8K pages.
"$M/TextureMesh.exe" -i scene.mvs -m mesh_crop.ply -o textured.mvs --export-type glb --decimate 0.25 --resolution-level 0 --max-texture-size 8192 --empty-color 8421504 \
  --global-seam-leveling 0 --local-seam-leveling 0
# (OpenMVS 2.4 seam leveling turned most atlas patches black on this scene, so it is off.)
ls -la
