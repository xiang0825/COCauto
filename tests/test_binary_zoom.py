"""只测试手势生成、假传输与离线视距比较，不运行真机脚本。"""
import struct
import os
import shlex
import subprocess
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from 模块.连续捏合 import 捏合参数, 生成事件帧, 编码, 生成手势命令, 执行捏合, 比较手势
from 模块.ADB设备操作类 import ADB设备操作类, ADB错误
from 任务流程.基础任务框架 import 任务上下文


@pytest.mark.parametrize("位数,格式", [(32, "<iiHHi"), (64, "<qqHHi")])
@pytest.mark.parametrize("方向", [0, 1])
def test_事件编号落抬顺序范围与编码(位数, 格式, 方向):
    帧 = 生成事件帧(32767, 32767, 捏合参数(), 1600, 方向)
    当前指 = 0
    活跃 = set()
    变化 = []
    for 等待, 数据 in 帧:
        assert 数据[-1] == (0, 0, 0) and 等待 >= 0
        assert [r[2:] for r in struct.iter_unpack(格式, 编码(数据, 位数))] == list(数据)
        for 类型, 代码, 值 in 数据:
            if (类型, 代码) == (3, 47):
                当前指 = 值
            elif (类型, 代码) == (3, 57):
                if 值 >= 0:
                    assert 值 == 1600 + 当前指
                    活跃.add(当前指)
                else:
                    活跃.discard(当前指)
            elif 类型 == 3 and 代码 in (53, 54):
                assert 0 <= 值 <= 32767
        if not 变化 or 活跃 != 变化[-1]:
            变化.append(活跃.copy())
    assert 变化 == [set(), {0}, {0, 1}, {0}, set()]
    assert 帧[-1][1][-2] == (1, 330, 0)


def test_一次下发且中断仍有双指释放():
    设备 = SimpleNamespace(停止事件=threading.Event(), _验证输入前台=Mock())
    设备._设备shell脚本参数 = lambda 脚本: [脚本]
    发送 = []

    def 假发送(参数, **_):
        发送.append(参数[0])
        if len(发送) == 1:
            设备.停止事件.set()
            raise TimeoutError("模拟传输中断")
    设备.执行 = 假发送
    with pytest.raises(TimeoutError):
        执行捏合(设备, ("/dev/input/event2", 32767, 32767), 捏合参数(), 1600, 0)
    assert len(发送) == 2
    assert "trap" in 发送[0] and "sendevent" not in 发送[0]
    assert 发送[1].count("printf") == 1
    设备.执行 = Mock()
    assert not 执行捏合(设备, ("/dev/input/event2", 32767, 32767), 捏合参数(), 1602, 0)
    设备.执行.assert_not_called()


def test_禁止错误设备和越界参数():
    with pytest.raises(ValueError):
        生成手势命令("未知设备", 生成事件帧(800, 600, 捏合参数(), 1600, 0), 64)
    with pytest.raises(ValueError):
        捏合参数(起点比例=0.9)
    with pytest.raises(ValueError):
        捏合参数(间隔毫秒=0)


def _改写到文件(脚本, 目录, 路径):
    return (脚本.replace("/data/local/tmp", shlex.quote(str(目录)))
            .replace(" of=/dev/input/event2", "").replace(" conv=notrunc 2>/dev/null", f" 2>/dev/null >>{shlex.quote(str(路径))}"))


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell 二进制检查仅用于 macOS/Linux")
@pytest.mark.parametrize("位数", [32, 64])
def test_shell输出是真正的二进制事件流(tmp_path, 位数):
    """真机按整包写；这里把 dd 的输出接到普通文件末尾，再逐字节核对。"""
    帧 = 生成事件帧(32767, 32767, 捏合参数(步数=4, 位数=位数), 1600, 0)
    路径 = tmp_path / "events.bin"
    脚本 = _改写到文件(生成手势命令("/dev/input/event2", 帧, 位数), tmp_path, 路径)
    subprocess.run(["sh", "-c", 脚本], check=True, timeout=4)
    assert 路径.read_bytes() == b"".join(编码(事件, 位数) for _, 事件 in [*帧, 帧[0]])   # 收尾再抬一次指
    assert list(tmp_path.glob("coc_zoom_*")) == []      # 临时文件删掉了


@pytest.mark.skipif(os.name == "nt", reason="POSIX 信号处理仅用于 macOS/Linux")
def test_shell中断时退出处理器释放两根手指(tmp_path):
    帧 = 生成事件帧(32767, 32767, 捏合参数(步数=4), 1600, 0)
    路径 = tmp_path / "events.bin"
    睡眠 = tmp_path / "sleep"
    睡眠.write_text('#!/bin/sh\nkill -TERM "$PPID"\n', encoding="utf-8")
    睡眠.chmod(0o755)
    脚本 = _改写到文件(生成手势命令("/dev/input/event2", 帧, 64), tmp_path, 路径)
    结果 = subprocess.run(["sh", "-c", 脚本], timeout=4,
                        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"})
    assert 结果.returncode != 0
    assert 路径.read_bytes().endswith(编码(帧[0][1], 64))


def test_补释放也失败时保留原始传输错误():
    设备 = SimpleNamespace(停止事件=threading.Event(), _验证输入前台=Mock())
    设备._设备shell脚本参数 = lambda 脚本: [脚本]
    设备.执行 = Mock(side_effect=[TimeoutError("第一次超时"), OSError("补释放失败")])
    with pytest.raises(TimeoutError, match="第一次超时"):
        执行捏合(设备, ("/dev/input/event2", 32767, 32767), 捏合参数(), 1600, 0)


def test_手势传输超时时不重放落指():
    设备 = ADB设备操作类.__new__(ADB设备操作类)
    设备.adb路径, 设备.设备序列号 = "fake-adb", "fake-device"
    设备._命令锁 = threading.Lock()
    设备._ADB熔断截止时间 = 0
    设备._运行ADB命令 = Mock(side_effect=subprocess.TimeoutExpired("fake-adb", 1))
    设备._记录传输失败 = Mock()
    设备._尝试恢复ADB连接 = Mock()
    with pytest.raises(ADB错误, match="超时"):
        设备.执行(["shell", "fake-command"], timeout=1, 允许重试=False)
    设备._运行ADB命令.assert_called_once()
    设备._尝试恢复ADB连接.assert_not_called()


def test_二进制手势调用禁用底层重试():
    设备 = SimpleNamespace(停止事件=threading.Event(), _验证输入前台=Mock())
    设备._设备shell脚本参数 = lambda 脚本: [脚本]
    设备.执行 = Mock()
    assert 执行捏合(设备, ("/dev/input/event2", 32767, 32767), 捏合参数(), 1600, 0)
    assert 设备.执行.call_args.kwargs["允许重试"] is False


def test_非BlueStacks拒绝把旧路径当连续手势():
    设备 = ADB设备操作类.__new__(ADB设备操作类)
    设备._验证目标 = Mock()
    设备._是MuMu连接 = Mock(return_value=True)
    设备._验证输入前台 = Mock()
    设备._获取MuMu触摸事件设备 = Mock()
    with pytest.raises(ValueError, match="BlueStacks"):
        设备.游戏内拉远视距(次数=1, 连续参数=捏合参数())
    设备._获取MuMu触摸事件设备.assert_not_called()


def test_没有经过真机标定时不会猜测回拖坐标():
    ctx = 任务上下文.__new__(任务上下文)
    ctx.页面恢复失败 = False
    ctx.设备 = SimpleNamespace(滑动=Mock(return_value=True))
    ctx._视距自检确认主世界主页 = Mock(return_value=True)
    ctx._视距自检取新帧 = Mock(return_value=np.zeros((600, 800, 3), np.uint8))
    ctx.评估最远视距外围地形 = Mock(return_value=(True, "上=0.95 左=0.95 右=0.95"))
    assert not ctx._复位偏移镜头("上=0.95 左=0.95 右=0.95")
    ctx.设备.滑动.assert_not_called()


def test_连续手势满屏树林至少再捏一次():
    ctx = 任务上下文.__new__(任务上下文)
    ctx.页面恢复失败 = False
    ctx.停止事件 = threading.Event()
    ctx.继续事件 = threading.Event()
    ctx.继续事件.set()
    ctx.设备 = SimpleNamespace(连续捏合参数=捏合参数(), 游戏内拉远视距=Mock(return_value=True))
    画面 = np.zeros((600, 800, 3), np.uint8)
    ctx.op = SimpleNamespace(获取屏幕图像cv=Mock(return_value=画面))
    ctx.置脚本状态 = Mock()
    ctx.脚本延时 = Mock()
    ctx._当前帧已达最远视距 = Mock(return_value=False)
    ctx.评估最远视距外围地形 = Mock(return_value=(True, "上=0.97 左=0.94 右=0.95"))
    ctx.评估拉远前后画面无变化 = Mock(return_value=(True, 1.0))
    ctx._复位偏移镜头 = Mock(return_value=False)
    assert not ctx.游戏内拉远视距(最大重试次数=2)
    assert ctx.设备.游戏内拉远视距.call_count == 2
    ctx._复位偏移镜头.assert_called_once()


def test_连续手势满屏树林即使模板命中也需要复核():
    ctx = 任务上下文.__new__(任务上下文)
    ctx.页面恢复失败 = False
    ctx.停止事件 = threading.Event()
    ctx.继续事件 = threading.Event()
    ctx.继续事件.set()
    ctx.设备 = SimpleNamespace(连续捏合参数=捏合参数(), 游戏内拉远视距=Mock(return_value=True))
    ctx.op = SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8)))
    ctx.置脚本状态 = Mock()
    ctx.脚本延时 = Mock()
    ctx._当前帧已达最远视距 = Mock(return_value=True)
    ctx.评估最远视距外围地形 = Mock(return_value=(True, "上=0.97 左=0.94 右=0.95"))
    ctx.评估拉远前后画面无变化 = Mock(return_value=(True, 1.0))
    ctx._复位偏移镜头 = Mock(return_value=False)
    assert not ctx.游戏内拉远视距(最大重试次数=2)
    assert ctx.设备.游戏内拉远视距.call_count == 2


def test_连续手势中途暂停后不再发送下一次手势():
    ctx = 任务上下文.__new__(任务上下文)
    ctx.页面恢复失败 = False
    ctx.停止事件 = threading.Event()
    ctx.继续事件 = threading.Event()
    ctx.继续事件.set()
    def 假捏合(**_):
        ctx.继续事件.clear()
        return True
    ctx.设备 = SimpleNamespace(连续捏合参数=捏合参数(), 游戏内拉远视距=Mock(side_effect=假捏合))
    ctx.op = SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8)))
    ctx.置脚本状态 = Mock()
    ctx.脚本延时 = Mock()
    ctx._当前帧已达最远视距 = Mock(return_value=False)
    assert not ctx.游戏内拉远视距(最大重试次数=2)
    assert ctx.设备.游戏内拉远视距.call_count == 1


@pytest.mark.parametrize("视觉验证,有截图", [(False, True), (True, False)])
def test_连续手势缺少视觉验证时禁止发送(视觉验证, 有截图):
    ctx = 任务上下文.__new__(任务上下文)
    ctx.设备 = SimpleNamespace(连续捏合参数=捏合参数(), 游戏内拉远视距=Mock(return_value=True))
    ctx.op = SimpleNamespace(获取屏幕图像cv=Mock() if 有截图 else None)
    ctx.置脚本状态 = Mock()
    assert not ctx.游戏内拉远视距(视觉验证=视觉验证)
    ctx.设备.游戏内拉远视距.assert_not_called()


def test_比较器每种五次并拒绝运行中或未知画面(tmp_path):
    画面 = np.full((600, 800, 3), 90, np.uint8)
    设备 = SimpleNamespace(游戏内拉远视距=Mock(return_value=True))
    参数们 = [捏合参数(), 捏合参数(步数=8)]
    for 运行, 安全 in [(True, True), (False, False)]:
        with pytest.raises(RuntimeError):
            比较手势(设备, lambda: 画面, lambda _: 安全, lambda: 运行, tmp_path, 参数们, 等待=lambda _: None)
    设备.游戏内拉远视距.assert_not_called()
    结果 = 比较手势(设备, lambda: 画面, lambda _: True, lambda: False, tmp_path, 参数们, 等待=lambda _: None)
    assert len(结果) == 10 and len(list(tmp_path.glob("*.png"))) == 20
    assert 设备.游戏内拉远视距.call_count == 10


def test_等待人工准备期间程序启动时不再截图(tmp_path):
    设备 = SimpleNamespace(游戏内拉远视距=Mock(return_value=True))
    截图 = Mock()
    正在运行 = Mock(side_effect=[False, True])
    with pytest.raises(RuntimeError):
        比较手势(设备, 截图, lambda _: True, 正在运行, tmp_path, [捏合参数()],
             准备=lambda *_: None)
    截图.assert_not_called()
    设备.游戏内拉远视距.assert_not_called()


def test_手势期间程序启动时不再截图(tmp_path):
    画面 = np.zeros((600, 800, 3), np.uint8)
    截图 = Mock(return_value=画面)
    设备 = SimpleNamespace(游戏内拉远视距=Mock(return_value=True))
    正在运行 = Mock(side_effect=[False, False, False, False, True])
    with pytest.raises(RuntimeError):
        比较手势(设备, 截图, lambda _: True, 正在运行, tmp_path, [捏合参数()],
             等待=lambda _: None)
    assert 截图.call_count == 2
    设备.游戏内拉远视距.assert_called_once()


def test_脚本用假设备完成并保留结果(tmp_path, monkeypatch):
    from scripts.测试拉远 import 运行参数组合

    画面 = np.full((600, 800, 3), 90, np.uint8)
    设备 = SimpleNamespace(获取屏幕图像cv=Mock(return_value=画面), 游戏内拉远视距=Mock(return_value=True))
    monkeypatch.setattr("模块.连续捏合.time.sleep", lambda _: None)
    结果 = 运行参数组合(设备, lambda _: True, lambda: False, tmp_path, [捏合参数(步数=4)],
                    输入=lambda _: "", 等待=lambda _: None)
    assert len(结果) == 5 and (tmp_path / "结果.json").exists()
    assert 设备.游戏内拉远视距.call_count == 5


def test_脚本进程锁缺失或被占用时拒绝开始(tmp_path):
    fcntl = pytest.importorskip("fcntl")
    from scripts.测试拉远 import 取得独占锁

    锁文件 = tmp_path / "cocauto.lock"
    with pytest.raises(RuntimeError):
        with 取得独占锁(锁文件):
            pass
    锁文件.write_text("")
    with 锁文件.open("r") as 已运行:
        fcntl.flock(已运行, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError):
            with 取得独占锁(锁文件):
                pass
    with 取得独占锁(锁文件):
        pass
