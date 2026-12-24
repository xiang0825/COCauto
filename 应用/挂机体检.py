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
from 应用.战报文本 import 安全整数 as _安全整数, 战斗结果正则 as _战斗结果正则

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


_提交 = re.compile(r"^(?:战斗结果[：:]|夜世界战绩：本次|夜世界满仓刷墙已成功升级第\s*\d+\s*块城墙|已完成建筑升级|城墙升级(?:确认)?已提交|实验室不闲：已提交研究|已提交研究|英雄升级已提交|建筑升级已提交)")
_数字 = re.compile(r"\d+(?:[.,]\d+)*")


def _归类(文):
    if any(词 in 文 for 词 in ("#", "玩家", "部落", "对手", "账号", "标签", "昵称", "名字", "路径", "/Users/")):
        return "含身份或路径的日志"
    return _数字.sub("", 文).strip()[:55]


def _检查空转(日志, 阈值):
    """按可见活动计时，不把关机、日志缺口、人工暂停或安全待命算作空转。"""
    空转, 反复 = [], []
    起点 = 上次 = None
    暂停 = False
    次数 = Counter()
    尝试 = {}

    def 收尾(止):
        nonlocal 起点
        if 起点 is not None and 止 - 起点 >= 阈值 and 次数:
            空转.append({"开始": 起点, "结束": 止, "秒数": round(止-起点, 2), "高频": 次数.most_common(3)})
        起点 = None
        次数.clear()

    def 结束尝试(名):
        首, 末, 数 = 尝试.pop(名)
        if 末 - 首 >= 阈值 and 数 >= 3:
            反复.append({"名称": 名, "开始": 首, "结束": 末, "秒数": round(末-首, 2), "次数": 数})

    for ts, 消息, 事件 in 日志:
        文 = 消息.removeprefix("[警告] ").removeprefix("[错误] ")
        类型 = 事件[0] if 事件 else None
        新会话 = 文.startswith("开始运行任务计划")
        if 上次 is not None and (ts - 上次 > 阈值 or 新会话):
            收尾(上次)
            for 目标 in list(尝试):
                结束尝试(目标)
        上次 = ts
        if 文.startswith(("城墙升级已提交", "城墙升级确认已提交")) and "刷墙" in 尝试:
            结束尝试("刷墙")
        if 文.startswith("开始刷一块墙"):
            名 = "刷墙"
        elif 文.startswith("安全待命自动关闭残余面板") and "建造菜单" in 文:
            名 = "关闭建造菜单"
        else:
            名 = None
        if 名:
            if 名 in 尝试 and ts - 尝试[名][1] > 600:
                结束尝试(名)
            首, _, 数 = 尝试.get(名, (ts, ts, 0))
            尝试[名] = 首, ts, 数 + 1
        if 类型 == "启动" or 文.startswith("已继续"):
            暂停 = False
        elif 类型 in ("人工", "停机") or 文.startswith(("任务已进入安全待命", "进入安全待命", "安全待命仍在运行")):
            暂停 = True
        if 暂停 or _提交.match(文):
            收尾(ts)
            if not 暂停:
                起点 = ts
            continue
        if 起点 is None:
            起点 = ts
        if 类型 != "启动":
            次数[_归类(文)] += 1
    if 上次 is not None:
        收尾(上次)
    for 名 in list(尝试):
        结束尝试(名)
    return 空转, 反复


def 统计(日志, *, 结束, 档案时间=None, 空转分钟=30):
    """已按时间排序的 (时间戳, 消息) 序列，不需要数据库。"""
    记录 = [(ts, 文, _事件(文)) for ts, 文 in 日志 if ts <= 结束]
    事件 = ((ts, *项) for ts, _, 项 in 记录 if 项)
    结果 = _分析(事件, 结束, 档案时间)
    结果["空转"], 结果["反复失败"] = _检查空转(记录, 空转分钟 * 60)
    return 结果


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


def 读取体检(数据库, 开始, 结束, 档案路径=None, *, 空转分钟=30):
    """仅读取时间范围内的日志。按时间、日志编号和事件去重，兼容重复导出。"""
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
        if 开始 <= ts < 结束 and isinstance(文, str):
            标记.append((ts, 编号, 文))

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
    日志 = ((ts, 文) for i, (ts, _, 文) in enumerate(标记) if not i or 标记[i-1] != 标记[i])
    return 统计(日志, 结束=结束, 档案时间=时间, 空转分钟=空转分钟)


def 摘要(结果):
    星 = 结果["平均星"]
    星文字 = f"平均 {星:.2f} 星" if 星 is not None else "暂无星数"
    文本 = (f"打了 {结果['场次']} 场，{星文字}，意外停机 {len(结果['停机'])} 次，"
            f"等待 {结果['停机秒数'] / 60:.1f} 分钟")


    for 项 in 结果.get("空转", []) + 结果.get("反复失败", []):
        类 = "空转" if "高频" in 项 else f"反复{项['名称']} {项['次数']} 次"
        文本 += f"\n{类} {时间文字(项['开始'])} 至 {时间文字(项['结束'])}，{项['秒数']/60:.1f} 分钟"
        if "高频" in 项:
            文本 += "，高频日志 " + "、".join(f"{文}（{数}次）" for 文, 数 in 项["高频"])
    return 文本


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


def 巡检复盘(文件: Path, 开始: float, 结束: float) -> list[dict]:
    """按事项统计异常事件。只输出内置名称和计数，不带账号、原始消息或截图路径。"""
    from 模块.停摆检查 import 监视表
    from 模块.托管决策脑 import 事项中文名表

    名称 = {**事项中文名表, **{键: 值[0] for 键, 值 in 监视表.items()}}
    计数 = {}
    for 项 in _读行(文件):
        时刻 = 项.get("时间戳")
        键 = 项.get("任务键")
        if type(时刻) not in (int, float) or not 开始 <= 时刻 < 结束:
            continue
        if not isinstance(键, str) or 键 not in 名称:
            continue
        状态 = str(项.get("状态") or "")
        if 状态.startswith("跳过") or 状态 in ("进行中等待", "资源不足", "忙碌"):
            continue
        次数 = 计数.setdefault(键, Counter())
        if 状态 in ("成功", "完成", "已完成"):
            原因 = str(项.get("原因") or "")
            if any(词 in 原因 for 词 in ("没翻到", "未定位到", "入口未找到", "没找到入口",
                                        "未确认奖章栏顶部", "商品位置或余额变化", "没读到", "未认清")):
                次数["成功待核实"] += 1
            else:
                次数["检查成功"] += 1
        elif "异常" in 状态 or "失败" in 状态 or 状态 in ("未运行", "未完成"):
            次数["失败或未运行"] += 1
    结果 = [
        {"名称": 名称[键], "失败或未运行": 数["失败或未运行"],
         "成功待核实": 数["成功待核实"], "检查成功": 数["检查成功"]}
        for 键, 数 in 计数.items() if 数["失败或未运行"] or 数["成功待核实"]
    ]
    return sorted(结果, key=lambda 项: (-(项["失败或未运行"] + 项["成功待核实"]), 项["名称"]))


def 巡检提示(列表):
    return [
        f"{项['名称']}有 {项['失败或未运行']} 条失败或未运行记录，"
        f"{项['成功待核实']} 条标记成功但需核实，{项['检查成功']} 条检查成功"
        for 项 in 列表
    ]
