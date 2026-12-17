"""主世界升级预算。只缓存本次任务上下文中菜单明确读到的价格。"""
import re

from 模块 import 账号模式

from 模块.账号档案 import 编号表, 研究类别

升级币种 = {
    项["名"]: 项["资源"] for 项 in 编号表().values()
    if 项.get("村") == "主世界" and 项.get("类") in 研究类别 | {"英雄"}
    and 项.get("资源") in ("金币", "圣水", "黑油")
}


def 分配资源(档案, 当前, 上限, 模式):
    预留 = dict(金币=0, 圣水=0, 黑油=0)
    说明 = []
    费用 = 档案.get("费用", {})
    for 类 in ("英雄", "研究"):
        if 类 == "英雄" and not 账号模式.可以升王(模式):
            continue
        队列 = 档案.get(类 + "优先队列", [])
        名 = next((名 for 名 in 队列 if 费用.get(名, 0) > 0), None)
        if not 名:
            说明.append(f"{类}未读到费用，不预留")
            continue
        if 类 == "英雄":
            等级 = 档案.get("英雄等级", {}).get(名)
            标题 = f"{名}升{等级 + 1}级" if 等级 else 名
        else:
            标题 = "研究" + 名
        币 = 升级币种.get(名)
        if not 币:
            说明.append(f"{标题}币种未知，不预留")
            continue
        预留[币] += 费用[名]
        说明.append(f"{标题}要{币}{费用[名]:,}")
    可用 = {}
    需要攒资源 = False
    for 币, 数 in 预留.items():
        容量 = int(上限.get(币) or 0)
        保留 = min(数, (容量 * 9 + 9) // 10) if 容量 > 0 else 数
        余额 = int(当前.get(币) or 0)
        需要攒资源 |= 余额 < 保留
        可用[币] = max(0, 余额 - 保留)
    说明.append(f"刷墙可用 金币{可用['金币']:,}、圣水{可用['圣水']:,}")
    return {"需要攒资源": 需要攒资源, "预留": 预留, "刷墙可用": 可用, "说明": "资源预留：" + "；".join(说明)}


def 菜单价格(结果, 名称匹配):
    """800×600 菜单的价格在名称右侧稍下。拒绝等级、时间和跨行数字。"""
    行 = []
    for 项 in 结果 or ():
        try:
            框 = 项[0]
            x, y = 框 if len(框) == 2 and isinstance(框[0], (int, float)) else 框[0]
            行.append((float(x), float(y), re.sub(r"[ ,，]", "", str(项[1]))))
        except (TypeError, IndexError, KeyError, ValueError):
            continue
    for x, y, 名 in 行:
        if 名称匹配(名):
            候选 = [int(t) for a, b, t in 行 if a > x + 48 and -4 <= b-y <= 23
                  and re.fullmatch(r"[1-9][0-9]{2,7}", t)]
            if len(候选) == 1:
                return 候选[0]


def 记录菜单价格(上下文, 类, 队列, 结果, 匹配):
    档 = getattr(上下文, "升级预算档案", None)
    if not isinstance(档, dict):
        档 = 上下文.升级预算档案 = {}
    档[类 + "优先队列"] = list(队列)
    费用 = 档.setdefault("费用", {})
    for 名 in 队列:
        价格 = 菜单价格(结果, lambda 文, 名=名: 匹配(名, 文))
        if 价格:
            费用[名] = 价格


def 清除已提交价格(上下文, 名):
    档 = getattr(上下文, "升级预算档案", None)
    if isinstance(档, dict):
        档.get("费用", {}).pop(名, None)
