"""自主学习第 1 轮：算杯、丢星原因、时间线、战斗档案新字段、只记录不点击的示范模式、学习页。"""
import json
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 战斗档案
from 模块.学习 import 战斗时间线, 示范, 评估

根 = Path(__file__).parents[1]
黑 = np.zeros((720, 1280, 3), np.uint8)


class 时钟:
    def __init__(self):
        self.值 = 100.0

    def __call__(self):
        return self.值


@pytest.mark.parametrize("星,毁,杯,原因", [
    (3, 100, 40, "没丢星"), (2, 50, 16, "没全部摧毁"), (2, 98, 32, "没全部摧毁"),
    (1, 1, 5, "不到一半"), (1, 91, 15, "大本营没掉"), (1, 60, 11, "大本营没掉"),
    (0, 48, 4, "大本营没掉，也不到一半"), (0, 9, 0, "大本营没掉，也不到一半"), (None, 50, None, None),
])
def test_排位杯数和丢星原因(星, 毁, 杯, 原因):
    assert 评估.排位杯数(星, 毁) == 杯 and 评估.丢星原因(星, 毁) == 原因


def test_汇总和旧记录分组():
    记录 = [{"星数": 2, "摧毁率": 56, "清外围": False}, {"星数": 1, "摧毁率": 60, "清外围": True},
           {"星数": 3, "摧毁率": 100, "打法": "正对大本营"}, {"星数": None, "摧毁率": 10}]
    总 = 评估.汇总(记录)
    assert 总["场次"] == 3 and 总["两星"] == 2 and 总["三星"] == 1 and 总["平均杯"] == pytest.approx((18 + 11 + 40) / 3)
    assert 总["两星区间"][0] < 2 / 3 < 总["两星区间"][1] and 总["丢星"]["大本营没掉"] == 1
    assert dict((名, 值["场次"]) for 名, 值 in 评估.按打法汇总(记录)) == {
        评估.现在的打法: 1, "先清两边外围（已停用）": 1, "正对大本营": 1}
    assert 评估.汇总([])["两星率"] == 0.0


def test_结束原因_倍速后按游戏时间算():
    def 打(结束秒, 倍速秒=None, 毁=60):
        钟 = 时钟()
        线 = 战斗时间线.战斗时间线(钟)
        if 倍速秒:
            钟.值 = 100 + 倍速秒
            线.记事件("倍速")
        钟.值 = 100 + 结束秒
        线.记事件("结束")
        return 线.结束原因(毁)

    assert 打(110) == "兵打光" and 打(185) == "时间到"
    assert 打(132, 125) == "兵打光" and 打(145, 125) == "时间到"
    assert 打(110, 毁=100) == "全部摧毁"


def test_时间线收图有间隔和上限_打点出错不影响():
    钟 = 时钟()
    线 = 战斗时间线.战斗时间线(钟, 留图间隔秒=5, 最多留图=3)
    for _ in range(40):
        线.收图(黑)
        钟.值 += 1
    assert [秒 for 秒, _ in 线.图] == [0, 5, 10] and 线.帧数 == 40
    线.记投放("雷龙")
    钟.值 += 4
    线.记投放("雷龙")
    线.记进度(40)
    线.记进度(38)
    线.记进度(55)
    摘要 = 线.摘要(55)
    assert 摘要["投放"]["雷龙"] == [40.0, 44.0] and [值 for _, 值 in 摘要["进度"]] == [40, 55]
    上下文 = SimpleNamespace(_战斗时间线=线)
    战斗时间线.记(上下文, "没有这个方法")
    战斗时间线.记(SimpleNamespace(), "记事件", "x")


def test_档案写新字段_过程图只留最近几场(tmp_path, monkeypatch):
    monkeypatch.setenv("COC_BATTLE_ARCHIVE_DIR", str(tmp_path))
    monkeypatch.setattr(战斗档案, "最多过程数", 2)
    图 = cv2.imread(str(根 / "tests" / "fixtures" / "air_defense" / "143306.jpg"))
    for 时间 in (1000, 2000, 3000):
        上下文 = SimpleNamespace(_本场对手基地画面=图, 置脚本状态=Mock(), op=SimpleNamespace(), 本场搜索次数=4)
        线 = 战斗时间线.开始(上下文)
        assert 上下文.op._战斗录像 is 线
        线.收图(黑)
        线.记打掉防空((10, 20))
        线.奖励.append("金币 x1")
        记录 = 战斗档案.保存(上下文, {
            "时间": 时间, "结果": "胜利", "星数": 1, "摧毁率": 60, "方向": ["右下"],
            "英雄技能": {"第5格/英雄_野蛮人之王": "已使用/不可用"},
        })
    assert 记录["排位杯"] == 11 and 记录["丢星"] == "大本营没掉" and 记录["打法"] == 评估.现在的打法
    assert 记录["版本"].startswith("rc") and 记录["搜了几个"] == 4 and 记录["打掉防空"] == 1
    assert 记录["英雄技能"] == {"野蛮人之王": "已使用/不可用"} and 记录["奖励"] == ["金币 x1"]
    assert 上下文.op._战斗录像 is None and 上下文._战斗时间线 is None
    assert sorted(项.name for 项 in (tmp_path / "战斗过程").iterdir()) == ["2000", "3000"]
    assert (tmp_path / "战斗过程" / "3000" / "000.jpg").is_file()


def test_搜到的对手留原始大小_有上限(tmp_path, monkeypatch):
    monkeypatch.setenv("COC_BATTLE_ARCHIVE_DIR", str(tmp_path))
    monkeypatch.setattr(战斗档案, "最多搜到数", 2)
    序 = iter(range(1, 9))
    monkeypatch.setattr(战斗档案.time, "time", lambda: next(序))
    上下文 = SimpleNamespace(op=SimpleNamespace(_原始截图缓存=黑), 置脚本状态=Mock())
    for _ in range(3):
        战斗档案.留对手图(上下文)
    图们 = sorted((tmp_path / "搜到的基地").iterdir())
    assert [图.stem for 图 in 图们] == ["2000", "3000"] and cv2.imread(str(图们[0])).shape == (720, 1280, 3)


# ---------------------------------------------------------------- 示范
def _喂(记录器, 钟, 页面们, 当前):
    完 = []
    for 页 in 页面们:
        当前["页"] = 页
        结果 = 记录器.看(黑, 黑)
        完 += [结果] if 结果 else []
        钟.值 += 1
    return 完


def _记录器(目录, 结果=(2, 78)):
    钟, 当前 = 时钟(), {"页": "未知"}
    序 = iter(range(1000, 2000))
    记录器 = 示范.示范记录器(
        目录, lambda _图: (当前["页"].removesuffix("+下一个"), 当前["页"].endswith("+下一个")),
        lambda _图: 结果, 时钟=钟, 现在=lambda: next(序))
    return 记录器, 钟, 当前


def test_示范_换对手不算_打完存一场(tmp_path):
    记录器, 钟, 当前 = _记录器(tmp_path)
    流程 = ["主世界主页", "战斗中+下一个", "未知", "战斗中+下一个"] + ["战斗中"] * 20 + ["未知"] + ["战斗中"] * 5 + ["战斗结算"] * 8
    完 = _喂(记录器, 钟, 流程, 当前)
    assert len(完) == 1 and 完[0]["星数"] == 2 and 完[0]["摧毁率"] == 78 and 完[0]["排位杯"] == 25
    场 = tmp_path / str(完[0]["时间"])
    assert (场 / "对手.jpg").is_file() and len(list(场.glob("[0-9]*.jpg"))) == 完[0]["图数"] > 20
    assert 示范.读取全部(tmp_path) == 完


def test_示范_没搜对手直接看到战斗不记_没等结果就回家也收尾(tmp_path):
    记录器, 钟, 当前 = _记录器(tmp_path)
    assert _喂(记录器, 钟, ["战斗中"] * 10, 当前) == []
    完 = _喂(记录器, 钟, ["战斗中+下一个"] + ["战斗中"] * 10 + ["主世界主页"], 当前)
    assert len(完) == 1 and 完[0]["星数"] is None and 完[0]["排位杯"] is None


def test_示范代码里没有任何点击():
    源码 = (根 / "模块" / "学习" / "示范.py").read_text(encoding="utf-8")
    for 词 in (".点击", "鼠标", "滑动", "按键", "安全返回", "input"):
        assert 词 not in 源码, 词


def test_示范模式只记录_不跑登录和任务计划_停了不会自动重启(monkeypatch):
    from 线程 import 自动化机器人 as 模块
    import 主入口

    机器人 = 模块.自动化机器人.__new__(模块.自动化机器人)
    机器人.停止事件, 机器人.继续事件 = threading.Event(), threading.Event()
    机器人.继续事件.set()
    机器人._只识别, 机器人._只看, 机器人.停止原因 = False, True, "界面停止按钮"
    上下文 = Mock()
    机器人._初始化任务上下文 = lambda: (Mock(), 上下文)
    机器人._获取防休眠控制器 = Mock()
    机器人._异常退出留证 = Mock()
    看 = Mock()
    monkeypatch.setattr(示范, "记录", 看)
    for 名 in ("启动模拟器任务", "检测游戏登录状态任务"):
        monkeypatch.setattr(模块, 名, Mock(side_effect=AssertionError("示范模式不该跑到这里")))
    机器人._任务流程()
    看.assert_called_once_with(上下文)
    assert 机器人.停止原因 == "示范记录结束" and 机器人.停止事件.is_set()
    机器人._异常退出留证.assert_not_called()
    assert "示范记录结束" in Path(主入口.__file__).read_text(encoding="utf-8").split("人工或终止原因 =")[1][:200]


def test_学习页显示成绩和按钮状态(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    应用 = QApplication.instance() or QApplication([])
    from 界面.小工具 import 学习页

    (tmp_path / "战斗档案.jsonl").write_text("".join(json.dumps(项, ensure_ascii=False) + "\n" for 项 in (
        {"星数": 1, "摧毁率": 60, "清外围": True}, {"星数": 2, "摧毁率": 80}, {"星数": 0, "摧毁率": 40},
    )), encoding="utf-8")
    控制器 = SimpleNamespace(示范中=False, 记录示范=Mock(return_value="开始记录"), 停止=Mock())
    页 = 学习页(控制器, tmp_path)
    页.刷新()
    assert "一共 3 场" in 页.概况.text() and "大本营没掉 1 场" in 页.概况.text()
    assert {页.表.item(行, 0).text() for 行 in range(页.表.rowCount())} == {"现在的打法", "先清两边外围（已停用）"}
    页._切换示范()
    控制器.记录示范.assert_called_once()
    控制器.示范中 = True
    页.刷新()
    assert 页.示范按钮.text() == "停止记录"
    页._切换示范()
    控制器.停止.assert_called_once()
    页.deleteLater()
    应用.processEvents()


def test_结算摧毁率和资源数字粘在一起也读得对():
    """2026-12-12 23:22 实机：画面 90%，整屏 OCR 读成“推毁率2137445290%”，以前记成 86%。"""
    from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务
    from 模块.检测.OCR识别器.rapidocr_onnxruntime import RapidOCR

    任务 = 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务)
    任务.ocr引擎 = RapidOCR()
    图 = cv2.imread(str(根 / "tests" / "fixtures" / "settle_pct_glued_rc204.jpg"))
    _, 文本, 结果, 毁 = 任务.识别结算帧(图)
    assert (结果, 毁, 任务.识别星数(图, 文本)) == ("胜利", 90, 2)
