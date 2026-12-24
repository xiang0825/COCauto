"""战斗兵栏里的攻城机器是哪一种（只看一格，56×101）。

12/21～12/23 两天 330 场，每场都写「未匹配攻城器械模板」：带了攻城机器的卡中间一直盖着一个会变大变小的「!」，
右下角有时还多一个换机器的绿按钮，旧模板连它们一起比，永远对不上。这里的模板（img/兵栏攻城）把这几块抠掉，
只比露出来的机身。用 12/22～12/23 的实战截图做。滚木车、烈焰车、钻机还没在实战里见过，是 12/25 拿 clash-of-clans-data（MIT）
的图标缩成一样大、贴上卡片底色做的：同样做法的战车、飞艇、气球跟实战卡对得上 0.96～0.99；发射器、空中战车的卡跟图标画得
不一样，所以钻机也可能对不上，对不上就照旧当「攻城器械」下。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

目录 = Path(__file__).resolve().parents[2] / "img" / "兵栏攻城"
# 54 场实战：开打前的卡都在 0.96 以上；攻城机器之间互相最像的是气球和训练营（0.78），别的兵、英雄、法术最高 0.54。
# 门槛要高过 0.78，不然还没有模板的机器会被叫成训练营。
最低分 = 0.86
最小差距 = 0.08
选中放大 = 1.09            # 点中后整张卡放大约 9%，直接比只有 0.79～0.89，缩回去再比有 0.90 以上
值得缩回再比 = 0.70
只看上面 = 74             # 下面是等级、换机器按钮，不用搜；少搜一截快一倍


@lru_cache(maxsize=2)
def _模板们(目录文: str) -> tuple:
    果 = []
    for 文件 in sorted(Path(目录文).glob("*.png")):
        图 = cv2.imdecode(np.fromfile(str(文件), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if 图 is None or 图.ndim != 3 or 图.shape[2] != 4:
            continue
        果.append((文件.stem, 图[:, :, :3].astype(np.float32), cv2.merge([(图[:, :, 3] > 127).astype(np.float32)] * 3)))
    return tuple(果)


def _打分(图: np.ndarray) -> list[tuple[float, str]]:
    图 = 图[:只看上面].astype(np.float32)
    分们 = []
    for 名, 模板, 掩码 in _模板们(str(目录)):
        if 模板.shape[0] > 图.shape[0] or 模板.shape[1] > 图.shape[1]:
            continue
        得 = cv2.matchTemplate(图, 模板, cv2.TM_CCOEFF_NORMED, mask=掩码)
        得 = 得[np.isfinite(得)]
        if 得.size:
            分们.append((min(1.0, float(得.max())), 名))
    return sorted(分们, reverse=True)


def 认(格子图像) -> tuple[str, float]:
    """返回 (名称, 分数)；不像任何一种、或两种太接近时名称是空的。"""
    if not isinstance(格子图像, np.ndarray) or 格子图像.ndim != 3 or 格子图像.shape[2] != 3 or 格子图像.size == 0:
        return "", 0.0
    if float(格子图像[:只看上面].std()) < 12:
        return "", 0.0
    分们 = _打分(格子图像)
    if 分们 and 值得缩回再比 <= 分们[0][0] < 最低分:
        缩 = _打分(cv2.resize(格子图像, None, fx=1 / 选中放大, fy=1 / 选中放大, interpolation=cv2.INTER_AREA))
        分们 = max(分们, 缩, key=lambda 项: 项[0][0] if 项 else 0.0)
    if not 分们 or 分们[0][0] < 最低分 or (len(分们) > 1 and 分们[0][0] - 分们[1][0] < 最小差距):
        return "", 分们[0][0] if 分们 else 0.0
    return 分们[0][1], 分们[0][0]
