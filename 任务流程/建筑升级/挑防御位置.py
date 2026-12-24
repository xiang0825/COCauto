"""摆新防御时不照游戏给的位置放：拖到大本营旁边，同一种防御隔开（用户 12/24：「去试看 怎么摆防御」）。

凭什么放大本营旁边：自己打过的 922 场里，大本营在正中间、防空又围得近的最难打（0.95 星，34% 的场次一星都没拿到），
大本营偏、防空离得远的最好打。只在小村子（6 本以下）做；大号的布局不动。

拖不过去、那里放不下，就试下一个位置；都不行就拖回原来游戏给的位置，照样摆得成。
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from 任务流程.夜世界 import 摆放新建筑
from 模块.公共 import 日常公共
from 工具包.异常记录 import 记录当前异常

防御们 = ("加农炮", "箭塔", "迫击炮", "防空火箭", "法师塔", "特斯拉电磁塔")
半格宽, 半格高 = 6.0, 6.2                     # 拉到最远时一格的菱形，800×600
村庄菱形 = ((400, 90), (660, 290), (400, 490), (140, 290))
底座在按钮下面 = 1.6                          # 建筑底座中心在两个按钮中点下面这么多倍的按钮间距
挪到就算 = 7                                  # 离目标几像素以内算到了（一格约 9 像素）
最多试几处 = 4
最近, 最远 = 4, 9                            # 离大本营中心几格（菱形两个方向里大的那个）
空着多少才算 = 0.85                           # 12/24 20:33 真机：放不下的 6 处空草地只占 0.1～0.5
同种隔开, 别的隔开 = 9.0, 5.0


def 大本营底座(图) -> tuple[int, int] | None:
    """低本大本营那块橙色屋顶；只看村庄里面（岸边的石头、树干也有橙色边）。"""
    try:
        色 = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
        橙 = ((色[..., 0] >= 9) & (色[..., 0] <= 19) & (色[..., 1] >= 150) & (色[..., 2] >= 175)).astype(np.uint8)
        罩 = np.zeros(橙.shape, np.uint8)
        cv2.fillPoly(罩, [np.array(村庄菱形)], 1)
        块数, _, 表, 心 = cv2.connectedComponentsWithStats(cv2.morphologyEx(橙 & 罩, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)))
    except (cv2.error, TypeError, AttributeError, IndexError):
        return None
    像 = [序 for 序 in range(1, 块数) if 20 <= 表[序, 2] <= 60 and 20 <= 表[序, 3] <= 60 and 表[序, 4] >= 300]
    if not 像:
        return None
    最 = max(像, key=lambda 序: 表[序, 4])
    return int(round(心[最][0])), int(round(心[最][1])) + 10


def 底座在哪(对) -> tuple[int, int]:
    (红x, 红y), (绿x, 绿y) = 对
    return (红x + 绿x) // 2, int(round((红y + 绿y) / 2 + 底座在按钮下面 * abs(绿x - 红x)))


def 到屏幕(大本营, 格) -> tuple[int, int]:
    a, b = 格
    return int(round(大本营[0] + (a - b) * 半格宽)), int(round(大本营[1] + (a + b) * 半格高))


def 空草地(图) -> np.ndarray:
    """没有东西的草地。建筑底下那块修剪过的草要深一截，也不算空。"""
    色 = cv2.cvtColor(cv2.GaussianBlur(图, (3, 3), 0), cv2.COLOR_BGR2HSV)
    return (色[..., 0] >= 30) & (色[..., 0] <= 44) & (色[..., 1] >= 100) & (色[..., 2] >= 170)


def 空着几成(空, 点, 几格: float = 3.0) -> float:
    """以这一点为中心、三格见方的菱形里有多少是空草地。"""
    x, y = 点
    宽, 高 = int(几格 * 半格宽), int(几格 * 半格高)
    罩 = np.zeros(空.shape, np.uint8)
    cv2.fillPoly(罩, [np.array([(x, y - 高), (x + 宽, y), (x, y + 高), (x - 宽, y)])], 1)
    return float(空[罩 > 0].mean()) if 罩.any() else 0.0


def 排位置(名: str, 摆过: list[dict], 大本营, 空) -> list[tuple[int, int]]:
    """空着的地方里挑：离大本营近，又跟同一种防御隔得开（隔不开的扣分）。"""
    def 分(格):
        差 = lambda 们, 要: max((要 - math.dist(格, 项["格"]) for 项 in 们), default=0.0)
        同, 别 = [项 for 项 in 摆过 if 项["名"] == 名], [项 for 项 in 摆过 if 项["名"] != 名]
        return max(map(abs, 格)) + max(0.0, 差(同, 同种隔开)) + 0.8 * max(0.0, 差(别, 别的隔开)) + 0.01 * math.hypot(*格)
    边 = range(-最远, 最远 + 1)
    空的 = [(a, b) for a in 边 for b in 边 if max(abs(a), abs(b)) >= 最近 and 空着几成(空, 到屏幕(大本营, (a, b))) >= 空着多少才算]
    选: list[tuple[int, int]] = []
    for 格 in sorted(空的, key=分):                      # 挨着的几格多半一起行、一起不行，隔开两格再试下一处
        if all(math.dist(格, 前) >= 2.5 for 前 in 选):
            选.append(格)
        if len(选) >= 最多试几处:
            break
    return 选


def 建筑在哪(图, 间距: int, 该在=None) -> tuple[int, int] | None:
    """放不下的时候绿勾变灰，按红叉找建筑底座。``该在``：拖去的地方，离得太远的不是它。"""
    按钮该在 = None if 该在 is None else (该在[0] - 间距 // 2, 该在[1] - 底座在按钮下面 * 间距)
    叉 = 摆放新建筑.找摆放红叉(图, 间距, 按钮该在, 60.0)
    return None if 叉 is None else 底座在哪((叉, (叉[0] + 间距, 叉[1])))


def 挪(任务, 名: str, 对):
    """拖到大本营旁边的空地；返回（绿勾那一对，摆在第几格）。挪不了就拖回原处摆，格是 None。"""
    上下文 = 任务.上下文
    滑动 = getattr(getattr(上下文.鼠标, "_设备", None), "滑动", None)
    看 = lambda: 任务._公共_取最新画面兼容(上下文)
    图, 原处, 间距 = 看(), 底座在哪(对), abs(对[1][0] - 对[0][0])
    大本营 = 大本营底座(图) if 名 in 防御们 and callable(滑动) else None
    if 大本营 is None:
        return 对, None

    def 拖到(现在, 目标):
        """返回（绿勾那一对或 None，现在在哪）。拖一次常差一格，再补一下。

        红叉绿勾都看不到就不知道建筑在哪，返回 (None, None)：再拖会拖走整张地图，或者拖动别的建筑。
        """
        新 = None
        for _ in range(3):
            滑动(现在, 目标, 600)
            for _ in range(3):
                上下文.脚本延时(500)
                新图 = 看()
                新 = 摆放新建筑.找摆放按钮(新图)
                在 = 底座在哪(新) if 新 is not None else 建筑在哪(新图, 间距, 目标)
                if 在 is not None or 上下文.停止事件.is_set():
                    break
            if 在 is None:
                return None, None
            现在 = 在
            if math.dist(现在, 目标) <= 挪到就算 or 上下文.停止事件.is_set():
                break
        return 新, 现在

    现在 = 原处
    选 = 排位置(名, 读摆过(上下文.数据库), 大本营, 空草地(图))
    if not 选:
        return 对, None
    for 格 in 选:
        新, 现在 = 拖到(现在, 到屏幕(大本营, 格))
        if 现在 is None or 上下文.停止事件.is_set():
            上下文.置脚本状态(f"摆防御：【{名}】拖到一半看不清在哪，先收起来，下次再摆")
            return None, None
        if 新 is not None:
            上下文.置脚本状态(f"摆防御：【{名}】拖到大本营旁边（往外 {格[0]},{格[1]} 格）")
            return 摆放新建筑._等稳(任务, 1.5), 格
    新, 现在 = 拖到(现在, 原处)
    上下文.置脚本状态(f"摆防御：【{名}】大本营旁边都放不下，照游戏给的位置放")
    return 新 and 摆放新建筑._等稳(任务, 1.5), None


记录键 = "home_defense_spots"


def 读摆过(数据库) -> list[dict]:
    项们 = 日常公共.读取任务记录(数据库, 记录键).get("摆过")
    return [{"名": str(项["名"]), "格": tuple(项["格"])} for 项 in 项们 or []
            if isinstance(项, dict) and 项.get("名") and isinstance(项.get("格"), (list, tuple)) and len(项["格"]) == 2]


def 记摆过(数据库, 名: str, 格) -> None:
    """以后比哪种摆法难打要用；也让下一座同样的防御躲开它。"""
    try:
        日常公共.写入任务记录(数据库, 记录键, {
            "摆过": [{"名": 项["名"], "格": list(项["格"])} for 项 in 读摆过(数据库)] + [{"名": 名, "格": list(格)}]})
    except Exception:
        记录当前异常()


__all__ = ["挪", "记摆过", "读摆过", "大本营底座", "排位置", "到屏幕", "底座在哪", "防御们"]
