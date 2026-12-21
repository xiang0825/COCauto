"""O17 铁匠铺英雄装备自动升级（只花免费矿石，绝不花宝石补矿石或自动换装）。

决策：根据账号档案与 `账号接管` 推荐出战编组，按优先级选出主力王正在使用的未满级装备
（永恒书卷、狂暴宝石、巨型手套、冰封箭矢、治疗胡须、暗黑皇冠、巨型箭矢、电靴等）。

安全红线：
1. 必须读到「铁匠铺 / 英雄装备」标题才继续；绝不点购买装备、换装、宝石补足矿石。
2. 「升级」按钮必须文字匹配、不带宝石词/真钱词、按钮区无绿色宝石图标、矿石费用文字不发红。
3. 打开一次窗最多连升 5 级，每一级都重新核对按钮；大号默认关闭，24 小时托管自动开启。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import re
import time

import cv2

from 任务流程.日常 import 日常公共
from 任务流程.日常.战斗糕点 import _截图, _是主世界主页, _读文字
from 任务流程.日常.每日领取 import 关到主页, 找按钮, 有标题
from 工具包.商店安全词 import 匹配真钱价格
from 模块 import 装备建议, 知识库, 账号档案
from 模块.名称识别 import 同名

任务键 = "equipment_upgrade"
窗口区域 = (70, 20, 740, 580)
底部栏区域 = (160, 380, 660, 550)
升级按钮区域 = (360, 410, 680, 550)
# rc270：装备升级当场完成、不占工人。以前升 1 级就隔 4 小时，闪耀矿石攒到 3 万也只能
# 一天升几级；升成功就 3 分钟后接着升，直到矿石不够（费用变红）才按失败间隔等。
成功间隔秒 = 180
失败间隔秒 = 6 * 3600
一窗最多连升 = 5
最多换几件 = 3
# 「已装备」那一段里，这么便宜的先升：1 级升 2 级只要 120，比 1900 升一级划算得多
便宜矿石 = 400

核心装备优先序 = (
    "永恒书卷", "狂暴宝石", "巨型手套", "冰封箭矢", "治疗胡须",
    "暗黑皇冠", "暗黑法球", "巨型箭矢", "治疗书卷", "电靴",
    "穿云箭", "火球", "烈焰长矛", "隐形药水瓶", "急速药水瓶",
    "寻觅盾牌", "皇家宝石", "地震靴", "野蛮人玩偶", "弓箭手玩偶",
)

_禁点词 = ("宝石", "寶石", "gem", "购买", "購買", "buy", "商店", "shop", "补足", "補足", "装备", "裝備", "替换", "替換")


def 规划装备升级队列(档: 账号档案.档案 | None) -> list[dict]:
    """返回主力未满级英雄装备的推荐升级顺序。"""
    if 档 is None:
        return []
    全部装备 = 档.某类("装备")
    if not 全部装备:
        return []

    推荐集合 = 装备建议.主力装备(档, time.time())

    序表 = {名: 序 for 序, 名 in enumerate(核心装备优先序)}
    候选: list[tuple[tuple[int, int, int], dict]] = []
    for 项 in 全部装备:
        if 项.上限 is not None and 项.等级 >= 项.上限:
            continue
        在主力 = 0 if 知识库.程序名(项.名称) in 推荐集合 else 1
        核心位 = 序表.get(项.名称, 999)
        候选.append((
            (在主力, 核心位, 项.等级),
            {
                "名称": 项.名称,
                "等级": 项.等级,
                "上限": 项.上限,
                "主力装备": 在主力 == 0,
            },
        ))
    候选.sort(key=lambda x: x[0])
    return [项 for _, 项 in 候选]


def _按钮含宝石绿(图像, 点: tuple[int, int], *, 入口=False) -> bool:
    if 图像 is None or not hasattr(图像, "shape"):
        return False
    h, w = 图像.shape[:2]
    cx, cy = int(点[0]), int(点[1])
    x1, y1 = max(0, cx - 44), max(0, cy - 30)
    x2, y2 = min(w, cx + 44), min(h, cy + 28)
    if x2 <= x1 or y2 <= y1:
        return False
    块 = cv2.cvtColor(图像[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    绿 = (块[:, :, 0] >= 42) & (块[:, :, 0] <= 84) & (块[:, :, 1] >= 120) & (块[:, :, 2] >= 135)
    if 入口:
        # 菜单上散布着绿色背景像素。按连通区域检查图标，升级确认仍按全部绿色像素拦截。
        _, _, 统计, _ = cv2.connectedComponentsWithStats(绿.astype("uint8"))
        return any(面积 >= 24 for 面积 in 统计[1:, cv2.CC_STAT_AREA])
    return int(绿.sum()) >= 55


def _矿石费用发红(图像, 点: tuple[int, int]) -> bool:
    if 图像 is None or not hasattr(图像, "shape"):
        return False
    h, w = 图像.shape[:2]
    cx, cy = int(点[0]), int(点[1])
    # rc288：新版按钮上「确认 / 升级」在上、矿石费用在下（12/18 实机，相差约 28），
    # 以前只看到文字下面 12，费用发红根本看不见。
    x1, y1 = max(0, cx - 55), max(0, cy - 36)
    x2, y2 = min(w, cx + 55), min(h, cy + 40)
    if x2 <= x1 or y2 <= y1:
        return False
    块 = cv2.cvtColor(图像[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    红 = ((块[:, :, 0] <= 8) | (块[:, :, 0] >= 172)) & (块[:, :, 1] > 95) & (块[:, :, 2] > 210)
    return int(红.sum()) >= 12


def _是宝石名装备(文, x) -> bool:
    """狂暴宝石、皇家宝石、生命宝石是装备名，不是花宝石；只认抽屉名字那一栏里的短文字。"""
    from 任务流程.建造菜单公共 import 建造菜单公共Mixin

    return 建造菜单公共Mixin._是装备名里的宝石(([(x, 0)], 文))


def 入口安全(图像, 文字们, 点):
    if 图像 is None or getattr(图像, "shape", ()) != (600, 800, 3):
        return False
    for 文, (x, y) in 文字们:
        if 匹配真钱价格(文, 严格=True):
            return False
        if abs(x-点[0]) <= 75 and abs(y-点[1]) <= 45 and not _是宝石名装备(文, x):
            if any(词 in 文.lower() for 词 in _禁点词 if 词 not in ("装备", "裝備")):
                return False
    return not _按钮含宝石绿(图像, 点, 入口=True)


def 可升级箭头(图):
    """只用于统计英雄装备页两排卡片的绿色箭头，不作为点击坐标。"""
    if getattr(图, "shape", ()) != (600, 800, 3):
        return 0
    区 = cv2.cvtColor(图[345:500], cv2.COLOR_BGR2HSV)
    掩码 = cv2.inRange(区, (32, 140, 165), (50, 255, 255))
    轮廓 = cv2.findContours(掩码, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    return sum(1 for _, y, w, h in map(cv2.boundingRect, 轮廓)
               if (8 <= y <= 14 or 78 <= y <= 84) and 7 <= w <= 10 and 13 <= h <= 17)


def 查找安全装备升级按钮(图像, 文字们, 目标装备名: str, 原级=None) -> tuple[tuple[int, int] | None, str]:
    """在铁匠铺装备详情页查找安全的矿石「升级」按钮（严拒宝石补足/购买/矿石不足）。"""
    if 图像 is None or not hasattr(图像, "shape") or 图像.shape[:2] != (600, 800):
        return None, "未获得完整装备画面"
    if not 文字们:
        return None, "无文字"
    if any(匹配真钱价格(文, 严格=True) for 文, _ in 文字们):
        return None, "画面有价格，拒绝操作"
    if any("需要" in 文 and ("铁匠铺" in 文 or "鐵匠鋪" in 文) for 文, _ in 文字们):
        return None, "铁匠铺等级不够"
    # 现在的装备升级窗是「将治疗胡须升至11级？」，绿按钮上写「确认」+ 矿石费用（12/18 06:43 实机）。
    # 确认页的名字和下一级都要对得上才点；资料页「3级暗黑魔球」的按钮才写「升级」。
    标题 = [m for 文, (_, y) in 文字们 if y <= 75
          and (m := re.fullmatch(r"[将將]?(.+?)升至(\d+)[级級]?[?？]?", str(文).replace(" ", "")))]
    if 标题:
        if len(标题) != 1 or not 同名(目标装备名, 标题[0][1]) or (
                原级 is not None and int(标题[0][2]) != 原级 + 1):
            return None, "目标名或下一级不一致"
        按钮 = 找按钮(文字们, "确认", 升级按钮区域) or 找按钮(文字们, "確認", 升级按钮区域)
        if 按钮 is None:
            return None, "未见同一装备的确认按钮"
    else:
        if not any(同名(目标装备名, re.sub(r"^\d+[级級]", "", str(文).replace(" ", ""))) and 点[1] <= 120
                   for 文, 点 in 文字们):
            return None, f"未确认目标装备详情页：{目标装备名}"
        按钮 = 找按钮(文字们, "升级", 升级按钮区域)
    if 按钮 is None:
        按钮 = next(
            (
                (int(点[0]), int(点[1])) for 文, 点 in 文字们
                if str(文).strip().lower() == "upgrade"
                and 升级按钮区域[0] <= 点[0] <= 升级按钮区域[2]
                and 升级按钮区域[1] <= 点[1] <= 升级按钮区域[3]
            ),
            None,
        )
    if 按钮 is None:
        return None, "详情页没有可点的“升级”按钮"
    bx, by = 按钮
    for 文, (ox, oy) in 文字们:
        if abs(ox - bx) <= 75 and abs(oy - by) <= 45:
            低 = str(文 or "").strip().lower()
            if 匹配真钱价格(文, 严格=True) or any(危 in 低 for 危 in _禁点词):
                return None, f"升级按钮附近命中禁点词：{文}"
    if _按钮含宝石绿(图像, 按钮):
        return None, "升级按钮含绿色宝石图标（矿石不足需宝石补足），拒点"
    if _矿石费用发红(图像, 按钮):
        return None, "矿石费用显示红色（矿石不足），跳过"
    return 按钮, f"安全升级 {目标装备名}"


def _行费用发红(图像, 行y: int) -> bool:
    """抽屉里这一行右边的矿石费用是不是红字（不够）。名字在行的上半，费用在它下面约 12。

    12/18 实机：钱不够的一行鲜红像素 160 个以上，够的是 0。
    """
    if getattr(图像, "shape", ()) != (600, 800, 3):
        return False
    块 = cv2.cvtColor(图像[max(0, 行y - 2):行y + 26, 735:784], cv2.COLOR_BGR2HSV)
    红 = ((块[:, :, 0] <= 8) | (块[:, :, 0] >= 172)) & (块[:, :, 1] > 95) & (块[:, :, 2] > 225)
    return int(红.sum()) >= 20


def 挑抽屉条目(条目们, 队列, 图像=None, 排除=(), 情况=None, 行文字=None):
    """从「英雄装备」抽屉这一页里挑下一件能升的，返回 (名称, x, y)；没有返回 None。

    rc287：最上面几行常是锁住的（名字下面写「将铁匠铺升级至7级」，右边是锁）。以前不看这句，
    每次都点进锁住的治疗胡须，白跑一趟就报失败，后面 120 矿石就能升的一直轮不到
    （12/18 13:11~17:13 连续 8 次）。``情况`` 里记下跳过的名字和原因，给日志用。
    ``条目们`` 是滤掉危险词后可以点的文字，``行文字`` 是这一页全部文字，只用来看同一行写了什么。
    """
    情况 = {} if 情况 is None else 情况
    行文字 = 条目们 if 行文字 is None else 行文字
    可升 = []
    for 序, 项 in enumerate(队列 or []):
        名 = str(项.get("名称") or "").strip()
        if not 名 or 名 in 排除:
            continue
        for 文本, cx, cy in 条目们:
            if not 同名(名, 文本) and 名 not in 文本:
                continue
            同行 = [(文, x) for 文, x, y in 行文字 if 6 <= y - cy <= 26]
            if any("铁匠" in 文 or "鐵匠" in 文 or re.search(r"升[级級]至", 文) for 文, _ in 同行):
                情况.setdefault("锁住", {})[名] = "铁匠铺等级不够"
            elif _行费用发红(图像, cy):
                情况.setdefault("缺矿", {})[名] = "矿石不够"
            elif not 项.get("主力装备", True) and not any(文.startswith("已装") for 文, _ in 同行):
                pass   # 没有英雄在用、也不是推荐装备：矿石留给在用的
            else:
                数 = next((int(m[0]) for 文, x in 同行 if x >= 735 and (m := re.match(r"\d+", 文))), None)
                便宜 = 0 if 数 is not None and 数 <= 便宜矿石 else 1
                可升.append(((便宜, 序), (名, cx, cy)))
            break
    return min(可升)[1] if 可升 else None


def _通过建造菜单进入铁匠铺(上下文, 队列: list[dict], 排除=(), 情况=None) -> bool:
    """无铁匠铺地图坐标时，改走右侧建造菜单“英雄装备”标签安全直达装备/铁匠铺页面。"""
    if not callable(getattr(上下文, "点击", None)):
        return False
    from 任务流程.建造菜单公共 import 建造菜单助手

    助手 = 建造菜单助手(上下文)
    已打开, 结果 = 助手._公共_打开建造菜单并切换标签(上下文, "英雄装备", 夜世界=False)
    if not 已打开:
        return False
    # rc267：以前只找队列前 8 件；推荐的史诗装备（如巨型手套）不在「已装备」列表里，
    # 前 8 件一件都没出现在抽屉上就放弃（12/18 06:16，闪耀矿石有 3 万，已装备的护卫玩偶
    # 2 级只要 120）。现在整条队列按优先顺序找，抽屉上看得到哪件先升哪件。
    候选名们 = [str(项.get("名称") or "").strip() for 项 in (队列 or []) if str(项.get("名称") or "").strip()]
    进入成功 = False
    try:
        for 翻页 in range(5):
            if 翻页 > 0:
                助手._公共_快速滑动建造菜单(上下文, (692, 500), (692, 160), 时长毫秒=420)
                if getattr(助手, "_建造菜单中断原因", ""):
                    break
                结果 = 助手._公共_识别建造菜单(上下文)
                if 助手._公共_包含危险词(结果):
                    return False
            if any(匹配真钱价格(项[1], 严格=True) for 项 in 结果 or []
                   if isinstance(项, (list, tuple)) and len(项) >= 2):
                return False
            from 模块.识别修复 import 修复列表
            结果 = 修复列表(上下文, getattr(助手, "_最近建造菜单帧ROI", None), 结果, 候选名们,
                       getattr(助手, "ocr引擎", None), 类型="装备")
            条目位置 = []
            条目们: list[tuple[str, int, int]] = []
            for 项 in 结果 or []:
                if not isinstance(项, (list, tuple)) or len(项) < 2:
                    continue
                文本 = str(项[1] or "").replace(" ", "")
                低 = 文本.lower()
                try:
                    框 = 项[0]
                    cx = round((min(p[0] for p in 框) + max(p[0] for p in 框)) / 2)
                    cy = round((min(p[1] for p in 框) + max(p[1] for p in 框)) / 2)
                except (TypeError, ValueError, IndexError):
                    continue
                条目位置.append((文本, (cx, cy)))
                if not 文本 or 匹配真钱价格(文本, 严格=True):
                    continue
                if not _是宝石名装备(文本, cx) and (
                        any(危 in 低 for 危 in _禁点词) or 助手._公共_文本包含危险词(文本)):
                    continue
                if 590 <= cx <= 785 and 70 <= cy <= 530:
                    条目们.append((文本, cx, cy))
            页图 = _截图(上下文)
            选中 = 挑抽屉条目(条目们, 队列, 页图, 排除, 情况, [(文, x, y) for 文, (x, y) in 条目位置])
            if 选中 is None:
                continue
            目标点 = 选中[1:]
            if not 入口安全(页图, 条目位置, 目标点):
                return False
            if not 助手._公共_点击建造菜单安全点(上下文, 目标点[0], 目标点[1], 延时=1200):
                return False
            图 = _截图(上下文)
            字 = _读文字(上下文, 图, 窗口区域)
            if (
                有标题(字, "铁匠铺", 120)
                or 有标题(字, "英雄装备", 120)
                or 有标题(字, "装备", 120)
                or any(名 in 文 for 名 in 候选名们 for 文, _ in 字)
            ):
                进入成功 = True
                return True
            底部字 = _读文字(上下文, 图, 底部栏区域)
            装备按钮 = 找按钮(底部字, "装备", 底部栏区域) or 找按钮(底部字, "英雄装备", 底部栏区域)
            if 装备按钮 is not None and 入口安全(图, 底部字, 装备按钮):
                上下文.点击已确认安全按钮(*装备按钮)
                上下文.脚本延时(1400)
                进入成功 = True
                return True
            return False
        return False
    finally:
        if not 进入成功:
            try:
                助手._公共_关闭建造菜单(上下文, ESC说明="关闭建造菜单(英雄装备入口收尾)")
            except Exception:
                记录当前异常()


没看到新等级 = "点了确认但没看到新等级，待档案复核"


def _窗口目标(文字们, 队列) -> tuple[str | None, int | None, bool]:
    """装备窗标题 → (队列里的名字, 等级, 是不是确认页)。

    确认页「将治疗胡须升至16级？」，等级是要升到的；资料页「3级暗黑魔球」，等级是现在的。
    """
    for 文, 点 in 文字们 or []:
        if 点[1] > 75:
            continue
        m = re.search(r"将?(.+?)升至(\d+)", str(文))
        名段, 级 = (m[1], m[2]) if m else ("", "")
        if not m and (m2 := re.match(r"(\d+)[级級](.+)", str(文))):
            级, 名段 = m2[1], m2[2]
        名 = next((项["名称"] for 项 in 队列 if 同名(项["名称"], 名段) or 项["名称"] in 名段), None) if 名段 else None
        if 名:
            return 名, int(级), bool(m)
    return None, None, False


def _在窗里连升(上下文, 图, 字, 名: str, 队列) -> tuple[int, str]:
    """``名`` 的装备窗已经打开：一级一级升，每次点之前都重新核对。返回 (升了几级, 停下的原因)。

    实机（12/18 17:48 连拍）：点「确认」→ 约 3 秒动画「暗黑魔球已升至3级！」→ 变成资料页
    「3级暗黑魔球」，按钮换成「升级」→ 点了才是下一级的确认页。
    """
    升了 = 等过 = 点升级 = 0
    等确认 = None       # 刚点过确认，等它真的升到这一级
    while True:
        窗名, 级, 是确认页 = _窗口目标(字, 队列)
        动画中 = any("已升至" in 文 for 文, _ in 字)
        if 等确认 is not None:
            if 窗名 == 名 and 级 >= 等确认 + int(是确认页):
                升了, 等确认, 等过 = 升了 + 1, None, 0
            elif 窗名 != 名 and not 动画中:
                # 窗自己关了、没看到新等级：不算成功，交给账号档案复核（Codex M1）。
                return 升了, 没看到新等级
        if 动画中 or 等确认 is not None or 窗名 != 名:
            if 等过 >= 6:
                return 升了, 没看到新等级 if 等确认 is not None else "读不出装备窗标题"
            等过 += 1
            上下文.脚本延时(900)
        else:
            if 升了 >= 一窗最多连升:
                return 升了, ""
            按钮, 原因 = 查找安全装备升级按钮(图, 字, 名, 级 - 1 if 是确认页 else 级)
            if 按钮 is None:
                return 升了, 原因
            if 是确认页:
                上下文.置脚本状态(f"装备升级：使用免费矿石升级 {名} 到 {级} 级")
                等确认, 等过, 点升级 = 级, 0, 0
            elif 点升级 >= 3:
                return 升了, "点了升级没有进确认页"
            else:
                点升级 += 1            # 资料页的「升级」只是打开下一级的确认页，不花矿石
            if 上下文.点击已确认安全按钮(*按钮) is False:
                return 升了, "点击被安全检查拦下"
            上下文.脚本延时(1200)
        图 = _截图(上下文)
        字 = _读文字(上下文, 图, 窗口区域)


def 升级英雄装备(上下文) -> bool:
    """按账号方案自动在铁匠铺用免费矿石升主力英雄装备；找不到入口或矿石不足安全跳过。"""
    from 模块 import 升级验收

    上下文._装备待复核 = False
    数据库 = getattr(上下文, "数据库", None)
    档 = 账号档案.读取最新()
    for 完成名, 状态 in 升级验收.复核(上下文, 档) if 档 else ():
        上下文.置脚本状态(f"档案复核：{完成名}{状态}")
    # 点过确认但没看到新等级的，10 分钟内不再点同一件，免得重复花矿石。
    队列 = [项 for 项 in 规划装备升级队列(档) if not 升级验收.暂缓(上下文, "装备", 项["名称"])]
    if not 队列:
        if 数据库 is not None:
            日常公共.写入任务记录(数据库, 任务键, {"下次检查时间": time.time() + 失败间隔秒})
        上下文.置脚本状态("装备升级：档案暂无待升英雄装备，跳过")
        return False
    if len(队列) >= 2 and getattr(getattr(上下文, "设置", None), "是否启用本地模型辅助", False):
        try:
            from 模块 import 本地模型助手

            排优 = 本地模型助手.协同排优战宠与装备(
                getattr(上下文, "设置", None),
                "英雄装备",
                [项["名称"] for 项 in 队列],
                主力阵容=str(getattr(上下文, "_主世界当前配兵阵容", "") or getattr(getattr(上下文, "设置", None), "阵容预设", "") or ""),
            )
            if 排优 is not None:
                新序, 理由 = 排优
                映射 = {项["名称"]: 项 for 项 in 队列}
                队列 = [映射[名] for 名 in 新序 if 名 in 映射] + [项 for 项 in 队列 if 项["名称"] not in 新序]
                上下文.置脚本状态(f"装备升级（本地AI协同排优）：{' → '.join(项['名称'] for 项 in 队列[:4])}（{理由}）")
        except Exception:
            记录当前异常()

    if not _是主世界主页(上下文, _截图(上下文)):
        return False

    已升, 升了, 原因 = None, 0, ""
    排除: set[str] = set()
    情况: dict = {}
    try:
        for _ in range(最多换几件):
            # 优先复用地图定位，定位不到时改走右侧建造菜单“英雄装备”标签安全直达
            定位 = getattr(上下文, "定位主世界建筑", None)
            入口点 = 定位("铁匠铺") if callable(定位) else None
            if 入口点 is not None:
                上下文.点击已确认安全按钮(int(入口点[0]), int(入口点[1]))
                上下文.脚本延时(1100)
                图 = _截图(上下文)
                底部字 = _读文字(上下文, 图, 底部栏区域)
                装备按钮 = 找按钮(底部字, "装备", 底部栏区域) or 找按钮(底部字, "英雄装备", 底部栏区域)
                if 装备按钮 is None or not 入口安全(图, 底部字, 装备按钮):
                    return False
                上下文.点击已确认安全按钮(*装备按钮)
                上下文.脚本延时(1400)
            elif not _通过建造菜单进入铁匠铺(上下文, 队列, 排除, 情况):
                原因 = "" if 情况 else f"待升首选 {队列[0]['名称']}，建造菜单与主页均未定位到可升入口"
                break

            图 = _截图(上下文)
            字 = _读文字(上下文, 图, 窗口区域)
            名 = _窗口目标(字, 队列)[0]
            if 名 is None and not (
                有标题(字, "铁匠铺", 120)
                or 有标题(字, "英雄装备", 120)
                or 有标题(字, "装备", 120)
                or any(项["名称"] in 文 for 项 in 队列 for 文, _ in 字)
            ):
                原因 = "未确认进入铁匠铺界面"
                break
            if any(匹配真钱价格(文, 严格=True) for 文, _ in 字):
                原因 = "画面有价格，拒绝操作"
                break
            if 有标题(字, "英雄装备", 120) and 数据库 is not None:
                上下文.置脚本状态(f"装备升级：识别到 {可升级箭头(图)} 个可升级箭头，仅统计")
                矿石 = 装备建议.读取矿石(字)
                if 矿石:
                    数据库.更新状态("装备矿石", list(矿石))
            if 名 is None:
                # 铁匠铺的卡片页：先点卡片，再看它的升级窗
                命中 = next(((项["名称"], 点) for 项 in 队列 if 项["名称"] not in 排除
                            for 文, 点 in 字 if 项["名称"] in 文 and 点[1] >= 110), None)
                if 命中 is None:
                    原因 = "铁匠铺页面上没有要升的装备"
                    break
                名, 卡片 = 命中
                if not 入口安全(图, 字, 卡片) or 上下文.点击已确认安全按钮(int(卡片[0]), int(卡片[1])) is False:
                    return False
                上下文.脚本延时(900)
                图 = _截图(上下文)
                字 = _读文字(上下文, 图, 窗口区域)
            升了, 原因 = _在窗里连升(上下文, 图, 字, 名, 队列)
            if 原因 == 没看到新等级:
                升级验收.登记(上下文, "装备", 名, 旧档=档)
                上下文._装备待复核 = not 升了
            if 升了 or 上下文._装备待复核:
                已升 = 名
                break
            上下文.置脚本状态(f"装备升级：{名} 升不了（{原因}），换下一件")
            排除.add(名)
            if "铁匠铺等级不够" in 原因:
                情况.setdefault("锁住", {})[名] = 原因
            elif "矿石不足" in 原因:
                情况.setdefault("缺矿", {})[名] = 原因
            if not 关到主页(上下文, 最多=3):
                break
    finally:
        关到主页(上下文, 最多=3)

    if 数据库 is not None:
        日常公共.写入任务记录(
            数据库,
            任务键,
            {
                "上次升级装备": 已升,
                "下次检查时间": time.time() + (成功间隔秒 if 已升 else 失败间隔秒),
            },
        )
    if 上下文._装备待复核:
        上下文._最近日常说明 = f"装备升级：{已升} {原因}"
        上下文.置脚本状态(上下文._最近日常说明)
        return False
    if 已升:
        上下文.置脚本状态(f"装备升级：{已升} 升了 {升了} 级" + (f"（停下：{原因}）" if 原因 else ""))
        return True
    if 情况 and all(名 in (情况.get("锁住") or {}) or 名 in (情况.get("缺矿") or {}) for 名 in 排除):
        # 锁住、矿石不够都是正常等待：不是失败，按 6 小时回来，别记 2 小时失败冷却、别截图
        说明 = "；".join(
            f"{标题}：{'、'.join(list(情况[键])[:4])}"
            for 键, 标题 in (("锁住", "等铁匠铺升级"), ("缺矿", "等矿石")) if 情况.get(键)
        )
        上下文.置脚本状态(f"装备升级：现在没有能升的（{说明}），6 小时后再看")
        setattr(上下文, "_最近日常说明", f"装备升级：现在没有能升的（{说明}）")
        return True
    上下文.置脚本状态("装备升级：没有确认到可安全升级的目标" + (f"（{原因}）" if 原因 else ""))
    return False
