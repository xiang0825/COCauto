"""rc188 蓝叠复测发现的问题：启动单帧误判战斗、CoreML 编译缓存损坏永久回退 CPU。"""
from __future__ import annotations

import os
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务


def _登录任务(页面序列):
    屏幕 = np.zeros((600, 800, 3), dtype=np.uint8)
    上下文 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=屏幕)),
        数据库=Mock(),
        机器人标志="robot_test",
        停止事件=threading.Event(),
        置脚本状态=Mock(),
        脚本延时=Mock(),
        游戏内拉远视距=Mock(return_value=True),
    )
    任务 = 检测游戏登录状态任务(上下文)
    任务._检测断线弹窗 = Mock(return_value=(False, (0, 0)))
    for 方法名 in (
        "_启动阶段处理英雄升级详情", "_启动阶段处理研究目标页",
        "_启动阶段处理结算页", "_启动阶段处理军队配置页",
        "_启动阶段处理主世界活动弹窗",
    ):
        setattr(任务, 方法名, Mock(return_value=False))
    任务._识别启动时战斗阶段 = Mock(return_value=None)
    序列 = list(页面序列)

    class 假引擎:
        def 执行匹配(self, _图像, 模板路径, **_参数):
            if "家乡进攻图标" in 模板路径 or "不用拉远视距" in 模板路径:
                return True, (100, 100), 0.95
            return False, (0, 0), 0.0

    class 假页面识别器:
        def 识别(self, _图像, **_参数):
            页面 = 序列.pop(0) if len(序列) > 1 else 序列[0]
            世界 = "主世界" if 页面 == "主世界主页" else None
            return SimpleNamespace(页面=页面, 世界=世界, 可信度=0.96)

    return 任务, 上下文, 假引擎, 假页面识别器


class 启动战斗两帧确认测试(unittest.TestCase):
    def _执行(self, 页面序列):
        任务, 上下文, 假引擎, 假页面识别器 = _登录任务(页面序列)
        with patch("任务流程.检测游戏登录状态.模板匹配引擎", return_value=假引擎()), \
             patch("任务流程.检测游戏登录状态.页面识别器", return_value=假页面识别器()):
            任务.执行(首次登录=False, 仅恢复连接=True)
        return 上下文

    def test_单帧战斗中随后是主页时不接管战斗(self):
        """欢迎回来弹窗滑入时单帧被识别为战斗中，下一帧已是主页。"""
        上下文 = self._执行(["战斗中", "主世界主页"])
        self.assertFalse(getattr(上下文, "_启动时已有战斗", False))
        self.assertTrue(any("单帧命中" in c.args[0] for c in 上下文.置脚本状态.call_args_list))

    def test_连续两帧战斗中才接管战斗(self):
        上下文 = self._执行(["战斗中", "战斗中"])
        self.assertTrue(上下文._启动时已有战斗)
        上下文.游戏内拉远视距.assert_not_called()


class CoreML损坏编译缓存自愈测试(unittest.TestCase):
    def setUp(self):
        from 模块.检测.YOLO检测器.yolo import 线程安全YOLO检测器

        self.类 = 线程安全YOLO检测器
        if not self.类._CoreML可用():
            self.skipTest("仅 macOS arm64 可用 CoreML")
        self.类._CoreML自检缓存.clear()
        for 实例 in list(self.类._实例字典.values()):
            实例.释放模型()
        self.环境 = patch.dict(os.environ, {"COCAUTO_YOLO_EP": ""})
        self.环境.start()

    def tearDown(self):
        self.环境.stop()
        for 实例 in list(self.类._实例字典.values()):
            实例.释放模型()
        self.类._CoreML自检缓存.clear()

    def test_首次失败清理缓存后重试成功启用CoreML(self):
        缓存目录 = tempfile.mkdtemp()
        损坏文件 = os.path.join(缓存目录, "损坏的编译结果")
        open(损坏文件, "w").close()
        原创建 = self.类._创建CoreML会话
        调用 = []

        def 首次失败(实例, 目录):
            调用.append(目录)
            if len(调用) == 1:
                raise RuntimeError("output_features has no value for _model_24_Reshape_5_output_0")
            self.assertFalse(os.path.exists(损坏文件), "重试前必须清掉旧编译缓存")
            return 原创建(实例, 目录)

        with patch.object(self.类, "_CoreML缓存目录", staticmethod(lambda _摘要: (os.makedirs(缓存目录, exist_ok=True), 缓存目录)[1])), \
             patch.object(self.类, "_创建CoreML会话", 首次失败):
            检测器 = self.类()
        self.assertEqual(len(调用), 2)
        self.assertEqual(检测器.执行后端, "CoreML")

    def test_重试仍失败时回退CPU(self):
        with patch.object(self.类, "_CoreML缓存目录", staticmethod(lambda _摘要: tempfile.mkdtemp())), \
             patch.object(self.类, "_创建CoreML会话", Mock(side_effect=RuntimeError("坏"))):
            检测器 = self.类()
        self.assertEqual(检测器.执行后端, "CPU")
        self.assertIn("CoreML 初始化失败", self.类.最近后端说明)


if __name__ == "__main__":
    unittest.main()
