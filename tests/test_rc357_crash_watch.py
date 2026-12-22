"""rc357：挂机时程序自己崩了要自动重开；正常退出、停了挂机、用户强制退出都不重开。"""
import subprocess
import sys
import time

import pytest

from 工具包 import 崩溃看护 as 看护库

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="看护只在 macOS 用")


def _跑(tmp_path, *, 挂机=True, 有报告="COCauto-2026-12-23-040000.ips", 旧记录=0, 收工=False):
    报告 = tmp_path / "报告"
    报告.mkdir()
    主 = subprocess.Popen(["/bin/sleep", "60"])
    开了 = tmp_path / "开了"
    看 = 看护库.崩溃看护(tmp_path, ["/usr/bin/touch", str(开了)], 报告, "COCauto", 主.pid, 等报告秒=1, 看隔秒=0.1)
    for _ in range(旧记录):
        with 看.记录.open("a") as 写:
            写.write(f"{int(time.time()) - 60} 旧\n")
    看.启动()
    进程 = 看.进程
    if 挂机:
        看.更新(True)
    if 收工:
        看.收工()
    主.kill()
    主.wait()
    if 有报告:
        (报告 / 有报告).write_text("{}")
    进程.wait(timeout=15)
    return 开了.exists(), 看


def test_挂机时崩了_重开一次并记下来(tmp_path):
    开了, 看 = _跑(tmp_path)
    assert 开了 and "COCauto-" in 看.记录.read_text() and not 看.标记.exists()


def test_内存不够被系统杀掉_也重开(tmp_path):
    assert _跑(tmp_path, 有报告="JetsamEvent-2026-12-23-040000.ips")[0]


@pytest.mark.parametrize("情况", [
    {"挂机": False}, {"有报告": ""}, {"旧记录": 3}, {"收工": True},
], ids=["没在挂机", "强制退出没有崩溃报告", "一小时已经重开三次", "正常退出"])
def test_这些情况不重开(tmp_path, 情况):
    assert _跑(tmp_path, **情况)[0] is False


def test_停了挂机就删标记_状态没变不重复写(tmp_path):
    看 = 看护库.崩溃看护(tmp_path, ["true"], tmp_path, "COCauto", 123)
    看.更新(True)
    assert 看.标记.read_text() == "123"
    看.标记.write_text("没动")
    看.更新(True)
    assert 看.标记.read_text() == "没动"
    看.更新(False)
    assert not 看.标记.exists()


def test_源码运行不看护():
    assert 看护库.建看护() is None


class _设备:
    adb路径, _目标包名 = "/Applications/BlueStacks.app/Contents/MacOS/hd-adb", "com.supercell.clashofclans"

    def 获取当前前台包名(self, 强制刷新=False):
        raise RuntimeError("device offline")

    def 应用进程还在(self, 包名):
        return None


@pytest.mark.parametrize("在跑,系统关的,重开", [(True, True, False), (False, True, True), (False, False, False)],
                         ids=["只是连不上", "模拟器崩了", "用户自己关的"])
def test_模拟器没了(monkeypatch, 在跑, 系统关的, 重开):
    from types import SimpleNamespace as NS

    from 线程 import 自动化机器人 as 模块

    开了, 说, 时 = [], [], [100.0]
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(看护库, "模拟器在跑", lambda *a: 在跑)
    monkeypatch.setattr(看护库, "刚被系统关掉", lambda *a: 系统关的)
    monkeypatch.setattr(看护库, "打开模拟器", lambda *a: 开了.append(1) or True)
    monkeypatch.setattr(模块, "_安全待命单调时间", lambda: 时[0])
    人 = 模块.自动化机器人.__new__(模块.自动化机器人)
    人.记录日志 = lambda *a: None
    上, 状态 = NS(设备=_设备(), 置脚本状态=lambda *a: 说.append(a[0])), {}
    结果 = []
    for _ in range(10):         # 50 秒：重开后安卓还没起来，不能一直开
        结果.append(人._安全待命游戏不在就打开(上, 状态))
        时[0] += 5
    assert len(开了) == (1 if 重开 else 0) and (True in 结果) is 重开
    assert len(说) == (0 if 在跑 else 1)


def test_刚被系统关掉_只看最近的(tmp_path):
    import os

    件 = tmp_path / "BlueStacks-1.ips"
    件.write_text("")
    assert 看护库.刚被系统关掉("BlueStacks", 目录们=[tmp_path])
    os.utime(件, (time.time() - 5000,) * 2)
    assert not 看护库.刚被系统关掉("BlueStacks", 目录们=[tmp_path, tmp_path / "没有"])
