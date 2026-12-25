"""rc394：墙刚好全刷完（12/25 10:42 新号），不再去地图上乱点着找墙，半小时内也不重翻菜单。"""
import time
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest

from 任务流程.升级城墙 import 城墙升级任务
from 数据库.任务数据库 import 任务数据库
from 模块 import 刷墙工人, 账号档案


def _档(本, 墙们):
    return NS(大本营=本, 某类=lambda 类, *_: [NS(名称="城墙", 等级=级, 数量=几) for 级, 几 in 墙们] if 类 == "城墙" else [])


@pytest.mark.parametrize("本, 墙们, 该是", [
    (2, [(1, 13)], True),                       # 小村子：档案几小时前的，还写着 1 级，也算
    (19, [(18, 200), (19, 150)], False), (19, [(20, 350)], True), (16, [(17, 325)], True), (16, [], False),
])
def test_墙是不是多半都满了(monkeypatch, 本, 墙们, 该是):
    monkeypatch.setattr(账号档案, "是小村子", lambda: 本 <= 6)
    monkeypatch.setattr(账号档案, "读取最新", lambda *a: _档(本, 墙们))
    assert 城墙升级任务._墙多半都满了() is 该是


def test_读不到档案_照旧扫地图(monkeypatch):
    monkeypatch.setattr(账号档案, "是小村子", lambda: False)
    monkeypatch.setattr(账号档案, "读取最新", lambda *a: None)
    assert 城墙升级任务._墙多半都满了() is False
    monkeypatch.setattr(账号档案, "是小村子", lambda: 1 / 0)
    assert 城墙升级任务._墙多半都满了() is False


def test_刚翻过半小时内才算(tmp_path):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    现 = time.time()
    assert not 刷墙工人.刚翻过没墙(库, 现)
    刷墙工人.没翻到墙(库, 现)
    assert 刷墙工人.刚翻过没墙(库, 现 + 1700) and not 刷墙工人.刚翻过没墙(库, 现 + 1900)
    刷墙工人.翻到墙(库)                          # 升了本、又有墙可升
    assert not 刷墙工人.刚翻过没墙(库, 现 + 60)


@pytest.mark.parametrize("满了", [True, False])
def test_菜单翻完没墙_满了就收工_没满照旧扫地图(tmp_path, monkeypatch, 满了):
    import 任务流程.升级城墙 as 模

    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    说, 扫 = [], []
    ctx = MagicMock()
    ctx.数据库, ctx.刷墙需要资源, ctx.页面恢复失败, ctx._最近资源识别成功 = 库, False, False, True
    ctx.置脚本状态.side_effect = lambda 文, *a, **k: 说.append(str(文))
    任 = 城墙升级任务(ctx)
    monkeypatch.setattr(模, "更新家乡资源状态任务", lambda *_: NS(执行=lambda: True))
    monkeypatch.setattr(城墙升级任务, "_墙多半都满了", staticmethod(lambda: 满了))
    任._检查主世界建筑工人空闲 = lambda *_: True
    任.获取当前墙体资源 = lambda *_: (1250, 8500)
    任._候选点击后确认主世界 = lambda *_: True

    def 翻菜单(_上):
        任._菜单翻完没墙 = 任._墙多半都满了()
        刷墙工人.没翻到墙(库)
        return False

    任.通过建造菜单选中城墙 = 翻菜单

    def 扫地图(*a, **k):
        扫.append(1)
        raise RuntimeError("到这里就够了")

    任.生成城墙候选点 = 扫地图
    try:
        果 = 任.刷一次墙()
    except RuntimeError:
        果 = None
    if 满了:
        assert 果 is False and not 扫 and not ctx.点击.called
        说.clear()
        任.通过建造菜单选中城墙 = lambda *_: pytest.fail("半小时内不该再翻")
        assert 任.刷一次墙() is False and any("不再翻" in 文 for 文 in 说)
    else:
        assert 扫


def test_低本半小时就重读村庄资料_大号照旧六小时(monkeypatch):
    from 模块 import 托管守护, 账号模式

    现 = 1_800_000_000.0
    问 = lambda 隔, 秒: 托管守护.需要刷新账号档案(账号模式.新手号, 现 - 隔, 间隔秒=秒, 现在=现)
    assert 问(1900, 托管守护.小村子刷新间隔秒) and not 问(1200, 托管守护.小村子刷新间隔秒)
    assert not 问(1900, 托管守护.默认档案刷新间隔秒)
    源 = open("线程/自动化机器人.py", encoding="utf-8").read()
    assert "间隔秒=托管守护.小村子刷新间隔秒 if 账号档案.是小村子()" in 源
