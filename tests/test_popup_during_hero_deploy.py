"""下王时刚好弹出战斗奖励：先选奖励再接着下，不能整段放弃（2026-12-12 22:56 实机晚了 35 秒）。"""
from types import SimpleNamespace

import numpy as np

from 任务流程.主世界打鱼.进攻 import 进攻任务
from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 坐标


def _下兵(弹窗挡几次):
    任务 = 进攻任务.__new__(进攻任务)
    顺序, 检查, 挡 = [], [], [弹窗挡几次]
    单位 = lambda 槽, 类, 名: {"槽位": 槽, "类别": 类, "名称": 名, "数量": 1, "区域": (槽 * 60, 493, 槽 * 60 + 56, 594)}

    def 点击(x, _y, **_k):
        if x // 60 == 5 and 挡[0] > 0:      # 点飞盾战神那张卡时弹窗还在
            挡[0] -= 1
            return False
        return True

    上下文 = SimpleNamespace(
        设置=SimpleNamespace(是否自动配兵=False, 下兵间隔毫秒=5), 本场进攻策略="空军单侧集中推进",
        当前兵栏清单=[单位(1, "兵种", "兵种_雷龙"), 单位(5, "英雄", "英雄_飞盾战神"), 单位(6, "英雄", "英雄_飞龙公爵")],
        点击=点击, 置脚本状态=lambda *_a, **_k: None, 脚本延时=lambda _毫秒: None,
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: np.full((30, 30, 3), (0, 80, 200), np.uint8)),
    )
    for 名 in ("准备可下兵区域", "记录可下兵点标记", "刷新选中兵种后的下兵边界"):
        setattr(任务, 名, lambda *_a, **_k: None)
    任务.战中画面检查 = lambda _c: 检查.append(1)
    任务.生成可下兵候选点 = 任务.生成外扩下兵候选点 = lambda *_a: [(100, 100)]
    任务.复核兵栏槽位选择 = 任务.战斗是否仍在进行 = lambda *_a: True
    任务.是否为灰色图片 = lambda _图: False
    任务.取高速下兵批次 = lambda *_a: 1
    任务.处理待放英雄技能 = lambda *_a: False
    任务.尝试下兵至可用位置 = lambda _c, 项, *_a, **_k: (顺序.append(项["槽位"]) or True, (100, 100))
    任务.执行下兵流程(上下文, [{"中心坐标": 坐标(100, 100)}])
    return 顺序, len(检查)


def test_弹窗挡住时选完接着下():
    正常, 平时检查 = _下兵(0)
    assert 正常 == [1, 5, 6]
    for 次 in (1, 2, 4):
        assert _下兵(次) == ([1, 5, 6], 平时检查 + 次)


def test_一直点不了才放弃():
    assert _下兵(99)[0] == [1]
