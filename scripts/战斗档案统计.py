"""按条件分组看胜率：python scripts/战斗档案统计.py [档案目录]

每组给出 95% 区间。两组区间大幅重叠就是“看不出差别”，不要据此改打法；
看到有差别，也要等新的一批战斗再验证一次。
"""
from __future__ import annotations

import math
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from 任务流程.主世界打鱼.战斗档案 import 读取
from 工具包.运行路径 import 获取macOS数据根目录


def 胜率区间(胜: int, 场: int) -> tuple[float, float]:
    """Wilson 95% 区间，场数少时也不会离谱。"""
    if 场 <= 0:
        return 0.0, 1.0
    z, p = 1.96, 胜 / 场
    中 = (p + z * z / 2 / 场) / (1 + z * z / 场)
    半 = z * math.sqrt(p * (1 - p) / 场 + z * z / 4 / 场 / 场) / (1 + z * z / 场)
    return max(0.0, 中 - 半), min(1.0, 中 + 半)


def _分档(值, 界):
    if 值 is None:
        return None
    return next((f"{i}. <{上}" for i, 上 in enumerate(界) if 值 < 上), f"{len(界)}. ≥{界[-1]}")


分组 = {
    "先清两边外围": lambda 项: {"True": "清", "False": "不清"}.get(str(项.get("清外围"))),
    "阵容": lambda 项: 项.get("阵容"),
    "进攻方向": lambda 项: 项.get("进攻方向") or None,
    "进攻侧到大本营": lambda 项: _分档(项.get("进攻侧到大本营"), (160, 210, 250)),
    "比最近侧远": lambda 项: _分档(项.get("比最近侧远"), (20, 60)),
    "防空总数": lambda 项: 项.get("防空数"),
    "进攻侧防空数": lambda 项: 项.get("进攻侧防空数"),
    "正对进攻侧的空气炮": lambda 项: 项.get("正对进攻侧的空气炮"),
    "天弩是几本的": lambda 项: max((弩[2] for 弩 in 项.get("天弩") or ()), default=None),
}


def 统计(记录: list[dict]) -> list[str]:
    记录 = [项 for 项 in 记录 if 项.get("星数") is not None]
    行 = [f"共 {len(记录)} 场"]
    for 名, 取 in 分组.items():
        组 = defaultdict(list)
        for 项 in 记录:
            键 = 取(项)
            if 键 is not None:
                组[键].append(项)
        行.append(f"\n【{名}】")
        for 键, 项们 in sorted(组.items(), key=lambda 对: str(对[0])):
            场, 胜 = len(项们), sum(项["星数"] > 0 for 项 in 项们)
            低, 高 = 胜率区间(胜, 场)
            星 = sum(项["星数"] for 项 in 项们) / 场
            毁 = [项["摧毁率"] for 项 in 项们 if 项.get("摧毁率") is not None]
            行.append(
                f"  {键}：{场} 场，胜率 {胜 / 场:.0%}（{低:.0%}~{高:.0%}），"
                f"{星:.2f} 星，摧毁 {sum(毁) / len(毁) if 毁 else 0:.0f}%"
            )
    return 行


if __name__ == "__main__":
    目录 = Path(sys.argv[1]) if len(sys.argv) > 1 else 获取macOS数据根目录(False) / "数据集" / "战斗档案"
    print("\n".join(统计(读取(目录))))
