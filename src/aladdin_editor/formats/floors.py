from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .tables import parse_terminated_word_table


@dataclass(frozen=True)
class ContourProfile:
    """One 16-sample floor contour from M?_CON.FLR.

    Values are stored exactly as the game stores them:
    - 0 means there is no floor surface at that X sample,
    - 1..16 represent a Y offset of 0..15 pixels inside the 16x16 cell.

    The collision code near ALADDIN.EXE 0xC96E samples the profile, decrements
    non-zero samples by one, and adds the result to the 16px-aligned floor cell.
    """

    index: int
    samples: tuple[int, ...]

    @property
    def has_surface(self) -> bool:
        return any(value != 0 for value in self.samples)

    @property
    def nonzero_count(self) -> int:
        return sum(1 for value in self.samples if value != 0)

    def y_offsets(self) -> tuple[int | None, ...]:
        return tuple(None if value == 0 else value - 1 for value in self.samples)


@dataclass(frozen=True)
class ContourBank:
    path: Path
    profiles: tuple[ContourProfile, ...]

    @property
    def profile_count(self) -> int:
        return len(self.profiles)

    def profile(self, index: int) -> ContourProfile | None:
        if 0 <= index < len(self.profiles):
            return self.profiles[index]
        return None


@dataclass(frozen=True)
class FloorInstance:
    """One FLR/ALT floor placement record.

    File-level raw format:
        x_unit, packed_floor, packed_floor, ..., 0xFFFF

    packed_floor:
        low byte  = y_unit
        high byte = contour profile index

    The loader at ALADDIN.EXE 0xB30F adds 0x0100 before creating the runtime
    lookup.  The query path at 0xCA05 returns that high byte, and the sampler at
    0xC96E decrements it again before indexing M?_CON.FLR.  Therefore the file
    high byte is the true zero-based contour profile index.
    """

    x_unit: int
    y_unit: int
    profile_index: int
    raw_value: int
    entry_index: int
    value_index: int
    source_kind: str

    @property
    def x_px(self) -> int:
        return self.x_unit * 16

    @property
    def y_px(self) -> int:
        return self.y_unit * 16

    @property
    def label(self) -> str:
        prefix = "A" if self.source_kind.upper() == "ALT" else "F"
        return f"{prefix}{self.profile_index:02X}"

    def contour_points(self, bank: ContourBank) -> tuple[tuple[int, int], ...]:
        profile = bank.profile(self.profile_index)
        if profile is None:
            return ()
        points: list[tuple[int, int]] = []
        for local_x, sample in enumerate(profile.samples):
            if sample == 0:
                continue
            points.append((self.x_px + local_x, self.y_px + sample - 1))
        return tuple(points)

    def contour_runs(self, bank: ContourBank) -> tuple[tuple[tuple[int, int], ...], ...]:
        profile = bank.profile(self.profile_index)
        if profile is None:
            return ()
        runs: list[list[tuple[int, int]]] = []
        active: list[tuple[int, int]] = []
        for local_x, sample in enumerate(profile.samples):
            if sample == 0:
                if active:
                    runs.append(active)
                    active = []
                continue
            active.append((self.x_px + local_x, self.y_px + sample - 1))
        if active:
            runs.append(active)
        return tuple(tuple(run) for run in runs)


@dataclass(frozen=True)
class FloorTable:
    path: Path
    instances: tuple[FloorInstance, ...]
    grouped_entry_count: int
    source_kind: str

    @property
    def profile_indices(self) -> tuple[int, ...]:
        return tuple(sorted({item.profile_index for item in self.instances}))

    @property
    def max_x_unit(self) -> int:
        return max((item.x_unit for item in self.instances), default=0)

    @property
    def max_y_unit(self) -> int:
        return max((item.y_unit for item in self.instances), default=0)


def parse_contour_bank(path: str | Path) -> ContourBank:
    p = Path(path)
    raw = p.read_bytes()
    if len(raw) % 16:
        raise ValueError(f"{p.name}: expected 16-byte contour profiles, got {len(raw)} bytes")
    profiles = []
    for index, start in enumerate(range(0, len(raw), 16)):
        samples = tuple(raw[start:start + 16])
        profiles.append(ContourProfile(index=index, samples=samples))
    return ContourBank(path=p, profiles=tuple(profiles))


def parse_floor_table(path: str | Path, *, source_kind: str | None = None) -> FloorTable:
    p = Path(path)
    table = parse_terminated_word_table(p)
    if source_kind is None:
        name = p.name.lower()
        source_kind = "ALT" if "_alt." in name else "FLR"
    instances: list[FloorInstance] = []
    for entry_index, entry in enumerate(table.entries):
        for value_index, raw_value in enumerate(entry.values):
            if raw_value == 0xFFFF:
                continue
            instances.append(
                FloorInstance(
                    x_unit=entry.key,
                    y_unit=raw_value & 0x00FF,
                    profile_index=(raw_value >> 8) & 0x00FF,
                    raw_value=raw_value,
                    entry_index=entry_index,
                    value_index=value_index,
                    source_kind=source_kind,
                )
            )
    return FloorTable(path=p, instances=tuple(instances), grouped_entry_count=len(table.entries), source_kind=source_kind)
