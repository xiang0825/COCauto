"""rc387：去「战斗记录」看别人打我们几次、几星，说得出哪套布局守得好。"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 防守记录, 面板工具
from 模块 import 听懂
from 模块.检测 import 防守日志
from 模块.学习 import 防守档案

图目录 = Path(__file__).parent / "fixtures" / "account"


def _图(名):
    图 = cv2.imdecode(np.fromfile(str(图目录 / f"{名}.jpg"), np.uint8), cv2.IMREAD_COLOR)
    return 图 if 图.shape[:2] == (600, 800) else cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)


@pytest.fixture(scope="module")
def 认字():
    from 模块.检测.OCR识别器 import 安全OCR引擎

    return 防守记录._认字(NS(获取OCR引擎=lambda 引擎=安全OCR引擎(): 引擎))


@pytest.mark.parametrize("名,页,行们", [
    ("defense_log_village", ("常规", "防守"), [(4 * 3600 + 13 * 60, 3, 100, 1977563, 2212330, 13278), (2 * 3600 + 3 * 60, 2, 86, 2078619, 2314430, 12372),
                                        (5 * 3600 + 19 * 60, 3, 100, 3199502, 5211428, 29933)]),
    ("defense_log_village_scrolled", ("常规", "防守"), [(7 * 3600 + 24 * 60, 3, 100, 2134231, 2134245, 13095), (9 * 3600 + 20 * 60, 3, 100, 1865561, 2072933, 10969),
                                                 (9 * 3600 + 33 * 60, 3, 100, 2025368, 2280226, 12062)]),
    ("defense_log_ranked", ("排位", "防守"), [(8 * 3600 + 59 * 60, 2, 60, 800800, 400400, 10180), (11 * 3600 + 42 * 60, 2, 72, 600600, 1001000, 2036),
                                       (86400 + 19 * 3600 + 3 * 60, 2, 54, 679748, 585468, 2036)]),
])
def test_reads_every_whole_row_of_the_real_window(认字, 名, 页, 行们):
    图 = _图(名)
    assert 防守日志.在哪页(图) == 页
    读 = [防守日志.读一行(图, 顶, 认字) for 顶 in 防守日志.找行(图)]
    assert [tuple(项.values()) for 项 in 读] == 行们            # 露半截的第四行不读


def test_attack_tab_and_other_screens_are_not_mistaken():
    图 = _图("attack_log_village")
    assert 防守日志.在哪页(图) == ("常规", "进攻") and [防守日志.数星(图, 顶) for 顶 in 防守日志.找行(图)] == [1, 1, 1]
    assert 防守记录.找按钮(_图("mode_ranked_closed")) and 防守记录.找按钮(图) is None
    for 名 in ("mode_ranked_closed", "mode_revenge_ready"):            # 可以反击时按钮是橙的、图标烧着火
        x, y = 防守记录.找按钮(_图(名))
        assert abs(x - 72) <= 3 and abs(y - 134) <= 3


@pytest.mark.parametrize("文,秒", [("4小时13分钟前", 15180), ("1天5小时1分钟前", 104460), ("7时24分钟前", 26640), ("45秒前", 45), ("前", None), ("", None)])
def test_how_long_ago(文, 秒):
    assert 防守日志.多久前(文) == 秒


def _场(前, 星=3, 类="常规", 金=2_000_000, 摧=None, 号="甲"):
    return {"时间": 1_000_000 - 前, "账号": 号, "本": 19, "类": 类, "星数": 星, "摧毁率": 摧 if 摧 is not None else {3: 100, 2: 70}.get(星, 45), "金币": 金, "圣水": 金, "黑油": 9}


def test_same_raid_is_kept_once_and_accounts_stay_apart(tmp_path):
    旧 = [_场(3600)]
    读到 = [_场(3600 + 90), _场(7200, 金=1_500_000), _场(7200 + 30, 金=1_500_000)]
    新 = 防守档案.新的(旧, 读到)
    assert [项["金币"] for 项 in 新] == [1_500_000]
    assert 防守档案.存(新 + [_场(50, 号="乙")], tmp_path) == 2
    assert len(防守档案.读取(tmp_path, 账号="甲")) == 1 and len(防守档案.读取(tmp_path, 账号="乙")) == 1


def test_words_compare_the_two_layouts_but_leave_the_choice_to_the_player():
    们 = [_场(3600 * 几) for 几 in range(1, 6)] + [_场(3600 * 几, 2, "排位", 600_000) for 几 in range(1, 5)]
    话 = 防守档案.几行话(们, 1_000_000)
    assert "平时的村子这 2 天被打 5 次，5 次被打满 3 星，平均 3.0 星" in 话[0] and "金币 1000 万" in 话[0]
    assert "排位的布局" in 话[1] and "也换成那套" in 话[2] and "由你决定" in 话[2] and "才 4 次" in 话[2]
    # 12/25 副号：排位 3 次里 2 次被打满，平均刚好低 0.7 星也不能说它守得好
    也差 = 们[:5] + [_场(3600, 3, "排位"), _场(7200, 3, "排位"), _场(9000, 0, "排位")]
    assert "换成那套" not in "".join(防守档案.几行话(也差, 1_000_000)) and "值得换一套布局" in 防守档案.几行话(也差, 1_000_000)[2]
    assert not any("换" in 句 for 句 in 防守档案.几行话([_场(3600), _场(7200)], 1_000_000))      # 才两次，不评
    assert 防守档案.几行话([], 1_000_000) == [] and 防守档案.几行话([_场(5 * 86400)], 1_000_000) == []


class _机:
    """假的游戏：主页 → 战斗页 → 战斗记录。记下点了哪里。"""

    def __init__(self, 有按钮=True):
        self.页, self.类, self.点过, self.话, self.有按钮 = "主页", "常规", [], [], 有按钮
        self.数据库, self.停止事件 = object(), threading.Event()
        self.op = NS(获取屏幕图像cv=lambda *a, **k: self._画())
        self.键盘 = NS(按键按压=lambda 键: setattr(self, "页", {"战斗": "主页"}.get(self.页, self.页)))
        self.鼠标 = NS(_设备=NS(滑动=lambda *a: self.点过.append("滑")))

    def _画(self):
        if self.页 == "战斗":
            return _图("mode_ranked_closed") if self.有按钮 else np.zeros((600, 800, 3), np.uint8)
        return _图("defense_log_village" if self.类 == "常规" else "defense_log_ranked") if self.页 == "记录" else np.zeros((600, 800, 3), np.uint8)

    def 点击(self, x, y, **k):
        self.点过.append("战斗")
        self.页 = "战斗"

    def 点击已确认安全按钮(self, x, y, 延时=0):
        self.点过.append((x, y))
        if self.页 == "战斗" and x < 110:
            self.页 = "记录"
        elif self.页 == "记录":
            if (x, y) == 防守日志.关闭位置:
                self.页 = "战斗"
            self.类 = next((类 for 类, 点 in 防守日志.页签.items() if 点 == (x, y)), self.类)

    def 识别点击画面(self, 强制=False):
        return NS(页面={"主页": "主世界主页", "战斗": "主世界战斗模式选择"}.get(self.页, "未知"))

    脚本延时 = 保活心跳 = lambda self, *a, **k: None

    def 置脚本状态(self, 文, *a, **k):
        self.话.append(文)


def _跑(monkeypatch, tmp_path, 机):
    monkeypatch.setenv("COC_BATTLE_ARCHIVE_DIR", str(tmp_path))
    记 = {}
    monkeypatch.setattr(防守记录.日常公共, "写入任务记录", lambda 库, 键, 值: 记.update({键: 值}))
    monkeypatch.setattr(面板工具, "读文字", lambda 上下文, 图, 区: [("常规战", (0, 0)), ("防守日志", (0, 0))] if 上下文.页 == "记录" else [])
    monkeypatch.setattr(防守记录, "_认字", lambda 上下文: None)
    读 = lambda 图, 顶, 认: {"多久前": 顶 * 60, "星数": 防守日志.数星(图, 顶), "摧毁率": 80, "金币": 顶, "圣水": 顶, "黑油": 1}      # noqa: E731
    monkeypatch.setattr(防守日志, "读一行", 读)
    return 防守记录.看防守记录(机), 记["defense_log"]["下次检查时间"] - time.time()


def test_visits_both_tabs_records_and_goes_home_without_touching_revenge(monkeypatch, tmp_path):
    机 = _机()
    成, 秒 = _跑(monkeypatch, tmp_path, 机)
    assert 成 and 机.页 == "主页" and 秒 > 7 * 3600
    们 = 防守档案.读取(tmp_path)
    assert [sum(项["类"] == 类 for 项 in 们) for 类 in ("常规", "排位")] == [3, 3]
    点 = [项 for 项 in 机.点过 if isinstance(项, tuple)]
    assert all(y < 160 for _, y in 点)                    # 「反击」「回放」都在下面的列表里，一次都没点过去
    assert not any(620 < x < 730 and y > 60 for x, y in 点)
    再, _ = _跑(monkeypatch, tmp_path, _机())
    assert 再 and len(防守档案.读取(tmp_path)) == 6              # 再看一次没有重复记


def test_gives_up_quietly_when_the_button_is_missing(monkeypatch, tmp_path):
    机 = _机(有按钮=False)
    成, 秒 = _跑(monkeypatch, tmp_path, 机)
    assert not 成 and 机.页 == "主页" and 秒 < 3 * 3600 and [项 for 项 in 机.点过 if isinstance(项, tuple)] == []


@pytest.mark.parametrize("话,类", [
    ("我家守得住吗", "防守"), ("这两天被打了几次", "防守"), ("主号的布局怎么样", "防守"), ("防守记录", "防守"), ("新号守得怎样", "防守"),
    ("最近打得怎样", "战绩"), ("刚才那场怎么输的", "刚才那场"), ("主号怎么一直不动", "两个号"), ("新号什么时候轮到", "两个号"),
    ("新开的建筑什么时候好", "升级情况"),
])
def test_chat_understands_defence_questions(话, 类):
    assert 听懂.照词认(话).类 == 类


def test_three_accounts_have_three_names(monkeypatch):
    from 应用 import AI管家

    卡 = lambda 本, 主=False: NS(主号=主, 大本营=本, 槽键=str(本))      # noqa: E731
    局 = NS(卡们=[卡(16), 卡(19, True), 卡(2)], 现在=1_000_000)
    assert [AI管家._叫(项, 局) for 项 in 局.卡们] == ["副号", "主号", "新号"]
    assert [项.大本营 for 项 in AI管家._挑卡(听懂.照词认("新号守得怎样"), 局)] == [2]
    assert [AI管家._叫(项, NS(卡们=局.卡们[1:])) for 项 in 局.卡们[1:]] == ["主号", "副号"]      # 只有两个号时照旧
    monkeypatch.setattr(防守档案, "读取", lambda 目录=None, 账号=None: [_场(3600 * 几, 号=账号) for 几 in range(1, 5)] if 账号 == "19" else [])
    答 = AI管家._答_防守(听懂.照词认("家里守得怎样"), "", 局).文
    assert "主号：平时的村子这 2 天被打 4 次" in 答 and 答.count("还没看到有人来打") == 2


def test_morning_report_lists_every_account_that_was_raided(monkeypatch):
    from 应用 import 过夜早报
    from 模块 import 多账号隔离

    monkeypatch.setattr(多账号隔离, "列出全部账号槽", lambda: [{"槽键": "19", "大本营": 19, "标签": ""}, {"槽键": "2", "大本营": 2, "标签": ""}])
    monkeypatch.setattr(防守档案, "读取", lambda 目录=None, 账号=None: [_场(3600 * 几, 号=账号) for 几 in range(1, 5)] if 账号 == "19" else [])
    行们 = 过夜早报.各号防守(1_000_000)
    assert len(行们) == 1 and 行们[0].startswith("- 19 本的号：平时的村子这 2 天被打 4 次")
