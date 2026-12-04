#!/usr/bin/env bash
# Add another clip's frames (already selected into work/images/<tag>/) to the existing sparse model.
# Works on a copy (work/colmap_<tag>/) so work/colmap/final stays intact until the result checks out.
#   - new frames get their own OPENCV_FISHEYE camera (single camera for the clip) + focal prior
#   - sequential matching within the clip, vocab-tree loop detection across both clips
#   - mapper continues from the base model, then global BA (principal points fixed). multiple_models=0 is
#     essential: with the default, COLMAP 4.2 spent 3.7 h extending the model and then wrote the last tiny side
#     model (3 images) over it. Sparser global BAs speed it up (ba_global_ignore_redundant_points3D broke BA here; this Ceres has no CUDA). (image_registrator can't chain a clip:
#     it doesn't triangulate between new frames, so only 3 of 1,324 registered.)
# SKIP_MATCH=1 reuses features/matches already in work/colmap_<tag>/database.db (re-seeds the camera only).
# K=k1,k2,k3,k4 seeds the fisheye distortion (same lens as v1: K=0.152,0.124,-0.062,-0.0107).
# Usage: [DB_SRC=<database.db>] scripts/recon_add_video.sh <tag> <focal_prior_px> [base_model]   (run from repo root)
# Chain clips by passing the previous clip's work/colmap_<tag>/final and DB_SRC=work/colmap_<tag>/database.db.
set -euo pipefail
C=tools/colmap/bin/colmap.exe
TAG=$1; FOCAL=$2; BASE=${3:-work/colmap/final}
W=work/colmap_$TAG
mkdir -p "$W/reg" "$W/final" "$W/txt_final"
[ -f "$W/database.db" ] || cp "${DB_SRC:-work/colmap/database.db}" "$W/database.db"
(cd work/images && ls "$TAG"/*.jpg) > "$W/new_images.txt"

if [ -n "${SKIP_MATCH:-}" ]; then
  .venv/Scripts/python.exe scripts/set_camera_prior.py "$W/database.db" "$FOCAL" ${K:+k=$K}
else
$C feature_extractor --database_path "$W/database.db" --image_path work/images \
  --image_list_path "$W/new_images.txt" \
  --ImageReader.single_camera 1 --ImageReader.camera_model OPENCV_FISHEYE \
  --FeatureExtraction.use_gpu 1 --SiftExtraction.max_num_features 12000 \
  --FeatureExtraction.max_image_size 3200 --SiftExtraction.domain_size_pooling 0
.venv/Scripts/python.exe scripts/set_camera_prior.py "$W/database.db" "$FOCAL" ${K:+k=$K}

$C sequential_matcher --database_path "$W/database.db" \
  --SequentialMatching.overlap 20 --SequentialMatching.quadratic_overlap 1 \
  --SequentialMatching.loop_detection 1 --SequentialMatching.loop_detection_period 3 \
  --SequentialMatching.loop_detection_num_images 80
fi

$C mapper --database_path "$W/database.db" --image_path work/images \
  --input_path "$BASE" --output_path "$W/reg" --Mapper.ba_refine_principal_point 0 \
  --Mapper.multiple_models 0 --Mapper.ba_global_frames_ratio 1.3 --Mapper.ba_global_points_ratio 1.3
$C model_analyzer --path "$W/reg" 2>&1 | grep -E "Cameras|Registered|Points|reprojection" || true
$C bundle_adjuster --input_path "$W/reg" --output_path "$W/final" --BundleAdjustment.refine_principal_point 0
$C model_converter --input_path "$W/final" --output_path "$W/txt_final" --output_type TXT
$C model_analyzer --path "$W/final" 2>&1 | grep -E "Cameras|Registered|Points|reprojection"
