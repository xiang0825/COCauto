"""用同一组回营、模式、军队和对手等待时间比较两种衔接路径。"""
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np
import pytest

from 应用 import 任务计划
from 数据库.任务数据库 import 任务数据库, 玩家设置
from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 线程.自动化机器人 import 自动化机器人


def test_默认关闭且可从高级设置保存(tmp_path):
    库 = 任务数据库(str(tmp_path / "配置.db"))
    设置 = 库.获取设置()
    assert 设置.快速衔接 is False
    assert "快速衔接" in 任务计划.应用参数(设置, "adv_search", {"快速衔接": True})
    库.保存设置(设置)
    assert 库.获取设置().快速衔接 is True


@pytest.mark.parametrize("页面,置信,开", [
    ("断线弹窗", 0.99, True), ("活动弹窗", 0.96, True),
    ("主世界主页", 0.60, True), ("主世界主页", 0.95, False), ("主世界主页", 0.95, True),
])
def test_只在新帧确认主页时合并视距检查(页面, 置信, 开):
    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    任务.上下文 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=object())),
        设置=SimpleNamespace(快速衔接=开), 置脚本状态=Mock(),
        确保主页最远视距=Mock(), 停止事件=threading.Event(),
    )
    任务.第一次检测游戏登录 = False
    任务.执行 = Mock(return_value=False)
    任务._执行主页视距步骤 = Mock(return_value=True)
    结果 = SimpleNamespace(页面=页面, 可信度=置信, 世界="主世界")
    with patch("任务流程.检测游戏登录状态.页面识别器") as 识别:
        识别.return_value.识别.return_value = 结果
        正常 = 页面 == "主世界主页" and 置信 >= 0.70
        assert 任务.战后轻量复核() is 正常
        assert 任务.执行.called is (not 正常)
        assert 任务._执行主页视距步骤.called is (正常 and not 开)


def _回营到下一场(tmp_path, 开):
    库 = 任务数据库(str(tmp_path / f"{开}.db"))
    设置 = 玩家设置(资源打满后动作="继续打鱼", 快速衔接=开)
    库.保存设置(设置)
    库.更新状态("家乡资源", {"金币": 500000, "圣水": 500000, "黑油": 1000, "识别成功": True})
    机器人 = 自动化机器人.__new__(自动化机器人)
    机器人.数据库 = 库
    机器人.停止事件 = threading.Event()
    时钟 = [0.0]
    耗时 = []
    def 等待(秒):
        时钟[0] += 秒
        return True

    主页 = SimpleNamespace(页面="主世界主页", 可信度=0.96, 世界="主世界")
    上下文 = SimpleNamespace(
        数据库=库, 设置=设置, 停止事件=机器人.停止事件, 置脚本状态=Mock(),
        脚本延时=lambda 毫秒: 等待(毫秒 / 1000), 识别点击画面=Mock(return_value=主页),
        确保主页最远视距=Mock(return_value=True),
        op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=object())),
    )
    机器人._进入并确认主世界 = Mock(return_value=True)
    机器人._主世界收集资源 = Mock(side_effect=lambda *_: 等待(20))
    机器人._清理残留英雄升级详情 = Mock(side_effect=lambda *_: 等待(2))
    机器人._存在已到检查点的外层任务 = Mock(return_value=None)
    机器人._检查并执行自动休息 = Mock()
    机器人._检查晨间自动早报 = Mock()
    登录 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    登录.上下文, 登录.第一次检测游戏登录 = 上下文, False
    登录._执行主页视距步骤 = Mock(side_effect=lambda *_: 等待(5))
    登录.执行 = Mock(side_effect=lambda *_: 等待(15))

    def 一场():
        # 主页、普通模式、军队、首个对手。用图像走真实按钮定位和双帧入口逻辑。
        模式 = np.zeros((600, 800, 3), np.uint8)
        cv2.rectangle(模式, (46, 409), (227, 482), (44, 173, 249), -1)
        cv2.rectangle(模式, (345, 409), (526, 482), (255, 126, 35), -1)
        军队 = np.zeros_like(模式)
        cv2.rectangle(军队, (100, 80), (700, 520), (205, 205, 205), -1)
        cv2.rectangle(军队, (630, 515), (780, 555), (73, 227, 154), -1)
        侦察 = np.zeros_like(模式)
        cv2.rectangle(侦察, (665, 390), (792, 464), (0, 180, 245), -1)
        画面 = [np.zeros_like(模式), 模式, 军队, 侦察]
        当前 = [0]
        模式页 = SimpleNamespace(页面="主世界战斗模式选择", 可信度=0.96, 世界="主世界")
        取帧 = 上下文.op.获取屏幕图像cv
        取帧.side_effect = lambda *a, **k: 画面[当前[0]].copy()
        上下文.识别点击画面.side_effect = lambda **k: 模式页 if 当前[0] == 1 else 主页
        def 点击(x, y, **选项):
            if 当前[0] == 1:
                assert x < 300
            等待(选项["延时"] / 1000)
            # 从模式页到首个对手的 12 秒含两次 700 ms 延时。
            if 当前[0] == 2:
                等待(10.6)
            当前[0] += 1
            return True
        上下文.点击 = 上下文.点击已确认安全按钮 = 点击
        上下文.获取OCR引擎 = lambda: lambda *a, **k: ([([0, 0], "352/352", 1)], None)
        入口 = 打开进攻页面任务.__new__(打开进攻页面任务)
        入口.上下文 = 上下文
        入口.模板识别 = None
        入口._读取胜利之星状态 = Mock()
        assert 入口.执行() and 当前[0] == 3
        取帧.side_effect = 上下文.识别点击画面.side_effect = None
        耗时.append(round(时钟[0], 2))
        时钟[0] = 0.0
        if len(耗时) == 7:
            机器人.停止事件.set()
        return True

    with patch("线程.自动化机器人.主世界打鱼任务") as 任务, \
            patch("线程.自动化机器人.更新家乡资源状态任务") as 更新, \
            patch("任务流程.日常.每日领取.顺手做一遍"), \
            patch("任务流程.检测游戏登录状态.页面识别器") as 识别, \
            patch("线程.自动化机器人.random.randint", return_value=1750):
        识别.return_value.识别.return_value = 主页
        任务.return_value.执行.side_effect = 一场
        更新.return_value.执行.side_effect = lambda: 等待(6)
        机器人._执行主世界刷资源计划(上下文, 登录)
        return 耗时[1:], 更新.return_value.执行.call_count, 机器人._主世界收集资源.call_count


def test_同一资源循环关闭时第五场重新收集并重读_开启时节省时间(tmp_path):
    原耗时, 原读取, 原收集 = _回营到下一场(tmp_path, False)
    新耗时, 新读取, 新收集 = _回营到下一场(tmp_path, True)
    assert (原读取, 原收集) == (8, 2)
    assert (新读取, 新收集) == (7, 1)
    assert max(原耗时) > 58
    assert max(新耗时) < 30
    print("虚拟秒数", 原耗时, 新耗时)

