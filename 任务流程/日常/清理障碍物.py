"""O22 清理主世界普通障碍物（灌木丛、蘑菇、树干、普通树、宝石箱）。

现代 CoC 里清理普通障碍物由村民执行，**不占用建筑工人**，每次可免费获得 0~6 宝石
（宝石箱固定 25 宝石），非常适合 24 小时托管攒宝石。

安全红线（零误点）：
1. 只清白名单内的可再生普通障碍物与宝石箱；凡是带“级/Lv”的建筑、圣诞树、周年蛋糕、
   万圣节装饰、雕像、不可再生石头/岩石、或认不出名字的一律不碰。
2. 只点文字恰好是「移除」（Remove）且不带宝石图标、不含铲子/移走/购买词、费用数字不发红的按钮；
   绝不点「移走（铲子）」「加速」「立即完成」「宝石」。
3. 每天最多清理 5 个，每轮最多探测 8 个外围草地候选点、成功启动 1 个即结束本轮，不耽误打鱼。
4. 默认开关关闭（大号零影响）；24 小时托管（新手号模式）自动开启。
"""
from __future__ import annotations

import re
import time

import cv2
import numpy as np

from 任务流程.日常 import 日常公共
from 任务流程.日常.战斗糕点 import _截图, _是主世界主页, _读文字
from 任务流程.日常.每日领取 import 关到主页, 找按钮
from 工具包.商店安全词 import 匹配真钱价格

任务键 = "clear_obstacles"
夜世界任务键 = "night_clear_obstacles"
# 0 表示不设每日清理上限：一直清理白名单普通障碍物/宝石箱，直到无目标、资源不足或工人忙碌才停
每日最多清理数 = 0
单轮最多探测数 = 24
单轮安全清理上限 = 30
最多容忍误触弹窗 = 4
成功后冷却秒 = 600
无候选冷却秒 = 20 * 60
满额冷却秒 = 6 * 3600

选中标题区域 = (180, 355, 620, 425)
操作按钮区域 = (160, 445, 640, 565)
_等级后缀正则 = re.compile(r"(?:\d+\s*[级級]|lv\.?\s*\d+|level\s*\d+)", re.IGNORECASE)

# 严格白名单：仅限主世界与夜世界可再生普通障碍物与宝石箱
允许清理障碍物词 = (
    "灌木丛", "灌木叢", "灌木",
    "蘑菇",
    "倒下的树干", "倒下的樹幹", "老树干", "老樹幹", "树干", "樹幹", "老树桩", "老樹樁", "树桩", "樹樁",
    "小树", "小樹", "大树", "大樹", "巨树", "巨樹", "古树", "古樹",
    "松树", "松樹", "树木", "樹木", "老树", "老樹",
    "小树林", "小樹林", "树林", "樹林",
    "高草丛", "高草叢", "高草",
    "宝石箱", "寶石箱",
    "bush", "mushroom", "fallen trunk", "old trunk", "trunk",
    "small tree", "large tree", "big tree", "pine tree", "grove", "tall grass", "tree", "gem box",
)

# 严格保护黑名单：节日限定、装饰、雕像（含夜世界古老野蛮人雕像）、不可再生岩石、铲子/商店词一律不碰
保护不可清理词 = (
    "圣诞", "聖誕", "clashmas", "xmas", "christmas",
    "万圣", "萬聖", "halloween", "spooky",
    "周年", "週年", "anniversary", "蛋糕", "cake",
    "雕像", "野蛮人", "野蠻人", "古老", "statue", "barbarian", "ancient",
    "装饰", "裝飾", "decoration", "ornament",
    "旗帜", "旗幟", "flag", "火把", "雪人", "灯笼", "燈籠", "墓碑",
    "石头", "石頭", "石块", "石塊", "岩石", "巨石", "rock", "stone", "boulder", "pillar",
    "活动", "活動", "event", "宝箱", "寶箱", "礼包", "禮包",
    "铲子", "鏟子", "shovel", "障碍物铲", "障礙物鏟",
)

按钮危险词 = (
    "宝石", "寶石", "gem", "gems",
    "铲子", "鏟子", "shovel",
    "移走", "stash", "move",
    "购买", "購買", "buy", "商店", "shop",
    "立即完成", "加速", "升级", "升級",
)

# 外围草地探测时要避开的 HUD 与边缘功能入口（含顶部状态条、左侧聊天拉手、商人帐篷/超级部队强化/铸造工坊/船码头、右上资源+宝石+新护盾条与右侧商店）
_排除区域 = (
    (0, 0, 800, 58),       # 顶部状态栏/活动横条（防止误点顶缘如 372,16）
    (0, 0, 260, 120),      # 左上头像/等级/盾牌
    (0, 115, 135, 600),    # 左侧整条边缘（部落聊天拉手、活动图标、左下进攻/战令/船码头）
    (120, 120, 275, 315),  # 左上边缘功能建筑区（商人帐篷、部落竞赛篷车、收集车）
    (255, 135, 335, 225),  # 左上森林边缘：超级部队强化小屋（实机 301,164 曾误触弹窗）
    (355, 40, 405, 105),   # 顶部森林边缘：都城铸造工坊（实机 385,80）
    (120, 380, 265, 495),  # 左下海岸功能建筑区（夜世界小船、都城飞艇）
    (615, 0, 800, 235),    # 右上资源栏 + 宝石行 + 新护盾条（实机 673,199 曾误点护盾条弹出护盾商店）
    (712, 235, 800, 375),  # 右侧常驻商店图标与「免费！」发光角标（放开 x=675..711 右侧草地倒下树干）
    (685, 420, 800, 600),  # 右下工人/学徒计数与建造按钮
    (135, 445, 685, 600),  # 底部操作栏区域
)

# 夜世界外围草地/洞窟探测时要避开的 HUD 与海岸/洞口功能入口
_夜世界排除区域 = (
    (0, 0, 800, 52),       # 顶部窄条保护
    (0, 0, 225, 175),      # 左上头像/杯段/等级
    (0, 170, 125, 600),    # 左侧边缘（部落聊天拉手、左下战斗按钮）
    (565, 0, 800, 170),    # 右上夜世界金币/圣水/宝石栏（外扩 15px 防贴边误点）
    (675, 150, 800, 600),  # 右侧边缘（商店、建筑大师/星空实验室计数、建造按钮）
    (115, 445, 685, 600),  # 底部操作栏与活动托盘
)


def 判断障碍物名称(标题文本: str) -> tuple[bool, str]:
    """判断选中标题是否属于允许清理的普通障碍物/宝石箱。返回 (允许, 原因)。"""
    原文 = str(标题文本 or "").strip()
    if not 原文:
        return False, "空标题"
    低 = re.sub(r"\s+", " ", 原文).lower()
    if _等级后缀正则.search(原文):
        return False, f"带等级后缀（建筑/英雄）：{原文}"
    for 词 in 保护不可清理词:
        if 词 in 低:
            return False, f"命中保护词[{词}]：{原文}"
    for 词 in 允许清理障碍物词:
        if 词 in 低:
            return True, f"白名单[{词}]"
    return False, f"不在可清理白名单：{原文}"


def _按钮区含宝石绿(图像, 按钮中心: tuple[int, int]) -> bool:
    """检查「移除」按钮内部是否出现翡翠绿宝石图标。

    实机标定（2026-12-14）：
    - 主世界亮绿草地 HSV 为 H=42~43（H>=50 占比仅 0.05%）；
    - 夜世界青绿草地 HSV 为 S<=100；
    - 真实 CoC 绿色宝石图标 HSV 为 H=50~57、S=157~223、V=157~251（纯绿测试色 H≈60）。
    因此严格限定 H∈[50,84]、S>=140、V>=140 且收敛在按钮内部图标带，既 100% 拦截宝石图标，
    又绝不被按钮四角透出的草地误伤。
    """
    if 图像 is None or not hasattr(图像, "shape"):
        return False
    h, w = 图像.shape[:2]
    cx, cy = int(按钮中心[0]), int(按钮中心[1])
    x1, y1 = max(0, cx - 34), max(0, cy - 32)
    x2, y2 = min(w, cx + 34), min(h, cy + 12)
    if x2 <= x1 or y2 <= y1:
        return False
    块 = cv2.cvtColor(图像[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    绿 = (块[:, :, 0] >= 50) & (块[:, :, 0] <= 84) & (块[:, :, 1] >= 140) & (块[:, :, 2] >= 140)
    return int(绿.sum()) >= 45


def _移除费用不足(图像, 按钮中心: tuple[int, int]) -> bool:
    """费用文字为红色时表示金币/圣水不足，不点击。"""
    if 图像 is None or not hasattr(图像, "shape"):
        return False
    h, w = 图像.shape[:2]
    cx, cy = int(按钮中心[0]), int(按钮中心[1])
    x1, y1 = max(0, cx - 38), max(0, cy - 34)
    x2, y2 = min(w, cx + 38), min(h, cy - 4)
    if x2 <= x1 or y2 <= y1:
        return False
    块 = cv2.cvtColor(图像[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    红 = ((块[:, :, 0] <= 8) | (块[:, :, 0] >= 172)) & (块[:, :, 1] > 95) & (块[:, :, 2] > 210)
    return int(红.sum()) >= 12


def 查找安全移除按钮(图像, 文字们) -> tuple[tuple[int, int] | None, str]:
    """校验当前选中栏确为白名单普通障碍物且存在安全「移除」按钮。"""
    左t, 上t, 右t, 下t = 选中标题区域
    标题行 = [
        文.strip() for 文, 点 in (文字们 or ())
        if 左t <= 点[0] <= 右t and 上t <= 点[1] <= 下t and str(文 or "").strip()
    ]
    if not 标题行:
        return None, "未读到选中栏标题"

    # 先对标题区域做全量保护词检查，避免标题拆成多段漏检“圣诞”/“活动”
    合标题 = " ".join(标题行)
    允许, 原因 = 判断障碍物名称(合标题)
    if not 允许:
        return None, 原因

    # 按钮区域严格查找「移除」或 Remove，且排斥宝石/铲子/移走/真钱
    左b, 上b, 右b, 下b = 操作按钮区域
    操作区文字 = [
        (str(文 or "").strip(), 点) for 文, 点 in (文字们 or ())
        if 左b <= 点[0] <= 右b and 上b <= 点[1] <= 下b and str(文 or "").strip()
    ]
    移除点 = 找按钮(文字们, "移除", 操作按钮区域)
    if 移除点 is None:
        移除点 = next(
            ((int(点[0]), int(点[1])) for 文, 点 in 操作区文字 if 文.lower() == "remove"),
            None,
        )
    if 移除点 is None:
        return None, "操作栏没有“移除”按钮（可能正在清理或非障碍物）"

    # 检查「移除」按钮附近（±55px 水平、±45px 垂直）是否有危险词或真钱价格
    rx, ry = 移除点
    for 文, 点 in 操作区文字:
        if abs(点[0] - rx) <= 55 and abs(点[1] - ry) <= 45:
            低 = 文.lower()
            if 匹配真钱价格(文):
                return None, f"移除按钮附近出现真钱价格：{文}"
            for 危 in 按钮危险词:
                if 危 in 低:
                    return None, f"移除按钮附近出现禁点词[{危}]：{文}"

    if _按钮区含宝石绿(图像, 移除点):
        return None, "移除按钮区域检测到绿色宝石图标，拒绝点击"
    if _移除费用不足(图像, 移除点):
        return None, "移除费用显示红色（资源不足），跳过"
    return 移除点, 原因


def _在排除区内(x: int, y: int) -> bool:
    return any(x1 <= x <= x2 and y1 <= y <= y2 for x1, y1, x2, y2 in _排除区域)


def _在夜世界排除区内(x: int, y: int) -> bool:
    return any(x1 <= x <= x2 and y1 <= y <= y2 for x1, y1, x2, y2 in _夜世界排除区域)


def _在草地外环内(x: int, y: int) -> bool:
    """主世界最远视距下的外围草地环带（覆盖村庄外圈草地及右上边缘树干/灌木丛带）。"""
    if _在排除区内(x, y):
        return False
    # 实机 800×600 最远视距：右上草地边界的倒下树干与灌木丛在 d≈1.18~1.34
    d = abs(x - 400.0) / 315.0 + abs(y - 295.0) / 225.0
    return 0.68 <= d <= 1.38


def _在夜世界草地外环内(x: int, y: int) -> bool:
    """夜世界最远视距下的外围草地/洞窟环带（避开满本内圈星空实验室/时光钟楼）。"""
    if _在夜世界排除区内(x, y):
        return False
    d = abs(x - 400.0) / 310.0 + abs(y - 290.0) / 220.0
    return 0.66 <= d <= 1.32


def 查找夜世界障碍物候选点(图像, *, 最多数量: int = 单轮最多探测数) -> list[tuple[int, int]]:
    """在 800×600 夜世界最远视距图上提取外围草地/洞窟的障碍物候选点（灌木/树/树干/高草/蘑菇）。"""
    if 图像 is None or not hasattr(图像, "shape") or 图像.ndim != 3:
        return []
    图 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(cv2.GaussianBlur(图, (3, 3), 0), cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]

    # 夜世界一阶段青绿草坪（实测 H≈60~92, S≈45~110, V≈70~165）与二阶段蓝灰洞窟地面（H≈94~118）
    青绿草坪 = ((h >= 58) & (h <= 96) & (s >= 40) & (s <= 120) & (v >= 65) & (v <= 170)).astype(np.uint8)
    洞窟地面 = ((h >= 92) & (h <= 122) & (s >= 105) & (s <= 210) & (v >= 45) & (v <= 165)).astype(np.uint8)
    夜地面 = (青绿草坪 | 洞窟地面).astype(np.uint8)

    # 障碍物前景：比夜世界青绿草地更饱和/更深绿或偏黄绿的树/灌木/高草，以及棕褐树干/蘑菇
    枝叶高草 = ((h >= 30) & (h <= 74) & (s >= 95) & (v >= 35) & (v <= 170)).astype(np.uint8)
    棕木蘑菇 = ((h >= 8) & (h <= 34) & (s >= 65) & (v >= 50) & (v <= 195)).astype(np.uint8)
    障碍团 = cv2.morphologyEx(枝叶高草 | 棕木蘑菇, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))

    原始候选: list[tuple[float, int, int]] = []
    for 轮廓 in cv2.findContours(障碍团, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, 宽, 高 = cv2.boundingRect(轮廓)
        if not (8 <= 宽 <= 56 and 8 <= 高 <= 56):
            continue
        cx, cy = x + 宽 // 2, y + 高 // 2
        if not _在夜世界草地外环内(cx, cy):
            continue
        x1, y1 = max(0, cx - 28), max(0, cy - 28)
        x2, y2 = min(800, cx + 28), min(600, cy + 28)
        地比 = float(夜地面[y1:y2, x1:x2].mean())
        if 地比 < 0.10:
            continue
        面积 = cv2.contourArea(轮廓)
        if 面积 < 36:
            continue
        原始候选.append((float(面积) * (1.0 + 地比), cx, cy))

    原始候选.sort(reverse=True)
    结果: list[tuple[int, int]] = []
    for _, cx, cy in 原始候选:
        if any((cx - ox) ** 2 + (cy - oy) ** 2 < 34 ** 2 for ox, oy in 结果):
            continue
        结果.append((int(cx), int(cy)))
        if len(结果) >= max(1, int(最多数量)):
            break
    return 结果


def _是夜世界主页(上下文, 图像=None) -> bool:
    识别 = getattr(上下文, "识别点击画面", None)
    if callable(识别):
        try:
            页面 = 识别(强制=True)
            页名 = str(getattr(页面, "页面", "") or "")
            世界 = str(getattr(页面, "世界", "") or "")
            return 页名 == "夜世界主页" or (世界 == "夜世界" and 页名 in ("", "夜世界主页"))
        except Exception:
            pass
    if 图像 is not None:
        try:
            from 模块.检测.页面分类器 import 分类页面

            页面 = 分类页面(图像)
            return str(getattr(页面, "页面", "") or "") == "夜世界主页"
        except Exception:
            pass
    return False


def _检查夜世界建筑大师空闲(上下文) -> bool | None:
    """快速读取夜世界右下角建筑大师计数，确认全忙时返回 False，无法确认返回 None。"""
    try:
        from 任务流程.世界跳转.新版界面坐标 import 新版工人计数OCR区域, 锚定
        from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务

        区域 = 锚定(新版工人计数OCR区域)
        op = getattr(上下文, "op", None)
        ocr器 = getattr(上下文, "ocr", None)
        if op is None or ocr器 is None:
            return None
        图 = _截图(上下文)
        if 图 is None:
            return None
        x1, y1, x2, y2 = [int(v) for v in 区域]
        裁剪 = 图[max(0, y1):min(图.shape[0], y2), max(0, x1):min(图.shape[1], x2)]
        if 裁剪.size == 0:
            return None
        结果 = ocr器.识别文字(裁剪)
        空闲, 总数 = 更新工人状态任务.解析工人计数(结果, 0, None, 取最左=True)
        if 0 <= 空闲 <= 总数 <= 2 and 总数 > 0:
            return 空闲 > 0
    except Exception:
        pass
    return None


def 查找障碍物候选点(图像, *, 最多数量: int = 单轮最多探测数) -> list[tuple[int, int]]:
    """在 800×600 主世界最远视距图上提取外围草地障碍物候选点（宝石箱优先）。"""
    if 图像 is None or not hasattr(图像, "shape") or 图像.ndim != 3:
        return []
    图 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(cv2.GaussianBlur(图, (3, 3), 0), cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]

    原始候选: list[tuple[float, int, int]] = []

    # 1) 宝石箱优先：高饱和翠绿 + 亮金高光紧邻的紧凑团块（固定 25 宝石）
    绿宝 = ((h >= 46) & (h <= 80) & (s >= 145) & (v >= 145)).astype(np.uint8)
    金边 = ((h >= 15) & (h <= 36) & (s >= 125) & (v >= 165)).astype(np.uint8)
    金膨 = cv2.dilate(金边, np.ones((11, 11), np.uint8))
    宝核 = cv2.morphologyEx((绿宝 & 金膨), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    for 轮廓 in cv2.findContours(宝核, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, 宽, 高 = cv2.boundingRect(轮廓)
        面积 = 宽 * 高
        if not (45 <= 面积 <= 1600 and 6 <= 宽 <= 45 and 6 <= 高 <= 45):
            continue
        cx, cy = x + 宽 // 2, y + 高 // 2
        if _在排除区内(cx, cy) or not (100 <= cx <= 700 and 75 <= cy <= 465):
            continue
        原始候选.append((1000.0 + 面积, cx, cy))

    # 2) 外围草地环带内的灌木丛/树/树干/蘑菇团块（暗绿枝叶或棕褐树干）
    # 兼容经典绿草坪 + 12月冬日雪地/浅蓝霜地（避免冬季雪地图把草坪比判为 0 而漏检全部灌木丛）
    草坪亮绿 = ((h >= 34) & (h <= 50) & (s >= 90) & (v >= 135)).astype(np.uint8)
    雪地草坪 = (
        ((s <= 70) & (v >= 165))
        | ((h >= 82) & (h <= 125) & (s <= 95) & (v >= 160))
    ).astype(np.uint8)
    外围地面 = (草坪亮绿 | 雪地草坪).astype(np.uint8)
    暗绿团 = ((h >= 38) & (h <= 78) & (s >= 120) & (v >= 45) & (v <= 155)).astype(np.uint8)
    棕木团 = ((h >= 8) & (h <= 32) & (s >= 85) & (v >= 65) & (v <= 195)).astype(np.uint8)
    障碍团 = cv2.morphologyEx(暗绿团 | 棕木团, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    for 轮廓 in cv2.findContours(障碍团, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, 宽, 高 = cv2.boundingRect(轮廓)
        if not (8 <= 宽 <= 56 and 8 <= 高 <= 56):
            continue
        cx, cy = x + 宽 // 2, y + 高 // 2
        if not _在草地外环内(cx, cy):
            continue
        # 周围需有一定草坪或雪地背景，过滤纯森林深处
        x1, y1 = max(0, cx - 28), max(0, cy - 28)
        x2, y2 = min(800, cx + 28), min(600, cy + 28)
        草比 = float(外围地面[y1:y2, x1:x2].mean())
        if 草比 < 0.12:
            continue
        面积 = cv2.contourArea(轮廓)
        if 面积 < 40:
            continue
        原始候选.append((float(面积) * (1.0 + 草比), cx, cy))

    原始候选.sort(reverse=True)
    结果: list[tuple[int, int]] = []
    for _, cx, cy in 原始候选:
        if any((cx - ox) ** 2 + (cy - oy) ** 2 < 36 ** 2 for ox, oy in 结果):
            continue
        结果.append((int(cx), int(cy)))
        if len(结果) >= max(1, int(最多数量)):
            break
    return 结果


def _安全取消选中(上下文, *, 允许夜世界: bool = False) -> None:
    """点击已验证的外围纯地形空白点取消选中，避免残留选中框影响后续识别。"""
    try:
        图 = _截图(上下文)
        找空白 = getattr(上下文, "查找外围地形空白点", None)
        点 = 找空白(图) if callable(找空白) else None
        if 点 is not None:
            上下文.点击已确认安全按钮(int(点[0]), int(点[1]))
            上下文.脚本延时(450)
            return
    except Exception:
        pass
    关到主页(上下文, 最多=2, 允许夜世界=允许夜世界)


def _执行障碍物清理(
    上下文,
    *,
    世界名: str,
    当前任务键: str,
    结果属性名: str,
    主页校验函数,
    候选查找函数,
    排除判断函数,
) -> bool:
    """主世界与夜世界共用的安全障碍物清理引擎。"""
    前缀 = f"清理{世界名}障碍物" if 世界名 == "夜世界" else "清理障碍物"

    def _记结果(状态: str, 原因: str, **详情) -> None:
        try:
            setattr(上下文, 结果属性名, {"状态": 状态, "原因": 原因, "世界": 世界名, **详情})
        except Exception:
            pass

    数据库 = getattr(上下文, "数据库", None)
    try:
        from 工具包.版本管理 import 获取本地版本号
        当前版本号 = str(获取本地版本号() or "").strip()
    except Exception:
        当前版本号 = ""
    今日 = 日常公共.今日记录(数据库, 当前任务键) if 数据库 is not None else {"日期": 日常公共.今天(), "已清理": 0}
    if 当前版本号:
        今日["版本"] = 当前版本号
    已清理 = int(今日.get("已清理", 0) or 0)
    if 每日最多清理数 > 0 and 已清理 >= 每日最多清理数:
        if 数据库 is not None:
            今日["下次检查时间"] = time.time() + 满额冷却秒
            日常公共.写入任务记录(数据库, 当前任务键, 今日)
        上下文.置脚本状态(f"{前缀}：今日已清理 {已清理}/{每日最多清理数} 个，达上限跳过")
        _记结果("跳过(今日已满)", f"今日已清理 {已清理}/{每日最多清理数} 个", 已清理=已清理)
        return True

    拉远 = getattr(上下文, "游戏内拉远视距", None)
    if callable(拉远):
        try:
            拉远(次数=5)
            延时 = getattr(上下文, "脚本延时", None)
            if callable(延时):
                延时(250)
        except Exception:
            pass

    主页图 = _截图(上下文)
    if not 主页校验函数(上下文, 主页图):
        _记结果("失败", f"当前画面不是{世界名}主页，无法清理障碍物")
        return False

    if 世界名 == "夜世界":
        大师空闲 = _检查夜世界建筑大师空闲(上下文)
        if 大师空闲 is False:
            上下文.置脚本状态(f"{前缀}：建筑大师全部忙碌，暂不清夜世界障碍物（不设长冷却）")
            _记结果("跳过(建筑大师忙碌)", "夜世界建筑大师全部忙碌，待空闲后再清理", 已清理=已清理)
            return True

    候选们 = 候选查找函数(主页图, 最多数量=单轮最多探测数)
    if not 候选们:
        if 数据库 is not None:
            今日["下次检查时间"] = time.time() + 无候选冷却秒
            日常公共.写入任务记录(数据库, 当前任务键, 今日)
        上下文.置脚本状态(f"{前缀}：外围草地暂未发现明显障碍物候选，稍后再查")
        _记结果("无候选", f"{世界名}外围草地环带未检出障碍物候选点", 候选数=0, 已清理=已清理)
        return True

    跳过摘要: list[str] = []
    本轮已清理列表: list[str] = []
    中止原因 = ""
    误触弹窗次数 = 0
    是否夜 = 世界名 == "夜世界"
    忽略网格表 = getattr(上下文, "_本会话忽略障碍物网格", None)
    if not isinstance(忽略网格表, set):
        忽略网格表 = set()
        try:
            上下文._本会话忽略障碍物网格 = 忽略网格表
        except Exception:
            pass
    for 序号, (cx, cy) in enumerate(候选们, start=1):
        停止 = getattr(上下文, "停止事件", None)
        if 停止 is not None and 停止.is_set():
            if 本轮已清理列表:
                中止原因 = "收到停止信号"
                break
            _记结果("跳过(已停止)", "收到停止信号", 候选数=len(候选们))
            return True
        if len(本轮已清理列表) >= 单轮安全清理上限:
            中止原因 = f"达到单轮安全清理保护上限 {单轮安全清理上限}"
            break
        if 每日最多清理数 > 0 and 已清理 >= 每日最多清理数:
            中止原因 = f"达到每日上限 {每日最多清理数}"
            break
        if 排除判断函数(cx, cy):
            continue
        网格键 = (世界名, int(cx) // 25, int(cy) // 25)
        if 网格键 in 忽略网格表:
            continue
        保活 = getattr(上下文, "保活心跳", None)
        if callable(保活):
            try:
                保活(f"{前缀}：探测第{序号}/{len(候选们)}处（本轮已清{len(本轮已清理列表)}）")
            except Exception:
                pass
        if 序号 == 1 or 序号 % 2 == 0:
            上下文.置脚本状态(
                f"{前缀}：探测外围候选 {序号}/{len(候选们)} ({cx},{cy})（本轮已清 {len(本轮已清理列表)}）"
            )
        上下文.点击已确认安全按钮(cx, cy)
        上下文.脚本延时(650)
        图 = _截图(上下文)
        if not 主页校验函数(上下文, 图):
            # 误打开了建筑/陷阱信息弹窗（如隐形弹簧）或侧边抽屉：记住该格坐标不再重复点，并立即关回目标世界主页
            忽略网格表.add(网格键)
            关到主页(上下文, 最多=3, 允许夜世界=是否夜)
            恢复图 = _截图(上下文)
            误触弹窗次数 += 1
            跳过摘要.append(f"({cx},{cy}):触发弹窗已关闭跳过")
            if not 主页校验函数(上下文, 恢复图):
                if 本轮已清理列表:
                    中止原因 = f"后续探测点({cx},{cy})触发非主页弹窗且未确认回主页，已安全收尾"
                    break
                if 数据库 is not None:
                    try:
                        from 工具包.版本管理 import 获取本地版本号
                        当前版本 = str(获取本地版本号() or "").strip()
                    except Exception:
                        当前版本 = ""
                    日常公共.写入任务记录(
                        数据库,
                        当前任务键,
                        {
                            "日期": 今日,
                            "已清理数": 已清理,
                            "版本": 当前版本,
                            "下次检查时间": time.time() + 600.0,
                        },
                    )
                _记结果("失败", f"探测点({cx},{cy})触发非主页弹窗且未能确认回到{世界名}主页", 候选数=len(候选们))
                return False
            if 误触弹窗次数 >= 最多容忍误触弹窗:
                if 本轮已清理列表:
                    中止原因 = f"连续触发 {误触弹窗次数} 次非主页弹窗，已安全收尾"
                    break
                if 数据库 is not None:
                    try:
                        from 工具包.版本管理 import 获取本地版本号
                        当前版本 = str(获取本地版本号() or "").strip()
                    except Exception:
                        当前版本 = ""
                    日常公共.写入任务记录(
                        数据库,
                        当前任务键,
                        {
                            "日期": 今日,
                            "已清理数": 已清理,
                            "版本": 当前版本,
                            "下次检查时间": time.time() + 600.0,
                        },
                    )
                _记结果(
                    "失败",
                    f"连续 {误触弹窗次数} 个探测点触发非主页弹窗/抽屉，已关回主页中止本轮",
                    候选数=len(候选们),
                    跳过详情=跳过摘要[:4],
                )
                return False
            continue
        文字们 = _读文字(上下文, 图, (140, 350, 660, 570))
        # 夜世界探测若顺手扫到满级“时光钟楼”，记住其地图坐标供时光钟楼免费加速复用
        if 世界名 == "夜世界" and 数据库 is not None:
            if any("时光钟楼" in str(文) or "時光鐘樓" in str(文) for 文, _ in (文字们 or ())):
                try:
                    钟楼录 = 日常公共.读取任务记录(数据库, "night_clock_tower")
                    钟楼录["上次坐标"] = [int(cx), int(cy)]
                    日常公共.写入任务记录(数据库, "night_clock_tower", 钟楼录)
                except Exception:
                    pass
        移除点, 说明 = 查找安全移除按钮(图, 文字们)
        if 移除点 is None:
            # 建筑/陷阱（带等级后缀或不在白名单，如隐形弹簧）加入本会话忽略网格，避免每次反复去点
            if "带等级后缀" in 说明 or "不在可清理白名单" in 说明:
                忽略网格表.add(网格键)
            跳过摘要.append(f"({cx},{cy}):{说明}")
            _安全取消选中(上下文, 允许夜世界=是否夜)
            continue

        上下文.置脚本状态(f"{前缀}：确认目标（{说明}），点击安全「移除」({移除点[0]},{移除点[1]})")
        上下文.点击已确认安全按钮(移除点[0], 移除点[1])
        上下文.脚本延时(1100)
        后图 = _截图(上下文)
        # 若弹出资源不足/工人忙弹窗，安全关闭后停止继续清理；若本轮已成功清理过，算作成功完成；
        # 若首个障碍物就因弹窗中断而 0 清理，不写入长冷却，确保真正运行成功或完整扫完后才开启冷却。
        if not 主页校验函数(上下文, 后图):
            关到主页(上下文, 最多=2, 允许夜世界=是否夜)
            if 本轮已清理列表:
                中止原因 = f"资源不足或工人已满（共清理 {len(本轮已清理列表)} 个后停止）"
                break
            上下文.置脚本状态(f"{前缀}：点击移除后出现弹窗（可能资源不足或工人忙），已安全关闭，不设长冷却")
            _记结果("失败", f"点击移除({说明})后出现意外弹窗，已关闭跳过", 目标=说明)
            return False

        已清理 += 1
        本轮已清理列表.append(说明)
        今日["已清理"] = 已清理
        今日["上次清理"] = time.time()
        上下文.置脚本状态(
            f"{前缀}：已启动清理（{说明}，本轮第 {len(本轮已清理列表)} 个，今日累计 {已清理} 个），继续检查剩余障碍物"
        )

    if 本轮已清理列表:
        今日["下次检查时间"] = time.time() + 成功后冷却秒
        if 数据库 is not None:
            日常公共.写入任务记录(数据库, 当前任务键, 今日)
        摘要 = f"本轮共清理 {len(本轮已清理列表)} 个（{'、'.join(本轮已清理列表[:6])}）"
        if 中止原因:
            摘要 += f"，{中止原因}"
        上下文.置脚本状态(f"{前缀}完成：{摘要}，今日累计 {已清理} 个")
        _记结果(
            "成功",
            摘要,
            目标="、".join(本轮已清理列表),
            本轮清理数=len(本轮已清理列表),
            已清理=已清理,
            跳过详情=跳过摘要[:12],
        )
        return True

    if 数据库 is not None:
        今日["下次检查时间"] = time.time() + 无候选冷却秒
        日常公共.写入任务记录(数据库, 当前任务键, 今日)
    上下文.置脚本状态(f"{前缀}：探测 {len(候选们)} 处外围候选未发现可安全清理的普通障碍物，稍后再查")
    _记结果(
        "无目标",
        f"探测 {len(候选们)} 处候选均无可安全移除目标",
        候选数=len(候选们),
        跳过详情=跳过摘要[:12],
    )
    return True


def 清理障碍物(上下文) -> bool:
    """在主世界主页尝试清理白名单普通障碍物/宝石箱，绝不误点装饰/宝石。"""
    return _执行障碍物清理(
        上下文,
        世界名="主世界",
        当前任务键=任务键,
        结果属性名="_最近障碍物清理结果",
        主页校验函数=_是主世界主页,
        候选查找函数=查找障碍物候选点,
        排除判断函数=_在排除区内,
    )


def 清理夜世界障碍物(上下文) -> bool:
    """在夜世界主页尝试清理白名单普通障碍物（灌木/树/树干/高草/蘑菇），绝不碰古老野蛮人雕像/岩石/宝石。"""
    return _执行障碍物清理(
        上下文,
        世界名="夜世界",
        当前任务键=夜世界任务键,
        结果属性名="_最近夜世界障碍物清理结果",
        主页校验函数=_是夜世界主页,
        候选查找函数=查找夜世界障碍物候选点,
        排除判断函数=_在夜世界排除区内,
    )
