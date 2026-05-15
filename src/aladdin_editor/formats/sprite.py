from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct


XIS_FORMAT = 0x0005
XUN_FORMAT = 0x0016


def _decode_run_stream(raw: bytes, target_size: int | None = None) -> tuple[bytes, int]:
    out = bytearray()
    cursor = 0
    while cursor < len(raw) and (target_size is None or len(out) < target_size):
        tag = raw[cursor]
        cursor += 1
        if tag & 0x80:
            count = (tag & 0x7F) + 1
            out.extend(raw[cursor:cursor + count])
            cursor += count
        else:
            count = tag + 1
            if cursor >= len(raw):
                break
            out.extend([raw[cursor]] * count)
            cursor += 1
    return bytes(out), cursor


def xun_row_stride(width: int) -> int:
    return ((width + 3) // 4) * 2


@dataclass(frozen=True)
class SpriteFrame:
    index: int
    width: int
    height: int
    data_size: int
    payload_offset: int
    encoded_size: int
    decoded_offset: int = 0
    decoded_size: int | None = None
    decoded_overrun: int | None = None


@dataclass(frozen=True)
class SpriteSheet:
    path: Path
    data_offset: int
    frame_count: int
    format_code: int
    frames: tuple[SpriteFrame, ...]
    raw: bytes
    decoded_payload: bytes | None = None

    @property
    def is_xis(self) -> bool:
        return self.format_code == XIS_FORMAT

    @property
    def is_xun(self) -> bool:
        return self.format_code == XUN_FORMAT

    @property
    def format_name(self) -> str:
        if self.is_xis:
            return "XIS"
        if self.is_xun:
            return "XUN"
        return f"0x{self.format_code:04X}"

    def frame_payload(self, frame: SpriteFrame) -> bytes:
        return self.raw[frame.payload_offset:frame.payload_offset + frame.encoded_size]

    def decode_xun_frame_indices(self, index: int) -> bytes:
        frame = self.frames[index]
        if self.decoded_payload is None:
            raise ValueError(f"{self.path.name}: XUN sheet has no decoded payload")
        decoded = self.decoded_payload[frame.decoded_offset:frame.decoded_offset + frame.data_size]
        decoded = decoded.ljust(frame.data_size, b"\x00")

        pixels = bytearray()
        stride = xun_row_stride(frame.width)
        for y in range(frame.height):
            row = decoded[y * stride:(y + 1) * stride]
            row_pixels = bytearray()
            for packed in row:
                row_pixels.append(packed >> 4)
                row_pixels.append(packed & 0x0F)
            padding = len(row_pixels) - frame.width
            pixels.extend(row_pixels[padding:padding + frame.width])
        return bytes(pixels)

    def decode_xis_frame_indices(self, index: int) -> bytes:
        frame = self.frames[index]
        payload = self.frame_payload(frame)
        pixels, _used = decode_xis_draw_stream(payload, frame.width, frame.height)
        return pixels

    def frame_ppm_bytes(self, index: int, palette: tuple[tuple[int, int, int], ...]) -> bytes:
        frame = self.frames[index]
        if self.is_xis:
            pixels = self.decode_xis_frame_indices(index)
        elif self.is_xun:
            pixels = self.decode_xun_frame_indices(index)
        else:
            raise ValueError(f"Unsupported sprite format: {self.format_name}")
        rgb = bytearray()
        for value in pixels:
            rgb.extend(palette[value % len(palette)])
        header = f"P6\n{frame.width} {frame.height}\n255\n".encode("ascii")
        return header + bytes(rgb)

    def xun_ppm_bytes(self, index: int, palette: tuple[tuple[int, int, int], ...]) -> bytes:
        return self.frame_ppm_bytes(index, palette)

    def xis_ppm_bytes(self, index: int, palette: tuple[tuple[int, int, int], ...]) -> bytes:
        return self.frame_ppm_bytes(index, palette)


def decode_xis_draw_stream(payload: bytes, width: int, height: int) -> tuple[bytes, int]:
    if not payload:
        return bytes(width * height), 0
    mask = payload[0]
    cursor = 1
    pos = 0
    target = width * height
    pixels = bytearray(target)

    def put_pixel(position: int, color: int) -> None:
        x, y = divmod(position, height)
        if x < width:
            pixels[y * width + x] = color

    while cursor < len(payload) and pos < target:
        tag = payload[cursor]
        cursor += 1
        if tag < 0x80:
            if mask & tag:
                if cursor >= len(payload):
                    break
                count = (((tag << 8) | payload[cursor]) & 0x3FFF) + 1
                cursor += 1
            else:
                count = tag + 1
            if cursor >= len(payload):
                break
            color = payload[cursor]
            cursor += 1
            if color:
                end = min(pos + count, target)
                for position in range(pos, end):
                    put_pixel(position, color)
            pos += count
        else:
            count = (tag & 0x7F) + 1
            for _ in range(count):
                if cursor >= len(payload):
                    break
                color = payload[cursor]
                cursor += 1
                if color and pos < target:
                    put_pixel(pos, color)
                pos += 1

    return bytes(pixels), cursor


def parse_sprite(path: str | Path) -> SpriteSheet:
    p = Path(path)
    raw = p.read_bytes()
    if len(raw) < 6:
        raise ValueError(f"{p.name}: too small for sprite header")

    data_offset, frame_count, format_code = struct.unpack_from("<3H", raw, 0)
    table_end = 6 + frame_count * 6
    if data_offset != table_end:
        raise ValueError(f"{p.name}: frame data offset {data_offset} != table end {table_end}")
    if data_offset > len(raw):
        raise ValueError(f"{p.name}: frame data offset exceeds file size")

    records: list[tuple[int, int, int]] = []
    cursor = 6
    for _index in range(frame_count):
        records.append(struct.unpack_from("<3H", raw, cursor))
        cursor += 6

    frames: list[SpriteFrame] = []
    payload_cursor = data_offset
    if format_code == XIS_FORMAT:
        for index, (width, height, encoded_size) in enumerate(records):
            if payload_cursor + encoded_size > len(raw):
                raise ValueError(f"{p.name}: XIS frame {index} exceeds file size")
            decoded, _used = decode_xis_draw_stream(raw[payload_cursor:payload_cursor + encoded_size], width, height)
            target = width * height
            frames.append(SpriteFrame(
                index=index,
                width=width,
                height=height,
                data_size=encoded_size,
                payload_offset=payload_cursor,
                encoded_size=encoded_size,
                decoded_size=len(decoded),
                decoded_overrun=len(decoded) - target,
            ))
            payload_cursor += encoded_size
    elif format_code == XUN_FORMAT:
        total_decoded_size = 0
        for index, (width, height, decoded_size) in enumerate(records):
            target = xun_row_stride(width) * height
            if decoded_size != target:
                raise ValueError(f"{p.name}: XUN frame {index} decoded size {decoded_size} != stride target {target}")
            total_decoded_size += decoded_size

        decoded_payload, encoded_size = _decode_run_stream(raw[payload_cursor:], total_decoded_size)
        if len(decoded_payload) != total_decoded_size:
            raise ValueError(f"{p.name}: XUN decoded payload {len(decoded_payload)} != target {total_decoded_size}")
        payload_end = payload_cursor + encoded_size
        if raw[payload_end:] != b"\x00":
            raise ValueError(f"{p.name}: XUN payload has unexpected trailing bytes after global stream")

        decoded_cursor = 0
        for index, (width, height, decoded_size) in enumerate(records):
            frames.append(SpriteFrame(
                index=index,
                width=width,
                height=height,
                data_size=decoded_size,
                payload_offset=payload_cursor,
                encoded_size=encoded_size if index == 0 else 0,
                decoded_offset=decoded_cursor,
                decoded_size=decoded_size,
                decoded_overrun=0,
            ))
            decoded_cursor += decoded_size
        payload_cursor = payload_end
    else:
        raise ValueError(f"{p.name}: unsupported sprite format code 0x{format_code:04X}")

    if payload_cursor not in {len(raw), len(raw) - 1}:
        raise ValueError(f"{p.name}: sprite payload ended at {payload_cursor}, file size is {len(raw)}")

    return SpriteSheet(p, data_offset, frame_count, format_code, tuple(frames), raw, decoded_payload if format_code == XUN_FORMAT else None)
