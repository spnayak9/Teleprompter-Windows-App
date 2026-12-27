"""Create a small multi-size ICO without external image tooling."""
from __future__ import annotations

import struct
from pathlib import Path


def dib(size: int) -> bytes:
    pixels = bytearray()
    for y in range(size - 1, -1, -1):
        for x in range(size):
            # Rounded blue/purple app tile with a white teleprompter mark.
            edge = min(x, y, size - 1 - x, size - 1 - y)
            bg = (32, 199, 217) if x + y > size else (109, 61, 245)
            if edge < size // 12:
                bg = (16, 24, 45)
            line = (size * 3 // 10 <= y <= size * 36 // 100 and size * 3 // 10 <= x <= size * 7 // 10)
            line = line or (size * 42 // 100 <= y <= size * 48 // 100 and size * 3 // 10 <= x <= size * 7 // 10)
            if line:
                bg = (245, 247, 255)
            pixels.extend((bg[2], bg[1], bg[0], 255))
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(pixels), 0, 0, 0, 0)
    return header + pixels


def write_ico(path: Path) -> None:
    images = [dib(size) for size in (16, 32, 48, 256)]
    directory = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = bytearray()
    for size, image in zip((16, 32, 48, 256), images):
        entries.extend(struct.pack("<BBBBHHII", 0 if size == 256 else size, 0 if size == 256 else size, 0, 0, 1, 32, len(image), offset))
        offset += len(image)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(directory + entries + b"".join(images))


if __name__ == "__main__":
    write_ico(Path(__file__).resolve().parents[1] / "assets" / "app_icon.ico")
