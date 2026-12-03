"""零依赖统一商店/付费/通行证/兑换危险词表（中繁英）。

放在 工具包/ 下供 基础任务框架、升级安全识别、建造菜单公共、奖励宝箱、日常公共 共同复用，
避免反向导入 任务流程.建筑升级 包引发循环依赖或提前加载 ONNX Runtime。
"""
from __future__ import annotations

import re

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
    "黃": "黄", "實": "实",
})

# 全仓库统一的商店/付费/礼包/通行证/兑换危险词源（中繁英）。
# 英文短词 pass / ore 使用词边界正则匹配，避免误杀 more / before / compass 等普通词。
商店付费危险词 = (
    "免费", "免費", "free",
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
    "矿石", "礦石",
    "商店",
    "store", "shop", "bundle", "offer", "medal", "trader", "buy",
)

_英文边界危险词正则 = re.compile(r"(?<![a-z])(?:pass|ore)(?![a-z])", re.IGNORECASE)


def _规范文本(文本) -> str:
    return (
        re.sub(r"[\s，,。．.!！?？:：;；/\\|()（）\[\]【】]", "", str(文本 or ""))
        .translate(_繁简表)
        .lower()
    )


商店付费危险词_规范 = tuple(dict.fromkeys(_规范文本(词) for 词 in 商店付费危险词))


def 匹配商店付费危险词(文本) -> str | None:
    """命中统一商店/付费危险词时返回命中词，否则返回 None。"""
    原始 = str(文本 or "")
    规范 = _规范文本(原始)
    if 规范:
        for 词 in 商店付费危险词_规范:
            if 词 and 词 in 规范:
                return 词
    边界命中 = _英文边界危险词正则.search(原始)
    if 边界命中:
        return 边界命中.group(0).lower()
    return None


def 是否右侧常驻商店HUD项(识别项) -> bool:
    """判断一条 OCR 结果是否为 800×600 主页右侧常驻“商店”按钮文字（仅限精确“商店”二字）。"""
    if not isinstance(识别项, (list, tuple)) or len(识别项) < 2:
        return False
    if _规范文本(识别项[1]) != "商店":
        return False
    try:
        框 = 识别项[0]
        xs = [float(点[0]) for 点 in 框]
        ys = [float(点[1]) for 点 in 框]
        if not xs or not ys:
            return False
        cx = (min(xs) + max(xs)) / 2.0
        cy = (min(ys) + max(ys)) / 2.0
        return cx >= 715.0 and 280.0 <= cy <= 365.0
    except (TypeError, ValueError, IndexError):
        return False
