import numpy as np
import pytest
from types import SimpleNamespace as NS
from unittest.mock import Mock


@pytest.mark.parametrize(
    "类型,名",
    [
        ("建筑", "训练营"),
        ("英雄", "亡灵王子"),
        ("装备", "永恒书卷"),
        ("战宠", "闪枭"),
        ("研究", "弓箭手"),
    ],
)
def test_按类别隔离且冲突隔离(类型, 名):
    from 模块.识别修复 import 修复器

    图 = np.random.default_rng(15).integers(0, 255, (24, 24, 3), dtype=np.uint8)
    r = 修复器()
    r.观察(类型, 名, 图, 1)
    assert not r.提示(类型, 图, 10)
    r.观察(类型, 名, 图, 300)
    r = 修复器(r.存档())
    assert r.提示(类型, 图, 310) == 名
    assert not r.提示("装备" if 类型 != "装备" else "研究", 图, 310)
    assert not r.提示(类型, 图, 40 * 86400)


def test_冲突不取任一名():
    from 模块.识别修复 import 修复器

    图 = np.random.default_rng(15).integers(0, 255, (24, 24, 3), dtype=np.uint8)
    r = 修复器()
    for i, 名 in enumerate(["飞龙", "飞龙", "亡灵"]):
        r.观察("研究", 名, 图, i * 300)
    assert not r.提示("研究", 图, 700)


def test_陌生图标不能单独授权():
    from 模块.识别修复 import 修复列表

    c = NS(点击=Mock(), 置脚本状态=Mock())
    图 = np.random.default_rng(17).integers(0, 255, (540, 215, 3), dtype=np.uint8)
    行 = [([[35, 100], [95, 100], [95, 120], [35, 120]], "训练宫", 0.5)]
    引擎 = Mock(return_value=([["训练营", 0.96]], None))
    r = 修复列表(c, 图, 行, ["训练营"], 引擎, 相对=True)
    assert r[0][1] == "训练营"
    引擎.return_value = ([["训练营", 0.55]], None)
    assert 修复列表(c, 图, 行, ["训练营"], 引擎, 相对=True)[0][1] != "训练营"
    c.点击.assert_not_called()
