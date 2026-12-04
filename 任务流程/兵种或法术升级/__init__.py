from datetime import datetime, timedelta

from 任务流程.基础任务框架 import 基础任务, 任务上下文
from 任务流程.兵种或法术升级.打开研究面板 import 打开研究面板任务
from 任务流程.兵种或法术升级.打开要升级的兵种或法术 import 打开要升级的兵种或法术任务
from 任务流程.兵种或法术升级.完成兵种或法术升级 import 完成兵种或法术升级任务


class 兵种或法术升级任务(基础任务):
    """自动升级指定的兵种或法术"""

    def __init__(self, 上下文: '任务上下文'):
        super().__init__(上下文)

    def 执行(self) -> bool:
        欲升级目标 = self.上下文.设置.欲升级的兵种或法术

        if not 欲升级目标:
            self.上下文.置脚本状态("研究升级：未配置要升级的兵种或法术，跳过")
            return True

        # 检查冷却时间
        if not self._检查冷却时间():
            # 冷却中是正常的“本轮跳过”，不是页面恢复失败；否则
            # 任务计划会把升级检查的等待状态误判成致命错误并停止
            # 其他任务。
            return True

        self.上下文.置脚本状态(f"研究升级：开始升级 {欲升级目标}")

        setattr(self.上下文, "_研究流程中", True)
        try:
            # 步骤1：打开研究面板
            if not 打开研究面板任务(self.上下文).执行():
                self._记录失败状态("实验室不可用或已有升级中")
                return not getattr(self.上下文, "页面恢复失败", False)

            # 步骤2：定位并点击目标兵种或法术
            if not 打开要升级的兵种或法术任务(self.上下文, 欲升级目标).执行():
                self._记录失败状态(f"无法打开 {欲升级目标} 升级界面")
                return not getattr(self.上下文, "页面恢复失败", False)

            # 步骤3：完成升级操作
            if not 完成兵种或法术升级任务(self.上下文).执行():
                self._记录失败状态("升级操作未完成")
                return not getattr(self.上下文, "页面恢复失败", False)
        finally:
            setattr(self.上下文, "_研究面板已确认", False)
            setattr(self.上下文, "_研究流程中", False)

        # 成功后清除失败记录
        self.数据库.更新状态(self.机器人标志, "研究升级失败记录", None)
        self.上下文.置脚本状态(f"研究升级：{欲升级目标} 升级完成")
        return True

    def _检查冷却时间(self) -> bool:
        """检查是否处于冷却期"""
        完整状态 = self.数据库.获取最新完整状态(self.机器人标志).状态数据
        上次记录 = 完整状态.get("研究升级失败记录")

        if not 上次记录:
            return True

        记录时间 = datetime.fromtimestamp(上次记录.get("时间", 0))
        冷却时间 = timedelta(hours=self.上下文.设置.研究升级检查间隔)

        if datetime.now() - 记录时间 < 冷却时间:
            剩余秒 = max(0.0, (冷却时间 - (datetime.now() - 记录时间)).total_seconds())
            剩余分钟 = int(剩余秒 / 60)
            self.上下文.置脚本状态(f"研究升级：冷却中，{剩余分钟}分钟后再试")
            请求等待 = getattr(self.上下文, "请求任务计划等待", None)
            if callable(请求等待):
                请求等待(剩余秒, "研究升级冷却")
            else:
                # 兼容单元测试和旧版上下文对象。
                self.上下文.任务计划等待秒 = max(
                    float(getattr(self.上下文, "任务计划等待秒", 0.0) or 0.0),
                    min(3600.0, 剩余秒),
                )
                self.上下文._任务计划等待原因 = "研究升级冷却"
            return False

        return True

    def _记录失败状态(self, 原因: str):
        """记录失败状态到数据库，用于冷却判断"""
        状态记录 = {
            "时间": datetime.now().timestamp(),
            "原因": 原因
        }
        self.数据库.更新状态(self.机器人标志, "研究升级失败记录", 状态记录)
        self.上下文.置脚本状态(f"研究升级：{原因}")

        # 检查间隔为 0 代表不启用小时级冷却，但不能让一个当前不可用
        # 的实验室按任务计划默认的 5 秒频率反复截图/OCR。否则研究任务
        # 会高频空转，日志刷屏，也会无意义地增加 ADB/ONNX 内存压力。
        # 这里只对本次失败请求短退避，不修改用户设置；有明确冷却间隔
        # 时仍由 _检查冷却时间() 负责小时级等待。
        try:
            检查间隔 = float(getattr(self.上下文.设置, "研究升级检查间隔", 0.0) or 0.0)
        except (TypeError, ValueError):
            检查间隔 = 0.0
        if 检查间隔 > 0:
            return

        请求等待 = getattr(self.上下文, "请求任务计划等待", None)
        if callable(请求等待):
            请求等待(60.0, "研究升级不可用退避")
            return

        # 兼容旧上下文和单元测试上下文。
        当前等待 = max(
            0.0, float(getattr(self.上下文, "任务计划等待秒", 0.0) or 0.0)
        )
        self.上下文.任务计划等待秒 = max(当前等待, 60.0)
        self.上下文._任务计划等待原因 = "研究升级不可用退避"
