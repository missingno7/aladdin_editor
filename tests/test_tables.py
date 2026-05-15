from pathlib import Path
import struct

from aladdin_editor.formats.tables import parse_terminated_word_table


def test_variable_length_terminated_table(tmp_path: Path) -> None:
    p = tmp_path / "sample.spe"
    p.write_bytes(struct.pack("<8H", 1, 0x10, 0x11, 0xFFFF, 2, 0x20, 0x21, 0xFFFF))
    table = parse_terminated_word_table(p)
    assert len(table.entries) == 2
    assert table.entries[0].key == 1
    assert table.entries[0].values == (0x10, 0x11)
    assert table.entries[1].key == 2
