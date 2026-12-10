"""阶段1离线单测：免 Root 实体 Android 手机控制（全 mock，绝不触碰真机与正式库）。"""
from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from 数据库.任务数据库 import 任务数据库, 机器人设置
from 应用.控制器 import 应用控制器
from 应用.设备服务 import 设备服务, 连接表单, 设置允许实体设备
from 模块 import Scrcpy控制
from 模块 import 模拟器探测
from 模块.ADB设备操作类 import ADB设备信息, ADB设备操作类, ADB错误


def _完成结果(stdout="", stderr="", returncode=0):
    return subprocess.CompletedProcess(
        args=["adb"],
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


def _构造伪ADB文件(tmp_path: Path, 名称: str = "adb") -> Path:
    文件 = tmp_path / 名称
    文件.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    return 文件


# ====================================================================== 1. ADB 路径与端口
def test_候选ADB路径_默认与实体设备模式优先级(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr("shutil.which", lambda _: None)
    monkeypatch.delenv("ANDROID_HOME", raising=False)
    monkeypatch.delenv("ANDROID_SDK_ROOT", raising=False)

    默认列表 = [str(p) for p in ADB设备操作类._候选ADB路径(允许实体设备=False)]
    实体列表 = [str(p) for p in ADB设备操作类._候选ADB路径(允许实体设备=True)]

    sdk_adb = str(tmp_path / "Library" / "Android" / "sdk" / "platform-tools" / "adb")
    bs_adb = "/Applications/BlueStacks.app/Contents/MacOS/hd-adb"

    assert 默认列表.index(bs_adb) < 默认列表.index(sdk_adb)
    assert 实体列表.index(sdk_adb) < 实体列表.index(bs_adb)
    assert ADB设备操作类._ADB子进程环境()["ANDROID_ADB_SERVER_PORT"] == "5038"


# ====================================================================== 2. scrcpy-server 资产与校验
def test_scrcpy服务端资产与打包配置一致():
    项目根 = Path(__file__).resolve().parents[1]
    jar路径 = 项目根 / "资源" / "工具" / "scrcpy-server.jar"
    元数据路径 = 项目根 / "资源" / "工具" / "scrcpy-server.json"

    assert jar路径.is_file()
    assert 元数据路径.is_file()

    元数据 = json.loads(元数据路径.read_text(encoding="utf-8"))
    assert 元数据["version"] == Scrcpy控制.SCRCPY_SERVER版本 == "5.0.1"
    assert 元数据["sha256"] == Scrcpy控制.SCRCPY_SERVER_SHA256
    assert Scrcpy控制.计算文件SHA256(jar路径) == Scrcpy控制.SCRCPY_SERVER_SHA256
    assert Scrcpy控制.校验Scrcpy服务端文件(jar路径) == jar路径

    for spec名 in ("自动脚本_mac.spec", "自动脚本.spec"):
        文本 = (项目根 / spec名).read_text(encoding="utf-8")
        assert '".jar"' in 文本


def test_scrcpy服务端SHA256不匹配拒绝(tmp_path):
    伪造jar = tmp_path / "scrcpy-server.jar"
    伪造jar.write_bytes(b"not-a-real-scrcpy-server")
    with pytest.raises(Scrcpy控制.Scrcpy错误, match="SHA256 校验失败"):
        Scrcpy控制.校验Scrcpy服务端文件(伪造jar)


# ====================================================================== 3. 数据库与控制器持久化
def test_机器人设置默认值与数据库持久化(tmp_path):
    默认设置 = 机器人设置()
    assert 默认设置.ADB允许实体设备 is False
    assert not hasattr(默认设置, "ADB自动调整16比9分辨率")

    db = 任务数据库(str(tmp_path / "test.db"))
    try:
        设置 = db.获取机器人设置("bot1")
        assert 设置.ADB允许实体设备 is False

        设置.ADB允许实体设备 = True
        db.保存机器人设置("bot1", 设置)

        重读 = db.获取机器人设置("bot1")
        assert 重读.ADB允许实体设备 is True
    finally:
        if hasattr(db, "关闭"):
            db.关闭()


def test_控制器保存任务设置不覆盖实体设备连接字段(tmp_path):
    db = 任务数据库(str(tmp_path / "ctrl.db"))
    try:
        设置 = db.获取机器人设置("main")
        设置.ADB设备序列号 = "R58N123456A"
        设置.ADB允许实体设备 = True
        db.保存机器人设置("main", 设置)

        assert "ADB允许实体设备" in 应用控制器.连接字段

        伪控 = object.__new__(应用控制器)
        伪控.数据库 = db
        伪控.实例ID = "main"
        伪控._设置缓存 = None

        旧界面设置 = 机器人设置(ADB允许实体设备=False)
        伪控.保存任务设置(旧界面设置)

        最新 = db.获取机器人设置("main")
        assert 最新.ADB设备序列号 == "R58N123456A"
        assert 最新.ADB允许实体设备 is True
    finally:
        if hasattr(db, "关闭"):
            db.关闭()


# ====================================================================== 4. 实体设备门禁与探测
def test_默认模式拦截实体设备_显式开启后放行(tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)
    真机行 = "R58N123456A device usb:1-1 product:a55x model:SM_A5560 device:a55x transport_id:1\n"

    def 假runner(cmd, **kwargs):
        assert kwargs["env"]["ANDROID_ADB_SERVER_PORT"] == "5038"
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout="List of devices attached\n" + 真机行)
        if "pm" in cmd and "path" in cmd:
            return _完成结果(stdout="package:/data/app/com.supercell.clashofclans/base.apk\n")
        if "dumpsys" in cmd:
            return _完成结果(stdout="topResumedActivity=ActivityRecord{u0 com.supercell.clashofclans/.GameApp}\n")
        return _完成结果()

    默认设备 = ADB设备操作类(
        str(adb文件),
        "R58N123456A",
        runner=假runner,
        自动检测路径=False,
        允许实体设备=False,
    )
    with pytest.raises(ADB错误, match="实体 Android 设备"):
        默认设备.确认在线()

    with pytest.raises(ADB错误, match="没有可自动绑定的模拟器"):
        ADB设备操作类.自动选择游戏设备(
            str(adb文件),
            runner=假runner,
            自动检测路径=False,
            允许实体设备=False,
        )

    允许设备 = ADB设备操作类(
        str(adb文件),
        "R58N123456A",
        runner=假runner,
        自动检测路径=False,
        允许实体设备=True,
    )
    在线 = 允许设备.确认在线()
    assert 在线.序列号 == "R58N123456A"
    assert 在线.疑似实体设备 is True
    assert 允许设备._是实体设备连接() is True

    自动选中 = ADB设备操作类.自动选择游戏设备(
        str(adb文件),
        runner=假runner,
        自动检测路径=False,
        允许实体设备=True,
    )
    assert 自动选中.序列号 == "R58N123456A"


def test_模拟器探测默认排除实体机_开启包含实体设备放行(tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)
    真机行 = "R58N999999B device usb:1-2 product:panther model:Pixel_7 device:panther\n"

    def 假runner(cmd, **kwargs):
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout="List of devices attached\n" + 真机行)
        if "pm" in cmd:
            return _完成结果(stdout="package:/data/app/com.supercell.clashofclans/base.apk\n")
        if "dumpsys" in cmd:
            return _完成结果(stdout="topResumedActivity=ActivityRecord{u0 com.supercell.clashofclans/.GameApp}\n")
        return _完成结果()

    默认结果 = 模拟器探测.检测(
        已保存adb路径=str(adb文件),
        发现=lambda: [],
        端口探测=lambda _: False,
        runner=假runner,
        包含实体设备=False,
    )
    assert 默认结果.条目 == []
    assert any("已排除疑似实体手机" in 行 for 行 in 默认结果.日志)

    允许结果 = 模拟器探测.检测(
        已保存adb路径=str(adb文件),
        发现=lambda: [],
        端口探测=lambda _: False,
        runner=假runner,
        包含实体设备=True,
    )
    assert len(允许结果.条目) == 1
    assert 允许结果.条目[0].类型 == "实体手机"
    assert 允许结果.条目[0].序列号 == "R58N999999B"
    assert 允许结果.条目[0].推荐 is True


def test_连接已保存网络设备_局域网兼容与公网拒绝(tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)
    已执行: list[list[str]] = []

    def 假runner(cmd, **kwargs):
        已执行.append(list(cmd))
        assert kwargs["env"]["ANDROID_ADB_SERVER_PORT"] == "5038"
        return _完成结果(stdout="connected")

    默认模式 = ADB设备操作类(
        str(adb文件), "192.168.1.88:5555",
        runner=假runner, 自动检测路径=False, 允许实体设备=False,
    )
    默认模式._连接已保存网络设备()
    assert 已执行 == []

    实体局域网 = ADB设备操作类(
        str(adb文件), "192.168.1.88:5555",
        runner=假runner, 自动检测路径=False, 允许实体设备=True,
    )
    实体局域网._连接已保存网络设备()
    assert len(已执行) == 1
    assert 已执行[0][-2:] == ["connect", "192.168.1.88:5555"]

    已执行.clear()
    公网地址 = ADB设备操作类(
        str(adb文件), "8.8.8.8:5555",
        runner=假runner, 自动检测路径=False, 允许实体设备=True,
    )
    公网地址._连接已保存网络设备()
    assert 已执行 == []


# ====================================================================== 5. Scrcpy 协议与生命周期
def test_scrcpy触控报文编码与双指捏合序列():
    报文 = Scrcpy控制.编码触控事件(
        Scrcpy控制.ACTION_DOWN, 0, 420, 300, 1920, 1080
    )
    assert len(报文) == 32
    解析 = struct.unpack(">BBqiiHHHii", 报文)
    assert 解析 == (2, 0, 0, 420, 300, 1920, 1080, 0xFFFF, 0, 0)

    抬起 = Scrcpy控制.编码触控事件(
        Scrcpy控制.ACTION_UP, 1, 1056, 562, 1920, 1080
    )
    assert struct.unpack(">BBqiiHHHii", 抬起)[7] == 0

    序列 = Scrcpy控制.生成双指捏合事件序列(1920, 1080, 步数=6)
    # 2 DOWN + 6*2 MOVE + 2 UP = 16 packets
    assert len(序列) == 16
    assert all(len(包) == 32 for 包, _ in 序列)
    首动作 = [struct.unpack(">BBqiiHHHii", 包)[:3] for 包, _ in 序列[:2]]
    assert 首动作 == [(2, 0, 0), (2, 0, 1)]
    尾动作 = [struct.unpack(">BBqiiHHHii", 包)[:3] for 包, _ in 序列[-2:]]
    assert 尾动作 == [(2, 1, 1), (2, 1, 0)]


def test_scrcpy纯控制会话正常流程与清理(tmp_path):
    记录命令: list[list[str]] = []
    记录环境: list[dict] = []
    发送数据包: list[bytes] = []

    class 假Socket:
        def __init__(self):
            self.已关闭 = False
            self.timeout = None

        def settimeout(self, t):
            self.timeout = t

        def recv(self, n):
            return b"\x00"

        def sendall(self, data):
            发送数据包.append(data)

        def close(self):
            self.已关闭 = True

    class 假Popen:
        def __init__(self, cmd, **kwargs):
            self.cmd = list(cmd)
            self.env = kwargs["env"]
            self.returncode = None
            self.已终止 = False
            self.stdout = MagicMock()
            self.stderr = MagicMock()

        def poll(self):
            return self.returncode

        def terminate(self):
            self.已终止 = True
            self.returncode = 0

        def wait(self, timeout=None):
            self.returncode = 0
            return 0

        def kill(self):
            self.returncode = -9

    popen实例列表: list[假Popen] = []
    socket实例列表: list[假Socket] = []

    def 假runner(cmd, **kwargs):
        记录命令.append(list(cmd))
        记录环境.append(kwargs["env"])
        return _完成结果()

    def 假popen(cmd, **kwargs):
        p = 假Popen(cmd, **kwargs)
        popen实例列表.append(p)
        return p

    def 假socket(addr, timeout=None):
        assert addr == ("127.0.0.1", 27183)
        s = 假Socket()
        socket实例列表.append(s)
        return s

    前置计数 = [0]
    成功 = Scrcpy控制.双指拉远视距(
        "/mock/adb",
        "R58N123456A",
        1920,
        1080,
        次数=2,
        步数=5,
        前置检查=lambda: 前置计数.__setitem__(0, 前置计数[0] + 1),
        runner=假runner,
        popen_factory=假popen,
        socket_factory=假socket,
        port_allocator=lambda: 27183,
        sleep_fn=lambda _: None,
    )
    assert 成功 is True
    assert 前置计数[0] == 2
    assert len(发送数据包) == 2 * (2 + 5 * 2 + 2)
    assert all(env["ANDROID_ADB_SERVER_PORT"] == "5038" for env in 记录环境)
    assert popen实例列表[0].env["ANDROID_ADB_SERVER_PORT"] == "5038"
    assert "video=false" in popen实例列表[0].cmd
    assert "audio=false" in popen实例列表[0].cmd
    assert "control=true" in popen实例列表[0].cmd
    assert popen实例列表[0].已终止 is True
    assert socket实例列表[0].已关闭 is True
    assert any(cmd[-3:] == ["forward", "--remove", "tcp:27183"] for cmd in 记录命令)
    # 手机上不留文件：推送的 jar 在会话关闭（服务端结束后）删除
    推送序号 = next(i for i, c in enumerate(记录命令) if "push" in c)
    删除序号 = next(
        i for i, c in enumerate(记录命令)
        if c[-3:] == ["rm", "-f", Scrcpy控制.SCRCPY_设备端路径]
    )
    assert 推送序号 < 删除序号
    assert 删除序号 == len(记录命令) - 1


def test_scrcpy握手超时清理不留僵尸():
    记录命令: list[list[str]] = []

    class 卡死Popen:
        def __init__(self, cmd, **kwargs):
            self.returncode = None
            self.已终止 = False
            self.已强杀 = False
            self.stdout = MagicMock()
            self.stderr = MagicMock()

        def poll(self):
            return self.returncode

        def terminate(self):
            self.已终止 = True

        def wait(self, timeout=None):
            if not self.已强杀:
                raise subprocess.TimeoutExpired(cmd="app_process", timeout=timeout or 1.0)
            self.returncode = -9
            return -9

        def kill(self):
            self.已强杀 = True

    进程列表: list[卡死Popen] = []

    def 假runner(cmd, **kwargs):
        记录命令.append(list(cmd))
        return _完成结果()

    def 假popen(cmd, **kwargs):
        p = 卡死Popen(cmd, **kwargs)
        进程列表.append(p)
        return p

    def 假socket(addr, timeout=None):
        raise OSError("connection refused")

    with pytest.raises(Scrcpy控制.Scrcpy错误, match="超时"):
        Scrcpy控制.双指拉远视距(
            "/mock/adb",
            "R58N123456A",
            1920,
            1080,
            runner=假runner,
            popen_factory=假popen,
            socket_factory=假socket,
            port_allocator=lambda: 27184,
            sleep_fn=lambda _: None,
            连接超时秒=1.0,
        )
    assert len(进程列表) == 1
    assert 进程列表[0].已终止 is True
    assert 进程列表[0].已强杀 is True
    assert any(cmd[-3:] == ["forward", "--remove", "tcp:27184"] for cmd in 记录命令)


def test_实体机游戏内拉远视距走Scrcpy分支(monkeypatch, tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)
    真机行 = "R58N123456A device usb:1-1 product:a55x model:SM_A5560\n"

    def 假runner(cmd, **kwargs):
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout="List of devices attached\n" + 真机行)
        if "wm" in cmd and "size" in cmd:
            return _完成结果(stdout="Physical size: 1080x1920\n")
        if "dumpsys" in cmd and "window" in cmd:
            return _完成结果(stdout="mCurrentRotation=ROTATION_90\n")
        if "dumpsys" in cmd:
            return _完成结果(stdout="topResumedActivity=ActivityRecord{u0 com.supercell.clashofclans/.GameApp}\n")
        return _完成结果()

    设备 = ADB设备操作类(
        str(adb文件),
        "R58N123456A",
        runner=假runner,
        自动检测路径=False,
        允许实体设备=True,
    )
    设备.设置目标包名("com.supercell.clashofclans")

    调用记录: list[dict] = []

    def 假scrcpy(adb路径, 序列号, 宽, 高, **kwargs):
        调用记录.append({"adb": adb路径, "serial": 序列号, "w": 宽, "h": 高, **kwargs})
        if callable(kwargs.get("前置检查")):
            kwargs["前置检查"]()
        return True

    monkeypatch.setattr(Scrcpy控制, "双指拉远视距", 假scrcpy)
    # 原生 2700×1224 长屏手机：scrcpy 注入必须用原生尺寸，而不是虚拟 16:9 尺寸。
    import numpy as np

    原生图 = np.zeros((1224, 2700, 3), dtype=np.uint8)
    monkeypatch.setattr(
        设备, "获取屏幕图像cv",
        lambda *a, **k: (设备._原生画面转虚拟16比9(原生图), 设备.记录截图尺寸(2176, 1224))[0],
    )
    assert 设备.游戏内拉远视距(次数=2, 间隔毫秒=120) is True
    assert len(调用记录) == 1
    assert 调用记录[0]["serial"] == "R58N123456A"
    assert (调用记录[0]["w"], 调用记录[0]["h"]) == (2700, 1224)
    assert 调用记录[0]["adb环境"]["ANDROID_ADB_SERVER_PORT"] == "5038"


# ====================================================================== 7. 设备服务与机器人生命周期
def test_设备连接页实体手机开关默认关闭且取消二次确认回退(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication
    from 界面 import 页面_设备连接 as 页面模块

    app = QApplication.instance() or QApplication(["-platform", "offscreen"])
    assert app is not None

    db = 任务数据库(str(tmp_path / "ui.db"))
    try:
        假控 = SimpleNamespace(
            数据库=db,
            实例ID="bot_ui",
            设置已变更=lambda: None,
        )
        假上下文 = SimpleNamespace(
            控制器=假控,
            记录操作=lambda _: None,
        )
        页面 = 页面模块.设备连接页(假上下文)
        页面.载入()
        assert 页面.允许实体设备.isChecked() is False
        assert not hasattr(页面, "自动调整16比9")
        assert not hasattr(页面, "恢复分辨率按钮")

        # 用户取消二次确认 -> 自动回退为关闭
        monkeypatch.setattr(页面模块, "确认", lambda *args, **kwargs: False)
        页面.允许实体设备.setChecked(True)
        assert 页面.允许实体设备.isChecked() is False
        assert db.获取机器人设置("bot_ui").ADB允许实体设备 is False

        # 用户确认二次确认 -> 持久化为开启
        monkeypatch.setattr(页面模块, "确认", lambda *args, **kwargs: True)
        页面.允许实体设备.setChecked(True)
        assert 页面.允许实体设备.isChecked() is True
        assert db.获取机器人设置("bot_ui").ADB允许实体设备 is True
    finally:
        if hasattr(db, "关闭"):
            db.关闭()


# ====================================================================== 8. 审查加固
def test_双指捏合中途失败发送CANCEL不补UP():
    class 半路断开会话(Scrcpy控制.Scrcpy控制会话):
        def __init__(self):
            super().__init__("/mock/adb", "R58N123456A", sleep_fn=lambda _: None)
            self.已发送: list[bytes] = []

        def 发送原始消息(self, 数据: bytes) -> None:
            if len(self.已发送) == 3 and 数据[1] != Scrcpy控制.ACTION_CANCEL:
                self.已发送.append(b"")
                raise Scrcpy控制.Scrcpy错误("socket closed")
            self.已发送.append(数据)

    会话 = 半路断开会话()
    with pytest.raises(Scrcpy控制.Scrcpy错误):
        会话.双指捏合拉远(1920, 1080, 步数=5)
    最后 = 会话.已发送[-1]
    assert 最后[0] == Scrcpy控制.TYPE_INJECT_TOUCH_EVENT
    assert 最后[1] == Scrcpy控制.ACTION_CANCEL
    assert not any(包 and 包[1] == Scrcpy控制.ACTION_UP for 包 in 会话.已发送)


# ====================================================================== 9. 二次审查修复
@pytest.mark.parametrize(
    ("序列号", "描述"),
    [
        ("127.0.0.1:7555", "product:MuMu model:MuMu device:mumu"),
        ("127.0.0.1:62001", "product:SM-G977N model:SM_G977N device:star2lte"),
        ("127.0.0.1:21503", "product:MEmu model:MEmu"),
        ("localhost:5037", "model:SM_A5560"),
        ("emulator-5554", "model:SM_A5560"),
    ],
)
def test_开关开启时本机回环与emulator序列号绝不算实体手机(tmp_path, 序列号, 描述):
    adb文件 = _构造伪ADB文件(tmp_path)

    def 假runner(cmd, **kwargs):
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout=f"List of devices attached\n{序列号} device {描述}\n")
        return _完成结果()

    设备 = ADB设备操作类(
        str(adb文件), 序列号, runner=假runner, 自动检测路径=False, 允许实体设备=True,
    )
    assert 设备._是实体设备连接() is False
    try:
        设备.确认在线()
    except ADB错误:
        pass
    assert 设备._是实体设备连接() is False


def test_已知在线设备信息优先于序列号猜测(tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)
    设备 = ADB设备操作类(
        str(adb文件), "192.168.1.20:5555", 自动检测路径=False, 允许实体设备=True,
    )
    设备._最近在线确认设备 = ADB设备信息("192.168.1.20:5555", "device", "product:genymotion model:Genymotion")
    assert 设备._是实体设备连接() is False
    # 型号不在品牌清单里的 USB 真机由 usb: 传输标记识别
    设备._最近在线确认设备 = ADB设备信息("192.168.1.20:5555", "device", "usb:1-1 product:Spacewar model:A063")
    assert 设备._是实体设备连接() is True
    设备._最近在线确认设备 = ADB设备信息("192.168.1.20:5555", "device", "model:Pixel_8")
    assert 设备._是实体设备连接() is True


def test_scrcpy每次会话推送并在关闭时删除jar_启动失败也删除():
    记录命令: list[list[str]] = []

    def 假runner(cmd, **kwargs):
        记录命令.append(list(cmd))
        if "push" in cmd:
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=5)
        return _完成结果()

    会话 = Scrcpy控制.Scrcpy控制会话("/mock/adb", "R58N123456A", runner=假runner)
    with pytest.raises(Exception):
        会话.启动()
    # 推送超时（可能已写入一部分）也要删除手机端文件
    assert any(c[-3:] == ["rm", "-f", Scrcpy控制.SCRCPY_设备端路径] for c in 记录命令)
    assert "cleanup=false" in 会话.构造服务端启动命令()
    assert Scrcpy控制.SCRCPY_设备端路径 != "/data/local/tmp/scrcpy-server.jar"
    assert not any("sha256sum" in c for c in 记录命令)


# ====================================================================== 品牌清单外的实体手机
HONOR行 = "AE6RUT5303001758 device usb:17825792X product:ELP-NX9 model:ELP_NX9 device:HNELPX transport_id:3\n"


@pytest.mark.parametrize(
    "序列号,描述,期望",
    [
        # 品牌清单里没有的 USB 真机：usb: 传输即判为实体手机（rc187 曾把它当模拟器自动绑定）
        ("AE6RUT5303001758", "usb:17825792X product:ELP-NX9 model:ELP_NX9 device:HNELPX transport_id:3", True),
        # 没有 usb: 描述的纯硬件 serial 也是 USB 实体设备
        ("AE6RUT5303001758", "product:ELP-NX9 model:ELP_NX9", True),
        # 模拟器：emulator-N、本机端口、模拟器标记不受影响
        ("emulator-5554", "product:sdk_gphone model:sdk", False),
        ("127.0.0.1:16384", "product:a55x model:SM_A5560", False),
        ("127.0.0.1:5555", "product:ELP-NX9 model:ELP_NX9", False),
        ("192.168.1.20:5555", "product:ELP-NX9 model:ELP_NX9", False),
        ("ABC123", "product:bluestacks model:x", False),
    ],
)
def test_USB传输与硬件序列号判为实体设备(序列号, 描述, 期望):
    assert ADB设备信息(序列号, "device", 描述).疑似实体设备 is 期望


def test_开关关闭时品牌清单外的USB手机绝不被绑定或控制(tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)
    命令记录: list[list[str]] = []

    def 假runner(cmd, **kwargs):
        命令记录.append([str(c) for c in cmd])
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout="List of devices attached\n" + HONOR行)
        if "pm" in cmd and "path" in cmd:
            return _完成结果(stdout="package:/data/app/com.supercell.clashofclans/base.apk\n")
        if "dumpsys" in cmd:
            return _完成结果(stdout="topResumedActivity=ActivityRecord{u0 com.supercell.clashofclans/.GameApp}\n")
        return _完成结果()

    # 自动绑定（未保存 serial）：开关关闭时没有候选
    with pytest.raises(ADB错误, match="没有可自动绑定的模拟器"):
        ADB设备操作类.自动选择游戏设备(str(adb文件), runner=假runner, 自动检测路径=False, 允许实体设备=False)
    # 已保存 serial（例如旧版本误存为“已确认模拟器”）：开关关闭时拒绝截图和控制
    设备 = ADB设备操作类(str(adb文件), "AE6RUT5303001758", runner=假runner, 自动检测路径=False,
                      允许实体设备=False)
    with pytest.raises(ADB错误, match="实体 Android 设备"):
        设备.确认在线()
    with pytest.raises(ADB错误):
        设备.触控(100, 100)
    assert not any("input" in c or "screencap" in c for c in 命令记录)
    # 模拟器探测同样排除
    结果 = 模拟器探测.检测(
        已保存adb路径=str(adb文件), 发现=lambda: [], 端口探测=lambda _: False,
        runner=假runner, 包含实体设备=False,
    )
    assert 结果.条目 == []

    # 开关开启后才放行，并按实体手机处理
    允许 = ADB设备操作类(str(adb文件), "AE6RUT5303001758", runner=假runner, 自动检测路径=False,
                      允许实体设备=True)
    assert 允许.确认在线().疑似实体设备 is True
    assert 允许._是实体设备连接() is True


def test_实体手机P3截图只探测一次并转换为sRGB(tmp_path, monkeypatch):
    import numpy as np

    monkeypatch.setattr(ADB设备操作类, "_检查主机内存预算", lambda self: None)
    adb文件 = _构造伪ADB文件(tmp_path)
    探测次数 = []

    def 假runner(cmd, **kwargs):
        文本 = bool(kwargs.get("text"))
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout="List of devices attached\n" + HONOR行)
        if any("screencap | head" in str(c) for c in cmd):
            探测次数.append(1)
            out = "        2700        1224           1           2\n"
            return _完成结果(stdout=out if 文本 else out.encode())
        return _完成结果(stdout="" if 文本 else b"")

    设备 = ADB设备操作类(str(adb文件), "AE6RUT5303001758", runner=假runner, 自动检测路径=False,
                      允许实体设备=True)
    原生 = np.full((1224, 2700, 3), (60, 160, 80), dtype=np.uint8)
    一 = 设备._原生画面转虚拟16比9(原生)
    二 = 设备._原生画面转虚拟16比9(原生)
    assert len(探测次数) == 1 and 设备._截图色域P3 is True
    assert 一.shape[:2] == (1224, 2176)
    import cv2

    s原 = int(cv2.cvtColor(原生[:1, :1], cv2.COLOR_BGR2HSV)[0, 0, 1])
    s后 = int(cv2.cvtColor(一[612:613, 1088:1089], cv2.COLOR_BGR2HSV)[0, 0, 1])
    assert s后 > s原
    np.testing.assert_array_equal(一, 二)
    # 模拟器不探测、不转换
    设备2 = ADB设备操作类(str(adb文件), "emulator-5554", runner=假runner, 自动检测路径=False,
                       允许实体设备=False)
    图 = np.full((1080, 1920, 3), 100, dtype=np.uint8)
    assert 设备2._原生画面转虚拟16比9(图) is 图
    assert len(探测次数) == 1


# ====================================================================== 自动修复只换模拟器
def test_保存的手机掉线时绝不自动换到另一台手机(tmp_path):
    """开了实体手机开关、保存的手机 A 拔掉、另一台手机 B 插着：必须报错，不能改控 B。"""
    adb文件 = _构造伪ADB文件(tmp_path)

    def 假runner(cmd, **kwargs):
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout=(
                "List of devices attached\n"
                "ALNYUN3322G01202 device usb:17825792X product:HEY-W09 model:HEY_W09 device:HNHEY-Q\n"
            ))
        if "pm" in cmd and "path" in cmd:
            return _完成结果(stdout="package:/data/app/com.supercell.clashofclans/base.apk\n")
        if "dumpsys" in cmd:
            return _完成结果(stdout="topResumedActivity=ActivityRecord{u0 com.supercell.clashofclans/.GameApp}\n")
        return _完成结果()

    设备 = ADB设备操作类(
        str(adb文件), "AE6RUT5303001758", runner=假runner, 自动检测路径=True, 允许实体设备=True,
    )
    设备.设置目标包名("com.supercell.clashofclans")
    with pytest.raises(ADB错误, match="未出现在 CoC 专用 ADB"):
        设备.确认在线()
    assert 设备.设备序列号 == "AE6RUT5303001758"


def test_模拟器serial漂移时开关打开也只换到模拟器(tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)

    def 假runner(cmd, **kwargs):
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout=(
                "List of devices attached\n"
                "ALNYUN3322G01202 device usb:17825792X product:HEY-W09 model:HEY_W09 device:HNHEY-Q\n"
                "emulator-5556 device product:p3sxxx model:SM_G998B device:p3s\n"
            ))
        if "pm" in cmd and "path" in cmd:
            return _完成结果(stdout="package:/data/app/com.supercell.clashofclans/base.apk\n")
        if "dumpsys" in cmd:
            return _完成结果(stdout="topResumedActivity=ActivityRecord{u0 com.supercell.clashofclans/.GameApp}\n")
        return _完成结果()

    设备 = ADB设备操作类(
        str(adb文件), "emulator-5554", runner=假runner, 自动检测路径=True, 允许实体设备=True,
    )
    设备.设置目标包名("com.supercell.clashofclans")
    设备._确认BlueStacks竖屏原生 = lambda *a, **k: False
    在线 = 设备.确认在线()
    assert 在线.序列号 == "emulator-5556"


def test_专用server看不到USB时重启一次后找到手机(tmp_path, monkeypatch):
    """5038 被 BlueStacks hd-adb 的 server 占用时只列出模拟器；重启后 USB 手机出现。"""
    adb文件 = _构造伪ADB文件(tmp_path)
    状态 = {"已重启": False, "命令": []}

    def 假runner(cmd, **kwargs):
        状态["命令"].append(cmd[-1])
        if cmd[-1] == "kill-server":
            状态["已重启"] = True
            return _完成结果()
        if cmd[-2:] == ["devices", "-l"]:
            行 = "emulator-5554 device product:p3sxxx model:SM_G998B device:p3s\n"
            if 状态["已重启"]:
                行 += "ALNYUN3322G01202 device usb:17825792X product:HEY-W09 model:HEY_W09 device:HNHEY-Q\n"
            return _完成结果(stdout="List of devices attached\n" + 行)
        return _完成结果()

    monkeypatch.setattr(ADB设备操作类, "_全局最近ADB服务重置时间", float("-inf"))
    设备 = ADB设备操作类(
        str(adb文件), "ALNYUN3322G01202", runner=假runner, 自动检测路径=False, 允许实体设备=True,
    )
    设备._最近ADB服务重置时间 = float("-inf")
    在线 = 设备.确认在线()
    assert 在线.序列号 == "ALNYUN3322G01202"
    assert 状态["命令"].count("kill-server") == 1


def test_开关关闭时不为USB手机重启server(tmp_path, monkeypatch):
    adb文件 = _构造伪ADB文件(tmp_path)
    命令 = []

    def 假runner(cmd, **kwargs):
        命令.append(cmd[-1])
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout="List of devices attached\nemulator-5554 device product:p3sxxx model:SM_G998B\n")
        return _完成结果()

    monkeypatch.setattr(ADB设备操作类, "_全局最近ADB服务重置时间", float("-inf"))
    设备 = ADB设备操作类(
        str(adb文件), "ALNYUN3322G01202", runner=假runner, 自动检测路径=False, 允许实体设备=False,
    )
    设备._最近ADB服务重置时间 = float("-inf")
    with pytest.raises(ADB错误):
        设备.确认在线()
    assert "kill-server" not in 命令
