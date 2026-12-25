"""每场主世界战斗留一行长期档案，改打法前先用数据验证。

「战斗学习」只留最近 20 场，不够判断打法好坏。2026-12-12 用 53 场回放发现：
“从离大本营近的一侧进攻”和星数没有关系，“从下边进攻胜率高”换一批 115 场也不
成立——两个想法都差点凭感觉改进去。这里把对手布局和结果一起存下来。

战斗结束后才计算，不占进攻时间；只记录，不参与任何决策；失败不影响回营。

rc204 起每场多记：打法、排位能拿几杯、丢星原因、怎么结束的、什么时候下完兵、奖励选了
什么，另留战斗过程小图和搜到的对手图。截图上有别人的名字，只留在本机，不能放进仓库。
"""
from __future__ import annotations

import json
import math
import os
import shutil
import time
from pathlib import Path

import numpy as np

from 工具包.异常记录 import 记录当前异常
from 工具包.运行路径 import 打包版数据根目录
from 模块.公共.进攻坐标逻辑计算 import 地图边界边, 地图边界顶点
from 模块.学习 import 战斗时间线
from 模块.学习.评估 import 丢星原因, 排位杯数, 现在的打法

文件名 = "战斗档案.jsonl"
截图目录名 = "对手基地"
最多截图数 = 300
过程目录名 = "战斗过程"      # 每场约 2~3 MB
最多过程数 = 60
最佳另留几场 = 10           # 打得最漂亮的几场不随旧图一起删，留着看回放
搜到目录名 = "搜到的基地"      # 以后教程序认建筑用，留原始大小
最多搜到数 = 500
进攻侧防空距离 = 190


def 档案目录() -> Path | None:
    """正式版写用户数据目录；源码运行默认不写，实测时用环境变量指定。"""
    指定 = os.environ.get("COC_BATTLE_ARCHIVE_DIR")
    if 指定:
        return Path(指定)
    根 = 打包版数据根目录()
    return 根 / "数据集" / "战斗档案" if 根 is not None else None


def 当前账号键() -> str:
    """现在这个游戏账号的槽键；战绩按它分开算，两个号的阵容不混着比。"""
    try:
        from 模块 import 多账号隔离

        return 多账号隔离.当前激活槽键()
    except Exception:
        return "default"


def 程序版本() -> str:
    from 工具包.版本管理 import _获取版本文件路径

    try:
        return Path(_获取版本文件路径()).read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return ""


def _写图(文件: Path, 图像, 质量: int) -> None:
    import cv2

    成功, 数据 = cv2.imencode(".jpg", 图像, [cv2.IMWRITE_JPEG_QUALITY, 质量])
    if 成功:
        文件.parent.mkdir(parents=True, exist_ok=True)
        文件.write_bytes(数据.tobytes())


def 正式场(上下文) -> bool:
    """排位和部落战：用最稳的那套打，不拿来试新做法，也不混进平时的成绩里比。"""
    return any(getattr(上下文, 名, False) is True for 名 in ("_本场为排位赛", "_本场为部落战"))


def 留对手图(上下文) -> None:
    """搜到的每个对手（包括跳过的）留一张原始大小的图；没打包或出错就跳过。"""
    目录 = 档案目录()
    原图 = getattr(getattr(上下文, "op", None), "_原始截图缓存", None)
    if 目录 is None or not isinstance(原图, np.ndarray):
        return
    try:
        子目录 = 目录 / 搜到目录名
        _写图(子目录 / f"{int(time.time() * 1000)}.jpg", 原图, 85)
        for 旧图 in sorted(子目录.glob("*.jpg"))[:-最多搜到数]:
            旧图.unlink(missing_ok=True)
    except Exception as 异常:
        上下文.置脚本状态(f"对手截图没存成，不影响搜索：{异常}")


def _最佳场次(目录: Path, 场次名: set[str]) -> set[str]:
    """这些场里三星、抢得最多的几场。"""
    def 抢到(项):
        利 = 项.get("战利品") if isinstance(项.get("战利品"), dict) else {}
        return sum(int(利.get(名) or 0) for 名 in ("金币", "圣水"))

    好 = [项 for 项 in 读取(目录, 全部账号=True) if str(项.get("时间")) in 场次名 and int(项.get("星数") or 0) >= 3]
    好.sort(key=抢到, reverse=True)
    return {str(项["时间"]) for 项 in 好[:最佳另留几场]}


def _存过程(目录: Path, 时间: int, 线) -> None:
    根 = 目录 / 过程目录名
    本场 = 根 / str(时间)
    本场.mkdir(parents=True, exist_ok=True)
    for 秒, 数据 in 线.图:
        (本场 / f"{int(秒):03d}.jpg").write_bytes(数据)
    旧的 = sorted((项 for 项 in 根.iterdir() if 项.is_dir()), key=lambda 项: 项.name)[:-最多过程数]
    留着 = _最佳场次(目录, {项.name for 项 in 旧的}) if 旧的 else set()
    for 项 in 旧的:
        if 项.name in 留着:
            continue
        shutil.rmtree(项, ignore_errors=True)


不记的建筑 = frozenset({"金矿", "圣水收集器", "暗黑重油钻井", "兵营", "训练营", "暗黑训练营", "实验室", "铁匠铺", "战宠小屋", "英雄殿堂",
                  "法术工厂", "暗黑法术工厂", "攻城机器工坊", "小队训练营", "帮手小屋", "小博木屋", "精制台"})


def _记整村(记录: dict, 活) -> None:
    """整村识别认出来的防御和仓库：{名称: [[x, y], …]}，以后学挑对手、学从哪边打用。没认完就不记。"""
    try:
        if not isinstance(活, dict) or not 活["完"].is_set() or not 活["建"]:
            return
        表: dict[str, list] = {}
        for 项 in 活["建"]:
            if 项.名称 not in 不记的建筑:
                表.setdefault(项.名称, []).append([项.x, 项.y])
        记录["整村"], 记录["整村秒"] = 表, 活["秒"]
        if 记录.get("大本营") is None and 表.get("大本营"):
            记录["大本营"] = 表["大本营"][0]
    except Exception:
        记录当前异常()


def 到边距离(点, 边) -> float:
    一, 二 = 边
    长 = math.hypot(二.x - 一.x, 二.y - 一.y)
    return abs((二.x - 一.x) * (一.y - 点[1]) - (一.x - 点[0]) * (二.y - 一.y)) / max(1.0, 长)


def 分析布局(图像, 图片库, 方向: str, 边表: dict, 顶点) -> dict:
    """大本营和防空的位置，以及它们离进攻侧多远（像素）。"""
    from 模块 import 账号档案
    from 模块.公共 import 任务端口
    from 模块.检测.大本营识别 import 查找大本营
    from 模块.检测.防空识别 import 查找防空火箭

    多边形 = [(点.x, 点.y) for 点 in 顶点]
    大本营 = 查找大本营(图像, Path(图片库) / "大本营", 多边形)
    防空 = [(x, y) for x, y, _ in 查找防空火箭(图像, Path(图片库) / "防空火箭", 多边形)]
    情况 = 任务端口.取("看对手")(图像, 图片库, 多边形, 账号档案.自己几本())
    结果 = {
        "大本营": list(大本营[:2]) if 大本营 else None,
        "防空": [list(点) for 点 in 防空],
        "防空数": len(防空),
        "高级防空数": 情况.高级防空,
        "难度": 情况.难度,
        "标志塔": list(情况.标志),
        "防御": 情况.防御,
        "防御位": [list(项) for 项 in 情况.位置],
    }
    if 方向 in 边表:
        结果["进攻侧防空数"] = sum(到边距离(点, 边表[方向]) < 进攻侧防空距离 for 点 in 防空)
        if 大本营:
            各边 = {名: round(到边距离(大本营, 边)) for 名, 边 in 边表.items()}
            结果["进攻侧到大本营"] = 各边[方向]
            结果["比最近侧远"] = 各边[方向] - min(各边.values())
    结果.update(_只记的防御(图像, 图片库, 边表.get(方向), 多边形))
    return 结果


def _只记的防御(图像, 图片库, 边, 多边形) -> dict:
    """空气炮（含朝向、有几座正对进攻侧）和天弩：现在核对不出和战果有关，先记着，场次多了再看。"""
    from 工具包.异常记录 import 记录当前异常
    from 模块.检测 import 空气炮识别, 防御识别

    try:
        炮们 = 空气炮识别.查找空气炮(图像, Path(图片库) / "空气炮", 多边形)
        弩们 = 防御识别.查找防御(图像, Path(图片库) / "防御_只记", 多边形)
    except Exception:      # 只是多记一点，认不了不能丢掉整条档案
        记录当前异常()
        return {}
    果 = {"空气炮": [[炮.x, 炮.y, 炮.朝向] for 炮 in 炮们], "天弩": [[弩.x, 弩.y, 弩.款] for 弩 in 弩们]}
    if 边 and 炮们:
        中点 = ((边[0].x + 边[1].x) / 2, (边[0].y + 边[1].y) / 2)
        对着 = [空气炮识别.正对(炮, 中点) for 炮 in 炮们]
        果["正对进攻侧的空气炮"] = None if None in 对着 else sum(对着)
    return 果


def _保存截图(目录: Path, 时间: int, 图像) -> None:
    截图目录 = 目录 / 截图目录名
    _写图(截图目录 / f"{时间}.jpg", 图像, 88)
    for 旧图 in sorted(截图目录.glob("*.jpg"))[:-最多截图数]:
        旧图.unlink(missing_ok=True)


def _当前英雄战宠快照(现在: float | None = None) -> dict | None:
    """只读提取最新账号档案里的英雄与战宠战力快照，供后续复盘不同战宠配置下的星数变化。"""
    try:
        from 模块 import 知识库, 账号档案

        档 = 账号档案.读取最新()
        if 档 is None:
            return None
        摘要 = 知识库.英雄战宠战力摘要(档, 现在=现在)
        if not 摘要.get("可用英雄") and not 摘要.get("可用战宠"):
            return None
        return {
            "可用英雄": 摘要["可用英雄"],
            "升级中英雄": 摘要["升级中英雄"],
            "可用战宠": 摘要["可用战宠"],
            "升级中战宠": 摘要["升级中战宠"],
            "战宠均级": 摘要["战宠均级"],
            "战宠满配": 摘要["战宠满配"],
        }
    except Exception:
        return None


def _地面打法项(地面, 铺开宽: float, 几个方向: int = 1) -> dict:
    """低本地面兵这场怎么下的（见 地面打法.py）；几本也记上，升了本以后不混着比。想铺开却没铺成的照真的宽度记。"""
    if not isinstance(地面, dict):
        return {}
    from 模块 import 账号档案
    from 模块.学习 import 地面打法

    真的 = {**地面, "铺开": 地面打法.实际铺开(地面.get("铺开"), 铺开宽)}
    if "几边" in 地面:
        真的["几边"] = "打两边" if 几个方向 > 1 else "打一边"
    return {"地面打法": 真的, "自己几本": 账号档案.自己几本()}


def 保存(上下文, 学习记录: dict, 图片库=None) -> dict | None:
    """把本场结果和布局追加成一行；没有开战截图或目录时跳过。"""
    图像 = getattr(上下文, "_本场对手基地画面", None)
    线 = getattr(上下文, "_战斗时间线", None)
    from 模块 import 账号档案

    上下文._本场对手基地画面 = 上下文._战斗时间线 = None      # 每场只写一次，也避免错配到下一场
    上下文._本场高级防空数 = None
    战斗时间线.停止收图(上下文)
    目录 = 档案目录()
    if 目录 is None or not isinstance(图像, np.ndarray):
        return None
    try:
        方向们 = 学习记录.get("实际投放方向") or 学习记录.get("方向") or []
        方向 = str(方向们[0]) if len(方向们) == 1 else ""
        图片库 = 图片库 or Path(__file__).resolve().parents[2] / "img"
        记录 = {
            "时间": int(学习记录.get("时间") or time.time()),
            "版本": 程序版本(),
            "账号": 当前账号键(),
            "打法": getattr(上下文, "本场打法", "") or 现在的打法,
            "选中概率": float(getattr(上下文, "本场打法概率", 0) or 1.0),
            "参加比较": getattr(上下文, "本场参加比较", False) is True,
            "原本方向": getattr(上下文, "本场原本方向", "") or 方向,
            "下兵顺序": getattr(上下文, "本场下兵顺序", "") or None,
            **_地面打法项(getattr(上下文, "本场地面打法", None), float(getattr(上下文, "_本场铺开宽", 0.0) or 0.0),
                      int(getattr(上下文, "本场进攻方向数量", 1) or 1)),
            "技能时机": getattr(上下文, "_主世界技能学习策略", "") or None,
            # 王上场后技能真正点出去的有几个（倒下前没放出来就是白带）。
            "放出技能": len(getattr(上下文, "_本场已释放英雄技能", None) or ()),
            "再放技能": sum(int(记["次"]) for 记 in (getattr(上下文, "_本场再放技能", None) or {}).values()),
            "排位杯": 排位杯数(学习记录.get("星数"), 学习记录.get("摧毁率")),
            "丢星": 丢星原因(学习记录.get("星数"), 学习记录.get("摧毁率")),
            "结果": 学习记录.get("结果"),
            "星数": 学习记录.get("星数"),
            "摧毁率": 学习记录.get("摧毁率"),
            "阵容": 学习记录.get("阵容"),
            "带的法术": getattr(上下文, "本场带的法术", None),
            "策略": 学习记录.get("策略"),
            "进攻方向": 方向,
            "部署比例": 学习记录.get("部署比例"),
            "清外围": getattr(上下文, "本场清外围", None),
            "冰冻": getattr(上下文, "_本场冰冻", None),      # 冻了哪几座要紧防御；None＝没带冰冻或没认出来
            "法术落点": getattr(上下文, "_本场法术落点", None),      # 每瓶放在哪、为什么、罩住兵群几成、几秒后还罩住几成
            "战利品": 学习记录.get("目标战利品"),
            "英雄技能": {str(名).split("_")[-1]: 值 for 名, 值 in (学习记录.get("英雄技能") or {}).items()},
            "排位": 正式场(上下文),
            **({"部落战": True} if getattr(上下文, "_本场为部落战", False) is True else {}),
            "搜了几个": int(getattr(上下文, "本场搜索次数", 0) or 0),
            # 只有小村子（6 本以下）挑对手时量：多大的村子打得下来，照这个学（见 小村子对手.py）
            **({"村子大小": int(大小), "兵力": int(getattr(上下文, "_本场兵力", 0) or 0), "自己几本": 账号档案.自己几本()}
               if isinstance(大小 := getattr(上下文, "_本场村子大小", None), int) and 大小 > 0 else {}),
            "易窃取": getattr(上下文, "本场资源易窃取评分", None),
            **分析布局(图像, 图片库, 方向, 地图边界边, 地图边界顶点),
        }
        _记整村(记录, getattr(上下文, "_本场建筑活", None))
        上下文._本场高级防空数 = 记录["高级防空数"]          # 比阵容时要知道对手强不强
        有线 = isinstance(线, 战斗时间线.战斗时间线)
        if 有线:
            try:
                线.补数打掉防空(记录.get("防空"), Path(图片库) / "防空火箭")
                线.数剩下的防空(记录.get("防空"), Path(图片库) / "防空火箭", 学习记录.get("摧毁率"))
            except Exception:
                记录当前异常()
            记录.update(线.摘要(学习记录.get("摧毁率")))
        英雄战宠 = _当前英雄战宠快照(记录["时间"])
        if 英雄战宠:
            记录["英雄战宠"] = 英雄战宠
        目录.mkdir(parents=True, exist_ok=True)
        with open(目录 / 文件名, "a", encoding="utf-8") as 句柄:
            句柄.write(json.dumps(记录, ensure_ascii=False) + "\n")
        _保存截图(目录, 记录["时间"], 图像)
        if 有线 and 线.图:
            _存过程(目录, 记录["时间"], 线)
        return 记录
    except Exception as 异常:
        上下文.置脚本状态(f"战斗档案保存失败，不影响回营：{异常}")
        return None


def 打强对手吃力(记录们: list[dict] | None = None, 现在: float | None = None) -> bool:
    """最近打有高级防空的对手平均不到 0.8 星：拿星时值得多翻几个，挑好打的。

    旧记录没有「高级防空数」，当时八成对手都有，一起算。3 天内不到 4 场就说不准，先照打，
    这样打得好的号（大号）从来不挑，弱号每隔几天也会重新试一次。
    """
    现在 = time.time() if 现在 is None else 现在
    星 = [
        float(项["星数"]) for 项 in (读取() if 记录们 is None else 记录们)
        if 项.get("星数") is not None and 现在 - float(项.get("时间") or 0) < 3 * 86400
        and 项.get("高级防空数", 1)
    ][-12:]
    return len(星) >= 4 and sum(星) / len(星) < 0.8


def 低本经验(目录: Path | None = None) -> list[dict]:
    """下兵怎么铺、多大的村子打得下来：所有低本号一起用（用户 12/24：「为什么要分开」）。

    记录里写着那时几本，用的人只拿前后一本的比；以后再开新号，一开始就有前一个号的经验，不用从零试。
    """
    return [项 for 项 in 读取(目录, 全部账号=True) if isinstance(项.get("地面打法"), dict) or 项.get("村子大小")]


def 读取(目录: Path | None = None, *, 全部账号: bool = False, 账号: str | None = None) -> list[dict]:
    """默认只给现在这个账号的，也可以指定看哪个号；rc351 以前没记账号，都算第一个号的。"""
    目录 = 目录 or 档案目录()
    文件 = Path(目录) / 文件名 if 目录 else None
    if 文件 is None or not 文件.is_file():
        return []
    账号 = "" if 全部账号 else 账号 or 当前账号键()
    结果 = []
    for 行 in 文件.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            项 = json.loads(行)
        except ValueError:
            continue      # 断电等造成的半行
        if not isinstance(项, dict):
            continue
        if not 账号 or (项.get("账号") or "default") == 账号:
            结果.append(项)
    return 结果
