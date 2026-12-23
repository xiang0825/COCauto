"""rc366：打到一半游戏闪退、退到桌面：不把竖屏的应用中心当成战斗结算，也不再把整条线程停掉重来。"""
import queue
import threading
import unittest.mock as mock
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import numpy as np
import pytest

from 任务流程.主世界打鱼 import 等待战斗结束并回营 as 等结算
from 任务流程.基础任务框架 import 任务上下文
from 数据库.任务数据库 import 玩家设置
from 核心.异常 import 是游戏不在前台
from 模块.ADB设备操作类 import ADB错误
from 模块.检测.公共图像判断 import 不是游戏画面说明
from 模块.检测.页面识别器 import 页面识别器, 页面识别结果
from 线程.自动化机器人 import 自动化机器人
from tests.test_return_flow import _上下文, _匹配器
from tests.test_rc359_system_page import _图

不在前台 = "安全护栏拒绝点击：CoC不在前台，当前前台应用为桌面"


def _识别器(尺寸):
    器 = object.__new__(页面识别器)
    器.取画面尺寸 = 尺寸
    器._识别单帧缓存 = lambda 图, **k: 页面识别结果("战斗结算", None, 0.94, ("结果横幅+回营视觉0.94",))
    return 器


def test_竖屏和系统页面_识别器自己就说不是游戏():
    花 = np.random.default_rng(1).integers(0, 255, (600, 800, 3), np.uint8)
    竖 = _识别器(lambda: (720, 1280)).识别(花)
    assert (竖.页面, 竖.世界, 竖.依据) == ("未知", None, (不是游戏画面说明,))
    assert _识别器(lambda: (1280, 720)).识别(花).页面 == "战斗结算"
    assert _识别器(None).识别(_图("rc359/最近任务.png")).页面 == "未知"      # 没接设备也看得出系统页面

    def 坏():
        raise OSError("断了")
    assert _识别器(坏).识别(花).页面 == "战斗结算"      # 查不到尺寸就照旧只看图


def test_上下文给识别器接上原图尺寸():
    上 = object.__new__(任务上下文)
    上.设备, 上.获取模板识别器 = NS(_最近截图尺寸=(720, 1280)), Mock()
    with patch("模块.检测.页面识别器.页面识别器", lambda 引擎: _识别器(None)):
        assert 上._获取点击页面识别器().不是游戏画面(np.zeros((600, 800, 3), np.uint8))


def _等(不见到几秒):
    """从头起一直到「不见到几秒」画面都不是游戏，之后回到主页。返回 (结果, 过了几秒, 上下文, 点了什么)。"""
    时, 点 = [0.0], []
    上 = _上下文()
    上._已确认进入战斗, 上.停止事件 = True, threading.Event()
    上.脚本延时 = lambda 毫秒: 时.__setitem__(0, 时[0] + 毫秒 / 1000)
    for 名 in ("点击", "点击已确认安全按钮"):
        setattr(上, 名, lambda *a, **k: 点.append(a))
    不见 = lambda: 时[0] < 不见到几秒      # noqa: E731
    上.op = NS(获取屏幕图像cv=lambda *a, **k: "桌面" if 不见() else "主页")
    上._获取点击页面识别器 = lambda: NS(不是游戏画面=lambda 图: 图 == "桌面", 识别=lambda 图, **k: NS(
        页面="主世界主页" if 图 == "主页" else "战斗结算", 可信度=0.96, 依据=("主世界资源栏0.94", "新版战斗入口0.99")))
    务 = 等结算.等待战斗结束并回营任务.__new__(等结算.等待战斗结束并回营任务)
    务.模板识别, 务._确认无结算回城 = _匹配器(), mock.Mock(return_value=True)
    with patch.object(等结算.time, "time", lambda: 时[0]), patch.object(等结算.time, "monotonic", lambda: 时[0]), \
         patch.object(等结算.检测游戏登录状态任务, "_检测断线弹窗", return_value=(False, (0, 0))), \
         patch.object(务, "_画面仍在战斗", return_value=False), patch.object(务, "_等待中更新实时摧毁率"):
        return 务.等待回营地按钮出现(上), 时[0], 上, 点


def test_等结算时游戏不见了_八秒就转入待命_一下都不点():
    成, 秒, 上, 点 = _等(9999)
    assert 成 is False and 上.页面恢复失败 is True and not 点
    assert 8 <= 秒 < 12      # 以前白等 2～3 分钟


def test_只闪一下就接着等_不误停():
    成, _, 上, _ = _等(4)
    assert 成 and getattr(上, "页面恢复失败", False) is not True


def test_是游戏不在前台_只认这一种():
    assert 是游戏不在前台(ADB错误(不在前台)) and not 是游戏不在前台(ADB错误("ADB 截图失败"))


@pytest.mark.parametrize("战斗中", [True, False])
def test_处理异常_游戏不见了只转入待命(战斗中):
    上 = object.__new__(任务上下文)
    上.置脚本状态, 上.发送死亡通知, 上.设备, 上._战斗中, 上.页面恢复失败 = Mock(), Mock(), Mock(), 战斗中, False
    上.处理异常("进攻", ADB错误(不在前台))
    上.发送死亡通知.assert_not_called()
    上.设备.打开应用.assert_not_called()
    assert 上.页面恢复失败 is True


def _跑两轮(第一次的错):
    人 = 自动化机器人.__new__(自动化机器人)
    人.停止事件, 人.继续事件, 人.停止原因 = threading.Event(), threading.Event(), ""
    人.记录日志, 人._写入未处理异常日志 = Mock(), Mock()
    人.继续事件.set()
    设 = 玩家设置(任务计划顺序=["main_resource"], 是否刷主世界=True)
    人.数据库 = NS(获取设置=Mock(return_value=设))
    上 = object.__new__(任务上下文)
    上.__dict__.update(数据库=人.数据库, 消息队列=queue.Queue(), 停止事件=人.停止事件, 继续事件=人.继续事件,
                      内存保护标志=threading.Event(), 置脚本状态=Mock(), 释放识别模型=Mock(), 页面恢复失败=False,
                      发送死亡通知=Mock(), 识别点击画面=Mock(return_value=NS(页面="主世界主页", 世界="主世界", 可信度=0.85)))
    上.op = NS(检查主机内存预算=Mock(return_value=(True, "健康")), 安全清理=Mock(),
              获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8)))
    人._初始化任务上下文 = Mock(return_value=(设, 上))
    人._任务计划顺序 = Mock(return_value=["main_resource"])
    人._同步官方账号数据, 人._接管启动时战斗 = Mock(), Mock(return_value=True)
    跑了 = []

    def 项(*_):
        跑了.append(1)
        if len(跑了) == 1:
            raise 第一次的错
        人.停止("验证完", 等待=False)
        return True, False
    人._执行任务计划项 = Mock(side_effect=项)

    钟 = [0.0]

    def 快等(timeout=None):
        钟[0] += float(timeout or 0.0)
        return 人.停止事件._flag
    with patch.object(人.停止事件, "wait", side_effect=快等), \
         patch("线程.自动化机器人._安全待命单调时间", side_effect=lambda: 钟[0]), \
         patch("模块.运行节流与复盘.模型空闲释放协调器.评估释放条件", return_value=(False, "")), \
         patch("线程.自动化机器人.检测游戏登录状态任务") as 登, patch("线程.自动化机器人.启动模拟器任务") as 启, \
         patch("线程.自动化机器人.检查图像任务") as 查:
        for 个 in (登, 启, 查):
            个.return_value.执行.return_value = True
        人._任务流程()
    return len(跑了), 上, 人


def test_任务做到一半游戏不见了_待命后接着做_线程不停():
    次, 上, _ = _跑两轮(ADB错误(不在前台))
    assert 次 == 2
    上.发送死亡通知.assert_not_called()
    assert any("做到一半游戏不在前台了" in str(叫.args[0]) for 叫 in 上.置脚本状态.call_args_list)


def test_别的错照旧往外报():
    次, _, 人 = _跑两轮(RuntimeError("真的坏了"))
    assert 次 == 1 and "真的坏了" in str(人.记录日志.call_args_list)
