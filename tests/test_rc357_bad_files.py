"""rc357：程序存的小文件坏了（乱码、里面类型不对）不能让页面打不开。12/23 逐个弄坏 33 个文件找出来的。"""
import json

import pytest

from 模块 import 多账号隔离, 账号档案


def test_账号档案是乱码_当没导出过(tmp_path):
    (tmp_path / "最新.json").write_bytes(b"\xa2\xff\x00{" * 20)
    assert 账号档案.读取最新(tmp_path) is None and 账号档案.自己几本(tmp_path) is None


@pytest.mark.parametrize("坏槽表", [{"default": "坏"}, "坏", [1]])
def test_账号索引里面不对_用副本(tmp_path, 坏槽表):
    好 = {"版本": 1, "当前槽键": "乙", "槽位表": {"乙": {"显示名": "二号", "大本营": 16}}}
    多账号隔离.保存索引(好, tmp_path)
    路 = 多账号隔离.索引文件路径(tmp_path)
    路.write_text(json.dumps({**好, "槽位表": 坏槽表}, ensure_ascii=False), encoding="utf-8")
    assert 多账号隔离.当前账号信息(tmp_path)["大本营"] == 16


def test_副本也坏了_照样打得开(tmp_path):
    多账号隔离.保存索引({"槽位表": {}}, tmp_path)
    路 = 多账号隔离.索引文件路径(tmp_path)
    for 件 in (路, 多账号隔离._索引备份(路)):
        件.write_text('{"槽位表": {"default": 3}}', encoding="utf-8")
    assert 多账号隔离.当前账号信息(tmp_path)["显示名"] == "默认档案"
