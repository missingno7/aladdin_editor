from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import struct


LEVEL_MAP_RE = re.compile(r"^l[1-9a-d]_map\.pac$", re.IGNORECASE)
BLOCK_BANK_RE = re.compile(r"^m([1-9])_blk\.pac$", re.IGNORECASE)
PARALLAX_RE = re.compile(r"^p([1-9a-d])_par\.pac$", re.IGNORECASE)
LEVEL_BLOCK_BANKS = {
    "l1": "m1",
    "l2": "m1",
    "l3": "m2",
    "l4": "m1",
    "l5": "m3",
    "l6": "m4",
    "l7": "m4",
    "l8": "m5",
    "l9": "m5",
    "la": "m6",
    "lb": "m7",
    "lc": "m8",
    "ld": "m7",
}


@dataclass(frozen=True)
class PacDecodedStream:
    packed_size: int
    unpacked: bytes
    consumed: int
    terminated: bool

    @property
    def unpacked_size(self) -> int:
        return len(self.unpacked)


@dataclass(frozen=True)
class PacInfo:
    path: Path
    family: str
    first_tag: int
    width: int | None
    height: int | None
    packed_size: int
    unpacked_size: int
    consumed: int
    terminated: bool

    @property
    def cell_count(self) -> int | None:
        if self.width is None or self.height is None:
            return None
        return self.width * self.height

    @property
    def body_size(self) -> int:
        return self.packed_size

    @property
    def variant(self) -> int:
        # Kept as a compatibility alias for older UI text. This byte is really
        # the first PAC command tag, not a format variant.
        return self.first_tag


@dataclass(frozen=True)
class LevelMap:
    path: Path
    width: int
    height: int
    cells: tuple[int, ...]
    decoded: PacDecodedStream
    trailing: bytes

    @property
    def cell_count(self) -> int:
        return self.width * self.height

    @property
    def expected_size(self) -> int:
        return 4 + self.cell_count * 2

    @property
    def unique_tiles(self) -> int:
        return len(set(cell & 0x07FF for cell in self.cells))


@dataclass(frozen=True)
class BlockBank:
    path: Path
    decoded: PacDecodedStream
    graphics_offset: int
    metadata_words: tuple[int, ...]
    pixels: bytes

    @property
    def tile_count(self) -> int:
        return len(self.pixels) // 64

    def tile_pixels(self, tile_id: int) -> bytes:
        if tile_id < 0 or tile_id >= self.tile_count:
            return bytes(64)
        start = tile_id * 64
        return self.pixels[start:start + 64]


@dataclass(frozen=True)
class ParallaxImage:
    path: Path
    width: int
    height: int
    pixels: bytes
    decoded: PacDecodedStream

    @property
    def expected_size(self) -> int:
        return self.width * self.height


def is_level_map_pac(path: str | Path) -> bool:
    return LEVEL_MAP_RE.match(Path(path).name) is not None


def is_block_bank_pac(path: str | Path) -> bool:
    return BLOCK_BANK_RE.match(Path(path).name) is not None


def is_parallax_pac(path: str | Path) -> bool:
    return PARALLAX_RE.match(Path(path).name) is not None


def _parallax_dimensions_for_size(unpacked_size: int) -> tuple[int, int]:
    # All inspected DOS Aladdin P?_PAR.PAC assets are 8-bit indexed bitmaps
    # with a fixed 256-pixel height. Most are 512x256; P9 is 320x256.
    if unpacked_size % 256:
        raise ValueError(f"Parallax decoded size {unpacked_size} is not divisible by 256")
    width = unpacked_size // 256
    if width not in {320, 512}:
        raise ValueError(f"Unexpected parallax width {width} for decoded size {unpacked_size}")
    return width, 256


def level_block_bank_stem(level_map_path: str | Path) -> str | None:
    stem = Path(level_map_path).stem.lower().replace("_map", "")
    return LEVEL_BLOCK_BANKS.get(stem)


def decode_pac_stream(raw: bytes, *, max_output: int | None = None) -> PacDecodedStream:
    out = bytearray()
    cursor = 0
    terminated = False

    while cursor < len(raw):
        tag = raw[cursor]
        cursor += 1
        if tag < 0x80:
            count = tag + 1
            end = cursor + count
            if end > len(raw):
                raise ValueError(f"PAC literal run at 0x{cursor - 1:04X} exceeds packed stream")
            out.extend(raw[cursor:end])
            cursor = end
        else:
            if cursor >= len(raw):
                raise ValueError(f"PAC back-reference at 0x{cursor - 1:04X} is missing count byte")
            count = raw[cursor]
            cursor += 1
            if count == 0:
                terminated = True
                break
            offset = tag - 0x100
            source = len(out) + offset
            if source < 0:
                raise ValueError(
                    f"PAC back-reference at 0x{cursor - 2:04X} points before output "
                    f"(offset {offset}, output {len(out)})"
                )
            for _ in range(count):
                out.append(out[source])
                source += 1

        if max_output is not None and len(out) > max_output:
            raise ValueError(f"PAC output exceeds limit of {max_output} bytes")

    return PacDecodedStream(
        packed_size=len(raw),
        unpacked=bytes(out),
        consumed=cursor,
        terminated=terminated,
    )


def parse_level_map_pac(path: str | Path) -> LevelMap:
    p = Path(path)
    if not is_level_map_pac(p):
        raise ValueError(f"{p.name}: not an L?_MAP.PAC level map")
    decoded = decode_pac_stream(p.read_bytes())
    if len(decoded.unpacked) < 4:
        raise ValueError(f"{p.name}: decoded map stream is too small for dimensions")
    width, height = struct.unpack_from("<HH", decoded.unpacked, 0)
    expected_size = 4 + width * height * 2
    if len(decoded.unpacked) < expected_size:
        raise ValueError(
            f"{p.name}: decoded map stream has {len(decoded.unpacked)} bytes, "
            f"expected at least {expected_size}"
        )
    cells = struct.unpack_from("<" + "H" * (width * height), decoded.unpacked, 4)
    return LevelMap(
        path=p,
        width=width,
        height=height,
        cells=tuple(cells),
        decoded=decoded,
        trailing=decoded.unpacked[expected_size:],
    )


def parse_parallax_pac(path: str | Path) -> ParallaxImage:
    p = Path(path)
    if not is_parallax_pac(p):
        raise ValueError(f"{p.name}: not a P?_PAR.PAC parallax bitmap")
    decoded = decode_pac_stream(p.read_bytes())
    width, height = _parallax_dimensions_for_size(decoded.unpacked_size)
    if decoded.unpacked_size != width * height:
        raise ValueError(
            f"{p.name}: decoded parallax stream has {decoded.unpacked_size} bytes, "
            f"expected {width * height}"
        )
    return ParallaxImage(
        path=p,
        width=width,
        height=height,
        pixels=decoded.unpacked,
        decoded=decoded,
    )


def parse_block_bank_pac(path: str | Path) -> BlockBank:
    p = Path(path)
    if not is_block_bank_pac(p):
        raise ValueError(f"{p.name}: not an M?_BLK.PAC block bank")
    decoded = decode_pac_stream(p.read_bytes())
    if len(decoded.unpacked) < 2:
        raise ValueError(f"{p.name}: decoded block bank is too small")
    graphics_offset = struct.unpack_from("<H", decoded.unpacked, 0)[0]
    if graphics_offset < 2 or graphics_offset > len(decoded.unpacked):
        raise ValueError(f"{p.name}: invalid graphics offset 0x{graphics_offset:04X}")
    if (graphics_offset % 2) != 0:
        raise ValueError(f"{p.name}: graphics offset 0x{graphics_offset:04X} is not word-aligned")
    pixels = decoded.unpacked[graphics_offset:]
    if len(pixels) % 64:
        raise ValueError(f"{p.name}: graphics payload size {len(pixels)} is not divisible by 64")
    metadata_raw = decoded.unpacked[2:graphics_offset]
    metadata_words = struct.unpack("<" + "H" * (len(metadata_raw) // 2), metadata_raw)
    return BlockBank(
        path=p,
        decoded=decoded,
        graphics_offset=graphics_offset,
        metadata_words=tuple(metadata_words),
        pixels=pixels,
    )


def inspect_pac(path: str | Path) -> PacInfo:
    p = Path(path)
    raw = p.read_bytes()
    if not raw:
        raise ValueError(f"{p.name}: empty PAC file")
    decoded = decode_pac_stream(raw)

    if LEVEL_MAP_RE.match(p.name):
        level_map = parse_level_map_pac(p)
        return PacInfo(
            path=p,
            family="level map",
            first_tag=raw[0],
            width=level_map.width,
            height=level_map.height,
            packed_size=len(raw),
            unpacked_size=decoded.unpacked_size,
            consumed=decoded.consumed,
            terminated=decoded.terminated,
        )

    if is_parallax_pac(p):
        parallax = parse_parallax_pac(p)
        return PacInfo(
            path=p,
            family="parallax bitmap",
            first_tag=raw[0],
            width=parallax.width,
            height=parallax.height,
            packed_size=len(raw),
            unpacked_size=decoded.unpacked_size,
            consumed=decoded.consumed,
            terminated=decoded.terminated,
        )

    family = "block/tile bank" if is_block_bank_pac(p) else "packed asset"
    return PacInfo(
        path=p,
        family=family,
        first_tag=raw[0],
        width=None,
        height=None,
        packed_size=len(raw),
        unpacked_size=decoded.unpacked_size,
        consumed=decoded.consumed,
        terminated=decoded.terminated,
    )
