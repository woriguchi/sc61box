"""ROMのファイルの名前と、ウィンドウに落としたROMのファイルを置くこと"""

import os

import pytest
from helpers import make_app

from sc61box import machine, paths
from sc61box.i18n import tr
from sc61box.machine import MODELS, find_rom, rom_alias, rom_by_size


def test_rom_alias_uses_model_rom():
    assert rom_alias("cpu-1251.rom") == "cpu-1251.rom"
    assert rom_alias("BAS-1251.ROM") == "bas-1251.rom"
    assert rom_alias("cpu-1255.rom") == "cpu-1251.rom"
    assert rom_alias("bas-1250.rom") == "bas-1251.rom"
    assert rom_alias("bas-1262.rom") == "bas-1260.rom"
    assert rom_alias("cpu-1245.rom") == "cpu-1245.rom"
    assert rom_alias("bas-1350.rom") == "bas-1350.rom"
    assert rom_alias("pc1255.rom") is None
    assert rom_alias("cpu-1401.rom") is None


def test_rom_by_size():
    assert rom_by_size(0x2000, MODELS["1255"]) == "cpu-1251.rom"
    assert rom_by_size(0x4000, MODELS["1255"]) == "bas-1251.rom"
    assert rom_by_size(0x8000, MODELS["1350"]) == "bas-1350.rom"
    assert rom_by_size(0x8000, MODELS["1251"]) is None
    assert rom_by_size(0x6000, MODELS["1251"]) is None
    assert rom_by_size(0x2000, MODELS["1251"], ["cpu-1251.rom"]) is None


def test_find_rom_by_model_name(tmp_path, monkeypatch):
    (tmp_path / "cpu-1255.rom").write_bytes(bytes(0x2000))
    monkeypatch.setattr(machine, "rom_dirs", lambda: [str(tmp_path)])
    assert find_rom("cpu-1251.rom") == str(tmp_path / "cpu-1255.rom")
    with pytest.raises(machine.RomNotFound):
        find_rom("bas-1251.rom")


@pytest.fixture
def only_data_dir(monkeypatch):
    """ROMをデータのフォルダだけで探す(リポジトリのrom/を見ない)"""
    monkeypatch.setattr(machine, "rom_dirs", lambda: [paths.data_dir()])


def test_put_rom_by_name_then_by_size(tmp_path, only_data_dir):
    app = make_app("1255", frames=2, norom=True)
    data = paths.data_dir()
    (tmp_path / "cpu-1255.rom").write_bytes(bytes(0x2000))
    app.open_file(str(tmp_path / "cpu-1255.rom"))
    assert os.path.getsize(os.path.join(data, "cpu-1251.rom")) == 0x2000
    assert "bas-1251.rom" in app.status
    assert tr("app.rom_restart") not in app.status
    (tmp_path / "basic.rom").write_bytes(bytes(0x4000))
    app.open_file(str(tmp_path / "basic.rom"))
    assert os.path.getsize(os.path.join(data, "bas-1251.rom")) == 0x4000
    assert tr("app.rom_taken_as", file="basic.rom", name="bas-1251.rom") in app.status
    assert tr("app.rom_restart") in app.status
    assert not [f for f in os.listdir(data) if f.endswith(".tmp")]


def test_put_rom_refuses(tmp_path, only_data_dir):
    app = make_app("1251", frames=2, norom=True)
    data = paths.data_dir()
    (tmp_path / "x.rom").write_bytes(bytes(0x6000))
    app.open_file(str(tmp_path / "x.rom"))
    assert app.status == tr("app.rom_not_recognized", file="x.rom", size=16)
    (tmp_path / "cpu-1251.rom").write_bytes(bytes(100))
    app.open_file(str(tmp_path / "cpu-1251.rom"))
    assert app.status == tr("app.rom_too_short", name="cpu-1251.rom", n=100, need=0x2000)
    assert not os.path.exists(os.path.join(data, "cpu-1251.rom"))


def test_put_rom_tells_when_another_is_found_first(tmp_path, monkeypatch):
    first = tmp_path / "first"
    first.mkdir()
    (first / "cpu-1251.rom").write_bytes(bytes(0x2000))
    monkeypatch.setattr(machine, "rom_dirs", lambda: [str(first), paths.data_dir()])
    app = make_app("1251", frames=2, norom=True)
    (tmp_path / "cpu-1251.rom").write_bytes(bytes(0x2000))
    app.open_file(str(tmp_path / "cpu-1251.rom"))
    assert tr("app.rom_shadowed", path=str(first / "cpu-1251.rom")) in app.status
