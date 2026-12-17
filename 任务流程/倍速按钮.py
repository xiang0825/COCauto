"""游戏自带的“最后阶段倍速”按钮（1x/2x/4x），主世界和夜世界共用。"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import time

from 模块.学习 import 战斗时间线


class 倍速按钮Mixin:
    # ── 官方最后阶段倍速按钮（rc188 实机）──────────────────────────────
    # 兵力用完/最后约 1 分钟时右侧出现绿色圆角按钮，白字 "1x"；点按切换倍速。
    # 只在高置信战斗帧、按钮绿色结构成立且 OCR 读到 1x/2x 时点击，读到 4x 即
    # 停止并保持本场 4 倍速；每场最多点击 4 次，绝不点其它区域。
    倍速世界名 = "夜世界"
    倍速按钮区域 = (740, 305, 795, 375)
    倍速按钮点击点 = (767, 340)
    倍速按钮绿色最低占比 = 0.45
    倍速每场最多点击 = 4
    倍速点击最小间隔秒 = 1.2

    @classmethod
    def 倍速按钮可见(cls, 图像) -> bool:
        try:
            import cv2
            import numpy as np

            if 图像 is None or getattr(图像, "ndim", 0) != 3:
                return False
            if 图像.shape[:2] != (600, 800):
                图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
            x0, y0, x1, y1 = cls.倍速按钮区域
            hsv = cv2.cvtColor(图像[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
            绿 = (
                (hsv[:, :, 0] >= 30) & (hsv[:, :, 0] <= 60)
                & (hsv[:, :, 1] >= 110) & (hsv[:, :, 2] >= 140)
            )
            return float(np.mean(绿)) >= cls.倍速按钮绿色最低占比
        except Exception:
            记录当前异常()
            return False

    @staticmethod
    def 解析倍速文字(文字: str) -> int | None:
        import re

        文字 = str(文字 or "").replace(" ", "").replace("×", "x").replace("X", "x")
        匹配 = re.fullmatch(r"([124])x", 文字)
        return int(匹配.group(1)) if 匹配 else None

    def _读取倍速档位(self) -> int | None:
        识别 = getattr(self, "执行OCR识别", None)
        if not callable(识别):
            return None
        try:
            结果 = 识别(self.倍速按钮区域) or []
        except Exception:
            记录当前异常()
            return None
        for 项 in 结果:
            try:
                文字 = 项[1][0] if isinstance(项[1], (list, tuple)) else 项[1]
            except (TypeError, IndexError, KeyError):
                continue
            档位 = self.解析倍速文字(文字)
            if 档位 is not None:
                return 档位
        return None

    def _点倍速按钮(self, x: int, y: int) -> bool:
        return self.上下文.点击(x, y, 是否精确点击=True) is not False

    def _尝试切换四倍速(self, 战斗帧=None) -> bool:
        """官方倍速按钮出现时切到 4 倍速并保持；返回本次是否点击。

        ``战斗帧``：调用方已独立确认仍在战斗的画面；不传则用护栏最近一次识别。
        """
        if getattr(self, "_已切到四倍速", False):
            return False
        已点 = int(getattr(self, "_倍速点击次数", 0) or 0)
        if 已点 >= int(self.倍速每场最多点击):
            return False
        现在 = time.monotonic()
        if 现在 - float(getattr(self, "_上次倍速点击时间", 0.0) or 0.0) < float(self.倍速点击最小间隔秒):
            return False
        帧 = 战斗帧
        if 帧 is None:
            结果 = getattr(self.上下文, "_最近点击页面结果", None)
            try:
                可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
            except (TypeError, ValueError):
                可信度 = 0.0
            if str(getattr(结果, "页面", "") or "") != "战斗中" or 可信度 < 0.85:
                return False
            帧 = getattr(self.上下文, "_点击识别截图", None)
        if not self.倍速按钮可见(帧):
            return False
        档位 = self._读取倍速档位()
        if 档位 is None:
            return False
        if 档位 == 4:
            self._已切到四倍速 = True
            self.上下文.置脚本状态(f"{self.倍速世界名}已处于 4 倍速，本场保持不再点击倍速按钮")
            return False
        x, y = self.倍速按钮点击点
        if not self._点倍速按钮(x, y):
            self._倍速点击次数 = int(self.倍速每场最多点击)
            self.上下文.置脚本状态(f"{self.倍速世界名}倍速按钮点击被安全输入层拒绝，本场不再尝试")
            return False
        self._倍速点击次数 = 已点 + 1
        self._上次倍速点击时间 = time.monotonic()
        战斗时间线.记(self.上下文, "记事件", "倍速")
        self.上下文.置脚本状态(
            f"{self.倍速世界名}官方倍速按钮当前 {档位}x，点击切换（{self._倍速点击次数}/{int(self.倍速每场最多点击)}），目标 4x"
        )
        return True
