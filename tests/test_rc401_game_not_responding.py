"""rc401：12/26 17:47 换号时整个模拟器停了二十几秒，安卓弹「部落冲突没有响应」，登录流程不认得，停机、重开、又停在同一个窗，空转 77 分钟。

同一天 15:35 换到刚升好 4 本的号，「大本营已升级！」面板挡着，登录流程也不认得，等了 13 分钟。
"""
import threading
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

import 任务流程  # noqa: F401  # 登记页面识别端口
from 任务流程 import 检测游戏登录状态 as 登录
from 工具包 import 模拟器重开 as 库
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器
from 线程 import 自动化机器人 as 机器

夹 = Path(__file__).parent / "fixtures"
没响应图 = cv2.imread(str(夹 / "game_not_responding_rc401.jpg"))
升本图 = cv2.imread(str(夹 / "town_hall_upgraded_panel_rc401.jpg"))
黑 = np.zeros((600, 800, 3), np.uint8)
主页 = np.full((600, 800, 3), 77, np.uint8)


def _认字(图):
    """只有「没有响应」那张图上有字。"""
    def 框(x, y):
        return [[x - 40, y - 10], [x + 40, y - 10], [x + 40, y + 10], [x - 40, y + 10]]

    if 图 is not 没响应图:
        return [], None
    return [[框(289, 238), "部落冲突没有响应", 0.9], [框(300, 327), "关闭应用", 0.9], [框(280, 406), "等待", 0.9]], None


def _登录(monkeypatch, 演, *, 重开=True):
    """``演(次)`` 给第几次截到什么；跑到主页就算登录好了。返回 (结果, 点过, 重开过, 说过)。"""
    钟, 次, 点过, 重开过, 说过 = [0.0], [0], [], [], []

    def 截(*a, **k):
        次[0] += 1
        return 演(次[0], 点过, 重开过)

    def 重(怎么了, 图=None):
        重开过.append(怎么了)
        return 重开

    def 等(毫秒):
        钟[0] += 毫秒 / 1000.0

    任 = 登录.检测游戏登录状态任务.__new__(登录.检测游戏登录状态任务)
    任.第一次检测游戏登录 = False
    任.上下文 = NS(
        置脚本状态=lambda 文, *a: 说过.append(文), 脚本延时=等, 页面恢复失败=False, 停止事件=threading.Event(), 获取OCR引擎=lambda: _认字,
        点击已确认安全按钮=lambda x, y, 延时=0: 点过.append((x, y)) or 等(延时) or True, 卡死重开=重, op=NS(获取屏幕图像cv=截, 设备=None),
        设置=NS(部落冲突包名=""), 推进剧情引导=lambda 图=None: 点过.append("红叉") or True)
    任._检测断线弹窗 = Mock(return_value=(False, (0, 0)))
    任._村庄正被进攻 = Mock(return_value=False)
    任._超时前双帧复核主世界 = Mock(return_value=False)
    for 名 in ("英雄升级详情", "研究目标页", "建造菜单", "部落竞赛面板", "主世界活动弹窗"):
        setattr(任, f"_启动阶段处理{名}", Mock(return_value=False))

    class 到了(Exception):
        pass

    def 识(图, **k):
        if 图 is 主页:
            raise 到了
        return NS(页面="多按钮弹窗" if 图 is 没响应图 else "未知", 世界=None, 可信度=0.98 if 图 is 没响应图 else 0.0, 依据=())

    monkeypatch.setattr(登录.time, "monotonic", lambda: 钟[0])
    monkeypatch.setattr(登录, "页面识别器", lambda *a: NS(识别=识))
    monkeypatch.setattr(登录, "模板匹配引擎", lambda *a: NS(执行匹配=lambda *a, **k: (False, (0, 0), 0.0)))
    try:
        果 = 任._执行登录检测(首次登录=False)
    except 到了:
        果 = "到主页"
    return 果, 点过, 重开过, 说过


def test_真图认得出_点的是等待():
    from 模块.检测.OCR识别器 import 安全OCR引擎

    任 = 登录.检测游戏登录状态任务.__new__(登录.检测游戏登录状态任务)
    引擎 = 安全OCR引擎()
    任.上下文 = NS(获取OCR引擎=lambda: 引擎)
    x, y = 任._没有响应的窗(没响应图)
    assert abs(x - 280) <= 12 and abs(y - 406) <= 10
    assert 任._没有响应的窗(升本图) is None
    assert 页面识别器(模板匹配引擎()).识别(没响应图, 战斗中=False).页面 == "多按钮弹窗"      # 登录流程就是照这个名字去认字的


def test_点一次等待就好的_不重开(monkeypatch):
    果, 点, 重, _ = _登录(monkeypatch, lambda 次, 点过, 重开过: 主页 if 点过 else 没响应图)
    assert 果 == "到主页" and 点 == [(280, 406)] and 重 == []


def test_又弹出来就重开模拟器(monkeypatch):
    果, 点, 重, 说 = _登录(monkeypatch, lambda 次, 点过, 重开过: 主页 if 重开过 else 没响应图)
    assert 果 == "到主页" and len(点) == 1 and len(重) == 1
    assert any("没有响应" in 话 for 话 in 说)


def test_重开不了_多点几次还不行就停下(monkeypatch):
    果, 点, 重, _ = _登录(monkeypatch, lambda *a: 没响应图, 重开=False)
    assert 果 is False and len(点) == 4 and len(重) == 4
    果, 点, *_ = _登录(monkeypatch, lambda 次, 点过, 重开过: 主页 if len(点过) == 3 else 没响应图, 重开=False)
    assert 果 == "到主页"


def test_开起来全黑_等够了就重开(monkeypatch):
    果, 点, 重, _ = _登录(monkeypatch, lambda 次, 点过, 重开过: 主页 if 重开过 else 黑)
    assert 果 == "到主页" and 点 == [] and len(重) == 1 and "一动不动" in 重[0]


def test_画面一直在变_是在载入_不重开(monkeypatch):
    果, _, 重, _ = _登录(monkeypatch, lambda 次, *a: np.full((600, 800, 3), 次 % 9, np.uint8))
    assert 果 is False and 重 == []


def test_升本面板交给剧情引导关掉(monkeypatch):
    果, 点, 重, _ = _登录(monkeypatch, lambda 次, 点过, 重开过: 主页 if 点过 else 升本图)
    assert 果 == "到主页" and 点 == ["红叉"] and 重 == []


def _人(monkeypatch):
    钟, 开 = [1000.0], []
    monkeypatch.setattr(机器.time, "monotonic", lambda: 钟[0])
    monkeypatch.setattr(库, "开了多久秒", lambda 路: 3600.0 if 路 else None)
    monkeypatch.setattr(库, "正常退出", lambda **k: True)
    monkeypatch.setattr(库, "打开并等连上", lambda *a, **k: 开.append(钟[0]) or True)
    人 = 机器.自动化机器人.__new__(机器.自动化机器人)
    人.停止事件, 人.记录日志 = threading.Event(), lambda *a: None
    return 人, 钟, 开


def test_重新启动过又停在同一处_才算走不出去(monkeypatch):
    人, 钟, _ = _人(monkeypatch)
    assert not 人._又停在同一处(没响应图)
    钟[0] += 780
    assert 人._又停在同一处(没响应图)
    assert not 人._又停在同一处(升本图)              # 换了一个画面，重新数
    钟[0] += 4000
    assert not 人._又停在同一处(升本图)              # 隔太久的不算


def test_同一个画面三小时内只为它重开一次(monkeypatch):
    人, 钟, 开 = _人(monkeypatch)
    设备 = NS(执行=lambda *a, **k: b"", adb路径="BlueStacks")
    assert 人._卡死重开(设备, "停在同一处", 黑) and len(开) == 1
    钟[0] += 1500
    assert not 人._卡死重开(设备, "停在同一处", 黑) and len(开) == 1      # 要更新、要登录：重开几次都是那一页
    assert 人._卡死重开(设备, "没有响应") and len(开) == 2                # 安卓自己说死了的，不看画面
    钟[0] += 3 * 3600
    assert 人._卡死重开(设备, "停在同一处", 黑) and len(开) == 3


def test_别的模拟器和手机_不去关(monkeypatch):
    人, _, 开 = _人(monkeypatch)
    assert not 人._卡死重开(NS(adb路径=""), "没有响应") and 开 == []


def test_暂停过一阵再看_重新数():
    任, 钟 = 登录.检测游戏登录状态任务.__new__(登录.检测游戏登录状态任务), [0.0]
    停了 = []
    for 隔 in (0, 50, 50, 600, 50):
        钟[0] += 隔
        停了.append(任._画面停了多久(黑, "未知", 钟[0]))
    assert 停了 == [0.0, 50.0, 100.0, 0.0, 50.0]


@pytest.mark.parametrize("页", ["断线弹窗", "系统维护", "登录页"])
def test_本来就不动的页面不算死机(页):
    任, 钟 = 登录.检测游戏登录状态任务.__new__(登录.检测游戏登录状态任务), [0.0]
    for _ in range(5):
        assert 任._画面停了多久(黑, 页, 钟[0]) == 0.0
        钟[0] += 30
