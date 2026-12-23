"""主世界进攻前顺手做的免费小事：铸造活动、商人免费货品、宝库、请求增援。

2026-12-12 实机截图写成（800×600 坐标）。每一项都：主页认出入口 → 点开 → 读到本页标题
→ 按钮文字完全一致才点 → 重新读一遍确认 → 关掉。对不上就关掉跳过，绝不影响进攻。

现有的宝石图标识别认不出“刷新 25 宝石”按钮上的宝石，所以这里不依赖它：只点文字恰好是
“铸造 / 领取 / 免费 / 收集 / 请求 / 发送”、且在已知位置的按钮；带数字的一律不点。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import re
import time
from pathlib import Path

import cv2
import numpy as np

from 任务流程.日常 import 日常公共
from 任务流程.日常.战斗糕点 import _截图, _是主世界主页, _读文字
from 工具包.商店安全词 import 免费按钮有价格风险, 匹配商店付费危险词
from 模块 import 镜头
from 模块.检测.红叉 import 找红叉

图片库 = Path(__file__).resolve().parents[2] / "img"
全屏 = (0, 0, 800, 600)
# rc253：正在升级的建筑选中后按钮排两行（第二行标签 y≈550），以前只读到 520，
# 部落城堡升级时「宝库」按钮在第二行，读不到。
选中栏区域 = (150, 330, 690, 575)
# 两排按钮时标题会抬到 y≈348（12/18 03:31 部落城堡升级中，标题「部落城堡（7级）」），以前只认 380~425。
选中栏标题y范围 = (330, 425)
选中栏按钮区域 = (150, 440, 680, 575)
入口阈值 = {"铸造推车": 0.62, "商人帐篷": 0.66, "部落城堡": 0.66, "帮手小屋": 0.66, "铸币坊": 0.83}
入口落点 = {"铸造推车": (13, 18), "商人帐篷": (11, 17), "部落城堡": (17, 12), "帮手小屋": (14, 14), "铸币坊": (16, 16)}
失败间隔秒 = 2 * 3600


# ---------------------------------------------------------------- 公共
from 任务流程.日常.战斗糕点 import _关掉窗口 as _关掉窗口  # noqa: F401  # 兼容旧模块导入路径
def 找入口(图像, 名称: str) -> tuple[int, int] | None:
    """在主页里找入口图标；返回可点的位置。"""
    文件 = 图片库 / "主页入口" / f"{名称}.png"
    if not 文件.exists():
        return None
    模板 = cv2.imdecode(np.fromfile(str(文件), np.uint8), cv2.IMREAD_COLOR)
    if 模板 is None or 图像 is None:
        return None
    # 底部 60 行是界面按钮，一般不找；铸币坊所在的小岛就在画面最下边（先收起图标条才露出来）
    搜索图 = 图像 if 名称 == "铸币坊" else 图像[:540]
    _, 分, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(搜索图, 模板, cv2.TM_CCOEFF_NORMED))
    dx, dy = 入口落点[名称]
    if 分 >= 入口阈值[名称]:
        return x + dx, y + dy
    if 名称 == "铸币坊":
        # 村庄布景不同，小岛背后一个是天、一个是海水沙滩，旧图对不上（19 本号 12/23：旧图 0.66，这张 0.95~1.0，别的画面最高 0.62）
        海岸 = cv2.imdecode(np.fromfile(str(图片库 / "主页入口" / "铸币坊_海岸.png"), np.uint8), cv2.IMREAD_COLOR)
        _, 分, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(图像, 海岸, cv2.TM_CCOEFF_NORMED))
        return (x + 11, y + 22) if 分 >= 0.84 else None
    # 冬季雪地/暗色场景下商人帐篷周边草地变白会拉低彩色得分；在左上崖壁固定区用灰度+彩色双重兜底
    if (
        名称 == "商人帐篷"
        and hasattr(图像, "shape")
        and 图像.ndim == 3
        and 图像.shape[0] >= 160
        and 图像.shape[1] >= 250
        and float(图像.std()) >= 12.0
    ):
        崖壁 = 图像[70:145, 160:230]
        if 崖壁.shape[0] >= 模板.shape[0] and 崖壁.shape[1] >= 模板.shape[1]:
            灰图 = cv2.cvtColor(崖壁, cv2.COLOR_BGR2GRAY)
            灰模 = cv2.cvtColor(模板, cv2.COLOR_BGR2GRAY)
            _, 灰分, _, (gx, gy) = cv2.minMaxLoc(cv2.matchTemplate(灰图, 灰模, cv2.TM_CCOEFF_NORMED))
            _, 彩分, _, _ = cv2.minMaxLoc(cv2.matchTemplate(崖壁, 模板, cv2.TM_CCOEFF_NORMED))
            if 灰分 >= 0.60 and 彩分 >= 0.45:
                return 160 + gx + dx, 70 + gy + dy
    # rc294：打完仗回来地图常比最远视距大 1.3 倍，图案对不上（12/18 21:51 推车就在画面中间，
    # 得分 0.55）。放大模板再比：真的 ≥0.80，别的画面最高 0.68。
    if 名称 != "铸币坊":
        候选 = []
        for 倍 in (1.2, 1.3, 1.4):
            大 = cv2.resize(模板, None, fx=倍, fy=倍, interpolation=cv2.INTER_LINEAR)
            _, 分, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(搜索图, 大, cv2.TM_CCOEFF_NORMED))
            候选.append((分, x + round(dx * 倍), y + round(dy * 倍)))
        分, x, y = max(候选)
        if 分 >= 0.78:
            return int(x), int(y)
    return None


def 找按钮(文字们, 文字: str, 区域) -> tuple[int, int] | None:
    """区域里文字恰好等于 ``文字`` 的按钮。"""
    左, 上, 右, 下 = 区域
    return next((
        (int(点[0]), int(点[1])) for 文, 点 in 文字们
        if 文 == 文字 and 左 <= 点[0] <= 右 and 上 <= 点[1] <= 下
    ), None)


def 有标题(文字们, 标题: str, 最低y: int = 135) -> bool:
    return any(标题 in 文 and 点[1] <= 最低y for 文, 点 in 文字们)


def _点(上下文, 位置, 等待: int = 1300) -> None:
    上下文.点击已确认安全按钮(int(位置[0]), int(位置[1]))
    上下文.脚本延时(等待)


def _读(上下文):
    # 每读一页就续一次心跳：铸造活动翻订单、领奖励一共要 70~80 秒，只在开头续一次会被
    # 监控当成卡死（12/17 17:48 心跳超时停机 11 分钟）。真卡在截图/OCR 里就不会续到。
    保活 = getattr(上下文, "保活心跳", None)
    if callable(保活):
        try:
            保活("免费日常：读取页面")
        except Exception:
            记录当前异常()
    图像 = _截图(上下文)
    return 图像, _读文字(上下文, 图像, 全屏)


def _找部落聊天收起按钮(图像) -> tuple[int, int] | None:
    """检测左侧贴边展开的部落聊天抽屉的橙色收起拉手（约 x=308..348, y=225..305）。

    必须同时满足：贴左屏边缘 x=0..65 为深灰抽屉背景 + 无右上角红叉（避免把居中弹窗的橙色标签误认成聊天拉手）。
    """
    if 图像 is None or not hasattr(图像, "shape") or 图像.ndim != 3:
        return None
    h, w = 图像.shape[:2]
    if h < 400 or w < 400:
        return None
    if 找红叉(图像) is not None:
        return None
    # 聊天抽屉紧贴左屏边缘（x=5..65）；居中弹窗（如商人每周精选）左侧露出草地/森林，不会命中
    贴边hsv = cv2.cvtColor(图像[100:420, 5:65], cv2.COLOR_BGR2HSV)
    贴边暗灰比 = float(((贴边hsv[:, :, 1] <= 45) & (贴边hsv[:, :, 2] >= 35) & (贴边hsv[:, :, 2] <= 125)).mean())
    if 贴边暗灰比 < 0.65:
        return None
    左hsv = cv2.cvtColor(图像[100:420, 20:280], cv2.COLOR_BGR2HSV)
    暗灰比 = float(((左hsv[:, :, 1] <= 45) & (左hsv[:, :, 2] >= 35) & (左hsv[:, :, 2] <= 125)).mean())
    if 暗灰比 < 0.45:
        return None
    拉手区 = 图像[220:315, 305:355]
    拉hsv = cv2.cvtColor(拉手区, cv2.COLOR_BGR2HSV)
    橙 = (拉hsv[:, :, 0] >= 10) & (拉hsv[:, :, 0] <= 26) & (拉hsv[:, :, 1] >= 150) & (拉hsv[:, :, 2] >= 170)
    if float(橙.mean()) < 0.25:
        return None
    return (327, 265)


_介绍窗不点词 = ("登录", "登陆", "登入", "supercell", "账号", "帐号", "賬號", "帳號", "密码", "密碼", "连接", "連接", "断线", "斷線", "网络", "網絡")


def 介绍窗的继续(图像, 文字们) -> tuple[int, int] | None:
    """新活动第一次打开时盖上来的介绍窗：没有红叉（下面窗口的被压暗），只有底部一颗绿色「继续」。

    每期活动的玩法都不同，程序不去玩，但不能停在介绍窗上（2026-12-23「掌控英雄」）。
    窗里提到钱、宝石、账号、断线的一律不点。
    """
    if any(匹配商店付费危险词(文) or 免费按钮有价格风险(文) or any(词 in 文.lower() for 词 in _介绍窗不点词) for 文, _ in 文字们):
        return None
    命中 = [点 for 文, 点 in 文字们 if 文.lower() in ("继续", "繼續", "continue") and 280 <= 点[0] <= 520 and 380 <= 点[1] <= 560]
    if len(命中) != 1:
        return None
    x, y = 命中[0]
    if any(文字 != "" and 点 != (x, y) and abs(点[0] - x) <= 60 and abs(点[1] - y) <= 22 for 文字, 点 in 文字们):
        return None                                                   # 按钮上还有别的字
    色 = cv2.cvtColor(图像[y - 16:y + 16, x - 44:x + 44], cv2.COLOR_BGR2HSV)
    绿 = (色[:, :, 0] >= 30) & (色[:, :, 0] <= 75) & (色[:, :, 1] > 90) & (色[:, :, 2] > 120)
    return (x, y) if float(绿.mean()) >= 0.6 else None


def 关到主页(上下文, 最多: int = 3, *, 允许夜世界: bool = False) -> bool:
    """优先点取消/右上角红叉，再兜底左侧贴边聊天收起拉手，一层层关掉。"""
    def _已回目标主页(图像) -> bool:
        if _是主世界主页(上下文, 图像):
            return True
        if 允许夜世界:
            try:
                获取识 = getattr(上下文, "_获取点击页面识别器", None)
                识 = 获取识() if callable(获取识) else None
                if 识 is not None:
                    res = 识.识别(图像, 战斗中=False)
                    if getattr(res, "页面", "") == "夜世界主页" or getattr(res, "世界", "") == "夜世界":
                        return True
            except Exception:
                记录当前异常()
        return False

    for _ in range(最多):
        图像 = _截图(上下文)
        if _已回目标主页(图像):
            return True
        # “确定/取消”小窗口没有红叉，而且会把下面窗口的红叉压暗：先点取消。
        取消 = 找按钮(_读文字(上下文, 图像, (230, 340, 400, 450)), "取消", (230, 340, 400, 450))
        位置 = 取消 or 找红叉(图像) or _找部落聊天收起按钮(图像)
        if 位置 is None:
            try:
                获取识别器 = getattr(上下文, "_获取点击页面识别器", None)
                识别器 = 获取识别器() if callable(获取识别器) else None
                关闭框 = 识别器.定位建造菜单关闭按钮(图像) if 识别器 is not None else None
                if 关闭框 is not None:
                    位置 = (round((关闭框[0] + 关闭框[2]) / 2.0), round((关闭框[1] + 关闭框[3]) / 2.0))
            except Exception:
                记录当前异常()
        if 位置 is None:
            位置 = 介绍窗的继续(图像, _读文字(上下文, 图像, (100, 80, 700, 580)))
        if 位置 is None:
            if not _收下活动宝箱(上下文, 最多空读=1):
                上下文.脚本延时(800)
            continue
        _点(上下文, 位置, 1000)
    return _已回目标主页(_截图(上下文))


def _收下活动宝箱(上下文, 最多空读: int = 6) -> bool:
    from 任务流程.主世界打鱼.奖励宝箱 import 收下活动宝箱

    try:
        return 收下活动宝箱(上下文, 最多空读=最多空读)
    except Exception:
        记录当前异常()
        return False


def _冷却中(上下文, 键: str) -> bool:
    return 日常公共.冷却剩余秒(日常公共.读取任务记录(上下文.数据库, 键)) > 0


def _记(上下文, 键: str, 间隔秒: float) -> None:
    日常公共.写入任务记录(上下文.数据库, 键, {"下次检查时间": time.time() + 间隔秒})


# 推车、商人都在地图最上边。升级建筑、打完仗以后视角会往下偏，它们就在画面外面
# （12/18 18:28 实机，「入口未找到」白等 2 小时）。往下、再往右各拖一点露出来。
拖图找入口 = (((600, 330), (600, 490)), ((330, 300), (470, 340)))


def _拖地图(上下文, 起点, 终点) -> bool:
    设备 = getattr(getattr(上下文, "鼠标", None), "_设备", None)
    滑动 = getattr(设备, "滑动", None)
    if not callable(滑动):
        return False
    滑动(起点, 终点, 600)
    上下文.脚本延时(900)
    return True


def _选中着建筑(上下文, 图像) -> bool:
    检查 = getattr(上下文, "有选中建筑", None)
    return bool(检查(图像)) if callable(检查) else True      # 查不了就当选中着，不拖


def _拖回原位(上下文) -> None:
    """找入口时拖过地图的，办完事拖回去：别的功能（收菜、清障、拉远检查）都按原来的位置看。"""
    拖过, 原图 = list(getattr(上下文, "_入口拖过", None) or []), getattr(上下文, "_拖之前", None)
    上下文._入口拖过, 上下文._拖之前 = [], None
    if not 拖过 or _选中着建筑(上下文, _截图(上下文)):
        return
    # 拖到地图边时实际挪得比手指少，照原样反着拖会越拖越偏（rc361），所以按量到的距离拖回去。
    镜头.拖回(原图, 拖过, lambda: _截图(上下文), lambda 起点, 终点: _拖地图(上下文, 起点, 终点))


def 拉到最远(上下文, 图像) -> bool:
    """看宝库、派工人时游戏会跳到那座建筑、把镜头拉近，小岛、商人、飞艇就都在画面外面。

    12/23 05:39 副号实机：查完宝库镜头一直停在近处，后面几样日常全找不到入口；刚换号进来只近一成，
    外围地形看着像「已在最远」，所以找不到就一律再捏一次（刚确认过最远的它自己会跳过）。拉远过返回 True。
    """
    拉远 = getattr(上下文, "游戏内拉远视距", None)
    return callable(拉远) and _是主世界主页(上下文, 图像) and 拉远(次数=5) is True


def _拖着找入口(上下文, 入口: str, 轨们) -> tuple[int, int] | None:
    """看得见就直接返回位置；看不见按 ``轨们`` 一次次拖地图再找，拖过的记下来，办完事由 _拖回原位 拖回去。"""
    图像 = _截图(上下文)
    位置 = 找入口(图像, 入口)
    if 位置 is None and 拉到最远(上下文, 图像):
        图像 = _截图(上下文)
        位置 = 找入口(图像, 入口)
    待拖, 多推 = list(轨们), 2
    while 待拖:
        起点, 终点 = 待拖.pop(0)
        # 只在干净的主页上拖：选中了建筑时拖动会把建筑挪走。
        if 位置 is not None or _选中着建筑(上下文, 图像) or not _是主世界主页(上下文, 图像) or not _拖地图(上下文, 起点, 终点):
            break
        拖过 = getattr(上下文, "_入口拖过", None) or []
        if not 拖过:
            上下文._拖之前 = 图像
        上下文._入口拖过 = [*拖过, (起点, 终点)]
        拖前, 图像 = 图像, _截图(上下文)
        位置 = 找入口(图像, 入口)
        # 镜头本来就偏得远时一把不够：最后这个方向还拖得动，就再推一两把。
        if 位置 is None and not 待拖 and 多推 and 镜头.挪了多远(镜头.量平移(拖前, 图像)) >= 镜头.算挪动:
            多推 -= 1
            待拖.append((起点, 终点))
        for _ in range(4):      # 松手后地图还会滑一段，两次位置一样才点
            if 位置 is None:
                break
            上下文.脚本延时(400)
            图像 = _截图(上下文)
            上次, 位置 = 位置, 找入口(图像, 入口)
            if 位置 is not None and abs(位置[0] - 上次[0]) <= 2 and abs(位置[1] - 上次[1]) <= 2:
                break
    return 位置


def _打开(上下文, 入口: str) -> bool:
    位置 = _拖着找入口(上下文, 入口, 拖图找入口)
    if 位置 is None:
        return False
    _点(上下文, 位置)
    return True


# ---------------------------------------------------------------- 铸造活动
# 左边两张的右边界只到绿按钮边上：以前画到 455，把旁边的积分「184」也框进来，
# 「按钮上只能有铸造两个字」这一条永远不成立，左边两张从 12/13 到 12/18 一次都没交过。
免费订单按钮区 = {
    "左上": (305, 255, 412, 292), "右上": (480, 255, 600, 292),
    "左下": (305, 420, 412, 456), "右下": (480, 420, 600, 456),
}
符石键 = "craft_runes"
符石目标 = 200        # 上限 250；一张符石订单要 60~70


def 铸造活动进行中(现在=None) -> bool:
    from 任务流程.活动.活动日历 import 当前活动状态

    return 当前活动状态("制作活动", 现在).状态 == "进行中"


def 找铸造按钮(文字们, 区) -> tuple[int, int] | None:
    """按钮上写「铸造」，OCR 常读成「铸道」；交完的是「刷新 25」，不会对上。"""
    左, 上, 右, 下 = 区
    return next((
        (int(x), int(y)) for 文, (x, y) in 文字们
        if len(文) == 2 and (文[0] in "铸鑄" or 文[1] == "造") and 左 <= x <= 右 and 上 <= y <= 下
    ), None)


def 材料不够(图像, 按钮区) -> bool:
    """订单里不够的材料，数字是浅红色。"""
    左, 上, _, _ = 按钮区
    块 = cv2.cvtColor(图像[上 - 37:上 - 19, 左:左 + 135], cv2.COLOR_BGR2HSV)
    红 = ((块[:, :, 0] <= 8) | (块[:, :, 0] >= 172)) & (块[:, :, 1] > 85) & (块[:, :, 2] > 225)
    return int(红.sum()) >= 12


def 可交订单(图像, 文字们) -> list[tuple[int, int]]:
    """四个免费订单里现在能交的；交完的按钮是“刷新 + 宝石数”，不会算进来。"""
    结果 = []
    for 区 in 免费订单按钮区.values():
        左, 上, 右, 下 = 区
        区内 = [文 for 文, 点 in 文字们 if 左 <= 点[0] <= 右 and 上 <= 点[1] <= 下]
        位置 = 找铸造按钮(文字们, 区)
        if 位置 and len(区内) == 1 and not 材料不够(图像, 区):
            结果.append(位置)
    return 结果


def 读符石(图像, 文字们) -> tuple[int | None, int]:
    """返回 (现在有几个符石, 还没交的订单里最少要几个才能再交一张；没有缺符石的订单是 0)。"""
    有 = None
    for 文, (x, y) in 文字们:
        匹配 = re.fullmatch(r"(\d{1,3})/250", 文)
        if 匹配 and 480 <= x <= 600 and 505 <= y <= 550:
            有 = int(匹配[1])
    要 = []
    for 区 in 免费订单按钮区.values():
        if not 找铸造按钮(文字们, 区) or not 材料不够(图像, 区):
            continue
        for 文, (x, y) in 文字们:
            if not (文.isdigit() and 区[0] <= x <= 区[0] + 135 and 区[1] - 40 <= y <= 区[1] - 15):
                continue
            图标 = cv2.cvtColor(图像[max(0, y - 50):y - 12, max(0, x - 20):x + 20], cv2.COLOR_BGR2HSV)
            紫 = (图标[:, :, 0] >= 130) & (图标[:, :, 0] <= 165) & (图标[:, :, 1] > 90)
            if float(紫.mean()) >= 0.25 and (有 is None or int(文) > 有):
                要.append(int(文))
    return 有, min(要, default=0)


def 记符石(数据库, 有: int, 要: int | None = None) -> None:
    """记下符石存量；战斗里拿到够交下一张订单的，就让铸造活动马上再看一次。"""
    旧 = 日常公共.读取任务记录(数据库, 符石键)
    要 = int(旧.get("要") or 0) if 要 is None else int(要)
    日常公共.写入任务记录(数据库, 符石键, {"有": int(有), "要": 要, "时间": time.time()})
    if 要 and int(旧.get("有") or 0) < 要 <= int(有):
        日常公共.写入任务记录(数据库, "craft_event", {"下次检查时间": 0.0, "马上做": True})


def 还缺符石(数据库) -> bool:
    """铸造活动还在、上次看过订单页、符石没攒够。"""
    记录 = 日常公共.读取任务记录(数据库, 符石键) if 铸造活动进行中() else {}
    return bool(记录) and int(记录.get("有") or 0) < 符石目标


def 订单刷新秒(文字们) -> float | None:
    from 任务流程.主世界打鱼.排位状态 import 解析时长秒

    for 文, _ in 文字们:
        if "刷新倒计时" in 文:
            return 解析时长秒(文.split("倒计时", 1)[1])
    return None


def 铸造积分(文字们) -> int | None:
    """左下角装备进度“2419/4500”里的当前分；攒满一件后分母会变，只认 4~5 位整百数。"""
    for 文, 点 in 文字们:
        匹配 = re.fullmatch(r"(\d+)/(\d{2,3}00)", 文)
        if 匹配 and 40 <= 点[0] <= 240 and 435 <= 点[1] <= 470:
            return int(匹配[1])
    return None


def _是铸造页(文字们) -> bool:
    return 有标题(文字们, "订单", 90) and 有标题(文字们, "奖励", 90)


def 铸造活动(上下文) -> bool:
    if not 铸造活动进行中():
        # 12/22 16:00 结束以后两个号还是每 2 小时查一次，账本里一直记「失败」（rc360）
        _记(上下文, "craft_event", 12 * 3600)
        上下文._最近日常说明 = "铸造活动：现在没有这个活动，12 小时后再看"
        return True
    if not _打开(上下文, "铸造推车"):
        return False
    图像, 文字们 = _读(上下文)
    if not _是铸造页(文字们):
        上下文.置脚本状态("铸造活动：没读到订单页，跳过")
        return False
    _点(上下文, next(点 for 文, 点 in 文字们 if 文 == "订单" and 点[1] < 90))
    交了 = 0
    for _ in range(10):      # 左边那叠交完同一格马上换新订单，12/18 18:42 连着交了 3 张
        图像, 文字们 = _读(上下文)
        订单 = 可交订单(图像, 文字们) if _是铸造页(文字们) else []
        if not 订单:
            break
        交前 = 铸造积分(文字们)
        _点(上下文, 订单[0], 3000)
        _, 之后 = _读(上下文)
        交后 = 铸造积分(之后)
        # 以积分上涨为准：2026-12-12 22:50 实机交完后同一格马上换成了新订单，
        # 按钮还是“铸造”，只看按钮会误报没交成。
        涨了 = 交前 is not None and 交后 is not None and 交后 > 交前
        按钮还在 = 找铸造按钮(之后, (订单[0][0] - 30, 订单[0][1] - 12, 订单[0][0] + 30, 订单[0][1] + 12))
        if not _是铸造页(之后) or (按钮还在 and not 涨了):
            上下文.置脚本状态(
                f"铸造活动：点了铸造但没确认交付（积分 {交前}→{交后}），先停下：" + "、".join(文 for 文, _ in 之后)[:160])
            break
        交了 += 1
    图像, 文字们 = _读(上下文)
    if _是铸造页(文字们):
        有, 要 = 读符石(图像, 文字们)
        if 有 is not None:
            记符石(上下文.数据库, 有, 要)
    刷新秒 = 订单刷新秒(文字们)
    领了 = _领铸造奖励(上下文) if _是铸造页(文字们) else 0
    都交完 = _是铸造页(文字们) and not any(找铸造按钮(文字们, 区) for 区 in 免费订单按钮区.values())
    上下文.置脚本状态(
        f"铸造活动：交了 {交了} 个免费订单，领了 {领了} 份免费奖励"
        + ("，今天的订单都交完了" if 都交完 else "，剩下的材料还不够")
    )
    # 没交完就隔两小时再看（打仗会攒材料）；交完等刷新。
    _记(上下文, "craft_event", min(刷新秒 or 6 * 3600, 24 * 3600) + 120 if 都交完 else 2 * 3600)
    return True


def _左边还有绿按钮(图像) -> bool:
    蓝, 绿, 红 = 图像[444:474, 29:40].reshape(-1, 3).mean(axis=0)
    return 绿 > 150 and 绿 > 红 + 30 and 绿 > 蓝 + 50


def _领铸造奖励(上下文) -> int:
    _, 文字们 = _读(上下文)
    标签位置 = 找按钮(文字们, "奖励", (420, 55, 600, 90))
    if 标签位置 is None:
        return 0
    _点(上下文, 标签位置, 1800)
    领了 = 滑了 = 0
    for _ in range(12):
        图像, 文字们 = _读(上下文)
        if not _是铸造页(文字们):
            break
        # 免费奖励在下排；上排是付费令牌的。
        按钮 = 找按钮(文字们, "领取", (25, 440, 775, 478))
        if 按钮 is None:
            # 更早没领的会被滚到左边外面，只露出一点绿色按钮边。
            if 滑了 >= 4 or not _左边还有绿按钮(图像):
                break
            滑了 += 1
            上下文.鼠标._设备.滑动((300, 330), (470, 330), 700)
            上下文.脚本延时(1300)
            continue
        数量 = sum(文 == "领取" for 文, _ in 文字们)
        _点(上下文, 按钮, 2200)
        _, 之后 = _读(上下文)
        if not _是铸造页(之后) and _收下活动宝箱(上下文):
            _, 之后 = _读(上下文)      # 「矿石宝箱」这种奖励会先弹一个宝箱，开完回到奖励页
        if not _是铸造页(之后) or sum(文 == "领取" for 文, _ in 之后) >= 数量:
            break
        领了 += 1
    return 领了


# ---------------------------------------------------------------- 商人
def 免费货品(文字们) -> tuple[int, int] | None:
    """价格栏恰好是“免费”、同一格没有“售罄”的货品。"""
    for 文, (x, y) in 文字们:
        if 文 == "免费" and 235 <= x <= 705 and 130 <= y <= 585 and not any(
            abs(点[0] - x) < 75 and (
                ("售" in 别 and 0 < y - 点[1] < 190)
                or (abs(y - 点[1]) <= 30 and (免费按钮有价格风险(别) or re.search(r"\d", 别)))
            )
            for 别, 点 in 文字们
        ):
            return int(x), int(y)
    return None


def 商人免费货品(上下文) -> bool:
    if not _打开(上下文, "商人帐篷"):
        return False
    图, 文字们 = _读(上下文)
    if not 有标题(文字们, "每周精选", 90):
        上下文.置脚本状态("商人：没读到“每周精选”，跳过")
        return False
    货品 = 免费货品(文字们)
    if 货品 is None:
        _记(上下文, "trader_free", 20 * 3600)
        return True

    def 安全领取(图, 点, 延时):
        if getattr(图, "shape", ()) != (600, 800, 3):
            return False
        if 日常公共.区域含宝石图标(图, 日常公共.扩展区域(点, 75, 30)):
            return False
        if 上下文.点击已确认安全按钮(*点) is False:
            return False
        上下文.脚本延时(延时)
        return True

    if not 安全领取(图, 货品, 1800):
        return False
    图, 之后 = _读(上下文)
    if not 有标题(之后, "每周精选", 90):
        # 未实拍的弹窗不接受“确定/确认”，也不允许含价格或歧义按钮。
        候选 = [(x, y) for 文, (x, y) in 之后
              if 文 == "免费" and 230 <= x <= 620 and 330 <= y <= 540]
        if len(候选) != 1 or any(免费按钮有价格风险(文) for 文, _ in 之后):
            return False
        x, y = 候选[0]
        if any(abs(a-x) <= 75 and abs(b-y) <= 30 and 文 != "免费" for 文, (a, b) in 之后):
            return False
        if not 安全领取(图, (x, y), 2000):
            return False
        _, 之后 = _读(上下文)
    if not 有标题(之后, "每周精选", 90) or 免费货品(之后) is not None:
        return False
    上下文.置脚本状态("商人：已领取本周免费货品")
    _记(上下文, "trader_free", 20 * 3600)
    return True


# ---------------------------------------------------------------- 部落城堡
# 标题常压在城墙上读不出来（19 本号 12/22～12/23：第一下点中了却当没点中，第二下又点掉，宝库一直没收）。
独有按钮 = {"部落城堡": "宝库"}


def _选中栏(上下文, 名称: str):
    """底部选中栏是 ``名称`` 时返回栏里的文字。标题压在村庄画面上，整屏识别会漏，只读这一条。"""
    文字们 = _读文字(上下文, _截图(上下文), 选中栏区域)
    上, 下 = 选中栏标题y范围
    独有 = 独有按钮.get(名称)
    中了 = any(名称 in 文 and 上 <= 点[1] <= 下 or 文 == 独有 and 点[1] >= 480 for 文, 点 in 文字们)
    return 文字们 if 中了 else None


def _进行中行(结果) -> list[tuple[float, bool]]:
    """抽屉「建议升级」上面那几行（正在升级的）：返回 [(行中心 y, 名字读出来没有)]。

    进行中的行是绿色进度条，白字压在条上，OCR 常常整行读不出来
    （12/18 实机：部落城堡那一行名字和剩余时间都可能一个字没读到）。
    行距固定（800×600 下约 32.5），按读到的行把中间漏掉的行补出来。
    """
    分界 = None
    右边: list[float] = []
    左边: list[float] = []
    左边文字: dict[float, str] = {}
    for 项 in 结果 or []:
        if not isinstance(项, (list, tuple)) or len(项) < 2:
            continue
        文本 = str(项[1] or "").replace(" ", "")
        try:
            框 = 项[0]
            cx = (min(p[0] for p in 框) + max(p[0] for p in 框)) / 2
            cy = (min(p[1] for p in 框) + max(p[1] for p in 框)) / 2
        except (TypeError, ValueError, IndexError):
            continue
        if any(词 in 文本 for 词 in ("建议升级", "建議升級", "其他升级", "其他升級")):
            分界 = cy if 分界 is None else min(分界, cy)
        elif cx >= 735:
            右边.append(cy)
        elif 595 <= cx <= 720:
            左边.append(cy)
            左边文字[cy] = 文本
    if 分界 is None:
        return []
    已知: list[float] = []
    for y in sorted(右边 + 左边):
        if 45 <= y < 分界 - 12 and all(abs(y - 已) > 12 for 已 in 已知):
            已知.append(y)
    if not 已知:
        return []
    间距们 = [b - a for a, b in zip(已知, 已知[1:]) if 25 <= b - a <= 40]
    行距 = sorted(间距们)[len(间距们) // 2] if 间距们 else 32.5
    行们: list[float] = []
    y = 已知[0]
    while y < 分界 - 12:
        贴近 = [已 for 已 in 已知 if abs(已 - y) <= 10]
        行们.append(贴近[0] if 贴近 else y)
        y = (贴近[0] if 贴近 else y) + 行距
    return [(y, any(abs(y - 左) <= 12 for 左 in 左边)) for y in 行们]


def _进行中行名字(结果, y: float) -> str:
    for 项 in 结果 or []:
        try:
            框 = 项[0]
            cx = (min(p[0] for p in 框) + max(p[0] for p in 框)) / 2
            cy = (min(p[1] for p in 框) + max(p[1] for p in 框)) / 2
        except (TypeError, ValueError, IndexError):
            continue
        if 595 <= cx <= 720 and abs(cy - y) <= 12:
            return str(项[1] or "").replace(" ", "")
    return ""


def _像部落城堡(名字: str) -> bool:
    """进度条上的白字常读花（如「部落城莹」「韶落城堡」），4 个字对上 2 个就算可疑。"""
    return sum(1 for 字 in "部落城堡" if 字 in 名字) >= 2


def _建造菜单还开着(助手, 上下文) -> bool:
    try:
        return bool(助手._建造菜单任意标签已打开(助手._公共_识别建造菜单(上下文)))
    except Exception:
        return False


def _试点进行中未读出名字的行(上下文, 助手, 结果):
    """部落城堡正在升级时只在「进行中」里，名字又读不出来：点那一行看底栏是不是部落城堡。"""
    行们 = _进行中行(结果)
    if not any(not 有名字 or _像部落城堡(_进行中行名字(结果, y)) for y, 有名字 in 行们):
        # 刚打开抽屉的那一帧可能还在滑入动画里，位置对不上；稍等重读一次。
        延时 = getattr(上下文, "脚本延时", None)
        if callable(延时):
            延时(500)
        try:
            新结果 = 助手._公共_识别建造菜单(上下文)
            新行们 = _进行中行(新结果)
            if 新行们:
                结果, 行们 = 新结果, 新行们
        except Exception:
            pass
    名字们 = [_进行中行名字(结果, y) for y, _ in 行们]
    候选 = [y for (y, _), 名字 in zip(行们, 名字们) if not 名字 or _像部落城堡(名字)]
    上下文.置脚本状态(
        f"宝库：建造菜单「进行中」{len(行们)} 行（{'、'.join(名字 or '?' for 名字 in 名字们)}），"
        f"要点开看的 {len(候选)} 行"
        + (f"（y={'、'.join(str(int(y)) for y in 候选)}）" if 候选 else "")
    )
    for y in 候选[:2]:
        上下文.置脚本状态(f"宝库：建造菜单「进行中」第 y={int(y)} 行名字没读出来，点开看看是不是部落城堡")
        if not 助手._公共_点击建造菜单安全点(上下文, 640, int(y), 延时=900):
            return None
        文字们 = _选中栏(上下文, "部落城堡")
        if 文字们 is not None:
            # 抽屉开着、按钮排两排时「宝库」读得准；收起抽屉后按钮变一排，
            # 「部落」「宝库」两个短标签 OCR 读不到（03:40 实机）。点宝库走
            # 点击已确认安全按钮，不受抽屉护栏影响，所以抽屉留着。
            return 文字们
        if not _建造菜单还开着(助手, 上下文):
            return None
    return None


def _通过建造菜单定位部落城堡(上下文):
    """模板未匹配时（如跨本数外观不同），通过右侧建造菜单“建筑和英雄”列表安全定位部落城堡。"""
    if not callable(getattr(上下文, "点击", None)):
        return None
    图像 = _截图(上下文)
    if 图像 is None or not hasattr(图像, "shape") or float(图像.std()) < 12.0:
        return None
    try:
        if not _是主世界主页(上下文, 图像):
            return None
    except Exception:
        记录当前异常()
        return None

    from 任务流程.建造菜单公共 import 建造菜单助手

    助手 = 建造菜单助手(上下文)
    已打开, 结果 = 助手._公共_打开建造菜单并切换标签(上下文, "建筑和英雄", 夜世界=False)
    if not 已打开:
        return None
    try:
        for 翻页 in range(3):
            if 翻页 > 0:
                助手._公共_快速滑动建造菜单(上下文, (692, 500), (692, 160), 时长毫秒=420)
                if getattr(助手, "_建造菜单中断原因", ""):
                    break
                结果 = 助手._公共_识别建造菜单(上下文)
                if 助手._公共_包含危险词(结果):
                    return None
            for 项 in 结果 or []:
                if not isinstance(项, (list, tuple)) or len(项) < 2:
                    continue
                文本 = str(项[1] or "").replace(" ", "")
                低 = 文本.lower()
                if not any(词 in 文本 for 词 in ("部落城堡", "部落城")) and "clancastle" not in 低:
                    continue
                if 助手._公共_文本包含危险词(文本):
                    continue
                try:
                    框 = 项[0]
                    cx = round((min(p[0] for p in 框) + max(p[0] for p in 框)) / 2)
                    cy = round((min(p[1] for p in 框) + max(p[1] for p in 框)) / 2)
                except (TypeError, ValueError, IndexError):
                    continue
                if not (590 <= cx <= 785 and 70 <= cy <= 530):
                    continue
                if 助手._公共_点击建造菜单安全点(上下文, cx, cy, 延时=900):
                    文字们 = _选中栏(上下文, "部落城堡")
                    if 文字们 is not None:
                        return 文字们
                    # rc298：点这一行会直接弹出「将部落城堡升至 N 级？」，盖住底栏。12/18 上午城堡
                    # 升完换了外观、主页模板认不出以后，只能走这里，于是宝库一整天没收。
                    # 只点右上角红叉关窗，城堡仍是选中的。
                    关窗 = getattr(上下文, "关闭误开的窗口", None)
                    if callable(关窗) and 关窗("宝库：点部落城堡弹出了升级窗"):
                        文字们 = _选中栏(上下文, "部落城堡")
                        if 文字们 is not None:
                            return 文字们
                    助手._公共_关闭建造菜单(上下文, ESC说明="收起建造菜单复核部落城堡")
                    return _选中栏(上下文, "部落城堡")
            if 翻页 == 0:
                文字们 = _试点进行中未读出名字的行(上下文, 助手, 结果)
                if 文字们 is not None:
                    return 文字们
                if 文字们 is None and _选中栏(上下文, "部落城堡") is None and not _建造菜单还开着(助手, 上下文):
                    # 点过进行中的行，抽屉已经收起，不再往下翻。
                    return None
        return None
    finally:
        try:
            if _选中栏(上下文, "部落城堡") is None:
                助手._公共_关闭建造菜单(上下文, ESC说明="关闭建造菜单(部落城堡定位收尾)")
        except Exception:
            记录当前异常()


def _打开部落城堡(上下文):
    文字们 = _选中栏(上下文, "部落城堡")
    for _ in range(2):
        # 已经选中时再点会取消选中（实机遇到过），所以先看、最多点两次。
        if 文字们 is not None or not _打开(上下文, "部落城堡"):
            break
        文字们 = _选中栏(上下文, "部落城堡")
    if 文字们 is None:
        文字们 = _通过建造菜单定位部落城堡(上下文)
    return 文字们


def 宝库存量(文字们) -> dict[str, int]:
    """「金币：5200000/5200000」三行 → 存量；行序固定是金币、圣水、黑油。

    rc259：实机 OCR 会读成「金币：5200.000/5:200.000」「怪水15200.000/5200.000」
    （千位空格读成点、冒号、冒号读成 1），以前要求纯数字整行匹配，一行都对不上。
    现在只取「/」两边的数字；左边比右边（容量）大就是前面多读了字，逐位去掉。
    """
    行 = []
    for 文, 点 in 文字们:
        if not (380 <= 点[0] <= 560 and 130 <= 点[1] <= 280) or "/" not in str(文):
            continue
        左, 右 = str(文).rsplit("/", 1)
        左数, 右数 = re.sub(r"\D", "", 左), re.sub(r"\D", "", 右)
        if not 左数 or not 右数:
            continue
        while len(左数) > 1 and int(左数) > int(右数):
            左数 = 左数[1:]
        if int(左数) > int(右数):
            continue
        行.append((点[1], int(左数)))
    行.sort()
    return dict(zip(("金币", "圣水", "黑油"), (值 for _, 值 in 行))) if len(行) == 3 else {}


def 装得下(存量: dict[str, int], 现有: dict, 上限: dict) -> bool:
    """宝库里有东西，而且至少有一种仓库还有空（不到上限 98%）。读不到现有数量的那种不算。

    rc274：仓库装不下的部分游戏会留在宝库里，不会丢（COC wiki：excess loot remains in the
    Treasury）。以前要求三种都装得下才收，12/18 08:33 黑油 24.8 万/26 万，宝库里 2.6 万黑油
    装不下，金币圣水（仓库才 1 成）也一起不收；宝库一直满着，之后进来的星级奖励就溢出丢了。
    """
    for 名, 数 in (存量 or {}).items():
        if not 数 or int(数) <= 0:
            continue
        现, 顶 = 现有.get(名), 上限.get(名)
        if 现 is None or not 顶:
            continue
        if int(现) < int(顶) * 0.98:
            return True
    return False


def _仓库已近满(现有: dict, 上限: dict) -> bool:
    """金、水仓库均达到历史上限 98% 以上时认为已满，避免领取宝库导致资源溢出。"""
    if not isinstance(现有, dict) or not isinstance(上限, dict):
        return False
    满项 = 0
    for 键 in ("金币", "圣水"):
        现 = 现有.get(键)
        顶 = 上限.get(键)
        if 现 is None or not 顶:
            return False
        try:
            if int(现) >= int(顶) * 0.98:
                满项 += 1
        except (TypeError, ValueError):
            return False
    return 满项 == 2


def _合并储罐上限(上下文, 上限: dict) -> dict:
    """rc259：传进来的「上限」其实是近期资源峰值（12/18 约 1100 万），不是仓库容量（2250 万）；
    用它判断「装不下」会把能领的宝库挡掉。资源栏进度条换算出的储罐上限更接近真容量，取大的。"""
    合并 = dict(上限 or {})
    try:
        状态 = 上下文.数据库.获取最新完整状态()
        参考 = ((getattr(状态, "状态数据", None) or {}).get("家乡资源") or {}).get("储罐参考上限") or {}
        for 键, 值 in 参考.items():
            if 键 in ("金币", "圣水") and isinstance(值, (int, float)) and 值 > int(合并.get(键) or 0):
                合并[键] = int(值)
    except Exception:
        记录当前异常()
    return 合并


def 收宝库(上下文, 现有: dict, 上限: dict) -> bool:
    上限 = _合并储罐上限(上下文, 上限)
    if _仓库已近满(现有, 上限):
        说明 = "宝库：主世界金/水仓库已接近满仓（防溢出暂不领取），6 小时后再查"
        上下文.置脚本状态(说明)
        setattr(上下文, "_最近日常说明", 说明)
        _记(上下文, "treasury", 6 * 3600)
        return True
    文字们 = _打开部落城堡(上下文)
    if 文字们 is None:
        说明 = "宝库：主页未定位到部落城堡入口（可能等级外观不同或正在升级）"
        上下文.置脚本状态(说明)
        setattr(上下文, "_最近日常说明", 说明)
        return False
    按钮 = 找按钮(文字们 or [], "宝库", 选中栏按钮区域)
    if 按钮 is None:
        说明 = "宝库：已选中部落城堡但底部未出现「宝库」按钮（可能正在升级）"
        上下文.置脚本状态(说明)
        setattr(上下文, "_最近日常说明", 说明)
        return False
    _点(上下文, 按钮)
    _, 文字们 = _读(上下文)
    if not 有标题(文字们, "宝库", 120):
        # 宝库窗口弹出有动画，第一帧可能还是底栏（03:49 实机）。
        上下文.脚本延时(800)
        _, 文字们 = _读(上下文)
    存量 = 宝库存量(文字们)
    收集 = 找按钮(文字们, "收集", (340, 415, 470, 465))
    if not 有标题(文字们, "宝库", 120) or not 存量 or 收集 is None:
        说明 = "宝库：没读清宝库存量或收集按钮，跳过"
        上下文.置脚本状态(说明)
        setattr(上下文, "_最近日常说明", 说明)
        return False
    if not 装得下(存量, 现有, 上限):
        # 12/22 14:43 实机：金币才 22% 满，宝库里金币圣水都是 0，却写成「仓库装不下」。
        有的 = "、".join(f"{名}{int(数):,}" for 名, 数 in 存量.items() if 数)
        说明 = (f"宝库：里面有{有的}，仓库满着装不下，6 小时后再查" if 有的
              else "宝库：里面是空的，6 小时后再查")
        上下文.置脚本状态(说明)
        setattr(上下文, "_最近日常说明", 说明)
        _记(上下文, "treasury", 6 * 3600)
        return True
    _点(上下文, 收集, 1500)
    # 2026-12-12 实机：还会弹“要收集资源吗？”，右边绿色“确定”。
    _, 弹窗 = _读(上下文)
    确定 = 找按钮(弹窗, "确定", (430, 360, 545, 420))
    if 确定 is None or not any("要收集资源" in 文 for 文, _ in 弹窗):
        说明 = "宝库：没出现收集确认窗口，跳过"
        上下文.置脚本状态(说明)
        setattr(上下文, "_最近日常说明", 说明)
        return False
    _点(上下文, 确定, 2200)
    _, 之后 = _读(上下文)
    剩下 = 宝库存量(之后)
    # 仓库装不下的部分会留在宝库里：只要有一种变少了就算收到（rc274）。
    有变少 = not 剩下 or any(int(剩下.get(名, 数)) < int(数) for 名, 数 in 存量.items() if 数)
    if not 有变少 or 找按钮(之后, "确定", (430, 360, 545, 420)):
        说明 = "宝库：点了确定，但存量没有清空"
        上下文.置脚本状态(说明)
        setattr(上下文, "_最近日常说明", 说明)
        return False
    收到 = {名: 数 - int(剩下.get(名, 0) or 0) for 名, 数 in 存量.items()} if 剩下 else dict(存量)
    说明 = "宝库：已收集 " + "、".join(f"{名}{数:,}" for 名, 数 in 收到.items() if 数 > 0)
    if 剩下 and any(剩下.values()):
        说明 += "（仓库装不下的留在宝库里：" + "、".join(f"{名}{数:,}" for 名, 数 in 剩下.items() if 数) + "）"
    上下文.置脚本状态(说明)
    setattr(上下文, "_最近日常说明", 说明)
    _记(上下文, "treasury", 24 * 3600)
    上下文._进攻前资源已变 = True      # 调度器会重新读资源再打
    return True


def 请求增援(上下文) -> bool:
    """用玩家自己的名字向部落请求增援；默认关，由玩家决定开不开。"""
    文字们 = _打开部落城堡(上下文)
    if 文字们 is None:
        return False
    按钮 = 找按钮(文字们, "请求", (150, 480, 680, 515))
    if 按钮 is None:
        # 已经请求过（显示倒计时）或城堡已满，都没有“请求”两个字。
        _记(上下文, "clan_request", 900)
        return True
    _点(上下文, 按钮)
    _, 文字们 = _读(上下文)
    发送 = 找按钮(文字们, "发送", (420, 385, 565, 450))
    if not 有标题(文字们, "请求增援", 100) or 发送 is None:
        上下文.置脚本状态("请求增援：窗口对不上，不发送")
        return False
    _点(上下文, 发送, 1500)
    上下文.置脚本状态("已向部落请求增援")
    _记(上下文, "clan_request", 1800)
    return True


def _看活动列表(上下文) -> bool:
    from 任务流程.日常 import 读取活动

    return 读取活动.读取(上下文)      # 读到了会自己记下次时间


def _清普通障碍物(上下文) -> bool:
    from 任务流程.日常 import 清理障碍物

    return 清理障碍物.清理障碍物(上下文)


def _领成就宝石(上下文) -> bool:
    from 任务流程.日常 import 领取成就宝石

    return 领取成就宝石.领取成就宝石(上下文)


def _派免费帮手(上下文) -> bool:
    from 任务流程.日常 import 帮手指派

    return 帮手指派.指派免费帮手(上下文)


def _炼金换金币(上下文, 现有: dict, 上限: dict) -> bool:
    """rc275 接上调度；rc279 按「炼金转换」任务里选的方向换（默认黑油→金币）。
    条件不到不算失败（不截图、不记 2 小时失败冷却），1 小时后再看。"""
    from 任务流程.日常 import 炼金转换

    合并 = _合并储罐上限(上下文, 上限)
    来源, 目标 = 炼金转换.当前方向(上下文)
    设置 = getattr(上下文, "设置", None)
    门槛 = float(getattr(设置, "炼金来源门槛百分比", 炼金转换.默认来源门槛 * 100) or 0) / 100.0
    if not 炼金转换.该换(现有 or {}, 合并, 来源, 目标, 门槛):
        _记(上下文, 炼金转换.任务键, 3600)
        setattr(上下文, "_最近日常说明", f"炼金：{来源}没到上限 {门槛:.0%} 或{目标}仓库已满，不换")
        return True
    峰值 = {"金币": 合并.get("金币"), "圣水": 合并.get("圣水")}
    if 炼金转换.尝试转换(上下文, 现有 or {}, 峰值):
        return True
    等待秒 = getattr(上下文, "_炼金等待秒", None)
    if 等待秒:
        # 今天已用过不算失败：按窗口上的「需等待」时间回来，别被记成 2 小时失败冷却
        setattr(上下文, "_最近日常说明", f"炼金：今天已用过，约 {int(等待秒) // 3600} 小时后再换")
        return True
    return False


def _领都城金币(上下文) -> bool:
    from 任务流程.日常 import 铸币坊

    return 铸币坊.领免费都城金币(上下文)


def _领英雄征程(上下文, 现有: dict, 上限: dict) -> bool:
    from 任务流程.日常 import 英雄征程

    return 英雄征程.领英雄征程(上下文, 现有, _合并储罐上限(上下文, 上限))


def _升英雄装备(上下文) -> bool:
    from 任务流程.日常 import 装备升级

    return 装备升级.升级英雄装备(上下文)


def _升战宠(上下文) -> bool:
    from 任务流程.战宠升级 import 建造菜单战宠

    return 建造菜单战宠.自动升战宠(上下文)


def _用加速药水(上下文) -> bool:
    from 任务流程.日常 import 魔法物品

    return 魔法物品.用加速药水(上下文)


def _用书(上下文) -> bool:
    from 任务流程.日常 import 用书

    return 用书.自动用书(上下文)


def _启用超级兵(上下文) -> bool:
    from 任务流程.日常 import 超级兵

    return 超级兵.自动启用超级兵(上下文)


def _存军队格(上下文) -> bool:
    from 任务流程.军队配置 import 军队格

    return 军队格.空闲存一套(上下文)


def _奖章换药水(上下文) -> bool:
    from 任务流程.日常 import 奖章换药水

    return 奖章换药水.换药水(上下文)


def _领战令免费奖励(上下文, 现有: dict, 上限: dict) -> bool:
    from 任务流程.日常 import 战令免费奖励

    return 战令免费奖励.领取战令免费奖励(上下文, 现有, _合并储罐上限(上下文, 上限))


def _领商店免费(上下文) -> bool:
    from 任务流程.日常 import 商店免费

    return 商店免费.领商店免费(上下文)


# ---------------------------------------------------------------- 总入口
def 顺手做一遍(
    上下文,
    现有资源: dict | None = None,
    资源峰值: dict | None = None,
    *,
    跳过键集合: set[str] | frozenset[str] | None = None,
    记录巡检: bool = False,
) -> int:
    """进攻前或托管前置内政调用：到时间、开关打开的逐项做；返回做成几项。任何失败都不抛出。"""
    设置 = getattr(上下文, "设置", None)
    跳过集 = frozenset(跳过键集合 or ())
    from 模块.运行节流与复盘 import 主世界黑油上限

    上限 = {**{键: 值 for 键, 值 in (资源峰值 or {}).items() if 键 in ("金币", "圣水")},
            "黑油": 主世界黑油上限(getattr(上下文, "数据库", None), getattr(设置, "黑油储存上限", 0))}
    项目 = (
        ("是否自动清理障碍物", "clear_obstacles", "清理障碍物", lambda: _清普通障碍物(上下文)),
        ("是否自动收宝库", "treasury", "宝库", lambda: 收宝库(上下文, 现有资源 or {}, 上限)),
        ("是否自动领战令免费奖励", "season_pass_free", "战令免费奖励", lambda: _领战令免费奖励(上下文, 现有资源 or {}, 上限)),
        ("是否自动领成就宝石", "achievements_claim", "成就领宝石", lambda: _领成就宝石(上下文)),
        # 跟成就一样是「达到条件就白拿」，共用一个开关；放在装备升级前面，领到的矿石马上能用。
        ("是否自动领成就宝石", "hero_journey", "英雄征程", lambda: _领英雄征程(上下文, 现有资源 or {}, 上限)),
        ("是否自动指派免费帮手", "helper_assign", "帮手指派", lambda: _派免费帮手(上下文)),
        ("是否自动炼金转换", "alchemist", "炼金转换", lambda: _炼金换金币(上下文, 现有资源 or {}, 上限)),
        ("是否自动领都城金币", "capital_forge_free", "铸币坊", lambda: _领都城金币(上下文)),
        ("是否自动铸造活动", "craft_event", "铸造活动", lambda: 铸造活动(上下文)),
        ("是否自动领商人免费货品", "trader_free", "商人", lambda: 商人免费货品(上下文)),
        ("是否自动领商人免费货品", "shop_free", "商店免费", lambda: _领商店免费(上下文)),
        ("是否自动升级英雄装备", "equipment_upgrade", "装备升级", lambda: _升英雄装备(上下文)),
        ("是否自动用书", "magic_books", "用书", lambda: _用书(上下文)),
        ("是否自动启用超级兵", "super_troop", "超级兵", lambda: _启用超级兵(上下文)),
        # 战绩好的几套提前存进游戏的 8 格，换阵容、打部落战时点「使用」就好；跟自动试阵容共用开关。
        ("是否自适应调整配兵", "army_slots", "军队存格子", lambda: _存军队格(上下文)),
        ("是否自动奖章换药水", "medal_potion", "奖章换药水", lambda: _奖章换药水(上下文)),
        # 和免费零食是同一类「白拿的加速」，共用一个开关；只有新手号会真的用。
        ("是否自动使用其他零食", "magic_potions", "加速药水", lambda: _用加速药水(上下文)),
        # 战宠小屋是单独的队列，不占工人；和「工人、实验室不闲」共用开关，只有新手号会真的升。
        ("是否保持实验室工人不闲", "pet_upgrade", "战宠升级", lambda: _升战宠(上下文)),
        ("是否自动请求增援", "clan_request", "请求增援", lambda: 请求增援(上下文)),
        ("是否每天读活动列表", "events_page", "今日活动", lambda: _看活动列表(上下文)),
    )
    巡检 = None
    if 记录巡检:
        try:
            from 模块 import 托管巡检日志 as 巡检
        except Exception:
            记录当前异常()
            巡检 = None
        try:
            from 模块 import 托管决策脑 as 决策脑
        except Exception:
            记录当前异常()
            决策脑 = None
    else:
        决策脑 = None
    巡检根目录 = getattr(上下文, "_托管巡检根目录", None)
    账本档案 = 决策脑.读取档案(巡检根目录) if 决策脑 is not None else None
    try:
        主页图 = _截图(上下文)
        if _是主世界主页(上下文, 主页图):
            from 模块 import 部落战倒计时

            部落战倒计时.更新(上下文, 主页图)
            from 任务流程.日常 import 部落战

            部落战.看地图(上下文)
    except Exception:
        记录当前异常()
    做成 = 0
    for 开关, 键, 名称, 动作 in 项目:
        if 键 in 跳过集:
            continue
        停止 = getattr(上下文, "停止事件", None)
        if 停止 is not None and 停止.is_set():
            break
        try:
            if getattr(设置, 开关, False) is not True:
                if 巡检 is not None:
                    巡检.记录巡检事件(
                        上下文, 阶段="日常福利", 任务键=键, 任务名=名称,
                        状态="跳过(开关关闭)", 原因=f"设置项 {开关} 未开启",
                    )
                continue
            if _冷却中(上下文, 键):
                if 巡检 is not None:
                    剩余 = 日常公共.冷却剩余秒(日常公共.读取任务记录(上下文.数据库, 键))
                    巡检.记录巡检事件(
                        上下文, 阶段="日常福利", 任务键=键, 任务名=名称,
                        状态="跳过(冷却中)", 原因=f"冷却剩余约 {max(1, int(剩余 // 60))} 分钟",
                    )
                continue
            if 决策脑 is not None and 账本档案 is not None:
                评估 = 决策脑.评估事项间隔(账本档案, 键)
                旧条 = (账本档案.get("事项账本") or {}).get(键) or {}
                if (
                    not 评估.get("应执行", True)
                    and str(旧条.get("上次结果") or "") == "成功"
                    and not 日常公共.读取任务记录(上下文.数据库, 键).get("马上做")
                ):
                    if 巡检 is not None:
                        巡检.记录巡检事件(
                            上下文, 阶段="日常福利", 任务键=键, 任务名=名称,
                            状态="跳过(账本不重复)", 原因=str(评估.get("原因") or "距上次执行未到计划间隔"),
                        )
                    continue
            当前图 = _截图(上下文)
            if not _是主世界主页(上下文, 当前图):
                if 巡检 is not None:
                    巡检.记录巡检事件(
                        上下文, 阶段="日常福利", 任务键=键, 任务名=名称,
                        状态="未运行", 原因="当前画面未确认主世界主页，中止后续免费日常",
                        需要截图=True, 屏幕图像=当前图,
                    )
                break
            保活 = getattr(上下文, "保活心跳", None)
            if callable(保活):
                try:
                    保活(f"免费日常：{名称}")
                except Exception:
                    记录当前异常()
            if 记录巡检:
                上下文.置脚本状态(f"免费日常：检查 {名称}")
            setattr(上下文, "_最近日常说明", "")
            原置状态 = getattr(上下文, "置脚本状态", None)
            捕获日志: list[str] = []
            if callable(原置状态):
                def _拦截状态(文, *a, _日志=捕获日志, _转发=原置状态, **kw):
                    if isinstance(文, str) and 文.strip():
                        _日志.append(文.strip())
                    return _转发(文, *a, **kw)
                try:
                    上下文.置脚本状态 = _拦截状态
                except Exception:
                    记录当前异常()
                    原置状态 = None
            try:
                动作成功 = bool(动作())
            finally:
                if callable(原置状态):
                    try:
                        上下文.置脚本状态 = 原置状态
                    except Exception:
                        记录当前异常()
            详细说明 = str(getattr(上下文, "_最近日常说明", "") or "").strip() or (
                捕获日志[-1] if 捕获日志 else ""
            )
            if 键 == "equipment_upgrade" and getattr(上下文, "_装备待复核", False) is True:
                _记(上下文, 键, 600)
                if 决策脑 is not None:
                    决策脑.记录事项执行(键, "待复核", 详细说明, 下次间隔秒=600, 根目录=巡检根目录)
                if 巡检 is not None:
                    巡检.记录巡检事件(上下文, 阶段="日常福利", 任务键=键, 任务名=名称,
                                状态="待复核", 原因=详细说明)
                continue
            if 动作成功:
                做成 += 1
                if 决策脑 is not None:
                    try:
                        下次戳 = float(日常公共.读取任务记录(上下文.数据库, 键).get("下次检查时间", 0) or 0)
                        决策脑.记录事项执行(
                            键,
                            "成功",
                            详细说明 or "本轮检查/领取完成",
                            下次时间戳=(下次戳 if 下次戳 > time.time() else None),
                            根目录=巡检根目录,
                        )
                    except Exception:
                        记录当前异常()
                if 巡检 is not None:
                    巡检.记录巡检事件(
                        上下文, 阶段="日常福利", 任务键=键, 任务名=名称,
                        状态="成功", 原因=详细说明 or "本轮检查/领取完成",
                    )
            else:
                _记(上下文, 键, 失败间隔秒)
                if 决策脑 is not None:
                    try:
                        决策脑.记录事项执行(
                            键,
                            "未命中或失败",
                            详细说明 or "入口未找到或条件不满足",
                            下次间隔秒=失败间隔秒,
                            根目录=巡检根目录,
                        )
                    except Exception:
                        记录当前异常()
                if 巡检 is not None:
                    原因文本 = (
                        f"{详细说明}（已记 2h 冷却）"
                        if 详细说明
                        else "入口未找到、页面未确认或条件不满足（已记 2h 冷却）"
                    )
                    巡检.记录巡检事件(
                        上下文, 阶段="日常福利", 任务键=键, 任务名=名称,
                        状态="未命中或失败", 原因=原因文本,
                        详情={"具体说明": 详细说明} if 详细说明 else {},
                        需要截图=True,
                    )
        except Exception as 异常:
            上下文.置脚本状态(f"{名称}出错，跳过并继续：{异常}")
            try:
                _记(上下文, 键, 失败间隔秒)
            except Exception:
                记录当前异常()
            if 决策脑 is not None:
                try:
                    决策脑.记录事项执行(
                        键, "异常", type(异常).__name__, 下次间隔秒=失败间隔秒, 根目录=巡检根目录,
                    )
                except Exception:
                    记录当前异常()
            if 巡检 is not None:
                巡检.记录巡检事件(
                    上下文, 阶段="日常福利", 任务键=键, 任务名=名称,
                    状态="异常", 原因=str(异常), 需要截图=True,
                )
        try:
            回到了 = 关到主页(上下文)
            if 回到了:
                _拖回原位(上下文)
            else:
                上下文.置脚本状态(f"{名称}之后没能回到主页，其余小事这轮不做")
                if 巡检 is not None:
                    巡检.记录巡检事件(
                        上下文, 阶段="日常福利", 任务键=键, 任务名=名称,
                        状态="异常", 原因=f"{名称}执行后未能关回主世界主页，中止后续小事",
                        需要截图=True,
                    )
                break
        except Exception:
            记录当前异常()
            break
    return 做成
