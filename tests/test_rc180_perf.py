"""rc180 性能/功耗优化 P0–P9：每项都证明“输出与优化前一致”。"""
import os
import pathlib
import platform
import queue
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

根目录 = pathlib.Path(__file__).resolve().parents[1]
夹具 = 根目录 / "tests" / "fixtures"


def _读图(路径):
    return cv2.imdecode(np.fromfile(str(路径), dtype=np.uint8), cv2.IMREAD_COLOR)


# ----------------------------------------------------------------------------- P0
class P0性能计数器测试(unittest.TestCase):
    def test_滚动窗口与分位数(self):
        from 模块.性能计数器 import 性能计数器

        计数 = 性能计数器(窗口条数=10)
        for 值 in range(1, 21):
            计数.记录("截图", 值)
        计数.记录命中("截图")
        快照 = 计数.快照()["截图"]
        self.assertEqual(快照["次数"], 20)
        self.assertEqual(快照["窗口"], 10)  # 只保留最近 10 个
        self.assertEqual(快照["最大ms"], 20.0)
        self.assertAlmostEqual(快照["平均ms"], 15.5)
        self.assertEqual(快照["命中"], 1)
        self.assertAlmostEqual(快照["命中率"], round(100 / 21, 1))
        计数.设置附加("YOLO", "后端", "CoreML")
        计数.记录("YOLO", 15)
        摘要 = 计数.格式化摘要()
        self.assertIn("截图 16/20ms×20 命中5%", 摘要)
        self.assertIn("(CoreML)", 摘要)
        self.assertLess(摘要.index("截图"), 摘要.index("YOLO"))

    def test_计时上下文与到期(self):
        from 模块.性能计数器 import 性能计数器

        计数 = 性能计数器()
        with 计数.计时("OCR"):
            pass
        self.assertEqual(计数.快照()["OCR"]["次数"], 1)
        self.assertFalse(计数.到期需要输出(60))
        计数._上次输出时间 -= 61
        self.assertTrue(计数.到期需要输出(60))
        self.assertFalse(计数.到期需要输出(60))

    def test_记录日志只在任务线程按间隔输出性能统计(self):
        from 线程.自动化机器人 import 自动化机器人
        from 模块 import 性能计数器 as 性能

        数据库 = mock.Mock()
        数据库.记录日志.return_value = time.time()
        机器人 = 自动化机器人("bot", queue.Queue(), 数据库, None)
        性能.记录("截图", 250)
        性能.全局计数器._上次输出时间 -= 10_000
        # 非任务线程：不输出
        机器人.记录日志("普通日志")
        self.assertEqual(数据库.记录日志.call_count, 1)
        结果 = {}

        def 任务():
            机器人.记录日志("普通日志")
            结果["次数"] = 数据库.记录日志.call_count
            机器人.记录日志("再一条")
            结果["再次"] = 数据库.记录日志.call_count

        机器人.主线程 = threading.Thread(target=任务)
        机器人.主线程.start()
        机器人.主线程.join(5)
        self.assertEqual(结果["次数"], 3)  # 普通日志 + 1 行 [性能统计]
        self.assertEqual(结果["再次"], 4)  # 间隔内不再输出
        内容 = [调用.args[1] for 调用 in 数据库.记录日志.call_args_list]
        self.assertTrue(any(文本.startswith("[性能统计]") and "截图" in 文本 for 文本 in 内容))

    def test_看板显示性能摘要且旧数据格式不变(self):
        from 界面.页面_运行 import 格式化过夜运行看板

        旧 = 格式化过夜运行看板({"待命次数": 1})
        self.assertNotIn("\n", 旧)
        新 = 格式化过夜运行看板({"待命次数": 1, "性能摘要": "截图 250/300ms×10", "性能更新时间": "01:02:03"})
        self.assertEqual(新.split("\n")[0], 旧)
        self.assertIn("性能（01:02:03）：截图 250/300ms×10", 新)


# ----------------------------------------------------------------------------- P1
@unittest.skipUnless(sys.platform == "darwin" and platform.machine() == "arm64", "CoreML 仅 macOS arm64")
class P1YOLO后端测试(unittest.TestCase):
    def setUp(self):
        from 模块.检测.YOLO检测器.yolo import 线程安全YOLO检测器

        self.类 = 线程安全YOLO检测器
        self.类._CoreML自检缓存.clear()
        for 实例 in list(self.类._实例字典.values()):
            实例.释放模型()
        self.环境 = mock.patch.dict(os.environ, {"COCAUTO_YOLO_EP": ""})
        self.环境.start()

    def tearDown(self):
        self.环境.stop()
        for 实例 in list(self.类._实例字典.values()):
            实例.释放模型()
        self.类._CoreML自检缓存.clear()

    def test_CoreML与CPU在全部实机夹具上输出一致(self):
        检测器 = self.类()
        self.assertEqual(检测器.执行后端, "CoreML")
        CoreML会话 = 检测器.推理会话
        CPU会话 = 检测器.__class__.__mro__[1]  # 占位，下面直接新建 CPU 会话
        import onnxruntime

        CPU会话 = onnxruntime.InferenceSession(
            检测器.模型路径, sess_options=检测器._创建会话选项(), providers=["CPUExecutionProvider"]
        )
        图片 = sorted(夹具.glob("*.png")) + sorted((夹具 / "rc179_zoom").glob("*.png"))
        图片 += 检测器.自检帧路径列表()
        总框 = 0
        for 路径 in 图片:
            图像 = _读图(路径)
            if 图像 is None:
                continue
            if 图像.shape[:2] != (600, 800):
                图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
            检测器.推理会话 = CPU会话
            基准 = 检测器.检测(图像)
            检测器.推理会话 = CoreML会话
            候选 = 检测器.检测(图像)
            一致, 原因 = self.类.比较检测结果(基准, 候选)
            self.assertTrue(一致, f"{路径.name}: {原因}")
            总框 += len(基准)
        self.assertGreater(总框, 40)

    def test_自检不一致时保持CPU(self):
        with mock.patch.object(self.类, "比较检测结果", return_value=(False, "坐标差 9px")):
            检测器 = self.类()
        self.assertEqual(检测器.执行后端, "CPU")
        self.assertIn("自检未通过", self.类.最近后端说明)
        self.assertIn("CPUExecutionProvider", 检测器.推理会话.get_providers()[0])

    def test_环境变量强制CPU(self):
        with mock.patch.dict(os.environ, {"COCAUTO_YOLO_EP": "cpu"}):
            检测器 = self.类()
        self.assertEqual(检测器.执行后端, "CPU")

    def test_运行期CoreML异常自动回退CPU且结果正确(self):
        检测器 = self.类()
        self.assertEqual(检测器.执行后端, "CoreML")
        图像 = _读图(检测器.自检帧路径列表()[0])
        期望 = 检测器.检测(图像)
        坏会话 = mock.Mock()
        坏会话.run.side_effect = RuntimeError("模拟 CoreML 失败")
        检测器.推理会话 = 坏会话
        结果 = 检测器.检测(图像)
        self.assertEqual(检测器.执行后端, "CPU")
        self.assertTrue(self.类.比较检测结果(期望, 结果)[0])

    def test_比较检测结果容差(self):
        甲 = [{"类别名称": "金矿", "裁剪坐标": [1, 2, 3, 4], "置信度": 0.9}]
        self.assertTrue(self.类.比较检测结果(甲, [{"类别名称": "金矿", "裁剪坐标": [3, 2, 3, 4], "置信度": 0.905}])[0])
        self.assertFalse(self.类.比较检测结果(甲, [{"类别名称": "金矿", "裁剪坐标": [4, 2, 3, 4], "置信度": 0.9}])[0])
        self.assertFalse(self.类.比较检测结果(甲, [{"类别名称": "金库", "裁剪坐标": [1, 2, 3, 4], "置信度": 0.9}])[0])
        self.assertFalse(self.类.比较检测结果(甲, [])[0])


class P1打包测试(unittest.TestCase):
    def test_自检帧会被mac_spec打包(self):
        文本 = (根目录 / "自动脚本_mac.spec").read_text(encoding="utf-8")
        self.assertIn('".jpg"', 文本)
        帧 = list((根目录 / "模块" / "检测" / "YOLO检测器" / "自检帧").glob("*.jpg"))
        self.assertGreaterEqual(len(帧), 2)


# ----------------------------------------------------------------------------- P2
class P2页面识别缓存测试(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from 模块.检测.模板匹配器 import 模板匹配引擎

        cls.引擎 = 模板匹配引擎(图片库路径=根目录 / "img")

    def _新识别器(self):
        from 模块.检测.页面识别器 import 页面识别器

        return 页面识别器(self.引擎)

    def test_缓存结果与不缓存逐字段一致(self):
        图片 = sorted(夹具.glob("*.png")) + sorted((夹具 / "rc179_zoom").glob("*.png"))
        self.assertGreater(len(图片), 10)
        识别器 = self._新识别器()
        对照 = self._新识别器()
        for 路径 in 图片:
            图像 = _读图(路径)
            if 图像 is None:
                continue
            for 战斗中 in (False, True):
                首次 = 识别器._识别单帧缓存(图像, 战斗中)
                再次 = 识别器._识别单帧缓存(图像, 战斗中)  # 同一帧对象 → 命中
                直接 = 对照._识别单帧(图像, 战斗中=战斗中)
                self.assertEqual(首次, 直接, 路径.name)
                self.assertEqual(再次, 直接, 路径.name)

    def test_同帧只算一次_改图或换战斗标志会重算(self):
        识别器 = self._新识别器()
        图像 = _读图(夹具 / "coc_home_18_647_5.png")
        with mock.patch.object(识别器, "_识别单帧", wraps=识别器._识别单帧) as 单帧:
            识别器.识别(图像)
            识别器.识别(图像)
            self.assertEqual(单帧.call_count, 1)
            识别器.识别(图像, 战斗中=True)
            self.assertEqual(单帧.call_count, 2)
            图像[10, 10] = (图像[10, 10] + 1) % 255  # 调用方原地改图
            识别器.识别(图像, 战斗中=True)
            self.assertEqual(单帧.call_count, 3)
            识别器.识别(图像.copy(), 战斗中=True)  # 内容相同但是另一帧对象：按帧身份重算
            self.assertEqual(单帧.call_count, 4)

    def test_同一帧两次调用不推进两帧确认(self):
        from 模块.检测.页面识别器 import 页面识别结果

        识别器 = self._新识别器()
        候选 = 页面识别结果("建造菜单候选", None, 0.9, ("测试",))
        图像 = np.zeros((600, 800, 3), np.uint8)
        with mock.patch.object(识别器, "_识别单帧", return_value=候选):
            self.assertEqual(识别器.识别(图像).页面, "未知")
            self.assertEqual(识别器.识别(图像).页面, "未知")  # 同一帧对象：不确认
            self.assertEqual(识别器.识别(图像.copy()).页面, "建造菜单展开")  # 新帧对象才确认


# ----------------------------------------------------------------------------- P3
class _假设备:
    参考宽度 = 800
    参考高度 = 600

    def __init__(self, 图像列表):
        self.图像列表 = list(图像列表)
        self.次数 = 0

    def 获取屏幕图像cv(self, *参数):
        图像 = self.图像列表[min(self.次数, len(self.图像列表) - 1)]
        self.次数 += 1
        return 图像.copy()


class P3参考帧缓存测试(unittest.TestCase):
    def _屏幕(self, 图像列表):
        from 核心.ADB屏幕 import ADB屏幕

        屏幕 = ADB屏幕(_假设备(图像列表))
        屏幕._最短截图间隔秒 = 1000.0
        return 屏幕

    def test_整屏缓存逐像素一致且返回副本(self):
        原图 = np.random.default_rng(1).integers(0, 255, (1080, 1920, 3), dtype=np.uint8)
        屏幕 = self._屏幕([原图])
        期望 = cv2.resize(原图, (800, 600), interpolation=cv2.INTER_AREA)
        第一 = 屏幕.获取屏幕图像cv(0, 0, 800, 600)
        第一[:] = 0  # 调用方原地修改
        第二 = 屏幕.获取屏幕图像cv()
        第三 = 屏幕.获取屏幕图像cv(0, 0, 800, 600)
        self.assertTrue(np.array_equal(第二, 期望))
        self.assertTrue(np.array_equal(第三, 期望))
        self.assertIsNot(第二, 第三)
        self.assertEqual(屏幕.设备.次数, 1)

    def test_ROI路径不变_换帧失效(self):
        甲 = np.random.default_rng(2).integers(0, 255, (1080, 1920, 3), dtype=np.uint8)
        乙 = np.random.default_rng(3).integers(0, 255, (1080, 1920, 3), dtype=np.uint8)
        屏幕 = self._屏幕([甲, 乙])
        屏幕.获取屏幕图像cv(0, 0, 800, 600)
        区域 = 屏幕.获取屏幕图像cv(100, 50, 300, 250)
        期望区域 = cv2.resize(甲[90:450, 240:720], (200, 200), interpolation=cv2.INTER_AREA)
        self.assertTrue(np.array_equal(区域, 期望区域))
        新 = 屏幕.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        self.assertTrue(np.array_equal(新, cv2.resize(乙, (800, 600), interpolation=cv2.INTER_AREA)))

    def test_设备即参考尺寸时不缓存仍返回副本(self):
        原图 = np.random.default_rng(4).integers(0, 255, (600, 800, 3), dtype=np.uint8)
        屏幕 = self._屏幕([原图])
        结果 = 屏幕.获取屏幕图像cv()
        结果[:] = 0
        self.assertTrue(np.array_equal(屏幕.获取屏幕图像cv(), 原图))


# ----------------------------------------------------------------------------- P4
try:
    from PySide6.QtWidgets import QApplication
except Exception:  # pragma: no cover
    QApplication = None


@unittest.skipIf(QApplication is None, "需要 PySide6")
class P4日志视图增量测试(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.应用 = QApplication.instance() or QApplication([])

    def _结果(self, 条目, 模式="全部"):
        from 应用.日志模型 import 渲染结果

        return 渲染结果(tuple(条目), 模式, len(条目), 0, len(条目))

    @staticmethod
    def _条目(序号, 重复=1):
        from 应用.日志模型 import 渲染条目

        文本 = ["开始任务：进攻", "[警告] 下兵失败", "搜敌：下一个", "护盾等待", "普通信息"][序号 % 5]
        return 渲染条目(1000.0 + 序号, "r", f"{文本}{序号}", "正常", 重复)

    @staticmethod
    def _导出(视图):
        from PySide6.QtGui import QTextTable

        文档 = 视图.document()
        输出 = []
        for 帧 in 文档.rootFrame().childFrames():
            if isinstance(帧, QTextTable):
                for 行 in range(帧.rows()):
                    for 列 in range(帧.columns()):
                        格 = 帧.cellAt(行, 列).format().toTableCellFormat()
                        输出.append(("格", 行, 列, 格.leftPadding(), 格.rightPadding(), 格.topPadding(),
                                   格.bottomPadding(), str(格.verticalAlignment())))
        块 = 文档.begin()
        while 块.isValid():
            迭代 = 块.begin()
            while not 迭代.atEnd():
                片段 = 迭代.fragment()
                格式 = 片段.charFormat()
                输出.append((
                    片段.text(), 格式.foreground().color().name(),
                    格式.background().color().name() if 格式.background().style() else None,
                    tuple(格式.fontFamilies() or ()), 格式.fontWeight(), 格式.fontPointSize(),
                    格式.anchorHref(), str(格式.verticalAlignment()),
                ))
                迭代 += 1
            输出.append(("块", 块.blockFormat().nonBreakableLines(), str(块.blockFormat().alignment())))
            块 = 块.next()
        return 输出

    def _视图(self, 现场图=False):
        from 界面.主题 import 深色
        from 界面.日志视图 import 日志视图

        视图 = 日志视图(深色)
        视图.resize(600, 400)
        if 现场图:
            视图.现场图查找 = lambda 时间戳: object()
        return 视图

    def test_增量追加与整表重建输出一致(self):
        from 界面.主题 import 深色

        for 现场图 in (False, True):
            for 胶囊 in (True, False):
                增量 = self._视图(现场图)
                增量.胶囊 = 胶囊
                增量.显示(self._结果([self._条目(i) for i in range(40)]), 深色)
                with mock.patch.object(增量, "setHtml", wraps=增量.setHtml) as 整表:
                    for 步 in range(1, 25):
                        列表 = [self._条目(i) for i in range(步, 40 + 步)]
                        if 步 % 4 == 0:
                            列表[-1] = self._条目(39 + 步, 重复=3)  # 末行“×N”变化
                        增量.显示(self._结果(列表), 深色)
                    self.assertEqual(整表.call_count, 0, "应全部走增量")
                对照 = self._视图(现场图)
                对照.胶囊 = 胶囊
                对照.显示(self._结果(列表), 深色)
                self.assertEqual(self._导出(增量), self._导出(对照))
                self.assertEqual(增量._链接, 对照._链接)
                self.assertEqual(增量.toPlainText(), 对照.toPlainText())

    def test_大变化或切模式回到整表重建(self):
        from 界面.主题 import 深色

        视图 = self._视图()
        视图.显示(self._结果([self._条目(i) for i in range(40)]), 深色)
        with mock.patch.object(视图, "setHtml", wraps=视图.setHtml) as 整表:
            视图.显示(self._结果([self._条目(i) for i in range(100, 140)]), 深色)
            self.assertEqual(整表.call_count, 1)
            视图.显示(self._结果([self._条目(i) for i in range(100, 141)], 模式="重点"), 深色)
            self.assertEqual(整表.call_count, 2)

    def test_现场图链接键用时间戳(self):
        from 界面.主题 import 深色

        视图 = self._视图(现场图=True)
        视图.显示(self._结果([self._条目(i) for i in range(10)]), 深色)
        self.assertIn("scene:1001.000000", 视图._链接)
        收到 = []
        视图.请求现场图.connect(lambda 时间戳, 文本: 收到.append((时间戳, 文本)))
        from PySide6.QtCore import QUrl

        视图._点击链接(QUrl("scene:1001.000000"))
        self.assertEqual(收到[0][0], 1001.0)


# ----------------------------------------------------------------------------- P5
class P5日志聚合缓存测试(unittest.TestCase):
    def _聚合器(self):
        from 应用.日志模型 import 日志聚合器

        队列 = queue.Queue()
        历史 = []
        聚合 = 日志聚合器(队列, lambda 标志, 起点: [项 for 项 in 历史 if 项.记录时间 >= 起点], lambda: ["r"])
        return 聚合, 队列, 历史

    def _无缓存渲染(self, 聚合, 模式):
        return 聚合._计算渲染(模式)

    def test_缓存与重算一致_任何输入都会失效(self):
        聚合, 队列, 历史 = self._聚合器()
        现在 = time.time()
        for i in range(50):
            队列.put({"机器人ID": "r", "内容": f"[12:00:00] 搜敌 {i % 7}", "记录时间": 现在 + i})
        聚合.消费实时队列()
        历史.append(SimpleNamespace(记录时间=现在 + 100, 日志内容="开始任务：进攻"))
        聚合.同步历史()
        for 模式 in ("重点", "全部", "异常"):
            self.assertEqual(聚合.渲染(模式), self._无缓存渲染(聚合, 模式))
            self.assertIs(聚合.渲染(模式), 聚合.渲染(模式))  # 无变化：直接复用
        版本 = 聚合.版本
        旧 = 聚合.渲染("全部")
        聚合.记录操作("已保存设置")
        self.assertGreater(聚合.版本, 版本)
        self.assertIsNot(聚合.渲染("全部"), 旧)
        self.assertEqual(聚合.渲染("全部"), self._无缓存渲染(聚合, "全部"))
        聚合.清空显示()
        self.assertEqual(聚合.渲染("全部"), self._无缓存渲染(聚合, "全部"))
        # 外部直接改列表（绕过接口）也不会读到旧缓存
        from 应用.日志模型 import 日志条目

        聚合._实时.append(日志条目(time.time() + 500, "r", "失败了", "正常"))
        self.assertEqual(聚合.渲染("全部"), self._无缓存渲染(聚合, "全部"))
        self.assertEqual(聚合.全部条目(), 聚合._计算全部条目())

    def test_级别推断缓存与原逻辑一致(self):
        from 应用 import 日志模型

        for 文本, 级别 in [("下兵失败", "正常"), ("[警告] x", "正常"), ("资源不足", "正常"),
                         ("正常", "警告"), ("点击护栏画面识别 失败", "正常"), ("胜利", "正常")]:
            self.assertEqual(日志模型.推断级别(文本, 级别), 日志模型._推断级别缓存.__wrapped__(文本, 级别)
                             if 级别 not in ("警告", "错误") else 级别)
            self.assertEqual(日志模型.是否重点(文本, 级别), 日志模型._是否重点缓存.__wrapped__(文本, 级别))


# ----------------------------------------------------------------------------- P6
class P6AppNap测试(unittest.TestCase):
    def test_防休眠同时开关AppNap(self):
        from 模块.防休眠 import 防休眠控制器

        后端 = mock.Mock()
        后端.开始活动.return_value = "令牌"
        进程 = mock.Mock()
        进程.poll.return_value = None
        控制器 = 防休眠控制器(平台名称="darwin", 进程启动器=lambda *a, **k: 进程, AppNap后端=后端)
        self.assertTrue(控制器.保持唤醒())
        self.assertTrue(控制器.已禁用AppNap)
        后端.开始活动.assert_called_once()
        self.assertTrue(控制器.保持唤醒())  # 重复调用不重复声明
        后端.开始活动.assert_called_once()
        self.assertTrue(控制器.允许休眠())
        后端.结束活动.assert_called_once_with("令牌")
        self.assertFalse(控制器.已禁用AppNap)

    def test_注入进程启动器时不触碰系统(self):
        from 模块.防休眠 import 防休眠控制器

        控制器 = 防休眠控制器(平台名称="darwin", 进程启动器=lambda *a, **k: mock.Mock())
        self.assertIsNone(控制器._AppNap)

    def test_后端异常不影响防休眠(self):
        from 模块.防休眠 import 防休眠控制器

        后端 = mock.Mock()
        后端.开始活动.side_effect = RuntimeError("x")
        进程 = mock.Mock()
        进程.poll.return_value = None
        控制器 = 防休眠控制器(平台名称="darwin", 进程启动器=lambda *a, **k: 进程, AppNap后端=后端)
        self.assertTrue(控制器.保持唤醒())
        self.assertFalse(控制器.已禁用AppNap)

    def test_非mac平台无后端(self):
        from 模块.AppNap import 创建默认后端

        self.assertIsNone(创建默认后端("win32"))

    @unittest.skipUnless(sys.platform == "darwin", "macOS")
    def test_真实后端可开关(self):
        from 模块.AppNap import AppNap控制器, _ObjC运行时

        for 后端 in ("默认", _ObjC运行时()):
            控制器 = AppNap控制器(后端)
            self.assertTrue(控制器.禁用())
            self.assertTrue(控制器.恢复())


# ----------------------------------------------------------------------------- P7
_样例配置 = (
    'bst.instance.Tiramisu64.android_sound_while_tapping="1"\n'
    'bst.instance.Tiramisu64.astc_decoding_mode="software"\n'
    'bst.instance.Tiramisu64.cpus="4"\n'
    'bst.instance.Tiramisu64.dpi="320"\n'
    'bst.instance.Tiramisu64.fb_height="1920"\n'
    'bst.instance.Tiramisu64.fb_width="1080"\n'
    'bst.instance.Tiramisu64.max_fps="60"\n'
    'bst.mim.max_fps="60"\n'
    'bst.mute_all_instances="0"\n'
)


class P7BlueStacks设置测试(unittest.TestCase):
    def test_静音只改两行并备份(self):
        from 模块 import BlueStacks设置 as 设置

        with tempfile.TemporaryDirectory() as 目录:
            路径 = pathlib.Path(目录) / "bluestacks.conf"
            路径.write_text(_样例配置, encoding="utf-8")
            备份 = 设置.写入(设置.静音更改(), 路径, 检查运行=False)
            self.assertEqual(备份.read_text(encoding="utf-8"), _样例配置)
            新 = 路径.read_text(encoding="utf-8").splitlines()
            旧 = _样例配置.splitlines()
            差异 = [(a, b) for a, b in zip(旧, 新) if a != b]
            self.assertEqual(差异, [
                ('bst.instance.Tiramisu64.android_sound_while_tapping="1"',
                 'bst.instance.Tiramisu64.android_sound_while_tapping="0"'),
                ('bst.mute_all_instances="0"', 'bst.mute_all_instances="1"'),
            ])
            设置.恢复(备份, 路径, 检查运行=False)
            self.assertEqual(路径.read_text(encoding="utf-8"), _样例配置)

    def test_帧率只改实例键_不碰mim(self):
        from 模块 import BlueStacks设置 as 设置

        新 = 设置.替换值(_样例配置, "max_fps", "30", "Tiramisu64")
        self.assertIn('bst.instance.Tiramisu64.max_fps="30"', 新)
        self.assertIn('bst.mim.max_fps="60"', 新)

    def test_禁止分辨率DPI核数(self):
        from 模块 import BlueStacks设置 as 设置

        for 键, 值 in (("dpi", "240"), ("fb_width", "720"), ("cpus", "2"), ("ram", "2048")):
            with self.assertRaises(设置.BlueStacks设置错误):
                设置.替换值(_样例配置, 键, 值, "Tiramisu64")
        with self.assertRaises(设置.BlueStacks设置错误):
            设置.替换值(_样例配置, "max_fps", "20", "Tiramisu64")

    def test_运行中拒绝写入(self):
        from 模块 import BlueStacks设置 as 设置

        with mock.patch.object(设置, "BlueStacks正在运行", return_value=True):
            with self.assertRaises(设置.BlueStacks设置错误):
                设置.写入(设置.静音更改(), pathlib.Path("/不存在"))


# ----------------------------------------------------------------------------- P8
class P8SQLite长连接测试(unittest.TestCase):
    def setUp(self):
        self.目录 = tempfile.TemporaryDirectory()
        self.路径 = os.path.join(self.目录.name, "测试.db")

    def tearDown(self):
        from 数据库.任务数据库 import 任务数据库

        任务数据库._线程连接.表 = {}
        self.目录.cleanup()

    def test_同线程复用连接_跨线程各自连接(self):
        from 数据库.任务数据库 import 任务数据库

        库 = 任务数据库(self.路径)
        with 库._获取连接() as 甲:
            pass
        with 库._获取连接() as 乙:
            pass
        self.assertIs(甲, 乙)
        其它 = {}

        def 线程():
            with 库._获取连接() as 连接:
                其它["连接"] = 连接
            库.关闭本线程连接()

        t = threading.Thread(target=线程)
        t.start()
        t.join()
        self.assertIsNot(其它["连接"], 甲)
        self.assertEqual(甲.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")

    def test_未提交事务照旧被丢弃_出错连接不复用(self):
        from 数据库.任务数据库 import 任务数据库

        库 = 任务数据库(self.路径)
        with 库._获取连接() as 连接:
            连接.execute("INSERT INTO 系统配置 (配置键, 配置值) VALUES ('k', 'v')")  # 不 commit
        self.assertIsNone(库.读取系统配置("k"))
        with self.assertRaises(RuntimeError):
            with 库._获取连接() as 连接:
                raise RuntimeError("x")
        with 库._获取连接() as 新连接:
            pass
        self.assertIsNot(新连接, 连接)

    def test_读写结果与每次新建连接一致(self):
        from 数据库.任务数据库 import 任务数据库

        库 = 任务数据库(self.路径)
        for i in range(20):
            库.记录日志("bot", f"日志{i}", time.time() + 60)
        库.保存系统配置("a", "1")
        库.更新状态("bot", "过夜运行看板", {"待命次数": 2})
        with sqlite3.connect(self.路径) as 独立:
            行 = 独立.execute("SELECT 日志内容 FROM 任务日志 WHERE 机器人标志='bot' ORDER BY 记录时间").fetchall()
        self.assertEqual([r[0] for r in 行], [f"日志{i}" for i in range(20)])
        self.assertEqual(库.读取系统配置("a"), "1")
        self.assertEqual(库.获取最新完整状态("bot").状态数据["过夜运行看板"], {"待命次数": 2})

    def test_文件被替换后自动重连(self):
        from 数据库.任务数据库 import 任务数据库

        库 = 任务数据库(self.路径)
        库.保存系统配置("a", "旧")
        with 库._获取连接() as 旧连接:
            pass
        for 后缀 in ("", "-wal", "-shm"):
            if os.path.exists(self.路径 + 后缀):
                os.remove(self.路径 + 后缀)
        新库 = 任务数据库(self.路径)  # 重新建表
        self.assertIsNone(新库.读取系统配置("a"))
        with 库._获取连接() as 新连接:
            pass
        self.assertIsNot(新连接, 旧连接)


# ----------------------------------------------------------------------------- P9
class _假ADB服务器:
    """实现 adb server 协议的最小子集：transport / features / exec / shell,v2。"""

    def __init__(self, 设备="emulator-5554", 拒绝transport=False, 挂起=False, 服务阶段=None):
        self.设备 = 设备
        self.拒绝transport = 拒绝transport
        self.挂起 = 挂起
        # 服务阶段：None 正常；"不回OKAY" 收到服务后不应答；"断开" 收到服务后直接断开；"FAIL" 明确拒绝
        self.服务阶段 = 服务阶段
        self.收到服务: list[str] = []
        self.监听 = socket.socket()
        self.监听.bind(("127.0.0.1", 0))
        self.监听.listen(8)
        self.端口 = self.监听.getsockname()[1]
        self._线程 = threading.Thread(target=self._循环, daemon=True)
        self._线程.start()

    def 关闭(self):
        self.监听.close()

    @staticmethod
    def _读请求(连接):
        长度 = int(连接.recv(4), 16)
        return 连接.recv(长度).decode()

    def _循环(self):
        while True:
            try:
                连接, _ = self.监听.accept()
            except OSError:
                return
            threading.Thread(target=self._处理, args=(连接,), daemon=True).start()

    def _处理(self, 连接):
        try:
            请求 = self._读请求(连接)
            self.收到服务.append(请求)
            if 请求.endswith(":features"):
                负载 = b"shell_v2,cmd"
                连接.sendall(b"OKAY" + b"%04x" % len(负载) + 负载)
                return
            if 请求.startswith("host:transport:"):
                if self.拒绝transport or 请求.split(":", 2)[2] != self.设备:
                    原因 = b"device not found"
                    连接.sendall(b"FAIL" + b"%04x" % len(原因) + 原因)
                    return
                连接.sendall(b"OKAY")
                服务 = self._读请求(连接)
                self.收到服务.append(服务)
                if self.服务阶段 == "不回OKAY":
                    time.sleep(3)
                    return
                if self.服务阶段 == "断开":
                    return
                if self.服务阶段 == "FAIL":
                    原因 = b"closed"
                    连接.sendall(b"FAIL" + b"%04x" % len(原因) + 原因)
                    return
                连接.sendall(b"OKAY")
                if self.挂起:
                    time.sleep(3)
                    return
                if 服务.startswith("exec:"):
                    连接.sendall(("EXEC:" + 服务[5:]).encode() * 1000)
                elif 服务.startswith("shell,v2,raw:"):
                    命令 = 服务.split(":", 1)[1]
                    for 类型, 数据 in ((1, f"out:{命令}".encode()), (2, b"err"), (1, b"!")):
                        连接.sendall(bytes([类型]) + struct.pack("<I", len(数据)) + 数据)
                    退出码 = 3 if "fail" in 命令 else 0
                    连接.sendall(bytes([3]) + struct.pack("<I", 1) + bytes([退出码]))
        finally:
            连接.close()


class P9ADB套接字测试(unittest.TestCase):
    def test_命令翻译(self):
        from 模块.ADB套接字 import 翻译命令

        self.assertEqual(翻译命令(["exec-out", "screencap"]), ("exec", "screencap"))
        self.assertEqual(翻译命令(["shell", "input", "tap", "1", "2"]), ("shell", "input tap 1 2"))
        self.assertIsNone(翻译命令(["shell", "-t", "ls"]))
        self.assertIsNone(翻译命令(["reconnect"]))
        self.assertIsNone(翻译命令(["shell"]))
        self.assertIsNone(翻译命令(["get-state"]))

    def test_shell与exec协议输出(self):
        from 模块.ADB套接字 import ADB套接字客户端

        服务器 = _假ADB服务器()
        try:
            客户端 = ADB套接字客户端(服务器.端口)
            结果 = 客户端.执行("emulator-5554", ["shell", "input", "tap", "1", "2"], 5)
            self.assertEqual((结果.returncode, 结果.stdout, 结果.stderr), (0, b"out:input tap 1 2!", b"err"))
            失败 = 客户端.执行("emulator-5554", ["shell", "fail"], 5)
            self.assertEqual(失败.returncode, 3)
            截图 = 客户端.执行("emulator-5554", ["exec-out", "screencap"], 5)
            self.assertEqual(截图.stdout, b"EXEC:screencap" * 1000)
            self.assertEqual(截图.returncode, 0)
            self.assertIn("shell,v2,raw:input tap 1 2", 服务器.收到服务)
        finally:
            服务器.关闭()

    def test_服务未接受前出错要求回退_连续回退后暂停(self):
        from 模块.ADB套接字 import ADB套接字客户端, 需要回退

        服务器 = _假ADB服务器(拒绝transport=True)
        try:
            客户端 = ADB套接字客户端(服务器.端口)
            for _ in range(3):
                with self.assertRaises(需要回退):
                    客户端.执行("emulator-5554", ["shell", "input", "tap", "1", "2"], 5)
            self.assertFalse(客户端.可用())
            # 设备端从未收到 input 命令：回退到子进程不会造成重复点击
            self.assertFalse(any("input" in 服务 for 服务 in 服务器.收到服务))
        finally:
            服务器.关闭()
        关闭端口 = ADB套接字客户端(1)
        with self.assertRaises(需要回退):
            关闭端口.执行("emulator-5554", ["exec-out", "screencap"], 1)

    def test_服务已接受后超时_点击抛TimeoutExpired_截图可回退(self):
        from 模块.ADB套接字 import ADB套接字客户端, 需要回退

        服务器 = _假ADB服务器(挂起=True)
        try:
            客户端 = ADB套接字客户端(服务器.端口)
            with self.assertRaises(subprocess.TimeoutExpired):
                客户端.执行("emulator-5554", ["shell", "input", "tap", "1", "2"], 0.5)
            with self.assertRaises(需要回退):
                客户端.执行("emulator-5554", ["exec-out", "screencap"], 0.5)
        finally:
            服务器.关闭()

    def test_服务请求已发出后不回OKAY_非幂等命令绝不回退(self):
        """评审必修：exec/shell 请求写出后等 OKAY 超时，设备可能已执行，不能交给 hd-adb 重放。"""
        from 模块.ADB套接字 import ADB套接字客户端

        服务器 = _假ADB服务器(服务阶段="不回OKAY")
        try:
            客户端 = ADB套接字客户端(服务器.端口)
            for 参数 in (["shell", "input", "tap", "1", "2"], ["shell", "input", "swipe", "1", "2", "3", "4"],
                       ["shell", "input", "keyevent", "4"]):
                开始 = time.monotonic()
                with self.assertRaises(subprocess.TimeoutExpired):
                    客户端.执行("emulator-5554", 参数, 0.5)
                self.assertLess(time.monotonic() - 开始, 2.0)
            self.assertEqual(sum(1 for 服务 in 服务器.收到服务 if "input tap" in 服务), 1)
        finally:
            服务器.关闭()

    def test_服务请求已发出后断开_返回error_closed不回退(self):
        from 模块.ADB套接字 import ADB套接字客户端

        服务器 = _假ADB服务器(服务阶段="断开")
        try:
            客户端 = ADB套接字客户端(服务器.端口)
            结果 = 客户端.执行("emulator-5554", ["shell", "input", "tap", "1", "2"], 2)
            self.assertEqual(结果.returncode, 1)
            self.assertIn(b"error: closed", 结果.stderr)
        finally:
            服务器.关闭()

    def test_服务阶段明确FAIL_可以回退(self):
        from 模块.ADB套接字 import ADB套接字客户端, 需要回退

        服务器 = _假ADB服务器(服务阶段="FAIL")
        try:
            客户端 = ADB套接字客户端(服务器.端口)
            with self.assertRaises(需要回退):
                客户端.执行("emulator-5554", ["shell", "input", "tap", "1", "2"], 2)
        finally:
            服务器.关闭()

    def test_设备类_请求发出后失败_点击不重放_截图只重试一次(self):
        from 模块 import ADB套接字

        for 阶段 in ("不回OKAY", "断开"):
            服务器 = _假ADB服务器(服务阶段=阶段)
            try:
                设备 = self._设备(服务器.端口)
                点击 = [设备.adb路径, "-s", "emulator-5554", "shell", "input", "tap", "1", "2"]
                截图 = [设备.adb路径, "-s", "emulator-5554", "exec-out", "screencap", "-p"]
                with mock.patch.dict(os.environ, {"COCAUTO_ADB_SOCKET": "1"}), \
                        mock.patch.object(设备, "_子进程运行ADB命令", return_value="旧路径") as 子进程:
                    if 阶段 == "不回OKAY":
                        with self.assertRaises(subprocess.TimeoutExpired):
                            设备._运行ADB命令(点击, 0.5, binary=False, startupinfo=None, creationflags=0)
                    else:
                        结果 = 设备._运行ADB命令(点击, 0.5, binary=False, startupinfo=None, creationflags=0)
                        self.assertEqual(结果.returncode, 1)
                    子进程.assert_not_called()
                    self.assertEqual(
                        设备._运行ADB命令(截图, 0.5, binary=False, startupinfo=None, creationflags=0), "旧路径"
                    )
                    self.assertEqual(子进程.call_count, 1)
                    self.assertEqual(子进程.call_args[0][0], 截图)
            finally:
                服务器.关闭()
                ADB套接字._客户端表.pop(服务器.端口, None)

    def _设备(self, 端口):
        from 模块.ADB设备操作类 import ADB设备操作类

        self.临时 = tempfile.NamedTemporaryFile(delete=False)
        self.临时.close()
        self.addCleanup(os.unlink, self.临时.name)
        设备 = ADB设备操作类.__new__(ADB设备操作类)
        设备.adb路径 = self.临时.name
        设备._runner = subprocess.run
        设备.ADB服务器端口 = 端口
        return 设备

    def test_设备类优先走套接字_失败回退子进程(self):
        from 模块 import ADB套接字

        服务器 = _假ADB服务器()
        try:
            设备 = self._设备(服务器.端口)
            命令 = [设备.adb路径, "-s", "emulator-5554", "shell", "wm", "size"]
            with mock.patch.dict(os.environ, {"COCAUTO_ADB_SOCKET": "1"}), \
                    mock.patch.object(设备, "_子进程运行ADB命令") as 子进程:
                结果 = 设备._运行ADB命令(命令, 5, binary=False, startupinfo=None, creationflags=0)
                self.assertEqual(结果.stdout, b"out:wm size!")
                子进程.assert_not_called()
                # 非 shell/exec-out 命令仍走子进程
                设备._运行ADB命令([设备.adb路径, "-s", "emulator-5554", "reconnect"], 5,
                              binary=False, startupinfo=None, creationflags=0)
                self.assertEqual(子进程.call_count, 1)
                # 开关关闭 → 子进程
                with mock.patch.dict(os.environ, {"COCAUTO_ADB_SOCKET": "0"}):
                    设备._运行ADB命令(命令, 5, binary=False, startupinfo=None, creationflags=0)
                self.assertEqual(子进程.call_count, 2)
        finally:
            服务器.关闭()
            ADB套接字._客户端表.pop(服务器.端口, None)
        # server 不在：回退子进程
        with mock.patch.dict(os.environ, {"COCAUTO_ADB_SOCKET": "1"}), \
                mock.patch.object(设备, "_子进程运行ADB命令", return_value="旧路径") as 子进程:
            self.assertEqual(
                设备._运行ADB命令(命令, 5, binary=False, startupinfo=None, creationflags=0), "旧路径"
            )
        ADB套接字._客户端表.pop(服务器.端口, None)

    def test_测试替换Popen时不走套接字(self):
        设备 = self._设备(1)
        with mock.patch.dict(os.environ, {"COCAUTO_ADB_SOCKET": "1"}), \
                mock.patch("subprocess.Popen"):
            self.assertIsNone(设备._尝试套接字执行([设备.adb路径, "-s", "x", "shell", "ls"], 1))


if __name__ == "__main__":
    unittest.main()
