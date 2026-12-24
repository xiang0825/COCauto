"""经过进攻模式页时读取排位战状态，并在用户显式开启时提供受守门保护的自动报名/排位进攻。

2026-12-12 实机见过“未开放”（灰色“立即报名！” + “离开始还有 1天15小时”）。
2026-12-15 实机大号/小号验证：
- 开放报名卡右侧按钮为“参加锦标赛”；
- 开放进攻卡右侧显示“排位战”、“搜索对手”、“0/12”、“剩余时间 5天22小时”。
默认全部关闭（是否自动报名排位赛=False、是否自动打排位赛=False），绝不未经授权点击排位。
"""
from __future__ import annotations

import re
import time

from 任务流程.日常 import 日常公共
from 工具包.异常记录 import 记录当前异常
from 模块.公共.文本解析 import 解析时长秒

任务键 = "ranked_state"
排位卡区域 = (240, 60, 460, 540)
最短间隔秒 = 1800.0
没截止多久重看秒 = 12 * 3600.0
重看话 = "上次记的那一周排位已经过了，去看一眼新的"
最多留图 = 20


_联赛正则 = re.compile(
    r"((?:传奇|雷龙|飞龙|泰坦|皮卡|戈仑|女巫|瓦基丽|冠军|大师|水晶|黄金|白银|青铜)"
    r"(?:联赛)?\s*(?:\d{1,2}|[ⅠⅡⅢIVX]{1,3})?)"
)
_场次比例正则 = re.compile(r"(?<!\d)(\d{1,2})\s*/\s*(\d{1,2})(?!\d)")
_剩余场次正则 = re.compile(r"(?:剩余|还可打|可用)\s*(\d{1,2})\s*(?:场|次)")


def 解析联赛(文本: str) -> str:
    命中 = _联赛正则.search(文本)
    return re.sub(r"\s+", "", 命中.group(1)) if 命中 else ""


def 解析场次(文本: str) -> tuple[int | None, int | None]:
    """从排位卡文字里提取 (剩余/当前场次, 总场次)；认不出返回 (None, None)。"""
    比例 = _场次比例正则.search(文本)
    if 比例:
        前, 总 = int(比例.group(1)), int(比例.group(2))
        if 1 <= 总 <= 40 and 0 <= 前 <= 总:
            return 前, 总
    单数 = _剩余场次正则.search(文本)
    if 单数:
        剩 = int(单数.group(1))
        if 0 <= 剩 <= 40:
            return 剩, None
    return None, None


def 解析(文字们) -> dict | None:
    """OCR 文字 → {状态, 剩余秒, 联赛, 场次, 总场次, 原文}；不是排位卡返回 None。"""
    文本 = [文 for 文, _ in 文字们]
    全 = "".join(文本)
    if "排位" not in 全:
        return None
    剩余 = 解析时长秒(全)
    分行 = " ".join(文本)
    联赛 = 解析联赛(分行)
    场次, 总场次 = 解析场次(分行)
    if any(词 in 全 for 词 in ("离开始", "距开始", "开始还有")):
        状态 = "未开放"
    elif "进攻已完成" in 全 or (场次 is not None and 总场次 is not None and 场次 >= 总场次):
        状态 = "已打完"
    elif "报名" in 全 or "参加锦标赛" in 全:
        状态 = "可报名"
    elif (
        "搜索对手" in 全
        or (any(词 in 全 for 词 in ("进攻", "攻击", "战斗")) and "排位战斗" not in 全)
    ):
        状态 = "可进攻"
    else:
        状态 = "没见过"
    return {
        "状态": 状态, "剩余秒": 剩余, "联赛": 联赛,
        "场次": 场次, "总场次": 总场次, "原文": 文本,
    }


def _外形(原文: list[str]) -> str:
    """去掉数字，只看文字结构是否见过。"""
    return "|".join(re.sub(r"\d+", "#", 文) for 文 in 原文)


def _留图(上下文, 图像) -> None:
    import cv2

    from 工具包.运行路径 import 打包版数据根目录

    根 = 打包版数据根目录()
    if 根 is None:
        return
    目录 = 根 / "数据集" / "功能页面" / "排位"
    目录.mkdir(parents=True, exist_ok=True)
    if sum(1 for _ in 目录.glob("*.png")) >= 最多留图:
        return
    原图 = getattr(getattr(上下文, "op", None), "_原始截图缓存", None)
    成功, 数据 = cv2.imencode(".png", 原图 if 原图 is not None else 图像)
    if 成功:
        (目录 / f"{time.strftime('%Y%m%d_%H%M%S')}.png").write_bytes(数据.tobytes())


def 顺手读取(上下文) -> dict | None:
    """每半小时最多读一次；状态变化才写日志。任何失败都不影响进攻。"""
    if not callable(getattr(上下文, "获取OCR引擎", None)) or getattr(上下文, "数据库", None) is None:
        return None
    现在 = time.monotonic()
    if 现在 < float(getattr(上下文, "_排位下次读取", 0.0) or 0.0):
        return None
    try:
        上下文._排位下次读取 = 现在 + 最短间隔秒
        from 任务流程.日常.面板工具 import 截图 as _截图, 读文字 as _读文字

        图像 = _截图(上下文)
        结果 = 解析(_读文字(上下文, 图像, 排位卡区域))
        if 结果 is None:
            return None
        旧 = 读取排位记录(上下文.数据库)
        见过 = list(旧.get("见过") or [])
        外形 = _外形(结果["原文"])
        if 外形 not in 见过 and len(见过) < 40:
            见过.append(外形)
            _留图(上下文, 图像)
        if 结果["状态"] != 旧.get("状态"):
            说明 = {
                "未开放": "排位战还没开放",
                "可报名": "排位战可以报名了（程序默认不自动报名）",
                "可进攻": "排位战可以进攻了（可在设置开启受保护自动排位）",
                "已打完": "排位战本周场次已打完",
            }.get(结果["状态"], "排位战页面变了样子，已留下截图")
            剩余 = 结果["剩余秒"]
            补充 = []
            if 结果["联赛"]:
                补充.append(结果["联赛"])
            if 结果["场次"] is not None:
                补充.append(f"{结果['场次']}/{结果['总场次']} 场" if 结果["总场次"] else f"剩余 {结果['场次']} 场")
            if 剩余:
                补充.append(f"剩余约 {剩余 // 86400} 天 {剩余 % 86400 // 3600} 小时")
            上下文.置脚本状态(说明 + ("，" + "，".join(补充) if 补充 else ""))
        日常公共.写入任务记录(上下文.数据库, 任务键, {
            **旧,
            "状态": 结果["状态"], "截止": time.time() + 结果["剩余秒"] if 结果["剩余秒"] else 0,
            "联赛": 结果["联赛"], "场次": 结果["场次"], "总场次": 结果["总场次"],
            "时间": time.time(), "见过": 见过,
        })
        return 结果
    except Exception:
        return None


_排位高风险词 = ("宝石", "商店", "购买", "立即完成", "￥", "$", "USD", "CNY")


def _读取排位设置(上下文):
    设置 = getattr(上下文, "设置", None)
    if 设置 is not None:
        return 设置
    数据库 = getattr(上下文, "数据库", None)
    if 数据库 is not None and callable(getattr(数据库, "获取设置", None)):
        try:
            return 数据库.获取设置()
        except Exception:
            return None
    return None


def 查找排位按钮(文字们, 关键词们: tuple[str, ...]) -> tuple[int, int] | None:
    """在排位卡按钮带（x=245..455, y=380..510）定位目标按钮中心。"""
    for 文, 中心 in 文字们 or ():
        if not 中心:
            continue
        x, y = int(中心[0]), int(中心[1])
        if not (245 <= x <= 455 and 380 <= y <= 510):
            continue
        if any(词 in 文 for 词 in 关键词们):
            return (x, y)
    return None


def 读取排位记录(数据库):
    """读取失败不能按首次运行处理，否则会绕过暂停和当天次数限制。"""
    if 数据库 is None:
        raise ValueError("缺少排位数据库")
    数据 = 数据库.获取最新完整状态().状态数据
    全部 = 数据.get(日常公共.记录状态类型, {})
    记录 = 全部.get(任务键, {})
    if not isinstance(记录, dict):
        raise ValueError("排位记录损坏")
    return dict(记录)


快过期照打秒 = 4 * 86400
没就绪歇多久秒 = 900.0
# 连输两场歇半天：王可能回来了、阵容可能换了。以前一直停到截止前 4 天，12/22 凌晨 2:27 停下后，
# 上午两个世界都没事做、空转 28 分钟，6 场排位却放着不打（用户 2026-12-18：照样打，别等过期浪费）。
连输歇多久秒 = 12 * 3600.0


def 快过期照打(记录, 现在: float | None = None) -> bool:
    """离截止不到 4 天、场次还没打完：过期就白白浪费，连输也照打（用户 2026-12-18 决定）。"""
    剩余 = float(记录.get("截止") or 0) - (time.time() if 现在 is None else 现在)
    场次, 总场次 = 记录.get("场次"), 记录.get("总场次")
    打完 = 场次 is not None and 总场次 is not None and int(场次) >= int(总场次)
    return 0 < 剩余 <= 快过期照打秒 and not 打完


def 出战要求(上下文) -> tuple[int, bool]:
    """返回 (最少要几个王能上场, 是不是快过期)。读不到设置或记录时按最严的来。"""
    from 模块.学习 import 守门

    要求, 快过期 = 守门.排位要求王数, False
    try:
        设置 = _读取排位设置(上下文)
        保留 = getattr(设置, "排位部落战保留英雄数", None)
        if type(保留) is int and 保留 > 0:
            要求 = min(守门.排位要求王数, 保留)
        快过期 = 快过期照打(读取排位记录(getattr(上下文, "数据库", None)))
    except Exception:
        记录当前异常()
    return 要求, 快过期


def 熔断信息(记录, 现在: float | None = None):
    """兼容旧战果，未识别的战果不视为胜利。歇够半天或快过期就照打。"""
    from 模块.学习 import 守门

    if 快过期照打(记录):
        return ""
    星数 = 记录.get("解除后星数", 记录.get("最近星数", []))
    if 记录.get("熔断时间") or not 守门.排位历史检查(星数)["可开打"]:
        时间 = 记录.get("熔断时间") or 记录.get("上次战果时间")
        if 时间 and (time.time() if 现在 is None else 现在) - float(时间) >= 连输歇多久秒:
            return ""
        日期 = time.strftime("%Y-%m-%d %H:%M", time.localtime(时间)) if 时间 else "旧记录"
        return f"{日期} 连续 {守门.连续零星停手数} 场 0 星，排位先歇 {连输歇多久秒 / 3600:.0f} 小时"
    return ""


def 人工解除熔断(数据库):
    记录 = 读取排位记录(数据库)
    if not 熔断信息(记录):
        return False
    记录.update(熔断时间=None, 解除时间=time.time(), 解除后星数=[])
    日常公共.写入任务记录(数据库, 任务键, 记录)
    return True


def 检查是否可打排位(上下文, 模式页图像=None, *, 文字们=None) -> dict:
    """检查当前模式页是否允许受保护的排位报名或排位进攻。

    返回 {"动作": "无"|"报名"|"进攻", "坐标": (x,y)|None, "原因": str, "状态信息": dict|None}。
    默认开关均关闭；开启后仍严格受今日场次上限、连续 2 场 0 星熔断和禁氪护栏约束。
    """
    设置 = _读取排位设置(上下文)
    自动报名 = bool(getattr(设置, "是否自动报名排位赛", False))
    自动打 = bool(getattr(设置, "是否自动打排位赛", False))
    if not 自动报名 and not 自动打:
        return {"动作": "无", "坐标": None, "原因": "未开启自动排位", "状态信息": None}
    if time.monotonic() < float(getattr(上下文, "_排位没就绪到", 0.0) or 0.0):
        return {"动作": "无", "坐标": None, "原因": "刚看过，排位军队还没准备好", "状态信息": None}

    if 文字们 is None:
        if not callable(getattr(上下文, "获取OCR引擎", None)):
            return {"动作": "无", "坐标": None, "原因": "OCR 不可用", "状态信息": None}
        try:
            from 任务流程.日常.面板工具 import 截图 as _截图, 读文字 as _读文字

            图像 = 模式页图像 if 模式页图像 is not None else _截图(上下文)
            文字们 = _读文字(上下文, 图像, 排位卡区域)
        except Exception as 异常:
            return {"动作": "无", "坐标": None, "原因": f"排位卡读取失败：{异常}", "状态信息": None}

    全文 = "".join(文 for 文, _ in (文字们 or ()))
    if any(词 in 全文 for 词 in _排位高风险词):
        return {"动作": "无", "坐标": None, "原因": "排位区域出现高风险词，拒绝自动点击", "状态信息": None}

    结果 = 解析(文字们 or ())
    if 结果 is None:
        return {"动作": "无", "坐标": None, "原因": "未识别到排位卡", "状态信息": None}

    状态 = 结果["状态"]
    数据库 = getattr(上下文, "数据库", None)
    try:
        旧 = 读取排位记录(数据库)
    except Exception:
        return {"动作": "无", "坐标": None, "原因": "排位记录不可用，暂缓出击", "状态信息": 结果}

    原因 = 熔断信息(旧)
    if 原因:
        return {"动作": "无", "坐标": None, "原因": 原因, "需要提醒用户": True, "状态信息": 结果}
    if 状态 == "可报名" and 自动报名:
        上次报名 = float(旧.get("上次报名时间", 0.0) or 0.0)
        if time.time() - 上次报名 < 600.0:
            return {"动作": "无", "坐标": None, "原因": "10 分钟内已尝试报名排位，避免重复点击", "状态信息": 结果}
        坐标 = 查找排位按钮(文字们, ("参加锦标赛", "立即报名", "报名"))
        if 坐标 is None:
            return {"动作": "无", "坐标": None, "原因": "未定位到排位报名按钮", "状态信息": 结果}
        if 数据库 is not None:
            日常公共.写入任务记录(数据库, 任务键, {**旧, "状态": 状态, "上次报名时间": time.time()})
        return {"动作": "报名", "坐标": 坐标, "原因": "排位赛已开放报名", "状态信息": 结果}

    if 状态 == "可进攻" and 自动打:
        场次, 总场次 = 结果.get("场次"), 结果.get("总场次")
        if 场次 is not None and 总场次 is not None and 场次 >= 总场次:
            return {"动作": "无", "坐标": None, "原因": f"本周排位已打完（{场次}/{总场次}）", "状态信息": 结果}

        今日 = time.strftime("%Y-%m-%d")
        今日已打 = int(旧.get("今日已打", 0) or 0) if str(旧.get("今日日期", "")) == 今日 else 0
        每日上限 = max(1, min(30, int(getattr(设置, "排位赛每日最多场次", 12) or 12)))
        if 今日已打 >= 每日上限:
            return {
                "动作": "无",
                "坐标": None,
                "原因": f"今日排位已达上限（{今日已打}/{每日上限} 场）",
                "状态信息": 结果,
            }

        坐标 = 查找排位按钮(文字们, ("搜索对手", "进攻", "攻击"))
        if 坐标 is None:
            return {"动作": "无", "坐标": None, "原因": "未定位到排位搜索对手按钮", "状态信息": 结果}
        return {"动作": "进攻", "坐标": 坐标, "原因": "允许进入排位军队页，尚未确认出击", "状态信息": 结果}

    return {"动作": "无", "坐标": None, "原因": f"当前排位状态={状态}", "状态信息": 结果}


def 记录排位战果(上下文, 星数: int | None, 摧毁率: int | None) -> dict:
    """排位结算后写入今日计数、排位杯估算与连零星熔断历史。"""
    from 模块.学习 import 守门
    from 模块.学习.评估 import 排位杯数

    杯数 = 排位杯数(星数, 摧毁率)
    今日 = time.strftime("%Y-%m-%d")
    数据库 = getattr(上下文, "数据库", None)
    旧 = 读取排位记录(数据库) if 数据库 is not None else {}
    今日已打 = (int(旧.get("今日已打", 0) or 0) if str(旧.get("今日日期", "")) == 今日 else 0) + 1
    最近星数 = list(旧.get("最近星数") or [])
    if 星数 is not None:
        最近星数.append(int(星数))
        最近星数 = 最近星数[-20:]
    战果记录 = list(旧.get("战果记录") or [])
    战果记录.append({
        "时间": int(time.time()),
        "星数": 星数,
        "摧毁率": 摧毁率,
        "杯数": 杯数,
    })
    战果记录 = 战果记录[-30:]
    新记录 = {
        **旧,
        "今日日期": 今日,
        "今日已打": 今日已打,
        "最近星数": 最近星数,
        "战果记录": 战果记录,
        "上次战果时间": time.time(),
    }
    if "解除后星数" in 旧:
        新记录["解除后星数"] = (旧["解除后星数"] + ([] if 星数 is None else [int(星数)]))[-20:]
    已暂停 = bool(熔断信息(旧))
    if not 已暂停:      # 以前歇过、已经歇够的那次不算数，这场再输才重新开始歇
        新记录.pop("熔断时间", None)
    if 熔断信息(新记录):
        新记录["熔断时间"] = 新记录.get("熔断时间") or time.time()
    if 数据库 is not None:
        日常公共.写入任务记录(数据库, 任务键, 新记录)

    置状态 = getattr(上下文, "置脚本状态", None)
    if callable(置状态):
        星文本 = f"{星数}★" if 星数 is not None else "未知星数"
        摧文本 = f"{摧毁率}%" if 摧毁率 is not None else "未知摧毁率"
        杯文本 = f"（约 +{杯数} 排位杯）" if 杯数 is not None else ""
        置状态(f"[排位战果] {星文本} {摧文本}{杯文本}，今日已完成第 {今日已打} 场")
        if not 已暂停 and 新记录.get("熔断时间"):
            置状态(
                f"[排位守门] 已连续 {守门.连续零星停手数} 场 0 星，自动熔断暂停排位进攻，后续改回常规战"
            )
    return 新记录


def 该重看(记录, 现在: float | None = None) -> bool:
    """记着「已打完」「未开放」的那一周过了没有。没读到截止的，隔半天再看；刚去看过还是老样子的歇半小时。

    rc383：以前「已打完」不看截止，「未开放」到点了也不放行。仓库满着不打主世界时没人经过模式页，
    新的一周开了也一直记成打完。
    """
    现在 = time.time() if 现在 is None else 现在
    截止, 看过 = float(记录.get("截止") or 0.0), float(记录.get("时间") or 0.0)
    if 现在 - max(看过, float(记录.get("去重看") or 0.0)) < 最短间隔秒:
        return False
    return 现在 >= (截止 or 看过 + 没截止多久重看秒)


def 记去重看(数据库) -> None:
    日常公共.写入任务记录(数据库, 任务键, {**读取排位记录(数据库), "去重看": time.time()})


def 托管有待打排位(数据库, 设置) -> tuple[bool, str]:
    """供 24h 账号托管判断：即使主世界金水满仓，是否仍应进入模式页报名/出击排位赛。"""
    if 数据库 is None or 设置 is None:
        return False, "缺少数据库或设置"
    自动报名 = bool(getattr(设置, "是否自动报名排位赛", False))
    自动打 = bool(getattr(设置, "是否自动打排位赛", False))
    if not 自动报名 and not 自动打:
        return False, "未开启自动排位"
    try:
        旧 = 读取排位记录(数据库)
    except Exception:
        return False, "排位记录不可用，暂缓出击"
    原因 = 熔断信息(旧)
    if 原因:
        return False, 原因
    状态 = str(旧.get("状态") or "")
    打满 = 状态 == "可进攻" and 旧.get("场次") is not None and 旧.get("总场次") is not None and int(旧["场次"]) >= int(旧["总场次"])
    if (状态 in ("已打完", "未开放") or 打满) and 该重看(旧):
        return True, 重看话
    if 状态 == "已打完":
        return False, "本周排位已打完"
    if 状态 == "未开放":
        截止 = float(旧.get("截止", 0.0) or 0.0)
        if 截止 > time.time():
            return False, "排位战尚未开放"
    if 状态 == "可报名" and 自动报名:
        上次报名 = float(旧.get("上次报名时间", 0.0) or 0.0)
        if time.time() - 上次报名 >= 600.0:
            return True, "排位赛已开放报名"
    if 状态 == "可进攻" and 自动打:
        场次, 总场次 = 旧.get("场次"), 旧.get("总场次")
        if 场次 is not None and 总场次 is not None and int(场次) >= int(总场次):
            return False, f"本周排位已打完（{场次}/{总场次}）"
        今日 = time.strftime("%Y-%m-%d")
        今日已打 = int(旧.get("今日已打", 0) or 0) if str(旧.get("今日日期", "")) == 今日 else 0
        每日上限 = max(1, min(30, int(getattr(设置, "排位赛每日最多场次", 12) or 12)))
        if 今日已打 >= 每日上限:
            return False, f"今日排位已达上限（{今日已打}/{每日上限} 场）"
        return True, f"排位赛可进攻（今日已打 {今日已打}/{每日上限} 场）"
    return False, f"当前排位状态={状态 or '未读取'}"
