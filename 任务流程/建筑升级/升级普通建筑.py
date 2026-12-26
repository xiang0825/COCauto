from 工具包.异常记录 import 记录当前异常
import re
import cv2
import numpy as np

from 任务流程.基础任务框架 import 任务上下文, 基础任务
from 任务流程.建筑升级.升级安全识别 import 定位安全升级按钮, 确认后没成, 费用数字发红

class 升级按钮定位失败错误(Exception):
    """当英雄不可升级时抛出的异常"""
    def __init__(self):
        super().__init__("升级按钮定位失败")
        # self.英雄名称 = 英雄名称

    # def __str__(self):
    #     return f"英雄[{self.英雄名称}]不可升级"

class 升级普通建筑任务(基础任务):
    """自动检测并升级指定英雄"""

    # 当前国际服的资源升级按钮在逻辑画布约 x=450..530；右侧
    # x=535..620 是“立即完成/宝石”卡片。旧版本从 x=520 开始裁剪，
    # 会把真实的“升级”按钮排除，随后误判为资源不足并发送返回键。
    # 这里保留升级卡片主体，同时不覆盖右侧宝石入口。
    升级确认区域 = (440, 465, 535, 570)

    def __init__(self, 上下文: '任务上下文',要升级的建筑):
        super().__init__(上下文)
        # 升级相似度阈值
        self.相似度阈值 = 0.8
        self.要升级的建筑= 要升级的建筑
        self.安全跳过 = False
        self.跳过原因: str = ""

    def 执行(self) -> bool:
        """检查"""
        try:

            self.上下文.置脚本状态(f"正在尝试升级[{self.要升级的建筑}] ")

            # 升大本营没有回头路：名单里漏过来的，在这里最后再核对一次。
            from 模块 import 本级进度

            if 本级进度.是大本营(self.要升级的建筑):
                可以, 原因 = 本级进度.可以升大本营()
                if not 可以:
                    self.上下文.置脚本状态(f"先不升大本营：{原因}")
                    self.安全跳过 = True
                    self.跳过原因 = "这一本还没全满"
                    self._安全关闭当前建筑面板()
                    return False

            # 建议升级列表可能仍保留已经占用工人的项目。该项目被选中后
            # 画面会显示“正在进行升级”和“立即完成”，其中的锤子图标是
            # 宝石入口，不是新的升级按钮；必须在第一次点击前直接跳过。
            if self._当前已在升级中():
                self.上下文.置脚本状态(
                    f"{self.要升级的建筑} 已在升级中，禁止点击立即完成/宝石入口"
                )
                self.安全跳过 = True
                self.跳过原因 = "已在升级"
                self._安全关闭当前建筑面板()
                return False
            if self._当前是英雄或研究详情():
                self.上下文.置脚本状态(
                    f"{self.要升级的建筑} 当前为英雄/研究详情卡，禁止普通建筑模板点击"
                )
                self.安全跳过 = True
                self.跳过原因 = "非普通建筑详情"
                self._安全关闭当前建筑面板()
                return False

            # 新版右侧“建筑和英雄”抽屉点击建筑后会直接弹出“将XXX升至N级？”确认窗，
            # 绿色资源确认按钮写着“确认”+数字费用（左侧蓝色是建筑之锤，绝不触碰）。
            直接确认结果 = self._尝试提交直接确认弹窗()
            if 直接确认结果 is not None:
                return 直接确认结果

            可升级, 坐标 = self.是否出现图片(
                "建筑升级界面锤子.bmp|建筑升级界面锤子[1].bmp",
                (0,0,800,600),
                self.相似度阈值
            )

            if 可升级:
                # 全屏锤子模板也可能命中英雄/研究详情卡上的图标。普通
                # 建筑只有在底部资源卡片出现明确“升级/升級”文字时才允许
                # 使用模板坐标；没有文字证据就停止，不能把研究或宝石卡
                # 当成升级入口。
                OCR升级坐标 = self._OCR定位升级按钮()
                if OCR升级坐标 is None:
                    self.上下文.置脚本状态(
                        "锤子模板命中但未找到底部资源升级文字，禁止误点研究/宝石入口"
                    )
                    self.安全跳过 = True
                    self._安全关闭当前建筑面板()
                    return False
                self.上下文.置脚本状态("定位到升级按钮")

                # 第一次点击只会进入升级/详情操作区，不能据此判定已经升级。
                x, y = OCR升级坐标
                if self.上下文.点击(x, y, ) is False:
                    self.上下文.置脚本状态("建筑升级入口点击被安全层拒绝，停止当前目标")
                    self.安全跳过 = True
                    self._安全关闭当前建筑面板()
                    return False

                # 资源不足时，详情页仍然会显示锤子图标，但确认按钮是灰色。
                # 先检查确认区的绿色可用状态，避免把打开详情页误报成成功。
                if not self._升级确认按钮可用():
                    self.上下文.置脚本状态("升级确认按钮不可用，可能资源不足或建筑已在升级")
                    self.安全跳过 = True
                    self.跳过原因 = "资源不足"
                    self._安全关闭当前建筑面板()
                    return False

                确认点 = self._定位升级确认按钮()
                if 确认点 is None:
                    self.上下文.置脚本状态("未定位到绿色升级确认按钮，禁止点击宝石或其他入口")
                    self.安全跳过 = True
                    self._安全关闭当前建筑面板()
                    return False
                if self.上下文.点击(*确认点, 延时=1000, 是否精确点击=True) is False:
                    self.上下文.置脚本状态("建筑升级确认点击被安全层拒绝，禁止报告提交成功")
                    self.安全跳过 = True
                    self._安全关闭当前建筑面板()
                    return False

                # 点击后再次验证：按钮仍在表示点击没有提交升级。
                if self._升级确认按钮可用():
                    self.上下文.置脚本状态("点击升级后确认按钮仍可用，未检测到升级提交")
                    self.安全跳过 = True
                    self._安全关闭当前建筑面板()
                    return False

                self.上下文._最近存在合法消耗 = True
                return True
            else:
                # 新版国际服的升级卡片图标会随分辨率/主题缩放，旧锤子
                # 模板可能低于阈值；优先用底部卡片中的 OCR“升级”文字
                # 定位，仍然只允许点击明确的升级入口。
                OCR坐标 = self._OCR定位升级按钮()
                if OCR坐标 is None:
                    OCR坐标 = self._局部模板定位升级按钮()
                if OCR坐标 is None:
                    raise 升级按钮定位失败错误()
                self.上下文.置脚本状态(
                    f"升级入口定位成功{OCR坐标[0]},{OCR坐标[1]}"
                )
                if self.上下文.点击(*OCR坐标) is False:
                    self.上下文.置脚本状态("建筑升级入口点击被安全层拒绝，停止当前目标")
                    self.安全跳过 = True
                    self._安全关闭当前建筑面板()
                    return False

                if not self._升级确认按钮可用():
                    self.上下文.置脚本状态("升级确认按钮不可用，可能资源不足或建筑已在升级")
                    self.安全跳过 = True
                    self.跳过原因 = "资源不足"
                    self._安全关闭当前建筑面板()
                    return False

                确认点 = self._定位升级确认按钮()
                if 确认点 is None:
                    self.上下文.置脚本状态("未定位到绿色升级确认按钮，禁止点击宝石或其他入口")
                    self.安全跳过 = True
                    self._安全关闭当前建筑面板()
                    return False
                if self.上下文.点击(*确认点, 延时=1000, 是否精确点击=True) is False:
                    self.上下文.置脚本状态("建筑升级确认点击被安全层拒绝，禁止报告提交成功")
                    self.安全跳过 = True
                    self._安全关闭当前建筑面板()
                    return False
                if self._升级确认按钮可用():
                    self.上下文.置脚本状态("点击升级后确认按钮仍可用，未检测到升级提交")
                    self.安全跳过 = True
                    self._安全关闭当前建筑面板()
                    return False
                self.上下文._最近存在合法消耗 = True
                return True

        except 升级按钮定位失败错误 as e:
            # 统一处理不可升级情况：关闭页面 + 状态记录
            self.安全跳过 = True
            self.跳过原因 = "未定位升级按钮"
            self._安全关闭当前建筑面板()
            self.上下文.置脚本状态(f"{e}，已安全跳过当前目标")
            return False

        except Exception as e:
            # 其他异常统一处理
            记录当前异常()
            self.异常处理(e)
            return False

    def _安全关闭当前建筑面板(self) -> bool:
        """关闭当前建筑/升级选中面板，失败时不发送 ESC。"""
        关闭器 = getattr(self.上下文, "关闭升级详情弹窗", None)
        if callable(关闭器):
            try:
                关闭器()
            except Exception as 异常:
                self.上下文.置脚本状态(
                    f"升级详情关闭器未完成，改用安全地图空白点：{异常}"
                )
        # 详情弹窗关闭器只负责 X 层；即使它返回成功，底层仍可能
        # 留着建筑选中卡片（实机表现为“实验室(16级)”面板）。
        # 因此每个已知的建筑失败分支都再清一次安全地图空白点。
        关闭成功 = bool(self.关闭建筑升级页面())
        if not 关闭成功:
            return False

        # 关闭详情器可能因为首帧残留层把 ``页面恢复失败`` 置为真；
        # 下面的安全地图空白点击成功后，必须重新用当前帧确认主页，
        # 否则上层会把已经恢复的页面当成致命导航失败，建筑任务无法
        # 收敛到安全跳过并会再次进入同一建议列表。
        识别 = getattr(self.上下文, "识别点击画面", None)
        if callable(识别):
            try:
                try:
                    结果 = 识别(强制=True)
                except TypeError:
                    结果 = 识别()
            except Exception as 异常:
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态(f"建筑升级收尾主页复核失败：{异常}")
                return False
            if (
                getattr(结果, "页面", "") == "主世界主页"
                and getattr(结果, "世界", "") == "主世界"
            ):
                self.上下文.页面恢复失败 = False
                self.上下文.置脚本状态(
                    "建筑升级面板已关闭并重新确认主世界，允许安全跳过当前目标"
                )
                return True
            self.上下文.页面恢复失败 = True
            self.上下文.置脚本状态(
                "建筑升级面板已点击关闭但未确认主世界，禁止继续点击"
            )
            return False
        return True

    _直接确认危险词 = (
        "建筑之锤", "建築之錘", "之锤", "之錘", "之书", "之書",
        "宝石", "寶石", "立即", "购买", "購買", "加速", "令牌",
        "黄金", "黃金", "hammer", "book", "gem", "gems", "pass", "buy",
    )

    def _识别直接升级确认弹窗(self) -> tuple[bool, tuple[int, int] | None, str]:
        """识别新版“将XXX升至N级？”直接确认弹窗并定位安全绿色资源确认按钮。

        返回 ``(是确认弹窗, 绿色按钮坐标或None, 说明)``：
        - 严格要求顶部标题含“升至”且不含“正在进行升级/立即完成”；
        - 只接受亮绿色按钮（绿占比>=0.35 且 蓝占比<=0.08），100% 排除左侧蓝色“建筑之锤”、
          灰色资源不足按钮和右侧深色“升级时间”信息卡；
        - 按钮区内严禁出现锤/书/宝石/黄金令牌词，必须包含 >=3 位资源费用数字且非红字。
        """
        op = getattr(self.上下文, "op", None)
        取图 = getattr(op, "获取屏幕图像cv", None)
        if not callable(取图):
            return False, None, ""
        try:
            图 = 取图(0, 0, 800, 600, 强制刷新=True)
        except TypeError:
            try:
                图 = 取图(0, 0, 800, 600)
            except Exception:
                记录当前异常()
                return False, None, ""
        except Exception:
            记录当前异常()
            return False, None, ""
        if 图 is None or not hasattr(图, "shape") or len(图.shape) < 3:
            return False, None, ""
        try:
            OCR结果 = self.执行OCR识别((0, 0, 800, 600))
        except Exception:
            记录当前异常()
            return False, None, ""
        self._整屏字 = OCR结果
        if not OCR结果:
            return False, None, ""

        项列表 = []
        全文片段 = []
        顶部有升至 = False
        for 项 in OCR结果:
            if not isinstance(项, (list, tuple)) or len(项) < 2 or not 项[0]:
                continue
            文 = str(项[1] or "").replace(" ", "").replace("\n", "")
            if not 文:
                continue
            全文片段.append(文)
            try:
                xs = [float(p[0]) for p in 项[0]]
                ys = [float(p[1]) for p in 项[0]]
            except (TypeError, ValueError, IndexError):
                continue
            x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            项列表.append((x1, y1, x2, y2, cx, cy, 文))
            if y2 <= 95 and 160 <= cx <= 680 and ("升至" in 文 or "upgradeto" in 文.lower()):
                顶部有升至 = True

        全文 = "".join(全文片段)
        if not 顶部有升至:
            if "部落城堡" in str(getattr(self, "要升级的建筑", "") or ""):
                from 任务流程.建筑升级.重建城堡 import 重建按钮

                return 重建按钮(图, 项列表)
            return False, None, ""
        期望名称 = getattr(self, "要升级的建筑", None)
        from 模块.名称识别 import 标题相符
        if 期望名称 and not 标题相符(期望名称, OCR结果):
            return True, None, "详情标题与目标不符或无法确认"
        if any(禁 in 全文 for 禁 in ("正在进行升级", "正在進行升級", "立即完成")):
            return False, None, ""

        高, 宽 = int(图.shape[0]), int(图.shape[1])
        hsv = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
        for _x1, _y1, _x2, _y2, cx, cy, 文 in 项列表:
            if 文 not in {"确认", "確認", "升级", "升級", "confirm"}:
                continue
            if not (350 <= cx <= 645 and 470 <= cy <= 535):
                continue
            bx1 = max(0, min(宽 - 1, int(cx - 64)))
            by1 = max(0, min(高 - 1, int(cy - 18)))
            bx2 = max(bx1 + 1, min(宽, int(cx + 64)))
            by2 = max(by1 + 1, min(高, int(cy + 58)))
            区域hsv = hsv[by1:by2, bx1:bx2]
            if 区域hsv.size == 0:
                continue
            绿占比 = float(np.mean(
                (区域hsv[:, :, 0] >= 35) & (区域hsv[:, :, 0] <= 85)
                & (区域hsv[:, :, 1] >= 90) & (区域hsv[:, :, 2] >= 100)
            ))
            蓝占比 = float(np.mean(
                (区域hsv[:, :, 0] >= 95) & (区域hsv[:, :, 0] <= 135)
                & (区域hsv[:, :, 1] >= 90) & (区域hsv[:, :, 2] >= 100)
            ))
            # 亮绿色按钮（实机 ~0.75）直接过滤掉左侧蓝色建筑之锤（蓝 ~0.82）与灰色不足按钮
            if 绿占比 < 0.35 or 蓝占比 > 0.08:
                continue
            # 检查按钮内数字是否发红（资源不足）
            费用带 = hsv[max(by1, int(cy + 6)):by2, bx1:bx2]
            if 费用带.size > 0:
                红占比 = float(np.mean(
                    ((费用带[:, :, 0] <= 10) | (费用带[:, :, 0] >= 170))
                    & (费用带[:, :, 1] >= 130) & (费用带[:, :, 2] >= 130)
                ))
                if 红占比 >= 0.12:
                    continue
            if 费用数字发红(hsv, 项列表, bx1, by1, bx2, by2):
                continue
            按钮内词 = [
                o文 for ox1, oy1, ox2, oy2, ocx, ocy, o文 in 项列表
                if (bx1 - 12) <= ocx <= (bx2 + 12) and (by1 - 8) <= ocy <= (by2 + 8)
            ]
            按钮串 = "".join(按钮内词).lower()
            if any(危 in 按钮串 for 危 in self._直接确认危险词):
                continue
            费用匹配 = re.search(r"\d{3,}", 按钮串)
            if not 费用匹配:
                continue
            点击点 = (round(cx), min(545, round(cy + 20)))
            return True, 点击点, f"费用={费用匹配.group(0)} 绿占比={绿占比:.2f}"

        return True, None, "未找到可用的绿色资源确认按钮（可能资源不足）"

    def _尝试提交直接确认弹窗(self) -> bool | None:
        """若当前已是“将XXX升至N级？”确认窗，直接安全提交并返回 True/False；非该页面返回 None。"""
        是弹窗, 绿按钮点, 说明 = self._识别直接升级确认弹窗()
        if not 是弹窗:
            return None
        if 绿按钮点 is None:
            self.上下文.置脚本状态(
                f"{self.要升级的建筑} 升级确认窗不可安全提交（{说明}），关闭弹窗跳过"
            )
            self.安全跳过 = True
            self.跳过原因 = "标题和目标对不上" if "标题" in 说明 else "资源不足"
            self._安全关闭当前建筑面板()
            return False

        self.上下文.置脚本状态(
            f"检测到[{self.要升级的建筑}]升级确认弹窗（{说明}），点击安全绿色资源确认按钮{绿按钮点[0]},{绿按钮点[1]}"
        )
        安全点击 = getattr(self.上下文, "点击已确认安全按钮", None)
        if callable(安全点击):
            点击结果 = 安全点击(绿按钮点[0], 绿按钮点[1], 延时=1000)
        else:
            点击结果 = self.上下文.点击(绿按钮点[0], 绿按钮点[1], 延时=1000, 是否精确点击=True)
        if 点击结果 is False:
            self.上下文.置脚本状态("建筑升级确认弹窗绿色按钮点击被安全层拒绝")
            self.安全跳过 = True
            self._安全关闭当前建筑面板()
            return False

        self.上下文.脚本延时(600)
        self._整屏字 = None
        仍在弹窗, _, _ = self._识别直接升级确认弹窗()
        没成 = 确认后没成(self._整屏字)
        if 没成 and not 仍在弹窗:
            self.上下文.置脚本状态(f"[{self.要升级的建筑}]没升成：弹出「{没成}」，关掉跳过")
            self.安全跳过 = True
            # 工人都在忙不能记成资源不足：那样会六小时不再点它
            self.跳过原因 = "工人都在忙" if re.search(r"工人|大师|空闲", 没成) else "资源不足"
            self._安全关闭当前建筑面板()
            return False
        if 仍在弹窗:
            self.上下文.置脚本状态(
                f"点击[{self.要升级的建筑}]绿色确认后弹窗仍未关闭，可能资源不足或工人已满，安全关闭跳过"
            )
            self.安全跳过 = True
            self.跳过原因 = "资源不足"
            self._安全关闭当前建筑面板()
            return False

        # 提交成功后若底层仍露着“建造菜单展开”（注意建造菜单识别需两帧一致，首帧可能返回
        # 未知+依据含“建造菜单展开候选”），最多复核 2 帧并顺手点右上角红X收起，避免后续卡安全待命。
        try:
            识别 = getattr(self.上下文, "识别点击画面", None)
            if callable(识别):
                for _ in range(2):
                    结果 = 识别(强制=True)
                    页 = str(getattr(结果, "页面", "") or "")
                    依据 = str(getattr(结果, "依据", "") or "")
                    if 页 == "建造菜单展开" or "建造菜单展开" in 依据:
                        from 任务流程.建造菜单公共 import 建造菜单助手

                        建造菜单助手(self)._公共_关闭建造菜单(
                            self.上下文, ESC说明="提交建筑升级后收起建造菜单"
                        )
                        self.上下文.脚本延时(350)
                        break
                    if 页 == "主世界主页":
                        break
                    self.上下文.脚本延时(180)
        except Exception:
            记录当前异常()

        self.上下文._最近存在合法消耗 = True
        self.上下文.置脚本状态(f"已成功提交[{self.要升级的建筑}]升级（{说明}）")
        return True

    def _升级确认按钮可用(self) -> bool:
        """检查普通建筑升级确认区是否呈现可点击的绿色按钮。"""
        return self._定位升级确认按钮() is not None

    def _当前已在升级中(self) -> bool:
        """识别已占用工人的详情面板，阻止把宝石按钮当升级按钮。"""
        try:
            OCR结果 = self.执行OCR识别((0, 0, 800, 600))
        except Exception:
            记录当前异常()
            return False
        文本 = " ".join(
            str(项[1]) for 项 in OCR结果 or []
            if isinstance(项, (list, tuple)) and len(项) > 1
        ).replace(" ", "").replace("\n", "")
        return any(状态 in 文本 for 状态 in (
            "正在进行升级", "正在進行升級", "正在进行升級", "正在進行升级",
        ))

    def _当前是英雄或研究详情(self) -> bool:
        """识别英雄/研究详情卡，避免普通建筑锤子模板误命中。"""
        try:
            OCR结果 = self.执行OCR识别((0, 0, 800, 600))
        except Exception:
            记录当前异常()
            return False
        文本 = " ".join(
            str(项[1]) for 项 in OCR结果 or []
            if isinstance(项, (list, tuple)) and len(项) > 1
        ).replace(" ", "").replace("\n", "")
        有研究 = "研究" in 文本 or "研究" in 文本
        有等待或等级 = any(状态 in 文本 for 状态 in (
            "等待", "等級", "等级", "級",
        ))
        return 有研究 and 有等待或等级

    def _定位升级确认按钮(self) -> tuple[int, int] | None:
        """仅在 OCR 同时确认按钮文字、费用金额和资源币种时返回坐标。"""
        try:
            OCR结果 = self.执行OCR识别((0, 0, 800, 600))
        except Exception:
            记录当前异常()
            return None
        from 模块.名称识别 import 标题相符
        目标 = getattr(self, "要升级的建筑", None)
        if 目标 and not 标题相符(目标, OCR结果):
            self.上下文.置脚本状态("建筑名称不一致或未知，不确认")
            return None
        坐标 = 定位安全升级按钮(
            OCR结果,
            按钮区域=(360, 465, 535, 570),
            费用区域=(340, 380, 535, 515),
            按钮标签={"升级", "升級"},
        )
        if 坐标 is None:
            self.上下文.置脚本状态(
                "OCR未能同时确认建筑升级按钮、资源金额和金币/圣水/黑油，禁止点击"
            )
        return 坐标

    def _OCR定位升级按钮(self) -> tuple[int, int] | None:
        """在底部建筑操作卡片中定位“升级/升級”文本中心。

        只接受逻辑画布 y>=430 的短文本，排除顶部“升级中”、
        “立即完成”和升级列表标题，避免 OCR 文字误触其他入口。
        """
        try:
            OCR结果 = self.执行OCR识别((0, 0, 800, 600))
        except Exception:
            记录当前异常()
            return None
        for 识别项 in OCR结果 or []:
            if not isinstance(识别项, (list, tuple)) or len(识别项) < 2:
                continue
            框, 文本 = 识别项[0], str(识别项[1] or "")
            文本 = 文本.replace(" ", "").replace("\n", "")
            if 文本 not in {"升级", "升級"}:
                continue
            try:
                xs = [float(点[0]) for 点 in 框]
                ys = [float(点[1]) for 点 in 框]
                中心x = (min(xs) + max(xs)) / 2
                # 2 按钮建筑的“升级”约在 x=440..520；3/4 按钮建筑（英雄殿堂/铁匠铺/战宠小屋/
                # 兵营/法术工厂）的“升级”按钮居中偏左约在 x=330..440。严格保留右边界 <=530
                # 防止越界触碰右侧宝石/加速入口，且要求文字精确为“升级/升級”。
                if min(ys) < 430 or not 330 <= 中心x <= 530:
                    continue
                return (round((min(xs) + max(xs)) / 2), round((min(ys) + max(ys)) / 2))
            except (TypeError, ValueError, IndexError):
                continue
        return None

    def _局部模板定位升级按钮(self) -> tuple[int, int] | None:
        """在底部升级卡片区域用缩放模板定位升级图标。

        新版 UI 的卡片图标尺寸与旧模板略有差异；把搜索范围限制在
        主世界选中建筑后的升级卡片，避免把地图中相似的锤子/图标误当
        成升级入口。OCR 必须同时确认同一卡片中的“升级”文字，且模板
        匹配点始终留在资源升级卡片内，不能触及右侧宝石卡片。
        """
        try:
            if self._OCR定位升级按钮() is None:
                return None
            # 宝石/立即完成卡片从 x=535 左右开始；模板回退只能在资源
            # 升级卡片内搜索，不能向右越过这条边界。
            区域 = (475, 405, 530, 535)
            图像 = self.上下文.op.获取屏幕图像cv(*区域)
            执行最佳匹配 = getattr(self.模板识别, "执行最佳匹配", None)
            if not callable(执行最佳匹配):
                return None
            分数, (x, y), _ = 执行最佳匹配(
                图像,
                "建筑升级界面锤子.bmp|建筑升级界面锤子[1].bmp",
            )
            if float(分数) < 0.64:
                return None
            点击坐标 = (区域[0] + int(x), 区域[1] + int(y))
            if not (区域[0] <= 点击坐标[0] <= 区域[2] <= 530):
                return None
            if not (区域[1] <= 点击坐标[1] <= 区域[3]):
                return None
            self.上下文.置脚本状态(f"缩放模板定位升级图标，匹配度{分数:.2f}")
            return 点击坐标
        except Exception:
            记录当前异常()
            return None

    def 关闭建筑升级页面(self):
        """关闭升级界面；若底层是展开的建造菜单抽屉，优先走右上角关闭X而不是点空白地图。"""
        当前页 = str(
            getattr(getattr(self.上下文, "_最近点击页面结果", None), "页面", "") or ""
        )
        if 当前页 == "建造菜单展开":
            try:
                from 任务流程.建造菜单公共 import 建造菜单助手

                建造菜单助手(self)._公共_关闭建造菜单(
                    self.上下文, ESC说明="关闭建筑升级后的建造菜单"
                )
                self.上下文.脚本延时(300)
                self.上下文.置脚本状态("建筑升级底层建造菜单已通过右上角关闭X安全收起")
                return True
            except Exception as 异常:
                self.上下文.置脚本状态(f"关闭建造菜单失败，回退空白点关闭：{异常}")
        # 建筑详情/升级卡片没有稳定的关闭按钮；在已确认的主世界面板
        # 上点击地图空白处可以关闭卡片。不要用 Android BACK：CoC 在
        # 某些过渡帧会把 BACK 解释为“退出游戏”，出现“确认退出”弹窗，
        # 甚至可能在后续误操作中真正关闭游戏。
        点击 = getattr(self.上下文, "点击", None)
        if callable(点击):
            try:
                # 该点位于当前主世界右侧林地，避开顶部战斗记录、底部
                # 选中卡片、商店和资源入口；不能复用左上方旧点位。
                if 点击(700, 300, 延时=700, 是否精确点击=True) is False:
                    更新后页 = str(
                        getattr(getattr(self.上下文, "_最近点击页面结果", None), "页面", "") or ""
                    )
                    if 更新后页 == "建造菜单展开":
                        from 任务流程.建造菜单公共 import 建造菜单助手

                        建造菜单助手(self)._公共_关闭建造菜单(
                            self.上下文, ESC说明="关闭建筑升级后的建造菜单(护栏回退)"
                        )
                        self.上下文.脚本延时(300)
                        self.上下文.置脚本状态("检测到建造菜单展开，已改用右上角关闭X安全收起")
                        return True
                    self.上下文.页面恢复失败 = True
                    self.上下文.置脚本状态(
                        "建筑升级详情空白区域点击被安全层拒绝，停止后续操作"
                    )
                    return False
                self.上下文.置脚本状态(
                    "建筑升级详情已通过主世界空白区域关闭，禁止发送退出游戏返回键"
                )
                return True
            except Exception as 异常:
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态(f"建筑详情空白区域关闭失败：{异常}")
        安全返回键 = getattr(self.上下文, "安全返回键", None)
        if callable(安全返回键):
            # 本任务刚刚已通过建筑升级入口/确认卡片识别到游戏内面板，
            # 这里关闭的是已确认的游戏面板，不是未知页面；明确授权一次
            # 受限 BACK，避免安全层把正常收尾误判成危险返回。
            if not 安全返回键("关闭建筑升级页面", 已确认可关闭面板=True):
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态(
                    "建筑升级详情安全返回未被接受，保留当前页面并停止后续操作"
                )
                return False
            return True
        else:
            self.上下文.置脚本状态(
                "未提供建筑升级安全关闭器，禁止发送ESC；保留当前页面等待人工确认"
            )
            return False




from typing import Sequence, List, Optional, Tuple


def 提取建议升级建筑名称(
        ocr结果: Sequence[Tuple[list, str, float]],
        最低置信度: float = 0.8,
        排除城墙: bool = True
) -> Optional[List[str]]:
    """
    从 OCR 识别结果中，提取“建议升级”与“其他升级”之间的建筑名称列表。

    处理流程：
    1. 按文本框的 y 坐标自上而下排序
    2. 定位“建议升级”起始位置与“其他升级”结束位置
    3. 过滤低置信度、非建筑文本
    4. 可选排除“城墙”

    :param ocr结果: OCR 识别结果序列，格式为 (坐标框, 文本, 置信度)
    :param 最低置信度: 建筑文本可接受的最低置信度阈值
    :param 排除城墙: 是否排除城墙
    :return: 建筑名称列表，若未找到有效建筑则返回 None
    """

    if not ocr结果:
        return None

    # 1. 按文本框顶部 y 坐标排序
    排序后结果 = sorted(
        ocr结果,
        key=lambda 项: min(点[1] for 点 in 项[0])
    )

    # 2. 定位“建议升级”和“其他升级”的索引
    起始索引, 结束索引 = _定位升级区间(排序后结果)
    if 起始索引 is None or 结束索引 is None:
        return None

    # 3. 提取建筑名称
    建筑名称列表: List[str] = []

    for _, 原始文本, 置信度 in 排序后结果[起始索引 + 1:结束索引]:
        文本 = 原始文本.strip()

        if 置信度 < 最低置信度:
            continue

        if not 看起来像建筑(文本):
            continue

        if 排除城墙 and "城墙" in 文本:
            continue

        建筑名称列表.append(文本)

    return 建筑名称列表 or None


from typing import List, Optional, Sequence, Tuple


def 提取建议升级建筑(
    ocr结果: Sequence[Tuple[list, str, float]],
    最低置信度: float = 0.8,
    排除城墙: bool = True
) -> Optional[List[Tuple[list, str, float]]]:
    """
    从 OCR 识别结果中，提取“建议升级”与“其他升级”之间的建筑条目。

    处理流程：
    1. 按文本框的 y 坐标进行自上而下排序
    2. 定位“建议升级”起始位置与“其他升级”结束位置
    3. 过滤低置信度、非建筑文本
    4. 可选排除“城墙”

    :param ocr结果: OCR 识别结果序列，格式为 (坐标框, 文本, 置信度)
    :param 最低置信度: 建筑文本可接受的最低置信度阈值
    :param 排除城墙: 是否在结果中排除“城墙”
    :return: 建筑条目列表，若未找到有效区间则返回 None
    """

    if not ocr结果:
        return None

    # 1. 按文本框顶部 y 坐标排序（从上到下）
    排序后结果 = sorted(
        ocr结果,
        key=lambda 项: min(点[1] for 点 in 项[0])
    )

    # 2. 定位区间边界
    起始索引, 结束索引 = _定位升级区间(排序后结果)
    if 起始索引 is None or 结束索引 is None:
        return None

    # 3. 提取并过滤建筑文本
    建筑列表: List[Tuple[list, str, float]] = []

    for 坐标框, 原始文本, 置信度 in 排序后结果[起始索引 + 1: 结束索引]:
        文本 = 原始文本.strip()

        if 置信度 < 最低置信度:
            continue

        if not 看起来像建筑(文本):
            continue

        if 排除城墙 and "城墙" in 文本:
            continue

        建筑列表.append((坐标框, 文本, 置信度))

    return 建筑列表 or None

from typing import Optional, Sequence, Tuple


def _定位升级区间(
    ocr结果: Sequence[Tuple[list, str, float]]
) -> Tuple[Optional[int], Optional[int]]:
    """
    在 OCR 结果中定位“建议升级”与“其他升级”文本所在的索引区间。

    :param ocr结果: 已按 y 坐标排序的 OCR 结果
    :return: (起始索引, 结束索引)，若未找到则为 (None, None)
    """

    起始索引: Optional[int] = None
    结束索引: Optional[int] = None

    for 索引, (_, 文本, _) in enumerate(ocr结果):
        # 国际服不同字体/语言包下，建议升级标题可能被 OCR 识别成
        # “建升级”“建議升級”或漏掉中间的“议”。这些都是同一段列表。
        标准文本 = str(文本 or "").replace(" ", "").replace("\n", "")
        是建议升级标题 = (
            "建议升级" in 标准文本
            or "建議升級" in 标准文本
            or "建升级" in 标准文本
            or "建升級" in 标准文本
        )
        if 是建议升级标题:
            起始索引 = 索引
        elif (
            起始索引 is not None
            and ("其他升级" in 标准文本 or "其他升級" in 标准文本)
        ):
            结束索引 = 索引
            break

    # 面板当前滚动位置可能只显示“建议升级”区的一部分，
    # “其他升级”标题暂时不在截图内。此时读取到当前 OCR 末尾，
    # 由名称/置信度过滤器排除金额和状态文本，不再把有效建筑误判为空。
    if 起始索引 is not None and 结束索引 is None:
        结束索引 = len(ocr结果)

    return 起始索引, 结束索引



def 看起来像建筑(文本: str) -> bool:
    """
    判断一段文本是否“语义上可能是建筑名称”。

    过滤规则包括：
    - 长度过短
    - 纯数字 / 金额 / 时间
    - OCR 常见噪声词

    :param 文本: OCR 识别出的文本
    :return: 是否可能是建筑名称
    """

    文本 = 文本.strip()

    # 1. 长度过短（如单字噪声）；蓝卡上的「新」角标读成「回新」「①新」也不是名字
    if len(文本) < 2 or re.fullmatch(r".{0,2}新|\w\W", 文本):
        return False

    # 2. 纯数字（价格、数量），包括空格、逗号、点；宝石图标常粘成一个字（「500 电」）
    #    底下的工人数「1/2」也不是（12/26 菜单只剩要宝石的工人小屋时，点了「1/2」）
    if re.fullmatch(r"\d[\d\s.,]*\D?", 文本) or re.fullmatch(r"[\d\s.,/／]+", 文本):
        return False

    # 3. 时间描述
    if any(单位 in 文本 for 单位 in ("分钟", "秒")):
        return False
    # rc298：「12小时」「21时30分件」这类升级时间也会被当成建筑名；12/19 00:02 把亡灵王子
    # 下面那行「12小时」点开，王被送去升级。去掉数字和时间字后没剩什么的就是时间。
    if re.search(r"[天时分]", 文本) and len(re.sub(r"[\dDoOsS天小时分钟秒件特约钟\s]", "", 文本)) <= 1:
        return False

    # 4. 面板状态/操作标题，不是可点击的建筑名称。
    if 文本 in {
        "可使用", "可用", "升级中", "建升级", "建议升级", "建議升級",
        "其他升级", "其他升級", "移除", "信息", "資訊", "确认", "確定", "免费", "免費",
    }:
        return False

    # 5. 金额或数值格式（如 7.000 / 1,500）
    if re.fullmatch(r"[\d.,]+", 文本):
        return False

    # 6. OCR 已知噪声
    噪声词集合 = {"DRDDY", "批究"}
    if 文本 in 噪声词集合:
        return False

    return True
