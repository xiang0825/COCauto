"""只给已校准的免费突袭排序。不能从地图猜坐标或授权输入。"""

from math import dist
from statistics import median


def 选择区域(候选):
    """仅输入明确可进攻的区域，优先收尾，其次按校准顺序。"""
    return max(
        (项 for 项 in 候选 if 0 <= 项[1] < 100), key=lambda 项: 项[1], default=None
    )


def 战术顺序(点集, 防御, 历史):
    """避开近处防御。同一战区和兵种方案至少三场才考虑历史，最多影响 25 像素。"""

    def 评分(点):
        距离 = min((dist(点, 目标) for 目标 in 防御), default=0)
        样本 = 历史.get(f"{点[0]},{点[1]}", [])
        有效 = [v for v in 样本 if type(v) is int and 0 <= v <= 100]
        return 距离 + (median(有效[-10:]) - 50) * 0.5 if len(有效) >= 3 else 距离

    return sorted(点集, key=评分, reverse=True)
