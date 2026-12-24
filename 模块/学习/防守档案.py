"""别人来打我们的记录：被打几次、几星、丢了多少，平时的村子和排位用的布局哪个守得好。

12/24 第一次看主号的防守日志：平时的村子一天被打 14 次，几乎都是 3 星，每次丢两百多万；
同一个号排位用的另一套布局只被打 1～2 星。以前没有人看这一页，所以一直不知道。
只记数字，不记对方是谁。布局由玩家决定，这里只说哪套守得好。
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from 模块.学习 import 战斗档案

文件名 = "防守档案.jsonl"
叫法 = {"常规": "平时的村子", "排位": "排位的布局"}
同一场差几秒 = 15 * 60.0            # 「几小时几分钟前」只准到分钟，两次看算出来的时刻会差一点
够说几次 = 3                       # 被打不到这么多次就不评好坏
守不住, 好多少, 少满星 = 2.4, 0.6, 0.4      # 平均被打这么多星算守不住；另一套平均少这么多星、被打满的次数也少四成，才建议换


def _路径(目录: Path | None = None) -> Path | None:
    目录 = 目录 or 战斗档案.档案目录()
    return Path(目录) / 文件名 if 目录 else None


def 读取(目录: Path | None = None, *, 账号: str | None = None) -> list[dict]:
    件 = _路径(目录)
    if 件 is None or not 件.is_file():
        return []
    账号, 出 = 账号 or 战斗档案.当前账号键(), []
    for 行 in 件.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            项 = json.loads(行)
        except ValueError:
            continue
        if isinstance(项, dict) and 项.get("账号") == 账号:
            出.append(项)
    return 出


def 同一场(甲: dict, 乙: dict) -> bool:
    return all(甲.get(键) == 乙.get(键) for 键 in ("类", "星数", "摧毁率", "金币", "圣水")) and abs(
        float(甲.get("时间") or 0) - float(乙.get("时间") or 0)) <= 同一场差几秒


def 新的(旧们: list[dict], 读到: list[dict]) -> list[dict]:
    """``读到`` 里还没记过的；翻页时同一行会看到两次，也只留一条。"""
    出: list[dict] = []
    for 项 in 读到:
        if not any(同一场(项, 有) for 有 in [*旧们[-200:], *出]):
            出.append(项)
    return 出


def 存(们: list[dict], 目录: Path | None = None) -> int:
    件 = _路径(目录)
    if 件 is None or not 们:
        return 0
    件.parent.mkdir(parents=True, exist_ok=True)
    with 件.open("a", encoding="utf-8") as 口:
        for 项 in sorted(们, key=lambda 项: float(项.get("时间") or 0)):
            口.write(json.dumps(项, ensure_ascii=False) + "\n")
    return len(们)


def 统计(们: list[dict], 类: str, 从: float = 0.0) -> dict[str, Any] | None:
    近 = [项 for 项 in 们 if 项.get("类") == 类 and float(项.get("时间") or 0) >= 从 and 项.get("星数") is not None]
    if not 近:
        return None
    return {"场": len(近), "均星": sum(项["星数"] for 项 in 近) / len(近), "满星": sum(项["星数"] == 3 for 项 in 近),
            "摧毁": sum(项.get("摧毁率") or 0 for 项 in 近) / len(近),
            **{钱: sum(int(项.get(钱) or 0) for 项 in 近) for 钱 in ("金币", "圣水", "黑油")}}


def _万(数: int) -> str:
    return f"{数 / 1e8:.1f} 亿" if 数 >= 1e8 else f"{round(数 / 1e4)} 万" if 数 >= 1e4 else str(数)


def 几行话(们: list[dict], 现在: float | None = None, 天: float = 2.0) -> list[str]:
    """给早报、聊天、成长总结用；没被打过就是空的。"""
    现在 = time.time() if 现在 is None else 现在
    数 = {类: 统计(们, 类, 现在 - 天 * 86400) for 类 in 叫法}
    出 = [f"{叫法[类]}这 {天:.0f} 天被打 {项['场']} 次，{项['满星']} 次被打满 3 星，平均 {项['均星']:.1f} 星、毁掉 {项['摧毁']:.0f}%，"
         f"丢了金币 {_万(项['金币'])}、圣水 {_万(项['圣水'])}" for 类, 项 in 数.items() if 项]
    村, 排 = 数["常规"], 数["排位"]
    if 村 and 村["场"] >= 够说几次 and 村["均星"] >= 守不住:
        if (排 and 排["场"] >= 够说几次 and 村["均星"] - 排["均星"] >= 好多少
                and 村["满星"] / 村["场"] - 排["满星"] / 排["场"] >= 少满星):
            出.append(f"平时的村子守不住，排位那套布局看起来守得好不少（才 {排['场']} 次，来打的人也不一样，不能全算布局的功劳）；"
                     "想少丢一点，可以把平时的村子也换成那套。布局由你决定，我不会自己换")
        else:
            出.append("平时的村子守不住，值得换一套布局。布局由你决定，我不会自己换")
    return 出
