"""O32 夜世界自主发育：冲第 6 工人（夜本 9）自动升级建筑 + 星空实验室研究 + 宝石矿井 + 时光钟楼免费加速。

设计目标：
- 让 24 小时托管不只是在夜世界打鱼刷墙，而是主动按第 6 工人速通路线安排空闲建筑大师升级
  夜世界大本营、宝石矿井、时光钟楼、星空实验室、储罐与防御/英雄，同时通过建造菜单
  「军队升级」标签安排空闲星空实验室自动研究夜世界兵种。
- 复用 建造菜单公共Mixin、新版直接确认弹窗（绿色资源确认按钮）与 定位安全升级按钮，严守零宝石红线。
- 默认关闭（大号零影响）；24 小时托管（新手号模式）自动开启。
"""
from __future__ import annotations

from functools import lru_cache
from 模块.名称识别 import 标准名, 名录
from 工具包.异常记录 import 记录当前异常
import re
import time

import cv2
import numpy as np

from 任务流程.世界跳转.新版界面坐标 import (
    主世界建造菜单,
    建造菜单夜世界军队升级计数区域,
    新版工人计数OCR区域,
    锚定,
)
from 任务流程.基础任务框架 import 基础任务
from 任务流程.建筑升级.升级安全识别 import 定位安全升级按钮, 费用数字发红
from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
from 任务流程.建造菜单公共 import 建造菜单公共Mixin
from 任务流程.夜世界 import 摆放新建筑
from 任务流程.日常 import 日常公共
from 任务流程.日常.战斗糕点 import _截图, _读文字
from 任务流程.日常.每日领取 import 关到主页, 找按钮
from 工具包.商店安全词 import 匹配真钱价格
from 模块 import 账号档案, 账号模式

升级任务键 = "night_develop_upgrade"
研究任务键 = "night_lab_research"
钟楼任务键 = "night_clock_tower"
升级检查间隔秒 = 15 * 60
建筑大师忙碌间隔秒 = 20 * 60
研究检查间隔秒 = 20 * 60
钟楼成功间隔秒 = 20 * 3600
钟楼失败间隔秒 = 3 * 3600

# 冲第 6 工人（夜本 9 + 小博木屋）核心建筑优先级
第六工人建筑优先序 = (
    "建筑大师大本营",
    "宝石矿井",
    "时光钟楼",
    "星空实验室",
    "储金罐",
    "圣水瓶",
    "建筑大师兵营",
    "建筑大师训练营",
    "战争机器",
    "战斗直升机",
    "多管迫击炮",
    "超级特斯拉电磁塔",
    "双管加农炮",
    "箭塔",
    "金矿",
    "圣水收集器",
    "奥仔前哨站",
    "治疗小屋",
    "熔岩火炮",
    "巨型加农炮",
    "撼地巨石",
    "守卫岗哨",
    "防空火炮",
    "空中炸弹发射器",
    "加农炮",
    "特斯拉电磁塔",
)

第六工人研究优先序 = (
    "飞龙宝宝",
    "暗夜女巫",
    "加农炮战车",
    "雷霆皮卡",
    "狂暴野蛮人",
    "野蛮人",
    "隐秘弓箭手",
    "弓箭手",
    "巨人拳击手",
    "异变亡灵",
    "炸弹兵",
    "骷髅气球",
    "电火法师",
    "野猪飞骑",
)

夜大本营 = "建筑大师大本营"
_夜世界城墙词 = ("城墙", "城牆", "围墙", "围牆", "wall")
_钟楼禁点词 = ("宝石", "寶石", "gem", "购买", "購買", "buy", "商店", "shop", "升级", "升級")
_菜单标题与杂词 = (
    "建筑和英雄", "建築和英雄", "建造和英雄", "建明和英", "建纳和英",
    "军队升级", "軍隊升級", "部队升级", "部隊升級",
    "英雄装备", "英雄裝備", "英雄战宠", "英雄戰寵",
    "建议升级", "建議升級", "建设升级", "其他升级", "其他升級",
    "博仔棚屋", "奧仔棚屋", "博仔",
    "可使用", "可用", "免费", "免費", "新",
    "x", "×", "✕", "✖", "关闭", "關閉",
)
_直接确认危险词 = (
    "建筑之锤", "建築之錘", "之锤", "之錘", "之书", "之書",
    "宝石", "寶石", "立即", "购买", "購買", "加速", "令牌",
    "黄金", "黃金", "hammer", "book", "gem", "gems", "pass", "buy",
)
_时长或数字正则 = re.compile(
    r"^(?:[\d,.\s/]+|\d+\s*(?:天|日|小时|小時|时|時|分钟|分鐘|分|秒|d|h|m|s).*|x\s*\d+)$",
    re.IGNORECASE,
)


def 规划夜世界发育(档: 账号档案.档案 | None, *, 现在: float | None = None) -> dict:
    """基于账号档案生成夜世界建筑/英雄/研究优先级队列（以冲第 6 工人为核心）。"""
    现在 = time.time() if 现在 is None else float(现在)
    if 档 is None:
        return {
            "夜本": 0,
            "缺第六工人": True,
            "建筑队列": list(第六工人建筑优先序),
            "研究队列": list(第六工人研究优先序),
        }

    缺第六工人 = not any(项.编号 == 1000064 for 项 in 档.条目)
    在升 = {id(项) for 项 in 档.升级中(现在)}
    夜可升 = [
        项 for 项 in 档.条目
        if 项.世界 == "夜世界"
        and 项.类别 in {"建筑", "英雄"}
        and id(项) not in 在升
        and (项.上限 is None or 项.等级 < 项.上限)
    ]

    序表 = {名: 序 for 序, 名 in enumerate(第六工人建筑优先序)}
    建筑序: list[str] = []
    for 项 in sorted(夜可升, key=lambda x: (序表.get(x.名称, 999), x.等级)):
        if 项.名称 not in 建筑序:
            建筑序.append(项.名称)
    # 冲第 6 工人阶段且档案里夜本未满 9 时，确保建筑大师大本营始终在候选前列
    if 缺第六工人 and 档.夜世界大本营 < 9 and "建筑大师大本营" not in 建筑序:
        建筑序.insert(0, "建筑大师大本营")
    if not 建筑序:
        建筑序 = list(第六工人建筑优先序)

    夜研究 = [
        项 for 项 in 档.某类("兵种", "夜世界")
        if id(项) not in 在升 and (项.上限 is None or 项.等级 < 项.上限)
    ]
    研序表 = {名: 序 for 序, 名 in enumerate(第六工人研究优先序)}
    研究序: list[str] = []
    for 项 in sorted(夜研究, key=lambda x: (研序表.get(x.名称, 999), -x.等级)):
        if 项.名称 not in 研究序:
            研究序.append(项.名称)
    if not 研究序:
        研究序 = list(第六工人研究优先序)

    return {
        "夜本": 档.夜世界大本营,
        "缺第六工人": 缺第六工人,
        "建筑队列": 建筑序[:26],
        "研究队列": 研究序[:16],
    }


@lru_cache(maxsize=1024)
def _清洗菜单条目名(文本: str) -> str:
    """去掉建造菜单条目后缀（如 `x 4`、`×3`、`①新`）以便匹配名称。"""
    净 = re.sub(r"\s*[x×]\s*\d+\s*$", "", str(文本 or "").strip(), flags=re.IGNORECASE)
    净 = re.sub(r"[①②③④⑤⑥⑦⑧⑨⑩]", "", 净).strip()
    return 净


@lru_cache(maxsize=1024)
def _是菜单可点击候选文本(文本: str, *, 跳过城墙: bool = True) -> bool:
    净 = _清洗菜单条目名(文本)
    if not 净 or len(净) < 2:
        return False
    低 = 净.replace(" ", "").lower()
    if 低 in _菜单标题与杂词 or any(标 == 低 for 标 in _菜单标题与杂词):
        return False
    if any(标 in 低 for 标 in ("建筑和英雄", "建築和英雄", "军队升级", "軍隊升級", "建议升级", "建議升級", "其他升级", "其他升級")):
        return False
    if _时长或数字正则.match(低):
        return False
    if 跳过城墙 and any(墙 in 低 for 墙 in _夜世界城墙词):
        return False
    if 建造菜单公共Mixin._公共_文本包含危险词(净):
        return False
    if 匹配真钱价格(净):
        return False
    return True


def 去掉锁着的行(ocr结果) -> tuple[list, list[str]]:
    """名字下面写「将实验室升级至6级」的是锁着的，点开也升不了；整行拿掉，返回 (剩下的文字, [名称])。

    实机 12/22：狂暴野蛮人、隐秘弓箭手、暗夜女巫都这样，以前每次点开才发现，各白花约 20 秒。
    """
    结果 = list(ocr结果 or [])

    def 高(项) -> float:
        try:
            return sum(float(p[1]) for p in 项[0]) / len(项[0])
        except (TypeError, ValueError, IndexError, ZeroDivisionError):
            return -999.0

    锁行 = [高(项) for 项 in 结果 if 高(项) > 0 and re.search(r"升[级級]至\d+[级級]", re.sub(r"\s", "", str(项[1] or "")))]
    if not 锁行:
        return 结果, []
    剩下, 锁着 = [], []
    for 项 in 结果:
        y = 高(项)
        if not any(-4 <= 锁y - y <= 24 for 锁y in 锁行):
            剩下.append(项)
        elif not any(abs(锁y - y) < 1 for 锁y in 锁行):
            锁着.append(标准名(_清洗菜单条目名(str(项[1] or ""))))
    return 剩下, [名 for 名 in 锁着 if 名]


def 去掉买不起的行(ocr结果, 菜单图, 左: int = 585, *, 留圣水: bool = False) -> tuple[list, dict[str, int]]:
    """菜单里价格是红字就是钱不够：整行拿掉，返回 (剩下的文字, {名称: 价格})。

    实机 12/22：红字价格的红色占 0.29～0.35，买得起的是 0.0。以前每行都点开窗才知道
    买不起，一轮要一分多钟。没有图或读不出价格就不拦，照旧点开看。
    留圣水：大本营等着的新建筑要圣水，标圣水价的行也一起拿掉。
    """
    结果 = list(ocr结果 or [])
    if not isinstance(菜单图, np.ndarray) or 菜单图.ndim != 3:
        return 结果, {}

    def 中心(项):
        xs, ys = [float(p[0]) for p in 项[0]], [float(p[1]) for p in 项[0]]
        return sum(xs) / len(xs), sum(ys) / len(ys)

    红价: list[tuple[float, int, bool]] = []
    for 项 in 结果:
        try:
            x, y = 中心(项)
            文 = re.sub(r"\s", "", str(项[1] or ""))
        except (TypeError, ValueError, IndexError, ZeroDivisionError):
            continue
        if x < 735 or not re.fullmatch(r"[\d,.]{3,}", 文):
            continue
        块 = 菜单图[max(0, int(y) - 7):int(y) + 7, max(0, 730 - 左):783 - 左]
        if not 块.size:
            continue
        hsv = cv2.cvtColor(np.ascontiguousarray(块), cv2.COLOR_BGR2HSV)
        红 = ((hsv[:, :, 0] <= 8) | (hsv[:, :, 0] >= 172)) & (hsv[:, :, 1] >= 80) & (hsv[:, :, 2] >= 170)
        不够 = float(红.mean()) >= 0.12
        if 不够 or (留圣水 and 摆放新建筑.价格资源(菜单图, y, 左) == "圣水"):
            红价.append((y, int(re.sub(r"\D", "", 文)), 不够))
    if not 红价:
        return 结果, {}
    剩下, 买不起 = [], {}
    for 项 in 结果:
        try:
            x, y = 中心(项)
        except (TypeError, ValueError, IndexError, ZeroDivisionError):
            剩下.append(项)
            continue
        价 = next(((价, 不够) for 价y, 价, 不够 in 红价 if 2 <= 价y - y <= 30), None) if x < 735 else None
        文 = str(项[1] or "").strip()
        if 价 is not None and _是菜单可点击候选文本(文):
            if 价[1]:
                买不起.setdefault(标准名(_清洗菜单条目名(文)), 价[0])
            continue
        剩下.append(项)
    return 剩下, 买不起


钱变多门槛 = 100_000


def _现有夜世界资源(数据库) -> dict[str, int]:
    try:
        夜 = (getattr(数据库.获取最新完整状态(), "状态数据", None) or {}).get("夜世界资源") or {}
        return {名: int(夜.get(名) or 0) for 名 in ("金币", "圣水")}
    except Exception:
        记录当前异常()
        return {}


def 钱变多了(数据库) -> bool:
    """上次把升级、研究都看过一遍全买不起，之后金币圣水都没多多少，就别每场打完再翻一遍菜单。

    12/22：夜金币一直满着，每打一场（1 分 27 秒）都强制重查一遍，要 1 分 48 秒。
    没记过、读不出来都当成变多了（照查）；到点的例行检查不看这个。
    """
    try:
        记录 = 日常公共.读取任务记录(数据库, 升级任务键)
        上次 = 记录.get("不够时")
        if not isinstance(上次, dict):
            return True
        现在 = _现有夜世界资源(数据库)
        return not 现在 or any(现在[名] - int(上次.get(名) or 0) >= 钱变多门槛 for 名 in ("金币", "圣水"))
    except Exception:
        记录当前异常()
        return True


def 解析建造菜单优先目标(
    ocr结果,
    优先队列: list[str],
    *,
    排除集合: set[str] | None = None,
    允许兜底: bool = False,
    跳过城墙: bool = True,
) -> tuple[str, tuple[int, int]] | None:
    """从夜世界建造菜单 OCR 结果中，按优先队列选出最高优先级且非城墙、非升级中的目标坐标。

    - 自动忽略位于「建议升级」/「其他升级」之上的正在升级中条目（绿条区域）；
    - 自动过滤标题、数字/时长、危险词及 ``排除集合`` 中的条目；
    - 当 ``允许兜底=True`` 且优先队列本页均未命中时，回退选中首个安全可升级条目，避免工人/实验室空转。
    """
    if not ocr结果:
        return None
    排除 = {标准名(str(x)) for x in (排除集合 or ())}
    条目们: list[tuple[str, tuple[int, int]]] = []
    新建角标们: list[tuple[int, int]] = []
    建议分界y: float | None = None

    for 项 in ocr结果:
        if not isinstance(项, (list, tuple)) or len(项) < 2:
            continue
        框, 文本 = 项[0], str(项[1] or "").strip()
        if not 文本:
            continue
        if isinstance(框, (list, tuple)) and len(框) >= 4 and isinstance(框[0], (list, tuple)):
            xs = [float(p[0]) for p in 框]
            ys = [float(p[1]) for p in 框]
            点 = (int(sum(xs) / len(xs)), int(sum(ys) / len(ys)))
        elif isinstance(框, (list, tuple)) and len(框) == 2:
            点 = (int(框[0]), int(框[1]))
        else:
            continue

        无空 = 文本.replace(" ", "")
        if any(标 in 无空 for 标 in ("建议升级", "建議升級", "建设升级", "其他升级", "其他升級")):
            if 建议分界y is None or 点[1] < 建议分界y:
                建议分界y = float(点[1])
            continue
        # 过滤顶部标题栏（y < 42）与底部切换标签栏（y > 545）；
        # 2026-12-22 rc333：底行新建建筑（如 兵营 y=512）的「新」角标在 y≈528，
        # 须先在 y<=545 范围收集「新」角标，再过滤可点建筑标题到 y<=520，避免漏滤底行蓝卡。
        if 点[1] < 42 or 点[1] > 545:
            continue
        # 单字「新」角标 OCR 置信度常在 0.5~0.79，须在 0.8 阈值过滤之前收集，避免漏滤未建建筑。
        if len(无空) <= 3 and "新" in 无空:
            新建角标们.append(点)
            continue
        if 点[1] > 520:
            continue
        if len(项) >= 3 and isinstance(项[2], (float,int)) and not .8 <= 项[2] <= 1:
            continue
        条目们.append((文本, 点))

    # 若页面存在「建议升级/其他升级」分界线，则跳过分界线之上正在升级中的绿色进度条条目
    有效条目 = {}
    for 文, 点 in 条目们:
        if 建议分界y is not None and 点[1] < 建议分界y - 4:
            continue
        if not _是菜单可点击候选文本(文, 跳过城墙=跳过城墙):
            continue
        if any(abs(nx - 点[0]) <= 48 and 4 <= ny - 点[1] <= 34 for nx, ny in 新建角标们):
            continue
        净名 = 标准名(_清洗菜单条目名(文))
        if 净名 and 净名 not in 排除:
            有效条目.setdefault(净名, 点)

    for 目标 in 优先队列 or ():
        名 = 标准名(目标)
        if 名 in 有效条目:
            return 名, 有效条目[名]
    if 允许兜底:
        for 名, 点 in 有效条目.items():
            if 名 in 名录():
                return 名, 点
    return None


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
    """确认当前选中了时光钟楼且存在不含宝石/数字的「免费加速」按钮。"""
    if not 文字们:
        return None
    if not any("时光钟楼" in 文 or "時光鐘樓" in 文 or "clock tower" in 文.lower() for 文, _ in 文字们):
        return None
    操作区 = (160, 440, 660, 565)
    按钮 = 找按钮(文字们, "免费加速", 操作区) or 找按钮(文字们, "免費加速", 操作区)
    if 按钮 is None:
        按钮 = next(
            (
                (int(点[0]), int(点[1])) for 文, 点 in 文字们
                if 操作区[0] <= 点[0] <= 操作区[2]
                and 操作区[1] <= 点[1] <= 操作区[3]
                and ("免费加速" in 文 or "free boost" in 文.lower())
            ),
            None,
        )
    if 按钮 is None:
        return None
    bx, by = 按钮
    for 文, (ox, oy) in 文字们:
        if abs(ox - bx) <= 70 and abs(oy - by) <= 40:
            低 = str(文 or "").strip().lower()
            if re.search(r"\d", 文) or 匹配真钱价格(文) or any(危 in 低 for 危 in _钟楼禁点词):
                return None
    if _按钮含宝石绿(图像, 按钮):
        return None
    return 按钮


def 查找时光钟楼气泡候选点(图像, *, 最多数量: int = 4) -> list[tuple[int, int]]:
    """在夜世界主页检测时光钟楼就绪时的圆形白底时钟气泡下方建筑点击点。

    实机特征（800×600）：时光钟楼冷却结束可免费加速时，楼顶浮起一枚亮白/米白圆形表盘气泡
    （高亮度 V>=205、低饱和度 S<=50，直径约 20~42px，内含深色时针/边框像素）。
    点击气泡下方约 26px 即可选中满级时光钟楼（即使它已不在建造菜单里），随后仍须经
    ``查找时光钟楼免费加速按钮`` 严格 OCR 确认「时光钟楼」+「免费加速」且零宝石才点。
    """
    if 图像 is None or not hasattr(图像, "shape") or 图像.ndim != 3:
        return []
    图 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA) if 图像.shape[:2] != (600, 800) else 图像
    hsv = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
    白 = ((hsv[:, :, 1] <= 55) & (hsv[:, :, 2] >= 200)).astype(np.uint8)
    深 = (hsv[:, :, 2] <= 115).astype(np.uint8)
    白 = cv2.morphologyEx(白, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    候选: list[tuple[float, int, int]] = []
    for 轮廓 in cv2.findContours(白, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(轮廓)
        if not (18 <= w <= 46 and 18 <= h <= 46):
            continue
        比例 = w / float(h)
        if not (0.72 <= 比例 <= 1.38):
            continue
        cx, cy = x + w // 2, y + h // 2
        # 避开夜世界四周 HUD（左上杯段/头像、左聊天、右上资源栏、右侧商店/建造按钮、底部栏）
        if not (150 <= cx <= 640 and 95 <= cy <= 415):
            continue
        块白 = float(白[y:y + h, x:x + w].mean())
        块深 = float(深[y + 3:max(y + 4, y + h - 3), x + 3:max(x + 4, x + w - 3)].mean())
        if 块白 < 0.42 or 块深 < 0.04 or 块深 > 0.45:
            continue
        # 点击气泡下方约 26px 的时光钟楼本体
        候选.append((块白 * (1.0 + 块深), cx, min(435, cy + 26)))
    候选.sort(reverse=True)
    结果: list[tuple[int, int]] = []
    for _, cx, cy in 候选:
        if any((cx - ox) ** 2 + (cy - oy) ** 2 < 36 ** 2 for ox, oy in 结果):
            continue
        结果.append((int(cx), int(cy)))
        if len(结果) >= max(1, int(最多数量)):
            break
    return 结果


class 夜世界发育任务(建造菜单公共Mixin, 基础任务):
    """在已确认夜世界主页时，安排时光钟楼免费加速、空闲星空实验室研究与空闲建筑大师升级。"""

    建造按钮 = 主世界建造菜单
    升级按钮标签 = frozenset({"升级", "升級", "金币", "金幣", "圣水", "聖水"})
    研究按钮标签 = frozenset({"升级", "升級", "研究", "圣水", "聖水", "确认", "確認"})
    确认按钮标签 = frozenset({"升级", "升級", "确认", "確認", "金币", "金幣", "圣水", "聖水"})

    def 执行(self) -> bool:
        """执行一轮夜世界发育（时光钟楼免费加速 → 星空实验室研究 → 建筑大师升级）。"""
        钟楼 = self.尝试免费钟楼加速()
        研究 = self.执行夜世界研究()
        升级 = self.执行夜世界升级()
        return bool(钟楼 or 研究 or 升级)

    def _查询建筑大师状态(self) -> tuple[int, int] | None:
        """读取右下角建筑大师空闲/总数（例如 1/2、2/2、0/2）；无法确认返回 None。"""
        try:
            区域 = 锚定(新版工人计数OCR区域)
            结果 = self.执行OCR识别(区域)
            空闲, 总数 = 更新工人状态任务.解析工人计数(结果, 区域[0], None, 取最左=True)
            if 0 <= 空闲 <= 总数 <= 2 and 总数 > 0:
                return int(空闲), int(总数)
        except Exception:
            记录当前异常()
        return None

    def _检查建筑大师空闲(self) -> bool | None:
        状态 = self._查询建筑大师状态()
        return None if 状态 is None else (状态[0] > 0)

    def _查询星空实验室状态(self) -> tuple[int, int] | None:
        """在建造菜单展开时读取底部右侧「军队升级」标签上的星空实验室计数（0/1 或 1/1）。"""
        try:
            区域 = 锚定(建造菜单夜世界军队升级计数区域)
            结果 = self.执行OCR识别(区域)
            空闲, 总数 = 更新工人状态任务.解析工人计数(结果, 区域[0], None, 取最左=True)
            if 0 <= 空闲 <= 总数 <= 2 and 总数 > 0:
                return int(空闲), int(总数)
        except Exception:
            记录当前异常()
        return None

    def _没名字的窗对得上(self, 目标名: str, 窗结果, 图) -> bool:
        """rc305：夜世界确认窗标题只写「确定升至10级吗？」，按标题核对会全部拦下。

        12/19 05:10 实机：大师、星空实验室都闲着，7 个目标全因「标题与目标不符」没升成。
        建筑窗图标上方有名字，必须就是目标；研究窗哪里都没写名字，就拿菜单里点的那一行的
        价格和工期跟窗里对，两样都一样才算。按钮上还得看得出是金币或圣水（菜单里有要宝石的条目）。
        """
        from 模块 import 名称识别

        if not 名称识别.标题没写名字(窗结果) or not 名称识别.花的是金币或圣水(图, 窗结果):
            return False
        名们 = 名称识别.窗内名称(窗结果)
        if 名们:
            return 名们 == {名称识别.标准名(目标名)}
        菜单 = getattr(self, "_命中菜单页", None)
        命中 = 解析建造菜单优先目标(菜单, [目标名]) if 菜单 else None
        if 命中 is None:
            return False
        行 = 名称识别.菜单行价格工期(菜单, 命中[1][1])
        窗 = 名称识别.窗内价格工期(窗结果)
        if 行[0] is None or 窗[0] is None or 行[0] != 窗[0]:
            return False
        if 行[1] is not None:
            return 行[1] == 窗[1]
        # 菜单右侧「1天」等两字短工期贴近屏幕边缘偶发漏检时，仍须窗内价格完全一致且窗内存在工期。
        return 窗[1] is not None

    def _识别直接升级确认弹窗(self, 期望名称=None) -> tuple[bool, tuple[int, int] | None, str]:
        """识别新版“将XXX升至N级？”/“确定升至N级吗？”升级确认弹窗并定位安全亮绿色资源按钮。

        同时兼容两种按钮样式：
        1. 带文字标签的绿按钮（顶部「确认/升级/研究」+ 下方费用数字）；
        2. 夜世界经典/新版纯数字绿按钮（亮绿胶囊内直接显示费用数字如 ``700 000`` + 金币/圣水图标）。
        严格排除蓝色建筑之锤/之书、红字资源不足、宝石补足弹窗与真钱按钮。
        """
        图 = _截图(self.上下文)
        if 图 is None or not hasattr(图, "shape") or len(图.shape) < 3:
            return False, None, ""
        if 图.shape[:2] != (600, 800):
            图 = cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)
        try:
            OCR结果 = self.执行OCR识别((0, 0, 800, 600))
        except Exception:
            记录当前异常()
            return False, None, ""
        if not OCR结果:
            return False, None, ""

        项列表 = []
        全文片段 = []
        窗里字 = self._窗里字 = []      # 没见过的窗：把上面写的话带进日志，参谋才读得出原因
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
            if 45 <= cy <= 430 and 100 <= cx <= 700 and len(re.findall(r"[\u4e00-\u9fff]", 文)) >= 4:
                窗里字.append(文)
            if y2 <= 105 and 150 <= cx <= 680 and (
                "升至" in 文 or "upgradeto" in 文.lower() or "研究" in 文
            ):
                顶部有升至 = True

        全文 = "".join(全文片段)
        if not 顶部有升至:
            没解锁 = re.search(r"尚未解[锁鎖]|[请請]先建造", 全文)
            return False, None, "升级尚未解锁" if 没解锁 else ""
        from 模块.名称识别 import 标题相符
        if any(
            禁 in 全文
            for 禁 in ("正在进行升级", "正在進行升級", "正在研究", "立即完成", "缺少资源", "缺少資源", "资源不足", "資源不足", "宝石补足", "寶石補足")
        ):
            return False, None, ""
        if 期望名称 and not 标题相符(期望名称, OCR结果) and not self._没名字的窗对得上(期望名称, OCR结果, 图):
            return True, None, "详情标题与目标不符或无法确认"

        高, 宽 = int(图.shape[0]), int(图.shape[1])
        hsv = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)

        # 候选分两类：优先带“确认/升级/研究”标签的绿按钮，其次夜世界纯数字费用绿按钮（如 400 000 / 700 000）
        按钮候选: list[tuple[int, float, float, int, int, int, int, tuple[int, int], str]] = []
        for x1, y1, x2, y2, cx, cy, 文 in 项列表:
            if 文 in {"确认", "確認", "升级", "升級", "研究", "confirm"}:
                if not (340 <= cx <= 660 and 455 <= cy <= 545):
                    continue
                bx1 = max(0, min(宽 - 1, int(cx - 64)))
                by1 = max(0, min(高 - 1, int(cy - 18)))
                bx2 = max(bx1 + 1, min(宽, int(cx + 64)))
                by2 = max(by1 + 1, min(高, int(cy + 58)))
                点击点 = (round(cx), min(545, round(cy + 20)))
                按钮候选.append((0, cx, cy, bx1, by1, bx2, by2, 点击点, "文字"))
            elif re.fullmatch(r"[\d,.\s]+", 文):
                纯数字 = re.sub(r"\D", "", 文)
                if len(纯数字) < 3:
                    continue
                if not (240 <= cx <= 660 and 465 <= cy <= 565):
                    continue
                bx1 = max(0, min(宽 - 1, int(min(x1 - 24, cx - 55))))
                by1 = max(0, min(高 - 1, int(min(y1 - 18, cy - 34))))
                bx2 = max(bx1 + 1, min(宽, int(max(x2 + 44, cx + 75))))
                by2 = max(by1 + 1, min(高, int(max(y2 + 18, cy + 34))))
                点击点 = (min(660, round(cx + 8)), min(555, round(cy)))
                按钮候选.append((1, cx, cy, bx1, by1, bx2, by2, 点击点, "纯数字"))

        按钮候选.sort(key=lambda t: t[0])
        for _优先, cx, cy, bx1, by1, bx2, by2, 点击点, 类型 in 按钮候选:
            区域hsv = hsv[by1:by2, bx1:bx2]
            if 区域hsv.size == 0:
                continue
            # 实机标定 night_wall_elixir_confirm_rc182.png：CoC 亮绿确认按钮 H≈33~41（测试绿 H≈60），整体绿占比 ~0.67
            绿占比 = float(np.mean(
                (区域hsv[:, :, 0] >= 30) & (区域hsv[:, :, 0] <= 85)
                & (区域hsv[:, :, 1] >= 90) & (区域hsv[:, :, 2] >= 100)
            ))
            蓝占比 = float(np.mean(
                (区域hsv[:, :, 0] >= 95) & (区域hsv[:, :, 0] <= 135)
                & (区域hsv[:, :, 1] >= 90) & (区域hsv[:, :, 2] >= 100)
            ))
            if 绿占比 < 0.35 or 蓝占比 > 0.08:
                continue
            费用带 = hsv[max(by1, int(cy - 14 if 类型 == "纯数字" else cy + 6)):min(by2, int(cy + 20 if 类型 == "纯数字" else by2)), bx1:bx2]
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
                o文 for _ox1, _oy1, _ox2, _oy2, ocx, ocy, o文 in 项列表
                if (bx1 - 12) <= ocx <= (bx2 + 12) and (by1 - 8) <= ocy <= (by2 + 8)
            ]
            按钮串 = "".join(按钮内词).lower()
            if any(危 in 按钮串 for 危 in _直接确认危险词) or 匹配真钱价格(按钮串):
                continue
            费用匹配 = re.search(r"\d{3,}", 按钮串)
            if not 费用匹配:
                continue
            return True, 点击点, f"费用={费用匹配.group(0)} 绿占比={绿占比:.2f}"

        return True, None, "未找到可用的绿色资源确认按钮（可能资源不足）"

    def _收尾关闭残留面板(self, 说明: str) -> None:
        """循环关闭残留升级详情弹窗与底层建造菜单，彻底避免留着建造菜单触发安全待命。"""
        识别 = getattr(self.上下文, "识别点击画面", None)
        for _ in range(5):
            if not callable(识别):
                break
            try:
                结果 = 识别(强制=True)
            except Exception:
                记录当前异常()
                break
            页 = str(getattr(结果, "页面", "") or "")
            依据 = str(getattr(结果, "依据", "") or "")
            if 页 == "夜世界主页":
                return
            if 页 == "建造菜单展开" or "建造菜单展开" in 依据:
                try:
                    self._公共_关闭建造菜单(self.上下文, 关闭延时=550, ESC说明=说明)
                except Exception:
                    记录当前异常()
                continue
            # 升级详情弹窗/活动弹窗/未知页面：先关顶层弹窗，绝不提前 return，继续下一轮把底层建造菜单一并收起
            try:
                关到主页(self.上下文, 最多=2, 允许夜世界=True)
            except Exception:
                记录当前异常()
            try:
                self.上下文.脚本延时(350)
            except Exception:
                记录当前异常()
        # 最终兜底：若仍疑似露出建造菜单，主动再收一次红 X
        try:
            self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明=f"{说明}(兜底)")
        except Exception:
            记录当前异常()

    def _窗里写着(self) -> str:
        字 = "，".join(getattr(self, "_窗里字", None) or [])[:50]
        return f"；窗里写着「{字}」" if 字 else ""

    def _尝试提交目标升级(
        self,
        目标名: str,
        *,
        前缀: str,
        入口标签=None,
        确认标签=None,
    ) -> tuple[bool, str]:
        """点击建造菜单条目后，兼容新版直接确认弹窗与经典底部操作条完成安全提交。"""
        入口标签 = self.升级按钮标签 if 入口标签 is None else 入口标签
        确认标签 = self.确认按钮标签 if 确认标签 is None else 确认标签

        # 路径 A：新版 CoC 点建造菜单条目直接弹出“将XXX升至N级？”确认窗
        是直接窗, 绿点, 说明 = self._识别直接升级确认弹窗(目标名)
        if 是直接窗:
            if 绿点 is None:
                self._收尾关闭残留面板(f"{前缀}资源不足收尾")
                return False, f"{目标名} 资源不足或无绿色确认按钮（{说明}{self._窗里写着() if '不符' in 说明 else ''}）"
            self.上下文.置脚本状态(f"{前缀}：检测到【{目标名}】确认弹窗（{说明}），点击绿色确认 {绿点[0]},{绿点[1]}")
            if self.上下文.点击已确认安全按钮(int(绿点[0]), int(绿点[1]), 延时=1100) is False:
                self._收尾关闭残留面板(f"{前缀}点击被拒收尾")
                return False, f"{目标名} 确认按钮点击被安全护栏拒绝"
            仍在窗, _, _ = self._识别直接升级确认弹窗()
            self._收尾关闭残留面板(f"{前缀}提交后收尾")
            if 仍在窗:
                return False, f"{目标名} 点击确认后弹窗未关闭（可能资源不足或无空闲位）"
            return True, f"已提交【{目标名}】（{说明}）"

        if re.search(r"尚未解[锁鎖]|[请請]先建造", 说明):
            self._收尾关闭残留面板(f"{前缀}还没解锁收尾")
            return False, f"{目标名} 还没解锁，要先摆出新建筑"

        # 路径 B：经典底部操作条（先点「升级/研究」再确认）
        # 2026-12-22 rc333：修复旧传参 (上下文, 图像=..., 区域=..., 允许标签=...) 与
        # 升级安全识别.定位安全升级按钮(OCR结果, 按钮区域, 费用区域, 按钮标签) 签名不匹配导致的 22 次 TypeError。
        ocr1 = self.执行OCR识别((0, 0, 800, 600))
        安全升 = 定位安全升级按钮(
            ocr1,
            按钮区域=(160, 420, 660, 565),
            费用区域=(160, 380, 660, 565),
            按钮标签=入口标签,
        )
        if 安全升 is None:
            self._收尾关闭残留面板(f"{前缀}无入口按钮收尾")
            return False, f"{目标名} 资源不足或无安全升级按钮{self._窗里写着()}"

        if self.上下文.点击已确认安全按钮(int(安全升[0]), int(安全升[1]), 延时=1000) is False:
            self._收尾关闭残留面板(f"{前缀}点击被拒")
            return False, f"{目标名} 安全点击被拒，未提交"

        # 点完底部按钮后先优先走严格直接确认弹窗识别
        是确认窗, 绿点2, 说明2 = self._识别直接升级确认弹窗(目标名)
        if 是确认窗:
            if 绿点2 is None:
                self._收尾关闭残留面板(f"{前缀}二次确认不足收尾")
                return False, f"{目标名} 二次确认弹窗资源不足（{说明2}）"
            if self.上下文.点击已确认安全按钮(int(绿点2[0]), int(绿点2[1]), 延时=1100) is False:
                self._收尾关闭残留面板(f"{前缀}点击被拒")
                return False, f"{目标名} 安全点击被拒，未提交"
            仍在窗2, _, _ = self._识别直接升级确认弹窗()
            self._收尾关闭残留面板(f"{前缀}二次确认后收尾")
            if 仍在窗2:
                return False, f"{目标名} 二次确认后弹窗未关闭"
            return True, f"已提交【{目标名}】（{说明2}）"

        from 模块.名称识别 import 标题相符
        ocr2 = self.执行OCR识别((0, 0, 800, 600))
        if not 标题相符(目标名, ocr2):
            self._收尾关闭残留面板(f"{前缀}目标未核实")
            return False, f"{目标名} 详情名称未确认"
        确认 = 定位安全升级按钮(
            ocr2,
            按钮区域=(200, 340, 660, 565),
            费用区域=(200, 320, 660, 565),
            按钮标签=确认标签,
        )
        if 确认 is None:
            self._收尾关闭残留面板(f"{前缀}无确认按钮收尾")
            return False, f"{目标名} 二次确认按钮不可用或资源不足"

        if self.上下文.点击已确认安全按钮(int(确认[0]), int(确认[1]), 延时=1100) is False:
            self._收尾关闭残留面板(f"{前缀}点击被拒")
            return False, f"{目标名} 安全点击被拒，未提交"
        self._收尾关闭残留面板(f"{前缀}经典提交后收尾")
        return True, f"已提交【{目标名}】"

    @staticmethod
    def _允许重读(文):
        return _是菜单可点击候选文本(文)

    def _差一点钱就等(self, 目标名: str, 说明: str) -> bool:
        """大本营现在买不起、但仓库装得下它的价：等攒够，别把钱和大师拿去升别的。"""
        from 模块 import 名称识别

        if "资源不足" not in 说明 or "不符" in 说明:
            return False
        菜单 = getattr(self, "_命中菜单页", None)
        命中 = 解析建造菜单优先目标(菜单, [目标名]) if 菜单 else None
        价 = 名称识别.菜单行价格工期(菜单, 命中[1][1])[0] if 命中 else None
        return self._装得下(价)

    def _仓库上限(self, 资源: str) -> int:
        try:
            夜 = (getattr(self.数据库.获取最新完整状态(), "状态数据", None) or {}).get("夜世界资源") or {}
            return int((夜.get("储罐参考上限") or {}).get(资源) or 0)
        except Exception:
            记录当前异常()
            return 0

    def _装得下(self, 价: int | None) -> bool:
        """这个价金币仓库装得下，攒着等得到。"""
        return bool(价) and 0 < 价 <= self._仓库上限("金币")

    def _够摆新卡(self, 锁本: dict) -> bool:
        """大本营等着的新建筑里，有一个现在买得起了。"""
        有 = _现有夜世界资源(self.数据库)
        return any(资源 == "免费" or 有.get(资源, 0) >= 价 for 资源, 价 in (锁本.get("缺") or {}).values())

    def _在当前菜单标签查找目标(
        self,
        优先队列: list[str],
        *,
        初始ocr: list,
        排除集合: set[str],
        允许兜底: bool,
        跳过城墙: bool,
        最大滑动次数: int = 3,
        保活说明: str = "夜世界建造菜单扫描",
        找新卡: bool = False,
        留圣水: bool = False,
    ) -> tuple[str, tuple[int, int]] | None:
        """在已打开并切好标签的夜世界建造菜单中逐屏扫描，优先返回优先队列命中，其次兜底。"""
        ocr = list(初始ocr or [])
        from 模块.菜单重读 import 局部重读
        上次签名 = None
        self._买不起 = {}
        self._命中新卡 = None
        for 步 in range(最大滑动次数 + 1):
            ocr = 局部重读(self, ocr, 优先队列)
            图 = getattr(self, "_最近建造菜单帧ROI", None)
            新卡 = 摆放新建筑.找新卡(ocr, 图) if 找新卡 else []
            ocr, _ = 去掉锁着的行(ocr)
            ocr, 红字 = 去掉买不起的行(ocr, 图, 留圣水=留圣水)
            for 名, 价 in 红字.items():
                self._买不起.setdefault(名, 价)
            for 卡 in 新卡:
                self._见过新卡[卡["名称"]] = 卡
                # 红字行已经被拿掉：还留着的就是买得起的
                if 卡["名称"] in 排除集合 or 红字.get(卡["名称"]) == 卡["价"] != 0:
                    continue
                self._命中新卡 = 卡
                return 卡["名称"], 卡["坐标"]
            命中 = 解析建造菜单优先目标(
                ocr,
                优先队列,
                排除集合=排除集合,
                允许兜底=False,
                跳过城墙=跳过城墙,
            )
            if 命中 is not None:
                self._命中菜单页 = ocr
                return 命中
            if 步 >= 最大滑动次数:
                break
            当前签名 = tuple(str(项[1]).strip() for 项 in ocr if isinstance(项, (list, tuple)) and len(项) >= 2)
            if 上次签名 is not None and 当前签名 == 上次签名:
                break
            上次签名 = 当前签名
            # 与主世界一致：从下往上滑（440 -> 170）向下翻阅列表
            self._公共_快速滑动建造菜单(
                self.上下文,
                (690, 440),
                (690, 170),
                时长毫秒=420,
                保活说明=保活说明,
            )
            新ocr = self._公共_识别建造菜单(self.上下文, 失败日志前缀=f"{保活说明}OCR失败")
            if not 新ocr:
                return None
            if self._公共_包含危险词(新ocr):
                return None
            ocr = 新ocr

        # 如果前面翻过页才发现只有兜底目标，直接取当前页可用的兜底目标（避免坐标已滚出屏幕）
        if 允许兜底:
            当前兜底 = 解析建造菜单优先目标(
                ocr,
                [],
                排除集合=排除集合,
                允许兜底=True,
                跳过城墙=跳过城墙,
            )
            if 当前兜底 is not None:
                self._命中菜单页 = ocr
                return 当前兜底
        return None

    def _尝试在选中状态触发钟楼加速(self) -> bool:
        """检查当前选中面板是否为时光钟楼且有安全「免费加速」按钮；确认后点击并返回 True。"""
        图 = _截图(self.上下文)
        字 = _读文字(self.上下文, 图, (140, 360, 680, 570))
        按钮 = 查找时光钟楼免费加速按钮(图, 字)
        if 按钮 is None:
            return False
        self.上下文.置脚本状态(f"夜世界时光钟楼：触发免费 10 倍速加速（{按钮[0]},{按钮[1]}）")
        self.上下文.点击已确认安全按钮(*按钮)
        self.上下文.脚本延时(1100)
        self._收尾关闭残留面板("夜世界时光钟楼加速后收尾")
        记录 = 日常公共.读取任务记录(self.数据库, 钟楼任务键)
        记录["下次检查时间"] = time.time() + 钟楼成功间隔秒
        日常公共.写入任务记录(self.数据库, 钟楼任务键, 记录)
        return True

    def 尝试免费钟楼加速(self) -> bool:
        """尝试触发每日免费时光钟楼 10 倍速加速；同时支持未满级（建造菜单）与满级（气泡/记忆坐标）。"""
        记录 = 日常公共.读取任务记录(self.数据库, 钟楼任务键)
        if 日常公共.冷却剩余秒(记录) > 0:
            return False
        try:
            # 路径 1：优先检测夜世界地图上的就绪时钟气泡或历史记住的时光钟楼坐标（满级时光钟楼不在建造菜单里！）
            主页图 = _截图(self.上下文)
            探测点们: list[tuple[int, int]] = []
            上次坐标 = 记录.get("上次坐标")
            if isinstance(上次坐标, (list, tuple)) and len(上次坐标) == 2:
                try:
                    ux, uy = int(上次坐标[0]), int(上次坐标[1])
                    if 130 <= ux <= 665 and 80 <= uy <= 440:
                        探测点们.append((ux, uy))
                except (TypeError, ValueError):
                    pass
            for pt in 查找时光钟楼气泡候选点(主页图, 最多数量=3):
                if not any((pt[0] - ox) ** 2 + (pt[1] - oy) ** 2 < 32 ** 2 for ox, oy in 探测点们):
                    探测点们.append(pt)

            for px, py in 探测点们[:4]:
                self.上下文.点击已确认安全按钮(px, py)
                self.上下文.脚本延时(750)
                if self._尝试在选中状态触发钟楼加速():
                    新记录 = 日常公共.读取任务记录(self.数据库, 钟楼任务键)
                    新记录["上次坐标"] = [int(px), int(py)]
                    日常公共.写入任务记录(self.数据库, 钟楼任务键, 新记录)
                    return True
                self._收尾关闭残留面板("夜世界时光钟楼候选点未命中收尾")

            # 路径 2：建造菜单快速定位未满级时光钟楼
            打开成功, ocr = self._公共_打开建造菜单并切换标签(
                self.上下文,
                "建筑和英雄",
                夜世界=True,
            )
            if not 打开成功:
                return False
            命中 = self._在当前菜单标签查找目标(
                ["时光钟楼", "時光鐘樓"],
                初始ocr=ocr,
                排除集合=set(),
                允许兜底=False,
                跳过城墙=True,
                最大滑动次数=2,
                保活说明="夜世界钟楼菜单扫描",
            )
            if 命中 is None:
                self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明="关闭夜世界建造菜单")
                记录["下次检查时间"] = time.time() + 钟楼失败间隔秒
                日常公共.写入任务记录(self.数据库, 钟楼任务键, 记录)
                return False
            _, 点 = 命中
            self._公共_点击建造菜单安全点(self.上下文, 点[0], 点[1], 延时=900)
            if self._尝试在选中状态触发钟楼加速():
                return True
            self._收尾关闭残留面板("关闭夜世界时光钟楼面板")
            记录["下次检查时间"] = time.time() + 钟楼失败间隔秒
            日常公共.写入任务记录(self.数据库, 钟楼任务键, 记录)
            return False
        except Exception as 异常:
            self.上下文.置脚本状态(f"夜世界时光钟楼加速检查出错，跳过：{异常}")
            return False

    def 执行夜世界研究(self, *, 强制: bool = False) -> bool:
        """在托管模式下，通过夜世界建造菜单「军队升级」标签检查星空实验室并启动兵种研究。"""
        def _记结果(状态: str, 原因: str, **详情) -> None:
            try:
                self.上下文._最近夜世界研究结果 = {"状态": 状态, "原因": 原因, **详情}
            except Exception:
                记录当前异常()

        模式 = getattr(self.上下文, "账号模式", 账号模式.大号)
        if not 账号模式.允许托管派工人(模式, getattr(self.上下文, "设置", None)):
            _记结果("跳过(模式禁止)", f"当前账号模式 {模式} 且未开启 24h 账号托管，不自动执行夜世界研究")
            return False
        if not 强制 and 日常公共.冷却剩余秒(日常公共.读取任务记录(self.数据库, 研究任务键)) > 0:
            _记结果("跳过(冷却中)", "夜世界星空实验室处于检查冷却中")
            return False

        等圣水 = 摆放新建筑.要留圣水(self.数据库, self._仓库上限("圣水"))
        if 等圣水:
            日常公共.写入任务记录(self.数据库, 研究任务键, {"下次检查时间": time.time() + 研究检查间隔秒})
            msg = f"夜世界研究：圣水先留给新建筑【{等圣水}】，摆出来才能升大本营"
            self.上下文.置脚本状态(msg)
            _记结果("让路", msg)
            return False

        方案 = 规划夜世界发育(账号档案.读取最新())
        研究队列 = list(方案.get("研究队列") or 第六工人研究优先序)
        from 模块 import 灵活参谋

        已尝试集合: set[str] = 灵活参谋.跳过名单(self.数据库, 研究任务键)
        跳过明细: list[str] = []

        finally_close = True
        try:
            for 轮 in range(3):
                停止 = getattr(self.上下文, "停止事件", None)
                if 停止 is not None and 停止.is_set():
                    return False
                try:
                    打开成功, ocr = self._公共_打开建造菜单并切换标签(
                        self.上下文,
                        "军队升级",
                        夜世界=True,
                    )
                    if not 打开成功:
                        if 轮 == 0:
                            self.上下文.置脚本状态("夜世界研究：未能打开建造菜单「军队升级」标签，稍后再试")
                            _记结果("失败", "未能打开夜世界建造菜单「军队升级」标签")
                        return False
                    try:
                        from 模块 import 托管决策脑

                        顶部研究 = 托管决策脑.解析建造菜单顶部升级中项目(ocr)
                        if 顶部研究:
                            托管决策脑.批量同步建造菜单升级中项目(
                                "夜世界",
                                "实验室",
                                顶部研究,
                                根目录=getattr(self.上下文, "_托管巡检根目录", None),
                            )
                    except Exception:
                        记录当前异常()

                    实验室状态 = self._查询星空实验室状态()
                    if 实验室状态 is not None and 实验室状态[0] <= 0:
                        self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明="关闭夜世界建造菜单(星空实验室忙碌)")
                        日常公共.写入任务记录(self.数据库, 研究任务键, {"下次检查时间": time.time() + 研究检查间隔秒})
                        msg = f"夜世界研究：星空实验室正在研究中（{实验室状态[0]}/{实验室状态[1]}），20 分钟后再查"
                        self.上下文.置脚本状态(msg)
                        _记结果("进行中等待", msg, 实验室状态={"空闲": 实验室状态[0], "总数": 实验室状态[1]})
                        return False

                    命中 = self._在当前菜单标签查找目标(
                        研究队列,
                        初始ocr=ocr,
                        排除集合=已尝试集合,
                        允许兜底=True,
                        跳过城墙=True,
                        最大滑动次数=3,
                        保活说明="夜世界星空实验室菜单扫描",
                    )
                    if 命中 is None:
                        self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明="关闭夜世界建造菜单(无研究目标)")
                        日常公共.写入任务记录(self.数据库, 研究任务键, {"下次检查时间": time.time() + 研究检查间隔秒})
                        缺钱 = getattr(self, "_买不起", {})
                        msg = (
                            "夜世界研究：圣水不够，" + "、".join(f"{名}要 {价:,}" for 名, 价 in list(缺钱.items())[:3])
                            if 缺钱 else "夜世界研究：星空实验室暂无可升级兵种或均已尝试"
                        )
                        self.上下文.置脚本状态(msg)
                        _记结果("资源不足" if 缺钱 else "无目标", msg, 跳过明细=跳过明细[:12])
                        return False

                    目标名, 坐标 = 命中
                    已尝试集合.add(目标名)
                    self.上下文.置脚本状态(f"夜世界研究：选中星空实验室兵种【{目标名}】")
                    if not self._公共_点击建造菜单安全点(self.上下文, 坐标[0], 坐标[1], 延时=900):
                        self._收尾关闭残留面板("目标点击被拒")
                        return False
                    成功, 说明 = self._尝试提交目标升级(
                        目标名,
                        前缀="夜世界研究",
                        入口标签=self.研究按钮标签,
                        确认标签=self.确认按钮标签,
                    )
                    if 成功:
                        日常公共.写入任务记录(
                            self.数据库,
                            研究任务键,
                            {"上次研究": 目标名, "下次检查时间": time.time() + 研究检查间隔秒},
                        )
                        self.上下文.置脚本状态(f"夜世界研究：{说明}")
                        _记结果("成功", 说明, 已研究=目标名)
                        return True
                    跳过明细.append(说明)
                    self.上下文.置脚本状态(f"夜世界研究：{说明}，继续检查下一项")
                except Exception as 异常:
                    self._收尾关闭残留面板("夜世界研究异常收尾")
                    self.上下文.置脚本状态(f"夜世界研究异常，安全跳过：{异常}")
                    _记结果("异常", str(异常), 跳过明细=跳过明细[:12])
                    return False

            日常公共.写入任务记录(self.数据库, 研究任务键, {"下次检查时间": time.time() + 研究检查间隔秒})
            _记结果("资源不足", f"已尝试 {len(已尝试集合)} 项夜世界研究但均未满足升级条件", 跳过明细=跳过明细[:12])
            return False
        finally:
            if finally_close:
                self._收尾关闭残留面板("夜世界研究结束确认回主页")

    def 执行夜世界升级(self, *, 强制: bool = False) -> bool:
        """在托管模式下，若有空闲建筑大师，按第 6 工人路线连续安排安全升级直到无空闲大师。"""
        def _记结果(状态: str, 原因: str, **详情) -> None:
            try:
                self.上下文._最近夜世界升级结果 = {"状态": 状态, "原因": 原因, **详情}
            except Exception:
                记录当前异常()

        模式 = getattr(self.上下文, "账号模式", 账号模式.大号)
        if not 账号模式.允许托管派工人(模式, getattr(self.上下文, "设置", None)):
            _记结果("跳过(模式禁止)", f"当前账号模式 {模式} 且未开启 24h 账号托管，不自动派夜世界建筑大师")
            return False
        if not 强制 and 日常公共.冷却剩余秒(日常公共.读取任务记录(self.数据库, 升级任务键)) > 0:
            _记结果("跳过(冷却中)", "夜世界建筑升级处于检查冷却中")
            return False

        初始大师 = self._查询建筑大师状态()
        if 初始大师 is not None and self.数据库 is not None and hasattr(self.数据库, "更新状态"):
            try:
                self.数据库.更新状态(
                    "夜世界工人状态",
                    {"空闲": int(初始大师[0]), "总数": int(初始大师[1]), "更新时间": time.time()},
                )
            except Exception:
                记录当前异常()
        if 初始大师 is not None and 初始大师[0] <= 0:
            日常公共.写入任务记录(self.数据库, 升级任务键, {"下次检查时间": time.time() + 建筑大师忙碌间隔秒})
            msg = f"夜世界发育：建筑大师全部忙碌（{初始大师[0]}/{初始大师[1]}），20 分钟后再查"
            self.上下文.置脚本状态(msg)
            _记结果("忙碌", msg, 建筑大师={"空闲": 初始大师[0], "总数": 初始大师[1]})
            return False

        方案 = 规划夜世界发育(账号档案.读取最新())
        优先队列 = list(方案.get("建筑队列") or 第六工人建筑优先序)
        最大提交数 = max(1, min(2, 初始大师[0])) if 初始大师 is not None else 2
        已升级列表: list[str] = []
        已摆列表: list[str] = []
        from 模块 import 灵活参谋

        已尝试集合: set[str] = 灵活参谋.跳过名单(self.数据库, 升级任务键) - {夜大本营}
        跳过明细: list[str] = []
        self._见过新卡 = {}
        锁本 = 摆放新建筑.读锁本(self.数据库)

        def _大本营锁着(原因: str) -> None:
            nonlocal 锁本
            摆放新建筑.记锁本(self.数据库, self._见过新卡)
            锁本 = 摆放新建筑.读锁本(self.数据库)
            跳过明细.append(f"{夜大本营} {原因}")
            self.上下文.置脚本状态(f"夜世界发育：{夜大本营}{原因}")

        try:
            for _ in range(max(5, 最大提交数 + 3) + 10):
                停止 = getattr(self.上下文, "停止事件", None)
                if 停止 is not None and 停止.is_set():
                    break
                if len(已升级列表) >= 最大提交数:
                    break
                if 已升级列表 or 已摆列表:
                    当前大师 = self._查询建筑大师状态()
                    if 当前大师 is not None and 当前大师[0] <= 0:
                        break
                try:
                    打开成功, ocr = self._公共_打开建造菜单并切换标签(
                        self.上下文,
                        "建筑和英雄",
                        夜世界=True,
                    )
                    if not 打开成功:
                        if not 已升级列表:
                            self.上下文.置脚本状态("夜世界发育：未能打开建造菜单「建筑和英雄」标签，稍后再试")
                            _记结果("失败", "未能打开夜世界建造菜单「建筑和英雄」标签")
                            return False
                        break
                    try:
                        from 模块 import 托管决策脑

                        顶部建筑 = 托管决策脑.解析建造菜单顶部升级中项目(ocr)
                        if 顶部建筑:
                            托管决策脑.批量同步建造菜单升级中项目(
                                "夜世界",
                                "建筑",
                                顶部建筑,
                                根目录=getattr(self.上下文, "_托管巡检根目录", None),
                            )
                    except Exception:
                        记录当前异常()

                    命中 = None
                    if 锁本 and 夜大本营 not in 已尝试集合 and not self._够摆新卡(锁本):
                        已尝试集合.add(夜大本营)
                        跳过明细.append(f"{夜大本营} 还没解锁，等：" + "、".join(锁本.get("缺") or {}))
                    if 优先队列[0] == 夜大本营 and 夜大本营 not in 已尝试集合:
                        # rc305：下面是翻到第一页有命中就选，大本营在第 3 页，次次轮不到它：
                        # 12/19 先选了第 1 页的多管迫击炮。大师只有一个，冲第 6 工人先翻完找大本营。
                        命中 = self._在当前菜单标签查找目标(
                            [夜大本营], 初始ocr=ocr, 排除集合=已尝试集合, 允许兜底=False,
                            跳过城墙=True, 最大滑动次数=9, 保活说明="夜世界找大本营", 找新卡=True,
                        )
                        if self._命中新卡 is not None:
                            名 = self._命中新卡["名称"]
                            self.上下文.置脚本状态(f"夜世界发育：有没摆的新建筑【{名}】，先摆出来")
                            成功, 说明 = 摆放新建筑.摆出来(self, self._命中新卡)
                            self._收尾关闭残留面板("摆新建筑收尾")
                            self.上下文.置脚本状态(f"夜世界发育：{说明}")
                            if 成功:
                                已摆列表.append(名)
                                self._见过新卡.pop(名, None)
                                摆放新建筑.记锁本(self.数据库, None)
                                锁本 = {}
                            else:
                                已尝试集合.add(名)
                                跳过明细.append(说明)
                            continue
                        if self._见过新卡 and (命中 or 标准名(夜大本营) in self._买不起):
                            已尝试集合.add(夜大本营)
                            self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明="大本营还没解锁")
                            _大本营锁着("还没解锁，要先摆：" + "、".join(
                                f"{名}（{卡['资源']} {卡['价']:,}）" for 名, 卡 in self._见过新卡.items()))
                            continue
                        if 命中 is None:
                            已尝试集合.add(夜大本营)
                            if self._装得下(getattr(self, "_买不起", {}).get(标准名(夜大本营))):
                                self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明="大本营还差钱")
                                跳过明细.append(f"{夜大本营} 要金币 {self._买不起[标准名(夜大本营)]:,}，还不够")
                                self.上下文.置脚本状态("夜世界发育：建筑大师大本营还差一点钱，先攒够，不升别的")
                                break
                            self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明="没有大本营可升，重开菜单从头找")
                            continue
                    圣水上限 = self._仓库上限("圣水")
                    队列 = ["圣水瓶", *优先队列] if 摆放新建筑.要扩圣水瓶(self.数据库, 圣水上限) else 优先队列
                    命中 = 命中 or self._在当前菜单标签查找目标(
                        队列,
                        初始ocr=ocr,
                        排除集合=已尝试集合,
                        允许兜底=True,
                        跳过城墙=True,
                        最大滑动次数=4,
                        保活说明="夜世界发育菜单扫描",
                        留圣水=bool(摆放新建筑.要留圣水(self.数据库, 圣水上限)),
                    )
                    if 命中 is None:
                        self._公共_关闭建造菜单(self.上下文, 关闭延时=500, ESC说明="关闭夜世界建造菜单")
                        break

                    目标名, 坐标 = 命中
                    已尝试集合.add(目标名)
                    self.上下文.置脚本状态(f"夜世界发育：选中第 6 工人路线目标【{目标名}】")
                    if not self._公共_点击建造菜单安全点(self.上下文, 坐标[0], 坐标[1], 延时=900):
                        self._收尾关闭残留面板("目标点击被拒")
                        return False
                    成功, 说明 = self._尝试提交目标升级(
                        目标名,
                        前缀="夜世界发育",
                        入口标签=self.升级按钮标签,
                        确认标签=self.确认按钮标签,
                    )
                    if 成功:
                        已升级列表.append(目标名)
                        self.上下文.置脚本状态(f"夜世界发育：{说明}")
                        continue
                    if 目标名 == 夜大本营 and "还没解锁" in 说明:
                        _大本营锁着("还没解锁，要先摆出新建筑")
                        continue
                    跳过明细.append(说明)
                    if 目标名 == 夜大本营 and self._差一点钱就等(目标名, 说明):
                        self.上下文.置脚本状态("夜世界发育：建筑大师大本营还差一点钱，先攒够，不升别的")
                        break
                    self.上下文.置脚本状态(f"夜世界发育：{说明}，继续检查下一项")
                except Exception as 异常:
                    self._收尾关闭残留面板("夜世界发育异常收尾")
                    self.上下文.置脚本状态(f"夜世界发育升级异常，安全跳过：{异常}")
                    if not (已升级列表 or 已摆列表):
                        _记结果("异常", str(异常), 跳过明细=跳过明细[:12])
                        return False
                    break
        finally:
            self._收尾关闭残留面板("夜世界发育结束确认回主页")

        已升级列表 = [f"新建{名}" for 名 in 已摆列表] + 已升级列表
        if 已升级列表:
            日常公共.写入任务记录(
                self.数据库,
                升级任务键,
                {"上次升级": "、".join(已升级列表), "下次检查时间": time.time() + 升级检查间隔秒},
            )
            摘要 = f"本轮已提交夜世界升级：{'、'.join(已升级列表)}"
            _记结果("成功", 摘要, 已升级=已升级列表, 跳过明细=跳过明细[:12])
            return True

        日常公共.写入任务记录(self.数据库, 升级任务键, {
            "下次检查时间": time.time() + 升级检查间隔秒, "不够时": _现有夜世界资源(self.数据库),
        })
        摘要 = "本轮未找到资源足够的夜世界可升建筑/英雄"
        _记结果("资源不足", 摘要, 跳过明细=跳过明细[:12])
        return False
