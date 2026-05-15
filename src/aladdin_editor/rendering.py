from __future__ import annotations

from dataclasses import dataclass
from math import floor
from typing import Iterable, Mapping

from .formats.pac import BlockBank, LevelMap, ParallaxImage
from .formats.objects import ObjectTable


VIEWPORT_WIDTH = 320
VIEWPORT_HEIGHT = 160

CELL_TILE_MASK = 0x07FF
CELL_VFLIP = 0x1000
CELL_HFLIP = 0x2000
CELL_FOREGROUND = 0x4000


@dataclass(frozen=True)
class IndexedSpritePreview:
    """Small indexed sprite used for semantic object previews in the editor.

    The sprite pixels keep their original palette indices; index 0 is treated as
    transparent.  Runtime character/object artwork uses AL_RGB rather than the
    per-map M?_RGB background palette, so the overview renderer accepts a
    separate object palette.  The current anchors are intentionally approximate
    and are meant as visual recognition aids until the exact spawn origins are
    traced per object generator.
    """

    source_name: str
    width: int
    height: int
    pixels: bytes
    anchor_x: int
    anchor_y: int


@dataclass(frozen=True)
class LevelLayers:
    """Decoded meaning of the map-cell render flags used by the DOS game.

    The raw `L?_MAP.PAC` map stores:
    - low 11 bits: tile id,
    - bit 0x1000: vertical flip,
    - bit 0x2000: horizontal flip,
    - bit 0x4000: priority / foreground tile pass.

    The EXE loader turns cells without raw 0x4000 into runtime 0x8000 cells.
    The frame compositor draws runtime 0x8000 first, sprites/objects next,
    and runtime 0x4000 last.  At file level that corresponds to:
    - background/base pass: raw 0x4000 clear,
    - foreground/priority pass: raw 0x4000 set.
    """

    base_count: int
    foreground_count: int


def layer_counts(level_map: LevelMap) -> LevelLayers:
    base_count = 0
    foreground_count = 0
    for cell in level_map.cells:
        if (cell & CELL_TILE_MASK) == 0:
            continue
        if cell & CELL_FOREGROUND:
            foreground_count += 1
        else:
            base_count += 1
    return LevelLayers(base_count=base_count, foreground_count=foreground_count)


def tile_mode_word(block_bank: BlockBank, tile_id: int) -> int:
    """Return the signed tile draw-mode word read by the EXE.

    In the packed block bank, the word at byte offset `tile_id * 2` is read
    before the actual 8x8 tile graphics are addressed.  For tile 0 this is the
    graphics-offset word itself, but tile id 0 is treated as empty by the map
    renderer anyway.
    """

    byte_offset = tile_id * 2
    if byte_offset + 2 > block_bank.graphics_offset:
        return 0
    raw = block_bank.decoded.unpacked[byte_offset] | (block_bank.decoded.unpacked[byte_offset + 1] << 8)
    return raw if raw < 0x8000 else raw - 0x10000


def _expanded_tile_indices(block_bank: BlockBank, tile_id: int, *, hflip: bool, vflip: bool) -> tuple[bytes, bool]:
    """Return 8x8 tile pixels and whether zero is transparent.

    The renderer paths in ALADDIN.EXE select three broad cases using the signed
    tile mode word:
    - 0: direct opaque copy,
    - >0: zero-keyed transparent copy,
    - <0: compact/repeated direct-copy special case in the non-flipped path.

    Negative mode words are uncommon.  The non-flipped blitter repeats the left
    four source pixels across the row.  That behavior is emulated here before
    optional flip application; the horizontal-flip branch in the EXE is not yet
    fully classified for negative words, but these tiles are rare and this
    representation matches the observed main non-flipped path.
    """

    raw = block_bank.tile_pixels(tile_id)
    mode = tile_mode_word(block_bank, tile_id)
    transparent_zero = mode > 0

    rows: list[bytes] = []
    for y in range(8):
        row = raw[y * 8:y * 8 + 8]
        if mode < 0 and not hflip:
            row = row[:4] + row[:4]
        if hflip:
            row = row[::-1]
        rows.append(row)
    if vflip:
        rows.reverse()
    return b"".join(rows), transparent_zero


def _safe_palette_color(palette: tuple[tuple[int, int, int], ...], index: int) -> tuple[int, int, int]:
    if 0 <= index < len(palette):
        return palette[index]
    return (255, 0, 255)


def parallax_offsets(
    level_map: LevelMap,
    parallax: ParallaxImage | None,
    camera_x: int,
    camera_y: int,
    *,
    viewport_width: int = VIEWPORT_WIDTH,
    viewport_height: int = VIEWPORT_HEIGHT,
) -> tuple[int, int]:
    """Reproduce the parallax coordinate relation traced around EXE 0x5CBC.

    The runtime uses the camera position multiplied by the difference between
    the parallax dimension and the visible viewport, divided by the equivalent
    scrollable distance of the tile map.  Horizontal result is masked with
    0x1FF because the common parallax backing store is 512 pixels wide.
    """

    if parallax is None:
        return 0, 0
    map_px_width = level_map.width * 8
    map_px_height = level_map.height * 8
    scrollable_map_x = max(1, map_px_width - viewport_width)
    scrollable_map_y = max(1, map_px_height - viewport_height)
    scrollable_par_x = max(0, parallax.width - viewport_width)
    scrollable_par_y = max(0, parallax.height - viewport_height)
    px = (max(0, camera_x) * scrollable_par_x) // scrollable_map_x
    py = (max(0, camera_y) * scrollable_par_y) // scrollable_map_y
    if parallax.width == 512:
        px &= 0x1FF
    px = min(px, max(0, parallax.width - viewport_width))
    py = min(py, max(0, parallax.height - viewport_height))
    return px, py


def max_camera(level_map: LevelMap, *, viewport_width: int = VIEWPORT_WIDTH, viewport_height: int = VIEWPORT_HEIGHT) -> tuple[int, int]:
    return (
        max(0, level_map.width * 8 - viewport_width),
        max(0, level_map.height * 8 - viewport_height),
    )


def render_level_viewport_rgb(
    level_map: LevelMap,
    block_bank: BlockBank,
    palette: tuple[tuple[int, int, int], ...],
    *,
    parallax: ParallaxImage | None = None,
    camera_x: int = 0,
    camera_y: int = 0,
    show_parallax: bool = True,
    show_base_tiles: bool = True,
    show_foreground_tiles: bool = True,
    viewport_width: int = VIEWPORT_WIDTH,
    viewport_height: int = VIEWPORT_HEIGHT,
) -> bytes:
    """Render an editor-side 320x160 gameplay-style level viewport as RGB bytes."""

    max_x, max_y = max_camera(level_map, viewport_width=viewport_width, viewport_height=viewport_height)
    camera_x = max(0, min(int(camera_x), max_x))
    camera_y = max(0, min(int(camera_y), max_y))

    frame = bytearray(viewport_width * viewport_height * 3)

    # 1) Parallax / background bitmap.
    if show_parallax and parallax is not None:
        par_x, par_y = parallax_offsets(
            level_map,
            parallax,
            camera_x,
            camera_y,
            viewport_width=viewport_width,
            viewport_height=viewport_height,
        )
        for y in range(viewport_height):
            src_y = min(parallax.height - 1, par_y + y)
            src_row = src_y * parallax.width
            dst_row = y * viewport_width * 3
            for x in range(viewport_width):
                src_x = min(parallax.width - 1, par_x + x)
                r, g, b = _safe_palette_color(palette, parallax.pixels[src_row + src_x])
                dst = dst_row + x * 3
                frame[dst:dst + 3] = bytes((r, g, b))
    else:
        # Neutral dark fallback when no parallax plane is available.
        for offset in range(0, len(frame), 3):
            frame[offset:offset + 3] = bytes((12, 16, 22))

    def draw_pass(*, foreground: bool) -> None:
        first_cell_x = camera_x // 8
        first_cell_y = camera_y // 8
        last_cell_x = min(level_map.width - 1, (camera_x + viewport_width - 1) // 8)
        last_cell_y = min(level_map.height - 1, (camera_y + viewport_height - 1) // 8)
        for map_y in range(first_cell_y, last_cell_y + 1):
            for map_x in range(first_cell_x, last_cell_x + 1):
                cell = level_map.cells[map_y * level_map.width + map_x]
                tile_id = cell & CELL_TILE_MASK
                if tile_id == 0:
                    continue
                cell_foreground = bool(cell & CELL_FOREGROUND)
                if cell_foreground != foreground:
                    continue
                tile, transparent_zero = _expanded_tile_indices(
                    block_bank,
                    tile_id,
                    hflip=bool(cell & CELL_HFLIP),
                    vflip=bool(cell & CELL_VFLIP),
                )
                dst_x0 = map_x * 8 - camera_x
                dst_y0 = map_y * 8 - camera_y
                for ty in range(8):
                    dst_y = dst_y0 + ty
                    if dst_y < 0 or dst_y >= viewport_height:
                        continue
                    tile_row = ty * 8
                    frame_row = dst_y * viewport_width * 3
                    for tx in range(8):
                        dst_x = dst_x0 + tx
                        if dst_x < 0 or dst_x >= viewport_width:
                            continue
                        color_index = tile[tile_row + tx]
                        if transparent_zero and color_index == 0:
                            continue
                        r, g, b = _safe_palette_color(palette, color_index)
                        dst = frame_row + dst_x * 3
                        frame[dst:dst + 3] = bytes((r, g, b))

    # 2) Base map pass, equivalent to runtime cells carrying 0x8000.
    if show_base_tiles:
        draw_pass(foreground=False)
    # Objects/sprites will be inserted here once OBT/SPE runtime semantics are decoded.
    # 3) Priority map pass, equivalent to runtime cells carrying 0x4000.
    if show_foreground_tiles:
        draw_pass(foreground=True)

    return bytes(frame)



def render_level_overview_rgb(
    level_map: LevelMap,
    block_bank: BlockBank,
    palette: tuple[tuple[int, int, int], ...],
    *,
    parallax: ParallaxImage | None = None,
    object_table: ObjectTable | None = None,
    object_sprites: Mapping[int, IndexedSpritePreview] | None = None,
    object_palette: tuple[tuple[int, int, int], ...] | None = None,
    show_parallax: bool = True,
    show_base_tiles: bool = True,
    show_known_object_sprites: bool = True,
    show_foreground_tiles: bool = True,
) -> bytes:
    """Render a whole-level editor overview as RGB bytes.

    The actual game samples the parallax bitmap from a camera-dependent source
    rectangle, so there is no single *physically exact* background image for a
    whole-level canvas.  For the editor, this renderer deliberately uses a
    stable compromise instead: the decoded parallax plane is stretched across
    the entire level extent.  This keeps the Level Preview feeling like a normal
    draggable map viewer while still preserving the level's own parallax artwork
    as a meaningful background reference.
    """

    map_width = level_map.width * 8
    map_height = level_map.height * 8
    frame = bytearray(map_width * map_height * 3)

    # 1) Editor-side parallax background fill.
    #    Use nearest-neighbour scaling so palette pixels stay crisp.  The game
    #    does not render this exact whole-level image; it is intentionally a GUI
    #    compromise for a canvas overview.
    if show_parallax and parallax is not None and parallax.width > 0 and parallax.height > 0:
        for dst_y in range(map_height):
            src_y = min(parallax.height - 1, (dst_y * parallax.height) // max(1, map_height))
            src_row = src_y * parallax.width
            dst_row = dst_y * map_width * 3
            for dst_x in range(map_width):
                src_x = min(parallax.width - 1, (dst_x * parallax.width) // max(1, map_width))
                r, g, b = _safe_palette_color(palette, parallax.pixels[src_row + src_x])
                dst = dst_row + dst_x * 3
                frame[dst:dst + 3] = bytes((r, g, b))
    else:
        fallback = bytes((12, 16, 22))
        for offset in range(0, len(frame), 3):
            frame[offset:offset + 3] = fallback

    def draw_pass(*, foreground: bool) -> None:
        for map_y in range(level_map.height):
            for map_x in range(level_map.width):
                cell = level_map.cells[map_y * level_map.width + map_x]
                tile_id = cell & CELL_TILE_MASK
                if tile_id == 0:
                    continue
                if bool(cell & CELL_FOREGROUND) != foreground:
                    continue
                tile, transparent_zero = _expanded_tile_indices(
                    block_bank,
                    tile_id,
                    hflip=bool(cell & CELL_HFLIP),
                    vflip=bool(cell & CELL_VFLIP),
                )
                dst_x0 = map_x * 8
                dst_y0 = map_y * 8
                for ty in range(8):
                    tile_row = ty * 8
                    frame_row = (dst_y0 + ty) * map_width * 3
                    for tx in range(8):
                        color_index = tile[tile_row + tx]
                        if transparent_zero and color_index == 0:
                            continue
                        r, g, b = _safe_palette_color(palette, color_index)
                        dst = frame_row + (dst_x0 + tx) * 3
                        frame[dst:dst + 3] = bytes((r, g, b))

    def draw_known_object_sprites() -> None:
        if object_table is None or not object_sprites:
            return
        sprite_palette = object_palette if object_palette else palette
        for item in object_table.instances:
            sprite = object_sprites.get(item.type_code)
            if sprite is None:
                continue
            dst_x0 = item.x_px - sprite.anchor_x
            dst_y0 = item.y_px - sprite.anchor_y
            for sy in range(sprite.height):
                dst_y = dst_y0 + sy
                if dst_y < 0 or dst_y >= map_height:
                    continue
                sprite_row = sy * sprite.width
                frame_row = dst_y * map_width * 3
                for sx in range(sprite.width):
                    dst_x = dst_x0 + sx
                    if dst_x < 0 or dst_x >= map_width:
                        continue
                    color_index = sprite.pixels[sprite_row + sx]
                    if color_index == 0:
                        continue
                    r, g, b = _safe_palette_color(sprite_palette, color_index)
                    dst = frame_row + dst_x * 3
                    frame[dst:dst + 3] = bytes((r, g, b))

    # 2) Base map pass.
    if show_base_tiles:
        draw_pass(foreground=False)
    # 3) Recognized object sprite previews, in the same broad layer gap where
    #    runtime objects sit.  Markers/labels remain a separate UI overlay.
    if show_known_object_sprites:
        draw_known_object_sprites()
    # 4) Priority / foreground map pass.
    if show_foreground_tiles:
        draw_pass(foreground=True)

    return bytes(frame)

def ppm_bytes(width: int, height: int, rgb: bytes) -> bytes:
    expected = width * height * 3
    if len(rgb) != expected:
        raise ValueError(f"RGB byte length {len(rgb)} does not match {width}x{height} ({expected})")
    return f"P6\n{width} {height}\n255\n".encode("ascii") + rgb
