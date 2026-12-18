"""研究图标仅用于提示重读位置，不提供点击授权。不保存截图或玩家信息。"""

import time
import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常
from 模块.名称识别 import 可研究

状态键 = "研究图标指纹"
有效期 = 30 * 86400
最多条目 = 192


def 图标(图, y):
    # 右侧抽屉，避开左下角的等级和上方箭头
    if isinstance(图, np.ndarray) and 图.shape == (540, 215, 3) and 65 <= y <= 510:
        return 图[y - 8 : y + 10, 10:32]


def 指纹(图):
    if (
        not isinstance(图, np.ndarray)
        or 图.ndim != 3
        or 图.shape[2] != 3
        or 图.size == 0
    ):
        return None
    灰 = cv2.cvtColor(图, cv2.COLOR_BGR2GRAY)
    if 灰.std() < 12:
        return None
    小图 = cv2.resize(灰, (12, 12), interpolation=cv2.INTER_AREA)
    return np.packbits(小图 > 小图.mean()).tobytes().hex()


class 外观库:
    def __init__(self, 存档=None, *, 校验=None, 最短间隔=0):
        self.校验 = 校验 or (lambda 名: 可研究(名, "主世界"))
        self.最短间隔 = 最短间隔
        self.样本 = {}
        if isinstance(存档, dict):
            for 键, 值 in list(存档.items())[-最多条目:]:
                if (
                    not isinstance(键, str)
                    or len(键) != 36
                    or not isinstance(值, (tuple, list))
                    or len(值) != 3
                ):
                    continue
                名, 次数, 时间 = 值
                if not isinstance(名, str) or (名 and not self.校验(名)):
                    continue
                if type(次数) is int and isinstance(时间, (int, float)):
                    try:
                        int(键, 16)
                    except ValueError:
                        continue
                    self.样本[键] = (名, 次数, 时间)

    def _近邻(self, 键, 现在):
        for k, (名, 次数, 时间) in list(self.样本.items()):
            if not 0 <= 现在 - 时间 < 有效期:
                del self.样本[k]
            elif (int(k, 16) ^ int(键, 16)).bit_count() <= 6:
                yield k, 名, 次数, 时间

    def 学习(self, 名, 图, 现在):
        键 = 指纹(图)
        if not 键 or not self.校验(名):
            return
        最近 = list(self._近邻(键, 现在))
        if any(旧 != 名 for _, 旧, _, _ in 最近):
            for k, *_ in 最近:
                self.样本[k] = ("", 0, 现在)
            return
        if 最近:
            键, _, 次数, 时间 = 最近[0]
            if 时间 == 现在 or 现在-时间 < self.最短间隔:
                return
            self.样本[键] = (名, min(次数 + 1, 2), 现在)
        else:
            if len(self.样本) >= 最多条目:
                del self.样本[min(self.样本, key=lambda k: self.样本[k][2])]
            self.样本[键] = (名, 1, 现在)

    def 提示(self, 图, 现在):
        键 = 指纹(图)
        if not 键:
            return None
        名们 = {名 if 次数 >= 2 else "" for _, 名, 次数, _ in self._近邻(键, 现在)}
        return (名们.pop() or None) if len(名们) == 1 else None


def 加载(上下文):
    库 = getattr(上下文, "_研究外观库", None)
    if not isinstance(库, 外观库):
        try:
            数据库 = getattr(上下文, "数据库", None)
            数据 = 数据库.获取最新完整状态().状态数据 if 数据库 else {}
            库 = 外观库((数据 or {}).get(状态键))
        except Exception:
            记录当前异常()
            库 = 外观库()
        上下文._研究外观库 = 库
    return 库


def 已确认(上下文, 名称, 图):
    if 图 is None:
        return
    try:
        库 = 加载(上下文)
        库.学习(名称, 图, time.time())
        数据库 = getattr(上下文, "数据库", None)
        if 数据库:
            数据库.更新状态(状态键, 库.样本)
    except Exception:
        记录当前异常()
