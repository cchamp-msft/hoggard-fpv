"""Pick the sharpest frame in each sliding window of extracted video frames.

Usage: python select_frames.py <frames_all_dir> <out_dir> [window] [min_rel_sharpness]

Frames were extracted at 25 fps (every 4th frame of 100 fps video). A window of 2
keeps ~12.5 fps, which preserves overlap for fast FPV motion while dropping the
blurrier frame of each pair. Frames far below the local median sharpness are also
dropped entirely (heavy motion blur / looking at empty sky).
"""
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np


def sharpness(path: Path) -> float:
    img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    img = cv2.resize(img, (720, 540), interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(img, cv2.CV_64F).var())


def main() -> None:
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    window = int(sys.argv[3]) if len(sys.argv) > 3 else 2
    min_rel = float(sys.argv[4]) if len(sys.argv) > 4 else 0.35
    frames = sorted(src.glob("*.jpg"))
    scores = np.array([sharpness(f) for f in frames])
    dst.mkdir(parents=True, exist_ok=True)

    kept = 0
    for start in range(0, len(frames), window):
        idx = start + int(np.argmax(scores[start:start + window]))
        lo, hi = max(0, idx - 25), min(len(frames), idx + 25)
        local_median = float(np.median(scores[lo:hi]))
        if scores[idx] < min_rel * local_median:
            continue
        shutil.copy2(frames[idx], dst / frames[idx].name)
        kept += 1
    print(f"frames={len(frames)} kept={kept} median_sharpness={np.median(scores):.1f}")


if __name__ == "__main__":
    main()
