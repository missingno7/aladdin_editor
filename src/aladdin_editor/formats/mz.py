from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import struct
from typing import Iterable


@dataclass(frozen=True)
class MZHeader:
    magic: int
    last_page_bytes: int
    pages: int
    relocations: int
    header_paragraphs: int
    min_extra_paragraphs: int
    max_extra_paragraphs: int
    ss: int
    sp: int
    checksum: int
    ip: int
    cs: int
    relocation_table_offset: int
    overlay_number: int

    @property
    def header_size(self) -> int:
        return self.header_paragraphs * 16

    @property
    def entry_linear(self) -> int:
        return self.cs * 16 + self.ip

    @property
    def stack_linear(self) -> int:
        return self.ss * 16 + self.sp

    @property
    def declared_file_size(self) -> int:
        final_page = self.last_page_bytes or 512
        return max(0, (self.pages - 1) * 512 + final_page)


@dataclass(frozen=True)
class MZImage:
    path: Path
    raw: bytes
    header: MZHeader
    load_image: bytes
    relocations: tuple[tuple[int, int], ...]

    @property
    def actual_file_size(self) -> int:
        return len(self.raw)

    def embedded_asset_paths(self) -> list[str]:
        # Debug/development path strings in this EXE are NUL-terminated ASCII.
        matches = re.findall(rb"\x5ctom\x5c[A-Za-z0-9_.$-]+\.[A-Za-z0-9_]+", self.load_image)
        out: list[str] = []
        seen: set[str] = set()
        for item in matches:
            s = item.decode("ascii", errors="replace")
            if s not in seen:
                out.append(s)
                seen.add(s)
        return out

    def find_ascii_offsets(self, needle: str) -> list[int]:
        b = needle.encode("ascii")
        offsets: list[int] = []
        start = 0
        while True:
            idx = self.load_image.find(b, start)
            if idx < 0:
                return offsets
            offsets.append(idx)
            start = idx + 1


def parse_mz(path: str | Path) -> MZImage:
    p = Path(path)
    raw = p.read_bytes()
    if len(raw) < 28:
        raise ValueError(f"{p} is too small to be an MZ executable")

    values = struct.unpack_from("<14H", raw, 0)
    header = MZHeader(*values)
    if header.magic != 0x5A4D:
        raise ValueError(f"{p} is not an MZ executable: magic=0x{header.magic:04X}")
    if header.header_size > len(raw):
        raise ValueError("MZ header size exceeds file size")

    relocs: list[tuple[int, int]] = []
    cursor = header.relocation_table_offset
    for _ in range(header.relocations):
        if cursor + 4 > len(raw):
            raise ValueError("Relocation table extends beyond end of file")
        off, seg = struct.unpack_from("<HH", raw, cursor)
        relocs.append((seg, off))
        cursor += 4

    load_image = raw[header.header_size:]
    return MZImage(p, raw, header, load_image, tuple(relocs))


def header_lines(image: MZImage) -> list[str]:
    h = image.header
    return [
        f"Path: {image.path}",
        f"Actual file size: {image.actual_file_size} bytes",
        f"Declared MZ size: {h.declared_file_size} bytes",
        f"Header size: {h.header_size} bytes",
        f"Load image size: {len(image.load_image)} bytes",
        f"Entrypoint: {h.cs:04X}:{h.ip:04X} (linear 0x{h.entry_linear:05X})",
        f"Initial stack: {h.ss:04X}:{h.sp:04X} (linear 0x{h.stack_linear:05X})",
        f"Relocations: {h.relocations}",
        f"Relocation table offset: 0x{h.relocation_table_offset:04X}",
        f"Min extra paragraphs: {h.min_extra_paragraphs}",
        f"Max extra paragraphs: {h.max_extra_paragraphs}",
    ]
