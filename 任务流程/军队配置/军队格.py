"""军队格（rc354）：整套军队存进游戏里的 8 格「已保存的配置」，换阵容时点一下「使用」。

以前换一套要一个个点兵、点法术，一次 3 分半；攻城列表打不开、天使的卡认不出时还会缺一块。
做法是从 coc.py 学来的「军队分享链接」（12/23 实机）：

- 链接里写好每种兵、法术、攻城、援兵的个数，游戏开着时打开它，约 1 秒弹「将军队保存为新配置」；
- 点某一格的「保存军队」就存进去，跳到「已保存的配置」页；
- 链接里没写英雄，直接「使用」会把 4 个英雄都拿下来。先点那格的「编辑」（和军队页一个样，返回就自动存好），
  把英雄逐个补上——游戏记得每个英雄的装备和战宠——大守护者按空军/地面换成飞行/地面；
- 以后换阵容只点那格的「使用」，兵、法术、攻城、英雄一起换好，约 10 秒。

用户 12/23 定：8 格都给程序用，存战绩最好的阵容，援兵也放进去。盖掉不是程序存的那格之前先截图留在本机
（账号档案/军队格原样）。空闲时一次存一套，不动现在的军队；部落战开打后看过对方阵型再换，才来得及。

任何一步对不上：返回 None，照旧一个个点兵。绝不点奖章或宝石补援军、删除、分享。
"""
from __future__ import annotations

import re
import time
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常
from 任务流程.军队配置 import 兵种资料, 出战英雄
from 任务流程.日常 import 日常公共
from 模块.公共 import 任务端口

任务键 = "army_slots"
链接头 = "https://link.clashofclans.com/en?action=CopyArmy&army="
链接样式 = re.compile(r"https://link\.clashofclans\.com/en\?action=CopyArmy&army=[a-z0-9_-]{4,400}")
兵基数, 法术基数 = 4_000_000, 26_000_000
# 程序里的叫法和游戏编号表不一样的（霸天巨人在表里是另一种活动兵）
特别编号 = {"霸天巨人": 4_000_029, "毒药法术": 26_000_009}

页签_我的军队, 页签_已保存 = (160, 63), (400, 63)
返回箭头 = (43, 54)                     # 「编辑」页左上角：返回就自动存好
弹窗标题区域 = (270, 40, 530, 78)
强化按钮区域 = (540, 95, 755, 140)      # 「强化军队」「强化英雄」，只有「我的军队」页有
英雄人数区域 = (12, 122, 64, 150)
援兵容量区域 = {"兵": (366, 434, 412, 458), "法术": (440, 434, 476, 458), "攻城": (498, 434, 527, 458)}
列表可见y = (96, 565)
格间差 = {"保存军队": (96, 112), "使用": (28, 48), "编辑": (76, 94)}      # 按钮中心比格子名字低多少
同一英雄最大差 = 18.0
空格最大起伏 = 14.0                     # 空格子灰度起伏 8.8，放了兵的 ≥26
每次运行最多失败 = 2
换掉至少好 = 5.0                       # 评分（和学习页一样的分）至少高这么多，才去换掉存着的
最多格数 = 8

空中兵 = {"飞龙", "雷龙", "飞龙宝宝", "苍蝇", "气球兵", "龙骑士", "天狗", "超级飞龙"}


# ---------------------------------------------------------------- 编号和链接
def 编号(名: str) -> int | None:
    """兵种、法术、攻城的游戏编号；表里没有返回 None。"""
    if 名 in 特别编号:
        return 特别编号[名]
    from 模块 import 账号档案

    叫 = re.split(r"[（(]", 兵种资料.显示名(名))[0]
    基 = 法术基数 if 名 in 兵种资料.法术映射 else 兵基数
    候选 = [
        号 for 号, 资料 in 账号档案.编号表().items()
        if 号 // 1_000_000 == 基 // 1_000_000 and 资料.get("名") == 叫 and 资料.get("村") == "主世界"
    ]
    return min(候选) if 候选 else None


def _段(单位: dict[str, int], 基: int) -> str | None:
    项们 = []
    for 名, 数 in 单位.items():
        号 = 编号(名)
        if 号 is None or int(数) <= 0:
            return None
        项们.append(f"{int(数)}x{号 - 基}")
    return "-".join(项们)


def 拼链接(计划: dict[str, dict], 援兵: dict[str, dict] | None = None) -> str | None:
    """{兵种/法术/攻城: {名: 个数}} → 分享链接；有一个编号查不到就返回 None。"""
    兵 = {**计划.get("兵种", {}), **计划.get("攻城", {})}
    if not 计划.get("兵种"):
        return None
    段们 = []
    for 字, 单位, 基 in (
        ("i", (援兵 or {}).get("兵"), 兵基数), ("d", (援兵 or {}).get("法术"), 法术基数),
        ("u", 兵, 兵基数), ("s", 计划.get("法术"), 法术基数),
    ):
        if not 单位:
            continue
        段 = _段(单位, 基)
        if 段 is None:
            return None
        段们.append(字 + 段)
    链 = 链接头 + "".join(段们)
    return 链 if 链接样式.fullmatch(链) else None


# ---------------------------------------------------------------- 算出每种几个
def _解锁了(档, 生效超级兵=()) -> set[int]:
    """账号档案里 1 级以上的兵、法术、攻城编号；正在启用的超级兵也算。"""
    号们 = {
        项.编号 for 类 in ("兵种", "法术", "攻城器械") for 项 in 档.某类(类, "主世界") if 项.等级 > 0
    }
    return 号们 | {号 for 名 in 生效超级兵 if (号 := 编号(名))}


def 算计划(配置: dict, 容量: dict, 关键, 解锁: set[int], 按个数分配) -> dict | None:
    """把占比换成确切个数；缺关键兵、编号查不到、法术或兵放不满都返回 None（走老办法）。"""
    from 任务流程.军队配置.编辑军队 import 阵容占用

    if any(名 not in (配置.get("兵种") or {}) or 编号(名) not in 解锁 for 名 in 关键):
        return None
    计划 = {}
    for 区 in ("兵种", "法术", "攻城"):
        要 = {名: 数 for 名, 数 in (配置.get(区) or {}).items() if 编号(名) in 解锁}
        if not 要:
            if 区 == "攻城":
                continue
            return None
        上限 = int((容量.get(区) or (0, 0))[1])
        if 上限 <= 0:
            if 区 == "攻城":
                continue
            return None
        人口 = {名: 兵种资料.人口(名) for 名 in 要}
        if 区 == "兵种":
            分 = 兵种资料.按权重分配(要, 上限, 人口)
            分 = 兵种资料.补上凑数兵(分, 上限, 人口)
        else:
            分 = 按个数分配(要, 上限, 人口)
        占 = 阵容占用(分)
        if not 分 or 占 is None or 占 > 上限 or (区 != "攻城" and 占 != 上限):
            return None
        计划[区] = {名: int(数) for 名, 数 in 分.items()}
    return 计划


def 是空军(兵: dict) -> bool:
    总 = sum(数 * 兵种资料.人口(名) for 名, 数 in 兵.items())
    return sum(数 * 兵种资料.人口(名) for 名, 数 in 兵.items() if 名 in 空中兵) >= 总 * 0.6 > 0


def 配援兵(计划: dict, 容量: dict, 解锁: set[int]) -> dict | None:
    """援兵跟着主力走：空军带雷龙和气球，地面带大雪怪；法术先狂暴再冰冻；攻城跟自己的一样。"""
    from 任务流程.军队配置.编辑军队 import 阵容占用

    兵 = 计划.get("兵种") or {}
    总 = 阵容占用(兵) or 0
    if not 总 or not 容量.get("兵"):
        return None
    空 = 是空军(兵)
    结果 = {"兵": {}, "法术": {}}

    def 塞(格, 名们, 剩):
        for 名, 最多 in 名们:
            占 = 兵种资料.人口(名)
            if 剩 < 占 or 编号(名) not in 解锁:
                continue
            数 = min(最多, 剩 // 占)
            结果[格][名] = 结果[格].get(名, 0) + 数
            剩 -= 数 * 占
        return 剩

    主力 = (("雷龙", 1), ("飞龙", 1), ("气球兵", 99), ("苍蝇", 99)) if 空 else (
        ("大雪怪", 99), ("巨石投手", 99), ("法师", 99))
    塞("兵", (*主力, ("弓箭手", 99)), int(容量["兵"][1]))
    if 容量.get("法术"):
        塞("法术", (("狂暴法术", 1), ("冰冻法术", 99), ("急速法术", 99), ("毒药法术", 99)), int(容量["法术"][1]))
    if 容量.get("攻城"):
        塞("兵", [(名, 99) for 名 in (*(计划.get("攻城") or {}), "攻城战车")], int(容量["攻城"][1]))
    return 结果 if 结果["兵"] else None


# ---------------------------------------------------------------- 看画面
def 读字(任务, 图, 区域=(0, 0, 800, 600)) -> list[tuple[str, int, int]]:
    """区域里的字和中心位置。"""
    左, 上, 右, 下 = 区域
    try:
        返回 = 任务.上下文.获取OCR引擎()(图[上:下, 左:右])
    except Exception:
        记录当前异常()
        return []
    行 = 返回[0] if isinstance(返回, tuple) else 返回
    return [
        (re.sub(r"\s+", "", str(项[1])), round(sum(点[0] for 点 in 项[0]) / len(项[0])) + 左,
         round(sum(点[1] for 点 in 项[0]) / len(项[0])) + 上)
        for 项 in 行 or []
    ]


页头 = (0, 36, 800, 142)                # 标题、页签、「强化军队」都在这一条


def 读格字(任务, 图) -> list[tuple[str, int, int]]:
    """只读左边的格子名和右边的按钮，拼成窄图一次识别：比读整张图快一倍多。"""
    上, 下 = 90, 578
    左宽, 右起 = 262, 694
    窄 = np.hstack([图[上:下, :左宽], 图[上:下, 右起:782]])
    return [(文, x if x < 左宽 else x - 左宽 + 右起, y + 上) for 文, x, y in 读字(任务, 窄, (0, 0, 窄.shape[1], 窄.shape[0]))]


def 是存入窗(字们) -> bool:
    return any("保存为新" in 文 and 270 <= x <= 530 and 40 <= y <= 78 for 文, x, y in 字们)


def 是已保存页(字们) -> bool:
    """三个页签都在，而且没有「我的军队」页才有的「强化军队」。"""
    页签 = {文 for 文, _, y in 字们 if 40 <= y <= 85}
    return any("已保存" in 文 for 文 in 页签) and any("精选" in 文 for 文 in 页签) and not any(
        "强化" in 文 and 95 <= y <= 140 for 文, _, y in 字们)


def _空格子(图, 按钮y: int) -> bool:
    块 = 图[max(列表可见y[0], 按钮y - 55):min(列表可见y[1], 按钮y + 35), 60:680]
    return 块.shape[0] >= 60 and float(cv2.cvtColor(块, cv2.COLOR_BGR2GRAY).std()) < 空格最大起伏


def 名字的号(文: str) -> int:
    """「军队配置3」「导入的军队配置7」→ 3、7；不是格子名返回 0。字偶尔认错一个，编号不会。"""
    命中 = re.search(r"配置(\d{1,2})$", 文)
    return int(命中[1]) if 命中 else 0


def 认格子(图, 字们, 按钮: str) -> list[dict]:
    """这一屏里按钮和名字都看得到的格子，从上到下。空格子的号是 0（只有「存入」窗会给）。"""
    低, 高 = 格间差[按钮]
    名们 = [(文, y) for 文, x, y in 字们 if x < 260 and y >= 列表可见y[0] and 名字的号(文)]
    结果 = []
    for 文, x, y in sorted(字们, key=lambda 项: 项[2]):
        if 文 != 按钮 or not 700 <= x <= 775:
            continue
        对 = [名 for 名, 名y in 名们 if 低 <= y - 名y <= 高]
        if len(对) == 1:
            结果.append({"号": 名字的号(对[0]), "名": 对[0], "点": (x, y)})
        elif not 对 and 按钮 == "保存军队" and _空格子(图, y):
            结果.append({"号": 0, "名": "", "点": (x, y)})
    return 结果


def 挑一格(看到: dict[int, str], 有空: bool, 记录: dict, 同套: int = 0) -> int | None:
    """存进第几格：同一套原来那格 → 空格（返回 0）→ 不是程序存的 → 程序存的里战绩最差的。"""
    if 同套 and 同套 in 看到:
        return 同套
    if 有空:
        return 0
    别人的 = [号 for 号 in 看到 if str(号) not in 记录]
    if 别人的:
        return min(别人的, key=lambda 号: (not 看到[号].startswith("导入"), -号))
    return min(看到, key=lambda 号: (float(记录[str(号)].get("分") or 0), float(记录[str(号)].get("时间") or 0)), default=None)


# ---------------------------------------------------------------- 点
def _停了(任务) -> bool:
    return bool(任务._已请求停止())


def _点(任务, 点, 等: int = 900) -> bool:
    return not _停了(任务) and 任务.上下文.点击(*点, 延时=等, 是否精确点击=True) is not False


def _竖滑(任务, 往下: bool = True) -> bool:
    设备 = 任务.上下文.设备
    甲, 乙 = (470, 180) if 往下 else (180, 470)
    a, b = 设备.参考坐标转设备坐标(400, 甲), 设备.参考坐标转设备坐标(400, 乙)
    if _停了(任务):
        return False
    设备.执行(["shell", "input", *设备._输入显示参数(), "swipe",
             str(a[0]), str(a[1]), str(b[0]), str(b[1]), "600"], timeout=10)
    任务.上下文.脚本延时(700)
    return not _停了(任务)


def _等(任务, 条件, 秒: float = 5.0):
    """反复截图读字直到条件成立，返回 (图, 字们)；超时返回 None。"""
    截止 = time.monotonic() + 秒
    while not _停了(任务):
        图 = 任务._截图()
        字们 = 读字(任务, 图, 页头)
        if 条件(字们):
            return 图, 字们
        if time.monotonic() >= 截止:
            return None
        任务.上下文.脚本延时(300)
    return None


def _翻找(任务, 按钮: str, 要: int | None, 往下: bool = True):
    """一屏屏翻。要=None：翻到第一个空格或到底，返回 ({号: 名}, 空格|None)；要=几号：返回那格。"""
    看到, 上一张 = {}, None
    for _ in range(最多格数 + 2):
        图 = 任务._截图()
        for 格 in 认格子(图, 读格字(任务, 图), 按钮):
            if 要 is None and not 格["号"]:
                return 看到, 格
            if 要 and 格["号"] == 要:
                return 格
            if 格["号"]:
                看到.setdefault(格["号"], 格["名"])
        if 上一张 is not None and float(np.abs(图[100:560].astype(np.int16) - 上一张[100:560]).mean()) < 1.5:
            break
        上一张 = 图.astype(np.int16)
        if not _竖滑(任务, 往下):
            break
    return (看到, None) if 要 is None else None


def _找格(任务, 按钮: str, 号: int) -> dict | None:
    """窗不一定从头开始：先看眼前，再往下翻，没有再往上翻。"""
    return _翻找(任务, 按钮, 号) or _翻找(任务, 按钮, 号, 往下=False)


def _留底(任务, 名: str) -> None:
    """盖掉不是程序存的那格之前，先把这一屏截图留在本机。"""
    try:
        from 模块 import 多账号隔离

        目录 = 多账号隔离.当前账号档案目录(创建=False) / "军队格原样"
        目录.mkdir(parents=True, exist_ok=True)
        好, 码 = cv2.imencode(".png", 任务._截图())
        if 好:
            (目录 / f"{time.strftime('%Y%m%d_%H%M%S')}_{名}.png").write_bytes(码.tobytes())
    except Exception:
        记录当前异常()


def _存进窗里(任务, 记录: dict, 同套: int = 0) -> int:
    """「将军队保存为新配置」窗开着时：挑一格存进去，返回存进第几格；没存成返回 0。"""
    看到: dict[int, str] = {}
    格 = _找格(任务, "保存军队", 同套) if 同套 else None
    if 格 is None:
        看到, 格 = _翻找(任务, "保存军队", None)
        号 = 挑一格(看到, 格 is not None, 记录)
        if 号 is None:
            return 0
        格 = 格 if 号 == 0 else _找格(任务, "保存军队", 号)
        if 格 is None:
            return 0
    if 格["号"] and str(格["号"]) not in 记录:
        _留底(任务, 格["名"])
        任务.上下文.置脚本状态(f"军队格：第 {格['号']} 格原来不是程序存的，截图留底后换成新的")
    图 = 任务._截图()
    x, y = 格["点"]
    if not any(项["号"] == 格["号"] and abs(项["点"][1] - y) <= 3 for 项 in 认格子(图, 读格字(任务, 图), "保存军队")):
        return 0                                             # 还在滑，或画面变了
    if 日常公共.区域含宝石图标(图, (x - 60, y - 60, x + 45, y + 30)):
        return 0
    if not _点(任务, 格["点"], 400):
        return 0
    for _ in range(12):
        存到 = 存到哪格(读字(任务, 任务._截图()), 格["号"], 看到)
        if 存到:
            return 存到
        任务.上下文.脚本延时(300)
    return 0


def 存到哪格(字们, 原号: int, 看到) -> int:
    """存好后跳到「已保存的配置」页，存进的那格会在画面里。提示一闪就没，读不到就看编号。

    盖掉旧格子编号不变；存进空格，画面里多出来的那个就是。
    """
    if 是存入窗(字们):
        return 0
    for 文, _, _ in 字们:
        if "保存至" in 文 and 名字的号(文):
            return 名字的号(文)
    if not 是已保存页(字们):
        return 0
    现 = {名字的号(文) for 文, x, y in 字们 if x < 260 and y >= 列表可见y[0]} - {0}
    if 原号:
        return 原号 if 原号 in 现 else 0
    多 = 现 - set(看到)
    return 多.pop() if len(多) == 1 else 0


def _换页签(任务, 已保存: bool) -> bool:
    if not _点(任务, 页签_已保存 if 已保存 else 页签_我的军队, 700):
        return False
    return _等(任务, 是已保存页 if 已保存 else 在我的军队页, 4) is not None


def 在我的军队页(字们) -> bool:
    return any("强化" in 文 and 95 <= y <= 140 for 文, _, y in 字们) and any(
        "我的军" in 文 or "我的軍" in 文 for 文, _, y in 字们 if y <= 85)


def _使用(任务, 号: int) -> bool:
    """「已保存的配置」页：点这一格的「使用」，回到「我的军队」页才算。"""
    格 = _找格(任务, "使用", 号)
    if 格 is None:
        return False
    x, y = 格["点"]
    if 日常公共.区域含宝石图标(任务._截图(), (x - 45, y - 18, x + 45, y + 18)) or not _点(任务, 格["点"], 700):
        return False
    上下文 = 任务.上下文
    for _ in range(12):
        if _停了(任务):
            return False
        字们 = 读字(任务, 任务._截图())
        确定 = 使用确认窗(字们)
        if 确定:
            # 点击护栏默认拦所有两个按钮的弹窗；上面已核对过标题，只放行这一下。
            上下文._移除部队确认中 = True
            try:
                if not _点(任务, 确定, 700):
                    return False
            finally:
                上下文._移除部队确认中 = False
        elif 在我的军队页(字们):
            return True
        上下文.脚本延时(300)
    return False


def 使用确认窗(字们) -> tuple[int, int] | None:
    """部落城堡里已经有援军时会问「使用该军队配置？」（12/23 实机）：返回「确定」的位置，别的窗返回 None。"""
    全 = "".join(文 for 文, _, _ in 字们)
    if not re.search(r"使用[该該][军軍][队隊隧]配置", 全) or re.search(r"[宝寶]石|[购購][买買]|花[费費]|[奖獎]章", 全):
        return None
    点 = [(x, y) for 文, x, y in 字们 if 文 in ("确定", "確定") and 420 <= x <= 560 and 300 <= y <= 420]
    return 点[0] if len(点) == 1 else None


def _打开编辑(任务, 号: int) -> bool:
    """「已保存的配置」页：点这一格的「编辑」，标题是「编辑…配置N」才算。"""
    格 = _找格(任务, "编辑", 号)
    if 格 is None or not _点(任务, 格["点"], 900):
        return False
    return _等(任务, lambda 字们: 是编辑格页(字们, 号), 4) is not None


def 是编辑格页(字们, 号: int) -> bool:
    return any(文.startswith(("编辑", "編輯")) and 名字的号(文) == 号 for 文, x, y in 字们 if 40 <= y <= 78 and 250 <= x <= 550)


# ---------------------------------------------------------------- 英雄
卡块 = {"战宠": (452, 500, -34, 34), "装备": (503, 548, -36, 36), "标": (162, 182, 14, 36)}


def 记英雄卡(图) -> list[dict | None]:
    """四个出战格各自的战宠、装备、右上角小标；空格子是 None。

    看装备那一块平不平：空格子起伏是 0，放了英雄的 ≥25（开着小窗变暗也是）。
    不看英雄本身：小窗会盖住右边几格，飞龙公爵又是一身白。
    """
    结果 = []
    for x in 出战英雄.英雄卡x:
        卡 = {键: 图[上:下, max(0, x + 左):x + 右].astype(np.int16).copy() for 键, (上, 下, 左, 右) in 卡块.items()}
        结果.append(卡 if float(卡["装备"].max(axis=2).std()) > 10 else None)
    return 结果


def 能上场的卡(图) -> list[dict | None]:
    """同上，升级中（灰）的也当没有：补英雄时不用等他。"""
    灰 = set(出战英雄.灰英雄格(图))
    return [None if 序 in 灰 else 卡 for 序, 卡 in enumerate(记英雄卡(图))]


def _差(甲, 乙) -> float:
    """两块图平均差多少；四个格子间距不是整数，左右错开一两个像素取最小的。"""
    if 甲.shape != 乙.shape or 甲.shape[1] < 8:
        return 255.0
    宽 = 甲.shape[1]
    return min(
        float(np.abs(甲[:, 2:宽 - 2] - 乙[:, 2 + 移:宽 - 2 + 移]).mean()) for 移 in (-2, -1, 0, 1, 2)
    )


def 同一个英雄(甲: dict | None, 乙: dict | None) -> bool:
    """装备、战宠、小标都一样才算（12/23 实机：同一个 ≤10，不同的 ≥28）。"""
    return bool(甲 and 乙) and all(_差(甲[键], 乙[键]) < 同一英雄最大差 for 键 in 卡块)


@lru_cache(maxsize=1)
def _守护者小标() -> dict:
    目录 = Path(__file__).resolve().parents[2] / "img" / "军队页"
    图们 = {名: cv2.imdecode(np.fromfile(str(目录 / f"守护者_{名}.png"), np.uint8), cv2.IMREAD_COLOR)
          for 名 in ("地面", "飞行")}
    return {名: 图 for 名, 图 in 图们.items() if 图 is not None}


def 守护者模式(图) -> tuple[int, str] | None:
    """大守护者在第几格、是「地面」（靴子）还是「飞行」（翅膀）；没带他返回 None。"""
    for 序, x in enumerate(出战英雄.英雄卡x):
        块 = 图[158:187, x + 8:min(图.shape[1], x + 40)]
        分 = {名: float(cv2.matchTemplate(块, 模, cv2.TM_CCOEFF_NORMED).max()) for 名, 模 in _守护者小标().items()}
        名 = max(分, key=分.get, default="")
        if 名 and 分[名] >= 0.8:
            return 序, 名
    return None


def 调守护者(任务, 空军: bool) -> bool:
    """空军用飞行、地面军用地面：他得跟着部队走，光环才罩得住。返回有没有改。

    选择窗里两种模式挨着，先地面后飞行；改完要在卡上看到对的小标才算。
    """
    要 = "飞行" if 空军 else "地面"
    现 = 守护者模式(任务._截图())
    if 现 is None or 现[1] == 要:
        return False
    from 任务流程.军队配置.编辑军队 import 关闭按钮

    if not _点(任务, (出战英雄.英雄卡x[现[0]], 300), 700):
        return False
    窗 = 任务._截图()
    偏 = 任务._选择窗偏移(窗, "选择英雄")
    if 偏 is None:
        return False
    现在x = [x for x in (原 + 偏 for 原 in 出战英雄.选项x) if _打着绿勾(窗, x)]
    隔 = 出战英雄.选项x[1] - 出战英雄.选项x[0]
    能点 = 出战英雄.可选英雄(窗, 偏)
    目标 = [点 for 点 in 能点 if len(现在x) == 1 and abs(点[0] - 现在x[0] - (隔 if 空军 else -隔)) <= 4]
    改了 = False
    if 目标 and _点(任务, 目标[0], 700):
        改了 = 守护者模式(任务._截图()) == (现[0], 要)
        if not 改了:                                   # 点到别的英雄了，点回原来那个
            _点(任务, (现在x[0], 目标[0][1]), 700)
    _点(任务, 关闭按钮, 700)
    return 改了


def _打着绿勾(图, x: int) -> bool:
    块 = cv2.cvtColor(图[出战英雄.选项勾y[0]:出战英雄.选项勾y[1], x - 9:x + 9], cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(int)
    return 块.size > 0 and float(
        ((块[:, 0] >= 35) & (块[:, 0] <= 85) & (块[:, 1] > 100) & (块[:, 2] > 120)).mean()) >= 0.15


def _英雄人数(任务) -> tuple[int, int] | None:
    from 任务流程.军队配置.编辑军队 import 抹掉红色感叹号, 解析人口

    return 解析人口(任务._OCR文本(抹掉红色感叹号(任务._截图(), 英雄人数区域), 英雄人数区域))


def 灰的王(任务) -> int:
    """几个出战格里是正在升级的王：灰着上不了场，游戏的「4/4」却把他算进去。"""
    return len(出战英雄.灰英雄格(任务._截图()))


def 补回英雄(任务, 原来: list) -> tuple[int, int]:
    """空着的、王在升级灰着的出战格逐个补：先找跟原来一模一样的（装备战宠都对），没有就放一个能上场的。

    返回 (现在几个, 跟原来一样的几个)。
    """
    from 任务流程.军队配置.编辑军队 import 关闭按钮

    上下文 = 任务.上下文
    还没回 = [卡 for 卡 in 原来 if 卡]
    一样, 图 = 0, 任务._截图()
    现, 灰 = 记英雄卡(图), set(出战英雄.灰英雄格(图))
    for 卡 in 现:
        for 序, 旧 in enumerate(还没回):
            if 同一个英雄(卡, 旧):
                还没回.pop(序)
                一样 += 1
                break
    for 序, x in enumerate(出战英雄.英雄卡x):
        if _停了(任务):
            break
        if 现[序] is not None and 序 not in 灰:
            continue
        if not _点(任务, (x, 300 if 序 in 灰 else 340), 700):
            break
        窗 = 任务._截图()
        偏 = 任务._选择窗偏移(窗, "选择英雄")
        if 偏 is None:
            上下文.置脚本状态("军队格：点了空的英雄格，没看到「选择英雄」窗，先不补了")
            break
        放上 = False
        for 点 in 出战英雄.可选英雄(窗, 偏):
            if not _点(任务, 点, 700):
                break
            后 = 任务._截图()
            卡 = 记英雄卡(后)[序]
            if 卡 is None or 序 in 灰 and 点 in 出战英雄.可选英雄(后, 偏):      # 没换上去
                continue
            放上 = True
            对上 = next((号 for 号, 旧 in enumerate(还没回) if 同一个英雄(卡, 旧)), None)
            if 对上 is not None:
                还没回.pop(对上)
                一样 += 1
                break
            if not 还没回:
                break
        _点(任务, 关闭按钮, 700)                 # 只关小窗
        if not 放上:
            break
    人数 = _英雄人数(任务)
    return (人数[0] if 人数 else sum(1 for 卡 in 记英雄卡(任务._截图()) if 卡)), 一样


# ---------------------------------------------------------------- 核对
def 核对(任务, 计划: dict) -> dict | None:
    """容量和计划一致；卡片认得出时逐项也要一致。返回配兵结果，不对返回 None。"""
    from 任务流程.军队配置.编辑军队 import 阵容占用

    容量表 = {}
    for 区, 单位 in 计划.items():
        容量 = 任务._读取人口(区)
        if not 容量 or 容量[0] != 阵容占用(单位) or (区 != "攻城" and 容量[0] != 容量[1]):
            任务.上下文.置脚本状态(f"军队格：{区}应该是 {阵容占用(单位)}，读到 {容量}，不算换好")
            return None
        快照, 说明 = 任务._读取分区阵容(区)
        if 快照 and 快照["单位"] != 单位:
            任务.上下文.置脚本状态(f"军队格：{区}和计划不一样，不算换好")
            return None
        if not 快照:
            任务.上下文.置脚本状态(f"军队格：{区}个数对得上，卡片没认全（{说明}）")
        容量表[区] = list(容量)
    return {
        "配置": {名: 数 for 单位 in 计划.values() for 名, 数 in 单位.items()},
        "人口": 容量表.get("兵种"), "分区容量": 容量表,
    }


# ---------------------------------------------------------------- 记录
def 读记录(库) -> dict[str, dict]:
    """格子号 → {签名, 阵容, 计划, 时间}。每个号各记各的。"""
    格们 = (日常公共.读取任务记录(库, 任务键) or {}).get("格")
    return {str(号): dict(项) for 号, 项 in 格们.items() if isinstance(项, dict)} if isinstance(格们, dict) else {}


def _改记录(库, **值) -> None:
    日常公共.写入任务记录(库, 任务键, {**(日常公共.读取任务记录(库, 任务键) or {}), **值})


def _记一格(库, 号: int, 项: dict) -> None:
    格们 = {键: 值 for 键, 值 in 读记录(库).items() if 值.get("签名") != 项.get("签名")}
    格们[str(号)] = {**项, "时间": time.time()}
    _改记录(库, 格=格们)


def _忘掉(库, 号: int) -> None:
    _改记录(库, 格={键: 值 for 键, 值 in 读记录(库).items() if 键 != str(号)})


def _阵容统计(库) -> dict:
    from 模块.学习 import 配兵探索

    return ((配兵探索.读取探索状态(库) or {}).get("主世界") or {}).get("阵容统计") or {}


def _评分(统计: dict, 阵容: str) -> float:
    from 模块.学习 import 配兵探索

    项 = 统计.get(阵容) or {}
    return float(配兵探索.计算阵容评分(项, "主世界")) if int(项.get("场次", 0) or 0) else 0.0


def 带上战绩(库, 格们: dict) -> dict:
    """每格补上这套阵容现在的评分：8 格都满时先换掉打得最差的。"""
    try:
        统计 = _阵容统计(库)
        return {号: {**项, "分": _评分(统计, str(项.get("阵容") or ""))} for 号, 项 in 格们.items()}
    except Exception:
        记录当前异常()
        return 格们


# ---------------------------------------------------------------- 主流程
def _能用(上下文) -> bool:
    return (
        getattr(上下文, "数据库", None) is not None
        and callable(getattr(getattr(上下文, "设备", None), "打开军队链接", None))
        and int(getattr(上下文, "_军队格失败次数", 0) or 0) < 每次运行最多失败
    )


def _记失败(上下文) -> None:
    上下文._军队格失败次数 = int(getattr(上下文, "_军队格失败次数", 0) or 0) + 1


def _回到我的军队(任务) -> bool:
    """换到一半不成时，回到「我的军队」页好接着用老办法；回不去就从主页重新打开。"""
    if 在我的军队页(读字(任务, 任务._截图(), 页头)) or _换页签(任务, 已保存=False):
        return True
    任务._退出到主世界()
    return bool(任务._打开编辑页())


def _打开链接(任务, 链: str) -> bool:
    任务.上下文.设备.打开军队链接(链)
    任务.上下文.脚本延时(900)
    return _等(任务, 是存入窗, 6) is not None


def _援兵容量(任务) -> dict:
    from 任务流程.军队配置.编辑军队 import 抹掉红色感叹号, 解析人口

    图 = 任务._截图()
    return {键: 解析人口(任务._OCR文本(抹掉红色感叹号(图, 区), 区)) for 键, 区 in 援兵容量区域.items()}


def _想一遍(任务, 配置: dict, 关键) -> tuple[dict, str] | None:
    """在「我的军队」页：算出这套要几个、拼好链接；不能用格子的返回 None。"""
    from 模块 import 账号档案
    from 模块.学习 import 配兵探索

    if set(配置) - {"兵种", "法术", "攻城"}:
        return None
    档 = 账号档案.读取最新()
    容量 = {区: 任务._读取人口(区) for 区 in ("兵种", "法术", "攻城")}
    if 档 is None or not 容量["兵种"] or not 容量["法术"]:
        return None
    解锁 = _解锁了(档, 配兵探索.生效的超级兵(任务.上下文.数据库))
    计划 = 算计划(配置, 容量, tuple(关键), 解锁, 任务._按个数分配)
    链 = 拼链接(计划, 配援兵(计划, _援兵容量(任务), 解锁)) if 计划 else None
    return (计划, 链) if 链 else None


def _存一套(任务, 签名: str, 阵容: str, 计划: dict, 链: str, 原来: list) -> int:
    """开链接 → 存进一格 → 在「编辑」页补英雄、核对 → 返回。不动现在的军队。返回第几格，没成返回 0。

    做完停在「已保存的配置」页。
    """
    上下文 = 任务.上下文
    库, 记录 = 上下文.数据库, 读记录(上下文.数据库)
    同套 = next((int(号) for 号, 项 in 记录.items() if 项.get("签名") == 签名), 0)
    if not _打开链接(任务, 链):
        return 0
    号 = _存进窗里(任务, 带上战绩(库, 记录), 同套)
    if not 号:
        return 0
    _忘掉(库, 号)                                 # 补好英雄、核对过才记，半成品不拿来用
    if _等(任务, 是已保存页, 4) is None or not _打开编辑(任务, 号):
        return 0
    有几, 一样 = 补回英雄(任务, 原来)
    空军 = 是空军(计划["兵种"])
    if 调守护者(任务, 空军):
        上下文.置脚本状态(f"军队格：大守护者改成{'飞行' if 空军 else '地面'}模式，跟着{'空军' if 空军 else '地面部队'}走")
    对 = 核对(任务, 计划)
    if not _点(任务, 返回箭头, 700) or _等(任务, 是已保存页, 4) is None or 对 is None or not 有几:
        return 0
    _记一格(库, 号, {"签名": 签名, "阵容": 阵容, "计划": 计划})
    上下文.置脚本状态(f"军队格：【{阵容}】存进第 {号} 格，英雄 {有几} 个，{一样} 个和原来的装备战宠一样")
    return 号


def 换上(任务, 配置: dict, 关键=()) -> dict | None:
    """在「我的军队」页调用。换好返回配兵结果；返回 None 就照旧一个个点；返回空字典表示页面乱了，这轮别动。"""
    from 任务流程.军队配置.编辑军队 import 配置签名

    上下文 = 任务.上下文
    if not _能用(上下文):
        return None
    try:
        想 = _想一遍(任务, 配置, 关键)
        if 想 is None:
            return None
    except Exception:
        记录当前异常()
        return None
    计划, 链 = 想
    开始, 阵容 = time.monotonic(), str(getattr(getattr(上下文, "设置", None), "阵容预设", "") or "")
    签名 = 配置签名(配置)
    try:
        号 = next((int(号) for 号, 项 in 读记录(上下文.数据库).items()
                  if 项.get("签名") == 签名 and 项.get("计划") == 计划), 0)
        原来 = 能上场的卡(任务._截图())
        for 新存 in ((False, True) if 号 else (True,)):
            if 新存:
                号 = _存一套(任务, 签名, 阵容, 计划, 链, 原来)
            elif not _换页签(任务, 已保存=True):
                continue
            结果 = 核对(任务, 计划) if 号 and _使用(任务, 号) else None
            if 结果:
                人数 = _英雄人数(任务)
                # 存的时候有王在升级，那一格是空的；或者存的王现在去升级了，灰着占位置，数起来还是 4/4：
                # 12/24 02:42 格子里的大守护者在升级，刚升好的女皇没上场，少带一个王打
                if 人数 and 人数[0] < 4 or 灰的王(任务):
                    补回英雄(任务, 原来)
                上下文._上次补英雄没得换, 上下文._上次补英雄时间 = False, 0.0      # 换过一套，以前看的不算数
                上下文.置脚本状态(f"军队格：点第 {号} 格的「使用」换好【{阵容}】，用时 {time.monotonic() - 开始:.0f} 秒")
                return 结果
            上下文.置脚本状态("军队格：这次没换成" + ("" if 新存 else "，重新存一次"))
            if not _回到我的军队(任务):
                _记失败(上下文)
                return {}
    except Exception as 异常:
        记录当前异常()
        上下文.置脚本状态(f"军队格出错：{异常}")
        if not _回到我的军队(任务):
            _记失败(上下文)
            return {}
    _记失败(上下文)
    上下文.置脚本状态("军队格：改用一个个点兵")
    return None


# ---------------------------------------------------------------- 空闲时把好阵容存满 8 格
def 该存哪套(库, 候选: list[str], 先存=()) -> tuple[str, str]:
    """(阵容, 原因)；都存好了返回空。打过的按战绩从高到低，再到还没打过的；8 格满了只换明显更好的。

    ``先存``：部落战侦察过、用得上的（rc355），排最前，满了只要比最差的好就换。
    """
    from 任务流程.军队配置 import 阵容预设
    from 任务流程.军队配置.编辑军队 import 配置签名

    统计, 记录 = _阵容统计(库), 读记录(库)
    已存 = {项.get("签名") for 项 in 记录.values()}
    差们 = sorted((_评分(统计, str(项.get("阵容") or "")) for 项 in 记录.values()))
    for 名 in sorted(候选, key=lambda 名: (名 not in 先存, -_评分(统计, 名))):
        if 名 not in 阵容预设.预设映射 or 配置签名(阵容配置(名)) in 已存:
            continue
        分 = _评分(统计, 名)
        if len(记录) < 最多格数:
            return 名, "部落战要用" if 名 in 先存 else "打过，按战绩排" if 分 else "还没打过，先备着"
        if 分 > 差们[0] + (0 if 名 in 先存 else 换掉至少好):
            return 名, f"比存着的最差那套好（{分:.0f} 对 {差们[0]:.0f}）"
    return "", ""


def 阵容配置(名: str) -> dict:
    from 任务流程.军队配置 import 阵容预设

    方 = 阵容预设.预设映射[名]
    return {"兵种": dict(方.兵种权重), "法术": dict(方.法术个数), **({"攻城": {方.攻城: 1}} if 方.攻城 else {})}


def 空闲存一套(上下文) -> bool:
    """每日例行里调用：一次存一套，不动现在的军队。存满或没得存就半天后再看。"""
    from 任务流程.军队配置 import 阵容预设
    from 任务流程.军队配置.编辑军队 import 编辑军队任务, 配置签名
    from 模块 import 账号档案
    from 模块.学习 import 配兵探索

    库 = 上下文.数据库

    def 记(秒: float, 说明: str, 成功: bool = True) -> bool:
        _改记录(库, 下次检查时间=time.time() + 秒, 上次=说明)
        上下文.置脚本状态(f"军队格：{说明}")
        setattr(上下文, "_最近日常说明", f"军队格：{说明}")
        return 成功

    if not _能用(上下文) or getattr(上下文.设置, "是否自动配置军队", False) is not True:
        return 记(6 * 3600, "没开自动配兵或这台打不开链接，不存")
    跳过 = (日常公共.读取任务记录(库, 任务键) or {}).get("存不了") or {}
    全部 = 配兵探索.候选主世界阵容(账号档案.读取最新(), 配兵探索.生效的超级兵(库))
    候选 = [名 for 名 in 配兵探索.加上变种(配兵探索.读取探索状态(库), "主世界", 全部)
          if float(跳过.get(名) or 0) < time.time() and ("·" not in 名 or _评分(_阵容统计(库), 名))]      # 变种打过了才存
    名, 原因 = 该存哪套(库, 候选, 任务端口.取("要先存的")(库))
    if not 名:
        return 记(12 * 3600, f"该存的都存好了（{len(读记录(库))} 格）")
    上下文.置脚本状态(f"军队格：把【{名}】存进游戏里（{原因}），不动现在的军队")
    任务, 号 = 编辑军队任务(上下文), 0
    try:
        if 任务._打开编辑页():
            配置 = 阵容配置(名)
            想 = _想一遍(任务, 配置, 阵容预设.预设映射[名].关键兵种)
            if 想:
                号 = _存一套(任务, 配置签名(配置), 名, *想, 能上场的卡(任务._截图()))
    except Exception:
        记录当前异常()
    finally:
        try:
            任务._退出到主世界()
        finally:
            任务._结束编辑状态()
    if not 号:
        _改记录(库, 存不了={**跳过, 名: time.time() + 24 * 3600})
        return 记(1800, f"【{名}】没存成，明天再试", 成功=False)
    return 记(600, f"【{名}】存在第 {号} 格")
