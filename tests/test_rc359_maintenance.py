"""rc359：游戏停服维护时停下来等；维护完那一页不会自己走，隔 10 分钟点一次「再试一次」，好了就接着挂。"""
import threading
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import cv2
import numpy as np
import pytest

from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 线程 import 自动化机器人 as 机器


def _维护页():
    图 = np.zeros((600, 800, 3), np.uint8)
    图[:18, :] = (20, 210, 245)
    cv2.rectangle(图, (195, 190), (635, 430), (32, 26, 29), -1)
    cv2.rectangle(图, (250, 220), (500, 235), (235, 235, 235), -1)
    cv2.rectangle(图, (250, 280), (580, 296), (225, 225, 225), -1)
    cv2.rectangle(图, (260, 380), (420, 398), (240, 240, 240), -1)
    return 图


@pytest.mark.parametrize("可再试,点几次", [(True, 1), (False, 0)])
def test_还在维护_最多点一次就停下(可再试, 点几次):
    上 = NS(op=NS(获取屏幕图像cv=Mock(return_value=_维护页())), 数据库=Mock(), 停止事件=threading.Event(), 页面恢复失败=False,
           置脚本状态=Mock(), 脚本延时=Mock(), 点击已确认安全按钮=Mock(return_value=True), _维护重试一次=可再试)
    assert not 检测游戏登录状态任务(上).执行(首次登录=False)
    assert 上.点击已确认安全按钮.call_count == 点几次 and 上.停止事件.is_set() and 上.页面恢复失败
    if 点几次:
        x, y = 上.点击已确认安全按钮.call_args.args
        assert 260 <= x <= 420 and 380 <= y <= 398


def test_看到五次维护页才去再试():
    人 = 机器.自动化机器人.__new__(机器.自动化机器人)
    人.停止事件 = threading.Event()
    人.停止事件.set()
    人.数据库 = NS(获取设置=lambda: NS(ADB已确认模拟器=True, ADB设备序列号="emulator-5554", ADB路径="adb"))
    人.记录日志 = lambda *a, **k: None
    屏 = NS(获取屏幕图像cv=lambda *a, **k: _维护页(), 安全清理=lambda: None)
    with patch.object(机器, "ADB设备操作类", return_value=NS()), patch.object(机器, "ADB屏幕", return_value=屏):
        结果 = [人.只读确认主世界主页(间隔秒=0) for _ in range(6)]
    assert [可 for 可, _ in 结果] == [False] * 4 + [True, False] and "维护" in 结果[0][1] and 人._维护重试一次
