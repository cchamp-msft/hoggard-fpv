#!/usr/bin/env bash
# Add a clip to a joint reconstruction and re-solve globally (the approach that merged v36, where
# incremental extension failed on weak connectivity):
#   copy the joint DB -> extract SIFT for the new clip only -> vocab-tree match the new frames against
#   everything (already-matched pairs are skipped) + sequential match within the clip -> global_mapper.
# Usage: scripts/recon_joint_add.sh <src_db> <out_dir> <tag> <camera_model> <focal> [extra params...]
#   e.g. scripts/recon_joint_add.sh work/colmap_joint/database.db work/colmap_joint2 i8989 OPENCV 1390
set -euo pipefail
C=tools/colmap/bin/colmap.exe
SRC=$1; W=$2; TAG=$3; MODEL=$4; FOCAL=$5
mkdir -p "$W/sparse"
[ -f "$W/database.db" ] || cp "$SRC" "$W/database.db"
(cd work/images && ls "$TAG"/*.jpg) > "$W/new_images.txt"

$C feature_extractor --database_path "$W/database.db" --image_path work/images \
  --image_list_path "$W/new_images.txt" \
  --ImageReader.single_camera 1 --ImageReader.camera_model "$MODEL" \
  --FeatureExtraction.use_gpu 1 --SiftExtraction.max_num_features 12000 \
  --FeatureExtraction.max_image_size 3200 --SiftExtraction.domain_size_pooling 0
.venv/Scripts/python.exe scripts/set_camera_prior.py "$W/database.db" "$FOCAL"

$C sequential_matcher --database_path "$W/database.db" \
  --SequentialMatching.overlap 15 --SequentialMatching.quadratic_overlap 1 --SequentialMatching.loop_detection 0
$C vocab_tree_matcher --database_path "$W/database.db" \
  --VocabTreeMatching.match_list_path "$W/new_images.txt" \
  --VocabTreeMatching.num_images 80 --FeatureMatching.use_gpu 1

$C global_mapper --database_path "$W/database.db" --image_path work/images --output_path "$W/sparse" \
  --GlobalMapper.ba_refine_principal_point 0
for m in "$W"/sparse/*/; do
  echo "== $m"; $C model_analyzer --path "$m" 2>&1 | grep -E "Registered images|Points|reprojection" || true
done
