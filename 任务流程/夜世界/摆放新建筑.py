"""夜世界：把建造菜单里蓝色「[新]」卡摆出来。

12/22 实机：建筑大师大本营点开是「升级尚未解锁：请先建造以下建筑」，以前一直跳过新卡，
所以大本营永远升不了、金币一直满着。点新卡后游戏自己挑好空位，亮出红叉和绿勾，点绿勾就成；
陷阱当场摆好、不占建筑大师；城墙和别的建筑都要有空闲大师，没有就弹「8 宝石」催完成的窗。
熔岩火炮、撼地巨石这类点了先进商店页，还要再点一次箭头指着的那张卡。

只摆金币、圣水、免费三种；价格是宝石的（博仔棚屋 1000 宝石）和看不清图标的一律不碰。
"""
from __future__ import annotations

import math
import re
import time

import cv2
import numpy as np

from 任务流程.日常 import 日常公共
from 工具包.运行路径 import 解析数据子路径
from 工具包.异常记录 import 记录当前异常
from 模块.名称识别 import 标准名

锁本任务键 = "night_hall_locked"
锁本重看秒 = 12 * 3600
_蓝卡 = (94, 106)
_图标 = {"金币": (18, 32, 0.20), "圣水": (130, 155, 0.15), "宝石": (40, 80, 0.05)}


def _中心(项) -> tuple[float, float]:
    xs, ys = [float(p[0]) for p in 项[0]], [float(p[1]) for p in 项[0]]
    return sum(xs) / len(xs), sum(ys) / len(ys)


def _占比(hsv, 低: int, 高: int, 饱和: int = 110, 亮: int = 120) -> float:
    if not hsv.size:
        return 0.0
    return float((
        (hsv[:, :, 0] >= 低) & (hsv[:, :, 0] <= 高) & (hsv[:, :, 1] >= 饱和) & (hsv[:, :, 2] >= 亮)
    ).mean())


def 价格资源(菜单图, 价y: float, 左: int = 585) -> str | None:
    """价格右边那个小图标是哪种资源；看不清返回 None，两种都像也当看不清。"""
    if not isinstance(菜单图, np.ndarray) or 菜单图.ndim != 3:
        return None
    块 = 菜单图[max(0, int(价y) - 8):int(价y) + 9, 783 - 左:797 - 左]
    if not 块.size:
        return None
    hsv = cv2.cvtColor(np.ascontiguousarray(块), cv2.COLOR_BGR2HSV)
    像 = [名 for 名, (低, 高, 门) in _图标.items() if _占比(hsv, 低, 高) >= 门]
    return 像[0] if len(像) == 1 else None


def 找新卡(ocr结果, 菜单图, 左: int = 585) -> list[dict]:
    """蓝底的「[新]」卡：{名称, 价, 资源, 数量, 坐标}。资源是 金币/圣水/免费，其它一律不返回。"""
    if not isinstance(菜单图, np.ndarray) or 菜单图.ndim != 3 or not ocr结果:
        return []
    项们 = []
    for 项 in ocr结果:
        try:
            x, y = _中心(项)
            项们.append((x, y, str(项[1] or "").strip()))
        except (TypeError, ValueError, IndexError, ZeroDivisionError):
            continue
    卡们 = []
    for x, y, 文 in 项们:
        if not (610 <= x <= 735 and 50 <= y <= 500) or len(re.findall(r"[一-鿿]", 文)) < 2:
            continue
        底 = 菜单图[int(y) + 10:int(y) + 20, 690 - 左:728 - 左]
        if not 底.size or _占比(cv2.cvtColor(np.ascontiguousarray(底), cv2.COLOR_BGR2HSV), *_蓝卡, 140, 180) < 0.5:
            continue
        同行 = [(行y, 字) for 行x, 行y, 字 in 项们 if 行x > 735 and 4 <= 行y - y <= 32]
        数量 = re.search(r"[x×X]\s*(\d{1,2})\s*$", 文)
        卡 = {
            "名称": "城墙" if 文[1:2] in ("墙", "牆") else 标准名(re.sub(r"\s*[x×X]\s*\d+\s*$", "", 文)),
            "数量": int(数量.group(1)) if 数量 else 1,
            "坐标": (int(690), int(y) + 14),
        }
        价们 = [(行y, re.sub(r"\D", "", 字)) for 行y, 字 in 同行 if re.fullmatch(r"[\d\s,.]{3,}", 字)]
        if 价们:
            价y, 价 = 价们[-1]
            资源 = 价格资源(菜单图, 价y, 左)
            if 资源 in ("金币", "圣水") and int(价 or 0) > 0:
                卡们.append({**卡, "价": int(价), "资源": 资源})
        elif any(re.sub(r"\s", "", 字) in ("免费", "免費") for _, 字 in 同行):
            免费y = next(行y for 行y, 字 in 同行 if re.sub(r"\s", "", 字) in ("免费", "免費"))
            if 价格资源(菜单图, 免费y, 左) is None:
                卡们.append({**卡, "价": 0, "资源": "免费"})
    return 卡们


def 找摆放按钮(图) -> tuple[tuple[int, int], tuple[int, int]] | None:
    """摆放时飘在建筑上面的一对按钮：(红叉, 绿勾)，800×600 坐标。绿勾变灰（位置不行）就返回 None。

    按钮跟着镜头缩放：近景 39×51，拉到最远只有 16×23（12/22 12:06 特斯拉电磁塔、城墙就是这样漏掉的），2 本新村更远，只有 13×18，
    灯光外还会暗一截。所以不认死尺寸，只认「一样大、并排、隔 1.6 个身位、中间有白色图案」。
    """
    if not isinstance(图, np.ndarray) or 图.ndim != 3:
        return None
    图 = 图 if 图.shape[:2] == (600, 800) else cv2.resize(图, (800, 600))
    hsv = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    白 = (s <= 85) & (v >= 135)

    def 方块(掩, 修边: bool = False):
        # 中间白色的叉、勾和上沿高光占掉一半，填充率只有 0.51～0.70。
        _, 标, 表, _ = cv2.connectedComponentsWithStats(掩.astype(np.uint8))
        框们 = [tuple(行) for 行 in 表[1:]]
        if 修边:
            框们 = [_修掉粘上来的(标 == 号, 行) for 号, 行 in enumerate(框们, 1) if 12 <= 行[2] <= 60 and 13 <= 行[3] <= 80]
        return [
            (int(x + w // 2), int(y + 高 // 2), int(w), int(高)) for x, y, w, 高, 面 in 框们
            if 12 <= w <= 48 and 1.1 <= 高 / w <= 1.6 and 面 >= 0.42 * w * 高
            and 0.06 <= float(白[y:y + 高, x:x + w].mean()) <= 0.5
        ]

    红 = ((h <= 6) | (h >= 166)) & (s >= 110) & (v >= 75)
    红们 = 方块(红)
    绿们 = 方块((h >= 32) & (h <= 65) & (s >= 105) & (v >= 85))
    对 = [
        (红[:2], 绿[:2]) for 红 in 红们 for 绿 in 绿们
        if abs(红[2] - 绿[2]) <= max(3, 红[2] * 0.2) and abs(红[3] - 绿[3]) <= max(4, 红[3] * 0.2)
        and 1.4 <= (绿[0] - 红[0]) / max(红[2], 绿[2]) <= 1.95 and abs(绿[1] - 红[1]) <= max(3, 红[3] * 0.12)
    ]
    if not 对:
        对 = [(叉, 绿[:2]) for 绿 in 绿们 if (叉 := _绿勾左边的红叉(红, 白, 绿)) is not None]
    if not 对:
        绿 = (h >= 32) & (h <= 65) & (s >= 105) & (v >= 85)
        for 修边 in (False, True):
            对 = 对 or [(叉[:2], 勾) for 叉 in (方块(红, True) if 修边 else 红们) if (勾 := _红叉右边的绿勾(绿, 白, v, 叉)) is not None]
    return 对[0] if len(对) == 1 else None


def _修掉粘上来的(块, 框) -> tuple[int, int, int, int, int]:
    """后面的红屋顶、红旗跟红叉粘在一起，会多量出一截：两边只剩一小条的列、行去掉再量。

    12/24 22:37 新号摆第 4 段城墙，红叉右边粘着帐篷的红顶，13×19 量成 20×19，绿勾好好的也说没等到。
    """
    x, y, w, 高, _ = 框
    块 = 块[y:y + 高, x:x + w]
    列 = np.flatnonzero(块.sum(0) >= 0.5 * 块.sum(0).max())
    块 = 块[:, 列[0]:列[-1] + 1]
    行 = np.flatnonzero(块.sum(1) >= 0.35 * 块.sum(1).max())
    块 = 块[行[0]:行[-1] + 1]
    return int(x + 列[0]), int(y + 行[0]), 块.shape[1], 块.shape[0], int(块.sum())


def 找摆放红叉(图, 间距: int, 靠近=None, 多远: float = 90.0) -> tuple[int, int] | None:
    """放不下的时候绿勾变灰，``找摆放按钮`` 认不出那一对，红叉还在：返回红叉中心。

    只在刚看过那一对按钮以后用：``间距`` 是那时红叉到绿勾隔几格，大小和间隔都要对得上；
    ``靠近``：按钮应该在哪附近。凭红叉和灰勾单独去认，1,137 张旧图里错 22 张（屋顶、旗子、菜单）。
    """
    if not isinstance(图, np.ndarray) or 图.ndim != 3:
        return None
    图 = 图 if 图.shape[:2] == (600, 800) else cv2.resize(图, (800, 600))
    h, s, v = (cv2.cvtColor(图, cv2.COLOR_BGR2HSV)[:, :, 层] for 层 in range(3))
    红, 白 = (((h <= 6) | (h >= 166)) & (s >= 110) & (v >= 75)).astype(np.uint8), (s <= 85) & (v >= 135)
    灰, 绿 = (s <= 50) & (v >= 110), (h >= 32) & (h <= 65) & (s >= 105)
    _, _, 表, _ = cv2.connectedComponentsWithStats(红)
    中 = []
    for x, y, 宽, 高, 面 in 表[1:]:
        if not (100 <= x <= 690 and 80 <= y <= 520 and 12 <= 宽 <= 48 and 1.1 <= 高 / 宽 <= 1.6 and 面 >= 0.42 * 宽 * 高):
            continue
        if not 0.06 <= float(白[y:y + 高, x:x + 宽].mean()) <= 0.5:
            continue
        最好, 隔 = max((max(float(层[y + 2:y + 高 - 2, x + 差 + 2:x + 差 + 宽 - 2].mean()) for 层 in (灰, 绿)), 差)
                    for 差 in range(round(1.28 * 宽), round(1.8 * 宽) + 1))
        心 = (int(x + 宽 // 2), int(y + 高 // 2))
        if 最好 >= 0.6 and abs(隔 - 间距) <= 3 and (靠近 is None or math.dist(心, 靠近) <= 多远):
            中.append(心)
    return 中[0] if len(中) == 1 else None


def _绿勾左边的红叉(红, 白, 绿) -> tuple[int, int] | None:
    """红叉跟后面的红东西连成一片、量不出大小时，按绿勾的大小去左边那一格看是不是红底白叉。

    12/23 18:19 特斯拉电磁塔顶上自己有盏红灯，正好贴着红叉：连起来 29×28，两天摆了三次都说没绿勾。
    """
    x, y, w, 高 = 绿
    上, 半 = y - 高 // 2, max(2, w // 4)
    最好, 位 = 0.0, None
    for 心 in range(round(x - 1.95 * w), round(x - 1.4 * w) + 1):
        左 = 心 - w // 2
        if 左 - 半 < 0 or 上 < 0:
            continue
        满 = float(红[上:上 + 高, 左:左 + w].mean())
        if 满 > 最好:
            最好, 位 = 满, (左, 心)
    if 位 is None or 最好 < 0.55:
        return None
    左, 心 = 位
    # 左外侧、下外侧都不能还是红的：整片红墙、红横幅不算按钮
    外 = (红[上:上 + 高, 左 - 半:左 - 1], 红[上 + 高 + 1:上 + 高 + 1 + 半, 左:左 + w])
    if any(块.size and float(块.mean()) > 0.35 for 块 in 外):
        return None
    return (心, y) if 0.06 <= float(白[上:上 + 高, 左:左 + w].mean()) <= 0.5 else None


def _红叉右边的绿勾(绿, 白, 亮, 叉) -> tuple[int, int] | None:
    """主世界的草地跟绿勾一个颜色、连成一片，量不出大小：按红叉的大小去右边那一格看是不是绿底白勾、两边有黑框。

    12/24 17:20 新号摆箭塔、加农炮：绿勾好好的，两次都说没等到。
    """
    x, y, w, 高 = 叉
    上 = y - 高 // 2
    最好, 位 = 0.0, None
    for 心 in range(round(x + 1.28 * w), round(x + 1.95 * w) + 1):      # 红叉会量宽一两格，左边放宽点
        左 = 心 - w // 2
        右 = 左 + w - 1
        if 上 < 1 or 左 < 4 or 右 + 4 > 绿.shape[1] or 上 + 高 + 3 > 绿.shape[0]:
            continue
        if not (0.06 <= float(白[上:上 + 高, 左:右 + 1].mean()) <= 0.5 and float(绿[上:上 + 高, 左:右 + 1].mean()) >= 0.45):
            continue
        # 红叉、绿勾量出来会差一两格，框就在边上前后两格里找。黑框只有一格宽，落在两格中间就不够黑：一边要真的黑，另一边比按钮里面暗一截就行
        列亮 = [float(np.median(亮[上 + 2:上 + 高 - 2, 列])) for 列 in range(左 - 3, 右 + 4)]
        左框, 右框 = min(列亮[1:6]), min(列亮[-6:-1])
        里 = float(np.median(亮[上 + 2:上 + 高 - 2, 左 + 2:右 - 1]))
        差 = min(里 - 左框, 里 - 右框)
        # 最远的镜头里黑框不到一格宽，两边都不够黑（126、148），但两边都比里面暗一大截（12/24 22:37 城墙）
        if (min(左框, 右框) <= 110 and 差 >= 35 or 差 >= 60) and 差 > 最好:
            最好, 位 = 差, 心
    return (位, y) if 位 is not None else None


def 找商店卡(ocr结果, 图, 卡: dict) -> tuple[int, int] | None:
    """有的新卡点了先进商店「建筑和陷阱」页，要再点一次那张卡才开始摆。返回卡中间的点。

    这一页左边有真钱礼包、旁边有宝石价的博仔棚屋：名字、价格数字、价格图标三样都和菜单里的卡对上才点。
    """
    if not isinstance(图, np.ndarray) or 图.ndim != 3 or not ocr结果 or 卡.get("资源") not in ("金币", "圣水"):
        return None
    图 = 图 if 图.shape[:2] == (600, 800) else cv2.resize(图, (800, 600))
    项们 = []
    for 项 in ocr结果:
        try:
            xs = [float(p[0]) for p in 项[0]]
            项们.append((min(xs), max(xs), _中心(项)[1], str(项[1] or "").replace(" ", "")))
        except (TypeError, ValueError, IndexError, ZeroDivisionError):
            continue
    if not any(re.search(r"建[筑築]和陷[阱井]", 文) and 110 <= y <= 180 for _, _, y, 文 in 项们):
        return None
    中们 = []
    for 左, _右, y, 文 in 项们:
        if not (215 <= y <= 270 and 左 >= 215) or 标准名(文) != 卡["名称"]:
            continue
        列 = [项 for 项 in 项们 if 左 - 12 <= 项[0] and 项[1] <= 左 + 172 and 项[2] > y]
        价们 = [项 for 项 in 列 if 465 <= 项[2] <= 515 and re.sub(r"\D", "", 项[3]) == str(卡["价"])]
        if len(价们) != 1 or re.search(r"[A-Za-z$¥￥]", 价们[0][3]):
            continue
        # 图标可能被文字框圈进去一点，从文字右端往左右各看一段。
        右 = int(价们[0][1])
        块 = 图[int(价们[0][2]) - 12:int(价们[0][2]) + 13, max(0, 右 - 22):min(800, 右 + 28)]
        hsv = cv2.cvtColor(np.ascontiguousarray(块), cv2.COLOR_BGR2HSV)
        低, 高, _门 = _图标[卡["资源"]]
        if _占比(hsv, 低, 高) >= 0.12 and _占比(hsv, 40, 80) < 0.05:
            中们.append((int(左) + 77, 365))
    return 中们[0] if len(中们) == 1 else None


def _等按钮(任务, 秒: float):
    到 = time.monotonic() + 秒
    while True:
        图 = 任务._公共_取最新画面兼容(任务.上下文)
        对 = 找摆放按钮(图)
        if 对 is not None or time.monotonic() >= 到:
            return 对
        任务.上下文.脚本延时(250)


def _等稳(任务, 秒: float):
    """镜头还在飘的时候绿勾跟着动，等两次看到在同一处再点。

    兵走过按钮后面时会有一两张认不出来（12/24 20:34、20:40 城墙），没看到就再看，不当成没有。
    最后给出去的一定是**现在**看得到的：中间摆放可能已经结束、弹了窗，拿旧位置去点会点到别的东西。
    """
    见 = _等按钮(任务, 秒)
    for _ in range(8 if 见 is not None else 0):
        任务.上下文.脚本延时(300)
        新 = 找摆放按钮(任务._公共_取最新画面兼容(任务.上下文))
        if 新 is None:
            continue
        if abs(新[1][0] - 见[1][0]) <= 4 and abs(新[1][1] - 见[1][1]) <= 4:
            return 新
        见 = 新
    return _等按钮(任务, 1.0) if 见 is not None else None


def _弹了窗(任务) -> bool:
    """点完绿勾却弹窗（「所有建筑工人都很忙！8 宝石」、资源不足）：没摆成。读不出来也当没摆成。"""
    try:
        文 = "".join(str(项[1]) for 项 in 任务.执行OCR识别((160, 120, 620, 470)) or [])
    except Exception:
        记录当前异常()
        return True
    return bool(re.search(r"很忙|完成他|开始新的|不足|缺少|[宝寶]石|商店|购买", 文))


def _留图(上下文, 名: str):
    """没等到绿勾时把当时的画面存在本机（数据集/摆放现场）。

    12/23 特斯拉电磁塔 15:29、16:18 两次都这样，日志里看不出是绿勾变灰、按钮没认出来还是进了别的页。
    「待命现场」那个目录已经 100 张存满，不再收新图，所以另开一个。
    """
    try:
        from 任务流程.夜世界.夜世界打鱼.现场截图 import 保存夜世界现场截图

        return 保存夜世界现场截图(
            上下文, f"摆不出_{名}", 截图目录=解析数据子路径("数据集", "摆放现场"), 最大留图数=20)
    except Exception:
        记录当前异常()
        return None


def 摆出来(任务, 卡: dict, 挪=None) -> tuple[bool, str]:
    """菜单里已经看到这张新卡：点卡 → 等绿勾 → 点绿勾。城墙一次接着摆完。

    ``挪(绿勾那一对)``：点勾以前先换个地方，返回新的一对；返回 None 当没绿勾。
    """
    上下文 = 任务.上下文
    名 = 卡["名称"]
    if not 任务._公共_点击建造菜单安全点(上下文, *卡["坐标"], 延时=900):
        return False, f"{名} 点新卡被拒"
    成, 存图 = 0, None
    那一对, 收好 = None, False
    try:
        def 看店():
            return 找商店卡(任务.执行OCR识别((0, 0, 800, 600)), 任务._公共_取最新画面兼容(上下文), 卡)

        进店 = 看店()
        if 进店 is not None:
            # 这一页也有真钱礼包：电脑慢时照旧画面点，页面可能已经滑走（12/26 在特惠页点错过）。再看一次，没动才点
            又看 = 看店()
            if 又看 is None or max(abs(又看[0] - 进店[0]), abs(又看[1] - 进店[1])) > 6:
                return False, f"{名} 商店页还在动，这次不点"
            上下文.置脚本状态(f"夜世界发育：进了商店页，点【{名}】卡片开始摆")
            if 上下文.点击已确认安全按钮(*进店, 延时=900) is False:
                return False, f"{名} 商店里点卡被拒"
        for _ in range(max(1, min(50, 卡["数量"]))):
            对 = _等稳(任务, 3.0 if not 成 else 1.5)
            if 对 is not None:
                那一对, 收好 = 对, False
            if 对 is not None and 挪 is not None:
                对 = 挪(对)
            if 对 is None:
                存图 = None if 成 else _留图(上下文, 名)
                break
            if 上下文.点击已确认安全按钮(*对[1], 延时=700) is False:
                break
            后图 = 任务._公共_取最新画面兼容(上下文)
            后 = 找摆放按钮(后图)
            收好 = 后 is None and 找摆放红叉(后图, 对[1][0] - 对[0][0], 对[0]) is None      # 绿勾变灰的不算收好
            if 后 is None and _弹了窗(任务):
                return False, f"{名} 点了绿勾却弹窗（大师都在忙或钱不够），没摆成"
            if 后 is not None and 卡["数量"] == 1:
                break  # 只有一个却还在摆放状态：没摆成
            成 += 1
            if 后 is None and 卡["数量"] == 1:
                break
    finally:
        图 = 任务._公共_取最新画面兼容(上下文)
        剩 = 找摆放按钮(图)
        # 绿勾灰着退不出来时按红叉退；已经摆成、按钮收起来的就别再找，免得点到别的红东西
        叉 = 剩[0] if 剩 is not None else None if 收好 or 那一对 is None else 找摆放红叉(
            图, 那一对[1][0] - 那一对[0][0], None if 挪 is not None else 那一对[0])      # 没拖过的，按钮就在刚才那附近
        if 叉 is not None:
            上下文.点击已确认安全按钮(*叉, 延时=600)  # 红叉：退出摆放，不花钱
    if not 成:
        return False, f"{名} 没等到能摆的绿勾" + ("，画面已存下来" if 存图 else "")
    return True, f"已摆出新建筑【{名}】" + (f"×{成}" if 卡["数量"] > 1 else "") + (
        f"（{卡['资源']} {卡['价']:,}）" if 卡["价"] else "（免费）")


def 读锁本(数据库) -> dict:
    """大本营「尚未解锁」的记录：{时间, 缺: {名称: [资源, 价]}}；过了 12 小时重新看。"""
    记录 = 日常公共.读取任务记录(数据库, 锁本任务键)
    try:
        return 记录 if 0 <= time.time() - float(记录.get("时间") or 0) < 锁本重看秒 else {}
    except (TypeError, ValueError):
        return {}


def 记锁本(数据库, 新卡: dict[str, dict] | None) -> None:
    """新卡=None 表示有变化（摆出了一个），下次重新翻到底看。"""
    日常公共.写入任务记录(数据库, 锁本任务键, {} if 新卡 is None else {
        "时间": time.time(), "缺": {名: [卡["资源"], int(卡["价"])] for 名, 卡 in 新卡.items()},
    })


def 摆掉一个(数据库, 名: str) -> dict:
    """刚摆出一个：只把它从「还缺」里划掉，别的照记。返回还剩的记录，一个不剩就是空（下次重新翻到底看）。

    以前摆成一个就整张清空，兵营还缺、圣水瓶要先升这两件事也一起忘了。
    """
    锁本 = 读锁本(数据库)
    剩 = {别的: 项 for 别的, 项 in (锁本.get("缺") or {}).items() if 别的 != 名}
    日常公共.写入任务记录(数据库, 锁本任务键, {"时间": 锁本["时间"], "缺": 剩} if 剩 else {})
    return 读锁本(数据库)


def 要留圣水(数据库, 圣水上限: int) -> str:
    """大本营等着的新建筑要圣水、仓库也装得下：圣水先留给它。返回建筑名，不用留返回空。"""
    等 = [(价, 名) for 名, (资源, 价) in (读锁本(数据库).get("缺") or {}).items() if 资源 == "圣水" and 0 < 价 <= 圣水上限]
    return min(等)[1] if 等 else ""


def 要扩圣水瓶(数据库, 圣水上限: int) -> bool:
    """等着的新建筑贵过圣水仓库：先升圣水瓶（花金币）。"""
    return any(资源 == "圣水" and 价 > 圣水上限 > 0 for 资源, 价 in (读锁本(数据库).get("缺") or {}).values())


def 要扩储金罐(数据库, 金币上限: int) -> bool:
    """等着的新建筑贵过金币仓库：先升储金罐（花圣水）。"""
    return any(资源 == "金币" and 价 > 金币上限 > 0 for 资源, 价 in (读锁本(数据库).get("缺") or {}).values())


def 还要攒圣水(数据库, 夜资: dict | None) -> str:
    """大本营等着的新建筑还差圣水、圣水仓库又没满：金币满了、大师全忙也要接着打。返回建筑名。

    12/23：金币 185 万一直满着，程序当成「满仓，去了白打」；圣水停在 29 万，兵营要 200 万，一直攒不到。
    """
    try:
        有 = int((夜资 or {}).get("圣水") or 0)
        上限 = int(((夜资 or {}).get("储罐参考上限") or {}).get("圣水") or 0)
        if 上限 <= 0 or 有 >= 上限 * 0.95:
            return ""
        等 = [(价, 名) for 名, (资源, 价) in (读锁本(数据库).get("缺") or {}).items() if 资源 == "圣水" and 价 > 有]
    except (AttributeError, TypeError, ValueError):
        return ""
    return min(等)[1] if 等 else ""
