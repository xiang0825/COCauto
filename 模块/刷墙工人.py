"""rc303：钱多到花不完时，留一个工人专门刷墙。

12/18～12/19 实机：一小时打进约 2000 万金币圣水，5 个工人升建筑一天也只花掉约 1000 万，
多出来的只有城墙吃得下；可刷墙一定要有一个空闲工人。5 个都派去升几小时到几天的建筑，
仓库就一直满着：23.5 小时里有 12.2 小时至少一种满仓，打来的全溢出。

留下的这个平时只接一个半小时以内的短活，做完回来先刷墙再接下一个。
（rc340 从一小时放宽：12/22 起菜单里最便宜的加农炮、金矿、箭塔都要 1 小时 30 分，留下的工人没活接。）
"""
from __future__ import annotations

import re
import time

from 工具包.异常记录 import 记录当前异常

记录键 = "wall_worker"
富余有效秒 = 6 * 3600      # 这么久内满过仓或刷过墙，才算钱多
没墙有效秒 = 24 * 3600     # 菜单里翻不到能升的城墙，一天内不再为它留人
没墙要隔秒 = 1800          # 隔这么久再翻一次还是没有，才算真没墙
短活最长分钟 = 90
没短活隔秒 = 3 * 3600    # 整个菜单都没有短活：菜单只会越来越久，三小时内不再翻
富余时刷墙阈值 = 50        # 工人一空出来，仓库过半就先刷一批
短活时留底比例 = 0.1       # 短活便宜，留一成就够
不当短活 = frozenset({"城墙", "大本营"})


def 开着(上下文) -> bool:
    """只给新手号；要开着自动刷墙和自动派工人。"""
    from 模块 import 账号模式

    设置 = getattr(上下文, "设置", None)
    return (
        getattr(上下文, "账号模式", None) == 账号模式.新手号
        and getattr(设置, "留一个工人刷墙", True) is True
        and getattr(设置, "满仓自动顺手刷墙", False) is True
        and getattr(设置, "是否保持实验室工人不闲", False) is True
    )


def 记一笔(数据库, 项: str, 现在: float | None = None, 最短间隔秒: float = 600.0) -> None:
    """项：满仓 / 刷墙。满仓时每场都会来，十分钟内不重复写库。"""
    try:
        from 任务流程.日常 import 日常公共

        现在 = time.time() if 现在 is None else 现在
        记录 = 日常公共.读取任务记录(数据库, 记录键)
        if 0 <= 现在 - float(记录.get(项) or 0.0) < 最短间隔秒:
            return
        记录[项] = 现在
        if 项 == "刷墙":
            记录.pop("没墙", None)
            记录.pop("没墙疑似", None)
        日常公共.写入任务记录(数据库, 记录键, 记录)
    except Exception:
        记录当前异常()


def 没翻到墙(数据库, 现在: float | None = None) -> None:
    """建造菜单从头翻到底没看到城墙。漏看一次很常见，隔半小时再翻一次还没有才算数。

    12/22 01:11 漏看一次就记成「没墙」，后面 9 次都翻到了墙也没人改回来：24 小时不留人，
    5 个工人全派去升几天的建筑，金币圣水从 03:01 一直满到早上。
    """
    try:
        from 任务流程.日常 import 日常公共

        现在 = time.time() if 现在 is None else 现在
        记录 = 日常公共.读取任务记录(数据库, 记录键)
        隔了 = 现在 - float(记录.get("没墙疑似") or 0.0)
        if 0 <= 隔了 < 没墙要隔秒:
            return
        记录["没墙疑似"] = 现在
        if 没墙要隔秒 <= 隔了 < 没墙有效秒:
            记录["没墙"] = 现在
        日常公共.写入任务记录(数据库, 记录键, 记录)
    except Exception:
        记录当前异常()


def 没短活(数据库, 现在: float | None = None) -> None:
    """整个菜单翻完都没有短活。"""
    try:
        from 任务流程.日常 import 日常公共

        记录 = 日常公共.读取任务记录(数据库, 记录键)
        记录["没短活"] = time.time() if 现在 is None else 现在
        日常公共.写入任务记录(数据库, 记录键, 记录)
    except Exception:
        记录当前异常()


def 刚翻过没短活(数据库, 现在: float | None = None) -> bool:
    try:
        from 任务流程.日常 import 日常公共

        现在 = time.time() if 现在 is None else 现在
        return 0 <= 现在 - float(日常公共.读取任务记录(数据库, 记录键).get("没短活") or 0.0) < 没短活隔秒
    except Exception:
        记录当前异常()
        return False


def 翻到墙(数据库) -> None:
    """菜单里看到城墙分组了：以前记的「没墙」作废。"""
    try:
        from 任务流程.日常 import 日常公共

        记录 = 日常公共.读取任务记录(数据库, 记录键)
        if "没墙" in 记录 or "没墙疑似" in 记录:
            记录.pop("没墙", None)
            记录.pop("没墙疑似", None)
            日常公共.写入任务记录(数据库, 记录键, 记录)
    except Exception:
        记录当前异常()


def 钱多(上下文, 现在: float | None = None) -> bool:
    if not 开着(上下文):
        return False
    from 任务流程.日常 import 日常公共

    现在 = time.time() if 现在 is None else 现在
    记录 = 日常公共.读取任务记录(getattr(上下文, "数据库", None), 记录键)

    def 多久内有(项, 秒):
        try:
            return 0 <= 现在 - float(记录.get(项) or 0.0) < 秒
        except (TypeError, ValueError):
            return False

    # 旧版漏看一次就记「没墙」，没有「没墙疑似」的那种不算数
    真没墙 = 多久内有("没墙", 没墙有效秒) and 多久内有("没墙疑似", 没墙有效秒)
    return not 真没墙 and (多久内有("满仓", 富余有效秒) or 多久内有("刷墙", 富余有效秒))


def 该留(上下文, 现在: float | None = None) -> bool:
    """库里的工人数刚好只剩最后一个，而且钱多。"""
    try:
        工人 = (getattr(上下文.数据库.获取最新完整状态(), "状态数据", None) or {}).get("工人状态") or {}
        空闲, 总数 = int(工人["空闲工人"]), int(工人["工人总数"])
    except Exception:
        return False
    真空闲 = 空闲 - (总数 == 7)      # 第 7 个是活动送的哥布林工人，要花宝石，不算
    return 总数 >= 3 and 真空闲 == 1 and 钱多(上下文, 现在)


def 刷墙阈值(上下文, 平时: int = 90) -> int:
    try:
        return min(平时, 富余时刷墙阈值) if 钱多(上下文) else 平时
    except Exception:
        记录当前异常()
        return 平时


def 出门前该刷(状态数据: dict) -> bool:
    """去做短活的一个半小时里没人能刷墙：手上够刷两块就先刷了再去。

    12/22 19:12 金币圣水各 800 多万（37%），没到过半那条线，直接派去升加农炮；50 分钟后圣水就满了。
    """
    try:
        资源, 价 = 状态数据.get("家乡资源") or {}, 状态数据.get("城墙最低价格") or {}
        上限 = 资源.get("储罐参考上限") or {}
        return any(
            int(价.get(种) or 0) > 0
            and int(资源.get(种) or 0) - 短活时留底比例 * int(上限.get(种) or 0) >= 2 * int(价[种])
            for 种 in ("金币", "圣水")
        )
    except (AttributeError, TypeError, ValueError):
        return False


def 短活名单() -> list[str]:
    from 模块.名称识别 import 名录

    return [
        名 for 名, 项 in 名录().items()
        if 名 not in 不当短活 and any(村 == "主世界" and 类 in ("建筑", "陷阱") for _, 村, 类 in 项)
    ]


def 工期分钟(文本: str) -> int | None:
    """菜单里的工期换成分钟；读不准或两小时以上的返回 None（当长活，不派）。"""
    文 = re.sub(r"[\s ]", "", str(文本 or ""))
    if re.fullmatch(r"1小?时(?:[0OoD口]{1,2}分?.?)?", 文):
        return 60
    带分 = re.fullmatch(r"1小?时([1-5]\d)分.{0,2}", 文)
    if 带分:
        return 60 + int(带分.group(1))
    if re.search(r"[天日时時号]", 文):
        return None
    中 = re.match(r"([1-5]?\d)分", 文)
    return int(中.group(1)) if 中 else None


def _这一行右边(结果, 名字框) -> str:
    """和名字同一行、在右边的字按左右拼起来；坐标都是菜单内的。"""
    def 中心(框):
        return sum(点[0] for 点 in 框) / len(框), sum(点[1] for 点 in 框) / len(框)

    try:
        名x, 名y = 中心(名字框)
        段 = []
        for 项 in 结果 or ():
            x, y = 中心(项[0])
            if abs(y - 名y) <= 9 and x > max(名x + 40, 140):
                段.append((x, str(项[1] or "")))
        return "".join(文 for _, 文 in sorted(段))
    except (TypeError, IndexError, ValueError, ZeroDivisionError):
        return ""


def 这一行工期(结果, 名字框) -> int | None:
    """这一行的工期（分钟）；可能被切成两段，拼起来读。"""
    return 工期分钟(_这一行右边(结果, 名字框))


def 这一行秒数(结果, 名字框) -> int | None:
    """这一行的工期换成秒，长活也读；派出去以后写进「正在升级」用，读不准就返回 None。"""
    from 模块.托管巡检日志 import 解析剩余时长秒

    秒 = 解析剩余时长秒(_这一行右边(结果, 名字框))
    return int(秒) if 秒 and 60 <= 秒 <= 30 * 86400 else None
