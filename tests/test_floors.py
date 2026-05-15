from pathlib import Path

from aladdin_editor.formats.floors import parse_contour_bank, parse_floor_table


ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "game_data"


def test_l1_floor_table_decodes_profile_and_cell_coordinates() -> None:
    table = parse_floor_table(GAME / "l1_flr.flr", source_kind="FLR")
    assert table.instances
    first = table.instances[0]
    assert first.x_unit == 0
    assert first.y_unit == 41
    assert first.profile_index == 0
    assert first.raw_value == 0x0029
    assert first.x_px == 0
    assert first.y_px == 41 * 16


def test_m1_contour_bank_exposes_16_sample_profiles() -> None:
    bank = parse_contour_bank(GAME / "m1_con.flr")
    assert bank.profile_count == 38
    assert bank.profiles[0].samples == (1,) * 16
    assert bank.profiles[0].y_offsets() == (0,) * 16
    assert bank.profiles[0].nonzero_count == 16


def test_floor_contour_points_use_sample_minus_one_y_offset() -> None:
    bank = parse_contour_bank(GAME / "m1_con.flr")
    table = parse_floor_table(GAME / "l1_flr.flr", source_kind="FLR")
    first = table.instances[0]
    points = first.contour_points(bank)
    assert points[:4] == ((0, 656), (1, 656), (2, 656), (3, 656))
    assert len(points) == 16


def test_l1_alt_floor_table_is_distinct_floor_family() -> None:
    table = parse_floor_table(GAME / "l1_alt.flr", source_kind="ALT")
    assert len(table.instances) == 35
    first = table.instances[0]
    assert first.source_kind == "ALT"
    assert first.x_unit == 141
    assert first.y_unit == 38
