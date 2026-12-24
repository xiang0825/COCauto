"""rc389：建造菜单的高清截图用新的认字模型；别处照旧，用不了也照旧。滚木车、烈焰车认得出名字。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.建造菜单公共 import 建造菜单公共Mixin
from 模块.名称识别 import 标准名
from 模块.检测 import OCR识别器, 攻城识别

根 = Path(__file__).resolve().parents[1]


def _菜单图():
    图 = cv2.imdecode(np.fromfile(str(Path(__file__).parent / "fixtures" / "account" / "build_menu_hd_th2.jpg"), np.uint8), cv2.IMREAD_COLOR)
    底 = np.zeros((720, 1280, 3), np.uint8)
    底[36:36 + 图.shape[0], 1280 - 图.shape[1]:] = 图
    return 底


class _菜单(建造菜单公共Mixin):
    ocr引擎 = None


def _读(引擎):
    原 = _菜单图()
    务 = _菜单()
    务.ocr引擎 = 引擎
    小 = cv2.resize(原, (800, 600), interpolation=cv2.INTER_AREA)
    上 = NS(op=NS(_原始截图缓存=原, 设备=None, 获取屏幕图像cv=lambda *a, **k: 小), 置脚本状态=print)
    务._公共_取最新画面兼容 = lambda 上下文: 小
    return 务._公共_识别建造菜单(上)


def test_real_menu_reads_names_and_prices_without_an_extra_zero():
    文 = [str(项[1]).replace(" ", "") for 项 in _读(OCR识别器.安全OCR引擎())]
    名 = {标准名(字) for 字 in 文}
    assert {"训练营", "圣水收集器", "圣水瓶", "箭塔", "加农炮", "部落城堡"} <= 名
    assert {"10000", "1500", "2000", "1000"} <= set(文) and not {"100000", "15000", "20000"} & set(文)


def test_only_the_sharp_menu_uses_the_new_model(monkeypatch):
    class 引擎:
        def __init__(self):
            self.读过 = []

        def __call__(self, 图):
            self.读过.append(("旧", 图.shape))
            return [], None

        def 读高清(self, 图):
            self.读过.append(("新", 图.shape))
            return [], None

    机 = 引擎()
    _读(机)
    assert 机.读过[0][0] == "新"
    务 = _菜单()
    务.ocr引擎 = 小机 = 引擎()
    务._公共_识别建造菜单(NS(置脚本状态=print), 屏幕图像=np.zeros((600, 800, 3), np.uint8))
    assert 小机.读过[0][0] == "旧"


@pytest.mark.parametrize("坏法", ["没有文件", "装不起来"])
def test_falls_back_to_the_old_model(monkeypatch, 坏法):
    真 = OCR识别器.安全OCR引擎()
    类 = type(真)
    机 = 类.__new__(类)
    机.__dict__.update({键: 值 for 键, 值 in 真.__dict__.items() if 键 != "_高清引擎"})
    机._ROI缓存, 机._高清引擎 = OCR识别器.OrderedDict(), None
    if 坏法 == "没有文件":
        monkeypatch.setattr(OCR识别器, "高清认字模型", 根 / "没有.onnx")
    else:
        monkeypatch.setattr(OCR识别器, "RapidOCR", lambda *a, **k: (_ for _ in ()).throw(MemoryError("不够")))
        monkeypatch.setattr(OCR识别器, "记录当前异常", lambda *a: None)
    图 = np.full((60, 200, 3), 255, np.uint8)
    cv2.putText(图, "12345", (10, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 3)
    assert "".join(项[1] for 项 in 机.读高清(图)[0]) == "12345"


@pytest.mark.parametrize("错,对", [("加衣炮", "加农炮"), ("加衣炮战车", "加农炮战车"), ("邵落城堡", "部落城堡"), ("巨型地街", "巨型地雷")])
def test_its_own_usual_typos(错, 对):
    assert 标准名(错) == 对


@pytest.mark.parametrize("名", ["攻城滚木车", "攻城烈焰车", "攻城钻机"])
def test_new_siege_cards_are_named_and_not_mixed_up(名):
    图 = cv2.imdecode(np.fromfile(str(根 / "img" / "兵栏攻城" / f"{名}.png"), np.uint8), cv2.IMREAD_UNCHANGED)
    卡 = np.full((101, 56, 3), 图[2, 2, :3], np.uint8)
    卡[8:68, 4:52] = 图[:, :, :3]
    assert 攻城识别.认(卡)[0] == 名


def test_packing_stops_when_the_new_model_is_missing():
    assert OCR识别器.高清认字模型.is_file()
    assert "PP-OCRv6_rec_small.onnx" in (根 / "打包Mac应用.sh").read_text(encoding="utf-8")
