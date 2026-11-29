#!/usr/bin/env python3
"""Generate the Obsidian Launcher icon.png (pixel-art grass block) — pure stdlib."""
import os, struct, zlib

SIZE = 64
GREENS = ["#57a639", "#4f9c33", "#5fb03d", "#54a336", "#5fae3c", "#4c9a31"]
BROWNS = ["#7a5a3a", "#6d4f33", "#82613f", "#715236", "#7d5c3c", "#66492e"]
DIRT_TOP = int(SIZE * 0.28)


def hex2rgb(c):
    return (int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16))


def main():
    rows = []
    for y in range(SIZE):
        row = []
        for x in range(SIZE):
            seed = (x * 7 + y * 13 + x * y) % 997
            if y < DIRT_TOP:
                c = GREENS[seed % len(GREENS)]
            elif y < DIRT_TOP + 2:
                c = GREENS[seed % len(GREENS)] if (x + y) % 3 else BROWNS[seed % len(BROWNS)]
            else:
                c = BROWNS[seed % len(BROWNS)]
            row.append(hex2rgb(c))
        rows.append(row)
    raw = b"".join(b"\x00" + bytes(v for px in r for v in px) for r in rows)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(
            ">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.png")
    with open(out, "wb") as f:
        f.write(png)
    print("wrote", out, len(png), "bytes")


if __name__ == "__main__":
    main()
