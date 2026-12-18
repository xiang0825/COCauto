"""固定军队页 13 个槽位；只比较卡片识别步骤，不连接设备。"""

from pathlib import Path
import sys
import importlib
import statistics
import time
import cv2

根 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(根))
军队 = importlib.import_module("任务流程.军队配置.编辑军队")


def 回放():
    图 = cv2.imread(str(根 / "tests/fixtures/coc_army_config_live_ui.png"))

    def 读取():
        return [
            军队.识别阵容卡片(图, 区, i)
            for 区, (_, _, n) in 军队.阵容卡片槽.items()
            for i in range(n)
        ]

    原 = 读取()
    print("槽位数", len(原), "有名称", sum(bool(a) for a, _ in 原))
    for 模式 in ("逐次匹配", "相同像素"):
        耗时 = []
        for _ in range(11):
            if 模式 == "逐次匹配":
                军队._按像素识别卡片.cache_clear()
            开始 = time.perf_counter_ns()
            结果 = 读取()
            耗时.append((time.perf_counter_ns() - 开始) / 1e6)
            assert 原 == 结果
        print(模式, statistics.median(耗时), "ms")


if __name__ == "__main__":
    回放()
