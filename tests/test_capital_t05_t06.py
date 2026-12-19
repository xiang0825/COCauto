from pathlib import Path
import cv2
import pytest
from test_daily_capital_raid import 构造, 点, 参数
from 任务流程.日常 import 都城突袭 as 突袭, 日常公共


@pytest.mark.parametrize(
    "文本",
    [
        "发起突袭",
        "發起突襲",
        "开始突袭",
        "报名突袭",
        "突袭",
        "加入突袭",
        "发起突袭周末",
    ],
)
def test_发起入口零点击(文本):
    t, c, g = 构造()
    g.页面 = "都城"
    原 = t.OCR
    t.OCR = lambda 图, 区: (
        [(文本, (700, 540))]
        if tuple(区) == tuple(t.参数["突袭入口区域"])
        else 原(图, 区)
    )
    assert not t._打开突袭页()
    assert not 点(c)


@pytest.mark.parametrize(
    "文", ["7/6", "5/0", "0/500", "已用5/6", "5/6 2/6", "1/6宝石", "进度1/5"]
)
def test_拒绝歧义次数(文):
    assert 突袭.解析剩余次数(文, 突袭.默认参数["剩余次数正则"]) is None


def test_真实未开启页绝不发起():
    from 模块.检测.OCR识别器 import 安全OCR引擎

    for 名 in ("capital_home", "capital_raid_signup"):
        t, c, g = 构造()
        g.图 = cv2.resize(
            cv2.imread(
                str(Path(__file__).parent / f"回放样本/16比9/{名}_20261211.jpg")
            ),
            (800, 600),
        )
        del t.OCR
        c.获取OCR引擎 = lambda: 安全OCR引擎()
        assert not t._打开突袭页()
        assert not 点(c)


def test_选择未摧毁且可攻的区():
    from 模块.都城策略 import 选择区域

    行 = [("甲", 100, (200, 150)), ("乙", 75, (350, 180)), ("丙", 5, (400, 380))]
    assert 选择区域(行) == 行[1]
    assert 选择区域(行[:1]) is None


def test_战术只用允许坐标及结算历史():
    from 模块.都城策略 import 战术顺序

    点集 = [(40, 180), (590, 220)]
    assert 战术顺序(点集, [(55, 190)], {})[0] == 点集[1]
    assert 战术顺序(点集, [], {"590,220": [60, 80, 90]})[0] == 点集[1]


def test_六次封顶不受配置影响():
    t, c, g = 构造(剩余=6)
    日常公共.写入任务记录(c.数据库, "capital_raid", {"周末": t._周末(), "出击次数": 6})
    assert not t.可以运行()
    assert not 点(c)


def test_战区法术和战绩():
    p = 参数(
        战区列表=[{"名称": "法师山谷", "区域": [200, 180, 450, 300]}],
        法术计划=[{"格": [300, 560], "落点": [360, 320]}],
        战果区域=[230, 60, 590, 140],
    )
    t, c, g = 构造(游戏参数=p, 剩余=1, 会结算=False)

    def 打完法术(x, y, **kw):
        if (x, y) == (360, 320) and g.页面 == "战斗":
            g.页面 = "结算"
            return True
        return g.点击(x, y, **kw)

    c.点击.side_effect = 打完法术
    原 = t.OCR

    def 识别(图, 区):
        if tuple(区) == tuple(p["战区列表"][0]["区域"]):
            return [
                ("法师山谷", (280, 200)),
                ("20%", (320, 230)),
                ("可进攻", (360, 260)),
            ]
        if tuple(区) == tuple(p["突袭页确认区域"]) and (360, 260) in 点(c):
            return [("法师山谷", (380, 40)), ("突袭周末", (300, 40))]
        if tuple(区) == tuple(p["战果区域"]):
            return [("87%", (415, 110))]
        return 原(图, 区)

    t.OCR = 识别
    assert t.执行()
    assert (360, 260) in 点(c) and (300, 560) in 点(c) and (360, 320) in 点(c)
    记录 = 日常公共.读取任务记录(c.数据库, "capital_raid")
    assert 记录["战果"][-1]["摧毁率"] == 87 and 记录["战果"][-1]["战区"] == "法师山谷"


def test_飞艇与都城金币模板():
    from 任务流程.日常.都城捐金币 import 定位飞艇

    def 图(名):
        return cv2.resize(
            cv2.imread(
                str(Path(__file__).parent / f"回放样本/16比9/{名}_20261211.jpg")
            ),
            (800, 600),
        )

    x, y = 定位飞艇(图("home_capital_airship"))
    assert 275 < x < 310 and 490 < y < 545
    assert 定位飞艇(图("capital_home")) is None
    assert 日常公共.匹配模板(
        图("capital_home"),
        日常公共.读取图片("日常/都城模板/余额图标.png"),
        (680, 0, 800, 68),
        0.92,
    )


def test_拆成三个字框也不能点发起():
    t, c, g = 构造()
    g.页面 = "都城"
    原 = t.OCR
    t.OCR = lambda 图, 区: (
        [("发", (655, 540)), ("起", (675, 540)), ("突袭周末", (700, 540))]
        if tuple(区) == tuple(t.参数["突袭入口区域"])
        else 原(图, 区)
    )
    assert not t._打开突袭页()
    assert not 点(c)


def test_发起确认窗不能当成进行中():
    t, c, g = 构造()
    g.页面 = "突袭"
    原 = t.OCR
    t.OCR = lambda 图, 区: (
        [("发起突袭", (400, 500))] if tuple(区) == (200, 180, 600, 540) else 原(图, 区)
    )
    assert not t._打开突袭页()
    assert not 点(c)
