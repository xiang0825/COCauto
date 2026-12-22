"""rc358：模拟器越开越占内存，太大了趁空档正常退出重开；程序一打开就清掉崩溃时留下的内置 AI；资源趋势在 Mac 上也记内存。"""
import json
import subprocess
import sys
import threading
from types import SimpleNamespace as NS

import pytest

from 工具包 import 崩溃看护, 模拟器重开 as 库, 进程内存
from 模块 import 内置AI
from 线程 import 自动化机器人 as 机器

BS = 库.程序.replace("MacOS/BlueStacks", "MacOS/hd-adb")
只Mac = pytest.mark.skipif(sys.platform != "darwin", reason="只有 macOS 有这个接口")


@只Mac
def test_看得到自己占多少():
    常驻, 占用 = 进程内存.看()
    assert 5 < 常驻 < 20000 and 5 < 占用 < 20000
    assert 进程内存.看(999999) is None and 进程内存.找进程("没有这个程序") is None


@pytest.mark.parametrize("占,总,该", [(8100, 16384, False), (9100, 16384, True), (6000, 8192, False), (6700, 8192, True), (None, 16384, False)])
def test_占到一半多才算太大(monkeypatch, 占, 总, 该):
    monkeypatch.setattr(库, "占多少MB", lambda 路: 占)
    monkeypatch.setattr(进程内存, "电脑内存MB", lambda: 总)
    assert (库.太大了(BS) is not None) is 该


def test_别的模拟器不管(monkeypatch):
    monkeypatch.setattr(进程内存, "找进程", lambda 名: pytest.fail("不该去查"))
    assert 库.占多少MB("C:/leidian/adb.exe") is None and 库.占多少MB(None) is None


def _人(monkeypatch, *, 占=9500.0, 页="主世界主页", 退得掉=True, 连得上=True, 登得上=True):
    做, 说 = [], []
    monkeypatch.setattr(库, "太大了", lambda 路: 占)
    monkeypatch.setattr(库, "占多少MB", lambda 路: 3300.0)
    monkeypatch.setattr(库, "正常退出", lambda **k: 做.append("退") or 退得掉)
    monkeypatch.setattr(库, "打开并等连上", lambda *a, **k: 做.append("开") or 连得上)
    设备 = NS(adb路径=BS, _目标包名="包", 执行=lambda 令, **k: 做.append(令[1]), 设置目标包名=lambda 名: 做.append("清旧"))
    上 = NS(设备=设备, 识别点击画面=lambda **k: NS(页面=页), 置脚本状态=lambda 文, *a: 说.append(文), 页面恢复失败=False,
           安全重启游戏应用=lambda: 做.append("进游戏") or True)
    登 = NS(执行=lambda 首次登录=True: 做.append("登录") or 登得上)
    人 = 机器.自动化机器人.__new__(机器.自动化机器人)
    人.停止事件 = threading.Event()
    return 人, 上, 登, 做, 说


def test_太大就重开_重开完隔十二小时再看(monkeypatch):
    人, 上, 登, 做, 说 = _人(monkeypatch)
    assert 人._模拟器占太多就重开(上, 登) and 做 == ["input keyevent 3; sync", "退", "开", "清旧", "进游戏", "登录"]
    assert "9.3 GB" in 说[0] and "3.2 GB" in 说[-1]
    assert 人._模拟器占太多就重开(上, 登) and len(做) == 6      # 马上再问：不动


@pytest.mark.parametrize("改", [{"占": None}, {"页": "战斗中"}, {"页": "未知"}])
def test_不大或不在主页_什么都不碰(monkeypatch, 改):
    人, 上, 登, 做, _ = _人(monkeypatch, **改)
    assert 人._模拟器占太多就重开(上, 登) and 做 == []


def test_退不掉就拉回游戏接着打(monkeypatch):
    人, 上, 登, 做, _ = _人(monkeypatch, 退得掉=False)
    assert 人._模拟器占太多就重开(上, 登) and 做 == ["input keyevent 3; sync", "退", "进游戏", "登录"]
    assert not getattr(人, "_模拟器是我们关的", False)


def test_重开没连上_待命那边会再开(monkeypatch):
    人, 上, 登, 做, _ = _人(monkeypatch, 连得上=False)
    assert not 人._模拟器占太多就重开(上, 登) and 上.页面恢复失败 and 人._模拟器是我们关的
    开了 = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(崩溃看护, "模拟器在跑", lambda *a: False)
    monkeypatch.setattr(崩溃看护, "刚被系统关掉", lambda *a: False)
    monkeypatch.setattr(崩溃看护, "打开模拟器", lambda *a: 开了.append(1) or True)
    人.记录日志 = lambda *a: None
    assert 人._模拟器没了就打开(上, 上.设备, {}, 500.0) and 开了 == [1]


def test_等连上_开机完成有画面才算(monkeypatch):
    开了 = []
    monkeypatch.setattr(崩溃看护, "打开模拟器", lambda *a: 开了.append(1) or True)
    monkeypatch.setattr(崩溃看护, "模拟器在跑", lambda *a: len(开了) >= 2)      # 第一次打开被系统吞掉
    出 = iter([RuntimeError("offline"), b"\n", b"1\r\n  mCurrentFocus=null\r\n", b"1\r\n  mCurrentFocus=Window{1 u0 a.b/a.b.C}\r\n"])

    def 执行(令):
        这 = next(出)
        if isinstance(这, Exception):
            raise 这
        return 这

    assert 库.打开并等连上(执行, lambda: False, 睡=lambda 秒: None)
    assert next(出, "用完") == "用完" and len(开了) == 2
    开了.clear()
    assert not 库.打开并等连上(执行, lambda: True, 睡=lambda 秒: None) and len(开了) == 2      # 停了挂机也要把它打开


def test_正常退出_不强关(monkeypatch):
    跑了, 在 = [], iter([True, True, False])
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setattr(库.subprocess, "run", lambda 令, env, **k: 跑了.append(令) or env.pop("QT_QPA_PLATFORM", None) and pytest.fail("带歪了"))
    monkeypatch.setattr(崩溃看护, "模拟器在跑", lambda *a: next(在))
    assert 库.正常退出(睡=lambda 秒: None) and 跑了 == [[库.程序, "--cmd", "quit"]]
    monkeypatch.setattr(崩溃看护, "模拟器在跑", lambda *a: True)
    assert not 库.正常退出(等秒=0.01, 睡=lambda 秒: None) and len(跑了) == 2


def test_打开模拟器_不把我们的界面参数带过去(monkeypatch):
    monkeypatch.setenv("QT_PLUGIN_PATH", "/我们自己的插件")
    给 = {}
    monkeypatch.setattr(崩溃看护.subprocess, "run", lambda 令, **k: 给.update(k["env"]) or NS(returncode=0))
    assert 崩溃看护.打开模拟器() and "HOME" in 给 and not any(键.startswith(("QT_", "DYLD_")) for 键 in 给)


@只Mac
def test_资源趋势记内存():
    指标 = 机器._采集进程资源指标()
    assert 指标["rss_mb"] > 5 and 指标["private_mb"] > 5 and 指标["handles"] > 0


def test_打开程序就清掉崩溃剩下的AI(monkeypatch, tmp_path):
    孤儿 = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        monkeypatch.setattr(内置AI, "目录", lambda: tmp_path)
        monkeypatch.setattr(内置AI, "_是我们的", lambda 号: 号 == 孤儿.pid)
        (tmp_path / "正在跑.json").write_text(json.dumps({"PID": 孤儿.pid}), encoding="utf-8")
        内置AI.清掉崩溃剩下的()
        assert 孤儿.wait(5) != 0 and not (tmp_path / "正在跑.json").exists()
        内置AI.清掉崩溃剩下的()      # 没有就什么都不做
    finally:
        if 孤儿.poll() is None:
            孤儿.kill()


@pytest.mark.parametrize("尺寸,页", [((720, 1280), "未知"), ((1280, 720), "战斗结算"), (None, "战斗结算")])
def test_竖屏的画面不是游戏(尺寸, 页):
    from unittest.mock import Mock

    import numpy as np

    from 任务流程.基础任务框架 import 任务上下文
    from 模块.检测.页面识别器 import 页面识别结果

    上 = object.__new__(任务上下文)
    上.__dict__.update(设备=NS(_最近截图尺寸=尺寸), _战斗中=False, 置脚本状态=Mock(), _本场结算视觉时间=0.0)
    上._获取点击识别截图 = lambda **k: np.zeros((600, 800, 3), np.uint8)
    上._获取点击页面识别器 = lambda: NS(识别=lambda 图, **k: 页面识别结果("战斗结算", None, 0.94, ("结果横幅+回营视觉0.94",)))
    上._识别战后奖励按钮 = lambda *a: None
    assert 上.识别点击画面(强制=True).页面 == 页
