"""rc367：12/23 12:58 点了「回营」服务器没回话，结算页一直转圈；再点没用，还把同一场重记了两次。"""
import threading
import time
from types import SimpleNamespace as NS
from unittest.mock import patch

import numpy as np

import 线程.自动化机器人 as 机器
from 任务流程.夜世界.夜世界打鱼 import 等待回营或第二场战斗 as 回营


def _跑(上下文, 次数=2):
    人, 看 = 机器.自动化机器人.__new__(机器.自动化机器人), []
    人.记录日志 = lambda *a, **k: None

    class 假任务:
        def __init__(self, *_a, **_k):
            self._夜世界结算统计已记录 = False

        def 尝试点击回营按钮(self):
            看.append(self._夜世界结算统计已记录)
            return True

    with patch.object(回营, "等待回营或第二次战斗", 假任务):
        return 人._安全待命结算回营(上下文, "夜世界", 次数, 4), 看


def _上下文(点过几秒前, 切得动=True):
    切 = []
    上 = NS(置脚本状态=lambda *a: None, 切出去再切回来=lambda: 切.append(1) or 切得动, _战斗中=True)
    if 点过几秒前 is not None:
        上._点过回营时间 = time.monotonic() - 点过几秒前
    return 上, 切


def test_点过回营还停在结算页_切出去再切回来_不重记():
    上, 切 = _上下文(40)
    assert _跑(上) == (True, []) and 切 == [1] and 上._战斗中 is False
    assert _跑(上) == (True, [True]) and 切 == [1]      # 一分钟内不再切；改成点「回营」，不重记这场
    上, 切 = _上下文(40, 切得动=False)
    assert _跑(上) == (True, [True]) and 切 == [1]


def test_没点过或刚点的_照旧():
    for 秒 in (None, 2, 900):
        上, 切 = _上下文(秒)
        assert _跑(上) == (True, [False]) and not 切


def test_停机后停在云层十分钟_切一次():
    人 = 机器.自动化机器人.__new__(机器.自动化机器人)
    人.停止事件 = threading.Event()
    人.停止事件.set()
    人.数据库 = NS(获取设置=lambda: NS(ADB已确认模拟器=True, ADB设备序列号="emulator-5554", ADB路径="adb", 部落冲突包名="包"))
    人.记录日志 = lambda *a, **k: None
    切, 页 = [], ["搜索对手中"]
    设备 = NS(设置目标包名=lambda 名: None, 重置游戏触控状态=lambda 名: 切.append(名) or (True, "好"))
    屏 = NS(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8), 安全清理=lambda: None)
    识别 = NS(识别=lambda *a, **k: NS(页面=页[0], 世界=None, 可信度=0.9, 依据=()))
    with patch.object(机器, "ADB设备操作类", return_value=设备), patch.object(机器, "ADB屏幕", return_value=屏), \
            patch("模块.检测.页面识别器.页面识别器", return_value=识别):
        看 = [人.只读确认主世界主页(间隔秒=0) for _ in range(4)]
        assert not 切 and not any(可 for 可, _ in 看)
        页[0] = "战斗中"
        人.只读确认主世界主页(间隔秒=0)                       # 中间换过画面就从头数
        页[0] = "搜索对手中"
        看 = [人.只读确认主世界主页(间隔秒=0) for _ in range(5)]
    assert 切 == ["包"] and "切出去再切回来了" in 看[-1][1] and not 看[-1][0]


def _等回主页(几秒自己好=None):
    """点了「回营」以后：几秒后自己回主页；None＝不切就一直停在结算页。返回（回来没, 哪几秒切的）。"""
    from tests.test_return_flow import _上下文 as 造上下文, _匹配器
    from 任务流程.主世界打鱼 import 等待战斗结束并回营 as 模块

    时, 切 = [0.0], []
    上 = 造上下文()
    上.脚本延时 = lambda 毫秒: 时.__setitem__(0, 时[0] + 1)
    上.切出去再切回来 = lambda: 切.append(时[0]) or True
    回来了 = lambda: bool(切) or (几秒自己好 is not None and 时[0] >= 几秒自己好)      # noqa: E731
    上.op = NS(获取屏幕图像cv=lambda *a, **k: "主页" if 回来了() else "结算")
    上._获取点击页面识别器 = lambda: NS(识别=lambda 图, **k: NS(
        页面="主世界主页" if 图 == "主页" else "战斗结算", 可信度=0.96, 世界="主世界",
        依据=("主世界资源栏0.94", "新版战斗入口0.99")))
    务 = 模块.等待战斗结束并回营任务.__new__(模块.等待战斗结束并回营任务)
    务.模板识别 = _匹配器()
    with patch.object(模块.time, "time", lambda: 时[0]), patch.object(模块.time, "monotonic", lambda: 时[0]), \
            patch.object(模块.检测游戏登录状态任务, "_检测断线弹窗", return_value=(False, (0, 0))), \
            patch.object(模块.奖励宝箱, "识别宝箱页", return_value=None):
        return 务.等待主界面就绪(上), 切


def test_主世界点了回营_二十几秒自己好的不打断_没反应才切():
    assert _等回主页(22) == (True, [])
    回, 切 = _等回主页()
    assert 回 is True and len(切) == 1 and 24 <= 切[0] <= 26
