from __future__ import annotations

import argparse
from pathlib import Path

import _repo  # noqa: F401
from aladdin_editor.formats.mz import parse_mz, header_lines


def main() -> None:
    parser = argparse.ArgumentParser(description="Print first-pass ALADDIN.EXE reverse-engineering notes")
    parser.add_argument("exe", type=Path)
    args = parser.parse_args()

    image = parse_mz(args.exe)
    print("MZ header")
    print("=========")
    print("\n".join(header_lines(image)))
    print()
    print("Embedded \\tom\\ development asset strings")
    print("========================================")
    for path in image.embedded_asset_paths():
        offsets = ", ".join(f"0x{x:05X}" for x in image.find_ascii_offsets(path))
        print(f"{offsets:>16}  {path}")


if __name__ == "__main__":
    main()
