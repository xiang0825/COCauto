"""rc398：省电。模拟器降到每秒 30 帧、退出后不留下没人管的 adb。"""

import subprocess
import sys
from types import SimpleNamespace as NS

import pytest

from 数据库.任务数据库 import 任务数据库
from 模块 import BlueStacks设置, 真人触摸
from 线程.自动化机器人 import 自动化机器人


def _配置(tmp_path, 帧="60", 实例们=("Tiramisu64",)):
    路 = tmp_path / "bluestacks.conf"
    路.write_text("".join(f'bst.instance.{名}.enable_vsync="1"\nbst.instance.{名}.max_fps="{帧}"\n' for 名 in 实例们), encoding="utf-8")
    return 路


def test_降帧和改回来_只动这一行(tmp_path):
    路 = _配置(tmp_path)
    原文 = 路.read_text(encoding="utf-8")
    assert BlueStacks设置.换帧率(True, 路径=路, 检查运行=False) == "60"
    assert 路.read_text(encoding="utf-8") == 原文.replace('max_fps="60"', 'max_fps="30"')
    assert BlueStacks设置.换帧率(True, 路径=路, 检查运行=False) is None                  # 已经是 30，不再写
    assert BlueStacks设置.换帧率(False, "60", 路径=路, 检查运行=False) == "30" and 路.read_text(encoding="utf-8") == 原文
    assert BlueStacks设置.换帧率(False, "", 路径=路, 检查运行=False) is None             # 不是我们改的，不动


@pytest.mark.parametrize("帧, 实例们", (("120", ("Tiramisu64",)), ("60", ("甲", "乙"))))
def test_认不准就不动(tmp_path, 帧, 实例们):
    路 = _配置(tmp_path, 帧, 实例们)
    原文 = 路.read_text(encoding="utf-8")
    assert BlueStacks设置.换帧率(True, 路径=路, 检查运行=False) is None and 路.read_text(encoding="utf-8") == 原文


def test_模拟器还开着绝不写(tmp_path, monkeypatch):
    monkeypatch.setattr(BlueStacks设置, "BlueStacks正在运行", lambda: True)
    with pytest.raises(BlueStacks设置.BlueStacks设置错误):
        BlueStacks设置.换帧率(True, 路径=_配置(tmp_path))


def test_重开时照设置换_记着原来的(tmp_path, monkeypatch):
    机 = 自动化机器人.__new__(自动化机器人)
    机.数据库, 说, 叫 = 任务数据库(文件路径=str(tmp_path / "t.db")), [], []
    机.记录日志 = lambda 文, *_: 说.append(文)
    monkeypatch.setattr(BlueStacks设置, "换帧率", lambda 省, 记着: 叫.append((省, 记着)) or ("60" if 省 else "30" if 记着 else None))
    机._换模拟器帧率()
    assert 叫 == [(False, "")] and not 说                                               # 默认不改用户的模拟器
    设 = 机.数据库.获取设置()
    设.模拟器省电帧率 = True
    机.数据库.保存设置(设)
    机._换模拟器帧率()
    设.模拟器省电帧率 = False
    机.数据库.保存设置(设)
    机._换模拟器帧率()
    assert 叫[1:] == [(True, ""), (False, "60")] and "60 帧改成 30 帧" in 说[0] and "30 帧改成 60 帧" in 说[1]


def test_程序一退出监听自己结束(tmp_path):
    """手机那头守着我们的 stdin：我们没了，它就收掉 cat。拿本机的 sh 照样跑一遍。"""
    管 = tmp_path / "event2"
    subprocess.run(["mkfifo", str(管)], check=True) if sys.platform != "win32" else pytest.skip("要类 Unix 的 sh")
    命令们 = []

    def 开(命令, **料):
        命令们.append(命令[-1].replace("/dev/input/event2", str(管)))
        进 = subprocess.Popen(["sh", "-c", 命令们[-1]], stdin=料["stdin"], stdout=料["stdout"], stderr=料["stderr"])
        进.stdin.close()                                                              # 等于挂机程序退出了
        assert 进.wait(timeout=5) is not None
        听._停.set()
        return 进

    听 = 真人触摸.真人触摸监听(NS(adb路径="adb", 设备序列号="x", 执行=lambda *a, **k: "", 构造设备命令=lambda *a: list(a[2]), _ADB子进程环境=lambda: None),
                     None, None, None, 开进程=开)
    真人触摸.找触摸屏, 原 = lambda _: "/dev/input/event2", 真人触摸.找触摸屏
    try:
        听._听()
    finally:
        真人触摸.找触摸屏 = 原
    assert 命令们 and "cat >/dev/null 2>&1; pkill -P $B" in 命令们[0]


@pytest.mark.skipif(sys.platform == "win32", reason="要类 Unix 的 sh")
def test_念触摸的自己断了_整条连线也结束_这边才知道重连():
    """agy 审出来的：手机那头 cat 断了、连线还挂着，就永远听不到人碰屏幕。"""
    命令 = 真人触摸.守着念.format("/dev/null").replace("sleep 1", "sleep 0.2")
    进 = subprocess.Popen(["sh", "-c", 命令], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        assert 进.stdout.read() == b"" and 进.wait(timeout=5) is not None        # stdin 还开着
    finally:
        进.kill()


def test_认触摸屏时已经叫停_不再开进程(monkeypatch):
    开 = []
    听 = 真人触摸.真人触摸监听(NS(adb路径="adb", 设备序列号="x", 执行=lambda *a, **k: 听._停.set() or "", 构造设备命令=lambda *a: list(a[2]), _ADB子进程环境=lambda: None),
                     None, None, None, 开进程=lambda *a, **k: 开.append(1))
    monkeypatch.setattr(真人触摸, "找触摸屏", lambda _: "/dev/input/event2")
    听._听()
    assert not 开


def test_关掉省电以后_你自己改过的帧率不盖(tmp_path):
    文件 = tmp_path / "bluestacks.conf"
    文件.write_text(f'bst.instance.{BlueStacks设置.默认实例}.max_fps="120"\n', encoding="utf-8")
    assert BlueStacks设置.换帧率(False, "60", 文件, 检查运行=False) is None and '"120"' in 文件.read_text(encoding="utf-8")
