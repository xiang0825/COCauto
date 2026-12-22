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
右箭头 = (515, 530)
战争地图点 = (51, 530)
最多看几个 = 15
加载最多看几次 = 24         # 换一座一般 5～14 秒；每次隔 0.7 秒，约等 25 秒
同场误差秒 = 3 * 3600
自己的重 = 5.0             # 同样强弱的对手打过几场，才跟总平均一样有分量
最少场次 = 3
好打星 = 1.5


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


def 我是几号(标签们, 玩家名: str | None) -> int | None:
    """我方地图上名字最像自己的那座；不够像或分不清就当不知道。"""
    if not 玩家名:
        return None
    分们 = sorted(((difflib.SequenceMatcher(None, 名.lower(), 玩家名.lower()).ratio(), 号) for 号, 名, _ in 标签们),
                reverse=True)
    if not 分们 or 分们[0][0] < 0.5 or (len(分们) > 1 and 分们[0][0] - 分们[1][0] < 0.2):
        return None
    return 分们[0][1]


def 看一座(图) -> dict:
    """一座基地：认出几座防空，多半是几本的（0＝没认出来）。"""
    from 模块.检测.防空识别 import 防空几本

    本们 = 防空几本(图, 图库 / "防空火箭")
    return {"防空": len(本们), "防空本": max(set(本们), key=lambda 本: (本们.count(本), 本)) if 本们 else 0}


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


def 预计星(项: dict, 强: int | None, 少拿: float) -> float:
    """这套阵容打这种对手大概几星：先用总平均推，打过同样强弱的越多越信自己的成绩。"""
    from 模块.学习 import 配兵探索

    底 = 配兵探索.公平均星(项, 少拿)
    if 强 is None:
        return min(3.0, 底)
    底 -= 少拿 * (强 - 拉平.平常占比)
    打过 = [星 for 星, 强弱 in 配兵探索._场们(项) if 强弱 == 强]
    return min(3.0, max(0.0, (自己的重 * 底 + sum(打过)) / (自己的重 + len(打过))))


def 选军队(统计表: dict, 强: int | None, 存着: dict[str, int], 少拿: float) -> tuple[str, float]:
    """(阵容, 预计星)；差不多好的先用已经存在格子里的，换起来快。没有打够场次的返回空。"""
    分们 = {名: 预计星(项, 强, 少拿) for 名, 项 in 统计表.items() if int((项 or {}).get("场次", 0) or 0) >= 最少场次}
    if not 分们:
        return "", 0.0
    最高 = max(分们.values())
    名 = max(分们, key=lambda 名: (分们[名] >= 最高 - 0.1 and 名 in 存着, 分们[名]))
    return 名, round(分们[名], 2)


def 出主意(对手们: list[dict], 统计表: dict, 存着: dict[str, int], 我号: int | None = None,
         几本: int | None = None) -> list[dict]:
    """按该先打的顺序排好。

    好打的先打，里面从靠前的打起（容易的留给队友），比自己排名还前的放后面；
    难打的从靠后的（弱一点的）打起；没看清的最后。
    """
    from 模块.学习 import 配兵探索

    少拿 = 配兵探索.打强敌少拿几星(统计表)
    果 = []
    for 项 in 定强弱(对手们, 几本):
        名, 星 = 选军队(统计表, 项["强"], 存着, 少拿)
        果.append({"号": 项["号"], "强": 项["强"], "阵容": 名, "格": 存着.get(名, 0), "预计星": 星,
                  "好打": bool(名) and 项["强"] is not None and 星 >= 好打星})

    def 排(项):
        比我强 = 我号 is not None and 项["号"] < 我号
        return (项["强"] is None, not 项["好打"], 比我强, 项["号"] if 项["好打"] else -项["号"])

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
    return "；".join(f"{名}的 {_串号(号们)}" for 名, 号们 in 段们 if 号们)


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
    难 = [项["号"] for 项 in 主意 if not 项["好打"] and 项["强"] is not None]
    if 头["好打"] and 难:
        说 += f"；{_串号(难)}比较难，放后面"
    return 说


# ---------------------------------------------------------------- 记录
def 读记录(库, 现在: float | None = None) -> dict:
    """这场部落战的侦察结果；过期（打完）的返回空。"""
    现在 = time.time() if 现在 is None else 现在
    记 = 日常公共.读取任务记录(库, 记录键) or {}
    return 记 if 记.get("对手") and float(记.get("战斗截止") or 0) > 现在 else {}


def 预告们(记: dict, 现在: float | None = None) -> list[tuple[float, str]]:
    """给总览页「接下来」：什么时候开打（打完）、先打谁。"""
    if not 记:
        return []
    截止 = float(记["战斗截止"])
    if 截止 - 24 * 3600 > (time.time() if 现在 is None else 现在):
        return [(截止 - 24 * 3600, f"部落战开打：{说主意(记.get('主意') or [], 短=True)}")]
    return [(截止, f"部落战结束：{说主意(记.get('主意') or [], 短=True)}")]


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


def _逐个看(上下文) -> tuple[list[dict], int]:
    """已经在侦察画面：从现在这个一直往右看一圈（最后一个再往右会回到 1 号）。返回 (看到的, 一共几个)。"""
    果: dict[int, dict] = {}
    上个 = 共 = 0

    def 换好了(图):
        数 = 第几个(_读文字(上下文, 图, 计数区域)) if 在侦察画面(图) else None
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
        看 = 看一座(图)
        if not 看["防空"]:
            _拉远(上下文)                         # 远近不对，或者基地还没画全：再看一次
            图 = _截图(上下文)
            看 = 看一座(图)
        果[上个] = {"号": 上个, **看}
        if len(果) >= 共 or not 在侦察画面(图) or 上下文.点击已确认安全按钮(*右箭头) is False:
            break
    return list(果.values()), 共


def 侦察一遍(上下文, 取玩家名=None) -> tuple[list[dict], int, int | None]:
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
    对手们, 共 = _逐个看(上下文)
    if 在侦察画面(_截图(上下文)):
        上下文.点击已确认安全按钮(*战争地图点)
        _等(上下文, _是地图, 次=加载最多看几次)
    return 对手们, 共, 我号


def 侦察并记下(上下文, 读到: dict, 取玩家名=None, 现在: float | None = None) -> dict | None:
    """由「看地图」在部落战地图上调用；做完还在地图上（出了岔子由它回主页）。"""
    from 任务流程.军队配置 import 军队格
    from 模块 import 账号档案
    from 模块.学习 import 配兵探索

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
    上下文._看部落战中 = True
    try:
        新, 共, 我号 = 侦察一遍(上下文, 取玩家名)
    except Exception:
        记录当前异常()
    finally:
        上下文._看部落战中 = False
    对手们 = list({项["号"]: 项 for 项 in [*(旧.get("对手") or ()), *新]}.values())      # 上次看过的留着
    if not 新:
        上下文.置脚本状态("部落战侦察：这次没看成，过一会儿再试")
        return None
    统计表 = ((配兵探索.读取探索状态(库) or {}).get("主世界") or {}).get("阵容统计") or {}
    存着 = {str(项.get("阵容") or ""): int(号) for 号, 项 in 军队格.读记录(库).items()}
    几本 = 账号档案.自己几本()
    我号 = 我号 or 旧.get("我号")
    主意 = 出主意(对手们, 统计表, 存着, 我号, 几本)
    记.update(对手=对手们, 主意=主意, 我号=我号, 几本=几本, 共=max(共, len(对手们)))
    日常公共.写入任务记录(库, 记录键, 记)
    上下文.置脚本状态(f"部落战侦察：看了 {len(对手们)}/{记['共']} 个对手，对 {几本 or 默认几本} 本来说{说对手(对手们, 几本)}")
    上下文.置脚本状态(f"部落战建议：{说主意(主意)}")
    if 要先存的(库, 现在):
        军队格._改记录(库, 下次检查时间=0)
    return 记
