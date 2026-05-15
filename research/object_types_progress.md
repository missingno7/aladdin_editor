# Aladdin DOS — object type mapping progress

## What the `L?_OBT.OBT` high byte means

The object-table parser already established this storage form:

```text
x_unit,
  packed_object,
  packed_object,
  ...
0xFFFF
```

where:

```text
packed_object.low_byte  = y_unit
packed_object.high_byte = object generator / object tile code
```

The DOS loader rewrites each raw object into a runtime pair of:

```text
y_unit, dispatch_offset = object_type * 2
```

and the scanner later calls the generator pointer at:

```text
cs:[0x4E66 + dispatch_offset]
```

This lines up with the source-workflow description published by the Video Game History Foundation: Aladdin's tUME maps place objects/enemies by **object-table tile number**, and the surviving `OBJECT.jpg` bitmap is a 16×16 table covering codes `0x00..0xFF`.

## Mapped object types implemented in the editor

The editor now exposes conservative names for the codes below.  The raw hex code remains visible so the mapping can be corrected without hiding the underlying data.

| Code | Editor label | Confidence | Evidence |
|---:|---|---|---|
| `0x04` | Player start | High | Appears once in nearly every ordinary side-scrolling level and sits at the playable entry point. |
| `0x14` | Knife juggler enemy | High | Confirmed by direct gameplay/marker correlation; sprite family `JUGGA.XIS` / `JUGGB.XIS`. |
| `0x40` | Checkpoint | High | The source object-table tile is visibly labelled `CP`. |
| `0x50` | Genie heart | High | Blue heart icon in the object table; matches the game's health pickup. |
| `0x53` | Genie token / gold pickup | Medium | Gold round pickup icon; generator routine still needs a final semantic name. |
| `0x55` | 1-up | High | The source object-table tile is visibly labelled `1UP`. |
| `0x5C` | Window hand throwing pots | High | Confirmed by direct gameplay/marker correlation; `THROW.XUN` contains the hand/pot animation. |
| `0x60` | Apple pickup | High | Apple icon and dense placement throughout platforming levels. |
| `0x61` | Apple cluster / multi-pickup candidate | Medium | Adjacent red multi-dot icon in the pickup row; DOS generator still needs naming. |
| `0x6B` | Lamp-shaped special pickup / objective candidate | Medium | Golden lamp-like icon and isolated placement in the lamp-oriented cave level. |
| `0xAB` | Spitting camel | High | Confirmed by direct gameplay/marker correlation; `CAMEL.XIS` is the matching sprite sheet. |

## New editor-side object tooling

Level Preview now has two separate object visualisations:

```text
Known object sprites  — draw a first-frame semantic preview where a mapping is confirmed
Object markers        — preserve the exact OBT anchor point and raw `Txx` label
```

The first sprite previews currently cover:

```text
T14 -> JUGGA.XIS   (juggler preview; JUGGB.XIS is the companion family)
T5C -> THROW.XUN   (window hand / pot animation)
TAB -> CAMEL.XIS   (spitting camel)
```

These previews are intentionally **recognition aids**, anchored approximately at the OBT point, not yet pixel-perfect runtime spawn-origin reproduction.

Clicking an object marker in Level Preview now prints:

- raw `Txx` code and semantic label,
- pixel coordinate and packed OBT word,
- OBT entry/value indexes,
- dispatch-table byte offset,
- raw generator pointer from the `0x4E66` object dispatch table when `ALADDIN.EXE` is available,
- known sprite asset names.

The confirmed raw generator offsets for the three newly named types in the supplied EXE load image are:

```text
T14 -> 0x17EE
T5C -> 0x1136
TAB -> 0x2EF0
```

`TAB` is retained as a runtime-semantic mapping because direct gameplay/marker observation is stronger than an unresolved source-object-table icon mismatch at code `0xAB`.

## High-value next reverse-engineering steps

1. Trace the generator function pointers for codes used in `OBT`:
   - `generator = word(cs:0x4E66 + type_code * 2)`
   - classify each routine by the alien/object template it allocates.
2. Correlate generator routines with sprite asset setup (`XIS`/`XUN`) and sound references.
3. Expand `OBJECT_TYPE_INFO` only when the routine or level behavior confirms the label.
4. Continue from the new click-to-inspect baseline by tracing each generator routine far enough to determine:
   - exact runtime spawn origin,
   - which sprite sheet/frame family it installs,
   - whether the same raw type has level-specific variants.

## Level Preview decision

A full-level editor canvas cannot use a single game-exact parallax sample, because the original parallax source depends on the current camera position.  The Level Preview therefore uses a deliberate editor compromise:

```text
parallax bitmap stretched to the full world map extent
→ base tile pass
→ recognized object sprite previews
→ foreground / priority tile pass
→ object markers / labels as UI overlay
```

This keeps the editor behaving like a normal draggable level viewer while still preserving the actual level-specific parallax artwork as visual context.
