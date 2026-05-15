# Aladdin DOS — special tile semantics, hazards, ropes, and floor contours

## Main conclusion

The gameplay semantics the editor cares about are **not primarily extra high-bit flags in `L?_MAP.PAC` cells**.

The map-cell high bits already confirmed are render flags:

```text
0x1000 = vertical tile flip
0x2000 = horizontal tile flip
0x4000 = foreground / priority tile pass
```

For gameplay features such as ropes, hazards, ledges, and interaction volumes, the game uses **separate sparse tables**, most importantly:

```text
L?_SPE.SPE = sparse special-cell table, keyed by 16px X/Y units
L?_FLR.FLR = floor/collision placement table
L?_ALT.FLR = alternate floor/collision placement table
M?_CON.FLR = 16-byte contour profile library for floor shapes/slopes
```

## `L?_SPE.SPE` format and lookup

The loader routine at `0xB354` transforms `L?_SPE.SPE` into an offset-indexed runtime table.
The player movement lookup around `0x6FCF` proves the file-level structure:

```text
repeat until final key 0xFFFF:
    u16 x_unit
    repeat until 0xFFFF:
        u16 packed_special
```

where:

```text
low byte  = y_unit
high byte = special code
```

The game queries it with:

```text
x_unit = world_x >> 4
y_unit = world_y >> 4
```

So these are **16×16 semantic cells in world space**, not tile IDs.

The runtime code mostly returns the high byte unchanged. A tiny remap table exists at the `0x126E:0x6710` data region, but for the currently used codes it is nearly identity; the notable aliases observed are `0x23 -> 0x22` and `0x24 -> 0x22`.

## Strongly identified special codes

### `S22` — climbable rope

Confirmed by both data and code:

- markers trace the vertical ropes in Level 1,
- the player movement state machine explicitly branches on returned special code `0x22` near `0xDC6D..0xDD97`.

### `S46` — hot coals

Markers cover the black/orange glowing coal strips in Level 1. This is visually unambiguous.

### `S20` — lava / fire surface

Markers cover the long molten hazard surface in Level 8. This is visually unambiguous.

## Good but still not fully named

### `S25` — ledge-grab / hang-edge candidate

The markers sit around cliff-like edge positions where a ledge/hang affordance is plausible. The movement state machine branches on `0x25` near `0xDC85..0xDDAB`, sets a dedicated state byte, and snaps the Y position to a 16px-aligned value ending in `0xE`, which strongly suggests a grab/hang alignment operation.

This should be verified against gameplay footage or DOSBox stepping before being upgraded to high confidence.

### `S2B` — vertical climb / pole trigger candidate

The markers trace tall vertical pole/shaft-like structures. The state machine branches on `0x2B` near `0xDC77..0xDDCC`, and another path around `0xD535` checks the same special code. This is clearly a dedicated movement interaction, but the exact player-facing name should still be validated.

### `S88` — canopy / tree interaction candidate

`S88` markers are dense over palm foliage in Level 3 and `0x88` has a dedicated player movement branch. The visible geometry suggests a special traversable/collision affordance, but it is not yet safe to name precisely.

## Floor shapes, slopes, and stair-like surfaces

Stairs and sloped surfaces appear to come from the **floor contour system**, not from `SPE` codes.

### `M?_CON.FLR`

Each `M?_CON.FLR` file is a raw array of 16-byte contour profiles:

```text
profile_count = file_size / 16
profile[i] = 16 vertical surface samples, one per x pixel within a 16px cell
```

Examples include:

```text
[1,2,3,...,16]      ascending slope
[16,15,14,...,1]    descending slope
[1,1,2,2,...,8,8]   gentler ascending profile
```

The collision routines around `0xC96E` / `0xCA05` fetch a contour profile and then sample:

```text
profile_index * 16 + (world_x & 0x0F)
```

which is exactly the behavior expected for slopes, stairs, and uneven walkable surfaces.

### `L?_FLR.FLR` and `L?_ALT.FLR`

The `FLR` loader at `0xB30F` uses the same sparse X-bucket pattern as `SPE`, but it adds `0x0100` to each packed floor value during load. Later floor query routines use the low byte as a Y unit and the high byte as the contour/profile selector.

The runtime contour lookup flow is visible at:

- `0xCA05`: fetch floor entry for exact 16px X/Y cell,
- `0xC96E`: sample `M?_CON.FLR` profile by `x & 0x0F`,
- `0xCA5F`: collect nearby floor candidates.

This is the likely home of:

- flat floors,
- slopes,
- stair-like walkable edges,
- alternate collision paths in `ALT` tables.

## Editor implementation progress

The Level Preview now includes a toggle:

```text
Known special markers
```

It overlays currently named `SPE` semantics on the whole-level view:

- `S22` rope,
- `S46` hot coals,
- `S20` lava/fire,
- plus candidate markers for `S25`, `S2B`, and `S88`.

Clicking a known special marker shows:

- special code,
- semantic label and confidence,
- 16px cell coordinate,
- marker pixel coordinate,
- raw packed `SPE` word,
- source `SPE` entry index.

## Best next research steps

1. Implement a **floor contour overlay** from `FLR/ALT + CON` and compare it directly against visible slopes/stairs.
2. Validate `S25`, `S2B`, and `S88` against gameplay footage or emulator tracing.
3. Identify remaining hazard or trigger codes from `SPE` by contact-sheet correlation and code branches.
4. Add filters in the editor for specific special categories: hazards, climbables, ledges, unknown codes.


## Follow-up: `FLR` / `ALT` / `CON` are now precise enough for an editor overlay

The floor contour path is now decoded one level further:

```text
L?_FLR.FLR / L?_ALT.FLR entry word:
    low byte  = floor Y cell
    high byte = zero-based M?_CON contour profile index
```

The loader at `0xB30F` adds `0x0100` to each non-terminator floor entry.  The exact reason is visible in the collision path:

1. `0xCA05` finds a floor entry for the current `(x >> 4, y >> 4)` cell and returns the **runtime high byte**.
2. `0xC96E` immediately decrements that return value before multiplying by 16.
3. It then samples `M?_CON.FLR[profile_index * 16 + (x & 0x0F)]`.
4. If the contour sample is non-zero, it decrements the sample and adds it to the 16px-aligned floor cell Y.

So the file-level semantics are:

```text
surface_y = y_cell * 16 + con_sample - 1, for con_sample != 0
con_sample == 0 => no surface at that local X pixel
```

This is enough to reconstruct the actual floor line segments used by the player collision code.  The editor now draws them as optional overlays:

- **Floor contours** — `L?_FLR.FLR`,
- **ALT floor contours** — `L?_ALT.FLR`.

Clicking a visible contour reports:

- source family (`FLR` vs `ALT`),
- packed raw floor word,
- X/Y cell,
- contour profile index,
- raw 16-byte `CON` sample array.

## What is still unresolved about `ALT`

`L?_ALT.FLR` is definitely the same contour-placement format as `FLR`; it is not a different binary format.  The EXE loads it through the same loader and stores the resulting segment at `cs:0x1698`.

The remaining open question is **runtime selection semantics**.  Collision queries read through an indirection at `cs:0x175C`; depending on state, that pointer is set to one of several table slots:

- `0x1696` — primary loaded `FLR` table,
- `0x1698` — loaded `ALT` table, or a fallback alias when the ALT file is effectively empty,
- `0x169A` — another runtime-selected slot whose exact role is not yet named.

The switch near `0xCBE7..0xCC02` depends on state words around `cs:0x0BE4` and `cs:0x0BE6`.  This makes `ALT` look like **conditional/alternate collision geometry**, not merely editor metadata.  The next research step is to tie those state words to a player state or level mechanic and compare `FLR` vs `ALT` overlays in levels where ALT is populated (`L1`, `L3`, `LA`, `LC`).
