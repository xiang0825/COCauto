"""rc347：电脑慢不误停；停在军队页这类有红叉的窗口，能自己关掉继续。"""
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import cv2
import numpy as np
import pytest

from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 模块 import 找关窗钮
from 线程.自动化机器人 import 自动化机器人

图目录 = Path(__file__).parent / "fixtures"


def _图(名):
    return cv2.resize(cv2.imdecode(np.fromfile(str(图目录 / 名), np.uint8), 1), (800, 600), interpolation=cv2.INTER_AREA)


军队页, 主页 = _图("rc347/我的军队页.png"), _图("home_max_zoom_rc182.png")


def _机(静默秒, 截图几秒前):
    机 = 自动化机器人.__new__(自动化机器人)
    机.停止事件, 机.继续事件 = threading.Event(), threading.Event()
    机.继续事件.set()
    机.数据库 = NS(读取最后日志=lambda: NS(日志内容="配兵", 记录时间=time.time() - 静默秒, 下次超时=time.time() - 静默秒 + 60))
    机.op = NS(_原始截图缓存时间=time.monotonic() - 截图几秒前) if 截图几秒前 is not None else None
    return 机


@pytest.mark.parametrize("静默秒,截图几秒前,该停", [
    (50, None, False),
    (67, 5, False),         # 12/22 18:42：67 秒没写日志，但还在截图
    (170, 20, False),
    (290, 20, False),
    (310, 5, True),         # 一直截图却 5 分钟没进展，也是卡住了
    (67, 60, True),         # 截图也停了，真卡死
    (67, None, True),
])
def test_还在截图就不算卡死(静默秒, 截图几秒前, 该停):
    assert _机(静默秒, 截图几秒前).检查超时()[0] is 该停


def _登录(画面们):
    开着 = [True]

    def 点击(x, y, 延时=0):
        assert abs(x - 773) <= 5 and abs(y - 55) <= 5
        开着[0] = False
        return True

    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    帧 = iter(画面们)
    任务.上下文 = NS(op=NS(获取屏幕图像cv=lambda *_a, **_k: next(帧)), 置脚本状态=Mock(), 脚本延时=Mock(),
                 点击已确认安全按钮=Mock(side_effect=点击), 页面恢复失败=False, 停止事件=threading.Event())
    return 任务


def test_停在军队页开始_第二次就点红叉():
    任务 = _登录([军队页] * 4)

    def 清理(_图):
        任务.上下文._活动关闭点未复现 = True      # 12/22 18:48 实机：不是主世界主页，关闭器不肯点
        return False

    任务.上下文.清理主世界活动弹窗 = 清理
    任务._处理每日登录奖励弹窗 = lambda *_: ""
    with patch.object(找关窗钮.time, "sleep"):
        assert 任务._启动阶段处理主世界活动弹窗(军队页)
        任务.上下文.点击已确认安全按钮.assert_not_called()
        assert 任务._启动阶段处理主世界活动弹窗(军队页)
    任务.上下文.点击已确认安全按钮.assert_called_once()
    assert not 任务.上下文.停止事件.is_set()


def test_红叉只在旧画面上_不点():
    with patch.object(找关窗钮.time, "sleep"):
        for 帧 in ([主页, 主页], [军队页, 主页]):
            任务 = _登录(帧)
            assert not 任务._启动阶段关红叉窗(军队页)
            任务.上下文.点击已确认安全按钮.assert_not_called()
        assert not _登录([])._启动阶段关红叉窗(主页)      # 这一张就没有红叉，不用再截图


def test_一次登录最多关三个窗():
    任务 = _登录([军队页] * 20)
    with patch.object(找关窗钮.time, "sleep"):
        assert [任务._启动阶段关红叉窗() for _ in range(5)] == [True] * 3 + [False] * 2


def _复核机():
    机 = 自动化机器人.__new__(自动化机器人)
    机.停止事件 = threading.Event()
    机.停止事件.set()
    机.记录日志 = Mock()
    机.数据库 = NS(获取设置=lambda: NS(ADB已确认模拟器=True, ADB设备序列号="emu-1", ADB路径="adb"))
    return 机


def _复核(机, 图, 页面, 世界="", 可信度=0.0):
    with patch("线程.自动化机器人.ADB设备操作类"), \
            patch("线程.自动化机器人.ADB屏幕", return_value=NS(获取屏幕图像cv=lambda *_a, **_k: 图)), \
            patch("模块.检测.页面识别器.页面识别器", return_value=NS(识别=lambda *_a, **_k: NS(页面=页面, 世界=世界, 可信度=可信度, 依据=()))), \
            patch("模块.检测.模板匹配器.模板匹配引擎"), patch("线程.自动化机器人.time.sleep"):
        return 机.只读确认主世界主页()[0]


@pytest.mark.parametrize("页面,确认", [("未知", True), ("战斗中", False), ("搜索对手中", False)])
def test_停机后停在军队页_可以自动重启(页面, 确认):
    assert _复核(_复核机(), 军队页, 页面) is 确认


def test_停机后停在战斗模式选择页_可以自动重启():
    """rc349：12/22 20:12 停在这页，复核一直说「还不能重启」；这页自己不会关，会永远等下去。"""
    assert _复核(_复核机(), 主页, "主世界战斗模式选择", "主世界", 0.96)
    assert not _复核(_复核机(), 主页, "主世界战斗模式选择", "主世界", 0.80)


def test_认不出的页面_八分钟一动不动就启动_有人在动就不碰():
    机 = _复核机()
    assert [_复核(机, 主页, "未知") for _ in range(5)] == [False] * 4 + [True]
    assert not _复核(机, 主页, "未知")                      # 启动过一次就重新数
    机, 亮 = _复核机(), np.full_like(主页, 200)
    assert not any(_复核(机, 图, "未知") for 图 in [主页, 主页, 亮, 主页, 主页, 主页, 主页])
    机 = _复核机()
    assert not any(_复核(机, 主页, "战斗中") for _ in range(8))


def test_认一张图很久_步子还在走就不算卡死():
    """rc349：12/22 20:10 认一张图 50 秒，差 9 秒认完被停掉。"""
    停 = threading.Event()

    def 干活():
        数 = 0
        while not 停.is_set():
            数 += 1

    机 = _机(124, 60)
    机.主线程 = threading.Thread(target=干活, daemon=True)
    机.主线程.start()
    try:
        assert 机.检查超时()[0] is True                    # 第一次看，还不知道动没动
        for _ in range(50):
            if 机.检查超时()[0] is False:
                break
            time.sleep(0.01)
        assert 机.检查超时()[0] is False
    finally:
        停.set()
    机.主线程.join(5)
    assert 机.检查超时()[0] is True                        # 线程没了就不再宽限

    挂 = threading.Event()
    机 = _机(124, 60)
    机.主线程 = threading.Thread(target=挂.wait, daemon=True)
    机.主线程.start()
    time.sleep(0.05)
    try:
        assert all(机.检查超时()[0] for _ in range(5))      # 真卡死：一直停在同一行
    finally:
        挂.set()


def test_模式选择页关掉以后_记号跟着清(monkeypatch):
    """rc348：登录时停在模式选择页留下的记号，页面关掉后还在，进攻时去主页上找「普通战斗」按钮，整轮作废。"""
    机 = 自动化机器人.__new__(自动化机器人)
    主页页 = NS(页面="主世界主页", 世界="主世界", 可信度=0.9, 依据=())
    模式页 = NS(页面="主世界战斗模式选择", 世界="主世界", 可信度=0.96, 依据=())
    for 页, 应该 in ((主页页, False), (模式页, True)):
        上下文 = NS(识别点击画面=Mock(return_value=页), 脚本延时=Mock(), 置脚本状态=Mock(), _主世界战斗模式选择页=True)
        with patch("线程.自动化机器人.到主世界任务") as 转场:
            转场.return_value.执行.return_value = False        # 只看记号，后面的步骤不走
            机._进入并确认主世界(上下文, "测试", 允许模式选择页=True)
        assert 上下文._主世界战斗模式选择页 is 应该
