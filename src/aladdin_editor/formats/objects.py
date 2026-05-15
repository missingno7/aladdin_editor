from __future__ import annotations

from dataclasses import dataclass
import struct
from pathlib import Path

from .tables import parse_terminated_word_table


@dataclass(frozen=True)
class ObjectTypeInfo:
    """Best-known semantic label for one OBT runtime object type.

    The high byte stored in ``L?_OBT.OBT`` is the runtime object-generator
    dispatch index.  In many obvious cases it also agrees with the surviving
    source-era object-table bitmap, but runtime footage is treated as the
    stronger ground truth whenever the two are not yet reconciled.  The labels
    below are intentionally conservative and keep the raw hexadecimal type code
    visible in the editor.
    """

    name: str
    confidence: str
    note: str
    sprite_assets: tuple[str, ...] = ()
    preview_sprite: str | None = None


OBJECT_TYPE_INFO: dict[int, ObjectTypeInfo] = {
    # Strongly placement-derived: one near the playable start in essentially
    # every ordinary side-scrolling level.
    0x04: ObjectTypeInfo("Player start", "high", "One start marker per ordinary level; placement matches the entry point."),
    0x12: ObjectTypeInfo(
        "Fat enemy",
        "high",
        "Confirmed from gameplay marker correlation; BIGFAT.XIS is the matching enemy sprite family.",
        sprite_assets=("bigfat.xis",),
        preview_sprite="bigfat.xis",
    ),
    0x14: ObjectTypeInfo(
        "Knife juggler enemy",
        "high",
        "Confirmed from gameplay marker correlation; sprite family is JUGGA/JUGGB.",
        sprite_assets=("jugga.xis", "juggb.xis"),
        preview_sprite="jugga.xis",
    ),
    # Explicit text/iconography in the source object table bitmap.
    0x40: ObjectTypeInfo("Checkpoint", "high", "The object-table tile itself is labelled CP."),
    0x50: ObjectTypeInfo("Genie heart", "high", "Blue heart icon; matches the health-restoring pickup used by Aladdin."),
    0x53: ObjectTypeInfo(
        "Gem / jewel pickup candidate",
        "medium",
        "Sparse collectible placement and JEWEL.XUN's animated gem frames are a strong working match; generator routine still needs final confirmation.",
        sprite_assets=("jewel.xun",),
        preview_sprite="jewel.xun",
    ),
    0x55: ObjectTypeInfo("1-up", "high", "The object-table tile itself is labelled 1UP."),
    0x5C: ObjectTypeInfo(
        "Window hand throwing pots",
        "high",
        "Confirmed from gameplay marker correlation; THROW.XUN contains the hand/pot animation frames.",
        sprite_assets=("throw.xun",),
        preview_sprite="throw.xun",
    ),
    0x60: ObjectTypeInfo(
        "Apple pickup",
        "high",
        "Red apple object marker and very dense placement match apple ammunition pickups; NW_ICONS.XUN is the compact apple-like runtime preview candidate.",
        sprite_assets=("nw_icons.xun",),
        preview_sprite="nw_icons.xun",
    ),
    0x61: ObjectTypeInfo("Apple cluster / multi-pickup candidate", "medium", "Five red dots beside the apple row in the object table; DOS routine still needs naming."),
    0x6B: ObjectTypeInfo("Lamp-shaped special pickup / objective candidate", "medium", "Golden lamp-like icon; appears once in the lamp-oriented cave level."),
    0x74: ObjectTypeInfo(
        "Spitting camel",
        "high",
        "Confirmed from gameplay marker correlation; CAMEL.XIS is the matching body animation and SPIT.XUN contains the projectile family.",
        sprite_assets=("camel.xis", "spit.xun"),
        preview_sprite="camel.xis",
    ),
    # 0xAB had previously been tentatively labelled as the camel, but gameplay
    # correlation corrected that: the spitting camel is 0x74.  Leave 0xAB
    # intentionally unnamed until its runtime role is established.
}


OBJECT_DISPATCH_TABLE_OFFSET = 0x4E66
OBJECT_DISPATCH_TABLE_COUNT = 256


def extract_object_dispatch_pointers(load_image: bytes) -> tuple[int, ...]:
    """Extract the 256-entry OBT generator pointer table from ALADDIN.EXE.

    The runtime object scanner indexes this table at ``0x4E66 + type * 2``.
    The returned values are the raw 16-bit near code offsets found in the EXE
    load image; they are useful for correlating different raw type codes with
    generator routines during reverse engineering.
    """

    end = OBJECT_DISPATCH_TABLE_OFFSET + OBJECT_DISPATCH_TABLE_COUNT * 2
    if len(load_image) < end:
        raise ValueError(
            f"load image is too small for object dispatch table: {len(load_image)} < {end}"
        )
    return struct.unpack_from(f"<{OBJECT_DISPATCH_TABLE_COUNT}H", load_image, OBJECT_DISPATCH_TABLE_OFFSET)


def object_type_info(type_code: int) -> ObjectTypeInfo | None:
    return OBJECT_TYPE_INFO.get(type_code & 0xFF)


def object_dispatch_aliases(pointers: tuple[int, ...]) -> dict[int, tuple[int, ...]]:
    """Group raw type codes that share the same generator pointer.

    Several tUME/object-table codes intentionally dispatch into the same near
    routine.  Surfacing those aliases is useful during reverse engineering:
    they often represent parameterized variants of one gameplay family rather
    than unrelated objects.
    """

    grouped: dict[int, list[int]] = {}
    for type_code, pointer in enumerate(pointers):
        grouped.setdefault(pointer, []).append(type_code)
    return {pointer: tuple(codes) for pointer, codes in grouped.items()}


@dataclass(frozen=True)
class ObjectInstance:
    """One object spawn/event marker decoded from an L?_OBT.OBT entry.

    The object table is grouped by a 16-pixel X coordinate.  Each raw value word
    packs a 16-pixel Y coordinate in the low byte and an object dispatch/type
    byte in the high byte.  This matches the EXE loader at 0xB38E and the
    runtime scanner at 0xB3E4:

        x_px = group_key * 16 + 7
        y_px = low_byte(value) * 16 + 14
        dispatch_table_byte_offset = high_byte(value) * 2

    The high byte is the stable raw object/tUME tile code.  Human-readable names
    are exposed only when they are presently supported by good evidence.
    """

    x_unit: int
    y_unit: int
    type_code: int
    raw_value: int
    entry_index: int
    value_index: int

    @property
    def x_px(self) -> int:
        return self.x_unit * 16 + 7

    @property
    def y_px(self) -> int:
        return self.y_unit * 16 + 14

    @property
    def dispatch_offset(self) -> int:
        return self.type_code * 2

    @property
    def type_info(self) -> ObjectTypeInfo | None:
        return object_type_info(self.type_code)

    @property
    def label(self) -> str:
        return f"T{self.type_code:02X}"

    @property
    def display_label(self) -> str:
        info = self.type_info
        if info is None:
            return self.label
        return f"{self.type_code:02X} {info.name}"


@dataclass(frozen=True)
class ObjectTable:
    path: Path
    instances: tuple[ObjectInstance, ...]
    grouped_entry_count: int

    @property
    def type_codes(self) -> tuple[int, ...]:
        return tuple(sorted({item.type_code for item in self.instances}))

    @property
    def max_x_unit(self) -> int:
        return max((item.x_unit for item in self.instances), default=0)

    @property
    def max_y_unit(self) -> int:
        return max((item.y_unit for item in self.instances), default=0)


def parse_object_table(path: str | Path) -> ObjectTable:
    p = Path(path)
    table = parse_terminated_word_table(p)
    instances: list[ObjectInstance] = []
    for entry_index, entry in enumerate(table.entries):
        for value_index, raw_value in enumerate(entry.values):
            if raw_value == 0xFFFF:
                continue
            instances.append(
                ObjectInstance(
                    x_unit=entry.key,
                    y_unit=raw_value & 0x00FF,
                    type_code=(raw_value >> 8) & 0x00FF,
                    raw_value=raw_value,
                    entry_index=entry_index,
                    value_index=value_index,
                )
            )
    return ObjectTable(p, tuple(instances), len(table.entries))
