"""今天有什么活动、还剩多久、什么快开始（类似 MAA 首页的“今日关卡”提示）。纯计算，不点屏幕。

三个来源，前面的优先：
1. 游戏里“活动”页读到的名称和剩余时间（每天读一次，见 任务流程/日常/读取活动.py）；
2. 按规律算的：突袭周末每周五 15:00 到周一 15:00（北京时间）；
3. 随程序带的 资源/活动/活动日历.json。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

记录键 = "game_events"
游戏记录有效秒 = 36 * 3600
提前几天 = 14
日历名称 = {"制作活动": "铸造活动", "部落竞赛": "部落竞赛", "部落联赛": "部落对战联赛", "突袭周末": "突袭周末"}
# 游戏的活动页里混着皮肤和公告，只有这些才算要玩的活动。
活动关键词 = ("活动", "竞赛", "联赛", "周末", "挑战", "锦标赛", "双倍", "加成", "排位")


@dataclass(frozen=True)
class 活动:
    名称: str
    开始: float | None
    结束: float | None
    主要: bool = True
    只有日期: bool = False      # 只查到日期，钟点是估的
    来源: str = "日历"

    def 开始文字(self, 现在: float) -> str:
        # 排位的开始时间是由“还有 1天15小时”推出来的，只准到小时。
        return 什么时候(self.开始, 现在, self.只有日期, 约=self.来源 == "游戏")


def 解析活动页(文字们) -> list[tuple[str, int]]:
    """游戏“活动”页的 OCR → [(名称, 剩余秒)]。名称和“剩余时间”在同一行，一左一右。"""
    from 任务流程.主世界打鱼.排位状态 import 解析时长秒

    结果 = []
    for 文, (x, y) in 文字们:
        if not 文.startswith("剩余时间"):
            continue
        同行 = [(别, 点) for 别, 点 in 文字们 if abs(点[1] - y) <= 10 and 别 != 文]
        剩余 = next((秒 for 别, 点 in 同行 if 点[0] > x and (秒 := 解析时长秒(别))), None) or 解析时长秒(文)
        名称 = "".join(别 for 别, 点 in sorted(同行, key=lambda 对: 对[1][0]) if 点[0] < 420).strip("！!·. ")
        if 名称 and 剩余:
            结果.append((名称, 剩余))
    return 结果


def 游戏记录(读到: list[tuple[str, int]], 现在: float) -> dict:
    return {"时间": 现在, "活动": [{"名称": 名, "截止": 现在 + 秒} for 名, 秒 in 读到]}


def _来自游戏(记录: dict | None, 现在: float) -> list[活动]:
    if not 记录 or 现在 - float(记录.get("时间") or 0) > 游戏记录有效秒:
        return []
    return [
        活动(str(项["名称"]), None, float(项["截止"]), any(词 in str(项["名称"]) for 词 in 活动关键词), 来源="游戏")
        for 项 in 记录.get("活动") or [] if float(项.get("截止") or 0) > 现在
    ]


def _来自日历(日历: dict | None) -> list[活动]:
    from 任务流程.活动.活动日历 import 解析ISO时间

    结果 = []
    for 项 in (日历 or {}).get("活动") or []:
        始, 终 = 解析ISO时间(项.get("开始")), 解析ISO时间(项.get("结束"))
        if 始 and 终:
            结果.append(活动(日历名称.get(项.get("类型")) or str(项.get("名称") or "活动"), 始.timestamp(), 终.timestamp(),
                         只有日期=bool(项.get("只有日期"))))
    return 结果


def 突袭周末(现在: float) -> 活动:
    """正在进行的，或下一个。每周五 07:00 到周一 07:00（UTC）。"""
    时刻 = datetime.fromtimestamp(现在, timezone.utc)
    周五 = (时刻 - timedelta(days=(时刻.weekday() - 4) % 7)).replace(hour=7, minute=0, second=0, microsecond=0)
    if 时刻 >= 周五 + timedelta(days=3):
        周五 += timedelta(days=7)
    elif 时刻 < 周五 - timedelta(days=4):
        周五 -= timedelta(days=7)
    return 活动("突袭周末", 周五.timestamp(), (周五 + timedelta(days=3)).timestamp(), 来源="每周固定")


def _排位(记录: dict | None, 现在: float) -> list[活动]:
    if not 记录:
        return []
    截止 = float(记录.get("截止") or 0)
    if 记录.get("状态") == "未开放" and 截止 > 现在:
        return [活动("排位战报名", 截止, None, 来源="游戏")]
    if 记录.get("状态") in ("可报名", "可进攻") and 现在 - float(记录.get("时间") or 0) < 12 * 3600:
        return [活动("排位战报名" if 记录["状态"] == "可报名" else "排位战", None, 截止 if 截止 > 现在 else None, 来源="游戏")]
    return []


def 汇总(现在: float | None = None, *, 日历: dict | None = None, 游戏: dict | None = None,
       排位: dict | None = None) -> tuple[list[活动], list[活动]]:
    """（进行中，快开始）。同名只留最可信的一条；快开始的只看两周内。"""
    现在 = time.time() if 现在 is None else 现在
    全部: dict[str, 活动] = {}
    for 项 in [*_来自游戏(游戏, 现在), *_排位(排位, 现在), 突袭周末(现在), *_来自日历(日历)]:
        if 项.结束 is not None and 项.结束 <= 现在:
            continue
        旧 = 全部.get(项.名称)
        if 旧 is None:
            全部[项.名称] = 项
        elif 旧.来源 == "游戏" and 旧.开始 is None and 项.开始 is not None and 项.开始 <= 现在:
            全部[项.名称] = replace(旧, 开始=项.开始)
    进行中 = [项 for 项 in 全部.values() if 项.开始 is None or 项.开始 <= 现在]
    快开始 = [项 for 项 in 全部.values() if 项.开始 is not None and 现在 < 项.开始 <= 现在 + 提前几天 * 86400]
    进行中.sort(key=lambda 项: (not 项.主要, 项.结束 or float("inf")))
    快开始.sort(key=lambda 项: 项.开始)
    return 进行中, 快开始


def 时长(秒: float) -> str:
    分 = max(0, int(秒 // 60))
    天, 时 = 分 // 1440, 分 % 1440 // 60
    return f"{天} 天 {时} 小时" if 天 else f"{时} 小时 {分 % 60} 分" if 时 else f"{分} 分钟"


def 什么时候(时刻: float, 现在: float, 只有日期: bool = False, 约: bool = False) -> str:
    """本地时间：今天 / 明天 / 周几 / 日期。"""
    if 约:
        时刻 += 1800      # 游戏显示的剩余时间是舍掉零头的
    天差 = (datetime.fromtimestamp(时刻).date() - datetime.fromtimestamp(现在).date()).days
    日 = datetime.fromtimestamp(时刻)
    名 = {0: "今天", 1: "明天", 2: "后天"}.get(天差) or (
        "周" + "一二三四五六日"[日.weekday()] if 天差 < 7 else f"{日.month} 月 {日.day} 日")
    return 名 if 只有日期 else f"{名} {日.hour} 点左右" if 约 else f"{名} {日:%H:%M}"


def 一句话(进行中: list[活动], 快开始: list[活动], 现在: float | None = None) -> str:
    """主界面那一行：要玩的活动和剩余时间，加上三天内要开始的。"""
    现在 = time.time() if 现在 is None else 现在
    段 = [f"{项.名称}" + (f" 剩 {时长(项.结束 - 现在)}" if 项.结束 else "") for 项 in 进行中 if 项.主要]
    将 = [f"{项.名称} {项.开始文字(现在)} 开始" for 项 in 快开始 if 项.开始 - 现在 <= 3 * 86400]
    return "今天：" + ("　·　".join(段) or "没有活动") + ("　｜　" + "　·　".join(将) if 将 else "")


def 固定刷新(现在: float | None = None, 铸造中: bool = False) -> list[str]:
    """每天、每周固定的刷新时间，换成电脑所在时区。"""
    现在 = time.time() if 现在 is None else 现在

    def 下次(周几: int | None, 时: int) -> float:
        时刻 = datetime.fromtimestamp(现在, timezone.utc)
        点 = 时刻.replace(hour=时, minute=0, second=0, microsecond=0)
        if 周几 is not None:
            点 += timedelta(days=(周几 - 点.weekday()) % 7)
        if 点 <= 时刻:
            点 += timedelta(days=7 if 周几 is not None else 1)
        return 点.timestamp()

    项们 = [("商人每周免费货品", 下次(1, 8))]
    if 铸造中:
        项们.insert(0, ("铸造活动新订单", 下次(None, 8)))
    return [f"{名}：{什么时候(点, 现在)} 刷新（还有 {时长(点 - 现在)}）" for 名, 点 in 项们]


def 程序会做(名称: str, 设置) -> str:
    """这个活动程序管不管。"""
    开 = lambda 名: getattr(设置, 名, False) is True
    if "铸造" in 名称:
        return "自动交免费订单、领免费奖励" if 开("是否自动铸造活动") else "可以自动做，开关没开"
    if "竞赛" in 名称:
        return "自动接任务" if 开("是否部落竞赛接任务") else "可以自动接任务，开关没开"
    if "排位" in 名称:
        return "自动打" if 开("是否开启账号托管") or 开("是否自动打排位赛") else "可以自动打，任务没开"
    if "突袭" in 名称:
        return "开打以后自动出击" if 开("是否都城突袭出击") else "可以自动出击，任务没开"
    return "要自己玩"
