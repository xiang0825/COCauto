"""rc171：冷启动横竖屏切换期间截图测速不应让任务异常退出。

rc170 try0_coldboot 现场：模拟器刚开机，游戏仍从竖屏转横屏，测速首帧
1080x1920、后续帧 1920x1080，所有后端以“尺寸不一致”被淘汰，任务
[检查图像任务] 异常退出并禁止自动重启。
"""
from __future__ import annotations

import gzip
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from 模块.ADB设备操作类 import ADB设备操作类, ADB错误
from 模块.截图后端 import BACKEND_ADB_PNG, BACKEND_ADB_RAW, BACKEND_ADB_RAW_GZIP
from tests.test_fast_screencap import (
    ADB,
    按命令路由Runner,
    构造测试画面BGR,
    模拟Clock,
    编码PNG,
    编码原始像素,
)


class 冷启动方向竞态测试(unittest.TestCase):
    def setUp(self):
        ADB设备操作类._全局最近ADB服务重置时间 = 0.0

    def _内存充足(self):
        return patch.object(
            ADB设备操作类,
            "_获取主机内存状态",
            return_value={
                "内存负载": 45,
                "可用物理内存": 8 * 1024 * 1024 * 1024,
                "可用提交额度": 8 * 1024 * 1024 * 1024,
            },
        )

    def _设备(self, 时钟):
        横屏 = 构造测试画面BGR(128, 72)
        runner = 按命令路由Runner(时钟=时钟, MuMu模式=False)
        runner.后端默认输出 = {
            BACKEND_ADB_RAW: 编码原始像素(横屏),
            BACKEND_ADB_RAW_GZIP: gzip.compress(编码原始像素(横屏)),
            BACKEND_ADB_PNG: 编码PNG(横屏),
        }
        日志: list[str] = []
        设备 = ADB设备操作类(
            ADB, "emulator-5554", runner=runner, 启用截图测速=True, 日志回调=日志.append
        )
        return 设备, runner, 横屏, 日志

    def test_测速首帧竖屏后续横屏时等待方向稳定后重测成功(self):
        时钟 = 模拟Clock()
        设备, runner, 横屏, 日志 = self._设备(时钟)
        竖屏 = np.ascontiguousarray(np.transpose(横屏, (1, 0, 2)))
        # 第一帧仍是竖屏（期望尺寸=72x128），之后全部是横屏 128x72。
        runner.设后端响应(BACKEND_ADB_RAW, 编码原始像素(竖屏))
        with (
            self._内存充足(),
            patch("模块.ADB设备操作类.time.perf_counter", side_effect=时钟.perf_counter),
            patch("模块.ADB设备操作类.time.monotonic", side_effect=时钟.monotonic),
            patch("模块.ADB设备操作类.time.sleep") as 等待,
        ):
            画面 = 设备.获取屏幕图像cv(0, 0, 2000, 2000)
        self.assertTrue(设备._截图测速已完成)
        self.assertEqual(画面.shape[:2], (72, 128))
        self.assertTrue(np.array_equal(画面, 横屏))
        等待.assert_any_call(ADB设备操作类.截图方向稳定等待秒)
        self.assertTrue(any("横竖屏切换" in 项 for 项 in 日志))

    def test_方向迟迟不稳定时重试有上限仍报原错误(self):
        时钟 = 模拟Clock()
        设备, _, _, _ = self._设备(时钟)
        方向未稳定报告 = SimpleNamespace(
            可用后端顺序=(),
            结果列表=(SimpleNamespace(原因="尺寸不一致: 期望72x128，实际128x72"),),
        )
        with (
            self._内存充足(),
            patch("模块.ADB设备操作类.time.perf_counter", side_effect=时钟.perf_counter),
            patch("模块.ADB设备操作类.time.monotonic", side_effect=时钟.monotonic),
            patch("模块.ADB设备操作类.time.sleep") as 等待,
            patch.object(ADB设备操作类, "截图方向稳定重试次数", 2),
            patch.object(
                ADB设备操作类,
                "_运行截图测速单次",
                autospec=True,
                return_value=(方向未稳定报告, None),
            ) as 单次,
        ):
            with self.assertRaisesRegex(ADB错误, "截图测速未找到可用后端"):
                设备.获取屏幕图像cv(0, 0, 2000, 2000)
        self.assertEqual(单次.call_count, 3)
        self.assertEqual(等待.call_count, 2)

    def test_等待方向稳定时收到停止请求立即放弃重测(self):
        import threading

        时钟 = 模拟Clock()
        设备, _, _, 日志 = self._设备(时钟)
        设备.停止事件 = threading.Event()
        设备.停止事件.set()
        方向未稳定报告 = SimpleNamespace(
            可用后端顺序=(),
            结果列表=(SimpleNamespace(原因="尺寸不一致: 期望72x128，实际128x72"),),
        )
        with (
            self._内存充足(),
            patch("模块.ADB设备操作类.time.sleep") as 睡眠,
            patch.object(
                ADB设备操作类, "_运行截图测速单次", autospec=True,
                return_value=(方向未稳定报告, None),
            ) as 单次,
        ):
            报告, _ = 设备._运行截图测速(返回首发帧=True)
        self.assertIs(报告, 方向未稳定报告)
        self.assertEqual(单次.call_count, 1)
        睡眠.assert_not_called()
        self.assertTrue(any("收到停止请求" in 项 for 项 in 日志))

    def test_仅宽高互换才视为方向切换(self):
        from types import SimpleNamespace as 项

        判定 = ADB设备操作类._测速失败仅因画面方向变化
        self.assertTrue(判定(项(可用后端顺序=(), 结果列表=(
            项(原因="截图后端 adb_raw 画面无效：尺寸不一致: 期望1080x1920，实际1920x1080"),
            项(原因="尺寸不一致: 期望1080x1920，实际1920x1080"),
        ))))
        # 非互换的尺寸变化、黑屏或其他原因都不重试，保持原有失败语义。
        self.assertFalse(判定(项(可用后端顺序=(), 结果列表=(
            项(原因="尺寸不一致: 期望1280x720，实际1920x1080"),
        ))))
        self.assertFalse(判定(项(可用后端顺序=(), 结果列表=(
            项(原因="画面全黑"),
            项(原因="尺寸不一致: 期望1080x1920，实际1920x1080"),
        ))))
        self.assertFalse(判定(项(可用后端顺序=("adb_raw",), 结果列表=(
            项(原因="尺寸不一致: 期望1080x1920，实际1920x1080"),
        ))))


if __name__ == "__main__":
    unittest.main()
