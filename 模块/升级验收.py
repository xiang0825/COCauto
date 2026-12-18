"""主世界提交与验收分离。只保留本会话的基线，不能用关窗推断升级成功。"""

from __future__ import annotations

import re
import time
from collections import Counter

from 模块.名称识别 import 标准名, 同名
from 模块.账号档案 import 档案, 研究类别


def 装备已升级(名称, 原级, 文字):
    已见 = False
    for 文, (_, y) in 文字:
        文 = "".join(文.split()).replace("級", "级")
        匹配 = re.fullmatch(r"(.+?)已升至(\d+)级[!！]?", 文)
        if 匹配 and 同名(名称, 匹配[1]) and int(匹配[2]) == 原级 + 1:
            已见 = True
        匹配 = re.fullmatch(r"(\d+)级(.+)", 文)
        if y <= 100 and 匹配:
            if not 同名(名称, 匹配[2]) or int(匹配[1]) != 原级 + 1:
                return False
            已见 = True
    return 已见


def _表(上下文):
    表 = getattr(上下文, "_待验收升级", None)
    if not isinstance(表, dict):
        表 = 上下文._待验收升级 = {}
    return 表


def _基线(档, 类, 名):
    类别 = {"建筑": {"建筑", "陷阱", "英雄"}, "研究": 研究类别}.get(类, {类})
    项们 = [项 for k in 类别 for 项 in 档.某类(k) if 同名(项.名称, 名)]
    等级 = Counter()
    for 项 in 项们:
        等级[项.等级] += 项.数量
    return 等级, {项.完成时间 for 项 in 项们 if 项.完成时间}


def 登记(上下文, 类, 名, 现在=None, *, 旧档=None):
    档 = 旧档 or getattr(上下文, "_本次名称档案", None)
    时刻 = time.time() if 现在 is None else 现在
    键 = (类, 标准名(名))
    if isinstance(档, 档案) and 档.时间 <= 时刻:
        记录 = (档.标签, *_基线(档, *键))
    else:
        记录 = (None, {}, set())
    _表(上下文)[键] = (时刻, 记录, False)


def 待核(上下文, 类, 名):
    return (类, 标准名(名)) in _表(上下文)


def 暂缓(上下文, 类, 名):
    项 = _表(上下文).get((类, 标准名(名)))
    return bool(项 and 0 <= time.time() - 项[0] < 600)


def 复核(上下文, 新档):
    表 = _表(上下文)
    结果 = []
    for 键, (时刻, (账号, 旧级, 旧时间), 已在升) in list(表.items()):
        类, 名 = 键
        if 新档.时间 <= 时刻:
            continue
        if 账号 != 新档.标签:
            del 表[键]
            continue
        新级, 新时间 = _基线(新档, 类, 名)
        if (
            旧级
            and sum(新级.values()) == sum(旧级.values())
            and sum(k * v for k, v in 新级.items())
            > sum(k * v for k, v in 旧级.items())
        ):
            结果.append((名, "已完成"))
            del 表[键]
        elif not 已在升 and any(t > 新档.时间 for t in 新时间 - 旧时间):
            结果.append((名, "进行中"))
            表[键] = (时刻, (账号, 旧级, 旧时间), True)
        elif 新档.时间 - 时刻 > 30 * 86400:
            del 表[键]
    return 结果
