"""菜单与详情共用的名称字典。未收录文本只做规范化，不猜测近似名称。"""

from functools import lru_cache
import re
import unicodedata

from 模块 import 知识库
from 模块.账号档案 import 编号表, 研究类别

英雄名称别名 = {
    "野蛮人之王": (
        "野蛮人之王",
        "野蠻人之王",
        "野面人之王",
        "野离人之王",
        "野畜人之王",
    ),
    "弓箭女皇": ("弓箭女皇", "写航女皇", "写箭女皇", "写筋女皇"),
    "亡灵王子": ("亡灵王子", "亡靈王子", "亡昊王子"),
    "飞盾战神": ("飞盾战神", "飛盾戰神"),
    "大守护者": ("大守护者", "大守護者"),
    "飞龙公爵": ("飞龙公爵", "飛龍公爵"),
}
建筑名称别名 = {
    "战宠小屋": ("战宠小屋", "战宠小园", "战宠小豆", "战宠小"),
    "英雄殿堂": ("英雄殿堂", "英镇财堂"),
    "法术工厂": ("法术工厂", "陆术工厂"),
    "暗黑法术工厂": ("暗黑法术工厂", "暗黑法木工厂"),
    "擎天巨柱": ("擎天巨柱", "举天巨柱", "掌天巨柱"),
}

_简体 = str.maketrans(
    {
        "蠻": "蛮",
        "靈": "灵",
        "飛": "飞",
        "戰": "战",
        "護": "护",
        "龍": "龙",
        "號": "号",
        "術": "术",
        "復": "复",
        "療": "疗",
        "凍": "冻",
        "鏡": "镜",
        "隱": "隐",
        "彈": "弹",
        "電": "电",
        "聖": "圣",
        "農": "农",
        "砲": "炮",
        "炮": "炮",
        "營": "营",
        "礦": "矿",
        "鑽": "钻",
        "機": "机",
        "庫": "库",
        "訓": "训",
        "練": "练",
        "場": "场",
        "實": "实",
        "驗": "验",
        "連": "连",
        "獄": "狱",
        "鷹": "鹰",
        "颶": "飓",
        "風": "风",
        "擊": "击",
        "門": "门",
        "牆": "墙",
        "鳥": "鸟",
        "鐵": "铁",
        "車": "车",
        "補": "补",
        "強": "强",
        "後": "后",
        "級": "级",
        "師": "师",
        "築": "筑",
        "氣": "气",
        "廠": "厂",
        "儲": "储",
        "鋪": "铺",
        "寵": "宠",
        "點": "点",
        "寶": "宝",
        "體": "体",
        "聯": "联",
        "陰": "阴",
        "陽": "阳",
        "區": "区",
        "鑄": "铸",
        "樓": "楼",
        "將": "将",
        "傷": "伤",
        "藥": "药",
        "騎": "骑",
        "豬": "猪",
        "麗": "丽",
        "領": "领",
        "獵": "猎",
        "凱": "凯",
        "衛": "卫",
        "頭": "头",
        "騰": "腾",
        "爐": "炉",
        "隻": "只",
        "裝": "装",
        "備": "备",
        "書": "书",
        "捲": "卷",
        "爾": "尔",
        "獸": "兽",
        "鳳": "凤",
        "獨": "独",
    }
)
_后缀 = re.compile(r"(?:[x×*]\d+|[（(]?\d+级[)）]?|lv\.?\d+)$")
_别名 = {
    **知识库.官方名,
    **知识库.补充官方名,
    "莱希": "莱希",
    "大耗": "大牦",
    "野人之王": "野蛮人之王",
    "dragon": "飞龙",
    "electrodragon": "雷电飞龙",
    "babydragon": "飞龙宝宝",
    "invisibilityspell": "隐形法术",
    "archer": "弓箭手",
    "barbarian": "野蛮人",
    "archerqueen": "弓箭女皇",
    "barbarianking": "野蛮人之王",
    "grandwarden": "大守护者",
    "royalchampion": "飞盾战神",
    "minionprince": "亡灵王子",
    "barracks": "训练营",
    "darkbarracks": "暗黑训练营",
    "spellfactory": "法术工厂",
    "darkspellfactory": "暗黑法术工厂",
    # 新认字模型自己的惯错字（12/25，31 张真实菜单）
    "加衣炮战车": "加农炮战车", "邵落城堡": "部落城堡", "巨型地街": "巨型地雷", "地街": "地雷", "品髅法术": "骷髅法术",
}
for _名, _写法 in {**英雄名称别名, **建筑名称别名}.items():
    for _词 in _写法:
        _别名[_词.translate(_简体)] = _名
for _项 in 知识库.装备列表:
    _别名[_项.英文名.lower().replace(" ", "")] = 知识库.官方名.get(_项.名称, _项.名称)


_加农炮错读 = re.compile(r"[加如][农衣表]?炮")


@lru_cache(maxsize=2048)
def 标准名(文本: str) -> str:
    if not 文本:
        return ""
    名 = "".join(unicodedata.normalize("NFKC", 文本).lower().split()).translate(_简体)
    名 = _后缀.sub("", 名)
    if _加农炮错读.fullmatch(名):          # 拉到最远时字只有几格高，12/24 一天读出五种写法
        return "加农炮"
    return _别名.get(名, 名)


def 同名(目标, 文本):
    名 = 标准名(目标)
    return bool(名) and 名 == 标准名(文本)


英雄名称集合 = frozenset(英雄名称别名)
英雄OCR关键词 = {
    "野蛮人之王": "野人王", "弓箭女皇": "女皇", "亡灵王子": "王子",
    "飞盾战神": "盾战神", "大守护者": "守护者", "飞龙公爵": "龙公爵",
}
_英雄繁简 = str.maketrans({
    "蠻": "蛮", "靈": "灵", "飛": "飞", "戰": "战",
    "守": "守", "護": "护", "龍": "龙",
})


def 规范英雄文本(文本: str) -> str:
    """统一国际服繁体 OCR 与配置中的简体英雄名称。"""
    return str(文本 or "").replace(" ", "").replace("\n", "").translate(_英雄繁简)


def 英雄文本匹配(目标: str, 文本: str) -> bool:
    """完整名字优先；英雄名不会互相混淆，所以差不多长、关键字都在的读花也认。

    「排位部落战保留几个王」靠它数正在升级的王，漏认一个就会多送一个去升级
    （这台机器上「弓箭女皇」一直读成「写箭女皇」）。点确认前还有标题整名核对把关。
    """
    if 同名(目标, 文本):
        return True
    规范 = 规范英雄文本(文本)
    关键 = 英雄OCR关键词.get(目标)
    return bool(关键) and len(规范) <= len(目标) + 1 and all(字 in 规范 for 字 in 关键)


@lru_cache(maxsize=1)
def 名录():
    表 = {}
    for 编号, 项 in 编号表().items():
        if 项.get("名"):
            表.setdefault(标准名(项["名"]), []).append((编号, 项["村"], 项["类"]))
    return 表


def 可研究(名, 世界):
    return any(
        村 == 世界 and 类 in 研究类别 for _, 村, 类 in 名录().get(标准名(名), ())
    )


def 标题相符(目标, 结果):
    """只接受顶部独立名称或完整升级问句。正文里出现目标不能证明身份。"""
    行 = []
    for 项 in 结果 or ():
        try:
            框, 文 = 项[:2]
            x = sum(float(p[0]) for p in 框) / len(框)
            y = sum(float(p[1]) for p in 框) / len(框)
        except (TypeError, ValueError, IndexError, ZeroDivisionError):
            continue
        if 0 <= y <= 105 and 0 <= x <= 700:
            if (
                len(项) >= 3
                and isinstance(项[2], (int, float))
                and not 0.8 <= 项[2] <= 1
            ):
                if "升至" in str(文) or 同名(目标, 文):
                    return False
                continue
            行.append((y, x, "".join(str(文).split()).translate(_简体)))
    问句 = []
    for y, x, 文 in 行:
        if "升至" in 文 or "upgradeto" in 文.lower():
            整行 = "".join(
                t for cx, t in sorted((cx, t) for cy, cx, t in 行 if abs(cy - y) < 12)
            )
            名 = re.split("升至|upgradeto", 整行, flags=re.I)[0]
            问句.append(名.removeprefix("将").removeprefix("研究").strip("「」【】"))
    if 问句:
        return all(同名(目标, 名) for 名 in 问句)
    名们 = {标准名(t.removeprefix("研究")) for _, _, t in 行}
    return 标准名(目标) in 名们 and not (名们.intersection(名录()) - {标准名(目标)})


def _行中心(项):
    框, 文 = 项[:2]
    return (
        sum(float(p[0]) for p in 框) / len(框),
        sum(float(p[1]) for p in 框) / len(框),
        "".join(str(文 or "").split()).translate(_简体),
    )


def _各行(结果):
    for 项 in 结果 or ():
        try:
            if len(项) >= 3 and isinstance(项[2], (int, float)) and not 0.5 <= 项[2] <= 1:
                continue
            yield _行中心(项)
        except (TypeError, ValueError, IndexError, ZeroDivisionError):
            continue


def 标题没写名字(结果) -> bool:
    """夜世界的确认窗标题只写「确定升至10级吗？」。"""
    问句 = [文 for x, y, 文 in _各行(结果) if y <= 105 and x <= 700 and "升至" in 文]
    return bool(问句) and all(re.match(r"(?:确|確)定(?:要)?升至", 文) for 文 in 问句)


def 窗内名称(结果) -> set[str]:
    """建筑确认窗里，名字写在左上角图标的上方（800×600 约 230,106）。"""
    return {
        标准名(文) for x, y, 文 in _各行(结果)
        if 130 <= x <= 330 and 85 <= y <= 130 and 标准名(文) in 名录()
    }


def _工期秒(文: str) -> int | None:
    中 = re.search(r"(?:(\d+)天)?(?:(\d+)小?时)?(?:(\d+)分)?", 文[re.search(r"\d|$", 文).start():])
    天, 时, 分 = (int(v or 0) for v in 中.groups())
    return (天 * 86400 + 时 * 3600 + 分 * 60) or None


def 菜单行价格工期(菜单结果, 行y: float) -> tuple[int | None, int | None]:
    """建造菜单里一行：工期和名字同高，价格低约 14，都在右侧列（x>=650）。"""
    价 = 期 = None
    for x, y, 文 in _各行(菜单结果):
        if x < 650:
            continue
        if abs(y - 行y) <= 11 and re.search(r"\d+(?:天|小?时|分)", 文):
            期 = _工期秒(文)
        elif abs(y - 行y) <= 11 and 文 == "天" and 期 is None:
            期 = 86400
        elif 2 <= y - 行y <= 30 and re.fullmatch(r"[\d,.]{3,}", 文):
            价 = int(re.sub(r"\D", "", 文))
    return 价, 期


def 窗内价格工期(结果) -> tuple[int | None, int | None]:
    价 = 期 = None
    行们 = list(_各行(结果))
    for x, y, 文 in 行们:
        if x > 680:
            continue
        if 490 <= y <= 560 and x >= 240 and re.fullmatch(r"[\d,.]{3,}", 文):
            价 = int(re.sub(r"\D", "", 文))
        elif 430 <= y <= 480 and "升级时间" in 文:
            期 = _工期秒(文)
    if 期 is None:
        # 夜世界建筑确认窗（如金矿/储金罐/星空实验室）把「升级时间」和时长分两行
        # 写在左侧建筑图标下方（约 x=182, y=250 与 y=274），不和研究窗一样在底部一行。
        for x, y, 文 in 行们:
            if 100 <= x <= 340 and 190 <= y <= 360 and "升级时间" in 文:
                同格 = _工期秒(文)
                if 同格 is not None:
                    期 = 同格
                    break
                候选 = []
                for cx, cy, t in 行们:
                    if abs(cx - x) <= 65 and 6 <= cy - y <= 48:
                        秒 = _工期秒(t)
                        if 秒 is None and t == "天":
                            # 细窄数字「1」在「1天」中常被 OCR 吞掉，仅在「升级时间」正下方接受。
                            秒 = 86400
                        if 秒 is not None:
                            候选.append((abs(cy - y), 秒))
                if 候选:
                    候选.sort(key=lambda it: it[0])
                    期 = 候选[0][1]
                    break
    return 价, 期


def 花的是金币或圣水(图, 结果) -> bool:
    """确认按钮价格右边的图标：金币黄 0.51、圣水紫 0.19~0.44，宝石两样都是 0（实机）。"""
    import cv2

    if 图 is None or getattr(图, "shape", ())[:2] != (600, 800):
        return False
    hsv = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
    for 项 in 结果 or ():
        try:
            x, y, 文 = _行中心(项)
            右 = max(float(p[0]) for p in 项[0])
        except (TypeError, ValueError, IndexError, ZeroDivisionError):
            continue
        if not (490 <= y <= 560 and 240 <= x <= 680 and re.fullmatch(r"[\d,.]{3,}", 文)):
            continue
        块 = hsv[int(y) - 18:int(y) + 18, int(右) + 2:int(右) + 52]
        if not 块.size:
            continue
        黄 = (块[:, :, 0] >= 15) & (块[:, :, 0] <= 29) & (块[:, :, 1] >= 120) & (块[:, :, 2] >= 180)
        紫 = (块[:, :, 0] >= 130) & (块[:, :, 0] <= 165) & (块[:, :, 1] >= 80)
        if max(float(黄.mean()), float(紫.mean())) >= 0.12:
            return True
    return False


def 研究禁用(档, 现在):
    """仅使用本次会话导出的一小时内档案；残缺档案不据缺项判定未解锁。"""
    from 模块.账号档案 import 档案

    if not isinstance(档, 档案) or not 0 <= 现在 - 档.时间 <= 3600:
        return set()
    条目 = [项 for 类 in 研究类别 for 项 in 档.某类(类)]
    if not 条目:
        return set()
    已有 = {标准名(项.名称) for 项 in 条目}
    排除 = {
        标准名(项.名称)
        for 项 in 条目
        if (项.上限 is not None and 项.等级 >= 项.上限) or (项.完成时间 or 0) > 现在
    }
    if not 档.未收录:
        排除.update(名 for 名 in 名录() if 名 not in 已有 and 可研究(名, "主世界"))
    return 排除


def 统计(上下文, 场景, 结果, 目标=""):
    """只计已知目标和有限的结果类型，未知 OCR 原文不落日志。"""
    from collections import Counter

    表 = getattr(上下文, "_名称识别统计", None)
    if not isinstance(表, Counter):
        表 = 上下文._名称识别统计 = Counter()
    名 = 标准名(目标)
    表[(场景, 结果, 名 if 名 in 名录() else "未知")] += 1
    次数 = sum(表.values())
    if 次数 % 50 == 0:
        汇总 = Counter()
        for (_, 状态, _), 数 in 表.items():
            汇总[状态] += 数
        日志 = getattr(上下文, "置脚本状态", None)
        if callable(日志):
            日志("名称识别累计 " + "、".join(f"{k} {v} 次" for k, v in 汇总.items()))
