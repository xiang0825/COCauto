"""多游戏账号自动识别与数据分槽隔离（切号零串档、老账号零迁移）。

工作原理：
1. 在确认处于「主世界主页」时，仅读取左上角经验盾牌右侧的玩家名行（``800×600`` 坐标 ``x=68..235, y=44..72``，
   严格避开下方部落名行），不向任何日志文件外泄多余隐私，仅在本地 ``账号分档/索引.json`` 中维护匿名哈希槽位。
2. **首号零迁移**：机器上首次识别到的游戏账号自动绑定为 ``default`` 槽（继续沿用原有数据根目录），
   已有账本、储罐档案、玩家数据与 AI 经验库 100% 原地保留、零丢失。
3. **防抖双保险**：
   - 名称规范化 + 相似度合并（容忍 1 字 OCR 抖动，不会因为识别差一个字就错建假账号）；
   - 没见过的名字要隔开看到 3 次、前后至少 45 秒才算新账号；同一刻重复看的不算，中间认到原来的名字就清零
     （2026-12-22 收资源的动画盖住名字，读成两个字，同一秒看了两遍就把账号切走了）；
   - 见过的老账号隔开看到 2 次就切；刚建、还没坐实的槽里认到老账号的原名，马上切回去；
   - rc351 起真要切之前先打开个人页看一眼 UID（#标签）：名字会改、会重名、会认错字，UID 每个号只有一个。
     UID 没变就只是改名；UID 是见过的号就接回那一份；没见过才新开一份。
4. **全链路自动分槽隔离**：
   - 切出旧号时，自动把旧号的 DB 运行态（储罐容量档案、城墙最低价格、主/夜资源、排位状态、战斗学习、
     刷墙起始金币/圣水等）保存进旧槽 ``运行状态快照.json``；
   - 切入新号时，自动切换 ``托管巡检/``（含 ``托管档案账本.json``、``升级与研究记录.json``、``AI经验库.jsonl``、
     ``AI语义规则沉淀.json``、``截图/``）与 ``数据集/账号档案/`` 到新号专属目录，并恢复新号快照（或重置为干净初值），
     同时清理内存缓存、为新号自动预灌注基础认知手册与黄金种子经验。
"""
from __future__ import annotations

from bisect import bisect_right
import copy
from difflib import SequenceMatcher
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Any

import cv2
import numpy as np

from 工具包 import 运行路径
from 工具包.异常记录 import 记录当前异常
from 工具包.洗记录 import 是数, 洗
from 模块.公共 import 任务端口

_锁 = threading.RLock()

# 800×600 主世界主页左上玩家名区域（紧挨经验盾牌右侧，严格位于部落名上方）
主世界玩家名区域 = (68, 44, 235, 72)

# 只有这几样是整台电脑共用的（日志、认字经验、早报）；其余状态全部跟着账号走，以后新加的也一样。
共用状态键 = frozenset({"日志统计归档", "识别修复摘要", "研究图标指纹", "过夜早报", "过夜运行看板", "模拟器原帧率"})
# 这两样除了最新一条还要用到以前的读数（推算仓库多大、有没有白打），历史也得跟着账号走。
有历史的状态键 = ("家乡资源", "夜世界资源")
_空值 = {"城墙最低价格": None, "主世界大本营等级": 0}

# 按账号单独记的设置（其余通用策略设置保持跨号共享）：字段 -> 新账号的初值
按账号隔离的设置字段: dict[str, Any] = {
    "刷墙起始金币": 100_000,
    "刷墙起始圣水": 100_000,
    "不闲研究优先级": [],
    "不闲建筑优先级": [],
    "玩家标签": "",
    "阵容预设": "自定义勾选",          # rc386：2 本练野蛮人、19 本练飞龙，换号时别把上一个号的带过来
}

大号, 新手号 = "大号", "新手号"
断线算几分钟内 = 900.0
让开秒 = 2 * 3600.0

_界面噪声词 = re.compile(
    r"进攻|進攻|战斗|戰鬥|商店|设置|設置|免费|免費|宝库|寶庫|部落|活动|活動|奖励|獎勵|"
    r"资源|資源|金币|金幣|圣水|聖水|黑油|大本营|大本營|训练|訓練|排位|联赛|聯賽|"
    r"升级|升級|完成|立即|取消|确定|確定|确认|確認|关闭|關閉|返回|搜索|护盾|護盾|守卫|守衛|胜利|勝利"
)

# 切号要看几次才信。主页大约 3 分钟才回来看一次，所以两次之间隔得久也要接得上。
新账号要看几次 = 3
新账号最短跨度秒 = 45.0
老账号要看几次 = 2
两次最少隔秒 = 3.0
复核有效秒 = 900.0
坐实要见几次 = 5

_当前内存槽键: str | None = None
_空候选: dict[str, Any] = {"规范名": "", "显示名": "", "首次": 0.0, "时间": 0.0, "次数": 0}
_待复核候选: dict[str, Any] = dict(_空候选)
_上次切换时间 = 0.0
_断线时刻: list[float] = []


def 上次切换时间() -> float:
    """后台还在算的旧截图拿这个比：拍在换号之前的不能写进新账号。"""
    return _上次切换时间


def 重置内存状态() -> None:
    """仅供单测或切换数据根目录时重置内存缓存。"""
    global _当前内存槽键, _待复核候选, _上次切换时间
    with _锁:
        _当前内存槽键 = None
        _上次切换时间 = 0.0
        _断线时刻.clear()
        _待复核候选 = dict(_空候选)


def 基础数据根目录(基础根: str | Path | None = None, *, 创建: bool = True) -> Path:
    if 基础根 is not None:
        目录 = Path(基础根)
    elif os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("COCAUTO_DATA_ROOT"):
        目录 = Path(tempfile.gettempdir()) / "cocauto-pytest-audit"
    else:
        默认根 = 运行路径.可写数据根目录(创建=创建)
        目录 = Path(默认根) if 默认根 is not None else Path.cwd()
    if 创建:
        目录.mkdir(parents=True, exist_ok=True)
    return 目录


def 索引文件路径(基础根: str | Path | None = None, *, 创建: bool = False) -> Path:
    目录 = 基础数据根目录(基础根, 创建=创建) / "账号分档"
    if 创建:
        目录.mkdir(parents=True, exist_ok=True)
    return 目录 / "索引.json"


def 规范玩家名(名称: str | None) -> str:
    return re.sub(r"[\s\u200b-\u200f]+", "", str(名称 or "").strip()).lower()


def 名称相似(名A: str, 名B: str) -> bool:
    a, b = 规范玩家名(名A), 规范玩家名(名B)
    if not a or not b:
        return False
    if a == b:
        return True
    短长 = min(len(a), len(b))
    长长 = max(len(a), len(b))
    if 短长 < 3:
        return False
    # 长度 >= 4 且仅差 1 字（常见 OCR 单字抖动），或序列相似度 >= 0.80 视为同一账号
    比率 = SequenceMatcher(None, a, b).ratio()
    if 比率 >= 0.80:
        return True
    if 长长 >= 4 and (长长 - 短长) <= 1 and 比率 >= (长长 - 1) / float(长长) - 0.02:
        return True
    return False


# UID 只会用到这 14 个字符；认错的字按长得像的换回来。
_标签字符 = set("0289PYLQGRJCUV")
_标签纠错 = str.maketrans({"O": "0", "D": "0", "I": "L", "1": "L", "Z": "2", "B": "8", "6": "G", "7": "Y", "T": "Y"})


def 规范标签(文本: Any) -> str:
    """「#abc123」整理成大写、去掉认错的字；不像 UID 的返回空。"""
    体 = re.sub(r"[^0-9A-Z]", "", str(文本 or "").upper()).translate(_标签纠错)
    if not 6 <= len(体) <= 12 or sum(字 not in _标签字符 for 字 in 体) > 1:
        return ""
    return "#" + 体


def 标签相同(甲: Any, 乙: Any) -> bool:
    """最多容一个字认错；两个真账号的 UID 不可能只差一个字又都在这台电脑上。"""
    a, b = 规范标签(甲), 规范标签(乙)
    if not a or not b:
        return False
    if a == b:
        return True
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    长, 短 = (a, b) if len(a) > len(b) else (b, a)
    return len(长) - len(短) == 1 and any(长[:序] + 长[序 + 1:] == 短 for 序 in range(1, len(长)))


def 按标签找槽(索引: dict[str, Any], 标签: Any) -> str | None:
    for 键, 项 in (索引.get("槽位表") or {}).items():
        if isinstance(项, dict) and 标签相同(项.get("标签"), 标签):
            return str(键)
    return None


def 生成账号槽键(名称: str) -> str:
    规 = 规范玩家名(名称)
    摘要 = hashlib.sha1(规.encode("utf-8")).hexdigest()[:10]
    return f"acc_{摘要}"


def _空索引() -> dict[str, Any]:
    return {
        "版本": 1,
        "当前槽键": "default",
        "槽位表": {},
    }


def _索引备份(路径: Path) -> Path:
    return 路径.with_name(路径.name + ".bak")


def _读一份索引(路径: Path) -> dict[str, Any] | None:
    数据 = json.loads(路径.read_text(encoding="utf-8"))
    if not isinstance(数据, dict):
        return None
    数据.setdefault("版本", 1)
    数据.setdefault("当前槽键", "default")
    槽表 = 数据.setdefault("槽位表", {})
    if not isinstance(槽表, dict) or not all(isinstance(项, dict) for 项 in 槽表.values()):
        return None         # 里面的东西不对：当坏文件，用副本
    数据["槽位表"] = {键: {名: 值 for 名, 值 in 洗(项, ("大本营", "更新时间", "到达时间", "让开到")).items()
                       if 名 != "规范名们" or isinstance(值, list)} for 键, 项 in 槽表.items()}
    if isinstance(数据.get("时段"), list):
        数据["时段"] = [段 for 段 in 数据["时段"] if isinstance(段, list) and len(段) == 2 and 是数(段[0]) and isinstance(段[1], str)]
    名单 = 数据.get("切换名单")
    if not (isinstance(名单, dict) and isinstance(名单.get("账号", []), list)):
        数据.pop("切换名单", None)
    return 数据


def 读取索引(基础根: str | Path | None = None) -> dict[str, Any]:
    """坏了就用上次存好的副本：当成空的会把两个号的记录混在一起（12/23 破坏性测试）。"""
    路径 = 索引文件路径(基础根, 创建=False)
    for 件 in (路径, _索引备份(路径)):
        if not 件.exists():
            continue
        try:
            数据 = _读一份索引(件)
            if 数据 is not None:
                return 数据
        except Exception:
            记录当前异常()
    return _空索引()


def 保存索引(索引: dict[str, Any], 基础根: str | Path | None = None) -> None:
    try:
        with _锁:
            路径 = 索引文件路径(基础根, 创建=True)
            文 = json.dumps(索引, ensure_ascii=False, indent=2)
            for 件 in (路径, _索引备份(路径)):      # 先写正本再写副本，断电最多坏一份
                临时 = 件.with_name(件.name + ".tmp")
                临时.write_text(文, encoding="utf-8")
                临时.replace(件)
    except Exception:
        记录当前异常()


def 当前激活槽键(基础根: str | Path | None = None) -> str:
    global _当前内存槽键
    with _锁:
        if 基础根 is None and _当前内存槽键:
            return _当前内存槽键
        索引 = 读取索引(基础根)
        槽键 = str(索引.get("当前槽键") or "default").strip() or "default"
        if 基础根 is None:
            _当前内存槽键 = 槽键
        return 槽键


def 槽位数据目录(槽键: str, 基础根: str | Path | None = None, *, 创建: bool = True) -> Path:
    基准 = 基础数据根目录(基础根, 创建=创建)
    键 = str(槽键 or "default").strip() or "default"
    if 键 == "default":
        return 基准
    目录 = 基准 / "账号分档" / 键
    if 创建:
        目录.mkdir(parents=True, exist_ok=True)
    return 目录


def 当前账号数据目录(基础根: str | Path | None = None, *, 创建: bool = True) -> Path:
    """返回当前激活游戏账号的专属数据目录（default 直接返回原根目录，零破坏兼容）。"""
    槽键 = 当前激活槽键(基础根)
    return 槽位数据目录(槽键, 基础根=基础根, 创建=创建)


def 当前账号档案目录(基础根: str | Path | None = None, *, 创建: bool = False) -> Path:
    """返回当前激活游戏账号的 JSON 村庄档案目录（``数据集/账号档案``）。"""
    槽键 = 当前激活槽键(基础根)
    if 槽键 == "default" and 基础根 is None:
        路径 = 运行路径.解析数据子路径("数据集", "账号档案")
    else:
        路径 = 槽位数据目录(槽键, 基础根=基础根, 创建=创建) / "数据集" / "账号档案"
    if 创建:
        路径.mkdir(parents=True, exist_ok=True)
    return 路径


def 当前账号信息(基础根: str | Path | None = None) -> dict[str, Any]:
    索引 = 读取索引(基础根)
    槽键 = str(索引.get("当前槽键") or "default")
    槽表 = 索引.get("槽位表") or {}
    项 = 槽表.get(槽键) if isinstance(槽表, dict) else None
    显示名 = str((项 or {}).get("显示名") or ("默认档案" if 槽键 == "default" else 槽键))
    return {
        "槽键": 槽键,
        "显示名": 显示名,
        "标签": str((项 or {}).get("标签") or ""),
        "大本营": int((项 or {}).get("大本营") or 0),
        "到达时间": float((项 or {}).get("到达时间") or 0.0),
        "槽位总数": max(1, len(槽表)),
    }


时段最多 = 400


def _时段(索引: dict[str, Any]) -> list[list]:
    """[[从什么时候, 是哪个号在跑], …]，时间从早到晚。总日志没记是谁打的，战绩靠它按时间拆开。"""
    段 = 索引.get("时段")
    if isinstance(段, list):
        return [[float(项[0]), str(项[1])] for 项 in 段 if isinstance(项, (list, tuple)) and len(项) == 2]
    # rc351 只记了每个号最近一次是什么时候到的；更早的都算第一个号
    到 = sorted((float(项.get("到达时间") or 0.0), str(键)) for 键, 项 in (索引.get("槽位表") or {}).items()
               if isinstance(项, dict) and 项.get("到达时间"))
    段 = [[0.0, "default"]]
    for 时, 键 in 到:
        if 键 != 段[-1][1]:
            段.append([时, 键])
    return 段


def _开时段(索引: dict[str, Any], 旧键: str, 键: str, 现在: float, 丢旧槽: bool = False) -> None:
    段 = _时段(索引)
    if 丢旧槽:                  # 认错字建出来的假号：那段时间其实就是现在认回来的这个号
        段 = [[时, 键 if 谁 == 旧键 else 谁] for 时, 谁 in 段]
    if not 段 or 段[-1][1] != 键:
        段.append([现在, 键])
    索引["时段"] = 段[-时段最多:]


def 归属(基础根: str | Path | None = None):
    """返回一个函数：给时间，答那时候是哪个号在跑（槽键）。"""
    段 = _时段(读取索引(基础根)) or [[0.0, "default"]]
    起们 = [时 for 时, _ in 段]
    return lambda 时间戳: 段[max(0, bisect_right(起们, float(时间戳)) - 1)][1]


def _主号槽键(索引: dict[str, Any]) -> str:
    """哪个是主号：设置里选过的算数，没选过就是本数最高的那个。只有一个号、或最高的有两个，就不分主副。"""
    槽表 = {键: 项 for 键, 项 in (索引.get("槽位表") or {}).items() if isinstance(项, dict)}
    if len(槽表) < 2:
        return ""
    if 索引.get("主号") in 槽表:
        return str(索引["主号"])
    本们 = {键: int(项.get("大本营") or 0) for 键, 项 in 槽表.items()}
    最高 = max(本们.values())
    高的 = [键 for 键, 本 in 本们.items() if 本 == 最高]
    return 高的[0] if 最高 and len(高的) == 1 else ""


def 设为主号(槽键: str, 基础根: str | Path | None = None) -> bool:
    with _锁:
        索引 = 读取索引(基础根)
        if 槽键 not in (索引.get("槽位表") or {}):
            return False
        索引["主号"] = 槽键
        保存索引(索引, 基础根)
        return True


def 列出全部账号槽(基础根: str | Path | None = None) -> list[dict[str, Any]]:
    索引 = 读取索引(基础根)
    当前 = str(索引.get("当前槽键") or "default")
    槽表, 主 = 索引.get("槽位表") or {}, _主号槽键(索引)
    最晚 = time.time() + 让开秒 + 60
    结果: list[dict[str, Any]] = []
    for 键, 项 in 槽表.items():
        if not isinstance(项, dict):
            continue
        结果.append({
            "槽键": 键,
            "显示名": str(项.get("显示名") or 键),
            "标签": str(项.get("标签") or ""),
            "大本营": int(项.get("大本营") or 0),
            "当前": 键 == 当前,
            "主号": 键 == 主,
            "更新时间": float(项.get("更新时间") or 0.0),
            "角色": str(项.get("角色") or ""),
            "轮流": 项.get("轮流") is not False,
            "到达时间": float(项.get("到达时间") or 0.0),
            "让开到": 到 if (到 := float(项.get("让开到") or 0.0)) <= 最晚 else 0.0,      # 更晚的是时间往回调过
        })
    结果.sort(key=lambda x: (not x["当前"], -x["更新时间"]))
    return 结果


def 称呼(项: dict[str, Any] | None) -> str:
    """日志里怎么叫这个号：几本加 UID 尾号。名字会改、会重名，靠它分不清；完整 UID 只在界面上写。"""
    本, 标 = int((项 or {}).get("大本营") or 0), 规范标签((项 or {}).get("标签"))
    叫 = f"{本} 本的号" if 本 else "另一个号"
    return f"{叫}（UID 尾号 {标[-4:]}）" if 标 else 叫


def 当前角色(基础根: str | Path | None = None) -> str:
    """这个号单独定的权限；没单独定过就是空的，照设置里的来。"""
    索引 = 读取索引(基础根)
    项 = (索引.get("槽位表") or {}).get(str(索引.get("当前槽键") or "default"))
    return str((项 or {}).get("角色") or "") if isinstance(项, dict) else ""


def _改槽(槽键: str | None, 改, 基础根: str | Path | None = None) -> bool:
    with _锁:
        索引 = 读取索引(基础根)
        项 = (索引.get("槽位表") or {}).get(槽键 or str(索引.get("当前槽键") or "default"))
        if not isinstance(项, dict):
            return False
        改(项)
        保存索引(索引, 基础根)
        return True


def 设置账号选项(槽键: str, *, 角色: str | None = None, 轮流: bool | None = None,
             基础根: str | Path | None = None) -> bool:
    def 改(项):
        if 角色 in (大号, 新手号):
            项["角色"] = 角色
        if 轮流 is not None:
            项["轮流"] = bool(轮流)
    return _改槽(槽键, 改, 基础根)


def 记断线(现在: float | None = None) -> None:
    """游戏弹出「连接中断」就记一笔：短时间内连着断，多半是这个号正在别的设备上玩。"""
    现在 = time.time() if 现在 is None else float(现在)
    _断线时刻[:] = [时 for 时 in _断线时刻 if 0 <= 现在 - 时 < 断线算几分钟内][-4:] + [现在]


def 清断线() -> None:
    _断线时刻.clear()


def 像在别处用着(现在: float | None = None) -> bool:
    现在 = time.time() if 现在 is None else float(现在)
    return sum(0 <= 现在 - 时 < 断线算几分钟内 for 时 in _断线时刻) >= 2


def 让开(槽键: str, 秒: float = 让开秒, 现在: float | None = None, 基础根: str | Path | None = None) -> None:
    现在 = time.time() if 现在 is None else float(现在)
    _改槽(槽键, lambda 项: 项.update({"让开到": 现在 + 秒}), 基础根)


def 记切换名单(账号们: list[dict[str, Any]], 现在: float | None = None, 基础根: str | Path | None = None) -> None:
    """「切换 ID」页上看到的全部已登录账号，界面拿来提示还有哪个号没进去过。"""
    with _锁:
        索引 = 读取索引(基础根)
        索引["切换名单"] = {
            "时间": time.time() if 现在 is None else float(现在),
            "账号": [{"名": str(项.get("名") or ""), "大本营": int(项.get("大本营") or 0)} for 项 in 账号们],
        }
        for 号 in 索引["切换名单"]["账号"]:
            对的 = [项 for 项 in (索引.get("槽位表") or {}).values() if _原名对得上(项, 号["名"])]
            if len(对的) == 1 and 号["大本营"]:
                对的[0]["大本营"] = 号["大本营"]
        保存索引(索引, 基础根)


def _名单上的(索引: dict[str, Any]) -> list[dict[str, Any]]:
    名单 = 索引.get("切换名单")
    号们 = 名单.get("账号") if isinstance(名单, dict) else None
    return [号 for 号 in 号们 or [] if isinstance(号, dict) and 号.get("名")]


def 没进去过的(基础根: str | Path | None = None) -> list[dict[str, Any]]:
    索引 = 读取索引(基础根)
    槽们 = [项 for 项 in (索引.get("槽位表") or {}).values() if isinstance(项, dict)]
    return [号 for 号 in _名单上的(索引) if not any(
        _原名对得上(项, 号["名"]) or 名称相似(号["名"], str(项.get("显示名") or "")) or _读花了(项, 号) for 项 in 槽们)]


def _读花了(项: dict[str, Any], 号: dict[str, Any]) -> bool:
    """名单上的名字旁边有徽章，会多读一两个字；本数也一样才算同一个号（「阿明」和「阿明2」可能是两个号）。

    12/24～12/25 副号的名字前面多读了一个字，一直被当成没进去过的新号，AI 每次都说「副号还没进去看过」，隔一阵就跑过去。
    """
    规, 本 = 规范玩家名(号.get("名")), int(号.get("大本营") or 0)
    if not 本 or 本 != int(项.get("大本营") or 0):
        return False
    名们 = {规范玩家名(项.get("显示名")), *(规范玩家名(名) for 名 in 项.get("规范名们") or [])}
    return any(len(名) >= 4 and (名 in 规 and len(规) - len(名) <= 2 or SequenceMatcher(None, 名, 规).ratio() >= 0.65) for 名 in 名们)


def 想换到(目标: dict[str, Any] | None = None, *, 取消: bool = False, 现在: float | None = None,
        基础根: str | Path | None = None) -> dict[str, Any] | None:
    """用户在界面上点了「换到这个号」：先记下来，程序打完手上的再换。不带参数＝看看现在有没有。"""
    with _锁:
        索引 = 读取索引(基础根)
        if 取消:
            if 索引.pop("想换到", None) is not None:
                保存索引(索引, 基础根)
            return None
        if 目标 is not None:
            索引["想换到"] = {**目标, "时间": time.time() if 现在 is None else float(现在)}
            保存索引(索引, 基础根)
        值 = 索引.get("想换到")
        return dict(值) if isinstance(值, dict) else None


def 补到达时间(现在: float | None = None, 基础根: str | Path | None = None) -> None:
    """头一次用轮流换号的号没有「什么时候切过来的」，从这次开始挂机算起。"""
    现在 = time.time() if 现在 is None else float(现在)
    if not 0 < float(当前账号信息(基础根).get("到达时间") or 0) <= 现在 + 60:
        _改槽(None, lambda 项: 项.update({"到达时间": 现在}), 基础根)


def 记换号歇到(时间戳: float, 基础根: str | Path | None = None) -> None:
    """没换成就歇一阵，别每轮都去点一遍。"""
    with _锁:
        索引 = 读取索引(基础根)
        索引["换号歇到"] = float(时间戳)
        保存索引(索引, 基础根)


def 记换号建议(建议: dict[str, Any] | None, 基础根: str | Path | None = None) -> None:
    """换号参谋想好的：换不换、换去哪、先做什么；界面和下一轮开头都看它。"""
    with _锁:
        索引 = 读取索引(基础根)
        if 建议 is None:
            索引.pop("换号建议", None)
        else:
            索引["换号建议"] = 建议
        保存索引(索引, 基础根)


def 识别主世界主页玩家名(图像: np.ndarray | None, ocr引擎: Any = None) -> str | None:
    """从 800×600 主世界主页左上角提取玩家名（只读第一行，避开下方部落名与界面噪声词）。"""
    if 图像 is None or not hasattr(图像, "shape") or 图像.ndim < 2:
        return None
    if 图像.shape[0] < 300 or 图像.shape[1] < 400:
        return None
    try:
        图 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
        x1, y1, x2, y2 = 主世界玩家名区域
        裁剪 = 图[y1:y2, x1:x2]
        放大 = cv2.resize(裁剪, None, fx=3.0, fy=3.0, interpolation=cv2.INTER_CUBIC)
        if ocr引擎 is None:
            from 模块.检测.OCR识别器 import 安全OCR引擎
            ocr引擎 = 安全OCR引擎()
        返回 = ocr引擎(放大)
        项们 = 返回[0] if isinstance(返回, tuple) else 返回
        候选: list[tuple[float, float, str]] = []
        for 项 in 项们 or []:
            try:
                框, 文本, 置信度 = 项[0], str(项[1] or "").strip(), float(项[2])
            except (TypeError, ValueError, IndexError):
                continue
            if 置信度 < 0.72:
                continue
            ys = [y1 + float(p[1]) / 3.0 for p in 框]
            cy = (min(ys) + max(ys)) / 2.0
            if not (44.0 <= cy <= 69.0):
                continue
            清理 = re.sub(r"\s+", " ", 文本).strip()
            纯字 = re.sub(r"[\W_]+", "", 清理)
            if len(纯字) < 2 or 纯字.isdigit():
                continue
            if _界面噪声词.search(清理):
                continue
            # 优先靠上且高置信度的主玩家名行
            候选.append((置信度, -cy, 清理[:24]))
        if not 候选:
            return None
        候选.sort(reverse=True)
        return 候选[0][2]
    except Exception:
        记录当前异常()
        return None


def _原名对得上(项: dict[str, Any] | None, 名称: str) -> bool:
    """跟这个槽以前读到过的名字一字不差（不算「差不多像」）。"""
    if not isinstance(项, dict):
        return False
    规 = 规范玩家名(名称)
    return bool(规) and 规 in {规范玩家名(项.get("显示名"))} | {规范玩家名(x) for x in (项.get("规范名们") or [])}


def _没坐实(项: dict[str, Any] | None) -> bool:
    """这个槽建起来以后还没认到过几次，可能是认错字建的。老版本建的槽没有这个数，当作坐实了。"""
    return isinstance(项, dict) and "见过次数" in 项 and int(项.get("见过次数") or 0) < 坐实要见几次


def _匹配已有槽键(索引: dict[str, Any], 名称: str) -> str | None:
    槽表 = 索引.get("槽位表") or {}
    for 键, 项 in 槽表.items():
        if _原名对得上(项, 名称):
            return str(键)
    for 键, 项 in 槽表.items():
        if not isinstance(项, dict):
            continue
        候选名们 = [str(项.get("显示名") or "")] + [str(x) for x in (项.get("规范名们") or [])]
        for 旧名 in 候选名们:
            if 旧名 and 名称相似(名称, 旧名):
                return str(键)
    return None


def 读快照(槽键: str, 基础根: str | Path | None = None) -> dict[str, Any] | None:
    """这个号上次离开时存下的战绩、账本和设置。正本坏了用副本（当成新号会从头学起）；没存过返回 None。"""
    路径 = 槽位数据目录(槽键, 基础根=基础根, 创建=False) / "运行状态快照.json"
    for 件 in (路径, _索引备份(路径)):
        try:
            数据 = json.loads(件.read_text(encoding="utf-8"))
            if isinstance(数据, dict) and isinstance(数据.get("状态"), dict):
                return 数据
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            记录当前异常()
    return None


def _保存数据库槽快照(槽键: str, 数据库: Any, 设置: Any = None, *, 基础根: str | Path | None = None) -> None:
    if 数据库 is None:
        return
    try:
        快照: dict[str, Any] = {"更新时间": time.time(), "状态": {}, "设置": {}}
        获取状态 = getattr(数据库, "获取最新完整状态", None)
        if callable(获取状态):
            完整 = 获取状态()
            状态数据 = getattr(完整, "状态数据", None) or {}
            if isinstance(状态数据, dict):
                for 键, 值 in 状态数据.items():
                    if 键 not in 共用状态键 and "@" not in 键:
                        快照["状态"][键] = 值
        当前设置 = 设置
        if 当前设置 is None and callable(getattr(数据库, "获取设置", None)):
            当前设置 = 数据库.获取设置()
        if 当前设置 is not None:
            for 字段 in 按账号隔离的设置字段:
                if hasattr(当前设置, 字段):
                    快照["设置"][字段] = getattr(当前设置, 字段)
        路径 = 槽位数据目录(槽键, 基础根=基础根, 创建=True) / "运行状态快照.json"
        文 = json.dumps(快照, ensure_ascii=False, indent=2)
        for 件 in (路径, _索引备份(路径)):      # 先正本后副本，断电最多坏一份
            临时 = 件.with_name(件.name + ".tmp")
            临时.write_text(文, encoding="utf-8")
            临时.replace(件)
    except Exception:
        记录当前异常()


def _恢复或重置数据库槽快照(槽键: str, 数据库: Any, 设置: Any = None, *, 基础根: str | Path | None = None) -> bool:
    """从新账号槽恢复数据库运行态快照；若为全新账号槽则清空旧号残留状态。返回是否恢复自已有快照。"""
    if 数据库 is None:
        return False
    快照 = 读快照(槽键, 基础根)

    更新状态 = getattr(数据库, "更新状态", None)
    if callable(更新状态):
        状态表 = (快照 or {}).get("状态") if isinstance(快照, dict) else {}
        if not isinstance(状态表, dict):
            状态表 = {}
        获取状态 = getattr(数据库, "获取最新完整状态", None)
        现有 = (getattr(获取状态(), "状态数据", None) or {}) if callable(获取状态) else {}
        for 键 in dict.fromkeys((*现有, *_空值, *状态表)):
            if 键 in 共用状态键 or "@" in 键:
                continue
            更新状态(键, 状态表[键] if 键 in 状态表 else _空值.get(键, {}))

    设置表 = (快照 or {}).get("设置") if isinstance(快照, dict) else {}
    if not isinstance(设置表, dict):
        设置表 = {}
    try:
        db设置 = 数据库.获取设置() if callable(getattr(数据库, "获取设置", None)) else None
        新值 = {字段: 设置表[字段] if 设置表.get(字段) else copy.copy(初值) for 字段, 初值 in 按账号隔离的设置字段.items()}
        if 快照 is not None and not 设置表.get("阵容预设"):
            # rc386 以前没按账号记阵容：用这个号自己快照里真正配过、练出来的那套。
            # 不能拿数据库里现在那个来垫：切号时那里还是上一个号的（2 本的野蛮人会带到 19 本）。
            态 = 快照.get("状态") or {}
            练 = ((态.get("日常任务记录") or {}).get("adaptive_army_explorer") or {}).get("主世界") or {}
            新值["阵容预设"] = ((态.get("自动配兵") or {}).get("预设") or 练.get("锁定最佳") or 练.get("当前阵容")
                           or 新值["阵容预设"])
        for 对象 in (db设置, 设置):
            for 字段, 值 in 新值.items():
                if 对象 is not None and (hasattr(对象, 字段) or 字段.startswith("刷墙起始")):
                    setattr(对象, 字段, copy.copy(值))
        if db设置 is not None and callable(getattr(数据库, "保存设置", None)):
            数据库.保存设置(db设置, 仅字段=tuple(字段 for 字段 in 新值 if hasattr(db设置, 字段)))
    except Exception:
        记录当前异常()
    return 快照 is not None


def _挪历史读数(数据库: Any, 旧槽键: str, 新槽键: str) -> None:
    """旧账号的资源读数改名收起来，新账号以前的拿回来；不然会拿别的号的峰值当这个号的仓库大小。"""
    取连接 = getattr(数据库, "_获取连接", None)
    if not callable(取连接):
        return
    try:
        with 取连接() as 库:
            for 键 in 有历史的状态键:
                库.execute("UPDATE 运行时状态 SET 状态类型 = ? WHERE 状态类型 = ?", (f"{键}@{旧槽键}", 键))
                库.execute("UPDATE 运行时状态 SET 状态类型 = ? WHERE 状态类型 = ?", (键, f"{键}@{新槽键}"))
            库.commit()
    except Exception:
        记录当前异常()


def 绑定当前账号标签(标签: str, 大本营: int = 0, *, 基础根: str | Path | None = None) -> None:
    """导出/导入村庄 JSON 档案后，把玩家 #标签 与大本营等级记入当前激活槽位元数据。"""
    标 = str(标签 or "").strip()
    if not 标:
        return
    with _锁:
        索引 = 读取索引(基础根)
        槽键 = str(索引.get("当前槽键") or "default")
        槽表 = 索引.setdefault("槽位表", {})
        项 = 槽表.setdefault(槽键, {"显示名": "默认档案" if 槽键 == "default" else 槽键, "规范名们": [], "使用原有根目录": 槽键 == "default"})
        if 项.get("标签") and not 标签相同(项["标签"], 标):
            return                  # 不是同一个号，别把两个号的 UID 混在一起
        项["标签"] = 标
        if 大本营 > 0:
            项["大本营"] = int(大本营)
        项["更新时间"] = time.time()
        保存索引(索引, 基础根)


def 切换或绑定账号(
    玩家名: str,
    *,
    数据库: Any = None,
    设置: Any = None,
    上下文: Any = None,
    强制单帧: bool = False,
    先看标签: bool = False,
    基础根: str | Path | None = None,
    现在: float | None = None,
) -> dict[str, Any]:
    """根据识别到的主页玩家名自动绑定或切换隔离账号槽（不同账号要隔开看到几次才切，见文件开头）。

    ``先看标签``：看够次数、真要切的时候先不切，返回「要看标签」，由调用方打开个人页读 UID 再定。
    """
    global _当前内存槽键, _待复核候选
    显示名 = str(玩家名 or "").strip()[:24]
    规范名 = 规范玩家名(显示名)
    if len(规范名) < 2:
        return {"切换": False, "原因": "玩家名无效"}
    现在 = time.time() if 现在 is None else float(现在)

    with _锁:
        索引 = 读取索引(基础根)
        当前键 = str(索引.get("当前槽键") or "default")
        槽表 = 索引.setdefault("槽位表", {})

        # 1) 机器首次识别到游戏账号：原地绑定到 default 槽，老账号零迁移
        if not 槽表:
            槽表["default"] = {
                "显示名": 显示名,
                "规范名们": [规范名],
                "使用原有根目录": True,
                "更新时间": 现在,
                "见过次数": 1,
            }
            索引["当前槽键"] = "default"
            保存索引(索引, 基础根)
            if 基础根 is None:
                _当前内存槽键 = "default"
            _待复核候选 = dict(_空候选)
            return {"切换": False, "首次绑定": True, "槽键": "default", "显示名": 显示名}

        目标键 = _匹配已有槽键(索引, 显示名)
        # 2) 与当前激活槽一致：刷新活跃时间并清掉待复核状态
        if 目标键 == 当前键:
            项 = 槽表[当前键]
            名表 = list(项.get("规范名们") or [])
            if 规范名 not in 名表:
                名表.append(规范名)
                项["规范名们"] = 名表[-6:]
            if _没坐实(项) and 现在 - float(项.get("更新时间") or 0.0) >= 两次最少隔秒:
                项["见过次数"] = int(项.get("见过次数") or 0) + 1
            项["更新时间"] = 现在
            保存索引(索引, 基础根)
            if 基础根 is None:
                _当前内存槽键 = 当前键
            _待复核候选 = dict(_空候选)
            return {"切换": False, "槽键": 当前键, "显示名": str(项.get("显示名") or 显示名)}

        # 3) 检测到不同账号：隔开看到几次才信，防动画、弹窗盖住名字时认错
        当前项 = 槽表.get(当前键)
        目标项 = 槽表.get(目标键) if 目标键 else None
        是老账号 = 目标项 is not None and not _没坐实(目标项)
        认回老账号 = 是老账号 and _没坐实(当前项) and _原名对得上(目标项, 显示名)
        if not 强制单帧 and not 认回老账号:
            上次名 = str(_待复核候选.get("规范名") or "")
            上次时 = float(_待复核候选.get("时间") or 0.0)
            待 = {"切换": False, "待复核": True, "槽键": 当前键, "候选名": 显示名}
            if not (上次名 and 0.0 <= 现在 - 上次时 <= 复核有效秒 and 名称相似(规范名, 上次名)):
                _待复核候选 = {"规范名": 规范名, "显示名": 显示名, "首次": 现在, "时间": 现在, "次数": 1}
                return 待
            if 现在 - 上次时 < 两次最少隔秒:
                return {**待, "同一刻": True}
            _待复核候选["次数"] = int(_待复核候选.get("次数") or 1) + 1
            _待复核候选["时间"] = 现在
            跨度 = 现在 - float(_待复核候选.get("首次") or 现在)
            够了 = (
                _待复核候选["次数"] >= 老账号要看几次
                if 是老账号
                else _待复核候选["次数"] >= 新账号要看几次 and 跨度 >= 新账号最短跨度秒
            )
            if not 够了:
                return 待

        if 先看标签:
            return {"切换": False, "要看标签": True, "槽键": 当前键, "候选名": 显示名}

        # 第一次绑定就认错了字：只有这一个槽、又没坐实，改名就好，不另开一份空档案
        if 目标键 is None and 当前键 == "default" and len(槽表) == 1 and _没坐实(当前项):
            当前项.update({"显示名": 显示名, "规范名们": [规范名], "更新时间": 现在, "见过次数": 新账号要看几次})
            保存索引(索引, 基础根)
            _待复核候选 = dict(_空候选)
            return {"切换": False, "改名": True, "槽键": "default", "显示名": 显示名}

        # 认错字建出来的空槽不留在账号清单里；目录留着，万一真是新账号，再认到时原样接回来
        丢旧槽 = 认回老账号 and not str((当前项 or {}).get("标签") or "")
        return _正式切换(索引, 当前键, 目标键, 显示名, 数据库=数据库, 设置=设置, 上下文=上下文,
                     基础根=基础根, 现在=现在, 丢旧槽=丢旧槽)


def _正式切换(索引, 当前键: str, 目标键: str | None, 显示名: str, *, 标签: str = "", 数据库=None, 设置=None, 上下文=None,
          基础根=None, 现在: float, 丢旧槽: bool = False) -> dict[str, Any]:
    """保存旧槽 -> 切换槽位 -> 恢复/重置新槽 -> 清内存缓存。调用方已经拿着锁。"""
    global _当前内存槽键, _待复核候选, _上次切换时间
    槽表 = 索引.setdefault("槽位表", {})
    _保存数据库槽快照(当前键, 数据库, 设置, 基础根=基础根)
    是新槽 = 目标键 is None
    if 目标键 is None:
        目标键 = 生成账号槽键(标签 or 显示名)
        槽表[目标键] = {
            "显示名": 显示名,
            "大本营": next((int(号.get("大本营") or 0) for 号 in _名单上的(索引) if 名称相似(号["名"], 显示名)), 0),
            "规范名们": [规范玩家名(显示名)],
            "使用原有根目录": False,
            "见过次数": 坐实要见几次 if 标签 else 1,
            "标签": 标签,
            "角色": 大号,             # 没见过的号先保守着来：不升王、不用书、不碰宝石，要放手由用户在界面上改
        }
    目标项 = 槽表.setdefault(目标键, {"显示名": 显示名, "规范名们": []})
    _开时段(索引, 当前键, 目标键, 现在, 丢旧槽)
    目标项.update({"更新时间": 现在, "到达时间": 现在})
    索引["当前槽键"] = 目标键
    if 丢旧槽:
        槽表.pop(当前键, None)
    保存索引(索引, 基础根)
    if 基础根 is None:
        _当前内存槽键 = 目标键
        _上次切换时间 = time.time()
    _待复核候选 = dict(_空候选)

    _挪历史读数(数据库, 当前键, 目标键)
    已恢复快照 = _恢复或重置数据库槽快照(目标键, 数据库, 设置, 基础根=基础根)
    任务端口.取("切号后刷新")(上下文=上下文, 基础根=基础根)
    return {
        "切换": True,
        "旧槽键": 当前键,
        "槽键": 目标键,
        "显示名": str(目标项.get("显示名") or 显示名),
        "是新账号": 是新槽,
        "已恢复快照": 已恢复快照,
    }


def 按标签绑定(
    标签: str,
    玩家名: str = "",
    *,
    备用名: str = "",
    数据库: Any = None,
    设置: Any = None,
    上下文: Any = None,
    基础根: str | Path | None = None,
    现在: float | None = None,
) -> dict[str, Any]:
    """亲眼在个人页读到 UID 时用：UID 是谁就是谁，不用再看几次名字。

    ``备用名``：个人页上的名字没读到时，新建账号先用它；已有的账号不拿它改名（多半是动画盖住认错的）。
    """
    global _待复核候选
    标 = 规范标签(标签)
    if not 标:
        return {"切换": False, "原因": "UID 没读清楚"}
    显示名 = str(玩家名 or "").strip()[:24]
    规范名 = 规范玩家名(显示名)
    现在 = time.time() if 现在 is None else float(现在)
    with _锁:
        索引 = 读取索引(基础根)
        槽表 = 索引.setdefault("槽位表", {})
        当前键 = str(索引.get("当前槽键") or "default")
        if not 槽表:
            槽表["default"] = {"显示名": 显示名 or "第一个号", "规范名们": [规范名] if 规范名 else [], "使用原有根目录": True,
                             "更新时间": 现在, "见过次数": 坐实要见几次, "标签": 标}
            保存索引(索引, 基础根)
            return {"切换": False, "首次绑定": True, "槽键": "default", "显示名": 槽表["default"]["显示名"]}
        目标键 = 按标签找槽(索引, 标)
        if 目标键 is None and 规范名:
            # 以前只按名字建的槽还没有 UID：名字对得上就认领
            没标 = [键 for 键 in (当前键, *槽表) if isinstance(槽表.get(键), dict) and not 规范标签(槽表[键].get("标签"))]
            目标键 = next((键 for 键 in 没标 if _原名对得上(槽表[键], 显示名)
                        or 名称相似(显示名, str(槽表[键].get("显示名") or ""))), None)
        if 目标键 is not None:
            项 = 槽表[目标键]
            项.setdefault("标签", 标)
            项["标签"] = 项["标签"] or 标
            改名 = False
            if 规范名 and not _原名对得上(项, 显示名):
                改名 = not 名称相似(显示名, str(项.get("显示名") or ""))
                if 改名 or not 项.get("显示名"):
                    项["显示名"] = 显示名
                项["规范名们"] = [*(项.get("规范名们") or []), 规范名][-6:]
            if "见过次数" in 项:
                项["见过次数"] = max(坐实要见几次, int(项.get("见过次数") or 0))
            项["更新时间"] = 现在
            if 目标键 == 当前键:
                保存索引(索引, 基础根)
                _待复核候选 = dict(_空候选)
                return {"切换": False, "改名": 改名, "槽键": 当前键, "显示名": str(项.get("显示名") or 显示名)}
        return _正式切换(索引, 当前键, 目标键, 显示名 or 备用名 or "新账号", 标签=标, 数据库=数据库, 设置=设置, 上下文=上下文,
                     基础根=基础根, 现在=现在)


def 手动切换账号槽(
    目标槽键: str,
    *,
    数据库: Any = None,
    设置: Any = None,
    上下文: Any = None,
    基础根: str | Path | None = None,
) -> dict[str, Any]:
    with _锁:
        索引 = 读取索引(基础根)
        槽表 = 索引.get("槽位表") or {}
        if 目标槽键 not in 槽表 and 目标槽键 != "default":
            return {"切换": False, "原因": f"不存在账号槽：{目标槽键}"}
        当前键 = str(索引.get("当前槽键") or "default")
        if 目标槽键 == 当前键:
            return {"切换": False, "槽键": 当前键, "显示名": str((槽表.get(当前键) or {}).get("显示名") or "默认档案")}
        return _正式切换(索引, 当前键, 目标槽键, str((槽表.get(目标槽键) or {}).get("显示名") or 目标槽键),
                     数据库=数据库, 设置=设置, 上下文=上下文, 基础根=基础根, 现在=time.time())


def _看过标签再定(上下文: Any, 玩家名: str, 读名片) -> dict[str, Any]:
    参数 = {"数据库": getattr(上下文, "数据库", None), "设置": getattr(上下文, "设置", None), "上下文": 上下文}
    片 = 读名片(上下文) or {}
    结果 = 按标签绑定(片.get("标签") or "", 片.get("名") or "", 备用名=玩家名, **参数)
    if 结果.get("原因"):
        # UID 三次都读不出来才退回只看名字的老办法
        没读到 = int(getattr(上下文, "_没读到标签次数", 0) or 0) + 1
        上下文._没读到标签次数 = 没读到
        if 没读到 < 3:
            return {"切换": False, "待复核": True, "候选名": 玩家名}
        结果 = 切换或绑定账号(玩家名, 强制单帧=True, **参数)
    上下文._没读到标签次数 = 0
    return 结果


def 检测并自动切换主页账号(
    上下文: Any,
    图像: np.ndarray | None = None,
    *,
    强制单帧: bool = False,
    读名片: Any = None,
) -> dict[str, Any]:
    """在已确认的主世界主页截图上检测玩家名并自动切换独立账号档案槽。

    ``读名片``：打开个人页读「名字、UID」的函数，返回 {"名", "标签"} 或 None；给了就以 UID 为准。
    """
    if 上下文 is None:
        return {"切换": False, "原因": "无上下文"}
    try:
        图 = 图像
        if 图 is None:
            op = getattr(上下文, "op", None)
            取图 = getattr(op, "获取屏幕图像cv", None) if op is not None else None
            if callable(取图):
                图 = 取图()
            else:
                截 = getattr(上下文, "截图", None)
                if callable(截):
                    图 = 截()
                elif getattr(上下文, "屏幕", None) is not None and callable(getattr(上下文.屏幕, "获取屏幕截图", None)):
                    图 = 上下文.屏幕.获取屏幕截图()
        if 图 is None:
            return {"切换": False, "原因": "无截图"}
        取ocr = getattr(上下文, "获取OCR引擎", None)
        ocr引擎 = 取ocr() if callable(取ocr) else None
        玩家名 = 识别主世界主页玩家名(图, ocr引擎=ocr引擎)
        if not 玩家名:
            return {"切换": False, "原因": "未读到有效主页玩家名"}
        结果 = 切换或绑定账号(
            玩家名,
            数据库=getattr(上下文, "数据库", None),
            设置=getattr(上下文, "设置", None),
            上下文=上下文,
            强制单帧=强制单帧,
            先看标签=not 强制单帧 and callable(读名片),
        )
        if 结果.get("要看标签"):
            结果 = _看过标签再定(上下文, 玩家名, 读名片)
        置状态 = getattr(上下文, "置脚本状态", None)
        if callable(置状态):
            if 结果.get("首次绑定"):
                置状态("[账号隔离] 认出这个账号了，原有的数据都归它")
            elif 结果.get("改名"):
                置状态("[账号隔离] 还是同一个号，只是名字换了或之前认错了字，数据不动")
            elif 结果.get("待复核"):
                if not 结果.get("同一刻"):
                    置状态("[账号隔离] 左上角的名字跟原来的对不上，多看几次都是才换账号，先照原来的账号跑")
            elif 结果.get("切换"):
                性质 = "新账号" if 结果.get("是新账号") else "已有账号"
                动作 = "已恢复独立快照" if 结果.get("已恢复快照") else "已初始化干净档案并重校储罐/墙价"
                置状态(
                    f"[账号切换] 识别到{性质}：{称呼(当前账号信息())}，"
                    f"已自动隔离账本/玩家数据/AI经验库，{动作}"
                )
        return 结果
    except Exception:
        记录当前异常()
        return {"切换": False, "原因": "检测异常"}
