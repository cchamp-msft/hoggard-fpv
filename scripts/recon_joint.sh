#!/usr/bin/env bash
# Joint sparse reconstruction of every clip in a database, from scratch, with COLMAP's global mapper.
#
# Why: extending the v1 model with DJI_0036 (4K) via `mapper --input_path` failed three ways. Only ~24 of
# the 4K frames match v1 well enough to register, and the first global BA after them goes
# non-positive-definite, so COLMAP discards the model. Here vocab-tree matching adds cross-clip pairs,
# then global SfM (rotation averaging + global positioning) solves all frames at once.
#
# Usage: scripts/recon_joint.sh <src database.db> <out dir>   (run from repo root)
#   e.g. scripts/recon_joint.sh work/colmap_v36/database.db work/colmap_joint
# Then georeference the result (scripts/georeg_learned.sh) since its frame is new.
set -euo pipefail
C=tools/colmap/bin/colmap.exe
SRC=$1; W=$2
mkdir -p "$W/sparse" "$W/txt"
[ -f "$W/database.db" ] || cp "$SRC" "$W/database.db"

# Cross-clip pairs: each image's 50 most similar images (vocab tree), on top of the sequential pairs.
$C vocab_tree_matcher --database_path "$W/database.db" \
  --VocabTreeMatching.num_images 50 --FeatureMatching.use_gpu 1

$C global_mapper --database_path "$W/database.db" --image_path work/images --output_path "$W/sparse" \
  --GlobalMapper.ba_refine_principal_point 0

# Largest model first; print every sub-model so a split shows up.
for m in "$W"/sparse/*/; do
  echo "== $m"; $C model_analyzer --path "$m" 2>&1 | grep -E "Registered images|Points|reprojection" || true
done
