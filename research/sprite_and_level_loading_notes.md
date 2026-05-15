# Sprite and level-loading notes

## External baseline

Public format notes for the DOS port are sparse. ModdingWiki lists DOS `*.JAM` and `*.AMF`, but does not currently document editable DOS sprites, levels, or tiles. The useful evidence is therefore the shipped data plus the embedded `\tom\...` asset strings in `ALADDIN.EXE`.

## `XIS` / `XUN` sprite containers

All inspected sprite files share a compact little-endian header:

```text
u16 data_offset
u16 frame_count
u16 format_code
repeat frame_count:
    u16 width
    u16 height
    u16 data_size
payload bytes start at data_offset
```

Observed format codes:

- `0x0005`: `XIS`, 92 files.
- `0x0016`: `XUN`, 33 files.

For every inspected file, `data_offset == 6 + frame_count * 6`.

### Shared RLE stream

`XUN` frame payloads validate against this byte-code:

```text
tag & 0x80 set:
    literal_count = (tag & 0x7F) + 1
    copy literal_count following bytes
tag & 0x80 clear:
    repeat_count = tag + 1
    repeat following byte repeat_count times
```

For `XUN`, the frame-table `data_size` is the decoded 4bpp row-buffer size, not the encoded byte count. The payload after the frame table is one global RLE stream for the whole sheet. The correct flow is:

1. Sum every frame's decoded `data_size`.
2. Decode the single payload stream until that global decoded total is reached.
3. Slice frames from the decoded buffer using cumulative decoded offsets.

This fixes the earlier frame-boundary bug: stopping the RLE stream at each frame consumed a full final run, even when that run should continue into the next frame. Every inspected `*.XUN` now decodes to the exact global target and leaves one `0x00` terminator byte after the stream.

The decoded `XUN` row stride is:

```text
row_stride = ceil(width / 4) * 2
decoded_size = row_stride * height
```

Each decoded byte packs two 4-bit palette indices. The current viewer unpacks high nibble first, then low nibble, and displays the result with the first 16 colors of `al_rgb.rgb`.

`XIS` is now traced to the draw routine around load-image offset `0x10B98`. Each frame payload begins with a mask/control byte, then a draw stream:

```text
tag < 0x80:
    if mask & tag:
        count = (((tag << 8) | next_byte) & 0x3FFF) + 1
    else:
        count = tag + 1
    color = next_byte
    color 0 means transparent skip
tag >= 0x80:
    count = (tag & 0x7F) + 1
    copy count literal color bytes
    literal color 0 is transparent
```

The routine writes runs by adding the screen stride after each pixel, so the stream is column-major. Mapping stream position as `x = position // height`, `y = position % height` produces correctly shaped sprites. `XIS` frame-table `data_size` is the encoded payload size.

`XUN` is still a separate format. Its frame-table `data_size` matches a packed 4bpp VGA-style buffer with rows padded to a 4-pixel boundary, and the payload uses the simpler global RLE stream. The current viewer decodes it as packed indexed pixels and crops the row padding from the left side, which matches several inspected frames better than left-aligned cropping. The packed VGA draw path appears near load-image offset `0x10F05`; its `0x110D8` / `0x1112F` branches read 16-bit words and emit four palette indices in byte-high, byte-low, next-byte-high, next-byte-low nibble order.

## Embedded asset order

`ALADDIN.EXE` contains a dense sprite list from roughly load-image offset `0x18F17` through `0x198BB`, then the level template family begins around `0x19630`:

```text
\tom\m1_blk.pac
\tom\m1_rgb.rgb
\tom\m1_con.flr
\tom\p1_par.pac
\tom\l1_map.pac
\tom\l1_obt.obt
\tom\l1_spe.spe
\tom\l1_flr.flr
\tom\l1_alt.flr
```

The later game/bonus assets follow the same string block, so this region is likely a static asset manifest or a source template used by the loader.

## File I/O routine lead

The load-image disassembly around `0x12002` is a generic DOS file-read routine:

- strips the path down to the last `\` component,
- calls `INT 21h` with `AX=0x3D00` to open,
- reads into the caller-provided buffer with `AX=0x3F00`,
- loops in chunks of `0xFFF0`,
- closes with `AH=0x3E`.

This is a good anchor for tracing callers that load sprite and level files.

## `*.PAC` stream compression

The earlier `L?_MAP.PAC` "variant byte" is now identified as the first command byte of a generic PAC decompression stream, not a file-family header.

The decompressor is visible in the VGA/load-image code around flat offset `0x107BD` / entry `0x107C1`. It works as a small LZ stream:

```text
tag < 0x80:
    copy tag + 1 literal source bytes
tag >= 0x80:
    offset = tag - 0x100
    count = next byte
    count == 0 terminates the stream
    otherwise copy count bytes from output[current + offset]
```

That explains the map "header" pattern: `0x03` means the first command copies the next four literal bytes, which are the decoded `u16 width` and `u16 height`.

This decoder validates across the inspected PAC families:

- every `L?_MAP.PAC` decodes to exactly `4 + width * height * 2` bytes,
- `M?_BLK.PAC` files decode to block/tile-bank sized buffers,
- parallax `P?_PAR.PAC` files decode to large 64 KiB/128 KiB buffers.

## `L?_MAP.PAC` level maps

After PAC decompression, the level-map payload is:

```text
u16 width
u16 height
u16 cells[width * height]
```

Examples:

```text
L1_MAP.PAC: packed=41412, decoded=108004, width=600,  height=90
L2_MAP.PAC: packed=1436,  decoded=3028,   width=42,   height=36
L3_MAP.PAC: packed=35104, decoded=115204, width=900,  height=64
L8_MAP.PAC: packed=28151, decoded=102084, width=1160, height=44
LC_MAP.PAC: packed=3269,  decoded=8804,   width=100,  height=44
```

The loader call sequence around `0x526B` matches the level bundle order:

```text
L?_MAP.PAC -> map cells / dimensions
L?_OBT.OBT -> object table, transformed by routine near 0xB38E
L?_SPE.SPE -> special-tile lookup, transformed by routine near 0xB354
L?_FLR.FLR -> floor lookup, transformed by routine near 0xB30F
L?_ALT.FLR -> alternate floor lookup, transformed like FLR
```

The runtime pointer at `cs:16A0` is therefore not the raw map; it is the transformed `SPE` lookup table. The map dimensions land in `cs:16EC`/`cs:16EE`, and the map cell words are processed by the routine around `0x578D`.

## `M?_BLK.PAC` block banks

The decoded block-bank payloads now have a strong first structure:

```text
u16 graphics_offset
u16 metadata_words[(graphics_offset - 2) / 2]
u8  tile_pixels[tile_count][64]
```

Each tile is therefore an 8x8 VGA indexed bitmap. The `graphics_offset` relation validates against the map cell IDs when the EXE's level-to-bank table is applied:

```text
L1/L2/L4 -> M1,  M1 tiles = 1006, max relevant map ID = 1005
L3       -> M2,  M2 tiles = 1139, max relevant map ID = 1138
L5       -> M3,  M3 tiles = 971,  max relevant map ID = 970
L6/L7    -> M4,  M4 tiles = 878,  max relevant map ID = 877
L8/L9    -> M5,  M5 tiles = 876,  max relevant map ID = 875
LA       -> M6,  M6 tiles = 919,  max relevant map ID = 918
LB/LD    -> M7,  M7 tiles = 887,  max relevant map ID = 886
LC       -> M8,  M8 tiles = 742,  max relevant map ID = 741
```

The level-map viewer now uses this mapping plus `M?_RGB.RGB` to render a first real tile preview. The high bits in map cells (`0x1000`, `0x2000`, `0x4000`, etc.) are still semantic flags; the current tile render masks the tile ID with `0x07FF` and ignores those flags.

## Next steps

1. Decode the meaning of `M?_BLK.PAC` metadata words before the graphics payload.
2. Use screen-specific palette changes where levels switch palettes mid-level.
3. Correlate map cell IDs and high-bit flags against `L?_FLR`, `L?_OBT`, and `L?_SPE` keys.
4. Add object/event overlays on top of the tile-rendered level viewer.


## `P?_PAR.PAC` parallax buffers

The compressed parallax files are now strongly identified as **direct 8-bit indexed bitmap planes**, not tile maps:

```text
P1/P2/P4/P6/P7/P8/PA/PB/PC: 512 x 256 = 131072 bytes
P9:                            320 x 256 =  81920 bytes
```

Rendering the decoded bytes with the matching `M?_RGB.RGB` level palette produces recognizable scenery backgrounds immediately. For example, `P1_PAR.PAC` yields the desert/horizon-style background and `P4_PAR.PAC` yields the large warm-colored cave/interior background.

The load path confirms that `P?_PAR.PAC` is handled separately from `L?_MAP.PAC`:

```text
0x524E: DX = P?_PAR.PAC template
0x5254: call 0x553E      ; prepares per-level parallax size/metadata
0x5257: call 0x2002      ; file read/depack path
0x525A: call 0x5632      ; parallax post-processing / working-buffer prep
```

The map bundle starts only afterwards at `0x526B` with `L?_MAP.PAC`. This is useful architecturally: the editor should treat parallax as a separate render plane, not as a hidden map layer.

There is also a likely parallax drawing path around `0x5CFC` and `0xE8C9`. The code computes a derived scroll coordinate using map dimensions (`cs:16EE`) and a parallax width-like value (`cs:16F6`), then copies a visible strip from a large indexed buffer into the screen/backbuffer. This is the strongest next target for extracting the **exact horizontal scroll ratio and origin**, rather than approximating it in the editor.

## Layering hypothesis after the parallax confirmation

Current evidence supports at least these render concepts:

1. **Parallax/background bitmap**: `P?_PAR.PAC`, separate 8-bit plane.
2. **Level tile map**: `L?_MAP.PAC`, composed from `M?_BLK.PAC` 8x8 tiles.
3. **Dynamic/object sprites**: `XIS`/`XUN` and object/event metadata, rendered over or around the map depending on object type.

The user's footage observation about foreground decorations remains plausible. What is **not yet proven** is whether these foreground/background decorations are:
- separate tile layers,
- special tile flags inside the single `L?_MAP.PAC` map,
- runtime objects from `OBT`/`SPE`,
- or draw-order variants of the same tile/object system.

The best next disassembly target is therefore not another blind file-format search, but the **frame compositor / level draw order**: identify the function that draws the parallax plane, the tile strip, and sprite/object lists in sequence, then correlate it with footage.

## `L?_OBT.OBT` object instance tables — newly decoded

The object table is no longer just a generic terminated word list.  The EXE
loader at `0xB38E` and the runtime scanner at `0xB3E4` show that the raw file is
an object-placement table grouped by **16-pixel X columns**:

```text
repeat until final 0xFFFF key:
    u16 x_unit
    repeat until 0xFFFF:
        u16 packed_object
```

Each packed object word is:

```text
low byte  = y_unit
high byte = object type / dispatch code
```

Runtime coordinates are reconstructed as:

```text
object_x_px = x_unit * 16 + 7
object_y_px = y_unit * 16 + 14
```

The object type byte is doubled and used as a byte offset into a function-pointer
jump table near `0x4E66`:

```text
dispatch_offset = object_type * 2
```

Concrete example from `L1_OBT.OBT`:

```text
0007: 0428
```

means:

```text
x_unit = 0x07  -> x = 119 px
y_unit = 0x28  -> y = 654 px
type   = 0x04  -> dispatch table byte offset 0x08
```

This is now parsed by `formats/objects.py`, and Level Preview can overlay the
object markers in the correct scroll position.  The editor currently labels raw
types as `Txx`; mapping every type byte to a human name is the next semantic step.

### Why the 16-pixel grid is convincing

The object runtime scanner compares `x_unit` and `y_unit` against visible camera
ranges expressed in 16-pixel units, then converts them to pixel coordinates with
`<< 4`.  For large maps the maximum OBT X keys line up with level pixel widths:
`L1` reaches approximately `0x127 * 16`, which matches a ~4800-pixel-wide level.

## `L?_SPE.SPE`, `L?_FLR.FLR`, and `L?_ALT.FLR`

These three file families still share the variable-length terminated word-list
syntax, but they are not object instance tables:

```text
key, value_1, value_2, ..., 0xFFFF
```

The loader transformations clarify their role:

- `L?_SPE.SPE` is transformed by `0xB354` into a **key-indexed lookup table**;
  the values are preserved unchanged.
- `L?_FLR.FLR` and `L?_ALT.FLR` are transformed by `0xB30F` into key-indexed
  lookup tables, with each non-terminator value adjusted by `+0x0100`.
- The resulting pointers land at `cs:16A0` for SPE, `cs:1696` for FLR, and
  `cs:1698` for ALT.

This strongly separates them from OBT: they describe per-key runtime lookup
metadata rather than spatial object placements.  Cross-references in the player
collision/movement code select between `FLR` and `ALT` tables, which makes the
working interpretation:

- `FLR` / `ALT`: floor/collision lookup families,
- `SPE`: special-tile/event lookup family.

The exact value-level semantics still need to be named, but the storage form and
loader behavior are now stable enough for safe GUI inspection and future overlays.

## `M?_CON.FLR` — collision contour tables, not terminated word lists

`M?_CON.FLR` is a separate format family.  These files are raw byte arrays whose
lengths are multiples of 16.  The collision routines around `0xC58E` index them as:

```text
contour_index * 16 + (x_px & 0x0F)
```

and read one byte from that location while resolving vertical floor contact.
That is characteristic of **16-sample collision contour profiles**: each contour
entry provides a per-horizontal-pixel floor height/shape value across one 16px
cell.

Examples:

```text
M1_CON.FLR: 608 bytes = 38 contour profiles
M2_CON.FLR: 1072 bytes = 67 contour profiles
M5_CON.FLR: 1472 bytes = 92 contour profiles
```

So the level-side structure is becoming clearer:

1. `L?_MAP.PAC` — visual tile cells and draw flags,
2. `L?_OBT.OBT` — spatial object placement table,
3. `L?_SPE.SPE` — special lookup metadata keyed by tile/key,
4. `L?_FLR.FLR` / `L?_ALT.FLR` — collision/floor lookup metadata,
5. `M?_CON.FLR` — shared per-bank 16-sample collision contour shapes.

