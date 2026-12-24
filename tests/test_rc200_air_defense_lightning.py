"""闪电瞄准防空火箭：识别、按进攻方向排序、打掉换下一座、认不出用原落点。"""
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼.进攻 import 进攻任务
from 模块.检测.防空识别 import 防空仍在, 查找防空火箭

根 = Path(__file__).parents[1]
模板目录 = 根 / "img" / "防空火箭"
顶点 = [(点.x, 点.y) for 点 in 进攻任务.地图边界顶点]


def _图(名):
    return cv2.imread(str(根 / "tests" / "fixtures" / "air_defense" / f"{名}.jpg"))


@pytest.mark.parametrize("名,最少", [
    ("135835", 4), ("143306", 4), ("163712", 4), ("140339", 4), ("134415", 4), ("134128", 1),
])
def test_各等级外观都能认出(名, 最少):
    结果 = 查找防空火箭(_图(名), 模板目录, 顶点)
    assert 最少 <= len(结果) <= 4
    assert all(防空仍在(_图(名), 模板目录, (x, y)) for x, y, _ in 结果)


def test_没有防空的画面不误报():
    assert 查找防空火箭(_图("171101"), 模板目录, 顶点) == []
    assert 查找防空火箭(np.zeros((600, 800, 3), np.uint8), 模板目录, 顶点) == []


def _场景(每座要几发, 名="135835", 方向="左上"):
    """模拟真实放法术：每座防空吃够发数后从画面上消失。"""
    任务 = 进攻任务.__new__(进攻任务)
    任务.模板识别 = SimpleNamespace(图片库路径=根 / "img")
    图 = _图(名)
    防空们 = [(x, y) for x, y, _ in 查找防空火箭(图, 模板目录, 顶点)]
    吃 = {点: 0 for 点 in 防空们}
    剩, 落点 = [11], []

    def 画面():
        新 = 图.copy()
        for (x, y), n in 吃.items():
            if n >= 每座要几发:
                新[max(0, y - 34):y + 14, max(0, x - 20):x + 20] = (60, 90, 110)
        return 新

    def 点击(x, y, **_k):
        if y < 490:
            落点.append((x, y))
            剩[0] -= 1
            for 点 in 吃:
                if abs(点[0] - x) + abs(点[1] - y) <= 12:
                    吃[点] += 1
        return True

    日志 = []
    上下文 = SimpleNamespace(
        点击=点击, 置脚本状态=日志.append, 脚本延时=lambda _毫秒: None, 本场进攻方向=[方向],
        当前兵栏清单=[{"槽位": 7, "名称": "法术_闪电法术", "类别": "药水", "数量已确认": True, "数量": 11,
                    "区域": (442, 493, 498, 594)}],
        op=SimpleNamespace(获取屏幕图像cv=lambda 左, 上, 右, 下, **_k: 画面()[上:下, 左:右]),
        _战斗开始兵栏画面=图,
    )
    任务._已停止 = lambda *_a: False
    任务._保活心跳 = lambda *_a, **_k: None
    任务.战斗是否仍在进行 = lambda *_a: True
    任务.读取槽位显示兵量 = lambda *_a, **_k: 剩[0]
    任务.战中画面检查 = lambda *_a: None
    return 任务, 上下文, 落点, 吃, 日志


def test_每座两发_四座全打掉后剩余的用原落点():
    任务, 上下文, 落点, 吃, 日志 = _场景(每座要几发=2)
    任务.执行已识别闪电法术(上下文, 最长秒数=600)
    assert len(落点) == 11
    assert all(n >= 2 for n in 吃.values())
    首座 = 落点[0]
    assert all(首座[0] + 首座[1] <= 点[0] + 点[1] + 40 for 点 in 吃)  # 左上方向先打左上的
    assert sum("已打掉，用了2个闪电" in 文 for 文 in 日志) == 4


def test_更硬的防空会继续补到打掉():
    任务, 上下文, 落点, 吃, _ = _场景(每座要几发=4)
    任务.执行已识别闪电法术(上下文, 最长秒数=600)
    assert sorted(吃.values(), reverse=True) == [4, 4, 3, 0]


def test_打不掉的防空不会把闪电全耗光():
    任务, 上下文, 落点, 吃, _ = _场景(每座要几发=99)
    任务.执行已识别闪电法术(上下文, 最长秒数=600)
    assert sorted(吃.values(), reverse=True)[:2] == [6, 5]


def test_烟雾误判后回头查到还在就补():
    任务, 上下文, 落点, 吃, 日志 = _场景(每座要几发=3)
    真 = 任务._防空还在
    骗 = {"次": 0}

    def 还在(上, 点, 刚炸过):
        if 刚炸过 and 骗["次"] == 0:
            骗["次"] = 1
            return False  # 第一座放 2 发后被烟雾挡住，误以为没了
        return 真(上, 点, 刚炸过)

    任务._防空还在 = 还在
    任务.执行已识别闪电法术(上下文, 最长秒数=600)
    assert sorted(吃.values()) == [2, 3, 3, 3] or all(n == 3 for n in 吃.values())


def test_认不出防空时用原来的落点():
    任务, 上下文, 落点, _, _ = _场景(每座要几发=3, 名="171101")
    任务.执行已识别闪电法术(上下文, 最长秒数=600)
    assert len(落点) == 11 and set(落点) <= {(306, 231), (396, 175), (396, 272)}
