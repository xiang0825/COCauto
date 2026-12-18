"""只在仓库内使用已遮挡的研究页和游戏编号表，不接设备。"""

import sys
from pathlib import Path
from statistics import median
from time import perf_counter_ns

根 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(根))
from 任务流程.夜世界.夜世界发育 import 解析建造菜单优先目标 as 解析
from 任务流程.建筑升级.寻找建筑 import 寻找建筑 as 建筑
from 模块.账号档案 import 编号表, 研究类别


def 测速(动作, 次数):
    计时 = []
    for _ in range(次数):
        开始 = perf_counter_ns()
        动作()
        计时.append(perf_counter_ns() - 开始)
    return round(median(计时) / 1000, 2)


def 主程序():
    import cv2
    from 模块.检测.OCR识别器 import 安全OCR引擎

    for 类 in (研究类别, {"建筑", "陷阱"}):
        名单 = sorted(
            {
                a["名"]
                for a in 编号表().values()
                if a["村"] == "主世界" and a["类"] in 类 and a.get("名")
            }
        )
        错 = 漏 = 0
        for 目标 in 名单:
            for 屏幕 in 名单:
                if 类 == 研究类别:
                    结果 = 解析([([650, 120], 屏幕, 0.99)], [目标])
                else:
                    结果 = 建筑._建筑候选命中(
                        建筑._规范候选名称(目标), 目标, 建筑._规范候选名称(屏幕)
                    )
                错 += 目标 != 屏幕 and bool(结果)
                漏 += 目标 == 屏幕 and not 结果
        print("名称数、误认、漏认", len(名单), 错, 漏)
    引擎 = 安全OCR引擎()
    图 = cv2.imread(str(根 / "tests/fixtures/rc241/军队升级页_实验室空闲.png"))
    计划 = ["飞龙", "冰冻法术", "隐形法术", "镜像法术"]

    def 读():
        return 引擎(图)[0]

    def 冷读():
        引擎.清空缓存()
        return 读()

    from types import SimpleNamespace
    from 任务流程.兵种或法术升级.建造菜单研究 import 主世界建造菜单研究任务

    任务 = 主世界建造菜单研究任务.__new__(主世界建造菜单研究任务)
    任务.上下文 = SimpleNamespace(置脚本状态=print)
    任务.ocr引擎 = 引擎

    def 菜单():
        行 = 任务._公共_识别建造菜单(任务.上下文, 屏幕图像=图)
        return 解析(行, ["隐形法术"])

    assert 菜单()[0] == "隐形法术"
    print("相同菜单区域识别并选行中位微秒", 测速(菜单, 300))
    全 = 读()
    print("研究页", 解析(全, 计划))
    print(
        "中位微秒，冷OCR/热OCR含解析/仅解析/建筑规范化",
        测速(冷读, 3),
        测速(lambda: 解析(读(), 计划), 100),
        测速(lambda: 解析(全, 计划), 1000),
        测速(lambda: 建筑._规范候选名称("暗黑訓練營 ×2"), 3000),
    )


if __name__ == "__main__":
    主程序()
