from pathlib import Path

from aladdin_editor.formats.specials import parse_special_table, special_type_info


ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "game_data"


def test_l1_special_table_contains_confirmed_rope_and_coals() -> None:
    table = parse_special_table(GAME / "l1_spe.spe")
    codes = {item.code for item in table.instances}
    assert 0x22 in codes  # rope
    assert 0x46 in codes  # hot coals
    assert any(item.code == 0x22 and item.x_unit == 98 for item in table.instances)


def test_l8_special_table_contains_lava_code() -> None:
    table = parse_special_table(GAME / "l8_spe.spe")
    assert any(item.code == 0x20 for item in table.instances)


def test_special_semantic_catalogue_labels_known_codes() -> None:
    assert special_type_info(0x22).name == "Climbable rope"
    assert special_type_info(0x46).category == "hazard"
    assert special_type_info(0x20).confidence == "high"
