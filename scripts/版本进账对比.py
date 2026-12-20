"""T10 只读比对同一账号的战斗档案和任务日志。净变化可能受满仓、收集和消耗影响。"""
from __future__ import annotations

import argparse
import sys
from bisect import bisect_left, bisect_right
from collections import Counter
from pathlib import Path
from statistics import mean, median

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from 任务流程.主世界打鱼.战斗档案 import 读取
from 应用.战报服务 import 战报服务, _战斗结果正则, _净变化正则
from 数据库.今日统计 import 收益可信


def 对比(档案, 日志, 版本们=("rc297", "rc302")):
    """只用本场结果之后、下一场之前唯一的可信净变化，不用搜敌报价补缺。"""
    结果, 收益 = [], []
    for 时, 文 in sorted(set(日志)):
        if 命中 := _战斗结果正则.search(文):
            结果.append((时, 命中["星数"]))
        elif 命中 := _净变化正则.search(文):
            收益.append((时, {键: int(值) for 键, 值 in 命中.groupdict().items()}))
    结算时间 = [时 for 时, _ in 结果]
    入账时间 = [时 for 时, _ in 收益]
    候选 = []
    总数 = Counter()
    for 场 in 档案:
        if not isinstance(场, dict) or type(场.get("时间")) not in (int, float):
            continue
        时, 版本 = 场["时间"], 场.get("版本")
        if 版本 in 版本们:
            总数[版本] += 1
        # 档案时间取整，写入与结果日志有少量偏差。多个可能的结算则放弃。
        左, 右 = bisect_left(结算时间, 时 - 5), bisect_right(结算时间, 时 + 5)
        if 右 == 左 + 1:
            候选.append((左, 版本, 场.get("星数")))
    次数 = Counter(i for i, _, _ in 候选)
    分组 = {版本: [] for 版本 in 版本们}
    for i, 版本, 星 in 候选:
        if 版本 not in 版本们 or 次数[i] != 1 or type(星) is not int or not 0 <= 星 <= 3:
            continue
        时, 日志星 = 结果[i]
        if str(星) != 日志星:
            continue
        截止 = min(时 + 60, 结算时间[i + 1]) if i + 1 < len(结果) else 时 + 60
        左, 右 = bisect_right(入账时间, 时), bisect_left(入账时间, 截止)
        if 右 == 左 + 1 and 收益可信(收益[左][1]):
            分组[版本].append(dict(收益[左][1], 星数=星))
    行 = []
    均值 = []
    for 版本, 场们 in 分组.items():
        说明 = f"{版本} 匹配 {len(场们)}/{总数[版本]} 场"
        if 场们:
            金水 = [场["金币"] + 场["圣水"] for 场 in 场们]
            均值.append(mean(金水))
            说明 += (f"，平均 {mean(x['星数'] for x in 场们):.2f} 星，"
                   f"金水净变化均值 {mean(金水):+.0f}，中位数 {median(金水):+.0f}，"
                   f"黑油均值 {mean(x['黑油'] for x in 场们):+.0f}")
        行.append(说明)
    if len(分组) == 2 and all(len(组) >= 40 for 组 in 分组.values()):
        行.append(f"后组减前组，每场金水净变化均值差 {均值[1] - 均值[0]:+.0f}。需复核满仓和消耗。")
    else:
        行.append("每组需至少 40 场有效记录，样本不足，暂不判断。")
    return 行


def main():
    解析 = argparse.ArgumentParser(description=__doc__)
    解析.add_argument("档案目录", type=Path)
    解析.add_argument("数据库", type=Path, help="同一账号的任务系统.db")
    解析.add_argument("--版本", nargs=2, default=["rc297", "rc302"])
    参数 = 解析.parse_args()
    if not 参数.数据库.is_file() or not 参数.档案目录.is_dir():
        解析.error("需要已存在的档案目录和数据库文件")
    档案 = 读取(参数.档案目录)
    时间 = [x["时间"] for x in 档案 if isinstance(x, dict) and type(x.get("时间")) in (int, float)]
    if not 时间:
        解析.error("未找到有效战斗档案")
    日志, _, _ = 战报服务(参数.数据库)._读取原始数据(min(时间) - 5, max(时间) + 66)
    print("\n".join(对比(档案, 日志, 参数.版本)))


if __name__ == "__main__":
    main()
