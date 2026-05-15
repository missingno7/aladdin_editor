# ALADDIN.EXE first-pass findings

## Executable shell

The supplied `ALADDIN.EXE` is a 16-bit DOS `MZ` executable.

- File size: `156024` bytes
- MZ header size: `2048` bytes
- Load image size: `153976` bytes
- Entry point: `0000:0000`
- Initial stack: `25E6:0100`
- Relocations: `394`

The first instructions at the load-image entrypoint perform DOS startup work:

- preserve program/PSP-related state,
- query DOS version (`INT 21h`, AH=`30h`),
- manipulate memory blocks (`INT 21h`, AH=`4Ah` / `48h` / `49h`),
- initialize stack and internal data pointers.

This is not yet the game loop; it is runtime setup.

## Embedded file-template strings

The EXE includes a dense block of asset names around load-image offset `0x19630`, for example:

```text
\\tom\\m1_blk.pac
\\tom\\m1_rgb.rgb
\\tom\\m1_con.flr
\\tom\\p1_par.pac
\\tom\\l1_map.pac
\\tom\\l1_obt.obt
\\tom\\l1_spe.spe
\\tom\\l1_flr.flr
\\tom\\l1_alt.flr
```

This is likely a development-path asset template region that can guide tracing of the level-load code. The next task is to locate where this table is indexed and how the level nibble/character is substituted.

## Metadata table family

Initial inspection of level-side `L1_FLR.FLR`, `L1_OBT.OBT`, `L1_SPE.SPE`, and `LA_SPE.SPE` suggests a common encoding:

```text
key, value_1, value_2, ..., 0xFFFF
```

Examples:

- `L1_FLR.FLR`: `0 -> 0x0029`, `1 -> 0x0029`, ...
- `L1_OBT.OBT`: `0x0007 -> 0x0428`, `0x0020 -> 0x6024`, ...
- `LA_SPE.SPE`: some keys have **three values** before the terminator, so the structure is variable-length.

This gives us a safe first GUI/parser and a good target for later semantic labeling.

## Immediate next disassembly targets

1. The loader code that opens `L?_MAP.PAC` and sibling files.
2. The routine that decodes `PAC` streams.
3. The code that consumes `FLR/OBT/SPE` tables and stores them in runtime structures.


`M?_CON.FLR` files do **not** appear to follow this same terminated-word-list model, so they should be handled as a separate format family.
