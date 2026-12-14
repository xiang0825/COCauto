"""O32 夜世界自主发育：冲第 6 工人（夜本 9）自动升级建筑 + 宝石矿井 + 时光钟楼免费加速。

设计目标：
- 让 24 小时托管不只是在夜世界打鱼刷墙，而是主动按第 6 工人速通路线升级夜世界大本营、
  宝石矿井、时光钟楼、星空实验室、储罐和第 6 工人前置建筑/英雄。
- 复用 升级夜世界城墙.py 已实测的夜世界建造菜单与 定位安全升级按钮，严守零宝石红线。
- 默认关闭（大号零影响）；24 小时托管（新手号模式）自动开启。
"""
from __future__ import annotations

import re
import time

import cv2

from 任务流程.世界跳转.新版界面坐标 import 主世界建造菜单, 新版工人计数OCR区域, 锚定
from 任务流程.基础任务框架 import 基础任务
from 任务流程.建筑升级.升级安全识别 import 定位安全升级按钮
from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
from 任务流程.建造菜单公共 import 建造菜单公共Mixin
from 任务流程.日常 import 日常公共
from 任务流程.日常.战斗糕点 import _截图, _读文字
from 任务流程.日常.每日领取 import 关到主页, 找按钮
from 工具包.商店安全词 import 匹配真钱价格
from 模块 import 账号档案, 账号模式

升级任务键 = "night_develop_upgrade"
钟楼任务键 = "night_clock_tower"
升级检查间隔秒 = 3600
钟楼成功间隔秒 = 20 * 3600
钟楼失败间隔秒 = 3 * 3600

# 冲第 6 工人（夜本 9 + 小博木屋）核心建筑优先级
第六工人建筑优先序 = (
    "建筑大师大本营",
    "宝石矿井",
    "时光钟楼",
    "星空实验室",
    "储金罐",
    "圣水瓶",
    "建筑大师兵营",
    "建筑大师训练营",
    "战争机器",
    "战斗直升机",
    "多管迫击炮",
    "超级特斯拉电磁塔",
    "双管加农炮",
    "箭塔",
    "金矿",
    "圣水收集器",
)

第六工人研究优先序 = (
    "飞龙宝宝",
    "暗夜女巫",
    "加农炮战车",
    "雷霆皮卡",
    "野蛮人",
    "弓箭手",
    "巨人拳击手",
)

_夜世界城墙词 = ("城墙", "城牆", "围墙", "围牆", "wall")
_钟楼禁点词 = ("宝石", "寶石", "gem", "购买", "購買", "buy", "商店", "shop", "升级", "升級")


def 规划夜世界发育(档: 账号档案.档案 | None, *, 现在: float | None = None) -> dict:
    """基于账号档案生成夜世界建筑/英雄/研究优先级队列（以冲第 6 工人为核心）。"""
    现在 = time.time() if 现在 is None else float(现在)
    if 档 is None:
        return {
            "夜本": 0,
            "缺第六工人": True,
            "建筑队列": list(第六工人建筑优先序[:10]),
            "研究队列": list(第六工人研究优先序[:5]),
        }

    缺第六工人 = not any(项.编号 == 1000064 for 项 in 档.条目)
    在升 = {id(项) for 项 in 档.升级中(现在)}
    夜可升 = [
        项 for 项 in 档.条目
        if 项.世界 == "夜世界"
        and 项.类别 in {"建筑", "英雄"}
        and id(项) not in 在升
        and (项.上限 is None or 项.等级 < 项.上限)
    ]

    序表 = {名: 序 for 序, 名 in enumerate(第六工人建筑优先序)}
    建筑序: list[str] = []
    for 项 in sorted(夜可升, key=lambda x: (序表.get(x.名称, 999), x.等级)):
        if 项.名称 not in 建筑序:
            建筑序.append(项.名称)
    # 冲第 6 工人阶段且档案里夜本未满 9 时，确保建筑大师大本营始终在候选前列
    if 缺第六工人 and 档.夜世界大本营 < 9 and "建筑大师大本营" not in 建筑序:
        建筑序.insert(0, "建筑大师大本营")
    if not 建筑序:
        建筑序 = list(第六工人建筑优先序[:8])

    夜研究 = [
        项 for 项 in 档.某类("兵种", "夜世界")
        if id(项) not in 在升 and (项.上限 is None or 项.等级 < 项.上限)
    ]
    研序表 = {名: 序 for 序, 名 in enumerate(第六工人研究优先序)}
    研究序: list[str] = []
    for 项 in sorted(夜研究, key=lambda x: (研序表.get(x.名称, 999), -x.等级)):
        if 项.名称 not in 研究序:
            研究序.append(项.名称)
    if not 研究序:
        研究序 = list(第六工人研究优先序[:4])

    return {
        "夜本": 档.夜世界大本营,
        "缺第六工人": 缺第六工人,
        "建筑队列": 建筑序[:12],
        "研究队列": 研究序[:6],
    }


def 解析建造菜单优先目标(ocr结果, 优先队列: list[str]) -> tuple[str, tuple[int, int]] | None:
    """从夜世界建造菜单 OCR 结果中，按优先队列选出最高优先级且非城墙的目标坐标。"""
    if not ocr结果:
        return None
    条目们: list[tuple[str, tuple[int, int]]] = []
    for 项 in ocr结果:
        if not isinstance(项, (list, tuple)) or len(项) < 2:
            continue
        框, 文本 = 项[0], str(项[1] or "").strip()
        if not 文本:
            continue
        if isinstance(框, (list, tuple)) and len(框) >= 4 and isinstance(框[0], (list, tuple)):
            xs = [float(p[0]) for p in 框]
            ys = [float(p[1]) for p in 框]
            点 = (int(sum(xs) / len(xs)), int(sum(ys) / len(ys)))
        elif isinstance(框, (list, tuple)) and len(框) == 2:
            点 = (int(框[0]), int(框[1]))
        else:
            continue
        条目们.append((文本, 点))

    # 1) 先按优先队列精确/包含匹配
    for 目标 in 优先队列 or ():
        for 文, 点 in 条目们:
            if any(墙 in 文.lower() for 墙 in _夜世界城墙词):
                continue
            if 目标 in 文:
                return 目标, 点
    return None


def _按钮含宝石绿(图像, 点: tuple[int, int]) -> bool:
    if 图像 is None or not hasattr(图像, "shape"):
        return False
    h, w = 图像.shape[:2]
    cx, cy = int(点[0]), int(点[1])
    x1, y1 = max(0, cx - 44), max(0, cy - 30)
    x2, y2 = min(w, cx + 44), min(h, cy + 28)
    if x2 <= x1 or y2 <= y1:
        return False
    块 = cv2.cvtColor(图像[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    绿 = (块[:, :, 0] >= 42) & (块[:, :, 0] <= 84) & (块[:, :, 1] >= 120) & (块[:, :, 2] >= 135)
    return int(绿.sum()) >= 55


def 查找时光钟楼免费加速按钮(图像, 文字们) -> tuple[int, int] | None:
    """确认当前选中了时光钟楼且存在不含宝石/数字的「免费加速」按钮。"""
    if not 文字们:
        return None
    if not any("时光钟楼" in 文 or "時光鐘樓" in 文 or "clock tower" in 文.lower() for 文, _ in 文字们):
        return None
    操作区 = (160, 440, 660, 565)
    按钮 = 找按钮(文字们, "免费加速", 操作区) or 找按钮(文字们, "免費加速", 操作区)
    if 按钮 is None:
        按钮 = next(
            (
                (int(点[0]), int(点[1])) for 文, 点 in 文字们
                if 操作区[0] <= 点[0] <= 操作区[2]
                and 操作区[1] <= 点[1] <= 操作区[3]
                and ("免费加速" in 文 or "free boost" in 文.lower())
            ),
            None,
        )
    if 按钮 is None:
        return None
    bx, by = 按钮
    for 文, (ox, oy) in 文字们:
        if abs(ox - bx) <= 70 and abs(oy - by) <= 40:
            低 = str(文 or "").strip().lower()
            if re.search(r"\d", 文) or 匹配真钱价格(文) or any(危 in 低 for 危 in _钟楼禁点词):
                return None
    if _按钮含宝石绿(图像, 按钮):
        return None
    return 按钮


class 夜世界发育任务(建造菜单公共Mixin, 基础任务):
    """在已确认夜世界主页时，按第 6 工人路线安排空闲建筑大师升级 + 启动时光钟楼免费加速。"""

    建造按钮 = 主世界建造菜单
    升级按钮标签 = frozenset({"升级", "升級", "金币", "金幣", "圣水", "聖水"})
    确认按钮标签 = frozenset({"升级", "升級", "确认", "確認", "金币", "金幣", "圣水", "聖水"})

    def _检查建筑大师空闲(self) -> bool | None:
        try:
            区域 = 锚定(新版工人计数OCR区域)
            结果 = self.执行OCR识别(区域)
            空闲, 总数 = 更新工人状态任务.解析工人计数(结果, 区域[0], None, 取最左=True)
            if 0 <= 空闲 <= 总数 <= 2 and 总数 > 0:
                return 空闲 > 0
        except Exception:
            pass
        return None

    def 尝试免费钟楼加速(self) -> bool:
        """尝试触发每日免费时光钟楼 10 倍速加速；找不到或冷却中安全跳过。"""
        if 日常公共.冷却剩余秒(日常公共.读取任务记录(self.数据库, 钟楼任务键)) > 0:
            return False
        try:
            # 通过建造菜单快速定位时光钟楼（不盲点地图）
            if not self._公共_点击建造菜单安全点(self.上下文, *self.建造按钮, 延时=800):
                return False
            ocr = self._公共_识别建造菜单(self.上下文, 失败日志前缀="夜世界钟楼菜单OCR失败")
            命中 = 解析建造菜单优先目标(ocr, ["时光钟楼", "時光鐘樓"])
            if 命中 is None:
                self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明="关闭夜世界建造菜单")
                日常公共.写入任务记录(self.数据库, 钟楼任务键, {"下次检查时间": time.time() + 钟楼失败间隔秒})
                return False
            _, 点 = 命中
            self._公共_点击建造菜单安全点(self.上下文, 点[0], 点[1], 延时=900)
            图 = _截图(self.上下文)
            字 = _读文字(self.上下文, 图, (140, 360, 680, 570))
            按钮 = 查找时光钟楼免费加速按钮(图, 字)
            if 按钮 is None:
                关到主页(self.上下文, 最多=2)
                日常公共.写入任务记录(self.数据库, 钟楼任务键, {"下次检查时间": time.time() + 钟楼失败间隔秒})
                return False
            self.上下文.置脚本状态(f"夜世界时光钟楼：触发免费 10 倍速加速（{按钮[0]},{按钮[1]}）")
            self.上下文.点击已确认安全按钮(*按钮)
            self.上下文.脚本延时(1100)
            日常公共.写入任务记录(self.数据库, 钟楼任务键, {"下次检查时间": time.time() + 钟楼成功间隔秒})
            return True
        except Exception as 异常:
            self.上下文.置脚本状态(f"夜世界时光钟楼加速检查出错，跳过：{异常}")
            return False

    def 执行夜世界升级(self) -> bool:
        """在托管模式下，若有空闲建筑大师，按第 6 工人路线安排 1 项安全升级。"""
        模式 = getattr(self.上下文, "账号模式", 账号模式.大号)
        if not 账号模式.可以派工人(模式):
            return False
        if 日常公共.冷却剩余秒(日常公共.读取任务记录(self.数据库, 升级任务键)) > 0:
            return False
        空闲 = self._检查建筑大师空闲()
        if 空闲 is False:
            日常公共.写入任务记录(self.数据库, 升级任务键, {"下次检查时间": time.time() + 升级检查间隔秒})
            self.上下文.置脚本状态("夜世界发育：建筑大师全部忙碌，1 小时后再查")
            return False

        方案 = 规划夜世界发育(账号档案.读取最新())
        优先队列 = 方案["建筑队列"]
        已启动 = None
        try:
            if not self._公共_点击建造菜单安全点(self.上下文, *self.建造按钮, 延时=800):
                return False
            ocr = self._公共_识别建造菜单(self.上下文, 失败日志前缀="夜世界发育菜单OCR失败")
            命中 = 解析建造菜单优先目标(ocr, 优先队列)
            if 命中 is None:
                self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明="关闭夜世界建造菜单")
                日常公共.写入任务记录(self.数据库, 升级任务键, {"下次检查时间": time.time() + 升级检查间隔秒})
                return False

            目标名, 坐标 = 命中
            self.上下文.置脚本状态(f"夜世界发育：选中第 6 工人路线目标【{目标名}】")
            self._公共_点击建造菜单安全点(self.上下文, 坐标[0], 坐标[1], 延时=900)
            图1 = _截图(self.上下文)
            安全升 = 定位安全升级按钮(
                self.上下文,
                图像=图1,
                区域=(160, 420, 660, 565),
                允许标签=self.升级按钮标签,
            )
            if 安全升 is None:
                关到主页(self.上下文, 最多=2)
                日常公共.写入任务记录(self.数据库, 升级任务键, {"下次检查时间": time.time() + 升级检查间隔秒})
                self.上下文.置脚本状态(f"夜世界发育：{目标名} 资源不足或无安全升级按钮，跳过")
                return False

            self.上下文.点击已确认安全按钮(int(安全升[0]), int(安全升[1]))
            self.上下文.脚本延时(1100)
            图2 = _截图(self.上下文)
            确认 = 定位安全升级按钮(
                self.上下文,
                图像=图2,
                区域=(200, 340, 660, 565),
                允许标签=self.确认按钮标签,
            )
            if 确认 is None:
                关到主页(self.上下文, 最多=2)
                日常公共.写入任务记录(self.数据库, 升级任务键, {"下次检查时间": time.time() + 升级检查间隔秒})
                return False

            self.上下文.点击已确认安全按钮(int(确认[0]), int(确认[1]))
            self.上下文.脚本延时(1200)
            已启动 = 目标名
            日常公共.写入任务记录(
                self.数据库,
                升级任务键,
                {"上次升级": 目标名, "下次检查时间": time.time() + 升级检查间隔秒},
            )
            self.上下文.置脚本状态(f"夜世界发育：已提交升级【{目标名}】")
            return True
        except Exception as 异常:
            self.上下文.置脚本状态(f"夜世界发育升级异常，安全跳过：{异常}")
            return False
        finally:
            if 已启动 is None:
                try:
                    关到主页(self.上下文, 最多=2)
                except Exception:
                    pass
