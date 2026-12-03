"""rc181 A7 骨架单元测试：冬季下雪外围地形参数外置与雪地礼物排除（默认关闭）。"""
from __future__ import annotations

import copy
import json
import tempfile
from pathlib import Path

import cv2
import numpy as np

from 任务流程.基础任务框架 import 任务上下文
from 工具包 import 识别参数 as 识别参数模块

仓库根 = Path(__file__).resolve().parents[1]


def _造绿草最远视距图() -> np.ndarray:
    """合成 800×600 主世界绿草森林最远视距图（左右与上方外围为深绿森林）。"""
    图 = np.full((600, 800, 3), (40, 120, 60), dtype=np.uint8)
    # 中央村庄区用棕色地砖填充（非森林色）
    图[120:460, 260:540] = (90, 130, 160)
    # HSV 中 H=60, S=180, V=110 属于绿草森林 (H∈[44,75], S≥145, V≤175)
    森林_hsv = np.full((600, 800, 3), (60, 180, 110), dtype=np.uint8)
    森林_bgr = cv2.cvtColor(森林_hsv, cv2.COLOR_HSV2BGR)
    图[:110, :] = 森林_bgr[:110, :]
    图[:, :245] = 森林_bgr[:, :245]
    图[:, 565:] = 森林_bgr[:, 565:]
    return 图


def _造雪景最远视距图(含礼物区域: tuple[int, int, int, int] | None = None) -> np.ndarray:
    """合成 800×600 冬季下雪最远视距图：外围为低饱和高明度雪地，中央为棕色建筑区。"""
    # 中央村庄（棕色高饱和中明度，不命中雪地也不命中绿草）
    村_hsv = np.full((600, 800, 3), (20, 150, 120), dtype=np.uint8)
    图 = cv2.cvtColor(村_hsv, cv2.COLOR_HSV2BGR)
    # 外围雪地：H=105, S=20, V=225（低饱和高明度）
    雪_hsv = np.full((600, 800, 3), (105, 20, 225), dtype=np.uint8)
    雪_bgr = cv2.cvtColor(雪_hsv, cv2.COLOR_HSV2BGR)
    图[:110, :] = 雪_bgr[:110, :]
    图[:, :245] = 雪_bgr[:, :245]
    图[:, 565:] = 雪_bgr[:, 565:]
    if 含礼物区域 is not None:
        x1, y1, x2, y2 = 含礼物区域
        # 高饱和亮红礼物盒（BGR: 红色）
        图[y1:y2, x1:x2] = (15, 15, 240)
    return 图


def _造雪景拉近负例图() -> np.ndarray:
    """拉近到村庄中央：四周都被村庄地砖/建筑占满，无外围雪林。"""
    村_hsv = np.full((600, 800, 3), (20, 150, 120), dtype=np.uint8)
    return cv2.cvtColor(村_hsv, cv2.COLOR_HSV2BGR)


def test_default_winter_disabled_matches_original_green_behavior():
    # 默认配置中雪景必须关闭，绿草保持开启
    主页配置 = json.loads(
        (仓库根 / "资源" / "识别" / "主页.json").read_text(encoding="utf-8")
    )
    地形配置 = 主页配置["任务上下文"]["最远视距外围地形参数"]
    assert 地形配置["绿草外围地形"]["启用"] is True
    assert 地形配置["雪景外围地形"]["启用"] is False

    # 绿草最远视距图：正常通过，且能找到空白点
    绿草图 = _造绿草最远视距图()
    命中绿草, _详情 = 任务上下文.评估最远视距外围地形(绿草图)
    assert 命中绿草 is True
    assert 任务上下文.查找外围地形空白点(绿草图) is not None

    # 默认关闭雪景时，纯雪景图不会被误当成绿草外围地形
    雪图 = _造雪景最远视距图()
    命中雪图, _ = 任务上下文.评估最远视距外围地形(雪图)
    assert 命中雪图 is False


def test_winter_enabled_detects_snow_rejects_zoomed_in_and_avoids_gifts():
    原参数 = copy.deepcopy(任务上下文.最远视距外围地形参数)
    try:
        雪景参数 = copy.deepcopy(原参数)
        雪景参数["雪景外围地形"]["启用"] = True
        任务上下文.最远视距外围地形参数 = 雪景参数

        # 1) 合成雪林最远视距正例通过
        雪图 = _造雪景最远视距图()
        命中, _详情 = 任务上下文.评估最远视距外围地形(雪图)
        assert 命中 is True

        # 2) 拉近负例拒绝
        拉近图 = _造雪景拉近负例图()
        拉近命中, _ = 任务上下文.评估最远视距外围地形(拉近图)
        assert 拉近命中 is False

        # 3) 在上方窗口中央刷满高饱和红色礼物带，验证空白点自动避开礼物区域
        #    上方窗口是 (130, 0, 460, 90)；放一条覆盖 x=260..460, y=10..80 的礼盒区
        带礼物雪图 = _造雪景最远视距图(含礼物区域=(260, 10, 460, 80))
        空白点 = 任务上下文.查找外围地形空白点(带礼物雪图)
        assert 空白点 is not None
        bx, by = 空白点
        # 36×36 块绝不能覆盖礼物区域（确认避开高饱和彩点）
        assert not (242 <= bx <= 478 and 0 <= by <= 98), f"空白点误入礼物区: {空白点}"
    finally:
        任务上下文.最远视距外围地形参数 = 原参数


def test_home_json_missing_or_corrupted_falls_back_to_defaults():
    原参数 = copy.deepcopy(任务上下文.最远视距外围地形参数)
    临时目录 = Path(tempfile.mkdtemp(prefix="coc-a7-"))
    try:
        # 1) 主页.json 缺失或损坏时 应用识别参数 不抛异常且保留默认值
        识别参数模块.清空缓存()
        assert 识别参数模块.应用识别参数(
            任务上下文, "主页", 路径=临时目录 / "缺失.json"
        ) == {}
        坏文件 = 临时目录 / "损坏.json"
        坏文件.write_text("{broken json", encoding="utf-8")
        识别参数模块.清空缓存()
        assert 识别参数模块.应用识别参数(任务上下文, "主页", 路径=坏文件) == {}

        # 2) 即便运行期参数被损坏/清空，_读取外围地形配置 仍安全回退内置默认值
        任务上下文.最远视距外围地形参数 = {"绿草外围地形": "损坏", "雪景外围地形": None}
        绿草图 = _造绿草最远视距图()
        命中, _ = 任务上下文.评估最远视距外围地形(绿草图)
        assert 命中 is True
    finally:
        任务上下文.最远视距外围地形参数 = 原参数
        识别参数模块.清空缓存()
