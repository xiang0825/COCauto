"""24 小时账号托管持久化账本与智能决策大脑。

核心能力（彻底解决“反复重复做刚做过的事、不记得升级/研究什么时候到期、资源满仓不先刷墙”）：
1. **事项执行账本**（落盘 ``<数据根目录>/托管巡检/托管档案账本.json``）：
   - 记录每一项托管/日常/夜世界动作的 ``上次执行时刻``、``上次结果``、``上次摘要``、
     ``下次计划时刻`` 与 ``今日成功次数``；
   - 每次上线或每轮开始先计算「距离上次过了几小时几分钟」：未到计划时间且状态未变就不重复折腾。
2. **升级与研究倒计时追踪器**（``进行中项目``）：
   - 统一记录主世界建筑、主世界实验室、夜世界建筑大师、夜世界星空实验室的实时 ``预计完成时间戳``；
   - 每轮自动核对「时间到了吗？」——只要有项目到期（或距到期 <= 5 分钟），立刻优先安排验收并续下一项。
3. **上线实景实时决策引擎**（``生成本轮托管决策``）：
   - 综合当前实时资源（金/水/黑油）、空闲工人数、账本时间差与到期项目，动态决策：
     * 资源已满且有空闲工人 + 开启刷墙 → **立刻优先刷墙**，绝不满仓空跑打鱼；
     * 建筑或研究时间已到 → **立刻优先验收并续升**；
     * 刚执行过的日常/福利 → **明确写明距上次过了几分钟并跳过不重复**。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
from 工具包.洗记录 import 洗表
from datetime import datetime
import json
from pathlib import Path
import re
import threading
import time
from typing import Any

from 模块 import 托管巡检日志
from 模块.运行节流与复盘 import 金水是否达到刷墙阈值

档案锁 = threading.RLock()
到期提前验收秒 = 300.0
到期过久不再提醒秒 = 3600.0

# 各类例行事项的默认最小不重复间隔（秒）；实际记录里的 下次计划时间戳 优先级更高
默认事项间隔秒表: dict[str, float] = {
    "clear_obstacles": 15 * 60,
    "night_clear_obstacles": 15 * 60,
    "collect_resources": 12 * 60,
    "treasury": 6 * 3600,
    "season_pass_free": 12 * 3600,
    "achievements_claim": 6 * 3600,
    "hero_journey": 3 * 3600,
    "helper_assign": 4 * 3600,
    "capital_forge_free": 20 * 3600,
    "craft_event": 4 * 3600,
    "trader_free": 20 * 3600,
    "equipment_upgrade": 6 * 3600,
    "events_page": 20 * 3600,
    "defense_log": 8 * 3600,
    "builder_upgrade": 20 * 60,
    "lab_upgrade": 30 * 60,
    "night_develop_upgrade": 15 * 60,
    "night_lab_research": 20 * 60,
    "night_clock_tower": 3 * 3600,
    "main_wall": 5 * 60,
    "night_wall": 5 * 60,
}

事项中文名表: dict[str, str] = {
    "clear_obstacles": "主世界清障碍",
    "night_clear_obstacles": "夜世界清障碍",
    "collect_resources": "领取采集器",
    "treasury": "宝库",
    "season_pass_free": "战令免费奖励",
    "achievements_claim": "成就领宝石",
    "hero_journey": "英雄征程",
    "helper_assign": "帮手指派",
    "capital_forge_free": "铸币坊",
    "capital_donate": "都城捐金币",
    "capital_raid": "都城突袭",
    "craft_event": "铸造活动",
    "trader_free": "商人免费货品",
    "equipment_upgrade": "装备升级",
    "events_page": "今日活动",
    "defense_log": "防守记录",
    "builder_upgrade": "主世界建筑升级",
    "lab_upgrade": "主世界研究所",
    "night_develop_upgrade": "夜世界建筑大师",
    "night_lab_research": "夜世界星空实验室",
    "night_clock_tower": "夜世界时光钟楼",
    "main_wall": "主世界刷墙",
    "night_wall": "夜世界刷墙",
    "magic_books": "用书",
    "super_troop": "超级兵",
}


def 账本文件路径(根目录: str | Path | None = None, *, 创建: bool = True) -> Path:
    return 托管巡检日志.巡检目录(根目录, 创建=创建) / "托管档案账本.json"


def _今天(现在: float | None = None) -> str:
    return datetime.fromtimestamp(time.time() if 现在 is None else float(现在)).strftime("%Y-%m-%d")


def 格式化已过时长(秒数: float | None) -> str:
    if 秒数 is None or 秒数 < 0:
        return "从未执行"
    总秒 = int(秒数)
    if 总秒 < 60:
        return f"{总秒}秒"
    天, 余 = divmod(总秒, 86400)
    时, 余 = divmod(余, 3600)
    分 = 余 // 60
    段: list[str] = []
    if 天:
        段.append(f"{天}天")
    if 时:
        段.append(f"{时}小时")
    if 分 or not 段:
        段.append(f"{分}分钟")
    return "".join(段)


def _空档案() -> dict[str, Any]:
    return {
        "版本": 1,
        "更新时间": 0.0,
        "更新时刻": "",
        "最近上线快照": {},
        "事项账本": {},
        "进行中项目": {},
        "刚清掉": {},
        "同步时间": {},
        "最近决策": {},
    }


def 读取档案(根目录: str | Path | None = None) -> dict[str, Any]:
    路径 = 账本文件路径(根目录, 创建=False)
    默认 = _空档案()
    if not 路径.exists():
        return 默认
    try:
        数据 = json.loads(路径.read_text(encoding="utf-8"))
        if not isinstance(数据, dict):
            return 默认
        for 键, 缺省 in 默认.items():
            if 键 not in 数据 or not isinstance(数据[键], type(缺省)):
                数据[键] = 缺省
        数据["事项账本"] = 洗表(数据["事项账本"], ("上次执行时间戳", "下次计划时间戳", "连续失败次数"))
        for 表名 in ("进行中项目", "刚清掉"):
            数据[表名] = {
                键: 项 for 键, 项 in 洗表(数据[表名], ("预计完成时间戳", "记录时间戳")).items()
                if all(isinstance(项.get(名, ""), str) for 名 in ("世界", "类别", "名称"))}
        return 数据
    except Exception:
        记录当前异常()
        return 默认


def 保存档案(档案: dict[str, Any], 根目录: str | Path | None = None, *, 现在: float | None = None) -> None:
    时间戳 = time.time() if 现在 is None else float(现在)
    try:
        with 档案锁:
            路径 = 账本文件路径(根目录, 创建=True)
            档案["更新时间"] = 时间戳
            档案["更新时刻"] = 托管巡检日志.格式化时刻(时间戳)
            临时 = 路径.with_suffix(".tmp")
            临时.write_text(json.dumps(档案, ensure_ascii=False, indent=2), encoding="utf-8")
            临时.replace(路径)
    except Exception:
        记录当前异常()


def 记录事项执行(
    任务键: str,
    状态: str,
    摘要: str = "",
    *,
    下次间隔秒: float | None = None,
    下次时间戳: float | None = None,
    根目录: str | Path | None = None,
    现在: float | None = None,
) -> dict[str, Any]:
    """把某项托管/日常/升级任务的执行时刻、结果与下次计划时刻记入持久化账本。"""
    时间戳 = time.time() if 现在 is None else float(现在)
    今日 = _今天(时间戳)
    with 档案锁:
        档案 = 读取档案(根目录)
        表 = 档案["事项账本"]
        旧 = dict(表.get(任务键) or {}) if isinstance(表.get(任务键), dict) else {}
        今日成功 = int(旧.get("今日成功次数", 0) or 0) if 旧.get("今日日期") == 今日 else 0
        if 状态 in {"成功", "已完成"}:
            今日成功 += 1

        if 下次时间戳 is not None and float(下次时间戳) > 0:
            计划戳 = float(下次时间戳)
        elif 下次间隔秒 is not None:
            计划戳 = 时间戳 + max(0.0, float(下次间隔秒))
        else:
            默认秒 = 默认事项间隔秒表.get(任务键, 20 * 60)
            计划戳 = 时间戳 + (默认秒 if 状态 not in {"失败", "异常"} else min(默认秒, 10 * 60))

        条目 = {
            "任务键": 任务键,
            "名称": 事项中文名表.get(任务键, 任务键),
            "上次执行时间戳": 时间戳,
            "上次执行时刻": 托管巡检日志.格式化时刻(时间戳),
            "上次结果": str(状态 or ""),
            "上次摘要": str(摘要 or "")[:200],
            "下次计划时间戳": 计划戳,
            "下次计划时刻": 托管巡检日志.格式化时刻(计划戳) if 计划戳 > 时间戳 else "立即可检",
            "今日日期": 今日,
            "今日成功次数": 今日成功,
            # T14：连着失败好几次要报出来（模块/停摆检查.py）；忙碌、资源不足、无目标不算失败
            "连续失败次数": int(旧.get("连续失败次数") or 0) + 1
            if any(词 in str(状态 or "") for 词 in ("失败", "异常")) else 0,
        }
        表[任务键] = 条目
        保存档案(档案, 根目录, 现在=时间戳)
        return dict(条目)


def _规范名(名称) -> str:
    """认字偶尔差一个字（「写箭女皇」），名录里有的一律存标准名；名录里没有的照原样存。"""
    from 模块.名称识别 import 名录, 标准名

    原 = str(名称 or "").strip()
    try:
        名 = 标准名(原)
        return 名 if 名 in 名录() else 原
    except Exception:
        记录当前异常()
        return 原


def 在升名单(世界: str, 类别: str, *, 根目录: str | Path | None = None, 现在: float | None = None) -> set[str]:
    """账本里还要一分钟以上才完工的名字（标准名）。每次打开建造菜单都会按顶部实际列表更新。"""
    时间戳 = time.time() if 现在 is None else float(现在)
    结果: set[str] = set()
    for 项 in (读取档案(根目录).get("进行中项目") or {}).values():
        if not isinstance(项, dict) or 项.get("世界") != 世界 or 项.get("类别") != 类别:
            continue
        try:
            if float(项.get("预计完成时间戳") or 0) > 时间戳 + 60:
                结果.add(_规范名(项.get("名称")))
        except (TypeError, ValueError):
            continue
    return 结果


def 记录进行中项目(
    *,
    世界: str,
    类别: str,
    名称: str,
    剩余秒: float | None,
    新派: bool = False,
    根目录: str | Path | None = None,
    现在: float | None = None,
) -> dict[str, Any] | None:
    """记录一条正在升级/研究的实时倒计时项目，供后续轮次自动判断是否到期。

    ``新派``＝刚派出去的：同名的已经有一个在升（两座加农炮）就另记一条，不盖掉那一个。
    """
    if not 名称:
        return None
    名称 = _规范名(名称)
    时间戳 = time.time() if 现在 is None else float(现在)
    有效剩余 = int(round(float(剩余秒))) if 剩余秒 is not None and float(剩余秒) > 0 else None
    完工戳 = (时间戳 + 有效剩余) if 有效剩余 is not None else 0.0
    键 = f"{世界}:{类别}:{名称}"
    with 档案锁:
        档案 = 读取档案(根目录)
        if 新派:
            还在升 = {键名 for 键名, 项 in 档案["进行中项目"].items()
                   if float((项 or {}).get("预计完成时间戳") or 0) > 时间戳}
            键 = _不重的键(键, 还在升)
        条目 = {
            "键": 键,
            "世界": 世界,
            "类别": 类别,
            "名称": str(名称).strip(),
            "记录时间戳": 时间戳,
            "记录时刻": 托管巡检日志.格式化时刻(时间戳),
            "剩余秒记录": 有效剩余,
            "预计完成时间戳": 完工戳,
            "预计完成时刻": 托管巡检日志.格式化时刻(完工戳) if 完工戳 > 0 else "未知",
            "状态": "进行中",
            **({"刚派": True} if 新派 else {}),      # 是自己派出去时记的，不是翻菜单读到的
        }
        档案["进行中项目"][键] = 条目
        保存档案(档案, 根目录, 现在=时间戳)
        return dict(条目)


def _不重的键(键: str, 已有) -> str:
    """同名的第二个写成「…#2」。"""
    if 键 not in 已有:
        return 键
    序 = 2
    while f"{键}#{序}" in 已有:
        序 += 1
    return f"{键}#{序}"


def 同步时间(世界: str, 类别: str, 档案: dict | None = None, *, 根目录: str | Path | None = None) -> float:
    """上一次照着建造菜单顶部把这一类对过一遍的时间；没对过是 0。"""
    try:
        return float(((读取档案(根目录) if 档案 is None else 档案).get("同步时间") or {}).get(f"{世界}:{类别}") or 0.0)
    except (AttributeError, TypeError, ValueError):
        return 0.0


def 多记了几个(忙的人: int, *, 根目录: str | Path | None = None, 现在: float | None = None) -> int:
    """账本里主世界还没到点的升级，比真正在忙的工人多几个：多出来的就是用书、药水、宝石提早结束的。"""
    时间戳 = time.time() if 现在 is None else float(现在)
    在升 = sum(
        1 for 项 in (读取档案(根目录).get("进行中项目") or {}).values()
        if isinstance(项, dict) and 项.get("世界") == "主世界" and 项.get("类别") == "建筑"
        and float(项.get("预计完成时间戳") or 0) > 时间戳 + 60
    )
    return max(0, 在升 - max(0, int(忙的人)))


_像时间 = re.compile(r"[\d天日小时時分钟鐘秒]+")
同一行差, 切开的缝 = 9.0, 30.0


def _拼回被切开的时间(条目们: list[tuple[float, float, float, str]]) -> list[tuple[float, str]]:
    """「19小时26分」常被认成「19小时」「26分」两截：同一行挨着的先从左到右拼回去，再读多久。

    12/23 17 点起飞龙还要 19 小时，只拿到后半截「26分」，半小时后就当研究完了，来回白跑验收，
    还为「快空出来的研究所」专抢圣水。
    """
    时间 = sorted((条 for 条 in 条目们 if _像时间.fullmatch(条[3])), key=lambda 条: 条[1])
    别的 = [(条[0], 条[3]) for 条 in 条目们 if not _像时间.fullmatch(条[3])]
    段们: list[list[tuple[float, float, float, str]]] = []
    for 条 in 时间:
        接 = next((段 for 段 in 段们 if abs(段[-1][0] - 条[0]) <= 同一行差 and -8 <= 条[1] - 段[-1][2] <= 切开的缝), None)
        (接.append(条) if 接 is not None else 段们.append([条]))
    return sorted(别的 + [(段[0][0], "".join(条[3] for 条 in 段)) for 段 in 段们])


class 升级中名单(list):
    """[(名称, 剩余秒)]；``没读全`` 是看见了名字、剩余时间没读到或漏了字的那几个。"""

    def __init__(self, 项们=(), 没读全=()):
        super().__init__(项们)
        self.没读全: list[str] = list(没读全)


def 解析建造菜单顶部升级中项目(ocr结果) -> 升级中名单:
    """从主/夜世界建造菜单 OCR 中提取「建议升级/其他升级」上方正在升级/研究的 (名称, 剩余秒) 列表。"""
    if not ocr结果:
        return 升级中名单()
    忽略标题 = (
        "建筑和英雄", "建築和英雄", "建造和英雄", "建明和英", "建纳和英",
        "军队升级", "軍隊升級", "部队升级", "部隊升級",
        "建议升级", "建議升級", "建设升级", "其他升级", "其他升級",
    )
    分界y: float | None = None
    条目们: list[tuple[float, float, float, str]] = []      # (y, 左, 右, 字)
    for 项 in ocr结果:
        if not isinstance(项, (list, tuple)) or len(项) < 2 or not 项[0]:
            continue
        文本 = str(项[1] or "").replace(" ", "").strip()
        if not 文本:
            continue
        try:
            xs = [float(p[0]) for p in 项[0]]
            ys = [float(p[1]) for p in 项[0]]
            左, 右, cy = min(xs), max(xs), (min(ys) + max(ys)) / 2.0
        except (TypeError, ValueError, IndexError):
            continue
        if any(标 in 文本 for 标 in ("建议升级", "建議升級", "建设升级", "其他升级", "其他升級")):
            if 分界y is None or cy < 分界y:
                分界y = cy
            continue
        if 42 <= cy <= 520:
            条目们.append((cy, 左, 右, 文本))
    if 分界y is None:
        return 升级中名单()

    顶部 = _拼回被切开的时间(sorted((t for t in 条目们 if t[0] < 分界y - 4), key=lambda t: (t[0], t[1])))
    名称们: list[tuple[float, str]] = []
    时长们: list[tuple[float, int]] = []
    for cy, 文 in 顶部:
        if any(标 in 文 for 标 in 忽略标题):
            continue
        秒 = 托管巡检日志.解析剩余时长秒(文)
        if 秒 is not None:
            # 「47分钟18秒」常被认成两截；后半截「18秒」不是名字（12/22 记进账本，成了一座叫「18秒」的建筑）。
            if 秒 >= 60:
                时长们.append((cy, int(秒) // 60 * 60))
        elif 托管巡检日志.时长没读全(文):
            continue
        elif any("\u4e00" <= c <= "\u9fff" for c in 文) and len(文) >= 2:
            名称们.append((cy, 文))

    结果 = 升级中名单()
    已用时长索引: set[int] = set()
    for ny, 名 in 名称们:
        最佳 = None
        for idx, (ty, 秒) in enumerate(时长们):
            if idx in 已用时长索引:
                continue
            差距 = abs(ty - ny)
            if 差距 <= 28 and (最佳 is None or 差距 < 最佳[0]):
                最佳 = (差距, idx, 秒)
        if 最佳 is not None:
            已用时长索引.add(最佳[1])
            结果.append((名, 最佳[2]))
        else:
            结果.没读全.append(名)
    return 结果


清掉留多久秒 = 1800


def _先不信(旧: Any, 完工戳: float, 现在: float) -> bool:
    """同一项的剩余时间突然少了一大截（12/23 飞龙还有 13 小时多，读成 1 小时）：先留着原来记的，记下这次读到的。

    真被药水、学徒加快了，隔 20 分钟以上再看还是同一个完工时间，就改过来；刚好差 10 小时、整天的
    多半是漏了最前面的数字，要看到四次才信。
    """
    if not isinstance(旧, dict):
        return False
    旧完工 = float(旧.get("预计完成时间戳") or 0.0)
    差, 旧剩 = 旧完工 - 完工戳, 旧完工 - 现在
    if 差 <= 7200 or 完工戳 - 现在 >= 旧剩 * 0.5:
        return False
    疑 = 旧.get("疑似") if isinstance(旧.get("疑似"), dict) else {}
    if abs(float(疑.get("完工") or 0.0) - 完工戳) > 600:
        疑 = {"完工": 完工戳, "上次": 现在, "次": 1}
    elif 现在 - float(疑.get("上次") or 0.0) >= 1200:
        疑 = {"完工": 完工戳, "上次": 现在, "次": int(疑.get("次") or 1) + 1}
    旧["疑似"] = 疑
    漏头 = any(min(差 % 整, 整 - 差 % 整) <= 600 for 整 in (36000, 86400))
    return 疑["次"] < (4 if 漏头 else 2)


def 批量同步建造菜单升级中项目(
    世界: str,
    类别: str,
    项目列表: list[tuple[str, int]],
    *,
    看全了: bool = False,
    根目录: str | Path | None = None,
    现在: float | None = None,
) -> list[dict[str, Any]]:
    """根据当前建造菜单顶部实拍到的升级中项目与剩余秒数，刷新该世界该类别的进行中账本。"""
    时间戳 = time.time() if 现在 is None else float(现在)
    with 档案锁:
        档案 = 读取档案(根目录)
        表 = 档案["进行中项目"]
        # 菜单滚到一半，最上面那行会被标题遮住，看着像升完了；留半小时，再看到时照样拿来比。12/25 女皇还有
        # 11 小时，被遮了一下就删了，6 秒后读成 1 小时也没人拦，留着刷墙的工人跟着被派去升 7 天的王。
        刚清掉 = 档案["刚清掉"] = {键: 项 for 键, 项 in 档案["刚清掉"].items()
                           if 0 <= 时间戳 - float(项.get("清掉时间") or 0) < 清掉留多久秒}
        前缀 = f"{世界}:{类别}:"
        新键集: set[str] = set()
        结果: list[dict[str, Any]] = []
        for 名, 剩余秒 in 项目列表 or ():
            净名 = _规范名(名)
            if not 净名 or not 剩余秒 or int(剩余秒) <= 0:
                continue
            键 = _不重的键(f"{前缀}{净名}", 新键集)
            新键集.add(键)
            完工戳 = 时间戳 + int(剩余秒)
            只有一个 = not any(别.startswith(f"{前缀}{净名}#") for 别 in (*表, *新键集))      # 同名的两座会换位置，不比
            旧 = 表.get(键) or 刚清掉.pop(键, None)
            if 只有一个 and _先不信(旧, 完工戳, 时间戳):
                表[键] = 旧
                结果.append(dict(旧))
                continue
            条目 = {
                "键": 键,
                "世界": 世界,
                "类别": 类别,
                "名称": 净名,
                "记录时间戳": 时间戳,
                "记录时刻": 托管巡检日志.格式化时刻(时间戳),
                "剩余秒记录": int(剩余秒),
                "预计完成时间戳": 完工戳,
                "预计完成时刻": 托管巡检日志.格式化时刻(完工戳),
                "状态": "进行中",
            }
            表[键] = 条目
            结果.append(dict(条目))
        # 名字还在顶部、只是剩余时间没读全的：还没完工，留着原来记的完工时间（rc377）
        for 名 in getattr(项目列表, "没读全", ()):
            净名 = _规范名(名)
            旧的 = 净名 and next((键 for 键 in 表 if 键 not in 新键集 and (键 == f"{前缀}{净名}" or 键.startswith(f"{前缀}{净名}#"))), None)
            if 旧的:
                新键集.add(旧的)
        # 本次亲眼看到该类别的建造菜单顶部列表时，把已不在顶部（已经完工）的旧记录标记清除
        if 新键集 or 看全了:
            档案["同步时间"][f"{世界}:{类别}"] = 时间戳
            for 旧键 in list(表.keys()):
                if 旧键.startswith(前缀) and 旧键 not in 新键集:
                    去掉 = 表.pop(旧键)
                    if float(去掉.get("预计完成时间戳") or 0) > 时间戳 + 60:
                        刚清掉[旧键] = {**去掉, "清掉时间": 时间戳}
        保存档案(档案, 根目录, 现在=时间戳)
        return 结果


def 清除进行中项目(世界: str, 类别: str, 名称: str = "", *, 根目录: str | Path | None = None) -> None:
    """当确认升级/研究已完成或变空闲时，从进行中列表移除。"""
    名称 = _规范名(名称)
    with 档案锁:
        档案 = 读取档案(根目录)
        表 = 档案["进行中项目"]
        前缀 = f"{世界}:{类别}:{名称}" if 名称 else f"{世界}:{类别}:"
        改动 = False
        for 键 in list(表.keys()):
            if (名称 and (键 == 前缀 or 键.startswith(前缀 + "#"))) or (not 名称 and 键.startswith(前缀)):
                del 表[键]
                改动 = True
        if 改动:
            保存档案(档案, 根目录)


def _到期后看过还全忙(工人状态: Any, 完工戳: float) -> bool:
    """倒计时到了以后又看过工人，还是一个都不闲：那一项早就验收过、换成别的了，或者当初时间读错。"""
    if not isinstance(工人状态, dict):
        return False
    try:
        if 工人状态.get("工人总数") == 0:      # 没读到，不是全忙
            return False
        空闲 = int(next(工人状态[键] for 键 in ("空闲工人", "空闲", "空闲建筑大师") if 工人状态.get(键) is not None))
        return 空闲 == 0 and float(工人状态.get("更新时间") or 0.0) >= 完工戳 + 120.0
    except (StopIteration, TypeError, ValueError):
        return False


def 扫描到期项目(
    档案: dict[str, Any],
    *,
    现在: float | None = None,
    提前验收秒: float = 到期提前验收秒,
    工人状态: Any = None,
    夜世界工人状态: Any = None,
) -> dict[str, Any]:
    """核对所有记录在案的升级/研究倒计时：哪些时间已到、哪些仍在跑、最早还要多久。

    给了工人状态，就把「到期后看过、工人还是全忙」的那几项去掉（12/23 箭塔到期后每轮都喊验收，喊了一小时）。
    """
    时间戳 = time.time() if 现在 is None else float(现在)
    已到期: list[dict[str, Any]] = []
    进行中: list[dict[str, Any]] = []
    触发任务键: set[str] = set()

    映射 = {
        ("主世界", "建筑"): "builder_upgrade",
        ("主世界", "实验室"): "lab_upgrade",
        ("夜世界", "建筑"): "night_develop_upgrade",
        ("夜世界", "实验室"): "night_lab_research",
    }

    for 项 in (档案.get("进行中项目") or {}).values():
        if not isinstance(项, dict):
            continue
        完工戳 = float(项.get("预计完成时间戳", 0.0) or 0.0)
        if 完工戳 <= 0:
            continue
        剩余 = 完工戳 - 时间戳
        if 剩余 < -到期过久不再提醒秒:
            # rc263：英雄殿堂 01:22 就完工了，账本里一直留着，之后每轮都喊「已到期 → 优先验收续升」。
            # 到期一小时还没被新的升级覆盖，说明已经验收过或换成别的了，不再当成到期项。
            continue
        if 剩余 < 0 and 项.get("类别") == "建筑" and _到期后看过还全忙(
                夜世界工人状态 if 项.get("世界") == "夜世界" else 工人状态, 完工戳):
            continue
        信息 = {
            "世界": 项.get("世界", ""),
            "类别": 项.get("类别", ""),
            "名称": 项.get("名称", ""),
            "预计完成时刻": 项.get("预计完成时刻", ""),
            "剩余秒": int(round(剩余)),
        }
        if 剩余 <= float(提前验收秒):
            超期描述 = f"已到期(超期{格式化已过时长(-剩余)})" if 剩余 < 0 else f"即将到期(剩{格式化已过时长(剩余)})"
            信息["状态说明"] = 超期描述
            已到期.append(信息)
            任务键 = 映射.get((信息["世界"], 信息["类别"]))
            if 任务键:
                触发任务键.add(任务键)
        else:
            信息["状态说明"] = f"剩{格式化已过时长(剩余)}"
            进行中.append(信息)

    进行中.sort(key=lambda x: x["剩余秒"])
    最早剩秒 = 进行中[0]["剩余秒"] if 进行中 else None
    最早摘要 = (
        f"{进行中[0]['世界']}{进行中[0]['名称']}({进行中[0]['状态说明']})"
        if 进行中
        else ""
    )
    return {
        "已到期": 已到期,
        "进行中": 进行中,
        "到期触发任务键": sorted(触发任务键),
        "最早完工剩余秒": 最早剩秒,
        "最早完工摘要": 最早摘要,
    }


def 评估事项间隔(
    档案: dict[str, Any],
    任务键: str,
    *,
    现在: float | None = None,
    强制到期集合: set[str] | None = None,
) -> dict[str, Any]:
    """计算某事项距离上次做了多久，决定本轮是否需要执行（绝不盲目重复）。"""
    时间戳 = time.time() if 现在 is None else float(现在)
    名称 = 事项中文名表.get(任务键, 任务键)
    if 强制到期集合 and 任务键 in 强制到期集合:
        return {
            "任务键": 任务键,
            "名称": 名称,
            "应执行": True,
            "已过秒": None,
            "原因": f"{名称}：关联升级/研究倒计时已到，立即验收并续下一项",
        }

    条目 = (档案.get("事项账本") or {}).get(任务键)
    if not isinstance(条目, dict) or not 条目.get("上次执行时间戳"):
        return {
            "任务键": 任务键,
            "名称": 名称,
            "应执行": True,
            "已过秒": None,
            "原因": f"{名称}：账本无历史记录，首次执行",
        }

    上次戳 = float(条目.get("上次执行时间戳", 0.0) or 0.0)
    计划戳 = float(条目.get("下次计划时间戳", 0.0) or 0.0)
    if 上次戳 > 时间戳 + 300:      # 电脑时间往回调过，照原来的计划要多等几小时
        计划戳 = 0.0
    已过秒 = max(0.0, 时间戳 - 上次戳)
    上次时分 = str(条目.get("上次执行时刻") or "")[-8:-3] or "上次"
    上次结果 = str(条目.get("上次结果") or "")

    if 时间戳 >= 计划戳:
        return {
            "任务键": 任务键,
            "名称": 名称,
            "应执行": True,
            "已过秒": int(已过秒),
            "原因": f"{名称}：距上次({上次时分},{上次结果})已过{格式化已过时长(已过秒)}，已到点执行",
        }

    剩余秒 = max(0.0, 计划戳 - 时间戳)
    return {
        "任务键": 任务键,
        "名称": 名称,
        "应执行": False,
        "已过秒": int(已过秒),
        "剩余秒": int(剩余秒),
        "原因": f"{名称}：距上次({上次时分},{上次结果})仅过{格式化已过时长(已过秒)}，还差{格式化已过时长(剩余秒)}，不重复",
    }


夜世界记录有效秒 = 3 * 3600
夜世界重看间隔秒 = 1800
夜世界去过键 = "night_visit"


def 夜世界该去看的理由(夜工: dict | None, 档案: dict | None, 上次出发: float = 0.0, 现在: float | None = None) -> str:
    """库里记着「夜世界满仓、大师全忙」时，这份记录还能不能信；不能信就返回理由。

    rc303：这份记录只有去了夜世界才会更新。rc265 起一看到它就不出海，12/18 05:45 之后
    22 个半小时一次都没去，星空实验室 12:46 就空了，大师闲着、两种资源满着。
    """
    现在 = time.time() if 现在 is None else float(现在)
    if 0 <= 现在 - float(上次出发 or 0.0) < 夜世界重看间隔秒:
        return ""
    try:
        看过 = float((夜工 or {}).get("更新时间") or 0.0)
        看过 = 看过 if 看过 <= 现在 + 300 else 0.0
    except (TypeError, ValueError):
        看过 = 0.0
    for 项 in ((档案 or {}).get("进行中项目") or {}).values():
        if not isinstance(项, dict) or 项.get("世界") != "夜世界":
            continue
        try:
            完工 = float(项.get("预计完成时间戳") or 0.0)
        except (TypeError, ValueError):
            continue
        if 看过 < 完工 <= 现在:
            return f"夜世界{项.get('类别') or ''}「{项.get('名称') or '项目'}」已经完工"
    if 现在 - 看过 >= 夜世界记录有效秒:
        return f"上次看大师是 {格式化已过时长(现在 - 看过)}前" if 看过 > 0 else "还没看过夜世界大师"
    return ""


def 生成本轮托管决策(
    *,
    家乡资源: dict | None = None,
    历史峰值: dict | None = None,
    工人状态: dict | None = None,
    夜世界资源: dict | None = None,
    夜世界工人状态: dict | None = None,
    设置: Any = None,
    根目录: str | Path | None = None,
    现在: float | None = None,
) -> dict[str, Any]:
    """综合实时画面状态（主/夜世界分开的资源满不满、工人闲不闲）+ 持久化账本（上次几点做过、升级时间到没到），生成本轮托管决策。"""
    时间戳 = time.time() if 现在 is None else float(现在)
    档案 = 读取档案(根目录)
    到期 = 扫描到期项目(档案, 现在=时间戳, 工人状态=工人状态, 夜世界工人状态=夜世界工人状态)
    到期键集 = set(到期["到期触发任务键"])

    # 1) 主世界实景资源满仓与刷墙优先判断
    阈值 = 90
    if 设置 is not None:
        try:
            阈值 = max(50, min(100, int(getattr(设置, "刷墙资源阈值比例", 90) or 90)))
        except (TypeError, ValueError):
            阈值 = 90
    资源满仓, 满仓明细 = (
        金水是否达到刷墙阈值(家乡资源, 阈值比例=阈值, 历史峰值=历史峰值)
        if isinstance(家乡资源, dict) and 家乡资源
        else (False, [])
    )
    # 1b) 夜世界独立资源满仓与建筑大师状态判断（绝不与主世界混在一起）
    夜世界满仓明细: list[str] = []
    夜世界双满仓 = False
    夜世界任一满仓 = False
    if isinstance(夜世界资源, dict) and 夜世界资源 and 夜世界资源.get("识别成功") is not False:
        try:
            from 工具包.工具函数 import 夜世界资源满仓状态

            夜满 = 夜世界资源满仓状态(夜世界资源)
            夜世界双满仓 = bool(夜满.get("双满仓", False))
            夜世界任一满仓 = bool(夜满.get("任一满仓", False))
            夜限 = 夜满.get("上限") or {}
            for 币 in ("金币", "圣水"):
                if 夜满.get(f"{币}满仓"):
                    限 = int(夜限.get(币, 0) or 0)
                    现 = int(夜世界资源.get(币, 0) or 0)
                    夜世界满仓明细.append(f"夜{币} {现:,}/{限:,}" if 限 > 0 else f"夜{币} {现:,}")
        except Exception:
            记录当前异常()
    夜世界空闲大师 = None
    夜世界总大师 = None
    if isinstance(夜世界工人状态, dict):
        try:
            夜世界空闲大师 = int(夜世界工人状态.get("空闲", 夜世界工人状态.get("空闲建筑大师")))
            夜世界总大师 = int(夜世界工人状态.get("总数", 夜世界工人状态.get("建筑大师总数")))
        except (TypeError, ValueError):
            夜世界空闲大师 = None
            夜世界总大师 = None
    跳过夜世界 = bool(
        (夜世界双满仓 or (夜世界任一满仓 and 夜世界空闲大师 == 0))
        and (not 资源满仓)
    )
    空闲工人 = None
    总工人 = None
    if isinstance(工人状态, dict):
        try:
            空闲工人 = int(工人状态.get("空闲工人", 工人状态.get("空闲")))
            总工人 = int(工人状态.get("工人总数", 工人状态.get("总数")))
        except (TypeError, ValueError):
            空闲工人 = None
            总工人 = None
    开启刷墙 = bool(getattr(设置, "开启刷墙", False) or getattr(设置, "满仓自动顺手刷墙", False)) if 设置 is not None else True

    优先刷墙 = bool(资源满仓 and 开启刷墙 and (空闲工人 is None or 空闲工人 > 0))
    优先刷墙原因 = ""
    if 优先刷墙:
        工文 = f"空闲工人{空闲工人}/{总工人}" if 空闲工人 is not None and 总工人 else "有可用工人"
        优先刷墙原因 = f"主世界资源已满({'、'.join(满仓明细)})且{工文} → 优先刷墙消化溢出资源"
    elif 资源满仓 and 空闲工人 == 0:
        优先刷墙原因 = f"主世界资源已满({'、'.join(满仓明细)})但工人全忙(0/{总工人}) → 暂无法刷墙"

    # 2) 按账本时间表评估主要托管事项
    需检查键 = (
        "clear_obstacles", "collect_resources", "builder_upgrade", "lab_upgrade",
        "treasury", "season_pass_free", "achievements_claim", "helper_assign",
        "craft_event", "trader_free", "equipment_upgrade", "events_page",
    )
    事项评估 = {
        键: 评估事项间隔(档案, 键, 现在=时间戳, 强制到期集合=到期键集)
        for 键 in 需检查键
    }
    跳过不重复 = [项 for 项 in 事项评估.values() if not 项["应执行"]]
    到点应做 = [项["名称"] for 项 in 事项评估.values() if 项["应执行"]]

    # 3) 汇总一句清晰的人类可读中文决策日志
    要点: list[str] = []
    if 优先刷墙原因:
        要点.append(优先刷墙原因)
    if 到期["已到期"]:
        到期文 = "、".join(f"{x['世界']}{x['名称']}({x['状态说明']})" for x in 到期["已到期"][:4])
        要点.append(f"升级/研究已到期：{到期文} → 优先验收续升")
    elif 到期["最早完工摘要"]:
        要点.append(f"进行中{len(到期['进行中'])}项(最早完工:{到期['最早完工摘要']})")
    if 跳过不重复:
        # 以前每条都写「距上次(…)仅过…，还差…，不重复」，一轮两遍，一天几百行，要看的反而找不到
        快的 = sorted(跳过不重复, key=lambda 项: 项.get("剩余秒") or 0)[:3]
        要点.append(f"未到点 {len(跳过不重复)} 项，最近的：" + "、".join(
            f"{项['名称']}（{格式化已过时长(项.get('剩余秒'))}后）" for 项 in 快的))
    if 到点应做:
        要点.append("本轮到点执行：" + "、".join(到点应做[:6]))
    决策摘要 = "｜".join(要点) if 要点 else "按托管计划执行"

    from 模块.任务时序 import 下次检查
    决策 = {
        "分段唤醒": 下次检查(档案, 工人状态, 时间戳),
        "时刻": 托管巡检日志.格式化时刻(时间戳),
        "资源满仓": 资源满仓,
        "满仓明细": 满仓明细,
        "夜世界双满仓": 夜世界双满仓,
        "夜世界任一满仓": 夜世界任一满仓,
        "夜世界满仓明细": 夜世界满仓明细,
        "跳过夜世界": 跳过夜世界,
        "优先刷墙": 优先刷墙,
        "优先刷墙原因": 优先刷墙原因,
        "已到期项目": 到期["已到期"],
        "进行中项目": 到期["进行中"],
        "到期触发任务键": 到期["到期触发任务键"],
        "事项评估": 事项评估,
        "跳过不重复数": len(跳过不重复),
        "摘要": 决策摘要,
    }
    with 档案锁:
        新档案 = 读取档案(根目录)
        新档案["最近上线快照"] = {
            "时刻": 决策["时刻"],
            "家乡资源": dict(家乡资源) if isinstance(家乡资源, dict) else {},
            "夜世界资源": dict(夜世界资源) if isinstance(夜世界资源, dict) else {},
            "工人状态": {"空闲": 空闲工人, "总数": 总工人} if 空闲工人 is not None else {},
            "夜世界工人状态": {"空闲": 夜世界空闲大师, "总数": 夜世界总大师} if 夜世界空闲大师 is not None else {},
            "资源满仓": 资源满仓,
            "满仓明细": 满仓明细,
            "夜世界满仓明细": 夜世界满仓明细,
        }
        新档案["最近决策"] = {
            "时刻": 决策["时刻"],
            "优先刷墙": 优先刷墙,
            "优先刷墙原因": 优先刷墙原因,
            "到期触发任务键": 决策["到期触发任务键"],
            "进行中数量": len(到期["进行中"]),
            "跳过不重复数": len(跳过不重复),
            "摘要": 决策摘要,
        }
        保存档案(新档案, 根目录, 现在=时间戳)
    return 决策


# ======================================================================
# rc318：动态局势评分调度、冲缺口连打判定与单任务局部熔断隔离
# ======================================================================

托管策略模式们 = (
    "均衡发育",
    "冲本速升",
    "满防稳发育",
    "冲第6工人优先夜世界",
    "纯刷墙刷资源",
)

_支线熔断记录: dict[tuple[str, str], dict[str, Any]] = {}      # （哪个号, 任务键）：副号打不成的，不能连主号一起停


def _熔断键(任务键: str) -> tuple[str, str]:
    from 模块 import 多账号隔离

    return 多账号隔离.当前激活槽键(), str(任务键)


def 要紧的(摘要: str) -> str:
    """决策摘要去掉「未到点」那一段和数字，用来比这一次和上一次要做的事有没有不同。"""
    return "｜".join(
        re.sub(r"[\d,]+", "", 段) for 段 in str(摘要 or "").split("｜") if not 段.startswith("未到点"))


def 重置支线熔断状态() -> None:
    """仅供测试重置内存级单任务熔断表。"""
    with 档案锁:
        _支线熔断记录.clear()


def 任务是否熔断中(任务键: str, *, 现在: float | None = None) -> tuple[bool, str]:
    时间戳, 键 = time.monotonic() if 现在 is None else float(现在), _熔断键(任务键)
    with 档案锁:
        项 = _支线熔断记录.get(键)
        if not 项:
            return False, ""
        到期 = float(项.get("熔断截止", 0.0) or 0.0)
        if 时间戳 < 到期:
            剩分 = max(1, int(round((到期 - 时间戳) / 60.0)))
            return True, f"已局部熔断隔离（剩余约{剩分}分钟，原因：{项.get('原因') or '连续未完成'}）"
    return False, ""


def 记录支线故障与熔断(
    任务键: str,
    原因: str = "",
    *,
    连续阈值: int = 2,
    熔断秒: float = 3600.0,
    现在: float | None = None,
) -> tuple[bool, int]:
    """记录单个托管支线任务连续失败；达到阈值后仅隔离该支线，避免拖死整机。"""
    时间戳 = time.monotonic() if 现在 is None else float(现在)
    键 = _熔断键(任务键)
    with 档案锁:
        项 = dict(_支线熔断记录.get(键) or {})
        次数 = int(项.get("连续失败", 0) or 0) + 1
        已熔断 = 次数 >= max(1, int(连续阈值))
        项["连续失败"] = 次数
        项["原因"] = str(原因 or "")[:80]
        if 已熔断:
            项["熔断起"] = 时间戳
            项["熔断截止"] = 时间戳 + max(60.0, float(熔断秒))
            项["连续失败"] = 0
        _支线熔断记录[键] = 项
    return 已熔断, 次数


def 闲着就提前再试(隔离多久秒: float = 900.0, *, 现在: float | None = None) -> list[str]:
    """这轮什么都没得做：隔离满一刻钟的支线放出来再试，不干等满一小时。返回放出来的键。"""
    时间戳 = time.monotonic() if 现在 is None else float(现在)
    放, 我 = [], _熔断键("")[0]
    with 档案锁:
        for (槽, 键), 项 in _支线熔断记录.items():
            if 槽 == 我 and float(项.get("熔断截止", 0.0) or 0.0) > 时间戳 >= float(项.get("熔断起", 时间戳)) + 隔离多久秒:
                项["熔断截止"] = 0.0
                放.append(键)
    return 放


def 重置支线故障(任务键: str) -> None:
    键 = _熔断键(任务键)
    with 档案锁:
        _支线熔断记录.pop(键, None)


def _主世界最早完工剩余秒(决策: dict[str, Any] | None) -> float | None:
    进行中 = (决策 or {}).get("进行中项目") or []
    候选 = [
        float(项.get("剩余秒"))
        for 项 in 进行中
        if isinstance(项, dict) and str(项.get("世界") or "") == "主世界" and 项.get("剩余秒") is not None
    ]
    return min(候选) if 候选 else None


def 检查是否锁定冲缺口连打(
    *,
    决策: dict[str, Any] | None = None,
    策略模式: str = "均衡发育",
    默认单批场次: int = 3,
) -> tuple[int, str]:
    """根据当前局势动态决定主世界单批连打场次，避免机械打满 3 场硬切世界。"""
    基础 = max(1, int(默认单批场次 or 3))
    模式 = str(策略模式 or "均衡发育")
    if (决策 or {}).get("资源满仓"):
        return 基础, ""
    if 模式 == "纯刷墙刷资源":
        return max(基础, 6), "纯刷墙刷资源模式：未满仓连续冲刺"
    最早剩秒 = _主世界最早完工剩余秒(决策)
    if 最早剩秒 is not None and 0 < 最早剩秒 <= 45 * 60:
        return max(基础, 5), f"主世界最早项目 {max(1, int(最早剩秒 // 60))} 分钟内完工，扩大连打场次提前攒齐缺口"
    if 模式 == "冲本速升":
        return max(基础, 5), "冲本速升模式：主世界未满仓优先连打攒升级费"
    return 基础, ""


def 动态排序托管作业(
    候选作业: list[str],
    *,
    决策: dict[str, Any] | None = None,
    策略模式: str = "均衡发育",
    主世界资源: dict[str, Any] | None = None,
    主世界工人: dict[str, Any] | None = None,
    夜世界资源: dict[str, Any] | None = None,
    夜世界工人: dict[str, Any] | None = None,
    现在: float | None = None,
) -> tuple[list[str], str, list[str]]:
    """按实时资源、工人空闲/完工时间、托管策略模式对托管作业动态打分排序。

    返回 ``(排序后的可执行作业列表, 人类可读评分摘要, 被局部熔断跳过的任务说明列表)``。
    """
    模式 = str(策略模式 or "均衡发育")
    if 模式 not in 托管策略模式们:
        模式 = "均衡发育"
    决策 = 决策 or {}
    主满 = bool(决策.get("资源满仓", False))
    夜双满 = bool(决策.get("夜世界双满仓", False))
    夜任满 = bool(决策.get("夜世界任一满仓", False))
    最早主剩秒 = _主世界最早完工剩余秒(决策)

    主空闲 = None
    if isinstance(主世界工人, dict) and 主世界工人.get("空闲工人") is not None:
        try:
            主空闲 = int(主世界工人.get("空闲工人"))
        except (TypeError, ValueError):
            主空闲 = None
    夜空闲 = None
    if isinstance(夜世界工人, dict) and 夜世界工人.get("空闲") is not None:
        try:
            夜空闲 = int(夜世界工人.get("空闲"))
        except (TypeError, ValueError):
            夜空闲 = None

    评分项: list[tuple[int, int, str, str]] = []
    熔断跳过: list[str] = []

    任务简称 = {
        "event": "部落竞赛",
        "main_star_bonus": "主世界拿星",
        "ranked_battle": "排位赛",
        "main_resource": "主世界打鱼",
        "night_star_bonus": "夜世界拿星",
        "night_resource": "夜世界打鱼",
    }

    for 序号, 键 in enumerate(候选作业 or []):
        熔断中, 熔断原因 = 任务是否熔断中(键, 现在=现在)
        if 熔断中:
            熔断跳过.append(f"{任务简称.get(键, 键)}{熔断原因}")
            continue
        分 = 50
        理由们: list[str] = []
        if 键 == "event":
            分 = 88
            理由们.append("限时竞赛")
        elif 键 == "ranked_battle":
            分 = 84
            理由们.append("周排位次数")
            if 主满:
                分 += 8
                理由们.append("满仓优先清排位")
        elif 键 == "main_star_bonus":
            分 = 80 if not 主满 else 76
            理由们.append("每日胜利之星")
        elif 键 == "main_resource":
            if 主满:
                分 = 40
                理由们.append("主世界已满")
            else:
                分 = 78
                if 主空闲 is not None and 主空闲 > 0:
                    分 += 14
                    理由们.append(f"有{主空闲}空闲工人急需资源")
                elif 最早主剩秒 is not None and 0 < 最早主剩秒 <= 45 * 60:
                    分 += 12
                    理由们.append(f"工人{max(1, int(最早主剩秒 // 60))}分内完工冲缺口")
                if 模式 in ("冲本速升", "纯刷墙刷资源"):
                    分 += 8
                    理由们.append(模式)
        elif 键 == "night_star_bonus":
            分 = 68 if not 夜双满 else 38
            if 模式 == "冲第6工人优先夜世界" and not 夜双满:
                分 += 22
                理由们.append("冲6工人优先")
            elif 主满 and not 夜双满:
                分 += 16
                理由们.append("主满转夜世界")
        elif 键 == "night_resource":
            if 夜双满:
                分 = 30
                理由们.append("夜世界双满")
            elif 夜任满 and 夜空闲 == 0:
                分 = 36
                理由们.append("夜单满且无大师")
            else:
                分 = 64
                if 夜空闲 is not None and 夜空闲 > 0:
                    分 += 16
                    理由们.append(f"夜有{夜空闲}空闲大师")
                if 模式 == "冲第6工人优先夜世界":
                    分 += 20
                    理由们.append("冲6工人优先")
                elif 主满:
                    分 += 16
                    理由们.append("主满转夜世界")
                elif 模式 == "纯刷墙刷资源":
                    分 -= 14

        理由 = "、".join(理由们[:2]) if 理由们 else "常规调度"
        评分项.append((分, -序号, 键, 理由))

    评分项.sort(reverse=True)
    排序后 = [项[2] for 项 in 评分项]
    摘要 = (
        f"[动态调度·{模式}] "
        + " > ".join(f"{任务简称.get(键, 键)}({分}分:{理由})" for 分, _, 键, 理由 in 评分项[:4])
    ) if 评分项 else f"[动态调度·{模式}] 当前无可执行作业"
    return 排序后, 摘要, 熔断跳过
