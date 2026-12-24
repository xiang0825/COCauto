"""日常任务共用的看画面、找按钮、开关窗口。只依赖框架和识别模块，不认识任何具体任务。"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常
from 工具包.商店安全词 import 免费按钮有价格风险, 匹配商店付费危险词
from 任务流程.上下文_公共 import 是安全主页结果
from 模块 import 镜头
from 模块.公共.日常公共 import OCR文本列表, 规范文本
from 模块.检测.红叉 import 找红叉
from 模块.检测.页面识别器 import 页面识别器

图片库 = Path(__file__).resolve().parents[2] / "img"
全屏 = (0, 0, 800, 600)
关闭按钮区域 = (600, 50, 636, 90)
入口阈值 = {"铸造推车": 0.62, "商人帐篷": 0.66, "部落城堡": 0.66, "帮手小屋": 0.66, "铸币坊": 0.83}
入口落点 = {"铸造推车": (13, 18), "商人帐篷": (11, 17), "部落城堡": (17, 12), "帮手小屋": (14, 14), "铸币坊": (16, 16)}


def 截图(上下文):
    return 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)


def 读文字(上下文, 图像, 区域) -> list[tuple[str, tuple[int, int]]]:
    左, 上, 右, 下 = 区域
    返回 = 上下文.获取OCR引擎()(图像[上:下, 左:右])
    结果 = 返回[0] if isinstance(返回, tuple) else 返回
    return [
        (规范文本(文本), (int(中心[0]) + 左, int(中心[1]) + 上))
        for 文本, 中心 in OCR文本列表(结果) if 中心
    ]


def 是主世界主页(上下文, 图像) -> bool:
    return 是安全主页结果(上下文._获取点击页面识别器().识别(图像, 战斗中=False)) == "主世界"


def 关掉窗口(上下文, 图像, 区域=关闭按钮区域) -> None:
    """只在右上角确实是红色 X 时才点。"""
    左, 上, 右, 下 = 区域
    hsv = cv2.cvtColor(图像[上:下, 左:右], cv2.COLOR_BGR2HSV)
    红 = ((hsv[:, :, 0] >= 170) | (hsv[:, :, 0] <= 8)) & (hsv[:, :, 1] > 130) & (hsv[:, :, 2] > 130)
    if float(np.mean(红)) >= 0.25:
        上下文.点击已确认安全按钮((左 + 右) // 2, (上 + 下) // 2)
        上下文.脚本延时(900)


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


def 点击并等待(上下文, 位置, 等待: int = 1300) -> None:
    上下文.点击已确认安全按钮(int(位置[0]), int(位置[1]))
    上下文.脚本延时(等待)


def 读页面(上下文):
    # 每读一页就续一次心跳：铸造活动翻订单、领奖励一共要 70~80 秒，只在开头续一次会被
    # 监控当成卡死（12/17 17:48 心跳超时停机 11 分钟）。真卡在截图/OCR 里就不会续到。
    保活 = getattr(上下文, "保活心跳", None)
    if callable(保活):
        try:
            保活("免费日常：读取页面")
        except Exception:
            记录当前异常()
    图像 = 截图(上下文)
    return 图像, 读文字(上下文, 图像, 全屏)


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
        if 是主世界主页(上下文, 图像):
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
        图像 = 截图(上下文)
        if _已回目标主页(图像):
            return True
        # “确定/取消”小窗口没有红叉，而且会把下面窗口的红叉压暗：先点取消。
        取消 = 找按钮(读文字(上下文, 图像, (230, 340, 400, 450)), "取消", (230, 340, 400, 450))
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
            位置 = 介绍窗的继续(图像, 读文字(上下文, 图像, (100, 80, 700, 580)))
        if 位置 is None:
            if not 尝试收下活动宝箱(上下文, 最多空读=1):
                上下文.脚本延时(800)
            continue
        点击并等待(上下文, 位置, 1000)
    return _已回目标主页(截图(上下文))


def 尝试收下活动宝箱(上下文, 最多空读: int = 6) -> bool:
    from 任务流程.主世界打鱼.奖励宝箱 import 收下活动宝箱

    try:
        return 收下活动宝箱(上下文, 最多空读=最多空读)
    except Exception:
        记录当前异常()
        return False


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


def 拖回原位(上下文) -> None:
    """找入口时拖过地图的，办完事拖回去：别的功能（收菜、清障、拉远检查）都按原来的位置看。"""
    拖过, 原图 = list(getattr(上下文, "_入口拖过", None) or []), getattr(上下文, "_拖之前", None)
    上下文._入口拖过, 上下文._拖之前 = [], None
    if not 拖过 or _选中着建筑(上下文, 截图(上下文)):
        return
    # 拖到地图边时实际挪得比手指少，照原样反着拖会越拖越偏（rc361），所以按量到的距离拖回去。
    镜头.拖回(原图, 拖过, lambda: 截图(上下文), lambda 起点, 终点: _拖地图(上下文, 起点, 终点))


def 拉到最远(上下文, 图像) -> bool:
    """看宝库、派工人时游戏会跳到那座建筑、把镜头拉近，小岛、商人、飞艇就都在画面外面。

    12/23 05:39 副号实机：查完宝库镜头一直停在近处，后面几样日常全找不到入口；刚换号进来只近一成，
    外围地形看着像「已在最远」，所以找不到就一律再捏一次（刚确认过最远的它自己会跳过）。拉远过返回 True。
    """
    拉远 = getattr(上下文, "游戏内拉远视距", None)
    return callable(拉远) and 是主世界主页(上下文, 图像) and 拉远(次数=5) is True


def 拖着找入口(上下文, 入口: str, 轨们) -> tuple[int, int] | None:
    """看得见就直接返回位置；看不见按 ``轨们`` 一次次拖地图再找，拖过的记下来，办完事由 拖回原位 拖回去。"""
    图像 = 截图(上下文)
    位置 = 找入口(图像, 入口)
    if 位置 is None and 拉到最远(上下文, 图像):
        图像 = 截图(上下文)
        位置 = 找入口(图像, 入口)
    待拖, 多推 = list(轨们), 2
    while 待拖:
        起点, 终点 = 待拖.pop(0)
        # 只在干净的主页上拖：选中了建筑时拖动会把建筑挪走。
        if 位置 is not None or _选中着建筑(上下文, 图像) or not 是主世界主页(上下文, 图像) or not _拖地图(上下文, 起点, 终点):
            break
        拖过 = getattr(上下文, "_入口拖过", None) or []
        if not 拖过:
            上下文._拖之前 = 图像
        上下文._入口拖过 = [*拖过, (起点, 终点)]
        拖前, 图像 = 图像, 截图(上下文)
        位置 = 找入口(图像, 入口)
        # 镜头本来就偏得远时一把不够：最后这个方向还拖得动，就再推一两把。
        if 位置 is None and not 待拖 and 多推 and 镜头.挪了多远(镜头.量平移(拖前, 图像)) >= 镜头.算挪动:
            多推 -= 1
            待拖.append((起点, 终点))
        for _ in range(4):      # 松手后地图还会滑一段，两次位置一样才点
            if 位置 is None:
                break
            上下文.脚本延时(400)
            图像 = 截图(上下文)
            上次, 位置 = 位置, 找入口(图像, 入口)
            if 位置 is not None and abs(位置[0] - 上次[0]) <= 2 and abs(位置[1] - 上次[1]) <= 2:
                break
    return 位置


def 打开入口(上下文, 入口: str) -> bool:
    位置 = 拖着找入口(上下文, 入口, 拖图找入口)
    if 位置 is None:
        return False
    点击并等待(上下文, 位置)
    return True


def 关掉选援军面板(上下文, 屏幕图像) -> bool:
    """误开了「选援军」就按一次返回，回到军队页；不是它就什么都不做。"""
    if not 页面识别器.是选援军面板(屏幕图像):
        return False
    返回 = getattr(上下文, "安全返回键", None)
    上下文.置脚本状态("误开了选援军的面板，按返回关掉")
    if not callable(返回) or not 返回("关掉选援军面板", 已确认可关闭面板=True):
        return False
    上下文.脚本延时(900)
    return True


战争地图回营坐标 = (54, 535)


def 从战争地图回主页(上下文, 在地图: bool) -> None:
    if 在地图:
        上下文.点击已确认安全按钮(*战争地图回营坐标)
        for 次 in range(12):
            上下文.脚本延时(1200)
            图 = 截图(上下文)
            if 是主世界主页(上下文, 图):
                return
            # 侦察画面同一个位置是「战争地图」：先回地图，再点一次才回家；没点动也再点一次。
            if 次 % 4 == 3 and (页面识别器._部落战地图分数(图) >= 0.85 or 页面识别器._部落战侦察分数(图) >= 0.9):
                上下文.点击已确认安全按钮(*战争地图回营坐标)
    关到主页(上下文, 最多=3)
