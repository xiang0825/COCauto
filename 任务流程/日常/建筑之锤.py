"""有空闲工人时自动用建筑之锤（只给新手号；2026-12-19 用户把用法交给 Claude 定）。

锤子让一座建筑当场升完，不花资源，但点的时候要有一个空闲工人（01:37 实机：0/5 时游戏要
16 宝石先空出一个，当时关掉没花）。先用在英雄殿堂（解锁新英雄），再用在方案里工期长的建筑。

实机走法：建造菜单点建筑 → 升级窗里蓝色「确认 建筑之锤」→「使用建筑之锤立即升级XX？」蓝色按钮「1」。
每一步都核对文字和按钮颜色；绿色按钮（花圣水或花宝石）一律不点。
"""
from __future__ import annotations

import re
import time

import cv2

from 工具包.异常记录 import 记录当前异常
from 任务流程.日常 import 日常公共
from 任务流程.日常.战斗糕点 import _截图, _读文字
from 任务流程.日常.魔法物品 import 全屏, 确认按钮区域, 确认按钮坐标, 确认窗关闭坐标
from 工具包.商店安全词 import 匹配真钱价格
from 模块.名称识别 import 同名, 标题相符

任务键 = "building_hammer"
首选 = ("英雄殿堂",)
锤子按钮区域 = (378, 487, 490, 560)
最短工期秒 = 2 * 86400         # 英雄殿堂以外，工期不到两天的不用锤子


def _蓝(图像, 区域) -> bool:
    左, 上, 右, 下 = 区域
    色 = cv2.cvtColor(图像[上:下, 左:右], cv2.COLOR_BGR2HSV)
    蓝 = (色[:, :, 0] >= 95) & (色[:, :, 0] <= 118) & (色[:, :, 1] > 90) & (色[:, :, 2] > 110)
    绿 = (色[:, :, 0] >= 36) & (色[:, :, 0] <= 84) & (色[:, :, 1] > 100) & (色[:, :, 2] > 110)
    return float(蓝.mean()) >= 0.55 and float(绿.mean()) <= 0.02


def _在(区域, 点) -> bool:
    return 区域[0] <= 点[0] <= 区域[2] and 区域[1] <= 点[1] <= 区域[3]


def 工期秒(文字们) -> int:
    """升级窗右下角「升级时间 3天12小时」。读不出返回 0。"""
    文 = "".join(文 for 文, (x, y) in sorted(文字们, key=lambda 项: 项[1][0]) if 625 <= x <= 725 and 520 <= y <= 560)
    天, 时 = re.search(r"(\d+)天", 文), re.search(r"(\d+)小时", 文)
    return (int(天[1]) if 天 else 0) * 86400 + (int(时[1]) if 时 else 0) * 3600


def 锤子按钮(图像, 文字们, 建筑: str) -> tuple[int, int] | None:
    """开的就是 ``建筑`` 的升级窗，而且左边蓝色按钮写着「建筑之锤」。"""
    框 = [([[x - 4, y - 4], [x + 4, y - 4], [x + 4, y + 4], [x - 4, y + 4]], 文, 1.0) for 文, (x, y) in 文字们]
    if any(匹配真钱价格(文, 严格=True) for 文, _ in 文字们) or not 标题相符(建筑, 框):
        return None
    有字 = any("建筑之锤" in 文 and _在(锤子按钮区域, 点) for 文, 点 in 文字们)
    return (433, 520) if 有字 and _蓝(图像, 锤子按钮区域) else None


def 确认窗对得上(图像, 文字们, 建筑: str) -> bool:
    """「使用建筑之锤立即升级英雄殿堂？」＋蓝色按钮。工人全忙时同一位置是绿色的花宝石按钮。"""
    全文 = "".join(文 for 文, (x, y) in 文字们 if 215 <= x <= 580 and 220 <= y <= 330)
    if any(匹配真钱价格(文, 严格=True) or "宝石" in 文 for 文, _ in 文字们) or "建筑工人" in 全文:
        return False
    m = re.search(r"使用建筑之锤立即升级(.+?)[?？]?$", 全文)
    return bool(m) and 同名(建筑, m[1]) and _蓝(图像, 确认按钮区域)


def _读(上下文):
    图 = _截图(上下文)
    return 图, _读文字(上下文, 图, 全屏)


def _对一座用(上下文, 目标们: list[str], 只要长工期: bool) -> str:
    from 任务流程.建筑升级.寻找建筑 import 寻找建筑

    找 = 寻找建筑(上下文, 建筑名称=list(目标们))
    找.忽略价格 = True               # 锤子不花资源，红价也可以
    if not 找.执行() or not 找.当前建筑:
        return "没找到能升的"
    名 = str(找.当前建筑)
    图, 字 = _读(上下文)
    按钮 = 锤子按钮(图, 字, 名)
    if 按钮 is None:
        return "没有锤子"
    if 只要长工期 and 工期秒(字) < 最短工期秒:
        return f"{名}工期短，不值得用"
    if 上下文.点击已确认安全按钮(*按钮) is False:
        return "点击被拦下"
    上下文.脚本延时(1300)
    图, 字 = _读(上下文)
    if not 确认窗对得上(图, 字, 名):
        上下文.点击已确认安全按钮(*确认窗关闭坐标)
        return "没认清确认窗"
    if 上下文.点击已确认安全按钮(*确认按钮坐标) is False:
        return "点击被拦下"
    上下文.脚本延时(2500)
    图, 字 = _读(上下文)
    if any("工人都很忙" in 文 or "空出一个" in 文 for 文, _ in 字):
        上下文.点击已确认安全按钮(*确认窗关闭坐标)
        return "工人全忙"
    return f"用在{名}"


def _按档案过滤可升建筑(目标们: list[str], 档, 现在: float | None = None) -> list[str]:
    """M04：结合新鲜账号档案过滤已满本级上限或全部在升级中的建筑，避免白翻 7 屏耗时 74 秒。"""
    if not 目标们 or 档 is None:
        return list(目标们)
    现在 = time.time() if 现在 is None else float(现在)
    # 档案超过 6 小时不做强过滤，保留菜单兜底检查
    if abs(现在 - float(getattr(档, "时间", 0) or 0)) > 6 * 3600:
        return list(目标们)
    建筑们 = 档.某类("建筑", "主世界")
    if not 建筑们:
        return list(目标们)
    结果 = []
    for 名 in 目标们:
        同名 = [项 for 项 in 建筑们 if 项.名称 == 名]
        if not 同名:
            结果.append(名)
            continue
        # 只要有任一座该建筑未满当前本上限且未在升级中，就保留检查；全部已满上限或在建则直接跳过
        if any((项.上限 is None or 项.还差 > 0) and (项.完成时间 or 0) <= 现在 for 项 in 同名):
            结果.append(名)
    return 结果


def 有空就用(上下文, 方案: list[str]) -> str:
    """有空闲工人、没在冷却才试。返回一句结果；没试返回空串。"""
    from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
    from 任务流程.日常.每日领取 import 关到主页
    from 模块 import 账号档案, 账号模式

    库 = 上下文.数据库
    if not 账号模式.可以升王(getattr(上下文, "账号模式", None)):
        return ""
    if 日常公共.冷却剩余秒(日常公共.读取任务记录(库, 任务键)) > 0 or not 更新工人状态任务(上下文).执行():
        return ""
    try:
        if int(库.获取最新完整状态().状态数据["工人状态"]["空闲工人"]) <= 0:
            return ""
    except Exception:
        记录当前异常()
        return ""
    档 = None
    try:
        档 = 账号档案.读取最新()
    except Exception:
        档 = None
    首选列表 = _按档案过滤可升建筑(list(首选), 档)
    其他 = _按档案过滤可升建筑([名 for 名 in 方案 if 名 not in 首选][:8], 档)
    if getattr(getattr(上下文, "设置", None), "是否启用本地模型辅助", False) and (len(首选列表) + len(其他)) >= 2:
        try:
            from 模块 import 本地模型助手

            全候选 = 首选列表 + [名 for 名 in 其他 if 名 not in 首选列表]
            锤评估 = 本地模型助手.评估魔法物品时机(
                getattr(上下文, "设置", None),
                "建筑之锤",
                全候选,
                上下文摘要={"大本营": getattr(档, "大本营", None)},
            )
            if isinstance(锤评估, dict):
                if not 锤评估.get("建议使用"):
                    上下文.置脚本状态(f"建筑之锤（本地AI建议暂留）：{锤评估.get('理由') or '留给更长工期关键建筑'}")
                    日常公共.写入任务记录(库, 任务键, {"下次检查时间": time.time() + 6 * 3600, "上次": "AI建议暂留"})
                    return "AI建议暂留"
                推荐项 = 锤评估.get("推荐项") or []
                if 推荐项:
                    首选列表 = [名 for 名 in 推荐项 if 名 in 首选列表] + [名 for 名 in 首选列表 if 名 not in 推荐项]
                    其他 = [名 for 名 in 推荐项 if 名 in 其他] + [名 for 名 in 其他 if 名 not in 推荐项]
                    上下文.置脚本状态(f"建筑之锤（本地AI选定高价值目标）：{' → '.join(推荐项[:3])}（{锤评估.get('理由','')}）")
        except Exception:
            记录当前异常()
    结果 = ""
    try:
        for 目标们, 只要长工期 in ((首选列表, False), (其他, True)):
            if not 目标们:
                continue
            结果 = _对一座用(上下文, 目标们, 只要长工期)
            if 结果 != "没找到能升的":
                break
            关到主页(上下文, 最多=3)
    finally:
        关到主页(上下文, 最多=3)
    间隔 = 600 if 结果.startswith("用在") or 结果 == "工人全忙" else (24 if 结果 == "没有锤子" else 6) * 3600
    日常公共.写入任务记录(库, 任务键, {"下次检查时间": time.time() + 间隔, "上次": 结果})
    上下文.置脚本状态(f"建筑之锤：{结果}")
    return 结果
