"""rc366：部落战自动进攻默认关。没开、没校准时，任何路径都点不到「进攻」；都开了才照步骤打一场，不对就停手。"""
import ast
import json
import re
import time
from dataclasses import fields, replace
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 战斗档案
from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
from 任务流程.日常 import 日常公共, 部落战 as 战, 部落战进攻 as 攻, 部落战侦察 as 侦, 面板工具
from 数据库.任务数据库 import 任务数据库, 玩家设置
from 模块.学习 import 选择器

仓 = Path(__file__).resolve().parents[1]
读到 = {"状态": "战斗日", "剩余秒": 1500, "观战": False}      # 最后半小时：看一轮，有把握打满的都能打（rc372）
小窗进攻, 军队进攻, 确认进攻 = (500, 500), (700, 550), (480, 400)
切敌我 = tuple(侦.切换点)
基地们 = {2: (400, 250), 3: (300, 350), 4: (500, 300)}
空格 = {1: "进攻按钮_战斗日.png", 2: "军队页进攻.png", 3: "基地三星.png"}


def _块(种):
    return np.random.default_rng(种).integers(0, 255, (20, 44, 3), np.uint8)


def _贴(图, 种, 点):
    x, y = 点
    if 种 != 3:
        图[y - 16:y + 17, x - 48:x + 48] = (40, 200, 60)      # 能点的按钮是有颜色的，灰的不算（rc368）
    图[y - 10:y + 10, x - 22:x + 22] = _块(种)


class 假手机:
    """画面跟着点击走；记下每一次点击。"""

    def __init__(self, 库, 开关):
        self.数据库, self.设置 = 库, NS(是否每天读活动列表=True, 是否自动打部落战=开关)
        self.在, self.点过, self.说过 = "主页", [], []
        self.次数字, self.按钮字, self.三星们, self.进得去, self.有确认窗, self.星 = "2/2", "进攻", (), True, False, 2
        self.小窗有进攻 = self.军队页有进攻 = True

    脚本延时 = staticmethod(lambda *_: None)

    def 置脚本状态(self, 文, *_, **__):
        self.说过.append(文)

    def 点击已确认安全按钮(self, x, y, 延时=0):
        点 = (x, y)
        self.点过.append((self.在, 点))
        if self.在 == "主页" and 点 == tuple(战.图标坐标):
            self.在 = "我方地图"
        elif self.在 == "我方地图" and 点 == 切敌我:
            self.在 = "敌方地图"
        elif self.在 == "敌方地图" and 点 in 基地们.values():
            self.在 = "小窗"
        elif self.在 == "小窗" and 点 == 小窗进攻:
            self.在 = "军队页"
        elif self.在 == "军队页" and 点 == 军队进攻:
            self.在 = "确认窗" if self.有确认窗 else "战斗中" if self.进得去 else "不认得"
        elif self.在 == "确认窗" and 点 == 确认进攻:
            self.在 = "战斗中"
        elif 点 == tuple(战.回营坐标):
            self.在 = "主页"
        return True

    def 识别点击画面(self, 强制=False):
        return NS(页面=self.在)

    @property
    def 图(self):
        图 = np.zeros((600, 800, 3), np.uint8)
        if self.在 == "小窗" and self.小窗有进攻:
            _贴(图, 1, 小窗进攻)
        if self.在 == "军队页" and self.军队页有进攻:
            _贴(图, 2, 军队进攻)
        if self.在 == "敌方地图":
            for 号 in self.三星们:
                _贴(图, 3, (基地们[号][0], 基地们[号][1] - 40))
        return 图

    def 读(self, 区):
        if 区 == 侦.敌我区域:
            return [("敌军" if self.在 == "我方地图" else "我军", (740, 270))]
        if 区 == 侦.标签区域:
            return [(f"{号}.某某", (x, y - 48)) for 号, (x, y) in 基地们.items()] if self.在 == "敌方地图" else []
        if 区 == (10, 10, 60, 40):
            return [(self.次数字, (30, 20))]
        return [(self.按钮字, (0, 0))]

    @property
    def 点进攻(self):
        return [在 for 在, 点 in self.点过 if (在, 点) in (("小窗", 小窗进攻), ("军队页", 军队进攻), ("确认窗", 确认进攻))]


@pytest.fixture
def 台(tmp_path, monkeypatch):
    def 开(开关=True, 校准=True, 总开关=True, **改):
        库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
        机 = 假手机(库, 开关)
        for 名, 值 in 改.items():
            setattr(机, 名, 值)
        for 种, 名 in 空格.items():
            cv2.imencode(".png", _块(种))[1].tofile(str(tmp_path / 名))
        参 = {"模板目录": str(tmp_path), "战斗日剩余次数含义": "剩余", "战斗日剩余次数区域": [10, 10, 60, 40],
             "基地弹窗进攻按钮区域": [400, 460, 600, 540], "军队页进攻按钮区域": [600, 500, 790, 590]} if 校准 else {}
        文件 = tmp_path / "部落战.json"
        文件.write_text(json.dumps({"calibrated": 总开关, "启用自动进攻": 总开关, "W3_W4_未校准参数": 参}), encoding="utf-8")
        monkeypatch.setattr(攻, "配置文件", 文件)
        for 模 in (战, 攻, 侦):
            monkeypatch.setattr(模, "_截图", lambda c: c.图)
            monkeypatch.setattr(模, "_读文字", lambda c, 图, 区: c.读(区))
        monkeypatch.setattr(面板工具, "截图", lambda c: c.图)
        monkeypatch.setattr(战, "_是主世界主页", lambda c, 图: c.在 == "主页")
        monkeypatch.setattr(面板工具, "是主世界主页", lambda c, 图: c.在 == "主页")
        monkeypatch.setattr(攻, "_是主世界主页", lambda c, 图: c.在 == "主页")
        monkeypatch.setattr(战, "读地图", lambda 图, 字: dict(读到) if 机.在 == "我方地图" else None)
        monkeypatch.setattr(战.页面识别器, "_部落战地图分数", lambda 图: float(机.在 in ("我方地图", "敌方地图", "小窗")))
        monkeypatch.setattr(战.页面识别器, "_部落战侦察分数", lambda 图: 0.0)
        monkeypatch.setattr(侦, "_是地图", lambda 图: 机.在 in ("我方地图", "敌方地图"))
        monkeypatch.setattr(侦, "侦察并记下", lambda *a, **k: None)
        monkeypatch.setattr(侦, "算主意", lambda 库, 记: 记["主意"])
        monkeypatch.setattr(攻, "_拖地图", lambda *a: None)
        monkeypatch.setattr(攻, "_换军队", Mock(return_value=True))
        monkeypatch.setattr(攻.time, "monotonic", Mock(side_effect=iter(range(0, 100000, 1)).__next__))
        monkeypatch.setattr(日常公共, "区域含宝石图标", lambda *a: False)
        monkeypatch.setattr(打开进攻页面任务, "_读排位进攻弹窗",
                            classmethod(lambda c, 上, 图: {"进攻": 确认进攻, "取消": (300, 400)} if 上.在 == "确认窗" else None))

        def 关(c, 最多=3):
            机.点过.append(("关到主页", None))
            机.在 = "敌方地图" if 机.在 in ("军队页", "小窗") else 机.在
        monkeypatch.setattr("任务流程.日常.每日领取.关到主页", 关)
        monkeypatch.setattr(面板工具, "关到主页", 关)

        def 打(c):
            assert c.在 == "战斗中" and 攻.打过的(库, 侦.读记录(库))[-1]["星数"] is None      # 先记了一笔才打
            c.在 = "主页"
            return {"星数": 机.星, "摧毁率": 80}
        monkeypatch.setattr(攻, "_打这一场", 打)
        日常公共.写入任务记录(库, 战.状态键, {"状态": "战斗日", "截止": time.time() + 80000, "时间": time.time(), "来源": 战.来源名})
        日常公共.写入任务记录(库, 侦.记录键, {
            "战斗截止": time.time() + 80000, "阶段": "战斗日", "对手": [{"号": 号, "防空": 4, "防空本": 16} for 号 in (2, 3, 4)],
            "主意": [{"号": 号, "格": 格, "阵容": 名, "预计星": 3.0, "难度": 1.0}
                   for 号, 格, 名 in ((2, 3, "甲"), (3, 3, "甲"), (4, 5, "乙"))]})
        return 机
    return 开


# ---------------------------------------------------------------- 默认关
def test_默认关_全开也不替用户打开():
    assert 玩家设置().是否自动打部落战 is False
    assert next(项 for 项 in fields(玩家设置) if 项.name == "是否自动打部落战").metadata["UI类型"] == "bool"      # 用户自己能开能关
    提到 = {文件.relative_to(仓).as_posix() for 夹 in ("任务流程", "模块", "线程", "应用", "界面", "数据库", "核心", "工具包", "scripts")
          for 文件 in (仓 / 夹).rglob("*.py") if "是否自动打部落战" in 文件.read_text(encoding="utf-8")}
    提到 |= {名 for 名 in ("主入口.py",) if "是否自动打部落战" in (仓 / 名).read_text(encoding="utf-8")}
    只看不改 = {"应用/倒计时.py", "应用/任务计划.py"}      # 首页倒计时；设置页里让用户自己开关的那一格
    from 应用 import 任务计划
    assert (仓 / "应用/任务计划.py").read_text(encoding="utf-8").count("是否自动打部落战") == 2       # 一格开关＋它归哪一类
    assert any(字.字段 == "是否自动打部落战" for 字 in 任务计划.查找参数页("daily_extras").字段)
    聊天开关 = {"应用/AI管家.py", "模块/吩咐.py"}      # rc380：聊天里用户明说「打开部落战」才开（test_rc380_ai_butler.py）
    assert 提到 == {"数据库/任务数据库.py", "任务流程/日常/部落战进攻.py", "scripts/部落战第一场.py"} | 只看不改 | 聊天开关
    assert all((仓 / 名).read_text(encoding="utf-8").count("是否自动打部落战") == 1 for 名 in 聊天开关)     # 一处看开没开，一处是开关表
    会改的 = {文件.relative_to(仓).as_posix() for 夹 in ("任务流程", "模块", "线程", "应用", "界面", "scripts")
           for 文件 in (仓 / 夹).rglob("*.py") if "改开关(" in 文件.read_text(encoding="utf-8")}
    assert 会改的 == 聊天开关                                    # 任务和大脑都不能自己动开关
    assert all("保存设置" not in (仓 / 名).read_text(encoding="utf-8") for 名 in 只看不改)


def test_只有一个地方会点进攻():
    树 = ast.parse((仓 / "任务流程/日常/部落战进攻.py").read_text(encoding="utf-8"))
    点的 = {函.name: [ast.unparse(调.args[0]) for 调 in ast.walk(函) if isinstance(调, ast.Call)
                     and ast.unparse(调.func).endswith("点击已确认安全按钮")] for 函 in 树.body if isinstance(函, ast.FunctionDef)}
    assert {名: 参 for 名, 参 in 点的.items() if 参} == {
        "_点进攻": ["x"], "_到敌军地图": ["*侦察.切换点"], "_换军队": ["*军队按钮"], "_等开打": ["*窗['进攻']"], "打一次": ["*找到[1]"], "_过确认窗到军队页": ["*点"],
        "_小窗调到": ["*箭头们[往大]"]}
    for 文件 in (仓 / "任务流程").rglob("*.py"):
        if 文件.name != "部落战进攻.py":
            assert not re.search(r"部落战进攻\.(_|打一次)", 文件.read_text(encoding="utf-8")), 文件


@pytest.mark.parametrize("改", [
    {"开关": False}, {"开关": False, "校准": False}, {"校准": False}, {"总开关": False}, {"开关": "是"}, {"开关": 1}])
def test_缺一道锁就只看地图_一下进攻都不点(台, 改):
    机 = 台(**改)
    assert 战.看地图(机)["状态"] == "战斗日"
    assert 机.点过 == [("主页", tuple(战.图标坐标)), ("我方地图", tuple(战.回营坐标)), *机.点过[2:]] and not 机.点进攻
    assert {点 for _, 点 in 机.点过} <= {tuple(战.图标坐标), tuple(战.回营坐标), None}
    assert 攻._换军队.call_count == 0 and 日常公共.读取任务记录(机.数据库, 攻.记录键) in (None, {})
    机.在 = "小窗"
    assert 攻._点进攻(机, "进攻按钮_战斗日.png", "基地弹窗进攻按钮区域", 读到) is False and not 机.点进攻


@pytest.mark.parametrize("改", [{"状态": "准备日"}, {"观战": True}, {"观战": None}, {"剩余秒": 400}, {"状态": "无"}])
def test_不是自己的战斗日就不打(台, 改):
    机 = 台()
    机.在 = "我方地图"
    assert 攻.打一次(机, {**读到, **改}) == 攻.没动 and not 机.点过
    日常公共.写入任务记录(机.数据库, 侦.记录键, {})
    assert "侦察" in 攻.不能打的原因(机, 读到)


# ---------------------------------------------------------------- 都开了
@pytest.mark.parametrize("确认窗", [False, True])
def test_都开了才打一场_打完记下马上再看(台, 确认窗):
    机 = 台(有确认窗=确认窗)
    战.看地图(机)
    assert 机.点进攻 == ["小窗", "军队页"] + ["确认窗"] * 确认窗
    assert 机.点过[-1][0] in ("军队页", "确认窗")                                      # 打完已经在主页，不再乱点
    [项] = 攻.打过的(机.数据库, 侦.读记录(机.数据库))
    assert (项["号"], 项["格"], 项["星数"], 项["摧毁率"]) == (2, 3, 2, 80)
    assert 0 < 日常公共.读取任务记录(机.数据库, 战.记录键)["下次检查时间"] - time.time() <= 60
    机.在, 机.次数字 = "我方地图", "1/2"
    assert 攻.打一次(机, 读到) == 攻.回了主页                                            # 第二次换一个没打过的
    assert [项["号"] for 项 in 攻.打过的(机.数据库, 侦.读记录(机.数据库))] == [2, 3]
    机.在, 前 = "我方地图", len(机.点过)
    assert 攻.打一次(机, 读到) == 攻.没动 and len(机.点过) == 前                          # 最多两次


@pytest.mark.parametrize("改,话", [
    ({"次数字": "0/2"}, "用完"), ({"次数字": "看不清"}, "没读清"), ({"次数字": "2/1"}, "没读清"),
    ({"三星们": (2, 3, 4)}, "都被打满三星"), ({"小窗有进攻": False}, "没认出「进攻」"), ({"军队页有进攻": False}, "军队页"),
    ({"按钮字": "花宝石进攻"}, ""), ({"按钮字": "侦察"}, "")])
def test_看不准就停手_不消耗次数(台, 改, 话):
    机 = 台(**改)
    战.看地图(机)
    assert "军队页" not in 机.点进攻 and 机.在 == "主页"
    assert not 攻.打过的(机.数据库, 侦.读记录(机.数据库))
    assert any(话 in 文 for 文 in 机.说过)


def test_按钮旁边有宝石或军队没换好就停手(台, monkeypatch):
    机 = 台()
    monkeypatch.setattr(日常公共, "区域含宝石图标", lambda *a: True)
    战.看地图(机)
    assert not 机.点进攻
    机 = 台()
    攻._换军队.return_value = False
    日常公共.写入任务记录(机.数据库, 战.记录键, {"下次检查时间": 0})
    战.看地图(机)
    assert not 机.点进攻 and 机.在 == "主页"


def test_队友打满三星的跳过(台):
    机 = 台(三星们=(2, 3))
    战.看地图(机)
    assert [(项["号"], 项["格"]) for 项 in 攻.打过的(机.数据库, 侦.读记录(机.数据库))] == [(4, 5)]
    assert [调.args[1] for 调 in 攻._换军队.call_args_list] == [5]                      # 满的不用先换它那格军队


def test_前几家都满了也要往下看(台):
    """12/23 18:58 主号：排前面的 1、2、3 号都三星了，只看前三个就收工，后面没人打的轮不到。"""
    机 = 台(三星们=(2, 3, 4))
    记 = 日常公共.读取任务记录(机.数据库, 侦.记录键)
    日常公共.写入任务记录(机.数据库, 侦.记录键, {**记, "主意": [*记["主意"], {"号": 5, "格": 5, "阵容": "乙", "预计星": 3.0, "难度": 1.2}]})
    基地们[5] = (350, 420)
    try:
        战.看地图(机)
    finally:
        del 基地们[5]
    assert [项["号"] for 项 in 攻.打过的(机.数据库, 侦.读记录(机.数据库))] == [5]


def test_整页漏了一行就放大再读(monkeypatch):
    """12/23 19:02、12/24 12:57：5 号（名字两边带符号）在画面里，原尺寸整行读不出来，放大两倍就有。"""
    读过, 图 = [], np.zeros((600, 800, 3), np.uint8)
    左, 上, 右, 下 = 侦.标签区域
    大 = (0, 0, (右 - 左) * 2, (下 - 上) * 2)

    def 读(c, 图, 区):
        读过.append(区)
        if 区 == 大:
            return [("5. 某", ((316 - 左) * 2, (378 - 上) * 2)), ("6. 某", ((544 - 左) * 2, (466 - 上) * 2))]
        return [("4. 某", (478, 275)), ("6. 某", (545, 468))]
    monkeypatch.setattr(攻, "_读文字", 读)
    assert [(号, 点) for 号, _, 点 in 攻._看标签(None, 图, {5})] == [(4, (478, 323)), (6, (545, 516)), (5, (316, 426))]
    assert 读过 == [侦.标签区域, 大]
    读过.clear()
    assert len(攻._看标签(None, 图, {9})) == 2 and len(读过) == 1      # 本来就不在这一屏，不多花时间


def _小窗台(monkeypatch, 从, 右边变大=True, 读得出=True):
    机 = NS(号=从, 点了=[], 脚本延时=lambda *_: None)

    def 点(x, y):
        机.点了.append((x, y))
        机.号 += 1 if (x > 400) is 右边变大 else -1
    机.点击已确认安全按钮 = 点
    monkeypatch.setattr(侦, "_截图", lambda c: np.zeros((600, 800, 3), np.uint8))
    monkeypatch.setattr(攻, "_读文字", lambda c, 图, 区: [(f"{机.号}. 某某", (400, 383))] if 读得出 else [("某某", (400, 383))])
    return 机


@pytest.mark.parametrize("从, 要, 右边变大, 点几下", [(6, 6, True, 0), (6, 5, True, 1), (4, 5, True, 1), (6, 5, False, 3), (3, 5, False, 4)])
def test_小窗不是要打的那家就按箭头换过去(monkeypatch, 从, 要, 右边变大, 点几下):
    机 = _小窗台(monkeypatch, 从, 右边变大)
    assert 攻._小窗调到(机, 要, 从) and 机.号 == 要 and len(机.点了) == 点几下


def test_小窗标题读不出_只有点的就是它才放行(monkeypatch):
    机 = _小窗台(monkeypatch, 5, 读得出=False)
    assert 攻._小窗调到(机, 5, 5) and not 攻._小窗调到(机, 5, 6) and not 机.点了


def test_来回翻都读不到就先点隔壁(monkeypatch):
    monkeypatch.setattr(攻, "_拖地图", lambda *a: None)
    monkeypatch.setattr(攻, "_截图", lambda c: np.zeros((600, 800, 3), np.uint8))
    monkeypatch.setattr(攻, "_读文字", lambda c, 图, 区: [("4. 某", (478, 275)), ("6. 某", (545, 300))])
    assert 攻._找基地(None, 6) == (6, (545, 348)) and 攻._找基地(None, 5)[0] in (4, 6) and 攻._找基地(None, 9) is None


@pytest.mark.parametrize("出错", [False, True])
def test_点了进攻却不知道在哪_一下都不再点(台, monkeypatch, 出错):
    机 = 台(进得去=出错)
    if 出错:
        monkeypatch.setattr(攻, "_打这一场", Mock(side_effect=RuntimeError("假的")))
    战.看地图(机)
    assert 机.点过[-1] == ("军队页", 军队进攻)                       # 可能已经在打：不回营、不关窗
    assert len(攻.打过的(机.数据库, 侦.读记录(机.数据库))) == 1       # 这一次算用掉了


def test_试走走到进攻按钮就停(台):
    机 = 台(开关=False, 总开关=False)
    机._部落战试走 = True
    战.看地图(机)
    assert ("敌方地图", 基地们[2]) in 机.点过 and not 机.点进攻 and 机.在 == "主页"
    assert any("没点" in 文 for 文 in 机.说过) and not 攻.打过的(机.数据库, 侦.读记录(机.数据库))
    机 = 台(开关=False, 校准=False)
    机._部落战试走 = True
    日常公共.写入任务记录(机.数据库, 战.记录键, {"下次检查时间": 0})
    战.看地图(机)
    assert any("还没校准" in 文 for 文 in 机.说过) and not 机.点进攻


def test_第一场脚本改得动副本里的开关(tmp_path):
    库 = 任务数据库(文件路径=str(tmp_path / "s.db"))
    库.保存设置(replace(库.获取设置(), 是否每天读活动列表=True, 是否自动打部落战=True))
    assert 库.获取设置().是否自动打部落战 is True


# ---------------------------------------------------------------- 换军队、打法、档案
@pytest.mark.parametrize("英雄,灰,行,补", [((4, 4), 0, True, False), ((1, 4), 0, False, True), (None, 0, False, False), ((4, 4), 1, True, True), ((4, 4), 3, False, True)])
def test_英雄不够两个就不打_灰的不算(monkeypatch, tmp_path, 英雄, 灰, 行, 补):
    from 任务流程.军队配置 import 军队格
    from 任务流程.军队配置.编辑军队 import 编辑军队任务

    库 = 任务数据库(文件路径=str(tmp_path / "h.db"))
    军队格._记一格(库, 3, {"签名": "x", "阵容": "甲", "计划": {"兵": 1}})
    monkeypatch.setattr(编辑军队任务, "__init__", lambda self, c: setattr(self, "上下文", c))
    monkeypatch.setattr(编辑军队任务, "_结束编辑状态", 收 := Mock(), raising=False)
    for 名, 值 in (("_等", object()), ("_换页签", True), ("_使用", True), ("核对", True), ("_英雄人数", 英雄), ("灰的王", 灰), ("补回英雄", (4, 0)), ("_点", True)):
        monkeypatch.setattr(军队格, 名, Mock(return_value=值))
    monkeypatch.setattr(侦, "_等", lambda *a, **k: (object(), None))
    ctx = NS(数据库=库, 点击已确认安全按钮=Mock(), 置脚本状态=Mock())
    ctx._本次运行已配兵签名 = "打鱼那套"
    库.更新状态("自动配兵", {"签名": "打鱼那套"})
    assert bool(攻._换军队(ctx, 3)) is 行 and 收.called and 军队格.补回英雄.called is 补
    # 部落战和打鱼共用一套军队：换过格子，打鱼前要重新配（rc368）
    assert ctx._本次运行已配兵签名 is None and not (库.获取最新完整状态().状态数据.get("自动配兵") or {}).get("签名")
    assert 攻._换军队(ctx, 7) is False and ctx.点击已确认安全按钮.call_count == 1      # 空格子不开军队页


def test_部落战不试新打法():
    记 = lambda 名, 星, 率, 场: [{"参加比较": True, "打法": 名, "阵容": "甲", "星数": 星, "摧毁率": 率}] * 场  # noqa: E731
    候选 = {"旧": {"基准": True}, "新": {}}
    assert 选择器.最稳打法(候选, 记("旧", 1, 60, 40) + 记("新", 2, 80, 40), "甲", "旧")[:2] == ("新", 1.0)
    assert 选择器.最稳打法(候选, 记("旧", 1, 60, 40) + 记("新", 3, 100, 5), "甲", "旧")[0] == "旧"
    assert 选择器.最稳打法(候选, [], "甲", "旧")[0] == "旧"


def test_部落战算正式场():
    assert 战斗档案.正式场(NS(_本场为部落战=True)) and 战斗档案.正式场(NS(_本场为排位赛=True)) and not 战斗档案.正式场(NS())
