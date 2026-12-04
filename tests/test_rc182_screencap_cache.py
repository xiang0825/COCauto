"""rc182 #4：复用本机截图通道测速结果（进程级缓存 + 连续失败自动失效重测）单测。"""

from __future__ import annotations

import gzip
import time
import sys
from unittest.mock import patch

import cv2
import numpy as np

from 模块.ADB设备操作类 import ADB设备操作类, ADB错误
from 模块.截图后端 import (
    BACKEND_ADB_PNG,
    BACKEND_ADB_RAW,
    BACKEND_ADB_RAW_GZIP,
)


def _构造画面(宽: int = 128, 高: int = 72) -> np.ndarray:
    图 = np.zeros((高, 宽, 3), dtype=np.uint8)
    图[:, :, 0] = 60
    图[:, :, 1] = 140
    图[:, :, 2] = 200
    cv2.rectangle(图, (10, 10), (50, 40), (255, 255, 0), -1)
    return 图


def _编码raw(图像: np.ndarray) -> bytes:
    高, 宽 = 图像.shape[:2]
    rgba = cv2.cvtColor(图像, cv2.COLOR_BGR2RGBA)
    头 = (
        int(宽).to_bytes(4, "little")
        + int(高).to_bytes(4, "little")
        + int(1).to_bytes(4, "little")
    )
    return 头 + rgba.tobytes()


def _编码png(图像: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", 图像)
    assert ok
    return buf.tobytes()


class _可编程Runner:
    def __init__(self, 画面: np.ndarray):
        self.raw_bytes = _编码raw(画面)
        self.gzip_bytes = gzip.compress(self.raw_bytes)
        self.png_bytes = _编码png(画面)
        self.raw失败 = False
        self.屏幕尺寸文本 = f"Physical size: {画面.shape[1]}x{画面.shape[0]}\n"
        self.旋转 = 0
        self.raw调用次数 = 0
        self.gzip调用次数 = 0
        self.png调用次数 = 0

    def __call__(self, cmd, **kwargs):
        from subprocess import CompletedProcess

        文本 = " ".join(str(x) for x in cmd)
        if "devices" in 文本:
            stdout = (
                "List of devices attached\n"
                "127.0.0.1:5555         device product:emu model:Emulator device:emu\n"
                "127.0.0.1:5565         device product:emu model:Emulator device:emu\n"
                "127.0.0.1:5575         device product:emu model:Emulator device:emu\n"
            )
            return CompletedProcess(cmd, 0, stdout=stdout, stderr="")
        if "wm size" in 文本:
            return CompletedProcess(cmd, 0, stdout=self.屏幕尺寸文本.encode(), stderr=b"")
        if "dumpsys window" in 文本:
            return CompletedProcess(cmd, 0, stdout=f"mCurrentRotation={self.旋转}\n".encode(), stderr=b"")
        if "get-state" in 文本:
            return CompletedProcess(cmd, 0, stdout=b"device\n", stderr=b"")
        if "screencap" in 文本 and "gzip" in 文本:
            self.gzip调用次数 += 1
            time.sleep(0.02)  # 让 raw 在测速中稳定最快，避免按真实耗时选后端的随机性
            return CompletedProcess(cmd, 0, stdout=self.gzip_bytes, stderr=b"")
        if "screencap -p" in 文本:
            self.png调用次数 += 1
            time.sleep(0.03)
            return CompletedProcess(cmd, 0, stdout=self.png_bytes, stderr=b"")
        if "screencap" in 文本:
            self.raw调用次数 += 1
            if self.raw失败:
                return CompletedProcess(cmd, 1, stdout=b"", stderr=b"raw failed")
            return CompletedProcess(cmd, 0, stdout=self.raw_bytes, stderr=b"")
        return CompletedProcess(cmd, 0, stdout=b"", stderr=b"")


def _无内存保护():
    return patch.object(ADB设备操作类, "_检查主机内存预算", return_value=None)


def test_同设备新实例与切包名复用最快通道不重跑测速():
    ADB设备操作类.清空进程级截图测速缓存()
    画面 = _构造画面()
    runner = _可编程Runner(画面)

    日志1: list[str] = []
    设备1 = ADB设备操作类(sys.executable, "127.0.0.1:5555", runner=runner, 启用截图测速=True, 日志回调=日志1.append)
    with _无内存保护():
        帧1 = 设备1.获取屏幕图像cv(0, 0, 2000, 2000)
    assert np.array_equal(帧1, 画面)
    首次总调用 = runner.raw调用次数 + runner.gzip调用次数 + runner.png调用次数
    assert runner.raw调用次数 >= 2 and runner.gzip调用次数 >= 2 and runner.png调用次数 >= 2

    # 新建实例（模拟重连）应直接复用进程级缓存，只采 1 帧真实画面，0 次测速
    日志2: list[str] = []
    设备2 = ADB设备操作类(sys.executable, "127.0.0.1:5555", runner=runner, 启用截图测速=True, 日志回调=日志2.append)
    with _无内存保护():
        帧2 = 设备2.获取屏幕图像cv(0, 0, 2000, 2000)
    assert np.array_equal(帧2, 画面)
    assert any("[截图测速] 复用已选最快通道" in 行 for 行 in 日志2)
    二次总调用 = runner.raw调用次数 + runner.gzip调用次数 + runner.png调用次数
    assert 二次总调用 == 首次总调用 + 1

    # 切到新包名：缓存键含包名，首次需完整测速一次
    设备2.设置目标包名("com.supercell.clashofclans")
    with _无内存保护():
        帧3 = 设备2.获取屏幕图像cv(0, 0, 2000, 2000)
    assert np.array_equal(帧3, 画面)
    三次总调用 = runner.raw调用次数 + runner.gzip调用次数 + runner.png调用次数
    assert 三次总调用 > 二次总调用 + 1

    # 同设备 + 同包名的重连实例：直接复用，只采 1 帧
    日志4: list[str] = []
    设备3 = ADB设备操作类(sys.executable, "127.0.0.1:5555", runner=runner, 启用截图测速=True, 日志回调=日志4.append)
    设备3.设置目标包名("com.supercell.clashofclans")
    with _无内存保护():
        帧4 = 设备3.获取屏幕图像cv(0, 0, 2000, 2000)
    assert np.array_equal(帧4, 画面)
    assert any("[截图测速] 复用已选最快通道" in 行 for 行 in 日志4)
    四次总调用 = runner.raw调用次数 + runner.gzip调用次数 + runner.png调用次数
    assert 四次总调用 == 三次总调用 + 1


def test_不同设备序列号缓存互相隔离():
    ADB设备操作类.清空进程级截图测速缓存()
    画面 = _构造画面()
    runner = _可编程Runner(画面)

    设备A = ADB设备操作类(sys.executable, "127.0.0.1:5555", runner=runner, 启用截图测速=True)
    with _无内存保护():
        设备A.获取屏幕图像cv(0, 0, 2000, 2000)
    首次gzip = runner.gzip调用次数

    日志B: list[str] = []
    设备B = ADB设备操作类(sys.executable, "127.0.0.1:5565", runner=runner, 启用截图测速=True, 日志回调=日志B.append)
    with _无内存保护():
        设备B.获取屏幕图像cv(0, 0, 2000, 2000)
    assert not any("复用已选最快通道" in 行 for 行 in 日志B)
    assert runner.gzip调用次数 > 首次gzip


def test_复用通道连续失败两次自动失效缓存并触发重测():
    ADB设备操作类.清空进程级截图测速缓存()
    画面 = _构造画面()
    runner = _可编程Runner(画面)

    设备1 = ADB设备操作类(sys.executable, "127.0.0.1:5575", runner=runner, 启用截图测速=True)
    with _无内存保护():
        设备1.获取屏幕图像cv(0, 0, 2000, 2000)
    assert 设备1._已选截图后端 == BACKEND_ADB_RAW

    日志2: list[str] = []
    设备2 = ADB设备操作类(sys.executable, "127.0.0.1:5575", runner=runner, 启用截图测速=True, 日志回调=日志2.append)
    # 模拟 raw 通道连续失败（>=2次），通过单帧采集失败触发缓存自动失效
    设备2._运行截图测速(返回首发帧=False)
    assert 设备2._本次通道来自进程缓存 is True
    assert 设备2._读取进程级截图测速缓存() is not None

    runner.raw失败 = True
    # 模拟连续两次失败：第 1 次后回退到次选通道，把冷却清零再失败第 2 次
    with _无内存保护():
        帧 = 设备2.获取屏幕图像cv(0, 0, 2000, 2000)
        assert np.array_equal(帧, 画面)
        设备2._截图后端冷却截止.clear()
        帧2 = 设备2.获取屏幕图像cv(0, 0, 2000, 2000)
        assert np.array_equal(帧2, 画面)

    assert 设备2._读取进程级截图测速缓存() is None
    assert any("已自动失效进程级缓存" in 行 for 行 in 日志2)

    # 下次截图会触发重新测速，并选出可用通道（不再是失败的 adb_raw）
    with _无内存保护():
        帧3 = 设备2.获取屏幕图像cv(0, 0, 2000, 2000)
    assert np.array_equal(帧3, 画面)
    assert 设备2._已选截图后端 in (BACKEND_ADB_RAW_GZIP, BACKEND_ADB_PNG)


def test_缓存键含分辨率与方向_旋转或分辨率变化不复用():
    ADB设备操作类.清空进程级截图测速缓存()
    画面 = _构造画面()
    runner = _可编程Runner(画面)
    设备1 = ADB设备操作类(sys.executable, "127.0.0.1:5555", runner=runner, 启用截图测速=True)
    设备1.设置目标包名("com.supercell.clashofclans")
    with _无内存保护():
        设备1.获取屏幕图像cv(0, 0, 2000, 2000)
    键1 = 设备1._获取截图测速缓存键()
    assert 键1[-3:] == (128, 72, "横屏")
    assert 键1[1] == "127.0.0.1:5555" and 键1[2] == "com.supercell.clashofclans"

    # 新实例：设备转为竖屏（wm size 物理尺寸不变，rotation=1 交换宽高）→ 键不同、不复用
    runner.屏幕尺寸文本 = "Physical size: 72x128\n"
    runner.旋转 = 0
    设备2 = ADB设备操作类(sys.executable, "127.0.0.1:5555", runner=runner, 启用截图测速=True)
    设备2.设置目标包名("com.supercell.clashofclans")
    键2 = 设备2._获取截图测速缓存键()
    assert 键2[-1] == "竖屏" and 键2 != 键1
    assert 设备2._读取进程级截图测速缓存() is None

    # 新实例：分辨率不同 → 不复用
    runner.屏幕尺寸文本 = "Physical size: 1920x1080\n"
    设备3 = ADB设备操作类(sys.executable, "127.0.0.1:5555", runner=runner, 启用截图测速=True)
    设备3.设置目标包名("com.supercell.clashofclans")
    assert 设备3._获取截图测速缓存键()[-3:] == (1920, 1080, "横屏")
    assert 设备3._读取进程级截图测速缓存() is None

    # 换序列号 → 不复用
    runner.屏幕尺寸文本 = "Physical size: 128x72\n"
    设备4 = ADB设备操作类(sys.executable, "127.0.0.1:5565", runner=runner, 启用截图测速=True)
    设备4.设置目标包名("com.supercell.clashofclans")
    assert 设备4._读取进程级截图测速缓存() is None
