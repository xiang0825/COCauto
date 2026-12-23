"""rc366：谷歌的登录确认窗盖住游戏时，不点它的选项，十秒后切回游戏；别的应用照旧不抢。"""
from types import SimpleNamespace as NS

import pytest

from 线程 import 自动化机器人 as 库


def _待命(monkeypatch, 前台):
    钟, 切回, 话 = [1000.0], [], []
    monkeypatch.setattr(库, "_安全待命单调时间", lambda: 钟[0])
    机 = 库.自动化机器人.__new__(库.自动化机器人)
    机.记录日志 = lambda *a, **k: None
    设备 = NS(_目标包名="com.supercell.clashofclans", 获取当前前台包名=lambda 强制刷新=False: 前台, 应用进程还在=lambda 包: True)
    上下文 = NS(设备=设备, 置脚本状态=话.append, 安全重启游戏应用=lambda: 切回.append(钟[0] - 1000) or True)
    状态, 果 = {}, []
    for _ in range(8):
        果.append(机._安全待命游戏不在就打开(上下文, 状态))
        if 果[-1]:
            break
        钟[0] += 5
    return 果, 切回, 话


def test_谷歌窗口_十秒后切回游戏(monkeypatch):
    果, 切回, 话 = _待命(monkeypatch, "com.google.android.gms")
    assert 果 == [False, False, True] and 切回 == [10.0]
    assert "不点它的选项" in 话[0]


@pytest.mark.parametrize("前台", ["com.android.vending", "com.android.chrome"])
def test_别的应用_照旧不抢(monkeypatch, 前台):
    果, 切回, 话 = _待命(monkeypatch, 前台)
    assert not any(果) and not 切回 and "先不抢" in 话[0]
