"""主世界升级预算。只缓存本次任务上下文中菜单明确读到的价格。"""
import re

from 模块 import 账号模式

from 模块.账号档案 import 编号表, 研究类别
from 工具包.洗记录 import 洗

升级币种 = {
    项["名"]: 项["资源"] for 项 in 编号表().values()
    if 项.get("村") == "主世界" and 项.get("类") in 研究类别 | {"英雄"}
    and 项.get("资源") in ("金币", "圣水", "黑油")
}


工人留底比例 = 0.3      # rc296：有空闲工人等着升建筑时，刷墙给他留三成仓库


def 分配资源(档案, 当前, 上限, 模式, 给工人留底=False, 王先不留: str = ""):
    预留 = dict(金币=0, 圣水=0, 黑油=0)
    说明 = []
    费用 = 档案.get("费用", {})
    for 类 in ("英雄", "研究"):
        if 类 == "英雄" and not 账号模式.可以升王(模式):
            continue
        if 类 == "英雄" and 王先不留:
            说明.append(王先不留)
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
    比例 = 工人留底比例 if 给工人留底 is True else float(给工人留底 or 0)
    for 币, 数 in 预留.items():
        容量 = int(上限.get(币) or 0)
        保留 = min(数, (容量 * 9 + 9) // 10) if 容量 > 0 else 数
        余额 = int(当前.get(币) or 0)
        需要攒资源 |= 余额 < 保留
        if 给工人留底 and 币 != "黑油" and 容量 > 0:
            保留 = min(保留 + int(容量 * 比例), (容量 * 9 + 9) // 10)
        可用[币] = max(0, 余额 - 保留)
    if 给工人留底:
        说明.append(f"金币圣水各留{'三' if 给工人留底 is True else '一'}成仓库给工人升建筑")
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


预算状态类型 = "升级预算档案"


def 读取预算档案(上下文) -> dict:
    """本次运行读到的价格；重启后从数据库接上。

    rc251：以前只放在内存里，重启或刷新账号档案后价格全丢，日志一直是
    「英雄未读到费用，不预留；研究未读到费用，不预留」，刷墙照样把研究要的圣水花掉。
    """
    档 = getattr(上下文, "升级预算档案", None)
    if isinstance(档, dict):
        return 档
    档 = {}
    try:
        状态 = 上下文.数据库.获取最新完整状态()
        存的 = (getattr(状态, "状态数据", None) or {}).get(预算状态类型)
        if isinstance(存的, dict):      # 价格、等级坏了一项就当没读到，下次打开菜单会重读
            档 = {键: 值 for 键, 值 in 存的.items() if not 键.endswith("优先队列") or (
                isinstance(值, list) and all(isinstance(名, str) for 名 in 值))}
            for 键 in ("费用", "英雄等级", "建筑费用"):
                if 键 in 档:
                    档[键] = 洗(档[键], 档[键] if isinstance(档[键], dict) else ())
    except Exception:
        pass
    try:
        上下文.升级预算档案 = 档
    except Exception:
        pass
    return 档


def _存预算档案(上下文, 档: dict) -> None:
    try:
        上下文.数据库.更新状态(预算状态类型, 档)
    except Exception:
        pass


def 记录英雄等级(上下文, 等级: dict) -> None:
    档 = 读取预算档案(上下文)
    档["英雄等级"] = dict(等级)
    _存预算档案(上下文, 档)


def 记录菜单价格(上下文, 类, 队列, 结果, 匹配):
    档 = 读取预算档案(上下文)
    档[类 + "优先队列"] = list(队列)
    费用 = 档.setdefault("费用", {})
    for 名 in 队列:
        价格 = 菜单价格(结果, lambda 文, 名=名: 匹配(名, 文))
        if 价格:
            费用[名] = 价格
    _存预算档案(上下文, 档)


def 记录建筑价格(上下文, 队列, 结果, 匹配) -> None:
    """翻建造菜单时顺手记下要升的建筑各要多少钱，提前准备时好算还差多少（rc368）。

    跟英雄、研究的「费用」分开放：那一份会让刷墙给它们留钱，建筑的留底另有一套（``工人留底比例``）。
    """
    档 = 读取预算档案(上下文)
    表 = 档.get("建筑费用") if isinstance(档.get("建筑费用"), dict) else {}
    新 = {名: 价 for 名 in 队列 if (价 := 菜单价格(结果, lambda 文, 名=名: 匹配(名, 文)))}
    if any(表.get(名) != 价 for 名, 价 in 新.items()):
        档["建筑费用"] = {**表, **新}
        _存预算档案(上下文, 档)


def 清除已提交价格(上下文, 名):
    档, 有 = 读取预算档案(上下文), False
    for 键 in ("费用", "建筑费用"):
        if isinstance(档.get(键), dict) and 档[键].pop(名, None) is not None:
            有 = True
    if 有:
        _存预算档案(上下文, 档)
