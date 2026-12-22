"""rc358：打完一直不结算，是连接悄悄断了、游戏没弹窗：4 分半就退到桌面再切回来，不干等 11 分钟。"""
import threading
import unittest.mock as mock
from types import SimpleNamespace as NS

import pytest

from 任务流程.主世界打鱼 import 等待战斗结束并回营 as 模块
from 任务流程.基础任务框架 import 任务上下文
from tests.test_return_flow import _上下文, _匹配器


@pytest.mark.parametrize("切得动", [True, False])
def test_四分半没结算_切出去再切回来一次(切得动):
    时, 切了 = [0.0], []
    上 = _上下文()
    上._已确认进入战斗, 上.停止事件 = True, threading.Event()
    上.脚本延时 = lambda 毫秒: 时.__setitem__(0, 时[0] + 30)
    上.切出去再切回来 = lambda: 切了.append(时[0]) or 切得动
    回来了 = lambda: bool(切了) and (切得动 or 时[0] > 600)      # noqa: E731
    上.op = NS(获取屏幕图像cv=lambda *a, **k: "主页" if 回来了() else "卡着")
    上._获取点击页面识别器 = lambda: NS(识别=lambda 图, **k: NS(
        页面="主世界主页" if 图 == "主页" else "战斗中", 可信度=0.96, 依据=("主世界资源栏0.94", "新版战斗入口0.99")))
    务 = 模块.等待战斗结束并回营任务.__new__(模块.等待战斗结束并回营任务)
    务.模板识别, 务._确认无结算回城 = _匹配器(), mock.Mock(return_value=True)
    with mock.patch.object(模块.time, "time", lambda: 时[0]), mock.patch.object(模块.time, "monotonic", lambda: 时[0]), \
         mock.patch.object(模块.检测游戏登录状态任务, "_检测断线弹窗", return_value=(False, (0, 0))), \
         mock.patch.object(务, "_画面仍在战斗", side_effect=lambda *a: not 回来了()), mock.patch.object(务, "_等待中更新实时摧毁率"):
        assert 务.等待回营地按钮出现(上)
    assert len(切了) == 1 and 270 <= 切了[0] < 330
    assert not 切得动 or 时[0] < 420


def _切换(前台, 拉起=True):
    发了 = []
    上 = NS(设备=NS(_目标包名="game", 获取当前前台包名=lambda 强制刷新=False: 前台, 执行=lambda 令, **k: 发了.append(令[-1])),
           脚本延时=lambda *a: None, 安全重启游戏应用=lambda: 拉起)
    return 任务上下文.切出去再切回来(上), 发了


def test_切换只按一次HOME再拉回来():
    assert _切换("game") == (True, ["3"])


def test_游戏本来就不在前台_不按():
    assert _切换("别的") == (False, [])
