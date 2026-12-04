"""Tiny readers for COLMAP TXT models (cameras.txt, images.txt, points3D.txt)."""
from pathlib import Path

import numpy as np


def qvec_to_rot(q):
    w, x, y, z = q
    return np.array([
        [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * w * z, 2 * x * z + 2 * w * y],
        [2 * x * y + 2 * w * z, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * w * x],
        [2 * x * z - 2 * w * y, 2 * y * z + 2 * w * x, 1 - 2 * x * x - 2 * y * y]])


def read_images(path: Path):
    """Return dict name -> (R world->cam, t, camera centre)."""
    out = {}
    lines = [l for l in path.read_text().splitlines() if l and not l.startswith("#")]
    for i in range(0, len(lines), 2):
        p = lines[i].split()
        q = np.array(list(map(float, p[1:5])))
        t = np.array(list(map(float, p[5:8])))
        R = qvec_to_rot(q)
        out[p[9]] = (R, t, -R.T @ t)
    return out


def read_points(path: Path):
    """Return (xyz Nx3, rgb Nx3 uint8, err N, track_len N)."""
    xyz, rgb, err, tl = [], [], [], []
    for l in path.read_text().splitlines():
        if not l or l.startswith("#"):
            continue
        p = l.split()
        xyz.append([float(v) for v in p[1:4]])
        rgb.append([int(v) for v in p[4:7]])
        err.append(float(p[7]))
        tl.append((len(p) - 8) // 2)
    return np.array(xyz), np.array(rgb, np.uint8), np.array(err), np.array(tl)


def read_cameras(path: Path):
    cams = {}
    for l in path.read_text().splitlines():
        if not l or l.startswith("#"):
            continue
        p = l.split()
        cams[int(p[0])] = (p[1], int(p[2]), int(p[3]), list(map(float, p[4:])))
    return cams
