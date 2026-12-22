"""rc348：电脑慢的时候说出来，是谁占着内存。"""
import threading
import time
from unittest.mock import Mock

import pytest

from 模块 import 电脑变慢 as 慢
from 线程.自动化机器人 import 自动化机器人

TOP = """Processes: 700 total
PID    %CPU MEM    COMMAND
15817  90.0 1M     node
PID    %CPU MEM    COMMAND
54219  113.4 7535M BlueStacks
15817  0.0  6900M+ node
62868  1.0  900M   Google Chrome He
1235   70.0 700M-  Google Chrome
612    48.0 641M   WindowServer
75554* 8.3  5744K+ top
814    2.0  1.5G   StarDesk
"""
PS = """15817 /Users/x/.lmstudio/.internal/utils/node
62868 /Applications/Google Chrome.app/Contents/Frameworks/A.app/Contents/MacOS/Google Chrome Helper
 1235 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome
54219 /Applications/BlueStacks.app/Contents/MacOS/BlueStacks
"""


@pytest.fixture
def 假mac(monkeypatch):
    压力 = ["2"]
    monkeypatch.setattr(慢.sys, "platform", "darwin")
    monkeypatch.setattr(慢, "_跑", lambda 令, 秒=8.0: {"sysctl": 压力[0], "top": TOP, "ps": PS}[令[0]])
    return 压力


def _快照(毫秒, 窗口=256):
    return {"截图": {"平均ms": 毫秒, "窗口": 窗口}}


def test_内存不够_说出占得最多的(假mac):
    文 = 慢.看一下(_快照(1569))
    assert "1.6 秒" in 文 and "LM Studio 6.7 GB、Google Chrome 1.6 GB、StarDesk 1.5 GB" in 文
    assert "BlueStacks" not in 文 and "WindowServer" not in 文


def test_内存够_说谁最忙(假mac):
    假mac[0] = "1"
    文 = 慢.看一下(_快照(1569))
    assert 文.endswith("现在最忙的是：Google Chrome")


def test_不慢或样本太少_不查也不说(monkeypatch):
    monkeypatch.setattr(慢, "_跑", Mock(side_effect=AssertionError("不该跑系统命令")))
    for 快照 in (_快照(361), _快照(1569, 10), {}, None):
        assert 慢.看一下(快照) == ""


def test_查不到主机情况也照样提醒(monkeypatch):
    monkeypatch.setattr(慢, "_跑", Mock(side_effect=OSError))
    assert "可能是别的程序正在忙" in 慢.看一下(_快照(2000))


def test_Windows名单():
    行 = list(慢.解析tasklist('"LM Studio.exe","123","Console","1","6,900,000 K"\r\n"HD-Player.exe","9","Console","1","3,000,000 K"\r\n坏行'))
    assert 慢._合起来(行) == {"LM Studio": (0.0, 6900000 / 1024)}


def test_一小时最多说一次(monkeypatch):
    机 = 自动化机器人.__new__(自动化机器人)
    机.停止事件, 机.记录日志 = threading.Event(), Mock()
    monkeypatch.setattr(慢, "看一下", lambda 快照: "慢" if 快照 else "")

    def 看(快照):
        机._看电脑慢不慢(快照)
        for 线 in threading.enumerate():
            if 线.name == "看电脑慢不慢":
                线.join(3)

    看({})
    机.记录日志.assert_not_called()
    看({"慢": 1})
    看({"慢": 1})
    机.记录日志.assert_called_once_with("慢", 120, "警告")
    机._上次说电脑慢 = time.monotonic() - 3601
    看({"慢": 1})
    assert 机.记录日志.call_count == 2
