"""rc397：用户 12/25「根据推荐升级来升更快，因为推荐都是在最上面，内置 AI 自己来分配」。"""

from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from 任务流程.建筑升级 import 建筑升级任务
from 任务流程.建筑升级.寻找建筑 import 寻找建筑
from 任务流程.日常.保持不闲 import 保持不闲任务
from 模块 import 吩咐


def 行(y, 字, x=30):
    return ([[x, y], [x + 60, y], [x + 60, y + 14], [x, y + 14]], 字, 0.95)


菜单 = [行(8, "建筑和英雄", 80), 行(46, "弓箭女皇"), 行(70, "建议升级", 80), 行(90, "飞盾战神"), 行(140, "大守护者"), 行(190, "圣水收集器×6"),
      行(230, "其他升级", 80), 行(260, "兵营"), 行(310, "城墙×20"), 行(360, "精制台"), 行(400, "英雄猎台生命值"), 行(440, "实验室")]


@pytest.fixture
def 找(monkeypatch):
    任 = 寻找建筑.__new__(寻找建筑)
    任.排除建筑名称, 任.禁止英雄, 任.建筑列表, 任.工期上限分钟 = {"大本营"}, False, ["法术工厂"], None
    任.上下文 = NS(置脚本状态=Mock(), 脚本延时=Mock(), _菜单红价建筑=set())
    任.打开建筑页面 = 任.关闭建筑页面 = Mock(return_value=True)
    任._识别建造面板OCR = Mock(return_value=菜单)
    任._同步进行中账本 = Mock()
    任._这一行是新卡 = lambda 框: 框[0][1] == 260                          # 兵营这一行是还没摆的新卡
    任.检查升级条件 = lambda x1, y1, x2, y2: not (140 <= y1 < 160)          # 大守护者是红价
    任._行背景为绿色升级进度条 = lambda *_: False
    任.选中建筑 = Mock(return_value=True)
    monkeypatch.setattr("模块.资源分配.记录建筑价格", lambda *_, **__: None)
    return 任


def test_只列现在升得起的_从上到下(找):
    assert 找.第一屏能升的(菜单) == ["飞盾战神", "圣水收集器", "实验室"]       # 进行中的女皇、红价、新卡、城墙、精制台都不算
    assert 找.上下文._菜单红价建筑 == {"大守护者"}
    assert 找.第一屏能升的(菜单, 不要=("实验室",)) == ["飞盾战神", "圣水收集器"]
    找.禁止英雄 = True
    assert 找.第一屏能升的(菜单) == ["圣水收集器", "实验室"]
    assert 找.第一屏能升的([项 for 项 in 菜单 if "升级" not in 项[1]]) == []      # 没看到「建议升级」：不在最上面，不挑


@pytest.mark.parametrize("名", ("实验室", "飞盾战神", "圣水收集器"))
def test_挑中哪个就当场点哪个_不翻菜单(找, 名):
    挑 = Mock(return_value=名)
    assert 找.从推荐里选(挑)
    挑.assert_called_once_with(["飞盾战神", "圣水收集器", "实验室"])
    assert 找.当前建筑 == 名 and 找.选中建筑.call_count == 1
    找._同步进行中账本.assert_called_once()


def test_答得不在里面就升最上面的_叫别升就不升(找):
    assert 找.从推荐里选(lambda _: "乱答") and 找.当前建筑 == "飞盾战神"
    找.选中建筑.reset_mock()
    assert not 找.从推荐里选(lambda _: None) and not 找.选中建筑.called
    assert 找.关闭建筑页面.call_count == 3                                    # 开了两次，没挑成那次关上
    assert 找.建筑列表 == ["法术工厂"]                                       # 没挑成，原来的名单还在，接着往下翻


def _不闲(monkeypatch, 点名=None, 买得起=False):
    任 = 保持不闲任务.__new__(保持不闲任务)
    monkeypatch.setattr(吩咐, "点名", lambda _: {"名": 点名} if 点名 else None)
    任._照吩咐排 = lambda 类, 名们: ([点名] if 点名 else []) + [名 for 名 in 名们 if 名 != 点名]
    任._先找哪个 = lambda 类, 名们: ""
    任._买得起点名的 = lambda 名: 买得起
    return 任._推荐里挑(["法术工厂", "实验室", "兵营"])


def test_没开AI就照排好的先后(monkeypatch):
    assert _不闲(monkeypatch)(["圣水收集器", "兵营", "实验室"]) == "实验室"


def test_你点名要先升的(monkeypatch):
    assert _不闲(monkeypatch, "兵营", True)(["圣水收集器", "兵营"]) == "兵营"
    assert _不闲(monkeypatch, "法术工厂", True)(["圣水收集器", "兵营"]) is None      # 钱够、不在第一屏：往下翻去找它
    assert _不闲(monkeypatch, "法术工厂", False)(["圣水收集器", "兵营"]) == "兵营"    # 钱不够：先升别的（花同一种钱的已经拿掉）


def test_派短活和没给挑法的_照旧整张翻():
    任 = 建筑升级任务.__new__(建筑升级任务)
    assert getattr(任, "_从推荐挑", None) is None


def test_整趟派工_先看推荐_挑不出才往下翻(monkeypatch, tmp_path):
    import time

    from 任务流程 import 建筑升级 as 模
    from 数据库.任务数据库 import 任务数据库

    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    库.更新状态("工人状态", {"空闲工人": 3, "工人总数": 5, "更新时间": time.time()})
    ctx = NS(数据库=库, 设置=库.获取设置(), 账号模式="新手号", 置脚本状态=Mock(), 脚本延时=Mock(), 页面恢复失败=False,
             停止事件=None, 请求任务计划等待=Mock(), _托管巡检根目录=tmp_path)
    做 = []

    class 工人:
        剩 = 3

        def __init__(self, *_):
            pass

        def 执行(self):
            return True

        def 是否有空闲工人(self):
            return 工人.剩 > 0

    class 找:
        推荐 = ["飞盾战神", None, "实验室"]

        def __init__(self, _, 名们, 模式, **料):
            self.名们, self.当前建筑, self.当前工期秒, self.安全跳过 = 名们, None, None, False

        def 从推荐里选(self, 挑, 不要=()):
            self.当前建筑 = 找.推荐.pop(0) if 找.推荐 else None
            做.append(("推荐", self.当前建筑, 不要))
            return bool(self.当前建筑)

        def 执行(self):
            做.append(("翻", list(self.名们)))
            self.当前建筑 = self.名们[0]
            return True

    class 升:
        def __init__(self, _, 名):
            self.名 = 名

        def 执行(self):
            做.append(("升", self.名))
            工人.剩 -= 1
            return True

    找.英雄名称集合 = 寻找建筑.英雄名称集合
    for 名, 值 in (("更新工人状态任务", 工人), ("寻找建筑", 找), ("升级普通建筑任务", 升), ("升级英雄任务", 升)):
        monkeypatch.setattr(模, 名, 值)
    monkeypatch.setattr("模块.升级验收.暂缓", lambda *_: False)
    monkeypatch.setattr("模块.升级验收.登记", lambda *_: None)
    monkeypatch.setattr("模块.刷墙工人.该留", lambda *_: False)
    任 = 模.建筑升级任务(ctx, 指定建筑覆盖=["法术工厂"], 启用建议覆盖=False, 先找=lambda: "法术工厂", 从推荐挑=lambda 名们: 名们[0], 推荐不要=["箭塔"])
    任._清理残留研究目标页 = 任._升级提交后确认主世界 = lambda *_: True
    任._英雄保留限制 = lambda *_: ""
    任._记进行中 = lambda *_: None
    assert 任.执行()
    assert 做[:5] == [("推荐", "飞盾战神", ("箭塔",)), ("升", "飞盾战神"), ("推荐", None, ("箭塔",)), ("翻", ["法术工厂"]), ("升", "法术工厂")]
    assert 做[5:] == [("推荐", "实验室", ("箭塔",)), ("升", "实验室")]          # 名单升完了，还有工人空着：接着看推荐
    assert 任.本轮已升级建筑 == ["飞盾战神", "法术工厂", "实验室"]
