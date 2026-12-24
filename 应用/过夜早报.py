"""过夜挂机早报汇总服务（纯只读聚合 + 轻量按日落盘）。

聚合过夜运行看板、主世界战报、夜世界 2.0 战绩、主/夜刷墙块数、
待命/停机/重启次数与关键告警摘要，输出结构化 dict 与精炼 6–10 行中文早报。
落盘路径为程序数据目录下的 ``早报/morning_report_YYYY-MM-DD.md``，
仅写入或按日覆盖当日文件，绝不删除任何历史早报文件。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import re
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from 应用.战报服务 import 战报服务, 夜世界战绩汇总, _解析JSON字典, _夜世界战绩正则
from 数据库.任务数据库 import 任务数据库
from 工具包.运行路径 import 解析数据子路径

早报状态类型 = "过夜早报"
早报目录名 = "早报"
晨间自动生成小时 = 7
晨间自动生成分钟 = 30

_主世界刷墙日志正则 = re.compile(r"城墙升级已提交")
_夜世界刷墙日志正则 = re.compile(r"夜世界满仓刷墙已成功升级第\s*\d+\s*块城墙")
_待命日志正则 = re.compile(r"进入只读安全待命|任务已进入安全待命")
_停机日志正则 = re.compile(
    r"停止机器人线程|任务线程退出|任务线程因图像异常退出|页面恢复失败，已停止后续任务|"
    r"因宿主机内存保护结束待命|资源已达到目标，按设置退出任务"
)
_重启日志正则 = re.compile(r"尝试一次安全重启游戏应用|安全待命断线重连第|安全拉起游戏应用")
_关键告警正则 = re.compile(r"\[严重\]|\[错误\]|\[待命告警\]|宝石保护|内存保护|页面恢复失败")


def _格式化资源量(值: float | int | None) -> str:
    from 数据库.今日统计 import 大数

    return 大数(int(值 or 0))


def _格式化百分比(值: float | None, 小数位: int = 1) -> str:
    if 值 is None:
        return "待统计"
    return f"{float(值):.{小数位}f}%"


def _格式化星数(值: float | None) -> str:
    if 值 is None:
        return "待统计"
    return f"{float(值):.2f}★"


@dataclass(frozen=True)
class 过夜早报结果:
    日期: str
    生成时间: float
    窗口小时: float
    起始时间: float
    截止时间: float
    过夜看板: dict[str, Any]
    主世界: dict[str, Any]
    夜世界: dict[str, Any]
    刷墙: dict[str, int]
    停机次数: int
    重启次数: int
    关键告警: tuple[str, ...]
    触发原因: str = ""
    文本: str = ""
    体检: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "日期": self.日期,
            "生成时间": self.生成时间,
            "窗口小时": self.窗口小时,
            "起始时间": self.起始时间,
            "截止时间": self.截止时间,
            "过夜看板": dict(self.过夜看板),
            "主世界": dict(self.主世界),
            "夜世界": dict(self.夜世界),
            "刷墙": dict(self.刷墙),
            "停机次数": self.停机次数,
            "重启次数": self.重启次数,
            "关键告警": list(self.关键告警),
            "触发原因": self.触发原因,
            "文本": self.文本,
            "体检": self.体检,
        }

    def 生成Markdown(self) -> str:
        标题时间 = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.生成时间))
        行列表 = [
            f"# COCauto 过夜挂机早报（{self.日期}）",
            "",
            f"> 生成时间：{标题时间}｜统计窗口：最近 {self.窗口小时:g} 小时"
            + (f"｜触发：{self.触发原因}" if self.触发原因 else ""),
            "",
            "## 早报摘要",
            "",
            "```text",
            self.文本,
            "```",
            "",
            "## 结构化指标",
            "",
            f"- 主世界场次：{self.主世界.get('总场次', 0)}（胜率 {_格式化百分比(self.主世界.get('胜率'))}）",
            f"- 主世界每小时均值：金币 {_格式化资源量(self.主世界.get('每小时金币'))}/h，"
            f"圣水 {_格式化资源量(self.主世界.get('每小时圣水'))}/h，"
            f"黑油 {_格式化资源量(self.主世界.get('每小时黑油'))}/h",
            f"- 夜世界 2.0：{self.夜世界.get('完成场次', 0)} 场，"
            f"均星 {_格式化星数(self.夜世界.get('平均星数'))}，"
            f"均摧毁 {_格式化百分比(self.夜世界.get('平均摧毁率'))}，"
            f"≥3★ 占比 {_格式化百分比(self.夜世界.get('三星期望达成率'))}",
            f"- 刷墙块数：主世界 {self.刷墙.get('主世界', 0)} 块 / 夜世界 {self.刷墙.get('夜世界', 0)} 块",
            f"- 待命/停机/重启：待命 {self.过夜看板.get('待命次数', 0)} 次 / "
            f"停机 {self.停机次数} 次 / 重启重连 {self.重启次数} 次",
            "",
        ]
        if self.体检:
            行列表.extend(["## 挂机体检", "", self.体检, ""])
        return "\n".join(行列表)


def _构造早报文本(
    *,
    日期: str,
    起始时间: float,
    截止时间: float,
    窗口小时: float,
    过夜看板: dict[str, Any],
    主世界: dict[str, Any],
    夜世界: dict[str, Any],
    刷墙: dict[str, int],
    停机次数: int,
    重启次数: int,
    关键告警: tuple[str, ...],
    各号: list[str] | None = None,
) -> str:
    起点 = time.strftime("%H:%M", time.localtime(起始时间))
    终点 = time.strftime("%H:%M", time.localtime(截止时间))
    告警文本 = "；".join(关键告警[:3]) if 关键告警 else "无"
    行列表 = [
        f"【过夜早报 {日期}】窗口 {起点}~{终点}（{窗口小时:g}h）",
        (
            f"主世界：{主世界.get('总场次', 0)} 场（胜率 {_格式化百分比(主世界.get('胜率'))}｜"
            f"均摧毁 {_格式化百分比(主世界.get('平均摧毁率'))}）｜"
            f"时均 金 {_格式化资源量(主世界.get('每小时金币'))} / "
            f"水 {_格式化资源量(主世界.get('每小时圣水'))} / "
            f"黑 {_格式化资源量(主世界.get('每小时黑油'))}"
        ),
        *(各号 or []),
        (
            f"夜世界2.0：{夜世界.get('完成场次', 0)} 场｜"
            f"均星 {_格式化星数(夜世界.get('平均星数'))}｜"
            f"均摧毁 {_格式化百分比(夜世界.get('平均摧毁率'))}｜"
            f"≥3★ 占比 {_格式化百分比(夜世界.get('三星期望达成率'))}"
        ),
        (
            f"刷墙块数：主世界 {刷墙.get('主世界', 0)} 块 · "
            f"夜世界 {刷墙.get('夜世界', 0)} 块（合计 {刷墙.get('合计', 0)} 块）"
        ),
        (
            f"运行稳定：待命 {过夜看板.get('待命次数', 0)} 次 · "
            f"停机 {停机次数} 次 · 重启/重连 {重启次数} 次 · "
            f"恢复额度 {过夜看板.get('恢复已用', 0)}/{过夜看板.get('恢复上限', 5)}"
        ),
        (
            f"识别与下兵：OCR 失败率 {float(过夜看板.get('OCR失败率', 0.0) or 0.0):.1f}% · "
            f"平均下兵 {float(过夜看板.get('平均下兵耗时秒', 0.0) or 0.0):.1f}s"
        ),
        f"关键告警：{告警文本}",
    ]
    if 夜世界.get("部署样本"):
        行列表.append(
            f"夜世界投放 {夜世界['部署样本']} 场，兵卡未用完 {夜世界['兵卡未用完']} 场，"
            f"英雄未下场 {夜世界['英雄未下场']} 场，兵卡和英雄均下完仍仅 0～1 星 {夜世界['投完仍低星']} 场"
        )
        if 夜世界["首卡方向"]:
            行列表.append("投完场次按首张用完的兵卡方向统计，" + "、".join(
                f"{名} {项['场次']} 场均 {项['均星']} 星" for 名, 项 in 夜世界["首卡方向"].items()
            ))
    return "\n".join(行列表)


def 各号战绩(战斗们, 收益们, 起始时间: float, 截止时间: float) -> list[str]:
    """这段时间不止一个号在跑，就把主世界的数字按号拆开写。只有一个号返回空。"""
    from 模块 import 多账号隔离

    归, 表 = 多账号隔离.归属(), {}
    for 项 in 战斗们:
        if 起始时间 <= 项.时间戳 < 截止时间:
            表.setdefault(归(项.时间戳), ([], []))[0].append(项)
    for 项 in 收益们:
        if 起始时间 <= 项.时间戳 < 截止时间:
            表.setdefault(归(项.时间戳), ([], []))[1].append(项)
    if len(表) < 2:
        return []
    槽们 = {槽["槽键"]: 槽 for 槽 in 多账号隔离.列出全部账号槽()}
    行们 = []
    for 键, (打的, 得的) in 表.items():
        胜, 负 = (sum(项.结果 == 样 for 项 in 打的) for 样 in ("胜利", "失败"))
        行们.append(f"　其中 {多账号隔离.称呼(槽们.get(键))}：{len(打的)} 场（胜率 {_格式化百分比(胜 / (胜 + 负) * 100 if 胜 + 负 else None)}）｜"
                  f"抢到 金 {_格式化资源量(sum(项.金币 for 项 in 得的))} / 水 {_格式化资源量(sum(项.圣水 for 项 in 得的))}")
    return 行们


def 各号防守(现在: float) -> list[str]:
    """每个号这两天被打成怎样；没人来打的号不写。"""
    from 模块 import 多账号隔离
    from 模块.学习 import 防守档案

    try:
        槽们, 出 = 多账号隔离.列出全部账号槽(), []
        for 槽 in 槽们:
            if 行们 := 防守档案.几行话(防守档案.读取(账号=槽["槽键"]), 现在):
                出.append("- " + (f"{多账号隔离.称呼(槽)}：" if len(槽们) > 1 else "") + "；".join(行们))
        return 出
    except (KeyError, OSError, TypeError, ValueError):
        return []


def 夜世界投放复盘(日志行):
    """按本场第一张确认用尽的兵卡方向分组。未知或漏兵场次不参与方向对比。"""
    有效 = 未用完 = 英雄未下 = 低星 = 方向未知 = 0
    分组 = {}
    方位 = ("左", "上", "右", "左下", "右下")
    for _, 文 in 日志行:
        文 = str(文 or "")
        成绩 = _夜世界战绩正则.search(文)
        if not 成绩 or not re.fullmatch("[0-6]", 成绩["星数"]):
            continue
        部署 = re.search(r"用完兵卡(\d+)/(\d+)，英雄([01])，首卡方向([0-4]|未知)；", 文)
        if not 部署:
            continue
        用完, 总数, 英雄, 方向 = 部署.groups()
        if int(总数) == 0 or int(用完) > int(总数):
            continue
        有效 += 1
        未用完 += int(用完) < int(总数)
        英雄未下 += 英雄 == "0"
        if int(用完) < int(总数) or 英雄 == "0":
            continue
        星 = int(成绩["星数"])
        低星 += 星 <= 1
        if 方向 == "未知":
            方向未知 += 1
        else:
            分组.setdefault(int(方向), []).append(星)
    if not 有效:
        return {}
    return {
        "部署样本": 有效, "兵卡未用完": 未用完, "英雄未下场": 英雄未下,
        "投完仍低星": 低星, "投完方向未知": 方向未知,
        "首卡方向": {方位[i]: {"场次": len(星), "均星": round(sum(星) / len(星), 2)}
                  for i, 星 in sorted(分组.items())},
    }


def 生成过夜早报(
    数据库: 任务数据库 | str | Path | None,
    *,
    窗口小时: float = 12,
    现在: float | None = None,
    触发原因: str = "",
) -> 过夜早报结果:
    """只读聚合过夜挂机指标并生成结构化早报与精炼中文摘要。"""
    当前时间 = float(现在 if 现在 is not None else time.time())
    有效窗口 = max(1.0, float(窗口小时 or 12.0))
    起始时间 = 当前时间 - 有效窗口 * 3600.0
    日期 = time.strftime("%Y-%m-%d", time.localtime(当前时间))

    服务 = 战报服务(数据库)

    # 1. 主世界战报（窗口内只读聚合）
    日志行, 状态行, 学习行 = 服务._读取原始数据(起始时间, 当前时间)
    日志战斗, 日志收益, 搜敌轮次 = 服务._解析日志(日志行)
    状态战斗, 状态收益 = 服务._解析状态(状态行, 学习行, 起始时间, 当前时间)
    全部战斗, 全部收益 = 服务._合并战斗与收益(日志战斗, 日志收益, 状态战斗, 状态收益)
    主汇总, _ = 服务._汇总单日(日期, 起始时间, 当前时间, 全部战斗, 全部收益, 搜敌轮次)
    主世界字典 = 主汇总.to_dict()

    # 2. 夜世界 2.0 战绩（复用第 10 项）
    夜汇总: 夜世界战绩汇总 = 服务.获取夜世界战绩(
        起始时间=起始时间,
        截止时间=当前时间,
        当前时间=当前时间,
    )
    夜世界字典 = 夜汇总.to_dict()
    夜世界字典.update(夜世界投放复盘(日志行))

    # 3. 过夜运行看板 + 刷墙记录 + 停机/重启/告警
    看板数据: dict[str, Any] = {
        "待命次数": 0,
        "恢复已用": 0,
        "恢复上限": 5,
        "恢复剩余": 5,
        "OCR失败率": 0.0,
        "平均下兵耗时秒": 0.0,
    }
    状态主墙数 = 0
    状态夜墙数 = 0

    conn_or_cm = 服务._只读连接()
    if conn_or_cm is not None:
        def _读附加(conn: sqlite3.Connection):
            nonlocal 状态主墙数, 状态夜墙数
            try:
                行 = conn.execute(
                    """SELECT 状态值 FROM 运行时状态
                       WHERE 状态类型 = '过夜运行看板'
                       ORDER BY 记录ID DESC LIMIT 1"""
                ).fetchone()
                if 行:
                    解析 = _解析JSON字典(行[0])
                    if 解析:
                        看板数据["待命次数"] = int(解析.get("待命次数", 0) or 0)
                        看板数据["恢复已用"] = int(解析.get("恢复已用", 0) or 0)
                        看板数据["恢复上限"] = int(解析.get("恢复上限", 5) or 5)
                        看板数据["恢复剩余"] = int(
                            解析.get("恢复剩余", max(0, 看板数据["恢复上限"] - 看板数据["恢复已用"])) or 0
                        )
                        看板数据["OCR失败率"] = round(float(解析.get("OCR失败率", 0.0) or 0.0), 1)
                        看板数据["平均下兵耗时秒"] = round(float(解析.get("平均下兵耗时秒", 0.0) or 0.0), 1)
            except sqlite3.Error:
                pass
            try:
                行 = conn.execute(
                    """SELECT COUNT(*) FROM 运行时状态
                       WHERE 状态类型 = '城墙升级记录' AND 状态值 != '{}'
                         AND 记录时间 >= ? AND 记录时间 <= ?""",
                    (起始时间, 当前时间),
                ).fetchone()
                if 行:
                    状态主墙数 = int(行[0] or 0)
            except sqlite3.Error:
                pass
            try:
                行 = conn.execute(
                    """SELECT COUNT(*) FROM 运行时状态
                       WHERE 状态类型 = '夜世界城墙升级记录' AND 状态值 != '{}'
                         AND 记录时间 >= ? AND 记录时间 <= ?""",
                    (起始时间, 当前时间),
                ).fetchone()
                if 行:
                    状态夜墙数 = int(行[0] or 0)
            except sqlite3.Error:
                pass

        if hasattr(conn_or_cm, "__enter__"):
            with conn_or_cm as conn:
                _读附加(conn)
        else:
            try:
                _读附加(conn_or_cm)
            finally:
                conn_or_cm.close()

    日志主墙数 = 0
    日志夜墙数 = 0
    日志待命数 = 0
    停机次数 = 0
    重启次数 = 0
    告警列表: list[str] = []
    已见告警: set[str] = set()

    拉起时刻 = None
    for _ts, 内容 in 日志行:
        文本 = str(内容 or "").strip()
        if not 文本:
            continue
        if _主世界刷墙日志正则.search(文本):
            日志主墙数 += 1
        if _夜世界刷墙日志正则.search(文本):
            日志夜墙数 += 1
        if _待命日志正则.search(文本):
            日志待命数 += 1
        if _停机日志正则.search(文本):
            停机次数 += 1
        if _重启日志正则.search(文本):
            # 同一次待命超时，先置状态“安全拉起”，紧接着记录“安全重启”。
            if "安全待命超时：尝试一次安全重启游戏应用" in 文本 and (
                拉起时刻 is not None and 0 <= _ts - 拉起时刻 <= 5
            ):
                拉起时刻 = None
            else:
                重启次数 += 1
                拉起时刻 = _ts if "尝试一次安全拉起游戏应用" in 文本 else None
        if _关键告警正则.search(文本):
            精简 = 文本[:80]
            if 精简 not in 已见告警:
                已见告警.add(精简)
                告警列表.append(精简)

    看板数据["待命次数"] = max(int(看板数据.get("待命次数", 0) or 0), 日志待命数)
    主墙块数 = max(状态主墙数, 日志主墙数)
    夜墙块数 = max(状态夜墙数, 日志夜墙数)
    刷墙字典 = {
        "主世界": 主墙块数,
        "夜世界": 夜墙块数,
        "合计": 主墙块数 + 夜墙块数,
    }
    关键告警 = tuple(告警列表[-5:])

    文本 = _构造早报文本(
        日期=日期,
        起始时间=起始时间,
        截止时间=当前时间,
        窗口小时=有效窗口,
        过夜看板=看板数据,
        主世界=主世界字典,
        夜世界=夜世界字典,
        刷墙=刷墙字典,
        停机次数=停机次数,
        重启次数=重启次数,
        关键告警=关键告警,
        各号=各号战绩(全部战斗, 全部收益, 起始时间, 当前时间),
    )
    try:
        设置对象 = 数据库.获取设置() if hasattr(数据库, "获取设置") else None
        if getattr(设置对象, "是否启用本地模型辅助", False) and getattr(设置对象, "本地模型托管参谋", True):
            from 模块 import 本地模型助手

            总评 = 本地模型助手.生成早报总评(
                设置对象,
                {
                    "窗口小时": 有效窗口,
                    "主世界": {"场次": 主世界字典.get("总场次", 0), "胜率": 主世界字典.get("胜率"), "均摧毁": 主世界字典.get("平均摧毁率")},
                    "夜世界": {"场次": 夜世界字典.get("完成场次", 0), "均星": 夜世界字典.get("平均星数")},
                    "刷墙合计": 刷墙字典.get("合计", 0),
                    "待命次数": 看板数据.get("待命次数", 0),
                    "停机次数":停机次数,
                    "告警": list(关键告警[:3]),
                },
            )
            if 总评:
                文本 = f"{文本}\nAI 过夜总评：{总评}"
    except Exception:
        pass

    from 应用.挂机体检 import 摘要, 读取体检, 巡检复盘, 巡检提示

    体检 = 读取体检(数据库, 起始时间, 当前时间)
    体检文本 = 摘要(体检)
    from 模块 import 停摆检查, 灵活参谋

    参谋 = 灵活参谋.读库摘要(数据库, 起始时间, 当前时间)
    if 参谋:
        体检文本 = f"{参谋}\n\n{体检文本}"
    from 模块 import 大脑

    排过 = 大脑.读库摘要(数据库, 起始时间, 当前时间)
    if 排过:
        体检文本 = f"{排过}\n\n{体检文本}"
    停摆 = 停摆检查.读库摘要(数据库, 当前时间)
    if 停摆:
        体检文本 = f"{停摆}\n\n{体检文本}"
    if 守 := 各号防守(当前时间):
        体检文本 += "\n\n别人来打我们\n" + "\n".join(守)
    if 体检["优先检查"]:
        体检文本 += "\n\n" + "\n".join("- " + 建议 for 建议 in 体检["优先检查"])
    # 只使用当前账号数据库同一数据目录的巡检文件，避免串号。
    路径 = getattr(数据库, "文件路径", 数据库)
    if 路径 is None:
        路径 = 任务数据库.默认数据库路径()
    if isinstance(路径, (str, Path)) and Path(路径).parent.name == "数据库":
        文件 = Path(路径).parent.parent / "托管巡检" / "巡检记录.jsonl"
        提示 = 巡检提示(巡检复盘(文件, 起始时间, 当前时间)[:3])
        if 提示:
            体检文本 += "\n\n托管巡检记录（按事项汇总）\n" + "\n".join(提示)
    return 过夜早报结果(
        日期=日期,
        生成时间=当前时间,
        窗口小时=有效窗口,
        起始时间=起始时间,
        截止时间=当前时间,
        过夜看板=看板数据,
        主世界=主世界字典,
        夜世界=夜世界字典,
        刷墙=刷墙字典,
        停机次数=停机次数,
        重启次数=重启次数,
        关键告警=关键告警,
        触发原因=str(触发原因 or ""),
        文本=文本,
        体检=体检文本,
    )


_非法路径字符正则 = re.compile(r'[\\/:*?"<>|\s]+')


def 规范化早报去重分组(触发原因: str | None, 去重分组: str | None = None) -> str:
    """区分不同触发来源的按日去重名额，避免凌晨自动休息占掉 07:30 晨间早报。"""
    显式 = str(去重分组 or "").strip()
    if 显式:
        return 显式
    文本 = str(触发原因 or "").strip()
    if "晨间" in 文本:
        return "晨间定时"
    if "自动休息" in 文本:
        return "自动休息"
    if "自然停止" in 文本:
        return "自然停止"
    return 文本 or "默认"


def 早报文件路径(
    日期: str,
    *,
    数据根目录: str | Path | None = None,
) -> Path:
    return 解析数据子路径(
        早报目录名,
        f"morning_report_{日期}.md",
        默认基准=数据根目录,
        创建父目录=False,
    )


def 保存过夜早报文件(
    早报: 过夜早报结果,
    数据根目录: str | Path | None = None,
    *,
    存在时跳过: bool = False,
) -> Path:
    """将当日早报独占写入 ``早报/morning_report_YYYY-MM-DD.md``，绝不覆盖或删除任何已有文件。"""
    基础路径 = 早报文件路径(早报.日期, 数据根目录=数据根目录)
    基础路径.parent.mkdir(parents=True, exist_ok=True)
    内容 = 早报.生成Markdown()

    try:
        with open(基础路径, "x", encoding="utf-8") as f:
            f.write(内容)
        return 基础路径
    except FileExistsError:
        if 存在时跳过:
            return 基础路径

    序号 = 2
    while True:
        候选路径 = 基础路径.with_name(f"{基础路径.stem}_{序号}{基础路径.suffix}")
        try:
            with open(候选路径, "x", encoding="utf-8") as f:
                f.write(内容)
            return 候选路径
        except FileExistsError:
            序号 += 1


def 落盘过夜早报(
    数据库: 任务数据库 | str | Path | None,
    *,
    窗口小时: float = 12,
    现在: float | None = None,
    触发原因: str = "",
    数据根目录: str | Path | None = None,
    写入状态: bool = True,
    存在时跳过: bool = False,
    去重分组: str | None = None,
) -> tuple[过夜早报结果, Path | None]:
    """生成早报并写入运行时状态与按日 Markdown 文件（绝不覆盖或删除任何已有早报文件）。"""
    结果 = 生成过夜早报(
        数据库,
        窗口小时=窗口小时,
        现在=现在,
        触发原因=触发原因,
    )
    if 写入状态 and 数据库 is not None:
        更新状态 = getattr(数据库, "更新状态", None)
        if callable(更新状态):
            try:
                状态字典 = 结果.to_dict()
                分组 = 规范化早报去重分组(触发原因, 去重分组)
                按分组日期: dict[str, str] = {}
                获取状态 = getattr(数据库, "获取最新完整状态", None)
                if callable(获取状态):
                    try:
                        最新 = 获取状态()
                        旧早报 = getattr(最新, "状态数据", {}).get(早报状态类型)
                        if isinstance(旧早报, dict):
                            旧分组映射 = 旧早报.get("按分组已落盘日期")
                            if isinstance(旧分组映射, dict):
                                按分组日期.update(
                                    {str(k): str(v) for k, v in 旧分组映射.items() if v}
                                )
                            elif 旧早报.get("日期"):
                                旧分组 = 规范化早报去重分组(旧早报.get("触发原因"))
                                按分组日期[旧分组] = str(旧早报.get("日期"))
                    except Exception:
                        记录当前异常()
                按分组日期[分组] = 结果.日期
                状态字典["去重分组"] = 分组
                状态字典["按分组已落盘日期"] = 按分组日期
                更新状态(早报状态类型, 状态字典)
            except Exception:
                记录当前异常()
    落盘路径: Path | None = None
    try:
        落盘路径 = 保存过夜早报文件(
            结果,
            数据根目录=数据根目录,
            存在时跳过=存在时跳过,
        )
    except Exception:
        记录当前异常()
        落盘路径 = None
    return 结果, 落盘路径


def 是否到达晨间早报时间(现在: float | None = None) -> bool:
    当前 = datetime.fromtimestamp(time.time() if 现在 is None else float(现在))
    return (当前.hour, 当前.minute) >= (晨间自动生成小时, 晨间自动生成分钟)


def 格式化早报摘要行(早报数据: dict | None) -> str:
    """供运行页展示的一行轻量早报摘要（无数据时优雅降级）。"""
    信息 = 早报数据 if isinstance(早报数据, dict) else {}
    日期 = str(信息.get("日期") or "").strip()
    if not 日期:
        return "过夜早报：暂无记录"
    主世界 = 信息.get("主世界") if isinstance(信息.get("主世界"), dict) else {}
    夜世界 = 信息.get("夜世界") if isinstance(信息.get("夜世界"), dict) else {}
    刷墙 = 信息.get("刷墙") if isinstance(信息.get("刷墙"), dict) else {}
    看板 = 信息.get("过夜看板") if isinstance(信息.get("过夜看板"), dict) else {}
    主场次 = int(主世界.get("总场次", 0) or 0)
    夜场次 = int(夜世界.get("完成场次", 0) or 0)
    墙合计 = int(刷墙.get("合计", 0) or 0)
    待命 = int(看板.get("待命次数", 0) or 0)
    停机 = int(信息.get("停机次数", 0) or 0)
    return (
        f"过夜早报({日期})：主 {主场次} 场({_格式化资源量(主世界.get('每小时金币'))}金/h) · "
        f"夜 {夜场次} 场(均{_格式化星数(夜世界.get('平均星数'))}) · "
        f"刷墙 {墙合计} 块 · 待命 {待命} / 停机 {停机}"
    )
