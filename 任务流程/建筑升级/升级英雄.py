
from 工具包.异常记录 import 记录当前异常
import re
import cv2
import numpy as np

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.建筑升级.升级安全识别 import 定位安全升级按钮, 确认后没成
from 任务流程.夜世界.夜世界打鱼.夜世界基础任务类 import 夜世界基础任务

class 英雄不可升级错误(Exception):
    """当英雄不可升级时抛出的异常"""
    def __init__(self, 英雄名称):
        super().__init__(f"英雄[{英雄名称}]不可升级")
        self.英雄名称 = 英雄名称

    def __str__(self):
        return f"英雄[{self.英雄名称}]不可升级"

class 升级英雄任务(夜世界基础任务):
    """自动检测并升级指定英雄"""

    def __init__(self, 上下文: '任务上下文', 要升级的英雄: str):
        super().__init__(上下文)
        self.要升级的英雄 = 要升级的英雄
        # “当前不可升级”是可恢复的正常状态；真正的 OCR/ADB/页面
        # 异常仍返回 False 并由上层记录失败。
        self.安全跳过 = False

        # # 英雄及其所在区域映射
        # self.英雄区域映射 = {
        #     "野蛮人之王": (54, 362, 174, 405),
        #     "弓箭女皇": (191, 371, 319, 407),
        #     "亡灵王子": (336, 373, 461, 406),
        #     "大守护者": (493, 361, 594, 401),
        #     "飞盾战神": (629, 375, 741, 404),
        #     "飞龙公爵": (629, 375, 741, 404),
        # }

        # 升级相似度阈值
        self.相似度阈值 = 0.85

    @staticmethod
    def _规范英雄文本(文本: str) -> str:
        return (
            str(文本 or "")
            .replace("蠻", "蛮")
            .replace("靈", "灵")
            .replace("飛", "飞")
            .replace("戰", "战")
            .replace("護", "护")
            .replace("龍", "龙")
            .replace("將", "将")
            .replace("級", "级")
            .replace(" ", "")
            .replace("\n", "")
        )

    @classmethod
    def _英雄名称匹配(cls, 目标: str, 文本: str) -> bool:
        目标文本 = cls._规范英雄文本(目标)
        当前文本 = cls._规范英雄文本(文本)
        if 目标文本 in 当前文本:
            return True
        关键词 = {
            "野蛮人之王": ("野", "人", "王"),
            "弓箭女皇": ("弓", "箭", "女", "皇"),
            "大守护者": ("大", "守", "护", "者"),
            "飞盾战神": ("飞", "盾", "战", "神"),
            "亡灵王子": ("亡", "灵", "王", "子"),
            "飞龙公爵": ("飞", "龙", "公", "爵"),
        }.get(目标文本)
        return bool(关键词 and all(字符 in 当前文本 for 字符 in 关键词))

    @staticmethod
    def _检测英雄殿堂关闭点(屏幕图像) -> tuple[int, int] | None:
        """识别英雄殿堂/英雄列表右上角的红色 X。

        英雄升级详情的 X 由任务上下文专用检测器处理；不可升级时画面
        往往仍停在英雄殿堂列表，旧的固定空白点会落到某张英雄卡片，
        重新打开详情甚至暴露“立即完成/宝石”。这里只接受最右上方的
        红色方形 X 和白色交叉线，并转换到 800×600 参考坐标。
        """
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape"):
            return None
        try:
            高, 宽 = 屏幕图像.shape[:2]
            if len(屏幕图像.shape) < 3 or 高 < 240 or 宽 < 500:
                return None
            hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
            红色 = (
                ((hsv[:, :, 0] <= 15) | (hsv[:, :, 0] >= 165))
                & (hsv[:, :, 1] >= 120)
                & (hsv[:, :, 2] >= 120)
            ).astype("uint8")
            x起点, x终点 = int(宽 * 0.88), int(宽 * 0.995)
            y终点 = int(高 * 0.22)
            区域 = 红色[:y终点, x起点:x终点]
            区域 = cv2.morphologyEx(
                区域, cv2.MORPH_CLOSE,
                cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
            )
            轮廓列表, _ = cv2.findContours(
                区域, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )
            候选 = []
            灰度 = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2GRAY)
            for 轮廓 in 轮廓列表:
                x, y, 方宽, 方高 = cv2.boundingRect(轮廓)
                中心x = x + x起点 + 方宽 / 2
                中心y = y + 方高 / 2
                if not (
                    宽 * 0.90 <= 中心x <= 宽 * 0.98
                    and 高 * 0.05 <= 中心y <= 高 * 0.18
                    and 宽 * 0.02 <= 方宽 <= 宽 * 0.08
                    and 高 * 0.035 <= 方高 <= 高 * 0.12
                    and 0.55 <= 方宽 / max(1, 方高) <= 1.8
                ):
                    continue
                左, 上 = max(0, x + x起点), max(0, y)
                右, 下 = min(宽, 左 + 方宽), min(高, 上 + 方高)
                白色交叉 = (
                    (hsv[上:下, 左:右, 1] < 100)
                    & (灰度[上:下, 左:右] > 180)
                )
                if int(np.count_nonzero(白色交叉)) < max(8, int(方宽 * 方高 * 0.015)):
                    continue
                候选.append((方宽 * 方高, 中心x, 中心y))
            if not 候选:
                # 英雄详情页与普通升级详情页共用同一套 1280×720
                # 右上角关闭按钮。英雄专用检测器的严格范围主要用于
                # 英雄殿堂列表，但在高分辨率测试服中详情 X 的中心会
                # 落在约 0.884W；不能因为它不是“最右侧”就把面板留在
                # 原地。通用检测器仍要求中央标题栏、红色方形按钮和
                # 尺寸约束，只返回 X，不会返回底部绿色确认/宝石按钮。
                return 任务上下文._检测升级详情弹窗关闭点(屏幕图像)
            _, 中心x, 中心y = max(候选, key=lambda 项: 项[0])
            return (
                int(round(中心x * 800 / 宽)),
                int(round(中心y * 600 / 高)),
            )
        except (AttributeError, TypeError, ValueError, cv2.error):
            return None

    def _英雄殿堂文本仍在(self, 最多尝试: int = 3) -> bool:
        """用新 OCR 帧确认英雄殿堂列表是否仍覆盖主世界。

        刚关掉英雄详情时连读 3 帧（列表可能晚一帧重画）；任务入口的残留检查只读 1 帧
        （rc275：入口每次 3 帧＝约 2 秒，两场之间要做三遍）。
        """
        # 详情 X 关闭后，测试服可能先露出一帧“主世界主页”再重新绘制
        # 英雄殿堂列表。只读重试几帧，不能在首帧 OCR 为空时立刻退回
        # 旧的右上角红色候选点，否则会误点 HUD。
        延时 = getattr(self.上下文, "脚本延时", None)
        次数 = max(1, int(最多尝试))
        for 尝试序号 in range(次数):
            try:
                from 任务流程.世界跳转.新版界面坐标 import 新版建造面板OCR区域, 锚定
                OCR结果 = self.执行OCR识别(锚定(新版建造面板OCR区域))
            except Exception:
                记录当前异常()
                OCR结果 = []
            文本 = "".join(
                str(项[1]) for 项 in (OCR结果 or [])
                if isinstance(项, (list, tuple)) and len(项) > 1
            ).replace(" ", "").replace("\n", "")
            规范文本 = 文本
            标题匹配 = any(标题 in 规范文本 for 标题 in (
                "英雄殿堂", "建筑和英雄", "建造和英雄", "建造升级", "建筑升级"
            ))
            if 标题匹配 and any(锚点 in 规范文本 for 锚点 in (
                "建议升级", "可使用", "升级中", "其他升级", "其他升級", "建造升级"
            )):
                return True
            if 尝试序号 < 次数 - 1 and callable(延时):
                延时(250)
        return False

    def _安全关闭英雄殿堂入口(self) -> bool:
        """通过新版建造菜单开关关闭已确认列表，只发送一次点击。"""
        点击 = getattr(self.上下文, "点击", None)
        if not callable(点击):
            self.上下文.页面恢复失败 = True
            self.上下文.置脚本状态(
                "缺少英雄殿堂入口关闭能力，禁止发送ESC或盲点输入"
            )
            return False
        from 任务流程.世界跳转.新版界面坐标 import 建造面板外侧安全点, 锚定
        if 点击(
            *锚定(建造面板外侧安全点),
            延时=700,
            是否精确点击=True,
        ) is False:
            self.上下文.页面恢复失败 = True
            self.上下文.置脚本状态(
                "英雄列表外侧安全收起点击被安全层拒绝，停止后续操作"
            )
            return False
        self.上下文.脚本延时(450)
        if self._英雄殿堂文本仍在():
            self.上下文.页面恢复失败 = True
            self.上下文.置脚本状态(
                "建造菜单入口点击后英雄列表仍在；不重复切换菜单，禁止后续输入"
            )
            return False

        识别 = getattr(self.上下文, "识别点击画面", None)
        if callable(识别):
            try:
                try:
                    结果 = 识别(强制=True)
                except TypeError:
                    结果 = 识别()
            except Exception as 异常:
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态(
                    f"英雄殿堂关闭后主页复核失败：{异常}"
                )
                return False
            if not (
                getattr(结果, "页面", "") == "主世界主页"
                and getattr(结果, "世界", "") == "主世界"
            ):
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态(
                    "英雄殿堂已点击关闭但未确认主世界，禁止后续输入"
                )
                return False
        self.上下文.置脚本状态(
            "英雄升级列表已通过建造菜单安全关闭并确认回到主世界"
        )
        return True

    @classmethod
    def _定位英雄升级按钮(cls, OCR结果) -> tuple[int, int] | None:
        """只接受英雄资源卡片上的完整按钮标签及明确的费用币种。"""
        return 定位安全升级按钮(
            OCR结果,
            按钮区域=(520, 465, 610, 570),
            费用区域=(480, 380, 610, 515),
            按钮标签={"确认", "確認", "确定", "確定", "升级", "升級"},
        )

    @classmethod
    def _识别英雄升级确认页(cls, OCR结果, 屏幕图像, 目标英雄: str) -> bool:
        """用标题、目标英雄、明确币种和 OCR 按钮文字确认升级页。"""
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape"):
            return False
        文本项 = [
            cls._规范英雄文本(项[1])
            for 项 in (OCR结果 or [])
            if isinstance(项, (list, tuple)) and len(项) > 1
        ]
        全部文本 = "".join(文本项)
        if any(词 in 全部文本 for 词 in ("宝石", "立即完成", "使用宝石", "购买")):
            return False
        from 模块.名称识别 import 标题相符
        if not 标题相符(目标英雄, OCR结果):
            return False
        if not any(词 in 全部文本 for 词 in ("升至", "升级", "提升")):
            return False
        if cls._定位英雄升级按钮(OCR结果) is None:
            return False
        try:
            高, 宽 = 屏幕图像.shape[:2]
            左, 上 = max(0, int(宽 * 0.65)), max(0, int(高 * 0.77))
            右, 下 = min(宽, int(宽 * 0.77)), min(高, int(高 * 0.95))
            区域 = 屏幕图像[上:下, 左:右]
            if 区域.size == 0:
                return False
            HSV = cv2.cvtColor(区域, cv2.COLOR_BGR2HSV)
            绿色 = cv2.inRange(HSV, np.array([35, 55, 70]), np.array([95, 255, 255]))
            return float(np.count_nonzero(绿色)) / float(绿色.size) >= 0.08
        except (cv2.error, ValueError, TypeError):
            return False

    def 执行(self) -> bool:
        """检查英雄殿堂界面中指定英雄是否可升级，并执行升级"""

        try:
            # self.上下文.脚本延时(500)
            # self.上下文.键盘.按字符按压("esc")
            #
            # if self.要升级的英雄=="飞龙公爵":
            #     随机半径 = 20
            #     start_x = 734 + 随机半径
            #     start_y = 290 + 随机半径
            #     self.上下文.鼠标.移动到(start_x, start_y)
            #     self.上下文.鼠标.左键按下()
            #
            #     for x in range(50):
            #         self.上下文.鼠标.移动相对位置(-random.randint(5, 8), 0)
            #         self.上下文.脚本延时(2)
            #
            #     self.上下文.鼠标.左键抬起()
            #     self.上下文.脚本延时(random.randint(200, 500))
            #
            #
            # self.上下文.置脚本状态(f"正在尝试升级{self.要升级的英雄} ")
            #
            # 可升级, 坐标 = self.是否出现图片(
            #     "英雄殿堂界面_升级.bmp",
            #     self.英雄区域映射[self.要升级的英雄],
            #     self.相似度阈值
            # )
            #
            #
            # 当前国际服的繁体字体在自适应画布上会让旧的“确认”小图
            # 模板严重失配；改为标题/英雄/绿色资源按钮三重确认。
            屏幕图像 = self.上下文.op.获取屏幕图像cv(
                0, 0, 800, 600, 强制刷新=True
            )
            OCR结果 = self.执行OCR识别((0, 0, 800, 600))
            可升级 = self._识别英雄升级确认页(
                OCR结果, 屏幕图像, self.要升级的英雄
            )
            坐标 = self._定位英雄升级按钮(OCR结果)

            if not 可升级:
                # rc247：新版英雄详情「将大守护者升至18级？」费用只画币种图标、
                # 不写「圣水」，旧识别永远认不出，16 本号的王从没被程序升过。
                # 改用普通建筑已在用的新版确认窗识别（亮绿按钮、费用非红字、
                # 按钮内无宝石/令牌/锤子），点击走账号模式护栏。
                新版点 = self._新版确认窗按钮(OCR结果)
                if 新版点 is not None:
                    return self._提交新版确认窗(新版点)

            if 可升级:
                self.上下文.置脚本状态(f"{self.要升级的英雄} 可升级")

                # 点击升级
                if 坐标 is None:
                    self.安全跳过 = True
                    self.上下文.置脚本状态(
                        "英雄升级按钮或费用币种不明确，禁止猜测固定坐标"
                    )
                    self.关闭英雄升级页面()
                    return False
                x, y = 坐标
                if self.上下文.点击(x, y, ) is False:
                    self.上下文.置脚本状态(
                        f"{self.要升级的英雄}确认按钮点击被安全层拒绝，未报告升级成功"
                    )
                    self.安全跳过 = True
                    self.关闭英雄升级页面()
                    return False
                self.上下文._最近存在合法消耗 = True
                self.关闭英雄升级页面()
                return True
            else:
                # 抛出不可升级异常
                raise 英雄不可升级错误(self.要升级的英雄)

        except 英雄不可升级错误 as e:
            # 统一处理不可升级情况：关闭页面 + 状态记录
            self.安全跳过 = True
            # rc252：只有确认窗上的价格是红字才算资源不足。英雄正在升级时也会走到
            # 这里，以前一律记成「资源不足」，托管每 15 分钟就回来查一次。
            self.跳过原因 = (
                "资源不足" if getattr(self, "_确认窗资源不足", False)
                else "英雄正在升级或暂时不能升级"
            )
            self.关闭英雄升级页面()
            self.上下文.置脚本状态(f"{e}，已安全跳过当前目标")
            return False

        except Exception as e:
            # 其他异常统一处理
            记录当前异常()
            self.异常处理(e)
            return False

    def _新版确认窗识别器(self, OCR结果=None):
        from 任务流程.建筑升级.升级普通建筑 import 升级普通建筑任务

        识别器 = 升级普通建筑任务.__new__(升级普通建筑任务)
        识别器.上下文 = self.上下文
        识别器.要升级的建筑 = self.要升级的英雄
        if OCR结果 is None:
            识别器.执行OCR识别 = self.执行OCR识别
        else:
            识别器.执行OCR识别 = lambda 区域=(0, 0, 800, 600): OCR结果
        return 识别器

    def _新版确认窗按钮(self, OCR结果) -> tuple[int, int] | None:
        """标题是「将<目标英雄>升至N级？」且绿色资源按钮可安全提交时返回点击点。"""
        原文 = "".join(
            str(项[1]) for 项 in (OCR结果 or [])
            if isinstance(项, (list, tuple)) and len(项) > 1
        )
        规范 = self._规范英雄文本(原文)
        if not self._英雄名称匹配(self.要升级的英雄, 规范):
            return None
        if "升至" not in 原文 and "升至" not in 规范:
            return None
        try:
            是弹窗, 点, 说明 = self._新版确认窗识别器(OCR结果)._识别直接升级确认弹窗()
        except Exception as 异常:
            self.上下文.置脚本状态(f"英雄新版确认窗识别异常：{异常}")
            return None
        if not 是弹窗:
            return None
        if 点 is None:
            self._确认窗资源不足 = True
            self.上下文.置脚本状态(f"{self.要升级的英雄} 确认窗不可安全提交（{说明}）")
            return None
        self.上下文.置脚本状态(f"{self.要升级的英雄} 可升级（新版确认窗，{说明}）")
        return 点

    def _提交新版确认窗(self, 点: tuple[int, int]) -> bool:
        x, y = 点
        # 账号模式护栏：只有新手号程序自己升王；大号的王由用户升。
        # 不走「点击工人操作按钮」：它整屏查付费词，英雄窗里固定有一条
        # 「使用黄金令牌最高可省」，会把每次升王都拦下。按钮区内的宝石/
        # 令牌/锤子词已由新版确认窗识别排除。
        允许升王 = getattr(self.上下文, "允许升王", None)
        if not (callable(允许升王) and 允许升王()):
            self.安全跳过 = True
            self.上下文.置脚本状态(
                f"当前账号模式不由程序升王，{self.要升级的英雄}留给用户自己升"
            )
            self.关闭英雄升级页面()
            return False
        点安全 = getattr(self.上下文, "点击已确认安全按钮", None)
        已点 = bool(点安全(x, y, 延时=1000)) if callable(点安全) else False
        if not 已点:
            self.安全跳过 = True
            self.上下文.置脚本状态(
                f"{self.要升级的英雄}确认按钮点击被拒绝（账号模式或安全层），未升级"
            )
            self.关闭英雄升级页面()
            return False
        self.上下文.脚本延时(600)
        try:
            看 = self._新版确认窗识别器()
            仍在, _, _ = 看._识别直接升级确认弹窗()
            没成 = 确认后没成(getattr(看, "_整屏字", None))      # 换成「缺资源」「工人都在忙」的窗也是没升成
            if 没成 and not 仍在:
                仍在, self.跳过原因 = True, "工人都在忙" if re.search(r"工人|大师|空闲", 没成) else "资源不足"
        except Exception:
            记录当前异常()
            仍在 = False
        if 仍在:
            self.安全跳过 = True
            self.上下文.置脚本状态(
                f"点了{self.要升级的英雄}确认后窗口还在（可能缺工人或资源），关闭跳过"
            )
            self.关闭英雄升级页面()
            return False
        self.上下文._最近存在合法消耗 = True
        self.上下文.置脚本状态(f"已提交[{self.要升级的英雄}]升级")
        识别页面 = getattr(self.上下文, "识别点击画面", None)
        if callable(识别页面):
            try:
                try:
                    结果 = 识别页面(强制=True)
                except TypeError:
                    结果 = 识别页面()
            except Exception:
                记录当前异常()
                结果 = None
            if self._是建造菜单展开(结果):
                self._收起剩下的建造菜单()
            elif not (
                getattr(结果, "页面", "") == "主世界主页"
                and getattr(结果, "世界", "") == "主世界"
            ):
                self.关闭英雄升级页面()
        return True

    @staticmethod
    def _是建造菜单展开(页面结果) -> bool:
        页面 = str(getattr(页面结果, "页面", "") or "")
        if 页面 == "建造菜单展开":
            return True
        依据 = tuple(getattr(页面结果, "依据", ()) or ())
        return 页面 == "未知" and any("建造菜单展开候选" in str(项) for 项 in 依据)

    def _收起剩下的建造菜单(self) -> bool:
        """从「建筑和英雄」抽屉点英雄进详情，关掉详情后抽屉还在：点抽屉红叉收起。

        rc246：12/17 19:00~19:08 每次都在这里判「未回主页」进安全待命，
        连续 3 次，每次白等一分多钟。抽屉的红叉是已确认的安全按钮。
        """
        from 任务流程.建造菜单公共 import 建造菜单助手

        self.上下文.置脚本状态("英雄详情已关，右侧建造菜单还开着，点红叉收起")
        try:
            建造菜单助手(self)._公共_关闭建造菜单(
                self.上下文, ESC说明="英雄详情关闭后收起建造菜单"
            )
        except Exception as 异常:
            self.上下文.页面恢复失败 = True
            self.上下文.置脚本状态(f"收起建造菜单失败：{异常}")
            return False
        识别页面 = getattr(self.上下文, "识别点击画面", None)
        if not callable(识别页面):
            self.上下文.页面恢复失败 = True
            return False
        结果 = None
        for 次 in range(3):
            if 次:
                self.上下文.脚本延时(500)
            try:
                try:
                    结果 = 识别页面(强制=True)
                except TypeError:
                    结果 = 识别页面()
            except Exception:
                记录当前异常()
                结果 = None
            if (
                getattr(结果, "页面", "") == "主世界主页"
                and getattr(结果, "世界", "") == "主世界"
            ):
                self.上下文.页面恢复失败 = False
                self.上下文.置脚本状态("建造菜单已收起，回到主世界主页")
                return True
        self.上下文.页面恢复失败 = True
        self.上下文.置脚本状态(
            f"收起建造菜单后仍不在主页（{getattr(结果, '页面', '未知')}），禁止继续点击"
        )
        return False

    def 关闭英雄升级页面(self):
        """安全关闭英雄升级界面，禁止使用返回键退出游戏。"""
        关闭升级面板 = getattr(self.上下文, "关闭升级详情弹窗", None)
        # 普通升级护栏会主动跳过已确认的英雄详情，避免把它当成普通
        # 建筑页误关。英雄专用收尾在此情况下必须直接继续识别英雄页的
        # 关闭点，不能把“普通关闭器返回 False”当成安全失败。
        当前是英雄详情 = False
        try:
            获取图像 = getattr(getattr(self.上下文, "op", None), "获取屏幕图像cv", None)
            识别英雄详情 = getattr(self.上下文, "_当前画面是英雄升级详情", None)
            if callable(获取图像) and callable(识别英雄详情):
                try:
                    当前画面 = 获取图像(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    当前画面 = 获取图像(0, 0, 800, 600)
                当前是英雄详情 = bool(识别英雄详情(当前画面))
        except Exception as 异常:
            self.上下文.置脚本状态(f"英雄详情页面预检失败：{异常}")

        if callable(关闭升级面板) and not 当前是英雄详情:
            try:
                if 关闭升级面板() is False:
                    self.上下文.页面恢复失败 = True
                    self.上下文.置脚本状态(
                        "英雄升级详情面板关闭未被安全层接受，停止后续操作"
                    )
                    return False
            except Exception as 异常:
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态(f"英雄升级详情面板关闭失败：{异常}")
                return False
            if getattr(self.上下文, "页面恢复失败", False):
                return False
        elif 当前是英雄详情:
            self.上下文.置脚本状态(
                "已确认英雄升级详情，跳过普通升级关闭器，交由英雄专用关闭点处理"
            )

        # 当前国际服测试服的英雄详情 X 关闭后，英雄殿堂列表仍可能留在
        # 主世界上方。旧逻辑继续寻找屏幕最右侧红色 X，实机已证明会把
        # HUD 相似图标当成关闭点；先用本任务已确认的顶部英雄入口关闭，
        # 再用 OCR 和主页识别双重复核。
        if self._英雄殿堂文本仍在():
            return self._安全关闭英雄殿堂入口()

        # 英雄列表/详情页没有专用关闭按钮时，只点已知的主世界空白区域；
        # 不再用 Android BACK，避免过渡帧把它解释为退出游戏。
        获取图像 = getattr(getattr(self.上下文, "op", None), "获取屏幕图像cv", None)
        点击 = getattr(self.上下文, "点击", None)
        if callable(获取图像) and callable(点击):
            for _ in range(3):
                try:
                    try:
                        画面 = 获取图像(0, 0, 800, 600, 强制刷新=True)
                    except TypeError:
                        画面 = 获取图像(0, 0, 800, 600)
                    关闭点 = self._检测英雄殿堂关闭点(画面)
                    if 关闭点 is not None:
                        self.上下文.置脚本状态(
                            f"识别英雄殿堂关闭X，安全点击{关闭点[0]},{关闭点[1]}；"
                            "禁止点击立即完成和宝石"
                        )
                        点击安全 = getattr(self.上下文, "点击已确认安全按钮", None)
                        if callable(点击安全):
                            if not 点击安全(关闭点[0], 关闭点[1], 延时=350):
                                self.上下文.页面恢复失败 = True
                                return False
                        else:
                            if 点击(关闭点[0], 关闭点[1], 延时=350, 是否精确点击=True) is False:
                                self.上下文.页面恢复失败 = True
                                self.上下文.置脚本状态(
                                    "英雄殿堂关闭按钮点击被安全层拒绝，停止后续操作"
                                )
                                return False
                        self.上下文.脚本延时(350)
                        # 详情 X 关闭后如露出新版右侧英雄列表，交给专用
                        # OCR/安全收起流程；不能再向固定地图坐标盲点。
                        try:
                            try:
                                新画面 = 获取图像(0, 0, 800, 600, 强制刷新=True)
                            except TypeError:
                                新画面 = 获取图像(0, 0, 800, 600)
                            if self._检测英雄殿堂关闭点(新画面) is not None:
                                continue
                        except Exception:
                            记录当前异常()
                            continue
                        if self._英雄殿堂文本仍在():
                            return self._安全关闭英雄殿堂入口()
                        识别页面 = getattr(self.上下文, "识别点击画面", None)
                        if callable(识别页面):
                            try:
                                try:
                                    页面结果 = 识别页面(强制=True)
                                except TypeError:
                                    页面结果 = 识别页面()
                            except Exception as 异常:
                                self.上下文.页面恢复失败 = True
                                self.上下文.置脚本状态(
                                    f"英雄殿堂关闭后主页复核失败：{异常}"
                                )
                                return False
                            if self._是建造菜单展开(页面结果):
                                return self._收起剩下的建造菜单()
                            if not (
                                getattr(页面结果, "页面", "") == "主世界主页"
                                and getattr(页面结果, "世界", "") == "主世界"
                            ):
                                self.上下文.页面恢复失败 = True
                                self.上下文.置脚本状态(
                                    "英雄殿堂关闭后未确认主世界主页，禁止继续点击"
                                )
                                return False
                        self.上下文.页面恢复失败 = False
                        return True

                    self.上下文.置脚本状态(
                        "英雄殿堂关闭点未确认，禁止点击地图或英雄卡片"
                    )
                    return False
                except Exception as 异常:
                    self.上下文.置脚本状态(f"英雄升级详情收尾失败：{异常}")
                    return False
        if callable(点击):
            self.上下文.页面恢复失败 = True
            置状态 = getattr(self.上下文, "置脚本状态", None)
            if callable(置状态):
                置状态("当前页面没有已识别的英雄列表或关闭X；禁止盲点地图区域")
            return False

        # 缺少安全关闭器时不能用原始 ESC 兜底；CoC 根页面会把 ESC/BACK
        # 解释为退出游戏。若调用方提供了已确认面板的受限关闭器，仍可
        # 使用该安全通道完成兼容收尾。
        安全返回键 = getattr(self.上下文, "安全返回键", None)
        if callable(安全返回键):
            return bool(
                安全返回键("关闭英雄升级页面", 已确认可关闭面板=True)
            )
        self.上下文.置脚本状态(
            "未提供英雄升级安全关闭器，禁止发送ESC；保留当前页面等待人工确认"
        )
        return False

