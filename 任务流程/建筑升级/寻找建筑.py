from 模块.名称识别 import 同名, 标准名, 英雄OCR关键词, 英雄文本匹配, 规范英雄文本
from 工具包.异常记录 import 记录当前异常
import random
import time
import cv2
import numpy as np

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.夜世界.夜世界打鱼.夜世界基础任务类 import 夜世界基础任务
from 任务流程.建筑升级.升级普通建筑 import 提取建议升级建筑, 提取建议升级建筑名称
from 任务流程.世界跳转.新版界面坐标 import (
    主世界建造菜单,
    新版建造面板OCR区域,
    建造面板外侧安全点,
    锚定,
)


class 资源不足错误(Exception):
    """资源不足异常"""

    def __init__(self, 错误信息):
        super().__init__(错误信息)
        self.错误信息 = 错误信息

    def __str__(self):
        return f"发生了：{self.错误信息}"

from enum import Enum

class 建筑查找模式(Enum):
    指定建筑 = "指定建筑"
    建议升级中的第一个可用建筑 = "建议升级"

class 寻找建筑(夜世界基础任务):
    """自动检测并升级城墙"""

    # “建议升级”列表并不只包含普通建筑。国际服实机中它还会把研究、
    # 攻城器械和部分英雄装备混在同一段列表里；这些项目分别由研究/战斗
    # 或其它任务负责，不能交给普通建筑任务点击。名称来自设置面板的
    # 研究选项，并补充繁体 OCR 常见写法。这里只过滤“明确能判定为非建筑”
    # 的条目，未知名称仍保留给后面的升级按钮文字护栏二次确认。
    非普通建筑名称 = frozenset({
        "復活法術", "复活法术", "复苏法术", "頭號殺手", "头号杀手",
    })
    研究名称 = frozenset({
        "野蛮人", "弓箭手", "哥布林", "巨人", "炸弹人", "气球兵",
        "法师", "天使", "飞龙", "皮卡超人", "飞龙宝宝", "掘地矿工",
        "雷电飞龙", "大雪怪", "龙骑士", "雷霆泰坦", "雷电泰坦", "雷電泰坦", "根蔓骑士",
        "巨矛投手", "陨石戈仑", "亡灵", "野猪骑士", "瓦基丽武神",
        "戈仑石人", "女巫", "熔岩猎犬", "巨石投手", "戈仑冰人",
        "英雄猎手", "守护者学徒", "德鲁伊", "烈焰熔炉", "攻城战车",
        "攻城飞艇", "攻城气球", "攻城训练营", "攻城滚木车", "攻城烈焰车",
        "攻城钻机", "部队发射器", "雷电法术", "疗伤法术", "狂暴法术",
        "弹跳法术", "冰冻法术", "镜像法术", "隐形法术", "回溯法术",
        "复苏法术", "图腾法术", "伤害药水法术", "地震法术", "急速法术",
        "骷髅法术", "蝙蝠法术", "疯狂蔓生法术", "冰障法术",
        # 15～17 本新出的；名字按官网公告（简体页写空中战车、废墟女巫、愤怒法术，繁体页写英勇法術）
        "空中战车", "废墟女巫", "愤怒法术", "英勇法术",
    })

    # 新版 CoC 将建筑升级、英雄等入口集中到右下角“建造”菜单。
    # 按实际 MuMu 画面映射到 800×600 任务画布；点击后仍须由各自的
    # OCR/页面护栏确认目标面板，未确认时绝不滑动或选择升级。
    建筑入口参考坐标 = 主世界建造菜单
    英雄入口参考坐标 = 建筑入口参考坐标
    建造面板OCR区域 = 新版建造面板OCR区域
    英雄列表OCR区域 = 新版建造面板OCR区域
    from 模块.名称识别 import 英雄名称别名, 建筑名称别名
    英雄名称集合 = frozenset(英雄名称别名)

    默认颜色阈值 = {'色差H': 10, '色差S': 10, '色差V': 10, '最少像素数': 150}
    # 固定建筑在当前升级列表中暂不可见时，允许一轮有限扫描后安全
    # 退出；实机审计可临时缩短该值验证收尾，不改变正式默认行为。
    建筑扫描超时秒 = 120.0
    # OCR 扫描必须同时受时间与轮数限制；即使时钟或 mock 延时不前进，
    # 指定建筑未命中也不能无限打开面板、滑动和识别。
    建筑扫描最大轮数 = 80
    甩到底次数 = 5          # 找短活时先快甩到列表最底
    # 建筑面板扫描可能需要完整翻页；监控中心默认 60 秒没有日志就会
    # 判定机器人失去心跳，因此扫描期间必须周期性续报，而不能等到
    # 找到目标或超时收尾时才写下一条日志。
    建筑扫描心跳间隔秒 = 20.0

    def __init__(
        self,
        上下文: '任务上下文',
        建筑名称: str | list | None = None,
        查找模式: 建筑查找模式 = 建筑查找模式.指定建筑,
        排除建筑名称: list[str] | set[str] | None = None,
        禁止英雄: bool = False,
        工期上限分钟: int | None = None,
    ):
        super().__init__(上下文)
        self.查找模式 = 查找模式
        self.排除建筑名称 = set(排除建筑名称 or ())
        # 游戏的「建议升级」会把大本营排在最前面；这一本没全满就当没看见（模块/本级进度.py）
        from 模块 import 本级进度

        if not 本级进度.可以升大本营()[0]:
            self.排除建筑名称.add("大本营")
        # rc279：排位/部落战期间可上场英雄不够时，本轮只升建筑（模块/英雄保留.py）
        self.禁止英雄 = bool(禁止英雄)
        # rc303：留着刷墙的工人只接短活（模块/刷墙工人.py）；None＝不看工期
        self.工期上限分钟 = 工期上限分钟
        self.开始时间 = None
        self.当前建筑: str | None = None  # 新增实例变量，用于保存找到的建筑，然后升级建筑任务读取这个变量，用于根据不同的建筑类型执行升级操作
        self.当前工期秒: int | None = None      # 选中那一行写着要多久
        self.安全跳过 = False


        if 查找模式 == 建筑查找模式.指定建筑:
            # 支持单个建筑名称或多个建筑名称
            if isinstance(建筑名称, str):
                self.建筑列表 = [建筑名称]
            elif isinstance(建筑名称, list):
                self.建筑列表 = 建筑名称
            else:
                raise TypeError("建筑名称必须是字符串或字符串列表")

        elif 查找模式 == 建筑查找模式.建议升级中的第一个可用建筑:
            if 建筑名称 is not None:
                raise ValueError("建议升级模式下，不允许传入建筑名称")

            self.建筑列表 = []  # 由 OCR 决定

        else:
            raise ValueError(f"未知的查找模式: {查找模式}")

    @classmethod
    def _像英雄名(cls, 文本: str) -> bool:
        return any(cls._英雄文本匹配(英雄, str(文本 or "")) for 英雄 in cls.英雄名称集合)

    _规范候选名称 = staticmethod(标准名)

    @classmethod
    def _明确非普通建筑(cls, 文本: str) -> bool:
        """判断建议条目是否明确属于研究/装备/攻城项目。"""
        名称 = cls._规范候选名称(文本)
        if not 名称:
            return True
        if 名称 in {
            cls._规范候选名称(项目)
            for 项目 in cls.非普通建筑名称 | cls.研究名称
        }:
            return True
        # 王由用户自己升级（2026-12-12）；“建议升级”只处理普通建筑。
        # “野人之王”是实机 OCR 漏字。用户明确填写的英雄走 _寻找指定英雄，不受影响。
        if 名称.endswith("人之王") or any(英雄 in 名称 for 英雄 in cls.英雄名称集合):
            return True
        # 这几个词在普通建筑名称中不会作为升级对象出现；保守过滤可
        # 避免把 OCR 得到的研究卡片送入普通建筑点击路径。
        # OCR 可能把研究选项识别成繁体或只保留核心词，例如实机出现
        # 的“雷電泰坦”。这些词不会出现在普通建筑名中，必须在进入
        # 建筑面板点击路径前拦截，避免打开研究详情后再由按钮护栏兜底。
        return any(关键词 in 名称 for 关键词 in (
            "法术", "兵种", "攻城", "泰坦", "超级",
        ))


    # ---------------------- 主入口 ----------------------
    def 执行(self) -> bool:
        """任务执行入口"""
        try:

            if self.查找模式 == 建筑查找模式.指定建筑:
                # 英雄与普通建筑都在新版右侧“建筑和英雄”面板内，按实际优先级顺序决定先查哪类：
                # 若首项是普通建筑（如兵营/法术工厂），先走普通建筑扫描，避免先去英雄入口把面板打开
                # 又因首屏未见英雄触发页面恢复失败，导致 2/5 空闲工人完全派不出去。
                英雄列表 = [
                    名称 for 名称 in self.建筑列表
                    if 名称 in self.英雄名称集合 and not getattr(self, "禁止英雄", False)
                ]
                普通建筑列表 = [
                    名称 for 名称 in self.建筑列表
                    if 名称 not in self.英雄名称集合
                ]
                if getattr(self, "禁止英雄", False):
                    self.建筑列表 = 普通建筑列表
                    if not 普通建筑列表:
                        self.安全跳过 = True
                        return False
                首项是英雄 = bool(self.建筑列表) and self.建筑列表[0] in self.英雄名称集合
                if 英雄列表 and self._英雄都在升级(英雄列表):
                    英雄列表, 首项是英雄 = [], False
                    if not 普通建筑列表:
                        self.安全跳过 = True
                        return False
                if 普通建筑列表 and not 首项是英雄:
                    self.建筑列表 = 普通建筑列表
                    if self.找建筑循环():
                        return True
                    if getattr(self.上下文, "页面恢复失败", False):
                        return False
                    if 英雄列表:
                        return self._寻找指定英雄(英雄列表)
                    return False
                if 英雄列表:
                    if self._寻找指定英雄(英雄列表):
                        return True
                    if getattr(self.上下文, "页面恢复失败", False):
                        return False
                    if not 普通建筑列表:
                        self.安全跳过 = True
                        return False
                    self.建筑列表 = 普通建筑列表
                return self.找建筑循环()
            elif self.查找模式 == 建筑查找模式.建议升级中的第一个可用建筑:
                self.上下文.置脚本状态("开始寻找建议升级中的建筑")

                if not self.打开建筑页面(划到底部=False):
                    return False
                ocr结果 = self._识别建造面板OCR(锚定(self.建造面板OCR区域))
                self._同步进行中账本(ocr结果)      # 只走这条路的小号，以前从没记过大本营几点升完（12/25）

                # MuMu 当前繁体中文建筑名（如“頭號殺手”“攻城載車”）
                # 的 OCR 置信度约 0.75~0.79，标题和金额反而更高。
                # 仍限制在“建议升级”区间并经过看起来像建筑的过滤，
                # 将名称阈值降到 0.70，避免真实可升级项被当成空列表。
                识别建议名称 = 提取建议升级建筑名称(
                    ocr结果, 最低置信度=0.70
                )
                if 识别建议名称 is None:
                    self.上下文.置脚本状态("警告，无法确定建议升级列表中的建筑,ocr结果为"+ocr结果.__str__())
                    self.安全跳过 = True
                    self._安全关闭建议建筑面板("建议列表 OCR 无法确认")
                    return False

                self.建筑列表 = [
                    名称 for 名称 in 识别建议名称
                    if not self._明确非普通建筑(名称)
                    and not (getattr(self, "禁止英雄", False) and self._像英雄名(名称))
                ]
                被过滤名称 = [
                    名称 for 名称 in 识别建议名称
                    if self._明确非普通建筑(名称)
                ]
                if 被过滤名称:
                    self.上下文.置脚本状态(
                        "建议升级列表过滤研究/兵种/攻城/装备项目："
                        + ", ".join(被过滤名称)
                    )

                if not self.建筑列表:
                    self.安全跳过 = True
                    self.上下文.置脚本状态(
                        "建议升级列表本轮只有研究或非建筑项目，"
                        "安全跳过并等待下次检查；不点击普通建筑入口"
                    )
                    self._安全关闭建议建筑面板("建议列表没有普通建筑目标")
                    return False

                self.上下文.置脚本状态(f"建议升级{', '.join(self.建筑列表)}")

                选中成功 = self.尝试选中指定建筑(
                    [项目 for 项目 in (
                        提取建议升级建筑(ocr结果, 最低置信度=0.70
                        ) or []
                    ) if not self._明确非普通建筑(项目[1])
                        and not (getattr(self, "禁止英雄", False) and self._像英雄名(项目[1]))
                        and not self._这一行是新卡(项目[0])]      # 还没摆的（含 500 宝石的工人小屋）归「摆新建筑」管
                )
                if not 选中成功 and not getattr(
                    self.上下文, "页面恢复失败", False
                ):
                    # 建议列表可能包含研究/装备等非普通建筑，或者候选
                    # 已在升级中、资源不足。这里没有任何可安全提交的
                    # 目标时，不能让上层 while 重新打开同一列表，形成
                    # 高频 OCR/点击循环；把本轮明确收敛为安全跳过，
                    # 由调度器按检查间隔退避后再检查。
                    self.安全跳过 = True
                    self.上下文.置脚本状态(
                        "建议升级列表本轮没有可安全提交的普通建筑，"
                        "安全跳过并等待下次检查"
                    )
                    self._安全关闭建议建筑面板("建议列表候选均不可安全提交")
                return 选中成功

        except 资源不足错误 as e:
            self.上下文.置脚本状态(str(e))
            return False
        except Exception as e:
            记录当前异常()
            self.异常处理(e)
            return False

    def _安全关闭建议建筑面板(self, 原因: str) -> bool:
        """安全收尾建议升级列表，避免遮罩残留到下一项任务。

        新版右侧面板覆盖旧建造入口；只点面板外已实机确认的海面位置，
        随后复核面板 OCR 和主页识别，失败时禁止后续任务继续输入。
        """
        try:
            if self.关闭建筑页面() is False:
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态(
                    f"{原因}；建议升级面板关闭输入未通过安全复核，停止后续任务"
                )
                return False
            self.上下文.脚本延时(350)

            # 安全点只点一次；不盲目重试，也不点被面板覆盖的旧入口。
            try:
                面板仍在 = bool(self._建筑升级面板已打开())
            except Exception as 异常:
                面板仍在 = True
                self.上下文.置脚本状态(f"建议升级面板关闭状态复核失败：{异常}")
            if 面板仍在:
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态(
                    "建议升级面板关闭后仍被 OCR 确认存在，禁止进入下一项任务"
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
                    self.上下文.置脚本状态(f"建议升级面板关闭后主页复核失败：{异常}")
                    return False
                if not (
                    getattr(结果, "页面", "") == "主世界主页"
                    and getattr(结果, "世界", "") == "主世界"
                ):
                    self.上下文.页面恢复失败 = True
                    self.上下文.置脚本状态(
                        "建议升级面板已点击关闭但未确认主世界，禁止后续任务输入"
                    )
                    return False
            self.上下文.置脚本状态("建议升级面板已安全关闭并确认回到主世界")
            return True
        except Exception as 异常:
            self.上下文.页面恢复失败 = True
            self.上下文.置脚本状态(f"建议升级面板安全收尾失败：{异常}")
            return False

    _规范英雄文本 = staticmethod(规范英雄文本)
    英雄OCR关键词 = 英雄OCR关键词

    @classmethod
    def _英雄文本匹配(cls, 目标: str, 文本: str) -> bool:
        return 英雄文本匹配(目标, 文本)

    def _识别建造面板OCR(self, 区域):
        行 = self._原始建造面板OCR(区域)
        计划 = getattr(self,"建筑列表",None)
        if not 计划 or not 行:
            return 行
        from 模块.识别修复 import 修复列表
        图 = getattr(getattr(self.上下文,"op",None),"_原始截图缓存",None)
        if not isinstance(图,np.ndarray) or 图.ndim!=3 or tuple(区域) != (585,0,800,600):
            return 行
        菜单 = cv2.resize(图,(800,600),interpolation=cv2.INTER_AREA)[:540,585:]
        for 类型 in ("建筑","英雄"):
            行 = 修复列表(self.上下文,菜单,行,计划,getattr(self,"ocr引擎",None),相对=True,类型=类型)
        return 行

    def _原始建造面板OCR(self, 区域: tuple[int, int, int, int]):
        """优先从原始高分截图裁剪右侧建造面板做 OCR，避免 800×600 缩图丢字；测试或无原图时回退普通 OCR。"""
        op = getattr(self.上下文, "op", None)
        原图 = getattr(op, "_原始截图缓存", None)
        # 若调用方/单测显式覆写了实例的 执行OCR识别，则直接走覆写入口保持行为完全一致
        if "执行OCR识别" in getattr(self, "__dict__", {}):
            return self.执行OCR识别(区域)
        if 原图 is None or not hasattr(原图, "shape") or len(原图.shape) < 2:
            return self.执行OCR识别(区域)
        try:
            # 先触发一次刷新保证 _原始截图缓存 是当前最新帧
            self.上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            原图 = getattr(op, "_原始截图缓存", None)
            if 原图 is None or not hasattr(原图, "shape"):
                return self.执行OCR识别(区域)
            原高, 原宽 = int(原图.shape[0]), int(原图.shape[1])
            if 原宽 <= 820 and 原高 <= 620:
                return self.执行OCR识别(区域)
            左, 上, 右, 下 = [int(v) for v in 区域]
            比例x = 原宽 / 800.0
            比例y = 原高 / 600.0
            rx1 = max(0, min(原宽 - 1, round(左 * 比例x)))
            ry1 = max(0, min(原高 - 1, round(上 * 比例y)))
            rx2 = max(rx1 + 1, min(原宽, round(右 * 比例x)))
            ry2 = max(ry1 + 1, min(原高, round(下 * 比例y)))
            裁剪 = 原图[ry1:ry2, rx1:rx2]
            if 裁剪.size == 0:
                return self.执行OCR识别(区域)
            引擎 = self.上下文.获取OCR引擎()
            结果, _ = 引擎(裁剪)
            if not 结果:
                return []
            from 模块.检测 import 进度条倒计时
            结果 = 进度条倒计时.补开头数字(结果, 裁剪, 引擎)
            缩放回x = (右 - 左) / float(rx2 - rx1)
            缩放回y = (下 - 上) / float(ry2 - ry1)
            映射结果 = []
            for 项 in 结果:
                if not isinstance(项, (list, tuple)) or len(项) < 2:
                    continue
                新框 = [[float(点[0]) * 缩放回x, float(点[1]) * 缩放回y] for 点 in 项[0]]
                映射结果.append((新框, 项[1], *(项[2:])))
            整张 = [[[[x + 左, y + 上] for x, y in 框], *余] for 框, *余 in 映射结果]
            重读后 = 进度条倒计时.重读顶部(整张, 裁剪, 引擎, rx1, ry1, 1 / 比例x, 1 / 比例y)
            if 重读后 is 整张:
                return 映射结果
            return [([[x - 左, y - 上] for x, y in 框], *余) for 框, *余 in 重读后]
        except Exception:
            记录当前异常()
            return self.执行OCR识别(区域)

    def 第一屏能升的(self, ocr结果, 不要=()) -> list[str]:
        """菜单刚打开的第一屏里现在就升得起的，从上到下；最上面就是游戏的「建议升级」。"""
        from 模块.名称识别 import 名录

        分界y = self._进行中分界y(ocr结果)
        if 分界y is None:                      # 没看到「建议升级」：不在最上面，或者没认清
            return []
        不升 = {self._规范候选名称(名) for 名 in (*self.排除建筑名称, *不要, "城墙", "精制台")}
        出: list[str] = []
        for 项 in ocr结果 or ():
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            文 = str(项[1] or "")
            名 = next((王 for 王 in self.英雄名称集合 if self._英雄文本匹配(王, 文)), "")
            if not 名:
                名 = self._规范候选名称(文)
                if not any(村 == "主世界" and 类 in ("建筑", "陷阱") for _, 村, 类 in 名录().get(名, ())):
                    continue
            elif self.禁止英雄:
                continue
            if 名 in 出 or self._规范候选名称(名) in 不升:
                continue
            try:
                框 = self.解析坐标(项[0])
                if sum(float(点[1]) for 点 in 项[0]) / len(项[0]) <= 分界y or self._这一行是新卡(项[0]):
                    continue
            except (TypeError, ValueError, IndexError, ZeroDivisionError):
                continue
            if self.检查升级条件(*框):
                出.append(名)
            elif isinstance(红价 := getattr(self.上下文, "_菜单红价建筑", None), set):
                红价.add(名)
        return 出

    def 从推荐里选(self, 挑, 不要=()) -> bool:
        """打开菜单，就在第一屏升得起的里面挑一个点下去；没得挑就把菜单关上、返回 False，由调用的人照列表往下翻。

        用户 12/25：「根据推荐升级来升更快，因为推荐都是在最上面，内置（AI）自己来分配」。以前先定好升哪个，
        再一页页翻整张菜单去找，一次一两分钟（13:52 找攻城机器工坊翻了 80 秒，还没升成）。
        ``挑``：给它名字们，返回要升的那个；返回 None＝这一屏的都先别升。
        """
        if not self.打开建筑页面(划到底部=False):
            return False
        原来 = self.建筑列表
        if self._点推荐里的(挑, 不要):
            return True
        self.建筑列表 = 原来
        if not getattr(self.上下文, "页面恢复失败", False):
            self.关闭建筑页面()                  # 不关的话，接着找英雄那条路会再点一次入口
        return False

    def _点推荐里的(self, 挑, 不要) -> bool:
        self.上下文.脚本延时(600)
        ocr结果 = self._识别建造面板OCR(锚定(self.建造面板OCR区域))
        self._同步进行中账本(ocr结果)
        能升 = self.第一屏能升的(ocr结果, 不要)
        if not 能升:
            return False
        from 模块.资源分配 import 记录建筑价格

        记录建筑价格(self.上下文, 能升, ocr结果, lambda 名, 文: self._英雄文本匹配(名, 文) if 名 in self.英雄名称集合
                 else self._建筑候选命中(self._规范候选名称(名), 名, self._规范候选名称(文)))
        从 = time.monotonic()
        名 = 挑(能升)
        if 名 is None:
            return False
        名 = 名 if 名 in 能升 else 能升[0]
        self.上下文.置脚本状态(f"从最上面的推荐里升：{名}（升得起的有 {'、'.join(能升)}）")
        if time.monotonic() - 从 > 3:           # 问 AI 要几秒到二十几秒，刚好有升级完工的话，下面几行会往上挪
            ocr结果 = self._识别建造面板OCR(锚定(self.建造面板OCR区域))
        if 名 in self.英雄名称集合:
            return bool(self._尝试选中指定英雄(ocr结果, [名]))
        self.建筑列表 = [名]
        return bool(self.尝试选中指定建筑(ocr结果))

    def _英雄都在升级(self, 英雄列表: list[str]) -> bool:
        """rc340：账本记着目标英雄都还在升级，就不用翻英雄殿堂了（12/22 每次白花约 40 秒）。"""
        try:
            from 模块 import 托管决策脑

            在升 = 托管决策脑.在升名单("主世界", "建筑", 根目录=getattr(self.上下文, "_托管巡检根目录", None))
            if not {标准名(名) for 名 in 英雄列表} <= 在升:
                return False
        except Exception:
            记录当前异常()
            return False
        self.上下文.置脚本状态(f"目标英雄都在升级中（{', '.join(英雄列表)}），不用翻英雄殿堂")
        return True

    def _寻找指定英雄(self, 英雄列表: list[str]) -> bool:
        """从新版“建筑和英雄”列表定位目标英雄，不把地图当成可滚动面板。"""
        self.上下文.置脚本状态(
            f"开始寻找英雄: {', '.join(英雄列表)}"
        )
        # 调度器在进入建筑/英雄任务前已经确认主世界主页。若面板未打开才点入口，
        # 避免重复点击开关把已打开的“建筑和英雄”抽屉关掉。
        if not self._是建造菜单页(getattr(self.上下文, "_最近点击页面结果", None)):
            if self.上下文.点击(*self.英雄入口参考坐标, 延时=1000) is False:
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态("英雄入口点击被安全层拒绝，停止英雄升级扫描")
                return False
            self.上下文.脚本延时(350)
        try:
            英雄殿堂已打开 = self._英雄殿堂已打开()
        except Exception as 异常:
            英雄殿堂已打开 = False
            self.上下文.置脚本状态(f"英雄殿堂打开状态识别失败：{异常}")
        if not 英雄殿堂已打开:
            # 若点击护栏明确识别当前为“建造菜单展开”但 OCR 漏字，先安全关闭抽屉
            # 防止把建造菜单留在画面上卡进安全待命；无法确认页面时仍按红线置恢复失败。
            if self._是建造菜单页(getattr(self.上下文, "_最近点击页面结果", None)):
                self.关闭建筑页面()
                self.安全跳过 = True
                self.上下文.置脚本状态("建造菜单已打开但未识别英雄文本，已安全收起并跳过")
                return False
            self.上下文.置脚本状态(
                "建造菜单已打开但未确认英雄列表；禁止重复点击开关或在主世界拖动"
            )
            self.上下文.页面恢复失败 = True
            self.上下文.置脚本状态(
                "未确认新版英雄升级列表，安全停止本次升级并禁止后续输入"
            )
            return False
        self.建筑列表 = 英雄列表
        上轮文本: tuple[str, ...] = ()
        连续无变化 = 0
        升级中: set[str] = set()
        for 轮次 in range(8):
            self.上下文.脚本延时(700)
            ocr结果 = self._识别建造面板OCR(锚定(self.英雄列表OCR区域))
            from 模块.资源分配 import 记录菜单价格
            记录菜单价格(self.上下文, "英雄", 英雄列表, ocr结果, self._英雄文本匹配)
            if 轮次 == 0:
                self._同步进行中账本(ocr结果)
            可见名称 = []
            当前文本 = tuple(
                self._规范候选名称(str(项[1]))
                for 项 in (ocr结果 or ())
                if isinstance(项, (list, tuple)) and len(项) > 1 and any('\u4e00' <= c <= '\u9fff' for c in str(项[1]))
            )
            for 项 in ocr结果 or ():
                if isinstance(项, (list, tuple)) and len(项) > 1:
                    文本 = str(项[1])
                    if any(
                        self._英雄文本匹配(名称, 文本)
                        for 名称 in 英雄列表
                    ):
                        可见名称.append(文本)
            self.上下文.置脚本状态(
                f"英雄殿堂当前可见: {', '.join(可见名称)}"
            )
            if self._尝试选中指定英雄(ocr结果, 英雄列表):
                self.上下文.脚本延时(1000)
                return True
            # rc275：目标英雄都在「进行中」区（正在升级）就不再往下翻。12/18 10:31 飞盾战神、
            # 弓箭女皇都在升级，还往下翻了 7 屏空列表，白花约 40 秒。
            升级中 |= self._升级中的目标英雄(ocr结果, 英雄列表)
            if 英雄列表 and 升级中 >= set(英雄列表):
                self.上下文.置脚本状态(f"目标英雄都在升级中（{', '.join(英雄列表)}），不再往下翻")
                break
            if 当前文本 and 当前文本 == 上轮文本:
                连续无变化 += 1
                if 连续无变化 >= 2:
                    break
            else:
                连续无变化 = 0
            上轮文本 = 当前文本
            if self._滑动英雄殿堂() is False:
                break

        self._关闭英雄殿堂()
        self.安全跳过 = True
        self.上下文.置脚本状态(
            f"未找到可升级英雄: {', '.join(英雄列表)}"
        )
        return False

    def _重置英雄殿堂滚动位置(self) -> bool:
        """把记忆中的英雄列表位置安全拖回顶部。"""
        上下文 = getattr(self, "上下文", None)
        if 上下文 is None:
            return False
        鼠标 = getattr(上下文, "鼠标", None)
        停止事件 = getattr(上下文, "停止事件", None)
        继续事件 = getattr(上下文, "继续事件", None)
        脚本延时 = getattr(上下文, "脚本延时", None)
        if not all(callable(getattr(鼠标, 方法, None)) for 方法 in (
            "移动到", "左键按下", "移动相对位置", "左键抬起"
        )) or not all(callable(getattr(事件, "is_set", None)) for 事件 in (
            停止事件, 继续事件
        )) or not callable(脚本延时):
            return False

        def 已停止或暂停() -> bool:
            try:
                return 停止事件.is_set() or not 继续事件.is_set()
            except Exception:
                记录当前异常()
                return True

        if 已停止或暂停():
            return False
        # 面板高度约为逻辑画布的 y=80..460；向下拖动只会回到列表
        # 顶部，不会触及主世界地图或任何资源/宝石按钮。
        for 拖动轮 in range(4):
            if 已停止或暂停():
                return False
            保活 = getattr(self.上下文, "保活心跳", None)
            if callable(保活):
                保活(f"重置英雄殿堂到顶部({拖动轮 + 1}/4)")
            鼠标.移动到(700, 150)
            if 已停止或暂停():
                return False
            if 鼠标.左键按下() is False:
                return False
            try:
                for _ in range(32):
                    if 已停止或暂停():
                        return False
                    鼠标.移动相对位置(0, 8)
                    脚本延时(5)
                if 已停止或暂停():
                    return False
            finally:
                鼠标.左键抬起()
            if 已停止或暂停():
                return False
            脚本延时(180)
        return True

    def _英雄殿堂已打开(self) -> bool:
        """确认“建筑和英雄”或英雄殿堂列表已打开（兼容新版右侧抽屉 OCR 误读）。"""
        菜单开着 = self._是建造菜单页(getattr(self.上下文, "_最近点击页面结果", None))
        try:
            ocr结果 = self._识别建造面板OCR(锚定(self.英雄列表OCR区域))
        except Exception:
            记录当前异常()
            return 菜单开着
        文本 = "".join(
            str(项[1]) for 项 in ocr结果 or ()
            if isinstance(项, (list, tuple)) and len(项) > 1
        )
        规范文本 = self._规范英雄文本(文本)
        if any(词 in 规范文本 for 词 in (
            "英雄殿堂", "建议升级", "其他升级", "建筑和英雄", "建造和英雄", "建明和英", "建纳和英",
        )):
            return True
        if 菜单开着 and 规范文本:
            return True
        可见英雄 = any(
            self._英雄文本匹配(名称, 规范文本) for 名称 in self.英雄名称集合
        )
        return 可见英雄 and any(锚点 in 规范文本 for 锚点 in (
            "升级中", "可使用", "建筑和英雄", "建造和英雄", "建筑升级", "建造升级"
        ))

    def _尝试选中指定英雄(self, ocr结果, 英雄列表: list[str]) -> bool:
        """用英雄面板的 OCR 区域坐标点击目标行。"""
        def 优先级(项):
            if isinstance(项, (list, tuple)) and len(项) >= 2:
                for 序, 名 in enumerate(英雄列表):
                    if self._英雄文本匹配(名, str(项[1])):
                        return 序
            return len(英雄列表)

        # rc252：抽屉最上面「进行中」那几行是正在升级的（只有进度条和剩余时间），
        # 点了不会出升级窗。12/18 01:40 选了正在升级的大守护者，抽屉没关进了待命。
        分界y = self._进行中分界y(ocr结果)

        for 识别项 in sorted(ocr结果, key=优先级):
            if not isinstance(识别项, (list, tuple)) or len(识别项) < 2:
                continue
            if 分界y is not None:
                try:
                    项y = sum(float(点[1]) for 点 in 识别项[0]) / len(识别项[0])
                except (TypeError, ValueError, ZeroDivisionError, IndexError):
                    项y = None
                if 项y is not None and 项y < 分界y:
                    continue
            文本 = str(识别项[1])
            目标 = next(
                (
                    名称 for 名称 in 英雄列表
                    if self._英雄文本匹配(名称, 文本)
                ),
                None,
            )
            if not 目标:
                continue
            try:
                x1, y1, x2, y2 = self._解析英雄坐标(识别项[0])
            except Exception as 异常:
                self.上下文.置脚本状态(f"英雄 OCR 坐标解析失败: {异常}")
                continue
            if not self.检查升级条件(x1, y1, x2, y2):
                self.上下文.置脚本状态(f"{目标}，不够资源升级，继续寻找")
                continue
            self.上下文.置脚本状态(f"找到目标英雄: {目标}, 尝试选中升级")
            self.当前建筑 = 目标
            from 模块.刷墙工人 import 这一行秒数

            self.当前工期秒 = 这一行秒数(ocr结果, 识别项[0])
            return self.选中建筑(x1, y1, x2, y2)
        return False

    def _同步进行中账本(self, ocr结果) -> None:
        """把抽屉顶部「进行中」的名称和剩余时间写进托管账本，并记下英雄的完工时间。"""
        try:
            from 模块 import 托管决策脑, 英雄保留

            顶部升级中 = 托管决策脑.解析建造菜单顶部升级中项目(ocr结果)
            if 顶部升级中:
                对好的 = 托管决策脑.批量同步建造菜单升级中项目(
                    "主世界", "建筑", 顶部升级中,
                    根目录=getattr(self.上下文, "_托管巡检根目录", None),
                )
                # 账本先不信的那几个（11 小时读成 1 小时），王的完工时间也照账本的记
                现在 = time.time()
                英雄保留.记录菜单里的英雄(getattr(self.上下文, "数据库", None),
                                [(项["名称"], 项["预计完成时间戳"] - 现在) for 项 in 对好的 or ()] or 顶部升级中)
        except Exception:
            记录当前异常()

    @staticmethod
    def _进行中分界y(ocr结果):
        """「建议升级/其他升级」标题的 y；它上面的行是正在升级的。没看到标题返回 None。"""
        分界y = None
        for 项 in ocr结果 or ():
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            if any(词 in str(项[1]) for 词 in ("建议升级", "建議升級", "其他升级", "其他升級")):
                try:
                    中心y = sum(float(点[1]) for 点 in 项[0]) / len(项[0])
                except (TypeError, ValueError, ZeroDivisionError, IndexError):
                    continue
                分界y = 中心y if 分界y is None else min(分界y, 中心y)
        return 分界y

    def _升级中的目标英雄(self, ocr结果, 英雄列表) -> set[str]:
        """在「进行中」区（建议升级标题上方）看到的目标英雄——它们正在升级，往下翻也选不了。"""
        分界y = self._进行中分界y(ocr结果)
        if 分界y is None:
            return set()
        结果: set[str] = set()
        for 项 in ocr结果 or ():
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            try:
                项y = sum(float(点[1]) for 点 in 项[0]) / len(项[0])
            except (TypeError, ValueError, ZeroDivisionError, IndexError):
                continue
            if 项y >= 分界y:
                continue
            for 名称 in 英雄列表:
                if self._英雄文本匹配(名称, str(项[1])):
                    结果.add(名称)
        return 结果

    @staticmethod
    def _解析英雄坐标(坐标列表):
        if not 坐标列表 or any(len(点) < 2 for 点 in 坐标列表):
            raise ValueError("英雄 OCR 坐标为空或格式无效")
        所有x = [点[0] for 点 in 坐标列表]
        所有y = [点[1] for 点 in 坐标列表]
        区域左, 区域上, _, _ = 寻找建筑.英雄列表OCR区域
        左上x = int(min(所有x)) + 区域左
        左上y = int(min(所有y)) + 区域上
        右下x = int(max(所有x)) + 区域左
        右下y = int(max(所有y)) + 区域上
        if 右下x <= 左上x or 右下y <= 左上y:
            raise ValueError(f"英雄 OCR 坐标范围无效: {坐标列表}")
        return 左上x, 左上y, 右下x, 右下y

    def _滑动英雄殿堂(self):
        """在新版右侧“建筑和英雄”抽屉内向下滚动列表（走安全单次滑动，不被建造菜单护栏拦截）。"""
        if self._执行新版建造面板滑动((700, 440), (700, 140)) is False:
            return False
        self.上下文.脚本延时(700)
        return True

    def _关闭英雄殿堂(self):
        """统一走关闭建筑页面（建造菜单展开态点右上角关闭X，否则点外侧安全点）。"""
        return self.关闭建筑页面()






    # ---------------------- 主流程循环 ----------------------
    def _目标文字(self) -> str:
        上限 = getattr(self, "工期上限分钟", None)
        return f"{上限} 分钟以内的短活" if 上限 else ", ".join(self.建筑列表)

    def 找建筑循环(self) -> bool:
        """寻找并尝试升级建筑的主循环,成功返回真,失败返回假"""
        # OCR/截图初始化在低内存或模拟器转场时可能一次阻塞几十秒；
        # 首条日志必须覆盖整个有界扫描窗口，否则监控中心会在合法
        # 的建筑扫描尚未到 120 秒前先按“无心跳”停止线程。
        try:
            扫描监控超时秒 = max(
                180,
                int(float(self.建筑扫描超时秒)) + 60,
            )
        except (AttributeError, TypeError, ValueError):
            扫描监控超时秒 = 180
        self._建筑扫描监控超时秒 = 扫描监控超时秒
        self.上下文.置脚本状态(
            f"开始寻找建筑: {self._目标文字()}",
            扫描监控超时秒,
        )
        # 新版“建筑和英雄”抽屉打开默认就在顶部（建议升级 + 其他升级），
        # 从顶部开始逐屏向下扫描，避免先滑一次又反向滑回顶部死循环 120 秒。
        if not self.打开建筑页面(划到底部=False):
            return False
        # rc340：短活（陷阱、低级炮）都排在最底下，从上往下翻要 8 屏、一到两分钟，有时还没翻到就超时。
        从底往上 = bool(getattr(self, "工期上限分钟", None))
        if 从底往上:
            self.上下文._短活翻完没有 = False
            for _ in range(self.甩到底次数):
                if not self._执行新版建造面板滑动((700, 440), (700, 140), 时长毫秒=220):
                    self.安全跳过 = True
                    return False
                self.上下文.脚本延时(350)
        self.开始时间 = time.time()
        上次心跳时间 = time.monotonic()
        # 后续点击护栏本身会写普通 60 秒日志；每次进入可能耗时的
        # OCR/图像复核前都重新续上扫描窗口，避免下一次长调用继承
        # 点击日志的短超时。
        扫描监控超时秒 = getattr(self, "_建筑扫描监控超时秒", 180)
        随机半径 = random.randint(0, 5)
        上轮OCR文本 = None
        连续OCR无变化轮数 = 0
        上张画面, 没动几次 = None, 0

        try:
            最大扫描轮数 = max(1, int(self.建筑扫描最大轮数))
        except (AttributeError, TypeError, ValueError):
            最大扫描轮数 = 80

        for 扫描轮次 in range(1, 最大扫描轮数 + 1):
            停止事件 = getattr(self.上下文, "停止事件", None)
            if 停止事件 is not None and 停止事件.is_set():
                # 外部停止时不能再做 OCR 或地图滑动；否则关闭窗口/停止
                # 期间仍会继续向当前游戏页发送手势，表现为任务卡住或
                # 停止后画面继续移动。标记为安全跳过，避免调度器把
                # 正常的外部停止写成建筑升级失败。
                self.安全跳过 = True
                self.上下文.置脚本状态(
                    "收到停止请求，停止建筑扫描；禁止继续OCR、滑动或点击"
                )
                return False
            self.上下文.置脚本状态(
                "建筑扫描准备读取当前列表",
                扫描监控超时秒,
            )
            当前单调时间 = time.monotonic()
            if 当前单调时间 - 上次心跳时间 >= self.建筑扫描心跳间隔秒:
                已用秒数 = max(0, int(time.time() - self.开始时间))
                self.上下文.置脚本状态(
                    f"建筑扫描进行中：目标={self._目标文字()}，已用时约{已用秒数}秒",
                    60,
                )
                上次心跳时间 = 当前单调时间
            self.上下文.脚本延时(1500)
            if 停止事件 is not None and 停止事件.is_set():
                self.安全跳过 = True
                self.上下文.置脚本状态(
                    "建筑扫描延时结束时收到停止请求，禁止继续读取当前页面"
                )
                return False
            现画面 = self._菜单画面()
            if self._菜单没动(上张画面, 现画面):
                # rc386：滑了一下画面一动不动，就是到底了，不用再认一遍一样的字（一遍九秒，以前每次多认两遍）。
                没动几次 += 1
                if 没动几次 >= 2:
                    self.上下文.置脚本状态("建筑升级面板滑了两次画面都没动，确认列表已到边界")
                    if 从底往上 and not getattr(self.上下文, "_菜单红价建筑", None):
                        self.上下文._短活翻完没有 = True
                    break
                if (self.往上翻(随机半径) if 从底往上 else self.滑动屏幕(随机半径)) is False:
                    self.安全跳过 = True
                    return False
                continue
            上张画面, 没动几次 = 现画面, 0
            ocr结果 = self._识别建造面板OCR(锚定(self.建造面板OCR区域))

            # 用去数字的中文文本做翻页到底判断，避免倒计时/数值 OCR 轻微抖动导致无法退出
            当前OCR文本 = tuple(
                self._规范候选名称(str(项[1] or ""))
                for 项 in ocr结果 or []
                if isinstance(项, (list, tuple)) and len(项) > 1
                and any('\u4e00' <= c <= '\u9fff' for c in str(项[1] or ""))
            )

            建筑列表 = []

            for 项 in ocr结果:
                文本 = 项[1]
                # 排除数字，只保留含有中文字符的，或者你也可以自己定义建筑关键词列表
                if any('\u4e00' <= c <= '\u9fff' for c in 文本):
                    建筑列表.append(文本)

            self.上下文.置脚本状态(f"前可见建筑: {', '.join(建筑列表[:])}")
            self._同步进行中账本(ocr结果)

            # 根据 OCR 结果，如果包含要查找的建筑,那么尝试选中建筑
            self.上下文.置脚本状态(
                "建筑扫描复核可见候选",
                扫描监控超时秒,
            )
            if ocr结果 and self.尝试选中指定建筑(ocr结果):
                self.上下文.脚本延时(1500)
                return True

            if self._还是同一屏(上轮OCR文本, 当前OCR文本):
                连续OCR无变化轮数 += 1
            else:
                连续OCR无变化轮数 = 0
            上轮OCR文本 = 当前OCR文本
            if 连续OCR无变化轮数 >= 2:
                self.上下文.置脚本状态(
                    "建筑升级面板连续两轮 OCR 文本无变化，确认列表已到边界"
                )
                if 从底往上 and not getattr(self.上下文, "_菜单红价建筑", None):
                    self.上下文._短活翻完没有 = True      # 买不起的不算没有
                break

            try:
                扫描超时秒 = max(1.0, float(self.建筑扫描超时秒))
            except (AttributeError, TypeError, ValueError):
                扫描超时秒 = 120.0
            if time.time() - self.开始时间 > 扫描超时秒:
                # 指定建筑可能暂时没有出现在当前版本的升级列表中，或
                # OCR 在本轮没有得到足够证据。不能把“本轮未找到”当成
                # 线程异常，否则会留下建筑面板并终止整个任务计划。先
                # 安全关闭自己打开的面板，交给调度器按检查间隔重试。
                目标文本 = self._目标文字()
                self.安全跳过 = True
                if self.关闭建筑页面():
                    self.上下文.置脚本状态(
                        f"扫描超时仍未确认目标建筑：{目标文本}；"
                        "本轮安全跳过，等待下次检查"
                    )
                else:
                    self.上下文.置脚本状态(
                        f"扫描超时仍未确认目标建筑：{目标文本}；"
                        "建筑面板关闭失败，停止后续输入"
                    )
                return False

            if 停止事件 is not None and 停止事件.is_set():
                self.安全跳过 = True
                self.上下文.置脚本状态(
                    "建筑扫描OCR后收到停止请求，禁止继续滑动当前页面"
                )
                return False
            if (self.往上翻(随机半径) if 从底往上 else self.滑动屏幕(随机半径)) is False:
                self.安全跳过 = True
                self.上下文.置脚本状态(
                    "建筑面板继续扫描滑动未被安全输入层接受，停止后续操作"
                )
                return False
            self.上下文.置脚本状态("滑动屏幕，继续查找")
        else:
            self.上下文.置脚本状态(
                f"指定建筑扫描达到上限{最大扫描轮数}轮，停止继续重扫"
            )

        self.关闭建筑页面()
        self.上下文.置脚本状态(f"未找到可升级的建筑: {self._目标文字()}")
        self.安全跳过 = True
        return False

    def _菜单画面(self):
        """右边菜单中间那一段（不含标题和底下的工人栏）；拿不到图返回 None，照旧靠认字判断。"""
        try:
            图 = self.上下文.op.获取屏幕图像cv(600, 60, 800, 500, 强制刷新=True)
        except Exception:
            return None
        return 图 if isinstance(图, np.ndarray) and 图.ndim == 3 and 图.shape[0] >= 200 else None

    @staticmethod
    def _菜单没动(前, 后) -> bool:
        """倒计时会跳字，所以容许一点点不同；滑动过一行就有两成以上的点变了。"""
        if 前 is None or 后 is None or 前.shape != 后.shape:
            return False
        return float((cv2.absdiff(前, 后).max(axis=2) > 25).mean()) < 0.02

    # ---------------------- 界面操作 ----------------------
    def 打开建筑页面(self,划到底部=True):
        """点击进入建筑界面并模拟滑动"""
        # 建筑升级任务在机器人调度器中已经先确认回到主世界。
        # ``是否刷主世界`` 只是资源任务开关，不代表当前所在世界；
        # 关闭刷资源但单独启用建筑升级时，仍必须点击主世界的工人/建筑入口。
        x, y = 锚定(self.建筑入口参考坐标)
        扫描监控超时秒 = getattr(self, "_建筑扫描监控超时秒", 180)
        置脚本状态 = getattr(self.上下文, "置脚本状态", None)
        if not self._建筑升级面板已打开():
            if callable(置脚本状态):
                置脚本状态("建筑升级面板准备操作", 扫描监控超时秒)
            if self.上下文.点击(x, y, 延时=1000) is False:
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态("建筑升级入口点击被安全层拒绝，停止建筑扫描")
                return False
            # 入口是开关式点击；点击后必须重新 OCR 确认“建议升级/建筑
            # 升级”面板。若当前其实是研究页、活动页或转场帧，禁止继续
            # 滑动，否则会把错误页面当建筑列表并产生后续误点击。
            if callable(置脚本状态):
                置脚本状态("建筑升级入口点击后复核面板", 扫描监控超时秒)
            try:
                面板已确认 = bool(self._建筑升级面板已打开())
            except Exception as 异常:
                面板已确认 = False
                if callable(置脚本状态):
                    置脚本状态(f"建筑升级面板复核失败：{异常}")
            if not 面板已确认:
                self.安全跳过 = True
                if callable(置脚本状态):
                    置脚本状态(
                        "建筑入口点击后未确认建筑升级面板，停止滑动和候选点击"
                    )
                return False
        else:
            self.上下文.置脚本状态("已检测到建筑升级面板，复用当前页面，跳过重复点击入口")
        if 划到底部:
            if callable(置脚本状态):
                置脚本状态("建筑升级面板正在定位列表", 扫描监控超时秒)
            if self.滑动到建筑栏底部() is False:
                self.安全跳过 = True
                self.上下文.页面恢复失败 = True
                if callable(置脚本状态):
                    置脚本状态(
                        "建筑升级面板滑动未被安全输入层接受，停止建筑扫描"
                    )
                return False
        return True

    def _建筑升级面板已打开(self) -> bool:
        """判断建筑升级面板是否已经打开，避免重复点击入口把面板关闭。

        建筑任务可能在上一轮停止、升级详情弹窗或用户手动打开面板后
        重新启动。入口按钮是开关式点击，不能无条件再点一次；只使用
        面板 OCR 特征做预检，识别失败时才按正常流程打开。
        """
        try:
            OCR结果 = self.执行OCR识别(锚定(self.建造面板OCR区域))
        except Exception:
            记录当前异常()
            return False
        文本 = " ".join(str(项[1]) for 项 in OCR结果 if isinstance(项, (list, tuple)) and len(项) > 1)
        文本 = 文本.replace(" ", "").replace("\n", "")
        建议区标题 = (
            "建议升级" in 文本,
            "建議升級" in 文本,
            "建升级" in 文本,
            "建升級" in 文本,
            "建筑升级" in 文本,
            "建築升級" in 文本,
        )
        # 主世界地图上的建筑标签也可能包含“升级中/升级”，不能只凭
        # 一个词复用面板。真实建筑列表还会同时出现“可使用”或“其他
        # 升级”分区标题；要求标题+列表锚点双证据，避免超时收尾后把
        # 已回到主世界的画面误判为面板并在地图上滑动。
        列表锚点 = any(
            词 in 文本
            for 词 in ("可使用", "可用", "其他升级", "其他升級", "建造升级", "建造升級")
        )
        新版标题 = any(词 in 文本 for 词 in ("建筑和英雄", "建造和英雄", "建築和英雄", "建明和英", "建纳和英"))
        # 快满本时菜单只剩「建议升级」那几样，没有「其他升级」也没有「可使用」（12/26 3 本号卡了一上午）：
        # 抽屉标题和分区标题一起出现也算，地图上不会同时有这两样。
        if (any(建议区标题) and (列表锚点 or 新版标题)) or (新版标题 and 列表锚点):
            return True
        # 只有在同时出现“升级中”和面板里的“可使用”时才接受
        # 旧面板状态；主世界建筑自身的计时标签不能单独触发复用。
        return "升级中" in 文本 and ("可使用" in 文本 or "可用" in 文本)

    def 关闭建筑页面(self):
        """优先点外侧安全点；若因“建造菜单展开”护栏仅放行右上角关闭X，则走公共建造菜单关闭X。"""
        try:
            if self._是建造菜单页(getattr(self.上下文, "_最近点击页面结果", None)):
                from 任务流程.建造菜单公共 import 建造菜单助手

                建造菜单助手(self)._公共_关闭建造菜单(self.上下文, ESC说明="关闭建造菜单(建筑升级)")
                self.上下文.脚本延时(300)
                if not self._建筑升级面板已打开():
                    return True
            if self.上下文.点击(*锚定(建造面板外侧安全点), 延时=700, 是否精确点击=True) is False:
                # 若外侧点被“建造菜单展开仅允许点击右上角关闭X”拒绝，补一次公共红X关闭
                if self._是建造菜单页(getattr(self.上下文, "_最近点击页面结果", None)):
                    from 任务流程.建造菜单公共 import 建造菜单助手

                    建造菜单助手(self)._公共_关闭建造菜单(self.上下文, ESC说明="关闭建造菜单(护栏回退)")
                    self.上下文.脚本延时(300)
                    if not self._建筑升级面板已打开():
                        return True
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态(
                    "建造面板外侧安全收起点击被安全层拒绝，停止后续建筑操作"
                )
                return False
            self.上下文.脚本延时(300)
            if self._建筑升级面板已打开():
                self.上下文.页面恢复失败 = True
                self.上下文.置脚本状态("安全收起后建造面板仍可见；不重试入口点击")
                return False
            return True
        except Exception as 异常:
            self.上下文.页面恢复失败 = True
            self.上下文.置脚本状态(f"关闭建筑升级页面失败：{异常}，停止后续建筑操作")
            return False

    def 滑动到建筑栏底部(self):
        """模拟进入建筑界面的滑动动作"""
        if not self._执行新版建造面板滑动((700, 440), (700, 140)):
            return False
        self.上下文.脚本延时(250)
        return True

    def 滑动屏幕(self, 随机半径: int):
        """在新版右侧建筑/英雄面板内向下滚动列表（手指上滑 440→140），继续查找下方建筑。"""
        偏移 = max(-5, min(5, int(随机半径 or 0)))
        起点 = (700 + 偏移, 440 + 偏移)
        终点 = (700 + 偏移, 140 + 偏移)
        if not self._执行新版建造面板滑动(起点, 终点):
            return False
        self.上下文.脚本延时(random.randint(1000, 1500))
        return True

    def 往上翻(self, 随机半径: int):
        """手指下滑 140→440，看上面一屏。"""
        偏移 = max(-5, min(5, int(随机半径 or 0)))
        if not self._执行新版建造面板滑动((700 + 偏移, 140 + 偏移), (700 + 偏移, 440 + 偏移)):
            return False
        self.上下文.脚本延时(random.randint(1000, 1500))
        return True

    def _执行新版建造面板滑动(
        self, 起点: tuple[int, int], 终点: tuple[int, int], 时长毫秒: int = 900
    ) -> bool:
        """通过右侧建造面板内的单一手势滚动，避免拖动村庄地图。"""
        停止事件 = getattr(self.上下文, "停止事件", None)
        if 停止事件 is not None and 停止事件.is_set():
            return False
        # 建造菜单展开态本身会触发点击护栏“仅允许点击右上角关闭X”；
        # 只要当前确实是已确认的建造菜单且无断线/维护弹窗，应放行面板内垂直滚动（与刷墙建造菜单一致）。
        允许输入 = getattr(self.上下文, "输入前安全检查", None)
        if callable(允许输入) and not self._是建造菜单页(
            getattr(self.上下文, "_最近点击页面结果", None)
        ):
            try:
                if 允许输入():
                    if not self._是建造菜单页(
                        getattr(self.上下文, "_最近点击页面结果", None)
                    ):
                        return False
            except Exception as 异常:
                self.上下文.置脚本状态(f"建筑面板滑动前安全检查失败：{异常}")
                return False
        if self._是建造菜单页(getattr(self.上下文, "_最近点击页面结果", None)):
            if (
                getattr(self.上下文, "_宝石保护已触发", False)
                or getattr(self.上下文, "_内存保护已触发", False)
            ):
                return False

        设备 = getattr(getattr(self.上下文, "op", None), "设备", None)
        快速滑动 = getattr(设备, "滑动", None)
        if callable(快速滑动):
            try:
                结果 = 快速滑动(起点, 终点, 时长毫秒=时长毫秒)
                return 结果 is not False
            except Exception as 异常:
                self.上下文.置脚本状态(f"建筑面板设备级滑动失败：{异常}")
                return False

        鼠标 = getattr(self.上下文, "鼠标", None)
        if 鼠标 is None:
            return False
        self.上下文.置脚本状态(
            "建筑升级面板滑动定位中",
            getattr(self, "_建筑扫描监控超时秒", 180),
        )
        鼠标.移动到(*起点)
        if 鼠标.左键按下() is False:
            return False
        try:
            步数 = 20
            dx = 终点[0] - 起点[0]
            dy = 终点[1] - 起点[1]
            上次x = 起点[0]
            上次y = 起点[1]
            for 步 in range(1, 步数 + 1):
                if 停止事件 is not None and 停止事件.is_set():
                    return False
                当前x = 起点[0] + round(dx * 步 / 步数)
                当前y = 起点[1] + round(dy * 步 / 步数)
                鼠标.移动相对位置(当前x - 上次x, 当前y - 上次y)
                上次x, 上次y = 当前x, 当前y
                self.上下文.脚本延时(5)
            return True
        finally:
            鼠标.左键抬起()

    def _行背景为绿色升级进度条(self, x1: int, y1: int, x2: int, y2: int) -> bool:
        """检测新版“建筑和英雄”顶部正在升级项目的亮绿色进度条（与下方棕色可升级卡片区分）。"""
        op = getattr(self.上下文, "op", None)
        取图 = getattr(op, "获取屏幕图像cv", None)
        if not callable(取图):
            return False
        try:
            左 = max(585, int(x1) - 10)
            右 = min(795, max(int(x2) + 40, 左 + 80))
            上 = max(38, int(y1) - 4)
            下 = min(525, int(y2) + 6)
            if 右 <= 左 or 下 <= 上:
                return False
            图 = 取图(左, 上, 右, 下)
            if 图 is None or not hasattr(图, "shape") or 图.size == 0:
                return False
            hsv = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
            绿掩码 = (
                (hsv[:, :, 0] >= 35)
                & (hsv[:, :, 0] <= 85)
                & (hsv[:, :, 1] >= 90)
                & (hsv[:, :, 2] >= 100)
            )
            return float(np.mean(绿掩码)) >= 0.22
        except Exception:
            记录当前异常()
            return False

    def _判定候选是否已在升级中(self, ocr结果, 候选框, 候选文本: str) -> str:
        """只过滤顶部绿色“升级中”进度条条目；下方“建议升级/其他升级”棕色卡片的建造时长(如 2天/3天6小时)是正常可升级项，绝不误跳。"""
        try:
            cx1, cy1, cx2, cy2 = self.解析坐标(候选框)
        except Exception:
            记录当前异常()
            return ""
        候选中心y = (cy1 + cy2) / 2.0

        升级中y: float | None = None
        可用区y: float | None = None
        for 项 in ocr结果 or ():
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            文本 = str(项[1] or "").strip()
            if not 文本:
                continue
            try:
                _, iy1, _, iy2 = self.解析坐标(项[0])
            except Exception:
                记录当前异常()
                continue
            中心y = (iy1 + iy2) / 2.0
            规范 = self._规范候选名称(文本)
            if 规范 in {"升级中", "正在升级", "升级列表"}:
                升级中y = 中心y if 升级中y is None else min(升级中y, 中心y)
            elif any(标 in 规范 for 标 in ("建议升级", "建设升级", "其他升级", "可使用", "可用")):
                if 升级中y is None or 中心y > 升级中y:
                    可用区y = 中心y if 可用区y is None else min(可用区y, 中心y)

        # 新版右侧抽屉顶部“建议升级/其他升级”之上的位置就是正在升级中的绿色进度条
        if 可用区y is not None and 候选中心y < 可用区y - 4:
            return "位于“建议升级”之上的升级中区域"
        if 升级中y is not None and 可用区y is not None and 升级中y < 候选中心y < 可用区y:
            return "位于“升级中”分区"
        if self._行背景为绿色升级进度条(cx1, cy1, cx2, cy2):
            return "绿色升级进度条"
        return ""

    @classmethod
    def _建筑候选命中(cls, 规范目标名: str, 原目标名: str, OCR规范名: str) -> bool:
        return 同名(规范目标名, OCR规范名)

    # ---------------------- OCR处理 ----------------------
    def 尝试选中指定建筑(self, ocr结果) -> bool:
        """判断ocr结果中是否有指定建筑，有则选中，没有则直接返回"""
        """判断 OCR 结果中是否有指定建筑列表里的建筑"""
        规范目标 = [
            (建筑, self._规范候选名称(建筑))
            for 建筑 in self.建筑列表
            if self._规范候选名称(建筑)
        ]
        规范排除 = {
            self._规范候选名称(名称)
            for 名称 in self.排除建筑名称
            if self._规范候选名称(名称)
        }
        try:
            from 模块.资源分配 import 记录建筑价格

            规范 = dict(规范目标)
            记录建筑价格(self.上下文, list(规范), ocr结果,
                     lambda 名, 文: self._建筑候选命中(规范[名], 名, self._规范候选名称(文)))
        except Exception:
            记录当前异常()
        命中们 = []
        for 识别项 in ocr结果:
            if not isinstance(识别项, (list, tuple)) or len(识别项) < 2:
                continue
            OCR名称 = self._规范候选名称(str(识别项[1] or ""))
            # 用配置里的规范名称作为本轮 ID，避免“简/繁体”或 x5 数量
            # 后缀导致升级成功后无法从固定目标列表移除。
            序 = next((序 for 序, (名称, 规范名称) in enumerate(规范目标) if self._建筑候选命中(规范名称, 名称, OCR名称)), None)
            if 序 is not None:
                命中们.append((序, 识别项, OCR名称))
        if not getattr(self, "工期上限分钟", None):
            # rc378：几样都买得起时先升优先级高的，不是谁排在菜单上面升谁；接短活的照旧从上往下
            命中们.sort(key=lambda 项: 项[0])
        for 序, 识别项, OCR名称 in 命中们:
            命中目标, 文本内容 = 规范目标[序][0], str(识别项[1] or "")
            if self._规范候选名称(命中目标) in 规范排除 or OCR名称 in 规范排除:
                self.上下文.置脚本状态(
                    "这一本还没全满，先不升大本营" if OCR名称 == "大本营"
                    else f"跳过本轮已提交的建筑候选：{文本内容}"
                )
                continue

            升级中原因 = self._判定候选是否已在升级中(ocr结果, 识别项[0], 文本内容)
            if 升级中原因:
                self.上下文.置脚本状态(
                    f"跳过正在升级中的建筑候选：{文本内容}（{升级中原因}）"
                )
                continue

            if self._这一行是新卡(识别项[0]):      # 还没摆的新建筑，点了是进摆放，不是升级；归「摆新建筑」管
                continue

            from 模块.刷墙工人 import 这一行工期, 这一行秒数

            上限 = getattr(self, "工期上限分钟", None)
            if 上限:
                工期 = 这一行工期(ocr结果, 识别项[0])
                if 工期 is None or 工期 > 上限:
                    continue

            try:
                x1, y1, x2, y2 = self.解析坐标(识别项[0])
            except Exception as e:
                self.上下文.置脚本状态(f"坐标解析失败: {str(e)}")
                continue

            if not self.检查升级条件(x1, y1, x2, y2):
                self.上下文.置脚本状态(f"{str(文本内容)}，不够资源升级，继续寻找")
                红价 = getattr(self.上下文, "_菜单红价建筑", None)
                if isinstance(红价, set):
                    红价.add(str(命中目标))
                continue

            self.上下文.置脚本状态(f"找到目标建筑: {str(文本内容)}, 尝试选中升级")
            self.当前建筑 = 命中目标
            self.当前工期秒 = 这一行秒数(ocr结果, 识别项[0])      # 派出去以后马上记进「正在升级」
            return self.选中建筑(x1, y1, x2, y2)

        return False

    def _这一行是新卡(self, 坐标列表) -> bool:
        """蓝底的「[新]」卡：名字下面 10~20 那一条是亮蓝色（跟 摆放新建筑.找新卡 一样的量法）。"""
        try:
            _, 上, _, 下 = self.解析坐标(坐标列表)
            中 = (上 + 下) // 2
            图 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            if getattr(图, "shape", ())[:2] != (600, 800):
                return False
            色 = cv2.cvtColor(图[中 + 10:中 + 20, 690:728], cv2.COLOR_BGR2HSV)
            return float(((色[:, :, 0] >= 94) & (色[:, :, 0] <= 106) & (色[:, :, 1] >= 140) & (色[:, :, 2] >= 180)).mean()) >= 0.5
        except Exception:
            记录当前异常()
            return False

    def 解析坐标(self, 坐标列表):
        """解析OCR坐标"""
        if not 坐标列表 or any(len(点) < 2 for 点 in 坐标列表):
            raise ValueError("OCR坐标为空或格式无效")
        所有x = [点[0] for 点 in 坐标列表]
        所有y = [点[1] for 点 in 坐标列表]
        区域左, 区域上, _, _ = 锚定(self.建造面板OCR区域)
        左上x = int(min(所有x)) + 区域左
        左上y = int(min(所有y)) + 区域上
        # 右边界必须跟随 OCR 框的实际位置。写死为 595 会把屏幕右侧
        # 的建筑裁掉，随后点击到错误区域或一直重复扫描。
        右下x = int(max(所有x)) + 区域左
        右下y = int(max(所有y)) + 区域上
        if 右下x <= 左上x or 右下y <= 左上y:
            raise ValueError(f"OCR坐标范围无效: {坐标列表}")
        return 左上x, 左上y, 右下x, 右下y

    # ---------------------- 升级检查与点击 ----------------------
    忽略价格 = False        # 用建筑之锤时不花资源，红价也可以点

    def 检查升级条件(self, x1, y1, x2, y2) -> bool:
        """检查资源是否足够"""
        if self.忽略价格:
            return True
        区域图像 = self.上下文.op.获取屏幕图像cv(x1, y1, x2, y2)
        if self.是否包含指定颜色_HSV(区域图像, (250, 135, 124), **self.默认颜色阈值):
            return False
        return not self._这一行价格发红((y1 + y2) // 2)

    def _这一行价格发红(self, 名字y: int) -> bool:
        """价格在名字右下方（800×600 里低约 13）。红价＝不够，不用点开看。

        12/19 00:00 圣水 66 万，8 个红价建筑逐个点开、关掉、从头翻菜单，派一次工 7 分钟。
        实机红价的粉红像素 80~138 个，白价是 0。
        """
        try:
            图 = self.上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            if getattr(图, "shape", ())[:2] != (600, 800):
                return False
            块 = cv2.cvtColor(图[名字y + 2:名字y + 24, 730:786], cv2.COLOR_BGR2HSV)
            红 = ((块[:, :, 0] <= 8) | (块[:, :, 0] >= 172)) & (块[:, :, 1] > 95) & (块[:, :, 2] > 225)
            return int(红.sum()) >= 45
        except Exception:
            记录当前异常()
            return False

    @staticmethod
    def _还是同一屏(上轮, 当前) -> bool:
        """滑不动了＝列表到底。只比名字，时间和个别读花的字不算。

        12/19 01:34 到底后「0秒」一会读成「口秒」、「中」时有时无，逐字比较一直不相等，
        空滑了 12 次、1 分多钟才超时。正常翻一屏，前后只有三四成名字相同。
        """
        if 上轮 is None or 当前 is None:
            return False
        if 上轮 == 当前:
            return True
        from 任务流程.建筑升级.升级普通建筑 import 看起来像建筑

        甲, 乙 = ({文 for 文 in 屏 if 看起来像建筑(文)} for 屏 in (上轮, 当前))
        return min(len(甲), len(乙)) >= 5 and len(甲 & 乙) >= 0.8 * max(len(甲), len(乙))

    @staticmethod
    def _是建造菜单页(结果) -> bool:
        """两帧确认的「建造菜单展开」，或只认到一帧的「建造菜单展开候选」都算。

        rc272：12/18 08:02 页面还只是候选（页面=未知），英雄行点击和收起点击都
        只认 "建造菜单展开"，两次都被护栏拦下，进了安全待命。
        """
        if 结果 is None:
            return False
        页面 = str(getattr(结果, "页面", "") or "")
        if 页面 == "建造菜单展开":
            return True
        return 页面 == "未知" and any(
            "建造菜单展开候选" in str(项) for 项 in (getattr(结果, "依据", ()) or ())
        )

    def 选中建筑(self, x1, y1, x2, y2) -> bool:
        """点击经 OCR 确认的建造面板条目；建造菜单展开态走已确认安全点避免被关闭X护栏误拒。"""
        中心x = (x1 + x2) // 2 + random.randint(-5, 5)
        中心y = (y1 + y2) // 2 + random.randint(-5, 5)
        安全点击 = getattr(self.上下文, "点击已确认安全按钮", None)
        if self._是建造菜单页(getattr(self.上下文, "_最近点击页面结果", None)) and callable(安全点击):
            if 安全点击(中心x, 中心y, 延时=1500) is False:
                self.上下文.置脚本状态("建筑候选点击被安全层拒绝，停止当前升级目标")
                self.上下文.页面恢复失败 = True
                return False
            return True
        if self.上下文.点击(中心x, 中心y, 延时=1500) is False:
            if self._是建造菜单页(getattr(self.上下文, "_最近点击页面结果", None)) and callable(安全点击):
                if 安全点击(中心x, 中心y, 延时=1500) is not False:
                    return True
            self.上下文.置脚本状态("建筑候选点击被安全层拒绝，停止当前升级目标")
            self.上下文.页面恢复失败 = True
            return False
        return True

    # ---------------------- 工具函数 ----------------------
    @staticmethod
    def 是否包含指定颜色_HSV(图像: np.ndarray, 目标RGB: tuple,
                             色差H=10, 色差S=100, 色差V=100,
                             最少像素数=1000, 是否可视化=False) -> bool:
        """判断图像中是否包含指定颜色块"""
        hsv图像 = cv2.cvtColor(图像, cv2.COLOR_BGR2HSV)
        目标色_BGR = np.uint8([[list(reversed(目标RGB))]])
        目标色_HSV = cv2.cvtColor(目标色_BGR, cv2.COLOR_BGR2HSV)[0][0]
        h, s, v = map(int, 目标色_HSV)

        下限 = np.array([max(0, h - 色差H), max(0, s - 色差S), max(0, v - 色差V)])
        上限 = np.array([min(179, h + 色差H), min(255, s + 色差S), min(255, v + 色差V)])
        掩码 = cv2.inRange(hsv图像, 下限, 上限)
        匹配像素数 = cv2.countNonZero(掩码)

        if 是否可视化:
            cv2.imshow("原图", 图像)
            cv2.imshow("匹配掩码", 掩码)
            cv2.waitKey(0)
            cv2.destroyAllWindows()

        return 匹配像素数 >= 最少像素数
