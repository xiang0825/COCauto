"""停机后的分级重试、自动启动限额与遮罩主页复核。"""
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from 主入口 import 自动重启策略, 机器人监控中心
from 线程.自动化机器人 import 自动化机器人
from 假游戏.设备 import 假设备
from 假游戏.场景 import 标准场景


class 假时钟:
    def __init__(self):
        self.秒 = 0.0

    def __call__(self):
        return self.秒


def test_同一原因三次停机分别等待一分钟五分钟十分钟():
    钟 = 假时钟()
    策略 = 自动重启策略(时钟=钟)
    for 次, 间隔 in enumerate((60, 300, 600), 1):
        线程 = object()
        assert 策略.判定(线程, "识别失败", False) == "wait"
        钟.秒 += 间隔 - 1
        assert 策略.判定(线程, "识别失败", False) == "wait"
        钟.秒 += 1
        assert 策略.判定(线程, "识别失败", False) == "check"
        策略.复核结果(已重启=True)
        钟.秒 += 5
    第四个线程 = object()
    assert 策略.判定(第四个线程, "识别失败", False) == "give_up"
    assert 策略.判定(第四个线程, "识别失败", False) == "ignore"


def test_不同原因以及超过三十分钟均重新按首次等待():
    钟 = 假时钟()
    策略 = 自动重启策略(时钟=钟)
    线程1, 线程2 = object(), object()
    策略.判定(线程1, "原因甲", False)
    钟.秒 = 60
    assert 策略.判定(线程1, "原因甲", False) == "check"
    策略.复核结果(已重启=True)
    钟.秒 = 65
    assert 策略.判定(线程2, "原因乙", False) == "wait"
    钟.秒 = 125
    assert 策略.判定(线程2, "原因乙", False) == "check"
    策略.复核结果(已重启=True)
    钟.秒 = 1900
    线程3 = object()
    assert 策略.判定(线程3, "原因甲", False) == "wait"
    钟.秒 = 1960
    assert 策略.判定(线程3, "原因甲", False) == "check"


def test_同类截图故障的不同错误细节仍按第二次等待():
    钟 = 假时钟()
    策略 = 自动重启策略(时钟=钟)
    线程1, 线程2 = object(), object()
    策略.判定(线程1, "图像获取失败：第一次连接中断", False)
    钟.秒 = 60
    assert 策略.判定(线程1, "图像获取失败：第一次连接中断", False) == "check"
    策略.复核结果(已重启=True)
    钟.秒 = 65
    assert 策略.判定(线程2, "图像获取失败：第二次截图超时", False) == "wait"
    钟.秒 = 125
    assert 策略.判定(线程2, "图像获取失败：第二次截图超时", False) == "wait"
    钟.秒 = 365
    assert 策略.判定(线程2, "图像获取失败：第二次截图超时", False) == "check"


def test_每小时第七次自动重启被拦截并只提示一次():
    钟 = 假时钟()
    策略 = 自动重启策略(时钟=钟)
    for _ in range(6):
        线程 = object()
        assert 策略.判定(线程, "识别失败", False) == "wait"
        钟.秒 += 60
        assert 策略.判定(线程, "识别失败", False) == "check"
        策略.复核结果(已重启=True)
        策略.记录人工操作()  # 人工开始可清失败计数，但不能洗掉一小时的自动重启额度。
        钟.秒 += 1
    线程 = object()
    assert 策略.判定(线程, "识别失败", False) == "give_up"
    assert 策略.判定(线程, "识别失败", False) == "ignore"


def test_暂停过的停机即使恢复暂停状态也不再自动重启():
    钟 = 假时钟()
    策略 = 自动重启策略(时钟=钟)
    线程 = object()
    assert 策略.判定(线程, "识别失败", False) == "wait"
    钟.秒 = 30
    assert 策略.判定(线程, "识别失败", True) == "ignore"
    钟.秒 = 120
    assert 策略.判定(线程, "识别失败", False) == "ignore"


@pytest.mark.parametrize("初始暂停", [False, True])
def test_异常停机后用户按停止必须覆盖故障原因(初始暂停):
    机器人 = 自动化机器人.__new__(自动化机器人)
    机器人.停止事件 = threading.Event()
    机器人.停止事件.set()
    机器人.继续事件 = threading.Event()
    if not 初始暂停:
        机器人.继续事件.set()
    机器人.停止原因 = "无心跳"
    机器人._启停锁 = threading.RLock()
    机器人.记录日志 = Mock()
    机器人.停止("界面停止按钮", 等待=False)
    assert 机器人.停止原因 == "界面停止按钮"
    assert 机器人.继续事件.is_set()  # 唤醒旧线程，人工停止标记仍阻止自动重启。












def test_停机期间短暂暂停即使内部唤醒也不会触发自动重启():
    机器人 = 自动化机器人.__new__(自动化机器人)
    机器人.停止事件 = threading.Event()
    机器人.停止事件.set()
    机器人.继续事件 = threading.Event()
    机器人.继续事件.set()
    机器人.停止原因 = "无心跳"
    机器人.主线程 = SimpleNamespace(is_alive=lambda: False)
    机器人.暂停()
    机器人.继续()  # 停止清理会唤醒等待线程，不能抹掉人工暂停。
    中心 = 机器人监控中心.__new__(机器人监控中心)
    中心.运行标志 = True
    中心.数据库 = SimpleNamespace(获取设置=lambda: SimpleNamespace(非人工停止后自动重启=True))
    中心.自动重启 = 自动重启策略(时钟=lambda: 10000)
    with patch("主入口.threading.Thread") as 复核线程:
        中心._检查自动重启(机器人)
    复核线程.assert_not_called()










@pytest.mark.parametrize("画面", ["主页", "断线", "登录领奖"])
def test_真识别双帧允许主页断线及遮罩主页只读复核(画面):
    设备 = 假设备(标准场景(), 画面)
    机器人 = 自动化机器人.__new__(自动化机器人)
    机器人.停止事件 = threading.Event()
    机器人.停止事件.set()
    设置 = SimpleNamespace(ADB已确认模拟器=True, ADB允许实体设备=False,
                       ADB设备序列号="fake-device", ADB路径="fake-adb")
    机器人.数据库 = SimpleNamespace(获取设置=lambda: 设置)
    机器人.记录日志 = Mock()
    with patch("线程.自动化机器人.ADB设备操作类", return_value=设备):
        确认, 说明 = 机器人.只读确认主世界主页(帧数=2, 间隔秒=0)
    assert 确认, 说明
    assert not 设备.操作记录 and 设备.截图次数 == 2
    if 画面 == "登录领奖":
        assert "主页按钮被遮罩压暗" in 说明


def test_两次不同故障在假游戏中各一分钟后可恢复():
    钟 = 假时钟()
    策略 = 自动重启策略(时钟=钟)
    for 原因, 画面 in (("奖励候选超时", "主页"), ("登录稳定性检查失败", "登录领奖")):
        停止时间 = 钟.秒
        线程 = object()
        assert 策略.判定(线程, 原因, False) == "wait"
        钟.秒 += 60
        assert 策略.判定(线程, 原因, False) == "check"
        设备 = 假设备(标准场景(), 画面)
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.停止事件.set()
        机器人.数据库 = SimpleNamespace(获取设置=lambda: SimpleNamespace(
            ADB已确认模拟器=True, ADB允许实体设备=False,
            ADB设备序列号="fake-device", ADB路径="fake-adb"))
        机器人.记录日志 = Mock()
        with patch("线程.自动化机器人.ADB设备操作类", return_value=设备), \
                patch("线程.自动化机器人.time.sleep", side_effect=lambda 秒: setattr(钟, "秒", 钟.秒 + 秒)):
            确认, _ = 机器人.只读确认主世界主页(帧数=2, 间隔秒=2)
        assert 确认 and not 设备.操作记录
        策略.复核结果(已重启=True)
        assert 钟.秒 - 停止时间 == 62
        钟.秒 += 1
