"""部落战侦察（rc355）：把对手一个个看过，再说先打几号、用哪套军队、难不难（用户 12/23）。

侦察不花进攻次数。12/23 实机（准备日，进了名单的号）：
地图右边切到「敌军」→ 点一座基地 → 小窗里的「侦察」→ 下面写「3/10」，按右箭头看下一个 → 「战争地图」回来。
准备日看到的是对方平时的阵型（画面上写着「敌军战争基地阵型在战斗日可显示」），开打后摆法会变，防空等级不会变，
所以一场看一遍就够：每换一座要加载 5～10 秒，10 个对手 1～3 分钟。

只点「敌军」切换、敌方基地、「侦察」、右箭头、「战争地图」；认不出「侦察」两个字就不点，绝不点「进攻」。
部落战进攻不扣奖杯也不扣资源，两次机会不用就浪费，所以说的是「先打哪个」，难打的排在后面。
"""
from __future__ import annotations

import difflib
import re
import time
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常
from 任务流程.日常 import 日常公共
from 任务流程.日常.战斗糕点 import _截图, _读文字
from 模块.学习 import 拉平
from 模块.检测.防空识别 import 默认几本
from 模块.检测.页面识别器 import 页面识别器

记录键 = "clan_war_scout"
图库 = Path(__file__).resolve().parents[2] / "img"
敌我区域 = (712, 262, 772, 292)
切换点 = (740, 314)
标签区域 = (95, 135, 705, 545)
按钮区域 = (180, 380, 620, 560)
计数区域 = (340, 470, 460, 545)
座号区域 = (35, 20, 150, 46)          # 侦察画面左上「2. 某某」，只取前面的编号
右箭头 = (515, 530)
战争地图点 = (51, 530)
最多看几个 = 15
加载最多看几次 = 24         # 换一座一般 5～14 秒；每次隔 0.7 秒，约等 25 秒
同场误差秒 = 3 * 3600
# 12/23 用 738 场核对：两套主力打强对手各少拿 0.99、1.03 星，几乎没有「哪套专打强的」，
# 所以打过同样强弱的要攒到 30 场，才跟总平均一样有分量（rc366 以前是 5 场，几场运气就换阵容）。
自己的重 = 30.0
少场往平均靠 = 3.0          # 只打过几场的阵容先往大家的平均靠，别因为三场运气好就拿去打部落战
最少场次 = 3
平常难度, 难一格少几星, 自己走势的重 = 1.3, 1.0, 2.5      # 见 ``难度走势``：自己打多了就用自己的
好打星 = 1.5
每低一本多拿星 = 0.3        # 16 本号的记录：对手低一本约多拿 0.45 星；12/23 主号打低三本的只拿 2 星，算保守一点


# ---------------------------------------------------------------- 看画面
@lru_cache(maxsize=4)
def _模板(名: str):
    return cv2.imdecode(np.fromfile(str(图库 / "部落战地图" / f"{名}.png"), np.uint8), cv2.IMREAD_COLOR)


def _找(图, 名: str, 区域, 阈值: float = 0.9) -> tuple[int, int] | None:
    左, 上, 右, 下 = 区域
    板 = _模板(名)
    _, 分, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(图[上:下, 左:右], 板, cv2.TM_CCOEFF_NORMED))
    return (左 + x + 板.shape[1] // 2, 上 + y + 板.shape[0] // 2) if 分 >= 阈值 else None


def 侦察按钮(图) -> tuple[int, int] | None:
    return _找(图, "侦察", 按钮区域)


def 在侦察画面(图) -> bool:
    return 页面识别器._部落战侦察分数(图) >= 0.9


def 在哪一边(字们) -> str:
    """地图右边那个按钮写着要切去哪边：「敌军」＝现在看的是我方。"""
    全 = "".join(文 for 文, _ in 字们).replace("敵", "敌").replace("軍", "军")
    return "我方" if "敌军" in 全 else "敌方" if "我军" in 全 else ""


def 基地标签(字们) -> list[tuple[int, str, tuple[int, int]]]:
    """「2. 某某」→ [(2, 某某, 基地位置)]；名字在基地上方。"""
    果 = []
    for 文, (x, y) in 字们:
        中 = re.match(r"^\s*([1-9]\d?|[lI|])\s*[.．,，·]\s*(\S.*)$", str(文))
        if 中 and y + 48 < 540:
            果.append((int(中[1]) if 中[1].isdigit() else 1, 中[2].strip(), (int(x), int(y) + 48)))
    return 果


def 第几个(字们) -> tuple[int, int] | None:
    for 文, _ in 字们:
        中 = re.fullmatch(r"(\d{1,2})/(\d{1,2})", "".join(str(文).split()).replace("／", "/"))
        if 中 and 1 <= int(中[1]) <= int(中[2]) <= 50:
            return int(中[1]), int(中[2])
    return None


def 斜杠读歪(字们) -> tuple[int, int] | None:
    """「4/10」常被读成「4710」（12/23 现场图里两张）。一共几个是 5 的倍数，只有一种拆法才给。"""
    for 文, _ in 字们:
        文 = "".join(str(文).split())
        拆 = {
            (int(文[:-长 - 1]), int(文[-长:])) for 长 in (1, 2)
            if 文[-长 - 1:-长] in tuple("71lI|") and 文[:-长 - 1].isdigit() and 文[-长:].isdigit()
        }
        拆 = [(号, 共) for 号, 共 in 拆 if 共 % 5 == 0 and 1 <= 号 <= 共 <= 50]
        if len(拆) == 1:
            return 拆[0]
    return None


def 座号(字们) -> int:
    """左上角「2. 某某」前面的编号；读不出返回 0。"""
    for 文, _ in 字们[:1]:
        中 = re.match(r"^\s*(\d{1,2})(?:\s*[.．,，·]|$)", str(文))
        if 中:
            return int(中[1])
    return 0


def 认号(上下文, 图, 上个: int = 0, 共: int = 0) -> tuple[int, int] | None:
    """这是第几个。下面的计数读歪时，要跟左上角编号或「该轮到几号」对得上才算。

    12/23 04:23 就是 1 号的计数一直没读出来，多点了一下右箭头跳到 2 号，十个只记了九个。
    """
    字们 = _读文字(上下文, 图, 计数区域)
    if 数 := 第几个(字们):
        return 数
    歪, 编号 = 斜杠读歪(字们), 座号(_读文字(上下文, 图, 座号区域))
    该 = 上个 % 共 + 1 if 上个 and 共 else 0
    if 歪 and 歪[0] in (编号, 该) and 共 in (0, 歪[1]):
        return 歪
    return (编号, 共) if 编号 and 编号 == 该 else None


def 我是几号(标签们, 玩家名: str | None) -> int | None:
    """我方地图上名字最像自己的那座；不够像或分不清就当不知道。"""
    if not 玩家名:
        return None
    分们 = sorted(((difflib.SequenceMatcher(None, 名.lower(), 玩家名.lower()).ratio(), 号) for 号, 名, _ in 标签们),
                reverse=True)
    if not 分们 or 分们[0][0] < 0.5 or (len(分们) > 1 and 分们[0][0] - 分们[1][0] < 0.2):
        return None
    return 分们[0][1]


def 看一座(图, 几本: int | None = None) -> dict:
    """一座基地：认出几座防空、多半是几本的（0＝没认出来），要紧防御，对 ``几本`` 的号来说多难打。

    防空和要紧防御一样都没认出来，多半是没画全或没见过的样子，不给难度。
    """
    from 任务流程.主世界打鱼.对手难度 import 看对手
    from 任务流程.主世界打鱼.进攻 import 进攻任务
    from 模块.检测.防空识别 import 防空几本

    本们 = 防空几本(图, 图库 / "防空火箭")
    果 = {"防空": len(本们), "防空本": max(set(本们), key=lambda 本: (本们.count(本), 本)) if 本们 else 0}
    try:
        情况 = 看对手(图, 图库, [(点.x, 点.y) for 点 in 进攻任务.地图边界顶点], 几本)
    except Exception:
        记录当前异常()
        return 果
    return {**果, "防御": dict(情况.防御), "难度": 情况.难度} if 本们 or 情况.位置 else 果


# ---------------------------------------------------------------- 算：先打谁、用哪套
def 定强弱(对手们: list[dict], 几本: int | None = None) -> list[dict]:
    """每个对手的防空对自己（``几本``）来说 1 强 / 0 不强 / None 没看清。

    名单按强到弱排，拿来补认不准的：后面有防空强的，前面的只会更强；前面已经有不强的，后面认不出防空的
    （多半是低本）也当不强。
    """
    from 模块.检测.防空识别 import 外观本, 高级外观

    高本 = min(外观本[名] for 名 in 高级外观(几本))
    排 = sorted(对手们, key=lambda 项: 项["号"])
    强们 = [int(项["防空本"] >= 高本) if 项.get("防空本") else None for 项 in 排]
    最后强 = max((i for i, 强 in enumerate(强们) if 强 == 1), default=-1)
    果, 弱过 = [], False
    for i, (项, 强) in enumerate(zip(排, 强们)):
        强 = 1 if i <= 最后强 else 强
        弱过 = 弱过 or 强 == 0
        果.append({**项, "强": 0 if 强 is None and 弱过 else 强})
    return 果


def 难度走势(记录们: list[dict]) -> tuple[float, float]:
    """(平常打的对手多难, 难度每高 1 少拿几颗星)，用这个号自己最近的战斗档案算。

    难度公式是用 16 本号核对的；19 本号打得高、对手也难，22 场里看不出难一点就少拿星，所以要看自己的。
    场次少就用起步值，打得越多越信自己。排位、部落战的对手不一样，不算进来。
    """
    from 任务流程.主世界打鱼.对手难度 import 只知防空

    点们 = []
    for 项 in 记录们[-200:]:
        难, 高 = 项.get("难度"), 项.get("高级防空数")
        if 难 is None and isinstance(高, int):
            难 = 只知防空[max(0, min(高, 4))]
        if 难 is not None and 项.get("星数") is not None and not 项.get("排位") and not 项.get("部落战"):
            点们.append((float(难), float(项["星数"])))
    if len(点们) < 8:
        return 平常难度, 难一格少几星
    均难, 均星 = (sum(列) / len(点们) for 列 in zip(*点们))
    上 = sum((难 - 均难) * (均星 - 星) for 难, 星 in 点们) + 自己走势的重 * 难一格少几星
    下 = sum((难 - 均难) ** 2 for 难, _ in 点们) + 自己走势的重
    return round(均难, 2), round(min(1.5, max(0.0, 上 / 下)), 2)


def _大家平均(统计表: dict, 少拿: float) -> float:
    from 模块.学习 import 配兵探索

    们 = [(int(项.get("场次", 0) or 0), 配兵探索.公平均星(项, 少拿)) for 项 in 统计表.values() if 项]
    总 = sum(场 for 场, _ in 们)
    return sum(场 * 星 for 场, 星 in 们) / 总 if 总 else 1.0


def 预计星(项: dict, 强: int | None, 少拿: float, 难度差: float | None = None, 大家: float | None = None) -> float:
    """这套阵容打这种对手大概几星。

    先用总平均（场次少的往 ``大家`` 靠），再按这家比平常难多少扣（``难度差``，单位是星；没认过难度就按防空强弱扣），
    最后看这套打同样强弱的对手是不是一直比预计好或差。
    """
    from 模块.学习 import 配兵探索

    均, 场 = 配兵探索.公平均星(项, 少拿), int(项.get("场次", 0) or 0)
    底 = 均 if 大家 is None else (均 * 场 + 大家 * 少场往平均靠) / (场 + 少场往平均靠)
    按强弱 = 0.0 if 强 is None else 少拿 * (强 - 拉平.平常占比)
    打过 = [星 - (底 - 按强弱) for 星, 强弱 in 配兵探索.近期各场(项) if 强弱 == 强] if 强 is not None else []
    底 -= 按强弱 if 难度差 is None else 难度差
    return min(3.0, max(0.0, 底 + sum(打过) / (自己的重 + len(打过))))


def 选军队(统计表: dict, 强: int | None, 存着: dict[str, int], 少拿: float,
          难度差: float | None = None) -> tuple[str, float]:
    """(阵容, 预计星)；差不多好的先用已经存在格子里的，换起来快。没有打够场次的返回空。"""
    大家 = _大家平均(统计表, 少拿)
    分们 = {名: 预计星(项, 强, 少拿, 难度差, 大家) for 名, 项 in 统计表.items()
          if int((项 or {}).get("场次", 0) or 0) >= 最少场次}
    if not 分们:
        return "", 0.0
    最高 = max(分们.values())
    名 = max(分们, key=lambda 名: (分们[名] >= 最高 - 0.1 and 名 in 存着, 分们[名]))
    return 名, round(分们[名], 2)


def 出主意(对手们: list[dict], 统计表: dict, 存着: dict[str, int], 我号: int | None = None,
         几本: int | None = None, 走势: tuple[float, float] | None = None) -> list[dict]:
    """按该先打的顺序排好。

    好打的先打，里面从靠前的打起（容易的留给队友），比自己排名还前的放后面；
    难打的从难度低的打起，没认过难度就从靠后的（弱一点的）打起；没看清的最后。
    """
    from 模块.学习 import 配兵探索

    少拿 = 配兵探索.打强敌少拿几星(统计表)
    平常, 每格 = 走势 or (平常难度, 难一格少几星)
    from 模块.检测.防空识别 import 外观本, 高级外观

    不强的本 = min(外观本[名] for 名 in 高级外观(几本)) - 1
    果, 本 = [], 0
    for 项 in 定强弱(对手们, 几本):
        难 = 项.get("难度")
        难 = None if 难 is None else float(难)
        本 = int(项.get("防空本") or 0) or 本                  # 名单由强到弱，没认出防空的不会比前一家高
        名, 星 = 选军队(统计表, 项["强"], 存着, 少拿, None if 难 is None else (难 - 平常) * 每格)
        if 名 and 本 and 难 is None and 项["强"] == 0:
            星 = round(min(3.0, 星 + 每低一本多拿星 * max(0, 不强的本 - 本)), 2)
        看清 = 项["强"] is not None or 难 is not None
        果.append({"号": 项["号"], "强": 项["强"], "难度": 难, "阵容": 名, "格": 存着.get(名, 0), "预计星": 星,
                  "看清": 看清, "好打": bool(名) and 看清 and 星 >= 好打星})

    def 排(项):
        比我强 = 我号 is not None and 项["号"] < 我号
        if 项["好打"]:
            return (False, False, 比我强, 0.0, 项["号"])
        return (not 项["看清"], True, 比我强, 项["难度"] if 项["难度"] is not None else 9.0, -项["号"])

    return sorted(果, key=排)


def _串号(号们: list[int]) -> str:
    """[2,3,4,7] → 「2～4、7 号」。"""
    段们: list[list[int]] = []
    for 号 in sorted(号们):
        if 段们 and 号 == 段们[-1][-1] + 1:
            段们[-1].append(号)
        else:
            段们.append([号])
    return "、".join(str(段[0]) if len(段) == 1 else f"{段[0]}～{段[-1]}" for 段 in 段们) + " 号"


def 说对手(对手们: list[dict], 几本: int | None = None) -> str:
    定 = 定强弱(对手们, 几本)
    段们 = [(名, [项["号"] for 项 in 定 if 项["强"] == 强]) for 名, 强 in (("防空强", 1), ("防空不强", 0), ("没看清", None))]
    难 = [f"{项['号']} 号 {float(项['难度']):.1f}" for 项 in 定 if 项.get("难度") is not None]
    return "；".join([f"{名}的 {_串号(号们)}" for 名, 号们 in 段们 if 号们] + (["难度 " + "、".join(难)] if 难 else []))


def 说打算(记: dict, 短: bool = False) -> str:
    """照用户定的规矩说：先打对号，没把握就留到最后半小时。没认出自己排第几时，只给「先打谁」的建议。"""
    from 模块 import 部落战排班

    主意, 我号 = 记.get("主意") or [], 记.get("我号")
    对 = next((项 for 项 in 主意 if 项["号"] == 我号 and 项["阵容"]), None)
    if 对 is None:
        return 说主意(主意, 短)
    if 对["预计星"] < 部落战排班.高星:
        return f"对号 {我号} 号预计 {对['预计星']:.1f} 星，没把握，留到最后半小时看一轮再打"
    用 = f"第 {对['格']} 格【{对['阵容']}】" if 对["格"] else f"【{对['阵容']}】（还没存进格子）"
    return f"先打对号 {我号} 号，用{用}，预计 {对['预计星']:.1f} 星" + ("" if 短 else "；另一次留到最后半小时看一轮再用")


def 说主意(主意: list[dict], 短: bool = False) -> str:
    if not 主意 or not 主意[0]["阵容"]:
        return "还没有打够场次的阵容，先不给建议"
    头 = 主意[0]
    用 = f"第 {头['格']} 格【{头['阵容']}】" if 头["格"] else f"【{头['阵容']}】（还没存进格子）"
    说 = f"先打 {头['号']} 号，用{用}，预计 {头['预计星']:.1f} 星"
    if 短:
        return 说
    if not 头["好打"]:
        说 += "，不好打，但进攻不扣东西，机会别浪费"
    难 = [项["号"] for 项 in 主意 if not 项["好打"] and 项.get("看清", 项["强"] is not None)]
    if 头["好打"] and 难:
        说 += f"；{_串号(难)}比较难，放后面"
    return 说


# ---------------------------------------------------------------- 记录
def 读记录(库, 现在: float | None = None) -> dict:
    """这场部落战的侦察结果；过期（打完）的返回空。"""
    现在 = time.time() if 现在 is None else 现在
    记 = 日常公共.读取任务记录(库, 记录键) or {}
    return 记 if 记.get("对手") and float(记.get("战斗截止") or 0) > 现在 else {}


def 预告们(记: dict, 现在: float | None = None, 进攻记: dict | None = None) -> list[tuple[float, str]]:
    """给总览页「接下来」：什么时候开打（打完）、先打谁。``进攻记``：开了自动打时，自己这场的进攻记录。"""
    from 模块 import 部落战排班

    if not 记:
        return []
    截止 = float(记["战斗截止"])
    回来 = 截止 - 部落战排班.最后半小时
    if (进攻记 and abs(float(进攻记.get("战斗截止") or 0) - 截止) <= 同场误差秒 and 部落战排班.剩几次(进攻记)
            and 回来 > (time.time() if 现在 is None else 现在)):
        return [(回来, f"部落战最后半小时：还剩 {部落战排班.剩几次(进攻记)} 次，看一轮再打")]
    if 截止 - 24 * 3600 > (time.time() if 现在 is None else 现在):
        return [(截止 - 24 * 3600, f"部落战开打：{说打算(记, 短=True)}")]
    return [(截止, f"部落战结束：{说打算(记, 短=True)}")]


def 该侦察(库, 读到: dict, 现在: float) -> bool:
    """一场看一遍；没看全的下次再看。准备日、开打后各最多试 3 次。"""
    if 读到.get("观战") or 读到.get("状态") not in ("准备日", "战斗日") or int(读到.get("剩余秒") or 0) < 1800:
        return False
    记 = 日常公共.读取任务记录(库, 记录键) or {}
    if abs(float(记.get("战斗截止") or 0) - _战斗截止(读到, 现在)) > 同场误差秒:
        return True
    没看全 = len(记.get("对手") or ()) < min(最多看几个, int(记.get("共") or 1))
    return 没看全 and (记.get("阶段") != 读到["状态"] or int(记.get("试过") or 0) < 3)


def _战斗截止(读到: dict, 现在: float) -> float:
    return 现在 + int(读到["剩余秒"]) + (24 * 3600 if 读到["状态"] == "准备日" else 0)


def 要先存的(库, 现在: float | None = None) -> list[str]:
    """部落战用得上、还没存进格子的阵容；军队格空闲时先存它们。"""
    from 任务流程.军队配置 import 军队格

    存着 = {str(项.get("阵容") or "") for 项 in 军队格.读记录(库).values()}
    名们 = [str(项.get("阵容") or "") for 项 in 读记录(库, 现在).get("主意") or ()]
    return [名 for 名 in dict.fromkeys(名们) if 名 and 名 not in 存着]


# ---------------------------------------------------------------- 走一遍
def _等(上下文, 认, 次: int = 6, 每次: int = 700):
    for _ in range(次):
        上下文.脚本延时(每次)
        图 = _截图(上下文)
        if 图 is not None and (果 := 认(图)):
            return 图, 果
    return None, None


def _是地图(图) -> bool:
    return 页面识别器._部落战地图分数(图) >= 0.85


def _拉远(上下文) -> None:
    """侦察画面沿用上次看村庄的远近，拉近着就认不出防空（12/23 实机 10 家一座都没认出）。"""
    try:
        上下文.设备.游戏内拉远视距(次数=2)
    except Exception:
        记录当前异常()
    上下文.脚本延时(400)


def _逐个看(上下文, 几本: int | None = None) -> tuple[list[dict], int]:
    """已经在侦察画面：从现在这个一直往右看一圈（最后一个再往右会回到 1 号）。返回 (看到的, 一共几个)。"""
    果: dict[int, dict] = {}
    上个 = 共 = 0

    def 换好了(图):
        数 = 认号(上下文, 图, 上个, 共) if 在侦察画面(图) else None
        return 数 if 数 and 数[0] != 上个 else None

    while len(果) < 最多看几个:
        图, 数 = _等(上下文, 换好了, 次=加载最多看几次)
        if not 数 and 上个 and 在侦察画面(_截图(上下文)):      # 右箭头没点上，再点一次
            上下文.点击已确认安全按钮(*右箭头)
            图, 数 = _等(上下文, 换好了, 次=加载最多看几次)
        if not 数 or 数[0] in 果:
            break
        上下文.脚本延时(500)                       # 编号先变，基地晚一点才画全
        图 = _截图(上下文)
        if not 共:
            _拉远(上下文)
            图 = _截图(上下文)
        上个, 共 = 数
        看 = 看一座(图, 几本)
        if not 看["防空"]:
            _拉远(上下文)                         # 远近不对，或者基地还没画全：再看一次
            图 = _截图(上下文)
            看 = 看一座(图, 几本)
        果[上个] = {"号": 上个, **看}
        if len(果) >= 共 or not 在侦察画面(图) or 上下文.点击已确认安全按钮(*右箭头) is False:
            break
    return list(果.values()), 共


def 侦察一遍(上下文, 取玩家名=None, 几本: int | None = None) -> tuple[list[dict], int, int | None]:
    """从部落战地图出发，看完回到部落战地图。返回 (对手们, 一共几个, 我是几号)。"""
    图 = _截图(上下文)
    边, 我号 = 在哪一边(_读文字(上下文, 图, 敌我区域)), None
    if 边 == "我方":
        我号 = 我是几号(基地标签(_读文字(上下文, 图, 标签区域)), 取玩家名() if 取玩家名 else None)
        上下文.点击已确认安全按钮(*切换点)
        图, _ = _等(上下文, lambda 图: _是地图(图) and 在哪一边(_读文字(上下文, 图, 敌我区域)) == "敌方")
        if 图 is None:
            return [], 0, 我号
        上下文.脚本延时(800)
        图 = _截图(上下文)
    elif 边 != "敌方":
        return [], 0, None
    标签们 = sorted(基地标签(_读文字(上下文, 图, 标签区域)))
    钮 = None
    for _, _, 点 in 标签们[:2]:
        上下文.点击已确认安全按钮(*点)
        _, 钮 = _等(上下文, 侦察按钮, 次=4)
        if 钮:
            break
    if not 钮:
        return [], 0, 我号
    上下文.点击已确认安全按钮(*钮)
    if _等(上下文, 在侦察画面, 次=加载最多看几次)[0] is None:
        return [], 0, 我号
    对手们, 共 = _逐个看(上下文, 几本)
    if 在侦察画面(_截图(上下文)):
        上下文.点击已确认安全按钮(*战争地图点)
        _等(上下文, _是地图, 次=加载最多看几次)
    return 对手们, 共, 我号


def 算主意(库, 记: dict) -> list[dict]:
    """用现在的战绩和现在的军队格算；真要打之前也重算一遍，格子可能已经换了别的军队。"""
    from 任务流程.主世界打鱼 import 战斗档案
    from 任务流程.军队配置 import 军队格
    from 模块.学习 import 配兵探索

    统计表 = ((配兵探索.读取探索状态(库) or {}).get("主世界") or {}).get("阵容统计") or {}
    存着 = {str(项.get("阵容") or ""): int(号) for 号, 项 in 军队格.读记录(库).items()}
    return 出主意(记["对手"], 统计表, 存着, 记.get("我号"), 记.get("几本"), 难度走势(战斗档案.读取()))


def 侦察并记下(上下文, 读到: dict, 取玩家名=None, 现在: float | None = None) -> dict | None:
    """由「看地图」在部落战地图上调用；做完还在地图上（出了岔子由它回主页）。"""
    from 任务流程.军队配置 import 军队格
    from 模块 import 账号档案

    现在 = time.time() if 现在 is None else 现在
    库 = 上下文.数据库
    if not 该侦察(库, 读到, 现在):
        return None
    旧 = 日常公共.读取任务记录(库, 记录键) or {}
    截止 = _战斗截止(读到, 现在)
    同场 = abs(float(旧.get("战斗截止") or 0) - 截止) <= 同场误差秒
    旧 = 旧 if 同场 else {}
    记 = {**旧, "战斗截止": 截止, "阶段": 读到["状态"], "时间": 现在,
         "试过": (int(旧.get("试过") or 0) if 旧.get("阶段") == 读到["状态"] else 0) + 1}
    日常公共.写入任务记录(库, 记录键, 记)
    新, 共, 我号 = [], 0, None
    几本 = 账号档案.自己几本()
    上下文._看部落战中 = True
    try:
        新, 共, 我号 = 侦察一遍(上下文, 取玩家名, 几本)
    except Exception:
        记录当前异常()
    finally:
        上下文._看部落战中 = False
    对手们 = list({项["号"]: 项 for 项 in [*(旧.get("对手") or ()), *新]}.values())      # 上次看过的留着
    if not 新:
        上下文.置脚本状态("部落战侦察：这次没看成，过一会儿再试")
        return None
    记.update(对手=对手们, 我号=我号 or 旧.get("我号"), 几本=几本, 共=max(共, len(对手们)))
    记["主意"] = 算主意(库, 记)
    日常公共.写入任务记录(库, 记录键, 记)
    上下文.置脚本状态(f"部落战侦察：看了 {len(对手们)}/{记['共']} 个对手，对 {几本 or 默认几本} 本来说{说对手(对手们, 几本)}")
    上下文.置脚本状态(f"部落战建议：{说打算(记)}")
    if 要先存的(库, 现在):
        军队格._改记录(库, 下次检查时间=0)
    return 记
