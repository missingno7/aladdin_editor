# Aladdin DOS — layering and parallax findings

## What is now confirmed

`P?_PAR.PAC` files decode with the same PAC LZ stream as the map assets, but the decoded payload is not a tile map. It is a raw indexed bitmap:

| File family | Decoded dimensions | Bytes |
| --- | ---: | ---: |
| P1, P2, P4, P6, P7, P8, PA, PB, PC | 512×256 | 131072 |
| P9 | 320×256 | 81920 |

When rendered with the corresponding level palette (`M?_RGB.RGB`), the results are visually coherent game backgrounds.

This means the eventual editor needs a **Parallax / Background plane** preview distinct from the main level tile map.

## Executable load path

The main level bundle loader around `0x51F7`–`0x531C` loads the assets in this broad order:

1. palette / common state,
2. `P?_PAR.PAC`,
3. `L?_MAP.PAC`,
4. tile bank / map-associated tables (`M?_BLK`, `M?_CON`, `L?_OBT`, `L?_SPE`, `L?_FLR`, `L?_ALT`).

The parallax file is selected and processed at:

```text
0x524E  DX = P?_PAR.PAC filename-template pointer
0x5254  call 0x553E
0x5257  call 0x2002
0x525A  call 0x5632
```

The regular map begins later:

```text
0x526B  DX = L?_MAP.PAC filename-template pointer
0x5274  call 0x54F9
0x5277  call 0x578D
```

## Candidate draw/scroller routines

The calculation around `0x5CFC` appears to derive a parallax horizontal coordinate from:
- a current level/map horizontal position,
- `cs:16F6`, likely a per-parallax width-related value,
- `cs:16EE`, the map height/dimension family already identified from the map loader.

It calls `0xE8C9`, which copies scanline-like strips from a large buffer to the visible working screen. This is a promising candidate for the actual parallax pan compositor.

The routine around `0x734D` also copies from a large preprocessed buffer with a changing offset (`cs:16F8`), but it may be a special screen/effect rather than the normal gameplay parallax. It should be classified after call-site tracing.

## Best next steps

1. **Trace compositor order**
   - Locate the normal gameplay frame draw sequence.
   - Determine whether order is `parallax → tile map → objects/sprites → foreground overlay`, or whether foreground-looking scenery is embedded in the tile/object passes.

2. **Extract exact parallax coordinate formula**
   - Resolve `0x5CFC → 0xE8C9` call context.
   - Name the involved globals.
   - Reproduce scroll origin and ratio in the editor.

3. **Classify possible extra layers**
   - Compare footage frames with rendered `P?_PAR` + `L?_MAP`.
   - Any visible material not present in either needs to be attributed to:
     - sprite/object rendering,
     - map-cell flag logic,
     - or an additional layer/resource not yet identified.

4. **Editor-side implementation**
   - Keep the current separate Parallax preview.
   - Later add a composite preview mode with:
     - toggle parallax,
     - toggle tile layer,
     - optional camera rectangle,
     - adjustable/then exact scroll mapping once disassembly confirms it.

## Map render flags and true level draw order — newly traced

The apparent "wavy" or wrongly folded-looking level parts in the early tile preview were caused by the editor ignoring the map cell flip flags.  The actual tile blitters in `ALADDIN.EXE` test these bits directly:

```text
0x1000  vertical tile flip
0x2000  horizontal tile flip
```

Representative blitter paths:

```text
0xEB11 / 0xEF82 / 0xF595 / ...  test cell & 0x1000
0xEB1F / 0xEF91 / 0xF5A4 / ...  test cell & 0x2000
```

This is now emulated by the editor's tile renderer, so mirrored arches, decorative edges, hanging cloth, etc. should no longer look wrongly "rippled" merely because flipped map tiles were drawn unflipped.

### `0x4000` is the priority / foreground tile pass

The map loader at `0x578D` transforms the raw map cells before runtime rendering:

- raw cells with `0x4000` keep runtime bit `0x4000`,
- raw cells without `0x4000` receive runtime bit `0x8000`.

The frame compositor then draws the scene in this broad order:

```text
0x45F3  call 0x5CBC   ; parallax/background compositor
0x45F6  call 0x5B27   ; base tile pass, usually runtime mask 0x8000
0x45F9..0x45FF        ; object/sprite-related passes
0x4602  call 0x5B49   ; priority tile pass, usually runtime mask 0x4000
```

The tile-pass selectors confirm the masks:

```text
0x5B27 -> 0xF254 / 0xE9FE  mask 0x8000   ; base/background level tiles
0x5B49 -> 0xF24B / 0xE9F5  mask 0x4000   ; priority/foreground tiles
```

Therefore the raw map-file interpretation is:

```text
cell & 0x4000 == 0  => base tile pass, drawn before objects
cell & 0x4000 != 0  => foreground/priority pass, drawn after objects
```

This gives the Level Preview renderer a real layer model rather than a visual guess.

### Parallax coordinate relation

The normal compositor entry around `0x5CBC` computes source offsets from camera pixel coordinates.  In editor terms:

```text
parallax_x = camera_x * (parallax_width  - 320) / (map_width_px  - 320)
parallax_y = camera_y * (parallax_height - 160) / (map_height_px - 160)
```

The EXE's horizontal value is additionally masked with `0x1FF`, matching the common 512-pixel-wide parallax backing store.  This relation is retained in the renderer; the main Level Preview tab now presents an editor-friendly stitched whole-level overview rather than a tiny camera viewport.

## Editor progress from these findings

A new **Level preview** main tab now composites:

1. parallax bitmap plane,
2. base tile pass,
3. priority / foreground tile pass.

It exposes layer toggles and camera X/Y controls.  Object/sprite rendering is intentionally left as the next insertion point between the two tile passes, exactly where the game itself draws it.

## Level Preview UI correction — faithful camera mode

A whole-level stitched parallax background is visually convenient, but it is not
physically equivalent to the game.  The parallax source rectangle depends on the
**current camera position**, so there is no single globally correct background
image for an entire multi-screen level.

Level Preview has therefore been moved back to a gameplay-faithful camera model:

- the rendered scene is a true `320×160` game viewport,
- the canvas shows it at configurable integer zoom (`1×`–`5×`),
- dragging the image changes the camera directly,
- parallax is sampled from the runtime scroll relation for the current camera,
- object markers are overlaid in the correct screen-space position.

This preserves a comfortable large interactive preview while keeping parallax
semantics honest.
