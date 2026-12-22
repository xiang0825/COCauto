"""rc334：夜世界大本营「升级尚未解锁：请先建造以下建筑」，要把蓝色「[新]」卡摆出来；
满仓误判、漏看一次就记没墙、AI 否决药水。夹具都是 12/22 实机截图裁的（只有菜单和按钮）。
"""
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.夜世界 import 夜世界发育, 摆放新建筑
from 任务流程.夜世界.夜世界发育 import 夜世界发育任务
from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务
from 任务流程.建造菜单公共 import 建造菜单公共Mixin
from 任务流程.日常 import 日常公共
from 工具包.工具函数 import _资源接近已知上限
from 数据库.任务数据库 import 任务数据库
from 模块 import AI经验库, 刷墙工人

夹具 = Path(__file__).parent / "fixtures"


def _图(名):
    return cv2.imread(str(夹具 / f"{名}.png"))


@pytest.fixture(scope="module")
def 读菜单():
    from 模块.检测.OCR识别器.rapidocr_onnxruntime import RapidOCR

    class 菜单(建造菜单公共Mixin):
        ocr引擎 = RapidOCR()

    def 读(名):
        原 = np.zeros((720, 1280, 3), np.uint8)
        原[0:648, 936:1280] = _图(名)
        整 = cv2.resize(原, (800, 600), interpolation=cv2.INTER_AREA)
        项 = 菜单()
        项._公共_取最新画面兼容 = lambda _c: 整
        结果 = 项._公共_识别建造菜单(NS(op=NS(_原始截图缓存=原), 置脚本状态=Mock(), 停止事件=None))
        return 项, 结果, 项._最近建造菜单帧ROI

    return 读


@pytest.fixture
def 库(tmp_path):
    return 任务数据库(文件路径=str(tmp_path / "t.db"))


# ---------- 认新卡 ----------

def test_认得出新卡_宝石价的棚屋不要(读菜单):
    _, ocr, 图 = 读菜单("night_menu_top_rc334")
    assert any("1000" == str(项[1]).replace(" ", "") for 项 in ocr)          # 1000 宝石的棚屋就在这一屏
    卡 = {项["名称"]: (项["资源"], 项["价"]) for 项 in 摆放新建筑.找新卡(ocr, 图)}
    assert 卡 == {"熔岩火炮": ("金币", 1_000_000), "治疗小屋": ("圣水", 1_500_000)}


def test_金币圣水免费三种新卡都认得(读菜单):
    项, ocr, 图 = 读菜单("night_menu_new_cards_rc334")
    卡 = {一["名称"]: (一["资源"], 一["价"], 一["数量"]) for 一 in 摆放新建筑.找新卡(ocr, 图)}
    assert 卡 == {
        "兵营": ("圣水", 2_000_000, 1), "撼地巨石": ("金币", 120_000, 1), "特斯拉电磁塔": ("金币", 50_000, 1),
        "巨型地雷": ("金币", 30_000, 1), "地雷": ("金币", 5_000, 1), "城墙": ("免费", 0, 10),
    }
    # 「免费」不能再让整个扫描中止；这一行也不是能升级的墙
    assert 项._公共_包含危险词(ocr) is None
    assert 升级夜世界城墙任务._解析夜世界城墙条目(ocr) == []


def test_红字行拿掉_留圣水时圣水价的行也拿掉(读菜单):
    _, ocr, 图 = 读菜单("night_menu_new_cards_rc334")
    剩, 买不起 = 夜世界发育.去掉买不起的行(ocr, 图)
    assert 买不起["兵营"] == 2_000_000 and 买不起["战争机器"] == 1_600_000
    assert "撼地巨石" in "".join(str(项[1]) for 项 in 剩)
    _, ocr, 图 = 读菜单("night_menu_top_rc334")
    文 = lambda 项们: "".join(str(项[1]) for 项 in 项们)
    普通, 红 = 夜世界发育.去掉买不起的行(ocr, 图)
    留着, 红2 = 夜世界发育.去掉买不起的行(ocr, 图, 留圣水=True)
    assert "金矿" in 文(普通) and "金矿" not in 文(留着)          # 金矿 1 万圣水，买得起也先不买
    assert 红 == 红2                                              # 买得起的不算「买不起」


def test_菜单底有大本营和真的城墙(读菜单):
    _, ocr, 图 = 读菜单("night_menu_bottom_rc334")
    剩, _ = 夜世界发育.去掉买不起的行(ocr, 图)
    assert 夜世界发育.解析建造菜单优先目标(剩, [夜世界发育.夜大本营])[0] == 夜世界发育.夜大本营
    价 = {墙["费用"] for 墙 in 升级夜世界城墙任务._解析夜世界城墙条目(ocr)}
    assert 价 >= {240_000, 150_000, 50_000, 10_000}


# ---------- 摆出来 ----------

def _摆放画面():
    图 = np.full((600, 800, 3), (96, 70, 60), np.uint8)
    图[180:340, 210:380] = _图("night_place_buttons_rc334")
    return 图


def test_找到红叉和绿勾_没有就没有():
    红, 绿 = 摆放新建筑.找摆放按钮(_摆放画面())
    assert abs(红[0] - 259) <= 3 and abs(绿[0] - 325) <= 3 and abs(红[1] - 220) <= 3
    assert 摆放新建筑.找摆放按钮(np.full((600, 800, 3), 90, np.uint8)) is None
    灰 = _摆放画面()
    灰[185:260, 300:350] = cv2.cvtColor(cv2.cvtColor(灰[185:260, 300:350], cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    assert 摆放新建筑.找摆放按钮(灰) is None                       # 位置不行，绿勾是灰的


class _假任务:
    """画面 = 还剩几次摆放；点绿勾减一。弹窗时剩 0 但有弹窗文字。"""

    def __init__(self, 能摆, 弹窗=""):
        self.剩, self.弹窗, self.点了 = 能摆, 弹窗, []
        self.上下文 = NS(脚本延时=lambda _ms: None, 点击已确认安全按钮=self._点)

    def _点(self, x, y, 延时=0):
        self.点了.append("绿勾" if x > 290 else "红叉")
        self.剩 = 0 if x <= 290 or self.弹窗 else self.剩 - 1
        return True

    def _公共_点击建造菜单安全点(self, *_a, **_k):
        return True

    def _公共_取最新画面兼容(self, _c):
        return _摆放画面() if self.剩 > 0 else np.full((600, 800, 3), 90, np.uint8)

    def 执行OCR识别(self, _区):
        return [[None, self.弹窗, 0.99]] if self.弹窗 and self.点了 else []


@pytest.fixture
def 不等(monkeypatch):
    钟 = [0.0]
    monkeypatch.setattr(摆放新建筑.time, "monotonic", lambda: 钟.__setitem__(0, 钟[0] + 0.5) or 钟[0])


def _卡(名="撼地巨石", 数量=1, 资源="金币", 价=120_000):
    return {"名称": 名, "数量": 数量, "资源": 资源, "价": 价, "坐标": (690, 300)}


def test_摆一个和连着摆十块墙(不等):
    任务 = _假任务(1)
    assert 摆放新建筑.摆出来(任务, _卡())[0] and 任务.点了 == ["绿勾"]
    任务 = _假任务(10)
    成, 说明 = 摆放新建筑.摆出来(任务, _卡("城墙", 10, "免费", 0))
    assert 成 and "×10" in 说明 and 任务.点了 == ["绿勾"] * 10


def test_弹出宝石窗不算摆成_也不再点任何按钮(不等):
    任务 = _假任务(1, 弹窗="所有建筑工人都很忙！让建筑大师完成他手上的工作")
    成, 说明 = 摆放新建筑.摆出来(任务, _卡("城墙", 10, "免费", 0))
    assert not 成 and "弹窗" in 说明 and 任务.点了 == ["绿勾"]


def test_摆不下就点红叉退出(不等):
    任务 = _假任务(99)
    任务.上下文.点击已确认安全按钮 = lambda x, y, 延时=0: 任务.点了.append("绿勾" if x > 290 else "红叉") or True
    assert not 摆放新建筑.摆出来(任务, _卡())[0]
    assert 任务.点了[-1] == "红叉"
    任务 = _假任务(0)
    assert not 摆放新建筑.摆出来(任务, _卡())[0] and 任务.点了 == []


# ---------- 大本营锁着 ----------

def test_锁本记录_留圣水和先升圣水瓶(库):
    摆放新建筑.记锁本(库, {"兵营": _卡("兵营", 1, "圣水", 2_000_000), "治疗小屋": _卡("治疗小屋", 1, "圣水", 1_500_000)})
    assert 摆放新建筑.要留圣水(库, 1_570_000) == "治疗小屋"          # 装得下的先攒
    assert 摆放新建筑.要扩圣水瓶(库, 1_570_000)                      # 兵营装不下，先升圣水瓶
    assert not 摆放新建筑.要扩圣水瓶(库, 2_500_000)
    assert 摆放新建筑.要留圣水(库, 1_000_000) == ""                  # 一个都装不下：不白等
    摆放新建筑.记锁本(库, None)
    assert 摆放新建筑.读锁本(库) == {} and not 摆放新建筑.要扩圣水瓶(库, 1_570_000)


def test_锁本十二小时后重看(库):
    日常公共.写入任务记录(库, 摆放新建筑.锁本任务键, {"时间": time.time() - 13 * 3600, "缺": {"兵营": ["圣水", 1]}})
    assert 摆放新建筑.读锁本(库) == {}


def test_够钱摆新卡才重新翻到底(库):
    任务 = 夜世界发育任务.__new__(夜世界发育任务)
    任务.数据库 = 库
    库.更新状态("夜世界资源", {"金币": 500_000, "圣水": 300_000, "储罐参考上限": {"金币": 1_850_000, "圣水": 1_570_000}})
    assert not 任务._够摆新卡({"缺": {"治疗小屋": ["圣水", 1_500_000]}})
    assert 任务._够摆新卡({"缺": {"治疗小屋": ["圣水", 1_500_000], "熔岩火炮": ["金币", 400_000]}})
    assert 任务._够摆新卡({"缺": {"城墙": ["免费", 0]}})
    assert 任务._仓库上限("圣水") == 1_570_000


def test_钱没多多少就不每场强制重看(库):
    assert 夜世界发育.钱变多了(库)                                   # 没记过：照查
    库.更新状态("夜世界资源", {"金币": 1_850_000, "圣水": 300_000})
    日常公共.写入任务记录(库, 夜世界发育.升级任务键, {"不够时": {"金币": 1_850_000, "圣水": 250_000}})
    assert not 夜世界发育.钱变多了(库)
    库.更新状态("夜世界资源", {"金币": 1_850_000, "圣水": 400_000})
    assert 夜世界发育.钱变多了(库)


def test_夜墙挑买得起里最贵的():
    任务 = 升级夜世界城墙任务.__new__(升级夜世界城墙任务)
    任务._读取最新夜世界资源 = lambda: {"金币": 200_000, "圣水": 0}
    条 = [{"费用": 2_000}, {"费用": 240_000}, {"费用": 150_000}, {"费用": None}]
    assert 任务._挑一组墙(条)["费用"] == 150_000
    任务._读取最新夜世界资源 = lambda: {}
    assert 任务._挑一组墙(条)["费用"] == 2_000


# ---------- 主世界 ----------

@pytest.mark.parametrize("读数,满", [(320_000, True), (326_000, True), (319_800, True), (300_000, False), (360_000, False), (3_260_000, False)])
def test_黑油读高一点也算满(读数, 满):
    assert _资源接近已知上限(读数, "黑油", 320_000) is 满


def test_漏看一次城墙不算没墙_隔半小时再没有才算(库):
    现在 = time.time()
    刷墙工人.记一笔(库, "满仓", 现在)
    取 = lambda: 日常公共.读取任务记录(库, 刷墙工人.记录键)
    刷墙工人.没翻到墙(库, 现在)
    assert "没墙" not in 取()
    刷墙工人.没翻到墙(库, 现在 + 600)                                # 十分钟后又漏看：还不算
    assert "没墙" not in 取()
    刷墙工人.没翻到墙(库, 现在 + 2000)
    assert "没墙" in 取()
    刷墙工人.翻到墙(库)
    assert "没墙" not in 取() and "没墙疑似" not in 取()


def test_加速药水不再问模型(monkeypatch):
    import inspect

    from 任务流程.日常 import 建筑之锤, 魔法物品

    assert "评估魔法物品时机" not in inspect.getsource(魔法物品)
    assert "建议暂留" not in inspect.getsource(建筑之锤)


def test_只照做没验证过的不当经验():
    import inspect

    码 = inspect.getsource(AI经验库.提取少样本提示)
    assert '"已采纳", ' not in 码 and '"通过", ' not in 码
