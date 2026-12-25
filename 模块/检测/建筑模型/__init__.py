"""主世界整个村子有哪些建筑、各在哪：Castellan 的 ``home.onnx``（RF-DETR Small，Apache-2.0，见同目录 来源.md）。

12/25 拿主号最近的对手基地跟模板（``防御识别``）逐座比：地狱之塔 52 对 39、投石炮 11 对 1、喷火器 38 对 27，
多认出来的看图都是真的；模板唯一多出来的一座是树。19 本村子八十多座几乎不漏，换皮肤、没见过的款也认得。
M1 上一次 1.6 秒、占 237 MB，所以只在选定对手以后认，不用来一家家挑，认完就放掉（重新装只要 0.1 秒）。装不起来、出错都返回空，照旧用模板。

坐标都是 800×600 的，``x、y`` 是占地那一块的中心。
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常

模型文件 = Path(__file__).resolve().parent / "home.onnx"
边长 = 640
默认阈值 = 0.7          # 低于这个的看过，有把雕像认成地狱之塔的
均值, 方差 = np.float32([0.485, 0.456, 0.406]), np.float32([0.229, 0.224, 0.225])
# 已拉到最远视距：村子在画面中间，左右两块叠着就够（按 1280×720 的画面量的：左、上、边长）
两块 = ((120, 0, 620), (480, 0, 620))
译名 = {
    "Air Defense": "防空火箭", "Air Sweeper": "空气炮", "Archer Tower": "箭塔", "Army Camp": "兵营", "BOBs Hut": "小博木屋",
    "Barracks": "训练营", "Blacksmith": "铁匠铺", "Bomb Tower": "炸弹塔", "Builders Hut": "建筑工人小屋", "Cannon": "加农炮",
    "Clan Castle": "部落城堡", "Crafting Station": "精制台", "Dark Barracks": "暗黑训练营", "Dark Elixir Drill": "暗黑重油钻井",
    "Dark Elixir Storage": "暗黑重油罐", "Dark Spell Factory": "暗黑法术工厂", "Eagle Artillery": "天鹰火炮",
    "Elixir Collector": "圣水收集器", "Elixir Storage": "圣水瓶", "Firecracker Tower": "烟花炮手塔", "Firespitter": "喷火器",
    "Gold Mine": "金矿", "Gold Storage": "储金罐", "Guardian Building": "守卫神殿", "Helper Hut": "帮手小屋", "Hero Hall": "英雄殿堂",
    "Hidden Tesla": "特斯拉电磁塔", "Inferno Tower": "地狱之塔", "Laboratory": "实验室", "Monolith": "擎天巨柱", "Mortar": "迫击炮",
    "Multi Archer Tower": "多人箭塔", "Multi Gear Tower": "复合机械塔", "Pet House": "战宠小屋", "Revenge Tower": "反击之塔",
    "Ricochet Cannon": "跳弹加农炮", "Scattershot": "投石炮", "Siege Workshop": "攻城机器工坊", "Spell Factory": "法术工厂",
    "Spell Tower": "法术塔", "Spiky Tower": "尖刺塔", "Squad Barracks": "小队训练营", "Super Wizard Tower": "超级法师塔",
    "Town Hall": "大本营", "Wizard Tower": "法师塔", "X-Bow": "十字连弩",
}


class 建筑(NamedTuple):
    名称: str
    x: int
    y: int
    分: float
    框: tuple[int, int, int, int]


_锁 = threading.Lock()
_会话: list = []          # [会话, 类别名]；装不起来是 [None, ()]


def _取会话():
    if not _会话:
        try:
            import onnxruntime as ort

            选项 = ort.SessionOptions()
            选项.intra_op_num_threads = 2
            选项.enable_cpu_mem_arena = 选项.enable_mem_pattern = False      # 一样快，占用从 386 MB 降到 237 MB
            # Mac 上让它自己挑会用 CoreML，这种 8 位的模型反而慢几倍、还会算错
            会话 = ort.InferenceSession(str(模型文件), 选项, providers=["CPUExecutionProvider"])
            _会话[:] = [会话, json.loads(会话.get_modelmeta().custom_metadata_map["classes"])]
        except Exception:
            记录当前异常()
            _会话[:] = [None, ()]
    return _会话


def 释放() -> None:
    with _锁:
        _会话.clear()


def _认一块(会话, 类们, 图, 左: float, 上: float, 边: float, 阈值: float) -> list[tuple[bool, float, str, float, float, float, float]]:
    """图是任意大小的整屏；``左上边`` 按 1280×720 算。返回里头一项＝贴着块边、被切掉了一截。"""
    高, 宽 = 图.shape[:2]
    比x, 比y = 宽 / 1280.0, 高 / 720.0
    块 = 图[round(上 * 比y):round((上 + 边) * 比y), round(左 * 比x):round((左 + 边) * 比x)]
    小 = cv2.resize(块, (边长, 边长), interpolation=cv2.INTER_AREA if 块.shape[0] > 边长 else cv2.INTER_LINEAR)
    入 = ((小[:, :, ::-1].astype(np.float32) / 255.0 - 均值) / 方差).transpose(2, 0, 1)[None]
    框们, 分们 = 会话.run(None, {会话.get_inputs()[0].name: 入})
    分们 = 1.0 / (1.0 + np.exp(-分们[0][:, :len(类们)]))
    果 = []
    for 行, 类 in zip(*np.where(分们 >= 阈值)):
        cx, cy, w, h = (float(数) * 边 for 数 in 框们[0][行])
        甲, 乙, 丙, 丁 = 左 + cx - w / 2, 上 + cy - h / 2, 左 + cx + w / 2, 上 + cy + h / 2
        切 = (甲 < 左 + 3 and 左 > 0) or (丙 > 左 + 边 - 3 and 左 + 边 < 1280) or 丁 > 上 + 边 - 3
        果.append((切, float(分们[行, 类]), 类们[类], 甲, 乙, 丙, 丁))
    return 果


def _去重(全: list) -> list:
    """两座建筑不会占同一块地：完整的比切掉一截的先算，再按把握大小。"""
    留 = []
    for 项 in sorted(全, key=lambda 项: (项[0], -项[1])):
        近 = 0.6 if 项[0] else 0.35
        if not any(abs(项[3] + 项[5] - 他[3] - 他[5]) / 2 < 近 * max(项[5] - 项[3], 他[5] - 他[3])
                   and abs(项[4] + 项[6] - 他[4] - 他[6]) / 2 < 近 * max(项[6] - 项[4], 他[6] - 他[4]) for 他 in 留):
            留.append(项)
    return 留


def 找建筑(图像, 阈值: float = 默认阈值, 方块们=两块) -> list[建筑]:
    """整屏（800×600 或高清原图都行）上的建筑，把握大的在前。认不了返回空。"""
    if not isinstance(图像, np.ndarray) or 图像.ndim != 3 or not 图像.size:
        return []
    with _锁:
        会话, 类们 = _取会话()
        if 会话 is None:
            return []
        try:
            全 = [项 for 块 in 方块们 for 项 in _认一块(会话, 类们, 图像, *块, 阈值)]
        except Exception:
            记录当前异常()
            return []
    果 = []
    for _, 分, 类, 甲, 乙, 丙, 丁 in _去重(全):
        框 = (round(甲 / 1.6), round(乙 / 1.2), round(丙 / 1.6), round(丁 / 1.2))
        果.append(建筑(译名.get(类, 类), (框[0] + 框[2]) // 2, (框[1] + 框[3]) // 2, round(分, 2), 框))
    return sorted(果, key=lambda 项: -项.分)


__all__ = ["建筑", "找建筑", "释放", "译名"]
