"""rc276：清障探测点中建筑后取消不了选中，后面落在底栏上的探测点跳过（12/18 11:11 点出研究药水加速窗）。"""
import threading
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from 任务流程.日常 import 清理障碍物
from 数据库.任务数据库 import 任务数据库


def _跑(tmp_path, 空白点):
    库 = 任务数据库(文件路径=str(tmp_path / "obs.db"))
    点击: list[tuple[int, int]] = []
    上下文 = SimpleNamespace(
        数据库=库,
        停止事件=threading.Event(),
        点击已确认安全按钮=lambda x, y, *_a, **_kw: 点击.append((int(x), int(y))),
        脚本延时=lambda *_a, **_kw: None,
        置脚本状态=lambda *_a, **_kw: None,
        查找外围地形空白点=lambda _图: 空白点,
    )
    # 第 1 个点中了实验室（带等级 → 不清理），第 2 个候选正好落在底栏「提速」位置
    ocr序列 = iter([[("实验室（14级）", (400, 400)), ("提速", (400, 470))], [], [], []])
    图 = np.zeros((600, 800, 3), np.uint8)
    with patch("任务流程.日常.清理障碍物._截图", return_value=图), \
         patch("任务流程.日常.清理障碍物._是主世界主页", return_value=True), \
         patch("任务流程.日常.清理障碍物._世界入口位置", return_value=None), \
         patch("任务流程.日常.清理障碍物.关到主页", return_value=True), \
         patch("任务流程.日常.清理障碍物.查找障碍物候选点", return_value=[(370, 390), (506, 402), (300, 300)]), \
         patch("任务流程.日常.清理障碍物._读文字", side_effect=lambda *_a, **_kw: next(ocr序列)):
        清理障碍物.清理障碍物(上下文)
    return 点击


def test_取消不了选中时_底栏上的探测点跳过(tmp_path):
    点击 = _跑(tmp_path, None)
    assert (506, 402) not in 点击
    assert (300, 300) in 点击          # 底栏外的照常探测


def test_能点空地取消选中时照常探测(tmp_path):
    点击 = _跑(tmp_path, (700, 40))
    assert (700, 40) in 点击 and (506, 402) in 点击
