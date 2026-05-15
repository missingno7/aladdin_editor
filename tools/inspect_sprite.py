from __future__ import annotations

import argparse
from pathlib import Path

import _repo  # noqa: F401
from aladdin_editor.formats.sprite import parse_sprite


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect Aladdin DOS XIS/XUN sprite files")
    parser.add_argument("path", type=Path)
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    sheet = parse_sprite(args.path)
    print(f"{args.path.name}: {sheet.format_name}, {sheet.frame_count} frames, data offset {sheet.data_offset}")
    for frame in sheet.frames[:args.limit]:
        if sheet.is_xun:
            encoded = f"global={frame.encoded_size}" if frame.index == 0 else "global"
            size_label = f"decoded={frame.data_size} {encoded} decoded-off=0x{frame.decoded_offset:04X}"
        else:
            size_label = f"encoded={frame.encoded_size} rle-out={frame.decoded_size} diff={frame.decoded_overrun:+}"
        print(f"{frame.index:3}: {frame.width:3}x{frame.height:<3} {size_label} payload=0x{frame.payload_offset:04X}")


if __name__ == "__main__":
    main()
