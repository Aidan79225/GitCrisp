"""Hand-built multi-frame files: Qt reads animations and multi-page TIFF but writes neither."""

from __future__ import annotations

import struct

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage


def gif_bytes(colors: list[int], *, size: int = 4, delay_cs: int = 2) -> bytes:
    """A GIF with one solid *size*-square frame per entry, each red (0) or blue (1)."""
    out = bytearray(b"GIF89a")
    out += struct.pack("<HHBBB", size, size, 0x80, 0, 0)
    out += bytes([255, 0, 0, 0, 0, 255])
    out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"  # loop for ever
    for color in colors:
        out += b"\x21\xf9\x04\x00" + struct.pack("<H", delay_cs) + b"\x00\x00"
        out += b"\x2c" + struct.pack("<HHHHB", 0, 0, size, size, 0)
        # A clear code (4) before every pixel keeps each code three bits wide.
        codes = [code for _ in range(size * size) for code in (4, color)] + [5]
        bits = sum(code << (3 * i) for i, code in enumerate(codes))
        data = bits.to_bytes((3 * len(codes) + 7) // 8, "little")
        out += b"\x02"  # the smallest code size, then the data in blocks of up to 255
        for start in range(0, len(data), 255):
            block = data[start : start + 255]
            out += bytes([len(block)]) + block
        out += b"\x00"
    return bytes(out + b"\x3b")


def tiff_bytes(pages: list[tuple[int, int]]) -> bytes:
    """A grayscale TIFF with one uncompressed page per (width, height)."""
    out = bytearray(b"II*\x00\x00\x00\x00\x00")
    next_pointer = 4
    for number, (width, height) in enumerate(pages):
        pixels = len(out)
        out += bytes([80 * (number + 1) % 256]) * (width * height)
        out += b"\x00" * (len(out) % 2)
        struct.pack_into("<I", out, next_pointer, len(out))
        tags = [
            (256, width),
            (257, height),
            (258, 8),  # bits per sample
            (259, 1),  # no compression
            (262, 1),  # black is zero
            (273, pixels),
            (277, 1),  # samples per pixel
            (278, height),
            (279, width * height),
        ]
        out += struct.pack("<H", len(tags))
        for tag, value in tags:
            out += struct.pack("<HHII", tag, 4, 1, value)
        next_pointer = len(out)
        out += b"\x00\x00\x00\x00"
    return bytes(out)


def _chunk(name: bytes, payload: bytes) -> bytes:
    return name + struct.pack("<I", len(payload)) + payload + b"\x00" * (len(payload) % 2)


def _still_webp_chunk(color: str, size: int) -> bytes:
    """The picture chunk of a lossless still WebP, to be wrapped in a frame."""
    image = QImage(size, size, QImage.Format_RGB32)
    image.fill(QColor(color))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    assert image.save(buffer, "WEBP", 100)
    return bytes(data.data())[12:]


def webp_bytes(colors: list[str], *, size: int = 4, delay_ms: int = 20) -> bytes:
    """An animated WebP with one solid *size*-square frame per colour."""

    def u24(value: int) -> bytes:
        return value.to_bytes(3, "little")

    body = _chunk(b"VP8X", b"\x02\x00\x00\x00" + u24(size - 1) * 2)
    body += _chunk(b"ANIM", b"\x00" * 6)
    for color in colors:
        header = u24(0) * 2 + u24(size - 1) * 2 + u24(delay_ms) + b"\x02"
        body += _chunk(b"ANMF", header + _still_webp_chunk(color, size))
    return b"RIFF" + struct.pack("<I", len(body) + 4) + b"WEBP" + body
