"""只读图文交叉复核。只保存已知名称、指纹和失败类别，不保存 OCR 原文或截图。"""

from collections import Counter
import time
from 模块.外观记忆 import 指纹

import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常
from 工具包.商店安全词 import 匹配商店付费危险词, 匹配真钱价格
from 模块.名称识别 import 名录, 标准名
from 模块.账号档案 import 研究类别
from 模块.外观记忆 import 外观库, 图标
from 模块.菜单重读 import 行中心, _读名称列

类别表 = {
    "研究": 研究类别,
    "建筑": {"建筑", "陷阱"},
    "英雄": {"英雄"},
    "装备": {"装备"},
    "战宠": {"战宠"},
}
状态键 = "识别修复摘要"


def _允许(类型, 名):
    return any(
        村 == "主世界" and 类 in 类别表[类型] for _, 村, 类 in 名录().get(名, ())
    )


class 修复器:
    def __init__(self, 存档=None):
        档 = 存档 if isinstance(存档, dict) else {}
        self.库 = {
            类: 外观库(档.get(类), 校验=lambda 名, k=类: _允许(k, 名), 最短间隔=60)
            for 类 in 类别表
        }
        self.次数 = Counter()
        self.上次写入 = 0
        self.失败项 = {}
        for 项 in (档.get("失败项") or [])[-64:]:
            if not isinstance(项, dict):
                continue
            类, 原因, 键 = (项.get(k) for k in ("类别", "原因", "指纹"))
            if (
                类 in 类别表
                and 原因 in ("低分", "冲突")
                and isinstance(键, str)
                and len(键) == 36
                and all(c in "0123456789abcdef" for c in 键)
                and isinstance(项.get("时间"), (int, float))
                and isinstance(项.get("次数"), int)
            ):
                self.失败项[类, 原因, 键] = {
                    k: 项[k] for k in ("类别", "原因", "指纹", "时间", "次数")
                }

    def 失败(self, 类型, 原因, 图, 现在):
        键 = 指纹(图)
        if not 键 or 类型 not in 类别表 or 原因 not in ("冲突", "低分"):
            return
        k = (类型, 原因, 键)
        旧 = self.失败项.pop(k, {})
        self.失败项[k] = dict(
            类别=类型, 原因=原因, 指纹=键, 时间=现在, 次数=旧.get("次数", 0) + 1
        )
        if len(self.失败项) > 64:
            del self.失败项[next(iter(self.失败项))]

    def 回放(self, 现在):
        return [
            dict(
                项,
                可提示=any(
                    名 and 次数 >= 2
                    for _, 名, 次数, _ in self.库[项["类别"]]._近邻(项["指纹"], 现在)
                ),
            )
            for 项 in self.失败项.values()
        ]

    def 观察(self, 类型, 名, 图, 现在):
        self.库[类型].学习(标准名(名), 图, 现在)

    def 提示(self, 类型, 图, 现在):
        return self.库[类型].提示(图, 现在)

    def 存档(self):
        return {
            **{类: dict(库.样本) for 类, 库 in self.库.items()},
            "失败项": list(self.失败项.values()),
            "会话统计": dict(self.次数),
        }


def 会话库(ctx):
    库 = getattr(ctx, "_识别修复", None)
    if isinstance(库, 修复器):
        return 库
    db = getattr(ctx, "数据库", None)
    数据 = db.获取最新完整状态().状态数据 if db else {}
    ctx._识别修复 = 修复器(数据.get(状态键) if isinstance(数据, dict) else None)
    return ctx._识别修复


def _同步(ctx, 库, 现在):
    db = getattr(ctx, "数据库", None)
    if db and 现在 - 库.上次写入 >= 60:
        db.更新状态(状态键, 库.存档())
        库.上次写入 = 现在


def 修复列表(ctx, 图, 行, 计划, 引擎, *, 相对=False, 类型="建筑"):
    """只处理已有名称框，不能虚构条目、修改坐标或把已知其他名称替换成目标。"""
    if (
        not isinstance(图, np.ndarray)
        or 图.shape != (540, 215, 3)
        or not callable(引擎)
        or not 计划
    ):
        return 行
    try:
        目标 = {标准名(x) for x in 计划 if _允许(类型, 标准名(x))}
        if not 目标:
            return 行
        库 = 会话库(ctx)
        现在 = time.time()
        结果 = list(行)
        候选 = []
        for i, 项 in enumerate(行):
            if not isinstance(项, (tuple, list)) or len(项) < 3:
                continue
            框, 文, 分 = 项[:3]
            if (
                not isinstance(文, str)
                or not 文
                or 匹配真钱价格(文, 严格=True)
                or 匹配商店付费危险词(文)
            ):
                continue
            x, y = 行中心(框)
            if not 35 <= x - (0 if 相对 else 585) <= 131 or not 65 <= y <= 510:
                continue
            名 = 标准名(文)
            头像 = 图标(图, y)
            if 名 in 名录():
                if _允许(类型, 名) and 0.95 <= float(分) <= 1:
                    库.观察(类型, 名, 头像, 现在)
                continue
            提示 = 库.提示(类型, 头像, 现在)
            if 提示 in 目标 or any(
                len(名) == len(t) and sum(a != b for a, b in zip(名, t)) == 1
                for t in 目标
            ):
                候选.append((提示 not in 目标, i, y, 提示))
        for _, i, y, 提示 in sorted(候选)[:2]:
            for 文, 分 in _读名称列(图[y - 10 : y + 10, 35:142], 引擎):
                if not 0.95 <= float(分) <= 1:
                    continue
                名 = 标准名(文)
                if 名 not in 目标 or (提示 and 提示 != 名) or 匹配商店付费危险词(文):
                    库.失败(类型, "冲突", 图标(图, y), 现在)
                    库.次数[类型 + "冲突"] += 1
                    break
                结果[i] = (行[i][0], 名, 分)
                库.次数[类型 + "重读命中"] += 1
                break
            else:
                库.失败(类型, "低分", 图标(图, y), 现在)
                库.次数[类型 + "低分"] += 1
        _同步(ctx, 库, 现在)
        return 结果
    except Exception:
        记录当前异常()
        return 行


def 修复战宠(ctx, 图, 行, 目标, 引擎):
    """卡片布局不固定，只重读已存在的名称框；图标位置按框中心相对定位。"""
    if (
        not isinstance(图, np.ndarray)
        or 图.shape != (221, 615, 3)
        or not callable(引擎)
    ):
        return 行
    try:
        库 = 会话库(ctx)
        名 = 标准名(目标)
        现在 = time.time()
        结果 = list(行)
        for i, 项 in enumerate(行):
            if len(项) < 3:
                continue
            框, 文, 分 = 项[:3]
            if 匹配商店付费危险词(文) or 匹配真钱价格(文, 严格=True):
                return 行
            x, y = 行中心(框)
            if not (35 <= x < 580 and 52 <= y < 210):
                continue
            头像 = 图[y - 50 : y - 14, x - 17 : x + 17]
            原名 = 标准名(文)
            if 原名 in 名录():
                if float(分) >= 0.95:
                    库.观察("战宠", 原名, 头像, 现在)
                continue
            if 库.提示("战宠", 头像, 现在) != 名:
                continue
            for 新, 分 in _读名称列(图[y - 11 : y + 11, x - 35 : x + 35], 引擎):
                if 标准名(新) == 名 and 0.95 <= 分 <= 1:
                    结果[i] = (框, 新, 分)
                    库.次数["战宠重读命中"] += 1
                    break
            break
        _同步(ctx, 库, 现在)
        return 结果
    except Exception:
        记录当前异常()
        return 行
