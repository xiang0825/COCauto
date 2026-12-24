"""rc308 后续。只用临时数据库、虚拟时钟和模拟页面。"""
from types import SimpleNamespace as NS
from unittest.mock import Mock
import time

import pytest

from 任务流程.日常 import 每日领取 as 领, 日常公共 as 公, 奖章换药水 as 换, 面板工具
from 应用.战报服务 import 战报服务
from 应用.过夜早报 import 生成过夜早报
from 应用.挂机体检 import 统计
from 数据库.任务数据库 import 任务数据库
from 数据库.日志轮转 import 停止后导出并清空
from 模块 import 停摆检查, 托管决策脑 as 脑, 托管巡检日志, 账号模式


@pytest.fixture
def 环境(tmp_path, monkeypatch):
    库 = 任务数据库(文件路径=str(tmp_path / "临时.db"))
    ctx = NS(数据库=库, 设置=NS(是否自动使用其他零食=True),
             账号模式=账号模式.新手号, _托管巡检根目录=tmp_path,
             置脚本状态=Mock(), 脚本延时=Mock(), 点击已确认安全按钮=Mock(return_value=True))
    monkeypatch.setattr(领, "_截图", lambda *_: None)
    monkeypatch.setattr(领, "_是主世界主页", lambda *_: True)
    monkeypatch.setattr(领, "_拖回原位", Mock())
    monkeypatch.setattr(领, "关到主页", lambda *_: True)
    monkeypatch.setattr(面板工具, "关到主页", lambda *_: True)
    monkeypatch.setattr(托管巡检日志, "记录巡检事件", Mock())
    from 模块 import 部落战倒计时
    from 任务流程.日常 import 部落战
    monkeypatch.setattr(部落战倒计时, "更新", Mock())
    monkeypatch.setattr(部落战, "看地图", Mock())
    return ctx


def test_旧账本不能挡住兑换后首次检查(环境, monkeypatch, tmp_path):
    环境.设置.是否自动奖章换药水 = True
    环境.设置.突袭奖章援军预留 = 0
    脑.记录事项执行("magic_potions", "成功", 下次间隔秒=36000, 根目录=tmp_path)
    领._记(环境, "magic_potions", 36000)
    货架 = [("每周精选", (400, 60)), ("突袭奖章", (110, 210)),
           ("研究药水", (310, 170)), ("1/3", (310, 203)), ("228", (110, 540))]
    monkeypatch.setattr(面板工具, "打开入口", lambda *_: True)
    monkeypatch.setattr(面板工具, "读页面", Mock(side_effect=[(None, 货架)]*5 + [(None, [("28", (110, 540))])]))
    monkeypatch.setattr(换, "确认窗价格", lambda *_: 200)
    def 用(ctx):
        领._记(ctx, "magic_potions", 3600)
        return True
    复查 = Mock(side_effect=用)
    monkeypatch.setattr(领, "_用加速药水", 复查)
    领.顺手做一遍(环境, 记录巡检=True)
    assert 公.读取任务记录(环境.数据库, "medal_potion")["上次"].startswith("换了 1 瓶")
    复查.assert_called_once()
    领.顺手做一遍(环境, 记录巡检=True)
    复查.assert_called_once()


def test_动作异常也应累计至停摆阈值(环境, monkeypatch, tmp_path):
    monkeypatch.setattr(领, "_用加速药水", Mock(side_effect=RuntimeError("识别异常")))
    for _ in range(5):
        公.写入任务记录(环境.数据库, "magic_potions", {"下次检查时间": 0})
        assert 领.顺手做一遍(环境, 记录巡检=True) == 0
    结果 = 停摆检查.查一遍(环境)
    assert len(结果) == 1 and 结果[0]["原因"].startswith("连续失败 5 次")


@pytest.mark.parametrize("输入", ["对象", "路径", "字符串"])
def test_停摆摘要按查询时间读取(环境, tmp_path, 输入):
    t = 2_000_000_000
    公.写入任务记录(环境.数据库, "stall_check", {"时间": t, "名单": [{"名称":"宝库", "原因":"连续失败 5 次"}]})
    路径 = tmp_path / "临时.db"
    源 = {"对象": 环境.数据库, "路径": 路径, "字符串": str(路径)}[输入]
    for 秒, 应显示 in [(1, True), (7200, False), (-1, False)]:
        assert ("宝库" in 战报服务(源).生成战报(当前时间=t+秒).昨晚体检) == 应显示
        assert ("宝库" in 生成过夜早报(源, 现在=t+秒).体检) == 应显示


@pytest.mark.parametrize("活动", ["夜世界战绩：本次 2★ 55%", "夜世界满仓刷墙已成功升级第 1 块城墙"])
def test_夜世界实际进展不算空转(活动):
    日志 = [(t, 活动 if t % 600 == 0 else "检查进度") for t in range(0, 3601, 300)]
    结果 = 统计(日志, 结束=3601)
    assert not 结果["空转"] and 结果["场次"] == 0


def test_待命重启和刷墙轮转前后一致(环境, tmp_path):
    现在 = time.time()
    路径 = tmp_path / "临时.db"
    with 环境.数据库._获取连接() as conn:
        for i, 文 in enumerate([
            "任务已进入安全待命：暂停所有游戏输入", "安全待命已达总时长上限180秒；尝试一次安全拉起游戏应用",
            "安全待命超时：尝试一次安全重启游戏应用", "安全待命超时重启游戏已完成",
            "夜世界满仓刷墙已成功升级第 1 块城墙", "城墙升级已提交：位置",
            "页面恢复失败，已停止后续任务",
        ]):
            conn.execute("INSERT INTO 任务日志 (机器人标志,日志内容,记录时间,下次超时) VALUES ('t',?,?,0)",
                         (文, 现在-100+i))
        conn.commit()
    for 轮 in range(2):
        if 轮:
            停止后导出并清空(路径)
        报 = 生成过夜早报(路径, 现在=现在)
        assert (报.过夜看板["待命次数"], 报.重启次数, 报.停机次数) == (1, 1, 1)
        assert 报.刷墙["主世界"] == 报.刷墙["夜世界"] == 1


@pytest.mark.parametrize("拒绝", ["商品", "确认", "无余额", "零价"])
def test_兑换受阻不得写成已换满或唤醒用药(环境, monkeypatch, 拒绝):
    环境.设置.突袭奖章援军预留 = 0
    货架 = [("每周精选", (400, 60)), ("突袭奖章", (110, 210)),
           ("研究药水", (310, 170)), ("1/3", (310, 203))]
    if 拒绝 != "无余额":
        货架.append(("228", (110, 540)))
    monkeypatch.setattr(面板工具, "打开入口", lambda *_: True)
    monkeypatch.setattr(面板工具, "读页面", Mock(return_value=(None, 货架)))
    monkeypatch.setattr(换, "确认窗价格", lambda *_: 0 if 拒绝 == "零价" else 200)
    环境.点击已确认安全按钮.side_effect = lambda x, y: (x,y) != {"商品": (310,255), "确认": 换.确认按钮坐标}.get(拒绝)
    assert 换.换药水(环境) is False
    assert not 公.读取任务记录(环境.数据库, "magic_potions")
    assert not 公.读取任务记录(环境.数据库, "medal_potion")
    if 拒绝 in ("零价", "无余额", "商品"):
        assert 换.确认按钮坐标 not in [c.args for c in 环境.点击已确认安全按钮.call_args_list]


@pytest.mark.parametrize("库存", ["4/3", "1/0", "3/5"])
def test_库存异常不能选中研究药水(库存):
    assert 换.找货([("研究药水", (300,170)), (库存, (300,201))], "研究药水") is None


def test_停摆摘要读不到文件不创建(tmp_path):
    文件 = tmp_path / "不存在.db"
    assert not 停摆检查.读库摘要(文件)
    assert not 文件.exists()


def test_余额与库存多框冲突():
    assert 换.余额([("228", (110,540)), ("28", (140,540))]) is None
    assert 换.找货([("研究药水", (300,170)), ("1/3", (300,201)), ("0/3", (320,200))], "研究药水") is None


def test_保持不闲失败读取实际退避记录且保留退避(环境):
    from 模块 import 托管守护

    现在 = time.time()
    环境.设置 = NS(是否保持实验室工人不闲=True)
    自救 = {}
    for i in range(5):
        托管守护.记录任务失败(自救, "keep_busy", 原因="工人段页面不可信", 现在=现在-30+i)
    公.写入任务记录(环境.数据库, "keep_busy", {"上次检查": 现在-600, "托管自救": 自救})
    结果 = 停摆检查.查一遍(环境, 现在)
    assert len(结果) == 1 and 结果[0]["原因"].startswith("连续失败 5 次")
    assert 公.读取任务记录(环境.数据库, "keep_busy")["托管自救"] == 自救
    托管守护.记录任务成功(自救, "keep_busy")
    公.写入任务记录(环境.数据库, "keep_busy", {"上次检查": 现在+1200, "托管自救": 自救})
    assert 停摆检查.查一遍(环境, 现在+1300) == []


def test_一条损坏账本不能吞掉其他停摆提醒(环境):
    账本 = {"事项账本": {
        "treasury": {"下次计划时间戳": "损坏"},
        "magic_potions": {"连续失败次数": 5},
    }}
    环境.设置.是否自动收宝库 = True
    名单 = 停摆检查.找停摆(账本, {}, 环境.设置, 环境.账号模式, 现在=100000, 开机=100000)
    assert [项["键"] for 项 in 名单] == ["magic_potions"]


def test_长期退避次数不溢出():
    from 模块 import 托管守护

    状态 = {"任务失败": {"keep_busy": {"失败次数": 1030}}}
    结果 = 托管守护.记录任务失败(状态, "keep_busy", 最大冷却秒=1800)
    assert 结果["冷却秒"] == 1800 and 结果["失败次数"] == 1031


@pytest.mark.parametrize("状态", ["跳过(冷却中)", "跳过(模式禁止)", "异常"])
def test_夜世界未执行不能伪装成检查或清除失败(环境, monkeypatch, tmp_path, 状态):
    from 任务流程.夜世界 import 夜世界发育
    from 线程.自动化机器人 import 自动化机器人
    from threading import Event

    环境.设置.是否夜世界自动发育 = True
    机器人 = NS(设置=环境.设置, 停止事件=Event())
    键们 = ("night_develop_upgrade", "night_lab_research")
    for 键 in 键们:
        脑.记录事项执行(键, "失败", 根目录=tmp_path, 现在=10000)

    def 模拟(字段):
        def 执行(**kwargs):
            if 状态 == "异常":
                raise RuntimeError("未能识别")
            setattr(环境, 字段, {"状态": 状态})
            return False
        return 执行

    发育 = NS(尝试免费钟楼加速=lambda: False,
             执行夜世界研究=模拟("_最近夜世界研究结果"), 执行夜世界升级=模拟("_最近夜世界升级结果"))
    monkeypatch.setattr(夜世界发育, "夜世界发育任务", lambda _: 发育)
    assert not 自动化机器人._执行夜世界内政与发育(机器人, 环境)
    账本 = 脑.读取档案(tmp_path)["事项账本"]
    for 键 in 键们:
        if 状态 == "异常":
            assert 账本[键]["连续失败次数"] == 2
        else:
            assert 账本[键]["上次执行时间戳"] == 10000 and 账本[键]["连续失败次数"] == 1


def test_巡检复盘过滤冷却并隐藏原文(tmp_path):
    import json
    from 应用.挂机体检 import 巡检复盘

    文件 = tmp_path / "巡检记录.jsonl"
    行 = [
        {"时间戳": t, "任务键": "equipment_upgrade", "状态": 状态,
         "原因": 原因 + " #SECRET", "截图路径": "/Users/private"}
        for t, 状态, 原因 in [
            (99, "失败", ""), (100, "成功", "主页未定位到可升入口"),
            (101, "成功", "装备已升级"), (104, "跳过(冷却中)", "失败退避"),
            (105, "未命中或失败", ""), (106, "异常", ""), (107, "资源不足", ""),
            (110, "失败", ""),
        ]
    ]
    文件.write_text("坏行\n" + "\n".join(json.dumps(x) for x in 行), encoding="utf8")
    assert 巡检复盘(文件, 100, 110) == [
        {"名称": "装备升级", "失败或未运行": 2, "成功待核实": 1, "检查成功": 1}
    ]


def test_早报与体检使用同账号巡检文件(tmp_path, monkeypatch, capsys):
    import sys
    import json
    from scripts.挂机体检 import main

    位置 = tmp_path / "数据库" / "任务系统.db"
    位置.parent.mkdir()
    任务数据库(str(位置))
    路径 = tmp_path / "托管巡检" / "巡检记录.jsonl"
    路径.parent.mkdir()
    现在 = time.time()
    路径.write_text(json.dumps({"任务键": "medal_potion", "时间戳": 现在-30, "状态":"成功",
                               "原因":"没翻到研究药水 #SECRET"}), encoding="utf8")
    文 = 生成过夜早报(位置, 现在=现在).生成Markdown()
    assert "奖章换药水" in 文 and "1 条标记成功但需核实" in 文 and "#SECRET" not in 文
    monkeypatch.setattr(sys, "argv", ["体检", "--db", str(位置), "--json"])
    main()
    结果 = json.loads(capsys.readouterr().out)
    assert 结果["巡检复盘"][0]["成功待核实"] == 1
    其他 = tmp_path / "其他账号" / "数据库" / "任务系统.db"
    assert "奖章换药水" not in 生成过夜早报(其他, 现在=现在).生成Markdown()


def test_正常重启两次不去重(环境):
    现在 = time.time()
    with 环境.数据库._获取连接() as conn:
        for i in (10, 11):
            conn.execute("INSERT INTO 任务日志 (机器人标志,日志内容,记录时间,下次超时) VALUES ('t',?,?,0)",
                         ("安全待命超时：尝试一次安全重启游戏应用", 现在-i))
        conn.commit()
    assert 生成过夜早报(环境.数据库, 现在=现在).重启次数 == 2


def test_夜世界研究成功后停止不再派工(环境, monkeypatch, tmp_path):
    from 任务流程.夜世界 import 夜世界发育
    from 线程.自动化机器人 import 自动化机器人
    from threading import Event

    环境.设置.是否夜世界自动发育 = True
    机器人 = NS(设置=环境.设置, 停止事件=Event())

    def 研究(强制):
        assert 强制 is True
        环境._最近夜世界研究结果 = {"状态": "成功", "原因": "已提交研究"}
        机器人.停止事件.set()
        return True

    发育 = NS(尝试免费钟楼加速=lambda: False, 执行夜世界研究=研究, 执行夜世界升级=Mock())
    monkeypatch.setattr(夜世界发育, "夜世界发育任务", lambda _: 发育)
    assert 自动化机器人._执行夜世界内政与发育(机器人, 环境, 强制升级研究=True)
    发育.执行夜世界升级.assert_not_called()
    账本 = 脑.读取档案(tmp_path)["事项账本"]
    assert 账本["night_lab_research"]["上次结果"] == "成功"
    assert "night_develop_upgrade" not in 账本


def test_关掉用药开关仍不执行(环境, monkeypatch):
    环境.设置.是否自动使用其他零食 = False
    公.写入任务记录(环境.数据库, "magic_potions", {"下次检查时间": 0, "马上做": True})
    用药 = Mock()
    monkeypatch.setattr(领, "_用加速药水", 用药)
    领.顺手做一遍(环境, 记录巡检=True)
    用药.assert_not_called()
