#!/usr/bin/env bash
# Learned-feature georeferencing: nadir video frames <-> NC ortho tiles (see scripts/georeg_learned.py).
set -euo pipefail
C=tools/colmap/bin/colmap.exe
G=${GEOREG_DIR:-work/georeg}   # GEOREG_DIR / GEOREG_SKIP: see scripts/georeg_learned.py
MODEL=${1:-work/dense2_sparse_txt}   # undistorted model of work/dense (TXT)
OUT=${2:-work/align.json}            # spawn.json is written next to it
rm -f "$G/database.db"
.venv/Scripts/python.exe scripts/georeg_learned.py prep "$MODEL" work/dense/images
$C feature_extractor --database_path "$G/database.db" --image_path "$G/images" \
  --ImageReader.camera_model PINHOLE --ImageReader.single_camera_per_image 1 \
  --FeatureExtraction.type ALIKED_N16ROT --AlikedExtraction.max_num_features 4096 \
  --AlikedExtraction.min_score 0.1 --FeatureExtraction.use_gpu 0
$C exhaustive_matcher --database_path "$G/database.db" --FeatureMatching.type ALIKED_LIGHTGLUE \
  --AlikedMatching.lightglue_min_score 0.1 --FeatureMatching.use_gpu 0 --TwoViewGeometry.min_num_inliers 12 \
  --TwoViewGeometry.max_error 6
.venv/Scripts/python.exe scripts/georeg_learned.py solve "$MODEL" "$OUT"
