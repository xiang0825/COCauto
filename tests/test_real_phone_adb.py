"""阶段1离线单测：免 Root 实体 Android 手机控制（全 mock，绝不触碰真机与正式库）。"""
from __future__ import annotations

import atexit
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
from 应用.设备服务 import 设备服务, 连接表单, 设置允许实体设备, 设置自动调整16比9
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
    assert 默认设置.ADB自动调整16比9分辨率 is True

    db = 任务数据库(str(tmp_path / "test.db"))
    try:
        设置 = db.获取机器人设置("bot1")
        assert 设置.ADB允许实体设备 is False
        assert 设置.ADB自动调整16比9分辨率 is True

        设置.ADB允许实体设备 = True
        设置.ADB自动调整16比9分辨率 = False
        db.保存机器人设置("bot1", 设置)

        重读 = db.获取机器人设置("bot1")
        assert 重读.ADB允许实体设备 is True
        assert 重读.ADB自动调整16比9分辨率 is False
    finally:
        if hasattr(db, "关闭"):
            db.关闭()


def test_控制器保存任务设置不覆盖实体设备连接字段(tmp_path):
    db = 任务数据库(str(tmp_path / "ctrl.db"))
    try:
        设置 = db.获取机器人设置("main")
        设置.ADB设备序列号 = "R58N123456A"
        设置.ADB允许实体设备 = True
        设置.ADB自动调整16比9分辨率 = False
        db.保存机器人设置("main", 设置)

        assert "ADB允许实体设备" in 应用控制器.连接字段
        assert "ADB自动调整16比9分辨率" in 应用控制器.连接字段

        伪控 = object.__new__(应用控制器)
        伪控.数据库 = db
        伪控.实例ID = "main"
        伪控._设置缓存 = None

        旧界面设置 = 机器人设置(ADB允许实体设备=False, ADB自动调整16比9分辨率=True)
        伪控.保存任务设置(旧界面设置)

        最新 = db.获取机器人设置("main")
        assert 最新.ADB设备序列号 == "R58N123456A"
        assert 最新.ADB允许实体设备 is True
        assert 最新.ADB自动调整16比9分辨率 is False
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
    assert 设备.游戏内拉远视距(次数=2, 间隔毫秒=120) is True
    assert len(调用记录) == 1
    assert 调用记录[0]["serial"] == "R58N123456A"
    assert (调用记录[0]["w"], 调用记录[0]["h"]) == (1920, 1080)
    assert 调用记录[0]["adb环境"]["ANDROID_ADB_SERVER_PORT"] == "5038"


# ====================================================================== 6. 16:9 临时分辨率生命周期
def test_应用与恢复16比9临时分辨率_含幂等与atexit注册(monkeypatch, tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)
    真机行 = "R58N123456A device usb:1-1 product:a55x model:SM_A5560\n"
    命令记录: list[list[str]] = []
    注册回调: list = []
    monkeypatch.setattr(atexit, "register", lambda fn: 注册回调.append(fn))

    def 假runner(cmd, **kwargs):
        命令记录.append(list(cmd))
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout="List of devices attached\n" + 真机行)
        if "wm" in cmd and "size" in cmd:
            return _完成结果(stdout="Physical size: 1080x2400\n")
        if "wm" in cmd and "density" in cmd:
            return _完成结果(stdout="Physical density: 440\n")
        return _完成结果()

    设备 = ADB设备操作类(
        str(adb文件),
        "R58N123456A",
        runner=假runner,
        自动检测路径=False,
        允许实体设备=True,
    )
    assert 设备.应用16比9临时分辨率() is True
    assert len(注册回调) == 1
    assert any(cmd[-3:] == ["wm", "size", "1080x1920"] for cmd in 命令记录)
    assert any(cmd[-3:] == ["wm", "density", "320"] for cmd in 命令记录)

    # 重复应用幂等
    命令数 = len(命令记录)
    assert 设备.应用16比9临时分辨率() is True
    assert len(命令记录) == 命令数

    # 第一次恢复执行 reset
    assert 设备.恢复原始分辨率() is True
    assert any(cmd[-3:] == ["wm", "size", "reset"] for cmd in 命令记录)
    assert any(cmd[-3:] == ["wm", "density", "reset"] for cmd in 命令记录)

    # 第二次恢复幂等（不重复下发命令）
    恢复后命令数 = len(命令记录)
    assert 设备.恢复原始分辨率() is False
    assert len(命令记录) == 恢复后命令数


def test_恢复分辨率失败保留状态并允许后续重试(tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)
    真机行 = "R58N123456A device usb:1-1 product:a55x model:SM_A5560\n"
    密度重置失败次数 = 0

    def 假runner(cmd, **kwargs):
        nonlocal 密度重置失败次数
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout="List of devices attached\n" + 真机行)
        if "wm" in cmd and "size" in cmd:
            return _完成结果(stdout="Physical size: 1080x2400\n")
        if "wm" in cmd and "density" in cmd:
            if cmd[-1:] == ["reset"]:
                密度重置失败次数 += 1
                if 密度重置失败次数 == 1:
                    return _完成结果(stderr="恢复失败", returncode=1)
            return _完成结果(stdout="Physical density: 440\n")
        return _完成结果()

    设备 = ADB设备操作类(
        str(adb文件),
        "R58N123456A",
        runner=假runner,
        自动检测路径=False,
        允许实体设备=True,
    )
    assert 设备.应用16比9临时分辨率() is True

    with pytest.raises(ADB错误):
        设备.恢复原始分辨率()
    assert 设备._原始分辨率状态 is not None

    assert 设备.恢复原始分辨率() is True
    assert 设备._原始分辨率状态 is None


def test_原生16比9设备跳过覆写(tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)
    真机行 = "R58N123456A device usb:1-1 product:a55x model:SM_A5560\n"
    命令记录: list[list[str]] = []

    def 假runner(cmd, **kwargs):
        命令记录.append(list(cmd))
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout="List of devices attached\n" + 真机行)
        if cmd[-2:] == ["wm", "size"]:
            return _完成结果(stdout="Physical size: 1080x1920\n")
        if cmd[-2:] == ["wm", "density"]:
            return _完成结果(stdout="Physical density: 420\n")
        return _完成结果()

    设备 = ADB设备操作类(
        str(adb文件), "R58N123456A",
        runner=假runner, 自动检测路径=False, 允许实体设备=True,
    )
    assert 设备.应用16比9临时分辨率() is False
    assert not any("1080x1920" in " ".join(c) for c in 命令记录)


def test_保留原有Override并在密度失败时自动回滚(tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)
    真机行 = "R58N123456A device usb:1-1 product:a55x model:SM_A5560\n"
    命令记录: list[list[str]] = []

    def 假runner(cmd, **kwargs):
        命令记录.append(list(cmd))
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout="List of devices attached\n" + 真机行)
        if cmd[-2:] == ["wm", "size"]:
            return _完成结果(stdout="Physical size: 1080x2400\nOverride size: 900x2000\n")
        if cmd[-2:] == ["wm", "density"]:
            return _完成结果(stdout="Physical density: 440\nOverride density: 400\n")
        if cmd[-3:] == ["wm", "density", "320"]:
            return _完成结果(stderr="SecurityException", returncode=1)
        return _完成结果()

    设备 = ADB设备操作类(
        str(adb文件), "R58N123456A",
        runner=假runner, 自动检测路径=False, 允许实体设备=True,
    )
    with pytest.raises(ADB错误):
        设备.应用16比9临时分辨率()
    assert any(cmd[-3:] == ["wm", "size", "900x2000"] for cmd in 命令记录)
    assert any(cmd[-3:] == ["wm", "density", "400"] for cmd in 命令记录)


# ====================================================================== 7. 设备服务与机器人生命周期
def test_设备服务表单持久化与一键恢复分辨率(monkeypatch, tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)
    db = 任务数据库(str(tmp_path / "svc.db"))
    try:
        服务 = 设备服务(db)
        表单 = 连接表单(
            adb路径=str(adb文件),
            自动检测路径=False,
            设备序列号="R58N123456A",
            已确认模拟器=False,
            允许实体设备=True,
            自动调整16比9分辨率=False,
        )
        服务.保存("bot1", 表单)
        读回 = 服务.读取表单("bot1")
        assert 读回.允许实体设备 is True
        assert 读回.自动调整16比9分辨率 is False

        设置允许实体设备(db, "bot1", False)
        设置自动调整16比9(db, "bot1", True)
        读回2 = 服务.读取表单("bot1")
        assert 读回2.允许实体设备 is False
        assert 读回2.自动调整16比9分辨率 is True

        # 未允许实体设备时拒绝操作（模拟器流程绝不发送 wm 命令）
        with pytest.raises(ADB错误, match="允许连接实体"):
            服务.恢复手机分辨率("bot1", 读回2)

        # 允许实体设备时执行强制恢复
        恢复调用: list[bool] = []
        monkeypatch.setattr(ADB设备操作类, "确认在线", lambda self: ADB设备信息("R58N123456A", "device", "model:SM_A5560"))
        monkeypatch.setattr(
            ADB设备操作类,
            "恢复原始分辨率",
            lambda self, *, 强制重置=False: 恢复调用.append(强制重置) or True,
        )
        消息 = 服务.恢复手机分辨率("bot1", 表单)
        assert "已恢复" in 消息
        assert 恢复调用 == [True]
    finally:
        if hasattr(db, "关闭"):
            db.关闭()


def test_自动化机器人任务流程异常时保证恢复分辨率(monkeypatch):
    from 线程.自动化机器人 import 自动化机器人

    机器人 = object.__new__(自动化机器人)
    机器人.机器人标志 = "test-bot"
    机器人.停止事件 = MagicMock()
    机器人.停止事件.is_set.return_value = False
    机器人.继续事件 = MagicMock()
    机器人.继续事件.is_set.return_value = True
    机器人.停止原因 = ""
    机器人.记录日志 = MagicMock()
    机器人._异常退出留证 = MagicMock()
    机器人._写入未处理异常日志 = MagicMock()

    防休眠 = MagicMock()
    机器人._获取防休眠控制器 = lambda: 防休眠

    事件顺序: list[str] = []
    假设备 = MagicMock()
    假设备._是实体设备连接.return_value = True
    假设备.应用16比9临时分辨率.side_effect = lambda: (事件顺序.append("apply"), True)[1]
    假设备.恢复原始分辨率.side_effect = lambda: (事件顺序.append("restore"), True)[1]
    机器人.设备 = 假设备

    假上下文 = MagicMock()
    假上下文.设备 = 假设备
    假上下文.op = MagicMock()

    设置 = 机器人设置(
        ADB设备序列号="R58N123456A",
        ADB允许实体设备=True,
        ADB自动调整16比9分辨率=True,
    )
    机器人._初始化任务上下文 = lambda: (设置, 假上下文)

    def 假启动模拟器(上下文):
        obj = MagicMock()
        obj.执行.side_effect = RuntimeError("模拟运行中异常")
        return obj

    monkeypatch.setattr("线程.自动化机器人.启动模拟器任务", 假启动模拟器)
    monkeypatch.setattr("线程.自动化机器人.检测游戏登录状态任务", lambda ctx: MagicMock())

    机器人._任务流程()
    assert 事件顺序 == ["apply", "restore"]
    assert "模拟运行中异常" in 机器人.停止原因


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
        assert 页面.自动调整16比9.isChecked() is True
        assert 页面.自动调整16比9.isEnabled() is False

        # 用户取消二次确认 -> 自动回退为关闭
        monkeypatch.setattr(页面模块, "确认", lambda *args, **kwargs: False)
        页面.允许实体设备.setChecked(True)
        assert 页面.允许实体设备.isChecked() is False
        assert db.获取机器人设置("bot_ui").ADB允许实体设备 is False

        # 用户确认二次确认 -> 持久化为开启并启用 16:9 开关
        monkeypatch.setattr(页面模块, "确认", lambda *args, **kwargs: True)
        页面.允许实体设备.setChecked(True)
        assert 页面.允许实体设备.isChecked() is True
        assert 页面.自动调整16比9.isEnabled() is True
        assert db.获取机器人设置("bot_ui").ADB允许实体设备 is True
    finally:
        if hasattr(db, "关闭"):
            db.关闭()


# ====================================================================== 8. 审查加固
def test_一键恢复分辨率拒绝模拟器目标(monkeypatch, tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)
    db = 任务数据库(str(tmp_path / "svc2.db"))
    try:
        服务 = 设备服务(db)
        已确认模拟器表单 = 连接表单(
            adb路径=str(adb文件), 自动检测路径=False,
            设备序列号="127.0.0.1:5555", 已确认模拟器=True,
        )
        恢复调用: list[bool] = []
        monkeypatch.setattr(
            ADB设备操作类, "恢复原始分辨率",
            lambda self, *, 强制重置=False: 恢复调用.append(强制重置) or True,
        )
        with pytest.raises(ADB错误, match="允许连接实体"):
            服务.恢复手机分辨率("bot1", 已确认模拟器表单)

        # 即使开启了实体手机开关，目标若是本机模拟器端口也拒绝 wm reset
        monkeypatch.setattr(
            ADB设备操作类, "确认在线",
            lambda self: ADB设备信息("127.0.0.1:5555", "device", "model:BlueStacks"),
        )
        模拟器但开关开启 = 连接表单(
            adb路径=str(adb文件), 自动检测路径=False,
            设备序列号="127.0.0.1:5555", 已确认模拟器=True, 允许实体设备=True,
        )
        with pytest.raises(ADB错误, match="不是实体"):
            服务.恢复手机分辨率("bot1", 模拟器但开关开启)
        assert 恢复调用 == []
    finally:
        if hasattr(db, "关闭"):
            db.关闭()


def test_接管崩溃残留的16比9覆写并在恢复时reset(monkeypatch, tmp_path):
    adb文件 = _构造伪ADB文件(tmp_path)
    真机行 = "R58N123456A device usb:1-1 product:a55x model:SM_A5560\n"
    命令记录: list[list[str]] = []
    monkeypatch.setattr(atexit, "register", lambda fn: None)

    def 假runner(cmd, **kwargs):
        命令记录.append(list(cmd))
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout="List of devices attached\n" + 真机行)
        if cmd[-2:] == ["wm", "size"]:
            return _完成结果(stdout="Physical size: 1080x2400\nOverride size: 1080x1920\n")
        if cmd[-2:] == ["wm", "density"]:
            return _完成结果(stdout="Physical density: 440\nOverride density: 320\n")
        return _完成结果()

    设备 = ADB设备操作类(
        str(adb文件), "R58N123456A",
        runner=假runner, 自动检测路径=False, 允许实体设备=True,
    )
    assert 设备.应用16比9临时分辨率() is True
    assert 设备.恢复原始分辨率() is True
    assert any(cmd[-3:] == ["wm", "size", "reset"] for cmd in 命令记录)
    assert any(cmd[-3:] == ["wm", "density", "reset"] for cmd in 命令记录)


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


def _带备份的假手机(物理="1080x2400", 覆写尺寸="900x2000", 覆写密度="400", 尺寸超时=False):
    状态 = {"size": 覆写尺寸, "density": 覆写密度, "backup": None, "超时": 尺寸超时}
    命令记录: list[list[str]] = []
    真机行 = "R58N123456A device usb:1-1 product:a55x model:SM_A5560\n"

    def 假runner(cmd, **kwargs):
        命令记录.append(list(cmd))
        if cmd[-2:] == ["devices", "-l"]:
            return _完成结果(stdout="List of devices attached\n" + 真机行)
        shell = cmd[cmd.index("shell") + 1:] if "shell" in cmd else []
        if shell == ["wm", "size"]:
            文本 = f"Physical size: {物理}\n" + (f"Override size: {状态['size']}\n" if 状态["size"] else "")
            return _完成结果(stdout=文本)
        if shell == ["wm", "density"]:
            文本 = "Physical density: 440\n" + (f"Override density: {状态['density']}\n" if 状态["density"] else "")
            return _完成结果(stdout=文本)
        if shell[:2] == ["wm", "size"]:
            状态["size"] = None if shell[2] == "reset" else shell[2]
            if 状态["超时"] and shell[2] == "1080x1920":
                状态["超时"] = False
                raise subprocess.TimeoutExpired(cmd=cmd, timeout=8)
            return _完成结果()
        if shell[:2] == ["wm", "density"]:
            状态["density"] = None if shell[2] == "reset" else shell[2]
            return _完成结果()
        if shell[:1] == ["echo"]:
            状态["backup"] = shell[1]
            return _完成结果()
        if shell[:1] == ["cat"]:
            return _完成结果(stdout=(状态["backup"] or "") + "\n")
        if shell[:2] == ["rm", "-f"]:
            状态["backup"] = None
            return _完成结果()
        return _完成结果()

    return 状态, 命令记录, 假runner


def test_原始覆写写到手机备份_强杀后新进程按备份精确恢复(monkeypatch, tmp_path):
    monkeypatch.setattr(atexit, "register", lambda fn: None)
    adb文件 = _构造伪ADB文件(tmp_path)
    状态, 命令记录, 假runner = _带备份的假手机()

    第一次 = ADB设备操作类(str(adb文件), "R58N123456A", runner=假runner, 自动检测路径=False, 允许实体设备=True)
    assert 第一次.应用16比9临时分辨率() is True
    assert 状态["backup"] == "coc-wm-backup size=900x2000 density=400"
    备份序号 = next(i for i, c in enumerate(命令记录) if "echo" in c)
    覆写序号 = next(i for i, c in enumerate(命令记录) if c[-3:] == ["wm", "size", "1080x1920"])
    assert 备份序号 < 覆写序号
    assert (状态["size"], 状态["density"]) == ("1080x1920", "320")

    # 模拟 kill -9：第一次的实例不再恢复，新进程重新接管
    第二次 = ADB设备操作类(str(adb文件), "R58N123456A", runner=假runner, 自动检测路径=False, 允许实体设备=True)
    assert 第二次.应用16比9临时分辨率() is True
    assert 第二次.恢复原始分辨率() is True
    assert (状态["size"], 状态["density"]) == ("900x2000", "400")
    assert 状态["backup"] is None


def test_一键恢复无内存状态时按手机备份恢复(monkeypatch, tmp_path):
    monkeypatch.setattr(atexit, "register", lambda fn: None)
    adb文件 = _构造伪ADB文件(tmp_path)
    状态, _, 假runner = _带备份的假手机()
    状态.update(size="1080x1920", density="320", backup="coc-wm-backup size=900x2000 density=none")
    设备 = ADB设备操作类(str(adb文件), "R58N123456A", runner=假runner, 自动检测路径=False, 允许实体设备=True)
    assert 设备.恢复原始分辨率(强制重置=True) is True
    assert (状态["size"], 状态["density"]) == ("900x2000", None)
    assert 状态["backup"] is None


def test_wm_size超时但已生效时仍会恢复(monkeypatch, tmp_path):
    monkeypatch.setattr(atexit, "register", lambda fn: None)
    adb文件 = _构造伪ADB文件(tmp_path)
    状态, _, 假runner = _带备份的假手机(覆写尺寸=None, 覆写密度=None, 尺寸超时=True)
    设备 = ADB设备操作类(str(adb文件), "R58N123456A", runner=假runner, 自动检测路径=False, 允许实体设备=True)
    try:
        设备.应用16比9临时分辨率()
    except Exception:
        pass
    # 无论应用是否报错，最终都不能把手机留在 1080x1920
    设备.恢复原始分辨率()
    assert 状态["size"] is None
    assert 状态["density"] is None


def test_控制器运行中拒绝一键恢复分辨率(monkeypatch):
    monkeypatch.setattr(应用控制器, "状态", property(lambda self: "运行中"))
    控制器 = object.__new__(应用控制器)
    控制器.实例ID = "bot1"
    控制器.数据库 = MagicMock()
    with pytest.raises(RuntimeError, match="请先停止"):
        控制器.恢复手机分辨率()


def test_scrcpy手机端jar一致时不重复推送(monkeypatch):
    monkeypatch.setattr(Scrcpy控制, "_已部署设备", set())
    记录命令: list[list[str]] = []
    手机端sha = {"值": ""}

    def 假runner(cmd, **kwargs):
        记录命令.append(list(cmd))
        if "sha256sum" in cmd:
            return _完成结果(stdout=手机端sha["值"])
        if "push" in cmd:
            手机端sha["值"] = f"{Scrcpy控制.SCRCPY_SERVER_SHA256}  {Scrcpy控制.SCRCPY_设备端路径}\n"
        return _完成结果()

    def 推送次数():
        return sum(1 for c in 记录命令 if "push" in c)

    会话 = Scrcpy控制.Scrcpy控制会话("/mock/adb", "R58N123456A", runner=假runner)
    会话._部署服务端(Path("/local/scrcpy-server.jar"))
    assert 推送次数() == 1
    会话._部署服务端(Path("/local/scrcpy-server.jar"))
    assert 推送次数() == 1  # 进程内缓存

    # 新进程（缓存清空）但手机端 jar 已一致：只校验不推送
    Scrcpy控制._已部署设备.clear()
    会话._部署服务端(Path("/local/scrcpy-server.jar"))
    assert 推送次数() == 1
    assert "cleanup=false" in 会话.构造服务端启动命令()
    assert Scrcpy控制.SCRCPY_设备端路径 != "/data/local/tmp/scrcpy-server.jar"
