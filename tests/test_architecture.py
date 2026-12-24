"""分层和对外接口不能悄悄变坏。规则与更新办法见 scripts/依赖检查.py。"""
import importlib.util
import json
from pathlib import Path

import pytest

根 = Path(__file__).resolve().parents[1]
_规格 = importlib.util.spec_from_file_location("依赖检查", 根 / "scripts" / "依赖检查.py")
检查 = importlib.util.module_from_spec(_规格)
import sys  # noqa: E402

sys.modules["依赖检查"] = 检查          # dataclass 要能按模块名找回来
_规格.loader.exec_module(检查)


@pytest.fixture(scope="module")
def 项目():
    return 检查.项目()


@pytest.fixture(scope="module")
def 快照():
    return json.loads(检查.快照文件.read_text(encoding="utf-8"))


def test_没有新增反向依赖_新环_跨包私有名(项目):
    多, 少 = 检查.对欠账(检查.现有欠账(项目), json.loads(检查.欠账文件.read_text(encoding="utf-8")))
    assert not 多, "\n".join(多)
    assert not 少, "这些欠账已经还清，运行 python scripts/依赖检查.py --更新欠账：\n" + "\n".join(少)


def test_对外接口没变(项目, 快照):
    差 = 检查.接口差异(项目, 快照)
    assert not 差, "确实要改接口就运行 python scripts/依赖检查.py --更新接口：\n" + "\n".join(差)


def test_接口文档和快照一致(快照):
    assert 检查.接口文档.read_text(encoding="utf-8") == 检查.生成接口文档(快照)


@pytest.mark.parametrize("旧,新,可以", [
    ("函数(甲, 乙=...)", "函数(甲, 乙=..., 丙=...)", True),
    ("函数(甲, 乙=...)", "函数(甲, 乙=..., *, 丙=...)", True),
    ("函数(甲, *, 乙=...)", "函数(甲, 乙=...)", True),
    ("函数(甲)", "函数(甲, 乙)", False),
    ("函数(甲, 乙)", "函数(乙, 甲)", False),
    ("函数(甲, 乙=...)", "函数(甲, 乙)", False),
    ("函数(甲, *, 乙=...)", "函数(甲)", False),
    ("函数(甲, **余)", "函数(甲)", False),
    ("字段(甲, 乙=...)", "字段(甲, 丙=..., 乙=...)", False),
    ("方法(self, 甲)", "staticmethod(self, 甲)", False),
    ("值", "函数()", False),
])
def test_签名兼容判断(旧, 新, 可以):
    assert (检查.签名不兼容(旧, 新) is None) is 可以


def _小项目(目录: Path, 文件们: dict[str, str]):
    for 名, 文 in 文件们.items():
        文件 = 目录 / 名
        文件.parent.mkdir(parents=True, exist_ok=True)
        文件.write_text(文, encoding="utf-8")
    return 检查.项目(目录)


def test_函数里的导入和字符串导入都算反向依赖(tmp_path):
    项 = _小项目(tmp_path, {
        "模块/甲.py": "def f():\n    from 任务流程.乙 import 跑\n    return 跑()\n",
        "模块/丙.py": "import importlib\ndef f():\n    return importlib.import_module('任务流程.乙')\n",
        "任务流程/乙.py": "from 模块 import 甲\ndef 跑():\n    return 甲\n",
    })
    assert set(项.向上依赖()) == {("模块.甲", "任务流程.乙"), ("模块.丙", "任务流程.乙")}
    assert 项.环() == [["任务流程.乙", "模块.甲"]]


def test_旧路径转发算同一个模块_接口照旧(tmp_path):
    项 = _小项目(tmp_path, {
        "模块/公共/甲.py": "def 算(一, 二=1):\n    return 一\n",
        "任务流程/甲.py": "import sys\n\nfrom 模块.公共 import 甲 as _实现\n\nsys.modules[__name__] = _实现\n",
        "应用/乙.py": "from 任务流程.甲 import 算\n",
    })
    assert 项.实际模块("任务流程.甲") == "模块.公共.甲"
    assert not 检查.接口差异(项, {"任务流程.甲": {"算": "函数(一, 二=...)"}})
    assert 检查.接口差异(项, {"任务流程.甲": {"算": "函数(一, 三=...)", "没了": "值"}}) == [
        "任务流程.甲.算：参数「三」被删掉、改名或挪了位置", "任务流程.甲.没了：找不到了"]


def test_数据类只有按位置传过的字段才讲究顺序(tmp_path):
    类 = "from dataclasses import dataclass\n@dataclass\nclass 设:\n    甲: int = 0\n    新: int = 0\n    乙: int = 0\n"
    旧 = {"数据库.表": {"设": {"__init__": "字段(甲=..., 乙=...)", "甲": "属性", "乙": "属性"}}}
    按名字 = _小项目(tmp_path / "一", {"数据库/表.py": 类, "应用/用.py": "from 数据库.表 import 设\n设(乙=1)\n设(1, 乙=2)\n"})
    assert not 检查.接口差异(按名字, 旧)
    for 序, 用法 in enumerate(("设(1, 2)", "设(*[1, 2])", "别(1, 2)")):
        按位置 = _小项目(tmp_path / f"二{序}", {
            "数据库/表.py": 类, "应用/用.py": f"from 数据库.表 import 设\nfrom 数据库.表 import 设 as 别\n{用法}\n"})
        assert "挪了位置" in 检查.接口差异(按位置, 旧)[0]
    少了 = _小项目(tmp_path / "三", {"数据库/表.py": 类.replace("    乙: int = 0\n", ""), "应用/用.py": "from 数据库.表 import 设\n"})
    assert any("乙" in 条 for 条 in 检查.接口差异(少了, 旧))


def test_跨包私有名会被拦(tmp_path):
    项 = _小项目(tmp_path, {
        "模块/甲.py": "def _内部():\n    pass\n",
        "任务流程/乙.py": "from 模块 import 甲\nfrom 模块.甲 import _内部\n甲._内部()\n",
    })
    空 = {"向上依赖": [], "环": [], "跨包私有名": {}}
    多, _ = 检查.对欠账(检查.现有欠账(项), 空)
    assert len(多) == 1 and "模块.甲._内部" in 多[0]
