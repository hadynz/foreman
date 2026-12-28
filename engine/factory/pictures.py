"""The stand-in picture shared by development captures."""

import struct
import zlib

PNG = b"\x89PNG\r\n\x1a\n"


def placeholder(width: int = 320, height: int = 200) -> bytes:
    """A plain grey picture, for a stand-in machine that has no desktop to take one of."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    rows = (b"\x00" + bytes((112, 120, 128)) * width) * height
    return PNG + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
