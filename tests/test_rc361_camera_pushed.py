"""rc361：捏合变成平移把地图推偏了要推回去；镜头偏得远时找小岛、飞艇多推几把；拖到地图边也能拖回原位。

12/23 07:01 副号实机：缩放比 1.000 只当「没生效」，地图停在偏的位置，铸币坊、捐金币两样都没做成。
"""
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.日常 import 每日领取, 都城捐金币, 面板工具
from 模块 import 镜头


class 假地图:
    """一张大图加一个 800×600 的镜头；拖到边就不动，跟游戏一样。"""

    def __init__(self, 镜=(300, 200)):
        随 = np.random.default_rng(7)
        小 = 随.integers(0, 255, (150, 210, 3), dtype=np.uint8)
        self.图 = cv2.GaussianBlur(cv2.resize(小, (1470, 1050), interpolation=cv2.INTER_NEAREST), (3, 3), 0)
        self.镜, self.拖过 = list(镜), []

    def 截(self, *_, **__):
        x, y = self.镜
        return self.图[y:y + 600, x:x + 800].copy()

    def 拖(self, 起, 止, *_):
        self.拖过.append((起, 止))
        self.镜 = [max(0, min(670, self.镜[0] - 止[0] + 起[0])), max(0, min(450, self.镜[1] - 止[1] + 起[1]))]


def test_量得出挪了多远_换了缩放或换了地方就说不知道():
    地 = 假地图()
    前 = 地.截()
    地.拖((430, 400), (520, 250))
    横, 竖 = 镜头.量平移(前, 地.截())
    assert abs(横 - 90) <= 2 and abs(竖 + 150) <= 2
    近 = cv2.resize(前[100:500, 133:667], (800, 600))
    assert 镜头.量平移(前, 近) is None
    assert 镜头.量平移(前, np.zeros((600, 800, 3), np.uint8)) is None and 镜头.量平移(None, 前) is None


def test_拖到地图边再拖回来_不会越拖越偏():
    地 = 假地图((300, 400))
    前 = 地.截()
    地.拖((430, 400), (430, 250))              # 手指走 150，地图只挪得动 50
    assert 地.镜 == [300, 450]
    assert 镜头.推回(前, 地.截, 地.拖) is True and abs(地.镜[1] - 400) <= 3
    for 起, 止 in 地.拖过[1:]:
        assert all(190 <= y <= 440 and 200 <= x <= 640 for x, y in (起, 止))
    assert 镜头.推回(np.zeros((600, 800, 3), np.uint8), 地.截, 地.拖) is None


def _上下文(地, 捏, 页面="主世界主页", 选中=False):
    上 = 任务上下文.__new__(任务上下文)
    上.设备 = NS(游戏内拉远视距=捏)
    上.op = NS(获取屏幕图像cv=地.截, 设备=上.设备)
    上.鼠标 = NS(_设备=NS(滑动=地.拖))
    上.说过 = []
    上.置脚本状态 = lambda 话, *a, **k: 上.说过.append(话)
    上.脚本延时 = lambda *a: None
    上.识别点击画面 = lambda **k: NS(页面=页面)
    上.有选中建筑 = lambda 图: 选中
    上._当前帧已达最远视距 = lambda 图: False
    上._拉远前取消选中 = lambda 图: False
    上.评估最远视距外围地形 = lambda 图: (True, "上=0.30 左=0.30 左下=0.20 右=0.30")
    上.外围地形过多 = lambda 详: False
    return 上


@pytest.mark.parametrize("页面,选中,推回", [("主世界主页", False, True), ("夜世界主页", False, False), ("主世界主页", True, False)])
def test_捏合变成平移_确认最远后推回原位(页面, 选中, 推回):
    地 = 假地图()
    第几次 = []

    def 捏(次数=1):
        第几次.append(次数)
        if len(第几次) == 1:
            地.镜 = [120, 60]                 # 第一次捏成了平移；第二次捏不动
        return True

    上 = _上下文(地, 捏, 页面, 选中)
    assert 上.游戏内拉远视距() is True
    if 推回:
        assert abs(地.镜[0] - 300) <= 3 and abs(地.镜[1] - 200) <= 3 and "已推回原位" in 上.说过[-1]
    else:
        assert 地.镜 == [120, 60] and not 地.拖过


def test_真拉远了不推():
    地 = 假地图()
    画 = [地.截()]
    上 = _上下文(地, lambda 次数=1: 画.__setitem__(0, cv2.copyMakeBorder(cv2.resize(画[0], (400, 300)), 150, 150, 200, 200, cv2.BORDER_REFLECT)) or True)
    上.op.获取屏幕图像cv = lambda *a, **k: 画[0]
    assert 上.游戏内拉远视距() is True and not 地.拖过


def test_镜头偏得远_往上推到底再说没有_办完拖回原位(monkeypatch):
    地 = 假地图((300, 20))
    monkeypatch.setattr(面板工具, "截图", lambda 上: 地.截())
    monkeypatch.setattr(面板工具, "是主世界主页", lambda *a: True)
    monkeypatch.setattr(面板工具, "找入口", lambda 图, 名: (300, 480) if 地.镜[1] >= 看得见 else None)
    上 = NS(鼠标=NS(_设备=NS(滑动=地.拖)), 脚本延时=lambda *a: None, 有选中建筑=lambda 图: False)
    看得见 = 400
    轨 = ((430, 400), (430, 250))
    assert 每日领取._拖着找入口(上, "铸币坊", (轨,)) == (300, 480) and len(地.拖过) == 3
    每日领取._拖回原位(上)
    assert abs(地.镜[1] - 20) < 30 and 上._入口拖过 == [] and 上._拖之前 is None
    地.拖过, 看得见 = [], 9999                  # 怎么推都没有：最多三把，不会没完没了
    assert 每日领取._拖着找入口(上, "铸币坊", (轨,)) is None and len(地.拖过) == 3


def test_飞艇一把够不着就接着往上_没找到拖回原位(monkeypatch):
    地 = 假地图((300, 20))
    monkeypatch.setattr(都城捐金币, "定位飞艇", lambda 图: (300, 480) if 地.镜[1] >= 看得见 else None)
    导 = 都城捐金币.都城导航.__new__(都城捐金币.都城导航)
    导.参数 = {**都城捐金币.读取参数(), "匹配飞艇": True}
    导.上下文 = NS(鼠标=NS(_设备=NS(滑动=地.拖)), 脚本延时=lambda *a: None)
    导.截图, 导.日志, 导.已停止 = 地.截, lambda *a: None, lambda: False
    导.点击前护栏, 导.都城页在, 导.点击 = lambda *a: True, lambda 图像: True, lambda *a: True
    看得见 = 400
    assert 导.进入都城() == "已进入" and len(地.拖过) == 3
    地.镜, 看得见 = [300, 20], 9999
    assert 导.进入都城() == "跳过" and abs(地.镜[0] - 300) < 30 and abs(地.镜[1] - 20) < 30
