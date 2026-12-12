"""漏放：英雄/攻城卡面动画被当成“已下兵”；闪电点击被奖励弹窗吃掉后放弃。"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼.进攻 import 进攻任务
from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 坐标

样本目录 = Path(__file__).parent / "fixtures"
英雄5 = {"槽位": 5, "类别": "英雄", "名称": "英雄_飞盾战神", "数量": 1, "区域": (314, 493, 370, 594)}
英雄6 = {"槽位": 6, "类别": "英雄", "名称": "英雄_飞龙公爵", "数量": 1, "区域": (375, 493, 431, 594)}


def _画面(名称):
    图 = np.zeros((600, 800, 3), np.uint8)
    图[480:600] = cv2.imread(str(样本目录 / f"{名称}.png"))
    return 图


def _上下文(取图, **额外):
    日志 = []
    值 = dict(
        op=SimpleNamespace(获取屏幕图像cv=lambda 左, 上, 右, 下, **_k: 取图()[上:下, 左:右].copy()),
        置脚本状态=日志.append, 脚本延时=lambda _毫秒: None, 日志=日志,
    )
    值.update(额外)
    return SimpleNamespace(**值)


def test_白框还在算没放出去_落地后白框消失():
    任务 = 进攻任务.__new__(进攻任务)
    被拒 = _上下文(lambda: _画面("home_tray_hero_selected_rejected_rc197"))
    assert 任务.单次单位仍被选中(被拒, 英雄6)
    assert not 任务.单次单位仍被选中(被拒, 英雄5)  # 邻卡的白框不算
    落地 = _上下文(lambda: _画面("home_tray_hero_deployed_rc197"))
    assert not 任务.单次单位仍被选中(落地, 英雄6)


def test_卡面有变化但白框还在时换下一个点():
    任务 = 进攻任务.__new__(进攻任务)
    点击 = []
    好点 = (614, 170)
    上下文 = _上下文(
        lambda: _画面(
            "home_tray_hero_deployed_rc197" if 点击 and 点击[-1] == 好点
            else "home_tray_hero_selected_rejected_rc197"
        ),
        点击=lambda x, y, **_k: 点击.append((x, y)),
    )
    任务.战斗是否仍在进行 = lambda *_a: True
    任务.下兵点是否位于可下兵区域 = lambda *_a, **_k: True
    任务.判断下兵反馈 = Mock(return_value=True)  # 模拟选中动画造成的误判
    结果 = 任务.尝试下兵至可用位置(上下文, 英雄6, 坐标(572, 168), [(484, 68), 好点], 5)
    assert 结果 == (True, 好点)
    assert 点击 == [(484, 68), 好点]
    assert 上下文._本场已部署槽位 == {6}


攻城4 = {"槽位": 4, "类别": "攻城器械", "名称": "未匹配攻城器械模板", "数量": 1, "区域": (251, 493, 307, 594)}


def test_带感叹号的攻城卡放出去后才算已部署():
    任务 = 进攻任务.__new__(进攻任务)
    战前 = _画面("home_tray_before_deploy_rc197")
    没放 = _上下文(lambda: _画面("home_tray_hero_deployed_rc197"), _战斗开始兵栏画面=战前)
    放了 = _上下文(lambda: _画面("home_tray_siege_deployed_rc197"), _战斗开始兵栏画面=战前)
    assert 任务.单次单位仍未部署(没放, 攻城4)
    assert not 任务.单次单位仍未部署(放了, 攻城4)
    assert not 任务.单次单位仍未部署(没放, 英雄6)
    assert not 任务.单次单位仍未部署(_上下文(lambda: 战前), 攻城4)  # 没有开战画面不改记录


@pytest.mark.parametrize("单位", [英雄5, 攻城4])
@pytest.mark.parametrize("现画面,应补下", [
    ("home_tray_before_deploy_rc197", True), ("home_tray_siege_deployed_rc197", False),
])
def test_收尾复核会补下误确认的单位(单位, 现画面, 应补下):
    任务 = 进攻任务.__new__(进攻任务)
    槽位 = 单位["槽位"]
    上下文 = _上下文(
        lambda: _画面(现画面),
        _战斗开始兵栏画面=_画面("home_tray_before_deploy_rc197"),
        当前兵栏清单=[dict(单位)], 本场兵栏槽位=[(f"第{槽位}格", 单位["区域"])],
        _本场已部署槽位={槽位}, 英雄技能状态={}, 点击=lambda *_a, **_k: True,
        _本场全局已确认下兵点={任务._兵栏缓存键(单位): (291, 480)},
        数据库=SimpleNamespace(获取设置=lambda: SimpleNamespace(漏下兵种检测格数=3)),
    )
    for 名 in ("准备可下兵区域", "_保活心跳", "刷新选中兵种后的下兵边界", "尝试释放英雄技能"):
        setattr(任务, 名, lambda *_a, **_k: None)
    任务._已停止 = lambda *_a: False
    任务.战斗是否仍在进行 = lambda *_a: True
    任务.生成可下兵候选点 = 任务.生成外扩下兵候选点 = lambda *_a: [(200, 400)]
    任务.尝试下兵至可用位置 = Mock(return_value=(True, (200, 400)))
    任务.执行漏下兵种下兵流程(上下文, [{"中心坐标": 坐标(233, 385)}])
    assert 任务.尝试下兵至可用位置.called is 应补下
    if 应补下:
        assert (291, 480) in 上下文._本场全局被拒绝下兵点


def test_闪电点击被奖励弹窗吃掉后换点放完():
    任务 = 进攻任务.__new__(进攻任务)
    点击 = []
    读数 = iter([2, 2, 2, 2, 2, 1, 0])  # 开始 2；第一下落空（含 3 次复读）；之后正常
    上下文 = _上下文(
        lambda: np.zeros((600, 800, 3), np.uint8), 本场进攻方向=["右上"],
        当前兵栏清单=[{"名称": "法术_闪电法术", "类别": "药水", "数量已确认": True,
                    "数量": 11, "区域": (442, 493, 498, 594)}],
        点击=lambda x, y, **_k: 点击.append((x, y)),
    )
    任务._已停止 = lambda *_a: False
    任务._保活心跳 = lambda *_a, **_k: None
    任务.战斗是否仍在进行 = lambda *_a: True
    任务.读取槽位显示兵量 = lambda *_a, **_k: next(读数)
    assert 任务.执行已识别闪电法术(上下文)
    落点 = [点 for 点 in 点击 if 点[1] < 490]
    assert len(落点) == 3 and 落点[1] != 落点[0]
    assert any("闪电法术2/11个" in 文 for 文 in 上下文.日志)
