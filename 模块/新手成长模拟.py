"""离线模拟建筑费用、工期、工人和仓库，不连接游戏或写入账号数据。

升级资料由调用者提供，缺失时明确报错。资源产出按调用者提供的固定速率
计算，升级建筑不会自动改变仓库容量或产量，调用方可以在完成后更新。
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from pathlib import Path

from 工具包.识别参数 import 资源候选目录


def 读取建筑资料() -> dict:
    """读取随程序提供的离线参考资料。"""
    for 目录 in 资源候选目录():
        文件 = Path(目录) / "资源" / "账号" / "建筑资料.json"
        if 文件.is_file():
            资料 = json.loads(文件.read_text(encoding="utf-8"))
            return 资料["建筑"]
    raise FileNotFoundError("没有找到离线建筑资料")


@dataclass
class 建筑:
    名称: str
    等级: int


@dataclass(frozen=True)
class 施工:
    建筑索引: int
    目标等级: int
    完成时间: float


class 新手成长模拟:
    def __init__(
        self,
        大本营: int,
        建筑列表: list[建筑],
        建筑资料: dict,
        工人数: int,
        资源: dict[str, float],
        容量: dict[str, float],
        每秒产出: dict[str, float],
    ):
        if not isinstance(工人数, int) or isinstance(工人数, bool) or 工人数 < 0:
            raise ValueError("工人数必须是非负整数")
        if not isinstance(大本营, int) or isinstance(大本营, bool) or 大本营 < 1:
            raise ValueError("大本营等级必须是正整数")
        self.建筑列表 = [replace(项) for 项 in 建筑列表]
        if any(
            not 项.名称 or not isinstance(项.等级, int) or isinstance(项.等级, bool) or 项.等级 < 0
            for 项 in self.建筑列表
        ):
            raise ValueError("建筑名称或等级无效")
        大本营列表 = [项 for 项 in self.建筑列表 if 项.名称 == "大本营"]
        if len(大本营列表) != 1 or 大本营列表[0].等级 != 大本营:
            raise ValueError("建筑列表必须包含一个等级一致的大本营")
        self.建筑资料 = 建筑资料
        self.工人数 = 工人数
        self.大本营 = 大本营
        self.资源 = self._非负数值表(资源)
        self.容量 = self._非负数值表(容量)
        self.每秒产出 = self._非负数值表(每秒产出)
        if any(数量 > self.容量.get(名, 0) for 名, 数量 in self.资源.items()):
            raise ValueError("初始资源不能超过仓库容量")
        self.时间 = 0.0
        self.进行中: list[施工] = []

    @staticmethod
    def _非负数值表(表: dict) -> dict[str, float]:
        结果 = {}
        for 名称, 值 in 表.items():
            if isinstance(值, bool) or not isinstance(值, (int, float)) or not math.isfinite(值) or 值 < 0:
                raise ValueError(f"{名称}必须是非负数")
            结果[名称] = 值
        return 结果

    @property
    def 空闲工人(self) -> int:
        return self.工人数 - len(self.进行中)

    @staticmethod
    def _查等级(表: dict, 级: int):
        return 表.get(级, 表.get(str(级)))

    def _等级资料(self, 名称: str, 等级: int) -> dict:
        建筑资料 = self.建筑资料.get(名称) or {}
        资料 = self._查等级(建筑资料.get("等级", {}), 等级)
        if not isinstance(资料, dict):
            raise ValueError(f"{名称} {等级} 级没有升级资料")
        费用, 秒数, 资源, 需要本 = (
            资料.get("费用"), 资料.get("秒数"), 资料.get("资源"), 资料.get("需要本"),
        )
        if (
            any(isinstance(值, bool) or not isinstance(值, (int, float)) or not math.isfinite(值) or 值 < 0
                for 值 in (费用, 秒数, 需要本))
            or not isinstance(资源, str)
            or (费用 > 0 and not 资源)
        ):
            raise ValueError(f"{名称} {等级} 级的费用或时间资料不完整")
        if 需要本 > self.大本营:
            raise ValueError(f"{名称} {等级} 级需要更高大本营")
        return 资料

    def _开始施工(self, 索引: int, 资料: dict, 目标等级: int) -> None:
        if self.空闲工人 <= 0:
            raise ValueError("没有空闲工人")
        资源, 费用 = 资料["资源"], 资料["费用"]
        if 费用 > self.资源.get(资源, 0):
            raise ValueError(f"{资源}资源不足")
        if 费用:
            self.资源[资源] -= 费用
        self.进行中.append(施工(索引, 目标等级, self.时间 + 资料["秒数"]))
        self._完成到期施工()

    def 开始升级(self, 索引: int, 目标等级: int | None = None) -> None:
        if self.空闲工人 <= 0:
            raise ValueError("没有空闲工人")
        if not isinstance(索引, int) or isinstance(索引, bool) or not 0 <= 索引 < len(self.建筑列表):
            raise ValueError("建筑不存在")
        if any(项.建筑索引 == 索引 for 项 in self.进行中):
            raise ValueError("建筑正在施工")
        建筑项 = self.建筑列表[索引]
        if 建筑项.等级 == 0:
            raise ValueError("建筑尚未建成")
        目标等级 = 建筑项.等级 + 1 if 目标等级 is None else 目标等级
        资料 = self._等级资料(建筑项.名称, 目标等级)
        if 目标等级 != 建筑项.等级 + 1:
            raise ValueError("建筑只能升一级")
        self._开始施工(索引, 资料, 目标等级)

    def 开始建造(self, 名称: str) -> int:
        if self.空闲工人 <= 0:
            raise ValueError("没有空闲工人")
        资料 = self.建筑资料.get(名称) or {}
        if not 资料:
            raise ValueError(f"{名称}没有建造资料")
        上限表 = 资料.get("数量上限", {})
        可用本 = [int(本) for 本 in 上限表 if int(本) <= self.大本营]
        上限 = self._查等级(上限表, max(可用本)) if 可用本 else 0
        已有数量 = sum(项.名称 == 名称 for 项 in self.建筑列表)
        if 已有数量 >= 上限:
            raise ValueError(f"{名称}已达到数量上限")
        if 名称 == "建筑工人小屋":
            建造费用 = 资料.get("建造宝石费用", {})
            第几个 = 已有数量 + 1
            费用 = 0 if 第几个 == 1 else self._查等级(建造费用, 第几个)
            if (
                isinstance(费用, bool)
                or not isinstance(费用, (int, float))
                or not math.isfinite(费用)
                or 费用 < 0
            ):
                raise ValueError("建筑工人小屋的建造费用无效")
            等级资料 = {"资源": "宝石", "费用": 费用, "秒数": 0, "需要本": 1}
        else:
            等级资料 = self._等级资料(名称, 1)
        if 等级资料["费用"] > self.资源.get(等级资料["资源"], 0):
            raise ValueError(f"{等级资料['资源']}资源不足")
        索引 = len(self.建筑列表)
        self.建筑列表.append(建筑(名称, 0))
        self._开始施工(索引, 等级资料, 1)
        return 索引

    def 按建议升级(self, 升级建议) -> None:
        if 升级建议.去处 != "工人":
            raise ValueError("当前模拟器只处理建筑工人建议")
        已占用 = {项.建筑索引 for 项 in self.进行中}
        for 索引, 项 in enumerate(self.建筑列表):
            if 索引 not in 已占用 and (项.名称, 项.等级) == (升级建议.名称, 升级建议.现等级):
                self.开始升级(索引)
                return
        raise ValueError("建议中的建筑不存在或正在施工")

    def _完成到期施工(self) -> None:
        剩余 = []
        for 项 in self.进行中:
            if 项.完成时间 <= self.时间:
                建筑项 = self.建筑列表[项.建筑索引]
                新建工人小屋 = 建筑项.名称 == "建筑工人小屋" and 建筑项.等级 == 0
                建筑项.等级 = 项.目标等级
                if 建筑项.名称 == "大本营":
                    self.大本营 = 项.目标等级
                if 新建工人小屋:
                    self.工人数 += 1
            else:
                剩余.append(项)
        self.进行中 = 剩余

    def 推进(self, 秒数: float) -> None:
        if isinstance(秒数, bool) or not isinstance(秒数, (int, float)) or not math.isfinite(秒数) or 秒数 < 0:
            raise ValueError("推进时间必须是非负数")
        for 名称, 速度 in self.每秒产出.items():
            if 名称 in self.容量:
                self.资源[名称] = min(self.容量[名称], self.资源.get(名称, 0) + 速度 * 秒数)
        self.时间 += 秒数
        self._完成到期施工()

    def 等待资源(self, 名称: str, 数量: float) -> None:
        if isinstance(数量, bool) or not isinstance(数量, (int, float)) or not math.isfinite(数量) or 数量 < 0:
            raise ValueError("目标资源必须是非负数")
        if 数量 > self.容量.get(名称, 0):
            raise ValueError(f"{名称}仓库容量不足")
        差额 = 数量 - self.资源.get(名称, 0)
        if 差额 <= 0:
            return
        速度 = self.每秒产出.get(名称, 0)
        if 速度 <= 0:
            raise ValueError(f"{名称}没有资源产出")
        self.推进(差额 / 速度)
