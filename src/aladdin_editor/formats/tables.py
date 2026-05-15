from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct


TERMINATOR = 0xFFFF


@dataclass(frozen=True)
class WordListEntry:
    key: int
    values: tuple[int, ...]

    def format_values(self) -> str:
        if not self.values:
            return "—"
        return ", ".join(f"0x{v:04X}" for v in self.values)


@dataclass(frozen=True)
class WordListTable:
    path: Path
    words: tuple[int, ...]
    entries: tuple[WordListEntry, ...]
    trailing_words: tuple[int, ...]

    @property
    def byte_size(self) -> int:
        return len(self.words) * 2


def parse_terminated_word_table(path: str | Path) -> WordListTable:
    p = Path(path)
    raw = p.read_bytes()
    if len(raw) % 2:
        raise ValueError(f"{p.name}: expected even byte length for 16-bit table, got {len(raw)}")
    words = struct.unpack("<" + "H" * (len(raw) // 2), raw)

    entries: list[WordListEntry] = []
    i = 0
    while i < len(words):
        key = words[i]
        i += 1
        # Many L?_* tables end with a standalone 0xFFFF file terminator.
        if key == TERMINATOR and i == len(words):
            break
        values: list[int] = []
        while i < len(words) and words[i] != TERMINATOR:
            values.append(words[i])
            i += 1
        if i >= len(words):
            # Preserve the incomplete tail as an entry; this helps RE rather than hiding it.
            entries.append(WordListEntry(key, tuple(values)))
            return WordListTable(p, tuple(words), tuple(entries), tuple())
        i += 1  # Skip 0xFFFF terminator.
        entries.append(WordListEntry(key, tuple(values)))

    return WordListTable(p, tuple(words), tuple(entries), tuple())
