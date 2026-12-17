"""在主世界对手基地里找大本营（800×600、已拉到最远视距）。

2026-12-12 用 59 个对手基地验证：55 个认对、0 个认错；没认出的 4 个是大本营在
画面外或被兵栏盖住。真大本营 ≥0.57，同一画面其他位置 ≤0.50。模板只覆盖高本的
5 种外观，低本对手会返回 None。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from 模块.检测.防空识别 import _加载模板, _得分图

识别阈值 = 0.55
多尺度彩色阈值 = 0.53
灰度兜底阈值 = 0.60
峰值唯一性最小差 = 0.14  # 真大本营单峰显著（实测 >=0.21），背景误报 <=0.04
兜底尺度列表 = (0.92, 1.0, 1.08)
最低对比度 = 32.0      # 云层、结算遮罩 ≤24，真大本营 ≥39
模板宽, 模板高 = 52, 64


@lru_cache(maxsize=4)
def _加载多尺度与灰度模板(目录: str) -> tuple:
    """预计算多尺度彩色与灰度去均值模板，供标准 1.0× 彩色未命中时兜底。"""
    结果 = []
    for 文件 in sorted(Path(目录).glob("*.png")):
        图 = cv2.imdecode(np.fromfile(str(文件), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if 图 is None or 图.shape != (模板高, 模板宽, 4):
            continue
        彩色 = 图[:, :, :3].astype(np.float32)
        灰度 = cv2.cvtColor(图[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
        权重 = (图[:, :, 3] > 127).astype(np.float32)
        for 尺度 in 兜底尺度列表:
            宽 = max(12, int(round(模板宽 * 尺度)))
            高 = max(12, int(round(模板高 * 尺度)))
            权 = (cv2.resize(权重, (宽, 高), interpolation=cv2.INTER_NEAREST) > 0.5).astype(np.float32)
            像素数 = float(权.sum())
            if 像素数 < 20.0:
                continue
            彩 = cv2.resize(彩色, (宽, 高), interpolation=cv2.INTER_AREA)
            彩均值 = (彩 * 权[:, :, None]).sum(axis=(0, 1)) / 像素数
            彩去均值 = (彩 - 彩均值) * 权[:, :, None]
            彩能量 = float((彩去均值 ** 2).sum())

            灰 = cv2.resize(灰度, (宽, 高), interpolation=cv2.INTER_AREA)
            灰均值 = float((灰 * 权).sum()) / 像素数
            灰去均值 = (灰 - 灰均值) * 权
            灰能量 = float((灰去均值 ** 2).sum())
            if 彩能量 > 1.0 and 灰能量 > 1.0:
                结果.append((尺度, 宽, 高, 权, 像素数, 彩去均值, 彩能量, 灰去均值, 灰能量))
    return tuple(结果)


def _取唯一峰值(
    得分图: np.ndarray,
    图像: np.ndarray,
    宽: int,
    高: int,
    尺度: float,
    多边形,
    最低分: float,
) -> tuple[int, int, float] | None:
    """校验最高峰高于阈值、对比度达标、在基地多边形内且相对次高峰具备唯一性。"""
    _, 主分, _, (左, 上) = cv2.minMaxLoc(得分图)
    if 主分 < 最低分:
        return None
    点 = (左 + 宽 // 2, 上 + int(round(46 * 尺度)))
    对比度 = float(图像[上:上 + 高, 左:左 + 宽].mean(axis=2).std())
    if 对比度 < 最低对比度:
        return None
    if 多边形 is not None and cv2.pointPolygonTest(多边形, 点, True) < -15:
        return None
    副本 = 得分图.copy()
    副本[max(0, 上 - 30):上 + 30, max(0, 左 - 30):左 + 30] = -1.0
    _, 次分, _, _ = cv2.minMaxLoc(副本)
    if (主分 - 次分) < 峰值唯一性最小差:
        return None
    return 点[0], 点[1], round(float(主分), 2)


def _多尺度与灰度兜底查找(图像: np.ndarray, 模板目录: str, 多边形) -> tuple[int, int, float] | None:
    """1.0× 彩色未命中时，用多尺度（0.92/1.0/1.08）彩色与灰度模板配合唯一峰差兜底。"""
    项们 = _加载多尺度与灰度模板(模板目录)
    if not 项们:
        return None
    裁剪 = 图像[:520]
    通道 = [裁剪[:, :, c].astype(np.float32) for c in range(3)]
    灰度 = cv2.cvtColor(裁剪, cv2.COLOR_BGR2GRAY).astype(np.float32)
    灰度平方 = 灰度 * 灰度

    最佳彩色: tuple[int, int, float] | None = None
    最佳灰度: tuple[int, int, float] | None = None
    for 尺度, 宽, 高, 权, 像素数, 彩去均值, 彩能量, 灰去均值, 灰能量 in 项们:
        # 1) 多尺度彩色（跳过已跑过的 1.0× 尺度）
        if abs(尺度 - 1.0) > 1e-3:
            方差 = 0.0
            for 层 in 通道:
                和 = cv2.matchTemplate(层, 权, cv2.TM_CCORR)
                方差 = 方差 + cv2.matchTemplate(层 * 层, 权, cv2.TM_CCORR) - 和 * 和 / 像素数
            方差 = np.maximum(方差, 1.0)
            分子 = sum(cv2.matchTemplate(通道[c], 彩去均值[:, :, c], cv2.TM_CCORR) for c in range(3))
            彩得分 = 分子 / np.sqrt(方差 * 彩能量)
            命中 = _取唯一峰值(彩得分, 图像, 宽, 高, 尺度, 多边形, 多尺度彩色阈值)
            if 命中 is not None and (最佳彩色 is None or 命中[2] > 最佳彩色[2]):
                最佳彩色 = 命中

        # 2) 灰度光照/皮肤兜底（要求高分 + 显著单峰，杜绝草地/城墙误报）
        灰和 = cv2.matchTemplate(灰度, 权, cv2.TM_CCORR)
        灰方差 = np.maximum(cv2.matchTemplate(灰度平方, 权, cv2.TM_CCORR) - 灰和 * 灰和 / 像素数, 1.0)
        灰得分 = cv2.matchTemplate(灰度, 灰去均值, cv2.TM_CCORR) / np.sqrt(灰方差 * 灰能量)
        命中灰 = _取唯一峰值(灰得分, 图像, 宽, 高, 尺度, 多边形, 灰度兜底阈值)
        if 命中灰 is not None and (最佳灰度 is None or 命中灰[2] > 最佳灰度[2]):
            最佳灰度 = 命中灰

    return 最佳彩色 or 最佳灰度


def 查找大本营(图像: np.ndarray, 模板目录, 基地顶点=None) -> tuple[int, int, float] | None:
    """返回 (底座中心x, 底座中心y, 分数)；认不出返回 None。"""
    if not isinstance(图像, np.ndarray) or 图像.shape != (600, 800, 3):
        return None
    多边形 = np.array(基地顶点, dtype=np.int32) if 基地顶点 is not None else None
    # 旧模板偶尔将背景当作弱命中。优先用通过唯一峰检查的完整屋顶和正门。
    from 模块.检测.大本营等级 import 匹配外观
    命中 = 匹配外观(图像, 模板目录, 多边形)
    if 命中:
        return 命中[1]
    模板组 = _加载模板(str(模板目录), 模板高, 模板宽)
    if not 模板组:
        return None
    得分 = _得分图(图像[:520], 模板组).copy()
    for _ in range(10):
        _, 分, _, (左, 上) = cv2.minMaxLoc(得分)
        if 分 < 识别阈值:
            break
        点 = (左 + 模板宽 // 2, 上 + 46)
        对比度 = float(图像[上:上 + 模板高, 左:左 + 模板宽].mean(axis=2).std())
        if 对比度 >= 最低对比度 and (
            多边形 is None or cv2.pointPolygonTest(多边形, 点, True) >= -15
        ):
            return 点[0], 点[1], round(float(分), 2)
        得分[max(0, 上 - 20):上 + 20, max(0, 左 - 20):左 + 20] = -1
    return _多尺度与灰度兜底查找(图像, str(模板目录), 多边形)
