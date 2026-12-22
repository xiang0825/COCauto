"""战绩页、村庄页「看哪个号」：跟着正在跑的号，或者固定看另一个号。只读。

正在跑的号读实时数据；别的号读它离开时存下来的那一份。名字和 UID 只在本机窗口里显示。
"""
from __future__ import annotations

from pathlib import Path
import time
from types import SimpleNamespace

from 应用 import 总览数据
from 应用.多账号概览 import _快照状态


class 快照库:
    """另一个号离开时存下来的状态，接口跟真库一样，只能看不能改。"""

    def __init__(self, 状态: dict, 标签: str, 真库=None):
        self.快照状态, self.账号标签, self._真库 = 状态, 标签, 真库

    def 获取最新完整状态(self):
        return SimpleNamespace(状态数据=self.快照状态)

    def 获取设置(self):
        return self._真库.获取设置()


class 看哪个号:
    def __init__(self, 控制器):
        self._控制器 = 控制器
        self.选了 = ""                 # 空＝跟着正在跑的号

    def _槽们(self) -> list[dict]:
        from 模块 import 多账号隔离

        return 多账号隔离.列出全部账号槽()

    def 选项(self) -> list[tuple[str, str]]:
        """[(槽键, 显示文字)]；只有一个号就是空的，下拉框不显示。"""
        槽们 = self._槽们()
        if len(槽们) < 2:
            return []

        def 叫(槽):
            return " · ".join(段 for 段 in (f"{槽['大本营']} 本" if 槽["大本营"] else "", 槽["显示名"], 槽["标签"]) if 段)

        return [("" if 槽["当前"] else 槽["槽键"], 叫(槽) + ("（正在跑）" if 槽["当前"] else "")) for 槽 in 槽们]

    @property
    def 键(self) -> str:
        from 模块 import 多账号隔离

        现在 = 多账号隔离.当前激活槽键()
        if self.选了 == 现在 or (self.选了 and self.选了 not in {槽["槽键"] for 槽 in self._槽们()}):
            self.选了 = ""             # 换到正在看的这个号了，就接着跟着它
        return self.选了 or 现在

    @property
    def 是当前(self) -> bool:
        _ = self.键
        return not self.选了

    @property
    def 只算这个号(self) -> str | None:
        """战报按号拆；只有一个号的时候不用拆。"""
        return self.键 if len(self._槽们()) > 1 else None

    def 档案目录(self) -> Path | None:
        """None＝正在跑的号，用默认目录。"""
        from 模块 import 多账号隔离

        return None if self.是当前 else 多账号隔离.槽位数据目录(self.键, 创建=False) / "数据集" / "账号档案"

    def 档案(self):
        from 模块 import 账号档案

        return 账号档案.读取最新(self.档案目录())

    def 库(self):
        真库 = getattr(self._控制器, "数据库", None)
        if self.是当前:
            return 真库
        标签 = next((槽["标签"] for 槽 in self._槽们() if 槽["槽键"] == self.键), "")
        return 快照库(_快照状态(self.键), getattr(self.档案(), "标签", "") or 标签, 真库)

    def 战斗(self) -> list[dict]:
        return 总览数据.读取战斗(self.键)

    def 今日(self):
        from 数据库 import 今日统计

        return self._控制器.今日概况().今日 if self.是当前 else 今日统计.读取今日(self.库(), time.time())


__all__ = ["快照库", "看哪个号"]
