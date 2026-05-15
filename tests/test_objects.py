from pathlib import Path

from aladdin_editor.formats.objects import (
    extract_object_dispatch_pointers,
    object_dispatch_aliases,
    parse_object_table,
)
from aladdin_editor.formats.mz import parse_mz


ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "game_data"


def test_l1_obt_decodes_packed_object_coordinates() -> None:
    table = parse_object_table(GAME / "l1_obt.obt")
    assert table.instances
    first = table.instances[0]
    assert first.x_unit == 0x0007
    assert first.raw_value == 0x0428
    assert first.y_unit == 0x28
    assert first.type_code == 0x04
    assert first.x_px == 0x0007 * 16 + 7
    assert first.y_px == 0x28 * 16 + 14
    assert first.dispatch_offset == 0x08


def test_l5_obt_preserves_multiple_objects_in_one_x_group() -> None:
    table = parse_object_table(GAME / "l5_obt.obt")
    group = [item for item in table.instances if item.x_unit == 0x0003]
    assert [item.raw_value for item in group[:5]] == [0x6010, 0x5317, 0x2319, 0x601E, 0x6042]


def test_known_object_type_labels_are_exposed_conservatively() -> None:
    table = parse_object_table(GAME / "l1_obt.obt")
    apple = next(item for item in table.instances if item.type_code == 0x60)
    assert apple.type_info is not None
    assert apple.type_info.name == "Apple pickup"
    assert apple.type_info.preview_sprite == "nw_icons.xun"
    assert apple.display_label.startswith("60 Apple")

    gem = next(item for item in table.instances if item.type_code == 0x53)
    assert gem.type_info is not None
    assert gem.type_info.name == "Gem / jewel pickup candidate"
    assert gem.type_info.preview_sprite == "jewel.xun"

    start = next(item for item in table.instances if item.type_code == 0x04)
    assert start.type_info is not None
    assert start.type_info.name == "Player start"


def test_user_confirmed_object_semantics_and_sprite_assets_are_exposed() -> None:
    table = parse_object_table(GAME / "l1_obt.obt")

    fat_enemy = next(item for item in table.instances if item.type_code == 0x12)
    assert fat_enemy.type_info is not None
    assert fat_enemy.type_info.name == "Fat enemy"
    assert fat_enemy.type_info.preview_sprite == "bigfat.xis"

    juggler = next(item for item in table.instances if item.type_code == 0x14)
    assert juggler.type_info is not None
    assert juggler.type_info.name == "Knife juggler enemy"
    assert juggler.type_info.sprite_assets == ("jugga.xis", "juggb.xis")

    thrower = next(item for item in table.instances if item.type_code == 0x5C)
    assert thrower.type_info is not None
    assert thrower.type_info.name == "Window hand throwing pots"
    assert thrower.type_info.preview_sprite == "throw.xun"

    camel = next(item for item in table.instances if item.type_code == 0x74)
    assert camel.type_info is not None
    assert camel.type_info.name == "Spitting camel"
    assert camel.type_info.sprite_assets == ("camel.xis", "spit.xun")
    assert camel.type_info.preview_sprite == "camel.xis"

    unknown_ab = next(item for item in table.instances if item.type_code == 0xAB)
    assert unknown_ab.type_info is None


def test_object_dispatch_table_extracts_confirmed_generator_offsets() -> None:
    pointers = extract_object_dispatch_pointers(parse_mz(GAME / "aladdin.exe").load_image)
    assert len(pointers) == 256
    assert pointers[0x12] == 0x82A3
    assert pointers[0x14] == 0x17EE
    assert pointers[0x5C] == 0x1136
    assert pointers[0x74] == 0x2A1E


def test_object_dispatch_aliases_expose_shared_generator_families() -> None:
    pointers = extract_object_dispatch_pointers(parse_mz(GAME / "aladdin.exe").load_image)
    aliases = object_dispatch_aliases(pointers)
    assert aliases[pointers[0x74]] == (0x74, 0x9A, 0xD4)
    assert aliases[pointers[0xAB]] == (0x7C, 0xAB, 0xDC)
    assert aliases[pointers[0x53]] == (0x49, 0x4E, 0x53, 0x58)
