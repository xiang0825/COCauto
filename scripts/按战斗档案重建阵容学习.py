"""用战斗档案里真实打过的军队，重建当前账号的主世界阵容学习数据。

rc250 以前阵容战绩按「选了哪套」记：选中的那套配不出来时，游戏里打的还是上一套，
战绩却记到了新选的那套上。这个脚本按每场兵栏里真实的兵种重新归类、重新统计。

用法（COCauto 必须先退出；默认只看不改）：
    python scripts/按战斗档案重建阵容学习.py --从 "2026-12-14 12:00"
    python scripts/按战斗档案重建阵容学习.py --从 "2026-12-14 12:00" --写入

--从：这个号开始在这台机器上打的时间。战斗档案不分账号，之前别的号打的场次要排除。
写入前先自己备份数据库。夜世界数据不动；锁定、配不出记录清空重来。
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from 任务流程.主世界打鱼.战斗档案 import 读取  # noqa: E402
from 任务流程.日常 import 日常公共  # noqa: E402
from 工具包.运行路径 import 获取macOS数据根目录  # noqa: E402
from 模块.学习 import 配兵探索  # noqa: E402


def 重建(档案: list[dict], 起点: float) -> tuple[dict, Counter]:
    状态: dict = {}
    认不出: Counter = Counter()
    for 项 in sorted(档案, key=lambda 项: 项.get("时间", 0)):
        if 项.get("时间", 0) < 起点 or 项.get("星数") is None or 项.get("摧毁率") is None:
            continue
        名 = 配兵探索.按实际兵种认阵容(str(项.get("阵容") or ""))
        if 名 is None:
            认不出[str(项.get("阵容") or "没认出")] += 1
            continue
        配兵探索.记录阵容战果(
            状态, "主世界", 名,
            星数=int(项["星数"]), 摧毁率=float(项["摧毁率"]), 现在=float(项["时间"]),
        )
    return 状态, 认不出


def main() -> int:
    解析 = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    解析.add_argument("--从", required=True, help="这个号开始在这台机器上打的时间，如 2026-12-14 12:00")
    解析.add_argument("--数据目录", default=None, help="默认是 COCauto 的用户数据目录")
    解析.add_argument("--写入", action="store_true", help="真的写进数据库（默认只打印）")
    参数 = 解析.parse_args()
    起点 = time.mktime(time.strptime(参数.从, "%Y-%m-%d %H:%M"))

    根 = Path(参数.数据目录) if 参数.数据目录 else 获取macOS数据根目录(False)
    新, 认不出 = 重建(读取(根 / "数据集" / "战斗档案"), 起点)
    统计 = (新.get("主世界") or {}).get("阵容统计") or {}
    print("按真实军队重建：")
    for 名, 项 in sorted(统计.items(), key=lambda kv: -kv[1]["评分"]):
        print(f"  {名}：{项['场次']} 场，均星 {项['均星']}，2 星 {项['两星数']} 场，评分 {项['评分']}")
    for 签名, 次 in 认不出.items():
        print(f"  对不上任何一套（不记）：{签名} × {次}")

    if not 参数.写入:
        print("（只看不改；确认后加 --写入）")
        return 0
    if subprocess.run(["pgrep", "-x", "COCauto"], capture_output=True).returncode == 0:
        print("COCauto 还在运行，先退出再写入。")
        return 1
    from 数据库.任务数据库 import 任务数据库

    库 = 任务数据库(str(根 / "数据库" / "任务系统.db"))
    整份 = 日常公共.读取任务记录(库, 配兵探索.任务键) or {}
    账号们 = list((整份.get("账号") or {}).keys())
    if len(账号们) != 1:
        print(f"数据库里有 {len(账号们)} 个账号的学习记录，不知道该改哪个，没有写入。")
        return 1
    旧 = dict(整份["账号"][账号们[0]])
    旧主 = (旧.get("主世界") or {}).get("阵容统计") or {}
    print("原来的：")
    for 名, 项 in sorted(旧主.items(), key=lambda kv: -kv[1].get("评分", 0)):
        print(f"  {名}：{项.get('场次')} 场，均星 {项.get('均星')}")
    旧["主世界"] = {"阵容统计": 统计}
    整份["账号"][账号们[0]] = 旧
    日常公共.写入任务记录(库, 配兵探索.任务键, 整份)
    print("已写入主世界阵容学习（夜世界没动）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
