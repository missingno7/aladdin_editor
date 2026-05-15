from __future__ import annotations

import argparse
from pathlib import Path

import _repo  # noqa: F401
from aladdin_editor.formats.mz import parse_mz
from aladdin_editor.formats.objects import extract_object_dispatch_pointers, parse_object_table


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect decoded Aladdin L?_OBT.OBT object placements")
    parser.add_argument("path", type=Path)
    parser.add_argument("--limit", type=int, default=60)
    parser.add_argument("--exe", type=Path, default=None, help="Optional ALADDIN.EXE for generator pointer lookup")
    args = parser.parse_args()

    table = parse_object_table(args.path)
    dispatch = None
    if args.exe is not None:
        dispatch = extract_object_dispatch_pointers(parse_mz(args.exe).load_image)
    print(f"{args.path.name}: {len(table.instances)} objects, {table.grouped_entry_count} x-groups")
    print("type codes:", ", ".join(f"0x{x:02X}" for x in table.type_codes))
    for item in table.instances[: args.limit]:
        generator = "" if dispatch is None else f" generator=0x{dispatch[item.type_code]:04X}"
        sprite_assets = ""
        if item.type_info is not None and item.type_info.sprite_assets:
            sprite_assets = f" sprites={','.join(item.type_info.sprite_assets)}"
        print(
            f"x={item.x_unit:04X} ({item.x_px:5d}px)  "
            f"y={item.y_unit:02X} ({item.y_px:4d}px)  "
            f"type=0x{item.type_code:02X}  raw=0x{item.raw_value:04X}  dispatch=0x{item.dispatch_offset:03X}  "
            f"meaning={item.type_info.name if item.type_info else 'unknown'}"
            f"{generator}{sprite_assets}"
        )


if __name__ == "__main__":
    main()
