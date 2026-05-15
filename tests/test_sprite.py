from pathlib import Path

from aladdin_editor.formats.sprite import parse_sprite


def test_parse_xis_header_and_frame_directory() -> None:
    sheet = parse_sprite(Path("game_data") / "abu_2.xis")
    assert sheet.format_name == "XIS"
    assert sheet.frame_count == 20
    assert sheet.frames[0].width == 25
    assert sheet.frames[0].height == 29
    assert sheet.frames[0].encoded_size == 515
    assert sheet.frames[0].decoded_overrun == 0
    assert len(sheet.decode_xis_frame_indices(0)) == 25 * 29


def test_parse_xun_stream_and_pixels() -> None:
    sheet = parse_sprite(Path("game_data") / "aladdin.xun")
    assert sheet.format_name == "XUN"
    assert sheet.frame_count == 1
    frame = sheet.frames[0]
    assert frame.width == 45
    assert frame.height == 56
    assert frame.data_size == 1344
    assert frame.decoded_offset == 0
    assert frame.decoded_overrun == 0
    assert len(sheet.decode_xun_frame_indices(0)) == frame.width * frame.height


def test_all_xun_files_use_one_global_decoded_stream() -> None:
    for path in Path("game_data").glob("*.xun"):
        sheet = parse_sprite(path)
        assert sheet.decoded_payload is not None
        assert sum(frame.data_size for frame in sheet.frames) == len(sheet.decoded_payload)
        assert all(frame.decoded_overrun == 0 for frame in sheet.frames)
