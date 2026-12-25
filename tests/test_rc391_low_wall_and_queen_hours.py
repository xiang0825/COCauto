"""rc391：2 本的城墙一块 1000 金币也要会刷；女皇还有 11 小时，被标题遮了一下又读成 1 小时，不能信。"""
from pathlib import Path
import time
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest

from 任务流程.升级城墙 import 城墙升级任务
from 模块 import 托管决策脑 as 脑
from 模块.检测 import 进度条倒计时 as 条倒

图 = Path(__file__).parent / "fixtures" / "rc391" / "wall_level1_panel.png"      # 2 本新号实机，只截了操作条


def _框(x, y, 宽=30, 高=20):
    return [[x - 宽, y], [x + 宽, y], [x + 宽, y + 高], [x - 宽, y + 高]]


def _面板(价们, 级="1级", 升级们=(533,)):
    return [[_框(397, 390), f"城墙（{级}）", 0.9], [_框(443, 490), "升级更多", 0.9],
            *[[_框(x, 423), 价, 0.9] for x, 价 in 价们], *[[_框(x, 490), "升级", 0.9] for x in 升级们]]


@pytest.fixture
def 任务():
    任 = 城墙升级任务(MagicMock())
    任.模板识别 = NS(执行匹配=lambda *a, **k: (False, (0, 0), 0))
    return 任


def test_实机一级墙读得到1000金币(任务):
    from 模块.检测.OCR识别器.rapidocr_onnxruntime import RapidOCR

    面 = np.zeros((600, 800, 3), np.uint8)
    面[370:530, 200:620] = cv2.imread(str(图)) if str(图).isascii() else cv2.imdecode(np.fromfile(图, np.uint8), 1)
    任务.ocr引擎 = RapidOCR()
    上下文 = MagicMock()
    上下文.op.获取屏幕图像cv.side_effect = lambda 左, 上, 右, 下: 面[上:下, 左:右].copy()
    读 = 任务.执行OCR识别(上下文, 面)
    assert 任务.解析城墙状态(读, 8500, 8500) == {"等级": 1, "状态": "可升级", "金币费用": 1000, "圣水费用": None}
    键 = 任务.识别城墙升级资源按钮(上下文, OCR结果=读)
    assert 键["金币"] and not 键["圣水"] and abs(键["金币点击点"][0] - 533) < 15 and 480 <= 键["金币点击点"][1] <= 520
    assert 任务.选择可安全使用的升级资源(8500, 8500, 1000, None, 键["金币"], 键["圣水"]) == "金币"
    assert 任务._费用字发红(上下文, 读) == {"金币": False, "圣水": False}


def test_钱不够一块也看得出来(任务):
    assert 任务.解析城墙状态(_面板([(539, "1000")]), 900, 8500)["状态"] == "资源不足"


@pytest.mark.parametrize("级, 价们, 升级们, 该是", [
    ("2级", [(539, "5000")], (533,), (5000, None)),
    ("5级", [(539, "30000")], (533,), (30000, None)),                      # 只有一张升级卡：金币
    ("8级", [(539, "100000")], (447, 533), (None, 100000)),                 # 两张卡只读到右边那个：照旧是圣水
    ("18级", [(539, "8000000")], (533,), (None, 8000000)),                  # 高级墙照旧按左右分
    ("18级", [(487, "8000"), (575, "8000000")], (487, 575), (None, 8000000)),   # 高级墙的「8000」是没读全，不当价钱
])
def test_哪一级按哪种读(任务, 级, 价们, 升级们, 该是):
    assert 任务.解析城墙升级费用(_面板(价们, 级, 升级们)) == 该是


def test_选了好几块标题读不到等级_用刚才那块的(任务):
    面板 = [[_框(539, 423), "8000", 0.9]]
    assert 任务.解析城墙升级费用(面板) == (None, None)
    任务._选中墙等级 = 1
    assert 任务.解析城墙升级费用(面板) == (8000, None) and 任务._读选中块数(面板, 1000, 8) == 8
    assert 任务.定位城墙升级确认资源按钮([[_框(540, 520), "8000", 0.9]]) == (540, 502)


时 = 3600
女皇 = "主世界:建筑:弓箭女皇"


def _同步(根, 项们, 现在):
    return 脑.批量同步建造菜单升级中项目("主世界", "建筑", 项们, 根目录=根, 现在=现在)


def test_被标题遮了一下再看到_少了10小时照样不信(tmp_path):
    现 = 1_800_000_000.0
    _同步(tmp_path, [("弓箭女皇", 11 * 时 + 1140), ("尖刺塔", 30 * 时)], 现)
    _同步(tmp_path, [("尖刺塔", 30 * 时)], 现 + 60)                      # 女皇那行滚出去了
    assert 女皇 not in 脑.读取档案(tmp_path)["进行中项目"]
    回 = _同步(tmp_path, [("弓箭女皇", 时 + 1080), ("尖刺塔", 30 * 时)], 现 + 66)
    assert 回[0]["预计完成时间戳"] == 现 + 11 * 时 + 1140
    assert 脑.读取档案(tmp_path)["进行中项目"][女皇]["预计完成时间戳"] == 现 + 11 * 时 + 1140
    assert 女皇 not in 脑.读取档案(tmp_path)["刚清掉"]


def test_真升完了又升下一级_照新的记(tmp_path):
    现 = 1_800_000_000.0
    _同步(tmp_path, [("弓箭女皇", 90), ("尖刺塔", 30 * 时)], 现)
    _同步(tmp_path, [("尖刺塔", 30 * 时)], 现 + 100)
    assert not 脑.读取档案(tmp_path)["刚清掉"]                            # 到点的不用留
    _同步(tmp_path, [("弓箭女皇", 2 * 时), ("尖刺塔", 30 * 时)], 现 + 160)
    assert 脑.读取档案(tmp_path)["进行中项目"][女皇]["预计完成时间戳"] == 现 + 160 + 2 * 时


def test_留半小时就不留了(tmp_path):
    现 = 1_800_000_000.0
    _同步(tmp_path, [("弓箭女皇", 11 * 时), ("尖刺塔", 30 * 时)], 现)
    _同步(tmp_path, [("尖刺塔", 30 * 时)], 现 + 60)
    _同步(tmp_path, [("弓箭女皇", 时), ("尖刺塔", 30 * 时)], 现 + 60 + 1900)
    assert 脑.读取档案(tmp_path)["进行中项目"][女皇]["预计完成时间戳"] == 现 + 1960 + 时


def test_王的完工时间照账本记(tmp_path, monkeypatch):
    from 任务流程.建筑升级.寻找建筑 import 寻找建筑
    from 模块 import 英雄保留

    记 = []
    monkeypatch.setattr(英雄保留, "记录菜单里的英雄", lambda 库, 项们: 记.extend(项们))
    monkeypatch.setattr(脑, "解析建造菜单顶部升级中项目", lambda _: [("弓箭女皇", 时 + 1080)])
    脑.记录进行中项目(世界="主世界", 类别="建筑", 名称="弓箭女皇", 剩余秒=11 * 时 + 1140, 根目录=tmp_path)
    找 = 寻找建筑.__new__(寻找建筑)
    找.上下文 = NS(_托管巡检根目录=tmp_path, 数据库=None)
    找._同步进行中账本([])
    assert 记[0][0] == "弓箭女皇" and abs(记[0][1] - (11 * 时 + 1140)) < 5


def test_小时前面多个点也读得懂():
    assert 条倒.读时间("15.小时23分钟") == 15 * 时 + 23 * 60


def test_换号还没核对前_不把新号的工人数写进旧号(tmp_path):
    from 任务流程.建筑升级 import 顺手看工人
    from 数据库.任务数据库 import 任务数据库

    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    此刻 = time.time()
    库.更新状态("工人状态", {"空闲工人": 2, "工人总数": 2, "更新时间": 此刻 - 60})
    ctx = NS(数据库=库, 置脚本状态=lambda *_: None, _还没核对是哪个号=True)
    读 = lambda: 库.获取最新完整状态().状态数据["工人状态"]
    顺手看工人._写(ctx, {"空闲工人": 1, "工人总数": 6}, 此刻)
    assert (读()["空闲工人"], 读()["工人总数"]) == (2, 2)
    ctx._还没核对是哪个号 = False
    顺手看工人._写(ctx, {"空闲工人": 1, "工人总数": 6}, 此刻)
    assert (读()["空闲工人"], 读()["工人总数"]) == (1, 6)


@pytest.mark.parametrize("到了", [True, False, RuntimeError("断线")])
def test_核对完才放开(monkeypatch, 到了):
    from 任务流程.日常 import 切换账号
    from 模块 import 大脑, 多账号隔离
    from 线程.自动化机器人 import 自动化机器人

    那时 = []
    ctx = NS(_换号=NS(目标={"槽键": "b"}, 原来的={"槽键": "a"}), _还没核对是哪个号=True, 置脚本状态=lambda *_: None, 设置=None)

    def 假核对(上下文, _目标):
        那时.append(上下文._还没核对是哪个号)
        if isinstance(到了, Exception):
            raise 到了
        return 到了

    monkeypatch.setattr(切换账号, "到了核对", 假核对)
    for 名, 值 in (("记换号建议", None), ("记换号歇到", None), ("当前账号信息", {"槽键": "b", "大本营": 2}), ("称呼", "2 本的号"),
                  ("像在别处用着", False)):
        monkeypatch.setattr(多账号隔离, 名, lambda *a, _值=值, **k: _值)
    monkeypatch.setattr(大脑, "忘掉", lambda: None)
    机 = 自动化机器人.__new__(自动化机器人)
    if isinstance(到了, Exception):
        with pytest.raises(RuntimeError):
            机._换号后核对(ctx)
    else:
        机._换号后核对(ctx)
    assert 那时 == [True] and ctx._还没核对是哪个号 is False


@pytest.mark.parametrize("工人, 该算", [((1, 2), 1), ((2, 2), 2), ((1, 6), 0), ((2, 6), 1)])
def test_两个工人的小号不留人刷墙(工人, 该算):
    from 模块 import 换号参谋

    卡 = NS(升级=[], 工人=工人, 资源=[], 当前=False, 上次看=time.time() - 600, 大本营=2, 没进去过=False, 实验室空闲=0, 研究做完了=False)
    assert 换号参谋.局势(卡, time.time(), 留一个刷墙=True)["闲工人"] == 该算


确认窗 = [("您确定要花费7000个金币升级选中的城墙吗？", 399, 262), ("商店", 759, 316), ("取消", 312, 373), ("确定", 486, 374)]


@pytest.mark.parametrize("标题, 之后, 成了", [
    ([], [], True), ([("升级城墙", 400, 178)], [], True),
    ([], 确认窗, False),                                       # 点了窗还在：不能当成刷好了
])
def test_几块一起升的确认窗_标题没读到也认得(任务, 标题, 之后, 成了):
    字 = lambda 项们: [[_框(x, y), 文, 0.9] for 文, x, y in 项们]
    点了 = []
    上下文 = MagicMock()
    上下文.点击已确认安全按钮.side_effect = lambda x, y, **k: 点了.append((x, y)) or True
    上下文.op.获取屏幕图像cv.return_value = np.zeros((600, 800, 3), np.uint8)
    上下文.识别点击画面.return_value = NS(页面="主世界主页")

    def 读(*_a, **_k):
        return 字([*标题, *确认窗]) if not 点了 else 字(之后 or [("商店", 759, 316), ("战斗", 50, 575), ("建造", 747, 575)])

    任务.执行OCR识别 = 读
    assert 任务.确认城墙升级提交(上下文) is 成了
    assert 点了 and abs(点了[0][0] - 486) < 3 and 374 <= 点了[0][1] <= 394
