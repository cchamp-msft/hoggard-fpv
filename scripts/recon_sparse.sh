#!/usr/bin/env bash
# Sparse SfM of the selected drone frames with COLMAP (GPU SIFT, fisheye camera model).
# Usage: scripts/recon_sparse.sh  (run from repo root)
set -euo pipefail
C=tools/colmap/bin/colmap.exe
W=work/colmap
mkdir -p "$W/sparse"

$C feature_extractor \
  --database_path "$W/database.db" \
  --image_path work/images \
  --ImageReader.single_camera 1 \
  --ImageReader.camera_model OPENCV_FISHEYE \
  --FeatureExtraction.use_gpu 1 \
  --SiftExtraction.max_num_features 12000 \
  --SiftExtraction.estimate_affine_shape 0 \
  --SiftExtraction.domain_size_pooling 1

# COLMAP 4 will not verify fisheye pairs without a focal prior.
.venv/Scripts/python.exe scripts/set_camera_prior.py "$W/database.db" 700

# Sequential matching (video order) plus vocab-tree loop detection for the
# places the flight revisits (breezeway, stairs, courtyard).
$C sequential_matcher \
  --database_path "$W/database.db" \
  --SequentialMatching.overlap 20 \
  --SequentialMatching.quadratic_overlap 1 \
  --SequentialMatching.loop_detection 1 \
  --SequentialMatching.loop_detection_period 5 \
  --SequentialMatching.loop_detection_num_images 60

$C mapper \
  --database_path "$W/database.db" \
  --image_path work/images \
  --output_path "$W/sparse" \
  --Mapper.ba_refine_principal_point 0 \
  --Mapper.init_min_tri_angle 8 \
  --Mapper.multiple_models 1

for d in "$W"/sparse/*/; do
  echo "== model $d"
  $C model_analyzer --path "$d" 2>&1 | grep -E "Cameras|Images|Registered|Points|Observations|reprojection" || true
done

# The fast flight splits into sub-models that share a few frames: merge the two largest,
# register any leftover frames, then bundle-adjust (principal point fixed).
read -r M1 M2 < <(for d in "$W"/sparse/*/; do
  n=$($C model_analyzer --path "$d" 2>&1 | sed -n 's/.*Registered images: \([0-9]*\).*/\1/p')
  echo "$n $d"; done | sort -rn | head -2 | awk '{print $2}' | tr '\n' ' ')
mkdir -p "$W/merged" "$W/reg" "$W/final" "$W/txt_final"
$C model_merger --input_path1 "$M1" --input_path2 "$M2" --output_path "$W/merged"
$C image_registrator --database_path "$W/database.db" --input_path "$W/merged" --output_path "$W/reg"
$C bundle_adjuster --input_path "$W/reg" --output_path "$W/final" --BundleAdjustment.refine_principal_point 0
$C model_converter --input_path "$W/final" --output_path "$W/txt_final" --output_type TXT
$C model_analyzer --path "$W/final" 2>&1 | grep -E "Registered images|Points:|reprojection"
