"""rc364：结算页的摧毁率还在往上跳就别急着记；装备能放好几次的王落地就放第一次（12/23 09:31 实机）。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 再放技能, 进攻_英雄技能
from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务
from 任务流程.主世界打鱼.进攻 import 进攻任务

夹具 = Path(__file__).parent / "fixtures"
王, 公爵 = (252, 497, 308, 592), (435, 497, 491, 592)


def _跳(读数, 实时, 星数=None):
    """读数：每次补看时读到的摧毁率。返回（记下的摧毁率, 记下的星数, 看了几次）。"""
    任务 = 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务)
    读, 星 = iter(读数), iter(星数 or [1] * len(读数))
    看 = []

    def 识别(画面):
        看.append(1)
        值 = next(读)
        if isinstance(值, Exception):
            raise 值
        return [], "胜利", "胜利", 值

    任务.识别结算帧, 任务.识别星数 = 识别, lambda *_a, **_k: next(星)
    上下文 = SimpleNamespace(脚本延时=lambda *_a: None, 置脚本状态=lambda *_a: None,
                          op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: np.zeros((600, 800, 3), np.uint8)))
    首帧 = (np.zeros((600, 800, 3), np.uint8), "胜利", "胜利", 1, 12)
    _, _, _, 记的星, 记的率 = 任务._等摧毁率跳完(上下文, 首帧, 实时)
    return 记的率, 记的星, len(看)


def test_还在往上跳就等它停():
    assert _跳([41, 56, 56], 54, [1, 2, 2]) == (56, 2, 3)


def test_停在比打的时候低的数_以结算页为准():
    """打的时候也可能读错（31% 读成 37%）：结算页两次一样就是它。"""
    assert _跳([12], 54) == (12, 1, 1)


def test_没读到和读错的那张不算():
    assert _跳([None, RuntimeError("坏帧"), 3, 58, 58], 54)[0] == 58


def test_一直没停就用打的时候看到的():
    assert _跳([20, 25, 30, 35, 40], 54)[0] == 54


@pytest.mark.parametrize("首次, 实时, 补看", [(12, 54, True), (56, 54, False), (54, 54, False)])
def test_只有读得比打的时候低才多等(首次, 实时, 补看):
    任务 = 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务)
    任务._画面仍在战斗 = lambda *_a: False
    任务.识别结算帧 = lambda *_a: ([], "胜利", "胜利", 首次)
    任务.识别星数 = lambda *_a, **_k: 1
    任务._等摧毁率跳完 = Mock(side_effect=KeyboardInterrupt)      # 走到这里就停，后面写库不测
    任务.保存战斗结果截图 = Mock(side_effect=SystemExit)
    上下文 = SimpleNamespace(本场实时摧毁率=实时, 本场最高实时摧毁率=实时, 置脚本状态=lambda *_a: None)
    with pytest.raises(KeyboardInterrupt if 补看 else SystemExit):
        任务.记录战斗结果(上下文, np.zeros((600, 800, 3), np.uint8), True)


def _栏(路径):
    图 = np.full((600, 800, 3), 90, np.uint8)
    图[425:600] = cv2.imdecode(np.fromfile(str(夹具 / 路径), np.uint8), cv2.IMREAD_COLOR)
    return 图


def test_数得出装备还能放几次():
    落地, 放过 = _栏("rc364/兵栏_王刚落地.png"), _栏("rc363/兵栏_王又亮了.jpg")
    assert 再放技能.次数格(落地, 王) == 3
    assert [再放技能.次数格(落地, (x, 497, x + 56, 592)) for x in (58, 119, 190, 313, 374, 435, 502, 563)] == [0, 1] + [0] * 6    # 草地碰巧一块绿，不够两格不算
    assert 再放技能.次数格(放过, 王) == 2
    assert 再放技能.次数格(None, 王) == 0


@pytest.fixture
def 场(monkeypatch):
    时钟 = [100.0]
    monkeypatch.setattr(进攻_英雄技能.time, "monotonic", lambda: 时钟[0])
    任务 = 进攻任务.__new__(进攻任务)
    任务.战斗是否仍在进行 = lambda *_a: True
    任务._先选掉战斗奖励弹窗 = lambda *_a, **_k: False
    任务._英雄剩余血量 = lambda *_a: 1.0
    任务.同步兵栏位置 = lambda *_a: None
    任务._获取屏幕图像 = lambda *_a, **_k: _栏("rc364/兵栏_王刚落地.png")
    任务.尝试释放英雄技能 = Mock(return_value=True)
    待放 = {槽: {"项": {"槽位": 槽, "名称": 名, "区域": 区}, "落地": 100.0, "低血次数": 0, "尝试": 0,
              "血量阈值": 0.5, "最短秒": 6.0, "最长秒": 12.0} for 槽, 名, 区 in ((4, "英雄_野蛮人之王", 王), (7, "英雄_飞龙公爵", 公爵))}
    上下文 = SimpleNamespace(_待放英雄技能=待放, 置脚本状态=Mock(), 脚本延时=lambda *_a: None)
    return 任务, 上下文, 时钟


def test_能放三次的王落地两秒就放_别的照旧等(场):
    任务, 上下文, 时钟 = 场
    时钟[0] += 1.0
    assert 任务.处理待放英雄技能(上下文) and not 任务.尝试释放英雄技能.called
    时钟[0] += 1.5
    assert 任务.处理待放英雄技能(上下文)
    assert 任务.尝试释放英雄技能.call_count == 1 and list(上下文._待放英雄技能) == [7]
    assert "能放 3 次" in 上下文.置脚本状态.call_args[0][0]


def test_第一下没放出来就按老办法来_不连着乱点(场):
    任务, 上下文, 时钟 = 场
    任务.尝试释放英雄技能.return_value = False
    时钟[0] += 2.5
    任务.处理待放英雄技能(上下文)
    时钟[0] += 1.0
    任务.处理待放英雄技能(上下文)
    assert 任务.尝试释放英雄技能.call_count == 1
    时钟[0] += 9.0                                                     # 到了最长秒照样放
    任务.处理待放英雄技能(上下文)
    assert 任务.尝试释放英雄技能.call_count == 3


def test_竞赛任务卡只差剩余时间就是同一张():
    from 任务流程.活动.部落竞赛 import 加载配置, 部落竞赛任务

    任务 = 部落竞赛任务.__new__(部落竞赛任务)
    任务._配置 = 加载配置()
    文 = "摧毁特斯拉电磁塔在联机模式中摧毁12个特斯拉电磁塔。{}"
    assert 任务._任务卡文本匹配(文.format("23小时20分钟"), 文.format("22小时5分钟"))
    assert 任务._任务卡文本匹配(文.format("1天2小时"), 文.format("59分钟"))
    assert not 任务._任务卡文本匹配(文.format("5小时"), "摧毁加农炮在联机模式中摧毁12个加农炮。5小时")
    assert not 任务._任务卡文本匹配(文.format("5小时"), 文.replace("12", "20").format("5小时"))
