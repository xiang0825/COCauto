"""按本地时间读取体检数据。默认查看最近 12 小时，--json 含逐场明细。"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from 应用.挂机体检 import 报告文字, 读取体检
from 工具包.运行路径 import 获取macOS数据根目录


def 解析时间(参数):
    return datetime.fromisoformat(参数).timestamp()


def main():
    解析 = argparse.ArgumentParser(description=__doc__)
    解析.add_argument("--开始", "--start", type=解析时间, help="本地时间，如 2026-12-13T03:48")
    解析.add_argument("--结束", "--end", type=解析时间, default=time.time())
    解析.add_argument("--数据库", "--db", type=Path)
    解析.add_argument("--档案", type=Path)
    解析.add_argument("--json", action="store_true")
    参数 = 解析.parse_args()
    开始 = 参数.开始 if 参数.开始 is not None else 参数.结束 - 12 * 3600
    if 开始 >= 参数.结束:
        解析.error("开始时间必须早于结束时间")
    路径 = 参数.数据库
    if 路径 is None and sys.platform == "darwin":
        路径 = 获取macOS数据根目录(False) / "数据库" / "任务系统.db"
    结果 = 读取体检(路径, 开始, 参数.结束, 参数.档案)
    print(json.dumps(结果, ensure_ascii=False) if 参数.json else 报告文字(结果))


if __name__ == "__main__":
    main()
