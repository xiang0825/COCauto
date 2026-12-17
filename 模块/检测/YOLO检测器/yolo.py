from 工具包.异常记录 import 记录当前异常
import logging
import os
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from io import BytesIO
import onnxruntime
from PIL import Image

from 模块 import 性能计数器 as _性能

np.set_printoptions(precision=4)


def 调整边界框尺寸(边界框数组, 当前尺寸, 原始形状):
    """将边界框从缩放后的尺寸调整回原始图像尺寸"""
    原始高度, 原始宽度 = 原始形状
    # 计算之前添加的填充量
    横向填充 = max(原始高度 - 原始宽度, 0) * (当前尺寸 / max(原始形状))
    纵向填充 = max(原始宽度 - 原始高度, 0) * (当前尺寸 / max(原始形状))

    # 去除填充后的实际图像尺寸
    无填充高度 = 当前尺寸 - 纵向填充
    无填充宽度 = 当前尺寸 - 横向填充

    # 将边界框坐标转换到原始图像坐标系
    边界框数组[:, 0] = ((边界框数组[:, 0] - 横向填充 // 2) / 无填充宽度) * 原始宽度  # x1
    边界框数组[:, 1] = ((边界框数组[:, 1] - 纵向填充 // 2) / 无填充高度) * 原始高度  # y1
    边界框数组[:, 2] = ((边界框数组[:, 2] - 横向填充 // 2) / 无填充宽度) * 原始宽度  # x2
    边界框数组[:, 3] = ((边界框数组[:, 3] - 纵向填充 // 2) / 无填充高度) * 原始高度  # y2
    return 边界框数组


def 生成检测结果(图像列表, 检测结果列表, 模型尺寸, 类别列表):
    """将检测结果转换为易读格式"""
    结果列表 = []
    # 确保输入是列表形式
    if not isinstance(图像列表, list):
        图像列表 = [图像列表]

    for 图像索引, (当前图像, 检测结果) in enumerate(zip(图像列表, 检测结果列表)):
        if 检测结果 is not None:
            # 将边界框调整回原始尺寸
            调整后结果 = 调整边界框尺寸(检测结果, 模型尺寸, 当前图像.shape[:2])
            for x1, y1, x2, y2, 置信度, 类别索引 in 调整后结果:
                结果列表.append({
                    "裁剪坐标": [int(x1), int(y1), int(x2), int(y2)],
                    "类别名称": 类别列表[int(类别索引)],
                    "置信度": float(置信度)
                })
        else:
            print("未检测到目标")
    return 结果列表


def 中心转角点(中心坐标数组):
    """将[中心x, 中心y, 宽, 高]转换为[左上x, 左上y, 右下x, 右下y]"""
    角点数组 = np.copy(中心坐标数组)
    角点数组[:, 0] = 中心坐标数组[:, 0] - 中心坐标数组[:, 2] / 2  # 左上x
    角点数组[:, 1] = 中心坐标数组[:, 1] - 中心坐标数组[:, 3] / 2  # 左上y
    角点数组[:, 2] = 中心坐标数组[:, 0] + 中心坐标数组[:, 2] / 2  # 右下x
    角点数组[:, 3] = 中心坐标数组[:, 1] + 中心坐标数组[:, 3] / 2  # 右下y
    return 角点数组


def 非极大抑制(检测框列表, 得分列表, 阈值):
    """非极大值抑制算法实现"""
    x1 = 检测框列表[:, 0]  # 左上x坐标
    y1 = 检测框列表[:, 1]  # 左上y坐标
    x2 = 检测框列表[:, 2]  # 右下x坐标
    y2 = 检测框列表[:, 3]  # 右下y坐标
    各框面积 = (x2 - x1 + 1) * (y2 - y1 + 1)

    # 按得分降序排列的索引
    得分排序索引 = 得分列表.argsort()[::-1]
    保留索引 = []

    while 得分排序索引.size > 0:
        # 取当前最高分索引
        当前最高分索引 = 得分排序索引[0]
        保留索引.append(当前最高分索引)

        if 得分排序索引.size == 1:
            break

        # 计算交叠区域
        其他框索引 = 得分排序索引[1:]
        xx1 = np.maximum(x1[当前最高分索引], x1[其他框索引])
        yy1 = np.maximum(y1[当前最高分索引], y1[其他框索引])
        xx2 = np.minimum(x2[当前最高分索引], x2[其他框索引])
        yy2 = np.minimum(y2[当前最高分索引], y2[其他框索引])

        # 计算交叠面积和IOU
        交叠宽 = np.maximum(0.0, xx2 - xx1 + 1)
        交叠高 = np.maximum(0.0, yy2 - yy1 + 1)
        交叠面积 = 交叠宽 * 交叠高
        IOU = 交叠面积 / (各框面积[当前最高分索引] + 各框面积[其他框索引] - 交叠面积)

        # 保留IOU低于阈值的框
        保留掩码 = np.where(IOU <= 阈值)[0]
        得分排序索引 = 得分排序索引[保留掩码 + 1]  # +1 因为其他框索引从1开始

    return np.array(保留索引)


def 非极大抑制处理(预测结果, 置信度阈值=0.25, IOU阈值=0.45, 指定类别=None, 跨类合并=False, 多标签=False):
    """执行非极大值抑制处理"""
    类别数量 = 预测结果.shape[2] - 5
    候选掩码 = 预测结果[..., 4] > 置信度阈值  # 初步筛选

    # 初始化参数
    最大检测数 = 300
    最大处理框数 = 30000
    超时限制 = 10.0  # 秒

    输出结果 = [np.zeros((0, 6))] * 预测结果.shape[0]
    开始时间 = time.time()

    for 图像索引, 单图预测 in enumerate(预测结果):
        单图预测 = 单图预测[候选掩码[图像索引]]  # 应用置信度筛选

        if not 单图预测.shape[0]:
            continue

        # 计算最终置信度 (物体置信度 * 类别置信度)
        类别置信度 = 单图预测[:, 5:] * 单图预测[:, 4:5]

        # 转换边界框格式
        边界框 = 中心转角点(单图预测[:, :4])

        if 多标签:
            # 多标签处理（保留多个类别）
            行索引, 列索引 = np.where(类别置信度 > 置信度阈值)
            单图预测 = np.concatenate(
                (边界框[行索引], 类别置信度[行索引, 列索引][:, None], 列索引[:, None]), axis=1)
        else:
            # 单标签处理（取最高分类别）
            最高置信度 = 类别置信度.max(axis=1, keepdims=True)
            最高类别 = 类别置信度.argmax(axis=1)
            单图预测 = np.concatenate((边界框, 最高置信度, 最高类别[:, None]), axis=1)
            单图预测 = 单图预测[最高置信度.reshape(-1) > 置信度阈值]

        # 筛选指定类别
        if 指定类别 is not None:
            保留掩码 = np.isin(单图预测[:, 5], 指定类别)
            单图预测 = 单图预测[保留掩码]

        # 边界框数量检查
        框数量 = 单图预测.shape[0]
        if not 框数量:
            continue
        elif 框数量 > 最大处理框数:
            单图预测 = 单图预测[单图预测[:, 4].argsort()[::-1][:最大处理框数]]

        # 执行NMS
        类别偏移 = 单图预测[:, 5:6] * (0 if 跨类合并 else 4096)  # 按类别偏移
        处理框 = 单图预测[:, :4] + 类别偏移  # 添加偏移防止跨类合并
        保留索引 = 非极大抑制(处理框, 单图预测[:, 4], IOU阈值)

        if 保留索引.shape[0] > 最大检测数:
            保留索引 = 保留索引[:最大检测数]

        输出结果[图像索引] = 单图预测[保留索引]

        if time.time() - 开始时间 > 超时限制:
            print(f"警告：NMS处理超时（{超时限制}秒）")
            break

    return 输出结果


class ONNX推理模型:
    """ONNX模型基础推理类"""

    def __init__(self, 模型路径):
        self.模型路径 = str(模型路径)
        self.执行后端 = "CPU"
        self.推理会话 = onnxruntime.InferenceSession(
            self.模型路径,
            sess_options=self._创建会话选项(),
            providers=["CPUExecutionProvider"],
        )
        self.输入名称 = self.获取输入名称()
        self.输出名称 = self.获取输出名称()

    @staticmethod
    def _创建会话选项():
        # ONNX Runtime 默认会按 CPU 核数创建线程池并启用内存 arena。
        # 长时间运行的模拟器通常只需要一张 800×600 截图的单次检测，
        # 默认配置会造成不必要的 CPU 抢占、线程栈和 native 内存常驻。
        # 与 OCR 保持同一套保守配置，降低整机卡顿和 bad allocation 风险。
        会话选项 = onnxruntime.SessionOptions()
        会话选项.enable_cpu_mem_arena = False
        会话选项.enable_mem_pattern = False
        会话选项.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
        # 完整图优化只改变算子的融合/布局，不改变检测结果，也不增加线程；
        # 单线程推理实测由约 430ms 降到约 280ms。
        会话选项.graph_optimization_level = onnxruntime.GraphOptimizationLevel.ORT_ENABLE_ALL
        会话选项.intra_op_num_threads = 1
        会话选项.inter_op_num_threads = 1
        return 会话选项

    def 获取输入名称(self):
        return [输入节点.name for 输入节点 in self.推理会话.get_inputs()]

    def 获取输出名称(self):
        return [输出节点.name for 输出节点 in self.推理会话.get_outputs()]

    def 构造输入字典(self, 输入数据):
        return {名称: 输入数据 for 名称 in self.输入名称}

    def 释放模型(self):
        """释放 ONNX native session，防止任务结束后模型继续占用提交额度。"""
        self.推理会话 = None
        self.输入名称 = []
        self.输出名称 = []

    def 预处理图像(self, 输入源, 目标尺寸, 灰度模式=False):
        """将输入图像转换为模型需要的张量格式"""
        if isinstance(输入源, np.ndarray):
            图像对象 = Image.fromarray(输入源)
        elif isinstance(输入源, bytes):
            图像对象 = Image.open(BytesIO(输入源))
        else:
            图像对象 = Image.open(输入源)

        图像对象 = 图像对象.convert('RGB')
        if 灰度模式:
            图像对象 = 图像对象.convert('L')

        # 调整尺寸并转换格式
        图像对象 = 图像对象.resize(目标尺寸, Image.Resampling.LANCZOS)
        图像数组 = np.array(图像对象)

        if 灰度模式:
            图像数组 = np.expand_dims(图像数组, 0)  # (1, H, W)
        else:
            图像数组 = 图像数组.transpose(2, 0, 1)  # (C, H, W)

        图像数组 = np.expand_dims(图像数组, 0).astype(np.float32) / 255.0
        return 图像数组

#此类已淘汰,推荐使用线程安全yolo检测器
class YOLO检测器(ONNX推理模型):
    """YOLO目标检测器"""

    def __init__(self, 模型路径="yolov5n.onnx", 类别列表=None):
        super().__init__(模型路径)
        # 模型参数配置
        if 类别列表 is None:
            类别列表 = [
                '人', '自行车', '汽车', '摩托车', '飞机', '公交车', '火车', '卡车', '船', '交通灯',
                '消防栓', '停车标志', '停车计时器', '长椅', '鸟', '猫', '狗', '马', '羊', '牛',
                '大象', '熊', '斑马', '长颈鹿', '背包', '雨伞', '手提包', '领带', '行李箱', '飞盘',
                '滑雪板', '雪橇', '运动球', '风筝', '棒球棒', '棒球手套', '滑板', '冲浪板',
                '网球拍', '瓶子', '红酒杯', '杯子', '叉子', '刀', '勺子', '碗', '香蕉', '苹果',
                '三明治', '橙子', '西兰花', '胡萝卜', '热狗', '披萨', '甜甜圈', '蛋糕', '椅子', '沙发',
                '盆栽', '床', '餐桌', '马桶', '电视', '笔记本', '鼠标', '遥控器', '键盘', '手机',
                '微波炉', '烤箱', '烤面包机', '水槽', '冰箱', '书', '时钟', '花瓶', '剪刀', '泰迪熊',
                '吹风机', '牙刷'
            ]
        self.模型尺寸 = 640  # 训练使用的输入尺寸
        self.类别列表 = 类别列表
        self.类别数量 = len(self.类别列表)  # 修正类别数量为80

    def 预处理图像(self, 输入源):
        """YOLO专用预处理（保持长宽比的填充缩放）"""

        def 保持比例缩放(图像对象, 目标尺寸):
            原宽, 原高 = 图像对象.size
            目标宽, 目标高 = 目标尺寸

            # 计算缩放比例
            缩放比例 = min(目标宽 / 原宽, 目标高 / 原高)
            新宽 = int(原宽 * 缩放比例)
            新高 = int(原高 * 缩放比例)

            # 缩放并放置在灰色背景中央
            缩放图 = 图像对象.resize((新宽, 新高), Image.Resampling.BICUBIC)
            新图像 = Image.new('RGB', 目标尺寸, (114, 114, 114))
            新图像.paste(缩放图, ((目标宽 - 新宽) // 2, (目标高 - 新高) // 2))
            return 新图像

        if isinstance(输入源, np.ndarray):
            图像对象 = Image.fromarray(输入源)
        elif isinstance(输入源, bytes):
            图像对象 = Image.open(BytesIO(输入源))
        else:
            图像对象 = Image.open(输入源)

        处理后的图像 = 保持比例缩放(图像对象, (self.模型尺寸, self.模型尺寸))
        图像数组 = np.array(处理后的图像)

        # 转换为CHW格式并归一化
        图像张量 = 图像数组.transpose(2, 0, 1).astype(np.float32) / 255.0
        return np.expand_dims(图像张量, axis=0)  # 添加batch维度

    def 检测(self, 输入源):
        """执行目标检测"""
        # 预处理图像
        输入张量 = self.预处理图像(输入源)

        # 运行推理
        输入字典 = self.构造输入字典(输入张量)
        原始输出 = self.推理会话.run(self.输出名称, 输入字典)[0]

        # 后处理
        检测结果 = 非极大抑制处理(原始输出)

        # 转换为易读格式
        if isinstance(输入源, (str, bytes)):
            原始图像 = Image.open(输入源 if isinstance(输入源, str) else BytesIO(输入源))
        else:
            原始图像 = 输入源

        最终结果 = 生成检测结果(
            图像列表=np.array(原始图像),
            检测结果列表=检测结果,
            模型尺寸=self.模型尺寸,
            类别列表=self.类别列表
        )
        return 最终结果


# 模型加载/CoreML 编译与一致性自检可能在任务线程的一次 检测() 调用里
# 耗时数十秒。检测器是进程级单例、多线程共享，因此保活回调按线程登记：
# 只续期当前正在推进加载步骤的那个任务线程的心跳。若某一步真正卡死，
# 回调不会再被调用，监控中心仍按续期窗口判定超时。
_线程保活 = threading.local()
模型加载保活秒 = 120.0


def 设置线程保活回调(回调) -> None:
    """为当前线程登记保活回调（签名：回调(说明: str, 超时秒: float)）；None 取消。"""
    _线程保活.回调 = 回调 if callable(回调) else None


def _模型加载保活(说明: str) -> None:
    回调 = getattr(_线程保活, "回调", None)
    if not callable(回调):
        return
    try:
        回调(f"YOLO 模型加载：{说明}", 模型加载保活秒)
    except Exception:
        记录当前异常()


class 线程安全YOLO检测器(ONNX推理模型):
    """YOLO目标检测器（线程安全的单例模式）"""

    # 检测器本身保持原 0.25 阈值、不做跨类去重：城墙/夜世界等其它调用方
    # 依赖原始输出。资源评分的 0.35 阈值与跨类去重只在搜敌评分内做。
    默认置信度阈值 = 0.25
    跨类去重IOU阈值 = 0.60
    _实例字典 = {}  # 存储不同模型路径对应的实例
    _类锁 = threading.Lock()  # 类级别的锁

    def __new__(cls, 模型路径=None, 类别列表=None):
        with cls._类锁:
            if 模型路径 not in cls._实例字典:
                # 先创建空实例，锁在__init__中初始化
                cls._实例字典[模型路径] = super().__new__(cls)
            return cls._实例字典[模型路径]

    def __init__(self, 模型路径=None, 类别列表=None):
        # 使用类锁保护实例锁的创建
        with type(self)._类锁:
            if not hasattr(self, '_实例锁'):
                self._实例锁 = threading.Lock()

        # 使用实例锁保护后续初始化
        with self._实例锁:
            if hasattr(self, '_已初始化'):
                return

            if 模型路径 is None:
                # 构建模型默认路径（自动跨平台兼容）
                模型路径 = (
                        Path(__file__).parent  # 当前文件所在目录
                        / "模型"  # 模型子目录
                        / "best.onnx"  # 模型文件名
                ).resolve()  # 转换为绝对路径

                # 验证模型文件是否存在
                if not 模型路径.exists():
                    raise FileNotFoundError(
                        f"未找到默认模型文件，请确认以下路径存在: {模型路径}\n"
                        f"或通过参数显式指定模型路径"
                    )

                # 转换为字符串（部分老库需要字符串路径）
                模型路径 = str(模型路径)

            super().__init__(模型路径)
            # 模型参数配置
            if 类别列表 is None:
                类别列表 =  ["金矿", "金库", "圣水采集器", "圣水瓶"]
            self.模型尺寸 = 640
            self.类别列表 = 类别列表
            self.类别数量 = len(类别列表)
            self._尝试启用CoreML()
            _性能.全局计数器.设置附加("YOLO", "后端", self.执行后端)
            self._已初始化 = True

    # ------------------------------------------------------------------ rc180 P1
    # CoreML 执行后端：只在 macOS arm64 上尝试；MLProgram + ALL 在 196 张实机截图上
    # 与 CPU 的框完全一致（NeuralNetwork/ANE、CPUAndGPU 有差异，不采用）。启动时用
    # 随包附带的真实截图做一致性自检，不一致或任何异常都保持 CPU。Windows 不变。
    自检坐标容差像素 = 2
    自检置信度容差 = 0.01
    _CoreML自检缓存: dict = {}  # (模型路径, 模型摘要) -> (是否通过, 说明)
    最近后端说明 = ""

    @staticmethod
    def _CoreML可用() -> bool:
        import platform
        import sys

        if sys.platform != "darwin" or platform.machine() != "arm64":
            return False
        if os.environ.get("COCAUTO_YOLO_EP", "").strip().lower() == "cpu":
            return False
        try:
            return "CoreMLExecutionProvider" in onnxruntime.get_available_providers()
        except Exception:
            记录当前异常()
            return False

    @staticmethod
    def _模型摘要(模型路径: str) -> str:
        import hashlib

        摘要 = hashlib.sha256()
        with open(模型路径, "rb") as 文件:
            for 块 in iter(lambda: 文件.read(1 << 20), b""):
                摘要.update(块)
        return 摘要.hexdigest()[:16]

    @staticmethod
    def _CoreML缓存目录(模型摘要: str) -> str | None:
        """编译缓存按模型摘要分目录：模型更新后不会误用旧编译结果。"""
        try:
            from 工具包.运行路径 import 获取macOS数据根目录

            目录 = 获取macOS数据根目录(创建=True) / "模型缓存" / f"yolo-coreml-{模型摘要}"
            目录.mkdir(parents=True, exist_ok=True)
            return str(目录)
        except Exception:
            记录当前异常()
            return None

    @staticmethod
    def 自检帧路径列表() -> list[Path]:
        目录 = Path(__file__).parent / "自检帧"
        return sorted(目录.glob("*.jpg")) + sorted(目录.glob("*.png"))

    def _创建CoreML会话(self, 缓存目录: str | None):
        选项 = {"ModelFormat": "MLProgram", "MLComputeUnits": "ALL"}
        if 缓存目录:
            选项["ModelCacheDirectory"] = 缓存目录
        会话选项 = self._创建会话选项()
        # CoreML 不支持的个别算子（Reshape 大维度）会回落 CPU 分区，这是预期行为；
        # 屏蔽 onnxruntime 的逐算子警告，避免每次启动刷屏。
        会话选项.log_severity_level = 3
        return onnxruntime.InferenceSession(
            self.模型路径,
            sess_options=会话选项,
            providers=[("CoreMLExecutionProvider", 选项), "CPUExecutionProvider"],
        )

    @classmethod
    def 比较检测结果(cls, 基准: list, 候选: list) -> tuple[bool, str]:
        """同类别、同数量、坐标差 ≤2px、置信度差 ≤0.01 视为一致。"""
        if len(基准) != len(候选):
            return False, f"框数不同 {len(基准)}≠{len(候选)}"

        def 键(项):
            return (str(项["类别名称"]), *[int(v) for v in 项["裁剪坐标"]])

        甲 = sorted(基准, key=键)
        乙 = sorted(候选, key=键)
        for 项甲, 项乙 in zip(甲, 乙):
            if 项甲["类别名称"] != 项乙["类别名称"]:
                return False, f"类别不同 {项甲['类别名称']}≠{项乙['类别名称']}"
            坐标差 = max(abs(int(a) - int(b)) for a, b in zip(项甲["裁剪坐标"], 项乙["裁剪坐标"]))
            if 坐标差 > cls.自检坐标容差像素:
                return False, f"坐标差 {坐标差}px"
            置信差 = abs(float(项甲["置信度"]) - float(项乙["置信度"]))
            if 置信差 > cls.自检置信度容差:
                return False, f"置信度差 {置信差:.3f}"
        return True, "一致"

    def _一致性自检(self, CPU会话, CoreML会话) -> tuple[bool, str]:
        帧列表 = self.自检帧路径列表()
        if not 帧列表:
            return False, "缺少自检帧"
        总框数 = 0
        for 路径 in 帧列表:
            图像 = cv2.imdecode(np.fromfile(str(路径), dtype=np.uint8), cv2.IMREAD_COLOR)
            if 图像 is None:
                return False, f"自检帧无法读取：{路径.name}"
            self.推理会话 = CPU会话
            基准 = self._检测_已加锁(图像)
            self.推理会话 = CoreML会话
            候选 = self._检测_已加锁(图像)
            一致, 原因 = self.比较检测结果(基准, 候选)
            if not 一致:
                return False, f"{路径.name}：{原因}"
            总框数 += len(基准)
        if 总框数 <= 0:
            return False, "自检帧没有检出任何框，无法证明一致"
        return True, f"{len(帧列表)} 张实机帧 {总框数} 个框与 CPU 一致"

    def _尝试启用CoreML(self) -> None:
        if not self._CoreML可用():
            self.执行后端 = "CPU"
            type(self).最近后端说明 = "YOLO 使用 CPU（非 macOS arm64 或已设置 COCAUTO_YOLO_EP=cpu）"
            return
        CPU会话 = self.推理会话
        try:
            摘要 = self._模型摘要(self.模型路径)
            缓存键 = (self.模型路径, 摘要)
            已知 = self._CoreML自检缓存.get(缓存键)
            if 已知 is not None and not 已知[0]:
                type(self).最近后端说明 = f"YOLO 使用 CPU（CoreML 自检未通过：{已知[1]}）"
                return
            _模型加载保活("创建 CoreML 会话")
            缓存目录 = self._CoreML缓存目录(摘要)
            try:
                CoreML会话 = self._创建CoreML会话(缓存目录)
                if 已知 is None:
                    _模型加载保活("CoreML 一致性自检")
                    通过, 说明 = self._一致性自检(CPU会话, CoreML会话)
            except Exception as 首次异常:
                if not 缓存目录:
                    raise
                # 编译中途被打断（退出/断电）会留下损坏的编译缓存，此后每次
                # 运行都报 “output_features has no value …” 并永久回退 CPU。
                # 清掉本模型的编译缓存并重新编译一次；仍失败才回退 CPU。
                import shutil

                logging.getLogger(__name__).warning(
                    f"CoreML 首次初始化失败，清理编译缓存后重试：{首次异常}"
                )
                self.推理会话 = CPU会话
                shutil.rmtree(缓存目录, ignore_errors=True)
                _模型加载保活("重建 CoreML 编译缓存")
                CoreML会话 = self._创建CoreML会话(self._CoreML缓存目录(摘要))
                if 已知 is None:
                    _模型加载保活("CoreML 一致性自检")
                    通过, 说明 = self._一致性自检(CPU会话, CoreML会话)
            if 已知 is None:
                _模型加载保活("CoreML 一致性自检完成")
                self._CoreML自检缓存[缓存键] = (通过, 说明)
            else:
                通过, 说明 = 已知
            if not 通过:
                self.推理会话 = CPU会话
                self.执行后端 = "CPU"
                type(self).最近后端说明 = f"YOLO 使用 CPU（CoreML 自检未通过：{说明}）"
                logging.getLogger(__name__).warning(type(self).最近后端说明)
                return
            self.推理会话 = CoreML会话
            self.执行后端 = "CoreML"
            type(self).最近后端说明 = f"YOLO 使用 CoreML（MLProgram/ALL；自检：{说明}）"
        except Exception as 异常:
            self.推理会话 = CPU会话
            self.执行后端 = "CPU"
            type(self).最近后端说明 = f"YOLO 使用 CPU（CoreML 初始化失败：{异常}）"
            logging.getLogger(__name__).warning(type(self).最近后端说明)

    def _回退CPU(self, 原因: str, 记入自检缓存: bool = True) -> None:
        """运行期 CoreML 异常：重建 CPU 会话并在本进程内不再尝试 CoreML。"""
        self.推理会话 = onnxruntime.InferenceSession(
            self.模型路径,
            sess_options=self._创建会话选项(),
            providers=["CPUExecutionProvider"],
        )
        self.执行后端 = "CPU"
        self.输入名称 = self.获取输入名称()
        self.输出名称 = self.获取输出名称()
        if 记入自检缓存:
            try:
                self._CoreML自检缓存[(self.模型路径, self._模型摘要(self.模型路径))] = (False, 原因)
            except Exception:
                记录当前异常()
        type(self).最近后端说明 = f"YOLO 已回退 CPU（{原因}）"
        _性能.全局计数器.设置附加("YOLO", "后端", "CPU")
        logging.getLogger(__name__).warning(type(self).最近后端说明)

    @staticmethod
    def _计算框IOU(框A, 框B) -> float:
        try:
            ax1, ay1, ax2, ay2 = [float(v) for v in 框A]
            bx1, by1, bx2, by2 = [float(v) for v in 框B]
        except (TypeError, ValueError):
            return 0.0
        ax1, ax2 = min(ax1, ax2), max(ax1, ax2)
        ay1, ay2 = min(ay1, ay2), max(ay1, ay2)
        bx1, bx2 = min(bx1, bx2), max(bx1, bx2)
        by1, by2 = min(by1, by2), max(by1, by2)
        inter_w = max(0.0, min(ax2, bx2) - max(ax1, bx1))
        inter_h = max(0.0, min(ay2, by2) - max(ay1, by1))
        inter = inter_w * inter_h
        if inter <= 0.0:
            return 0.0
        area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
        area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
        union = area_a + area_b - inter
        return inter / union if union > 0.0 else 0.0

    @classmethod
    def 跨类别重叠框去重(
        cls,
        检测结果列表: list,
        iou阈值: float | None = None,
        最低置信度: float | None = None,
    ) -> list:
        """按置信度降序做跨类别框去重，防止同一建筑同时被识别成金库和金矿。"""
        if iou阈值 is None:
            iou阈值 = cls.跨类去重IOU阈值
        if 最低置信度 is None:
            最低置信度 = cls.默认置信度阈值
        有效项 = []
        for 项 in 检测结果列表 or []:
            if not isinstance(项, dict):
                continue
            框 = 项.get("裁剪坐标")
            if not isinstance(框, (list, tuple)) or len(框) != 4:
                continue
            try:
                置信度 = float(项.get("置信度", 0.0))
            except (TypeError, ValueError):
                置信度 = 0.0
            if 置信度 < float(最低置信度):
                continue
            有效项.append((置信度, 项))
        有效项.sort(key=lambda x: x[0], reverse=True)
        保留 = []
        for _, 当前项 in 有效项:
            当前框 = 当前项["裁剪坐标"]
            if any(
                cls._计算框IOU(当前框, 已留["裁剪坐标"]) > float(iou阈值)
                for 已留 in 保留
            ):
                continue
            保留.append(当前项)
        return 保留

    def 预处理图像(self, 输入源):
        """YOLO专用预处理（保持长宽比的填充缩放）"""

        def 保持比例缩放(图像对象, 目标尺寸):
            原宽, 原高 = 图像对象.size
            目标宽, 目标高 = 目标尺寸

            # 计算缩放比例
            缩放比例 = min(目标宽 / 原宽, 目标高 / 原高)
            新宽 = int(原宽 * 缩放比例)
            新高 = int(原高 * 缩放比例)

            # 缩放并放置在灰色背景中央
            缩放图 = 图像对象.resize((新宽, 新高), Image.Resampling.BICUBIC)
            新图像 = Image.new('RGB', 目标尺寸, (114, 114, 114))
            新图像.paste(缩放图, ((目标宽 - 新宽) // 2, (目标高 - 新高) // 2))
            return 新图像

        if isinstance(输入源, np.ndarray):
            # 如果是 OpenCV 图像（BGR），先转换为 RGB
            if 输入源.shape[-1] == 3:  # 彩色图像
                输入源 = cv2.cvtColor(输入源, cv2.COLOR_BGR2RGB)
            图像对象 = Image.fromarray(输入源)

        elif isinstance(输入源, bytes):
            图像对象 = Image.open(BytesIO(输入源))
        else:
            图像对象 = Image.open(输入源)

        处理后的图像 = 保持比例缩放(图像对象, (self.模型尺寸, self.模型尺寸))
        图像数组 = np.array(处理后的图像)

        # 转换为CHW格式并归一化
        图像张量 = 图像数组.transpose(2, 0, 1).astype(np.float32) / 255.0
        return np.expand_dims(图像张量, axis=0)  # 添加batch维度

    def 检测(self, 输入源):
        with self._实例锁:
            开始 = time.perf_counter()
            try:
                return self._检测_已加锁(输入源)
            finally:
                _性能.记录("YOLO", (time.perf_counter() - 开始) * 1000.0)

    def _确保推理会话_已加锁(self) -> None:
        """单例会话被并发释放后重建，并同步输入/输出名称。

        rc186 robot-error.log（23:51）：旧任务线程停止超时后仍在收尾，
        其 ``释放识别模型`` 把进程级单例的会话置空；新线程拿着同一实例
        检测时 ``None.run`` 抛 AttributeError。旧逻辑把它当成“CoreML 推理
        异常”，回退 CPU 且把 (False, 原因) 写进进程级自检缓存，此后本进程
        每次构造都显示“CoreML 自检未通过：'NoneType' object has no attribute
        'run'”并永久停在 CPU。这里先重建 CPU 会话，再按原流程（含一致性
        自检缓存）尝试恢复 CoreML；CoreML 不可用时保持 CPU。
        """
        if self.推理会话 is None:
            _模型加载保活("重建 CPU 会话")
            self.推理会话 = onnxruntime.InferenceSession(
                self.模型路径,
                sess_options=self._创建会话选项(),
                providers=["CPUExecutionProvider"],
            )
            self.执行后端 = "CPU"
            self.输入名称 = self.获取输入名称()
            self.输出名称 = self.获取输出名称()
            try:
                self._尝试启用CoreML()
            except Exception:
                记录当前异常()
            _模型加载保活("会话重建完成")
            _性能.全局计数器.设置附加("YOLO", "后端", self.执行后端)
        if not self.输入名称:
            self.输入名称 = self.获取输入名称()
        if not self.输出名称:
            self.输出名称 = self.获取输出名称()

    def _检测_已加锁(self, 输入源):
        if True:
            self._确保推理会话_已加锁()
            # 预处理图像
            输入张量 = self.预处理图像(输入源)

            # 运行推理
            输入字典 = self.构造输入字典(输入张量)
            会话 = self.推理会话
            try:
                原始输出 = 会话.run(self.输出名称, 输入字典)[0]
            except Exception as 异常:
                记录当前异常()
                if getattr(self, "执行后端", "CPU") != "CoreML":
                    raise
                # 会话已被释放（None）不是 CoreML 自身故障，不能污染进程级
                # 自检缓存；只重建会话后重算。
                会话已释放 = 会话 is None
                # CoreML 运行期异常（系统升级、GPU 被占用等）：立即回退 CPU，
                # 本次用 CPU 重算；之后本进程不再尝试 CoreML。
                self._回退CPU(
                    f"CoreML 推理异常：{异常}",
                    记入自检缓存=not 会话已释放,
                )
                self._确保推理会话_已加锁()
                输入字典 = self.构造输入字典(输入张量)
                原始输出 = self.推理会话.run(self.输出名称, 输入字典)[0]

            # 后处理
            检测结果 = 非极大抑制处理(原始输出, 置信度阈值=self.默认置信度阈值)

            # 转换为易读格式
            if isinstance(输入源, (str, bytes)):
                原始图像 = Image.open(输入源 if isinstance(输入源, str) else BytesIO(输入源))
            else:
                原始图像 = 输入源

            最终结果 = 生成检测结果(
                图像列表=np.array(原始图像),
                检测结果列表=检测结果,
                模型尺寸=self.模型尺寸,
                类别列表=self.类别列表
            )
            return 最终结果

    def 释放模型(self):
        """释放单例的 native session；下次构造时允许按需重新初始化。"""
        with self._实例锁:
            super().释放模型()
            if hasattr(self, "_已初始化"):
                del self._已初始化


# 使用方法示例
if __name__ == "__main__":
    # 初始化检测器
    检测器 = 线程安全YOLO检测器(模型路径="模型/best.onnx")

    # 输入支持多种格式：文件路径、字节流、numpy数组、PIL图像
    # 示例1：文件路径
    结果1 = 检测器.检测(r"D:\yolo\coc\images\50965031.bmp")

    # 示例2：字节流
    with open(r"D:\yolo\coc\images\50965031.bmp", "rb") as f:
        图片字节 = f.read()
    结果2 = 检测器.检测(图片字节)

    # 示例3：numpy数组
    numpy图像 = np.array(Image.open(r"D:\yolo\coc\images\50965031.bmp"))
    结果3 = 检测器.检测(numpy图像)

    # 打印结果
    print("检测结果：")
    for 目标 in 结果1:
        print(f"类别：{目标['类别名称']}, 坐标：{目标['裁剪坐标']}, 置信度：{目标['置信度']:.4f}")
