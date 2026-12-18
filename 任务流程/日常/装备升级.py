"""O17 铁匠铺英雄装备自动升级（只花免费矿石，绝不花宝石补矿石或自动换装）。

决策：根据账号档案与 `账号接管` 推荐出战编组，按优先级选出主力王正在使用的未满级装备
（永恒书卷、狂暴宝石、巨型手套、冰封箭矢、治疗胡须、暗黑皇冠、巨型箭矢、电靴等）。

安全红线：
1. 必须读到「铁匠铺 / 英雄装备」标题才继续；绝不点购买装备、换装、宝石补足矿石。
2. 「升级」按钮必须文字匹配、不带宝石词/真钱词、按钮区无绿色宝石图标、矿石费用文字不发红。
3. 每轮最多升 1 级，6 小时检查一次；大号默认关闭，24 小时托管自动开启。
"""
from __future__ import annotations

from 模块.名称识别 import 同名
from 工具包.异常记录 import 记录当前异常
import re
import time

import cv2

from 任务流程.日常 import 日常公共
from 任务流程.日常.战斗糕点 import _截图, _是主世界主页, _读文字
from 任务流程.日常.每日领取 import 关到主页, 找按钮, 有标题
from 工具包.商店安全词 import 匹配真钱价格
from 模块 import 装备建议, 知识库, 账号档案

任务键 = "equipment_upgrade"
窗口区域 = (70, 20, 740, 580)
底部栏区域 = (160, 380, 660, 550)
升级按钮区域 = (360, 410, 680, 550)
成功间隔秒 = 4 * 3600
失败间隔秒 = 6 * 3600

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
    x1, y1 = max(0, cx - 55), max(0, cy - 36)
    x2, y2 = min(w, cx + 55), min(h, cy + 40)
    if x2 <= x1 or y2 <= y1:
        return False
    块 = cv2.cvtColor(图像[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    红 = ((块[:, :, 0] <= 8) | (块[:, :, 0] >= 172)) & (块[:, :, 1] > 95) & (块[:, :, 2] > 210)
    return int(红.sum()) >= 12


def 入口安全(图像, 文字们, 点):
    if 图像 is None or getattr(图像, "shape", ()) != (600, 800, 3):
        return False
    for 文, (x, y) in 文字们:
        if 匹配真钱价格(文, 严格=True):
            return False
        if abs(x-点[0]) <= 75 and abs(y-点[1]) <= 45:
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
    if any("需要" in 文 and "铁匠铺" in 文 for 文, _ in 文字们):
        return None, "铁匠铺等级不足"
    标题 = [m for 文, (_, y) in 文字们 if y <= 75
          and (m := re.fullmatch(r"[将將](.+?)升至(\d+)[级級][?？]?", 文))]
    if 标题:
        if (len(标题)!=1 or not 同名(目标装备名,标题[0][1]) or 原级 is None
                or int(标题[0][2]) != 原级+1):
            return None, "目标名或下一级不一致"
    elif not any(同名(目标装备名, 文) and 点[1]<=100 for 文, 点 in 文字们):
        return None, f"未确认目标装备详情页：{目标装备名}"
    按钮 = 找按钮(文字们, "确认" if 标题 else "升级", 升级按钮区域)
    if 标题 and not 按钮:
        return None, "未见同一装备的确认按钮"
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


def _通过建造菜单进入铁匠铺(上下文, 队列: list[dict]) -> bool:
    """无铁匠铺地图坐标时，改走右侧建造菜单“英雄装备”标签安全直达装备/铁匠铺页面。"""
    if not callable(getattr(上下文, "点击", None)):
        return False
    from 任务流程.建造菜单公共 import 建造菜单助手

    助手 = 建造菜单助手(上下文)
    已打开, 结果 = 助手._公共_打开建造菜单并切换标签(上下文, "英雄装备", 夜世界=False)
    if not 已打开:
        return False
    候选名们 = [str(项.get("名称") or "").strip() for 项 in (队列 or [])[:8] if str(项.get("名称") or "").strip()]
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
            结果 = 修复列表(上下文,getattr(助手,"_最近建造菜单帧ROI",None),结果,候选名们,
                       getattr(助手,"ocr引擎",None),类型="装备")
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
                if not 文本 or 匹配真钱价格(文本, 严格=True) or any(危 in 低 for 危 in _禁点词):
                    continue
                if 助手._公共_文本包含危险词(文本):
                    continue
                if 590 <= cx <= 785 and 70 <= cy <= 530:
                    条目们.append((文本, cx, cy))
            # 按推荐队列优先顺序匹配装备名称
            目标点 = None
            for 名 in 候选名们:
                for 文本, cx, cy in 条目们:
                    if 同名(名, 文本):
                        目标点 = (cx, cy)
                        break
                if 目标点 is not None:
                    break
            if 目标点 is None:
                continue
            if not 入口安全(_截图(上下文), 条目位置, 目标点):
                return False
            if not 助手._公共_点击建造菜单安全点(上下文, 目标点[0], 目标点[1], 延时=1200):
                return False
            图 = _截图(上下文)
            字 = _读文字(上下文, 图, 窗口区域)
            if (
                有标题(字, "铁匠铺", 120)
                or 有标题(字, "英雄装备", 120)
                or 有标题(字, "装备", 120)
                or any(同名(名, 文) or (点[1]<=75 and 文.startswith(("将"+名+"升至","將"+名+"升至"))) for 名 in 候选名们 for 文, 点 in 字)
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


def 升级英雄装备(上下文) -> bool:
    """按账号方案自动在铁匠铺用免费矿石升 1 级主力英雄装备；找不到入口或矿石不足安全跳过。"""
    上下文._装备待复核 = False
    数据库 = getattr(上下文, "数据库", None)
    档 = 账号档案.读取最新()
    from 模块 import 升级验收
    for 名, 状态 in 升级验收.复核(上下文, 档) if 档 else ():
        上下文.置脚本状态(f"档案复核：{名}{状态}")
    队列 = [项 for 项 in 规划装备升级队列(档) if not 升级验收.暂缓(上下文, "装备", 项["名称"])]
    if not 队列:
        if 数据库 is not None:
            日常公共.写入任务记录(数据库, 任务键, {"下次检查时间": time.time() + 失败间隔秒})
        上下文.置脚本状态("装备升级：档案暂无待升英雄装备，跳过")
        return False

    if not _是主世界主页(上下文, _截图(上下文)):
        return False

    已升 = None
    try:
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
        elif not _通过建造菜单进入铁匠铺(上下文, 队列):
            if 数据库 is not None:
                日常公共.写入任务记录(数据库, 任务键, {"下次检查时间": time.time() + 失败间隔秒})
            上下文.置脚本状态(
                f"装备升级：待升首选 {队列[0]['名称']}（当前 {队列[0]['等级']} 级），建造菜单与主页均未定位到可升入口，稍后再试"
            )
            return False

        图 = _截图(上下文)
        字 = _读文字(上下文, 图, 窗口区域)
        候选名们 = [项["名称"] for 项 in 队列[:8]]
        在铁匠铺 = (
            有标题(字, "铁匠铺", 120)
            or 有标题(字, "英雄装备", 120)
            or 有标题(字, "装备", 120)
            or any(同名(名, 文) or (点[1]<=75 and 文.startswith(("将"+名+"升至","將"+名+"升至"))) for 名 in 候选名们 for 文, 点 in 字)
        )
        if not 在铁匠铺:
            上下文.置脚本状态("装备升级：未确认进入铁匠铺界面，关闭跳过")
            return False

        if any(匹配真钱价格(文, 严格=True) for 文, _ in 字):
            上下文.置脚本状态("装备升级：画面有价格，拒绝操作")
            return False
        if 有标题(字, "英雄装备", 120) and 数据库 is not None:
            上下文.置脚本状态(f"装备升级：识别到 {可升级箭头(图)} 个可升级箭头，仅统计")
            矿石 = 装备建议.读取矿石(字)
            if 矿石:
                数据库.更新状态("装备矿石", list(矿石))
        for 候选 in 队列[:8]:
            名 = 候选["名称"]
            # 若通过建造菜单直接打开了该装备详情页，直接校验安全升级按钮
            直接按钮, _ = 查找安全装备升级按钮(图, 字, 名, 候选["等级"])
            if 直接按钮 is not None:
                上下文.置脚本状态(f"装备升级：使用免费矿石升级 {名}（当前 {候选['等级']} 级）")
                if 上下文.点击已确认安全按钮(*直接按钮) is False:
                    return False
                已升 = 名
                break
            卡片 = next((点 for 文, 点 in 字 if 同名(名, 文) and 点[1] >= 110), None)
            if 卡片 is None:
                continue
            if not 入口安全(图, 字, 卡片) or 上下文.点击已确认安全按钮(int(卡片[0]), int(卡片[1])) is False:
                return False
            上下文.脚本延时(900)
            详图 = _截图(上下文)
            详字 = _读文字(上下文, 详图, 窗口区域)
            按钮, 说明 = 查找安全装备升级按钮(详图, 详字, 名, 候选["等级"])
            if 按钮 is None:
                上下文.置脚本状态(f"装备升级：{名} 跳过（{说明}）")
                break
            上下文.置脚本状态(f"装备升级：使用免费矿石升级 {名}（当前 {候选['等级']} 级）")
            if 上下文.点击已确认安全按钮(*按钮) is False:
                return False
            已升 = 名
            break
        if 已升:
            升级验收.登记(上下文, "装备", 已升, 旧档=档)
            from 模块.任务时序 import 等待证据
            def 等级变化():
                字幕 = _读文字(上下文, _截图(上下文), 窗口区域)
                return 升级验收.装备已升级(已升, 候选["等级"], 字幕)
            if not 等待证据(上下文, 等级变化, (350, 700, 1000, 1300)):
                上下文._装备待复核 = True
                上下文._最近日常说明 = f"装备升级：{已升} 未见新等级，待档案复核"
                上下文.置脚本状态(上下文._最近日常说明)
                return False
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
    if 已升:
        上下文.置脚本状态(f"装备升级：已验证 {已升} 升至 {候选['等级'] + 1} 级")
    else:
        上下文.置脚本状态("装备升级：没有确认到可安全升级的目标")
    return bool(已升)
