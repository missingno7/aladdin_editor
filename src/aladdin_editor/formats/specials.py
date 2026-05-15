from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .tables import parse_terminated_word_table


@dataclass(frozen=True)
class SpecialTypeInfo:
    """Best-known semantic label for one high-byte code in L?_SPE.SPE.

    L?_SPE.SPE is not keyed by tile id.  It is a sparse world-space table:

        x_unit, packed_special, packed_special, ..., 0xFFFF

    where packed_special packs y_unit in the low byte and a semantic code in the
    high byte.  The player movement code around 0x6FCF uses x/16 and y/16 to
    look these entries up.  Most codes remain unnamed, so the catalogue below is
    deliberately conservative.
    """

    name: str
    confidence: str
    note: str
    category: str


SPECIAL_TYPE_INFO: dict[int, SpecialTypeInfo] = {
    0x20: SpecialTypeInfo(
        "Lava / fire surface",
        "high",
        "The markers align with the long molten hazard in Level 8.",
        "hazard",
    ),
    0x22: SpecialTypeInfo(
        "Climbable rope",
        "high",
        "Markers trace vertical ropes in Level 1; the movement state machine branches explicitly on SPE code 0x22.",
        "climb",
    ),
    0x25: SpecialTypeInfo(
        "Ledge-grab / hang edge candidate",
        "medium",
        "Markers sit around grab-like cliff/ledge edges; code 0x25 enters a dedicated player state and snaps Y to a 16px boundary.",
        "ledge",
    ),
    0x2B: SpecialTypeInfo(
        "Vertical climb/pole trigger candidate",
        "medium",
        "Markers trace tall vertical poles/shafts; code 0x2B enters a dedicated movement state. Final gameplay naming still needs validation.",
        "climb",
    ),
    0x46: SpecialTypeInfo(
        "Hot coals",
        "high",
        "Markers cover the black/orange coal patches in Level 1.",
        "hazard",
    ),
    0x88: SpecialTypeInfo(
        "Canopy / tree interaction candidate",
        "low",
        "Dense markers sit on palm foliage in Level 3 and code 0x88 has a dedicated movement branch, but the exact gameplay role is not yet proven.",
        "unknown",
    ),
}


def special_type_info(code: int) -> SpecialTypeInfo | None:
    return SPECIAL_TYPE_INFO.get(code & 0xFF)


@dataclass(frozen=True)
class SpecialInstance:
    """One spatial special marker decoded from L?_SPE.SPE."""

    x_unit: int
    y_unit: int
    code: int
    raw_value: int
    entry_index: int
    value_index: int

    @property
    def x_px(self) -> int:
        # SPE lookups are keyed by world_position // 16.  The editor marker is
        # centred in that 16x16 semantic cell.
        return self.x_unit * 16 + 8

    @property
    def y_px(self) -> int:
        return self.y_unit * 16 + 8

    @property
    def type_info(self) -> SpecialTypeInfo | None:
        return special_type_info(self.code)

    @property
    def label(self) -> str:
        return f"S{self.code:02X}"

    @property
    def display_label(self) -> str:
        info = self.type_info
        if info is None:
            return self.label
        return f"{self.code:02X} {info.name}"


@dataclass(frozen=True)
class SpecialTable:
    path: Path
    instances: tuple[SpecialInstance, ...]
    grouped_entry_count: int

    @property
    def codes(self) -> tuple[int, ...]:
        return tuple(sorted({item.code for item in self.instances}))

    @property
    def known_instances(self) -> tuple[SpecialInstance, ...]:
        return tuple(item for item in self.instances if item.type_info is not None)

    @property
    def max_x_unit(self) -> int:
        return max((item.x_unit for item in self.instances), default=0)

    @property
    def max_y_unit(self) -> int:
        return max((item.y_unit for item in self.instances), default=0)


def parse_special_table(path: str | Path) -> SpecialTable:
    p = Path(path)
    table = parse_terminated_word_table(p)
    instances: list[SpecialInstance] = []
    for entry_index, entry in enumerate(table.entries):
        for value_index, raw_value in enumerate(entry.values):
            if raw_value == 0xFFFF:
                continue
            instances.append(
                SpecialInstance(
                    x_unit=entry.key,
                    y_unit=raw_value & 0x00FF,
                    code=(raw_value >> 8) & 0x00FF,
                    raw_value=raw_value,
                    entry_index=entry_index,
                    value_index=value_index,
                )
            )
    return SpecialTable(p, tuple(instances), len(table.entries))
