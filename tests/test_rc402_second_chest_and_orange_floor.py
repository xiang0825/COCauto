"""rc402：12/27 00:33 一场打完连着掉两个奖励宝箱，第二个没人敲，白等 67 分钟；12/26 21:21 橙色地板被当成红色禁区，一条龙都没放。"""
import threading
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 奖励宝箱
from 任务流程.主世界打鱼 import 等待战斗结束并回营 as 回营
from 任务流程.主世界打鱼.进攻 import 进攻任务
from 任务流程.主世界打鱼.进攻坐标逻辑计算 import 坐标
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 线程.自动化机器人 import 自动化机器人

夹 = Path(__file__).parent / "fixtures"
橙地板 = cv2.imread(str(夹 / "orange_floor_enemy_base_rc402.jpg"))
第二个宝箱 = cv2.imdecode(np.fromfile(str(夹 / "奖励宝箱" / "second_chest_red_toolbox_rc402.jpg"), np.uint8), cv2.IMREAD_COLOR)
主页 = np.full((600, 800, 3), 77, np.uint8)


# ------------------------------------------------------------ 橙色地板
def _下兵上下文(图):
    上 = NS(op=NS(获取屏幕图像cv=lambda *a, **k: 图), 置脚本状态=lambda *a: None, 当前兵栏清单=[], 本场进攻方向=("左下",))
    任 = 进攻任务.__new__(进攻任务)
    任.准备可下兵区域(上, 图)
    return 任, 上


def test_整片橙色地板不当成红线():
    任, 上 = _下兵上下文(橙地板)
    assert 上.本场可下兵区域["颜色边界可见"] is False and "几何" in 上.本场可下兵区域["识别方式"]
    assert cv2.countNonZero(上._部署红色掩码) == 0
    assert 任.生成可下兵候选点(上, 坐标(217, 384))            # 以前一个点都没有，16 条龙整场没放


def test_细细的红线照旧认得():
    图 = np.full((600, 800, 3), (60, 140, 70), np.uint8)
    点们 = np.array([[点.x, 点.y] for 点 in 进攻任务.地图边界顶点], np.int32)
    cv2.polylines(图, [点们], True, (40, 40, 230), 2)
    _, 上 = _下兵上下文(图)
    assert 上.本场可下兵区域["颜色边界可见"] is True and cv2.countNonZero(上._部署红色掩码) > 500


# ------------------------------------------------------------ 连着两个宝箱
def _机(monkeypatch, 几个):
    """回营后连着停在 ``几个`` 宝箱页，敲完才到主页。"""
    剩, 敲, 钟 = [几个], [], [1000.0]

    def 敲开(上下文):
        敲.append(1)
        剩[0] -= 1
        return True

    def 等(毫秒):
        钟[0] += 毫秒 / 1000.0

    monkeypatch.setattr(奖励宝箱, "开启奖励宝箱", 敲开)
    monkeypatch.setattr(检测游戏登录状态任务, "_检测断线弹窗", staticmethod(lambda 图: (False, (0, 0))))
    for 库 in (回营.time,):
        monkeypatch.setattr(库, "time", lambda: 钟[0])
        monkeypatch.setattr(库, "monotonic", lambda: 钟[0])

    def 识(图=None, **k):
        在家 = 剩[0] <= 0
        return NS(页面="主世界主页" if 在家 else "未知", 世界="主世界" if 在家 else None, 可信度=0.96 if 在家 else 0.0,
                  依据=("主世界资源栏0.95", "新版战斗入口0.98") if 在家 else ())

    上 = NS(op=NS(获取屏幕图像cv=lambda *a, **k: 主页 if 剩[0] <= 0 else 第二个宝箱), 置脚本状态=lambda *a: None, 脚本延时=等,
           _获取点击页面识别器=lambda: NS(识别=识), 识别点击画面=识, 停止事件=threading.Event(), 页面恢复失败=False)
    return 上, 敲, 钟


def test_真图认得出还能敲():
    assert 奖励宝箱.识别宝箱页(第二个宝箱) == 4


def test_连着两个宝箱都敲开才算回到主页(monkeypatch):
    上, 敲, _ = _机(monkeypatch, 2)
    任 = 回营.等待战斗结束并回营任务.__new__(回营.等待战斗结束并回营任务)
    任.上下文 = 上
    assert 任.等待主界面就绪(上) is True and len(敲) == 2


def test_敲不掉的不会一直敲(monkeypatch):
    上, 敲, _ = _机(monkeypatch, 99)
    任 = 回营.等待战斗结束并回营任务.__new__(回营.等待战斗结束并回营任务)
    任.上下文 = 上
    assert not 任.等待主界面就绪(上) and len(敲) == 奖励宝箱.一场最多几个


def test_战后确认主页也敲得完两个(monkeypatch):
    上, 敲, _ = _机(monkeypatch, 2)
    机 = 自动化机器人.__new__(自动化机器人)
    assert 机._战后连续确认主世界主页(上) is True and len(敲) == 2


def _等结算(monkeypatch, 几个):
    """回营确认已经超时、回到等结算的循环里；返回 (结果, 敲了几个, 等了几秒, 上下文)。"""
    上, 敲, 钟 = _机(monkeypatch, 几个)
    任 = 回营.等待战斗结束并回营任务.__new__(回营.等待战斗结束并回营任务)
    任.上下文, 任.模板识别 = 上, NS(执行匹配=lambda *a, **k: (False, (0, 0), 0.0))
    for 名, 值 in {"_游戏不见了多久": None, "_检查并选择战斗奖励": False, "_画面仍在战斗": False, "_像结算却说在打": False,
                  "_确认无结算回城": True, "_获取缓存帧状态": (None, False), "_获取帧标识": None}.items():
        monkeypatch.setattr(回营.等待战斗结束并回营任务, 名, lambda self, *a, 值=值, **k: 值)
    起 = 钟[0]
    return 任.等待回营地按钮出现(上), len(敲), 钟[0] - 起, 上


@pytest.mark.parametrize("几个", [1, 2])
def test_等结算时停在宝箱页_敲开就接着做(monkeypatch, 几个):
    果, 敲了, 秒, _ = _等结算(monkeypatch, 几个)
    assert 果 is True and 敲了 == 几个 and 秒 < 9 * 60            # 以前一个都不敲，等了 67 分钟


def test_一直没有结果_二十分钟就转待命(monkeypatch):
    monkeypatch.setattr(奖励宝箱, "识别宝箱页", lambda 图: None)
    果, 敲了, 秒, 上 = _等结算(monkeypatch, 99)
    assert 果 is False and 敲了 == 0 and 上.页面恢复失败 is True and 19 * 60 < 秒 < 22 * 60
