"""分层、环、跨包私有名、对外接口的静态检查。只读源码，不导入项目代码。

    python scripts/依赖检查.py              检查，有问题退出码 1
    python scripts/依赖检查.py --更新接口    确实要改接口时，重写接口快照和接口文档
    python scripts/依赖检查.py --更新欠账    欠账变少后重写登记（变多会拒绝）

规则见 docs/核心文档/核心架构.md「分层」。tests/test_architecture.py 会跑同样的检查。
"""
from __future__ import annotations

import ast
import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

根目录 = Path(__file__).resolve().parents[1]
快照文件 = 根目录 / "tests" / "接口快照.json"
欠账文件 = 根目录 / "tests" / "架构欠账.json"
接口文档 = 根目录 / "docs" / "核心文档" / "模块接口.md"

# 从下到上。上层可以用下层，反过来不行。按最长前缀匹配，所以单个模块可以和所在文件夹不同层。
层级表: list[tuple[str, tuple[str, ...]]] = [
    ("工具", ("工具包",)),
    ("基础", ("核心",)),
    ("公共", ("模块.公共",)),
    ("数据", ("数据库", "服务")),
    ("模块", ("模块",)),
    ("设备", ("核心.ADB屏幕", "核心.键盘操作", "核心.鼠标操作")),
    ("框架", (
        "任务流程.基础任务框架", "任务流程.上下文_公共", "任务流程.上下文_升级弹窗",
        "任务流程.上下文_弹窗清理", "任务流程.上下文_宝石护栏", "任务流程.建造菜单公共",
        "任务流程.剧情引导识别", "任务流程.倍速按钮", "任务流程.建筑升级.升级安全识别",
        "任务流程.世界跳转.新版界面坐标", "任务流程.主世界打鱼.奖励宝箱", "任务流程.夜世界.进攻面板恢复",
        "任务流程.日常.面板工具",
    )),
    ("导航", (
        "任务流程.检测游戏登录状态", "任务流程.更新主世界账号资源状态",
        "任务流程.夜世界.夜世界打鱼.夜世界基础任务类", "任务流程.建筑升级.更新工人状态",
        "任务流程.世界跳转.进入世界基类", "任务流程.世界跳转.到主世界任务", "任务流程.世界跳转.到夜世界任务",
        "任务流程.兵种或法术升级.打开研究面板",
    )),
    ("任务", ("任务流程",)),
    ("应用", ("应用",)),
    ("线程", ("线程",)),
    ("界面", ("界面",)),
    ("入口", ("UI入口", "主入口", "工具包.自检", "scripts")),
]
层名 = [名 for 名, _ in 层级表]
_前缀层 = {前缀: 序 for 序, (_, 前缀们) in enumerate(层级表) for 前缀 in 前缀们}
顶层包 = ("工具包", "核心", "数据库", "服务", "模块", "任务流程", "应用", "线程", "界面", "scripts")


def 所在层(模块名: str) -> int:
    段 = 模块名.split(".")
    for 长 in range(len(段), 0, -1):
        序 = _前缀层.get(".".join(段[:长]))
        if 序 is not None:
            return 序
    raise KeyError(f"{模块名} 没有登记层级，请补进 scripts/依赖检查.py 的层级表")


@dataclass
class 模块信息:
    名: str
    文件: Path
    树: ast.Module
    是包: bool
    别名目标: str | None = None                      # 旧路径转发文件指向的新模块
    导入: dict[str, tuple[str, str | None]] = field(default_factory=dict)  # 本地名 → (模块, 名字)


@dataclass(frozen=True)
class 引用:
    来源: str
    目标: str
    名字: str | None
    行: int


class 项目:
    def __init__(self, 根: Path = 根目录):
        self.根 = 根
        self.模块们: dict[str, 模块信息] = {}
        文件们 = [根 / "UI入口.py", 根 / "主入口.py"]
        for 包 in 顶层包:
            文件们 += sorted((根 / 包).rglob("*.py"))
        for 文件 in 文件们:
            if not 文件.is_file():
                continue
            段 = list(文件.relative_to(根).with_suffix("").parts)
            是包 = 段[-1] == "__init__"
            名 = ".".join(段[:-1] if 是包 else 段)
            树 = ast.parse(文件.read_text(encoding="utf-8-sig"), str(文件))
            self.模块们[名] = 模块信息(名, 文件, 树, 是包)
        self.引用们: list[引用] = []
        for 模块 in self.模块们.values():
            self._收集(模块)
        for 模块 in self.模块们.values():
            self._找转发(模块)

    # ---------------------------------------------------------------- 收集
    def 归到模块(self, 名: str) -> str | None:
        while 名:
            if 名 in self.模块们:
                return 名
            名 = 名.rpartition(".")[0]
        return None

    def _收集(self, 模块: 模块信息) -> None:
        模块别名: dict[str, str] = {}
        取属性: list[tuple[str, str, int]] = []

        def 加(目标: str, 名字: str | None, 行: int) -> None:
            if 目标 != 模块.名:
                self.引用们.append(引用(模块.名, 目标, 名字, 行))

        def 走(节点: ast.AST, 顶部: bool) -> None:
            for 子 in ast.iter_child_nodes(节点):
                if isinstance(子, ast.If) and _只给类型检查(子.test):
                    continue                                     # 只给类型检查看，运行时不导入
                if isinstance(子, ast.Import):
                    for 项 in 子.names:
                        目标 = self.归到模块(项.name)
                        if 目标:
                            加(目标, None, 子.lineno)
                            if 项.asname:
                                模块别名[项.asname] = 目标
                elif isinstance(子, ast.ImportFrom):
                    基 = 子.module or ""
                    if 子.level:
                        包段 = 模块.名.split(".") if 模块.是包 else 模块.名.split(".")[:-1]
                        包段 = 包段[:len(包段) - (子.level - 1)]
                        基 = ".".join(包段 + ([基] if 基 else []))
                    for 项 in 子.names:
                        全名 = f"{基}.{项.name}"
                        本地 = 项.asname or 项.name
                        if 全名 in self.模块们:
                            加(全名, None, 子.lineno)
                            模块别名[本地] = 全名
                            if 顶部:
                                模块.导入[本地] = (全名, None)
                        elif 目标 := self.归到模块(基):
                            加(目标, 项.name, 子.lineno)
                            if 顶部:
                                模块.导入[本地] = (目标, 项.name)
                elif isinstance(子, ast.Attribute):
                    if isinstance(子.value, ast.Name):
                        取属性.append((子.value.id, 子.attr, 子.lineno))
                        continue
                elif isinstance(子, ast.Constant):
                    # importlib.import_module("任务流程.…") 之类用字符串指模块的，也算依赖。
                    if isinstance(子.value, str) and "." in 子.value and 子.value in self.模块们:
                        加(子.value, None, 子.lineno)
                    continue
                走(子, 顶部 and not isinstance(子, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)))

        走(模块.树, True)
        for 前, 名, 行 in 取属性:                                   # 模块别名.名字
            if 前 in 模块别名:
                加(模块别名[前], 名, 行)

    @staticmethod
    def _找转发(模块: 模块信息) -> None:
        for 句 in 模块.树.body:
            if (isinstance(句, ast.Assign) and ast.unparse(句.targets[0]) == "sys.modules[__name__]"
                    and isinstance(句.value, ast.Name) and 句.value.id in 模块.导入):
                模块.别名目标 = 模块.导入[句.value.id][0]

    def 实际模块(self, 名: str) -> str:
        while self.模块们[名].别名目标:
            名 = self.模块们[名].别名目标
        return 名

    # ---------------------------------------------------------------- 三项结构检查
    def 向上依赖(self) -> dict[tuple[str, str], int]:
        结果: dict[tuple[str, str], int] = {}
        for 引 in self.引用们:
            if 所在层(引.来源) < 所在层(引.目标):
                结果.setdefault((引.来源, 引.目标), 引.行)
        return 结果

    def 环(self) -> list[list[str]]:
        图: dict[str, set[str]] = defaultdict(set)
        for 引 in self.引用们:
            甲, 乙 = self.实际模块(引.来源), self.实际模块(引.目标)
            if 甲 != 乙 and not 引.来源.startswith("scripts"):
                图[甲].add(乙)
        return 强连通(图)

    def 跨包私有名(self) -> dict[str, list[str]]:
        结果: dict[str, set[str]] = defaultdict(set)
        for 引 in self.引用们:
            名 = 引.名字 or ""
            if (名.startswith("_") and not 名.startswith("__")
                    and _包(引.来源) not in (_包(引.目标), "scripts")):
                结果[引.目标].add(名)
        return {模: sorted(名们) for 模, 名们 in sorted(结果.items())}

    # ---------------------------------------------------------------- 接口
    def 按位置传了几个(self) -> dict[str, int]:
        """每个类构造时最多按位置传了几个参数；用了 *参数 就算全部。数据类的字段只有这么多要保持顺序。"""
        结果: dict[str, int] = defaultdict(int)

        def 走(节点: ast.AST, 类名: str, 别名: dict[str, str]) -> None:
            for 子 in ast.iter_child_nodes(节点):
                if isinstance(子, ast.Call):
                    名 = getattr(子.func, "id", getattr(子.func, "attr", ""))
                    名 = 类名 if 名 == "cls" else 别名.get(名, 名)
                    数 = 999 if any(isinstance(参, ast.Starred) for 参 in 子.args) else len(子.args)
                    结果[名] = max(结果[名], 数)
                走(子, 子.name if isinstance(子, ast.ClassDef) else 类名, 别名)

        for 模块 in self.模块们.values():
            走(模块.树, "", {项.asname: 项.name for 句 in ast.walk(模块.树) if isinstance(句, ast.ImportFrom)
                          for 项 in 句.names if 项.asname})
        return 结果

    def 对外名字(self) -> dict[str, list[str]]:
        结果: dict[str, set[str]] = defaultdict(set)
        for 引 in self.引用们:
            if 引.名字 and 引.名字 != "*" and not 引.名字.startswith("__") and _包(引.来源) != _包(引.目标):
                结果[引.目标].add(引.名字)
        return {模: sorted(名们) for 模, 名们 in sorted(结果.items())}

    def 描述(self, 模块名: str, 名字: str, _层数: int = 0):
        """名字现在的样子；找不到返回 None。沿着转发文件和再导出一直找到定义处。"""
        if 模块名 not in self.模块们 or _层数 > 12:
            return None
        模块 = self.模块们[self.实际模块(模块名)]
        找到 = None
        for 句 in _顶层语句(模块.树):
            if isinstance(句, (ast.FunctionDef, ast.AsyncFunctionDef)) and 句.name == 名字:
                找到 = "函数" + 签名(句)
            elif isinstance(句, ast.ClassDef) and 句.name == 名字:
                找到 = self._描述类(模块, 句, _层数)
            elif 名字 in _赋值名(句):
                找到 = "值"
        if 找到 is not None:
            return 找到
        if 名字 in 模块.导入:
            目标, 原名 = 模块.导入[名字]
            return "模块" if 原名 is None else self.描述(目标, 原名, _层数 + 1)
        if any(isinstance(句, ast.FunctionDef) and 句.name == "__getattr__" for 句 in 模块.树.body):
            return "值"
        子模块 = f"{模块.名}.{名字}"
        return "模块" if 子模块 in self.模块们 else None

    def _描述类(self, 模块: 模块信息, 类: ast.ClassDef, 层数: int) -> dict:
        成员: dict[str, str] = {}
        for 基 in reversed(类.bases):                              # 左边的基类优先，自己的最优先
            if isinstance(基, ast.Name):
                上 = self.描述(模块.名, 基.id, 层数 + 1)
                if isinstance(上, dict):
                    成员.update(上)
        是数据类 = any("dataclass" in ast.unparse(饰) for 饰 in 类.decorator_list)
        字段 = []
        for 句 in 类.body:
            if isinstance(句, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not 句.name.startswith("_") or 句.name == "__init__":
                    饰们 = {ast.unparse(饰).rpartition(".")[2] for 饰 in 句.decorator_list}
                    if 饰们 & {"property", "cached_property", "setter"}:
                        成员[句.name] = "属性"
                    else:
                        种 = next((饰 for 饰 in ("staticmethod", "classmethod") if 饰 in 饰们), "方法")
                        成员[句.name] = 种 + 签名(句)
            else:
                for 名 in _赋值名(句):
                    if not 名.startswith("_"):
                        成员.setdefault(名, "属性")
                if 是数据类 and isinstance(句, ast.AnnAssign) and isinstance(句.target, ast.Name) \
                        and "ClassVar" not in ast.unparse(句.annotation) and "init=False" not in ast.unparse(句):
                    字段.append(句.target.id + ("=..." if 句.value is not None else ""))
        if 字段:
            成员["__init__"] = f"字段({', '.join(字段)})"
        return dict(sorted(成员.items()))


def _只给类型检查(条件: ast.expr) -> bool:
    return getattr(条件, "id", getattr(条件, "attr", "")) == "TYPE_CHECKING"


def _包(模块名: str) -> str:
    return 模块名.split(".")[0]


def _顶层语句(树: ast.Module):
    """顶层语句，连同顶层 if / try 里面的。"""
    待 = list(树.body)
    while 待:
        句 = 待.pop(0)
        yield 句
        if isinstance(句, (ast.If, ast.Try)):
            待 = [*句.body, *句.orelse, *(子 for 处 in getattr(句, "handlers", []) for 子 in 处.body), *待]


def _赋值名(句: ast.stmt) -> set[str]:
    目标们 = 句.targets if isinstance(句, ast.Assign) else [句.target] if isinstance(句, (ast.AnnAssign, ast.AugAssign)) else []
    return {点.id for 目 in 目标们 for 点 in ast.walk(目) if isinstance(点, ast.Name)}


def 签名(函数: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """只留参数名、顺序、有没有默认值；类型标注和默认值本身不算接口。"""
    参 = 函数.args
    全 = [*参.posonlyargs, *参.args]
    起 = len(全) - len(参.defaults)
    段 = []
    for 序, 项 in enumerate(全):
        段.append(项.arg + ("=..." if 序 >= 起 else ""))
        if 参.posonlyargs and 序 == len(参.posonlyargs) - 1:
            段.append("/")
    if 参.vararg:
        段.append("*" + 参.vararg.arg)
    elif 参.kwonlyargs:
        段.append("*")
    段 += [项.arg + ("=..." if 默 is not None else "") for 项, 默 in zip(参.kwonlyargs, 参.kw_defaults)]
    if 参.kwarg:
        段.append("**" + 参.kwarg.arg)
    return f"({', '.join(段)})"


@lru_cache(maxsize=None)
def _拆签名(文: str):
    种, _, 余 = 文.partition("(")
    参 = ast.parse(f"def _({余}: pass").body[0].args            # type: ignore[attr-defined]
    全 = [*参.posonlyargs, *参.args]
    起 = len(全) - len(参.defaults)
    位置 = [(项.arg, 序 >= 起) for 序, 项 in enumerate(全)]
    仅名 = {项.arg: 默 is not None for 项, 默 in zip(参.kwonlyargs, 参.kw_defaults)}
    return 种, 位置, 仅名, bool(参.vararg), bool(参.kwarg)


def 签名不兼容(旧: str, 新: str, 按位置: int = 999) -> str | None:
    """照旧签名写的调用，放到新签名上还能不能用。能用返回 None。``按位置``：最多有几个参数是按位置传的。"""
    if "(" not in 旧 or "(" not in 新:
        return None if 旧 == 新 else f"从「{旧}」变成「{新}」"
    旧种, 旧位, 旧名, 旧星, 旧双星 = _拆签名(旧)
    新种, 新位, 新名, 新星, 新双星 = _拆签名(新)
    if 旧种 != 新种:
        return f"从{旧种}变成{新种}"
    if 旧种 == "字段":                       # 设置这类数据类总是按名字传，在中间加一项不影响谁
        旧名, 新名 = {**旧名, **dict(旧位[按位置:])}, {**新名, **dict(新位[按位置:])}
        旧位, 新位 = 旧位[:按位置], 新位[:按位置]
    for 序, (名, 有默认) in enumerate(旧位):
        if 序 >= len(新位) or 新位[序][0] != 名:
            return f"参数「{名}」被删掉、改名或挪了位置"
        if 有默认 and not 新位[序][1]:
            return f"参数「{名}」变成必填"
    for 名, 有默认 in 旧名.items():
        现 = 新名.get(名, dict(新位).get(名))
        if 现 is None:
            return f"参数「{名}」没有了"
        if 有默认 and not 现:
            return f"参数「{名}」变成必填"
    旧全 = {名 for 名, _ in 旧位} | set(旧名)
    for 名, 有默认 in [*新位, *新名.items()]:
        if 名 not in 旧全 and not 有默认:
            return f"新增了必填参数「{名}」"
    if 旧星 and not 新星 or 旧双星 and not 新双星:
        return "不再接受可变参数"
    return None


def 接口差异(项: 项目, 快照: dict[str, dict]) -> list[str]:
    问题, 位数 = [], 项.按位置传了几个()
    for 模, 名们 in 快照.items():
        for 名, 旧 in 名们.items():
            新 = 项.描述(模, 名)
            处 = f"{模}.{名}"
            if 新 is None:
                问题.append(f"{处}：找不到了")
            elif isinstance(旧, dict) != isinstance(新, dict):
                问题.append(f"{处}：类和非类互换了")
            elif isinstance(旧, dict):
                for 员, 旧签 in 旧.items():
                    差 = "没有了" if 员 not in 新 else 签名不兼容(旧签, 新[员], 位数[名])
                    if 差:
                        问题.append(f"{处}.{员}：{差}")
            elif 差 := 签名不兼容(旧, 新):
                问题.append(f"{处}：{差}")
    return 问题


def 强连通(图: dict[str, set[str]]) -> list[list[str]]:
    """Tarjan，写成循环避免递归过深；只返回 2 个以上模块的环。"""
    序号: dict[str, int] = {}
    低: dict[str, int] = {}
    栈: list[str] = []
    在栈: set[str] = set()
    结果 = []
    for 起 in sorted(图):
        if 起 in 序号:
            continue
        工 = [(起, iter(sorted(图.get(起, ()))))]
        序号[起] = 低[起] = len(序号)
        栈.append(起)
        在栈.add(起)
        while 工:
            点, 邻 = 工[-1]
            下 = next(邻, None)
            if 下 is None:
                工.pop()
                if 工:
                    低[工[-1][0]] = min(低[工[-1][0]], 低[点])
                if 低[点] == 序号[点]:
                    组 = []
                    while True:
                        员 = 栈.pop()
                        在栈.discard(员)
                        组.append(员)
                        if 员 == 点:
                            break
                    if len(组) > 1:
                        结果.append(sorted(组))
            elif 下 not in 序号:
                序号[下] = 低[下] = len(序号)
                栈.append(下)
                在栈.add(下)
                工.append((下, iter(sorted(图.get(下, ())))))
            elif 下 in 在栈:
                低[点] = min(低[点], 序号[下])
    return sorted(结果, key=lambda 组: (-len(组), 组))


# -------------------------------------------------------------------- 欠账
def 现有欠账(项: 项目) -> dict:
    return {
        "向上依赖": sorted(f"{甲} -> {乙}" for 甲, 乙 in 项.向上依赖()),
        "环": 项.环(),
        "跨包私有名": 项.跨包私有名(),
    }


def 对欠账(现: dict, 记: dict) -> tuple[list[str], list[str]]:
    """返回（多出来的，已经还掉但还挂着的）。"""
    多 = [f"下层依赖了上层：{边}" for 边 in 现["向上依赖"] if 边 not in 记["向上依赖"]]
    少 = [f"向上依赖 {边}" for 边 in 记["向上依赖"] if 边 not in 现["向上依赖"]]
    for 环 in 现["环"]:
        if not any(set(环) <= set(旧) for 旧 in 记["环"]):
            新来 = min((set(环) - set(旧) for 旧 in 记["环"] if set(环) & set(旧)), key=len, default=set(环))
            多.append(f"出现新的环或环变大了（{len(环)} 个模块），新卷进来的：{'、'.join(sorted(新来))}")
    少 += [f"{len(旧)} 个模块的环" for 旧 in 记["环"] if 旧 not in 现["环"]]
    现私 = {f"{模}.{名}" for 模, 名们 in 现["跨包私有名"].items() for 名 in 名们}
    记私 = {f"{模}.{名}" for 模, 名们 in 记["跨包私有名"].items() for 名 in 名们}
    多 += [f"跨包用了私有名：{名}（要给别的包用就去掉开头的下划线）" for 名 in sorted(现私 - 记私)]
    少 += [f"跨包私有名 {名}" for 名 in sorted(记私 - 现私)]
    return 多, 少


def _读(文件: Path) -> dict:
    return json.loads(文件.read_text(encoding="utf-8"))


def _写(文件: Path, 内容: dict) -> None:
    文件.write_text(json.dumps(内容, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def 生成快照(项: 项目, 旧: dict[str, dict] | None = None) -> dict[str, dict]:
    """现在跨包用到的名字，加上以前登记过、现在还在的名字（旧路径不能悄悄消失）。"""
    要 = {模: set(名们) for 模, 名们 in 项.对外名字().items()}
    for 模, 名们 in (旧 or {}).items():
        要.setdefault(模, set()).update(名们)
    结果 = {}
    for 模, 名们 in sorted(要.items()):
        有 = {名: 描 for 名 in sorted(名们) if (描 := 项.描述(模, 名)) is not None}
        if 有:
            结果[模] = 有
    return 结果


def 生成接口文档(快照: dict[str, dict]) -> str:
    行 = [
        "# 模块对外接口", "",
        "> 由 `python scripts/依赖检查.py --更新接口` 生成，不要手改。",
        "> 这里列的是别的包正在用的名字：可以随便改内部，但名字、参数名、参数顺序不能变，新增参数必须有默认值。",
        "> 分层规则见 [核心架构](./核心架构.md)。", "",
    ]
    for 序, 层 in enumerate(层名):
        本层 = [模 for 模 in 快照 if 所在层(模) == 序]
        if not 本层:
            continue
        行 += [f"## {层}", ""]
        for 模 in 本层:
            行 += [f"### `{模}`", ""]
            for 名, 描 in 快照[模].items():
                if isinstance(描, dict):
                    行.append(f"- 类 `{名}{描.get('__init__', '').removeprefix('方法').removeprefix('字段')}`")
                    行 += [f"  - `{员}{签.partition('(')[1]}{签.partition('(')[2]}`"
                          for 员, 签 in 描.items() if 员 != "__init__" and "(" in 签]
                else:
                    行.append(f"- `{名}{描.removeprefix('函数')}`" if 描.startswith("函数") else f"- `{名}`（{描}）")
            行.append("")
    return "\n".join(行)


def 主(参数: list[str]) -> int:
    项 = 项目()
    现 = 现有欠账(项)
    if "--更新接口" in 参数:
        快照 = 生成快照(项, _读(快照文件) if 快照文件.is_file() else None)
        _写(快照文件, 快照)
        接口文档.write_text(生成接口文档(快照), encoding="utf-8")
        print(f"接口快照：{len(快照)} 个模块，{sum(map(len, 快照.values()))} 个名字")
    if "--更新欠账" in 参数:
        多, _ = 对欠账(现, _读(欠账文件)) if 欠账文件.is_file() else ([], [])
        if 多:
            print("欠账变多了，不更新：\n  " + "\n  ".join(多), file=sys.stderr)
            return 1
        _写(欠账文件, 现)
    多, 少 = 对欠账(现, _读(欠账文件))
    差 = 接口差异(项, _读(快照文件))
    私数 = sum(map(len, 现["跨包私有名"].values()))
    print(f"{len(项.模块们)} 个模块；下层依赖上层 {len(现['向上依赖'])} 条；"
          f"环 {[len(环) for 环 in 现['环']]}；跨包私有名 {私数} 个")
    for 标题, 条们 in (("新增的结构问题", 多), ("对外接口变了", 差), ("已还清，运行 --更新欠账 销账", 少)):
        if 条们:
            print(f"\n{标题}（{len(条们)}）：\n  " + "\n  ".join(条们))
    return 1 if 多 or 差 or 少 else 0


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
