"""rc335 夜世界摆新建筑：镜头拉远时按钮变小变暗也要认得；有的新卡先进商店页，要再点一次卡。

两张夹具都是 2026-12-22 12:06 实机画面（只截了建筑和商店卡片，没有玩家信息）。
"""
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from 任务流程.夜世界 import 摆放新建筑 as 摆

图夹 = Path(__file__).parent / "fixtures"
商店 = cv2.resize(cv2.imread(str(图夹 / "night_shop_card_rc335.png")), (800, 600))


def _项(文, 左, 上, 右, 下):
    return [[[左, 上], [右, 上], [右, 下], [左, 下]], 文, 0.99]


商店字 = [
    _项("建筑和陷阱", 344, 125, 457, 163), _项("6级建筑大师大本营礼包", 43, 230, 184, 257),
    _项("博仔棚屋", 241, 230, 296, 255), _项("撼地巨石", 428, 230, 482, 255), _项("熔岩火炮", 614, 231, 668, 253),
    _项("MYR18.90", 67, 479, 163, 502), _项("1000", 273, 474, 343, 505), _项("120000", 448, 474, 542, 504),
    _项("1000000", 620, 475, 741, 504), _项("1218717", 244, 558, 298, 578),
]


def _卡(名, 价, 资源="金币", 数量=1):
    return {"名称": 名, "价": 价, "资源": 资源, "数量": 数量, "坐标": (690, 200)}


@pytest.mark.parametrize("序, 红, 绿", [(0, (278, 265), (306, 265)), (1, (386, 274), (413, 274))])
def test_镜头拉到最远时的小按钮也认得(序, 红, 绿):
    块 = cv2.imread(str(图夹 / "night_place_small_rc335.png"))[:, 序 * 130:(序 + 1) * 130]
    左, 上 = ((230, 220), (340, 230))[序]
    图 = np.zeros((600, 800, 3), np.uint8)
    图[上:上 + 100, 左:左 + 130] = 块
    对 = 摆.找摆放按钮(图)
    assert 对 is not None and np.allclose(对, (红, 绿), atol=3)


def test_商店页_名字价格图标都对上才点():
    assert np.allclose(摆.找商店卡(商店字, 商店, _卡("熔岩火炮", 1000000)), (691, 365), atol=3)
    assert np.allclose(摆.找商店卡(商店字, 商店, _卡("撼地巨石", 120000)), (505, 365), atol=3)


@pytest.mark.parametrize("卡", [
    _卡("博仔棚屋", 1000), _卡("撼地巨石", 130000), _卡("熔岩火炮", 1000000, "圣水"), _卡("城墙", 0, "免费"),
    _卡("6级建筑大师大本营礼包", 1890), _卡("多管迫击炮", 1000000)])
def test_商店页_对不上的一律不点(卡):
    assert 摆.找商店卡(商店字, 商店, 卡) is None


def test_不是商店页就不找():
    assert 摆.找商店卡(商店字[1:], 商店, _卡("熔岩火炮", 1000000)) is None
    assert 摆.找商店卡([], None, _卡("熔岩火炮", 1000000)) is None


def test_先进商店_点卡后才出现绿勾(monkeypatch):
    点过 = []
    态 = {"店": True, "摆": False}

    def 点(x, y, 延时=0):
        点过.append((x, y))
        if 态["店"]:
            态.update(店=False, 摆=True)
        else:
            态["摆"] = False
        return True

    上下文 = SimpleNamespace(点击已确认安全按钮=点, 脚本延时=lambda *_: None, 置脚本状态=lambda *_: None)
    任务 = SimpleNamespace(
        上下文=上下文, _公共_点击建造菜单安全点=lambda *a, **k: True,
        执行OCR识别=lambda 区: 商店字 if 态["店"] else [],
        _公共_取最新画面兼容=lambda c: 商店 if 态["店"] else 态["摆"])
    monkeypatch.setattr(摆, "找摆放按钮", lambda 图: ((300, 200), (328, 200)) if 图 is True else None)
    成, 话 = 摆.摆出来(任务, _卡("熔岩火炮", 1000000))
    assert 成 and "已摆出新建筑【熔岩火炮】" in 话
    assert len(点过) == 2 and np.allclose(点过[0], (691, 365), atol=3) and 点过[1] == (328, 200)
