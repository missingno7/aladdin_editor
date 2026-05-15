from __future__ import annotations

import argparse
from pathlib import Path

import _repo  # noqa: F401
from aladdin_editor.formats.tables import parse_terminated_word_table


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect FLR/OBT/SPE terminated word-list tables")
    parser.add_argument("path", type=Path)
    parser.add_argument("--limit", type=int, default=40)
    args = parser.parse_args()

    table = parse_terminated_word_table(args.path)
    print(f"{args.path.name}: {len(table.entries)} entries, {len(table.words)} words")
    for entry in table.entries[:args.limit]:
        print(f"0x{entry.key:04X}: {entry.format_values()}")


if __name__ == "__main__":
    main()
