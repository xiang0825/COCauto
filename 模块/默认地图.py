"""默认草地地图（没换过场景的村庄，低本号和多数对手都是）：看外围的树林、海岸、瀑布对不对得上，判断是不是最远视距。

rc385（12/24 新号实机）：这张地图的树林颜色跟草地几乎一样，海也比设定的暗，按颜色找外围地形一处都找不到，
每件例行事开头都白捏三次、二十多秒。改成特征点比对：拉到最远时 250～730 个点对得上、缩放比 1.00～1.05；
近景、别的场景、窗口盖着时最多 7 个。
"""
from __future__ import annotations

import functools
from pathlib import Path

import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常
from 工具包.识别参数 import 资源候选目录

最少对上 = 40
缩放误差 = 0.12                    # 最远视距自己就有出入：同一个号两次进来量到 1.00 和 1.05
按钮区 = ((0, 0, 250, 130), (0, 130, 90, 420), (0, 440, 560, 600), (560, 0, 800, 170), (690, 230, 800, 360), (680, 420, 800, 600))
村庄菱形 = ((395, 40), (660, 290), (395, 540), (130, 290))


def _罩(去村庄: bool) -> np.ndarray:
    罩 = np.full((600, 800), 255, np.uint8)
    for 左, 上, 右, 下 in 按钮区:
        罩[上:下, 左:右] = 0
    if 去村庄:
        cv2.fillPoly(罩, [np.array(村庄菱形)], 0)
    return 罩


def _认点():
    return cv2.ORB_create(2500, fastThreshold=10)


@functools.lru_cache(maxsize=1)
def _参照():
    文件 = next(路 for 目录 in 资源候选目录() if (路 := Path(目录) / "资源" / "识别" / "默认地图外围.jpg").is_file())
    图 = cv2.imdecode(np.fromfile(str(文件), np.uint8), cv2.IMREAD_GRAYSCALE)
    点, 述 = _认点().detectAndCompute(图, cv2.erode(_罩(True), np.ones((9, 9), np.uint8)))
    return np.float32([个.pt for 个 in 点]), 述


def 对得上(图像) -> tuple[float, int]:
    """返回 (缩放比, 对上几个点)；不是默认地图、镜头太近、有窗口盖着时点数很少。"""
    try:
        图 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA) if 图像.shape[:2] != (600, 800) else 图像
        灰 = cv2.cvtColor(图, cv2.COLOR_BGR2GRAY) if 图.ndim == 3 else 图
        参点, 参述 = _参照()
        点, 述 = _认点().detectAndCompute(灰, _罩(False))
        if 述 is None:
            return 0.0, 0
        对 = [组[0] for 组 in cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(参述, 述, k=2)
             if len(组) == 2 and 组[0].distance < 0.8 * 组[1].distance]
        if len(对) < 最少对上:
            return 0.0, 0
        阵, 内 = cv2.estimateAffinePartial2D(
            参点[[个.queryIdx for 个 in 对]], np.float32([点[个.trainIdx].pt for 个 in 对]),
            method=cv2.RANSAC, ransacReprojThreshold=3.0)
        return (0.0, 0) if 阵 is None else (float(np.hypot(阵[0, 0], 阵[0, 1])), int(内.sum()))
    except Exception:
        记录当前异常()
        return 0.0, 0


def 已经最远(图像) -> str:
    """是默认地图而且已经拉到最远：返回说明；不是返回空。"""
    比, 数 = 对得上(图像)
    return f"默认草地地图对得上 {数} 处，缩放 {比:.2f}" if 数 >= 最少对上 and abs(比 - 1.0) <= 缩放误差 else ""
