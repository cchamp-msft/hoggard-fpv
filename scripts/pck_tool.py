"""Minimal Godot 4 .pck reader: list files and extract matching paths (read-only).

Usage:
  python pck_tool.py <game.pck> list [substring]
  python pck_tool.py <game.pck> extract <out_dir> <substring> [<substring> ...]
"""
import struct
import sys
from pathlib import Path

PACK_DIR_ENCRYPTED = 1
PACK_REL_FILEBASE = 2


def read_index(path: Path):
    f = path.open("rb")
    if f.read(4) != b"GDPC":
        raise SystemExit("not a GDPC pack")
    fmt, major, minor, patch = struct.unpack("<4I", f.read(16))
    flags, file_base = 0, 0
    if fmt >= 2:
        flags, file_base = struct.unpack("<IQ", f.read(12))
    if fmt >= 3:
        dir_offset = struct.unpack("<Q", f.read(8))[0]
        f.seek(dir_offset)
    else:
        f.read(16 * 4)  # reserved
    if flags & PACK_DIR_ENCRYPTED:
        raise SystemExit("encrypted directory")
    if flags & PACK_REL_FILEBASE:
        file_base += 0  # relative to pack start; pack starts at 0 for standalone .pck
    count = struct.unpack("<I", f.read(4))[0]
    entries = []
    for _ in range(count):
        n = struct.unpack("<I", f.read(4))[0]
        name = f.read(n).rstrip(b"\0").decode("utf-8", "replace")
        ofs, size = struct.unpack("<QQ", f.read(16))
        f.read(16)  # md5
        eflags = struct.unpack("<I", f.read(4))[0] if fmt >= 2 else 0
        entries.append((name, file_base + ofs, size, eflags))
    return f, (fmt, major, minor, patch, flags), entries


def main():
    pck = Path(sys.argv[1])
    f, ver, entries = read_index(pck)
    cmd = sys.argv[2]
    if cmd == "list":
        sub = sys.argv[3] if len(sys.argv) > 3 else ""
        print("pack", ver, "files", len(entries), file=sys.stderr)
        for name, ofs, size, ef in entries:
            if sub in name:
                print(f"{size:>12} {ef} {name}")
    elif cmd == "extract":
        out = Path(sys.argv[3])
        subs = sys.argv[4:]
        for name, ofs, size, ef in entries:
            if any(s in name for s in subs):
                if ef & 1:
                    print("skip encrypted", name)
                    continue
                dst = out / name.replace("res://", "").lstrip("/")
                dst.parent.mkdir(parents=True, exist_ok=True)
                f.seek(ofs)
                dst.write_bytes(f.read(size))
                print("extracted", name, size)


if __name__ == "__main__":
    main()
