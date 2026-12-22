"""24 小时无人值守账号托管（模式持久化、G1/G2/G3 守护、keep_busy 自救、定期重识、隔离启动器）测试。"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from scripts import 托管运行
from 任务流程.日常 import 日常公共
from 任务流程.日常.保持不闲 import 保持不闲任务, 任务键 as 不闲任务键
from 工具包 import 运行路径
from 数据库.任务数据库 import 任务数据库
from 模块 import 托管守护, 账号接管, 账号档案, 账号模式
from 线程.自动化机器人 import 自动化机器人


def _构造导出JSON(*, 本: int = 16, 夜本: int = 5, 工人总数: int = 5, 忙工人: int = 5, 升级剩秒: int = 3600, 时间: int = 1_760_000_000) -> str:
    建筑们 = [
        {"data": 1000001, "lvl": 本},
        {"data": 1000015, "lvl": 1, "cnt": 工人总数},
        {"data": 1000007, "lvl": 14},  # 实验室
        {"data": 1000005, "lvl": 16, "cnt": 4},  # 储金罐
        {"data": 1000003, "lvl": 16, "cnt": 4},  # 圣水瓶
        {"data": 1000024, "lvl": 10, "cnt": 1},  # 暗黑重油罐
        {"data": 1000000, "lvl": 11, "cnt": 4},  # 兵营
    ]
    for 序 in range(忙工人):
        建筑们.append({"data": 1000008, "lvl": 9, "timer": 升级剩秒 + 序 * 600})
    if 工人总数 >= 6:
        建筑们.append({"data": 1000064, "lvl": 1})
    数据 = {
        "tag": "#TESTALT24H",
        "timestamp": 时间,
        "buildings": 建筑们,
        "buildings2": [{"data": 1000034, "lvl": 夜本}],
        "units": [
            {"data": 4000059, "lvl": 7},  # 雷龙
            {"data": 4000005, "lvl": 11},  # 气球
            {"data": 4000008, "lvl": 8},  # 飞龙
        ],
        "spells": [
            {"data": 26000000, "lvl": 11},  # 雷电
            {"data": 26000002, "lvl": 6},   # 狂暴
            {"data": 26000005, "lvl": 2},   # 冰冻
        ],
        "heroes": [
            {"data": 28000000, "lvl": 26},  # 蛮王
            {"data": 28000001, "lvl": 24},  # 女王
            {"data": 28000002, "lvl": 17},  # 咏王
            {"data": 28000004, "lvl": 14},  # 闰土
        ],
    }
    return json.dumps(数据, ensure_ascii=False)


# ---------------------------------------------------------------- 1. 模式持久化与隔离路径

def test_数据库账号模式持久化与非法值回退大号(tmp_path):
    import queue
    from 任务流程.基础任务框架 import 任务上下文

    库 = 任务数据库(文件路径=str(tmp_path / "alt.db"))
    默认 = 库.获取设置()
    assert 默认.账号模式 == 账号模式.大号

    默认.账号模式 = 账号模式.新手号
    库.保存设置(默认)
    重读 = 库.获取设置()
    assert 重读.账号模式 == 账号模式.新手号

    # 真实任务上下文自动从数据库锁定新手号模式
    上下文 = 任务上下文(
        数据库=库,
        消息队列=queue.Queue(),
        继续事件=threading.Event(),
        停止事件=threading.Event(),
        op=SimpleNamespace(),
        设备=SimpleNamespace(),
        键盘=SimpleNamespace(),
        鼠标=SimpleNamespace(),
        置脚本状态=lambda *_a, **_kw: None,
    )
    assert 上下文.账号模式 == 账号模式.新手号
    assert 上下文.允许派工人() is True

    # 非法/旧配置必须回退为大号，永不误解锁
    重读.账号模式 = "未知模式"
    库.保存设置(重读)
    再读 = 库.获取设置()
    assert 再读.账号模式 == 账号模式.大号


def test_运行路径显式隔离根目录和账号标识(tmp_path, monkeypatch):
    monkeypatch.setenv(运行路径.数据根目录环境变量, str(tmp_path))
    monkeypatch.setenv(运行路径.账号标识环境变量, "alt16")
    子路径 = 运行路径.解析数据子路径("数据集", "账号档案")
    assert 子路径 == tmp_path / "账号" / "alt16" / "数据集" / "账号档案"

    monkeypatch.delenv(运行路径.数据根目录环境变量)
    无根子路径 = 运行路径.解析数据子路径("数据集", "账号档案", 默认基准=tmp_path)
    assert 无根子路径 == tmp_path / "账号" / "alt16" / "数据集" / "账号档案"


# ---------------------------------------------------------------- 2. G2 卡住自救状态机

def test_G2_目标失败冷却跳过与到期恢复():
    状态: dict = {}
    t0 = 10_000.0
    次1 = 托管守护.记录目标失败(状态, "冰冻法术", 原因="未找到", 现在=t0)
    assert not 次1["已冷却"]
    可试1, 跳过1 = 托管守护.过滤冷却目标(["冰冻法术", "飞龙"], 状态, 现在=t0 + 10)
    assert 可试1 == ["冰冻法术", "飞龙"] and 跳过1 == []

    次2 = 托管守护.记录目标失败(状态, "冰冻法术", 原因="未找到", 现在=t0 + 20)
    assert 次2["已冷却"]
    可试2, 跳过2 = 托管守护.过滤冷却目标(["冰冻法术", "飞龙"], 状态, 现在=t0 + 30)
    assert 可试2 == ["飞龙"] and 跳过2 == ["冰冻法术"]

    # 冷却到期后自动恢复可试
    可试3, 跳过3 = 托管守护.过滤冷却目标(["冰冻法术", "飞龙"], 状态, 现在=t0 + 20 + 托管守护.默认目标冷却秒 + 1)
    assert 可试3 == ["冰冻法术", "飞龙"] and 跳过3 == []

    # 成功后清空历史计数
    托管守护.记录目标成功(状态, "冰冻法术")
    次新 = 托管守护.记录目标失败(状态, "冰冻法术", 原因="偶发", 现在=t0 + 20000)
    assert 次新["失败次数"] == 1 and not 次新["已冷却"]


def test_G2_任务连续失败指数退避并封顶():
    状态: dict = {}
    t0 = 50_000.0
    for 步 in range(2):
        结果 = 托管守护.记录任务失败(状态, "keep_busy", 原因="异常", 现在=t0 + 步)
        assert not 结果["已冷却"]
    第3次 = 托管守护.记录任务失败(状态, "keep_busy", 原因="异常", 现在=t0 + 10)
    assert 第3次["已冷却"] and 第3次["冷却秒"] == 1800.0
    第4次 = 托管守护.记录任务失败(状态, "keep_busy", 原因="异常", 现在=t0 + 20)
    assert 第4次["冷却秒"] == 3600.0
    第5次 = 托管守护.记录任务失败(状态, "keep_busy", 原因="异常", 现在=t0 + 30)
    assert 第5次["冷却秒"] == 7200.0
    第6次 = 托管守护.记录任务失败(状态, "keep_busy", 原因="异常", 现在=t0 + 40)
    assert 第6次["冷却秒"] == 7200.0  # 封顶 2 小时
    assert 托管守护.任务冷却剩余秒(状态, "keep_busy", 现在=t0 + 50) > 7000

    托管守护.记录任务成功(状态, "keep_busy")
    assert 托管守护.任务冷却剩余秒(状态, "keep_busy", 现在=t0 + 60) == 0.0


# ---------------------------------------------------------------- 3. G3 节律与防空跑

def test_G3_定期重识仅托管模式开启且6小时触发():
    t0 = 100_000.0
    assert 托管守护.需要刷新账号档案(账号模式.大号, 0.0, 现在=t0) is False
    assert 托管守护.需要刷新账号档案(账号模式.大号, 0.0, 现在=t0, 档案时间=0.0) is True      # 没有档案，补一份
    assert 托管守护.需要刷新账号档案(账号模式.大号, 0.0, 现在=t0, 档案时间=t0 - 3600) is False
    assert 托管守护.需要刷新账号档案(账号模式.大号, t0 - 3600, 现在=t0, 档案时间=0.0) is False      # 刚试过没读到，别一直试
    assert 托管守护.需要刷新账号档案(账号模式.新手号, t0 - 3600, 现在=t0) is False
    assert 托管守护.需要刷新账号档案(账号模式.新手号, t0 - 6 * 3600, 现在=t0) is True


def test_G3_满仓防空跑区分缺第六工人与六工人满仓休眠():
    现在 = 1_760_000_100.0
    档5工 = 账号档案.解析(_构造导出JSON(本=16, 夜本=5, 工人总数=5, 忙工人=5, 升级剩秒=1500, 时间=int(现在)))
    容量 = 账号接管.估算仓库容量(档5工)
    assert 容量["金币"] >= 20_000_000
    满仓资源 = {"金币": int(容量["金币"] * 0.95), "圣水": int(容量["圣水"] * 0.96), "暗黑重油": 200_000}

    计划5 = 账号接管.生成接管计划(档5工, 模式=账号模式.新手号, 当前资源=满仓资源, 仓库容量=容量, 现在=现在)
    节律5 = 托管守护.下次托管节律(计划=计划5, 档=档5工, 当前资源=满仓资源, 仓库容量=容量, 上次识别时间=现在, 现在=现在)
    assert 节律5["动作"] == "优先打夜世界"
    assert 节律5["主世界双满且无工人"] is True

    # 已有第 6 工人（夜本 9 + 小博木屋）且 6/6 全忙 + 满仓 → 精准休眠对齐最快完工
    档6工 = 账号档案.解析(_构造导出JSON(本=16, 夜本=9, 工人总数=5, 忙工人=6, 升级剩秒=900, 时间=int(现在)))
    # 5 建筑工人小屋 + 1 小博木屋 = 6 工人
    档6工.条目.append(账号档案.条目(1000064, "小博木屋", "建筑", "主世界", 1, 1, 1, None))
    计划6 = 账号接管.生成接管计划(档6工, 模式=账号模式.新手号, 当前资源=满仓资源, 仓库容量=容量, 现在=现在)
    节律6 = 托管守护.下次托管节律(计划=计划6, 档=档6工, 当前资源=满仓资源, 仓库容量=容量, 上次识别时间=现在, 现在=现在)
    assert 节律6["动作"] == "满仓休眠"
    assert 600 <= 节律6["等待秒"] <= 900


# ---------------------------------------------------------------- 4. G1 每日托管日报

def test_G1_托管日报汇总升级战绩宝石异常与自救跳过():
    旧 = 账号档案.解析(_构造导出JSON(本=16, 工人总数=5, 忙工人=0, 时间=1_760_000_000))
    新 = 账号档案.解析(_构造导出JSON(本=16, 工人总数=5, 忙工人=0, 时间=1_760_086_400))
    # 模拟冰冻法术升 1 级
    for 项 in 新.条目:
        if 项.名称 == "冰冻法术":
            项.等级 += 1
    战斗们 = [
        {"星数": 2, "摧毁率": 68, "排位杯数": 20},
        {"星数": 3, "摧毁率": 100, "排位杯数": 40},
        {"星数": 2, "摧毁率": 55, "排位杯数": 16},
    ]
    日报 = 托管守护.生成托管日报(
        旧,
        新,
        战斗们,
        停机次数=2,
        卡住跳过=["冰冻法术"],
        宝石花费记录=[{"实际花费": 500, "核对一致": False}],
        当前宝石=40,
        现在=1_760_086_400,
    )
    文本 = 托管守护.格式化托管日报(日报)
    assert 日报["宝石花费"] == 500
    assert 日报["宝石异常数"] == 1
    assert any("冰冻法术 +1 级" in 项 for 项 in 日报["升级进展"])
    assert "24h 托管日报" in 文本
    assert "冰冻法术" in 文本
    assert "宝石花费核对异常" in 文本


# ---------------------------------------------------------------- 5. 保持不闲 G2 联动 + 调度器定期重识

class _假面板:
    def __init__(self, 上下文):
        self.上下文 = 上下文

    def 执行(self):
        return True


class _假确认成功:
    def __init__(self, 上下文):
        self.上下文 = 上下文

    def 执行(self):
        return True


class _假目标失败表:
    尝试日志: list[str] = []
    失败集合: set[str] = set()

    def __init__(self, 上下文, 目标):
        self.上下文 = 上下文
        self.目标 = 目标
        self.失败原因 = None

    def 执行(self):
        self.尝试日志.append(self.目标)
        if self.目标 in self.失败集合:
            self.失败原因 = "未找到"
            return False
        return True


def _假上下文(数据库, 模式: str, 研究列表: list[str]):
    日志: list[str] = []
    设置 = 数据库.获取设置()
    设置.账号模式 = 模式
    设置.不闲研究优先级 = list(研究列表)
    设置.不闲建筑优先级 = []
    设置.不闲建筑使用建议兜底 = False
    return SimpleNamespace(
        数据库=数据库,
        设置=设置,
        账号模式=模式,
        停止事件=threading.Event(),
        页面恢复失败=False,
        置脚本状态=lambda 文本, *_a, **_kw: 日志.append(文本),
        请求任务计划等待=lambda *_a, **_kw: None,
        _日志=日志,
    )


def test_保持不闲托管模式连续失败跳过冷却_大号不介入(tmp_path):
    # 托管模式：冰冻法术失败 2 次后进入 2h 冷却，第 3 轮不再尝试冰冻法术
    库1 = 任务数据库(文件路径=str(tmp_path / "host.db"))
    上下文1 = _假上下文(库1, 账号模式.新手号, ["冰冻法术", "飞龙"])
    _假目标失败表.尝试日志 = []
    _假目标失败表.失败集合 = {"冰冻法术", "飞龙"}

    任务1 = 保持不闲任务(上下文1)
    任务1.研究面板任务类 = _假面板
    任务1.目标任务类 = _假目标失败表
    任务1.确认任务类 = _假确认成功

    assert 任务1.执行研究段() is True
    assert 任务1.执行研究段() is True  # 第 2 次失败触发冷却
    _假目标失败表.尝试日志.clear()
    _假目标失败表.失败集合 = {"冰冻法术"}
    # 把飞龙的冷却清掉，保留冰冻法术冷却，验证第 3 轮直接跳过冰冻法术去研究飞龙
    记录 = 日常公共.读取任务记录(库1, 不闲任务键)
    托管守护.记录目标成功(记录["托管自救"], "飞龙")
    日常公共.写入任务记录(库1, 不闲任务键, 记录)

    assert 任务1.执行研究段() is True
    assert _假目标失败表.尝试日志 == ["飞龙"]
    assert 任务1.本轮已提交研究 == "飞龙"

    # 大号模式：绝不写托管自救冷却，每轮都如实按手工顺序尝试
    库2 = 任务数据库(文件路径=str(tmp_path / "main.db"))
    上下文2 = _假上下文(库2, 账号模式.大号, ["冰冻法术", "飞龙"])
    _假目标失败表.尝试日志 = []
    _假目标失败表.失败集合 = {"冰冻法术", "飞龙"}
    任务2 = 保持不闲任务(上下文2)
    任务2.研究面板任务类 = _假面板
    任务2.目标任务类 = _假目标失败表
    任务2.确认任务类 = _假确认成功
    任务2.执行研究段()
    任务2.执行研究段()
    记录2 = 日常公共.读取任务记录(库2, 不闲任务键)
    assert "托管自救" not in 记录2


def test_调度器保持不闲_托管定期重识与3次失败退避(tmp_path):
    库 = 任务数据库(文件路径=str(tmp_path / "sched.db"))
    机器人 = object.__new__(自动化机器人)
    机器人.数据库 = 库
    机器人.停止事件 = threading.Event()
    机器人._日常任务前确认主世界 = lambda *_a, **_kw: True

    上下文 = _假上下文(库, 账号模式.新手号, [])
    刷新次数 = {"n": 0}

    def _假更新(ctx):
        刷新次数["n"] += 1
        return True

    # 第一次进入（上次刷新=0）触发定期刷新；同小时再进入不再重复刷新
    with patch("任务流程.日常.更新账号档案.尝试更新账号档案", side_effect=_假更新), \
         patch.object(保持不闲任务, "执行研究段", return_value=True), \
         patch.object(保持不闲任务, "执行工人段", return_value=True), \
         patch.object(保持不闲任务, "冷却中", return_value=False):
        assert 机器人._执行保持不闲计划(上下文, None) is True
        assert 刷新次数["n"] == 1
        assert 机器人._执行保持不闲计划(上下文, None) is True
        assert 刷新次数["n"] == 1

    # 连续 3 次失败后进入退避冷却，第 4 次安全返回 True 不再阻塞打鱼
    with patch.object(保持不闲任务, "执行研究段", return_value=False), \
         patch.object(保持不闲任务, "冷却中", return_value=False):
        assert 机器人._执行保持不闲计划(上下文, None) is False
        assert 机器人._执行保持不闲计划(上下文, None) is False
        assert 机器人._执行保持不闲计划(上下文, None) is False
        # 第 4 次已被任务级退避拦截，直接放行返回 True
        assert 机器人._执行保持不闲计划(上下文, None) is True
        assert any("退避冷却中" in 文 for 文 in 上下文._日志)


def test_调度器保持不闲_大号模式永不自动重识(tmp_path):
    库 = 任务数据库(文件路径=str(tmp_path / "main_sched.db"))
    机器人 = object.__new__(自动化机器人)
    机器人.数据库 = 库
    机器人.停止事件 = threading.Event()
    机器人._日常任务前确认主世界 = lambda *_a, **_kw: True

    上下文 = _假上下文(库, 账号模式.大号, [])
    刷新次数 = {"n": 0}
    with patch("任务流程.日常.更新账号档案.尝试更新账号档案", side_effect=lambda _c: 刷新次数.__setitem__("n", 99)), \
         patch.object(保持不闲任务, "执行研究段", return_value=True), \
         patch.object(保持不闲任务, "执行工人段", return_value=True), \
         patch.object(保持不闲任务, "冷却中", return_value=False):
        assert 机器人._执行保持不闲计划(上下文, None) is True
    assert 刷新次数["n"] == 0


# ---------------------------------------------------------------- 6. 隔离启动与自检脚本

def test_托管运行脚本拒绝大号与非法标识(tmp_path):
    for 非法 in ("", "大号", "main", "default", "../escape", "bad/id"):
        with pytest.raises(ValueError):
            托管运行.构建隔离路径(非法, tmp_path)


def test_托管运行初始化_自检_日报端到端离线闭环(tmp_path, monkeypatch):
    档案文件 = tmp_path / "src_export.json"
    档案文件.write_text(_构造导出JSON(本=16, 夜本=5, 工人总数=5, 忙工人=5), encoding="utf-8")

    # 使用 monkeypatch 托管环境变量，确保单测结束自动恢复，不污染后续用例
    for 键 in (运行路径.账号标识环境变量, 运行路径.数据根目录环境变量, "COCAUTO_DB_PATH", "COC_BATTLE_ARCHIVE_DIR"):
        monkeypatch.setenv(键, "")
        monkeypatch.delenv(键, raising=False)

    with patch.dict("os.environ", {}, clear=False):
        退出码 = 托管运行.main([
            "--账号", "alt16",
            "--数据目录", str(tmp_path / "data"),
            "--档案", str(档案文件),
            "--设备", "emulator-5554",
            "--宝石", "40",
            "--资源", "21200000,18700000,231000",
            "--初始化",
            "--自检",
            "--日报",
        ])
    assert 退出码 == 0

    路径表 = 托管运行.构建隔离路径("alt16", tmp_path / "data")
    assert 路径表["数据库路径"].is_file()
    assert (路径表["账号档案目录"] / "最新.json").is_file()

    # 校验隔离库设置
    隔离库 = 任务数据库(文件路径=str(路径表["数据库路径"]))
    设置 = 隔离库.获取设置()
    assert 设置.账号模式 == 账号模式.新手号
    assert 设置.ADB设备序列号 == "emulator-5554"
    assert 设置.ADB已确认模拟器 is True
    assert 设置.是否保持实验室工人不闲 is True
    assert 设置.非人工停止后自动重启 is True
    assert 设置.资源打满后动作 == "继续下一项"
    assert 设置.不闲建筑优先级 and 设置.不闲研究优先级


def test_资源打满后继续下一项动作落盘与异常留证目录隔离(tmp_path, monkeypatch):
    from 应用 import 任务计划, 异常留证

    库 = 任务数据库(文件路径=str(tmp_path / "next_task.db"))
    设置 = 库.获取设置()
    设置.资源打满后动作 = "继续下一项"
    库.保存设置(设置)
    assert 库.获取设置().资源打满后动作 == "继续下一项"

    # 参数表单包含“继续下一项”选项
    字段 = next(f for f in 任务计划.任务参数表["resource_policy"].字段 if f.字段 == "资源打满后动作")
    assert "继续下一项" in 字段.选项

    机器人 = object.__new__(自动化机器人)
    机器人.数据库 = 库
    assert 机器人._满仓继续下一项() is True
    设置.资源打满后动作 = "待机"
    库.保存设置(设置)
    assert 机器人._满仓继续下一项() is False

    # 显式隔离数据目录时，异常留证绝不落到代码仓库根目录
    monkeypatch.setenv(运行路径.数据根目录环境变量, str(tmp_path / "isolated"))
    monkeypatch.setenv(运行路径.账号标识环境变量, "alt16")
    assert 异常留证.异常现场根目录() == tmp_path / "isolated" / "账号" / "alt16" / "异常现场"


def test_托管相关开关都找得到():
    from 应用 import 任务计划

    assert "account_hosting" in 任务计划.主界面参数表
    assert "资源打满后动作" in {f.字段 for f in 任务计划.主界面参数表["main_resource"].字段}
    assert "是否自适应调整配兵" in {f.字段 for f in 任务计划.主界面参数表["main_resource"].字段}
    assert {"是否自动领战令免费奖励", "是否自动用书", "是否自动启用超级兵"} <= {
        f.字段 for f in 任务计划.高级参数表["adv_daily"].字段}


def test_监控中心无界面自动重启判活逻辑(tmp_path):
    from 主入口 import 自动重启策略

    库 = 任务数据库(文件路径=str(tmp_path / "alive.db"))
    设置 = 库.获取设置()
    设置.非人工停止后自动重启 = True
    库.保存设置(设置)

    假死线程 = SimpleNamespace(is_alive=lambda: False)
    策略 = 自动重启策略()
    假中心 = SimpleNamespace(
        运行标志=True,
        数据库=库,
        自动重启=策略,
        机器人=SimpleNamespace(主线程=假死线程, 停止原因="无心跳"),
    )
    # 意外停机且允许自动重启、未放弃 → 保持等待，不提前退出
    assert 托管运行.监控中心应继续等待(假中心) is True

    # 手动停止 → 允许退出
    假中心.机器人.停止原因 = "手动终止"
    assert 托管运行.监控中心应继续等待(假中心) is False

    # 连着失败、正歇着 → 半小时后还会再试，不退出
    假中心.机器人.停止原因 = "无心跳"
    策略._状态 = {"已放弃": True}
    assert 托管运行.监控中心应继续等待(假中心) is True
