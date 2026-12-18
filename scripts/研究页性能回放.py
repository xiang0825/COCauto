"""只使用仓库研究页图片，测量菜单 OCR、选行与通用 OCR 缓存。"""

import sys
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from types import SimpleNamespace

import cv2

根 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(根))
from 模块.检测.OCR识别器 import 安全OCR引擎
from 任务流程.兵种或法术升级.建造菜单研究 import 主世界建造菜单研究任务


def 测量(名称, 次数, 动作):
    计时 = []
    for _ in range(次数):
        开始 = perf_counter_ns()
        动作()
        计时.append((perf_counter_ns() - 开始) / 1e6)
    print(
        名称,
        次数,
        "中位/P95 ms",
        round(median(计时), 4),
        round(sorted(计时)[int(次数 * 0.95 + 0.999) - 1], 4),
    )


def main():
    任务 = 主世界建造菜单研究任务.__new__(主世界建造菜单研究任务)
    任务.ocr引擎 = 引擎 = 安全OCR引擎()
    任务.上下文 = SimpleNamespace(置脚本状态=lambda *_: None)
    图 = cv2.imread(str(根 / "tests/fixtures/rc241/军队升级页_实验室空闲.png"))

    def 识别():
        行 = 任务._公共_识别建造菜单(任务.上下文, 屏幕图像=图)
        return 任务._在当前菜单标签查找目标(
            ["弓箭手", "隐形法术"],
            初始ocr=行,
            排除集合=set(),
            允许兜底=False,
            跳过城墙=True,
            最大滑动次数=0,
        )

    def 冷读():
        任务._菜单文字缓存 = None
        引擎.清空缓存()
        return 识别()

    print("目标", 识别())
    测量("重复菜单", 200, 识别)
    测量("清缓存后菜单", 5, 冷读)
    引擎(图)
    测量("重复全图", 150, lambda: 引擎(图))
    测量("全图缓存键", 200, lambda: 引擎._计算ROI缓存键((图,), {}))


if __name__ == "__main__":
    main()
