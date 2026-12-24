"""ウィンドウを出さずにアプリを数十フレーム動かす"""

import os
import re

import pygame
import pytest
from helpers import make_app, settle

from sc61box.lcdtext import lcd_text
from sc61box.overlay import ProgramMenu


def test_app_types_and_computes():
    app = make_app(frames=0)
    app.typer.add_text("12*3\n")
    for _ in range(90):
        app.frame()
    assert lcd_text(app.m).strip().startswith("36")
    for ch in "(+)":  # 記号はTEXTINPUTから入り、SHIFT付きの打鍵に直る
        app.handle(pygame.event.Event(pygame.TEXTINPUT, text=ch))
    first = app.typer.queue[0]
    assert isinstance(first, list) and first[0] == app.typer.LIVE and first[2:] == ["SHIFT"]
    for _ in range(30):
        app.frame()
    assert not app.typer.busy
    app.close()


def test_switch_knob_matches_label():
    """つまみの光る帯が、そのモードのラベルの段(マウスで選ぶ位置)に来ている"""
    import numpy as np
    from PIL import Image

    from sc61box import display

    # 本体の絵での、スイッチの溝のまんなかのxと、溝の中のyの範囲
    slots = {"1251": (1347, 88, 187), "1245": (1344, 81, 191)}
    for model, (cx, top, bottom) in slots.items():
        assets = display.asset_dir(model)
        lay = display.layout(model)
        x0, y0 = lay["switch_xy"]
        for mode, y in lay["switch_stops"]:
            im = Image.open(os.path.join(assets, f"switch_{mode}.png")).convert("L")
            col = im.crop((cx - x0 - 10, 0, cx - x0 + 10, im.height))
            rows = np.asarray(col, int).sum(axis=1).tolist()
            inside = range(top - y0, bottom - y0)  # 溝の中だけを見る
            ridge = y0 + max(inside, key=rows.__getitem__)
            assert abs(ridge - y) <= 8, (model, mode, ridge, y)


def test_shortcuts_and_popup():
    """Fキーを使わずに、⌘/Ctrlの組み合わせと、操作欄のメニュー、右クリックで操作できる"""
    app = make_app()
    m = app.m
    ev = pygame.event.Event

    def key(k, mod=pygame.KMOD_CTRL):
        app.handle(ev(pygame.KEYDOWN, key=k, mod=mod, unicode="", scancode=0))

    key(pygame.K_UP)
    assert m.mode == "PRO"
    key(pygame.K_DOWN, pygame.KMOD_LMETA)
    assert m.mode == "RUN"
    key(pygame.K_t)
    assert app.turbo == 2
    key(pygame.K_t, pygame.KMOD_CTRL | pygame.KMOD_SHIFT)
    key(pygame.K_t, pygame.KMOD_CTRL | pygame.KMOD_SHIFT)
    assert app.turbo == 0.5
    key(pygame.K_t)
    assert app.turbo == 1
    key(pygame.K_o)
    assert app.menu is not None
    key(pygame.K_ESCAPE, 0)
    assert app.menu is None
    app.frame()
    labels = [b[0] for b in app.bar.buttons]
    app.handle(ev(pygame.MOUSEBUTTONDOWN, button=1, pos=app.bar.rects[labels.index("本体")].center))
    app.frame()
    assert app.popup is not None and app.popup.kind == "machine"
    labels = [it[0] for it in app.popup_items()]
    i, rect = next((i, r) for i, r in app.popup.rows if labels[i] == "スイッチ PRO")
    app.handle(ev(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))
    assert app.popup is None and m.mode == "PRO"
    # メニューからプログラムを選んで読み込み、実行する
    app.handle(ev(pygame.MOUSEBUTTONDOWN, button=3, pos=(300, 100)))
    app.frame()
    assert app.popup.kind == "context"  # 右クリックは、よく使う操作だけ
    labels = [it[0] for it in app.popup_items()]
    rect = next(r for i, r in app.popup.rows if labels[i] == "プログラムの一覧…")
    app.handle(ev(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))
    assert app.popup is None and app.menu is not None  # プログラムの一覧が開く
    app.frame()
    titles = [p.title for p in app.menu.items]
    assert "もぐらたたき(PC-インタープリタ)" in titles
    # 見えている行のうち、選んでいない、この機種で動くもの(プログラムのフォルダの中身で並びが変わる)
    items = app.menu.items
    i, rect = next(
        (i, r) for i, r in app.menu.rows if i != app.menu.sel and items[i].runs_on(app.m.model.name)
    )
    app.handle(ev(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))  # 選ぶ
    assert app.menu is not None and app.menu.sel == i and not app.typer.busy
    app.handle(ev(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))  # もう一度押しても選ぶだけ
    assert app.menu is not None and not app.typer.busy
    run = next(r for act, r in app.menu.button_rects if act == "run")
    app.handle(ev(pygame.MOUSEBUTTONDOWN, button=1, pos=run.center))  # 「読み込んで実行」
    assert app.menu is None and app.typer.busy
    assert app.typer.queue or app.typer.cur  # RUNまで打つ
    app.close()


def test_menu_scrolls():
    """入りきらない一覧は、ホイールとPageDownで動き、選んでいる行は見える範囲に残る"""
    from sc61box import programs

    app = make_app()
    items = programs.scan() * 3
    rows = ProgramMenu.ROWS
    assert len(items) > rows
    app.menu = ProgramMenu(items)
    app.frame()
    app.handle(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=-2, flipped=False))
    assert app.menu.top == 2 and app.menu.sel == 2
    app.frame()
    assert app.menu.rows[0][0] == 2
    app.handle(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=-1000, flipped=False))
    assert app.menu.top == len(items) - rows
    app.handle(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=1000, flipped=False))
    assert app.menu.top == 0 and app.menu.sel == rows - 1  # 見える範囲の下端に残る
    app.menu.sel = 0
    app.handle(
        pygame.event.Event(pygame.KEYDOWN, key=pygame.K_PAGEDOWN, mod=0, unicode="", scancode=0)
    )
    assert app.menu.sel == rows and app.menu.top == 1
    app.frame()
    app.close()


def test_run_list_keys(tmp_path, monkeypatch):
    """一覧はEnterで読み込んで実行し、Shift+Enterでは読み込むだけ。Rで読み直せる"""
    from sc61box import basictext

    src = "10 WAIT 8:FOR I=1 TO 99:PRINT I:NEXT I\n"
    (tmp_path / "count.bas").write_text(src, encoding="utf-8")
    monkeypatch.setenv("SC61BOX_PROGRAMS", str(tmp_path))
    app = make_app()
    ev = pygame.event.Event

    def key(k, mod=0):
        app.handle(ev(pygame.KEYDOWN, key=k, mod=mod, unicode="", scancode=0))

    app.open_menu()
    key(pygame.K_r)
    assert app.menu is not None
    app.frame()
    app.menu.sel = next(i for i, p in enumerate(app.menu.items) if p.name == "count")
    key(pygame.K_RETURN)
    assert app.menu is None
    while app.typer.busy:
        app.frame()
    shown = set()
    for _ in range(120):
        app.frame()
        shown.add(lcd_text(app.m).strip())
    assert any(t[:1].isdigit() for t in shown), shown  # 数を出している
    # Shift+Enterは読み込むだけ(プログラムは入るが、動かさない)
    app.typer.add_text("NEW\n")
    settle(app)
    app.open_menu()
    app.menu.sel = next(i for i, p in enumerate(app.menu.items) if p.name == "count")
    key(pygame.K_RETURN, pygame.KMOD_SHIFT)
    settle(app)
    shown = set()
    for _ in range(120):
        app.frame()
        shown.add(lcd_text(app.m).strip())
    assert basictext.program_lines(app.m.mem)
    assert not any(t[:1].isdigit() for t in shown), shown  # 動いていない
    app.close()


def test_open_basic_and_hex_pair(tmp_path=None):
    """同じ名前の.basと.hexを組にして読み込み、#run:で実行できる"""
    import tempfile

    from sc61box import programs
    from sc61box.machine import CLOCK

    d = tmp_path or tempfile.mkdtemp()
    with open(os.path.join(d, "pair.hex"), "w", encoding="utf-8") as f:
        f.write("# title: 組の試験\nC300 0102 0304:0A\n")
    with open(os.path.join(d, "pair.bas"), "w", encoding="utf-8") as f:
        f.write('# run: RUN\n10 A=6*7\n20 PRINT "X";A\n')
    prog = programs.load_program(os.path.join(d, "pair.bas"))
    assert prog.title == "組の試験" and prog.kinds == "BASIC+HEX" and prog.size == 4
    app = make_app()
    app.typer.add_text("10 PRINT 1\n")  # 前のプログラムはNEWで消える
    settle(app)
    app.open_program(prog, run=True)
    settle(app)
    assert bytes(app.m.mem[0xC300:0xC304]) == bytes([1, 2, 3, 4])
    app.m.run(CLOCK)
    assert lcd_text(app.m).strip().startswith("X"), lcd_text(app.m)
    assert "42" in lcd_text(app.m)
    assert app.m.mode == "RUN"
    app.close()


def test_samples_load():
    """リポジトリのprograms/にある見本が読め、PROモードでLISTできる"""
    from sc61box import programs

    here = os.path.join(os.path.dirname(__file__), "..", "programs")
    items = programs.scan([here])
    assert {p.name for p in items} >= {"break", "ball", "mogura"}
    app = make_app()
    for prog in items:
        assert not prog.errors, prog.errors
        if not prog.runs_on("1251"):  # PC-1245用は読み込まないので、LISTでは確かめられない
            continue
        app.open_program(prog)
        settle(app)
        app.typer.add_mode("PRO")
        app.typer.add_text("LIST\n")
        settle(app)
        first = prog.basic.split("\n")[0]
        assert lcd_text(app.m).replace("?", " ").split()[0] == first.split()[0], (
            prog.name,
            lcd_text(app.m),
        )
        app.typer.add_mode("RUN")
    app.close()


def test_mogura_on_pc_interpreter():
    """もぐらたたき(# hex: でPC-インタープリタを読み込む)で、出た穴の数字キーを押すと得点が入る"""
    from sc61box import programs

    prog = programs.find("mogura")
    assert prog is not None
    assert prog.size == 976 and not prog.errors
    app = make_app()
    m = app.m
    app.open_program(prog, run=True)
    for _ in range(3000):
        app.frame()
        if app.typer.busy:
            continue
        c = m.mem[0xC688]  # 変数C(押すキーのコード。数字1〜6は41h〜46h)
        want: set[str] = {str(c - 0x40)} if 0x41 <= c <= 0x46 else set()
        m.held.difference_update(set("123456") - want)
        m.held.update(want)
        if m.mem[0xC69F] >= 2:  # 変数Z(得点)
            break
    assert m.mem[0xC69F] >= 2
    app.close()


def test_display_stays_on_while_computing():
    """samples/noise.bas: CALLで表示をオンにすると、計算中も表示が消えず、棒が伸びる"""
    from sc61box import programs

    app = make_app()
    m = app.m
    path = os.path.join(os.path.dirname(__file__), "samples", "noise.bas")
    prog = programs.load_program(path)
    app.open_program(prog, run=True)
    while app.typer.busy:
        app.frame()
    for _ in range(90):
        app.frame()
        assert m.display_on()
    assert m.mem[0xF87B] == 0x7F and m.mem[0xF878] == 0x7F
    app.close()


def test_breakout_in_machine_code():
    """見本break: easyとnormalの両方で、打ち出すとブロックが減り、BRKで戻って得点が読める"""
    for level, height in (("1", 3), ("2", 2)):
        _play_breakout(level, height)


BALL2 = 0xBF84  # break.asmの2個目の玉


def _play_breakout(level: str, height: int, model: str = "1251") -> None:
    from sc61box import programs

    app = make_app(model)
    m = app.m
    r = m.cpu.ram
    prog = programs.find("break", model)
    assert prog is not None and not prog.errors and prog.runs_on(model)
    start, field = (0xC000, 90) if model == "1251" else (0xC100, 75)
    app.open_program(prog, run=True)
    while app.typer.busy:
        app.frame()
    for _ in range(20):
        app.frame()
    assert "EASY" in lcd_text(m).replace("?", " "), lcd_text(m)
    app.typer.add_text(level)  # INPUTに難易度を答える。問いも答えも液晶に収まる
    while app.typer.busy:
        app.frame()
    for _ in range(5):
        app.frame()
    text = lcd_text(m)
    assert text.startswith("1") and level in text.split("NORMAL")[1], text
    app.typer.add_text("\n")
    while app.typer.busy:
        app.frame()
    for _ in range(90):
        app.frame()

    def column(x):  # 液晶の左からx列目の点(ビット0が上)
        return m.mem[0xF800 + x] if x < 60 else m.mem[0xF87B - (x - 60)]

    assert m.cpu.pc >= start and m.display_on()
    assert r[0x15] == height and bin(column(0)).count("1") == height  # パドルの高さ
    assert [column(field + i) for i in range(5)] == [0x1C, 0, 0x1C, 0, 0x1C]  # 残りの玉
    for _ in range(40):  # パドルは下の限りまで動く
        m.held.add("DOWN")
        app.frame()
    m.held.clear()
    app.frame()
    assert r[0x14] == 7 - height and column(0) >> 7 == 0
    m.held.add("SPC")
    for _ in range(5):
        app.frame()
    m.held.clear()

    first_hit = None
    seen_ball = False
    left0 = 42
    for _ in range(30 * 8):  # パドルを玉の段に合わせ続ける
        app.frame()
        bx, wall = r[0x10], r[0x16]
        # パドルと壁のあいだに見えるのは玉の1点だけ(書き直しの途中では、前の位置と
        # 新しい位置の2点が近くに見えることがある)
        lit = [x for x in range(2, wall - 1) for _ in range(bin(column(x)).count("1"))]
        dots = len(lit)
        if model == "1251" and m.mem[BALL2] != 0xFF:  # 点滅するブロックを壊して2個になった
            assert dots <= 4, lit
        else:
            assert dots <= 1 or (dots == 2 and lit[1] - lit[0] <= 3), lit
        seen_ball = seen_ball or dots == 1
        if first_hit is None and r[0x1C] < left0:
            first_hit = bx  # 最初にブロックが壊れたときの玉の位置は、壁の手前か中
            assert bx >= wall - 4, (bx, wall)  # 当たったあと同じコマで数歩戻る
        m.held.difference_update({"UP", "DOWN"})
        row = (r[0x11] - 16) // 32
        if row < r[0x14]:
            m.held.add("UP")
        elif row > r[0x14] + height - 1:
            m.held.add("DOWN")
    assert seen_ball and first_hit is not None
    assert r[0x1C] < 42  # 残りのブロック
    score = list(r[0x26:0x2B])
    assert sum(score) > 0
    m.held.clear()
    m.brk = True
    for _ in range(10):
        app.frame()
    m.brk = False
    for _ in range(30):
        app.frame()
    assert m.cpu.pc < 0xC000
    assert list(m.mem[0xC5F6:0xC5FB]) == score  # 変数は退避先に残る
    app.close()


def _start_breakout(app, level="2", model="1251"):
    from sc61box import programs

    app.open_program(programs.find("break", model), run=True)
    while app.typer.busy:
        app.frame()
    for _ in range(20):
        app.frame()
    app.typer.add_text(level + "\n")
    while app.typer.busy:
        app.frame()
    for _ in range(60):
        app.frame()


def _hex_rows(path):
    """.hexの各行の(番地, 注釈)。注釈には逆アセンブルした命令と、ラベルや説明が入っている"""
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            body, _, note = line.partition(";")
            words = body.split()
            if words and len(words[0]) == 4:
                rows.append((int(words[0], 16), note.strip()))
    return rows


def _hex_path(model, name):
    return os.path.join(os.path.dirname(__file__), "..", "programs", f"pc{model}", name)


def _break_label(model, name):
    rows = _hex_rows(_hex_path(model, "break.hex"))
    return next(a for a, note in rows if re.search(rf"(^|\s){name}:", note))


def _to_play(m, model="1251"):
    """フレームの頭(PLAY)まで進める。玉を置き直す前に呼ぶ"""
    play = _break_label(model, "PLAY")
    for _ in range(100_000):
        if m.cpu.pc == play:
            return
        m.cpu.step()
    raise AssertionError("PLAYに来ない")


def test_model_folders(tmp_path, monkeypatch):
    """プログラムのフォルダの直下はどの機種でも、pc1251/とpc1245/はその機種用。同じ名前でも別に並ぶ"""
    from sc61box import programs

    (tmp_path / "pc1245").mkdir()
    (tmp_path / "pc1251").mkdir()
    (tmp_path / "both.bas").write_text("10 PRINT 1\n", encoding="utf-8")
    (tmp_path / "pc1251" / "game.bas").write_text("# title: GAME\n10 PRINT 51\n", encoding="utf-8")
    (tmp_path / "pc1245" / "game.bas").write_text("# title: GAME\n10 PRINT 45\n", encoding="utf-8")
    (tmp_path / "pc1245" / "code.hex").write_text("C100 00\n", encoding="utf-8")
    (tmp_path / "pc1245" / "uses.bas").write_text(
        "# hex: code.hex\n10 CALL &C100\n", encoding="utf-8"
    )
    monkeypatch.setenv("SC61BOX_PROGRAMS", str(tmp_path))
    items = programs.scan([str(tmp_path)])
    assert sorted((p.name, p.model) for p in items) == [
        ("both", ""),
        ("game", "1245"),
        ("game", "1251"),
        ("uses", "1245"),
    ]
    for model in ("1251", "1245"):
        games = [p for p in programs.for_model(items, model) if p.title == "GAME"]
        assert [p.model for p in games] == [model]
        found = programs.find("game", model)
        assert found is not None and found.basic == f"10 PRINT {model[2:]}\n"
    other = programs.find("uses", "1251")
    assert other is not None and not other.runs_on("1251")  # pc1245/のものはPC-1245用
    uses = programs.find("uses", "1245")
    assert uses is not None
    assert uses.blocks == [(0xC100, b"\x00")] and not uses.errors


def test_shared_programs_at_top(tmp_path):
    """直下に# model:で機種を並べたものは、その機種の一覧に出る。機種のフォルダに同じ名前の
    ものがあれば、その機種ではフォルダのものだけが出る"""
    from sc61box import programs

    (tmp_path / "pc1261").mkdir()
    (tmp_path / "game.bas").write_text(
        "# title: GAME\n# model: 1251,1245,1261\n10 PRINT 0\n", encoding="utf-8"
    )
    (tmp_path / "pc1261" / "game.bas").write_text("# title: GAME\n10 PRINT 61\n", encoding="utf-8")
    items = programs.scan([str(tmp_path)])
    for model, text in (("1251", "0"), ("1245", "0"), ("1261", "61"), ("1262", "61")):
        games = [p for p in programs.for_model(items, model) if p.title == "GAME"]
        assert [p.basic for p in games] == [f"10 PRINT {text}\n"]
    assert not [p for p in programs.for_model(items, "1350") if p.title == "GAME"]


def test_bundled_programs_follow_layout():
    """機種のフォルダの見本には# model:がなく、直下で番地を使う見本には機種が2つ以上ある"""
    from sc61box import programs

    here = os.path.join(os.path.dirname(__file__), "..", "programs")
    for p in programs.scan([here]):
        folder = programs.folder_model(p.paths[0])
        named = [m for m in p.model.replace(" ", ",").split(",") if m]
        if folder:
            assert p.model == folder, p.paths[0]
        elif p.addresses:
            assert len(named) >= 2, p.paths[0]


def test_helper_dumps_hidden(tmp_path):
    """# hex:や# after:で使われるだけのダンプは一覧に出さず、大きさは使う側に出る"""
    from sc61box import programs

    (tmp_path / "game.bas").write_text("# after: game-ml.hex\n10 DIM A$(9)\n", encoding="utf-8")
    (tmp_path / "game-ml.hex").write_text("C530 00 01 02\n", encoding="utf-8")
    (tmp_path / "solo.hex").write_text("C100 00\n", encoding="utf-8")
    items = programs.scan([str(tmp_path)])
    assert sorted(p.name for p in items) == ["game", "solo"]
    game = next(p for p in items if p.name == "game")
    assert game.kinds == "BASIC+HEX" and game.size == 3
    here = os.path.join(os.path.dirname(__file__), "..", "programs")
    names = {p.name for p in programs.scan([here])}
    assert {"ball", "mogura"} <= names  # BASICと組のダンプは、ほかから使われていても出る


def test_yasm_dump():
    """YASM61860の16進ダンプを.hexとして読める(行の途中から始まる所は空白で埋めてある)"""
    from sc61box import programs

    # ORG &C103に01〜0B、ORG &C200にAA BBを置いたときの出力
    text = "\n\nc100 :          01 02 03 04 05 : 0f\nc108 : 06 07 08 09 0a 0b \n\nc200 : aa bb "
    blocks, errors = programs.parse_hex(text)
    assert not errors
    assert blocks == [
        (0xC103, bytes([1, 2, 3, 4, 5])),
        (0xC108, bytes(range(6, 12))),
        (0xC200, bytes([0xAA, 0xBB])),
    ]
    # 番地のあとに空白、行末に「:チェックサム」の形も今までどおり読める
    assert programs.parse_hex("C200 04F1F9:EE\nC208: 01 02")[0] == [
        (0xC200, bytes([0x04, 0xF1, 0xF9])),
        (0xC208, bytes([1, 2])),
    ]


def test_bin_link(tmp_path):
    """# bin: で.binを番地を添えて読み込む。# after: でも使える。番地がなければエラー"""
    from sc61box import programs
    from sc61box.app import export_program

    (tmp_path / "code.bin").write_bytes(bytes([0x12, 0x34, 0x56]))
    (tmp_path / "late.bin").write_bytes(bytes([0x9A]))
    (tmp_path / "game.bas").write_text(
        "# bin: code.bin &C300\n# after: late.bin 0xC400\n10 CALL &C300\n", encoding="utf-8"
    )
    (tmp_path / "noaddr.bas").write_text("# bin: code.bin\n10 END\n", encoding="utf-8")
    (tmp_path / "over.bas").write_text("# bin: code.bin &FFFE\n10 END\n", encoding="utf-8")
    items = programs.scan([str(tmp_path)])
    assert sorted(p.name for p in items) == ["game", "noaddr", "over"]  # .binは一覧に出ない
    game = next(p for p in items if p.name == "game")
    assert not game.errors
    assert game.blocks == [(0xC300, bytes([0x12, 0x34, 0x56]))]
    assert game.after == [(0xC400, bytes([0x9A]))]
    assert game.kinds == "BASIC+HEX" and game.size == 4
    noaddr = next(p for p in items if p.name == "noaddr")
    assert not noaddr.blocks and any("番地がありません" in e for e in noaddr.errors)
    over = next(p for p in items if p.name == "over")
    assert not over.blocks and any("&FFFFを越えます" in e for e in over.errors)

    # 読み込んで動かすと、RAMに書かれる
    app = make_app("1251")
    app.open_program(game, run=False)
    settle(app)
    assert bytes(app.m.mem[0xC300:0xC303]) == bytes([0x12, 0x34, 0x56])
    # BASICを書き出すと、# bin:・# after:もそのまま残る
    path = export_program(app.m, str(tmp_path / "out"), game)
    assert path is not None
    text = open(path, encoding="utf-8").read()
    assert "# bin: code.bin &C300" in text and "# after: late.bin &C400" in text


def test_ball_runs():
    """弾むボールは、どちらの機種でも液晶の全幅を弾んで進み、BRKでBASICへ戻る"""
    from sc61box import programs

    for model, org in (("1251", 0xC000), ("1245", 0xC100)):
        app = make_app(model)
        m = app.m
        prog = programs.find("ball", model)
        assert prog is not None
        app.open_program(prog, run=True)
        while app.typer.busy:
            app.frame()
        frames = set()
        visited = set()
        for _ in range(600):
            app.frame()
            cols = m.columns()
            frames.add(tuple(cols))
            cells = {i // 5 for i, c in enumerate(cols) if c}
            assert len(cells) <= 1, (model, sorted(cells))  # 区切りをまたがない
            visited |= cells
        assert max(visited) == len(m.columns()) // 5 - 1, (
            model,
            sorted(visited),
        )  # 右端の桁まで行く
        assert len(frames) > 10, model  # 絵を替えながら右へ進む
        squash = (0x40, 0x60, 0x60, 0x60, 0x40)
        assert any(f[i : i + 5] == squash for f in frames for i in range(0, len(f), 5)), (
            model
        )  # 地面でひしゃげる
        for shape in ((0x38, 0x7C, 0x38, 0, 0), (0, 0, 0x1C, 0x3E, 0x1C)):
            assert any(f[i : i + 5] == shape for f in frames for i in range(0, len(f), 5)), (
                model,
                shape,
            )  # 着地の前後の縦長は左右に寄せて、斜めに出入りする
        m.brk = True
        for _ in range(10):
            app.frame()
        m.brk = False
        for _ in range(10):
            app.frame()
        assert not org <= m.cpu.pc < org + 0x100, (model, hex(m.cpu.pc))  # マシン語から戻った
        app.close()


def test_breakout_every_row():
    """どの段のブロックも壊せて、玉もその段に描かれる"""
    for model in ("1251", "1245"):
        app = make_app(model)
        m = app.m
        r = m.cpu.ram
        _start_breakout(app, model=model)
        m.held.add("SPC")
        for _ in range(3):
            app.frame()
        m.held.clear()
        for row in range(7):
            wall = r[0x16]
            r[0x20:0x26] = bytes([0x7F] * 6)
            r[0x1C] = 42
            _to_play(m, model)
            r[0x10:0x14] = bytes([wall - 3, 32 * row + 36, 1, 4])
            for _ in range(4):
                app.frame()
                if r[0x20] != 0x7F:
                    break
            assert r[0x20] == 0x7F & ~(1 << row), (model, row, hex(r[0x20]))
        _to_play(m, model)
        r[0x10:0x14] = bytes([20, 36, 1, 0])  # 一番上の段を横に進む玉
        app.frame()
        app.frame()
        _to_play(m, model)  # フレームの途中だと、玉の位置は進んでいても描く前のことがある
        x = r[0x10]
        column = m.mem[0xF800 + x]
        assert column & 1 and not column & 0x7E, (model, x, hex(column))
        app.close()


def test_breakout_second_ball():
    """PC-1251版: 点滅するブロックを壊すと玉が2個になり、片方を落としても玉は減らない"""
    app = make_app()
    m = app.m
    r = m.cpu.ram
    _start_breakout(app)

    def column(x):
        return m.mem[0xF800 + x] if x < 60 else m.mem[0xF87B - (x - 60)]

    wall = r[0x16]
    assert (r[0x2E], r[0x2F]) == (0x21, 8)  # 1面は2本目の4段目
    seen = set()
    for _ in range(16):
        app.frame()
        seen.add(column(wall + 6) & 8)
    assert seen == {0, 8}  # 点滅している
    m.held.add("SPC")
    for _ in range(3):
        app.frame()
    m.held.clear()
    _to_play(m)
    r[0x20] = 0  # 1本目をなくし、玉を2本目の4段目へ向ける
    r[0x1C] = 35
    r[0x10:0x14] = bytes([wall + 2, 4 * 32, 1, 4])
    for _ in range(10):
        app.frame()
    assert r[0x2E] == 0 and m.mem[BALL2] != 0xFF
    most = 0
    for _ in range(30):  # 壁の手前に2個とも見えるときがある
        app.frame()
        most = max(most, len([x for x in range(2, r[0x16] - 1) if column(x)]))
    assert most >= 2
    lives = r[0x18]
    _to_play(m)
    m.mem[BALL2 : BALL2 + 4] = bytes([20, 100, 1, 4])  # 2個目は空いたところを右へ
    r[0x10:0x14] = bytes([2, 7 * 32, 0xFF, 4])  # 1個目をパドルの下へ落とす
    r[0x14] = 0
    for _ in range(10):
        app.frame()
    assert r[0x18] == lives and r[0x10] != 0xFF and m.mem[BALL2] == 0xFF
    app.close()


def test_grid_disappears_when_power_is_off():
    """消灯ドットの薄い格子は電源が入っているときだけ見え、OFFにすると消える"""
    app = make_app()
    for _ in range(30):
        app.frame()
    assert app.m.power and app.panel.grid_level > 0.9
    app.set_switch_from(dict(app.sw_stops)["OFF"])
    for _ in range(60):
        app.frame()
    assert not app.m.power and app.panel.grid_level == 0.0
    app.close()


def test_sound_has_no_gaps_between_frames():
    """1フレーム(CLOCK/30サイクル)ずつ音を作っても、1秒でちょうどRATE個のサンプルになる"""
    from sc61box.audio import RATE, Buzzer
    from sc61box.machine import CLOCK

    b = Buzzer()
    per = CLOCK // 30
    events = [(t, 5 if (t // 48) % 2 else 4) for t in range(0, CLOCK, 48)]  # 2kHz
    n = 0
    for c in range(0, CLOCK, per):
        n += len(b.render([e for e in events if c <= e[0] < c + per], c, c + per)) // 2
    assert abs(n - RATE) <= 1


@pytest.mark.parametrize("model", ["1251", "1261"])
def test_export_option_reads_rom_less_ram(model, tmp_path, monkeypatch):
    """--norom(またはROMがないとき)の--exportは、ROMなしで起動したときに保存するRAMから
    書き出す(ROMで動かしたときのRAMのファイルは見ない)"""
    from typer.testing import CliRunner

    from sc61box import app as app_module
    from sc61box import cli, paths

    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(paths, "DATA_DIR", str(data))
    monkeypatch.setattr(paths, "old_data_dir", lambda: None)
    monkeypatch.setattr(app_module, "STATE_DIR", str(data))
    app = make_app(model=model, norom=True)
    app.typer.add_mode("PRO")
    app.typer.add_text('NEW\n10 PRINT "NOROM"\n')
    settle(app)
    app.m.save_ram(app_module.ram_file(model, 0, norom=True))
    app.close()
    out = tmp_path / "out"
    result = CliRunner().invoke(cli.make_cli(), ["--model", model, "--norom", "--export", str(out)])
    assert result.exit_code == 0, result.output
    path = result.output.strip().splitlines()[-1]
    assert '10 PRINT "NOROM"' in open(path, encoding="utf-8").read()


@pytest.mark.parametrize(
    ("model", "addr"), [("1251", 0xC200), ("1245", 0xC200), ("1261", 0x5800), ("1350", 0x6800)]
)
def test_reset_stops_runaway_and_keeps_program(model, addr):
    """ROM使用時に裏のRESETボタンを押すと、CALLで入って抜けないマシン語も止まってBASICに戻り、
    プログラムと変数は残る"""
    from conftest import HAVE_ROM, HAVE_ROM_1245, HAVE_ROM_1260, HAVE_ROM_1350

    from sc61box import basictext

    have = {"1251": HAVE_ROM, "1245": HAVE_ROM_1245, "1261": HAVE_ROM_1260, "1350": HAVE_ROM_1350}
    if not have[model]:
        pytest.skip("ROMがない")
    app = make_app(model=model, frames=90)
    m = app.m
    pro, run = (["MODE"], ["MODE"]) if model == "1350" else (None, None)
    if pro:
        app.typer.add_keys([pro])
    else:
        app.typer.add_mode("PRO")
    app.typer.add_text("NEW\n10 A=7\n")
    settle(app)
    if run:
        app.typer.add_keys([run])
    else:
        app.typer.add_mode("RUN")
    app.typer.add_text("B=5\n")
    settle(app)
    m.mem[addr : addr + 3] = bytes([0x79, addr >> 8, addr & 0xFF])  # JP addr(抜けない)
    app.typer.add_text(f"CALL &{addr:04X}\n")
    settle(app)
    for _ in range(30):
        app.frame()
    assert addr <= m.cpu.pc < addr + 3
    app.press_reset()
    for _ in range(90):
        app.frame()
    assert not addr <= m.cpu.pc < addr + 3
    lines = basictext.program_lines(m.mem, m.program_start(), model in ("1261", "1350"))
    assert [n for n, _ in lines] == [10]
    app.typer.add_text("B\n")
    settle(app)
    for _ in range(20):
        app.frame()
    assert "5" in lcd_text(m)
    app.close()


def test_export_basic_round_trip(tmp_path=None):
    """RAMのプログラムを.basに書き出し、打ち込み直すと同じ中間コードになる"""
    import tempfile

    from sc61box import basictext, programs
    from sc61box.app import export_program

    d = str(tmp_path or tempfile.mkdtemp())
    app = make_app()
    m = app.m
    src = (
        '5 REM !"#$%&()*+,-./:;<=>?@^\n'
        "10 A=1E3:B$=CHR$ 65+STR$ (2):C=&1F:IF A>=1 AND B<>2 THEN 5\n"
        '999 IF A<=B LET D=-1.5E-2:PRINT USING "###";A:INPUT "X";X\n'
    )
    app.typer.add_mode("PRO")
    app.typer.add_text("NEW\n" + src)
    settle(app)
    before = basictext.program_lines(m.mem)
    assert [n for n, _ in before] == [5, 10, 999]
    prog = programs.find("break")
    path = export_program(m, d, prog)
    assert path is not None and os.path.basename(path).startswith("break-")
    assert os.path.basename(os.path.dirname(path)) == "pc1251"  # 機種用のフォルダに書く
    text = open(path, encoding="utf-8").read()
    assert "# hex: break.hex" in text
    assert "10 A=1E3:B$=CHR$ 65+STR$ (2):C=&1F:IF A>=1 AND B<>2 THEN 5" in text
    again = programs.load_program(path)
    assert again.blocks  # 組になっていたダンプも読まれる
    app.typer.add_mode("PRO")
    app.typer.add_text("NEW\n" + again.basic)
    settle(app)
    assert basictext.program_lines(m.mem) == before
    app.typer.add_text("NEW\n")
    settle(app)
    assert export_program(m, d) is None
    app.close()


def test_fast_typing_is_not_dropped():
    """パソコンのキーを速く打っても(1フレームで押して離す、離す前に次を押す)取りこぼさない"""
    app = make_app()
    app.set_mode("PRO")
    for _ in range(20):
        app.frame()
    ev = pygame.event.Event
    text = "ABCDEFGHJKLMN"
    for i, ch in enumerate(text):
        k = getattr(pygame, "K_" + ch.lower())
        app.handle(ev(pygame.KEYDOWN, key=k, mod=0, unicode="", scancode=0))
        if i:  # 前のキーは、次のキーを押してから離す
            prev = getattr(pygame, "K_" + text[i - 1].lower())
            app.handle(ev(pygame.KEYUP, key=prev, mod=0, unicode="", scancode=0))
        for _ in range(3):  # 毎秒10打鍵
            app.frame()
    last = getattr(pygame, "K_" + text[-1].lower())
    app.handle(ev(pygame.KEYUP, key=last, mod=0, unicode="", scancode=0))
    for _ in range(60):
        app.frame()
    assert lcd_text(app.m).replace("?", " ").strip() == text, lcd_text(app.m)
    # ゆっくり長く押しても(0.3秒)、1字だけ入る
    app.handle(ev(pygame.KEYDOWN, key=pygame.K_z, mod=0, unicode="", scancode=0))
    for _ in range(9):
        app.frame()
    app.handle(ev(pygame.KEYUP, key=pygame.K_z, mod=0, unicode="", scancode=0))
    for _ in range(30):
        app.frame()
    assert lcd_text(app.m).replace("?", " ").strip() == text + "Z", lcd_text(app.m)
    # Backspaceを続けて押しても(1秒に2〜3回)、押した数だけ消える
    for _ in range(4):
        app.handle(ev(pygame.KEYDOWN, key=pygame.K_BACKSPACE, mod=0, unicode="", scancode=0))
        app.handle(ev(pygame.KEYUP, key=pygame.K_BACKSPACE, mod=0, unicode="", scancode=0))
        for _ in range(12):
            app.frame()
    for _ in range(90):
        app.frame()
    assert lcd_text(app.m).replace("?", " ").strip() == (text + "Z")[:-4], lcd_text(app.m)
    # 連打しすぎた分は捨て、あとから遅れて流れてこない
    for ch in "QWERTYUIOPQWERTYUIOP":
        k = getattr(pygame, "K_" + ch.lower())
        app.handle(ev(pygame.KEYDOWN, key=k, mod=0, unicode="", scancode=0))
        app.handle(ev(pygame.KEYUP, key=k, mod=0, unicode="", scancode=0))
        app.frame()
    for _ in range(30):  # 最後に押してから1秒
        app.frame()
    settled = lcd_text(app.m)
    assert not app.typer.busy
    for _ in range(60):
        app.frame()
    assert lcd_text(app.m) == settled
    app.close()


if __name__ == "__main__":
    test_app_types_and_computes()
    test_switch_knob_matches_label()
    test_shortcuts_and_popup()
    test_open_basic_and_hex_pair()
    test_samples_load()
    test_mogura_on_pc_interpreter()
    test_display_stays_on_while_computing()
    test_breakout_in_machine_code()
    test_grid_disappears_when_power_is_off()
    test_sound_has_no_gaps_between_frames()
    test_export_basic_round_trip()
    test_fast_typing_is_not_dropped()
    print("ok")


def test_arrows_of_program():
    """# arrows: 8246 のあるプログラムを読み込むと矢印キーが数字キーになり、ないプログラムを
    読み込むと前の設定に戻る。自分で切り替えたあとは戻さない"""
    from sc61box import programs

    app = make_app()
    game = programs.Program("game", basic="10 END", arrows=True)
    plain = programs.Program("plain", basic="10 END")
    for before in (False, True):
        app.numpad_arrows = before
        app.open_program(game)
        app.open_program(game)
        assert app.numpad_arrows
        app.open_program(plain)
        assert app.numpad_arrows is before
    app.numpad_arrows = False
    app.open_program(game)
    app.undo_loading()
    assert not app.numpad_arrows
    app.open_program(game)
    app.toggle_arrows()
    app.open_program(plain)
    assert not app.numpad_arrows
    app.open_program(game)
    app._set_prog_info(None)
    assert not app.numpad_arrows


def test_arrows_directive(tmp_path):
    """# arrows: は8246だけを受けつけ、書き出しと状態の保存でも残る"""
    from sc61box import programs

    for value, want in (("8246", True), ("", False), ("wasd", False)):
        path = tmp_path / "game.bas"
        path.write_text(f"# arrows: {value}\n10 END\n", encoding="utf-8")
        prog = programs.load_program(str(path))
        assert prog.arrows is want and not prog.errors
        assert ("# arrows: 8246" in programs.header_lines(prog)) is want
        saved = programs.to_state(prog)
        back = programs.from_state(saved)
        assert back is not None and back.arrows is want
        del saved["arrows"]
        back = programs.from_state(saved)
        assert back is not None and not back.arrows


def test_arrows_as_numpad():
    """⌘K(Ctrl+K)で矢印キーが数字キーの8・2・4・6になり、もう一度で戻る"""
    app = make_app()
    ev = pygame.event.Event
    app.key_down(ev(pygame.KEYDOWN, key=pygame.K_k, mod=pygame.KMOD_CTRL))
    assert app.numpad_arrows
    for key, name in ((pygame.K_UP, "8"), (pygame.K_LEFT, "4")):
        app.key_down(ev(pygame.KEYDOWN, key=key, mod=0))
        last = app.typer.queue[-1]
        assert isinstance(last, list) and last[2:] == [name]
        app.key_up(ev(pygame.KEYUP, key=key, mod=0))
        assert name not in app.typer.physical
    app.key_down(ev(pygame.KEYDOWN, key=pygame.K_F7, mod=0))
    assert not app.numpad_arrows
    app.key_down(ev(pygame.KEYDOWN, key=pygame.K_DOWN, mod=0))
    last = app.typer.queue[-1]
    assert isinstance(last, list) and last[2:] == ["DOWN"]
    app.close()


def test_symbol_shadow_cleared():
    """表示記号が消えると、その影も残らない"""
    from sc61box import display

    app = make_app()
    p = app.panel
    x0, y0 = p.mat_x, p.ann_y
    box = pygame.Rect(x0, y0, p.mat_w, p.mat_y - 4 - y0)  # ドットの面の上まで
    off = p.draw([0] * p.w, set(), True, "RUN")
    for _ in range(30):
        off = p.draw([0] * p.w, set(), True, "RUN")
    before = pygame.image.tobytes(off.subsurface(box.move(display.MARGIN, display.MARGIN)), "RGB")
    for _ in range(30):
        p.draw([0] * p.w, set(p.symbols), True, "RUN")
    for _ in range(60):
        off = p.draw([0] * p.w, set(), True, "RUN")
    after = pygame.image.tobytes(off.subsurface(box.move(display.MARGIN, display.MARGIN)), "RGB")
    assert before == after
    app.close()


def test_power_on_is_silent():
    """スイッチを入れてもブザーは鳴らない"""
    app = make_app()
    m = app.m
    stops = dict(app.sw_stops)
    app.set_switch_from(stops["OFF"])
    for _ in range(30):
        app.frame()
    m.sound_events.clear()
    app.set_switch_from(stops["RUN"])
    events = []
    for _ in range(45):
        events += m.sound_events
        app.frame()
    events += m.sound_events
    assert m.power and not events, events
    app.close()


def test_help_closes_on_input():
    """最初に出るキーの説明は、キーを押すかクリックすると消える。⌘/では出し入れできる"""
    ev = pygame.event.Event
    app = make_app()
    app.help = 100
    app.handle(ev(pygame.KEYDOWN, key=pygame.K_a, mod=0, unicode="a", scancode=0))
    assert app.help == 0
    app.help = 100
    app.handle(ev(pygame.MOUSEBUTTONDOWN, button=1, pos=(5, 5)))
    assert app.help == 0
    app.handle(ev(pygame.KEYDOWN, key=pygame.K_SLASH, mod=pygame.KMOD_CTRL, unicode="", scancode=0))
    assert app.help > 0
    app.handle(ev(pygame.KEYDOWN, key=pygame.K_SLASH, mod=pygame.KMOD_CTRL, unicode="", scancode=0))
    assert app.help == 0
    app.close()


class _Speaker:
    """音の出力先の代わりに、渡されたサンプルをためる(無音のフレームは空)"""

    keep_silent = False

    def __init__(self) -> None:
        self.pcm: list[bytes] = []

    def level(self) -> int:
        from sc61box.audio import TARGET

        return TARGET

    def push(self, pcm: bytes) -> None:
        self.pcm.append(pcm)

    def clear(self) -> None:
        pass

    def close(self) -> None:
        pass


def _capture(app) -> list[bytes]:
    app.speaker = _Speaker()
    return app.speaker.pcm


def test_power_on_pcm_is_quiet():
    """起動したときと、スイッチを切って入れ直したときに、作った音のサンプルがほぼ0のまま"""
    from array import array

    app = make_app()  # 起動の最初のフレームから録る
    pcm = _capture(app)
    stops = dict(app.sw_stops)

    def frames(n):
        for _ in range(n):
            app.frame()

    app.buzzer = type(app.buzzer)()
    frames(40)
    app.set_switch_from(stops["OFF"])
    frames(30)
    app.set_switch_from(stops["RUN"])
    frames(45)
    peak = max((max(map(abs, array("h", p))) for p in pcm if p), default=0)
    assert peak < 100, peak
    app.close()


def test_sound_at_other_speeds():
    """1倍以外でも音が出る。サンプルの数は実時間ぶんのまま、音の高さが倍率だけ変わる"""
    from array import array
    from itertools import pairwise

    from sc61box.app import FPS
    from sc61box.audio import RATE

    for speed in (2, 0.5):
        app = make_app()
        app.typer.add_text("BEEP 3")
        settle(app, 200)
        pcm = _capture(app)
        app.turbo = speed
        app.m.held.add("ENTER")
        for _ in range(4):
            app.frame()
        app.m.held.clear()
        for _ in range(30):
            app.frame()
        assert len(pcm) == 34
        sound = [array("h", p) for p in pcm if p]
        assert sound, speed
        # 1フレームごとの数は命令の切れ目で少し揺れるので、合計で比べる
        total = sum(map(len, sound))
        assert abs(total / (len(sound) * RATE / FPS) - 1) < 0.02, (speed, total)

        # 鳴りっぱなしのフレームで、符号の変わり目から高さを数える(BEEPは4kHz)
        def sounding(a):
            return all(max(map(abs, a[i : i + 40])) > 1000 for i in range(0, len(a) - 40, 40))

        loud = [a for a in sound if sounding(a)]
        assert loud, speed
        crossings = sum(sum(1 for x, y in pairwise(a) if (x < 0) != (y < 0)) for a in loud)
        hz = crossings / 2 / (sum(map(len, loud)) / RATE)
        assert abs(hz / (4000 * speed) - 1) < 0.1, (speed, hz)
        app.close()


def test_tape_round_trip(tmp_path):
    """ROMのCSAVEで作ったwavを、別の本体でCLOAD・CLOAD Mすると元と同じになる"""
    from sc61box import basictext, programs, tape
    from sc61box.machine import CLOCK, PC1251

    prog = programs.find("break", "1251")
    assert prog is not None
    files = tape.program_wavs(prog, "1251", str(tmp_path))
    assert [os.path.basename(p) for p, _ in files] == ["break.wav", "break-m.wav"]
    assert [c for _, c in files] == ['CLOAD "BREAK"', 'CLOAD M "BREAK"']
    m = PC1251()
    m.run(CLOCK)
    for path, command in files:
        m.tape = tape.TapeIn(path)
        tape._type(m, command + "\n")
        while not m.tape.done(m.cpu.cycles):
            m.run(CLOCK)
        m.run(CLOCK)
    loaded = basictext.program_text(m.mem)
    assert loaded.replace(" ", "") == prog.basic.replace(" ", "")  # 空白は書き出しの都合で違う
    for addr, data in prog.blocks:
        assert bytes(m.mem[addr : addr + len(data)]) == data, hex(addr)


def test_csave_writes_wav(tmp_path, monkeypatch):
    """画面でCSAVEするとプログラムのフォルダにwavができ、別の本体でCLOADすると元に戻る。BEEPはwavにしない"""
    from sc61box import basictext, tape
    from sc61box.machine import CLOCK, PC1251

    monkeypatch.setenv("SC61BOX_PROGRAMS", str(tmp_path))
    app = make_app()
    app.turbo = 8
    app.typer.add_text("BEEP 3\n")
    settle(app)
    for _ in range(120):
        app.frame()
    assert not list(tmp_path.glob("*.wav"))  # BEEPはテープの音ではない
    app.typer.add_mode("PRO")
    app.typer.add_text('NEW\n10 PRINT "HI"\n20 END\n')
    app.typer.add_mode("RUN")
    app.typer.add_text('CSAVE "HI"\n')
    settle(app)
    for _ in range(600):
        app.frame()
        if list(tmp_path.glob("tape-*.wav")):
            break
    wavs = list(tmp_path.glob("tape-*.wav"))
    assert len(wavs) == 1, wavs
    app.close()
    m = PC1251()
    m.run(CLOCK)
    m.tape = tape.TapeIn(str(wavs[0]))
    tape._type(m, 'CLOAD "HI"\n')
    while not m.tape.done(m.cpu.cycles):
        m.run(CLOCK)
    m.run(CLOCK)
    assert basictext.program_text(m.mem).replace(" ", "") == '10PRINT"HI"\n20END\n'


def test_timer_flags():
    """TESTのタイマのフラグは2msごと・512msごとに立ち、読むと消える。置いておくと約11分で電源が切れる"""
    from sc61box.machine import CLOCK, PC1251, TICK_2MS

    m = PC1251()
    m.run(CLOCK)
    m.halted = True  # ROMに読まれないよう、時間だけ進める
    m.t2ms = m.t512 = 0
    m.t2, m.t512cnt = TICK_2MS - 1, 254
    m.run(1)  # 2ms(255回目)。512msはまだ
    assert m.test(0x03) == 0x02 and m.test(0x02) == 0  # 2回目は消えている
    m.halted = True
    m.t2 = TICK_2MS - 1
    m.run(1)  # 256回目で512ms
    assert m.test(0x01) == 0x01 and m.test(0x01) == 0
    m = PC1251()
    seconds = 0
    while m.power and seconds < 900:
        m.run(CLOCK)
        seconds += 1
    assert 600 < seconds < 720, seconds


def test_version():
    """--versionでpyproject.tomlの版を出して終わる"""
    from typer.testing import CliRunner

    from sc61box.cli import make_cli

    with open(
        os.path.join(os.path.dirname(__file__), "..", "pyproject.toml"), encoding="utf-8"
    ) as f:
        found = re.search(r'^version = "(.+)"', f.read(), re.M)
    assert found is not None
    want = found.group(1)
    result = CliRunner().invoke(make_cli(), ["--version"])
    assert result.exit_code == 0 and result.output.strip() == f"sc61box {want}"


def test_lcd_ram_mirrors():
    """液晶RAM(F800-F8FF)は、F900-FFFFの各256バイトにも見える。PC-1245ではE800-EFFFにも"""
    from sc61box.machine import PC1251

    for model in ("1251", "1245"):
        m = PC1251(cpu_rom=bytes(0x2000), bas_rom=bytes(0x4000), model=model)
        for page in (0xF900, 0xFF00, 0xE800, 0xEF00):
            m.write(page + 0x23, 0x5A)
            mirrored = page >= 0xF900 or model == "1245"
            assert (m.read(0xF823) == 0x5A) == mirrored, (model, hex(page))
            assert (m.read(page + 0x23) == 0x5A) == mirrored, (model, hex(page))
            m.write(0xF823, 0)
        assert m.read(0xE7FF) == 0 and m.read(0xF000) == 0


def _queue_run(fps: float, clock: float, jitter_ms: float, seconds: float = 60) -> tuple[int, int]:
    """SoundQueueにフレームごとにサンプルを積み、装置が512サンプルずつ取っていく様子をまねる。
    clockは装置の時計の速さの比。(音が切れた回数, 積まずに捨てた回数)を返す"""
    import random

    from sc61box import audio

    class FakeSDL:
        def __init__(self):
            self.queued = 0  # バイト

        def SDL_GetQueuedAudioSize(self, dev):
            return self.queued

        def SDL_QueueAudio(self, dev, data, n):
            self.queued += n

    q = object.__new__(audio.SoundQueue)
    q.sdl, q.dev, q.underruns, q.started = FakeSDL(), 1, 0, False  # pyrefly: ignore
    rnd = random.Random(1)
    t_frame, t_dev, gaps, dropped = 0.0, 0.0, 0, 0
    step = 512 / (audio.RATE * clock)
    while t_frame < seconds:
        while t_dev <= t_frame:  # 装置が取る
            need = 512 * 2
            if q.sdl.queued < need and t_dev > 1:
                gaps += 1
            q.sdl.queued = max(0, q.sdl.queued - need)
            t_dev += step
        n = round(audio.FRAME_SAMPLES * audio.speed_adjust(q.level()))  # 進めたサイクルに比例
        before = q.sdl.queued
        q.push(bytes(2 * n))
        dropped += q.sdl.queued == before and t_frame > 1
        dt = 1 / fps + rnd.gauss(0, jitter_ms / 1000)
        if rnd.random() < 0.01:
            dt += 0.04  # ときどき40ms遅れるフレーム
        t_frame += max(0.0, dt)
    return gaps, dropped


def test_sound_queue_keeps_up():
    """フレームの速さが揺れても、ときどき40ms遅れても、装置の時計とずれても、キューが
    尽きず、あふれもしない"""
    for fps in (29.9, 30.0, 30.3):
        for clock in (0.995, 1.0, 1.005):
            gaps, dropped = _queue_run(fps, clock, jitter_ms=2)
            assert (gaps, dropped) == (0, 0), (fps, clock, gaps, dropped)


def test_recording_without_ffmpeg(tmp_path, monkeypatch):
    """ffmpegがなければ、録画を始めずに知らせるだけで、エミュレータは止まらない"""
    import imageio_ffmpeg

    from sc61box import recorder

    def missing():
        raise RuntimeError("No ffmpeg exe could be found.")

    monkeypatch.setenv("SC61BOX_PROGRAMS", str(tmp_path))
    monkeypatch.setattr(recorder.shutil, "which", lambda name: None)
    monkeypatch.setattr(imageio_ffmpeg, "get_ffmpeg_exe", missing)
    app = make_app("1251")
    app.toggle_recording()
    assert app.recorder is None
    assert "ffmpegが見つかりません" in app.status
    app.frame()
    assert not list(tmp_path.iterdir())


def test_recording(tmp_path, monkeypatch):
    """⇧⌘Rで録画を始めて止めると、プログラムのフォルダに音つきの動画(1280×720)ができ、
    長さは録ったフレームの数に合う"""
    import subprocess

    from sc61box import recorder

    monkeypatch.setenv("SC61BOX_PROGRAMS", str(tmp_path))
    app = make_app("1251")
    app.toggle_recording()
    assert app.recorder is not None
    for _ in range(45):
        app.frame()
    app.toggle_recording()
    assert app.recorder is None
    files = sorted(tmp_path.glob("rec-*.mp4"))
    assert len(files) == 1, app.status
    info = subprocess.run(
        [recorder.ffmpeg_exe(), "-hide_banner", "-i", str(files[0])],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stderr
    assert "1280x720" in info and "Audio: aac" in info
    dur = info.split("Duration: ")[1].split(",")[0]
    h, mnt, sec = dur.split(":")
    assert abs(float(sec) - 45 / 30) < 0.15, dur
    assert not list(tmp_path.glob("*.tmp"))  # 途中のファイルは残らない


def test_save_and_load_state(tmp_path):
    """状態を保存して戻すと、保存したところから同じように動き続ける(どこでもセーブ)。
    ほかの機種の状態は読み込まない"""
    import pytest
    from helpers import boot, finish

    from sc61box.machine import CLOCK

    path = str(tmp_path / "state.json")
    for model, card in (("1251", 0), ("1261", 0), ("1350", 16)):
        try:
            m, t = boot(model, card)
        except FileNotFoundError:
            continue
        prog = "10 A=A+1:PRINT A:GOTO 10\n"
        t.add_mode("PRO")
        t.add_program(prog)
        t.add_mode("RUN")
        t.add_text("RUN\n")
        finish(m, t)
        m.run(CLOCK // 3)
        m.save_state(path)
        m.run(CLOCK)
        after = bytes(m.mem), bytes(m.cpu.ram), m.cpu.pc, m.cpu.cycles
        m2, _ = boot(model, card)
        m2.load_state(path)
        m2.run(CLOCK)
        assert (bytes(m2.mem), bytes(m2.cpu.ram), m2.cpu.pc, m2.cpu.cycles) == after, model
    other, _ = boot("1245")
    with pytest.raises(ValueError):
        other.load_state(path)


def test_state_shortcuts(tmp_path, monkeypatch):
    """⇧⌘Sで状態を保存し、⇧⌘Lで戻す"""
    from sc61box import app as app_module

    monkeypatch.setattr(app_module, "STATE_DIR", str(tmp_path))
    app = make_app()
    app.state_file = str(tmp_path / "state.json")
    ev = pygame.event.Event

    def key(k):
        mod = pygame.KMOD_CTRL | pygame.KMOD_SHIFT
        app.handle(ev(pygame.KEYDOWN, key=k, mod=mod, unicode="", scancode=0))

    app.typer.add_text("12*3\n")
    settle(app)
    key(pygame.K_s)
    assert "保存しました" in app.status
    app.typer.add_text("1+1\n")
    settle(app)
    assert "36" not in lcd_text(app.m)
    key(pygame.K_l)
    assert "戻しました" in app.status
    for _ in range(5):
        app.frame()
    assert "36" in lcd_text(app.m)
    app.close()


def test_keys_after_mode_switch_are_not_dropped():
    """スイッチをRUNにしてすぐPROに戻したあとに打ったキーも落ちない(ROMがモードに気づくのは
    スイッチを動かしてから最長0.8秒ほど。液晶の記号が変わるまで待ってから打つ)"""
    import pytest
    from conftest import HAVE_ROM
    from helpers import boot, finish

    from sc61box.machine import CLOCK

    if not HAVE_ROM:
        pytest.skip("ROMがない")
    for k in range(0, 25, 3):
        m, t = boot("1251")
        m.run(CLOCK * k // 25)
        t.add_mode("PRO")
        t.add_text("10 A=1\n")
        finish(m, t)
        m.run(CLOCK * k // 25)
        t.add_mode("RUN")
        t.add_mode("PRO")
        t.add_text("LIST\n")
        finish(m, t)
        m.run(CLOCK // 2)
        assert lcd_text(m).replace("?", " ").split()[:2] == ["10", "A"], (k, lcd_text(m))


@pytest.mark.parametrize("scale", [0.0, -1.0, float("nan")])
def test_bad_scale_opens_smallest_window(scale):
    """--scaleが0や負の数、NaNでも、ウィンドウが作れずに落ちず、いちばん小さい拡大率で開く"""
    from sc61box.app import MIN_SCALE

    app = make_app(frames=2, norom=True, scale=scale)
    assert app.want_scale == MIN_SCALE and app.scale > 0
    app.close()


def test_missing_load_file_is_reported_before_start(tmp_path):
    """--loadや--typeのファイルがなければ、起動の待ちのあとで落ちず、起動のときに見つからないと
    断る"""
    with pytest.raises(FileNotFoundError, match="見つかりません"):
        make_app(frames=0, norom=True, load=str(tmp_path / "nosuch.hex"))
    with pytest.raises(FileNotFoundError, match="見つかりません"):
        make_app(frames=0, norom=True, type=str(tmp_path / "nosuch.txt"))


def test_load_dump_with_bad_line_writes_nothing(tmp_path):
    """--loadのダンプに、チェックサムの合わない行などが1つでもあれば、どの行も書かずに断る
    (一覧から読み込むときと同じ)。正しいダンプは、起動の待ちのあとで書く"""
    from sc61box.app import DumpError

    bad = tmp_path / "bad.hex"
    bad.write_text("C200 AA:AA\nC201 BB:00\n", encoding="utf-8")
    with pytest.raises(DumpError, match="2"):
        make_app(frames=0, norom=True, load=str(bad))
    good = tmp_path / "good.hex"
    good.write_text("C200 AA:AA\nC201 BB:BB\n", encoding="utf-8")
    app = make_app(frames=90, norom=True, load=str(good))
    assert app.m.mem[0xC200:0xC202] == b"\xaa\xbb"
    app.close()


def test_typing_finishes_after_reset_late_in_session():
    """起動から長くたってから、打ち込みの途中でRESETを押しても、打ち込みが終わってキーが
    離れる(CPUを初めに戻しても、時刻のサイクルは戻らない)"""
    from conftest import HAVE_ROM

    if not HAVE_ROM:
        pytest.skip("ROMがない")
    app = make_app(frames=60 * 60)
    m = app.m
    app.typer.add_mode("RUN")
    app.typer.add_text("1234567890+1234567890\n")
    for _ in range(10):
        app.frame()
    assert m.held and m.cpu.cycles > 10**7
    before = m.cpu.cycles
    app.press_reset()
    assert m.cpu.pc == 0 and m.cpu.cycles == before
    for _ in range(90):
        app.frame()
    assert not m.held and not app.typer.busy
    app.close()


@pytest.mark.parametrize(
    ("norom", "loop", "pause"),
    [
        (True, "C20079C200", False),  # JP C200(抜けない)
        (False, "C20079C200", False),
        (False, "C200781D1779C200", False),  # CALL 1D17(ROMのキー待ち)をくり返す
        (False, "C200781D1779C200", True),  # そのROMのルーチンの中で一時停止している
    ],
)
def test_load_and_run_stops_running_machine_code(norom, loop, pause, tmp_path):
    """CALLで呼んだマシン語が抜けずに動いているときに「読み込んで実行」を選ぶと、そのマシン語を
    止めてから読み込み、実行する(止めないと、打つRUNが届かず何も起きない)。マシン語がROMの
    ルーチンを呼んでいる最中でも、一時停止していても同じ。止めたことを知らせる"""
    from conftest import HAVE_ROM

    from sc61box import programs

    if not norom and not HAVE_ROM:
        pytest.skip("ROMがない")
    path = tmp_path / "seven.bas"
    path.write_text("10 PRINT 77\n", encoding="utf-8")
    app = make_app(frames=90, norom=norom)
    m = app.m
    app.typer.add_mode("RUN")
    settle(app)
    at = int(loop[:4], 16)
    code = bytes.fromhex(loop[4:])
    m.mem[at : at + len(code)] = code
    app.typer.add_text(f"CALL &{at:04X}\n")
    settle(app)
    for _ in range(30):
        app.frame()
    if norom:
        assert m.basic is not None and m.basic.where == "call-direct"
    else:
        assert m.running_ram_code()
    if pause:
        app.toggle_halt()
        assert app.bench.state == "pause"
    prog = programs.find(str(path), m.model.name)
    assert prog is not None
    app.open_program(prog, run=True)
    assert "止めて" in str(app.warning)
    settle(app)
    for _ in range(60):
        app.frame()
    assert lcd_text(m).strip().startswith("77")
    app.close()


@pytest.mark.parametrize("norom", [True, False])
@pytest.mark.parametrize("run", [False, True])
def test_loading_dump_keeps_running_machine_code(norom, run, tmp_path):
    """CALLで呼んだマシン語が動いているときにダンプだけのファイル(BASICも# run:もない)を
    読み込むと、マシン語を止めずにダンプを書く。続きのデータを待っているマシン語は、書いた
    データを読んで続ける(「読み込んで実行」でも、打つ命令がなければ同じ)"""
    from conftest import HAVE_ROM

    from sc61box import programs

    if not norom and not HAVE_ROM:
        pytest.skip("ROMがない")
    path = tmp_path / "data.hex"
    path.write_text("C300 01\n", encoding="utf-8")
    app = make_app(frames=90, norom=norom)
    m = app.m
    app.typer.add_mode("RUN")
    settle(app)
    # C300が0のあいだ待ち、0でなくなったらC301に5Aを書いて戻る
    m.mem[0xC300:0xC302] = b"\0\0"
    code = bytes.fromhex("10C3005767003907025A10C3015237")
    m.mem[0xC200 : 0xC200 + len(code)] = code
    app.typer.add_text("CALL &C200\n")
    settle(app)
    for _ in range(30):
        app.frame()
    if norom:
        assert m.basic is not None and m.basic.where == "call-direct"
    else:
        assert m.running_ram_code()
    prog = programs.find(str(path), m.model.name)
    assert prog is not None
    app.open_program(prog, run=run)
    assert "止めて" not in app.warning
    for _ in range(30):
        app.frame()
    assert m.mem[0xC301] == 0x5A
    if norom:
        assert m.basic is not None and m.basic.where != "call-direct"
    else:
        assert not m.running_ram_code()
    app.close()


@pytest.mark.parametrize("norom", [True, False])
def test_loading_dump_keeps_widened_ram(norom, tmp_path):
    """# ram: で広げたRAMのマシン語が動いているときに、# ram: のないダンプだけのファイルを
    読み込んでも、RAMの範囲はそのまま(狭めると、動いているマシン語が消える)"""
    from conftest import HAVE_ROM

    from sc61box import programs

    if not norom and not HAVE_ROM:
        pytest.skip("ROMがない")
    path = tmp_path / "data.hex"
    path.write_text("C300 01\n", encoding="utf-8")
    app = make_app(frames=90, norom=norom)
    m = app.m
    app.typer.add_mode("RUN")
    settle(app)
    m.set_ram_top(0xC900)
    # 広げたC880に置く。C300が0のあいだ待ち、0でなくなったらC8F1に5Aを書いて戻る
    m.mem[0xC300] = m.mem[0xC8F1] = 0
    code = bytes.fromhex("10C3005767003907025A10C8F15237")
    m.mem[0xC880 : 0xC880 + len(code)] = code
    app.typer.add_text("CALL &C880\n")
    settle(app)
    for _ in range(30):
        app.frame()
    assert 0xC880 <= m.cpu.pc < 0xC888
    prog = programs.find(str(path), m.model.name)
    assert prog is not None
    app.open_program(prog, run=True)
    assert m.model.ram[1] == 0xC900
    for _ in range(30):
        app.frame()
    assert m.mem[0xC8F1] == 0x5A
    app.close()


@pytest.mark.parametrize("model", ["1251", "1245", "1261", "1350"])
def test_running_ram_code_is_false_at_basic_prompts(model):
    """ROM使用時、BASICの入力待ち(PRO・RUNモード、INPUTの待ち)では、マシン語の実行中とみない
    (読み込むたびにRESETしないように)"""
    from conftest import HAVE_ROM, HAVE_ROM_1245, HAVE_ROM_1260, HAVE_ROM_1350

    have = {"1251": HAVE_ROM, "1245": HAVE_ROM_1245, "1261": HAVE_ROM_1260, "1350": HAVE_ROM_1350}
    if not have[model]:
        pytest.skip("ROMがない")
    app = make_app(model=model, frames=90)
    m = app.m

    def mode(name):
        if model == "1350":
            app.typer.add_keys([["MODE"]])
        else:
            app.typer.add_mode(name)

    mode("PRO")
    app.typer.add_text('NEW\n10 INPUT "Q";A\n20 GOSUB 40\n30 END\n40 RETURN\n')
    settle(app)
    assert not m.running_ram_code()
    mode("RUN")
    settle(app)
    assert not m.running_ram_code()
    app.typer.add_text("RUN\n")
    settle(app)
    assert m.halted and not m.running_ram_code()
    app.close()
