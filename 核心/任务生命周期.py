"""会话输入许可、轮次状态、恢复与收尾。资源释放失败不阻断下一项清理。"""
import time

from 核心.异常 import 暂停后重新识别, 机器人停止请求


def 检查输入(机器人):
    if 机器人.停止事件.is_set() or getattr(机器人, "_取消重启", False):
        raise 机器人停止请求("任务已停止")
    if not 机器人.继续事件.is_set() or getattr(机器人, "_输入代数", 0) != getattr(机器人, "_暂停代数", 0):
        raise 暂停后重新识别()


def 准备轮次(上下文, 轮次):
    上下文._本轮已完成任务键 = set()
    上下文._内层让出外层调度 = False
    上下文._当前任务轮次 = 轮次
    上下文._本轮巡检事件 = []
    上下文._本轮托管前置已完成保持不闲 = False
    上下文.页面恢复失败 = False
    上下文.任务计划等待秒 = 5.0
    上下文._任务计划等待原因 = "常规轮询"


def 丢弃旧帧(上下文):
    上下文._启动时已有战斗 = False
    上下文._启动时战斗需要部署 = False
    上下文._点击识别截图 = None
    上下文._点击识别截图时间 = 0.0
    上下文._最近点击页面结果 = None
    上下文._本场为排位赛 = 上下文._本场为部落战 = False
    上下文._排位要求满兵 = False
    上下文._排位核验 = None
    上下文.op._原始截图缓存时间 = 0.0
    上下文.op._参考帧缓存 = None


def 报告失败(机器人, 阶段, 错误):
    """每个阶段每分钟最多一条，不记录可能包含账号信息的异常正文。"""
    现在 = time.monotonic()
    时间表 = vars(机器人).setdefault("_阶段警告时间", {})
    if 现在 - 时间表.get(阶段, -float("inf")) < 60:
        return
    时间表[阶段] = 现在
    消息 = f"{阶段}失败（{type(错误).__name__}）"
    try:
        机器人.记录日志(消息, 60, "警告")
    except Exception:
        print(消息)


def 结束会话(机器人, 上下文):
    def 尝试(阶段, 动作):
        try:
            动作()
        except Exception as 错误:
            报告失败(机器人, 阶段, 错误)

    def 释放防休眠():
        控制器 = 机器人._获取防休眠控制器()
        try:
            控制器.允许休眠()
        finally:
            解绑 = getattr(控制器, "解除绑定线程", None)
            if callable(解绑):
                解绑()

    单独 = getattr(机器人, "_只识别", False)
    示范 = getattr(机器人, "_只看", False)
    if 单独:
        机器人.停止原因 = 机器人.识别结束原因
    elif 示范:
        机器人.停止原因 = 机器人.示范结束原因
    elif not 机器人.停止原因:
        机器人.停止原因 = "任务流程提前结束，请查看最后日志"
    机器人.停止事件.set()
    try:
        尝试("解除防休眠", 释放防休眠)
        if not (单独 or 示范):
            尝试("异常留证", lambda: 机器人._异常退出留证(上下文))
        if 上下文 is not None:
            尝试("释放识别模型", lambda: 上下文.释放识别模型())
        屏幕 = getattr(上下文, "op", None) or getattr(机器人, "op", None)
        if 屏幕 is not None:
            尝试("释放屏幕", lambda: 屏幕.安全清理())
    finally:
        机器人._当前上下文 = None


def 绑定会话(机器人, 上下文):
    """只有未暂停、未停止的会话才保持唤醒；解除绑定统一由结束会话负责。"""
    防休眠 = 机器人._获取防休眠控制器()
    绑定 = getattr(防休眠, "绑定线程", None)
    if callable(绑定):
        绑定()
    上下文._防休眠控制器 = 防休眠
    继续事件 = getattr(机器人, "继续事件", None)
    停止事件 = getattr(机器人, "停止事件", None)
    if (继续事件 is None or 继续事件.is_set()) and not (
        停止事件 is not None and 停止事件.is_set()
    ):
        防休眠.保持唤醒()
    return 继续事件


def 安排满仓等待(上下文, 本轮执行数, 最短满仓剩余秒):
    if 本轮执行数 or 最短满仓剩余秒 is None:
        return
    等待秒 = min(1800.0, max(60.0, float(最短满仓剩余秒)))
    上下文.任务计划等待秒 = max(等待秒, float(getattr(上下文, "任务计划等待秒", 0.0) or 0.0))
    上下文._任务计划等待原因 = "满仓冷却等待下一轮"


def 窗口内记录(原记录, 现在, 窗口秒):
    """使用调用方的单调时钟，跳过旧档中损坏的时间戳。"""
    记录 = []
    if isinstance(原记录, (list, tuple)):
        for 时间点 in 原记录:
            try:
                时间点 = float(时间点)
            except (TypeError, ValueError):
                continue
            if 现在 - 时间点 < 窗口秒:
                记录.append(时间点)
    return 记录
