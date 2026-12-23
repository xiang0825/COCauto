"""军队编辑页的卡片：狂暴/毒药、疗伤/毒药、攻城气球/部队发射器以前分数只差 0.01，整页就「没认全」。"""
from pathlib import Path

import cv2
import numpy as np
import pytest

from 任务流程.军队配置 import 编辑军队

夹具 = Path(__file__).parent / "fixtures"
真值 = {
    "编辑页_闪电": {"兵种": ["气球兵", "超级飞龙"], "法术": ["闪电法术", "狂暴法术"], "攻城": ["攻城气球"]},
    "编辑页_地面": {"兵种": ["巨矛投手", "根蔓骑士", "天使"],
                "法术": ["狂暴法术", "冰冻法术", "急速法术", "疗伤法术"], "攻城": ["攻城战车"]},
}


def _读(路径):
    return cv2.imdecode(np.fromfile(str(路径), np.uint8), 1)


@pytest.fixture(autouse=True)
def _清缓存():
    编辑军队._按像素识别卡片.cache_clear()
    yield
    编辑军队._按像素识别卡片.cache_clear()


@pytest.mark.parametrize("页", list(真值))
def test_整页卡片都认得(页):
    图 = _读(夹具 / "rc366" / f"{页}.png")
    for 区, 名们 in 真值[页].items():
        得 = [编辑军队.识别阵容卡片(图, 区, 序)[0] for 序 in range(len(名们))]
        assert 得 == 名们, 区


def test_页面变暗也认得():
    """开着小窗时整页会变暗。"""
    图 = (_读(夹具 / "rc366" / "编辑页_地面.png") * 0.45).astype(np.uint8)
    得 = [编辑军队.识别阵容卡片(图, "法术", 序)[0] for 序 in range(4)]
    assert 得 == 真值["编辑页_地面"]["法术"]


@pytest.mark.parametrize("页,区,序,名", [
    (页, 区, 序, 名) for 页, 各区 in 真值.items() for 区, 名们 in 各区.items() for 序, 名 in enumerate(名们)])
def test_没有原尺寸卡面的单位不硬认成别的(页, 区, 序, 名):
    """毒药、部队发射器这些还没有原尺寸卡面：要当认不出，交给旧办法，不能硬说成别的。"""
    x1, y1, x2, y2 = 编辑军队.阵容卡片区域(区, 序)
    卡 = np.ascontiguousarray(_读(夹具 / "rc366" / f"{页}.png")[y1:y2, x1:x2])
    别的 = [单位 for 单位 in 编辑军队.分区单位(区) if 单位 != 名]
    assert 编辑军队._按原尺寸认卡片(卡, 别的) is None
    assert 编辑军队._按原尺寸认卡片(卡, [名, *别的])[0] == 名


def test_空格不认():
    空 = np.full((88, 70, 3), 110, np.uint8)
    assert 编辑军队._按原尺寸认卡片(空, 编辑军队.分区单位("法术")) is None
