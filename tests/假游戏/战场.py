"""受限的合成战场：只模拟兵栏数量、结束时间和已有结算截图。"""
from __future__ import annotations

import cv2
from pathlib import Path

from .场景 import 标准场景
from .设备 import 假设备, 画面


class 动态战场(假设备):
    """落点只消耗选中兵种，战果由三张已标注的结算素材预设。

    这不模拟伤害、地形或联网，不能用来评价进攻策略和实机胜率。
    """
    初始兵栏 = (
        ((58, 493, 114, 594), 11), ((119, 493, 175, 594), 1),
        ((179, 493, 235, 594), 2), ((251, 493, 307, 594), 1),
        ((314, 493, 370, 594), 1), ((378, 493, 434, 594), 14),
        ((504, 493, 560, 594), 1),
    )
    战斗时长秒 = 180.0
    结算样本 = {
        "一星56": ("settle_20261125_061956.jpg", 1, 56),
        "三星100": ("settle_20261125_071950.jpg", 3, 100),
        "一星72": ("settle_20261125_081054.jpg", 1, 72),
    }

    def __init__(self, *, 时钟=None, 起点="搜索"):
        super().__init__(标准场景(), 起点, 时钟=时钟)
        self.已完成 = 0
        self.当前结算 = "三星100"
        self.奖励已选择 = 0
        self._奖励触发次数 = None
        self._准备兵栏()

    def 设定结算样本(self, 名称):
        if 名称 not in self.结算样本 or self.当前画面 in {"战斗", "结算"}:
            raise ValueError("结算样本不存在或战斗已经开始")
        图片, 星数, 摧毁率 = self.结算样本[名称]
        测试目录 = Path(__file__).resolve().parents[1]
        self.场景["结算"] = 画面(测试目录 / "回放样本" / 图片, self.场景["结算"].按钮们)
        self._画面缓存.pop("结算", None)
        self.当前结算 = 名称
        return 星数, 摧毁率

    def _准备兵栏(self):
        self.兵栏 = [{"区域": 区域, "数量": 数量} for 区域, 数量 in self.初始兵栏]
        self.选中 = None
        self.已部署 = 0

    def 安排战斗奖励(self, *, 第几次部署):
        if int(第几次部署) < 1 or self.当前画面 not in {"主页", "搜索"}:
            raise ValueError("只能在开战前安排正数次部署后出现奖励")
        self._奖励触发次数 = int(第几次部署)

    def _处理时间(self):
        if (self.当前画面 == "战斗"
                and self.时钟.现在() - self.画面开始时间 >= self.战斗时长秒):
            self._切换("结算")
        super()._处理时间()

    def _素材(self, 页):
        if 页 not in {"搜索", "战斗"}:
            return super()._素材(页)
        图 = super()._素材("搜索").copy()
        if 页 == "战斗":
            # 搜索页的付费换对手按钮在开战后消失，不保留可点击的价格区域。
            cv2.rectangle(图, (650, 380), (799, 480), (35, 35, 35), -1)
        for 项 in self.兵栏:
            x1, y1, x2, y2 = 项["区域"]
            文 = "x" + str(项["数量"])
            cv2.rectangle(图, (x1, y1), (x2 - 1, y1 + 22), (38, 38, 38), -1)
            cv2.putText(图, 文, (x1 + 3, y1 + 18), cv2.FONT_HERSHEY_SIMPLEX,
                        .58, (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(图, 文, (x1 + 3, y1 + 18), cv2.FONT_HERSHEY_SIMPLEX,
                        .58, (255, 255, 255), 1, cv2.LINE_AA)
            if 项 is self.选中:
                cv2.rectangle(图, (x1, y1 + 23), (x2 - 1, y2 - 1), (255, 255, 255), 2)
        return 图

    def 触控(self, x, y):
        self._处理时间()
        if self.当前画面 not in {"搜索", "战斗"}:
            原页 = self.当前画面
            成功 = super().触控(x, y)
            if 原页 == "军队" and self.当前画面 == "搜索":
                self._准备兵栏()
            elif 原页 == "结算" and self.当前画面 == "主页":
                self.已完成 += 1
            elif 原页 == "战中奖励" and self.当前画面 == "战斗":
                self.奖励已选择 += 1
            return 成功
        x, y = int(x), int(y)
        for 项 in self.兵栏:
            x1, y1, x2, y2 = 项["区域"]
            if x1 <= x < x2 and y1 <= y < y2:
                self.选中 = 项 if 项["数量"] > 0 else None
                self._记录("选卡", 坐标=(x, y))
                return True
        安全区域 = (
            (126 <= x < 650 and 145 <= y < 490)
            or (320 <= x < 650 and 0 <= y < 145)
            or (650 <= x < 800 and 145 <= y < 380)
        )
        if not 安全区域:
            self._记录("拒绝触控", 坐标=(x, y))
            raise ValueError("假战场未声明或带价格的坐标已拒绝")
        if self.选中 and self.选中["数量"] > 0:
            self.选中["数量"] -= 1
            self.已部署 += 1
            if self.当前画面 == "搜索":
                self._切换("战斗")
            if self.选中["数量"] == 0:
                self.选中 = None
        self._记录("地图触控", 坐标=(x, y))
        if self._奖励触发次数 is not None and self.已部署 >= self._奖励触发次数:
            self._奖励触发次数 = None
            self.插屏记录.append({"页": "战中奖励", "时刻": self.时钟.现在()})
            self._切换("战中奖励")
        return True
