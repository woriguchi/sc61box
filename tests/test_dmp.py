"""PokecomGO+のダンプ(.dmp)と、.hexと共通の16進ダンプの書き方"""

from sc61box import programs, workbench

# PGPの仕様(MACHINE_CODE_FORMATS.md)の例に、行の途中の「#」の注釈を足したもの
SPEC = """\
; address followed by separate bytes
9000 00 01 02 03

# ':' and contiguous data are also accepted
9100:1112
A000 : FF EEFF
9200 20 21 22 23:7A
9300 01 02 # note
"""
BLOCKS = [
    (0x9000, bytes.fromhex("00010203")),
    (0x9100, bytes.fromhex("1112")),
    (0xA000, bytes.fromhex("FFEEFF")),
    (0x9200, bytes.fromhex("20212223")),
    (0x9300, bytes.fromhex("0102")),
]


def test_spec_example_without_checksum_check():
    assert programs.parse_hex(SPEC, check=False) == (BLOCKS, [])


def test_hex_still_checks_checksum():
    blocks, errors = programs.parse_hex(SPEC)
    assert blocks == BLOCKS[:3] + BLOCKS[4:]
    assert len(errors) == 1 and "9200 20 21 22 23:7A" in errors[0]


def test_address_only_lines_are_skipped():
    assert programs.parse_hex("C000\nC000:\nC000 :\nC100: 37\n") == ([(0xC100, b"\x37")], [])


def test_dmp_program(tmp_path):
    (tmp_path / "game.dmp").write_text("C000 02 01 37:00\n", encoding="utf-8")
    prog = programs.load_program(str(tmp_path / "game.dmp"))
    assert prog.blocks == [(0xC000, bytes.fromhex("020137"))] and not prog.errors
    assert prog.links == ["hex: game.dmp"]
    (tmp_path / "game.bas").write_text("# run: CALL &C000\n", encoding="utf-8")
    prog = programs.load_program(str(tmp_path / "game.bas"))
    assert [p.rsplit("/", 1)[-1] for p in prog.paths] == ["game.dmp", "game.bas"]
    assert prog.blocks == [(0xC000, bytes.fromhex("020137"))] and prog.run == "CALL &C000"


def test_dmp_by_directive_and_in_list(tmp_path, monkeypatch):
    monkeypatch.setenv("SC61BOX_PROGRAMS", str(tmp_path))
    (tmp_path / "code.dmp").write_text("C400:5566:00\n", encoding="utf-8")
    (tmp_path / "uses.bas").write_text("# hex: code.dmp\n10 CALL &C400\n", encoding="utf-8")
    (tmp_path / "alone.dmp").write_text("C500 77\n", encoding="utf-8")
    prog = programs.load_program(str(tmp_path / "uses.bas"))
    assert prog.blocks == [(0xC400, bytes.fromhex("5566"))] and not prog.errors
    names = sorted(p.name for p in programs.scan([str(tmp_path)]))
    assert names == ["alone", "uses"]


def test_paste_dmp_lines():
    rows, skipped = workbench.parse_dump("C000:0201 # note\nC002 37\n")
    assert rows == [(0xC000, b"\x02\x01", None), (0xC002, b"\x37", None)] and skipped == 0
