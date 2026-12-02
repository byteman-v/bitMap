# Draws the program icon (minimap.ico) in pure Python, no third-party packages: python -I make_icon.py.
# The picture is defined by color_at(u, v) and rendered with supersampling; the ICO holds PNG images of
# 16, 32, 48, 64 and 256 px.
import math
import struct
import zlib
from pathlib import Path

PANEL = (39, 36, 48)
GOLD = (201, 164, 76)
MAP = (58, 74, 52)
STEP = (255, 227, 163)
HEAD = (255, 201, 77)

SS = 4


def rounded_box(x, y, x0, y0, x1, y1, r):
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


TRAIL = [(0.24 + 0.09 * i, 0.78 - 0.07 * i - 0.025 * math.sin(i * 1.1)) for i in range(5)]
HEAD_AT = (0.70, 0.36)


def color_at(u, v):
    if not rounded_box(u, v, 0.02, 0.02, 0.98, 0.98, 0.18):
        return None
    if not rounded_box(u, v, 0.09, 0.09, 0.91, 0.91, 0.12):
        return GOLD
    c = MAP if rounded_box(u, v, 0.14, 0.14, 0.86, 0.86, 0.08) else PANEL
    hx, hy = HEAD_AT
    d = math.hypot(u - hx, v - hy)
    if d <= 0.075:
        return HEAD
    if d <= 0.13:
        return PANEL if d <= 0.095 else HEAD
    for i, (x, y) in enumerate(TRAIL):
        if math.hypot(u - x, v - y) <= 0.035 + 0.006 * i:
            return STEP
    return c


def render(n):
    rows = []
    for py in range(n):
        row = bytearray()
        for px in range(n):
            acc = [0, 0, 0, 0]
            for sy in range(SS):
                for sx in range(SS):
                    c = color_at((px + (sx + 0.5) / SS) / n, (py + (sy + 0.5) / SS) / n)
                    if c:
                        acc[0] += c[0]
                        acc[1] += c[1]
                        acc[2] += c[2]
                        acc[3] += 255
            k = SS * SS
            a = acc[3] // k
            if a:
                row += bytes((acc[0] * 255 // acc[3], acc[1] * 255 // acc[3], acc[2] * 255 // acc[3], a))
            else:
                row += b"\0\0\0\0"
        rows.append(bytes(row))
    return rows


def png(n):
    raw = b"".join(b"\0" + r for r in render(n))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def ico(sizes=(16, 32, 48, 64, 256)):
    images = [png(n) for n in sizes]
    head = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    for n, data in zip(sizes, images):
        entries += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return head + entries + b"".join(images)


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "minimap.ico"
    out.write_bytes(ico())
    print(out)
