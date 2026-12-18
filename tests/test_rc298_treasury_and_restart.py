"""rc298：部落城堡换外观后宝库一天没收；重开时刚做过的例行检查不再重做。"""
import time
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock, patch

import numpy as np
import pytest

from 任务流程.日常 import 日常公共, 每日领取
from 数据库.任务数据库 import 任务数据库

菜单行 = [([[610, 200], [720, 200], [720, 224], [610, 224]], "部落城堡")]


@pytest.mark.parametrize("关得掉", [True, False])
def test_点部落城堡弹出升级窗_只点红叉再看底栏(关得掉):
    助手 = MagicMock()
    助手._公共_打开建造菜单并切换标签.return_value = (True, 菜单行)
    助手._公共_文本包含危险词.return_value = None
    助手._公共_点击建造菜单安全点.return_value = True
    窗开着 = [True]

    def 关窗(说明):
        窗开着[0] = not 关得掉
        return 关得掉

    def 底栏(*_a):
        return None if 窗开着[0] else [("部落城堡（9级）", (400, 400)), ("宝库", (400, 500))]

    ctx = NS(点击=Mock(return_value=True), 关闭误开的窗口=Mock(side_effect=关窗))
    彩图 = np.random.default_rng(7).integers(30, 220, (600, 800, 3), dtype=np.uint8)
    with patch.object(每日领取, "_截图", return_value=彩图), \
            patch.object(每日领取, "_是主世界主页", return_value=True), \
            patch.object(每日领取, "_选中栏", side_effect=底栏), \
            patch("任务流程.建造菜单公共.建造菜单助手", return_value=助手):
        结果 = 每日领取._通过建造菜单定位部落城堡(ctx)
    ctx.关闭误开的窗口.assert_called_once()
    assert (结果 is not None) is 关得掉
    ctx.点击.assert_not_called()          # 升级窗里的按钮一个都不碰


def test_重开时两小时内做过的不重做_派工照常刷新(tmp_path):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    未来 = time.time() + 20000
    for 键 in ("treasury", "achievements_claim", "keep_busy"):
        日常公共.写入任务记录(库, 键, {"下次检查时间": 未来})
    全部 = dict(库.获取最新完整状态().状态数据[日常公共.记录状态类型])
    全部["treasury"] = {**全部["treasury"], "写入时间": time.time() - 3 * 3600}
    库.更新状态(日常公共.记录状态类型, 全部)
    assert set(日常公共.刷新会话冷却(库, 刚做过的不刷新秒=7200)) == {"treasury", "keep_busy"}
    assert 日常公共.冷却剩余秒(日常公共.读取任务记录(库, "achievements_claim")) > 0
    assert "achievements_claim" in 日常公共.刷新会话冷却(库)        # 默认行为不变
