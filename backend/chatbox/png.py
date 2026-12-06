import struct
import zlib
from typing import BinaryIO

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
BLOCK_SIZE = 64 * 1024
# These chunks describe the same pixels after lossless IDAT recompression.
PRESERVED_CHUNKS = {
    b"IHDR", b"PLTE", b"IEND", b"bKGD", b"cHRM", b"cICP", b"cLLI", b"gAMA",
    b"iCCP", b"mDCV", b"sBIT", b"sRGB", b"tRNS",
}


def repack_png(source: BinaryIO, target: BinaryIO) -> bool:
    """Copy PNG metadata and recompress the existing filtered scanlines."""
    try:
        return _repack_png(source, target)
    except (struct.error, zlib.error):
        return False


def _repack_png(source: BinaryIO, target: BinaryIO) -> bool:
    if source.read(8) != PNG_SIGNATURE:
        return False
    target.write(PNG_SIGNATURE)
    decoder = zlib.decompressobj()
    encoder = zlib.compressobj(level=9)
    saw_data = False
    finished_data = False
    scanline_limit = 0
    scanline_bytes = 0

    def write_image_data(data: bytes):
        if data:
            target.write(struct.pack(">I4s", len(data), b"IDAT"))
            target.write(data)
            target.write(struct.pack(">I", zlib.crc32(data, zlib.crc32(b"IDAT"))))

    while header := source.read(8):
        length, kind = struct.unpack(">I4s", header)
        if kind == b"IDAT":
            if finished_data or not scanline_limit:
                return False
            saw_data = True
            while length:
                compressed = source.read(min(length, BLOCK_SIZE))
                if not compressed:
                    return False
                length -= len(compressed)
                while compressed:
                    scanlines = decoder.decompress(compressed, BLOCK_SIZE)
                    scanline_bytes += len(scanlines)
                    if scanline_bytes > scanline_limit or decoder.unused_data:
                        return False
                    write_image_data(encoder.compress(scanlines))
                    compressed = decoder.unconsumed_tail
            if len(source.read(4)) != 4:
                return False
            continue

        if saw_data and not finished_data:
            if not decoder.eof:
                return False
            write_image_data(encoder.flush())
            finished_data = True
        # Keep animated or signed PNGs and unknown unsafe chunks on the original path.
        if kind == b"acTL" or (kind not in PRESERVED_CHUNKS and not kind[3:4].islower()):
            return False
        target.write(header)
        if kind == b"IHDR":
            if length != 13:
                return False
            data = source.read(17)
            if len(data) != 17:
                return False
            width, height = struct.unpack_from(">II", data)
            # Maximum bytes per RGBA16 pixel plus filters for interlaced passes.
            scanline_limit = width * height * 8 + height * 8
            target.write(data)
        else:
            remaining = length + 4
            while remaining:
                data = source.read(min(remaining, BLOCK_SIZE))
                if not data:
                    return False
                target.write(data)
                remaining -= len(data)
        if kind == b"IEND":
            return finished_data and not source.read(1) and target.tell() < source.tell()
    return False
