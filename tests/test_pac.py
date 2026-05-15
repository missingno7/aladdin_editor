from pathlib import Path

from aladdin_editor.formats.pac import decode_pac_stream, level_block_bank_stem, parse_block_bank_pac, parse_level_map_pac, parse_parallax_pac


def test_decode_pac_literals_and_backrefs() -> None:
    decoded = decode_pac_stream(bytes([0x03, 1, 2, 3, 4, 0xFE, 3, 0x80, 0]))
    assert decoded.unpacked == bytes([1, 2, 3, 4, 3, 4, 3])
    assert decoded.terminated


def test_all_level_maps_decode_to_word_grids() -> None:
    for path in Path("game_data").glob("l*_map.pac"):
        level_map = parse_level_map_pac(path)
        assert level_map.decoded.unpacked_size == level_map.expected_size
        assert level_map.decoded.consumed == level_map.decoded.packed_size
        assert level_map.decoded.terminated
        assert len(level_map.cells) == level_map.cell_count


def test_l2_map_known_dimensions_and_cells() -> None:
    level_map = parse_level_map_pac(Path("game_data") / "l2_map.pac")
    assert (level_map.width, level_map.height) == (42, 36)
    assert level_map.cells[:12] == (0, 0, 0, 0, 0, 0, 0x70, 0x70, 0x70, 0x70, 0x70, 0x70)


def test_block_bank_graphics_payload_matches_8x8_tiles() -> None:
    block_bank = parse_block_bank_pac(Path("game_data") / "m1_blk.pac")
    assert block_bank.graphics_offset == 0x079C
    assert block_bank.tile_count == 1006
    assert len(block_bank.tile_pixels(1005)) == 64


def test_level_maps_fit_their_exe_block_bank_mapping() -> None:
    for path in Path("game_data").glob("l*_map.pac"):
        block_stem = level_block_bank_stem(path)
        assert block_stem is not None
        level_map = parse_level_map_pac(path)
        block_bank = parse_block_bank_pac(Path("game_data") / f"{block_stem}_blk.pac")
        assert max(cell & 0x07FF for cell in level_map.cells) < block_bank.tile_count


def test_parallax_assets_decode_to_indexed_bitmaps() -> None:
    expected = {
        "p1_par.pac": (512, 256),
        "p2_par.pac": (512, 256),
        "p4_par.pac": (512, 256),
        "p6_par.pac": (512, 256),
        "p7_par.pac": (512, 256),
        "p8_par.pac": (512, 256),
        "p9_par.pac": (320, 256),
        "pa_par.pac": (512, 256),
        "pb_par.pac": (512, 256),
        "pc_par.pac": (512, 256),
    }
    for name, dims in expected.items():
        image = parse_parallax_pac(Path("game_data") / name)
        assert (image.width, image.height) == dims
        assert image.decoded.unpacked_size == image.expected_size
        assert len(image.pixels) == image.expected_size
