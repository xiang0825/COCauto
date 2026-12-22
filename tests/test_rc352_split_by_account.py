"""rc352：战绩、早报、村庄按号分开；总日志没记是谁打的，按那时候哪个号在跑来拆。"""
import json
import os
import time
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from 应用.战报服务 import 战报服务
from 应用.看账号 import 快照库, 看哪个号
from 应用 import 过夜早报
from 数据库 import 今日统计
from 数据库.任务数据库 import 任务数据库
from 模块 import 多账号隔离 as 隔, 灵活参谋
from 模块.学习 import 配兵探索

甲标, 乙标 = "#2PP0LQ9YR", "#8UV2CJ0GQ"


@pytest.fixture
def 两个号(tmp_path, monkeypatch):
    """一小时前是 16 本，半小时前换到 19 本。"""
    monkeypatch.setenv("COCAUTO_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("COC_BATTLE_ARCHIVE_DIR", str(tmp_path / "战斗档案"))
    隔.重置内存状态()
    库 = 任务数据库(str(tmp_path / "库.db"))
    现在 = time.time()
    隔.按标签绑定(甲标, "甲号", 数据库=库, 现在=现在 - 3600)
    隔.绑定当前账号标签(甲标, 16)
    库.更新状态(今日统计.状态类型, {"按日": {今日统计.今天(现在): {"场次": 7, "胜": 5}}})
    隔.按标签绑定(乙标, "乙号", 数据库=库, 现在=现在 - 1800)
    隔.绑定当前账号标签(乙标, 19)
    yield NS(库=库, 现在=现在, 乙=隔.当前激活槽键(), 根=tmp_path)
    隔.重置内存状态()


def _写日志(库, 时, 文):
    with 库._获取连接() as 连:
        连.execute("INSERT INTO 任务日志 (日志内容, 记录时间, 下次超时) VALUES (?, ?, ?)", (文, 时, 时))
        连.commit()


def _打两边(景):
    for 秒, 结果, 金 in ((3000, "胜利", 100), (2400, "失败", 200), (600, "胜利", 3000)):
        _写日志(景.库, 景.现在 - 秒, f"战斗结果：{结果}；星数：1；摧毁率：60%")
        _写日志(景.库, 景.现在 - 秒 + 1, f"本场资源净变化：金币 +{金}，圣水 +0，黑油 +0")


def test_时段记下谁在跑_假号那段算回真号(两个号):
    归 = 隔.归属()
    assert (归(两个号.现在 - 3000), 归(两个号.现在 - 60)) == ("default", 两个号.乙)
    索 = {"时段": [[0.0, "default"], [50.0, "假"]], "槽位表": {}}
    隔._开时段(索, "假", "default", 60.0, 丢旧槽=True)
    assert {谁 for _, 谁 in 索["时段"]} == {"default"}


def test_旧版没记时段_用到达时间补(两个号):
    索 = 隔.读取索引()
    索.pop("时段")
    隔.保存索引(索)
    归 = 隔.归属()
    assert (归(两个号.现在 - 3000), 归(两个号.现在 - 60)) == ("default", 两个号.乙)


def test_战报按号拆_加起来等于全部(两个号):
    _打两边(两个号)
    起 = 两个号.现在 - 7200

    def 数(账号):
        服 = 战报服务(两个号.库, 账号)
        战, 得, _ = 服._解析日志(服._读取原始数据(起, 两个号.现在)[0])
        return len(战), sum(项.金币 for 项 in 得)

    assert 数("default") == (2, 300) and 数(两个号.乙) == (1, 3000) and 数(None) == (3, 3300)


def test_早报两个号都跑过才拆开写_不写名字(两个号):
    _打两边(两个号)
    服 = 战报服务(两个号.库)
    战, 得, _ = 服._解析日志(服._读取原始数据(两个号.现在 - 7200, 两个号.现在)[0])
    行 = 过夜早报.各号战绩(战, 得, 两个号.现在 - 7200, 两个号.现在)
    文 = "\n".join(行)
    assert len(行) == 2 and "16 本的号" in 文 and "19 本的号" in 文 and "2 场（胜率 50.0%）" in 文
    assert "甲号" not in 文 and "乙号" not in 文
    assert 过夜早报.各号战绩(战[:2], [], 两个号.现在 - 7200, 两个号.现在) == []


def test_参谋只看现在这个号的日志(两个号):
    _打两边(两个号)
    assert len(灵活参谋._新日志(两个号.库, 两个号.现在 - 7200)) == 2


def test_看另一个号_读它离开时存下的(两个号):
    控 = NS(数据库=两个号.库, 今日概况=lambda: NS(今日="实时"))
    看 = 看哪个号(控)
    assert [键 for 键, _ in 看.选项()] == ["", "default"] and "（正在跑）" in 看.选项()[0][1]
    assert 看.是当前 and 看.今日() == "实时" and 看.库() is 两个号.库 and 看.档案目录() is None
    看.选了 = "default"
    assert not 看.是当前 and isinstance(看.库(), 快照库) and (看.今日().场次, 看.今日().胜) == (7, 5)
    assert 看.只算这个号 == "default" and 看.档案目录().parts[-2:] == ("数据集", "账号档案")
    assert 配兵探索.当前账号标签(看.库()) == 甲标
    隔.按标签绑定(甲标, "甲号", 数据库=两个号.库, 现在=两个号.现在)
    assert 看.是当前 and 看.选了 == ""      # 换回来了，接着跟着正在跑的号


def test_回放和战绩按号分(两个号):
    目录 = 两个号.根 / "战斗档案"
    目录.mkdir()
    (目录 / "战斗档案.jsonl").write_text("\n".join(json.dumps(项) for 项 in (
        {"时间": 1, "星数": 1}, {"时间": 2, "星数": 3, "账号": 两个号.乙})), encoding="utf-8")
    看 = 看哪个号(NS(数据库=两个号.库))
    assert [项["时间"] for 项 in 看.战斗()] == [2]
    看.选了 = "default"
    assert [项["时间"] for 项 in 看.战斗()] == [1]


def test_没读档案前打的几场_读到档案后接着算(monkeypatch):
    存 = {}
    monkeypatch.setattr(配兵探索.日常公共, "读取任务记录", lambda *_: dict(存))
    monkeypatch.setattr(配兵探索.日常公共, "写入任务记录", lambda _库, _键, 记录: 存.update(记录))
    库 = NS(更新状态=lambda *_: None)
    monkeypatch.setattr(配兵探索.账号档案, "读取最新", lambda *_: None)
    配兵探索.保存探索状态(库, {"主世界": {"场": 3}})
    monkeypatch.setattr(配兵探索.账号档案, "读取最新", lambda *_: NS(标签=甲标))
    assert 配兵探索.读取探索状态(库) == {"主世界": {"场": 3}}
    配兵探索.保存探索状态(库, {"主世界": {"场": 4}})
    assert list(存["账号"]) == [甲标]


def test_下拉只有多个号才显示_换号了跟着变(两个号):
    app = QApplication.instance() or QApplication([])
    from 界面.账号卡片 import 看号下拉

    变 = []
    看 = 看哪个号(NS(数据库=两个号.库))
    框 = 看号下拉(看, lambda: 变.append(看.键))
    assert not 框.isHidden() and 框.count() == 2 and "19 本" in 框.currentText()
    框.setCurrentIndex(1)
    assert 变 == ["default"] and "16 本" in 框.currentText()
    框.setCurrentIndex(0)
    隔.按标签绑定(甲标, "甲号", 数据库=两个号.库, 现在=两个号.现在)
    assert 框.更新() and "16 本" in 框.currentText() and "（正在跑）" in 框.currentText()
    assert not 框.更新()
    app.processEvents()
