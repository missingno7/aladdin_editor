from pathlib import Path

from aladdin_editor.formats.pac import parse_block_bank_pac, parse_level_map_pac, parse_parallax_pac
from aladdin_editor.formats.objects import parse_object_table
from aladdin_editor.formats.sprite import parse_sprite
from aladdin_editor.formats.rgb import parse_rgb_palette
from aladdin_editor.rendering import (
    IndexedSpritePreview,
    VIEWPORT_HEIGHT,
    VIEWPORT_WIDTH,
    layer_counts,
    max_camera,
    parallax_offsets,
    render_level_overview_rgb,
    render_level_viewport_rgb,
)


ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "game_data"


def test_level_layers_are_split_from_raw_priority_bit() -> None:
    level = parse_level_map_pac(GAME / "l1_map.pac")
    counts = layer_counts(level)
    assert counts.base_count > 0
    assert counts.foreground_count > 0
    assert counts.base_count + counts.foreground_count <= level.cell_count


def test_parallax_offsets_stay_inside_source_bitmap() -> None:
    level = parse_level_map_pac(GAME / "l1_map.pac")
    parallax = parse_parallax_pac(GAME / "p1_par.pac")
    max_x, max_y = max_camera(level)
    px, py = parallax_offsets(level, parallax, max_x, max_y)
    assert 0 <= px <= parallax.width - VIEWPORT_WIDTH
    assert 0 <= py <= parallax.height - VIEWPORT_HEIGHT


def test_viewport_renderer_produces_320x160_rgb() -> None:
    level = parse_level_map_pac(GAME / "l1_map.pac")
    bank = parse_block_bank_pac(GAME / "m1_blk.pac")
    parallax = parse_parallax_pac(GAME / "p1_par.pac")
    palette = parse_rgb_palette(GAME / "m1_rgb.rgb").rgb888()
    rgb = render_level_viewport_rgb(level, bank, palette, parallax=parallax)
    assert len(rgb) == VIEWPORT_WIDTH * VIEWPORT_HEIGHT * 3


def test_overview_renderer_accepts_known_object_sprite_previews() -> None:
    level = parse_level_map_pac(GAME / "l1_map.pac")
    bank = parse_block_bank_pac(GAME / "m1_blk.pac")
    parallax = parse_parallax_pac(GAME / "p1_par.pac")
    palette = parse_rgb_palette(GAME / "m1_rgb.rgb").rgb888()
    object_palette = parse_rgb_palette(GAME / "al_rgb.rgb").rgb888()
    objects = parse_object_table(GAME / "l1_obt.obt")
    sheet = parse_sprite(GAME / "camel.xis")
    frame = sheet.frames[0]
    sprite = IndexedSpritePreview(
        source_name="camel.xis",
        width=frame.width,
        height=frame.height,
        pixels=sheet.decode_xis_frame_indices(0),
        anchor_x=frame.width // 2,
        anchor_y=frame.height - 1,
    )
    rgb = render_level_overview_rgb(
        level,
        bank,
        palette,
        parallax=parallax,
        object_table=objects,
        object_sprites={0x74: sprite},
        object_palette=object_palette,
        show_known_object_sprites=True,
    )
    assert len(rgb) == level.width * 8 * level.height * 8 * 3
