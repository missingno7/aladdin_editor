from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct


@dataclass(frozen=True)
class JamImage:
    path: Path
    width: int
    height: int
    layout: int
    unknown: int
    palette_raw: bytes
    pixels: bytes
    stream_length: int

    def palette_rgb888(self) -> tuple[tuple[int, int, int], ...]:
        if len(self.palette_raw) % 3:
            raise ValueError("JAM palette length is not divisible by 3")
        out: list[tuple[int, int, int]] = []
        for i in range(0, len(self.palette_raw), 3):
            r, g, b = self.palette_raw[i:i + 3]
            out.append((round(r * 255 / 63), round(g * 255 / 63), round(b * 255 / 63)))
        return tuple(out)

    def ppm_bytes(self) -> bytes:
        """Return a binary PPM image suitable for Tk PhotoImage."""
        palette = self.palette_rgb888()
        rgb = bytearray()
        for px in self.pixels:
            if px >= len(palette):
                rgb.extend((0, 0, 0))
            else:
                rgb.extend(palette[px])
        header = f"P6\n{self.width} {self.height}\n255\n".encode("ascii")
        return header + bytes(rgb)


def _pixel_target(offset: int, width: int, height: int, layout: int) -> int:
    horizontal = layout == 8
    if horizontal:
        x = offset % width
        y = offset // width
    elif layout == 9:
        x = offset // height
        y = offset % height
    else:
        raise ValueError(f"Unsupported JAM layout: {layout}")
    return y * width + x


def parse_jam(path: str | Path) -> JamImage:
    p = Path(path)
    raw = p.read_bytes()
    if len(raw) < 16:
        raise ValueError(f"{p.name}: too small for JAM header")
    magic, stream_length, width, height, layout, unknown, palette_len = struct.unpack_from("<4s6H", raw, 0)
    if magic != b"XCOM":
        raise ValueError(f"{p.name}: invalid JAM magic {magic!r}")
    if stream_length != len(raw):
        raise ValueError(f"{p.name}: JAM length field {stream_length} != file length {len(raw)}")
    palette_start = 16
    palette_end = palette_start + palette_len
    if palette_end > len(raw):
        raise ValueError(f"{p.name}: palette exceeds file size")
    palette = raw[palette_start:palette_end]
    if palette_len % 3:
        raise ValueError(f"{p.name}: JAM palette length {palette_len} is not divisible by 3")

    decoded = bytearray(width * height)
    cursor = palette_end
    offset = 0
    while cursor < len(raw):
        tag = raw[cursor]
        cursor += 1
        if tag == 0:
            break
        if tag < 0x80:
            if tag < 0x40:
                count = tag + 1
            else:
                if cursor >= len(raw):
                    raise ValueError(f"{p.name}: truncated long-repeat count")
                count = (((tag ^ 0x40) << 8) | raw[cursor]) + 1
                cursor += 1
            if cursor >= len(raw):
                raise ValueError(f"{p.name}: truncated repeat color")
            color = raw[cursor]
            cursor += 1
            for _ in range(count):
                if offset >= width * height:
                    break
                decoded[_pixel_target(offset, width, height, layout)] = color
                offset += 1
        else:
            count = tag - 0x7F
            if cursor + count > len(raw):
                raise ValueError(f"{p.name}: truncated literal run")
            for color in raw[cursor:cursor + count]:
                if offset >= width * height:
                    break
                decoded[_pixel_target(offset, width, height, layout)] = color
                offset += 1
            cursor += count

    return JamImage(
        path=p,
        width=width,
        height=height,
        layout=layout,
        unknown=unknown,
        palette_raw=palette,
        pixels=bytes(decoded),
        stream_length=stream_length,
    )
