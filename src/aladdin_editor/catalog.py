from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from collections import Counter


@dataclass(frozen=True)
class AssetFile:
    path: Path
    size: int
    extension: str


@dataclass(frozen=True)
class AssetCatalog:
    root: Path
    files: tuple[AssetFile, ...]

    @classmethod
    def scan(cls, root: str | Path) -> "AssetCatalog":
        r = Path(root)
        files = []
        for path in sorted(p for p in r.iterdir() if p.is_file()):
            files.append(AssetFile(path, path.stat().st_size, path.suffix.lower()))
        return cls(r, tuple(files))

    def extension_counts(self) -> Counter[str]:
        return Counter(item.extension or "<none>" for item in self.files)

    def by_extension(self, ext: str) -> list[AssetFile]:
        ext = ext.lower()
        return [item for item in self.files if item.extension == ext]
