"""代替ROMルーチンの登録簿

ROMなしの本体で、ROMのルーチンの入口に飛んできたら、代替ROMルーチンで働きをまねて、呼んだ所へ
戻す。入口は機種の系統(FAMILIES)ごとに、番地・名前・働きと関数で登録する。代替ROMルーチンは
norom.py、norom1261.py、norom1350.pyにある組み込みのものだけを使う。

代替ROMルーチンの関数は本体mを受け取り、使ったCPUのサイクル数を返す。Noneを返すと、まだ待っている
(キーを待つルーチンなど)ので、戻らずに入口にとどまり、次にまた呼ばれる。待つあいだの時間は
関数がspend(m, CPUのサイクル数)で進める。どちらもCPUのサイクル数で、本体の比(PC-1261系と
PC-1350は3対4)で時刻に直す。名前は作業欄の逆アセンブルとアセンブラ(--rom)で使える。
--check-routinesで、ROMのある本体と比べられる(routinecheck.py)。--list-routinesで一覧を出す。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any
from weakref import WeakKeyDictionary

from . import romsyms
from .i18n import Text

# 系統の名前と、その系統の機種(ROMの入口の番地が同じ機種)
FAMILIES: dict[str, tuple[str, ...]] = {
    "1251": ("1245", "1245x", "1250", "1251", "1255"),
    "1261": ("1260", "1261", "1262"),
    "1350": ("1350",),
}


def save_waits(m) -> dict:
    """待っている代替ROMルーチンの様子(状態の保存用)。系統の名前ごと"""
    from . import norom, norom1261

    out = {}
    for family, module in (("1251", norom), ("1261", norom1261)):
        w = module.save_wait(m)
        if w is not None:
            out[family] = w
    return out


def stop_waits(m) -> None:
    """代替ROMルーチンの途中の処理を閉じる(状態を戻すとき、RAMを戻す前に)"""
    from . import norom1261

    norom1261.stop(m)


def prepare_waits(m, d: object) -> Callable[[], None]:
    """save_waitsの値を調べ、待ちの様子を戻す関数を返す(前の版の状態にはないので、Noneなら
    待ちを捨てる)。おかしければValueError"""
    from . import norom, norom1261

    if d is None:
        d = {}
    if not isinstance(d, dict) or not set(d) <= {"1251", "1261"}:
        raise ValueError("waits")
    steps = [norom.prepare_wait(m, d.get("1251")), norom1261.prepare_wait(m, d.get("1261"))]

    def apply() -> None:
        for step in steps:
            step()

    return apply


# 比べるもの(routinecheck)の名前。ほかに、数で内部RAMとメモリの番地を書く
COMPARED = ("c", "z", "p", "q", "dp", "pa", "pb", "pc", "ko", "power", "mem", "cycles")

Key = int | str
# 組み込みの代替ROMルーチンの比べ方(与える値, 比べないもの, サイクル数の違ってよい割合)
CheckSpec = tuple[Callable[..., None], tuple[Key, ...], float]


@dataclass(frozen=True)
class Routine:
    """ROMのルーチンの入口1つと、その代替ROMルーチン"""

    family: str
    addr: int
    name: str
    what: str  # 働き(作業欄に出す。messagesのID)
    fn: Callable[[Any], int | None]  # 代替ROMルーチン。使ったCPUのサイクル数か、待っているならNone
    j_one: bool = False  # Jが1でないと正しく動かない
    models: tuple[str, ...] | None = None  # 系統の中でこの入口のある機種(Noneならどれも)
    # routinecheckで使うもの。inputsはCaseを書き換えて、与える値を決める関数。ignoreは比べない
    # もの(100h未満は内部RAMの番地、100h以上はメモリの番地、またはCOMPAREDの名前)。toleranceは、
    # サイクル数の違ってよい割合
    inputs: Callable[..., None] | None = None
    ignore: frozenset[Key] = frozenset()
    tolerance: float = 0.05

    def on(self, model: str) -> bool:
        """機種の名前(か系統の名前)modelに、この入口があるか"""
        return self.models is None or model in self.models or model not in _MODELS


_builtin: dict[str, dict[int, Routine]] = {}
_by_model: dict[str, dict[int, Routine]] = {}  # 機種ごとの表(初めて引くときに作る)
_NONE: dict[int, Routine] = {}
_MODELS = {model for models in FAMILIES.values() for model in models}


def family_of(model: str) -> str | None:
    """機種の名前(1251など)か系統の名前から、系統の名前。ROMの入口の表のない機種はNone"""
    for family, models in FAMILIES.items():
        if model == family or model in models:
            return family
    return None


def _keys(keys: Iterable[Key | range]) -> frozenset[Key]:
    out: set[Key] = set()
    for k in keys:
        if isinstance(k, range):
            out.update(k)
        elif isinstance(k, str) and k not in COMPARED:
            raise ValueError(Text("routines.not_compared_name", name=k))
        else:
            out.add(k)
    return frozenset(out)


def _builtin_names(family: str) -> dict[str, int]:
    """組み込みの名前と番地(内部RAMの名前も)"""
    out = dict(romsyms.entries(family))
    if family == "1251":
        out.update({name: a for name, (a, _) in romsyms.RAM_1251.items()})
    return out


def _builtins() -> dict[str, dict[int, Routine]]:
    """組み込みの代替ROMルーチン(初めに使うときに作る)"""
    if not _builtin:
        from . import norom, norom1261, norom1350

        sets = (
            ("1251", romsyms.ROUTINES_1251, norom.routine_fns(), norom.CHECK),
            ("1261", romsyms.ROUTINES_1261, norom1261.ROUTINES, norom1261.CHECK),
            ("1350", romsyms.ROUTINES_1350, norom1350.ROUTINES, norom1350.CHECK),
        )
        for family, entries, fns, check in sets:
            table = _builtin[family] = {}
            for name, addr in entries.items():
                what = f"rom.{family}.{name.lower()}"  # messagesのID
                if name in fns:
                    inputs, ignore, tolerance = check.get(name, (None, (), 0.0))
                    table[addr] = Routine(
                        family, addr, name, what, fns[name], name in romsyms.J_ONE[family],
                        models=romsyms.ONLY_1251.get(name) if family == "1251" else None,
                        inputs=inputs, ignore=_keys(ignore), tolerance=tolerance,
                    )  # fmt: skip
    return _builtin


def listing(model: str) -> list[Routine]:
    """機種modelの代替ROMルーチンの一覧(番地の順)"""
    return sorted(for_model(model).values(), key=lambda r: r.addr)


def table(family: str) -> dict[int, Routine]:
    """系統の入口の番地と代替ROMルーチン(どの機種の入口も含む)。返す表は書き換えない"""
    return _builtins().get(family, _NONE)


def for_model(model: str) -> dict[int, Routine]:
    """機種modelの入口の番地と代替ROMルーチン(系統の表から、その機種にない入口を除いたもの)。
    返す表は書き換えない"""
    found = _by_model.get(model)
    if found is None:
        family = family_of(model)
        if family is None:
            return _NONE
        found = _by_model[model] = {a: r for a, r in table(family).items() if r.on(model)}
    return found


def for_machine(m) -> dict[int, Routine]:
    """本体mで使う代替ROMルーチン(ROMなしの本体だけ)"""
    if not m.norom:
        return _NONE
    return for_model(m.model.name)


def find(model: str, addr: int) -> Routine | None:
    """機種modelの番地addrの入口(ROMがあってもなくても引ける)"""
    return for_model(model).get(addr)


def by_name(model: str, name: str) -> Routine | None:
    """名前nameの入口の代替ROMルーチン(アセンブラと同じ名前の表で引く)"""
    if family_of(model) is None:
        return None
    addr = symbols(model).get(name)
    return None if addr is None else for_model(model).get(addr)


STALLED = 1000  # 時間を進めずに入口にとどまる呼び出しが、この回数続いたらStalled


class Stalled(Exception):
    """代替ROMルーチンが、時間を進めずに入口にとどまり続けた(待つあいだにspendを呼んでいない)"""

    def __init__(self, r: Routine) -> None:
        self.text = Text("routines.keeps_waiting_without_advancing", name=r.name, addr=r.addr)
        super().__init__(self.text)
        self.routine = r


_still: WeakKeyDictionary[Any, tuple[int, int, int]] = WeakKeyDictionary()  # (番地, サイクル, 回数)


def call(m, addr: int) -> bool:
    """addrが代替ROMルーチンのある入口なら、代替ROMルーチンを動かして呼んだ所へ戻し、Trueを返す(待っている
    ルーチンは入口にとどまる)。時間を進めずに入口にとどまる呼び出しがSTALLED回続いたらStalled"""
    r = for_machine(m).get(addr)
    if r is None:
        return False
    cpu = m.cpu
    before = cpu.cycles
    spent = r.fn(m)
    if spent is None:
        if cpu.pc == addr and cpu.cycles == before:
            last = _still.get(m)
            n = last[2] + 1 if last is not None and last[:2] == (addr, before) else 1
            if n >= STALLED:
                _still.pop(m, None)
                raise Stalled(r)
            _still[m] = (addr, before, n)
        elif _still:
            _still.pop(m, None)
        return True
    if _still:
        _still.pop(m, None)
    lo = cpu.pop()
    cpu.pc = lo | cpu.pop() << 8  # RTNと同じ
    spend(m, spent)
    return True


def spend(m, cycles: int) -> None:
    """CPUのサイクル数cyclesぶん時間を進める(本体の比で時刻に直す)。待っている代替ROMルーチンは、
    待つあいだの時間をこれで進める"""
    m.pass_time(m.cpu._ticks(cycles))


def symbols(model: str = "1251") -> dict[str, int]:
    """アセンブラに渡す名前と値。modelは系統か機種の名前"""
    family = family_of(model)
    if family is None:
        raise ValueError(Text("routines.no_rom_names", model=model))
    out = {name: a for name, a in _builtin_names(family).items() if name not in romsyms.ONLY_1251
           or model in romsyms.ONLY_1251[name] or model not in _MODELS}  # fmt: skip
    out.update({r.name: r.addr for r in for_model(model).values()})
    return out
