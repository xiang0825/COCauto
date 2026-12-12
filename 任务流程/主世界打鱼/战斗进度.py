"""普通对战的匹配、部署和结算证据只在当前一场有效。"""
from dataclasses import dataclass
from time import monotonic as _恢复时钟

from 核心.核心异常们 import 图像获取失败


@dataclass
class 主世界战斗进度:
    已发起匹配: bool = False
    已尝试下兵: bool = False
    已尝试恢复: bool = False
    排除统计: bool = False

    @staticmethod
    def _停止或受保护(上下文) -> bool:
        停止事件 = getattr(上下文, "停止事件", None)
        return (
            (停止事件 is not None and 停止事件.is_set())
            or bool(getattr(上下文, "_宝石保护已触发", False))
            or bool(getattr(上下文, "_内存保护已触发", False))
        )

    def 可复核截图中断(self, 上下文) -> bool:
        return (
            self.已发起匹配
            and not self.已尝试恢复
            and not self.已尝试下兵
            and not getattr(上下文, "_本场已确认投放数量", 0)
            and getattr(getattr(上下文, "op", None), "截图中断", False) is True
            and not self._停止或受保护(上下文)
        )

    def 等待截图恢复(self, 上下文) -> str | None:
        """只读等待两次独立采集的战斗帧或结算帧，整场只尝试一次。"""
        from 任务流程.基础任务框架 import 任务上下文
        from 任务流程.主世界打鱼.搜索页面识别 import 搜索页面识别器
        from 任务流程.主世界打鱼.进攻_战斗结束 import 战斗结束Mixin

        if not self.可复核截图中断(上下文):
            return None
        self.已尝试恢复 = True
        上下文._战斗中 = False
        上下文.置脚本状态("本场下兵前截图中断，等待新画面复核当前对局", 90)
        截止 = _恢复时钟() + 120.0
        op = 上下文.op
        起始帧 = op.获取帧标识()
        上一帧 = 起始帧[0] if 起始帧 is not None else 0
        上一页 = None
        识别器 = 上下文._获取点击页面识别器()
        while _恢复时钟() < 截止 and not self._停止或受保护(上下文):
            继续事件 = getattr(上下文, "继续事件", None)
            if 继续事件 is not None and not 继续事件.is_set():
                return None
            上下文.保活心跳("主世界战斗截图恢复", 超时秒=90)
            try:
                画面 = op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            except 图像获取失败 as 异常:
                if 任务上下文.是否内存异常(异常):
                    上下文.触发内存保护("主世界战斗截图恢复", 异常)
                    return None
                上一页 = None
            else:
                帧标识 = op.获取帧标识()
                if 帧标识 is not None and 帧标识[0] > 上一帧:
                    结果 = 识别器.识别(画面, 战斗中=False)
                    页面 = 结果.页面
                    if 页面 in {
                        "主世界主页", "夜世界主页", "主世界战斗模式选择", "断线弹窗", "宝石购买页",
                    }:
                        return None
                    本页 = None
                    if 页面 == "战斗中" and 战斗结束Mixin._画面有强战斗证据(识别器, 画面):
                        命中, _, 依据, 分数 = 搜索页面识别器.查找下一个按钮(画面, 识别器.模板识别)
                        if not (命中 and 搜索页面识别器.按钮证据可信(依据, 分数)):
                            本页 = 页面
                    elif 页面 == "战斗结算" and 结果.可信度 >= 0.90:
                        本页 = 页面
                    if 本页 and 本页 == 上一页:
                        if _恢复时钟() >= 截止 or self._停止或受保护(上下文) or (
                            继续事件 is not None and not 继续事件.is_set()
                        ):
                            return None
                        上下文._点击识别截图 = None
                        上下文._点击识别截图时间 = 0.0
                        return 本页
                    上一帧, 上一页 = 帧标识[0], 本页
            上下文.停止事件.wait(2.0)
        return None
