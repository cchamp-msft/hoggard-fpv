"""Write a COLMAP 4 TXT model (single-camera rigs, PINHOLE-family cameras) as BIN.

COLMAP 4.2/4.3's own TXT reader aborts on these models (locally: silent 0xC0000409; on the GPU box, PatchMatch:
"vector::_M_range_check ... >= size 33"), even on TXT it wrote itself, while BIN round-trips fine. Layout follows
src/colmap/scene/reconstruction_io_binary.cc (little endian).

Usage: python colmap_txt_to_bin.py <txt_model_dir> <bin_out_dir>
"""
import struct
import sys
from pathlib import Path

CAMERA_MODELS = {"SIMPLE_PINHOLE": 0, "PINHOLE": 1, "SIMPLE_RADIAL": 2, "RADIAL": 3, "OPENCV": 4,
                 "OPENCV_FISHEYE": 5}
SENSOR = {"CAMERA": 0, "IMU": 1}


def rows(p):
    return [l for l in p.read_text().splitlines() if l and not l.startswith("#")]


def main(src, dst):
    dst.mkdir(parents=True, exist_ok=True)
    cams = rows(src / "cameras.txt")
    with open(dst / "cameras.bin", "wb") as f:
        f.write(struct.pack("<Q", len(cams)))
        for l in cams:
            p = l.split()
            f.write(struct.pack("<IiQQ", int(p[0]), CAMERA_MODELS[p[1]], int(p[2]), int(p[3])))
            f.write(struct.pack(f"<{len(p) - 4}d", *map(float, p[4:])))
    rigs = rows(src / "rigs.txt")
    with open(dst / "rigs.bin", "wb") as f:
        f.write(struct.pack("<Q", len(rigs)))
        for l in rigs:
            p = l.split()
            assert p[1] == "1", "only single-sensor rigs"
            f.write(struct.pack("<IIiI", int(p[0]), 1, SENSOR[p[2]], int(p[3])))
    frames = rows(src / "frames.txt")
    with open(dst / "frames.bin", "wb") as f:
        f.write(struct.pack("<Q", len(frames)))
        for l in frames:
            p = l.split()
            n = int(p[9])
            f.write(struct.pack("<II7dI", int(p[0]), int(p[1]), *map(float, p[2:9]), n))
            for k in range(n):
                t, sid, did = p[10 + 3 * k: 13 + 3 * k]
                f.write(struct.pack("<iIQ", SENSOR[t], int(sid), int(did)))
    body = [l for l in (src / "images.txt").read_text().splitlines() if not l.startswith("#")]
    with open(dst / "images.bin", "wb") as f:
        f.write(struct.pack("<Q", len(body) // 2))
        for i in range(0, len(body), 2):
            h, o = body[i].split(), body[i + 1].split()
            f.write(struct.pack("<I7dI", int(h[0]), *map(float, h[1:8]), int(h[8])))
            f.write(h[9].encode() + b"\0")
            f.write(struct.pack("<Q", len(o) // 3))
            buf = bytearray()
            for j in range(0, len(o), 3):
                pid = int(o[j + 2])
                buf += struct.pack("<ddQ", float(o[j]), float(o[j + 1]), pid if pid >= 0 else 2 ** 64 - 1)
            f.write(buf)
    pts = rows(src / "points3D.txt")
    with open(dst / "points3D.bin", "wb") as f:
        f.write(struct.pack("<Q", len(pts)))
        for l in pts:
            p = l.split()
            tr = list(map(int, p[8:]))
            f.write(struct.pack("<Q3d3BdQ", int(p[0]), *map(float, p[1:4]), *map(int, p[4:7]), float(p[7]),
                                len(tr) // 2))
            f.write(struct.pack(f"<{len(tr)}I", *tr))
    print(f"wrote {dst}: {len(cams)} cameras, {len(rigs)} rigs, {len(frames)} frames, {len(body) // 2} images, "
          f"{len(pts)} points")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
