"""弹窗颜色掩码与旧计算逐像素一致，包括颜色边界。"""
import numpy as np
import pytest
from itertools import product

from 模块.检测.页面识别器 import _近似面板掩码


@pytest.mark.parametrize("中心", [(0, 0, 0), (1, 3, 5), (127, 128, 129), (252, 254, 255)])
def test_uint8_各种边界与旧公式逐像素一致(中心):
    rng = np.random.default_rng(42)
    图 = rng.integers(0, 256, size=(360, 480, 3), dtype=np.uint8)
    图[180, 240] = 中心
    for 偏移 in range(-5, 6):
        图[100 + 偏移, 100] = np.clip(np.asarray(中心, dtype=np.int16) + 偏移, 0, 255)
    for 序号, 偏移 in enumerate(product((-4, -3, 0, 3, 4), repeat=3)):
        图[110 + 序号 // 25, 110 + 序号 % 25] = np.clip(np.asarray(中心, dtype=np.int16) + 偏移, 0, 255)
    左, 上, 右, 下 = 38, 57, 441, 309
    参考点 = 图[180, 240].astype(np.int16)
    差异 = np.max(np.abs(图.astype(np.int16) - 参考点), axis=2)
    旧 = (差异[上:下, 左:右] <= 3).astype(np.uint8) * 255
    assert np.array_equal(_近似面板掩码(图, 左, 上, 右, 下), 旧)


@pytest.mark.parametrize("dtype,通道", [(np.uint16, 3), (np.uint8, 4), (np.float32, 3)])
def test_其他图像类型仍保持原有计算(dtype, 通道):
    rng = np.random.default_rng(9)
    图 = rng.integers(0, 256, size=(320, 420, 通道), dtype=np.uint8).astype(dtype)
    参考点 = 图[160, 210].astype(np.int16)
    差异 = np.max(np.abs(图.astype(np.int16) - 参考点), axis=2)
    旧 = (差异[50:275, 30:390] <= 3).astype(np.uint8) * 255
    assert np.array_equal(_近似面板掩码(图, 30, 50, 390, 275), 旧)


def test_非连续切片仍与原公式一致():
    rng = np.random.default_rng(18)
    图 = rng.integers(0, 256, size=(320, 420, 3), dtype=np.uint8)[:, ::-1]
    参考点 = 图[160, 210].astype(np.int16)
    差异 = np.max(np.abs(图.astype(np.int16) - 参考点), axis=2)
    旧 = (差异[50:275, 30:390] <= 3).astype(np.uint8) * 255
    assert np.array_equal(_近似面板掩码(图, 30, 50, 390, 275), 旧)
