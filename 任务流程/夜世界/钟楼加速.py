"""夜世界时光钟楼：每 22 小时一次的免费加速、闲着的钟楼药水；顺手收宝石矿（rc364，2026-12-23 副号实机走通）。

- 免费加速：钟楼头上冒时钟气泡就是好了 → 点钟楼 → 底部「24分钟 免费提速！」→ 确认窗绿色「提速」（窗里写着
  「每22小时可免费提速一次」）→ 面板变成「提速/强化还剩 23分钟59秒」。6 级一次 24 分钟，顶 4 小时。
- 钟楼药水：同一个面板右边的蓝色「提速」→ 确认窗「提速建筑大师基地？」蓝色按钮「1」，30 分钟顶 5 小时。
  和加速药水一样只给新手号用；两个大师都忙、省得下的时间够多才用。
- 宝石矿：头上冒宝石气泡就点一下，收完气泡就没了。

以前只认「免费加速」、旁边有数字就不敢点，12/13 起一次都没成过。绿色带宝石价的加速按钮绝不点。
"""
from __future__ import annotations

import re
import time
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from 任务流程.日常 import 日常公共
from 任务流程.日常.战斗糕点 import _截图, _读文字
from 工具包.商店安全词 import 匹配真钱价格
from 工具包.异常记录 import 记录当前异常
from 工具包.运行路径 import 解析数据子路径

钟楼任务键 = "night_clock_tower"
免费间隔秒 = 22 * 3600
失败间隔秒 = 3 * 3600
都闲着间隔秒 = 20 * 60
没药水间隔秒 = 12 * 3600
药水顶几秒 = 4.5 * 3600           # 30 分钟按 10 倍走，多走 4.5 小时
省够几秒才用 = 8 * 3600           # 至少两样差不多吃满
等几秒就将就 = 24 * 3600          # 一天都凑不到两样，一样吃满也用
钟楼最低分 = 0.55                 # 同一座、指针转了 0.87；另一个号等级不同 0.65（12/23 20:08）；别的建筑最高 0.37。点开还会核对名字
气泡最低分 = 0.80                 # 实机：对的 1.00，别的夜世界画面最高 0.54
面板区 = (140, 360, 680, 570)
按钮区 = (160, 440, 660, 565)
确认窗区 = (200, 100, 620, 480)
_禁点词 = ("宝石", "寶石", "gem", "购买", "購買", "buy", "商店", "shop")
_工期 = re.compile(r"\d{1,2}(分[钟鐘种锺]?|小时|小時)(\d{1,2}(分[钟鐘种锺]?|秒))?")


@lru_cache(maxsize=4)
def _模板(名: str):
    文件 = Path(__file__).resolve().parents[2] / "img" / "夜世界气泡" / f"{名}.png"
    return cv2.imdecode(np.fromfile(str(文件), np.uint8), cv2.IMREAD_COLOR) if 文件.exists() else None


def 找气泡(图像, 名: str) -> tuple[int, int] | None:
    """建筑头上的「时钟」「宝石」气泡在哪；没有返回 None。"""
    模板 = _模板(名)
    if 模板 is None or getattr(图像, "shape", None) != (600, 800, 3):
        return None
    _, 分, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(图像, 模板, cv2.TM_CCOEFF_NORMED))
    中 = (x + 模板.shape[1] // 2, y + 模板.shape[0] // 2)
    # 左边一列、右上资源栏、右下建造按钮都是界面，气泡只会在地图上
    return 中 if 分 >= 气泡最低分 and 130 <= 中[0] <= 700 and 25 <= 中[1] <= 470 else None


def _自己的样子() -> Path:
    """这个号的钟楼长什么样：第一次点中以后自己存的（每一级样子不同）。"""
    from 模块 import 多账号隔离

    槽 = str(多账号隔离.读取索引().get("当前槽键") or "default")
    return Path(解析数据子路径("数据集", "钟楼样子")) / f"{槽}.png"


def 找钟楼(图像) -> tuple[int, int] | None:
    """免费加速还在冷却时没有气泡，直接在画面上认钟楼。

    12/23 16:19、18:18：两瓶钟楼药水想用却用不掉——记着的坐标落在空地上（每次进来画面会偏），
    建造菜单里又没有它。指针在转，同一座也只有 0.87 分；别的建筑最高 0.37。
    """
    if getattr(图像, "shape", None) != (600, 800, 3):
        return None
    自己 = None
    try:
        if (文件 := _自己的样子()).is_file() and 文件.stat().st_size:
            自己 = cv2.imdecode(np.fromfile(str(文件), np.uint8), cv2.IMREAD_COLOR)
    except Exception:
        记录当前异常()
    for 样 in (自己, _模板("钟楼")):
        if 样 is None or 样.shape[:2] != (50, 46):
            continue
        _, 分, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(图像, 样, cv2.TM_CCOEFF_NORMED))
        中 = (x + 样.shape[1] // 2, y + 样.shape[0] // 2)
        if 分 >= 钟楼最低分 and 130 <= 中[0] <= 700 and 80 <= 中[1] <= 445:
            return 中
    return None


def _含危险(文字们) -> bool:
    return any(匹配真钱价格(文, 严格=True) or any(词 in 文.lower() for 词 in _禁点词) for 文, _ in 文字们)


def _选中钟楼(文字们) -> bool:
    return any("时光钟楼" in 文 or "時光鐘樓" in 文 or "clock tower" in 文.lower() for 文, _ in 文字们 or ())


def _色占比(图像, 区) -> tuple[float, float]:
    """（花道具的蓝色, 普通绿色）各占按钮多少。"""
    左, 上, 右, 下 = 区
    色 = cv2.cvtColor(图像[上:下, 左:右], cv2.COLOR_BGR2HSV)
    蓝 = (色[:, :, 0] >= 95) & (色[:, :, 0] <= 118) & (色[:, :, 1] > 90) & (色[:, :, 2] > 110)
    绿 = (色[:, :, 0] >= 30) & (色[:, :, 0] <= 84) & (色[:, :, 1] > 100) & (色[:, :, 2] > 110)
    return float(蓝.mean()), float(绿.mean())


def _按钮含宝石绿(图像, 点: tuple[int, int]) -> bool:
    """检查按钮内部图标区是否出现翡翠绿宝石图标（排除主世界 H=43 草地与夜世界低饱和青绿草地）。"""
    if 图像 is None or not hasattr(图像, "shape"):
        return False
    h, w = 图像.shape[:2]
    cx, cy = int(点[0]), int(点[1])
    x1, y1 = max(0, cx - 34), max(0, cy - 32)
    x2, y2 = min(w, cx + 34), min(h, cy + 12)
    if x2 <= x1 or y2 <= y1:
        return False
    块 = cv2.cvtColor(图像[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    绿 = (块[:, :, 0] >= 50) & (块[:, :, 0] <= 84) & (块[:, :, 1] >= 140) & (块[:, :, 2] >= 140)
    return int(绿.sum()) >= 45


def 查找时光钟楼免费加速按钮(图像, 文字们) -> tuple[int, int] | None:
    """选中的是钟楼、写着「免费提速／免费加速」、附近除了「24分钟」没有别的数字，才返回按钮位置。"""
    if not _选中钟楼(文字们):
        return None
    左, 上, 右, 下 = 按钮区
    按钮 = next((点 for 文, 点 in 文字们 if 左 <= 点[0] <= 右 and 上 <= 点[1] <= 下
               and re.search(r"免[费費](提|加)速|free boost", 文.lower())), None)
    if 按钮 is None:
        return None
    for 文, (x, y) in 文字们:
        if abs(x - 按钮[0]) > 70 or abs(y - 按钮[1]) > 40:
            continue
        if (re.search(r"\d", 文) and not _工期.fullmatch(文)) or _含危险([(文, None)]) or "升级" in 文 or "升級" in 文:
            return None
    return None if _按钮含宝石绿(图像, 按钮) else (int(按钮[0]), int(按钮[1]))


def 还剩秒(文字们) -> int | None:
    """面板上「提速/强化还剩 23分钟59秒」；没在加速返回 None。"""
    头 = next((点 for 文, 点 in 文字们 or () if "还剩" in 文 or "還剩" in 文), None)
    if 头 is None or not _选中钟楼(文字们):
        return None
    for 文, (x, y) in 文字们:
        if abs(x - 头[0]) <= 45 and 30 <= y - 头[1] <= 95 and _工期.fullmatch(文):
            时, 分, 秒 = (int(m[1]) if (m := re.search(rf"(\d+){名}", 文)) else 0 for 名 in ("小[时時]", "分", "秒"))
            return 时 * 3600 + 分 * 60 + 秒
    return None


def 药水按钮(图像, 文字们) -> tuple[int, int] | None:
    """钟楼面板最右边蓝底的「提速」。绿的是宝石、灰的是没有药水，都不要。"""
    if not _选中钟楼(文字们) or getattr(图像, "shape", None) != (600, 800, 3):
        return None
    for 文, (x, y) in 文字们:
        if 文 in ("提速", "加速") and 480 <= y <= 520 and 40 <= x <= 760:
            蓝, 绿 = _色占比(图像, (x - 38, y - 78, x + 38, y + 16))
            if 蓝 >= 0.5 and 绿 <= 0.02:
                return int(x), int(y) - 25
    return None


def 免费确认(图像, 文字们) -> tuple[int, int] | None:
    """「免费提速！…每22小时可免费提速一次！」窗里那颗绿色「提速」；按钮上有数字（宝石价）就不是。"""
    全文 = "".join(文 for 文, _ in 文字们)
    if (_含危险(文字们) or not any(re.match(r"免[费費](提|加)速", 文) and 130 <= y <= 200 for 文, (_, y) in 文字们)
            or "小时可免费" not in 全文 or "10倍" not in 全文):
        return None
    在按钮上 = [(文, 点) for 文, 点 in 文字们 if 330 <= 点[0] <= 476 and 370 <= 点[1] <= 450]
    if len(在按钮上) != 1 or 在按钮上[0][0] not in ("提速", "加速") or _色占比(图像, (330, 368, 476, 452))[1] < 0.6:
        return None
    return int(在按钮上[0][1][0]), int(在按钮上[0][1][1])


def 药水确认(图像, 文字们) -> tuple[int, int] | None:
    """「提速建筑大师基地？在30分钟内…」窗里的蓝色按钮（花一瓶药水）。"""
    全文 = "".join(文 for 文, _ in 文字们)
    if (_含危险(文字们) or not any("建筑大师基地" in 文 and 165 <= y <= 200 for 文, (_, y) in 文字们)
            or "30分" not in 全文 or "10倍" not in 全文):
        return None
    蓝, 绿 = _色占比(图像, (325, 335, 470, 420))
    return (397, 378) if 蓝 >= 0.6 and 绿 <= 0.02 else None


def 能省几秒(账本: dict | None, 现在: float, 顶几秒: float = 药水顶几秒) -> float:
    """这会儿开 10 倍，夜世界正在升的各项一共能少等多久。"""
    return sum(max(0.0, min(顶几秒, float(项.get("预计完成时间戳") or 0) - 现在))
               for 项 in ((账本 or {}).get("进行中项目") or {}).values()
               if isinstance(项, dict) and 项.get("世界") == "夜世界")


def 账本提前(根目录, 快了几秒: float, 现在: float) -> None:
    """加速以后夜世界的完工时间都提前了；账本不跟着改，就要等到原来的时间才去派下一项。"""
    from 模块 import 托管决策脑, 托管巡检日志

    try:
        with 托管决策脑.档案锁:
            账本 = 托管决策脑.读取档案(根目录)
            改过 = False
            for 项 in (账本.get("进行中项目") or {}).values():
                完 = float(项.get("预计完成时间戳") or 0) if isinstance(项, dict) and 项.get("世界") == "夜世界" else 0
                if 完 > 现在:
                    项["预计完成时间戳"] = 新 = max(现在 + (完 - 现在) / 10, 完 - 快了几秒)
                    项["预计完成时刻"], 改过 = 托管巡检日志.格式化时刻(新), True
            if 改过:
                托管决策脑.保存档案(账本, 根目录, 现在=现在)
    except Exception:
        记录当前异常()


class 钟楼加速Mixin:
    """给 ``夜世界发育任务`` 用；人要已经在夜世界主页。"""

    def _读面板(self, 区=面板区):
        图 = _截图(self.上下文)
        return 图, _读文字(self.上下文, 图, 区)

    def _点一下(self, 点, 等: int = 1200) -> bool:
        if self.上下文.点击已确认安全按钮(int(点[0]), int(点[1])) is False:
            return False
        self.上下文.脚本延时(等)
        return True

    def 收宝石矿(self, 图=None) -> bool:
        点 = 找气泡(_截图(self.上下文) if 图 is None else 图, "宝石")
        if 点 is None or not self._点一下(点, 900):
            return False
        self.上下文.置脚本状态("夜世界宝石矿：收了一次免费宝石")
        self._收尾关闭残留面板("收宝石矿后收尾")
        return True

    def 尝试免费钟楼加速(self) -> bool:
        """收宝石矿、开免费加速、该用药水时用一瓶；开成了加速返回 True。"""
        try:
            图, 记录, 现在 = _截图(self.上下文), 日常公共.读取任务记录(self.数据库, 钟楼任务键), time.time()
            self.收宝石矿(图)
            气泡 = 找气泡(图, "时钟")
            if 气泡 is None and 日常公共.冷却剩余秒(记录) > 0:
                return self._该用药水(记录, 现在) and self._用钟楼药水(记录, 现在)
            大师 = self._查询建筑大师状态()
            if 大师 is not None and 大师[0] == 大师[1] and 能省几秒(self._夜账本(), 现在) <= 0:
                self._记钟楼(下次检查时间=现在 + 都闲着间隔秒)      # 什么都没在升，先派活再加速
                return False
            if not self._选中时光钟楼(记录, 气泡):
                self._记钟楼(下次检查时间=现在 + 失败间隔秒)
                self.上下文.置脚本状态("夜世界时光钟楼：没选中它，3 小时后再试")
                留 = getattr(self.上下文, "保存待命现场截图", None)
                if callable(留):
                    留("夜世界时光钟楼没选中")
                return False
            return self._开免费加速(现在)
        except Exception as 异常:
            记录当前异常()
            self.上下文.置脚本状态(f"夜世界时光钟楼加速检查出错，跳过：{异常}")
            return False

    # ------------------------------------------------------------ 里面的步骤
    def _记钟楼(self, **改) -> None:
        日常公共.写入任务记录(self.数据库, 钟楼任务键, {**日常公共.读取任务记录(self.数据库, 钟楼任务键), **改})

    def _夜账本(self) -> dict:
        from 模块 import 托管决策脑

        return 托管决策脑.读取档案(getattr(self.上下文, "_托管巡检根目录", None))

    def _回第一块地(self, 图) -> str:
        """钟楼只在第一块地。12/23 23:28：刚去第二块地升完圣水瓶，镜头停在那边，想用药水却找不到钟楼。"""
        from 任务流程.世界跳转.到主世界任务 import 到主世界任务

        try:
            导航 = 到主世界任务(self.上下文)
            return 导航._尝试从夜世界二阶段切回一阶段(self.上下文, 图) if 导航._是否处于夜世界二阶段(图) else ""
        except Exception:
            记录当前异常()
            return ""

    def _选中时光钟楼(self, 记录: dict, 气泡=None) -> bool:
        """点开钟楼，底部出现它的名字才算；气泡、上次的位置、建造菜单依次试。"""
        看到 = 找钟楼(_截图(self.上下文))
        if 气泡 is None and 看到 is None:
            # 12/23 19:26：进夜世界直接去打竞赛的，镜头还没拉远，钟楼比模板大、也可能在画面外，白等 3 小时
            拉远 = getattr(self.上下文, "游戏内拉远视距", None)
            if callable(拉远):
                拉远(次数=5)
                图 = _截图(self.上下文)
                气泡, 看到 = 找气泡(图, "时钟"), 找钟楼(图)
            if 气泡 is None and 看到 is None:
                回了 = self._回第一块地(_截图(self.上下文))
                if 回了 == "中止":
                    return False
                if 回了 == "成功":
                    图 = _截图(self.上下文)
                    气泡, 看到 = 找气泡(图, "时钟"), 找钟楼(图)
        点们 = [(气泡[0], min(435, 气泡[1] + 40))] if 气泡 else []
        if 看到 is not None:
            点们.append(看到)
        上次 = 记录.get("上次坐标")
        if isinstance(上次, (list, tuple)) and len(上次) == 2 and 130 <= int(上次[0]) <= 665 and 80 <= int(上次[1]) <= 440:
            点们.append((int(上次[0]), int(上次[1])))
        for 点 in 点们:
            if self._点一下(点) and _选中钟楼(self._读面板()[1]):
                self._记钟楼(上次坐标=[int(点[0]), int(点[1])])
                self._钟楼点 = (int(点[0]), int(点[1]))
                return True
            self._收尾关闭残留面板("夜世界时光钟楼候选点未命中收尾")
        成了, 文字 = self._公共_打开建造菜单并切换标签(self.上下文, "建筑和英雄", 夜世界=True)
        if not 成了:
            return False
        命中 = self._在当前菜单标签查找目标(
            ["时光钟楼", "時光鐘樓"], 初始ocr=文字, 排除集合=set(), 允许兜底=False, 跳过城墙=True,
            最大滑动次数=2, 保活说明="夜世界钟楼菜单扫描")
        if 命中 is None:
            self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明="关闭夜世界建造菜单")
            return False
        self._公共_点击建造菜单安全点(self.上下文, 命中[1][0], 命中[1][1], 延时=900)
        if _选中钟楼(self._读面板()[1]):
            return True
        self._收尾关闭残留面板("关闭夜世界时光钟楼面板")
        return False

    def _开免费加速(self, 现在: float) -> bool:
        图, 字 = self._读面板()
        按钮, 剩 = 查找时光钟楼免费加速按钮(图, 字), 还剩秒(字)
        if 按钮 is None:
            self._收尾关闭残留面板("关闭夜世界时光钟楼面板")
            if 剩:
                self._记钟楼(加速到=现在 + 剩, 下次检查时间=现在 + 剩 + 60)
            else:
                self._记钟楼(下次检查时间=现在 + 失败间隔秒)
            return False
        self._点一下(按钮, 1400)
        图, 字 = self._读面板(确认窗区)
        确认 = 免费确认(图, 字)
        if 确认 is not None:
            self._点一下(确认, 1800)
        return self._看成没成("免费加速", 现在, 免费间隔秒)

    def _记样子(self) -> None:
        """点中过、面板也关了：把这座钟楼现在的样子存下来，下次照着找。"""
        点 = getattr(self, "_钟楼点", None)
        if 点 is None:
            return
        try:
            图 = _截图(self.上下文)
            if 找钟楼(图) is not None:
                return                          # 已经认得，不用再存
            x, y = 点
            块 = 图[y - 25:y + 25, x - 23:x + 23]
            if 块.shape[:2] != (50, 46):
                return
            文件 = _自己的样子()
            文件.parent.mkdir(parents=True, exist_ok=True)
            cv2.imencode(".png", 块)[1].tofile(str(文件))
        except Exception:
            记录当前异常()

    def _该用药水(self, 记录: dict, 现在: float) -> bool:
        if (not 账号可用药水(self.上下文) or 现在 < float(记录.get("药水下次") or 0) or 现在 < float(记录.get("加速到") or 0)):
            return False
        省 = 能省几秒(self._夜账本(), 现在)
        想用 = float(记录.get("药水想用") or 0)
        if 省 < 0.95 * 药水顶几秒:
            return False
        if 省 < 省够几秒才用 and not (想用 and 现在 - 想用 >= 等几秒就将就):
            if not 想用:
                self._记钟楼(药水想用=现在)
            return False
        大师 = self._查询建筑大师状态()
        return 大师 is not None and 大师[0] == 0

    def _用钟楼药水(self, 记录: dict, 现在: float) -> bool:
        if not self._选中时光钟楼(记录):
            self._记钟楼(药水下次=现在 + 失败间隔秒)
            self.上下文.置脚本状态("钟楼药水：想用一瓶，但没在画面上找到时光钟楼，3 小时后再试")
            留 = getattr(self.上下文, "保存待命现场截图", None)
            if callable(留):
                留("钟楼药水没找到钟楼")
            return False
        图, 字 = self._读面板()
        剩, 按钮 = 还剩秒(字), 药水按钮(图, 字)
        if 剩 or 按钮 is None:
            self._收尾关闭残留面板("关闭夜世界时光钟楼面板")
            self._记钟楼(**({"加速到": 现在 + 剩} if 剩 else {"药水下次": 现在 + 没药水间隔秒}))
            return False
        self._点一下(按钮, 1400)
        图, 字 = self._读面板(确认窗区)
        确认 = 药水确认(图, 字)
        if 确认 is None:
            self.上下文.置脚本状态("钟楼药水：没认清确认窗，不点")
            self._收尾关闭残留面板("关闭钟楼药水确认窗")
            self._记钟楼(药水下次=现在 + 失败间隔秒)
            return False
        self._点一下(确认, 1800)
        return self._看成没成("钟楼药水", 现在, None)

    def _看成没成(self, 什么: str, 现在: float, 间隔: float | None) -> bool:
        """面板上出现「还剩」才算开成；顺便把账本里夜世界的完工时间提前。"""
        剩 = 还剩秒(self._读面板()[1])
        self._收尾关闭残留面板("夜世界时光钟楼加速后收尾")
        self._记样子()
        if not 剩:
            self.上下文.置脚本状态(f"夜世界时光钟楼：点了{什么}，但没看到倒计时，3 小时后再看")
            self._记钟楼(**{"下次检查时间" if 间隔 else "药水下次": 现在 + 失败间隔秒})
            return False
        账本提前(getattr(self.上下文, "_托管巡检根目录", None), 9.0 * 剩, 现在)
        self._记钟楼(加速到=现在 + 剩, 药水想用=0, **({"下次检查时间": 现在 + 间隔} if 间隔 else {}))
        self.上下文.置脚本状态(f"夜世界时光钟楼：开了{什么}，10 倍速 {剩 // 60 + (剩 % 60 > 0)} 分钟，建造和研究都快")
        return True


def 账号可用药水(上下文) -> bool:
    """和主世界的加速药水同一个开关，也只给新手号自动用。"""
    from 模块 import 账号模式

    return (账号模式.可以升王(getattr(上下文, "账号模式", None))
            and getattr(getattr(上下文, "设置", None), "是否自动使用其他零食", False) is True)


__all__ = ["钟楼加速Mixin", "找气泡", "找钟楼", "查找时光钟楼免费加速按钮", "药水按钮", "免费确认", "药水确认", "还剩秒", "能省几秒", "账本提前"]
