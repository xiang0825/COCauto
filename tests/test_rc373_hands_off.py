"""rc373：有人在模拟器上动手，程序先停下让开；停手 2 分钟自己接着跑（12/23 19:46 两边抢着点）。"""
import io
import threading
from types import SimpleNamespace as NS

import pytest

from 数据库.任务数据库 import 玩家设置
from 模块 import 真人触摸 as 触, 连续捏合
from 模块.ADB设备操作类 import ADB设备操作类
from 线程.自动化机器人 import 自动化机器人

真机列表 = """add device 1: /dev/input/event2
  name:     "BlueStacks Virtual Touch"
  events:
    ABS (0003): 002f  : value 0, min 0, max 15, fuzz 0, flat 0, resolution 0
                0035  : value 0, min 0, max 32767, fuzz 0, flat 0, resolution 0
add device 2: /dev/input/event1
  name:     "AT Translated Set 2 keyboard"
  events:
    KEY (0001): 0031  0032  0033  0034  0035  0036  0037  0038
add device 3: /dev/input/event0
  name:     "gpio-keys"
"""


def test_认得出哪个是触摸屏():
    assert 触.找触摸屏(真机列表) == 触.找触摸屏(真机列表.encode()) == "/dev/input/event2"
    assert 触.找触摸屏(真机列表.split("add device 2")[1]) is None and 触.找触摸屏("") is None


class _钟:
    此 = 1000.0

    def __call__(self):
        return self.此


@pytest.fixture
def 听():
    钟, 事 = _钟(), []
    件 = 触.真人触摸监听(NS(自己动作起止=(0.0, 0.0)), lambda: 事.append("让"), lambda: 事.append("跑"), lambda: 件.战斗, 时钟=钟)
    件.战斗, 件.钟, 件.事 = False, 钟, 事
    return 件


def test_动手就让_停手两分钟才接着跑(听):
    听.看一眼()
    assert 听.事 == []
    听.有动静()
    听.看一眼()
    听.钟.此 += 100
    听.有动静()                                  # 又点了一下，重新数
    听.钟.此 += 100
    听.看一眼()
    assert 听.事 == ["让"]
    听.钟.此 += 21
    听.看一眼()
    听.看一眼()
    assert 听.事 == ["让", "跑"]


def test_程序自己的动作不算(听):
    听.设备.自己动作起止 = (999.0, 0.0)            # 捏合还没做完
    听.有动静()
    听.设备.自己动作起止 = (999.0, 999.5)          # 刚做完
    听.有动静()
    听.看一眼()
    assert 听.事 == []
    听.钟.此 += 5
    听.有动静()
    听.看一眼()
    assert 听.事 == ["让"]


def test_战斗中不打断_打完还在点才让(听):
    听.战斗 = True
    听.有动静()
    听.看一眼()
    assert 听.事 == []
    听.战斗 = False
    听.看一眼()
    assert 听.事 == ["让"]


def test_一直读不到就收手_不拖累挂机(monkeypatch):
    monkeypatch.setattr(触, "断开后隔多久再连", 0.0)
    开过 = []
    设备 = NS(执行=lambda 参数, timeout=0: 真机列表.encode(),       # 真机返回字节
            构造设备命令=lambda 路, 号, 参: ["adb", "-s", 号, *参], adb路径="adb",
            设备序列号="x", _ADB子进程环境=lambda: {}, 自己动作起止=(0.0, 0.0))
    件 = 触.真人触摸监听(设备, None, None, None, 开进程=lambda 令, **k: 开过.append(令) or NS(stdout=io.BufferedReader(io.BytesIO(b"")), kill=lambda: None))
    件._听()
    assert len(开过) == 触.最多连着失败 and 开过[0][-1].startswith("(cat /dev/input/event2;") and "kill" in 开过[0][-1]
    设备.执行 = lambda 参数, timeout=0: ""
    开过.clear()
    件._听()
    assert 开过 == []                             # 认不出触摸屏：不管，照旧跑


@pytest.fixture
def 机():
    人 = 自动化机器人.__new__(自动化机器人)
    人.停止事件, 人.继续事件, 人.话 = threading.Event(), threading.Event(), []
    人.继续事件.set()
    人.记录日志 = lambda 文, *a: 人.话.append(文)
    return 人


def test_自动停的自动接着跑_人按的暂停不替他继续(机):
    assert 机._有人动手先让开() and not 机.继续事件.is_set() and 机._暂停代数 == 1
    assert "停手 2 分钟" in 机.话[0]
    机._没人用了接着跑()
    assert 机.继续事件.is_set()
    机._有人动手先让开()
    机.暂停()
    机._没人用了接着跑()
    assert not 机.继续事件.is_set()                # 用户自己按了暂停
    assert 机._有人动手先让开() is False


def test_默认开_关了就不听(机):
    assert 玩家设置().有人在用时让开 is True
    机._听真人触摸(NS(设置=NS(有人在用时让开=False)))
    assert 机._真人监听 is None
    机._听真人触摸(NS(设置=NS(有人在用时让开=True)))         # 没有设备
    assert 机._真人监听 is None


def test_监听起不来不影响挂机(机, monkeypatch):
    机.设备 = NS()
    monkeypatch.setattr(触.真人触摸监听, "开始", lambda 自: 1 / 0)
    机._听真人触摸(NS(设置=NS(有人在用时让开=True)))


@pytest.mark.parametrize("参数, 算", [
    (["shell", "input tap 100 200"], True), (["shell", "sh -c 'sendevent /dev/input/event2 3 57 1'"], True),
    (["shell", "sh -c " + 连续捏合.生成手势命令("/dev/input/event2", [], 64)], True),
    (["exec-out", "screencap"], False), (["shell", "getevent -p"], False)])
def test_程序自己的点击和捏合都记下时间(monkeypatch, 参数, 算):
    """快捏合用 dd 整包写触摸屏，命令里没有 sendevent；漏了它，每拉远一次就把自己当成真人停 2 分钟。"""
    设备 = ADB设备操作类.__new__(ADB设备操作类)
    设备.adb路径, 设备.设备序列号, 设备._命令锁, 设备._ADB熔断截止时间, 设备._目标已验证 = "adb", "x", threading.RLock(), 0.0, True
    for 名 in ("_拒绝危险结束命令", "_拒绝实体设备系统设置命令", "_检查输入许可", "_记录传输成功"):
        monkeypatch.setattr(ADB设备操作类, 名, lambda *a, **k: None, raising=False)
    中途 = []
    monkeypatch.setattr(ADB设备操作类, "_运行ADB命令", lambda 自, *a, **k: 中途.append(getattr(自, "自己动作起止", None)) or NS(
        returncode=0, stdout="", stderr=""))
    设备.执行(参数)
    if not 算:
        assert not hasattr(设备, "自己动作起止")
        return
    起, 止 = 设备.自己动作起止
    assert 中途 == [(起, 0.0)] and 止 >= 起 > 0
