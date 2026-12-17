"""固定本地夹具与临时库，不访问设备。用项目 Python 在仓库根运行。"""

from collections import defaultdict
import os
from pathlib import Path
import resource
import statistics
import sys
import tempfile
import time
import tracemalloc

根 = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(根), str(根 / "tests")]
os.environ["COCAUTO_ADB_SOCKET"] = "0"
from 假游戏.设备 import 假设备, 画面
from 数据库.任务数据库 import 任务数据库
from 模块.检测.OCR识别器 import 安全OCR引擎


def 测量(目录):
    库 = 任务数据库(str(目录 / "离线.db"))
    try:
        with 库._获取连接() as conn:
            conn.executemany(
                "INSERT INTO 运行时状态 (记录时间,状态类型,状态值) VALUES (?,?,?)",
                ((i, f"样本{i % 32}", str(i)) for i in range(32000)),
            )
            conn.commit()
        设置 = 库.获取设置()
        库.保存设置(设置)
        设备 = 假设备(
            {"主页": 画面(根 / "tests/fixtures/home_max_zoom_rc182.png", ())}, "主页"
        )
        引擎 = 安全OCR引擎()
        耗时 = defaultdict(list)

        def 计时(名, 动作, *参数):
            开始 = time.perf_counter_ns()
            值 = 动作(*参数)
            耗时[名].append((time.perf_counter_ns() - 开始) / 1e6)
            return 值

        def 一轮():
            图 = 计时("假设备取帧", 设备.获取屏幕图像cv)
            计时("固定区域OCR", 引擎, 图[0:60, 640:800])
            assert 计时("完整状态", 库.获取最新完整状态).状态数据["样本31"] == 31999
            计时("界面同值保存", 库.保存设置, 设置)

        一轮()
        耗时.clear()
        写前 = conn.total_changes
        开始 = time.monotonic()
        for _ in range(200):
            一轮()
        print(
            "200轮秒数",
            round(time.monotonic() - 开始, 2),
            "写入行数",
            conn.total_changes - 写前,
        )
        for 名, 值 in 耗时.items():
            print(
                名,
                len(值),
                "中位/P95 ms",
                round(statistics.median(值), 3),
                round(sorted(值)[189], 3),
            )
        tracemalloc.start()
        for i in range(1000):
            库.获取最新完整状态()
            if i in (99, 999):
                print(
                    "查询次数、Python当前/峰值字节",
                    i + 1,
                    tracemalloc.get_traced_memory(),
                )
        tracemalloc.stop()
        print(
            "进程峰值RSS（macOS字节）",
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        )
    finally:
        库.关闭本线程连接()


if __name__ == "__main__":
    (根 / ".tmp").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=根 / ".tmp") as 临时:
        测量(Path(临时))
