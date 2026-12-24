"""rc385：低本号的军队页和挑对手（12/24 新号实机：页面标题在正中间认不出；翻了 20 多家一家不打）。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
from 任务流程.军队配置 import 编辑军队
from 模块.检测.OCR识别器 import 安全OCR引擎

夹具 = Path(__file__).parent / "fixtures"


def _图(名):
    return cv2.resize(cv2.imdecode(np.fromfile(str(夹具 / 名), np.uint8), cv2.IMREAD_COLOR), (800, 600))


def _任务(图):
    任务 = 编辑军队.编辑军队任务.__new__(编辑军队.编辑军队任务)
    引擎 = 安全OCR引擎()
    任务.上下文 = SimpleNamespace(
        获取OCR引擎=lambda: 引擎, 脚本延时=lambda _毫秒: None, 置脚本状态=Mock(), 点击=Mock(return_value=True),
        op=SimpleNamespace(获取屏幕图像cv=lambda *_位, **_名: 图))
    return 任务


def test_two_town_hall_army_page_is_read_like_the_big_one():
    任务 = _任务(_图("army_page_th2.jpg"))
    with patch.object(任务, "_确认主世界主页", return_value=True), \
            patch.object(任务, "_等待文字", wraps=任务._等待文字) as 等:
        等.side_effect = lambda 区域, 字们, 超时秒=5.0, 另看=None: (
            True if 区域 == 编辑军队.编辑军队按钮OCR区域
            else 编辑军队.编辑军队任务._等待文字(任务, 区域, 字们, 0.5, 另看))
        assert 任务._打开编辑页()
    assert -115 <= 任务._左移 <= -105
    assert 任务._读取人口() == (20, 20)
    assert 任务._读取分区阵容("兵种") == ({"单位": {"野蛮人": 20}, "容量": [20, 20]}, "")
    assert 任务._人口区域("攻城") == 编辑军队.分区表["攻城"].人口OCR区域


@pytest.mark.parametrize("名", ["coc_army_config_live_ui.png", "军队编辑/16本_低级卡_灰.png"])
def test_big_accounts_keep_the_old_positions(名):
    assert 编辑军队.页面左移(_图(名)) == 0


def test_page_without_the_icon_does_not_move():
    assert 编辑军队.页面左移(np.zeros((600, 800, 3), np.uint8)) == 0
    assert 编辑军队.页面左移(None) == 0


def _搜(仓库=4940):
    任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
    任务._小村子仓库 = 仓库
    上下文 = Mock(本场目标战利品=None)
    上下文.数据库.获取最新完整状态.return_value.状态数据 = {"自动配兵": {"人口": [20, 20]}}
    return 任务, 上下文


# 12/24 18:04 实机头几家：（能抢多少, 认出几座资源建筑）
@pytest.mark.parametrize("评分, 座, 第几家, 打", [
    (23645, 4, 1, False), (1034, 0, 2, False), (2750, 4, 3, True), (3308, 3, 4, True), (3852, 4, 5, True),
    (326245, 6, 7, False), (26919, 5, 9, False), (200, 3, 3, False), (24000, 4, 12, True), (66015, 4, 12, False),
])
def test_small_village_picks_neighbours_its_own_size(评分, 座, 第几家, 打):
    任务, 上下文 = _搜()
    with patch("模块.账号档案.自己几本", return_value=2), patch("模块.学习.战斗档案.读取", return_value=[]):
        结果 = 任务._小村子打不打(上下文, _图("enemy_th2_open.jpg"), {"战利品评分": 评分}, 座, 247, 第几家)
    assert 结果 is 打 and (上下文.本场目标战利品 is not None) is 打


@pytest.mark.parametrize("名, 能打", [("enemy_th2_open.jpg", True), ("enemy_th4_walled.jpg", False)])
def test_walled_big_village_is_left_alone(名, 能打):
    """两家能抢的差不多（2,242 和 3,749）：小的 3 星，整圈围墙的 0 星 28%。"""
    任务, 上下文 = _搜()
    with patch("模块.账号档案.自己几本", return_value=2), patch("模块.学习.战斗档案.读取", return_value=[]):
        原因 = 任务._小村子打不过(上下文, _图(名), 3000, 1)
    assert (原因 == "") is 能打 and 上下文._本场村子大小 > 10000 and 上下文._本场兵力 == 20


def test_big_accounts_do_not_measure_villages():
    任务, 上下文 = _搜(0)
    assert 任务._小村子打不过(上下文, None, 3000000, 1) == ""
    上下文.数据库.获取最新完整状态.assert_not_called()


def test_own_results_change_what_it_dares_to_fight():
    from 模块.学习 import 小村子对手 as 手

    def 场(大小, 星, 毁, 本=2):
        return {"地面打法": {"铺开": "铺半边"}, "星数": 星, "摧毁率": 毁, "自己几本": 本, "部署比例": 100, "村子大小": 大小, "兵力": 20}

    assert 手.打不打([], 21000, 2, 20, 1)[0] and not 手.打不打([], 34000, 2, 20, 1)[0]
    总输 = [场(21000, 0, 30)] * 6
    assert not 手.打不打(总输, 21000, 2, 20, 1)[0]            # 老打不下来就不碰
    assert 手.打不打(总输, 13000, 2, 20, 1)[0]                # 小的照打
    总赢 = [场(34000, 3, 100)] * 6
    assert 手.打不打(总赢, 34000, 2, 20, 1)[0]                # 打得下来就敢打更大的
    assert not 手.打不打([场(34000, 3, 100, 本=5)] * 6, 34000, 2, 20, 1)[0]      # 五本时的不算
    assert 手.打不打([], 34000, 2, 20, 9)[0]                  # 翻了好几家还没有，放宽
    assert 手.打不打([], 0, 2, 20, 1)[0]                      # 量不出来不拦
    assert "小村子" in 手.学到的([场(15000, 3, 100)] * 2, 2)[0] and 手.学到的([场(15000, 3, 100)], 2) == []


@pytest.mark.parametrize("图", [None, np.full((600, 800, 3), 255, np.uint8), np.zeros((600, 800, 3), np.uint8)])
def test_clouds_and_blank_frames_have_no_size(图):
    from 模块.学习 import 小村子对手 as 手

    assert 手.村子大小(图) == 0


@pytest.mark.parametrize("本, 小", [(2, True), (6, True), (7, False), (19, False)])
def test_only_small_villages_use_the_new_way(本, 小):
    任务, 上下文 = _搜(0)
    with patch("模块.账号档案.读取最新", return_value=SimpleNamespace(大本营=本)), \
            patch("模块.账号接管.估算仓库容量", return_value={"金币": 2000, "圣水": 2000}):
        任务._压到本号合适(上下文, 700000)
    assert bool(任务._小村子仓库) is 小


def test_clan_things_are_skipped_before_six():
    from 任务流程.日常 import 每日领取

    with patch("模块.账号档案.自己几本", return_value=2):
        assert 每日领取.还没解锁("clan_games") == 6 and 每日领取.还没解锁("capital_donate") == 6
    with patch("模块.账号档案.自己几本", return_value=None):
        assert 每日领取.还没解锁("clan_games") == 0


def _战场(图):
    from 任务流程.主世界打鱼.进攻 import 进攻任务

    引擎 = 安全OCR引擎()
    上下文 = MagicMock()
    上下文.op.获取屏幕图像cv = lambda x1=0, y1=0, x2=800, y2=600, **_名: 图[y1:y2, x1:x2]
    上下文.获取OCR引擎 = lambda: 引擎
    上下文.本场兵栏卡片 = None
    上下文.数据库.获取设置.return_value.欲进攻资源建筑靠近地图边缘最小比例 = 0.6
    return 进攻任务(上下文), 上下文


def test_one_card_bar_has_no_ghost_heroes():
    """12/24 18:21：20 个野蛮人读成 2 个，右边的虚线空格认成蛮王和 7 个不认识的英雄，一个兵都没敢下。"""
    任务, 上下文 = _战场(_图("battle_th2_one_card.jpg"))
    with patch("模块.账号档案.自己几本", return_value=2):
        清单 = 任务.检查当前配兵(上下文)
    assert [(项["名称"], 项["数量"]) for 项 in 清单] == [("兵种_野蛮人", 20)]


@pytest.mark.parametrize("本, 几个", [(2, 2), (16, 0)])
def test_small_village_collectors_count_even_in_the_middle(本, 几个):
    任务, 上下文 = _战场(np.zeros((600, 800, 3), np.uint8))
    找到 = [{"类别名称": "圣水采集器", "置信度": 0.52, "裁剪坐标": [362, 286, 392, 318]},
          {"类别名称": "金矿", "置信度": 0.37, "裁剪坐标": [394, 312, 427, 338]}]
    with patch("模块.账号档案.自己几本", return_value=本):
        assert len(任务.筛选有效目标(上下文, 找到)) == 几个


def test_almost_empty_gold_bar_is_not_full():
    """134 金币时透出来的草地被当成金条，量成 100%，跑去刷墙。"""
    from 模块.运行节流与复盘 import 读取主世界金水进度条占比

    图 = np.zeros((600, 800, 3), np.uint8)
    图[0:170, 590:800] = cv2.imdecode(np.fromfile(str(夹具 / "home_th2_gold_almost_empty.png"), np.uint8), 1)
    assert 读取主世界金水进度条占比(图)["金币进度条占比"] < 0.1


@pytest.mark.parametrize("几边, 要", [("打一边", 1), ("打两边", 2)])
def test_small_village_tries_one_side_and_two_sides(几边, 要):
    """12/24 18:34：说「集中从一点下」，20 个野蛮人却被旧的双方向探索分到两边。现在几边也归它自己试，说几边就几边。"""
    from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 坐标, 取进攻方向

    任务, 上下文 = _战场(np.zeros((600, 800, 3), np.uint8))
    目标 = lambda 类, x, y: {"类别名称": 类, "置信度": 0.8, "中心坐标": 坐标(x, y), "靠近边缘": False}
    左下, 右上, 左上 = [目标("金矿", 330, 340), 目标("圣水采集器", 340, 350)], [目标("金矿", 470, 230)], [目标("金矿", 360, 250)]

    def 定(下, _兵栏, _空军):
        下.本场地面打法 = {"几边": 几边, "铺开": "铺半边", "肉盾": "一起下"}

    with patch("模块.账号档案.自己几本", return_value=2), patch.object(任务, "_这场地面怎么下", side_effect=定):
        选了 = 任务.选择集中进攻目标(上下文, 右上 + 左上 + 左下)
        只有一边 = 任务.选择集中进攻目标(上下文, 左下)
    assert len(选了) == 要 and 选了[0] in 左下 and (要 == 1 or 选了[1] in 右上)
    assert 取进攻方向(选了[0]["中心坐标"]) == 取进攻方向(左下[0]["中心坐标"]) and len(只有一边) == 1


def test_star_bonus_is_left_alone_until_the_clan_castle_is_rebuilt(monkeypatch):
    """12/24 18:30：2 本没有胜利之星奖励，照样要打满 15 场，金币圣水满了也不回去花。"""
    from 任务流程.日常 import 主世界星级奖励 as 星

    库 = {}
    monkeypatch.setattr(星.日常公共, "读取任务记录", lambda _库, 键: dict(库.get(键) or {}))
    monkeypatch.setattr(星.日常公共, "写入任务记录", lambda _库, 键, 值: 库.__setitem__(键, 值))
    上下文 = Mock()
    assert 星.记录模式页读数(上下文, [[None, "重建部落城堡以解锁胜利之星奖励", 0.9]]) == 星.还没解锁歇秒
    任务 = 星.主世界星级奖励任务.__new__(星.主世界星级奖励任务)
    任务.上下文, 任务.数据库 = 上下文, Mock()
    assert 任务.今日已完成()
    库.clear()
    assert 星.记录模式页读数(上下文, [[None, "胜利之星奖励", 0.9]]) is None and not 库
