"""rc296：「升级更多」一次刷多块墙；匹配卡死自己回营。

实机 12/18：一块一块刷 30 秒一块；加选 26 块一次升完只要十几秒。
23:22 停在「搜索对手…」云层 12 分钟，以前等 3 分钟就整个停机。
"""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 匹配等待
from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
from 任务流程.升级城墙 import 城墙升级任务

夹具 = Path(__file__).parent / "fixtures" / "rc296"


def _读图(名):
    return cv2.imdecode(np.fromfile(夹具 / 名, np.uint8), cv2.IMREAD_COLOR)


@pytest.fixture(scope="module")
def 引擎():
    from 模块.检测.OCR识别器.rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def _字(文, cx, cy=499):
    return [[[cx - 24, cy - 11], [cx + 24, cy - 11], [cx + 24, cy + 11], [cx - 24, cy + 11]], 文, 0.99]


class 假游戏:
    """按实机规则模拟城墙面板：+10 超出仓库容量（或这一级不够 10 块）时点了没反应。"""

    def __init__(self, 单价=500_000, 仓库=22_500_000, 这级剩=200, 读错=None):
        self.单价, self.仓库, self.这级剩, self.读错 = 单价, 仓库, 这级剩, 读错 or {}
        self.多选, self.块数, self.点过, self.次 = False, 1, [], 0

    def 点击(self, x, y, 延时=0, 是否精确点击=False):
        self.点过.append((x, y))
        if not self.多选:
            if 376 <= x <= 424:
                self.多选 = True
            return True
        加 = {225: -1, 312: 10, 400: 1}.get(x, 0)
        新 = self.块数 + 加
        if 1 <= 新 <= self.这级剩 and 新 * self.单价 <= self.仓库:
            self.块数 = 新
        return True

    def ocr(self, *_a, **_k):
        self.次 += 1
        总 = self.读错.get(self.次, self.块数 * self.单价)
        价 = [_字(str(总), 485, 431), _字(str(总), 572, 431), _字(f"城墙（11级）x{self.块数}", 400, 400)]
        if self.多选:
            return 价 + [_字("移除城墙", 225), _字("添加城墙", 312), _字("添加城墙", 400)]
        return 价 + [_字("选择整行", 313), _字("升级更多", 400)]


def _任务(游戏, **上下文参数):
    ctx = NS(点击=游戏.点击, 置脚本状态=Mock(), 脚本延时=Mock(), **上下文参数)
    任务 = 城墙升级任务.__new__(城墙升级任务)
    任务.执行OCR识别 = 游戏.ocr
    任务._批内延迟复位视距 = True
    任务._本批剩余块数 = None
    return ctx, 任务


def _选(游戏, 金, 水, ctx任务=None, 价=None):
    ctx, 任务 = ctx任务 or _任务(游戏)
    价 = 价 or {"金币费用": 游戏.单价, "圣水费用": 游戏.单价}
    return 任务._尝试加选多块(ctx, 游戏.ocr(), 价, 金, 水), ctx, 任务


def test_按余额多的那种货币选够块数():
    游戏 = 假游戏()
    结果, ctx, 任务 = _选(游戏, 9_525_289, 13_642_941)
    assert 结果 and 游戏.块数 == 27 and 任务._本次选中块数 == 27
    assert 任务.解析城墙升级费用(结果) == (13_500_000, 13_500_000)
    assert ctx._本批禁用加选 is False
    assert len(游戏.点过) <= 8      # 进加选 + 3 次 +10 + 4 次 -1，不是一块一块点


def test_加十会超仓库容量时改成老实加一():
    游戏 = 假游戏(单价=750_000)
    结果, _, _ = _选(游戏, 21_000_000, 0)     # 28 块；30 块就超过 2250 万仓库
    assert 结果 and 游戏.块数 == 28


def test_这一级只剩几块就有几块算几块():
    游戏 = 假游戏(这级剩=6)
    结果, _, 任务 = _选(游戏, 9_000_000, 0)
    assert 结果 and 游戏.块数 == 6 and 任务._本次选中块数 == 6


def test_价格还在跳先重读_不少算():
    游戏 = 假游戏(读错={3: 500_000 * 11})      # 点完第一次读到旧价
    结果, _, 任务 = _选(游戏, 13_642_941, 0)
    assert 结果 and 游戏.块数 == 27 == 任务._本次选中块数


def test_价格吞字按预期块数认():
    游戏 = 假游戏(读错={3: 1_500_000})          # 11 500 000 被读成 1 500 000
    结果, _, 任务 = _选(游戏, 11_700_000, 0)
    assert 结果 and 任务._本次选中块数 == 23 == 游戏.块数


def test_已经选够了_有个添加按钮没读出来也算数():
    """rc397：12/25 14:20 主号选好了 3 块（总价 2400 万对得上），少读一个「添加城墙」就整批放弃，又乱找了两分钟。"""
    class 少读一个(假游戏):
        def ocr(self, *_a, **_k):
            行 = super().ocr()
            return [项 for 项 in 行 if not (self.块数 > 1 and 项[1] == "添加城墙" and 项[0][0][0] < 330)]

    游戏 = 少读一个(单价=8_000_000, 仓库=31_000_000)
    结果, ctx, 任务 = _选(游戏, 7_000_000, 31_000_000)
    assert 结果 and 游戏.块数 == 3 == 任务._本次选中块数 and ctx._本批禁用加选 is False


def test_只够一块或单块模式不进加选():
    游戏 = 假游戏()
    assert _选(游戏, 900_000, 600_000)[0] is None and not 游戏.点过
    ctx, 任务 = _任务(游戏)
    任务._批内延迟复位视距 = False
    assert _选(游戏, 9_000_000, 0, (ctx, 任务))[0] is None and not 游戏.点过


def test_单次上限和保底阈值都管得住():
    游戏 = 假游戏()
    ctx, 任务 = _任务(游戏)
    任务._本批剩余块数 = 4
    assert _选(游戏, 20_000_000, 0, (ctx, 任务))[0] and 游戏.块数 == 4
    游戏 = 假游戏()
    ctx, 任务 = _任务(游戏, _顺手刷墙已降到阈值以下=lambda: False)
    assert _选(游戏, 20_000_000, 0, (ctx, 任务))[0] and 游戏.块数 == 10


def test_读不出块数就停用加选并关面板():
    游戏 = 假游戏()
    ctx, 任务 = _任务(游戏)
    首屏 = 游戏.ocr()
    任务.执行OCR识别 = Mock(return_value=[])
    assert 任务._尝试加选多块(ctx, 首屏, {"金币费用": 500_000}, 9_000_000, 0) is False
    assert ctx._本批禁用加选 is True
    assert 任务._尝试加选多块(ctx, 首屏, {"金币费用": 500_000}, 9_000_000, 0) is None


def test_批量刷墙按实际块数计数_剩下不够一块就收工():
    ctx = NS(停止事件=NS(is_set=lambda: False), 置脚本状态=Mock())
    任务 = 城墙升级任务.__new__(城墙升级任务)
    任务._余额上限, 任务._本批单价 = {}, None

    def 刷():
        任务._本次选中块数, 任务._本批单价 = 27, 500_000
        任务._余额上限 = {"圣水": 142_941}
        return True

    任务.刷一次墙 = Mock(side_effect=刷)
    任务.获取当前墙体资源 = Mock(return_value=(300_000, 142_941))
    assert 任务._批量刷墙(ctx, None) is True
    assert ctx._本次顺手刷墙成功块数 == 27
    assert 任务.刷一次墙.call_count == 1 and ctx.刷墙需要资源 is True


@pytest.mark.parametrize("名,单价,块数,红", [
    ("加选_1块.jpg", 500_000, 1, (False, False)),
    ("加选_11块.jpg", 500_000, 11, (False, False)),
    ("加选_21块_金币红.jpg", 500_000, 21, (True, False)),
    ("加选_26块.jpg", 500_000, 26, (True, False)),
    ("加选_升完12级26块.jpg", 750_000, 26, (True, True)),
])
def test_真截图读得出块数和按钮(引擎, 名, 单价, 块数, 红):
    图 = _读图(名)
    ctx = NS(置脚本状态=Mock(), op=NS(获取屏幕图像cv=lambda a, b, c, d: 图[b:d, a:c]))
    任务 = 城墙升级任务.__new__(城墙升级任务)
    任务.ocr引擎 = 引擎
    结果 = 任务.执行OCR识别(ctx)
    assert 任务._读选中块数(结果, 单价) == 块数
    加 = 任务._找面板按钮(结果, ("添加", "add"))
    assert [abs(x - 目标) <= 6 for (x, _), 目标 in zip(加, (312, 400))] == [True, True]
    assert abs(任务._找面板按钮(结果, ("移除",))[0][0] - 225) <= 6
    发红 = 任务._费用字发红(ctx, 结果)
    assert (发红["金币"], 发红["圣水"]) == 红


def test_加选确认窗走整行确认按钮(引擎):
    图 = _读图("加选_确认26块.jpg")
    ctx = NS(置脚本状态=Mock(), op=NS(获取屏幕图像cv=lambda a, b, c, d: 图[b:d, a:c]))
    任务 = 城墙升级任务.__new__(城墙升级任务)
    任务.ocr引擎 = 引擎
    x, y = 任务.定位整行城墙确认按钮(任务.执行OCR识别(ctx))
    assert abs(x - 486) <= 8 and abs(y - 388) <= 8


# ---------- 匹配卡住 ----------

@pytest.fixture(autouse=True)
def _清空等待记录():
    匹配等待.最近等待秒.clear()
    yield
    匹配等待.最近等待秒.clear()


def test_等待上限按平常快慢走():
    assert 匹配等待.最长等待(180) == 180          # 没样本
    for _ in range(8):
        匹配等待.记一次(5)
    assert 匹配等待.最长等待(180) == 60
    匹配等待.记一次(30)
    assert 匹配等待.最长等待(180) == 120
    匹配等待.记一次(90)                           # 高杯段平常就慢，不提早放弃
    assert 匹配等待.最长等待(180) == 180


def _卡住上下文(引擎, 图):
    return NS(op=NS(获取屏幕图像cv=lambda *a, **k: 图), 获取OCR引擎=lambda: 引擎,
              点击已确认安全按钮=Mock(return_value=True), 置脚本状态=Mock())


def test_卡住时点回营(引擎, monkeypatch):
    ctx = _卡住上下文(引擎, _读图("搜索对手卡住.jpg"))
    monkeypatch.setattr(搜索目标敌人任务, "等待搜索失效后自然回营", staticmethod(lambda *a, **k: True))
    assert 匹配等待.从匹配等待页回营(ctx, 62) is True
    x, y = ctx.点击已确认安全按钮.call_args.args
    assert 30 <= x <= 75 and 545 <= y <= 575
    assert 匹配等待.从匹配等待页回营(ctx, 62) is True
    # 连着第三次：照样回主页，但交给恢复流程，不无限重试
    assert 匹配等待.从匹配等待页回营(ctx, 62) is False and ctx._连续匹配卡住次数 == 0
    assert ctx.点击已确认安全按钮.call_count == 3


def test_不是等待页绝不点(引擎):
    ctx = _卡住上下文(引擎, _读图("加选_1块.jpg"))
    assert 匹配等待.从匹配等待页回营(ctx, 62) is False
    ctx.点击已确认安全按钮.assert_not_called()


def test_旁边有宝石字样不认():
    假 = lambda 图: ([_字("取消", 100, 20), _字("宝石", 100, 60)], None)
    assert 匹配等待.找返回按钮(np.zeros((600, 800, 3), np.uint8), 假) is None


def test_搜索卡住回营后本场算没打(monkeypatch):
    任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)

    def 等不到(上下文):
        任务._匹配卡住秒 = 61.0
        return False

    任务.等待下一个按钮出现 = 等不到
    叫过 = []
    monkeypatch.setattr(匹配等待, "从匹配等待页回营", lambda ctx, 秒: 叫过.append(秒) or True)
    ctx = NS(置脚本状态=Mock())
    assert 任务.执行单次搜索(ctx, 2, 0) is True
    assert ctx._搜索阶段自然回营 is True and 叫过 == [61.0]
    monkeypatch.setattr(匹配等待, "从匹配等待页回营", lambda ctx, 秒: False)
    with pytest.raises(RuntimeError):
        任务.执行单次搜索(ctx, 2, 0)


# ---------- 圣水不够还点升级 → 宝石保护锁死（12/18 23:40） ----------

def _护栏上下文(画面们):
    from 模块.检测.页面识别器 import 页面识别器
    from 任务流程.基础任务框架 import 任务上下文

    c = 任务上下文.__new__(任务上下文)
    状态 = {"i": 0}
    识别器 = 页面识别器(Mock())
    c.op = NS(获取屏幕图像cv=lambda *a, **k: 画面们[min(状态["i"], len(画面们) - 1)])
    c._获取点击页面识别器 = lambda: 识别器
    c.置脚本状态, c.脚本延时 = Mock(), Mock()
    c._战斗中, c._宝石保护已触发 = False, True

    def 点(x, y, 延时=0):
        assert c._宝石保护已触发 is False      # 真函数会看这把锁
        状态["i"] += 1
        return True

    c.点击已确认安全按钮 = Mock(side_effect=点)
    return c


def test_打折版确认窗红价认得出():
    from 任务流程.建筑升级.升级安全识别 import 费用数字发红

    hsv = cv2.cvtColor(_读图("确认窗_打折价格红.jpg"), cv2.COLOR_BGR2HSV)
    现价 = (509, 511, 587, 535, 548, 523, "1250000")
    原价 = (506, 527, 591, 558, 548, 542, "2500000")
    assert 费用数字发红(hsv, [原价, 现价], 497, 486, 625, 562) is True
    assert 费用数字发红(hsv, [原价], 497, 486, 625, 562) is False      # 划线原价不算红


def test_保护锁下依次点掉升级窗和建造菜单的红叉():
    主页 = np.full((600, 800, 3), (62, 120, 70), np.uint8)
    c = _护栏上下文([_读图("确认窗_打折价格红.jpg"), _读图("建造菜单展开.jpg"), 主页])
    assert c._保护锁下点红叉回主页(lambda: True) is True
    (x1, y1), (x2, y2) = [调.args for 调 in c.点击已确认安全按钮.call_args_list]
    assert abs(x1 - 707) <= 6 and abs(y1 - 46) <= 6
    assert abs(x2 - 786) <= 6 and abs(y2 - 18) <= 6
    assert c._宝石保护已触发 is True            # 锁由调用方确认主页后再解


def test_保护锁下没看到红叉就不点():
    c = _护栏上下文([np.full((600, 800, 3), (62, 120, 70), np.uint8)])
    assert c._保护锁下点红叉回主页(lambda: True) is False
    c.点击已确认安全按钮.assert_not_called()


def test_待命关窗时锁不挡红叉_没回主页就放回去():
    c = _护栏上下文([_读图("确认窗_打折价格红.jpg")])
    看到 = []
    c.关闭升级详情弹窗 = lambda *a, **k: 看到.append(c._宝石保护已触发) or False
    assert c.关闭误开的窗口("待命") is False
    assert 看到 == [False] and c._宝石保护已触发 is True
    c.关闭升级详情弹窗 = lambda *a, **k: True
    assert c.关闭误开的窗口("待命") is True and c._宝石保护已触发 is False


# ---------- 工人提前空出来，冷却里也要发现（12/18 23:01） ----------

def _不闲环境(tmp_path, 空闲, monkeypatch, 页面="主世界主页"):
    from 任务流程.日常 import 日常公共
    from 任务流程.日常.保持不闲 import 保持不闲任务
    from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
    from 数据库.任务数据库 import 任务数据库
    from 模块 import 账号模式
    import time

    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    设置 = 库.获取设置()
    设置.账号模式 = 账号模式.新手号
    设置.是否保持实验室工人不闲 = True
    库.保存设置(设置)
    库.更新状态("家乡资源", {"金币": 9_000_000, "圣水": 18_000_000, "黑油": 20_000, "识别成功": True})
    库.更新状态("工人状态", {"空闲工人": 0, "工人总数": 5, "更新时间": time.time()})
    日常公共.写入任务记录(库, "keep_busy", {
        "下次检查时间": time.time() + 2800, "上次检查": time.time() - 800, "检查完空闲": 0})
    读过 = []

    def 现场读(self):
        读过.append(1)
        库.更新状态("工人状态", {"空闲工人": 空闲, "工人总数": 5, "更新时间": time.time()})
        return True

    monkeypatch.setattr(更新工人状态任务, "执行", 现场读)
    ctx = NS(数据库=库, 设置=设置, 账号模式=账号模式.新手号, _托管巡检根目录=tmp_path,
             置脚本状态=Mock(), 请求任务计划等待=Mock(), 识别点击画面=lambda **k: NS(页面=页面))
    return 保持不闲任务(ctx), ctx, 库, 读过


def test_冷却里发现多了空闲工人马上派工(tmp_path, monkeypatch):
    任务, ctx, _, _ = _不闲环境(tmp_path, 1, monkeypatch)
    assert 任务.冷却中() is False
    assert any("1/5 空闲" in str(调.args[0]) for 调 in ctx.置脚本状态.call_args_list)


def test_工人没多出来照样冷却(tmp_path, monkeypatch):
    任务, _, _, 读过 = _不闲环境(tmp_path, 0, monkeypatch)
    assert 任务.冷却中() is True and 读过


def test_不在主世界主页不读工人数(tmp_path, monkeypatch):
    任务, _, _, 读过 = _不闲环境(tmp_path, 1, monkeypatch, 页面="夜世界主页")
    assert 任务.冷却中() is True and not 读过


def test_上次就空着又没得升_不再每五分钟翻一遍(tmp_path, monkeypatch):
    from 任务流程.日常 import 日常公共

    任务, _, 库, _ = _不闲环境(tmp_path, 1, monkeypatch)
    库.更新状态("工人状态", {"空闲工人": 1, "工人总数": 5, "更新时间": 1.0})
    任务.本轮工人结果 = {"状态": "跳过"}
    任务.记录完成()
    记录 = 日常公共.读取任务记录(库, "keep_busy")
    assert 记录["检查完空闲"] == 1 and 记录["工人没得升"] is True
    记录["上次检查"] -= 900
    日常公共.写入任务记录(库, "keep_busy", 记录)
    assert 任务.冷却中() is True


def test_刷墙给等着升建筑的工人留三成(tmp_path, monkeypatch):
    from 任务流程.日常 import 日常公共

    _, ctx, 库, _ = _不闲环境(tmp_path, 1, monkeypatch)
    库.更新状态("家乡资源", {"金币": 22_500_000, "圣水": 5_000_000, "黑油": 0, "识别成功": True,
                        "储罐参考上限": {"金币": 22_500_000, "圣水": 22_500_000}})
    任务 = 城墙升级任务.__new__(城墙升级任务)
    任务._余额上限 = {}
    assert 任务.获取当前墙体资源(ctx) == (22_500_000 - 6_750_000, 0)
    记录 = 日常公共.读取任务记录(库, "keep_busy")
    记录["工人没得升"] = True
    日常公共.写入任务记录(库, "keep_busy", 记录)
    assert 任务.获取当前墙体资源(ctx) == (22_500_000, 5_000_000)
    ctx.设置.是否保持实验室工人不闲 = False
    日常公共.写入任务记录(库, "keep_busy", {})
    assert 任务.获取当前墙体资源(ctx) == (22_500_000, 5_000_000)
