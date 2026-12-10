import time
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.夜世界.夜世界打鱼 import 下兵
from 任务流程.夜世界.夜世界打鱼.下兵 import 停止并等待英雄技能线程
from 任务流程.夜世界.夜世界打鱼.夜世界基础任务类 import 夜世界基础任务


class 等待回营或第二次战斗(夜世界基础任务):
    """注释字符"""
    轮询间隔毫秒 = 800

    def __init__(self,上下文: 任务上下文, 只等待回营: bool = False):
        super().__init__(上下文)
        # 只等待回营：本场首兵槽已多次被安全护栏拒绝、重试已用尽。
        # 此模式在结算前绝不点换兵种箭头、兵槽或执行下兵，只等本场
        # 结束后经新截图复核结算页再安全回营。
        self.只等待回营 = bool(只等待回营)
        self.允许单帧战斗信号 = False

    def _获取缓存帧状态(self) -> tuple[tuple[int, float] | None, bool]:
        """返回 (帧标识, 缓存帧是否仍在有效期内)；无缓存能力时返回 (None, False)。"""
        op = getattr(self.上下文, "op", None)
        if op is None:
            return None, False
        取标识 = getattr(op, "获取帧标识", None)
        查有效 = getattr(op, "缓存帧仍有效", None)
        if callable(取标识) and callable(查有效):
            try:
                return 取标识(), bool(查有效())
            except Exception:
                return None, False
        return None, False

    def _切换节流场景(self, 场景: str) -> None:
        设置场景 = getattr(self.上下文, "设置运行节流场景", None)
        if callable(设置场景):
            try:
                设置场景(场景)
            except Exception:
                pass

    def 执行(self) -> bool:
        """执行进入夜世界的主逻辑"""
        self._切换节流场景("战斗等待")
        try:
            # 测试服夜世界即使已经 100%/3 星，也可能继续播放到倒计时
            # 结束；实测曾在 180 秒时仍剩 15 秒，过短会把正常结算误报
            # 为卡死并停止机器人。保留有限上限，给完整战斗和结算动画
            # 留出余量，但仍避免无限等待。
            超时时间 = 60*5  # 秒
            开始时间 = time.time()

            连续主页帧 = 0
            上次主页 = ""
            上次处理帧标识 = None
            while time.time() - 开始时间 < 超时时间:
                保活 = getattr(self.上下文, "保活心跳", None)
                if callable(保活):
                    保活("等待夜世界战斗结束与回营")
                当前帧标识, 缓存有效 = self._获取缓存帧状态()
                if (
                    当前帧标识 is not None
                    and 上次处理帧标识 is not None
                    and 当前帧标识 == 上次处理帧标识
                    and 缓存有效
                ):
                    # 同一缓存帧绝不重复执行模板匹配与 OCR，降低等待态 CPU 占用。
                    self.上下文.脚本延时(self.轮询间隔毫秒)
                    continue

                页面结果, 有页面识别 = self._读取页面状态()
                页面 = str(getattr(页面结果, "页面", "") or "")

                # rc169 02:13：结算被误触“回营”后游戏已回到主页，旧版只等
                # 结算页，5 分钟后超时。连续两帧确认已回主页即视为本场已
                # 结束（结算未能记录），清除战斗状态交回任务链。
                if 页面 in {"夜世界主页", "主世界主页"} and float(
                    getattr(页面结果, "可信度", 0.0) or 0.0
                ) >= 0.70:
                    连续主页帧 = 连续主页帧 + 1 if 页面 == 上次主页 else 1
                    上次主页 = 页面
                    if 连续主页帧 >= 2:
                        if not 停止并等待英雄技能线程(self.上下文, 超时秒=5.0):
                            self.上下文.置脚本状态(
                                "夜世界英雄技能线程未退出，保留战斗输入护栏"
                            )
                            return False
                        self.上下文._战斗中 = False
                        self._回营后清除结算保护()
                        self.上下文.置脚本状态(
                            f"夜世界回营阶段连续确认已回到{页面}；本场结算未能记录，继续任务"
                        )
                        return True
                    上次处理帧标识 = None
                    self.上下文.脚本延时(400)
                    continue
                连续主页帧 = 0
                上次主页 = ""

                # 结算后的星级奖励遮罩可能先于回营页渲染。它不是第二
                # 场战斗证据，先安全确认并重新读取页面，避免旧兵种箭头
                # 模板透过遮罩误触发第二次下兵。
                if 页面 == "战斗星级奖励":
                    if not 停止并等待英雄技能线程(self.上下文, 超时秒=5.0):
                        self.上下文.置脚本状态(
                            "夜世界英雄技能线程未退出，禁止点击结算奖励遮罩"
                        )
                        return False
                    self.上下文._战斗中 = False
                    处理奖励 = getattr(
                        self.上下文, "处理战斗星级奖励弹窗", None
                    )
                    if callable(处理奖励):
                        处理奖励()
                    self.上下文.置脚本状态(
                        "夜世界回营阶段识别到星级奖励过渡，已阻止第二场下兵"
                    )
                    上次处理帧标识 = None
                    self.上下文.脚本延时(350)
                    continue

                if 页面 in {"断线弹窗", "系统维护"}:
                    self.上下文.页面恢复失败 = True
                    self.上下文.置脚本状态(
                        f"夜世界回营阶段识别到{页面}，禁止开始第二场战斗"
                    )
                    return False

                # 更換部隊弹层只会在第二场开始前出现，并遮住“结束战斗”
                # 按钮；先收起它再用新帧确认第二场战斗页，不能直接下兵。
                if 页面 == "更换部队弹窗":
                    if not self._收起更换部队弹窗():
                        self.上下文.页面恢复失败 = True
                        self.上下文.置脚本状态(
                            "夜世界第二场前更换部队弹窗未能收起，停止继续点击"
                        )
                        return False
                    上次处理帧标识 = None
                    continue

                if not getattr(self, "只等待回营", False) and not getattr(
                    self, "_第二场已下兵", False
                ) and (
                    (页面 == "战斗中" and (
                        self.是否出现换兵种箭头()
                        or self._第二场开始倒计时已出现()
                        or self._第二场兵栏已就绪()
                    ))
                    or (not 有页面识别 and self.是否出现换兵种箭头())
                ):

                    if not 停止并等待英雄技能线程(self.上下文, 超时秒=5.0):
                        self.上下文.页面恢复失败 = True
                        self.上下文.置脚本状态(
                            "上一场夜世界英雄技能线程未退出，禁止开始第二场下兵"
                        )
                        return False

                    self.上下文.置脚本状态("第二次战斗")
                    self.上下文.置脚本状态("开始下兵逻辑",3*60)
                    self._夜世界结算统计已记录 = False
                    # 第二场只下一次：结束瞬间箭头/倒计时残留不得重复进入下兵。
                    self._第二场已下兵 = True
                    # 实机：第二场开始时官方倍速按钮复位为 1x，倍速状态按段重置。
                    self._已切到四倍速 = False
                    self._倍速点击次数 = 0
                    self._切换节流场景("活跃")
                    try:
                        if not 下兵(self.上下文, 第二场=True).执行():
                            self.上下文.页面恢复失败 = True
                            self.上下文.置脚本状态(
                                "夜世界第二场下兵未完成，停止继续等待或点击"
                            )
                            return False
                    finally:
                        self._切换节流场景("战斗等待")
                    上次处理帧标识 = None

                if 页面 == "战斗中":
                    self._尝试切换四倍速()

                if self.尝试点击回营按钮():
                    return True

                上次处理帧标识, _ = self._获取缓存帧状态()
                self.上下文.脚本延时(self.轮询间隔毫秒)

            self.上下文.置脚本状态(
                f"夜世界回营等待超时{超时时间}秒；保留当前游戏画面并结束本轮，不触发关机异常"
            )
            return False
        except Exception as e:
            self.异常处理(e)
            return False
        finally:
            self._切换节流场景("活跃")
            停止并等待英雄技能线程(self.上下文, 超时秒=5.0)

    def _读取页面状态(self):
        """返回页面识别结果和“是否有真实页面识别器”标志。"""
        识别 = getattr(self.上下文, "识别点击画面", None)
        if not callable(识别):
            return None, False
        try:
            return 识别(), True
        except Exception:
            return None, True

    # ── 官方最后阶段倍速按钮（rc188 实机）──────────────────────────────
    # 兵力用完/最后约 1 分钟时右侧出现绿色圆角按钮，白字 "1x"；点按切换倍速。
    # 只在高置信战斗帧、按钮绿色结构成立且 OCR 读到 1x/2x 时点击，读到 4x 即
    # 停止并保持本场 4 倍速；每场最多点击 4 次，绝不点其它区域。
    倍速按钮区域 = (740, 305, 795, 375)
    倍速按钮点击点 = (767, 340)
    倍速按钮绿色最低占比 = 0.45
    倍速每场最多点击 = 4
    倍速点击最小间隔秒 = 1.2

    @classmethod
    def 倍速按钮可见(cls, 图像) -> bool:
        try:
            import cv2
            import numpy as np

            if 图像 is None or getattr(图像, "ndim", 0) != 3:
                return False
            if 图像.shape[:2] != (600, 800):
                图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
            x0, y0, x1, y1 = cls.倍速按钮区域
            hsv = cv2.cvtColor(图像[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
            绿 = (
                (hsv[:, :, 0] >= 30) & (hsv[:, :, 0] <= 60)
                & (hsv[:, :, 1] >= 110) & (hsv[:, :, 2] >= 140)
            )
            return float(np.mean(绿)) >= cls.倍速按钮绿色最低占比
        except Exception:
            return False

    @staticmethod
    def 解析倍速文字(文字: str) -> int | None:
        import re

        文字 = str(文字 or "").replace(" ", "").replace("×", "x").replace("X", "x")
        匹配 = re.fullmatch(r"([124])x", 文字)
        return int(匹配.group(1)) if 匹配 else None

    def _读取倍速档位(self) -> int | None:
        识别 = getattr(self, "执行OCR识别", None)
        if not callable(识别):
            return None
        try:
            结果 = 识别(self.倍速按钮区域) or []
        except Exception:
            return None
        for 项 in 结果:
            try:
                文字 = 项[1][0] if isinstance(项[1], (list, tuple)) else 项[1]
            except (TypeError, IndexError, KeyError):
                continue
            档位 = self.解析倍速文字(文字)
            if 档位 is not None:
                return 档位
        return None

    def _尝试切换四倍速(self) -> bool:
        """官方倍速按钮出现时切到 4 倍速并保持；返回本次是否点击。"""
        if getattr(self, "_已切到四倍速", False):
            return False
        已点 = int(getattr(self, "_倍速点击次数", 0) or 0)
        if 已点 >= int(self.倍速每场最多点击):
            return False
        现在 = time.monotonic()
        if 现在 - float(getattr(self, "_上次倍速点击时间", 0.0) or 0.0) < float(self.倍速点击最小间隔秒):
            return False
        结果 = getattr(self.上下文, "_最近点击页面结果", None)
        try:
            可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
        except (TypeError, ValueError):
            可信度 = 0.0
        if str(getattr(结果, "页面", "") or "") != "战斗中" or 可信度 < 0.85:
            return False
        帧 = getattr(self.上下文, "_点击识别截图", None)
        if not self.倍速按钮可见(帧):
            return False
        档位 = self._读取倍速档位()
        if 档位 is None:
            return False
        if 档位 == 4:
            self._已切到四倍速 = True
            self.上下文.置脚本状态("夜世界已处于 4 倍速，本场保持不再点击倍速按钮")
            return False
        x, y = self.倍速按钮点击点
        if self.上下文.点击(x, y, 是否精确点击=True) is False:
            self._倍速点击次数 = int(self.倍速每场最多点击)
            self.上下文.置脚本状态("夜世界倍速按钮点击被安全输入层拒绝，本场不再尝试")
            return False
        self._倍速点击次数 = 已点 + 1
        self._上次倍速点击时间 = time.monotonic()
        self.上下文.置脚本状态(
            f"夜世界官方倍速按钮当前 {档位}x，点击切换（{self._倍速点击次数}/{int(self.倍速每场最多点击)}），目标 4x"
        )
        return True

    第二场兵栏确认帧数 = 2

    def _第二场兵栏已就绪(self) -> bool:
        """箭头与倒计时 OCR 都漏检时的兜底：只读当前战斗帧兵栏。

        第一场下兵完成后，英雄卡已上抬（存活）或灰色（阵亡），兵卡全灰；
        第二场开始后英雄卡回到未下场位置且有彩色可用兵卡。连续多帧同时
        满足才判定进入第二场，单帧抖动不触发。

        依赖的不变量：第一场里英雄未下场时 ``下兵`` 会返回 False（不会进入本等待流程），
        所以第一场期间不会出现“英雄卡未上抬 + 彩色兵卡”而被误判成第二场。改动下兵的
        英雄失败返回语义时，必须同步复核本兜底。
        """
        帧 = getattr(self.上下文, "_点击识别截图", None)
        if 帧 is None or getattr(帧, "ndim", 0) != 3:
            self._第二场兵栏连续帧 = 0
            return False
        try:
            就绪 = bool(下兵._英雄仍未下场(帧)) and bool(下兵.识别彩色兵卡(帧))
        except Exception:
            就绪 = False
        if not 就绪:
            self._第二场兵栏连续帧 = 0
            return False
        self._第二场兵栏连续帧 = int(getattr(self, "_第二场兵栏连续帧", 0) or 0) + 1
        if self._第二场兵栏连续帧 >= int(self.第二场兵栏确认帧数):
            self.上下文.置脚本状态(
                "夜世界箭头/倒计时未识别，但连续帧确认英雄卡复位且有彩色可用兵卡，判定进入第二场"
            )
            return True
        return False

    # 第二场开始前顶部显示“離戰鬥開始剩下 / 离战斗开始剩下”，第一场进行中
    # 显示“结束剩下”。OCR 只作箭头模板漏检时的辅助证据，并节流调用。
    第二场倒计时OCR区域 = (280, 0, 520, 42)
    第二场倒计时OCR间隔秒 = 2.0

    def _第二场开始倒计时已出现(self) -> bool:
        """只读 OCR 顶部倒计时标题，确认第二场（开始前倒计时）已出现。"""
        现在 = time.monotonic()
        上次 = float(getattr(self, "_上次第二场OCR时间", 0.0) or 0.0)
        if 上次 and 现在 - 上次 < self.第二场倒计时OCR间隔秒:
            return False
        self._上次第二场OCR时间 = 现在
        识别 = getattr(self, "执行OCR识别", None)
        if not callable(识别):
            return False
        try:
            结果 = 识别(self.第二场倒计时OCR区域) or []
        except Exception:
            return False
        文字列表 = []
        for 项 in 结果:
            try:
                文字列表.append(str(项[1][0] if isinstance(项[1], (list, tuple)) else 项[1]))
            except (TypeError, IndexError, KeyError):
                文字 = 项.get("文字") if isinstance(项, dict) else None
                if 文字:
                    文字列表.append(str(文字))
        return self.是第二场开始倒计时文字("".join(文字列表))

    @staticmethod
    def 是第二场开始倒计时文字(文字: str) -> bool:
        文字 = str(文字 or "").replace(" ", "")
        if not 文字 or "结束" in 文字 or "結束" in 文字:
            return False
        return ("开始" in 文字 or "開始" in 文字) and "剩" in 文字

    def 是否出现换兵种箭头(self):
        """只读确认第二场开始帧的绿色换兵箭头，绝不点击。

        rc160 实机 15:20：旧实现命中箭头后点击 (x-18, y-28)，在第二场
        开始帧上正好落到第 7 格兵卡底部的绿色换兵箭头，弹出“更換部隊”
        宽幅弹层，遮住“结束战斗”按钮，随后下兵等满 20 秒失败进入安全
        待命。箭头只作为第二场证据；选择可用兵卡交给 ``下兵(第二场=True)``，
        它只点兵卡卡面中部，不点卡底箭头。
        """
        # 箭头素材来自早期 4:3 客户端；16:9 实机上原尺度仅 0.66~0.78，
        # 需要按设备几何缩放模板（1280×720 为 sx≈0.9、sy≈1.2）才能达到
        # 0.92 以上。阈值保持 0.9，800×600 参考尺寸不做额外尺度。
        是否匹配, _坐标 = self.是否出现图片(
            "更换兵种箭头[1].bmp|更换兵种箭头[2].bmp|更换兵种箭头[3].bmp|更换兵种箭头[4].bmp|更换兵种箭头[5].bmp",
            (163,495,800,600),
            几何多尺度=True,
        )
        return bool(是否匹配)

    def _收起更换部队弹窗(self) -> bool:
        """停止后台技能线程后，只点弹层外来源兵卡收起“更換部隊”。"""
        if not 停止并等待英雄技能线程(self.上下文, 超时秒=5.0):
            self.上下文.置脚本状态(
                "夜世界英雄技能线程未退出，禁止点击收起更换部队弹窗"
            )
            return False
        次数 = int(getattr(self, "_换兵弹层收起次数", 0) or 0) + 1
        self._换兵弹层收起次数 = 次数
        if 次数 > 3:
            self.上下文.置脚本状态("更换部队弹窗反复出现超过3次，停止继续点击")
            return False
        self.上下文.置脚本状态(
            f"夜世界第二场前识别到更换部队弹窗（第{次数}次），收起后再确认战斗页"
        )
        关闭 = getattr(self.上下文, "关闭更换部队弹窗", None)
        if not callable(关闭):
            return False
        try:
            return bool(关闭())
        except Exception as 异常:
            self.上下文.置脚本状态(f"收起更换部队弹窗失败：{异常}")
            return False

    def _记录结算统计(self, 屏幕图像=None) -> bool:
        """夜世界回营前复用统一结算统计，阻止未记录就开启下一场。"""
        # 轻量单元测试上下文可能只验证回营坐标，没有完整数据库；真实
        # 机器人上下文始终具备这两个字段，不能在真实路径跳过强制统计。
        if not hasattr(self.上下文, "数据库") or not hasattr(self.上下文, "机器人标志"):
            return True
        try:
            from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务

            统计任务 = 等待战斗结束并回营任务(self.上下文)
            完整 = bool(
                统计任务.记录战斗结果(
                    self.上下文,
                    屏幕图像,
                    结算页已复核=True,
                    战斗世界=str(getattr(self, "结算战斗世界", "夜世界") or "夜世界"),
                )
            )
            if not 完整:
                self.上下文.置脚本状态(
                    "夜世界结算结果未完整确认，保留结算页并禁止进入下一场"
                )
            return 完整
        except Exception as 异常:
            self.上下文.置脚本状态(f"夜世界结算统计失败，保留当前画面：{异常}")
            return False

    def _回营后清除结算保护(self):
        """回营按钮确认点击后清除结算状态，避免下一轮入口被拦截。"""
        清理 = getattr(self.上下文, "清除战斗结算保护状态", None)
        if callable(清理):
            清理()


    def 尝试点击回营按钮(self):
        """只用新抓取且复核为结算页的画面记录结果并点击回营。"""
        try:
            当前结算 = self._捕获已确认结算画面()
            if 当前结算 is None:
                return False
            屏幕图像, _坐标 = 当前结算

            if not getattr(self, "_夜世界结算统计已记录", False):
                if not self._记录结算统计(屏幕图像):
                    失败次数 = int(getattr(self, "_夜世界结算统计失败次数", 0) or 0) + 1
                    self._夜世界结算统计失败次数 = 失败次数
                    if 失败次数 < 2:
                        self.上下文._战斗中 = True
                        return False
                    # 连续两帧均已确认结算页与回营按钮、但 OCR 字段仍不完整：
                    # 避免无限停在结算页或反复写库，改由下方最新结算帧复核后安全回营。
                    self.上下文.置脚本状态(
                        "夜世界结算字段连续未完整确认，本场不再重复统计；"
                        "使用最新结算截图复核回营按钮后安全回营"
                    )
                self._夜世界结算统计已记录 = True

            # 安全点击会暂时清空共享输入回调；后台英雄技能线程必须先
            # 收到停止信号并 join 成功，不能与这段无护栏窗口并发输入。
            if not 停止并等待英雄技能线程(self.上下文, 超时秒=5.0):
                self.上下文._战斗中 = True
                self.上下文.置脚本状态(
                    "夜世界英雄技能线程未确认退出，保留安全点击回调并继续等待"
                )
                return False

            # 统计可能触发补拍/等待动画；点击坐标必须来自统计结束后的
            # 最新结算截图，不能继续使用旧帧上的模板坐标。
            最新结算 = self._捕获已确认结算画面()
            if 最新结算 is None:
                self.上下文._战斗中 = True
                self.上下文.置脚本状态(
                    "结算补拍未再确认回营按钮，保留画面并继续等待"
                )
                return False
            _, 坐标 = 最新结算

            self.上下文._战斗中 = False
            安全点击 = getattr(self.上下文, "点击已确认安全按钮", None)
            if callable(安全点击):
                点击成功 = 安全点击(*坐标, 延时=300)
            else:
                点击成功 = self.上下文.点击(*坐标)
            if 点击成功 is not False:
                self.上下文.置脚本状态(
                    f"新截图再次确认夜世界结算页，安全点击回营按钮：{坐标[0]},{坐标[1]}"
                )
                self._回营后清除结算保护()
                return True
            self.上下文._战斗中 = True
            return False
        except Exception as 异常:
            self.上下文._战斗中 = True
            self.上下文.置脚本状态(f"夜世界回营复核失败，保留当前画面：{异常}")
            return False

    def _动态定位结算回营按钮(self, 屏幕图像, 识别器):
        """视觉主定位未命中时，仅在已确认结算页通过模板/OCR 动态定位回营按钮。"""
        try:
            放弃分数 = getattr(识别器, "_红色放弃按钮分数", None)
            if callable(放弃分数) and float(放弃分数(屏幕图像) or 0.0) >= 0.90:
                return None
            星级分数 = getattr(识别器, "_战斗星级奖励视觉分数", None)
            if callable(星级分数) and float(星级分数(屏幕图像) or 0.0) >= 0.90:
                return None
        except Exception:
            return None

        模板引擎 = getattr(self, "模板识别", None)
        执行匹配 = getattr(模板引擎, "执行匹配", None)
        if callable(执行匹配):
            try:
                是否匹配, 坐标, _ = 执行匹配(
                    屏幕图像,
                    "回营.bmp|回营1.bmp|回营2.bmp|回营3.bmp|领取奖励.bmp|回营_领取奖励.bmp",
                    相似度阈值=0.80,
                    搜索区域=(0, 420, 800, 600),
                )
                if 是否匹配 and 坐标 is not None:
                    return (int(坐标[0]), int(坐标[1]))
            except TypeError:
                try:
                    是否匹配, 坐标, _ = 执行匹配(
                        屏幕图像,
                        "回营.bmp|回营1.bmp|回营2.bmp|回营3.bmp|领取奖励.bmp|回营_领取奖励.bmp",
                        相似度阈值=0.80,
                    )
                    if 是否匹配 and 坐标 is not None and int(坐标[1]) >= 420:
                        return (int(坐标[0]), int(坐标[1]))
                except Exception:
                    pass
            except Exception:
                pass

        ocr引擎 = getattr(self, "ocr引擎", None)
        if callable(ocr引擎) and hasattr(屏幕图像, "shape") and len(屏幕图像.shape) >= 2:
            高, 宽 = 屏幕图像.shape[:2]
            危险词 = ("宝石", "寶石", "商店", "购买", "購買", "加速", "特惠")
            候选区域列表 = (
                (0, int(高 * 0.72), int(宽 * 0.28), 高),
                (int(宽 * 0.30), int(高 * 0.74), int(宽 * 0.70), 高),
            )
            for 左, 上, 右, 下 in 候选区域列表:
                区域图 = 屏幕图像[上:下, 左:右]
                if 区域图.size == 0:
                    continue
                try:
                    返回 = ocr引擎(区域图, use_cls=False)
                    结果 = 返回[0] if isinstance(返回, tuple) else 返回
                except Exception:
                    continue
                合并文本 = "".join(
                    str(项[1]) for 项 in (结果 or [])
                    if isinstance(项, (list, tuple)) and len(项) >= 2
                )
                if any(词 in 合并文本 for 词 in 危险词):
                    continue
                for 项 in (结果 or []):
                    if not isinstance(项, (list, tuple)) or len(项) < 2:
                        continue
                    文本 = str(项[1] or "").replace(" ", "")
                    if "回营" not in 文本 and "回營" not in 文本:
                        continue
                    框 = 项[0]
                    try:
                        点列表 = [(float(p[0]), float(p[1])) for p in 框 if len(p) >= 2]
                    except Exception:
                        点列表 = []
                    if 点列表:
                        cx = 左 + int(round(sum(p[0] for p in 点列表) / len(点列表)))
                        cy = 上 + int(round(sum(p[1] for p in 点列表) / len(点列表)))
                        return (cx, cy)
                    return ((左 + 右) // 2, (上 + 下) // 2)
        return None

    def _捕获已确认结算画面(self):
        """强制抓取当前屏幕，仅在页面识别和按钮定位都通过时返回。"""
        try:
            获取图像 = getattr(getattr(self.上下文, "op", None), "获取屏幕图像cv", None)
            if not callable(获取图像):
                return None
            try:
                屏幕图像 = 获取图像(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                屏幕图像 = 获取图像(0, 0, 800, 600)
            获取识别器 = getattr(self.上下文, "_获取点击页面识别器", None)
            if callable(获取识别器):
                识别器 = 获取识别器()
            else:
                from 模块.检测.页面识别器 import 页面识别器
                识别器 = 页面识别器(self.模板识别)
            允许单帧 = bool(
                getattr(self, "允许单帧战斗信号", False)
                or getattr(self, "_夜世界结算统计已记录", False)
            )
            页面结果 = 识别器.识别(屏幕图像, 战斗中=not 允许单帧)
            if getattr(页面结果, "页面", "") != "战斗结算":
                return None
            try:
                坐标 = 识别器.定位结算回营按钮(屏幕图像, 允许单帧战斗信号=允许单帧)
            except TypeError:
                坐标 = 识别器.定位结算回营按钮(屏幕图像)
            if 坐标 is None:
                坐标 = self._动态定位结算回营按钮(屏幕图像, 识别器)
            if 坐标 is None:
                return None
            return 屏幕图像, 坐标
        except Exception as 异常:
            self.上下文.置脚本状态(f"当前截图未能确认夜世界结算页：{异常}")
            return None
