"""在主世界对手基地里找防空火箭（800×600、已拉到最远视距）。

2026-12-12 用 67 个实战对手基地做的模板：同等级多张取中值，只保留火箭本体
轮廓。回放结果：≥0.62 全是真防空，误报最高 0.61 且都在基地外。

12/23（rc365）又补了 4 种低本外观：548 场带闪电的里 132 场一座都没认出来，闪电只能照老办法撒内圈。
300 张对手基地图核对：完全认不出的从 68 张降到 25 张，四座全认出的从 149 张升到 203 张，没有误认。
现在 11 种外观覆盖 9 本到 19 本；认不出的返回空列表，由调用方用原来的落点。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

识别阈值 = 0.62
仍存在阈值 = 0.60      # 实机 5 场：完好 ≥0.64，废墟 ≤0.42，爆炸烟雾最高 0.57
模板宽, 模板高 = 34, 42
最多数量 = 4
# 每种外观（img/防空火箭 的文件名）是几本才有的防空：游戏数据里 5 本起正好一本一级，300 张对手图里同场出现的外观
# 也排成一条链。12/23 用 19 本号自己家核对：3 座 17 本防空是 green、1 座 18 本防空是 blue；
# 16 本号打它们的平均星：14 本 1.5、15 本 0.75、16 本 0.6、17 本 0.1。
外观本 = {
    "slim": 9, "gold_brown": 10, "gold_red": 11, "ball": 12, "teal": 13, "gold_purple": 14,
    "red_purple": 15, "red": 16, "green": 17, "blue": 18, "crystal": 19,
}
默认几本 = 16
# 19 本的水晶防空颜色浅，「强化军队」按钮的边也能有 0.63；真的都在 0.90 以上，打个折就不会认错。
# 藏青底金球那种和改装过的三管迫击炮很像：迫击炮最高 0.66（16 处），真的没被挡住时都在 0.73 以上；青底的留一点余量。
打折 = {"crystal": 0.9, "ball": 0.88, "teal": 0.95}


def 高级外观(几本: int | None = None) -> frozenset[str]:
    """对这个号来说算「高级」的防空：比自己低一本以内的和更高的。

    12/18 用 16 本号 125 场核对：对手有 15 本以上的防空时，102 场只有 12 场过半；没有时 23 场过半 15 场。
    rc355 以前不管几本都按 16 本算，19 本号会躲开好打的 16 本，却把 18 本防空当成普通的。
    """
    return frozenset(名 for 名, 本 in 外观本.items() if 本 >= min(int(几本 or 默认几本), 19) - 1)


@lru_cache(maxsize=24)
def _加载模板(目录: str, 高: int = 模板高, 宽: int = 模板宽, 只要: frozenset | None = None) -> tuple:
    """返回 ((轮廓权重, [去均值模板, 模板能量]…)…)；相同轮廓的放一组，少算几次。

    ``只要``：只加载这几个文件名的，None 全部。
    """
    组: dict[bytes, tuple] = {}
    for 文件 in sorted(Path(目录).glob("*.png")):
        if 只要 is not None and 文件.stem not in 只要:
            continue
        图 = cv2.imdecode(np.fromfile(str(文件), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if 图 is None or 图.shape != (高, 宽, 4):
            continue
        权重 = (图[:, :, 3] > 127).astype(np.float32)
        彩色 = 图[:, :, :3].astype(np.float32)
        均值 = (彩色 * 权重[:, :, None]).sum(axis=(0, 1)) / 权重.sum()
        去均值 = (彩色 - 均值) * 权重[:, :, None]
        能量 = float((去均值 ** 2).sum()) / 打折.get(文件.stem, 1.0) ** 2
        组.setdefault(权重.tobytes(), (权重, []))[1].append((去均值, 能量))
    return tuple(组.values())


def _得分图(图像: np.ndarray, 模板组: tuple) -> np.ndarray:
    """带轮廓的归一化互相关（等价于 OpenCV 的掩码 CCOEFF_NORMED，快约一倍）。"""
    通道 = [图像[:, :, c].astype(np.float32) for c in range(3)]
    最佳 = None
    for 权重, 模板们 in 模板组:
        数量 = float(权重.sum())
        方差 = 0.0
        for 层 in 通道:
            和 = cv2.matchTemplate(层, 权重, cv2.TM_CCORR)
            方差 = 方差 + cv2.matchTemplate(层 * 层, 权重, cv2.TM_CCORR) - 和 * 和 / 数量
        方差 = np.maximum(方差, 1.0)
        for 去均值, 能量 in 模板们:
            分子 = sum(
                cv2.matchTemplate(通道[c], 去均值[:, :, c], cv2.TM_CCORR) for c in range(3)
            )
            分 = 分子 / np.sqrt(方差 * 能量)
            最佳 = 分 if 最佳 is None else np.maximum(最佳, 分)
    return 最佳


def 查找防空火箭(图像: np.ndarray, 模板目录, 基地顶点=None) -> list[tuple[int, int, float]]:
    """返回 [(底座中心x, 底座中心y, 分数)]，按分数从高到低，最多 4 座。"""
    if not isinstance(图像, np.ndarray) or 图像.shape != (600, 800, 3):
        return []
    模板组 = _加载模板(str(模板目录))
    if not 模板组:
        return []
    return _取峰(_得分图(图像[:500], 模板组).copy(), 基地顶点)


def 高级防空数(图像: np.ndarray, 模板目录, 基地顶点=None, 几本: int | None = None) -> int:
    """对手有几座对自己来说高级的防空（0~4）；``几本`` 是自己的大本营，认不出来的等级不算。"""
    if not isinstance(图像, np.ndarray) or 图像.shape != (600, 800, 3):
        return 0
    高们 = 高级外观(几本)
    高, 低 = (_加载模板(str(模板目录), 只要=只要) for 只要 in (高们, frozenset(外观本) - 高们))
    if not 高:
        return 0
    高分 = _得分图(图像[:500], 高)
    低分 = _得分图(图像[:500], 低) if 低 else np.full_like(高分, -1)
    return sum(
        bool(高分[y - 30, x - 模板宽 // 2] >= 低分[y - 30, x - 模板宽 // 2])
        for x, y, _ in _取峰(np.maximum(高分, 低分), 基地顶点)
    )


def 防空几本(图像: np.ndarray, 模板目录, 基地顶点=None) -> list[int]:
    """每座认出来的防空像几本的（见 ``外观本``）。"""
    果 = []
    for x, y, _ in 查找防空火箭(图像, 模板目录, 基地顶点):
        左, 上 = max(0, x - 模板宽 // 2 - 3), max(0, y - 30 - 3)
        块 = 图像[上:上 + 模板高 + 6, 左:左 + 模板宽 + 6]
        分们 = {
            本: float(_得分图(块, 组).max()) for 名, 本 in 外观本.items()
            if (组 := _加载模板(str(模板目录), 只要=frozenset((名,)))) and 块.shape[0] >= 模板高 and 块.shape[1] >= 模板宽
        }
        if 分们:
            果.append(max(分们, key=分们.get))
    return 果


def _取峰(得分: np.ndarray, 基地顶点) -> list[tuple[int, int, float]]:
    """从得分图里逐个取最高点（会改写 ``得分``）。"""
    多边形 = np.array(基地顶点, dtype=np.int32) if 基地顶点 is not None else None
    结果 = []
    for _ in range(40):
        _, 分, _, (左, 上) = cv2.minMaxLoc(得分)
        if 分 < 识别阈值 or len(结果) >= 最多数量:
            break
        得分[max(0, 上 - 14):上 + 14, max(0, 左 - 14):左 + 14] = -1
        点 = (左 + 模板宽 // 2, 上 + 30)
        if 多边形 is not None and cv2.pointPolygonTest(多边形, 点, True) < -15:
            continue
        结果.append((点[0], 点[1], round(float(分), 2)))
    return 结果


def 防空仍在(图像: np.ndarray, 模板目录, 点: tuple[int, int]) -> bool:
    """同一位置还能不能认出防空（被打掉后只剩废墟）。"""
    左, 上 = int(点[0]) - 模板宽 // 2 - 5, int(点[1]) - 30 - 5
    if 左 < 0 or 上 < 0:
        左, 上 = max(0, 左), max(0, 上)
    块 = 图像[上:上 + 模板高 + 10, 左:左 + 模板宽 + 10]
    模板组 = _加载模板(str(模板目录))
    if not 模板组 or 块.shape[0] < 模板高 or 块.shape[1] < 模板宽:
        return False
    return float(_得分图(块, 模板组).max()) >= 仍存在阈值
