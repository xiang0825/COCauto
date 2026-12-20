"""按本地时间读取体检数据。默认查看最近 12 小时，--json 含逐场明细。"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from 应用.挂机体检 import 报告文字, 读取体检, 巡检复盘, 巡检提示
from 工具包.运行路径 import 获取macOS数据根目录


def 解析时间(参数):
    return datetime.fromisoformat(参数).timestamp()


def main():
    解析 = argparse.ArgumentParser(description=__doc__)
    解析.add_argument("--开始", "--start", type=解析时间, help="本地时间，如 2026-12-13T03:48")
    解析.add_argument("--结束", "--end", type=解析时间, default=time.time())
    解析.add_argument("--数据库", "--db", type=Path)
    解析.add_argument("--档案", type=Path)
    解析.add_argument("--巡检", "--audit", type=Path, help="同一账号的巡检记录.jsonl")
    解析.add_argument("--json", action="store_true")
    参数 = 解析.parse_args()
    开始 = 参数.开始 if 参数.开始 is not None else 参数.结束 - 12 * 3600
    if 开始 >= 参数.结束:
        解析.error("开始时间必须早于结束时间")
    路径 = 参数.数据库
    if 路径 is None and sys.platform == "darwin":
        路径 = 获取macOS数据根目录(False) / "数据库" / "任务系统.db"
    结果 = 读取体检(路径, 开始, 参数.结束, 参数.档案)
    文件 = 参数.巡检
    if 文件 is not None and not 文件.is_file():
        解析.error("找不到巡检记录文件")
    if 文件 is None and 路径 and 路径.parent.name == "数据库":
        文件 = 路径.parent.parent / "托管巡检" / "巡检记录.jsonl"
    if 文件 and 文件.is_file():
        结果["巡检复盘"] = 巡检复盘(文件, 开始, 参数.结束)
    if 参数.json:
        print(json.dumps(结果, ensure_ascii=False))
    else:
        print(报告文字(结果))
        for 行 in 巡检提示(结果.get("巡检复盘", [])):
            print(行)


if __name__ == "__main__":
    main()
