"""战斗兵栏里的攻城机器：两天 330 场每场都写「未匹配攻城器械模板」，现在要叫得出是哪一种。"""
from pathlib import Path

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 阵容学习
from 任务流程.主世界打鱼.进攻 import 进攻任务
from 模块.检测 import 攻城识别

夹具 = Path(__file__).parent / "fixtures"
六种 = ("攻城气球", "攻城飞艇", "攻城训练营", "部队发射器", "空中战车", "攻城战车")


def _读(路径):
    return cv2.imdecode(np.fromfile(str(路径), np.uint8), 1)


@pytest.mark.parametrize("序,名", list(enumerate(六种)))
def test_六种攻城机器都叫得出名字(序, 名):
    图 = _读(夹具 / "rc366" / "兵栏攻城六种.png")
    得, 分 = 攻城识别.认(图[:, 序 * 56:序 * 56 + 56])
    assert 得 == 名 and 分 >= 0.9


def test_选中放大的卡也认得():
    得, 分 = 攻城识别.认(_读(夹具 / "rc366" / "兵栏攻城_选中放大.png"))
    assert 得 == "攻城气球" and 分 >= 0.9


def test_别的卡一张都不认成攻城机器():
    """兵、英雄、法术、空格：整条兵栏只有攻城那一格认得出。"""
    认出 = {}
    for 名 in ("bar_all1.png", "bar_all2.png", "bar_live_goblin.png", "bar_rr.png"):
        图 = _读(夹具 / "军队编辑" / 名)
        if 图.shape != (600, 800, 3):
            continue
        for 左, 上, 右, 下 in 进攻任务.__new__(进攻任务).识别兵栏卡片(图):
            得, _ = 攻城识别.认(图[上:下, 左:右])
            if 得:
                认出.setdefault(名, []).append(得)
    assert 认出 and all(值 == ["攻城战车"] for 值 in 认出.values()), 认出


@pytest.mark.parametrize("图", [None, np.zeros((101, 56, 3), np.uint8), np.full((101, 56, 3), 120, np.uint8),
                               np.zeros((20, 20, 3), np.uint8), np.zeros((101, 56), np.uint8)])
def test_空的坏的图不报错也不认(图):
    assert 攻城识别.认(图)[0] == ""


def test_没有模板的机器不硬认成另一种(monkeypatch):
    """滚木车、烈焰车、钻机还没有图：拿掉哪一种的模板，那张卡就该认不出，不能变成别的。"""
    图 = _读(夹具 / "rc366" / "兵栏攻城六种.png")
    全部 = 攻城识别._模板们(str(攻城识别.目录))
    for 序, 名 in enumerate(六种):
        monkeypatch.setattr(攻城识别, "_模板们", lambda _目录, 去=名: tuple(项 for 项 in 全部 if 项[0] != 去))
        assert 攻城识别.认(图[:, 序 * 56:序 * 56 + 56])[0] == "", 名


def _项(类别, 名称, 数量=1):
    return {"类别": 类别, "名称": 名称, "数量": 数量}


def test_阵容名不因为认出攻城机器就变样():
    """历史 1149 场的阵容名里没有攻城机器；加进去同一套军队会变成新名字，战绩从零开始。"""
    兵 = [_项("兵种", "兵种_雷龙", 8), _项("英雄", "英雄_飞龙公爵")]
    旧 = 阵容学习.阵容签名([*兵, _项("攻城器械", "未匹配攻城器械模板(待探测)")])
    assert 旧 == 阵容学习.阵容签名([*兵, _项("攻城器械", "兵种_攻城气球")]) == "雷龙x8+飞龙公爵"


def test_攻城气球认出名字后不抢在龙前面下(monkeypatch):
    """按空军下兵时以前只看名字有没有「气球」：认出攻城气球后它会第一个进场挨打。"""
    import test_rc199_hero_order_and_recovery as 旧

    原流程 = 进攻任务.执行下兵流程

    def 改名(self, 上下文, 目标):
        for 项 in 上下文.当前兵栏清单:
            if 项["类别"] == "攻城器械":
                项["名称"] = "兵种_攻城气球"
        return 原流程(self, 上下文, 目标)

    monkeypatch.setattr(进攻任务, "执行下兵流程", 改名)
    assert 旧._下兵("空军单侧集中推进")[0] == [1, 2, 4, 3, 5, 6]      # 雷龙、飞龙、攻城、弓箭手、英雄
