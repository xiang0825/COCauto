"""排位赛 / 部落战期间至少留几个英雄能上场（用户 12/18：最少保留 2~3 个王）。

12/18 16 本号：程序把女皇、大守护者、飞盾战神同时送去升级，只剩蛮王上场，12 场全 0 星；
有 3 个英雄时平均 1 星。排位或部落战期间，升英雄前先算「升完这个还剩几个能上场」，
不够设定值（默认 2）就先不升英雄，建筑照常升。

数据来源（都只读，不点屏幕）：
- 解锁了哪些英雄：账号档案（定时导出的玩家数据）；
- 哪些在升级：账号档案里的完工时间 ＋ 托管账本「进行中项目」（程序自己刚提交的也在这里）＋ 本轮刚提交的；
- 排位期间：运行时状态 ``ranked_state``（状态 可报名/可进攻、未到截止、还没打完）；
- 部落战期间：运行时状态 ``clan_war_state``（由单独的部落战任务写，见 docs/部落战任务.md；没有就当作不在部落战）。
"""
from __future__ import annotations

import time
from typing import Any, Iterable

from 工具包.异常记录 import 记录当前异常

提交记录键 = "hero_upgrade_submitted"
最久英雄升级秒 = 10 * 86400


def 记录英雄提交(数据库, 英雄: str, 现在: float | None = None) -> None:
    """程序提交英雄升级后记一笔；完工时间等下次读到建造菜单再补上。"""
    _写英雄记录(数据库, {str(英雄): {"时间": time.time() if 现在 is None else float(现在)}})


def 记录菜单里的英雄(数据库, 进行中: Iterable[tuple[str, int]], 现在: float | None = None) -> None:
    """建造菜单「进行中」里读到的英雄：记下完工时间（rc283）。"""
    现在 = time.time() if 现在 is None else float(现在)
    try:
        from 模块.名称识别 import 英雄名称集合 as 全部英雄
    except Exception:
        记录当前异常()
        return
    新 = {}
    for 名, 秒 in 进行中 or ():
        英雄 = _是英雄(str(名), 全部英雄)
        if 英雄 and int(秒 or 0) > 0:
            新[英雄] = {"时间": 现在, "完工": 现在 + int(秒)}
    if 新:
        _写英雄记录(数据库, 新)


def _写英雄记录(数据库, 新: dict) -> None:
    if 数据库 is None:
        return
    try:
        from 模块.公共 import 日常公共

        日常公共.写入任务记录(数据库, 提交记录键, {**_读记录(数据库, 提交记录键), **新})
    except Exception:
        记录当前异常()


def _英雄还在升(记录, 档案时间: float, 账本时间: float, 最近读菜单: float, 现在: float) -> bool:
    """记录：{"时间": 最近一次确认在升级, "完工": 读到过才有}；rc281 存的是纯时间戳。"""
    if not isinstance(记录, dict):
        记录 = {"时间": 记录}
    try:
        时间, 完工 = float(记录.get("时间") or 0.0), float(记录.get("完工") or 0.0)
    except (TypeError, ValueError):
        return False
    if 时间 <= 档案时间:
        return False                      # 账号档案更新，听档案和账本的
    if 完工:
        return 完工 > 现在
    if 账本时间 > 时间:
        return False                      # 提交后账本已有这个英雄的新记录，听账本
    if 最近读菜单 > 时间 + 60:
        return False                      # 提交后又读过建造菜单，里面已经没有它：升完了
    return 现在 - 时间 < 最久英雄升级秒


部落战进行状态 = frozenset({"准备日", "战斗日", "联赛准备", "联赛战斗"})


def _读记录(数据库, 键: str) -> dict:
    try:
        from 模块.公共 import 日常公共

        记录 = 日常公共.读取任务记录(数据库, 键)
        return dict(记录) if isinstance(记录, dict) else {}
    except Exception:
        记录当前异常()
        return {}


def 排位或部落战期间(数据库, 现在: float | None = None) -> tuple[bool, str]:
    现在 = time.time() if 现在 is None else float(现在)
    排位 = _读记录(数据库, "ranked_state")
    状态 = str(排位.get("状态") or "")
    截止 = float(排位.get("截止") or 0.0)
    场次, 总场次 = 排位.get("场次"), 排位.get("总场次")
    打完 = isinstance(场次, int) and isinstance(总场次, int) and 总场次 > 0 and 场次 >= 总场次
    if 状态 in ("可报名", "可进攻") and (截止 <= 0 or 截止 > 现在) and not 打完:
        return True, f"排位赛{状态}"
    部落战 = _读记录(数据库, "clan_war_state")
    战状态 = str(部落战.get("状态") or "")
    战截止 = float(部落战.get("截止") or 0.0)
    if 战状态 in 部落战进行状态 and (战截止 <= 0 or 战截止 > 现在):
        return True, f"部落战{战状态}"
    return False, ""


def _是英雄(名称: str, 英雄们: Iterable[str]) -> str | None:
    """账本里的名字是 OCR 读的（如「写箭女皇」），按英雄名匹配规则认。"""
    try:
        from 模块.名称识别 import 英雄文本匹配

        for 英雄 in 英雄们:
            if 英雄文本匹配(英雄, str(名称)):
                return 英雄
    except Exception:
        记录当前异常()
    名称 = str(名称)
    return next((英雄 for 英雄 in 英雄们 if 英雄 in 名称), None)


def 英雄出战情况(
    档: Any,
    账本: dict | None,
    *,
    本轮已提交: Iterable[str] = (),
    提交记录: dict | None = None,
    现在: float | None = None,
    没核对算升级中: bool = False,
) -> tuple[list[str], set[str]] | None:
    """返回 (已解锁英雄, 升级中英雄)；没有账号档案就返回 None（不知道一共几个，不约束）。

    ``没核对算升级中``：账本上的完工时间过了，但之后还没读过建造菜单，也当作还在升级。
    12/18 用户 19:28 自己又升了弓箭女皇，账本还是旧的 20:28；过点就算她空闲的话，会再送走
    一个王，排位只剩 1 个能上场。
    """
    现在 = time.time() if 现在 is None else float(现在)
    if 档 is None:
        return None
    try:
        英雄们 = [str(项.名称) for 项 in 档.某类("英雄")]
    except Exception:
        记录当前异常()
        return None
    if not 英雄们:
        return None
    升级中: set[str] = set()
    try:
        for 项 in 档.某类("英雄"):
            if float(getattr(项, "完成时间", 0) or 0) > 现在:
                升级中.add(str(项.名称))
    except Exception:
        记录当前异常()
    账本记录时间: dict[str, float] = {}
    最近读菜单 = 0.0
    过点的: dict[str, float] = {}
    for 项 in ((账本 or {}).get("进行中项目") or {}).values():
        if not isinstance(项, dict) or str(项.get("世界") or "主世界") != "主世界":
            continue
        # rc383：刚派一个建筑也会记一笔，那不算读过菜单，不能拿来当「英雄已经升完了」
        if str(项.get("类别") or "建筑") == "建筑" and not 项.get("刚派"):
            最近读菜单 = max(最近读菜单, float(项.get("记录时间戳", 0.0) or 0.0))
        完工 = float(项.get("预计完成时间戳", 0.0) or 0.0)
        英雄 = _是英雄(str(项.get("名称") or ""), 英雄们)
        if not 英雄:
            continue
        账本记录时间[英雄] = max(账本记录时间.get(英雄, 0.0), float(项.get("记录时间戳", 0.0) or 0.0))
        if not (完工 and 完工 <= 现在):
            升级中.add(英雄)
        else:
            过点的[英雄] = max(过点的.get(英雄, 0.0), 完工)
    if 没核对算升级中:
        for 英雄, 记录 in (提交记录 or {}).items():
            完工 = float(记录.get("完工") or 0.0) if isinstance(记录, dict) else 0.0
            if 英雄 in 英雄们 and 0 < 完工 <= 现在:
                过点的[英雄] = max(过点的.get(英雄, 0.0), 完工)
        最近核对 = max(最近读菜单, float(getattr(档, "时间", 0.0) or 0.0))
        升级中.update(英雄 for 英雄, 完工 in 过点的.items() if 最近核对 < 完工)
    # rc281：12/18 13:53 又提交了飞盾战神，账本里还是上一次的完工时间（13:41），算成能上场 3 个，
    # 实际只有 2 个。以最近一次「确认在升级」的记录为准。
    档案时间 = float(getattr(档, "时间", 0.0) or 0.0)
    for 英雄 in 英雄们:
        if 英雄 in (提交记录 or {}) and _英雄还在升(
            提交记录[英雄], 档案时间, 账本记录时间.get(英雄, 0.0), 最近读菜单, 现在
        ):
            升级中.add(英雄)
    for 名 in 本轮已提交:
        英雄 = _是英雄(str(名), 英雄们)
        if 英雄:
            升级中.add(英雄)
    return 英雄们, 升级中


def 可以再升英雄(
    数据库,
    档: Any,
    账本: dict | None,
    保留数: int,
    *,
    本轮已提交: Iterable[str] = (),
    现在: float | None = None,
) -> tuple[bool, str]:
    """排位/部落战期间，升完这一个英雄还剩 ≥ 保留数个能上场才允许；否则返回 (False, 原因)。"""
    保留数 = max(0, int(保留数 or 0))
    if 保留数 <= 0:
        return True, ""
    期间, 说明 = 排位或部落战期间(数据库, 现在)
    if not 期间:
        return True, ""
    情况 = 英雄出战情况(档, 账本, 本轮已提交=本轮已提交, 提交记录=_读记录(数据库, 提交记录键), 现在=现在,
                  没核对算升级中=True)
    if 情况 is None:
        return True, f"{说明}，但读不到账号档案，不知道一共几个英雄，不限制"
    英雄们, 升级中 = 情况
    可上场 = [名 for 名 in 英雄们 if 名 not in 升级中]
    if len(可上场) - 1 >= 保留数:
        return True, ""
    return False, (
        f"{说明}期间至少留 {保留数} 个英雄能上场：现在能上场 {len(可上场)} 个"
        f"（{'、'.join(可上场) or '无'}），升级中 {'、'.join(sorted(升级中)) or '无'}，先不升英雄"
    )
