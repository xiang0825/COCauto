"""地图镜头：量出两帧之间地图挪了多少，挪偏了照着量到的距离拖回去。

rc361（12/23 07:01 副号实机）：镜头早就在最远，双指捏合变成了平移，整张地图被推到右下；程序只当「没生效」
再捏一次，接着记成「已在最远」。后面铸币坊的小岛、都城飞艇都在画面外，固定拖法够不着，要等下次重开才好。
"""

from __future__ import annotations

import cv2
import numpy as np

地图区 = (130, 90, 690, 470)       # 800×600 里两侧按钮、资源栏、底栏以外的地图
最少内点 = 20
缩放差不多 = 0.12                   # 实机最远视距自己就有 7% 左右的出入，照样量得准
算挪动 = 30.0                      # 比这小的不管：量的误差加上建筑、云的动画
每把最多 = (260, 180)
安全区 = (200, 190, 640, 440)      # 起手和松手都落在地图上，不碰两侧和底部按钮


def 量平移(前, 后) -> tuple[float, float] | None:
    """地图从 ``前`` 到 ``后`` 挪了 (右, 下) 多少像素；缩放变了、看不出是同一片地方都返回 None。"""
    try:
        左, 上, 右, 下 = 地图区
        灰 = []
        for 图 in (前, 后):
            if 图.shape[:2] != (600, 800):
                图 = cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)
            块 = 图[上:下, 左:右]
            灰.append(cv2.cvtColor(块, cv2.COLOR_BGR2GRAY) if 块.ndim == 3 else 块)
        认 = cv2.ORB_create(1500)
        (点一, 述一), (点二, 述二) = (认.detectAndCompute(张, None) for 张 in 灰)
        if 述一 is None or 述二 is None:
            return None
        对 = sorted(cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(述一, 述二), key=lambda 个: 个.distance)[:300]
        if len(对) < 最少内点:
            return None
        起 = np.float32([点一[个.queryIdx].pt for 个 in 对])
        止 = np.float32([点二[个.trainIdx].pt for 个 in 对])
        阵, 内 = cv2.estimateAffinePartial2D(起, 止, method=cv2.RANSAC, ransacReprojThreshold=4.0)
        if 阵 is None or int(内.sum()) < 最少内点:
            return None
        if abs(float(np.hypot(阵[0, 0], 阵[0, 1])) - 1.0) > 缩放差不多 or abs(float(阵[0, 1])) > 0.04:
            return None
        中 = np.array([(右 - 左) / 2, (下 - 上) / 2, 1.0])
        挪 = 阵 @ 中 - 中[:2]                 # 画面正中那一点挪了多少
        return float(挪[0]), float(挪[1])
    except (cv2.error, AttributeError, ValueError, TypeError):
        return None


def 挪了多远(平移) -> float:
    return max(abs(平移[0]), abs(平移[1])) if 平移 else 0.0


def 反向一把(平移) -> tuple[tuple[int, int], tuple[int, int]]:
    """把 ``平移`` 抵消掉的一次拖动 (起点, 终点)，两头都落在安全区里。"""
    左, 上, 右, 下 = 安全区
    点 = []
    for 挪, 最多, 低, 高 in ((平移[0], 每把最多[0], 左, 右), (平移[1], 每把最多[1], 上, 下)):
        走 = -max(-最多, min(最多, float(挪)))
        中 = (低 + 高) / 2
        点.append((round(中 - 走 / 2), round(中 + 走 / 2)))
    return (点[0][0], 点[1][0]), (点[0][1], 点[1][1])


def 推回(原图, 截图, 拖, 最多几把: int = 3) -> bool | None:
    """照量到的距离把地图拖回 ``原图`` 的位置。回到原处 True；拖不动（到地图边）False；一开始就量不出来 None。"""
    上次 = None
    for 第几把 in range(最多几把 + 1):
        平移 = 量平移(原图, 截图())
        if 平移 is None:
            return None if 上次 is None else False
        远 = 挪了多远(平移)
        if 远 < 算挪动:
            return True
        if 第几把 == 最多几把 or (上次 is not None and 远 > 上次 * 0.8):
            return False
        上次 = 远
        拖(*反向一把(平移))
    return False


def 拖回(原图, 拖过, 截图, 拖) -> None:
    """``拖过`` 的都拖回去。拖得太远、跟原图对不上时先照原样反着拖，回到附近再按量到的补。"""
    if 推回(原图, 截图, 拖) is None:
        for 起点, 终点 in reversed(拖过):
            拖(终点, 起点)
        推回(原图, 截图, 拖)
