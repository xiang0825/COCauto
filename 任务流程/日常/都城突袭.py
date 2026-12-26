"""C2. 都城突袭周末自动出击（任务键 capital_raid）—— 骨架，必须实机校准后才运行。

只用免费出击次数，简化下兵：

1. 只在突袭周末窗口内运行（默认 UTC 周五 07:00 ～ 周一 07:00，JSON 可改）。
2. 主世界主页 → 进入都城（复用 C1 的 都城导航）→ 打开突袭页并 OCR 确认。
3. OCR 读「剩余出击次数」：读不出来或为 0 → 不出击；本周末记为已用完。
4. 「进攻」按钮区域过宝石图标 + 危险词护栏（付费/宝石入口一律不点）→ 点击。
5. OCR 确认已进入战斗页 → 按 JSON 的兵种栏格子逐个选中（每格过护栏），
   在 JSON 的下兵点上轮流点下（每点也过宝石护栏）→ 不点「结束战斗/放弃」，
   只轮询等待结算出现「回营/返回」→ 过护栏后点击。
6. 回到突袭页（或都城页时重新打开突袭页）继续下一次，直到达到每轮上限或次数用完。
7. 退出突袭页（安全关闭：先确认仍在突袭页）→ 返回主世界。

护栏：
- 资源/日常/都城突袭.json calibrated 不是 true，或兵种栏/下兵点为空 → 拒绝运行。
- 任何要点的区域出现宝石图标或「宝石/购买/跳过/重置/加速」字样一律不点；
  OCR 不可用时护栏拒绝点击。
- 停止事件置位后不再发任何点击；任何一步页面未确认（已进入都城后）→ 页面不可信。
"""

from __future__ import annotations

import cv2
import numpy as np
from 工具包.异常记录 import 记录当前异常
import re
import time
from datetime import datetime, timedelta, timezone

from 模块.都城策略 import 选择区域, 战术顺序
from 任务流程.日常 import 日常公共
from 任务流程.日常.都城捐金币 import 都城回家, 都城导航, 有效都城坐标
from 任务流程.活动 import 活动日历 as 活动日历模块

任务键 = "capital_raid"

默认参数 = {
    "calibrated": False,
    "点击后等待毫秒": 1500,
    # 突袭周末窗口（UTC）：周几用 Python 约定（周一=0 … 周五=4）。
    "周末开始周几": 4,
    "周末开始UTC小时": 7,
    "周末结束周几": 0,
    "周末结束UTC小时": 7,
    # 与 资源/日常/都城.json 同名键含义相同（校准值可直接抄过来）。
    "都城入口": [0, 0],
    "都城页确认区域": [200, 0, 600, 80],
    "都城页关键词": ["都城", "部落都城"],
    "返回按钮区域": [0, 500, 200, 600],
    "返回按钮关键词": ["返回", "回家"],
    # 都城页上的突袭入口按钮。
    "突袭入口区域": [600, 480, 800, 600],
    "突袭入口关键词": ["突袭周末", "参与突袭", "继续突袭"],
    "突袭页确认区域": [200, 0, 600, 90],
    "突袭页关键词": ["突袭周末", "突袭进行中"],
    # 剩余出击次数文字，例如「剩余出击 5/6」；取第一个数字为剩余次数。
    "剩余次数区域": [500, 470, 800, 540],
    "剩余次数正则": "(\\d+)\\s*/\\s*\\d+",
    "进攻按钮区域": [550, 520, 800, 600],
    "进攻按钮关键词": ["进攻", "攻击"],
    # 突袭页关闭点（点前会重新确认仍在突袭页）；[0, 0] 表示未配置。
    "退出突袭页点": [0, 0],
    # 战斗页确认：屏幕上出现这些字（只用于确认，绝不点击）。
    "战斗确认区域": [0, 480, 250, 600],
    "战斗确认关键词": ["结束战斗", "放弃"],
    # 兵种栏格子中心与下兵点（800x600）；为空时拒绝运行。
    "兵种栏格子": [],
    "下兵点": [],
    "战区列表": [],
    "法术计划": [],
    "防御模板": [],
    "战果区域": [],
    "每格下兵次数": 8,
    "下兵间隔毫秒": 150,
    "格子护栏半宽": 30,
    "格子护栏半高": 30,
    "下兵点护栏半径": 20,
    # 剩余次数本周末连续读不出达到此数即放弃本周末（与读到 0 一样记为用完）。
    "读不出次数上限": 3,
    "战斗最长秒": 240,
    "结算轮询毫秒": 3000,
    "结算区域": [200, 430, 600, 600],
    "结算关键词": ["回营", "返回"],
}


没成歇秒 = 1800.0


def 资源缺项(参数):
    if not 日常公共.已校准(参数):
        return "资源/日常/都城突袭.json 尚未实机校准（calibrated=false）"
    for 名称 in ("兵种栏格子", "下兵点"):
        点集 = 参数.get(名称)
        if not isinstance(点集, (list, tuple)) or not 点集:
            return f"{名称}未配置"
        for 点 in 点集:
            if not 有效都城坐标(点):
                return f"{名称}坐标无效"
    for 名称 in ("都城入口", "退出突袭页点"):
        if not 有效都城坐标(参数.get(名称)):
            return f"{名称}坐标未配置或无效"
    for 项 in 参数.get("战区列表", []):
        if (
            not isinstance(项, dict)
            or not 项.get("名称")
            or not _有效区域(项.get("区域"))
        ):
            return "战区缺少名称或区域"
    for 项 in 参数.get("法术计划", []):
        if not isinstance(项, dict) or not all(
            有效都城坐标(项.get(k)) for k in ("格", "落点")
        ):
            return "法术格或落点未校准"
        if 项["格"][1] < 500 or not 60 <= 项["落点"][1] < 470:
            return "法术位置超出范围"
    if 参数.get("战果区域") and not _有效区域(参数["战果区域"]):
        return "战果区域无效"
    return ""


def 读取参数() -> dict:
    return 日常公共.加载日常参数("都城突袭", 默认参数)


# ---------------------------------------------------------------- 时间窗口
def _周内小时(时刻: datetime) -> float:
    return 时刻.weekday() * 24 + 时刻.hour + 时刻.minute / 60 + 时刻.second / 3600


def _活动日历突袭特例判定(时刻: datetime, 日历: dict | None = None) -> bool | None:
    """若活动日历存在覆盖当周的 ``都城突袭`` 特例窗口，返回是否在窗口内；否则返回 None。"""
    try:
        配置 = 日历 if isinstance(日历, dict) else 活动日历模块.加载活动日历()
        if not isinstance(配置, dict):
            return None
        条目 = 活动日历模块._解析类型条目(配置, 类型="都城突袭")
        if not 条目:
            return None
        当周 = 时刻.isocalendar()[:2]
        覆盖本周 = False
        for 开始, 结束, _项 in 条目:
            if 开始 <= 时刻 < 结束:
                return True
            if 开始.isocalendar()[:2] == 当周 or 结束.isocalendar()[:2] == 当周:
                覆盖本周 = True
        if 覆盖本周:
            return False
        return None
    except Exception:
        记录当前异常()
        return None


def 是否突袭周末(
    时刻: datetime | None = None,
    参数: dict | None = None,
    *,
    日历: dict | None = None,
) -> bool:
    参数 = 参数 or 默认参数
    时刻 = 时刻 or datetime.now(timezone.utc)
    时刻 = 时刻.astimezone(timezone.utc)
    特例 = _活动日历突袭特例判定(时刻, 日历=日历)
    if 特例 is not None:
        return 特例
    开始 = int(参数["周末开始周几"]) * 24 + int(参数["周末开始UTC小时"])
    结束 = int(参数["周末结束周几"]) * 24 + int(参数["周末结束UTC小时"])
    当前 = _周内小时(时刻)
    if 开始 <= 结束:
        return 开始 <= 当前 < 结束
    return 当前 >= 开始 or 当前 < 结束  # 跨周（周五→周一）


def 本周末标识(时刻: datetime | None = None, 参数: dict | None = None) -> str:
    """当前（或最近一次）突袭周末开始那天的 UTC 日期，用于按周末记次数。"""
    参数 = 参数 or 默认参数
    时刻 = (时刻 or datetime.now(timezone.utc)).astimezone(timezone.utc)
    开始周几 = int(参数["周末开始周几"])
    开始小时 = int(参数["周末开始UTC小时"])
    相差天 = (时刻.weekday() - 开始周几) % 7
    开始 = (时刻 - timedelta(days=相差天)).replace(
        hour=开始小时, minute=0, second=0, microsecond=0
    )
    if 开始 > 时刻:
        开始 -= timedelta(days=7)
    return 开始.strftime("%Y-%m-%d")


def 活动时间表(时刻=None, 参数=None):
    """例行窗口按 UTC 配置计算，并按吉隆坡时间记账。特例仍由活动日历判定。"""
    参数 = 参数 or 默认参数
    开始 = datetime.fromisoformat(本周末标识(时刻, 参数)).replace(
        tzinfo=timezone.utc, hour=int(参数["周末开始UTC小时"])
    )
    结束 = 开始.replace(hour=int(参数["周末结束UTC小时"])) + timedelta(
        days=(int(参数["周末结束周几"]) - 开始.weekday()) % 7
    )
    if 结束 <= 开始:
        结束 += timedelta(days=7)
    return tuple(
        t.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
        for t in (开始, 结束, 开始 + timedelta(days=7))
    )


def 距突袭周末开始秒(时刻: datetime | None = None, 参数: dict | None = None) -> float:
    参数 = 参数 or 默认参数
    时刻 = (时刻 or datetime.now(timezone.utc)).astimezone(timezone.utc)
    开始 = int(参数["周末开始周几"]) * 24 + int(参数["周末开始UTC小时"])
    差 = (开始 - _周内小时(时刻)) % (7 * 24)
    return 差 * 3600


def 解析剩余次数(文本: str, 正则: str) -> int | None:
    文 = 日常公共.规范文本(文本).replace("／", "/")
    读数 = re.fullmatch(
        r"(?:剩余(?:出击|进攻|攻击)?(?:次数)?[:：]?)?([0-6])/([56])(?:次)?", 文
    )
    if not 读数 or int(读数[1]) > int(读数[2]):
        return None
    try:
        命中 = re.search(正则, 文)
        if 命中 and 命中[1] == 读数[1]:
            return int(读数[1])
    except (IndexError, TypeError, re.error):
        pass
    return None


def _有效区域(区):
    return (
        isinstance(区, (list, tuple))
        and len(区) == 4
        and all(type(n) is int for n in 区)
        and 0 <= 区[0] < 区[2] <= 800
        and 0 <= 区[1] < 区[3] <= 600
    )


def _不可进攻(文):
    return any(
        词 in 日常公共.规范文本(文)
        for 词 in (
            "锁",
            "鎖",
            "进攻中",
            "正在进攻",
            "正在攻擊",
            "正在攻击",
            "正在進攻",
            "观战",
            "觀戰",
            "摧毁",
            "摧毀",
            "已完成",
            "被占用",
        )
    )


def 选中栏星数(图):
    """800×600 选中战区栏。OCR 会将亮星和暗星都读成 ★，单独检查三个星心。"""
    if getattr(图, "shape", ()) != (600, 800, 3):
        return None
    # 灰色底栏和星心应形成明显反差，排除遮挡、转场与错位。
    底色 = 图[510:521, 318:330].mean()
    if not 150 <= 底色 <= 225:
        return None
    亮星 = 0
    for 序, x in enumerate((261, 282, 304)):
        星心 = 图[511:519, x - 3 : x + 3]
        if (星心.min(axis=2) >= 225).mean() >= 0.85:
            if 亮星 != 序:
                return None
            亮星 += 1
        elif (星心.max(axis=2) <= 100).mean() < 0.85:
            return None
    return 亮星


_战区别名表 = {
    "飞龙悬崖": "飞龙悬崖",
    "飞龙悬座": "飞龙悬崖",
    "龙悬崖": "飞龙悬崖",
    "龙悬座": "飞龙悬崖",
    "飞成悬崖": "飞龙悬崖",
    "飞龙悬星": "飞龙悬崖",
    "野蛮人兵营": "野蛮人兵营",
    "野童人兵营": "野蛮人兵营",
    "野童大兵营": "野蛮人兵营",
    "野蛮大兵营": "野蛮人兵营",
    "气球环礁": "气球环礁",
    "气球环雅": "气球环礁",
    "气球环递": "气球环礁",
    "气球环滩": "气球环礁",
    "建筑工人工坊": "建筑工人工坊",
    "建筑工": "建筑工人工坊",
    "工人工坊": "建筑工人工坊",
    "戈仑石场": "戈仑石场",
    "戈伦石场": "戈仑石场",
    "都城之巅": "都城之巅",
    "都城之顶": "都城之巅",
    "法师山谷": "法师山谷",
    "骷髅公园": "骷髅公园",
    "哥布林矿井": "哥布林矿井",
}


def 规范战区名(文: str) -> str:
    标 = 日常公共.规范文本(文)
    return _战区别名表.get(标, 标)


def 扫描都城兵栏(图) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """按 800×600 战斗底栏顶部色带识别当前仍有余量的兵种格（蓝）与法术格（紫）。"""
    if not isinstance(图, np.ndarray) or 图.shape != (600, 800, 3):
        return [], []
    兵格: list[tuple[int, int]] = []
    法术格: list[tuple[int, int]] = []
    for 序 in range(11):
        cx = 93 + 序 * 63
        if cx + 22 > 800:
            break
        带 = 图[496:512, cx - 22 : cx + 22]
        饱和度 = float(cv2.cvtColor(带, cv2.COLOR_BGR2HSV)[:, :, 1].mean())
        if 饱和度 < 35.0:
            continue
        蓝占比 = float(((带[:, :, 0] > 165) & (带[:, :, 2] < 105)).mean())
        紫占比 = float(
            ((带[:, :, 0] > 165) & (带[:, :, 2] > 105) & (带[:, :, 1] < 105)).mean()
        )
        if 紫占比 >= 0.22:
            法术格.append((cx, 540))
        elif 蓝占比 >= 0.35:
            兵格.append((cx, 540))
    return 兵格, 法术格


def 槽位仍有余量(图, 格: tuple[int, int], *, 是法术: bool = False) -> bool:
    if not isinstance(图, np.ndarray) or 图.shape != (600, 800, 3):
        return False
    cx = int(格[0])
    if cx - 22 < 0 or cx + 22 > 800:
        return False
    带 = 图[496:512, cx - 22 : cx + 22]
    饱和度 = float(cv2.cvtColor(带, cv2.COLOR_BGR2HSV)[:, :, 1].mean())
    if 饱和度 < 35.0:
        return False
    if 是法术:
        return float(
            ((带[:, :, 0] > 165) & (带[:, :, 2] > 105) & (带[:, :, 1] < 105)).mean()
        ) >= 0.10            # 法术卡选中后抬高变亮，占比只剩 0.18 左右；用完的是 0（12/25 因此剩 3 瓶没放）
    return float(((带[:, :, 0] > 165) & (带[:, :, 2] < 105)).mean()) >= 0.25


def 进攻按钮变灰(图) -> bool:
    """选中战区后底栏中间的「进攻」：能打是红的（灰占比 0.01），打出去以后整颗变灰（1.0）。"""
    if not isinstance(图, np.ndarray) or 图.shape != (600, 800, 3):
        return False
    return float((cv2.cvtColor(图[512:552, 436:508], cv2.COLOR_BGR2HSV)[:, :, 1] < 40).mean()) >= 0.9


def 探测都城可下兵点(图, 最多点数: int = 20) -> list[tuple[int, int]]:
    """从都城战斗图白虚线外围可下兵草地采样落点（避开顶栏、底栏与红区）。"""
    if not isinstance(图, np.ndarray) or 图.shape != (600, 800, 3):
        return []
    区 = 图[110:445, 90:700]
    hsv = cv2.cvtColor(区, cv2.COLOR_BGR2HSV)
    白边 = (hsv[:, :, 1] < 55) & (hsv[:, :, 2] > 195)
    草地 = (
        (hsv[:, :, 0] >= 36)
        & (hsv[:, :, 0] <= 51)
        & (hsv[:, :, 1] >= 70)
        & (hsv[:, :, 1] <= 185)
        & (hsv[:, :, 2] >= 95)
        & (hsv[:, :, 2] <= 185)
    )
    闭合 = cv2.morphologyEx(草地.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    去噪 = cv2.morphologyEx(闭合, cv2.MORPH_OPEN, np.ones((11, 11), np.uint8)) > 0
    近白 = cv2.dilate(
        白边.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (61, 61))
    ) > 0
    候选 = 去噪 & 近白
    点们: list[tuple[int, int]] = []
    for gy in range(0, 335, 24):
        for gx in range(0, 610, 28):
            子 = 候选[gy : gy + 24, gx : gx + 28]
            if 子.mean() > 0.45:
                sy, sx = np.where(子)
                x = int(90 + gx + float(sx.mean()))
                y = int(110 + gy + float(sy.mean()))
                # 避开左下「结束战斗」按钮区
                if x < 145 and y > 400:
                    continue
                点们.append((x, y))
    if len(点们) > 最多点数:
        步长 = len(点们) / 最多点数
        点们 = [点们[int(i * 步长)] for i in range(最多点数)]
    return 点们


def _禁发起(文):
    文 = 日常公共.规范文本(文)
    return any(
        词 in 文
        for 词 in (
            "发起",
            "發起",
            "开启突袭",
            "开始突袭",
            "报名",
            "報名",
            "launchraid",
            "startraid",
        )
    ) or 日常公共.含危险词(文)


def _同一处(甲, 乙) -> bool:
    """两帧读到的是不是同一样东西：字和数要一致，位置差几个像素不算变（OCR 框每帧都会抖一点，rc382）。"""
    if not 甲 or not 乙:
        return False
    *字甲, 点甲 = 甲
    *字乙, 点乙 = 乙
    return 字甲 == 字乙 and bool(点甲) and bool(点乙) and max(abs(点甲[0] - 点乙[0]), abs(点甲[1] - 点乙[1])) <= 8


class 都城突袭任务(都城导航):
    日志前缀 = "都城突袭"
    最多重选 = 3            # 选好的战区被队友抢先打了，换一个再选；一趟最多这么多次
    整屏复核秒 = 6.0        # 下兵时每隔这么久有一下走通用护栏，看整屏有没有弹窗、电脑内存够不够

    def __init__(self, 上下文, 参数: dict | None = None, 现在: datetime | None = None):
        self.上下文 = 上下文
        self.数据库 = 上下文.数据库
        self.参数 = 参数 if 参数 is not None else 读取参数()
        self.现在 = 现在  # 测试注入；None 表示真实时间
        self.已进入都城 = False
        self.本轮出击 = 0
        self.本轮战果 = []
        self._上次剩余 = None
        self._首次清区待核对 = False
        self._已清区 = False
        self._已核对奖励 = False
        self._战前进度 = None
        self._战前星数 = None
        self._战区 = None
        self._起点 = None
        self._未开启 = False
        self._先不选 = set()         # 刚刚没选成的战区：先换别的，都不行才回头
        self._上次整屏复核 = 0.0
        self.本周受限 = False
        self.次数用完 = False
        # 本轮是否真正读到过有效次数，以及“最后一次读到之后”连续读不出的次数。
        # 记录里的读不出计数只在真正读到有效数字时清零，读失败绝不写成 0。
        self.本轮读到过次数 = False
        self.读到后连续读不出 = 0

    # ------------------------------------------------------------ 记录
    def _周末(self) -> str:
        return 本周末标识(self.现在, self.参数)

    def 读取记录(self) -> dict:
        记录 = 日常公共.读取任务记录(self.数据库, 任务键)
        if 记录.get("周末") != self._周末():
            记录 = {
                "周末": self._周末(),
                "出击次数": 0,
                "次数用完": False,
                "读不出次数": 0,
                "下次检查时间": 0,
            }
        return 记录

    # ------------------------------------------------------------ 前置
    def _等待(self, 秒数, 原因):
        if not getattr(self, "托管检查", False):
            日常公共.请求等待(self.上下文, 秒数, 原因)

    def 可以运行(self) -> bool:
        原因 = 资源缺项(self.参数)
        if 原因:
            self.日志(f"{原因}，拒绝运行")
            self._等待(3600, 原因)
            return False
        if not 是否突袭周末(self.现在, self.参数):
            剩余 = 距突袭周末开始秒(self.现在, self.参数)
            self.日志(f"不在突袭周末，{int(剩余 // 3600)} 小时后开始")
            self._等待(剩余, "等待突袭周末")
            return False
        记录 = self.读取记录()
        if 记录.get("资格受限"):
            self.日志("本周不具备突袭资格，下周再检查")
            return False
        if 记录.get("次数用完") or int(记录.get("出击次数", 0)) >= 6:
            self.日志("本周末免费出击次数已用完")
            self._等待(3600, "都城突袭次数用完")
            return False
        剩余 = 日常公共.冷却剩余秒(记录)
        if 剩余 > 0:
            self._等待(剩余, "都城突袭检查间隔")
            return False
        return True

    # ------------------------------------------------------------ 主流程
    def 执行(self) -> bool:
        if not self.可以运行():
            return True
        try:
            结果 = self._流程()
        except Exception as 异常:
            self.日志(f"异常：{异常}")
            结果 = False
        if self.已停止():
            # 停止后不再发任何点击，也不标记失败；已出击次数照常记下。
            self._保存(完成=False)
            return True
        if not 结果 and not self._自己回家():
            self._保存(完成=False, 歇=没成歇秒)      # rc383：不歇的话恢复一次又马上来，几趟就把整个挂机的恢复次数用光
            self.上下文.页面恢复失败 = True
            return False
        self._保存(完成=True)
        return True

    def _自己回家(self) -> bool:
        """没做成，但人还在都城里：退出突袭地图、回主页，过一阵子再来，不让整个挂机停手。战斗里绝不乱点。"""
        try:
            if not self.已进入都城 or self._战斗页在(图 := self.截图()):
                return False
            if self._突袭页在(图) and not self._退出突袭页():
                return False
            if not 都城回家(self.上下文):
                return False
        except Exception as 异常:
            self.日志(f"回主页时出错：{异常}")
            return False
        self.日志("这次没打完，已回到主页，过一阵子再来")
        return True

    def _流程(self) -> bool:
        进入 = self.进入都城()
        if 进入 != "已进入":
            return 进入 == "跳过"
        上限 = int(getattr(self.上下文.设置, "都城突袭每轮最多出击", 6) or 6)
        上限 = min(上限, 6 - int(self.读取记录().get("出击次数", 0)))
        重选过 = 0
        while self.本轮出击 < 上限 and not self.已停止():
            if not self._打开突袭页():
                if self._未开启:
                    return self._返回()
                return False
            结果 = self._出击一次()
            if 结果 == "失败":
                return False
            if 结果 == "重选" and 重选过 < self.最多重选:
                重选过 += 1
                self.上下文.脚本延时(1500)
                continue
            if 结果 in ("无次数", "重选"):
                break
        if self.已停止():
            return True
        if not self._退出突袭页():
            return False
        return self._返回()

    # ------------------------------------------------------------ 突袭页
    def _突袭页在(self, 图) -> bool:
        项们 = self.OCR或空(图, self.参数["突袭页确认区域"])
        return any(
            文
            in (
                "突袭周末",
                "突袭进行中",
                "突袭进攻中",
                "突襲進攻中",
                "突襲週末",
                "突襲進行中",
            )
            for 文, _ in 项们
        ) and not any(_禁发起(文) for 文, _ in 项们)

    def _唯一按钮(self, 图, 区, 允许):
        行 = self.OCR或空(图, 区)
        if any(_禁发起(文) for 文, _ in 行) or _禁发起("".join(文 for 文, _ in 行)):
            return None
        可用 = [
            (文, 点)
            for 文, 点 in 行
            if 文 in 允许 and 点 and 区[0] <= 点[0] < 区[2] and 区[1] <= 点[1] < 区[3]
        ]
        return 可用[0] if len(可用) == 1 else None

    def _发起风险(self, 图):
        try:
            文本 = "".join(文 for 文, _ in self.OCR(图, (200, 180, 600, 540)))
        except 日常公共.OCR不可用:
            return True
        return _禁发起(文本)

    def _打开突袭页(self) -> bool:
        图 = self.截图()
        if self._发起风险(图):
            return self._记("发起突袭或未确认安全的窗口，禁止输入")
        if self._突袭页在(图):
            return True
        if not self.都城页在(图):
            self.日志("既不在突袭页也不在都城页，停止并保留画面")
            return False
        区 = self.参数["突袭入口区域"]
        # 单独的“突袭”可能是“发起突袭”漏了前两个字，不能加入白名单。
        允许 = {
            "突袭地图",
            "突襲地圖",
            "突袭周末",
            "参与突袭",
            "继续突袭",
            "突襲週末",
            "參與突襲",
            "繼續突襲",
        }
        按钮 = self._唯一按钮(图, 区, 允许)
        新图 = self.截图()
        if self._发起风险(新图) or not self.都城页在(新图):
            return False
        图 = 新图
        if not _同一处(按钮, self._唯一按钮(图, 区, 允许)):
            self._未开启 = True
            if any(_禁发起(文) for 文, _ in self.OCR或空(图, 区)):
                return self._记("这周的突袭还没人发起（按钮写着「发起突袭」），程序不替部落发起；有人开了就去打")
            return self._记("没有确认已开放的突袭入口，绝不发起突袭")
        if not self.点击前护栏(图, 日常公共.扩展区域(按钮[1], 50, 24), "突袭入口"):
            return False
        if not self.点击(*按钮[1], "打开突袭页"):
            return False
        for _ in range(4):
            if self.已停止():
                return False
            if self._突袭页在(self.截图()):
                return True
            self.上下文.脚本延时(500)
        self.日志("点了突袭入口但未确认突袭页，停止并保留画面")
        return False

    def _读剩余次数(self, 图) -> int | None:
        行 = self.OCR或空(图, self.参数["剩余次数区域"])
        数 = [
            解析剩余次数(文, self.参数["剩余次数正则"])
            for 文, _ in 行
            if "/" in 文 or "／" in 文
        ]
        if any(_禁发起(文) for 文, _ in 行):
            return None
        if 数 and not self.参数.get("新版突袭地图"):
            return 数[0] if len(数) == 1 else None
        # 新版只显示红底剑标和单字。仅在进攻中地图上接受，绝不全局替换 S。
        if not any(
            文 in ("突袭进攻中", "突襲進攻中")
            for 文, _ in self.OCR或空(图, (300, 0, 510, 82))
        ):
            return None
        if not self._唯一按钮(图, (695, 480, 800, 600), {"突袭信息", "突襲信息"}):
            return None
        标记 = 日常公共.读取图片("日常/都城模板/免费次数5.png")
        if 标记 is None or 标记.shape != (29, 46, 3):
            return None
        剑区 = 图[446:479, 745:771]
        普通剑分 = float(
            cv2.matchTemplate(剑区, 标记[:, 24:], cv2.TM_CCOEFF_NORMED).max()
        )
        剑命中 = 普通剑分 >= 0.90
        if not 剑命中:
            奖励剑 = 日常公共.读取图片("日常/都城模板/免费次数_奖励剑.png")
            # 首次清区获得 +1 奖励攻击后，角标带动态金光脉冲；结合红橙底色与
            # 彩色/灰度模板双通道校验，既抗金光动画又避免无角标时误判。
            角标带 = 图[448:477, 723:769]
            红橙底 = (
                float(角标带[:, :, 2].mean()) >= 140.0
                and float(角标带[:, :, 2].mean() - 角标带[:, :, 0].mean()) >= 75.0
            )
            if 红橙底 and 奖励剑 is not None and 奖励剑.shape == (29, 22, 3):
                彩分 = float(
                    cv2.matchTemplate(剑区, 奖励剑, cv2.TM_CCOEFF_NORMED).max()
                )
                灰分 = float(
                    cv2.matchTemplate(
                        cv2.cvtColor(剑区, cv2.COLOR_BGR2GRAY),
                        cv2.cvtColor(奖励剑, cv2.COLOR_BGR2GRAY),
                        cv2.TM_CCOEFF_NORMED,
                    ).max()
                )
                剑命中 = max(彩分, 灰分) >= 0.72
        if not 剑命中:
            return None
        文字 = self.OCR或空(图, (695, 426, 800, 600))
        值 = [
            文 for 文, 点 in 文字 if 点 and 723 <= 点[0] <= 750 and 445 <= 点[1] <= 478
        ]
        if (
            (len(值) != 1 or 值[0] not in ("0", "1", "2", "3", "4", "5", "6", "s", "S"))
            and getattr(图, "shape", ()) == (600, 800, 3)
        ):
            # 单数字 0/1/2/3/4/6 在大裁切里易被漏读或误读成 d，放大 3 倍复读红底角标数字。
            try:
                放大 = cv2.resize(
                    图[446:479, 722:752], None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC
                )
                引擎 = self.上下文.获取OCR引擎()
                结果, _ = 引擎(放大)
                值 = [
                    日常公共.规范文本(项[1])
                    for 项 in (结果 or [])
                    if isinstance(项, (list, tuple))
                    and len(项) >= 3
                    and float(项[2] or 0) >= 0.55
                    and 日常公共.规范文本(项[1])
                ]
            except Exception:
                记录当前异常()
        if len(值) != 1:
            return None
        if 值[0] in ("s", "S", "5"):
            if 值[0] == "5" and 普通剑分 < 0.90:
                return 5        # 多送的那一次带金光，跟没金光的模板比不到 0.96；字已经读得清清楚楚（rc382）
            分 = cv2.matchTemplate(
                图[448:477, 723:747], 标记[:, :24], cv2.TM_CCOEFF_NORMED
            )[0, 0]
            return 5 if 分 >= 0.96 else None
        if 值[0] in ("0", "1", "2", "3", "4", "6"):
            return int(值[0])
        return None

    def _选中战区相符(self, 图, 目标):
        星数 = 选中栏星数(图)
        if 星数 is None or 星数 == 3 or not 0 <= 目标[1] < 100:
            return False
        行 = self.OCR或空(图, (165, 475, 640, 592))
        if any(_禁发起(文) or _不可进攻(文) for 文, _ in 行):
            return False
        文本 = [
            规范战区名(文)
            for 文, 点 in 行
            if 点 and 183 <= 点[0] <= 616
        ]
        return (
            文本.count(规范战区名(目标[0])) == 1
            and all(文本.count(词) == 1 for 词 in ("侦察", "进攻", "详细信息"))
            and [
                int(m[1]) for 文 in 文本 if (m := re.fullmatch(r"(\d{1,3})%[★☆]*", 文))
            ]
            == [目标[1]]
        )

    def _候选战区(self, 图):
        if self.参数.get("新版突袭地图"):
            行 = self.OCR或空(图, (100, 152, 648, 477))
            # 右下角第二排名称有时被整图裁切，仅补这一块，仍须底栏独立复核。
            右下 = self.OCR或空(图, (470, 395, 640, 490))
            if any(规范战区名(文) == "飞龙悬崖" for 文, _ in 右下):
                行 = [
                    (文, 点)
                    for 文, 点 in 行
                    if not (点 and 470 <= 点[0] <= 640 and 395 <= 点[1] <= 490)
                ]
                行.extend((规范战区名(文), 点) for 文, 点 in 右下)
            允许 = {规范战区名(项["名称"]) for 项 in self.参数["战区列表"]}
            候选 = []
            for 原始名, 点 in 行:
                名 = 规范战区名(原始名)
                if 名 not in 允许 or 名 in self._先不选 or not 点:
                    continue
                x, y = map(round, 点)
                附近 = [
                    文
                    for 文, 心 in 行
                    if 心 and abs(心[0] - x) < 55 and 8 < y - 心[1] < 40
                ]
                if any(_禁发起(文) or _不可进攻(文) or "进攻" in 文 for 文 in 附近):
                    continue
                数 = [
                    int(m[1])
                    for 文 in 附近
                    if (m := re.fullmatch(r"(\d{1,3})%[★☆]*", 文))
                ]
                if len(数) == 1 and (
                    y + 42 < 470
                    or (名 == "飞龙悬崖" and 525 <= x <= 615 and 445 <= y <= 470)
                ):
                    候选.append((名, 数[0], (x, y + 42)))
            return 选择区域(候选)
        候选 = []
        for 项 in self.参数["战区列表"]:
            行 = self.OCR或空(图, 项["区域"])
            if any(
                _禁发起(文)
                or any(k in 文 for k in ("锁定", "摧毁", "正在进攻", "观战"))
                for 文, _ in 行
            ):
                continue
            if not any(文 == 日常公共.规范文本(项["名称"]) for 文, _ in 行):
                continue
            进度 = [int(文[:-1]) for 文, _ in 行 if re.fullmatch(r"\d{1,3}%", 文)]
            点 = [点 for 文, 点 in 行 if 文 == "可进攻" and 点]
            if len(进度) == len(点) == 1:
                候选.append((项["名称"], 进度[0], 点[0]))
        return 选择区域(候选)

    def _资格受限(self, 图):
        文 = "".join(字 for 字, _ in self.OCR或空(图, (118, 128, 676, 192))).replace(
            "周未", "周末"
        )
        if "突袭周末开始前" in 文 and "加入部落" in 文 and "进攻" in 文:
            self.本周受限 = True
            self.日志("部落成员加入时间不符合本周突袭条件，停止尝试，不扣本地次数")
            return True
        return False

    def _立即进攻点(self, 图):
        if not any(
            文.rstrip("?？") == "要立即进攻吗"
            for 文, _ in self.OCR或空(图, (300, 50, 520, 122))
        ):
            return None
        if not any(
            "做好准备再发动进攻" in 文
            for 文, _ in self.OCR或空(图, (65, 450, 746, 524))
        ):
            return None
        行 = self.OCR或空(图, (60, 120, 360, 330))
        for 类 in ("部队", "法术"):
            数 = [
                m.groups()
                for 文, _ in 行
                if (m := re.fullmatch(类 + r"[:：](\d+)/(\d+)", 文))
            ]
            if len(数) != 1 or 数[0][0] != 数[0][1] or not int(数[0][0]):
                return None
        区 = (580, 301, 731, 379)
        按钮 = self._唯一按钮(图, 区, {"进攻", "進攻"})
        if not 按钮 or not self.点击前护栏(图, 区, "立即进攻"):
            return None
        色 = cv2.cvtColor(图[323:369, 610:708], cv2.COLOR_BGR2HSV)
        if (cv2.inRange(色, (32, 85, 120), (78, 255, 255)) > 0).mean() < 0.45:
            return None
        return 按钮[1]

    def _确认出击(self):
        点 = self._立即进攻点(self.截图())
        if not 点 or self.已停止() or not _同一处((点,), (self._立即进攻点(self.截图()),)):
            return "失败"
        # 标题、说明、兵和法术都带满、绿色按钮已核对过两帧；这种窗长得像活动弹窗，不再让通用护栏判。
        if not self.点击(*点, "立即进攻", 等待毫秒=600, 已确认=True):
            return "失败"
        点击时刻 = time.monotonic()
        截止 = 点击时刻 + 30
        连续地图帧, 已发出 = 0, False
        while not self.已停止() and time.monotonic() < 截止:
            图 = self.截图()
            if self._资格受限(图):
                return "无次数"
            if self._战斗页在(图):
                return "完成"
            if self._突袭页在(图):
                # 点击「立即进攻」后服务器拉取对手战区常需 5~12 秒，期间仍显示
                # 顶部「突袭进攻中」；至少等满 16 秒且连续多帧停留在地图才放弃。
                连续地图帧 += 1
                if not 已发出 and 进攻按钮变灰(图):
                    # 底栏「进攻」变灰＝这一次已经算出去了，只是网络慢。12/25 16:20、16:30 等了 16 秒就走开，
                    # 几十秒后战斗才载入，没人下兵。一直等到进战斗为止（最多两分半，过后战斗也快结束了）。
                    已发出, 截止 = True, 点击时刻 + 150
                    self.日志("进攻已经发出去了，在等网络载入战斗")
                if not 已发出 and time.monotonic() - 点击时刻 >= 16.0 and 连续地图帧 >= 4:
                    self.日志("进攻后仍在地图，未确认进入战斗，本轮不重试")
                    return "无次数"
            else:
                连续地图帧 = 0
            self.上下文.脚本延时(500)
        return "失败"

    def _出击一次(self) -> str:
        """返回 "完成" / "无次数"（含读不出次数、护栏拒绝等不出击情形）/ "失败"。"""
        图 = self.截图()
        剩余 = self._读剩余次数(图)
        for _ in range(2):
            if 剩余 is not None or self.已停止():
                break
            self.上下文.脚本延时(900)                         # 刚打完回到地图，画面还在切：再看两眼（12/25 16:35 剩一次没打）
            图 = self.截图()
            剩余 = self._读剩余次数(图)
        if 剩余 is None:
            self.日志("剩余出击次数读不出来，不出击")
            self.读到后连续读不出 += 1
            return "无次数"
        if self._上次剩余 is None:
            记录 = self.读取记录()
            self._上次剩余 = 记录.get("战前剩余")
            self._已清区 = 记录.get("已清区", False)
            self._首次清区待核对 = 记录.get("首次清区待核对", False)
            self._已核对奖励 = 记录.get("已核对奖励", False)
        持平 = 剩余 == self._上次剩余
        if self._上次剩余 is not None and 剩余 >= self._上次剩余:
            # 只接受首次清区后游戏实际显示的余额，绝不在本地加一次。
            if not (
                持平
                and 0 < 剩余 <= 5
                and self._首次清区待核对
                and not self._已核对奖励
                and self._突袭页在(图)
                and not self._发起风险(图)
            ):
                self.日志("免费次数未扣减且无法确认首次清区奖励，停止复查")
                return "无次数"
            self.上下文.脚本延时(400)
            图 = self.截图()
            if self.已停止() or self._读剩余次数(图) != 剩余:
                return "无次数"
        self.本轮读到过次数 = True
        self.读到后连续读不出 = 0
        if 剩余 <= 0:
            self.日志("免费出击次数已用完")
            self.次数用完 = True
            return "无次数"
        if not self._突袭页在(图) or self._发起风险(图):
            return "失败"
        if self.参数.get("新版突袭地图") and not self.参数.get("战区列表"):
            return "无次数"
        if self.参数.get("战区列表"):
            目标 = self._候选战区(图)
            if self.参数.get("新版突袭地图") and (not 目标 or 目标[1] == 0):
                if self.已停止() or not self._唯一按钮(
                    图, (695, 480, 800, 600), {"突袭信息"}
                ):
                    return "无次数"
                self.上下文.鼠标._设备.滑动((430, 458), (420, 202), 650)
                self.上下文.脚本延时(1700)
                图 = self.截图()
                if self._发起风险(图) or self._读剩余次数(图) != 剩余:
                    return "失败"
                目标 = self._候选战区(图)
                if not 目标:
                    # 下方全满时向上滑回顶部，查找已解锁的都城之巅。
                    self.上下文.鼠标._设备.滑动((420, 202), (430, 458), 650)
                    self.上下文.脚本延时(1700)
                    图 = self.截图()
                    if self._发起风险(图) or self._读剩余次数(图) != 剩余:
                        return "失败"
                    目标 = self._候选战区(图)
            图 = self.截图()
            if not 目标 and self._先不选:
                self._先不选.clear()        # 别的都不能打：刚才那个也许只是没看清，再给一次机会
                目标 = self._候选战区(图)
            if not 目标 or self._发起风险(图) or not self._突袭页在(图):
                return "无次数"
            if not _同一处(目标, self._候选战区(图)):
                return "重选"
            self._战区, self._战前进度, 点 = 目标
            if not self.点击前护栏(
                图, 日常公共.扩展区域(点, 40, 22), "选择战区"
            ) or not self.点击(*点, "选择战区"):
                return "无次数"
            图 = self.截图()
            if self.参数.get("新版突袭地图"):
                if not self._选中战区相符(图, 目标) or self._读剩余次数(图) != 剩余:
                    self.日志("战区已变化、已打满或未确认可进攻，重新选一个")
                    self._先不选.add(self._战区)
                    return "重选"
            elif not any(
                文 == 日常公共.规范文本(self._战区)
                for 文, _ in self.OCR或空(图, self.参数["突袭页确认区域"])
            ):
                return "失败"
        if self._战区 and self._发起风险(图):
            return "失败"
        按钮 = self._唯一按钮(
            图, self.参数["进攻按钮区域"], {"进攻", "攻击", "進攻", "攻擊"}
        )
        if 按钮 is None or 按钮[1] is None:
            self.日志("突袭页没找到进攻按钮，不出击")
            return "无次数"
        if 日常公共.含危险词(按钮[0]) or not self.点击前护栏(
            图, tuple(self.参数["进攻按钮区域"]), "进攻按钮"
        ):
            return "无次数"
        if self.参数.get("新版突袭地图"):
            新图 = self.截图()
            if self.已停止() or not self._战区 or self._发起风险(新图) or not self.点击前护栏(
                    新图, tuple(self.参数["进攻按钮区域"]), "进攻前复核"):
                return "无次数"
            if (
                not self._选中战区相符(新图, 目标)
                or self._读剩余次数(新图) != 剩余
                or not _同一处(按钮, self._唯一按钮(
                    新图, self.参数["进攻按钮区域"], {"进攻", "攻击", "進攻", "攻擊"}
                ))
            ):
                self._先不选.add(self._战区)
                return "重选"
            self._战前星数 = 选中栏星数(新图)
        if not self.点击(*按钮[1], f"开始出击（剩余 {剩余} 次）"):
            return "无次数" if not self.已停止() else "完成"
        if self.参数.get("新版突袭地图"):
            结果 = self._确认出击()
            if 结果 != "完成":
                return 结果
        elif not self._战斗页在(self.截图()):
            self.日志("点了进攻但未确认进入战斗，停止并保留画面")
            return "失败"
        if 持平:
            self._已核对奖励 = True
        self._首次清区待核对 = False
        self._上次剩余 = 剩余
        self._先不选.clear()
        self.本轮出击 += 1
        self._下兵()
        if self.已停止():
            return "完成"
        return "完成" if self._等待结算并回营() else "失败"

    # ------------------------------------------------------------ 战斗
    def _战斗页在(self, 图) -> bool:
        return (
            self.区域有关键词(
                图, self.参数["战斗确认区域"], self.参数["战斗确认关键词"]
            )
            is not None
        )

    def _战斗中安全点击(
        self, 点, 半宽: int, 半高: int, 说明: str, 等待毫秒: int
    ) -> str:
        """每次点击前取新帧：停止→确认仍在战斗页→宝石图标+危险词护栏→点击。

        返回 "已点" / "跳过"（护栏拒绝这一点）/ "停止"（停止、战斗页消失或点击被拒）。
        """
        if self.已停止():
            return "停止"
        图 = self.截图()
        if not self._战斗页在(图):
            self.日志(f"{说明}前未确认仍在战斗页，停止下兵")
            return "停止"
        if not self.点击前护栏(图, 日常公共.扩展区域(点, 半宽, 半高), 说明):
            return "跳过"
        # 战斗页、危险字、宝石图标这一帧都核对过了；每下都再走通用护栏要多等一秒多，三分钟里兵下不完（rc382）。
        # 点的附近看不到屏幕中间的弹窗，所以隔几秒照旧走一次通用的；没过就这一点先不点，下一点还是走通用的。
        if time.monotonic() - self._上次整屏复核 < self.整屏复核秒:
            return "已点" if self.点击(点[0], 点[1], 说明, 等待毫秒=等待毫秒, 已确认=True) else "停止"
        if self.点击(点[0], 点[1], 说明, 等待毫秒=等待毫秒):
            self._上次整屏复核 = time.monotonic()
            return "已点"
        return "停止" if self.已停止() else "跳过"

    def _下兵(self) -> None:
        下兵点 = [tuple(点) for 点 in self.参数["下兵点"]]
        防御 = []
        if self.参数.get("防御模板"):
            图 = self.截图()
            for 路径 in self.参数["防御模板"][:12]:
                模板 = 日常公共.读取图片(路径)
                命中 = 日常公共.匹配模板(图, 模板, (80, 75, 720, 455), 0.92)
                if 命中:
                    防御.append(命中[:2])
        self._方案 = str((self.参数["兵种栏格子"], self.参数.get("法术计划", [])))
        历史 = {}
        if self._战区:
            for 记录 in self.读取记录().get("战果", []):
                if 记录.get("战区") == self._战区 and 记录.get("方案") == self._方案:
                    # 开荒只与开荒比较。旧记录没有基线，不参与排序。
                    if self._战前进度 == 记录.get("战前进度") == 0 and "新增摧毁率" in 记录:
                        历史.setdefault(记录["起点"], []).append(记录["新增摧毁率"])
        下兵点 = 战术顺序(下兵点, 防御, 历史)
        self._起点 = None
        次数 = min(100, max(1, int(self.参数["每格下兵次数"])))
        间隔 = int(self.参数["下兵间隔毫秒"])
        半宽, 半高 = int(self.参数["格子护栏半宽"]), int(self.参数["格子护栏半高"])
        半径 = int(self.参数["下兵点护栏半径"])
        if self.参数.get("智能都城下兵"):
            图 = self.截图()
            动点 = 探测都城可下兵点(图)
            合并点: list[tuple[int, int]] = []
            for 点 in list(动点) + list(下兵点):
                if 点 not in 合并点:
                    合并点.append(点)
            兵格们, 法术格们 = 扫描都城兵栏(图)
            if not 兵格们:
                兵格们 = [tuple(格) for 格 in self.参数["兵种栏格子"]]
            序号 = 0
            for _轮 in range(2):
                本轮有活格 = False
                for 格 in 兵格们:
                    if not 槽位仍有余量(self.截图(), 格, 是法术=False):
                        continue
                    本轮有活格 = True
                    结果 = self._战斗中安全点击(格, 半宽, 半高, "选中兵种", 180)
                    if 结果 == "停止":
                        return
                    if 结果 == "跳过":
                        continue
                    for 步 in range(max(次数, len(合并点))):
                        点 = 合并点[序号 % len(合并点)]
                        序号 += 1
                        结果 = self._战斗中安全点击(点, 半径, 半径, "下兵", 间隔)
                        if 结果 == "停止":
                            return
                        if 结果 == "已点" and self._起点 is None:
                            self._起点 = f"{点[0]},{点[1]}"
                        if 步 % 4 == 3 and not 槽位仍有余量(self.截图(), 格, 是法术=False):
                            break
                if not 本轮有活格:
                    break
            法术落点 = [
                tuple(项["落点"])
                for 项 in self.参数.get("法术计划", [])
                if isinstance(项, dict) and 有效都城坐标(项.get("落点"))
            ] or [(240, 220), (300, 250), (220, 190), (340, 220)]
            if self._起点 and 法术格们:
                for 格 in 法术格们:
                    if not 槽位仍有余量(self.截图(), 格, 是法术=True):
                        continue
                    if self._战斗中安全点击(格, 半宽, 半高, "选中法术", 180) != "已点":
                        return
                    for 落点 in 法术落点:
                        if not 槽位仍有余量(self.截图(), 格, 是法术=True):
                            break
                        if self._战斗中安全点击(落点, 半径, 半径, "施放法术", 260) != "已点":
                            return
            return
        序号 = 0
        for 格 in self.参数["兵种栏格子"]:
            结果 = self._战斗中安全点击(tuple(格), 半宽, 半高, "选中兵种", None)
            if 结果 == "停止":
                return
            if 结果 == "跳过":
                continue
            for _ in range(次数):
                点 = 下兵点[序号 % len(下兵点)]
                序号 += 1
                结果 = self._战斗中安全点击(点, 半径, 半径, "下兵", 间隔)
                if 结果 == "停止":
                    return
                if 结果 == "已点" and self._起点 is None:
                    self._起点 = f"{点[0]},{点[1]}"
        if self._起点:
            for 项 in self.参数.get("法术计划", [])[:8]:
                if (
                    self._战斗中安全点击(项["格"], 半宽, 半高, "选中法术", None)
                    != "已点"
                ):
                    return
                if (
                    self._战斗中安全点击(项["落点"], 半径, 半径, "施放法术", 间隔)
                    != "已点"
                ):
                    return

    def _等待结算并回营(self) -> bool:
        截止 = time.monotonic() + float(self.参数["战斗最长秒"])
        轮询 = int(self.参数["结算轮询毫秒"])
        下次看断线 = time.monotonic() + 10
        while time.monotonic() < 截止:
            if self.已停止():
                return True
            图 = self.截图()
            按钮 = self.区域有关键词(图, self.参数["结算区域"], self.参数["结算关键词"])
            战斗中 = self._战斗页在(图)
            if not 战斗中 and 按钮 is None and self._突袭页在(图):
                self.日志("已经回到突袭地图，不用再等结算")
                return True
            if not 战斗中 and 按钮 is None and time.monotonic() >= 下次看断线:
                下次看断线 = time.monotonic() + 10
                识别 = getattr(self.上下文, "识别点击画面", None)
                页面 = str(getattr(识别(强制=True), "页面", "") or "") if callable(识别) else ""
                if 页面 in ("断线弹窗", "系统维护"):
                    self.日志(f"等结算时遇到{页面}，交给恢复流程")
                    return False
            if 按钮 is not None and 按钮[1] is not None and not 战斗中:
                if not self.点击前护栏(
                    图, 日常公共.扩展区域(按钮[1], 60, 24), "回营按钮"
                ):
                    return False
                if 按钮[0] not in ("返回", "回营", "回營", "地图", "地圖"):
                    return False
                # 结算页刚出现时摧毁率数字会从战前进度滚动上涨约 1.5 秒；
                # 新版地图下稍等动画停稳再读战果，避免把 99%/100% 误记成战前旧值。
                区 = self.参数.get("战果区域")
                if 区 and self.参数.get("新版突袭地图"):
                    self.上下文.脚本延时(1500)
                    稳定图 = self.截图()
                    稳定按钮 = self.区域有关键词(
                        稳定图, self.参数["结算区域"], self.参数["结算关键词"]
                    )
                    if 稳定按钮 is None or 稳定按钮[1] is None:
                        continue        # 这一秒多里画面变了（断线、弹窗、自己切走）：重新看，绝不拿旧位置去点
                    图, 按钮 = 稳定图, 稳定按钮
                    if 按钮[0] not in ("返回", "回营", "回營", "地图", "地圖") or not self.点击前护栏(
                            图, 日常公共.扩展区域(按钮[1], 60, 24), "回营按钮"):
                        return False
                if 区 and self._起点:
                    数 = [
                        int(文[:-1])
                        for 文, _ in self.OCR或空(图, 区)
                        if re.fullmatch(r"\d{1,3}%", 文)
                    ]
                    if (
                        len(数) == 1
                        and self._战前进度 is not None
                        and self._战前进度 <= 数[0] <= 100
                    ):
                        if 数[0] == 100 and not self._已清区:
                            self._已清区 = True
                            self._首次清区待核对 = True
                        self.本轮战果.append(
                            dict(
                                战区=self._战区,
                                起点=self._起点,
                                战前星数=self._战前星数,
                                新增星数=(
                                    3 - self._战前星数
                                    if 数[0] == 100 and self._战前星数 is not None
                                    else None
                                ),
                                战前进度=self._战前进度,
                                新增摧毁率=数[0] - self._战前进度,
                                摧毁率=数[0],
                                方案=self._方案,
                            )
                        )
                # 按钮字、位置、宝石都核对过；通用护栏把这页认成「战斗结算」会不让点，人就卡在结算页。
                if not self.点击(*按钮[1], "结算回营", 等待毫秒=2500, 已确认=True):
                    return False
                if self.参数.get("新版突袭地图"):
                    # 点「地图」返回突袭地图会经过约 3~5 秒白屏云层过渡，等地图真正载入。
                    回图截止 = time.monotonic() + 14.0
                    while not self.已停止() and time.monotonic() < 回图截止:
                        回图 = self.截图()
                        if self._突袭页在(回图) or self.都城页在(回图):
                            清 = getattr(self.上下文, "清除战斗结算保护状态", None)
                            if callable(清):
                                清("都城突袭结算回营")
                            return True
                        self.上下文.脚本延时(800)
                    return self.已停止() or self._记("点了回营，十几秒还没回到突袭地图")
                return True
            延时 = getattr(self.上下文, "脚本延时", None)
            停止事件 = getattr(self.上下文, "停止事件", None)
            if callable(延时):
                延时(轮询)
            elif 停止事件 is not None and callable(getattr(停止事件, "wait", None)):
                停止事件.wait(轮询 / 1000)
            else:
                time.sleep(轮询 / 1000)
            if self.已停止():
                return True
        self.日志(f"等待结算超过 {self.参数['战斗最长秒']} 秒，保留画面")
        return False

    # ------------------------------------------------------------ 退出
    def _退出突袭页(self) -> bool:
        图 = self.截图()
        if self._发起风险(图):
            return False
        if not self._突袭页在(图):
            return self.都城页在(图) or self._记("退出时既不在突袭页也不在都城页")
        点 = self.参数.get("退出突袭页点", [0, 0])
        if tuple(点) == (0, 0):
            return self._记("未配置退出突袭页点，保留画面")
        if not self.安全关闭(
            点, self.参数["突袭页确认区域"], self.参数["突袭页关键词"], "退出突袭页"
        ):
            return False
        return self._等到(self.都城页在) is not None or self._记("退出突袭页后未确认都城页")

    def _记(self, 文本: str) -> bool:
        self.日志(文本)
        return False

    def _保存(self, 完成: bool, 歇: float = 0.0) -> None:
        记录 = self.读取记录()
        开始, 结束, 下次 = 活动时间表(self.现在, self.参数)
        记录.update(
            例行开始=开始, 例行结束=结束, 下周开始=下次, 时区="Asia/Kuala_Lumpur"
        )
        if self.本轮出击:
            记录.update(
                战前剩余=self._上次剩余,
                已清区=self._已清区,
                首次清区待核对=self._首次清区待核对,
                已核对奖励=self._已核对奖励,
            )
        if self.本周受限:
            记录["资格受限"] = True
        记录["战果"] = (记录.get("战果", []) + self.本轮战果)[-30:]
        记录["出击次数"] = int(记录.get("出击次数", 0)) + self.本轮出击
        if self.本轮读到过次数:
            # 只有真正读到过才清零，再加上读到之后又连续读不出的次数。
            记录["读不出次数"] = self.读到后连续读不出
        else:
            记录["读不出次数"] = int(记录.get("读不出次数", 0)) + self.读到后连续读不出
        if self.读到后连续读不出 > 0:
            上限 = max(1, int(self.参数.get("读不出次数上限", 3)))
            if 记录["读不出次数"] >= 上限:
                self.日志(
                    f"本周末剩余出击次数连续 {记录['读不出次数']} 次读不出，放弃本周末突袭"
                )
                self.次数用完 = True
        if self.次数用完:
            记录["次数用完"] = True
        if 完成:
            间隔 = (
                max(
                    15, int(getattr(self.上下文.设置, "都城突袭检查间隔分钟", 60) or 60)
                )
                * 60
            )
            记录["下次检查时间"] = time.time() + 间隔
            self._等待(间隔, "都城突袭检查间隔")
        elif 歇:
            记录["下次检查时间"] = time.time() + 歇
            self._等待(歇, "都城突袭没做成，过一会儿再来")
        日常公共.写入任务记录(self.数据库, 任务键, 记录)
        self.日志(f"本轮出击 {self.本轮出击} 次，本周末累计 {记录['出击次数']} 次")
