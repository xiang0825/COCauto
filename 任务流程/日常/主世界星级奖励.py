"""主世界每日先拿满胜利之星奖励（任务键 main_star_bonus）。

2026-11 改版后主世界每天 5 星领一次奖励（资源 + 矿石 + 零食包）。领过后
战斗模式页底部显示“胜利之星奖励 下次奖励倒计时：8小时24分钟”，倒计时
期间赢的星不累计。

判断依据（都不需要额外点击）：
1. 每场进攻入口经过战斗模式页时，OCR 底部那一行：读到“下次奖励倒计时”
   → 今日已领，记录冷却截止时间；
2. 打满 5 星后回营会出现敲宝箱页（奖励宝箱.py 处理），开箱成功计数 +1
   → 今日已领。
另有每日最多场次保护。拿星期间 ``上下文._拿星模式 = True``：搜索不看
战利品门槛、跳过 17 本，选目标/下兵按“稳健三星”，不提前撤退。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import re
import time

from 任务流程.基础任务框架 import 基础任务
from 任务流程.日常 import 日常公共
from 任务流程.日常.夜世界星星 import 奖励日

任务键 = "main_star_bonus"

# 战斗模式页底部“胜利之星奖励 / 下次奖励倒计时”所在行（800x600 逻辑坐标）。
模式页星级OCR区域 = (110, 528, 470, 598)


还没解锁歇秒 = 6 * 3600.0


def 还没解锁(OCR结果) -> bool:
    """部落城堡还是废墟的号，这一行写「重建部落城堡以解锁胜利之星奖励」：怎么打都没有这份奖励。"""
    全文 = "".join(str(项[1]) for 项 in OCR结果 or () if isinstance(项, (list, tuple)) and len(项) > 1)
    return "重建" in 全文 and any(词 in 全文 for 词 in ("解锁", "解鎖"))


def 解析冷却秒(OCR结果) -> tuple[bool, float | None]:
    """返回 (是否看到胜利之星行, 冷却秒)。冷却秒为 None 表示没读到倒计时。"""
    文本列表 = []
    for 项 in OCR结果 or ():
        try:
            文本列表.append(str(项[1]))
        except Exception:
            记录当前异常()
            continue
    全文 = re.sub(r"\s+", "", "".join(文本列表))
    看到标题 = any(词 in 全文 for 词 in ("胜利之星", "勝利之星", "下次奖励", "下次獎勵"))
    if not any(词 in 全文 for 词 in ("倒计时", "倒計時", "下次奖励", "下次獎勵")):
        return 看到标题, None
    小时 = re.search(r"(\d{1,2})\s*小?时", 全文) or re.search(r"(\d{1,2})\s*小?時", 全文)
    分钟 = re.search(r"(\d{1,2})\s*分", 全文)
    秒 = re.search(r"(\d{1,2})\s*秒", 全文)
    if not (小时 or 分钟 or 秒):
        return 看到标题, None
    总秒 = (
        int(小时.group(1)) * 3600 if 小时 else 0
    ) + (int(分钟.group(1)) * 60 if 分钟 else 0) + (int(秒.group(1)) if 秒 else 0)
    return True, float(总秒) if 总秒 > 0 else None


def 读取记录(数据库) -> dict:
    记录 = 日常公共.读取任务记录(数据库, 任务键) or {}
    今天 = 奖励日()
    if 记录.get("日期") != 今天:
        冷却截止 = float(记录.get("冷却截止", 0) or 0)
        记录 = {"日期": 今天, "场次": 0, "宝箱": 0, "冷却截止": 冷却截止}
    return 记录


def 记录模式页读数(上下文, OCR结果) -> float | None:
    """进攻入口在模式页调用：读到倒计时就写库并返回冷却秒。"""
    看到标题, 冷却秒 = 解析冷却秒(OCR结果)
    if 锁着 := 还没解锁(OCR结果):
        冷却秒 = 还没解锁歇秒
    if 冷却秒 is None:
        if 看到标题:
            上下文.置脚本状态("胜利之星奖励：模式页没有倒计时，今日奖励还没领")
        return None
    try:
        记录 = 读取记录(上下文.数据库)
        记录["冷却截止"] = time.time() + 冷却秒
        日常公共.写入任务记录(上下文.数据库, 任务键, 记录)
    except Exception:
        记录当前异常()
    if 锁着:
        上下文.置脚本状态("胜利之星奖励：部落城堡还没重建，没有这份奖励，照平常打资源，6 小时后再看")
        return 冷却秒
    上下文.置脚本状态(
        f"胜利之星奖励：今日已领取，下次奖励倒计时约 {int(冷却秒 // 3600)} 小时"
        f"{int(冷却秒 % 3600 // 60)} 分钟"
    )
    return 冷却秒


class 主世界星级奖励任务(基础任务):
    """调度器调用：今日已完成() → 进入主世界 → 循环 打一场()。"""

    主世界打鱼任务类 = None  # 测试可替换

    def 读取今日记录(self) -> dict:
        return 读取记录(self.数据库)

    def 保存记录(self, 记录: dict) -> None:
        日常公共.写入任务记录(self.数据库, 任务键, 记录)

    def 每日最多场次(self) -> int:
        return max(1, int(getattr(self.上下文.设置, "主世界星级奖励每日最多场次", 15) or 15))

    def 今日已完成(self) -> bool:
        记录 = self.读取今日记录()
        剩余冷却 = float(记录.get("冷却截止", 0) or 0) - time.time()
        原因 = None
        等待秒 = None
        if 剩余冷却 > 0:
            原因 = "今日胜利之星奖励已领取"
            等待秒 = 剩余冷却
        elif int(记录.get("宝箱", 0)) >= 1:
            原因 = "今日已敲开胜利之星宝箱"
        elif int(记录.get("场次", 0)) >= self.每日最多场次():
            原因 = f"今日已打 {记录.get('场次')} 场，达到每日上限"
        if 原因 is None:
            return False
        if 等待秒 is None:
            from 任务流程.日常.夜世界星星 import 距下次重置秒

            等待秒 = 距下次重置秒()
        self.上下文.置脚本状态(
            f"主世界星级奖励：{原因}，约 {int(等待秒 // 3600)} 小时后再检查"
        )
        日常公共.请求等待(self.上下文, 等待秒, "主世界星级奖励今日已完成")
        return True

    def 执行(self) -> bool:
        """已在主世界时连续打到完成；进入主世界由调度器负责。"""
        if self.今日已完成():
            return True
        while True:
            停止 = getattr(self.上下文, "停止事件", None)
            if 停止 is not None and 停止.is_set():
                return True
            结果 = self.打一场()
            if 结果 != "继续":
                return 结果 != "失败"

    def 打一场(self) -> str:
        """返回 "完成"、"继续" 或 "失败"。"""
        if self.今日已完成():
            return "完成"
        打鱼类 = self.主世界打鱼任务类
        if 打鱼类 is None:
            from 任务流程.主世界打鱼 import 主世界打鱼任务 as 打鱼类
        宝箱前 = int(getattr(self.上下文, "_主世界胜利之星宝箱次数", 0) or 0)
        from 任务流程.日常 import 战斗糕点

        战斗糕点.用强化零食(self.上下文, "拿星")
        self.上下文._拿星模式 = True
        try:
            成功 = 打鱼类(self.上下文).执行()
        finally:
            self.上下文._拿星模式 = False
        宝箱后 = int(getattr(self.上下文, "_主世界胜利之星宝箱次数", 0) or 0)
        记录 = self.读取今日记录()
        记录["场次"] = int(记录.get("场次", 0)) + 1
        记录["宝箱"] = int(记录.get("宝箱", 0)) + max(0, 宝箱后 - 宝箱前)
        记录["上次战斗"] = time.time()
        self.保存记录(记录)
        self.上下文.置脚本状态(
            f"主世界星级奖励：今日第{记录['场次']}场"
            + ("，已敲开胜利之星宝箱" if 记录["宝箱"] else "")
        )
        if not 成功:
            # rc377：宝箱已经敲开、领到了，只是这一场没打成（12/23 16:41），今天的就算拿满，不必整轮重来。
            if 宝箱后 > 宝箱前 and getattr(self.上下文, "页面恢复失败", False) is not True and self.今日已完成():
                return "完成"
            return "失败"
        if getattr(self.上下文, "_军队未满待机", False):
            return "等待"
        return "完成" if self.今日已完成() else "继续"
