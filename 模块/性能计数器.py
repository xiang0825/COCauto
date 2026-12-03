"""轻量性能计数器（rc180 P0）：各阶段耗时的滚动窗口统计。

设计目标：
- 记录一次只做一次加锁 + deque.append，开销在微秒级，不影响任何业务结果；
- 每个阶段只保留最近 ``窗口条数`` 个样本（滚动窗口），内存恒定；
- 另外累计“总次数 / 总毫秒 / 命中次数”，用于计算缓存命中率；
- ``格式化摘要()`` 生成一行日志/看板文本；``到期需要输出()`` 控制每 N 分钟写一次日志。

阶段名约定（看板与日志按此顺序显示）：
    截图        ADB 拉取一张新帧（不含缓存命中）
    页面识别    页面识别器单帧识别（缓存命中记为“命中”）
    YOLO        YOLO 推理（含前后处理）
    OCR         OCR 引擎一次调用
    下兵        一场战斗的下兵耗时
    界面刷新    GUI 每秒刷新一次的耗时
    ADB命令     一次 ADB 命令（socket 或子进程）
    参考帧缩放  1920×1080 → 800×600 缩放（缓存命中记为“命中”）
"""
from __future__ import annotations

import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Iterator

阶段顺序 = (
    "截图", "页面识别", "YOLO", "OCR", "下兵", "界面刷新", "ADB命令", "参考帧缩放",
)


class _阶段统计:
    __slots__ = ("样本", "总次数", "总毫秒", "命中次数", "附加")

    def __init__(self, 窗口条数: int):
        self.样本: deque = deque(maxlen=窗口条数)
        self.总次数 = 0
        self.总毫秒 = 0.0
        self.命中次数 = 0
        self.附加: dict[str, str] = {}


class 性能计数器:
    """线程安全的滚动窗口计数器。"""

    def __init__(self, 窗口条数: int = 256):
        self._窗口条数 = max(8, int(窗口条数))
        self._锁 = threading.Lock()
        self._阶段: dict[str, _阶段统计] = {}
        self._上次输出时间 = time.monotonic()
        self.启用 = True

    def _取阶段(self, 阶段: str) -> _阶段统计:
        统计 = self._阶段.get(阶段)
        if 统计 is None:
            统计 = _阶段统计(self._窗口条数)
            self._阶段[阶段] = 统计
        return 统计

    def 记录(self, 阶段: str, 毫秒: float) -> None:
        if not self.启用:
            return
        try:
            毫秒 = max(0.0, float(毫秒))
        except (TypeError, ValueError):
            return
        with self._锁:
            统计 = self._取阶段(str(阶段))
            统计.样本.append(毫秒)
            统计.总次数 += 1
            统计.总毫秒 += 毫秒

    def 记录命中(self, 阶段: str) -> None:
        """缓存命中：不计入耗时样本，只累计命中次数。"""
        if not self.启用:
            return
        with self._锁:
            self._取阶段(str(阶段)).命中次数 += 1

    def 设置附加(self, 阶段: str, 键: str, 值: object) -> None:
        """附加信息（例如 YOLO 实际使用的执行后端）。"""
        with self._锁:
            self._取阶段(str(阶段)).附加[str(键)] = str(值)

    @contextmanager
    def 计时(self, 阶段: str) -> Iterator[None]:
        开始 = time.perf_counter()
        try:
            yield
        finally:
            self.记录(阶段, (time.perf_counter() - 开始) * 1000.0)

    @staticmethod
    def _分位(有序: list[float], 比例: float) -> float:
        if not 有序:
            return 0.0
        位置 = min(len(有序) - 1, max(0, int(round(比例 * (len(有序) - 1)))))
        return 有序[位置]

    def 快照(self) -> dict[str, dict]:
        """返回 {阶段: {次数, 窗口, 平均ms, p50ms, p95ms, 最大ms, 命中, 命中率, 附加...}}。"""
        with self._锁:
            原始 = {
                名称: (list(统计.样本), 统计.总次数, 统计.总毫秒, 统计.命中次数, dict(统计.附加))
                for 名称, 统计 in self._阶段.items()
            }
        结果: dict[str, dict] = {}
        for 名称, (样本, 总次数, 总毫秒, 命中, 附加) in 原始.items():
            有序 = sorted(样本)
            平均 = (sum(有序) / len(有序)) if 有序 else 0.0
            总请求 = 总次数 + 命中
            项 = {
                "次数": 总次数,
                "窗口": len(有序),
                "平均ms": round(平均, 1),
                "p50ms": round(self._分位(有序, 0.50), 1),
                "p95ms": round(self._分位(有序, 0.95), 1),
                "最大ms": round(有序[-1], 1) if 有序 else 0.0,
                "命中": 命中,
                "命中率": round(命中 * 100.0 / 总请求, 1) if 总请求 else 0.0,
            }
            项.update(附加)
            结果[名称] = 项
        return 结果

    def 格式化摘要(self, 快照: dict | None = None) -> str:
        快照 = self.快照() if 快照 is None else 快照
        if not 快照:
            return "暂无性能样本"
        名称列表 = [名 for 名 in 阶段顺序 if 名 in 快照]
        名称列表 += sorted(名 for 名 in 快照 if 名 not in 阶段顺序)
        片段 = []
        for 名称 in 名称列表:
            项 = 快照[名称]
            if not 项.get("次数") and not 项.get("命中"):
                continue
            文本 = f"{名称} {项['平均ms']:.0f}/{项['p95ms']:.0f}ms×{项['次数']}"
            if 项.get("命中"):
                文本 += f" 命中{项['命中率']:.0f}%"
            后端 = 项.get("后端")
            if 后端:
                文本 += f"({后端})"
            片段.append(文本)
        return "，".join(片段) if 片段 else "暂无性能样本"

    def 到期需要输出(self, 间隔秒: float) -> bool:
        现在 = time.monotonic()
        with self._锁:
            if 现在 - self._上次输出时间 < max(1.0, float(间隔秒)):
                return False
            self._上次输出时间 = 现在
            return True

    def 重置(self) -> None:
        with self._锁:
            self._阶段.clear()
            self._上次输出时间 = time.monotonic()


全局计数器 = 性能计数器()


def 记录(阶段: str, 毫秒: float) -> None:
    全局计数器.记录(阶段, 毫秒)


def 记录命中(阶段: str) -> None:
    全局计数器.记录命中(阶段)


def 计时(阶段: str):
    return 全局计数器.计时(阶段)


def 快照() -> dict[str, dict]:
    return 全局计数器.快照()


def 格式化摘要(快照数据: dict | None = None) -> str:
    return 全局计数器.格式化摘要(快照数据)
