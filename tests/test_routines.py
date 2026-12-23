"""代替ROMルーチンの登録簿(routines.py)と、ROMのある本体との比べ(routinecheck.py)"""

import re

import pytest
from conftest import HAVE_ROM, HAVE_ROM_1245, HAVE_ROM_1260

from sc61box import cli, norom, romsyms, routinecheck, routines
from sc61box.machine import new_machine


def _put(monkeypatch, r: routines.Routine) -> None:
    """試験のあいだだけ、代替ROMルーチンrを系統の表に置く(機種の表は作り直す)"""
    table = dict(routines.table(r.family))
    table[r.addr] = r
    monkeypatch.setitem(routines._builtin, r.family, table)
    monkeypatch.setattr(routines, "_by_model", {})


@pytest.fixture
def stuck(monkeypatch):
    """待っていると答えて、時間を進めない(spendを呼び忘れた)代替ROMルーチンを、組み込みのDISPONの
    番地に置き、その番地を返す"""
    addr = routines.symbols()["DISPON"]
    r = routines.Routine("1251", addr, "STUCK", "時間を進めずに待つ", lambda m: None,
                         inputs=lambda case, rnd: None)  # fmt: skip
    _put(monkeypatch, r)
    return addr


def _hle(model):
    m = new_machine(model, rom=False)
    norom.install(m)
    return m


def _call(m, addr):
    """戻り番地を積んでaddrを登録簿で呼ぶ。(戻ったか, 進んだ時刻)"""
    cpu = m.cpu
    cpu.r = 0x5C
    cpu.push(0x60)
    cpu.push(0x00)
    cpu.pc = addr
    c0 = cpu.cycles
    done = routines.call(m, addr)
    return done and cpu.pc == 0x6000, cpu.cycles - c0


@pytest.mark.parametrize("family", list(routines.FAMILIES))
def test_builtins_cover_entry_tables(family):
    """組み込みの代替ROMルーチンは、romsymsの入口の表のすべての入口にあり、どの機種でも同じ表を引く
    (BASIC ROMが機種で違う入口は、その機種だけ)"""
    table = routines.table(family)
    entries = romsyms.entries(family)
    assert {r.name: r.addr for r in table.values()} == entries
    assert all(r.family == family for r in table.values())
    assert {r.name for r in table.values() if r.j_one} == romsyms.J_ONE[family]
    for model in routines.FAMILIES[family]:
        assert routines.family_of(model) == family
        names = {r.name for r in routines.for_model(model).values()}
        only = {n for n, models in romsyms.ONLY_1251.items() if model not in models}
        assert names == set(entries) - (only if family == "1251" else set())
        assert set(routines.symbols(model)) >= names and not only & set(routines.symbols(model))


def test_entries_only_on_some_models():
    """PRINTBUFはPC-1250/1251/1255だけ、NOISEはPC-1245だけにある"""
    assert routines.find("1251", 0x567C) is not None and routines.find("1245", 0x567C) is None
    assert routines.find("1245", 0x6F40) is not None and routines.find("1255", 0x6F40) is None
    m = _hle("1245")
    assert not routines.call(m, 0x567C) and 0x6F40 in routines.for_machine(m)


def test_only_rom_less_machines_use_stand_ins():
    m = _hle("1251")
    assert routines.for_machine(m) is routines.for_model("1251")
    m.norom = False
    assert not routines.for_machine(m) and not routines.call(m, routines.symbols()["FADD"])
    assert routines.family_of("1250") == "1251" and routines.family_of("9999") is None
    with pytest.raises(ValueError):
        routines.symbols("9999")
    assert routines.symbols()["FX"] == 0x20  # PC-1251系は内部RAMの名前も


def test_cycles_are_cpu_cycles():
    """代替ROMルーチンが返すのはCPUのサイクル数で、本体の比で時刻に直す(PC-1251は1対1、PC-1261は3対4)"""
    m = _hle("1251")
    assert _call(m, routines.symbols()["FADD"]) == (True, 830)
    m = _hle("1261")
    done, ticks = _call(m, routines.symbols("1261")["DP203D"])
    assert done and ticks == 9 and m.cpu.dp == 0x203D  # 12サイクル × 3/4


@pytest.mark.skipif(not HAVE_ROM, reason="PC-1251のROMがない")
def test_check_builtins_of_pc1251():
    """PC-1251系の組み込みのうち、レジスタまでROMに合わせたものはROMと同じ。ほかは比べない"""
    reports = routinecheck.check("1251", "all", trials=20)
    assert all(r.ok for r in reports)
    compared = {r.routine.name for r in reports if r.cases}
    assert {"DISPON", "DISPOFF", "Y2DP", "SWAPC", "X2P", "BA2X", "EXX1C", "TEXTX", "TEXTXM",
            "COPYB", "SHOWRAM", "PRINTBUF"} <= compared and "FADD" not in compared  # fmt: skip
    with pytest.raises(ValueError):
        routinecheck.select("1251", "FADD,NOSUCH")


@pytest.mark.skipif(not HAVE_ROM_1245, reason="PC-1245のROMがない")
def test_check_builtins_of_pc1245():
    """PC-1245でも同じ。NOISEはPC-1245のBASIC ROMの入口"""
    reports = routinecheck.check("1245", "all", trials=20)
    assert all(r.ok for r in reports)
    compared = {r.routine.name for r in reports if r.cases}
    assert {"NOISE", "SHOWRAM", "COPYB", "Y2X", "X2Y", "EXX0C", "X21C", "X2P"} <= compared
    assert "PRINTBUF" not in compared


def test_rom_entry_follows_address():
    """ROMのある本体と比べるときの、BASIC ROMの版ごとの番地は、入口の番地で決める(PRINTBUFは、
    F0版では56C4hを呼ぶ)"""
    from types import SimpleNamespace

    r = routines.find("1251", 0x567C)
    assert r is not None and r.name == "PRINTBUF"
    rom = SimpleNamespace(mem=bytearray(0x10000))
    for version, addr in ((0xF0, 0x56C4), (0x00, 0x567C), (0x03, 0x5673)):
        rom.mem[0x7FFF] = version
        assert routinecheck.rom_entry(rom, r) == addr


def _waitkey(m):
    if not m.held:
        routines.spend(m, 100)
        return None
    return 100


def test_spend_counts_cpu_cycles(monkeypatch):
    """待つあいだの時間(spend)も、戻るときに返すサイクル数も、CPUのサイクル数で、本体の比で
    時刻に直す(PC-1261は3対4)"""
    m = _hle("1261")
    c0 = m.cpu.cycles
    routines.spend(m, 100)
    assert m.cpu.cycles - c0 == 75
    _put(monkeypatch, routines.Routine("1261", 0x5F00, "WAITKEY", "キーを待つ", _waitkey))
    assert _call(m, 0x5F00) == (False, 75) and m.cpu.pc == 0x5F00  # 待っている(入口にとどまる)
    m.held.add("A")
    done = routines.call(m, 0x5F00)
    assert done and m.cpu.pc == 0x6000


@pytest.mark.skipif(not HAVE_ROM_1260, reason="PC-1260のROMがない")
def test_check_copies_the_whole_font_table():
    """ROMのある本体の字の形の表は、0のバイトも含めてROMなしの本体と同じにする"""
    rom, hle = routinecheck.machines("1261")
    table = routinecheck.font_table("1261")
    assert any(hle.mem[a] == 0 for a in table)
    assert all(rom.mem[a] == hle.mem[a] for a in table)


def test_check_stops_routine_waiting_without_time(stuck):
    """時間を進めずに入口にとどまり続ける代替ROMルーチンは、比べる上限を待たずにStalledでやめる
    (上限のサイクル数はCPUのサイクルで数えるので、時間が進まなければ届かない)"""
    with pytest.raises(routinecheck.Stalled, match=r"STUCK\(.+spend\(\)"):
        routinecheck.call(_hle("1251"), stuck, limit=1)


@pytest.mark.skipif(not HAVE_ROM, reason="PC-1251のROMがない")
def test_check_reports_routine_waiting_without_time(stuck):
    """--check-routinesは、時間を進めずに待ち続ける代替ROMルーチンをNGにし、入口を書く"""
    text = routinecheck.report_text(routinecheck.check("1251", "STUCK", trials=2))
    assert f"NG  STUCK({stuck:04X}) 2回のうち2回が違う" in text
    assert "時間を進めずに待ち続けています" in text


def test_listing_agrees_with_calls():
    """どの機種でも、一覧は実行で呼ぶもの(for_model)を番地の順に並べたもので、名前は重ならない"""
    for models in routines.FAMILIES.values():
        for model in models:
            listed = routines.listing(model)
            table = routines.for_model(model)
            assert [r.addr for r in listed] == sorted(table)
            assert all(table[r.addr] is r for r in listed)
            assert len({r.name for r in listed}) == len(listed)
    text = cli.routine_list_text("1251")
    assert text.splitlines()[0].startswith(f"{routines.listing('1251')[0].addr:04X} ")


def test_tables_are_made_once():
    """機種の表と系統の表は、何度引いても同じものを返す"""
    first, whole = routines.for_model("1261"), routines.table("1261")
    assert routines.for_model("1261") is first and routines.table("1261") is whole
    assert all(whole[a] is r for a, r in first.items())


def test_call_raises_when_waiting_without_time(stuck, monkeypatch):
    """routines.callは、時間を進めずに入口にとどまる呼び出しがSTALLED回続くとStalledを出す。
    時間を進めて待つものは、何回呼んでも出さない"""
    m = _hle("1251")
    cpu = m.cpu
    cpu.push(0x60)
    cpu.push(0x00)
    cpu.pc = stuck
    for _ in range(routines.STALLED - 1):
        assert routines.call(m, stuck) and cpu.pc == stuck
    with pytest.raises(routines.Stalled, match=r"STUCK\("):
        routines.call(m, stuck)
    _put(
        monkeypatch,
        routines.Routine("1251", 0x5F00, "WAITS", "待つ", lambda m: routines.spend(m, 10)),
    )
    for _ in range(routines.STALLED + 5):
        assert routines.call(m, 0x5F00)


@pytest.mark.parametrize("line", ["CALL &C000", "RUN"])
def test_basic_call_stops_routine_waiting_without_time(stuck, line):
    """ROMなしのBASICのCALLから、時間を進めずに待ち続ける代替ROMルーチンへ入ると、CALLをやめて
    BASICに戻り(プログラムの中ならBREAKで、CONTで次から続く)、basic.stalledで知らせる"""
    from basic_diff import basic_machine, lcd, play

    addr = stuck
    m = basic_machine("1251")
    basic = m.basic
    assert basic is not None
    m.mem[0xC000:0xC003] = bytes([0x78, addr >> 8, addr & 0xFF])  # CALL addr
    steps: list[tuple[str, object]] = []
    if line == "RUN":
        steps += [("mode", "PRO"), ("wait", 1.5), ("type", "NEW\n")]
        steps += [("type", "10 CALL &C000\n"), ("type", "20 PRINT 7\n"), ("mode", "RUN")]
        steps += [("wait", 1.5)]
    play(m, [*steps, ("type", line + "\n"), ("wait", 1)])
    assert basic.stalled is not None and basic.stalled.name == "STUCK" and basic.notice is None
    if line == "RUN":
        assert lcd(m).strip() == "BREAK IN 10"
        play(m, [("type", "CONT\n"), ("wait", 1)])
        assert lcd(m).strip() == "7."
    else:
        assert lcd(m).strip() == ">"


def test_workbench_pauses_routine_waiting_without_time(stuck):
    """作業欄の実行が、時間を進めずに待ち続ける代替ROMルーチンへ入ると、入口で一時停止して知らせる"""
    from test_workbench import bench, run_until_stop

    addr = stuck
    m, b = bench()
    m.mem[0xC000:0xC004] = bytes([0x78, addr >> 8, addr & 0xFF, 0x37])  # CALL addr、RTN
    b.run(0xC000)
    run_until_stop(m, b, seconds=6)  # 1回の呼び出しごとにCLOCK // 200を数える
    assert b.state == "pause" and m.cpu.pc == addr
    assert "STUCK" in b.reason and "spend()" in b.reason


def test_outside_ram_guard_covers_all_but_ram():
    """RAMの外を止める番地の列は、RAMとそのミラーだけが0(PC-1255はミラーがある)"""
    for model in ("1251", "1255", "1245", "1261", "1350"):
        m = new_machine(model, rom=False)
        g = m.outside_ram()
        lo, hi = m.model.ram
        mirror = m.model.mirror
        for a in (0, lo - 1, lo, hi - 1, hi, 0xFFFF):
            inside = lo <= a < hi or bool(mirror and mirror[0] <= a < mirror[1])
            assert g[a] == (0 if inside else 1), (model, hex(a))
        if mirror:
            assert g[mirror[0]] == 0 and g[mirror[1] - 1] == 0


def test_app_tells_routine_waiting_without_time(stuck):
    """BASICのCALLが時間を進めない代替ROMルーチンでやめたら、アプリは名前を添えて知らせ、
    spend()で時間を進めるように注意を出す"""
    from helpers import make_app

    a = make_app(norom=True, frames=5)
    basic = a.m.basic
    assert basic is not None
    basic.stalled = routines.find("1251", stuck)
    a.frame()
    assert "STUCK" in a.status
    assert "spend()" in a.warning and basic.stalled is None
    a.close()


def test_bad_arguments_follow_language():
    """登録簿の誤りは、画面の言語で知らせる"""
    from sc61box import i18n

    i18n.set_language("en")
    try:
        calls = (
            lambda: routines.symbols("1500"),
            lambda: routines._keys(["Q"]),  # 比べるものの名前
        )
        for call in calls:
            with pytest.raises(ValueError) as e:
                call()
            assert not re.search(r"[぀-ヿ一-鿿]", str(e.value)), str(e.value)
    finally:
        i18n.set_language("ja")
