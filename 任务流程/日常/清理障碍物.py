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
每日最多清理数 = 5
单轮最多探测数 = 8
成功后冷却秒 = 1800
无候选冷却秒 = 4 * 3600
满额冷却秒 = 6 * 3600

选中标题区域 = (180, 355, 620, 425)
操作按钮区域 = (160, 445, 640, 565)
_等级后缀正则 = re.compile(r"(?:\d+\s*[级級]|lv\.?\s*\d+|level\s*\d+)", re.IGNORECASE)

# 严格白名单：仅限可再生普通障碍物与宝石箱
允许清理障碍物词 = (
    "灌木丛", "灌木叢", "灌木",
    "蘑菇",
    "倒下的树干", "倒下的樹幹", "树干", "樹幹", "树桩", "樹樁",
    "小树", "小樹", "大树", "大樹", "松树", "松樹", "树木", "樹木", "老树", "老樹",
    "宝石箱", "寶石箱",
    "bush", "mushroom", "fallen trunk", "trunk",
    "small tree", "large tree", "pine tree", "tree", "gem box",
)

# 严格保护黑名单：节日限定、装饰、雕像、不可再生岩石、铲子/商店词一律不碰
保护不可清理词 = (
    "圣诞", "聖誕", "clashmas", "xmas", "christmas",
    "万圣", "萬聖", "halloween", "spooky",
    "周年", "週年", "anniversary", "蛋糕", "cake",
    "雕像", "statue", "装饰", "裝飾", "decoration", "ornament",
    "旗帜", "旗幟", "flag", "火把", "雪人", "灯笼", "燈籠", "墓碑",
    "石头", "石頭", "岩石", "巨石", "rock", "stone", "pillar",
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

# 外围草地探测时要避开的 HUD 与边缘功能入口（含左侧聊天拉手、商人帐篷/铸造工坊/船码头与右侧商店）
_排除区域 = (
    (0, 0, 260, 120),      # 左上头像/等级/盾牌
    (0, 115, 135, 600),    # 左侧整条边缘（部落聊天拉手、活动图标、左下进攻/战令/船码头）
    (120, 120, 275, 315),  # 左上边缘功能建筑区（商人帐篷、铸造推车、部落竞赛篷车）
    (120, 380, 265, 495),  # 左下海岸功能建筑区（夜世界小船、都城飞艇）
    (615, 0, 800, 185),    # 右上资源栏/宝石（仅遮挡 x>=615，放开右上草地树干/灌木丛）
    (675, 180, 800, 600),  # 右侧整条边缘（免费商店图标、工人/学徒、建造按钮）
    (135, 445, 675, 600),  # 底部操作栏区域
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
    """检查「移除」按钮周围是否出现绿色宝石图标。"""
    if 图像 is None or not hasattr(图像, "shape"):
        return False
    h, w = 图像.shape[:2]
    cx, cy = int(按钮中心[0]), int(按钮中心[1])
    x1, y1 = max(0, cx - 42), max(0, cy - 36)
    x2, y2 = min(w, cx + 42), min(h, cy + 20)
    if x2 <= x1 or y2 <= y1:
        return False
    块 = cv2.cvtColor(图像[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    绿 = (块[:, :, 0] >= 42) & (块[:, :, 0] <= 84) & (块[:, :, 1] >= 120) & (块[:, :, 2] >= 135)
    return int(绿.sum()) >= 55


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


def _在草地外环内(x: int, y: int) -> bool:
    """主世界最远视距下的外围草地环带（菱形村庄边缘 3 格圈，障碍物主要刷新区）。"""
    if _在排除区内(x, y):
        return False
    # 800×600 画布中，最远视距村庄大致呈以 (400, 295) 为中心的菱形：
    # |x - 400| / 315 + |y - 295| / 225 ∈ [0.68, 1.12] 恰好覆盖村庄外圈 3 格草地
    d = abs(x - 400.0) / 315.0 + abs(y - 295.0) / 225.0
    return 0.68 <= d <= 1.12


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
    暗绿团 = ((h >= 38) & (h <= 76) & (s >= 130) & (v >= 45) & (v <= 145)).astype(np.uint8)
    棕木团 = ((h >= 8) & (h <= 25) & (s >= 95) & (v >= 75) & (v <= 185)).astype(np.uint8)
    障碍团 = cv2.morphologyEx(暗绿团 | 棕木团, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    for 轮廓 in cv2.findContours(障碍团, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, 宽, 高 = cv2.boundingRect(轮廓)
        if not (10 <= 宽 <= 56 and 10 <= 高 <= 56):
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
        if 面积 < 60:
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


def _安全取消选中(上下文) -> None:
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
    关到主页(上下文, 最多=2)


def 清理障碍物(上下文) -> bool:
    """在主世界主页尝试清理 1 个白名单普通障碍物/宝石箱；每天最多 5 个，绝不误点装饰/宝石。"""
    def _记结果(状态: str, 原因: str, **详情) -> None:
        try:
            上下文._最近障碍物清理结果 = {"状态": 状态, "原因": 原因, **详情}
        except Exception:
            pass

    数据库 = getattr(上下文, "数据库", None)
    今日 = 日常公共.今日记录(数据库, 任务键) if 数据库 is not None else {"日期": 日常公共.今天(), "已清理": 0}
    已清理 = int(今日.get("已清理", 0) or 0)
    if 已清理 >= 每日最多清理数:
        if 数据库 is not None:
            今日["下次检查时间"] = time.time() + 满额冷却秒
            日常公共.写入任务记录(数据库, 任务键, 今日)
        上下文.置脚本状态(f"清理障碍物：今日已清理 {已清理}/{每日最多清理数} 个，达上限跳过")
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
    if not _是主世界主页(上下文, 主页图):
        _记结果("失败", "当前画面不是主世界主页，无法清理障碍物")
        return False

    候选们 = 查找障碍物候选点(主页图, 最多数量=单轮最多探测数)
    if not 候选们:
        if 数据库 is not None:
            今日["下次检查时间"] = time.time() + 无候选冷却秒
            日常公共.写入任务记录(数据库, 任务键, 今日)
        上下文.置脚本状态("清理障碍物：外围草地暂未发现明显障碍物候选，稍后再查")
        _记结果("无候选", "外围草地/雪地环带未检出障碍物候选点", 候选数=0, 已清理=已清理)
        return True

    跳过摘要: list[str] = []
    for 序号, (cx, cy) in enumerate(候选们, start=1):
        停止 = getattr(上下文, "停止事件", None)
        if 停止 is not None and 停止.is_set():
            _记结果("跳过(已停止)", "收到停止信号", 候选数=len(候选们))
            return True
        if _在排除区内(cx, cy):
            continue
        保活 = getattr(上下文, "保活心跳", None)
        if callable(保活):
            try:
                保活(f"清理障碍物：探测第{序号}/{len(候选们)}处")
            except Exception:
                pass
        if 序号 == 1 or 序号 % 2 == 0:
            上下文.置脚本状态(f"清理障碍物：探测外围候选 {序号}/{len(候选们)} ({cx},{cy})")
        上下文.点击已确认安全按钮(cx, cy)
        上下文.脚本延时(650)
        图 = _截图(上下文)
        if not _是主世界主页(上下文, 图):
            # 误打开了侧边聊天抽屉或弹窗：立即尝试关回主世界主页并中止本轮探测，绝不把脏页面留给后续任务
            关到主页(上下文, 最多=3)
            _记结果("失败", f"探测点({cx},{cy})触发非主页弹窗/抽屉，已关回主页中止本轮", 候选数=len(候选们))
            return False
        文字们 = _读文字(上下文, 图, (140, 350, 660, 570))
        移除点, 说明 = 查找安全移除按钮(图, 文字们)
        if 移除点 is None:
            跳过摘要.append(f"({cx},{cy}):{说明}")
            _安全取消选中(上下文)
            continue

        上下文.置脚本状态(f"清理障碍物：确认目标（{说明}），点击安全「移除」({移除点[0]},{移除点[1]})")
        上下文.点击已确认安全按钮(移除点[0], 移除点[1])
        上下文.脚本延时(1100)
        后图 = _截图(上下文)
        # 若意外弹出任何窗口（例如资源不足/工人忙弹窗），立刻安全关闭并中止本轮
        if not _是主世界主页(上下文, 后图):
            关到主页(上下文, 最多=2)
            if 数据库 is not None:
                今日["下次检查时间"] = time.time() + 无候选冷却秒
                日常公共.写入任务记录(数据库, 任务键, 今日)
            上下文.置脚本状态("清理障碍物：点击移除后出现弹窗，已安全关闭并跳过本轮")
            _记结果("失败", f"点击移除({说明})后出现意外弹窗，已关闭跳过", 目标=说明)
            return False

        今日["已清理"] = 已清理 + 1
        今日["上次清理"] = time.time()
        今日["下次检查时间"] = time.time() + 成功后冷却秒
        if 数据库 is not None:
            日常公共.写入任务记录(数据库, 任务键, 今日)
        上下文.置脚本状态(f"清理障碍物：已启动清理（{说明}，今日 {今日['已清理']}/{每日最多清理数}）")
        _记结果("成功", f"已启动清理 {说明}", 目标=说明, 已清理=今日["已清理"], 探测序号=序号)
        return True

    if 数据库 is not None:
        今日["下次检查时间"] = time.time() + 无候选冷却秒
        日常公共.写入任务记录(数据库, 任务键, 今日)
    上下文.置脚本状态(f"清理障碍物：探测 {len(候选们)} 处外围候选未发现可安全清理的普通障碍物，稍后再查")
    _记结果(
        "无目标",
        f"探测 {len(候选们)} 处候选均无可安全移除目标",
        候选数=len(候选们),
        跳过详情=跳过摘要[:4],
    )
    return True
