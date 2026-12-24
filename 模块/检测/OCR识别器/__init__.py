from 工具包.异常记录 import 记录当前异常
import copy
import gc
import hashlib
import sys
import threading
import time
from collections import OrderedDict
from functools import wraps
from pathlib import Path

import cv2
import numpy as np
from queue import Queue
from concurrent.futures import ThreadPoolExecutor
from 工具包.工具函数 import 打印运行耗时
from 模块 import 性能计数器 as _性能
from .rapidocr_onnxruntime.main import RapidOCR

高清认字模型 = Path(__file__).resolve().parent / "rapidocr_onnxruntime" / "models" / "PP-OCRv6_rec_small.onnx"
#

def 线程安全单例(原始类):
    """
    单例模式装饰器（线程安全版）
    功能：
    1. 保证被装饰的类全局只有一个实例
    2. 所有方法调用自动加锁保证线程安全
    """
    实例容器 = {}
    实例锁 = threading.Lock()  # 控制实例创建的锁

    @wraps(原始类)
    def 包装类(*参数, **配置参数):
        # 双重检查锁定模式（提升性能）
        if 原始类 not in 实例容器:
            with 实例锁:
                if 原始类 not in 实例容器:
                    实例容器[原始类] = 原始类(*参数, **配置参数)
        return 实例容器[原始类]

    return 包装类


def 平台默认OCR参数(配置参数: dict, 平台: str | None = None) -> dict:
    """Mac 上 ONNX 每个会话用 2 线程（实测 OCR 快约 25%）。

    config.yaml 固定单线程是为了 Windows 低分页文件环境不触发 bad allocation；
    Mac 内存充足，不受此限。调用方显式传了线程数时以调用方为准。
    """
    平台 = 平台 or sys.platform
    参数 = dict(配置参数)
    if 平台 == "darwin" and "intra_op_num_threads" not in 参数:
        参数["intra_op_num_threads"] = 2
    return 参数


# 单行窄条（高 ≤64、宽 ≥3×高）检测时短边只放大到 96，而不是全局的 320。
# 2026-12-11 实测：胜利之星行 400×60 162ms→40ms、资源数字 200×60 82ms→26ms，
# 读数一致；多行区域（资源车操作栏 300×185）降到 160 会丢字，所以只对窄条。
# 兵种格 70×42 不满足宽≥3×高，仍用 320（配置里有专门调优说明）。
单行条最大高度 = 64
单行条最小宽高比 = 3.0
单行条检测短边 = 96


def 是单行窄条(图像) -> bool:
    try:
        高, 宽 = 图像.shape[:2]
    except (AttributeError, ValueError):
        return False
    return 0 < 高 <= 单行条最大高度 and 宽 >= 高 * 单行条最小宽高比


@线程安全单例
class 安全OCR引擎:
    """RapidOCR的线程安全代理类"""

    def __init__(self, 配置文件路径=None, **配置参数):
        self._操作锁 = threading.Lock()  # 实例方法调用锁
        配置参数 = 平台默认OCR参数(配置参数)
        self._配置文件路径 = 配置文件路径
        self._配置参数 = dict(配置参数)
        self._原始引擎 = RapidOCR(配置文件路径, **配置参数)  # 真正的OCR引擎
        self._最近重置时间 = 0.0
        self._重置冷却秒数 = 20.0
        self._ROI缓存上限 = 64
        self._ROI缓存: OrderedDict = OrderedDict()
        self._高清引擎 = None

    def 读高清(self, 图像):
        """高清截图（建造菜单）用新的认字模型 PP-OCRv6，找字还是用原来那个；用不了就照旧。

        12/25 拿 31 张真实菜单比：名字认得 300 个对 277 个；价钱旁边的图标读成多一个 0 的 9 次对 17 次。
        缩成 800×600 的图上它反而差（15000 读成 1500、1/1 读成 1/I），所以别的地方照旧。多占约 90 MB。
        """
        if not 高清认字模型.is_file() or getattr(self, "_高清引擎", None) is False:
            return self(图像)
        with self._操作锁:
            键 = self._计算ROI缓存键((图像,), {"高清": True})
            if 键 is not None and 键 in self._ROI缓存:
                self._ROI缓存.move_to_end(键)
                _性能.记录命中("OCR")
                return copy.deepcopy(self._ROI缓存[键])
            开始 = time.perf_counter()
            try:
                if getattr(self, "_高清引擎", None) is None:
                    self._高清引擎 = RapidOCR(self._配置文件路径, **{**self._配置参数, "rec_model_path": str(高清认字模型)})
                self._原始引擎._ensure_text_det()
                self._高清引擎.text_det = self._原始引擎.text_det
                返回 = self._高清引擎(图像)
            except Exception:
                记录当前异常()
                self._高清引擎 = False                 # 这次运行不再试
                返回 = None
            finally:
                _性能.记录("OCR", (time.perf_counter() - 开始) * 1000.0)
            if 返回 is not None:
                结果 = ([] if 返回[0] is None else 返回[0]), 返回[1]
                if 键 is not None and 结果[0]:
                    self._ROI缓存[键] = copy.deepcopy(结果)
                    while len(self._ROI缓存) > self._ROI缓存上限:
                        self._ROI缓存.popitem(last=False)
                return 结果
        return self(图像)

    def _放掉高清(self) -> None:
        if getattr(self, "_高清引擎", None):
            self._高清引擎.释放模型()
            self._高清引擎 = None

    @staticmethod
    def _计算ROI缓存键(输入参数, 动态参数):
        if len(输入参数) != 1:
            return None
        图像 = 输入参数[0]
        if not isinstance(图像, np.ndarray) or 图像.size == 0:
            return None
        try:
            参数键 = tuple(sorted(动态参数.items()))
            hash(参数键)
        except TypeError:
            return None
        连续图像 = np.ascontiguousarray(图像)
        指纹 = hashlib.sha256(memoryview(连续图像)).digest()
        return (图像.shape, str(图像.dtype), 指纹, 参数键)

    def 清空缓存(self) -> None:
        with self._操作锁:
            self._ROI缓存.clear()

    def __call__(self, *输入参数, **动态参数):
        """代理所有方法调用并自动加锁；对完全一致的 ROI 帧启用轻量 LRU 缓存。"""
        with self._操作锁:
            # 兼容 __new__ 构造的旧替身：缓存字段缺失时就地补齐，不能落到
            # __getattr__ 代理到原始引擎上。
            if "_ROI缓存" not in self.__dict__:
                self._ROI缓存 = OrderedDict()
                self._ROI缓存上限 = 64
            缓存键 = self._计算ROI缓存键(输入参数, 动态参数)
            if 缓存键 is not None and 缓存键 in self._ROI缓存:
                self._ROI缓存.move_to_end(缓存键)
                _性能.记录命中("OCR")
                return copy.deepcopy(self._ROI缓存[缓存键])

            开始 = time.perf_counter()
            检测器 = None
            原短边 = None
            if (
                len(输入参数) == 1
                and isinstance(输入参数[0], np.ndarray)
                and 动态参数.get("use_det", True) is not False
                and 是单行窄条(输入参数[0])
            ):
                确保 = getattr(self._原始引擎, "_ensure_text_det", None)
                if callable(确保):
                    try:
                        确保()
                        检测器 = getattr(self._原始引擎, "text_det", None)
                        原短边 = getattr(检测器, "limit_side_len", None)
                        if 原短边 is not None and getattr(检测器, "limit_type", "min") == "min":
                            检测器.limit_side_len = min(int(原短边), 单行条检测短边)
                        else:
                            检测器 = None
                    except Exception:
                        记录当前异常()
                        检测器 = None
            try:
                返回 = self._原始引擎(*输入参数, **动态参数)
            finally:
                if 检测器 is not None and 原短边 is not None:
                    检测器.limit_side_len = 原短边
                _性能.记录("OCR", (time.perf_counter() - 开始) * 1000.0)
            # RapidOCR 正常返回 (结果, 附加信息)，但空帧、模型刚释放
            # 或某些版本的异常恢复路径可能返回 None、结果列表，甚至
            # 只有一个元素的元组。统一成稳定的二元组，避免任务层的
            # ``结果, _ = OCR(...)`` 在空帧时再次触发解包异常。
            if isinstance(返回, tuple):
                结果 = 返回[0] if len(返回) >= 1 else []
                附加信息 = 返回[1] if len(返回) >= 2 else None
            else:
                结果, 附加信息 = 返回, None
            规范返回 = ([] if 结果 is None else 结果), 附加信息
            # 空结果不缓存：可能是模型恢复期/瞬时失败，同帧再读必须真正重试。
            if 缓存键 is not None and 规范返回[0]:
                self._ROI缓存[缓存键] = copy.deepcopy(规范返回)
                self._ROI缓存.move_to_end(缓存键)
                while len(self._ROI缓存) > self._ROI缓存上限:
                    self._ROI缓存.popitem(last=False)
            return 规范返回

    def 重置会话(self) -> bool:
        """释放发生 ONNX 内存错误的会话，下次调用按需重新加载模型。

        OCR 失败时不能在每一轮循环都创建一套新的 ONNX 对象。重置有
        冷却窗口：短时间内的重复失败沿用当前会话并由调用方结束本轮，
        防止 native session 分配/释放抖动最终把进程和分页文件耗尽。
        """
        with self._操作锁:
            当前时间 = time.monotonic()
            if 当前时间 - self._最近重置时间 < self._重置冷却秒数:
                return False
            # 内存不足时不能先创建新 RapidOCR 再删除旧会话：那会短暂
            # 同时持有两套 ONNX session，正好会把低内存问题放大成崩溃。
            # RapidOCR 已支持懒加载，只释放旧 session，后续真正需要 OCR
            # 时再按需创建一套即可。
            self._放掉高清()
            旧引擎 = self._原始引擎
            释放 = getattr(旧引擎, "释放模型", None)
            if callable(释放):
                释放()
            self._最近重置时间 = 当前时间
            self._ROI缓存.clear()
            gc.collect()
            return True

    def 释放模型(self) -> None:
        """在机器人线程结束时释放 RapidOCR 持有的 native ONNX 会话。"""
        with self._操作锁:
            self._放掉高清()
            引擎 = self._原始引擎
            释放 = getattr(引擎, "释放模型", None)
            if callable(释放):
                释放()
            self._ROI缓存.clear()
            gc.collect()

    def __getattr__(self, 属性名):
        """转发其他属性访问到原始引擎"""
        return getattr(self._原始引擎, 属性名)


# 使用示例
if __name__ == "__main__":
    # 第一次创建实例
    引擎1 = 安全OCR引擎(配置文件路径="配置.yaml")

    # 第二次获取的是同一个实例
    引擎2 = 安全OCR引擎()
    print(f"是否是同一个实例: {引擎1 is 引擎2}")  # 输出 True

    # 线程安全调用
    识别结果 = 引擎1("图片.jpg")
    print(识别结果)

# def 线程安全单例(原始类):
#     """增强型单例装饰器，支持实例池"""
#     实例容器 = {}
#     实例锁 = threading.Lock()
#
#     @wraps(原始类)
#     def 包装类(*参数, **配置参数):
#         if 原始类 not in 实例容器:
#             with 实例锁:
#                 if 原始类 not in 实例容器:
#                     实例容器[原始类] = 原始类(*参数, **配置参数)
#         return 实例容器[原始类]
#
#     return 包装类
#
#
# @线程安全单例
# class 安全OCR引擎:
#     """支持并发的OCR引擎池"""
#
#     def __init__(self, 工作线程数=4, **配置参数):
#         # 初始化引擎池
#         self.引擎池 = Queue()
#         self.锁 = threading.Lock()
#         self.执行器 = ThreadPoolExecutor(max_workers=工作线程数)
#
#         # 创建多个引擎实例
#         for _ in range(工作线程数):
#             self.引擎池.put(RapidOCR(**配置参数))
#
#     def __call__(self, 图像输入):
#         """提交OCR任务到线程池"""
#         未来对象 = self.执行器.submit(self._执行识别, 图像输入)
#         return 未来对象.result()  # 阻塞获取结果
#
#     def _执行识别(self, 图像输入):
#         """从池中获取引擎实例执行识别"""
#         # 获取引擎实例
#         with self.锁:
#             ocr_engine = self.引擎池.get()
#
#         try:
#             # 执行实际识别
#             return ocr_engine(图像输入)
#         finally:
#             # 归还实例到池
#             with self.锁:
#                 self.引擎池.put(ocr_engine)
#
#
# # 使用示例
# if __name__ == "__main__":
#     # 初始化引擎池（4个工作实例）
#     ocr_引擎 = 安全OCR引擎(
#         工作线程数=4,
#         #配置文件路径="配置.yaml"
#     )
#
#
#     # 并行识别示例
#     def 并行测试():
#         图像 = cv2.imread("OCR_Test.png")
#         结果1 = ocr_引擎(图像)  # 提交到线程池
#         结果2 = ocr_引擎(图像)
#         print(f"结果1: {结果1[0]}\n结果2: {结果2[0]}")
#
#
#     # 启动多个线程测试
#     threads = []
#     for _ in range(8):
#         t = threading.Thread(target=并行测试)
#         t.start()
#         threads.append(t)
#
#     for t in threads:
#         t.join()
