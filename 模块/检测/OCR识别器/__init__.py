import threading
import gc
import time
from functools import wraps

import cv2
import threading
from functools import wraps
from queue import Queue
from concurrent.futures import ThreadPoolExecutor
from 工具包.工具函数 import 打印运行耗时
from 模块 import 性能计数器 as _性能
from .rapidocr_onnxruntime.main import RapidOCR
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


@线程安全单例
class 安全OCR引擎:
    """RapidOCR的线程安全代理类"""

    def __init__(self, 配置文件路径=None, **配置参数):
        self._操作锁 = threading.Lock()  # 实例方法调用锁
        self._配置文件路径 = 配置文件路径
        self._配置参数 = dict(配置参数)
        self._原始引擎 = RapidOCR(配置文件路径, **配置参数)  # 真正的OCR引擎
        self._最近重置时间 = 0.0
        self._重置冷却秒数 = 20.0

    def __call__(self, *输入参数, **动态参数):
        """代理所有方法调用并自动加锁"""
        with self._操作锁:
            开始 = time.perf_counter()
            try:
                返回 = self._原始引擎(*输入参数, **动态参数)
            finally:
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
            return ([] if 结果 is None else 结果), 附加信息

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
            旧引擎 = self._原始引擎
            释放 = getattr(旧引擎, "释放模型", None)
            if callable(释放):
                释放()
            self._最近重置时间 = 当前时间
            gc.collect()
            return True

    def 释放模型(self) -> None:
        """在机器人线程结束时释放 RapidOCR 持有的 native ONNX 会话。"""
        with self._操作锁:
            引擎 = self._原始引擎
            释放 = getattr(引擎, "释放模型", None)
            if callable(释放):
                释放()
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
