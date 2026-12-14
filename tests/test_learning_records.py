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
    控制器 = SimpleNamespace(示范中=False, 记录示范=Mock(return_value="开始记录"), 停止=Mock(), 自动试打法=True, 设自动试打法=Mock())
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


# ---------------------------------------------------------------- 打法库和选择器
def test_打法库_随包的都合格_写错的不用(tmp_path):
    from 模块.学习 import 打法库

    库 = 打法库.读取()
    默认 = {"选边": "资源侧", "闪电顺序": "进攻侧最近"}
    assert list(库)[0] == 评估.现在的打法 and 库[评估.现在的打法]["参数"] == 默认
    assert 库["从大本营近侧打"]["参数"] == {**默认, "选边": "大本营近侧"}
    # 一次只比一件事：闪电顺序的实验随包带着，但要等选边比完才打开。
    assert "闪电先打去大本营路上的防空" not in 库
    for 文件 in 打法库.打法目录.glob("*.json"):
        打法库.校验(json.loads(文件.read_text(encoding="utf-8")))
    for 名, 内容 in (("坏1", "{"), ("坏2", '{"名称":"x","启用":true,"参数":{"选边":"随便"}}'),
                   ("坏3", '{"名称":"y","启用":true,"参数":{"脚本":"import os"}}'), ("关", '{"名称":"z","启用":false}'),
                   ("改基准", '{"名称":"现在的打法","启用":true,"参数":{"选边":"大本营近侧"}}')):
        (tmp_path / f"{名}.json").write_text(内容, encoding="utf-8")
    assert 打法库.读取(str(tmp_path)) == {评估.现在的打法: {
        "名称": 评估.现在的打法, "说明": "", "启用": True, "参数": 默认}}


def _场(打法, 星, 毁, 阵容="甲", 比=True):
    return {"打法": 打法, "星数": 星, "摧毁率": 毁, "阵容": 阵容, "参加比较": 比}


def test_选择器_先轮流_再多用好的_差的停用():
    import random

    from 模块.学习 import 选择器

    基, 新 = 评估.现在的打法, "新打法"
    记录 = [_场(基, 1, 60)] * 3 + [_场(新, 2, 70)] * 2 + [_场(新, 3, 100, "乙")] * 9 + [_场(新, 3, 100, 比=False)] * 9
    assert 选择器.选打法([基, 新], 记录, "甲")[:2] == (新, 1.0)
    随 = random.Random(1)
    好 = [_场(基, 1, 60 + i % 9) for i in range(40)] + [_场(新, 2, 60 + i % 20) for i in range(40)]
    次 = [选择器.选打法([基, 新], 好, "甲", 随) for _ in range(200)]
    assert sum(名 == 新 for 名, _, _ in 次) > 170 and all(0.04 < 概 < 0.97 for _, 概, _ in 次)
    差 = [_场(基, 2, 60 + i % 20) for i in range(22)] + [_场(新, 1, 60 + i % 9) for i in range(20)]
    assert 选择器.选打法([基, 新], 差, "甲")[0] == 基 and "已停用" in 选择器.进度说明([基, 新], 差, "甲")
    assert 选择器.停用的({基: [12] * 22, 新: [12] * 20}) == set()


def _选边上下文(monkeypatch, tmp_path, 大本营, 选中, 开=True):
    from 任务流程.主世界打鱼.进攻 import 进攻任务
    from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 坐标
    from 模块.学习 import 选择器
    from 模块.检测 import 大本营识别

    monkeypatch.setenv("COC_BATTLE_ARCHIVE_DIR", str(tmp_path))
    monkeypatch.setattr(大本营识别, "查找大本营", lambda *_a: 大本营)
    monkeypatch.setattr(选择器, "选打法", Mock(return_value=(选中, 0.5, "测试")))
    任务 = 进攻任务.__new__(进攻任务)
    任务.模板识别 = SimpleNamespace(图片库路径=str(根 / "img"))
    左上角 = {"中心坐标": 坐标(250, 200), "类别名称": "金矿", "靠近边缘": True, "置信度": 0.9}
    上下文 = SimpleNamespace(设置=SimpleNamespace(自动试打法=开), _战斗开始兵栏画面=黑, 本场阵容签名="甲", 置脚本状态=Mock())
    return 任务, 上下文, 左上角, 选择器


def test_换到大本营近的一侧_没有资源目标就对着大本营(monkeypatch, tmp_path):
    from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 取进攻方向

    任务, 上下文, 目标, _ = _选边上下文(monkeypatch, tmp_path, (520, 360, 0.9), "从大本营近侧打")
    结果 = 任务._按打法换边(上下文, [目标], [目标], 3)
    assert len(结果) == 2 and {取进攻方向(项["中心坐标"]) for 项 in 结果} == {"右下"}
    assert 上下文.本场参加比较 and 上下文.本场原本方向 == "左上" and 上下文.本场打法概率 == 0.5
    for 项 in 结果:
        图 = cv2.imread(str(根 / "tests" / "fixtures" / "air_defense" / "143306.jpg"))
        屏 = SimpleNamespace(op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 图), 置脚本状态=Mock())
        assert list(任务.生成可下兵候选点(屏, 项["中心坐标"])), "对着大本营的位置要能下兵"


def test_不用换边的情况照原来打(monkeypatch, tmp_path):
    for 大本营, 选中, 开, 参加 in ((None, "从大本营近侧打", True, False), ((300, 210, 0.9), "从大本营近侧打", True, False),
                            ((520, 360, 0.9), 评估.现在的打法, True, True), ((520, 360, 0.9), "从大本营近侧打", False, False)):
        任务, 上下文, 目标, _ = _选边上下文(monkeypatch, tmp_path, 大本营, 选中, 开)
        assert 任务._按打法换边(上下文, [目标], [目标], 3) == [目标]
        assert 上下文.本场参加比较 is 参加
    任务, 上下文, 目标, 选择器 = _选边上下文(monkeypatch, tmp_path, (520, 360, 0.9), "x")
    monkeypatch.setattr(选择器, "选打法", Mock(side_effect=RuntimeError("坏了")))
    assert 任务._按打法换边(上下文, [目标], [目标], 3) == [目标] and 上下文.本场参加比较 is False


# ---------------------------------------------------------------- 闪电先打去大本营路上的防空
# 进攻边「左上」的中点约 (231,149)；入口 (250,200)，大本营 (300,210)。
# 甲在边中点旁边、乙在路上、丙离路远、丁就在大本营后面。
_甲, _乙, _丙, _丁 = (240, 120, 0.9), (275, 205, 0.9), (150, 215, 0.9), (320, 214, 0.9)


def test_防空顺序_按路线和按进攻边():
    from 任务流程.主世界打鱼.进攻 import 进攻任务
    from 模块.学习 import 防空顺序

    边 = 进攻任务.地图边界边["左上"]
    四座 = [_丁, _丙, _乙, _甲]
    assert 防空顺序.排序(四座, 防空顺序.进攻侧最近, 边) == [_甲, _乙, _丙, _丁]
    assert 防空顺序.排序(四座, 防空顺序.去大本营路上, 边, (250, 200), (300, 210)) == [_乙, _丁, _甲, _丙]
    # 认不出大本营就照原来的排
    assert 防空顺序.排序(四座, 防空顺序.去大本营路上, 边, (250, 200), None) == [_甲, _乙, _丙, _丁]
    assert 防空顺序.先打的几座(四座, 防空顺序.进攻侧最近, 边) != 防空顺序.先打的几座(
        四座, 防空顺序.去大本营路上, 边, (250, 200), (300, 210))
    assert 防空顺序.到线段距离((5, 5), (0, 0), (0, 0)) == pytest.approx(7.0710678)


def _闪电打法们(*名们):
    from 模块.学习 import 打法库

    全部 = {
        评估.现在的打法: {"名称": 评估.现在的打法, "说明": "", "启用": True, "参数": dict(打法库.默认参数)},
        "从大本营近侧打": {"名称": "从大本营近侧打", "说明": "", "启用": True,
                      "参数": {**打法库.默认参数, "选边": "大本营近侧"}},
        "闪电路上": {"名称": "闪电路上", "说明": "", "启用": True,
                 "参数": {**打法库.默认参数, "闪电顺序": "去大本营路上"}},
    }
    return {名: 全部[名] for 名 in (评估.现在的打法, *名们)}


def test_只有闪电顺序不同_也拿来比较_选中后记下顺序(monkeypatch, tmp_path):
    from 模块.学习 import 打法库

    monkeypatch.setattr(打法库, "读取", lambda: _闪电打法们("闪电路上"))
    任务, 上下文, 目标, 选择器 = _选边上下文(monkeypatch, tmp_path, (300, 210, 0.9), "闪电路上")
    任务._本场防空候选 = lambda _上下文: [_甲, _乙, _丙, _丁]
    assert 任务._按打法换边(上下文, [目标], [目标], 3) == [目标], "选边不变"
    assert 上下文.本场参加比较 and 上下文.本场闪电顺序 == "去大本营路上"
    assert 上下文.本场大本营 == (300, 210) and 上下文.本场进攻入口 == (250, 200)
    # 两种顺序先打的三座一样：做法相同，不比较，也不调用选择器
    选择器.选打法.reset_mock()
    任务._本场防空候选 = lambda _上下文: [_甲, _乙, _丙]
    assert 任务._按打法换边(上下文, [目标], [目标], 3) == [目标]
    assert 上下文.本场参加比较 is False and 上下文.本场闪电顺序 == "" and not 选择器.选打法.called


def test_只比选边时不提前认防空(monkeypatch, tmp_path):
    """rc206 正在跑「现在的打法」对「从大本营近侧打」：做法判断要和以前完全一样。"""
    from 模块.学习 import 打法库

    monkeypatch.setattr(打法库, "读取", lambda: _闪电打法们("从大本营近侧打"))
    for 大本营, 参加 in (((300, 210, 0.9), False), ((520, 360, 0.9), True)):
        任务, 上下文, 目标, _ = _选边上下文(monkeypatch, tmp_path, 大本营, 评估.现在的打法)
        任务._本场防空候选 = Mock(side_effect=AssertionError("不该认防空"))
        assert 任务._按打法换边(上下文, [目标], [目标], 3) == [目标]
        assert 上下文.本场参加比较 is 参加 and 上下文.本场闪电顺序 == "进攻侧最近" * 参加


def test_放闪电时按选中的顺序排防空():
    from 任务流程.主世界打鱼.进攻 import 进攻任务

    任务 = 进攻任务.__new__(进攻任务)
    for 顺序, 期望 in (("去大本营路上", [_乙, _丁, _甲, _丙]), ("进攻侧最近", [_甲, _乙, _丙, _丁]), ("", [_甲, _乙, _丙, _丁])):
        上下文 = SimpleNamespace(本场闪电顺序=顺序, 本场进攻入口=(250, 200), 本场大本营=(300, 210),
                              _本场防空候选=[_丁, _丙, _乙, _甲], 置脚本状态=Mock())
        目标 = 任务._准备防空目标(上下文, "左上")
        assert [项["点"] for 项 in 目标] == [点[:2] for 点 in 期望]
        assert ("大本营路上" in 上下文.置脚本状态.call_args[0][0]) is (顺序 == "去大本营路上")


# ---------------------------------------------------------------- 切换基准与排位守门
def test_打法库支持单基准升格_冲突和全关时安全回退(tmp_path):
    from 模块.学习 import 打法库, 选择器

    # 1. 正常升格：新基准标 "基准": true，旧基准设为 "启用": false
    (tmp_path / "01_old.json").write_text(
        '{"名称":"现在的打法","启用":false,"参数":{"选边":"资源侧"}}', encoding="utf-8")
    (tmp_path / "02_base.json").write_text(
        '{"名称":"从大本营近侧打","启用":true,"基准":true,"参数":{"选边":"大本营近侧"}}', encoding="utf-8")
    (tmp_path / "03_exp.json").write_text(
        '{"名称":"近侧+闪电路上","启用":true,"参数":{"选边":"大本营近侧","闪电顺序":"去大本营路上"}}',
        encoding="utf-8")
    库 = 打法库.读取(str(tmp_path))
    assert list(库) == ["从大本营近侧打", "近侧+闪电路上"]
    assert 打法库.当前基准(库) == "从大本营近侧打"
    # 选择器自动以新基准判断停用：新实验比新基准明显差就会被停用
    差记录 = ([_场("从大本营近侧打", 2, 72)] * 22 + [_场("近侧+闪电路上", 1, 55)] * 20)
    assert 选择器.选打法(库, 差记录, "甲")[0] == "从大本营近侧打"
    assert "已停用" in 选择器.进度说明(库, 差记录, "甲")

    # 2. 多份文件同时标基准（冲突）：安全回退「现在的打法」，不会丢基准
    (tmp_path / "04_conflict.json").write_text(
        '{"名称":"另一基准","启用":true,"基准":true,"参数":{"闪电顺序":"去大本营路上"}}', encoding="utf-8")
    打法库.读取.cache_clear()
    冲突库 = 打法库.读取(str(tmp_path))
    assert list(冲突库)[0] == 评估.现在的打法 and 打法库.当前基准(冲突库) == 评估.现在的打法
    assert all("基准" not in 项 for 项 in 冲突库.values())


def _成熟场(打法, 星, 毁, 部署=100.0, 阵容="甲", 比=True, 备注=""):
    return {
        "打法": 打法, "星数": 星, "摧毁率": 毁, "部署比例": 部署,
        "阵容": 阵容, "参加比较": 比, "备注": 备注,
    }


def test_排位守门_成熟门槛和排位固定打法():
    from 模块.学习 import 守门

    库 = _闪电打法们("从大本营近侧打", "闪电路上")
    # 场数不足 80：就算成绩好也不成熟，排位回退基准
    短 = [_成熟场(评估.现在的打法, 1, 60)] * 40 + [_成熟场("从大本营近侧打", 2, 75)] * 40
    报告 = 守门.评估成熟度("从大本营近侧打", 短, "甲")
    assert not 报告["成熟"] and any("场数不够" in 文 for 文 in 报告["原因"])
    assert 守门.选择排位打法(库, 短, "甲")[0] == 评估.现在的打法

    # 打满 80 场且明显领先、最近 30 场无漏放、无停机：成熟，排位选中它
    足 = [_成熟场(评估.现在的打法, 1, 60)] * 80 + [_成熟场("从大本营近侧打", 2, 75)] * 80
    成熟报告 = 守门.评估成熟度("从大本营近侧打", 足, "甲")
    assert 成熟报告["成熟"] and 成熟报告["把握"] >= 0.95
    assert 守门.选择排位打法(库, 足, "甲")[0] == "从大本营近侧打"

    # 最近 30 场有 1 场漏放：一票否决
    有漏 = 足[:-1] + [_成熟场("从大本营近侧打", 2, 75, 部署=91.5)]
    漏报告 = 守门.评估成熟度("从大本营近侧打", 有漏, "甲")
    assert not 漏报告["成熟"] and 漏报告["最近漏放"] == 1
    assert 守门.选择排位打法(库, 有漏, "甲")[0] == 评估.现在的打法

    # 有卡住停机：同样不放进排位
    停报告 = 守门.评估成熟度("从大本营近侧打", 足, "甲", 停机次数=1)
    assert not 停报告["成熟"] and any("停机" in 文 for 文 in 停报告["原因"])


def test_排位开打前检查_各项红线():
    from 模块.学习 import 守门

    通过 = 守门.排位开打前检查(军队满=True, 可用王数=4, 援军已到=True, 截图耗时秒=0.25, 最近排位星数=[2, 0, 2])
    assert 通过["可开打"] and not 通过["需要提醒用户"] and 通过["原因"] == []

    缺条件 = 守门.排位开打前检查(军队满=False, 可用王数=3, 援军已到=False, 截图耗时秒=0.85, 最近排位星数=[1, 0, 0])
    assert not 缺条件["可开打"] and 缺条件["需要提醒用户"]
    合 = " ".join(缺条件["原因"])
    assert "军队" in 合 and "3/4" in 合 and "援军" in 合 and "BlueStacks" in 合 and "连续 2 场 0 星" in 合
