from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Palette:
    path: Path
    raw_triplets: tuple[tuple[int, int, int], ...]

    @property
    def count(self) -> int:
        return len(self.raw_triplets)

    def rgb888(self) -> tuple[tuple[int, int, int], ...]:
        # Aladdin's .RGB files visibly use VGA-style 6-bit channel values (0..63).
        # Scale to 0..255 for preview.
        def scale(v: int) -> int:
            return round(v * 255 / 63) if v <= 63 else min(v, 255)
        return tuple((scale(r), scale(g), scale(b)) for r, g, b in self.raw_triplets)


def parse_rgb_palette(path: str | Path) -> Palette:
    p = Path(path)
    raw = p.read_bytes()
    if len(raw) % 3:
        raise ValueError(f"{p.name}: RGB palette byte length must be divisible by 3")
    triplets = tuple(tuple(raw[i:i + 3]) for i in range(0, len(raw), 3))
    return Palette(p, triplets)  # type: ignore[arg-type]
