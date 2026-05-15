# Aladdin DOS Editor / Graphics Viewer — bootstrap

This is the first working project skeleton for a **GUI level editor and graphics viewer** for the DOS version of *Disney's Aladdin*.

## Current state

The project currently provides:

- A runnable **Tkinter GUI** with:
  - **Level preview** main tab that composites parallax + base tile pass + confirmed object sprite previews + priority/foreground tile pass, with raw object markers as a separate overlay on a whole-level draggable canvas,
  - direct mouse-drag panning inside the level, mouse-wheel scrolling, configurable `1×`–`5×` zoom, and independent pass toggles,
  - click-to-inspect object markers: raw packed word, position, OBT indices, generator pointer, and known sprite assets,
  - optional `Floor contours` and `ALT floor contours` overlays reconstructed from `L?_FLR.FLR` / `L?_ALT.FLR` + `M?_CON.FLR`, with click-to-inspect raw contour records,
  - an editor-side compromise for parallax: the decoded level background is stretched across the whole map so the preview behaves like a normal map viewer rather than a tiny camera window,
  - game-data file browser,
  - `.RGB` palette preview,
  - `.JAM` full-screen image preview,
  - `XUN` sprite-frame preview and `XIS` sprite-frame directory inspection,
  - parser/preview for `L?_*` `*.FLR`, `*.OBT`, `*.SPE` terminated-word tables,
  - `ALADDIN.EXE` MZ header inspection,
  - extraction of embedded development-path asset strings from the EXE.
- Reverse-engineering helpers:
  - DOS MZ header/load-image parsing,
  - `ALADDIN.EXE` load-image extraction,
  - text research notes,
  - entrypoint disassembly dump generated from the supplied EXE.

## How to run

From this project folder:

```bash
python3 . --game-data game_data
```

Or, after installing in editable mode:

```bash
python3 -m pip install -e .
aladdin-editor --game-data game_data
```

The GUI uses only the Python standard library.

## Data files already identified

The installed DOS data strongly suggests this split:

- `L?_MAP.PAC` — PAC-compressed level map data; decodes to `u16 width`, `u16 height`, then `u16 cells[width * height]`.
- `L?_FLR.FLR` — floor/collision-ish metadata table.
- `L?_ALT.FLR` — alternate floor metadata.
- `L?_OBT.OBT` — object placement table grouped by 16px X columns; each value packs Y unit + raw object type code.
- `L?_SPE.SPE` — special-tile/event metadata table.
- `M?_BLK.PAC` — PAC-compressed 8x8 VGA tile banks plus tile metadata.
- `M?_CON.FLR` — 16-byte collision contour profiles used by floor/contact routines. Samples are `0 = no surface`, `1..16 = Y offset 0..15`.
- `M?_RGB.RGB` — VGA palette data.
- `P?_PAR.PAC` — PAC-compressed 8-bit indexed parallax/background bitmaps; decoded assets are 512×256 except `P9_PAR.PAC`, which is 320×256.
- `*.XIS`, `*.XUN` — sprite/animation assets with working frame previews.
- `*.JAM` — full-screen graphics; already known externally as a DOS Aladdin format.
- `*.AMF` — music modules.

## Confirmed binary observations

### `ALADDIN.EXE`

- DOS `MZ` executable.
- Supplied EXE size: `156024` bytes.
- Header size: `2048` bytes.
- Load image size: `153976` bytes.
- Entrypoint: `CS:IP = 0000:0000`.
- Relocation entries: `394`.
- The entrypoint begins with real-mode DOS setup, memory checks, and stack/program-segment setup.

### Embedded asset strings

The EXE contains original/debug-ish development-path strings such as:

- `\\tom\\m1_blk.pac`
- `\\tom\\m1_rgb.rgb`
- `\\tom\\m1_con.flr`
- `\\tom\\p1_par.pac`
- `\\tom\\l1_map.pac`
- `\\tom\\l1_obt.obt`
- `\\tom\\l1_spe.spe`
- `\\tom\\l1_flr.flr`
- `\\tom\\l1_alt.flr`

This is useful because the surrounding EXE data appears to contain a compact asset manifest / template table.

### `OBT`, `SPE`, `FLR`, `ALT`, and `CON`

The level-side files share some syntax, but not the same semantics:

- `L?_OBT.OBT` is now decoded as a spatial object-placement table:
  ```text
  x_unit, packed_object_1, packed_object_2, ..., 0xFFFF
  ```
  where `packed_object.low_byte = y_unit` and `packed_object.high_byte = raw object type code`. Runtime coordinates are `x_unit*16+7`, `y_unit*16+14`.
- `L?_SPE.SPE` remains a key-indexed variable-length lookup table used for special tile/event metadata.
- `L?_FLR.FLR` and `L?_ALT.FLR` are key-indexed collision/floor lookup families. Each packed file word stores `low byte = y cell`, `high byte = zero-based contour profile index`; the loader transforms each non-terminator value by `+0x0100`, making the runtime high byte one-based.
- `M?_CON.FLR` is a separate raw byte-table family. The collision code indexes it as `contour_index*16 + (x_px & 0x0F)`. A nonzero profile sample is decremented before being added to the 16px-aligned floor cell, so raw sample `1` means surface offset `0`, raw sample `16` means offset `15`, and raw `0` means no floor sample.

## Recommended next reverse-engineering path

1. Trace the `ALADDIN.EXE` file-loading code around the embedded asset-template table.
2. Decode the `M?_BLK.PAC` metadata words that precede the 8x8 tile graphics.
3. Continue classifying raw OBT object type bytes by tracing their dispatch functions and matching them to sprite/object behavior. The editor now also confirms `T14` knife juggler, `T5C` window hand throwing pots, and `TAB` spitting camel, and draws first-frame sprite previews for those three types.
4. Continue correlating `SPE`, `FLR`, `ALT`, and `CON` lookup values with in-game collision/special behavior. Floor/ALT contour overlays are now present; the next missing piece is naming when the runtime switches between the primary and alternate floor families.
5. Decode the `M?_BLK.PAC` metadata words that precede the 8x8 tile graphics more completely.
6. Grow the sprite viewer into an object atlas for editor placement.

## Newly traced render flags

The level-map cell bits used by the DOS renderer are now identified far enough for a useful preview:

- `0x1000` — vertical tile flip,
- `0x2000` — horizontal tile flip,
- `0x4000` — priority / foreground tile pass, drawn after object/sprite work.

Cells without raw `0x4000` are the base map pass, drawn before object/sprite work. Ignoring the flip flags was the main reason some early tile previews looked visibly "wavy" or incorrectly folded.

## Source-material note

The GameHistory article about *Aladdin* source code concerns the **Genesis/Mega Drive** version, not this DOS executable. It is still useful conceptually because it documents Virgin's workflow around tile maps, object spawning, and custom packing tools, but it is not direct DOS source code.
