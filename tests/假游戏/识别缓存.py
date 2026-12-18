"""只供假游戏复用完全相同像素的无状态单帧识别结果。"""
from collections import OrderedDict
from contextlib import contextmanager
import copy
from unittest.mock import patch
from weakref import WeakKeyDictionary

import numpy as np

from 模块.检测.页面识别器 import 页面识别器


@contextmanager
def 缓存单帧识别(每个识别器上限=48):
    """仅缓存生产代码声明为纯函数的 `_识别单帧`；外层跨帧状态机每次都运行。"""
    原始 = 页面识别器._识别单帧
    各识别器 = WeakKeyDictionary()
    统计 = {"命中": 0, "计算": 0}

    def 识别(self, 图, 战斗中=False):
        if not isinstance(图, np.ndarray) or 图.size == 0:
            return 原始(self, 图, 战斗中=战斗中)
        键 = (图.shape, 图.dtype.str, bool(战斗中), np.ascontiguousarray(图).tobytes())
        缓存 = 各识别器.setdefault(self, OrderedDict())
        if 键 in 缓存:
            缓存.move_to_end(键)
            统计["命中"] += 1
            return 缓存[键]
        结果 = 原始(self, 图, 战斗中=战斗中)
        缓存[键] = 结果
        缓存.move_to_end(键)
        if len(缓存) > max(1, int(每个识别器上限)):
            缓存.popitem(last=False)
        统计["计算"] += 1
        return 结果

    with patch.object(页面识别器, "_识别单帧", 识别):
        yield 统计


@contextmanager
def 缓存目标检测(检测器, 上限=16):
    """只复用相同图像的真实 YOLO 推理，返回副本供任务代码修改。"""
    原始 = 检测器.检测
    缓存 = OrderedDict()
    统计 = {"命中": 0, "计算": 0}

    def 检测(图):
        if not isinstance(图, np.ndarray) or 图.size == 0:
            return 原始(图)
        键 = (图.shape, 图.dtype.str, np.ascontiguousarray(图).tobytes())
        if 键 in 缓存:
            缓存.move_to_end(键)
            统计["命中"] += 1
            return copy.deepcopy(缓存[键])
        结果 = 原始(图)
        缓存[键] = copy.deepcopy(结果)
        if len(缓存) > max(1, int(上限)):
            缓存.popitem(last=False)
        统计["计算"] += 1
        return 结果

    with patch.object(检测器, "检测", new=检测):
        yield 统计


@contextmanager
def 缓存基地识别():
    """仅限固定素材回放，缓存大本营和防空定位。动态战场、行动、输入检查仍逐场运行。"""
    from 模块.检测 import 大本营识别, 防空识别

    统计 = {"命中": 0, "计算": 0}

    def 包装(函数):
        缓存 = OrderedDict()

        def 识别(图像, 模板目录, 基地顶点=None):
            范围 = None if 基地顶点 is None else tuple(map(tuple, 基地顶点))
            键 = (图像.shape, 图像.dtype.str, 图像.tobytes(), str(模板目录), 范围)
            if 键 in 缓存:
                缓存.move_to_end(键)
                统计["命中"] += 1
                return copy.deepcopy(缓存[键])
            结果 = 函数(图像, 模板目录, 基地顶点)
            缓存[键] = copy.deepcopy(结果)
            if len(缓存) > 4:
                缓存.popitem(last=False)
            统计["计算"] += 1
            return 结果

        return 识别

    with patch.object(大本营识别, "查找大本营", 包装(大本营识别.查找大本营)), \
         patch.object(防空识别, "查找防空火箭", 包装(防空识别.查找防空火箭)):
        yield 统计
