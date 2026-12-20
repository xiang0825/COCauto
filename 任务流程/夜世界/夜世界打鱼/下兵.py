from 工具包.异常记录 import 记录当前异常
from 模块 import 性能计数器 as _性能
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.夜世界.夜世界打鱼.夜世界基础任务类 import 夜世界基础任务
import random
import threading
import time

def 停止并等待英雄技能线程(上下文, 超时秒: float = 2.0) -> bool:
    """通知后台英雄技能线程退出，并最多等待超时秒确认干净结束。"""
    标志 = getattr(上下文, "英雄技能标志", None)
    if 标志 is not None:
        标志.set()
        try:
            delattr(上下文, "英雄技能标志")
        except AttributeError:
            pass
    线程 = getattr(上下文, "英雄技能线程", None)
    已结束 = True
    if 线程 is not None and 线程 is not threading.current_thread():
        try:
            if 线程.is_alive():
                线程.join(timeout=float(超时秒))
            已结束 = not 线程.is_alive()
        except Exception:
            记录当前异常()
            已结束 = False
    if 线程 is not None and 已结束:
        try:
            delattr(上下文, "英雄技能线程")
        except AttributeError:
            pass
    # 超时仍存活时保留线程引用，让调用方能继续等待；绝不能误报已经
    # 清理完毕后再启动第二个技能线程或绕过输入护栏。
    return 已结束


class 下兵(夜世界基础任务):
    # 夜世界新版兵栏常规 6 格兵营槽位（按 800×600 逻辑画布排列，含第 2 格 214），不把左侧英雄槽误当兵种。
    兵种槽位 = ((150, 520), (214, 520), (278, 520), (340, 520), (402, 520), (465, 520))
    # 批量路径在彩色兵卡识别回退时覆盖全部 6 个常规兵营槽（含第 2 格）；
    # 第二场回退时优先覆盖第 7/8 格援军槽，避免漏掉援军。
    批量固定兵种槽位 = ((152, 520), (214, 520), (278, 520), (341, 520), (404, 520), (468, 520))
    第二场固定兵种槽位 = (
        (531, 520), (592, 520),
        (152, 520), (214, 520), (278, 520), (341, 520), (404, 520), (468, 520),
    )
    # 这些点位位于基地外沿，避开兵栏、放弃按钮和基地内部；每个槽位
    # 只执行有限批次，防止旧模板失配时随机点击拖满整场战斗。
    可下兵点 = ((45, 250), (400, 80), (755, 250), (45, 500), (755, 500))

    # 新版兵栏 8~9 张兵卡卡面中部（800×600 逻辑画布：6 常规 + 2 援军 + 高本扩展槽）。
    # 第二场只有第一场未用完的兵卡和第 7/8 格援军是彩色可选，其余灰色；
    # 空槽无紫色顶部标签且纹理平坦，不会误报。y=520 远离卡底 y≈560~585 的绿色换兵箭头。
    第二场兵卡中心 = (152, 214, 278, 341, 404, 468, 531, 592, 654)
    第二场兵卡y = 520
    第二场彩色饱和度阈值 = 55.0
    兵卡最小纹理标准差 = 15.0

    停止并等待英雄技能线程 = staticmethod(停止并等待英雄技能线程)

    # ── 高速批量下兵（rc169 F2）────────────────────────────────────
    # 旧路径每格固定逐点 12 次、按 5 个边缘点轮换，每次点击都要两次护栏 +
    # 一次 adb input，整场 2–3 分钟才放完 3 格、英雄最后才下。批量路径：
    # 一次 adb shell 发一批 input tap（鼠标.连续点击多点，批前经输入护栏
    # 确认战斗帧），每批后用新帧复核页面并检查兵卡是否变灰，变灰立刻跳下
    # 一格；同一格集中在同一方向投放，英雄随第一格下场。
    英雄槽位 = (80, 520)
    批量下兵每批点数 = 6
    批量下兵每槽最多批次 = 4
    批量下兵补下最多批次 = 2
    批量下兵清仓最多轮次 = 3
    英雄下场最多重试方向数 = 4
    清仓过渡帧重试次数 = 2
    批量下兵批后等待毫秒 = 250
    兵卡判定横向容差 = 10
    # 每个边缘方向的 3 个相邻落点（沿边缘切向小幅展开，仍在基地外沿）。
    方向落点偏移 = {
        0: ((0, -18), (0, 0), (0, 18)),     # 左 (45,250)
        1: ((-24, 0), (0, 0), (24, 0)),     # 上 (400,80)
        2: ((0, -18), (0, 0), (0, 18)),     # 右 (755,250)
        3: ((0, -14), (0, 0), (14, 8)),     # 左下 (45,500)
        4: ((0, -14), (0, 0), (-14, 8)),    # 右下 (755,500)
    }
    战斗已结束页面 = frozenset({
        "战斗结算", "战斗星级奖励", "主世界主页", "夜世界主页",
    })

    def __init__(self ,上下文: '任务上下文', 第二场: bool = False):
        super().__init__(上下文)
        self.第二场 = bool(第二场)


    def 执行(self) -> bool:

        try:
            self.上下文._战斗中 = True
            self._战斗结算已确认 = False
            self._英雄已随首槽下场 = False
            # 新的一段战斗：重置“本场已见结算页”的强战斗帧复核状态，
            # 避免第一场的结算记录拖慢第二场下兵。
            重置复核 = getattr(self.上下文, "_重置结算后战斗复核状态", None)
            if callable(重置复核):
                重置复核()
            if not getattr(self, "第二场", False):
                self._重置夜世界本场投放记录()
            # rc182：本场是否真的打到第二段，作为结算两段星数折算的证据。
            self.上下文._夜世界本场已进入第二场 = bool(getattr(self, "第二场", False))
            self.上下文.脚本延时(random.randint(300, 600))
            if not self._等待真实战斗画面():
                if self._战斗结算已确认:
                    # 战斗在下兵前已结束（结算页/已回主页）：交给回营流程，
                    # 不把已结束的战斗记成下兵失败。
                    self.上下文.置脚本状态(
                        "夜世界战斗在下兵前已结束，跳过下兵并交给回营流程"
                    )
                    return True
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态(
                    "夜世界战斗仍在过渡或已结束，禁止向非战斗画面下兵"
                )
                return False
            if not self.执行下兵操作():
                # 战斗可能恰好在“选择下一兵槽”之前结束。输入护栏会
                # 正确拒绝该次点击，但这不是下兵失败；应交给后面的
                # 回营任务处理结算页，不能把已完成战斗留在结算画面。
                if self._战斗结算已确认:
                    self.上下文.置脚本状态(
                        "夜世界战斗已在兵槽切换前结束，停止继续下兵并交给回营流程"
                    )
                    return True
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态(
                    "夜世界未确认完成下兵，停止后续英雄/技能点击"
                )
                return False

            if self._当前已是结算页():
                self._战斗结算已确认 = True
                self.上下文.置脚本状态(
                    "夜世界兵种批次完成后已确认结算页，跳过英雄/技能点击并交给回营流程"
                )
                return True

            if not getattr(self, "_英雄已随首槽下场", False):
                # 选择英雄
                if self.上下文.点击(80, 520) is False:
                    self.上下文.页面恢复失败 = True
                    self.上下文.置脚本状态("夜世界英雄槽点击未确认成功，停止本场操作")
                    return False

                # 出英雄
                点击序列 = [
                    (55, 299),
                    (408, 119),
                    (640, 232)
                ]
                random.shuffle(点击序列)
                for 坐标 in 点击序列:
                    x, y = 坐标
                    if self.上下文.点击(x, y) is False:
                        self.上下文.页面恢复失败 = True
                        self.上下文.置脚本状态("夜世界英雄下兵点击未确认成功，停止本场操作")
                        return False
                    self.上下文.脚本延时(random.randint(100, 300))
                self._记录英雄已下场()

            # 选定本场夜世界技能自学习策略（交战后再放兵种主动技 + 英雄充能目标学习）
            夜技能参数 = {
                "策略": "交战3秒_满格3级",
                "兵种技能延迟秒": 3.0,
                "兵种技能间隔秒": 0.35,
                "英雄充能目标等级": 3,
                "英雄兜底等待秒": 18.0,
            }
            try:
                from 模块.学习 import 技能学习

                选中夜技 = 技能学习.选择本场策略(getattr(self.上下文, "数据库", None), "夜世界")
                夜技能参数 = 技能学习.计算夜世界技能参数(str(选中夜技.get("策略") or "交战3秒_满格3级"))
                self.上下文._夜世界技能学习策略 = 夜技能参数["策略"]
                self.上下文._夜世界技能参数 = 夜技能参数
                self.上下文.置脚本状态(f"[技能学习] {选中夜技.get('原因', '')}")
            except Exception:
                记录当前异常()
                self.上下文._夜世界技能学习策略 = 夜技能参数["策略"]
                self.上下文._夜世界技能参数 = 夜技能参数

            # 把英雄技能提取到后台循环执行
            self.上下文.置脚本状态("后台循环释放英雄技能")
            self.启动后台放英雄技能()

            # 兵种落地后先等部队接触防御建筑再放主动技能（如飞龙宝宝喷火、皮卡过载、女巫蝙蝠等），避免在空草地浪费技能
            延迟毫秒 = int(max(0.0, float(夜技能参数.get("兵种技能延迟秒", 3.0))) * 1000)
            if 延迟毫秒 > 0 and not getattr(self.上下文, "_战斗结束已确认", False):
                self._保活心跳("夜世界等待部队交战后释放兵种技能")
                self.上下文.脚本延时(延迟毫秒)

            间隔毫秒 = max(80, int(float(夜技能参数.get("兵种技能间隔秒", 0.35)) * 1000))
            技能次数 = 0
            while self.尝试点击放兵种技能():
                技能次数 += 1
                self._保活心跳(f"夜世界释放兵种技能({技能次数})")
                self.上下文.脚本延时(random.randint(间隔毫秒, 间隔毫秒 + 180))
                self.上下文.置脚本状态(f"放兵种技能（第{技能次数}次，策略={夜技能参数['策略']}）")
                if 技能次数 >= 40:
                    raise RuntimeError(f"一直在放兵种技能,超过{技能次数}次")

            self.上下文.置脚本状态("兵种技能已放完，等待战斗结束", 3 * 60)
            return True

        except Exception as e:
            记录当前异常()
            self.异常处理(e)
            return False

    def _保活心跳(self, 说明: str) -> None:
        保活 = getattr(self.上下文, "保活心跳", None)
        if callable(保活):
            保活(说明)

    def _等待真实战斗画面(self, 超时秒: float = 20.0, 静默: bool = False) -> bool:
        """等待战斗过渡结束，避免把过渡页误当成可下兵画面。"""
        识别 = getattr(self.上下文, "识别点击画面", None)
        if not callable(识别):
            # 旧测试替身没有页面识别接口；真实运行时由基础上下文提供。
            return True
        截止时间 = time.monotonic() + float(超时秒)
        收起次数 = 0
        while time.monotonic() < 截止时间:
            if getattr(self.上下文, "停止事件", None) is not None and self.上下文.停止事件.is_set():
                return False
            self._保活心跳("等待夜世界战斗画面确认")
            try:
                结果 = 识别(强制=True)
            except TypeError:
                结果 = 识别()
            页面 = str(getattr(结果, "页面", "") or "") if 结果 is not None else ""
            if 页面 == "战斗中":
                if not 静默:
                    self.上下文.置脚本状态("夜世界战斗过渡完成，允许开始下兵")
                return True
            if 页面 == "更换部队弹窗":
                # 弹层遮住“结束战斗”按钮，页面永远等不到“战斗中”；
                # 只收起弹层（点弹层外来源兵卡），再用新帧确认战斗页。
                收起次数 += 1
                if 收起次数 > 2 or not self._收起更换部队弹窗():
                    self.上下文.置脚本状态(
                        "下兵前更换部队弹窗未能收起，禁止向弹层下兵"
                    )
                    return False
                continue
            if 页面 in {"断线弹窗", "战斗结算", "系统维护"}:
                if 页面 == "战斗结算":
                    self._战斗结算已确认 = True
                return False
            if 页面 in {"主世界主页", "夜世界主页"}:
                # 战斗模式下识别到主页：本场已结束（rc169 02:13）。
                self._战斗结算已确认 = True
                return False
            self.上下文.脚本延时(250)
        return False

    def _最近页面可短暂重试(self) -> bool:
        """仅在点击被单帧/短暂战斗过渡抖动拒绝时允许有限等待后重试。"""
        最近 = getattr(self.上下文, "_最近点击页面结果", None)
        if 最近 is None:
            return False
        页面 = str(getattr(最近, "页面", "") or "")
        if 页面 == "战斗中":
            return True
        if 页面 != "战斗过渡":
            return False
        依据 = tuple(getattr(最近, "依据", ()) or ())
        if any("奖励选择候选" in str(项) for 项 in 依据):
            return False
        return True

    def _点击并在短暂过渡后重试(
        self,
        x: int,
        y: int,
        延时: int = 80,
        *,
        是否精确点击: bool = True,
        剩余过渡重试: list[int],
    ) -> bool:
        """执行战斗点击；遇到偶发战斗过渡抖动时等待复核战斗页后再重试。"""
        if self.上下文.点击(x, y, 延时, 是否精确点击=是否精确点击) is not False:
            return True
        while 剩余过渡重试[0] > 0:
            if getattr(self.上下文, "停止事件", None) is not None and self.上下文.停止事件.is_set():
                return False
            if self._当前已是结算页():
                self._战斗结算已确认 = True
                return False
            if self._当前是更换部队弹窗():
                if self._收起更换部队弹窗():
                    if self.上下文.点击(x, y, 延时, 是否精确点击=是否精确点击) is not False:
                        return True
                return False
            if not self._最近页面可短暂重试():
                return False
            剩余过渡重试[0] -= 1
            self.上下文.置脚本状态(
                f"夜世界下兵遇短暂战斗过渡抖动，复核战斗画面后重试（{x},{y}）"
            )
            self.上下文.脚本延时(250)
            if not self._等待真实战斗画面(超时秒=2.5, 静默=True):
                return False
            if self.上下文.点击(x, y, 延时, 是否精确点击=是否精确点击) is not False:
                return True
        return False

    def 执行下兵操作(self) -> bool:
        # 旧版依赖“请选择其它兵种”模板作为结束条件。测试服更新后该
        # 模板可能永远不出现，导致程序在战斗中随机点击几十秒。改为
        # 固定少量安全槽位和边缘点，点击是否被战斗护栏接受作为反馈。
        if self._可批量下兵():
            return self._批量下兵操作()
        总成功点击 = 0
        有效槽位 = 0
        剩余过渡重试 = [6]
        槽位列表 = self.兵种槽位
        if getattr(self, "第二场", False):
            可用兵卡 = self._第二场可用兵卡()
            if 可用兵卡:
                槽位列表 = 可用兵卡
                self.上下文.置脚本状态(
                    "夜世界第二场识别到可用彩色兵卡："
                    + "、".join(f"{x},{y}" for x, y in 可用兵卡)
                )
            else:
                self.上下文.置脚本状态(
                    "夜世界第二场未识别到彩色兵卡，按固定兵槽下兵"
                )
        for 槽位, (槽位x, 槽位y) in enumerate(槽位列表, start=1):
            if getattr(self.上下文, "停止事件", None) is not None and self.上下文.停止事件.is_set():
                return False
            self._保活心跳(f"夜世界下兵第{槽位}格")
            选中 = self._点击并在短暂过渡后重试(
                槽位x, 槽位y, 80, 是否精确点击=True, 剩余过渡重试=剩余过渡重试
            )
            if not 选中 and not self._战斗结算已确认 and self._当前是更换部队弹窗():
                # 换兵弹层挡住了兵栏/战场：只收起一次再重试本槽。
                if self._收起更换部队弹窗():
                    选中 = self.上下文.点击(槽位x, 槽位y, 80, 是否精确点击=True) is not False
            if not 选中:
                if self._战斗结算已确认 or self._当前已是结算页():
                    self._战斗结算已确认 = True
                    self.上下文.置脚本状态(
                        "选择下一兵槽时已确认战斗结算，停止兵槽循环"
                    )
                self.上下文.置脚本状态("夜世界兵槽选择被拒绝，中止本次下兵及后续英雄操作")
                return False
            本槽成功 = 0
            for 重复次数 in range(12):
                if getattr(self.上下文, "停止事件", None) is not None and self.上下文.停止事件.is_set():
                    return False
                self._保活心跳(f"夜世界下兵第{槽位}格({重复次数 + 1}/12)")
                点位 = self.可下兵点[重复次数 % len(self.可下兵点)]
                if not self._点击并在短暂过渡后重试(
                    *点位, 80, 是否精确点击=True, 剩余过渡重试=剩余过渡重试
                ):
                    if self._战斗结算已确认 or self._当前已是结算页():
                        self._战斗结算已确认 = True
                        self.上下文.置脚本状态(
                            "下兵点输入时已确认战斗结算，停止本槽及后续兵槽"
                        )
                    self.上下文.置脚本状态("夜世界下兵中途输入被拒绝，中止本次下兵及后续英雄操作")
                    return False
                本槽成功 += 1
            if 本槽成功:
                有效槽位 += 1
                总成功点击 += 本槽成功
                self._累计夜世界投放(本槽成功, 已用完=False)
                self.上下文.置脚本状态(
                    f"夜世界第{槽位}格完成边缘下兵{本槽成功}次"
                )
            if 本槽成功 == 0:
                break

        if 总成功点击:
            self.上下文.置脚本状态(
                f"夜世界已完成有限批次下兵：{有效槽位}个兵种槽，共{总成功点击}次；"
                "不再依赖旧版请选择其它兵种模板"
            )
            return True
        return False

    # ── 高速批量下兵实现 ──────────────────────────────────────────
    def _可批量下兵(self) -> bool:
        鼠标 = getattr(self.上下文, "鼠标", None)
        if 鼠标 is None or not callable(getattr(鼠标, "连续点击多点", None)):
            return False
        if not callable(getattr(self.上下文, "识别点击画面", None)):
            return False
        设置 = getattr(self.上下文, "设置", None)
        return bool(getattr(设置, "是否启用高速下兵", True))

    def _批量下兵间隔毫秒(self) -> int:
        设置 = getattr(self.上下文, "设置", None)
        try:
            间隔 = int(getattr(设置, "下兵间隔毫秒", 40) or 40)
        except (TypeError, ValueError):
            间隔 = 40
        # 与主世界批量下兵一致：多点输入至少 40ms，防止模拟器丢触控。
        return max(40, min(80, 间隔))

    def _方向落点(self, 方向序号: int) -> list:
        基点x, 基点y = self.可下兵点[方向序号 % len(self.可下兵点)]
        偏移组 = self.方向落点偏移.get(方向序号 % len(self.可下兵点), ((0, 0),))
        return [
            (max(5, min(795, 基点x + dx)), max(60, min(475, 基点y + dy)))
            for dx, dy in 偏移组
        ]

    兵卡头部区域y = (499, 510)
    兵卡选中弹起头部区域y = (488, 500)
    兵卡绿色血条区域y = (498, 512)
    兵卡头部紫色最低占比 = 0.50
    兵卡头部绿色血条最低占比 = 0.25
    英雄已下场血条区域y = (474, 486)
    英雄未下场血条区域y = (495, 506)
    # 夜世界 2.0 英雄卡未下场时卡顶约在 y≈491~495，卡上方 y=487..489 是兵栏
    # 深色底；下场后卡面整体上抬约 25px，这几行被卡面内容覆盖。实机：
    # 未下场 0.86~1.00 暗，已下场 ≤0.18 暗（night_下兵_20261209_000953 等）。
    英雄未上抬暗带y = (487, 490)
    英雄未上抬暗带最低占比 = 0.70

    @classmethod
    def _兵卡头部为绿色血条(cls, hsv, 卡中心x: int) -> bool:
        """已下场存活兵种顶部 y=498..512 为绿色血条，不得误判为未用完。"""
        import numpy as np

        上, 下 = cls.兵卡绿色血条区域y
        区域 = hsv[上:下, max(0, int(卡中心x) - 12):int(卡中心x) + 16]
        if 区域.size == 0:
            return False
        绿色 = (
            (区域[:, :, 0] >= 35)
            & (区域[:, :, 0] <= 85)
            & (区域[:, :, 1] >= 100)
            & (区域[:, :, 2] >= 80)
        )
        return float(np.mean(绿色)) >= cls.兵卡头部绿色血条最低占比

    @classmethod
    def _兵卡头部为紫色(cls, hsv, 卡中心x: int) -> bool:
        """兵卡顶部标签：紫色=可用（兼容选中向上弹起）；绿色血条或灰色=已用。"""
        import numpy as np

        if cls._兵卡头部为绿色血条(hsv, 卡中心x):
            return False

        for 上, 下 in (cls.兵卡头部区域y, cls.兵卡选中弹起头部区域y):
            区域 = hsv[上:下, max(0, int(卡中心x) - 6):int(卡中心x) + 22]
            if 区域.size == 0:
                continue
            紫色 = (
                (区域[:, :, 0] >= 125)
                & (区域[:, :, 0] <= 165)
                & (区域[:, :, 1] >= 100)
            )
            if float(np.mean(紫色)) >= cls.兵卡头部紫色最低占比:
                return True
        return False

    @classmethod
    def _兵卡为存活待重下(cls, hsv, 卡中心x: int) -> bool:
        """第二场：第一场活下来、要重新放的兵（深蓝顶条+小血条，蓝底卡面）。

        这种卡没有紫色标签，血条又是绿/黄色，旧逻辑当成“已下场”，实机
        2026-12-12 连续 5 场第二场都有皮卡整场没放。已下场的卡顶条是黑色、
        卡面灰底；阵亡卡全灰；空槽没有亮蓝卡面。
        """
        import numpy as np

        x = int(卡中心x)

        def 蓝色占比(区域, 最低亮度):
            if 区域.size == 0:
                return 0.0
            return float(np.mean(
                (区域[:, :, 0] >= 100) & (区域[:, :, 0] <= 120)
                & (区域[:, :, 1] >= 120) & (区域[:, :, 2] >= 最低亮度)
            ))

        return (
            蓝色占比(hsv[494:500, x + 2:x + 22], 40) >= 0.60
            and 蓝色占比(hsv[538:550, max(0, x - 26):max(0, x - 22)], 170) >= 0.60
        )

    @classmethod
    def _兵卡为蓝底未下场(cls, hsv, 卡中心x: int) -> bool:
        """无主动技能（无紫色顶条）的普通夜世界兵卡（如狂暴野蛮人/隐秘弓箭手/异变亡灵）。

        实机 2026-12-14（alt16 夜本 5）：此类兵卡未下场时卡面上部为亮蓝色
        （H∈[98,122], S≥110, V≥155，占比 0.68~0.92），顶部无绿色血条；
        已下场存活时顶条变黑且 y=472..488 出现绿血条；阵亡后全灰；空槽低亮平坦。
        """
        import numpy as np

        x = int(卡中心x)
        x1, x2 = max(0, x - 22), x + 22
        绿区 = hsv[472:488, x1:x2]
        if 绿区.size:
            绿比 = float(np.mean(
                (绿区[:, :, 0] >= 35) & (绿区[:, :, 0] <= 78)
                & (绿区[:, :, 1] >= 100) & (绿区[:, :, 2] >= 90)
            ))
            if 绿比 >= 0.20:
                return False

        def 亮蓝占比(上: int, 下: int) -> float:
            区 = hsv[上:下, x1:x2]
            if 区.size == 0:
                return 0.0
            return float(np.mean(
                (区[:, :, 0] >= 98) & (区[:, :, 0] <= 122)
                & (区[:, :, 1] >= 110) & (区[:, :, 2] >= 155)
            ))

        # 常规位置与选中弹起位置均检查，防止当前默认选中的蓝底卡或宽头像兵卡被漏掉
        return (
            (亮蓝占比(488, 502) >= 0.35 and 亮蓝占比(502, 516) >= 0.35)
            or (亮蓝占比(478, 492) >= 0.35 and 亮蓝占比(492, 506) >= 0.35)
        )

    @classmethod
    def _兵卡可投放(cls, hsv, 卡中心x: int) -> bool:
        """全新的兵（紫色技能条或蓝底被动兵卡）或第一场存活、待重新投放的兵。"""
        return (
            cls._兵卡头部为紫色(hsv, 卡中心x)
            or cls._兵卡为存活待重下(hsv, 卡中心x)
            or cls._兵卡为蓝底未下场(hsv, 卡中心x)
        )

    @classmethod
    def _英雄仍未下场(cls, 图像) -> bool:
        """基于新帧判断左侧英雄槽(x≈80)是否仍未下场。

        实机特征：
        - 已阵亡：卡面灰色（低饱和度）。
        - 已下场存活：卡面变高，绿色血条上移至 y=474..486。
        - 未下场可用：卡面彩色且有头像纹理、y=474..486 无高位绿血条，且顶部有
          y=495..506 未下场低位绿血条（第二场）；夜世界 2.0 第一场英雄卡没有
          紫色顶条，改看卡面未上抬（卡上方 y=487..489 仍为兵栏深色底）。
        """
        try:
            import cv2
            import numpy as np

            if 图像 is None or getattr(图像, "ndim", 0) != 3:
                return False
            if 图像.shape[:2] != (600, 800):
                图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
            hsv = cv2.cvtColor(图像, cv2.COLOR_BGR2HSV)
            灰度 = cv2.cvtColor(图像, cv2.COLOR_BGR2GRAY)
            x = int(cls.英雄槽位[0])
            卡面饱和度 = hsv[510:555, max(0, x - 20):x + 20, 1]
            卡面纹理 = 灰度[510:555, max(0, x - 20):x + 20]
            if (
                卡面饱和度.size == 0
                or float(np.mean(卡面饱和度)) < 45.0
                or float(np.std(卡面纹理)) < cls.兵卡最小纹理标准差
            ):
                return False
            # 已下场存活英雄顶部出现高位绿色血条（y=474..486）。
            上高, 下高 = cls.英雄已下场血条区域y
            高位区域 = hsv[上高:下高, max(0, x - 18):x + 18]
            if 高位区域.size:
                高位绿 = (
                    (高位区域[:, :, 0] >= 35)
                    & (高位区域[:, :, 0] <= 85)
                    & (高位区域[:, :, 1] >= 100)
                    & (高位区域[:, :, 2] >= 80)
                )
                if float(np.mean(高位绿)) >= 0.25:
                    return False
            # 未下场特征：第一场顶部紫色标签，或第二场低位血条（y=495..506）。
            上低, 下低 = cls.英雄未下场血条区域y
            低位区域 = hsv[上低:下低, max(0, x - 18):x + 18]
            if 低位区域.size:
                低位绿 = (
                    (低位区域[:, :, 0] >= 35)
                    & (低位区域[:, :, 0] <= 85)
                    & (低位区域[:, :, 1] >= 100)
                    & (低位区域[:, :, 2] >= 80)
                )
                if float(np.mean(低位绿)) >= 0.25:
                    return True
            暗上, 暗下 = cls.英雄未上抬暗带y
            暗带 = hsv[暗上:暗下, max(0, x - 22):x + 22, 2]
            if 暗带.size and float(np.mean(暗带 < 70)) >= cls.英雄未上抬暗带最低占比:
                return True
            for 上, 下 in (cls.兵卡头部区域y, cls.兵卡选中弹起头部区域y):
                紫区 = hsv[上:下, max(0, x - 18):x + 18]
                if 紫区.size:
                    紫 = (
                        (紫区[:, :, 0] >= 125)
                        & (紫区[:, :, 0] <= 165)
                        & (紫区[:, :, 1] >= 100)
                    )
                    if float(np.mean(紫)) >= 0.30:
                        return True
            return False
        except Exception:
            记录当前异常()
            return False

    def _兵卡仍可用(self, 图像, 槽位x: int) -> bool:
        """新帧上该兵卡是否仍可用（紫色标签，或第一场存活待重下）。"""
        try:
            import cv2

            if 图像.shape[:2] != (600, 800):
                图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
            hsv = cv2.cvtColor(图像, cv2.COLOR_BGR2HSV)
            卡中心 = min(self.第二场兵卡中心, key=lambda x: abs(x - int(槽位x)))
            if abs(卡中心 - int(槽位x)) > self.兵卡判定横向容差:
                return True
            return self._兵卡可投放(hsv, 卡中心)
        except Exception:
            记录当前异常()
            return True

    def _强制刷新护栏截图(self) -> bool:
        获取图像 = getattr(getattr(self.上下文, "op", None), "获取屏幕图像cv", None)
        if not callable(获取图像):
            return False
        try:
            try:
                新帧 = 获取图像(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                新帧 = 获取图像(0, 0, 800, 600)
        except Exception:
            记录当前异常()
            return False
        if 新帧 is None:
            return False
        self.上下文._点击识别截图 = 新帧
        self.上下文._点击识别截图时间 = time.monotonic()
        return True

    def _批后复核(self):
        """批次发送后用新帧识别页面。返回 (仍在战斗, 新帧)。

        rc170 实机：战斗中 识别点击画面(强制=True) 不会强制刷新 ADB 截图
        （战斗截图节流），拿到的是批次前的旧帧，兵卡永远显示为彩色，每格
        都打满批次上限。这里显式强制抓一张新帧写入护栏缓存，页面识别
        与兵卡变灰判定都基于这张批后新帧。
        """
        识别 = getattr(self.上下文, "识别点击画面", None)
        已刷新 = self._强制刷新护栏截图()
        try:
            if 已刷新:
                # 新帧已写入护栏缓存（0.75 秒窗口内），非强制识别直接复用它。
                结果 = 识别()
            else:
                try:
                    结果 = 识别(强制=True)
                except TypeError:
                    结果 = 识别()
        except Exception:
            记录当前异常()
            return False, None
        页面 = str(getattr(结果, "页面", "") or "") if 结果 is not None else ""
        if 页面 in self.战斗已结束页面:
            self._战斗结算已确认 = True
            return False, None
        if 页面 != "战斗中":
            # 过渡/未知帧：不判结束，但这一帧不作为“兵卡已灰”的证据。
            return True, None
        return True, getattr(self.上下文, "_点击识别截图", None)

    def _发送下兵批次(self, 点组: list, 剩余过渡重试: list) -> bool:
        鼠标 = self.上下文.鼠标
        while True:
            try:
                成功 = bool(鼠标.连续点击多点(
                    list(点组),
                    间隔毫秒=self._批量下兵间隔毫秒(),
                    是否精确点击=True,
                ))
            except Exception as 异常:
                self.上下文.置脚本状态(
                    f"夜世界批量下兵接口异常：{type(异常).__name__}"
                )
                成功 = False
            if 成功:
                return True
            # 输入护栏拒绝了这一批（当前帧不是确认的战斗帧）。
            if self._当前已是结算页():
                self._战斗结算已确认 = True
                return False
            if 剩余过渡重试[0] <= 0 or not self._最近页面可短暂重试():
                return False
            剩余过渡重试[0] -= 1
            self.上下文.脚本延时(250)
            if not self._等待真实战斗画面(超时秒=2.5, 静默=True):
                return False

    def _获取方向统计(self) -> dict[int, dict[str, int]]:
        统计 = getattr(self.上下文, "_夜世界下兵方向统计", None)
        if not isinstance(统计, dict):
            统计 = {}
            self.上下文._夜世界下兵方向统计 = 统计
        return 统计

    def _记录方向投放结果(self, 方向序号: int, 成功: bool) -> None:
        """记录夜世界各方向投放尝试与成功次数，供清仓补下与英雄投放排序。"""
        总数 = len(self.可下兵点)
        if 总数 <= 0:
            return
        idx = int(方向序号) % 总数
        统计 = self._获取方向统计()
        项 = 统计.get(idx)
        if not isinstance(项, dict):
            项 = {"尝试": 0, "成功": 0}
            统计[idx] = 项
        项["尝试"] = int(项.get("尝试", 0) or 0) + 1
        if 成功:
            项["成功"] = int(项.get("成功", 0) or 0) + 1
            self.上下文._夜世界最近成功方向 = idx

    def _方向成功率(self, 方向序号: int) -> float:
        """带平滑的方向成功率，未尝试方向默认 0.5，已确认高成功率方向排前。"""
        总数 = len(self.可下兵点)
        if 总数 <= 0:
            return 0.5
        idx = int(方向序号) % 总数
        项 = self._获取方向统计().get(idx)
        if not isinstance(项, dict):
            return 0.5
        尝试 = max(0, int(项.get("尝试", 0) or 0))
        成功 = max(0, int(项.get("成功", 0) or 0))
        return (成功 + 1.0) / (尝试 + 2.0)

    def _排序清仓方向(self, 首选方向: int | None = None) -> list[int]:
        """按本场已确认方向 > 近期成功方向 > 历史成功率降序排列所有方向（保留全部换向兜底）。"""
        总数 = len(self.可下兵点)
        if 总数 <= 0:
            return []
        最近成功 = getattr(self.上下文, "_夜世界最近成功方向", None)
        首选规范 = int(首选方向) % 总数 if 首选方向 is not None else None
        最近规范 = int(最近成功) % 总数 if isinstance(最近成功, int) else None

        def _排序键(idx: int):
            return (
                0 if idx == 首选规范 else 1,
                0 if idx == 最近规范 else 1,
                -self._方向成功率(idx),
                idx,
            )

        return sorted(range(总数), key=_排序键)

    def _记录本次下兵耗时(self, 起始单调时间: float) -> None:
        try:
            耗时 = max(0.0, float(time.monotonic() - 起始单调时间))
            _性能.记录("下兵", 耗时 * 1000.0)
            列表 = getattr(self.上下文, "_会话下兵耗时列表", None)
            if not isinstance(列表, list):
                列表 = []
                self.上下文._会话下兵耗时列表 = 列表
            列表.append(round(耗时, 2))
            if len(列表) > 200:
                del 列表[:-200]
        except Exception:
            记录当前异常()

    def _首槽起始方向(self) -> int:
        """第 1 格起始方向：有本会话方向统计时取成功率最高方向，否则随机。"""
        统计 = getattr(self.上下文, "_夜世界下兵方向统计", None)
        最近成功 = getattr(self.上下文, "_夜世界最近成功方向", None)
        if (isinstance(统计, dict) and 统计) or isinstance(最近成功, int):
            排序 = self._排序清仓方向()
            if 排序:
                return 排序[0]
        return random.randrange(len(self.可下兵点))

    def _下一个投放方向(self, 当前方向: int) -> int:
        """按方向成功率排序取当前方向之后的下一个方向（循环）。"""
        总数 = len(self.可下兵点)
        排序 = self._排序清仓方向()
        if not 排序:
            return (int(当前方向) + 1) % 总数
        当前 = int(当前方向) % 总数
        if 当前 not in 排序:
            return 排序[0]
        return 排序[(排序.index(当前) + 1) % len(排序)]

    def _英雄随首槽下场(self, 方向序号: int, 剩余过渡重试: list) -> bool:
        英雄x, 英雄y = self.英雄槽位
        候选方向 = self._排序清仓方向(首选方向=方向序号)
        首方向 = 候选方向[0] if 候选方向 else (int(方向序号) % len(self.可下兵点))
        if not self._点击并在短暂过渡后重试(
            英雄x, 英雄y, 80, 是否精确点击=True, 剩余过渡重试=剩余过渡重试
        ):
            return False
        落点 = self._方向落点(首方向)[1]
        if not self._点击并在短暂过渡后重试(
            *落点, 80, 是否精确点击=True, 剩余过渡重试=剩余过渡重试
        ):
            return False

        # 若上下文支持强刷截图，用最新鲜截图复核英雄是否真正下场；
        # 避免单点落在红区或丢点击后误标“英雄已下场”。
        支持强刷 = callable(getattr(getattr(self.上下文, "op", None), "获取屏幕图像cv", None))
        已确认下场 = True
        if 支持强刷:
            self.上下文.脚本延时(min(200, self.批量下兵批后等待毫秒))
            仍在战斗, 新帧 = self._批后复核()
            if not 仍在战斗:
                return False
            if 新帧 is not None and self._英雄仍未下场(新帧):
                self._记录方向投放结果(首方向, False)
                已确认下场 = False
                最大重试 = max(1, int(getattr(self, "英雄下场最多重试方向数", 4)))
                备选列表 = [d for d in 候选方向[1:]] or [
                    (首方向 + i) % len(self.可下兵点) for i in range(1, 最大重试 + 1)
                ]
                for 偏移, 备选方向 in enumerate(备选列表[:最大重试], start=1):
                    if getattr(self.上下文, "停止事件", None) is not None and self.上下文.停止事件.is_set():
                        return False
                    self._保活心跳(f"夜世界英雄换向补下({偏移}/{最大重试})")
                    备选落点组 = self._方向落点(备选方向)
                    if not self._点击并在短暂过渡后重试(
                        英雄x, 英雄y, 80, 是否精确点击=True, 剩余过渡重试=剩余过渡重试
                    ):
                        return False
                    落点 = 备选落点组[偏移 % len(备选落点组)]
                    if not self._点击并在短暂过渡后重试(
                        *落点, 80, 是否精确点击=True, 剩余过渡重试=剩余过渡重试
                    ):
                        return False
                    self.上下文.脚本延时(min(200, self.批量下兵批后等待毫秒))
                    仍在战斗, 新帧 = self._批后复核()
                    if not 仍在战斗:
                        return False
                    if 新帧 is not None and not self._英雄仍未下场(新帧):
                        self._记录方向投放结果(备选方向, True)
                        已确认下场 = True
                        break
                    self._记录方向投放结果(备选方向, False)
            else:
                self._记录方向投放结果(首方向, True)
        else:
            self._记录方向投放结果(首方向, True)

        if 已确认下场:
            self._英雄已随首槽下场 = True
            self._记录英雄已下场()
            self.上下文.置脚本状态(f"夜世界英雄随第一格兵从同一方向下场：{落点[0]},{落点[1]}")
        else:
            self.上下文.置脚本状态("夜世界英雄多次换向投放后新帧仍显示未下场，留待收尾清仓继续补下")
        return True

    def _新帧全兵栏清仓复核(
        self,
        默认方向序号: int,
        已确认方向序号,
        剩余过渡重试: list,
    ) -> tuple[bool, int]:
        """用最新鲜截图全盘复核所有兵卡槽（含援军槽）与英雄槽，直至真正清空或战斗结束。"""
        if not callable(getattr(getattr(self.上下文, "op", None), "获取屏幕图像cv", None)):
            return True, 0
        最多轮次 = max(1, int(getattr(self, "批量下兵清仓最多轮次", 3)))
        基准方向 = 已确认方向序号 if 已确认方向序号 is not None else 默认方向序号
        清仓总点击 = 0
        for 轮次 in range(1, 最多轮次 + 1):
            if getattr(self.上下文, "停止事件", None) is not None and self.上下文.停止事件.is_set():
                return False, 清仓总点击
            self._保活心跳(f"夜世界收尾清仓新帧复核({轮次}/{最多轮次})")
            仍在战斗, 新帧 = self._批后复核()
            过渡重试 = 0
            while 仍在战斗 and 新帧 is None and 过渡重试 < int(self.清仓过渡帧重试次数):
                # 单帧过渡/未知帧不是“已清空”的证据：短暂延时后重抓新帧。
                过渡重试 += 1
                self.上下文.脚本延时(350)
                仍在战斗, 新帧 = self._批后复核()
            if not 仍在战斗:
                return False, 清仓总点击
            if 新帧 is None:
                break
            残留兵卡 = self.识别彩色兵卡(新帧)
            英雄未下 = self._英雄仍未下场(新帧)
            if not 残留兵卡 and not 英雄未下:
                if 轮次 > 1:
                    self.上下文.置脚本状态("夜世界收尾清仓新帧复核通过：全部兵卡与英雄已清空")
                break
            self.上下文.置脚本状态(
                f"夜世界收尾清仓第{轮次}轮：新帧检出残留兵卡{len(残留兵卡)}张"
                + ("、英雄未下场" if 英雄未下 else "")
                + "，继续安全补下"
            )
            for 槽位x, 槽位y in 残留兵卡:
                if getattr(self.上下文, "停止事件", None) is not None and self.上下文.停止事件.is_set():
                    return False, 清仓总点击
                self._保活心跳(f"夜世界清仓补下兵卡({槽位x},{槽位y})")
                选中 = self._点击并在短暂过渡后重试(
                    槽位x, 槽位y, 80, 是否精确点击=True, 剩余过渡重试=剩余过渡重试
                )
                if not 选中 and not self._战斗结算已确认 and self._当前是更换部队弹窗():
                    if self._收起更换部队弹窗():
                        选中 = self.上下文.点击(槽位x, 槽位y, 80, 是否精确点击=True) is not False
                if not 选中:
                    if self._战斗结算已确认 or self._当前已是结算页():
                        self._战斗结算已确认 = True
                        return False, 清仓总点击
                    continue
                补下点击 = 0
                补下已用完 = False
                清仓方向序 = self._排序清仓方向(首选方向=基准方向)
                for 补下批次 in range(max(1, int(getattr(self, "批量下兵补下最多批次", 2)))):
                    if getattr(self.上下文, "停止事件", None) is not None and self.上下文.停止事件.is_set():
                        return False, 清仓总点击
                    if 清仓方向序:
                        当前方向 = 清仓方向序[(轮次 - 1 + 补下批次) % len(清仓方向序)]
                    else:
                        当前方向 = (基准方向 + 轮次 - 1 + 补下批次) % len(self.可下兵点)
                    落点 = self._方向落点(当前方向)
                    点组 = [落点[序号 % len(落点)] for 序号 in range(self.批量下兵每批点数)]
                    if not self._发送下兵批次(点组, 剩余过渡重试):
                        if self._战斗结算已确认:
                            return False, 清仓总点击
                        break
                    补下点击 += len(点组)
                    清仓总点击 += len(点组)
                    self.上下文.脚本延时(self.批量下兵批后等待毫秒)
                    仍在战斗, 批后帧 = self._批后复核()
                    if not 仍在战斗:
                        self._累计夜世界投放(补下点击, 已用完=False, 槽位x=槽位x)
                        return False, 清仓总点击
                    if 批后帧 is not None and not self._兵卡仍可用(批后帧, 槽位x):
                        补下已用完 = True
                        基准方向 = 当前方向
                        self._记录方向投放结果(当前方向, True)
                        break
                    self._记录方向投放结果(当前方向, False)
                if 补下点击 > 0 or 补下已用完:
                    self._累计夜世界投放(补下点击, 已用完=补下已用完, 槽位x=槽位x)
                    self.上下文.置脚本状态(
                        f"夜世界清仓补下槽位({槽位x},{槽位y})共{补下点击}次"
                        + ("，兵卡已用完" if 补下已用完 else "，等待下轮复核")
                    )
            if 英雄未下:
                英雄方向序 = self._排序清仓方向(首选方向=基准方向)
                英雄方向 = (
                    英雄方向序[(轮次 - 1) % len(英雄方向序)]
                    if 英雄方向序
                    else (基准方向 + 轮次 - 1) % len(self.可下兵点)
                )
                if not self._英雄随首槽下场(英雄方向, 剩余过渡重试):
                    if self._战斗结算已确认 or self._当前已是结算页():
                        self._战斗结算已确认 = True
                        return False, 清仓总点击
        return True, 清仓总点击

    def _批量下兵操作(self) -> bool:
        下兵起始时间 = time.monotonic()
        剩余过渡重试 = [6]
        可用兵卡 = self._第二场可用兵卡()
        if 可用兵卡:
            槽位列表 = list(可用兵卡)
            self.上下文.置脚本状态(
                f"夜世界{'第二场' if getattr(self, '第二场', False) else ''}识别到可用彩色兵卡："
                + "、".join(f"{x},{y}" for x, y in 可用兵卡)
            )
        else:
            槽位列表 = list(
                self.第二场固定兵种槽位 if getattr(self, "第二场", False) else self.批量固定兵种槽位
            )
            self.上下文.置脚本状态("夜世界未识别到彩色兵卡，按固定兵槽批量下兵")
        self._记录夜世界兵栏(可用兵卡)
        方向序号 = self._首槽起始方向()
        总投放点击 = 0
        有效槽位 = 0
        未用完槽位 = []
        已确认方向序号 = None
        for 槽位, (槽位x, 槽位y) in enumerate(槽位列表, start=1):
            if getattr(self.上下文, "停止事件", None) is not None and self.上下文.停止事件.is_set():
                return False
            self._保活心跳(f"夜世界批量下兵第{槽位}格")
            选中 = self._点击并在短暂过渡后重试(
                槽位x, 槽位y, 80, 是否精确点击=True, 剩余过渡重试=剩余过渡重试
            )
            if not 选中 and not self._战斗结算已确认 and self._当前是更换部队弹窗():
                if self._收起更换部队弹窗():
                    选中 = self.上下文.点击(槽位x, 槽位y, 80, 是否精确点击=True) is not False
            if not 选中:
                if self._战斗结算已确认 or self._当前已是结算页():
                    self._战斗结算已确认 = True
                    self.上下文.置脚本状态("选择下一兵槽时已确认战斗结束，停止兵槽循环")
                self.上下文.置脚本状态("夜世界兵槽选择被拒绝，中止本次下兵及后续英雄操作")
                return False
            本槽点击 = 0
            已用完 = False
            for 批次 in range(self.批量下兵每槽最多批次):
                if getattr(self.上下文, "停止事件", None) is not None and self.上下文.停止事件.is_set():
                    return False
                落点 = self._方向落点(方向序号)
                点组 = [落点[序号 % len(落点)] for 序号 in range(self.批量下兵每批点数)]
                if not self._发送下兵批次(点组, 剩余过渡重试):
                    if self._战斗结算已确认:
                        self.上下文.置脚本状态("批量下兵时已确认战斗结束，停止本槽及后续兵槽")
                    self.上下文.置脚本状态("夜世界批量下兵被输入护栏拒绝，中止本次下兵及后续英雄操作")
                    return False
                本槽点击 += len(点组)
                self.上下文.脚本延时(self.批量下兵批后等待毫秒)
                仍在战斗, 新帧 = self._批后复核()
                if not 仍在战斗:
                    self._累计夜世界投放(本槽点击, 已用完=False, 槽位x=槽位x)
                    self.上下文.置脚本状态("批量下兵后复核战斗已结束，交给回营流程")
                    return False
                if 新帧 is not None and not self._兵卡仍可用(新帧, 槽位x):
                    已用完 = True
                    已确认方向序号 = 方向序号
                    if not getattr(self, "第二场", False):
                        self._夜世界本场兵栏().setdefault("首个用完兵卡方向", 方向序号 % len(self.可下兵点))
                    self._记录方向投放结果(方向序号, True)
                    break
                if 新帧 is None:
                    # 过渡/未知帧不能证明本方向无效，不换向，下一批继续复核。
                    continue
                # 批后新帧兵卡仍未变灰：本方向可能落红区/水域被拒，立即按
                # 方向成功率换到下一个方向（rc186 线上：第 0 批不换向白费 12 次）。
                self._记录方向投放结果(方向序号, False)
                方向序号 = self._下一个投放方向(方向序号)
                if 批次 >= 1:
                    # 换向继续前重选一次本槽，防止首选点击被吞导致持续空点。
                    self._点击并在短暂过渡后重试(
                        槽位x, 槽位y, 80, 是否精确点击=True, 剩余过渡重试=剩余过渡重试
                    )
            总投放点击 += 本槽点击
            有效槽位 += 1
            self._累计夜世界投放(本槽点击, 已用完=已用完, 槽位x=槽位x)
            if not 已用完:
                未用完槽位.append((槽位, 槽位x, 槽位y))
            self.上下文.置脚本状态(
                f"夜世界第{槽位}格批量下兵{本槽点击}次"
                + ("，兵卡已用完" if 已用完 else "，达到批次上限")
            )
            if 槽位 == 1 and not getattr(self, "_英雄已随首槽下场", False):
                if not self._英雄随首槽下场(方向序号, 剩余过渡重试):
                    if self._战斗结算已确认 or self._当前已是结算页():
                        self._战斗结算已确认 = True
                        self.上下文.置脚本状态("夜世界英雄随首槽下场时已确认战斗结束，交给回营流程")
                        return False
                    停止事件 = getattr(self.上下文, "停止事件", None)
                    if 停止事件 is not None and 停止事件.is_set():
                        return False
                    # 单帧过渡抖动导致英雄点击被拒：不能连带放弃第 2~6 格普通兵，
                    # 继续投放，英雄留给收尾新帧清仓复核补下。
                    剩余过渡重试[0] = max(剩余过渡重试[0], 2)
                    self.上下文.置脚本状态(
                        "夜世界英雄随首槽下场未确认（疑似过渡帧），继续投放后续兵卡，英雄留待收尾清仓补下"
                    )
        if 未用完槽位 and 已确认方向序号 is not None:
            补下方向 = 已确认方向序号
            for 槽位, 槽位x, 槽位y in 未用完槽位:
                if getattr(self.上下文, "停止事件", None) is not None and self.上下文.停止事件.is_set():
                    return False
                self._保活心跳(f"夜世界收尾补下第{槽位}格")
                选中 = self._点击并在短暂过渡后重试(
                    槽位x, 槽位y, 80, 是否精确点击=True, 剩余过渡重试=剩余过渡重试
                )
                if not 选中:
                    if self._战斗结算已确认 or self._当前已是结算页():
                        self._战斗结算已确认 = True
                        return False
                    continue
                补下点击 = 0
                补下已用完 = False
                for 补下批次 in range(max(1, int(getattr(self, "批量下兵补下最多批次", 2)))):
                    if getattr(self.上下文, "停止事件", None) is not None and self.上下文.停止事件.is_set():
                        return False
                    当前方向 = (补下方向 + 补下批次) % len(self.可下兵点)
                    落点 = self._方向落点(当前方向)
                    点组 = [落点[序号 % len(落点)] for 序号 in range(self.批量下兵每批点数)]
                    if not self._发送下兵批次(点组, 剩余过渡重试):
                        if self._战斗结算已确认:
                            return False
                        break
                    补下点击 += len(点组)
                    self.上下文.脚本延时(self.批量下兵批后等待毫秒)
                    仍在战斗, 新帧 = self._批后复核()
                    if not 仍在战斗:
                        self._累计夜世界投放(补下点击, 已用完=False, 槽位x=槽位x)
                        return False
                    if 新帧 is not None and not self._兵卡仍可用(新帧, 槽位x):
                        补下已用完 = True
                        break
                总投放点击 += 补下点击
                if 补下点击 > 0 or 补下已用完:
                    self._累计夜世界投放(补下点击, 已用完=补下已用完, 槽位x=槽位x)
                    self.上下文.置脚本状态(
                        f"夜世界第{槽位}格收尾补下{补下点击}次"
                        + ("，兵卡已用完" if 补下已用完 else "，仍达补下上限")
                    )
        清仓正常, 清仓点击 = self._新帧全兵栏清仓复核(
            方向序号, 已确认方向序号, 剩余过渡重试
        )
        总投放点击 += 清仓点击
        if not 清仓正常:
            if self._战斗结算已确认:
                self.上下文.置脚本状态("收尾清仓复核时已确认战斗结束，交给回营流程")
            return False
        if 总投放点击:
            self._记录本次下兵耗时(下兵起始时间)
            self.上下文.置脚本状态(
                f"夜世界批量下兵完成：{有效槽位}个兵种槽，共{总投放点击}次点击"
            )
            return True
        return False

    # ── 夜世界本场兵栏 / 投放记录（rc169 F4）──────────────────────
    def _重置夜世界本场投放记录(self) -> None:
        """每场夜世界战斗开始前清零，避免与主世界或上一场串数据。"""
        self.上下文._本场已确认投放数量 = 0
        self.上下文._本场已确认投放方向集合 = set()
        self.上下文.当前兵栏清单 = []
        self.上下文._夜世界本场兵栏 = {
            "兵卡数": None,
            "已用完兵卡数": 0,
            "已投放兵卡数": 0,
            "英雄已下场": False,
            "投放点击数": 0,
        }

    def _夜世界本场兵栏(self) -> dict:
        记录 = getattr(self.上下文, "_夜世界本场兵栏", None)
        if not isinstance(记录, dict):
            self._重置夜世界本场投放记录()
            记录 = self.上下文._夜世界本场兵栏
        return 记录

    def _记录夜世界兵栏(self, 可用兵卡: list) -> None:
        """记录本段战斗开始时的可用兵卡（每张兵卡记为一个可部署单位）。"""
        记录 = self._夜世界本场兵栏()
        兵卡数 = len(可用兵卡 or [])
        if getattr(self, "第二场", False):
            if 兵卡数 and 记录.get("兵卡数") is not None:
                # 第二场的可用兵卡 = 第一场未用完的 + 第一场存活要重下的 + 援军；
                # 未用完的已经计过数，其余都是新增单位。存活重下的清掉旧位置
                # 记录，否则没放出去也会被算成“已用完”。
                新增 = max(0, 兵卡数 - max(0, int(记录["兵卡数"]) - int(记录.get("已用完兵卡数", 0))))
                重下位置 = {int(x) for x, _ in 可用兵卡} & set(记录.get("已用完位置") or ())
                for 键 in ("已投放位置", "已用完位置"):
                    if 重下位置 and 键 in 记录:
                        记录[键] = [x for x in 记录[键] if x not in 重下位置]
                记录["兵卡数"] = int(记录["兵卡数"]) + 新增
            return
        if not 兵卡数:
            记录["兵卡数"] = None
            self.上下文.当前兵栏清单 = []
            return
        记录["兵卡数"] = 兵卡数
        清单 = [
            {"名称": f"夜世界兵卡{序号}", "类别": "兵种", "数量": 1, "坐标": (x, y)}
            for 序号, (x, y) in enumerate(可用兵卡, start=1)
        ]
        清单.append({"名称": "夜世界英雄", "类别": "英雄", "数量": 1, "坐标": self.英雄槽位})
        self.上下文.当前兵栏清单 = 清单

    def _累计夜世界投放(self, 点击数: int, 已用完: bool, 槽位x=None) -> None:
        记录 = self._夜世界本场兵栏()
        记录["投放点击数"] = int(记录.get("投放点击数", 0)) + max(0, int(点击数))
        已投放位置 = 记录.setdefault("已投放位置", [])
        if 槽位x is not None and 点击数 > 0:
            # 第二场里第一场剩下的兵卡位置不变；同一张卡不重复计投放。
            if int(槽位x) in 已投放位置:
                if 已用完 and int(槽位x) not in 记录.setdefault("已用完位置", []):
                    记录["已用完位置"].append(int(槽位x))
                    记录["已用完兵卡数"] = int(记录.get("已用完兵卡数", 0)) + 1
                return
            已投放位置.append(int(槽位x))
        if 已用完 and 槽位x is not None:
            记录.setdefault("已用完位置", []).append(int(槽位x))
        if 点击数 > 0:
            记录["已投放兵卡数"] = int(记录.get("已投放兵卡数", 0)) + 1
            self.上下文._本场已确认投放数量 = int(
                getattr(self.上下文, "_本场已确认投放数量", 0) or 0
            ) + 1
        if 已用完:
            记录["已用完兵卡数"] = int(记录.get("已用完兵卡数", 0)) + 1

    def _记录英雄已下场(self) -> None:
        记录 = self._夜世界本场兵栏()
        if not 记录.get("英雄已下场"):
            记录["英雄已下场"] = True
            self.上下文._本场已确认投放数量 = int(
                getattr(self.上下文, "_本场已确认投放数量", 0) or 0
            ) + 1

    def _第二场可用兵卡(self) -> list:
        """只读识别兵栏中的彩色（可选）兵卡卡面中心（强制新帧，首次为空时短暂重试一次）。"""
        获取图像 = getattr(getattr(self.上下文, "op", None), "获取屏幕图像cv", None)
        if not callable(获取图像):
            return []
        try:
            for 尝试 in range(2):
                try:
                    图像 = 获取图像(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    图像 = 获取图像(0, 0, 800, 600)
                结果 = self.识别彩色兵卡(图像)
                if 结果 or 尝试 >= 1:
                    return 结果
                延时 = getattr(self.上下文, "脚本延时", None)
                if callable(延时):
                    延时(200)
            return []
        except Exception as 异常:
            self.上下文.置脚本状态(f"第二场兵卡识别失败，按固定兵槽下兵：{异常}")
            return []

    @classmethod
    def 识别彩色兵卡(cls, 图像) -> list:
        import cv2
        import numpy as np

        if 图像 is None or getattr(图像, "ndim", 0) != 3:
            return []
        if 图像.shape[:2] != (600, 800):
            图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(图像, cv2.COLOR_BGR2HSV)
        饱和度 = hsv[:, :, 1]
        灰度 = cv2.cvtColor(图像, cv2.COLOR_BGR2GRAY)
        结果 = []
        for x in cls.第二场兵卡中心:
            if not cls._兵卡可投放(hsv, x):
                # rc170 实机：已下场且存活的兵卡卡面仍是彩色，只是顶部紫色
                # 标签变成绿色血条；阵亡后才整卡变灰。只认紫色标签和
                # 第二场“存活待重下”的蓝底卡为可用。
                continue
            区域 = 饱和度[505:545, max(0, x - 15):x + 15]
            纹理 = 灰度[505:545, max(0, x - 15):x + 15]
            # 空槽是平坦的虚线框（灰度标准差≈3），绿/蓝色背景的空槽饱和度
            # 也可能超过阈值；真实兵卡有头像纹理（标准差≈50）。
            if (
                区域.size
                and float(np.mean(区域)) >= cls.第二场彩色饱和度阈值
                and float(np.std(纹理)) >= cls.兵卡最小纹理标准差
            ):
                结果.append((x, cls.第二场兵卡y))
        return 结果

    def _当前是更换部队弹窗(self) -> bool:
        识别 = getattr(self.上下文, "识别点击画面", None)
        if not callable(识别):
            return False
        try:
            结果 = 识别()
        except Exception:
            记录当前异常()
            return False
        return str(getattr(结果, "页面", "") or "") == "更换部队弹窗"

    def _收起更换部队弹窗(self) -> bool:
        关闭 = getattr(self.上下文, "关闭更换部队弹窗", None)
        if not callable(关闭):
            return False
        # 收起用的是已确认安全按钮点击（临时绕过点击护栏），后台英雄
        # 技能线程必须先退出，不能与这段窗口并发输入。
        if not self.停止并等待英雄技能线程(self.上下文, 超时秒=5.0):
            self.上下文.置脚本状态("英雄技能线程未退出，禁止收起更换部队弹窗")
            return False
        self.上下文.置脚本状态("下兵前识别到更换部队弹窗，只收起弹层后再确认战斗页")
        try:
            return bool(关闭())
        except Exception as 异常:
            self.上下文.置脚本状态(f"收起更换部队弹窗失败：{异常}")
            return False

    def _当前已是结算页(self) -> bool:
        """只读确认战斗是否已结束，避免把结算护栏拒绝当成下兵失败。"""
        识别 = getattr(self.上下文, "识别点击画面", None)
        if not callable(识别):
            return False
        try:
            结果 = 识别()
            页面 = str(getattr(结果, "页面", "") or "")
            # 战斗模式下回到主页同样说明本场已结束，应交给回营流程。
            return 页面 in self.战斗已结束页面
        except Exception:
            记录当前异常()
            return False

    def 尝试在区域内完成下兵(self, 左上角: tuple, 右下角: tuple) -> bool:
        """在指定区域内尝试完成下兵操作，若提示下满兵则返回 True"""
        坐标列表 = self.生成随机坐标点(左上角, 右下角, random.randint(10, 20))

        for 坐标 in 坐标列表:
            if self.下兵并检测是否完成下兵(坐标):
                return True
        return False

    def 下兵并检测是否完成下兵(self, 坐标: tuple) -> bool:
        """点击指定坐标，并判断是否出现下兵完成提示"""
        if self.上下文.点击(
            坐标[0], 坐标[1], random.randint(80, 180)
        ) is False:
            return False
        是否匹配, _ = self.是否出现图片("夜世界_请选择其它兵种.bmp")
        #
        return 是否匹配


    def 尝试点击放兵种技能(self):
        """验证是否已开始战斗"""
        是否匹配, (x, y) = self.是否出现图片("夜世界_兵种技能色块.bmp")
        if 是否匹配:
            return self.上下文.点击(x-21, y+49) is not False
        else:
            return False

    @staticmethod
    def 生成随机坐标点(起点, 终点, 点数量=1, 最大扰动=5):
        起点x, 起点y = 起点
        终点x, 终点y = 终点
        随机点列表 = []

        for i in range(点数量):
            t = random.uniform(0, 1)  # 插值比例
            x = 起点x + (终点x - 起点x) * t
            y = 起点y + (终点y - 起点y) * t

            # 加一点扰动，模拟人类随机操作
            x += random.uniform(-最大扰动, 最大扰动)
            y += random.uniform(-最大扰动, 最大扰动)

            随机点列表.append((int(x), int(y)))

        return 随机点列表

    # ── 夜世界王 1（战争机器/战斗直升机）技能：只在 3 级满格时释放 ─────────
    # rc188 实机（800×600，英雄已下场上抬后）：卡顶 3 段充能条，矮→高。
    # 已充满段为紫色，正在充能段为青色（宽度渐长），第 3 段转紫=3 级满格。
    # 旧版每 8~15 秒盲点 (42,554)，落在英雄卡左侧空白处，从未点中技能。
    英雄技能点击点 = (80, 540)
    英雄技能充能段区域 = (
        (58, 71, 466, 472),   # 第 1 段 x0,x1,y0,y1
        (72, 84, 463, 472),   # 第 2 段
        (86, 101, 460, 469),  # 第 3 段（最高）
    )
    英雄技能段满紫最低占比 = 0.60
    英雄技能段青色最高占比 = 0.10
    英雄技能轮询秒 = 1.0
    英雄技能满格确认帧数 = 2
    英雄技能释放冷却秒 = 4.0
    英雄技能缓存帧最长秒 = 1.5

    @classmethod
    def 英雄技能充能等级(cls, 图像) -> int:
        """返回 0~3：从第 1 段起连续充满（紫色且无青色充能中）的段数。"""
        try:
            import cv2
            import numpy as np

            if 图像 is None or getattr(图像, "ndim", 0) != 3:
                return 0
            if 图像.shape[:2] != (600, 800):
                图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
            hsv = cv2.cvtColor(图像, cv2.COLOR_BGR2HSV)
            等级 = 0
            for x0, x1, y0, y1 in cls.英雄技能充能段区域:
                区域 = hsv[y0:y1, x0:x1]
                if 区域.size == 0:
                    break
                h, s_, v = 区域[:, :, 0], 区域[:, :, 1], 区域[:, :, 2]
                紫 = float(np.mean((h >= 125) & (h <= 170) & (s_ >= 90) & (v >= 120)))
                青 = float(np.mean((h >= 85) & (h <= 115) & (s_ >= 90) & (v >= 120)))
                if 紫 < cls.英雄技能段满紫最低占比 or 青 > cls.英雄技能段青色最高占比:
                    break
                等级 += 1
            return 等级
        except Exception:
            记录当前异常()
            return 0

    @classmethod
    def 英雄技能已满格(cls, 图像) -> bool:
        return cls.英雄技能充能等级(图像) >= 3

    def _读取英雄技能检测帧(self, 上次帧标识):
        """优先复用护栏缓存的新鲜战斗帧，避免与主线程争抢 ADB 截图。"""
        帧 = getattr(self.上下文, "_点击识别截图", None)
        时间 = getattr(self.上下文, "_点击识别截图时间", None)
        try:
            新鲜 = 帧 is not None and 时间 is not None and (
                time.monotonic() - float(时间) <= float(self.英雄技能缓存帧最长秒)
            )
        except (TypeError, ValueError):
            新鲜 = False
        if 新鲜:
            return 帧, (id(帧), 时间)
        获取图像 = getattr(getattr(self.上下文, "op", None), "获取屏幕图像cv", None)
        if callable(获取图像):
            try:
                帧 = 获取图像(0, 0, 800, 600)
            except Exception:
                记录当前异常()
                帧 = None
            if 帧 is not None:
                return 帧, (id(帧), time.monotonic())
        return None, 上次帧标识

    def 启动后台放英雄技能(self):
        if hasattr(self.上下文, '英雄技能标志'):
            return
        if getattr(self.上下文, '英雄技能线程', None) is not None:
            if not self.停止并等待英雄技能线程(self.上下文, 超时秒=5.0):
                self.上下文.置脚本状态(
                    "上一轮夜世界英雄技能线程仍在运行，禁止启动重复线程或继续下兵"
                )
                return False

        标志 = self.上下文.英雄技能标志 = threading.Event()

        def _工作线程():
            非战斗页面 = {
                "战斗结算",
                "战斗星级奖励",
                "战斗奖励选择",
                "夜世界主页",
                "主世界主页",
                "断线弹窗",
                "系统维护",
            }
            连续满格帧 = 0
            上次帧标识 = None
            上次释放时间 = 0.0
            线程开始时间 = time.monotonic()
            夜参 = getattr(self.上下文, "_夜世界技能参数", None) or {}
            目标充能等级 = max(1, min(3, int(夜参.get("英雄充能目标等级", 3) or 3)))
            兜底等待秒 = max(8.0, float(夜参.get("英雄兜底等待秒", 18.0) or 18.0))
            while not 标志.wait(float(self.英雄技能轮询秒)):
                try:
                    停止事件 = getattr(self.上下文, "停止事件", None)
                    最近结果 = getattr(self.上下文, "_最近点击页面结果", None)
                    最近页面 = str(getattr(最近结果, "页面", "") or "")
                    if (
                        getattr(self.上下文, "_战斗结束已确认", False)
                        or not getattr(self.上下文, "_战斗中", True)
                        or (停止事件 is not None and 停止事件.is_set())
                        or 最近页面 in 非战斗页面
                    ):
                        标志.set()
                        break
                    if 最近页面 and 最近页面 != "战斗中":
                        # 过渡/未知帧：不累计满格证据，也不点击。
                        连续满格帧 = 0
                        continue
                    帧, 帧标识 = self._读取英雄技能检测帧(上次帧标识)
                    if 帧 is None or 帧标识 == 上次帧标识:
                        continue
                    上次帧标识 = 帧标识
                    当前充能 = self.英雄技能充能等级(帧)
                    已等秒 = time.monotonic() - (上次释放时间 or 线程开始时间)
                    达成目标 = 当前充能 >= 目标充能等级
                    兜底触发 = (当前充能 >= 1 and 已等秒 >= 兜底等待秒)
                    if not (达成目标 or 兜底触发):
                        连续满格帧 = 0
                        continue
                    连续满格帧 += 1
                    if 连续满格帧 < int(self.英雄技能满格确认帧数):
                        continue
                    if time.monotonic() - 上次释放时间 < float(self.英雄技能释放冷却秒):
                        continue
                    x, y = self.英雄技能点击点
                    if self.上下文.点击(x, y) is False:
                        self.上下文.置脚本状态(
                            "夜世界英雄技能点击被安全输入层拒绝，停止后台技能线程"
                        )
                        标志.set()
                        break
                    上次释放时间 = time.monotonic()
                    连续满格帧 = 0
                    self.上下文._夜世界英雄技能释放次数 = int(
                        getattr(self.上下文, "_夜世界英雄技能释放次数", 0) or 0
                    ) + 1
                    self.上下文.置脚本状态(
                        f"夜世界英雄技能 {当前充能} 级{'（满目标）' if 达成目标 else '（超时兜底防阵亡）'}"
                        f"（连续{int(self.英雄技能满格确认帧数)}帧确认），已点击英雄卡释放：{x},{y}"
                    )
                except Exception as e:
                    self.上下文.置脚本状态(
                        f"夜世界英雄技能后台检测异常，停止后台技能线程：{e}"
                    )
                    标志.set()
            try:
                delattr(self.上下文, '英雄技能标志')
            except Exception:
                记录当前异常()
            try:
                if getattr(self.上下文, '英雄技能线程', None) is threading.current_thread():
                    delattr(self.上下文, '英雄技能线程')
            except Exception:
                记录当前异常()

        线程 = threading.Thread(
            target=_工作线程,
            name="夜世界英雄技能线程",
            daemon=True,
        )
        self.上下文.英雄技能线程 = 线程
        线程.start()
