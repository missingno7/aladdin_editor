from __future__ import annotations

import argparse
from pathlib import Path

import _repo  # noqa: F401
from aladdin_editor.formats.mz import parse_mz, header_lines


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract the loaded DOS image from ALADDIN.EXE")
    parser.add_argument("exe", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()

    image = parse_mz(args.exe)
    args.out.write_bytes(image.load_image)
    print("\n".join(header_lines(image)))
    print(f"Wrote load image: {args.out} ({len(image.load_image)} bytes)")


if __name__ == "__main__":
    main()
