from __future__ import annotations

import argparse
from pathlib import Path

import _repo  # noqa: F401
from aladdin_editor.formats.pac import inspect_pac, is_block_bank_pac, is_level_map_pac, parse_block_bank_pac, parse_level_map_pac


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect Aladdin DOS PAC-family files")
    parser.add_argument("path", type=Path)
    args = parser.parse_args()

    info = inspect_pac(args.path)
    print(f"{args.path.name}: {info.family}")
    print(f"First PAC tag: 0x{info.first_tag:02X}")
    print(f"Packed size: {info.packed_size} bytes")
    print(f"Unpacked size: {info.unpacked_size} bytes")
    print(f"Consumed packed bytes: {info.consumed}")
    print(f"Terminated: {'yes' if info.terminated else 'no'}")
    if info.width is not None and info.height is not None:
        print(f"Map dimensions: {info.width} x {info.height} = {info.cell_count} cells")
    if is_level_map_pac(args.path):
        level_map = parse_level_map_pac(args.path)
        first_cells = " ".join(f"0x{cell:04X}" for cell in level_map.cells[:16])
        print(f"Expected decoded map bytes: {level_map.expected_size}")
        print(f"Trailing decoded bytes: {len(level_map.trailing)}")
        print(f"Unique tile IDs: {level_map.unique_tiles}")
        print(f"First 16 cells: {first_cells}")
    if is_block_bank_pac(args.path):
        block_bank = parse_block_bank_pac(args.path)
        print(f"Graphics offset: 0x{block_bank.graphics_offset:04X}")
        print(f"Metadata words: {len(block_bank.metadata_words)}")
        print(f"8x8 VGA tiles: {block_bank.tile_count}")


if __name__ == "__main__":
    main()
