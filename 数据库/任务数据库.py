# ==== 数据库管理 ====
import json
import math
import os
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field, fields
from typing import List, Dict, Any, Iterable, Optional

@dataclass
class 任务日志:
    日志内容: str
    记录时间: float
    下次超时: float


@dataclass(frozen=True)
class 任务计划定义:
    """任务计划的唯一元数据来源。

    UI、配置迁移和机器人调度都必须基于这里的键，避免添加任务时只改了
    某一层，造成“界面能选但机器人不会执行”的隐性故障。
    """

    键: str
    名称: str
    开关字段: str
    类型: str
    说明: str


任务计划定义列表 = (
    任务计划定义("event", "部落竞赛接任务", "是否部落竞赛接任务", "bool", "部落竞赛期间打开大篷车，按白名单接可由打鱼完成的任务"),
    任务计划定义("main_star_bonus", "主世界每日拿满星级奖励", "是否主世界星级奖励", "bool", "每天先在主世界打到胜利之星奖励领取为止（拿星打法，有每日场次上限）"),
    任务计划定义("main_resource", "主世界刷资源", "是否刷主世界", "bool", "按资源阈值搜索并进攻"),
    任务计划定义("night_resource", "夜世界刷资源", "是否刷夜世界", "bool", "执行夜世界搜索、下兵和回营流程"),
    任务计划定义("wall", "刷墙", "开启刷墙", "bool", "达到金币或圣水阈值后执行刷墙"),
    任务计划定义("building", "建议建筑升级", "是否升级建议升级的建筑", "bool", "按游戏建议选择可升级建筑"),
    任务计划定义("hero", "英雄或建筑升级", "欲升级的英雄或建筑", "list", "升级已配置的英雄或建筑目标"),
    任务计划定义("pet", "战宠升级", "欲升级的战宠", "string", "升级已配置的战宠目标"),
    任务计划定义("research", "兵种或法术研究", "欲升级的兵种或法术", "string", "升级已配置的研究目标"),
    任务计划定义("night_star_bonus", "夜世界打满星星奖励", "是否夜世界星星奖励", "bool", "每天在夜世界打到星级奖励领满为止（有每日场次上限）"),
    任务计划定义("capital_donate", "捐都城金币", "是否捐都城金币", "bool", "进入都城把都城金币捐给正在升级的建筑；须先实机校准"),
    任务计划定义("capital_raid", "都城突袭出击", "是否都城突袭出击", "bool", "突袭周末用免费次数自动出击（简化下兵）；须先实机校准"),
    任务计划定义("keep_busy", "实验室和工人不闲", "是否保持实验室工人不闲", "bool", "资源够时按优先级排研究；空闲工人按优先级（可选游戏建议兜底）排升级"),
)
任务计划定义映射 = {定义.键: 定义 for 定义 in 任务计划定义列表}
默认任务计划顺序 = [定义.键 for 定义 in 任务计划定义列表]

@dataclass(frozen=True)
class 任务组定义:
    """界面上的“大任务”（MAA 式）：一组子任务共用一个开关和一页设置。

    调度仍按子任务键执行；组只决定显示、顺序和总开关（``已停用任务组``）。
    """

    键: str
    名称: str
    子任务: tuple[str, ...]
    说明: str


任务组定义列表 = (
    任务组定义("main", "主世界", ("event", "main_star_bonus", "main_resource"),
               "主世界搜敌进攻；可先拿满每日星级奖励、顺带接部落竞赛任务。"),
    任务组定义("night", "夜世界", ("night_star_bonus", "night_resource"),
               "夜世界进攻；可先打满每日星星奖励。"),
    任务组定义("upgrade", "升级与研究", ("wall", "building", "hero", "pet", "research", "keep_busy"),
               "刷墙、建筑/英雄/战宠升级和实验室研究，资源够时执行。"),
    任务组定义("capital", "部落都城", ("capital_donate", "capital_raid"),
               "捐都城金币、突袭周末出击（需先实机校准）。"),
)
任务组定义映射 = {组.键: 组 for 组 in 任务组定义列表}
子任务所属组 = {子: 组.键 for 组 in 任务组定义列表 for 子 in 组.子任务}
# 组内显示用的短名称（组名已经说明了世界/类别）。
子任务短名 = {
    "event": "部落竞赛接任务",
    "main_star_bonus": "每天先拿满星级奖励",
    "main_resource": "刷资源",
    "night_star_bonus": "每天先打满星星奖励",
    "night_resource": "刷资源",
    "wall": "刷墙",
    "building": "按游戏建议升级建筑",
    "hero": "指定英雄/建筑升级",
    "pet": "指定战宠升级",
    "research": "指定兵种/法术研究",
    "keep_busy": "实验室和工人不闲",
    "capital_donate": "捐都城金币",
    "capital_raid": "突袭周末出击",
}


def 按组展开顺序(组顺序: Iterable[str]) -> list[str]:
    """把组顺序展开成子任务执行顺序；缺的组按默认顺序补在后面。"""
    结果: list[str] = []
    已见 = []
    for 组键 in list(组顺序) + [组.键 for 组 in 任务组定义列表]:
        if 组键 in 任务组定义映射 and 组键 not in 已见:
            已见.append(组键)
            结果.extend(任务组定义映射[组键].子任务)
    return 结果


def 任务组顺序(任务顺序: Iterable[str]) -> list[str]:
    """按子任务首次出现的位置推出组顺序。"""
    结果: list[str] = []
    for 键 in 任务顺序:
        组 = 子任务所属组.get(键)
        if 组 and 组 not in 结果:
            结果.append(组)
    for 组 in 任务组定义列表:
        if 组.键 not in 结果:
            结果.append(组.键)
    return 结果


# 旧配置缺少这些新任务时，插到指定任务之前而不是追加到末尾。
# 部落竞赛要先接任务再打鱼，否则本轮打鱼不计积分。
新增任务插入位置 = {"event": "main_resource", "main_star_bonus": "main_resource"}

部落竞赛白名单选项 = (
    "掠夺金币", "掠夺圣水", "掠夺黑油", "摧毁资源建筑", "拆毁建筑",
    "摧毁防御建筑", "摧毁指定建筑", "多人对战胜利", "指定兵种", "摧毁率",
)
# 主人要求：打鱼流程能自然完成的任务都接，默认全选。
# 拆墙/城墙类任务已被主人拉黑（见 部落竞赛.墙类任务拉黑词），不再作为可选项。
部落竞赛默认白名单 = 部落竞赛白名单选项
部落竞赛补指定兵种迁移键 = "迁移_部落竞赛白名单补指定兵种_20261127"
# 旧版默认只有 4 项且当时没有其它可选项；仍是这 4 项的设置视为“未自定义”，升级为新默认。
部落竞赛旧默认白名单 = frozenset(("掠夺金币", "掠夺圣水", "掠夺黑油", "摧毁资源建筑"))

# 这些状态本身包含滚动统计/近期样本或仅关心当前最新快照；每次追加都会造成表持续膨胀。
# 其他状态（例如家乡资源、城墙升级记录）仍逐条保留，供峰值识别和历史查询使用。
仅保留最新快照的状态类型 = frozenset({
    "搜敌战利品分布",
    "战斗学习",
    "战斗胜率",
    "夜世界战斗学习",
    "夜世界战斗胜率",
    "战斗资源分析",
    "阵容学习",
    "今日统计",
    "日志统计归档",
    "最近确认攻城阵容",
    "竞赛原阵容快照",
    "部落竞赛检查记录",
    "日常任务记录",
    "自动配兵",
    "工人状态",
    "官方账号数据",
    "研究升级失败记录",
    "建筑升级失败记录",
    "战宠升级失败记录",
    "城墙识别",
    "版本战斗统计",
    "夜世界满墙记忆",
    "夜世界刷墙防空跑状态",
    "过夜运行看板",
    "过夜早报",
})

# 资源历史表仅用于峰值识别与趋势查询，插入新记录时维护上限防止表无限膨胀。
历史状态最大保留条数: dict[str, int] = {
    "家乡资源": 500,
    "夜世界资源": 500,
}


def 规范化任务计划顺序(任务顺序) -> list[str]:
    """过滤未知键、去重并补齐新增任务，保证旧配置可安全迁移。"""
    if not isinstance(任务顺序, list) or not 任务顺序:
        return 默认任务计划顺序.copy()
    当前顺序 = []
    for 任务键 in 任务顺序:
        if 任务键 in 任务计划定义映射 and 任务键 not in 当前顺序:
            当前顺序.append(任务键)
    for 任务键 in 默认任务计划顺序:
        if 任务键 in 当前顺序:
            continue
        锚点 = 新增任务插入位置.get(任务键)
        if 锚点 in 当前顺序:
            当前顺序.insert(当前顺序.index(锚点), 任务键)
        else:
            当前顺序.append(任务键)
    return 当前顺序


def 任务计划是否启用(设置, 任务键: str) -> bool:
    """按集中定义判断任务是否具备执行条件。"""
    定义 = 任务计划定义映射.get(任务键)
    if 定义 is None:
        return False
    if 子任务所属组.get(任务键) in set(getattr(设置, "已停用任务组", None) or ()):
        return False
    值 = getattr(设置, 定义.开关字段, None)
    return bool(值 if 定义.类型 != "list" else (值 or []))


@dataclass
class 玩家设置:
    ADB路径: str = field(
        default="",
        metadata={"显示名称": "ADB 路径", "描述": "模拟器自带 adb.exe 的路径；留空则自动查找", "UI类型": "hidden"}
    )

    ADB自动检测路径: bool = field(
        default=True,
        metadata={
            "显示名称": "自动检测 ADB 路径",
            "描述": "自动查找 MuMu、雷电、BlueStacks 等模拟器的 adb.exe",
            "UI类型": "hidden",
        }
    )

    ADB设备序列号: str = field(
        default="",
        metadata={"显示名称": "ADB 设备序列号", "描述": "在模拟器连接页明确选择设备", "UI类型": "hidden"}
    )

    ADB已确认模拟器: bool = field(
        default=False,
        metadata={"显示名称": "已确认目标为模拟器", "描述": "必须确认不是实体手机后才能截图或操作", "UI类型": "hidden"}
    )

    ADB允许实体设备: bool = field(
        default=False,
        metadata={
            "显示名称": "允许连接实体 Android 手机",
            "描述": "仅在明确知情并授权后开启；默认关闭，保持只允许模拟器",
            "UI类型": "hidden",
        }
    )

    服务器: str = field(
        default="国际服",
        metadata={
            "显示名称": "服务器",
            "描述": "选择游戏服务器版本，目前只支持国际服",
            "UI类型": "combo",
            "选项": ["国际服", "调试服务器"]
        }
    )

    部落冲突包名: str | None = field(
        default=None,
        metadata={
            "显示名称": "包名",
            "描述": "游戏包名，自动根据服务器设置",
            "UI类型": "hidden"  # 隐藏字段，不在UI中显示
        }
    )

    自动启动游戏: bool = field(
        default=True,
        metadata={"显示名称": "自动启动游戏", "描述": "开始任务时游戏没开就通过 ADB 启动它", "UI类型": "checkbox"}
    )

    欲进攻的最小资源: int = field(
        default=700000,
        metadata={
            "显示名称": "最小资源",
            "描述": "搜索村庄对方必须高过的资源总量，超过该值才会触发进攻",
            "UI类型": "entry"
        }
    )

    战利品优先级: str = field(
        default="均衡",
        metadata={
            "显示名称": "战利品优先级",
            "描述": "搜索目标时优先考虑金币、圣水或黑水；均衡为综合评分",
            "UI类型": "combo",
            "选项": ["均衡", "金币", "圣水", "黑水"],
        }
    )

    黑油储存上限: int = field(
        default=500_000,
        metadata={
            "显示名称": "黑水仓容量",
            "描述": "填写主世界资源栏显示的黑水最大储存量，用于满仓判断；0 表示未知并禁用黑水满仓判定。当前账号实机确认为 500,000。",
            "UI类型": "entry",
        },
    )

    欲进攻资源建筑靠近地图边缘最小比例: float = field(
        default=0.5,
        metadata={
            "显示名称": "资源边缘比例",
            "描述": "资源建筑靠近地图边缘的比例下限（0-1），高本建议0.6，低本可设为0",
            "UI类型": "entry"
        }
    )

    开启刷墙: bool = field(
        default=False,
        metadata={
            "显示名称": "是否开启刷墙",
            "描述": "是否使用金币或圣水刷墙",
            "UI类型": "bool"
        }
    )

    刷墙起始金币: int = field(
        default=100000,
        metadata={
            "显示名称": "刷墙起始金币",
            "描述": "金币高于此数值触发刷墙任务",
            "UI类型": "entry"
        }
    )

    刷墙起始圣水: int = field(
        default=100000,
        metadata={
            "显示名称": "刷墙起始圣水",
            "描述": "圣水高于此数值触发刷墙任务，低本建议设置较大值避免误触发",
            "UI类型": "entry"
        }
    )

    是否刷主世界: bool = field(
        default=False,
        metadata={
            "显示名称": "是否刷主世界",
            "描述": "是否启用主世界打鱼模式",
            "UI类型": "bool"
        }
    )

    是否刷夜世界: bool = field(
        default=False,
        metadata={
            "显示名称": "是否刷夜世界",
            "描述": "是否启用夜世界打鱼模式",
            "UI类型": "bool"
        }
    )

    是否快速刷资源: bool = field(
        default=False,
        metadata={
            "显示名称": "是否快速刷资源（速刷模式）",
            "描述": "开启后下兵和法术后等待4-7秒直接放弃战斗回营，不等待战斗自然结束。，建议使用快速下兵的兵种[瓦基丽武神]。加上下兵的时间，一场战斗大概14秒进攻完毕。谨慎开启，速度太快容易封控！！想要使用推荐12本后开启",
            "UI类型": "bool"
        }
    )

    下兵间隔毫秒: int = field(
        default=25,
        metadata={
            "显示名称": "下兵间隔（毫秒）",
            "描述": "每次落点之间的间隔；数值越小越快，建议20-60，范围5-300",
            "UI类型": "spinbox",
            "最小值": 5,
            "最大值": 300,
            "步进": 5,
        }
    )

    是否启用高速下兵: bool = field(
        default=True,
        metadata={
            "显示名称": "启用高速下兵",
            "描述": "识别到普通兵种数量不少于8个时，自动使用小批量连点或短按压；英雄、攻城器械和药水不启用",
            "UI类型": "bool"
        }
    )

    高速下兵方式: str = field(
        default="快速连点",
        metadata={
            "显示名称": "高速下兵方式",
            "描述": "快速连点更容易控制数量；短按压利用游戏的按住连续部署手势，实际消耗数量以游戏画面为准",
            "UI类型": "combo",
            "选项": ["快速连点", "短按压"],
        }
    )

    是否自动配兵: bool = field(
        default=False,
        metadata={
            "显示名称": "启用自动配兵玩法",
            "描述": "根据选择的玩法调整当前兵栏的下兵顺序，并在进攻前检查兵栏",
            "UI类型": "bool"
        }
    )

    自动配兵玩法: str = field(
        default="资源优先",
        metadata={
            "显示名称": "自动配兵玩法",
            "描述": "选择资源优先、稳健三星或快速速刷的下兵编排",
            "UI类型": "combo",
            "选项": ["资源优先", "稳健三星", "快速速刷"],
        }
    )

    是否试战统计胜率: bool = field(
        default=True,
        metadata={
            "显示名称": "战斗结果统计（强制）",
            "描述": "强制记录胜负、星数、摧毁率和资源分析；此字段仅为旧配置兼容保留",
            "UI类型": "bool"
        }
    )

    资源打满后动作: str = field(
        default="退出",
        metadata={
            "显示名称": "资源打满后动作",
            "描述": "主世界或夜世界达到资源目标后退出任务、保持程序待机，或继续打鱼（满仓多出的战利品不会入库，适合做部落竞赛等任务）",
            "UI类型": "combo",
            "选项": ["退出", "待机", "继续打鱼"],
        }
    )

    漏下兵种检测格数: int = field(
        default=3,
        metadata={
            "显示名称": "漏兵复核兵种数",
            "描述": "最多复核多少种普通兵是否仍有剩余（1-5）；不扫描英雄、攻城器械和法术，默认3种",
            "UI类型": "spinbox",
            "最小值": 1,
            "最大值": 5,
            "步进": 1
        }
    )

    欲升级的英雄或建筑: List[str] = field(
        default_factory=list,
        metadata={
            "显示名称": "欲升级的英雄或建筑",
            "描述": "选择想要升级的英雄或建筑，可多选、添加自定义项",
            "UI类型": "editable_list",
            "默认选项": ["野蛮人之王", "弓箭女皇", "亡灵王子", "飞盾战神", "大守护者","飞龙公爵"]
        }
    )

    是否升级建议升级的建筑: bool = field(
        default=False,
        metadata={
            "显示名称": "升级建议建筑",
            "描述": "是否自动升级系统建议的建筑",
            "UI类型": "bool"
        }
    )

    建筑升级检查间隔: float = field(
        default=0.0,
        metadata={
            "显示名称": "建筑升级检查间隔(小时)",
            "描述": "检查建筑升级的时间间隔，单位为小时，0表示每次都检查",
            "UI类型": "entry"
        }
    )

    欲升级的战宠: str = field(
        default="",
        metadata={
            "显示名称": "要自动升级的战宠",
            "描述": "选择要自动升级的战宠，空白则不启动自动升级",
            "UI类型": "combo",
            "选项": ["", "莱希","闪枭","大耗","独角","冰牙","地兽","猛蜥","凤凰","灵狐","愤怒水母","阿啾"]
        }
    )

    战宠升级检查间隔: float = field(
        default=0.0,
        metadata={
            "显示名称": "战宠升级检查间隔(小时)",
            "描述": "检查建筑升级的时间间隔，单位为小时，0表示每次都检查",
            "UI类型": "entry"
        }
    )

    欲升级的兵种或法术: str = field(
        default="",
        metadata={
            "显示名称": "要自动升级的兵种或法术",
            "描述": "选择要自动研究升级的兵种或法术，空白则不启动自动升级",
            "UI类型": "combo",
            "选项": [
                "",
                # 圣水兵种
                "野蛮人", "弓箭手", "哥布林", "巨人", "炸弹人", "气球兵",
                "法师", "天使", "飞龙", "皮卡超人", "飞龙宝宝", "掘地矿工",
                "雷电飞龙", "大雪怪", "龙骑士", "雷霆泰坦", "根蔓骑士",
                "巨矛投手", "陨石戈仑",
                # 黑油兵种
                "亡灵", "野猪骑士", "瓦基丽武神", "戈仑石人", "女巫",
                "熔岩猎犬", "巨石投手", "戈仑冰人", "英雄猎手", "守护者学徒",
                "德鲁伊", "烈焰熔炉",
                # 攻城器械
                "攻城战车", "攻城飞艇", "攻城气球", "攻城训练营", "攻城滚木车","攻城烈焰车","攻城钻机","部队发射器",
                # 法术
                "雷电法术", "疗伤法术", "狂暴法术", "弹跳法术", "冰冻法术",
                "镜像法术","隐形法术", "回溯法术", "复苏法术","图腾法术",
                "伤害药水法术", "地震法术", "急速法术", "骷髅法术", "蝙蝠法术",
                "疯狂蔓生法术", "冰障法术"
            ]
        }
    )

    研究升级检查间隔: float = field(
        default=1.0,
        metadata={
            "显示名称": "研究升级检查间隔(小时)",
            "描述": "检查兵种或法术研究升级的时间间隔，单位为小时，0表示每次都检查",
            "UI类型": "entry"
        }
    )

    # ---------------- 日常任务（事项 #45），全部默认关闭 ----------------
    是否保持实验室工人不闲: bool = field(
        default=False,
        metadata={"显示名称": "实验室和工人不闲", "描述": "资源够时按优先级排研究、空闲工人按优先级排升级", "UI类型": "bool"},
    )
    不闲研究优先级: List[str] = field(
        default_factory=list,
        metadata={"显示名称": "研究优先级", "描述": "按顺序尝试，资源不足/未解锁/满级跳下一个", "UI类型": "hidden"},
    )
    不闲建筑优先级: List[str] = field(
        default_factory=list,
        metadata={"显示名称": "建筑/英雄优先级", "描述": "空闲工人按顺序升级", "UI类型": "hidden"},
    )
    不闲建筑使用建议兜底: bool = field(
        default=True,
        metadata={"显示名称": "优先级都不可用时按游戏建议升级", "描述": "", "UI类型": "hidden"},
    )
    不闲检查间隔分钟: int = field(
        default=60,
        metadata={"显示名称": "不闲检查间隔（分钟）", "描述": "", "UI类型": "hidden"},
    )

    是否夜世界星星奖励: bool = field(
        default=False,
        metadata={"显示名称": "夜世界打满星星奖励", "描述": "每天在夜世界打到星级奖励领满为止", "UI类型": "bool"},
    )
    夜世界每日星级奖励次数: int = field(
        default=1,
        metadata={"显示名称": "每日星级奖励次数", "描述": "确认几次星级奖励弹窗算今日领满", "UI类型": "hidden"},
    )
    夜世界星星每日最多场次: int = field(
        default=12,
        metadata={"显示名称": "每日最多场次", "描述": "奖励弹窗漏识别时的保护上限", "UI类型": "hidden"},
    )

    已停用任务组: list = field(
        default_factory=list,
        metadata={"显示名称": "已停用的任务组", "描述": "主界面大任务的总开关（子任务勾选保留）", "UI类型": "hidden"},
    )
    是否主世界星级奖励: bool = field(
        default=False,
        metadata={"显示名称": "主世界每日拿满星级奖励", "描述": "每天先在主世界打到胜利之星奖励领取为止", "UI类型": "bool"},
    )
    主世界星级奖励每日最多场次: int = field(
        default=15,
        metadata={"显示名称": "每日最多场次", "描述": "宝箱/倒计时漏识别时的保护上限", "UI类型": "hidden"},
    )

    是否捐都城金币: bool = field(
        default=False,
        metadata={"显示名称": "捐都城金币", "描述": "把都城金币捐到都城（需实机校准）", "UI类型": "bool"},
    )
    都城金币捐献起点: int = field(default=0, metadata={"显示名称": "都城金币达到多少才捐", "描述": "", "UI类型": "hidden"})
    都城捐献检查间隔分钟: int = field(default=360, metadata={"显示名称": "都城捐献检查间隔（分钟）", "描述": "", "UI类型": "hidden"})

    是否都城突袭出击: bool = field(
        default=False,
        metadata={"显示名称": "都城突袭出击", "描述": "突袭周末用免费次数自动出击（需实机校准）", "UI类型": "bool"},
    )
    都城突袭每轮最多出击: int = field(default=6, metadata={"显示名称": "每轮最多出击次数", "描述": "", "UI类型": "hidden"})
    都城突袭检查间隔分钟: int = field(default=60, metadata={"显示名称": "都城突袭检查间隔（分钟）", "描述": "", "UI类型": "hidden"})

    是否采集进攻界面图像: bool = field(
        default=False,
        metadata={
            "显示名称": "是否采集进攻界面图像",
            "描述": "开启此选项后，每搜索一次村庄都会截图一张保存到磁盘中，保存在项目路径的数据集文件夹中，采集的图片用于训练yolo模型，此选项为高级用户使用",
            "UI类型": "bool"
        }
    )

    是否自动确认升级完成: bool = field(
        default=True,
        metadata={
            "显示名称": "自动确认升级完成",
            "描述": (
                "识别到建筑、英雄、战宠或研究升级完成弹窗，并连续两次确认出现明确的升级完成文字和底部确认按钮后自动确认。"
                "识别不清、战斗中、宝石或商店页面不会点击。"
            ),
            "UI类型": "bool"
        }
    )

    非人工停止后自动重启: bool = field(
        default=True,
        metadata={
            "显示名称": "非人工停止后自动重启",
            "描述": "异常退出、心跳超时、页面恢复失败等非人工停止后，等 10 分钟并只读确认连续两帧都是主世界主页，再自动重启任务计划；连续失败 3 次放弃并写日志。人工停止/F2 暂停永远不会被自动重启",
            "UI类型": "bool",
        }
    )

    是否自动配置军队: bool = field(
        default=False,
        metadata={
            "显示名称": "按勾选兵种自动配兵",
            "描述": "刷资源前进入编辑军队页，按勾选兵种和推荐比例重新配置军队",
            "UI类型": "bool"
        }
    )

    配兵兵种: List[str] = field(
        default_factory=list,
        metadata={
            "显示名称": "兵种选择",
            "描述": "自动配兵使用的兵种；战斗中按兵种职责安排下兵顺序",
            "UI类型": "multi",
        }
    )

    阵容预设: str = field(
        default="自定义勾选",
        metadata={
            "显示名称": "阵容预设",
            "描述": "选择主流阵容预设，或用下面勾选的兵种/法术自定义",
            "UI类型": "combo",
        }
    )

    配兵法术: List[str] = field(
        default_factory=list,
        metadata={
            "显示名称": "法术选择",
            "描述": "自定义时使用的法术；按勾选平均分配法术容量",
            "UI类型": "multi",
        }
    )

    配兵攻城: str = field(
        default="",
        metadata={
            "显示名称": "攻城器械",
            "描述": "自定义时携带的攻城器械；留空则不改动",
            "UI类型": "combo",
        }
    )

    官方API令牌: str = field(
        default="",
        metadata={
            "显示名称": "官方 API Token",
            "描述": "developer.clashofclans.com 创建的 Key（需绑定本机公网 IP）；留空则不使用官方数据",
            "UI类型": "entry"
        }
    )

    玩家标签: str = field(
        default="",
        metadata={
            "显示名称": "玩家标签",
            "描述": "游戏内个人资料里的 #标签，例如 #ABC123",
            "UI类型": "entry"
        }
    )

    官方数据同步间隔分钟: int = field(
        default=30,
        metadata={
            "显示名称": "官方数据同步间隔（分钟）",
            "描述": "两次读取官方账号数据的最短间隔",
            "UI类型": "spinbox",
            "最小值": 5,
            "最大值": 1440,
            "步进": 5
        }
    )

    是否部落竞赛接任务: bool = field(
        default=False,
        metadata={
            "显示名称": "部落竞赛接任务",
            "描述": "部落竞赛期间打开大篷车，按白名单接一个打鱼能完成的任务；不领奖、不点宝石",
            "UI类型": "bool",
        }
    )

    部落竞赛任务白名单: List[str] = field(
        default_factory=lambda: list(部落竞赛默认白名单),
        metadata={
            "显示名称": "部落竞赛任务白名单",
            "描述": "只接主世界打鱼能完成的任务；指定兵种只限已解锁且确认可配兵的亡灵、气球兵和两类攻城车；夜世界、增援、突袭和宝石任务不接",
            "UI类型": "multi",
            "选项": list(部落竞赛白名单选项),
        }
    )

    部落竞赛检查间隔分钟: int = field(
        default=30,
        metadata={
            "显示名称": "部落竞赛检查间隔（分钟）",
            "描述": "两次打开部落竞赛面板的最短间隔",
            "UI类型": "spinbox",
            "最小值": 10,
            "最大值": 240,
            "步进": 5,
        }
    )

    部落竞赛个人积分上限: int = field(
        default=0,
        metadata={
            "显示名称": "部落竞赛个人积分上限",
            "描述": "仅用于官方 API 判断本期是否已满分（每期上限不同，本期 10000）；默认 0 不用官方 API，以面板内 OCR 读到的个人积分为准",
            "UI类型": "entry",
        }
    )

    任务计划顺序: List[str] = field(
        default_factory=lambda: 默认任务计划顺序.copy(),
        metadata={
            "显示名称": "任务计划顺序",
            "描述": "任务页中的执行顺序；由 UI 自动维护",
            "UI类型": "hidden",
        }
    )

    内存保护提交额度阈值MB: int = field(
        default=1536,
        metadata={
            "显示名称": "内存保护提交额度阈值（MB）",
            "描述": "宿主机可用虚拟内存提交额度低于该阈值（MB）时触发可恢复内存保护",
            "UI类型": "spinbox",
            "最小值": 256,
            "最大值": 32768,
            "步进": 128,
        }
    )

    最大搜索次数: int = field(
        default=150,
        metadata={
            "显示名称": "最大搜索次数",
            "描述": "单次主世界打鱼连续搜索敌人的次数上限，达到后安全退出搜索并待命",
            "UI类型": "spinbox",
            "最小值": 1,
            "最大值": 2000,
            "步进": 10,
        }
    )

    最长搜索分钟: int = field(
        default=15,
        metadata={
            "显示名称": "最长搜索时长（分钟）",
            "描述": "单次主世界打鱼连续搜索敌人的最长时间（分钟），超时后安全退出搜索并待命",
            "UI类型": "spinbox",
            "最小值": 1,
            "最大值": 120,
            "步进": 1,
        }
    )

    YOLO连续失败熔断次数: int = field(
        default=10,
        metadata={
            "显示名称": "YOLO 连续失败熔断次数",
            "描述": "搜索敌人时 YOLO 连续抛异常或连续识别到 0 个资源建筑达到此次数时安全熔断",
            "UI类型": "spinbox",
            "最小值": 1,
            "最大值": 200,
            "步进": 1,
        }
    )

    未知页面待命通知秒数: int = field(
        default=180,
        metadata={
            "显示名称": "未知页面待命留证阈值（秒）",
            "描述": "进入安全待命超过此秒数时写一条告警日志并留存现场截图（0 表示关闭）",
            "UI类型": "spinbox",
            "最小值": 0,
            "最大值": 86400,
            "步进": 30,
        }
    )

    异常现场保留份数: int = field(
        default=30,
        metadata={
            "显示名称": "异常现场保留份数",
            "描述": "卡住、心跳超时、未知页面、任务异常退出时把当前截图+前几帧+日志摘要存到 EXE 同级 异常现场/；只保留最近这么多份，超出自动删除最旧的（0 表示关闭留证）",
            "UI类型": "spinbox",
            "最小值": 0,
            "最大值": 500,
            "步进": 5,
        }
    )

    资源易窃取最低评分: float = field(
        default=5.0,
        metadata={
            "显示名称": "资源易窃取最低评分",
            "描述": "敌方阵营资源易窃取评分（0-10）必须严格高于该值才允许进攻",
            "UI类型": "entry",
            "最小值": 0.0,
            "最大值": 9.5,
            "步进": 0.5,
        }
    )

    资源边缘距离阈值: float = field(
        default=80.0,
        metadata={
            "显示名称": "资源边缘距离阈值（像素）",
            "描述": "判定资源建筑靠近可进攻地图边缘的参考像素距离（20-200）",
            "UI类型": "entry",
            "最小值": 20.0,
            "最大值": 200.0,
            "步进": 10.0,
        }
    )

    自适应评分候选数上限: int = field(
        default=15,
        metadata={
            "显示名称": "自适应加严候选数上限",
            "描述": "连续低表现期间在前 N 个搜索候选临时加严质量与可达门槛，超过后恢复基础门槛",
            "UI类型": "spinbox",
            "最小值": 1,
            "最大值": 100,
            "步进": 5,
        }
    )

    自适应最低资源评分: float = field(
        default=6.0,
        metadata={
            "显示名称": "自适应最低易窃取评分",
            "描述": "连续低表现期间前 N 个候选临时使用的最低易窃取评分门槛（0-9.5）",
            "UI类型": "entry",
            "最小值": 0.0,
            "最大值": 9.5,
            "步进": 0.5,
        }
    )

    自适应最低高价值可达折算: float = field(
        default=0.50,
        metadata={
            "显示名称": "自适应高价值可达门槛",
            "描述": "连续低表现期间前 N 个候选要求的高价值储存建筑保守折算可达率下限（0-0.95，0 表示不额外限制）",
            "UI类型": "entry",
            "最小值": 0.0,
            "最大值": 0.95,
            "步进": 0.05,
        }
    )

    黑水优先最低黑油: int = field(
        default=11000,
        metadata={
            "显示名称": "黑水优先前期最低黑油",
            "描述": "战利品优先级为「黑水」时，前期候选在 YOLO 识别前保留的最低黑油门槛",
            "UI类型": "spinbox",
            "最小值": 0,
            "最大值": 30000,
            "步进": 500,
        }
    )

    黑水优先前期候选数上限: int = field(
        default=25,
        metadata={
            "显示名称": "黑水优先前期候选上限",
            "描述": "黑水优先搜索中维持前期最低黑油门槛的候选次数上限",
            "UI类型": "spinbox",
            "最小值": 1,
            "最大值": 150,
            "步进": 5,
        }
    )

    黑水优先放宽后最低黑油: int = field(
        default=6500,
        metadata={
            "显示名称": "黑水优先放宽最低黑油",
            "描述": "黑水优先搜索超过前期候选上限后放宽使用的最低黑油门槛",
            "UI类型": "spinbox",
            "最小值": 0,
            "最大值": 30000,
            "步进": 500,
        }
    )

    黑水优先放宽候选数上限: int = field(
        default=55,
        metadata={
            "显示名称": "黑水优先放宽候选上限",
            "描述": "黑水优先搜索中维持放宽最低黑油门槛的候选次数上限，超过后取消预设黑油限制",
            "UI类型": "spinbox",
            "最小值": 1,
            "最大值": 200,
            "步进": 5,
        }
    )

    搜索目标递减间隔次数: int = field(
        default=10,
        metadata={
            "显示名称": "搜索目标降档间隔（次）",
            "描述": "连续搜索未命中目标时，每隔多少次降低一次最低目标资源",
            "UI类型": "spinbox",
            "最小值": 1,
            "最大值": 50,
            "步进": 1,
        }
    )

    搜索目标每次降幅比例: float = field(
        default=0.10,
        metadata={
            "显示名称": "搜索目标每次降幅比例",
            "描述": "每次搜索目标降档时按初始目标资源下降的比例（0.01-0.50）",
            "UI类型": "entry",
            "最小值": 0.01,
            "最大值": 0.50,
            "步进": 0.02,
        }
    )

    启用搜索门槛自适应: bool = field(
        default=True,
        metadata={
            "显示名称": "搜索门槛自适应微调",
            "描述": "按近期命中所需次数与单次搜索耗时，在安全范围内微调降档节奏与降幅（不低于最低下限）",
            "UI类型": "bool"
        }
    )

    启用搜索门槛自动抬升: bool = field(
        default=True,
        metadata={
            "显示名称": "搜得太容易时自动抬高门槛",
            "描述": "记住最近搜到的阵营战利品评分；开搜时起始门槛取“最小资源”和近期 60 分位中较大的（最多抬到最小资源的 3 倍、且不超过 400 万），搜不到时照旧逐步降低。只抬不降",
            "UI类型": "bool"
        }
    )

    启用外围打光提前撤退: bool = field(
        default=False,
        metadata={
            "显示名称": "外围打光提前撤退（实验）",
            "描述": "资源模式下全部单位已投放、可掠夺资源不再下降时，严格两步确认后提前结束战斗；默认关闭",
            "UI类型": "bool"
        }
    )

    搜索目标最低下限: int = field(
        default=100000,
        metadata={
            "显示名称": "搜索目标最低下限",
            "描述": "搜索目标资源降档时的保底资源下限（若初始目标更低则以初始目标为底）",
            "UI类型": "spinbox",
            "最小值": 0,
            "最大值": 2000000,
            "步进": 10000,
        }
    )

    集中主力目标上限: int = field(
        default=2,
        metadata={
            "显示名称": "集中主力目标上限",
            "描述": "学习策略判定单方向「集中主力」突破时，每轮聚焦的最高价值资源目标数（1-6）",
            "UI类型": "spinbox",
            "最小值": 1,
            "最大值": 6,
            "步进": 1,
        }
    )

    是否自动使用战斗糕点: bool = field(
        default=False,
        metadata={
            "显示名称": "进攻前自动使用战斗糕点",
            "描述": "零食盒里有没用的战斗糕点（下一场掠夺 2/3/4 倍）时，主世界进攻前自动用一个；金币和圣水都满时不用",
            "UI类型": "bool"
        }
    )

    是否自动炼金转换: bool = field(
        default=False,
        metadata={
            "显示名称": "黑油快满时自动换金币",
            "描述": "黑油到上限的 95%、金币又装得下时，用炼金术士每天免费的一次把黑油换成金币；不花宝石",
            "UI类型": "bool"
        }
    )

    是否自动铸造活动: bool = field(
        default=True,
        metadata={
            "显示名称": "自动交铸造活动订单并领奖",
            "描述": "活动期间材料够就交免费订单、领免费奖励；不刷新订单、不买令牌",
            "UI类型": "bool"
        }
    )

    是否自动领商人免费货品: bool = field(
        default=True,
        metadata={
            "显示名称": "自动领商人每周免费货品",
            "描述": "只领价格写“免费”的那一格",
            "UI类型": "bool"
        }
    )

    是否自动收宝库: bool = field(
        default=True,
        metadata={
            "显示名称": "自动收宝库",
            "描述": "仓库装得下才收",
            "UI类型": "bool"
        }
    )

    是否自动请求增援: bool = field(
        default=False,
        metadata={
            "显示名称": "自动向部落请求增援",
            "描述": "会用你的名字在部落里发请求；默认关，由你决定",
            "UI类型": "bool"
        }
    )

    自动试打法: bool = field(
        default=False,
        metadata={
            "显示名称": "自动试打法",
            "描述": "打鱼时轮流试几种打法，记录排位能拿几杯，以后多用好的；开关在「工具 → 学习」",
            "UI类型": "hidden",
        }
    )

    清外围模式: str = field(
        default="不清",
        metadata={
            "显示名称": "先清两边外围",
            "描述": "空军阵容先在进攻侧两端各放一只雷龙清外围再下主力；轮流对比＝每场随机开或关，用战斗档案比较胜率",
            "UI类型": "combobox",
            "选项": ["轮流对比", "每场都清", "不清"]
        }
    )

    是否每天读活动列表: bool = field(
        default=True,
        metadata={
            "显示名称": "每天看一次游戏里的活动列表",
            "描述": "第一场打完后打开一次游戏的“活动”页，给主界面的今日活动提示用，约 10 秒；只看不点",
            "UI类型": "bool"
        }
    )

    满仓自动顺手刷墙: bool = field(
        default=False,
        metadata={
            "显示名称": "满仓自动顺手刷墙",
            "描述": "开启后，主世界金币或圣水满仓/超阈值且存在可用建筑工人时，先顺手升级1-2块城墙再继续打鱼",
            "UI类型": "checkbox",
        }
    )

    夜世界满仓自动刷墙: bool = field(
        default=False,
        metadata={
            "显示名称": "夜世界满仓自动刷墙",
            "描述": "开启后，夜世界金币或圣水满仓且存在空闲建筑大师时，自动通过建造菜单升级夜世界城墙消耗溢出资源",
            "UI类型": "checkbox",
        }
    )

    夜世界满仓防空跑: bool = field(
        default=True,
        metadata={
            "显示名称": "夜世界满仓防空跑",
            "描述": "开启后，夜世界金币和圣水双满仓且刷墙后仍无法消耗时，自动跳过本轮夜世界进攻，避免资源满仓继续空跑",
            "UI类型": "checkbox",
        }
    )

    刷墙资源阈值比例: int = field(
        default=90,
        metadata={
            "显示名称": "刷墙资源阈值比例（%）",
            "描述": "主世界金币或圣水达到储存上限该百分比时触发顺手刷墙（50-100）",
            "UI类型": "spinbox",
            "最小值": 50,
            "最大值": 100,
            "步进": 5,
        }
    )

    夜世界刷墙停止阈值比例: int = field(
        default=90,
        metadata={
            "显示名称": "夜世界刷墙停止阈值（%）",
            "描述": "夜世界满仓自动刷墙在金币/圣水均降到储存上限该百分比以下时结束本轮（50-98，默认 90；触发仍需满仓）",
            "UI类型": "spinbox",
            "最小值": 50,
            "最大值": 98,
            "步进": 1,
        }
    )

    战后稳定暂停秒: int = field(
        default=3,
        metadata={
            "显示名称": "战后稳定暂停（秒）",
            "描述": "主世界每场回营后释放截图缓存并暂停的秒数（0-30，默认 3；旧版固定 10 秒，模拟器易被杀游戏时可调大）",
            "UI类型": "spinbox",
            "最小值": 0,
            "最大值": 30,
            "步进": 1,
        }
    )

    单次顺手刷墙上限: int = field(
        default=2,
        metadata={
            "显示名称": "单次顺手刷墙上限",
            "描述": "每次触发满仓顺手刷墙最多尝试升级的城墙块数（1-2）",
            "UI类型": "spinbox",
            "最小值": 1,
            "最大值": 2,
            "步进": 1,
        }
    )

    模型空闲释放秒数: int = field(
        default=600,
        metadata={
            "显示名称": "模型空闲释放阈值（秒）",
            "描述": "待机/暂停且无识别任务超过该秒数时释放 OCR/YOLO 模型（0 表示仅在内存紧张时释放）",
            "UI类型": "spinbox",
            "最小值": 0,
            "最大值": 86400,
            "步进": 60,
        }
    )

    启用自动休息: bool = field(
        default=False,
        metadata={
            "显示名称": "启用自动休息",
            "描述": "连续运行达到设定时长后，在任务/战局间隙自动进入低频休息窗口，防设备过热并更接近真人节奏（默认关闭）",
            "UI类型": "bool",
        }
    )

    连续运行休息分钟: int = field(
        default=90,
        metadata={
            "显示名称": "连续运行休息阈值（分钟）",
            "描述": "连续运行达到该分钟数后，在任务或战局之间的安全间隙触发一次自动休息（范围 10-720）",
            "UI类型": "spinbox",
            "最小值": 10,
            "最大值": 720,
            "步进": 10,
        }
    )

    单次休息分钟: int = field(
        default=10,
        metadata={
            "显示名称": "单次休息时长（分钟）",
            "描述": "每次自动休息的持续时长（范围 1-180）；休息期间低频待机、续心跳并释放空闲模型",
            "UI类型": "spinbox",
            "最小值": 1,
            "最大值": 180,
            "步进": 5,
        }
    )

    @staticmethod
    def _安全整型(值: object, 默认值: int) -> int:
        if isinstance(值, bool) or 值 is None:
            return 默认值
        try:
            return int(值)
        except (TypeError, ValueError, OverflowError):
            return 默认值

    def __post_init__(self):
        self.部落冲突包名 = ("com.supercell.clashofclans"
                        if self.服务器 == "国际服" else
                             "com.atrasis.original.emulator")
        if self.资源打满后动作 not in {"退出", "待机", "继续打鱼"}:
            self.资源打满后动作 = "退出"
        if self.战利品优先级 not in {"均衡", "金币", "圣水", "黑水"}:
            self.战利品优先级 = "均衡"
        self.黑油储存上限 = max(0, min(1_000_000, self._安全整型(self.黑油储存上限, 500_000)))
        if self.自动配兵玩法 not in {"资源优先", "稳健三星", "快速速刷"}:
            self.自动配兵玩法 = "资源优先"
        if self.高速下兵方式 not in {"快速连点", "短按压"}:
            self.高速下兵方式 = "快速连点"
        self.下兵间隔毫秒 = max(5, min(300, self._安全整型(self.下兵间隔毫秒, 25)))
        已选白名单 = self.部落竞赛任务白名单 if isinstance(self.部落竞赛任务白名单, list) else []
        if set(map(str, 已选白名单)) == 部落竞赛旧默认白名单:
            已选白名单 = list(部落竞赛默认白名单)
        self.部落竞赛任务白名单 = [
            名 for 名 in 部落竞赛白名单选项 if 名 in set(map(str, 已选白名单))
        ]
        self.部落竞赛检查间隔分钟 = max(10, min(240, self._安全整型(self.部落竞赛检查间隔分钟, 30)))
        self.部落竞赛个人积分上限 = max(0, self._安全整型(self.部落竞赛个人积分上限, 0))
        self.是否自动使用战斗糕点 = bool(self.是否自动使用战斗糕点)
        self.是否每天读活动列表 = bool(self.是否每天读活动列表)
        self.是否自动炼金转换 = bool(self.是否自动炼金转换)
        for 名 in ("是否自动铸造活动", "是否自动领商人免费货品", "是否自动收宝库", "是否自动请求增援"):
            setattr(self, 名, bool(getattr(self, 名)))
        if self.清外围模式 not in {"轮流对比", "每场都清", "不清"}:
            self.清外围模式 = "不清"
        self.满仓自动顺手刷墙 = bool(self.满仓自动顺手刷墙)
        self.夜世界满仓自动刷墙 = bool(self.夜世界满仓自动刷墙)
        self.夜世界满仓防空跑 = bool(self.夜世界满仓防空跑)
        self.启用自动休息 = bool(self.启用自动休息)
        for 字段名 in ("不闲研究优先级", "不闲建筑优先级"):
            原值 = getattr(self, 字段名)
            原值 = 原值 if isinstance(原值, list) else []
            setattr(self, 字段名, [
                项 for 项 in dict.fromkeys(str(值).strip() for 值 in 原值) if 项
            ])
        # 兼容旧配置，同时丢弃未知任务键并补齐新增任务。
        self.任务计划顺序 = 规范化任务计划顺序(self.任务计划顺序)
        # 只保留已登记的兵种并去重，旧配置或手改数据库不会带入未知名字。
        from 任务流程.军队配置.兵种资料 import 可选兵种名称, 可选法术名称, 攻城列表
        from 任务流程.军队配置.阵容预设 import 预设选项, 自定义
        已选 = self.配兵兵种 if isinstance(self.配兵兵种, list) else []
        self.配兵兵种 = [名 for 名 in dict.fromkeys(map(str, 已选)) if 名 in 可选兵种名称]
        已选法术 = self.配兵法术 if isinstance(self.配兵法术, list) else []
        self.配兵法术 = [名 for 名 in dict.fromkeys(map(str, 已选法术)) if 名 in 可选法术名称]
        if self.配兵攻城 not in 攻城列表:
            self.配兵攻城 = ""
        if self.阵容预设 not in 预设选项:
            self.阵容预设 = 自定义
        for 字段名, 默认值, 最小值, 最大值 in (
            ("内存保护提交额度阈值MB", 1536, 256, 32768),
            ("最大搜索次数", 150, 1, 2000),
            ("最长搜索分钟", 15, 1, 120),
            ("YOLO连续失败熔断次数", 10, 1, 200),
            ("未知页面待命通知秒数", 180, 0, 86400),
            ("自适应评分候选数上限", 15, 1, 100),
            ("黑水优先最低黑油", 11000, 0, 30000),
            ("黑水优先前期候选数上限", 25, 1, 150),
            ("黑水优先放宽后最低黑油", 6500, 0, 30000),
            ("黑水优先放宽候选数上限", 55, 1, 200),
            ("搜索目标递减间隔次数", 10, 1, 50),
            ("搜索目标最低下限", 100000, 0, 2000000),
            ("集中主力目标上限", 2, 1, 6),
            ("刷墙资源阈值比例", 90, 50, 100),
            ("夜世界刷墙停止阈值比例", 90, 50, 98),
            ("战后稳定暂停秒", 3, 0, 30),
            ("单次顺手刷墙上限", 2, 1, 2),
            ("模型空闲释放秒数", 600, 0, 86400),
            ("连续运行休息分钟", 90, 10, 720),
            ("单次休息分钟", 10, 1, 180),
            ("异常现场保留份数", 30, 0, 500),
            ("不闲检查间隔分钟", 60, 10, 720),
            ("夜世界每日星级奖励次数", 1, 1, 5),
            ("夜世界星星每日最多场次", 12, 1, 40),
            ("主世界星级奖励每日最多场次", 15, 1, 40),
            ("都城金币捐献起点", 0, 0, 10_000_000),
            ("都城捐献检查间隔分钟", 360, 30, 1440),
            ("都城突袭每轮最多出击", 6, 1, 6),
            ("都城突袭检查间隔分钟", 60, 15, 720),
        ):
            数值 = self._安全整型(getattr(self, 字段名), 默认值)
            setattr(self, 字段名, max(最小值, min(最大值, 数值)))
        for 字段名, 默认值, 最小值, 最大值 in (
            ("资源易窃取最低评分", 5.0, 0.0, 9.5),
            ("资源边缘距离阈值", 80.0, 20.0, 200.0),
            ("自适应最低资源评分", 6.0, 0.0, 9.5),
            ("自适应最低高价值可达折算", 0.50, 0.0, 0.95),
            ("搜索目标每次降幅比例", 0.10, 0.01, 0.50),
        ):
            try:
                原始 = getattr(self, 字段名)
                if isinstance(原始, bool) or 原始 is None:
                    数值 = 默认值
                else:
                    数值 = float(原始)
                if not math.isfinite(数值):
                    数值 = 默认值
            except (TypeError, ValueError, OverflowError):
                数值 = 默认值
            setattr(self, 字段名, max(最小值, min(最大值, 数值)))
                        # "com.tencent.tmgp.supercell.clashofclans")

@dataclass
class 运行时状态:
    记录时间: float
    状态数据: Dict[str, Any]  # 使用中文键存储状态


# 回滚到旧版本时，旧代码仍按“机器人标志 = 'robot_1'”读写，所以列保留并固定默认值。
旧版兼容标志 = "robot_1"

# 表名仍叫“机器人设置”：改表名会让回滚后的旧版本读不到设置。
_单账号建表语句: Dict[str, str] = {
    "运行时状态": f"""
        CREATE TABLE IF NOT EXISTS {{表名}} (
            记录ID INTEGER PRIMARY KEY AUTOINCREMENT,
            机器人标志 TEXT NOT NULL DEFAULT '{旧版兼容标志}',
            记录时间 REAL NOT NULL,
            状态类型 TEXT NOT NULL,
            状态值 TEXT NOT NULL
        )""",
    "任务日志": f"""
        CREATE TABLE IF NOT EXISTS {{表名}} (
            记录ID INTEGER PRIMARY KEY AUTOINCREMENT,
            机器人标志 TEXT NOT NULL DEFAULT '{旧版兼容标志}',
            日志内容 TEXT,
            记录时间 REAL NOT NULL,
            下次超时 REAL NOT NULL
        )""",
    "机器人设置": f"""
        CREATE TABLE IF NOT EXISTS {{表名}} (
            机器人标志 TEXT PRIMARY KEY DEFAULT '{旧版兼容标志}',
            设置JSON TEXT
        )""",
}

_单账号索引语句 = (
    "CREATE INDEX IF NOT EXISTS idx_运行时状态_类型记录 ON 运行时状态 (状态类型, 记录ID DESC)",
    "CREATE INDEX IF NOT EXISTS idx_任务日志_时间 ON 任务日志 (记录时间 DESC)",
)


def _列有默认值(conn: sqlite3.Connection, 表名: str) -> bool:
    for 行 in conn.execute(f"PRAGMA table_info({表名})"):
        if 行[1] == "机器人标志":
            return 行[4] is not None
    return True


def _挑选保留标志(conn: sqlite3.Connection) -> Optional[str]:
    """旧库里有多份配置时选一份保留：最近有日志的优先，其次旧版兼容标志，再按名称。"""
    最新 = conn.execute(
        "SELECT 机器人标志 FROM 任务日志 ORDER BY 记录时间 DESC, 记录ID DESC LIMIT 1"
    ).fetchone()
    if 最新 is not None:
        return str(最新[0])
    有设置 = [str(行[0]) for 行 in conn.execute("SELECT 机器人标志 FROM 机器人设置 ORDER BY 机器人标志")]
    if 有设置:
        return 旧版兼容标志 if 旧版兼容标志 in 有设置 else 有设置[0]
    状态 = [str(行[0]) for 行 in conn.execute(
        "SELECT DISTINCT 机器人标志 FROM 运行时状态 ORDER BY 机器人标志"
    )]
    if 状态:
        return 旧版兼容标志 if 旧版兼容标志 in 状态 else 状态[0]
    return None


class 任务数据库:
    """集成化数据库管理（单账号）。"""

    @staticmethod
    def _规范化玩家设置JSON(设置JSON: dict) -> dict:
        """把历史/临时配置清洗成当前 ``玩家设置`` 可接受的字段。

        旧版本曾使用 ``是否刷墙``，当前字段已经统一为 ``开启刷墙``。
        另外，UI 或维护脚本给 dataclass 实例动态挂载的临时属性不应被
        序列化，否则下一次启动会在 dataclass 构造阶段抛出
        ``unexpected keyword argument``，表现为“保存配置后机器人无法启动”。
        """
        if not isinstance(设置JSON, dict):
            return {}
        当前字段 = {项.name for 项 in fields(玩家设置)}
        规范化 = {键: 值 for 键, 值 in 设置JSON.items() if 键 in 当前字段}
        if "是否刷墙" in 设置JSON:
            规范化["开启刷墙"] = bool(设置JSON["是否刷墙"])
        return 规范化

    @staticmethod
    def 默认数据库路径():
        # 维护和受控实测需要让源码入口、GUI 与已发布 EXE 共用同一份
        # 正式数据库。旧实现只在 frozen 模式读取环境变量，源码入口设置
        # COCAUTO_DB_PATH 时仍悄悄打开 coc_robot/数据库/任务系统.db，
        # 容易造成“日志没更新、配置像丢失、测试读错库”的假故障。
        共享数据库 = os.environ.get("COCAUTO_DB_PATH", "").strip()
        if 共享数据库:
            共享数据库 = os.path.realpath(os.path.abspath(os.path.expandvars(共享数据库)))
            os.makedirs(os.path.dirname(共享数据库), exist_ok=True)
            return 共享数据库
        if getattr(sys, "frozen", False):
            if sys.platform == "darwin":
                from 工具包.运行路径 import 获取macOS数据根目录

                数据目录 = os.path.join(str(获取macOS数据根目录(创建=True)), "数据库")
                os.makedirs(数据目录, exist_ok=True)
                return os.path.join(数据目录, "任务系统.db")
            # 打包版只使用 EXE 旁的持久数据库。上级目录即使恰好有同名库，
            # 也可能是源码开发库；隔离测试或复制发布包时不能误写进去。
            # 确实要共享数据库时，由 COCAUTO_DB_PATH 显式指定。
            EXE目录 = os.path.dirname(os.path.abspath(sys.executable))
            数据目录 = os.path.join(EXE目录, "数据库")
            os.makedirs(数据目录, exist_ok=True)
            return os.path.join(数据目录, "任务系统.db")
        源码目录 = os.path.dirname(os.path.abspath(__file__))
        共享目录 = os.path.join(os.path.dirname(os.path.dirname(源码目录)), "数据库")
        共享路径 = os.path.join(共享目录, "任务系统.db")
        if os.path.isfile(共享路径):
            return 共享路径
        return os.path.join(源码目录, "任务系统.db")

    _最后日志缓存: dict = {}
    _最后日志锁 = threading.Lock()
    _已初始化WAL路径集合: set[str] = set()
    _WAL初始化锁 = threading.Lock()

    @property
    def _缓存键(self) -> str:
        路径 = str(self.文件路径)
        if 路径 == ":memory:":
            return 路径
        # rc180：长连接后每次操作都会取键；按路径文本缓存 realpath 结果，
        # 文件被替换由 _文件标识（inode）负责发现，不依赖这里。
        缓存 = self.__dict__.get("_缓存键缓存")
        if 缓存 is not None and 缓存[0] == 路径:
            return 缓存[1]
        键 = os.path.normcase(os.path.realpath(os.path.abspath(路径)))
        self.__dict__["_缓存键缓存"] = (路径, 键)
        return 键

    def __init__(self, 文件路径=None):
        self.文件路径 = 文件路径 or self.默认数据库路径()
        self._初始化表结构()
        self._执行数据迁移()

    def _按需初始化WAL(self, conn: sqlite3.Connection) -> None:
        """同一数据库路径确保可靠启用 WAL/synchronous/autocheckpoint 设置。"""
        # synchronous 与 busy_timeout 是连接级设置，每个新连接都必须设；
        # 只有确认 journal_mode 实际切入 WAL 后才缓存该路径。
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA synchronous=NORMAL")
        # rc180：长连接不再频繁关闭，WAL 文件不会随最后一个连接关闭而截断；
        # checkpoint 后把 -wal 截到 64MB 以内，避免长时间运行后留下巨大的 WAL。
        conn.execute("PRAGMA journal_size_limit=67108864")
        路径文本 = str(self.文件路径)
        if 路径文本 == ":memory:":
            return
        键 = self._缓存键
        if 键 in self._已初始化WAL路径集合:
            return
        with self._WAL初始化锁:
            if 键 in self._已初始化WAL路径集合:
                return
            模式行 = conn.execute("PRAGMA journal_mode=WAL").fetchone()
            conn.execute("PRAGMA wal_autocheckpoint=1000")
            实际模式 = str(模式行[0]).strip().lower() if 模式行 else ""
            if 实际模式 == "wal":
                self._已初始化WAL路径集合.add(键)

    # rc180 P8：每个线程复用一条长连接（按数据库文件区分）。旧实现每次操作
    # connect → PRAGMA → close，WAL 下最后一个连接关闭会触发 checkpoint + fsync，
    # 等于每条日志都刷一次主库。语义保持不变：
    # - 每次操作结束时若调用方没有 commit，照旧回滚（等同旧版 close 丢弃未提交事务）；
    # - 文件被删除/替换（inode 变化）时自动重连，不会写到旧文件；
    # - ``:memory:`` 仍然每次新建连接（旧行为）；
    # - 线程结束时 threading.local 回收连接；``关闭本线程连接()`` 可显式关闭。
    _线程连接 = threading.local()

    def _文件标识(self):
        try:
            信息 = os.stat(self.文件路径)
            return (信息.st_dev, 信息.st_ino)
        except OSError:
            return None

    def _取线程连接(self) -> tuple[sqlite3.Connection, bool]:
        连接表 = getattr(self._线程连接, "表", None)
        if 连接表 is None:
            连接表 = {}
            self._线程连接.表 = 连接表
        键 = self._缓存键
        现有 = 连接表.get(键)
        标识 = self._文件标识()
        if 现有 is not None:
            conn, 旧标识 = 现有
            if 标识 is not None and 标识 == 旧标识:
                return conn, False
            连接表.pop(键, None)
            try:
                conn.close()
            except Exception:
                pass
        conn = sqlite3.connect(
            self.文件路径,
            check_same_thread=False,
            timeout=15
        )
        try:
            self._按需初始化WAL(conn)
        except Exception:
            conn.close()
            raise
        标识 = self._文件标识()
        if 标识 is not None:
            连接表[键] = (conn, 标识)
            return conn, False
        # 拿不到文件标识（极少见）：不缓存，按旧方式用完即关。
        return conn, True

    def 关闭本线程连接(self) -> None:
        连接表 = getattr(self._线程连接, "表", None) or {}
        现有 = 连接表.pop(self._缓存键, None)
        if 现有 is not None:
            try:
                现有[0].close()
            except Exception:
                pass

    @contextmanager
    def _获取连接(self):
        """获取当前线程的长连接；操作结束时回滚未提交的事务（与旧版 close 等价）。"""
        if str(self.文件路径) == ":memory:":
            conn = sqlite3.connect(self.文件路径, check_same_thread=False, timeout=15)
            try:
                self._按需初始化WAL(conn)
                yield conn
            finally:
                conn.close()
            return
        conn, 一次性 = self._取线程连接()
        正常结束 = False
        try:
            yield conn
            正常结束 = True
        finally:
            try:
                if conn.in_transaction:
                    conn.rollback()
            except Exception:
                正常结束 = False
            if 一次性 or not 正常结束:
                # 出错后不复用这条连接，下次重新打开，避免残留状态。
                if not 一次性:
                    连接表 = getattr(self._线程连接, "表", None) or {}
                    if 连接表.get(self._缓存键, (None,))[0] is conn:
                        连接表.pop(self._缓存键, None)
                try:
                    conn.close()
                except Exception:
                    pass

    def _初始化表结构(self):
        """初始化所有数据库表。

        程序只控制一个游戏账号，代码里不再区分“机器人”。三张旧表仍保留
        ``机器人标志`` 这一列（固定默认值 ``旧版兼容标志``），只为了回滚到旧版本
        时旧代码还能按原来的 SQL 读写；新代码的 SQL 一律不提这一列。
        """
        with self._获取连接() as conn:
            for 表名, 建表 in _单账号建表语句.items():
                conn.execute(建表.format(表名=表名))
            self._迁移为单账号(conn)
            for 索引 in _单账号索引语句:
                conn.execute(索引)

            # 系统配置表（用于存储协议同意状态等全局配置）
            conn.execute("""
                CREATE TABLE IF NOT EXISTS 系统配置 (
                    配置键 TEXT PRIMARY KEY,
                    配置值 TEXT,
                    更新时间 REAL
                )""")
            conn.commit()

    def _迁移为单账号(self, conn: sqlite3.Connection) -> None:
        """旧库的三张表按“机器人标志”区分多份配置；一次性改成单账号。

        - 只保留一份配置及其日志/状态：最近一次有运行日志的那份；没有日志时优先
          ``旧版兼容标志``，再按名称取第一份（与旧版界面的选用规则一致）。
        - 重建表，让这一列有默认值，新代码插入时不用再填。
        - 迁移前把整个数据库复制一份到同目录 ``任务系统.db.bak_单账号迁移``。
        已迁移的库（列已有默认值）直接跳过。
        """
        if all(_列有默认值(conn, 表名) for 表名 in _单账号建表语句):
            return
        保留标志 = _挑选保留标志(conn)
        conn.commit()
        self._迁移前备份(conn)
        conn.execute("BEGIN IMMEDIATE")
        try:
            for 表名, 建表 in _单账号建表语句.items():
                if _列有默认值(conn, 表名):
                    continue
                列 = [行[1] for 行 in conn.execute(f"PRAGMA table_info({表名})")]
                其它列 = [名 for 名 in 列 if 名 != "机器人标志"]
                临时表 = f"{表名}_单账号迁移"
                conn.execute(f"DROP TABLE IF EXISTS {临时表}")
                conn.execute(建表.format(表名=临时表))
                列文本 = ", ".join(其它列)
                if 保留标志 is not None and 其它列:
                    conn.execute(
                        f"INSERT INTO {临时表} ({列文本}) SELECT {列文本} FROM {表名} "
                        "WHERE 机器人标志 = ?",
                        (保留标志,),
                    )
                conn.execute(f"DROP TABLE {表名}")
                conn.execute(f"ALTER TABLE {临时表} RENAME TO {表名}")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        with 任务数据库._最后日志锁:
            任务数据库._最后日志缓存.pop(self._缓存键, None)

    def _迁移前备份(self, conn: sqlite3.Connection) -> None:
        路径 = str(self.文件路径)
        if 路径 == ":memory:" or not os.path.isfile(路径):
            return
        备份路径 = 路径 + ".bak_单账号迁移"
        if os.path.exists(备份路径):
            return
        目标 = sqlite3.connect(备份路径)
        try:
            conn.backup(目标)
        finally:
            目标.close()

    def _执行数据迁移(self):
        """执行数据库字段迁移，确保兼容性

        迁移内容：
        - 欲升级的英雄 -> 欲升级的英雄或建筑
        """
        字段映射 = {
            "欲升级的英雄": "欲升级的英雄或建筑"
        }

        with self._获取连接() as conn:
            结果列表 = conn.execute("SELECT 设置JSON FROM 机器人设置 LIMIT 1").fetchall()
            已补指定兵种 = conn.execute(
                "SELECT 1 FROM 系统配置 WHERE 配置键 = ?", (部落竞赛补指定兵种迁移键,)
            ).fetchone() is not None

            for (设置JSON,) in 结果列表:
                配置字典 = json.loads(设置JSON)
                需要更新 = False

                # 检查并迁移旧字段名
                for 旧字段名, 新字段名 in 字段映射.items():
                    if 旧字段名 in 配置字典:
                        # 如果新字段名不存在，则迁移旧值
                        if 新字段名 not in 配置字典:
                            配置字典[新字段名] = 配置字典[旧字段名]
                        # 删除旧字段名
                        del 配置字典[旧字段名]
                        需要更新 = True

                # 升级完成确认是用户明确要求的自动处理功能。旧版本配置
                # 没有这个字段时迁移为开启；用户之后在 UI 中关闭后会
                # 持久化为 False，不会被后续启动重新打开。
                if "是否自动确认升级完成" not in 配置字典:
                    配置字典["是否自动确认升级完成"] = True
                    需要更新 = True

                # 只给原本已启用多人胜利任务的自定义白名单补充指定兵种子类；
                # 曾主动关闭胜利任务的配置保持不变，之后仍可在设置页手动开启。
                if not 已补指定兵种:
                    白名单 = 配置字典.get("部落竞赛任务白名单")
                    if (
                        isinstance(白名单, list)
                        and "多人对战胜利" in 白名单
                        and "指定兵种" not in 白名单
                    ):
                        配置字典["部落竞赛任务白名单"] = list(白名单) + ["指定兵种"]
                        需要更新 = True

                # 如果有修改，保存回数据库
                if 需要更新:
                    conn.execute("UPDATE 机器人设置 SET 设置JSON = ?", (json.dumps(配置字典),))

            if not 已补指定兵种:
                conn.execute(
                    "INSERT OR REPLACE INTO 系统配置 VALUES (?, ?, ?)",
                    (部落竞赛补指定兵种迁移键, "1", time.time()),
                )
            if 结果列表 or not 已补指定兵种:
                conn.commit()
    def 记录日志(self, 日志内容: str, 下次超时: float):
        """原子化日志记录
        下次超时:为下次超时的时间戳
        """
        记录时间 = time.time()
        with self._获取连接() as conn:
            conn.execute(
                "INSERT INTO 任务日志 (日志内容, 记录时间, 下次超时) VALUES (?, ?, ?)",
                (日志内容, 记录时间, 下次超时)
            )

            conn.commit()
        # 心跳检查每秒都要读“最后一条日志”。本进程写入的日志同时缓存到
        # 内存，监控线程直接读缓存，不再每秒为每个机器人打开 SQLite。
        # 缓存按数据库文件共享，多个 任务数据库 实例写入同一文件也一致。
        with 任务数据库._最后日志锁:
            任务数据库._最后日志缓存[self._缓存键] = 任务日志(日志内容, 记录时间, 下次超时)
        return 记录时间

    def 读取最后日志(self) -> 任务日志:
        """获取最后有效日志（优先读本进程内存缓存）"""
        with 任务数据库._最后日志锁:
            缓存 = 任务数据库._最后日志缓存.get(self._缓存键)
        if 缓存 is not None:
            return 缓存
        with self._获取连接() as conn:
            结果 = conn.execute(
                "SELECT 日志内容, 记录时间, 下次超时 FROM 任务日志 ORDER BY 记录ID DESC LIMIT 1"
            ).fetchone()
        return 任务日志(*结果) if 结果 else None

    def 查询日志历史(self, *, 起始时间: float = 0, 截止时间: float = None, 最大条数: int = 100) -> List[任务日志]:
        """查询用户的历史日志（可指定时间范围与返回数量）"""
        if 截止时间 is None:
            截止时间 = time.time()
        with self._获取连接() as conn:
            结果列表 = conn.execute("""
                SELECT 日志内容, 记录时间, 下次超时
                FROM 任务日志
                WHERE 记录时间 BETWEEN ? AND ?
                ORDER BY 记录时间 DESC
                LIMIT ?
            """, (起始时间, 截止时间, 最大条数)).fetchall()
        return [任务日志(*行) for 行 in 结果列表]

    # ==== 设置管理 ====
    def 保存设置(self, 设置: 玩家设置):
        """保存玩家设置（只有一份）。"""
        设置JSON = self._规范化玩家设置JSON(dict(getattr(设置, "__dict__", {})))
        with self._获取连接() as conn:
            conn.execute("DELETE FROM 机器人设置")
            conn.execute("INSERT INTO 机器人设置 (设置JSON) VALUES (?)", (json.dumps(设置JSON),))
            conn.commit()

    def 获取设置(self) -> 玩家设置:
        """读取玩家设置；还没保存过时返回默认设置。"""
        with self._获取连接() as conn:
            结果 = conn.execute("SELECT 设置JSON FROM 机器人设置 LIMIT 1").fetchone()
        if not 结果:
            return 玩家设置()
        原始设置 = json.loads(结果[0])
        return 玩家设置(**self._规范化玩家设置JSON(原始设置))

    def 已有设置(self) -> bool:
        with self._获取连接() as conn:
            return conn.execute("SELECT 1 FROM 机器人设置 LIMIT 1").fetchone() is not None

    # ==== 状态操作 ====
    def 更新状态(self, 状态类型: str, 状态数据: Any):
        """更新运行状态；滚动摘要复用最新行，其余状态保留逐条历史。"""
        状态值 = json.dumps(状态数据, ensure_ascii=False, separators=(",", ":"))
        记录时间 = time.time()
        with self._获取连接() as conn:
            if 状态类型 in 仅保留最新快照的状态类型:
                最新记录 = conn.execute(
                    """SELECT 记录ID FROM 运行时状态
                       WHERE 状态类型 = ?
                       ORDER BY 记录ID DESC LIMIT 1""",
                    (状态类型,),
                ).fetchone()
                if 最新记录:
                    conn.execute(
                        """UPDATE 运行时状态
                           SET 记录时间 = ?, 状态值 = ?
                           WHERE 记录ID = ?""",
                        (记录时间, 状态值, 最新记录[0]),
                    )
                else:
                    conn.execute(
                        """INSERT INTO 运行时状态 (记录时间, 状态类型, 状态值)
                           VALUES (?, ?, ?)""",
                        (记录时间, 状态类型, 状态值),
                    )
            else:
                conn.execute(
                    """INSERT INTO 运行时状态 (记录时间, 状态类型, 状态值)
                       VALUES (?, ?, ?)""",
                    (记录时间, 状态类型, 状态值),
                )
                保留上限 = 历史状态最大保留条数.get(状态类型)
                if 保留上限 and 保留上限 > 0:
                    conn.execute(
                        """DELETE FROM 运行时状态
                           WHERE 状态类型 = ?
                             AND 记录ID NOT IN (
                                 SELECT 记录ID FROM 运行时状态
                                 WHERE 状态类型 = ?
                                 ORDER BY 记录ID DESC LIMIT ?
                             )""",
                        (状态类型, 状态类型, int(保留上限)),
                    )
            conn.commit()

    def 获取所有状态类型(self) -> List[str]:
        """从数据库动态获取所有出现过的状态类型"""
        with self._获取连接() as conn:
            结果 = conn.execute(
                "SELECT DISTINCT 状态类型 FROM 运行时状态 ORDER BY 状态类型"
            ).fetchall()
        return [行[0] for 行 in 结果] if 结果 else []

    def 获取最新完整状态(self) -> 运行时状态:
        """合并所有类型的最新状态"""
        完整状态 = {}
        状态类型列表 = self.获取所有状态类型()
        with self._获取连接() as conn:
            for 类型 in 状态类型列表:
                结果 = conn.execute("""
                    SELECT 状态值
                    FROM 运行时状态
                    WHERE 状态类型 = ?
                    ORDER BY 记录ID DESC
                    LIMIT 1
                """, (类型,)).fetchone()
                if 结果:
                    完整状态[类型] = json.loads(结果[0])
        return 运行时状态(记录时间=time.time(), 状态数据=完整状态)

    def 获取近期家乡资源峰值(self, *, 条数: int = 500) -> dict:
        """历史实测值是容量的下界；用于排除猜测容量造成的误停。"""
        峰值 = {"金币": 0, "圣水": 0, "黑油": 0}
        with self._获取连接() as conn:
            记录 = conn.execute(
                """SELECT 状态值 FROM 运行时状态
                WHERE 状态类型 = '家乡资源'
                ORDER BY 记录ID DESC LIMIT ?""",
                (条数,),
            ).fetchall()
        for (状态值,) in 记录:
            try:
                资源 = json.loads(状态值)
                if not isinstance(资源, dict) or 资源.get("识别成功") is False:
                    continue
                for 类型 in 峰值:
                    峰值[类型] = max(峰值[类型], int(资源.get(类型, 0)))
            except (TypeError, ValueError, OverflowError, json.JSONDecodeError):
                continue
        return 峰值

    def 获取近期夜世界资源峰值(self, *, 条数: int = 500) -> dict:
        """读取近期已确认的夜世界资源峰值，过滤超上限 OCR 误读。"""
        from 工具包.工具函数 import 夜世界单项资源合理上限

        峰值 = {"金币": 0, "圣水": 0}
        with self._获取连接() as conn:
            记录 = conn.execute(
                """SELECT 状态值 FROM 运行时状态
                WHERE 状态类型 = '夜世界资源'
                ORDER BY 记录ID DESC LIMIT ?""",
                (条数,),
            ).fetchall()
        for (状态值,) in 记录:
            try:
                资源 = json.loads(状态值)
                if not isinstance(资源, dict) or 资源.get("识别成功") is False:
                    continue
                for 类型 in 峰值:
                    数值 = int(资源.get(类型, 0))
                    if 0 < 数值 <= 夜世界单项资源合理上限:
                        峰值[类型] = max(峰值[类型], 数值)
            except (TypeError, ValueError, OverflowError, json.JSONDecodeError):
                continue
        return 峰值


    # ==== 系统配置操作 ====
    def 检查协议是否已同意(self) -> bool:
        """检查用户是否已同意协议"""
        with self._获取连接() as conn:
            结果 = conn.execute(
                "SELECT 配置值 FROM 系统配置 WHERE 配置键 = ?",
                ("协议已同意",)
            ).fetchone()
        return 结果 is not None and 结果[0] == "true"

    def 保存协议同意记录(self):
        """保存用户同意协议的记录"""
        with self._获取连接() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO 系统配置 VALUES (?, ?, ?)",
                ("协议已同意", "true", time.time())
            )
            conn.commit()

    def 撤销协议同意(self):
        """撤销用户协议同意记录，下次启动将重新显示协议"""
        with self._获取连接() as conn:
            conn.execute(
                "DELETE FROM 系统配置 WHERE 配置键 = ?",
                ("协议已同意",)
            )
            conn.commit()

    def 读取系统配置(self, 配置键: str, 默认值: Optional[str] = None) -> Optional[str]:
        """读取一条全局配置（字符串）；不存在时返回默认值。"""
        with self._获取连接() as conn:
            结果 = conn.execute(
                "SELECT 配置值 FROM 系统配置 WHERE 配置键 = ?", (str(配置键),)
            ).fetchone()
        return 结果[0] if 结果 is not None else 默认值

    def 保存系统配置(self, 配置键: str, 配置值: str) -> None:
        with self._获取连接() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO 系统配置 VALUES (?, ?, ?)",
                (str(配置键), str(配置值), time.time()),
            )
            conn.commit()

    def 获取状态历史(self, *,
                     状态类型: Optional[str] = None,
                     起始时间: float = 0,
                     截止时间: float = None,
                     最大条数: int = 500) -> List[Dict]:
        """通用历史查询"""
        截止时间 = 截止时间 or time.time()
        查询参数 = [起始时间, 截止时间, 最大条数]
        类型条件 = ""

        if 状态类型:
            类型条件 = "AND 状态类型 = ?"
            查询参数.insert(2, 状态类型)

        with self._获取连接() as conn:
            records = conn.execute(f"""
                SELECT 记录时间, 状态类型, 状态值
                FROM 运行时状态
                WHERE 记录时间 BETWEEN ? AND ?
                  {类型条件}
                ORDER BY 记录时间 DESC
                LIMIT ?
            """, 查询参数).fetchall()

        return [{
            "时间": row[0],
            "类型": row[1],
            "数据": json.loads(row[2])
        } for row in records]

    # ==== 按版本号统计三星率与平均摧毁率（复用单行最新快照，避免表膨胀） ====
    @staticmethod
    def _规范化版本键(版本号: Optional[str]) -> str:
        文本 = str(版本号 or "").strip()
        if "·" in 文本:
            文本 = 文本.split("·", 1)[0].strip()
        return 文本 or "unknown"

    def 获取版本战斗统计(self) -> Dict[str, Any]:
        """读取按版本号聚合的战斗统计快照（场次、三星率、平均摧毁率）。"""
        状态 = self.获取最新完整状态()
        数据 = getattr(状态, "状态数据", None)
        快照 = 数据.get("版本战斗统计") if isinstance(数据, dict) else None
        return dict(快照) if isinstance(快照, dict) else {}

    def 更新版本战斗统计(
        self,
        *,
        版本号: Optional[str],
        世界: str = "主世界",
        星数: Optional[int] = None,
        摧毁率: Optional[int] = None,
        最多保留版本数: int = 20,
    ) -> Dict[str, Any]:
        """按版本号累计场次、三星率与平均摧毁率，复用运行时状态单行快照避免膨胀。"""
        版本键 = self._规范化版本键(版本号)
        世界键 = "夜世界" if str(世界 or "").strip() in {"夜世界", "建筑大师", "Builder Base"} else "主世界"
        总表 = self.获取版本战斗统计()
        版本项 = dict(总表.get(版本键) or {}) if isinstance(总表.get(版本键), dict) else {}

        def _累加桶(桶: Any) -> Dict[str, Any]:
            新桶 = dict(桶) if isinstance(桶, dict) else {}
            场次 = int(新桶.get("场次", 0) or 0) + 1
            三星场次 = int(新桶.get("三星场次", 0) or 0)
            if isinstance(星数, (int, float)) and int(星数) >= 3:
                三星场次 += 1
            有效摧毁场次 = int(新桶.get("有效摧毁率场次", 0) or 0)
            累计摧毁率 = float(新桶.get("累计摧毁率", 0.0) or 0.0)
            if isinstance(摧毁率, (int, float)) and 0 <= float(摧毁率) <= 200:
                有效摧毁场次 += 1
                累计摧毁率 += float(摧毁率)
            新桶["场次"] = 场次
            新桶["三星场次"] = 三星场次
            新桶["三星率"] = round((三星场次 / 场次) * 100.0, 1) if 场次 > 0 else 0.0
            新桶["有效摧毁率场次"] = 有效摧毁场次
            新桶["累计摧毁率"] = round(累计摧毁率, 1)
            新桶["平均摧毁率"] = (
                round(累计摧毁率 / 有效摧毁场次, 1) if 有效摧毁场次 > 0 else None
            )
            return 新桶

        版本项[世界键] = _累加桶(版本项.get(世界键))
        版本项["合计"] = _累加桶(版本项.get("合计"))
        版本项["最后更新时间"] = time.time()
        总表[版本键] = 版本项

        if len(总表) > max(1, int(最多保留版本数)):
            排序键 = sorted(
                总表.keys(),
                key=lambda k: float((总表.get(k) or {}).get("最后更新时间", 0.0) or 0.0),
                reverse=True,
            )[: max(1, int(最多保留版本数))]
            总表 = {k: 总表[k] for k in 排序键}

        self.更新状态("版本战斗统计", 总表)
        return 总表
