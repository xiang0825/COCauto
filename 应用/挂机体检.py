"""主世界会话体检。纯统计只消费事件和档案时间，不记原始消息或身份信息。"""
from __future__ import annotations

import bisect
import json
import math
import re
import sqlite3
import statistics
import time
from collections import Counter
from contextlib import closing
from pathlib import Path

from 数据库.日志轮转 import 备份文件名, 列出备份日志
from 应用.战报服务 import _战斗结果正则, _安全整数

阶段名 = ("结算", "回营完成", "战后稳定窗口", "开始进攻", "第一个对手", "识别防空", "结算")
_进度 = re.compile(r"(?:当前战斗摧毁率|战斗等待期间摧毁率进度)[:：]\s*(\d+)%")
_防空 = re.compile(r"识别到\s*\d+\s*座防空")
_停机原因 = (
    ("奖励选择候选超时", "战斗奖励没能及时确认"),
    ("启动稳定性检查失败", "重新登录后没能确认主页"),
    ("收到外部停止请求：无心跳", "程序长时间没有响应"),
    ("任务线程因图像异常退出", "截图失败"),
    ("停止机器人线程", "等待恢复超时"),
    ("页面恢复失败，已停止后续任务", "没能回到主页"),
    ("未处理异常：", "程序发生异常"),
    ("已保存异常退出现场", "程序意外退出"),
    ("已保存心跳超时现场", "程序长时间没有响应"),
)


def _事件(消息):
    文 = 消息.removeprefix("[警告] ").removeprefix("[错误] ")
    if 文.startswith("战斗结果："):
        命中 = _战斗结果正则.search(文)
        if 命中:
            return "结算", (_安全整数(命中["星数"]), _安全整数(命中["摧毁率"]))
    if 文.startswith(("回营完成", "战后稳定窗口", "开始进攻", "搜索次数[1]")):
        for 名 in 阶段名[1:4]:
            if 文.startswith(名):
                return 名, None
        return "第一个对手", None
    if _防空.match(文):
        return "识别防空", None
    if 命中 := _进度.match(文):
        return "进度", int(命中[1])
    if 文.startswith(("开始运行任务计划", "开始任务：启动游戏", "安全待命自动恢复：")):
        return "启动", None
    if 文.startswith(("已暂停", "手动暂停", "用户暂停", "界面暂停", "已继续", "手动停止", "用户停止")):
        return "人工", None
    if 文.startswith("收到外部停止请求：") and "无心跳" not in 文:
        return "人工", None
    if "本场资源净变化暂不记录" in 文 or "本场净变化暂不记录" in 文:
        return "资源未读到", None
    if 文.startswith("本场资源净变化："):
        return "收益", None
    if 文.startswith("主世界资源识别结果："):
        return "读资源", None
    if 文.startswith("战后轻量复核："):
        return "轻量复核", None
    if 文.startswith("检测登录情况"):
        return "完整登录", None
    if 文.startswith("游戏内") and "拉远视距" in 文:
        return "拉远", None
    if 文.startswith("主世界入口后双帧确认新版模式页"):
        return "模式页", None
    if 文.startswith("识别到军队配置页攻击按钮"):
        return "军队页", None
    for 片段, 原因 in _停机原因:
        if 片段 in 文:
            return "停机", 原因
    return None


def _概括(名称, 值):
    有序 = sorted(值)
    return {
        "名称": 名称, "样本": len(值),
        "中位秒": round(statistics.median(值), 2) if 值 else None,
        "平均秒": round(statistics.mean(值), 2) if 值 else None,
        "最慢10%起点秒": round(有序[math.ceil(len(值) * 0.9) - 1], 2) if 值 else None,
    }


def _有档案(时刻, 档案时间):
    序 = bisect.bisect_left(档案时间, 时刻 - 15)
    return 序 < len(档案时间) and 档案时间[序] <= 时刻 + 15


def _分析(事件, 结束, 档案时间):
    档案时间 = sorted(档案时间) if 档案时间 is not None else None
    阶段 = [[] for _ in range(6)]
    逐场, 停机, 可疑, 星数 = [], [], [], []
    细项 = Counter()
    待恢复 = None
    人工停止 = False
    上一步 = None
    一场 = {}
    最高 = 0
    最近结算 = None
    缺资源已记 = False
    回营候选 = []
    人工口径 = []
    for 时刻, 类型, 值 in 事件:
        if 类型 in ("启动", "人工", "停机"):
            if 类型 == "停机" and not 人工停止 and 待恢复 is None:
                待恢复 = {"停止": 时刻, "原因": 值, "恢复": None}
                停机.append(待恢复)
                if 最高 and 一场.get("识别防空") and 最近结算 is None:
                    可疑.append({"时间": 时刻, "类型": "结算缺失", "说明": f"已打到 {最高}%，停机前未见结算"})
            elif 类型 != "停机":
                if 待恢复 is not None:
                    待恢复["恢复"] = 时刻 if 类型 == "启动" else None
                    待恢复["秒数"] = round(时刻 - 待恢复["停止"], 2)
                    待恢复 = None
                人工停止 = 类型 == "人工"
            上一步, 一场, 最高, 最近结算 = None, {}, 0, None
            回营候选.clear()
            continue
        if 类型 == "进度":
            最高 = max(最高, 值)
            continue
        if 类型 == "资源未读到":
            if not 缺资源已记 and 最近结算 is not None:
                可疑.append({"时间": 最近结算, "类型": 类型, "说明": "战后资源没读全，收益漏记"})
                缺资源已记 = True
            continue
        if 类型 not in 阶段名:
            细项[类型] += 1
            continue
        人工停止 = False
        if 类型 == "回营完成":
            回营候选.append(时刻)
        if 类型 == "战后稳定窗口":
            # 保留“回营后下一条稳定窗口”口径，便于复核人工表的跨场误差。
            人工口径.extend(时刻 - t for t in 回营候选)
            回营候选.clear()
        if 类型 == "开始进攻":
            最高, 最近结算 = 0, None
        if 类型 == "结算":
            星, 毁 = 值
            if 星 is not None:
                星数.append(星)
            if 毁 is not None and 毁 < 最高:
                可疑.append({"时间": 时刻, "类型": "结算偏低", "说明": f"战斗中 {最高}%，结算 {毁}%"})
            if 档案时间 is not None and not _有档案(时刻, 档案时间):
                可疑.append({"时间": 时刻, "类型": "档案缺失", "说明": "有结算，附近没有战斗档案"})
            最高, 最近结算, 缺资源已记 = 0, 时刻, False
        序号 = 阶段名.index(类型)
        if 上一步 is not None and (上一步[0] + 1) % 6 == 序号:
            耗时 = 时刻 - 上一步[1]
            阶段[上一步[0]].append(耗时)
            一场[阶段名[上一步[0]] + "→" + 类型] = round(耗时, 2)
        if 类型 == "结算":
            逐场.append({**一场, "时间": 时刻, "星数": 星, "摧毁率": 毁})
            一场 = {}
        elif 类型 == "开始进攻" and "开始进攻" in 一场:
            一场 = {}
        一场[类型] = 时刻
        上一步 = 序号, 时刻
    if 待恢复 is not None:
        待恢复["秒数"] = round(max(0, 结束 - 待恢复["停止"]), 2)
    结论 = [_概括(f"{阶段名[i]}→{阶段名[i+1]}", 值) for i, 值 in enumerate(阶段)]
    停机秒数 = round(sum(项["秒数"] for 项 in 停机), 2)
    重点 = []
    if 停机:
        重点.append(f"缩短意外停机后的等待，合计 {停机秒数 / 60:.1f} 分钟")
    for 类名, 次数 in Counter(项["类型"] for 项 in 可疑).most_common():
        重点.append(f"复查{类名}的 {次数} 场")
    for 项 in sorted(结论[1:4], key=lambda 项: 项["平均秒"] or 0, reverse=True):
        if 项["样本"]:
            重点.append(f"检查{项['名称']}的等待，平均 {项['平均秒']:.1f} 秒")
    return {
        "场次": len(逐场), "平均星": round(statistics.mean(星数), 2) if 星数 else None,
        "阶段": 结论, "逐场": 逐场, "停机": 停机, "停机秒数": 停机秒数,
        "可疑": 可疑, "优先检查": 重点[:3], "环节次数": dict(细项),
        "人工口径": _概括("回营至下一次稳定窗口（含跨场）", 人工口径),
    }


def 统计(日志, *, 结束, 档案时间=None):
    """已按时间排序的 (时间戳, 消息) 序列，不需要数据库。"""
    事件 = ((ts, *项) for ts, 文 in 日志 if (项 := _事件(文)))
    return _分析(事件, 结束, 档案时间)


def _读行(路径):
    try:
        with 路径.open(encoding="utf8", errors="replace") as 文件:
            for 行 in 文件:
                try:
                    项 = json.loads(行)
                except ValueError:
                    continue
                if isinstance(项, dict):
                    yield 项
    except OSError:
        return


def 读取体检(数据库, 开始, 结束, 档案路径=None):
    """仅读取时间范围内的流程标记。按时间、日志编号和事件去重，兼容重复导出。"""
    from 数据库.任务数据库 import 任务数据库

    文件 = getattr(数据库, "文件路径", 数据库)
    if 文件 is None:
        文件 = 任务数据库.默认数据库路径()
    if not isinstance(文件, (str, Path)):
        return 统计([], 结束=结束)
    文件 = Path(文件)
    标记 = []

    def 收集(ts, 编号, 文):
        try:
            ts, 编号 = float(ts), int(编号 or 0)
        except (ValueError, TypeError, OverflowError):
            return
        if 开始 <= ts < 结束 and isinstance(文, str) and (项 := _事件(文)):
            标记.append((ts, 编号, *项))

    if 文件.is_file():
        with closing(sqlite3.connect(文件.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)) as 库:
            if 库.execute("SELECT 1 FROM sqlite_master WHERE name='任务日志'").fetchone():
                for 行 in 库.execute("SELECT 记录时间,记录ID,日志内容 FROM 任务日志 WHERE 记录时间>=? AND 记录时间<?",
                                     (开始, 结束)):
                    收集(*行)
    for 路径 in 列出备份日志(文件.with_name(备份文件名)):
        for 行 in _读行(路径):
            收集(行.get("ts", 行.get("记录时间")), 行.get("id"), 行.get("内容", 行.get("日志内容")))
    标记.sort(key=lambda 项: 项[:2])
    档案 = Path(档案路径) if 档案路径 else 文件.parent.parent / "数据集" / "战斗档案" / "战斗档案.jsonl"
    时间 = None
    if 档案.is_file():
        时间 = [项["时间"] for 项 in _读行(档案) if isinstance(项.get("时间"), (int, float))]
    事件 = ((ts, 类型, 值) for i, (ts, _, 类型, 值) in enumerate(标记) if not i or 标记[i - 1] != 标记[i])
    return _分析(事件, 结束, 时间)


def 摘要(结果):
    星 = 结果["平均星"]
    星文字 = f"平均 {星:.2f} 星" if 星 is not None else "暂无星数"
    return (f"打了 {结果['场次']} 场，{星文字}，意外停机 {len(结果['停机'])} 次，"
            f"等待 {结果['停机秒数'] / 60:.1f} 分钟")


def 报告文字(结果):
    行 = [摘要(结果)]
    for 项 in 结果["阶段"] + [结果["人工口径"]]:
        if 项["样本"]:
            行.append(f"{项['名称']}  {项['样本']} 次  中位 {项['中位秒']:.1f} 秒  "
                     f"平均 {项['平均秒']:.1f} 秒  最慢一成 ≥ {项['最慢10%起点秒']:.1f} 秒")
    for 项 in 结果["停机"]:
        恢复 = 时间文字(项["恢复"]) if 项["恢复"] else "未见恢复"
        行.append(f"{时间文字(项['停止'])} {项['原因']}，{恢复}，等待 {项['秒数']/60:.1f} 分钟")
    for 项 in 结果["可疑"]:
        行.append(f"{时间文字(项['时间'])} {项['说明']}")
    行.extend(f"建议 {建议}" for 建议 in 结果["优先检查"])
    return "\n".join(行)


def 时间文字(ts):
    return time.strftime("%m-%d %H:%M:%S", time.localtime(ts))
