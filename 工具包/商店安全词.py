"""零依赖统一商店/付费/通行证/兑换危险词表（中繁英）。

放在 工具包/ 下供 基础任务框架、升级安全识别、建造菜单公共、奖励宝箱、日常公共 共同复用，
避免反向导入 任务流程.建筑升级 包引发循环依赖或提前加载 ONNX Runtime。
"""
from __future__ import annotations

import re
import unicodedata

_繁简表 = str.maketrans({
    "寶": "宝", "購": "购", "買": "买", "馬": "马", "過": "过",
    "禮": "礼", "證": "证", "確": "确", "認": "认", "聖": "圣",
    "幣": "币", "級": "级", "書": "书", "藥": "药", "錘": "锤",
    "鎖": "锁", "啟": "启", "開": "开", "關": "关", "費": "费",
    "餘": "余", "時": "时", "間": "间", "點": "点", "數": "数",
    "個": "个", "萬": "万", "億": "亿", "專": "专", "屬": "属",
    "儲": "储", "鑽": "钻", "優": "优", "賣": "卖", "價": "价",
    "補": "补", "牆": "墙", "圍": "围", "製": "制", "聲": "声",
    "獎": "奖", "兌": "兑", "換": "换", "礦": "矿", "領": "领",
    "黃": "黄", "實": "实", "夠": "够", "獲": "获",
})

# 全仓库统一的商店/付费/礼包/通行证/兑换危险词源（中繁英）。
# 英文短词 pass / ore / free / offer 使用词边界正则匹配，
# 避免误杀 more / before / compass / Freeze Spell / coffee / buffered 等普通词。
商店付费危险词 = (
    "免费", "免費",
    "礼包", "禮包", "特惠", "限时特惠", "限時特惠",
    "月卡",
    "通行证", "通行證",
    "制作通行证", "製作通行證", "craft pass", "craftpass",
    "黄金令牌", "黃金令牌", "gold pass", "goldpass",
    "event pass", "eventpass", "season pass", "seasonpass",
    "声望商店", "聲望商店", "排位声望",
    "超级奖牌", "超級獎牌", "奖牌兑换", "獎牌兌換",
    "商人", "兑换", "兌換",
    "充值", "儲值",
    "矿石礼包", "礦石禮包", "ore pack", "orepack", "ore bundle", "orebundle",
    "矿石", "礦石",
    "商店",
    "store", "shop", "bundle", "medal", "trader", "buy",
)

# 领奖页（宝箱领奖 / 胜利之星奖励）专用危险词：
# 剔除裸“矿石 / 礦石 / ore”，只保留“矿石礼包 / ore pack / ore bundle”等付费礼包词，
# 防止“閃耀礦石 x500 / Shiny Ore / Glowy Ore / Starry Ore”等普通矿石奖励被误杀。
_领奖页剔除裸矿石词 = frozenset({"矿石", "礦石"})
领奖页商店危险词 = tuple(
    词 for 词 in 商店付费危险词 if 词 not in _领奖页剔除裸矿石词
)

_英文边界危险词正则 = re.compile(
    r"(?<![a-z])(?:pass|ore|free|offer)(?![a-z])",
    re.IGNORECASE,
)
_领奖页英文边界危险词正则 = re.compile(
    r"(?<![a-z])(?:pass|free|offer|ore\s*(?:pack|bundle|offer|deal|shop|store))(?![a-z])",
    re.IGNORECASE,
)


def _规范文本(文本) -> str:
    return (
        re.sub(r"[\s，,。．.!！?？:：;；/\\|()（）\[\]【】]", "", str(文本 or ""))
        .translate(_繁简表)
        .lower()
    )


商店付费危险词_规范 = tuple(dict.fromkeys(_规范文本(词) for 词 in 商店付费危险词))
领奖页商店危险词_规范 = tuple(dict.fromkeys(_规范文本(词) for 词 in 领奖页商店危险词))


# 真钱价格：必须是“货币符号或代码 + 数字”，普通数量（1,000、x3、4:30）不会命中。
_货币符号 = "¥￥$＄€£₩฿₫₹₽₺₱₪₴₦"
_货币代码 = (
    "rmb|rm|myr|cny|usd|sgd|twd|nt|hkd|hk|jpy|krw|thb|idr|rp|vnd|php|inr|eur|gbp|aud|cad|brl|try|rub"
)
_真钱价格正则 = re.compile(
    rf"[{_货币符号}]\s*\d|\d\s*[{_货币符号}]"
    rf"|(?<![a-z])(?:{_货币代码})\s*\d|\d\s*(?:{_货币代码})(?![a-z])",
    re.IGNORECASE,
)
# OCR 丢掉货币符号时只剩 4.99 / S4.90；游戏里的资源数量不会是两位小数。
_疑似价格正则 = re.compile(r"^[a-z]{0,3}\s*\d{1,6}[.,]\d{2}$", re.IGNORECASE)


def 匹配真钱价格(文本, *, 严格: bool = False) -> str | None:
    """文字像真钱价格时返回命中部分。``严格`` 连丢了货币符号的 4.99 也算。"""
    原始 = unicodedata.normalize("NFKC", str(文本 or "")).strip()
    命中 = _真钱价格正则.search(原始) or (_疑似价格正则.search(原始) if 严格 else None)
    return 命中.group(0) if 命中 else None


def 免费按钮有价格风险(文本) -> bool:
    """仅用于免费按钮周围。OCR 可能把币种、价格和小数点拆为不同框。"""
    文 = unicodedata.normalize("NFKC", str(文本 or "")).strip()
    return bool(
        匹配真钱价格(文, 严格=True)
        or re.fullmatch(rf"(?:{_货币代码}|[{_货币符号}])", 文, re.IGNORECASE)
        or any(词 in _规范文本(文) for 词 in (
            "购买", "宝石", "钻石", "充值", "特惠", "礼包", "付费", "gem", "buy", "bundle",
        ))
    )


def 识别宝石购买页面(文字片段) -> str | None:
    """从同一张截图的 OCR 文本识别宝石不足提示或宝石购买页。"""
    片段 = [str(文 or "").strip() for 文 in 文字片段 if str(文 or "").strip()]
    合并 = _规范文本(" ".join(片段))
    有宝石 = "宝石" in 合并 or "钻石" in 合并 or "gem" in 合并
    不足 = any(词 in 合并 for 词 in (
        "不足", "不够", "没有足够", "需要更多", "notenough", "insufficient", "needmore",
    ))
    if 有宝石 and 不足:
        return "宝石不足"
    if any(词 in 合并 for 词 in (
        "宝石商店", "购买宝石", "购买更多宝石", "获取更多宝石",
        "钻石商店", "购买钻石", "gemshop", "buygems", "getmoregems",
    )):
        return "宝石商店"
    if 有宝石 and sum(bool(匹配真钱价格(文, 严格=True)) for 文 in 片段) >= 2:
        return "宝石商店"
    return None


def 匹配商店付费危险词(文本) -> str | None:
    """命中统一商店/付费危险词或真钱价格时返回命中词，否则返回 None。"""
    原始 = str(文本 or "")
    价格 = 匹配真钱价格(原始)
    if 价格:
        return 价格
    规范 = _规范文本(原始)
    if 规范:
        for 词 in 商店付费危险词_规范:
            if 词 and 词 in 规范:
                return 词
    边界命中 = _英文边界危险词正则.search(原始)
    if 边界命中:
        return 边界命中.group(0).lower()
    return None


def 匹配领奖页危险词(文本) -> str | None:
    """领奖页专用危险词匹配：拦截商店/礼包/矿石礼包/通行证，但放行普通矿石奖励。"""
    原始 = str(文本 or "")
    价格 = 匹配真钱价格(原始)
    if 价格:
        return 价格
    规范 = _规范文本(原始)
    if 规范:
        for 词 in 领奖页商店危险词_规范:
            if 词 and 词 in 规范:
                return 词
    边界命中 = _领奖页英文边界危险词正则.search(原始)
    if 边界命中:
        return 边界命中.group(0).lower()
    return None


_右侧常驻商店HUD精确词 = frozenset({"商店", "shop", "store", "free", "免费"})


def 是否右侧常驻商店HUD项(识别项) -> bool:
    """判断一条 OCR 结果是否为 800×600 主页右侧常驻“商店”或“FREE/免费”红点 HUD 文字。"""
    if not isinstance(识别项, (list, tuple)) or len(识别项) < 2:
        return False
    规范 = _规范文本(识别项[1])
    if 规范 not in _右侧常驻商店HUD精确词:
        return False
    try:
        框 = 识别项[0]
        xs = [float(点[0]) for 点 in 框]
        ys = [float(点[1]) for 点 in 框]
        if not xs or not ys:
            return False
        cx = (min(xs) + max(xs)) / 2.0
        cy = (min(ys) + max(ys)) / 2.0
        if 规范 == "商店":
            return cx >= 715.0 and 280.0 <= cy <= 365.0
        return cx >= 705.0 and 235.0 <= cy <= 365.0
    except (TypeError, ValueError, IndexError):
        return False
