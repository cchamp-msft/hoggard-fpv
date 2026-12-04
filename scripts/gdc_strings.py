"""Dump identifiers and string constants from a Godot 4 compiled GDScript (.gdc, GDSC v100+)."""
import struct, sys
import zstandard

def decode(path):
    raw = open(path, "rb").read()
    assert raw[:4] == b"GDSC", "not gdc"
    version, dsize = struct.unpack("<II", raw[4:12])
    body = raw[12:]
    if dsize:
        body = zstandard.ZstdDecompressor().decompress(body, max_output_size=dsize)
    ident_count, const_count, line_count, token_count = struct.unpack("<IIII", body[:16])
    p = 16
    idents = []
    for _ in range(ident_count):
        n = struct.unpack("<I", body[p:p+4])[0]; p += 4
        chars = []
        for i in range(n):
            b = bytes(x ^ 0xB6 for x in body[p:p+4]); p += 4
            chars.append(chr(struct.unpack("<I", b)[0]))
        idents.append("".join(chars))
    # Constants are Variant-encoded; pull out String (type 4) and StringName (21) values.
    consts = []
    for _ in range(const_count):
        t = struct.unpack("<I", body[p:p+4])[0]; p += 4
        base = t & 0xFFFF
        if base in (4, 21, 22):  # STRING, STRING_NAME, NODE_PATH(approx)
            n = struct.unpack("<I", body[p:p+4])[0]; p += 4
            s = body[p:p+n].decode("utf-8", "replace"); p += n + ((4 - n % 4) % 4)
            consts.append(s)
        elif base == 0: pass
        elif base == 1: p += 4
        elif base == 2: p += 8 if t & (1 << 16) else 4
        elif base == 3: p += 8 if t & (1 << 16) else 4
        elif base in (5,):  p += 8      # Vector2
        elif base in (6,):  p += 8      # Vector2i
        elif base in (9,):  p += 12     # Vector3
        elif base in (10,): p += 12     # Vector3i
        elif base in (20,): p += 16     # Color
        else:
            consts.append(f"<stop at variant type {base}>"); break
    return version, idents, consts

if __name__ == "__main__":
    v, ids, cs = decode(sys.argv[1])
    print("version", v)
    print("IDENTS:", " ".join(ids))
    print("CONSTS:")
    for c in cs: print("  ", repr(c))
