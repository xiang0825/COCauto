"""登录与刷墙共用的图像判断。登录支持右锚面板，刷墙仅接受居中面板。"""
import cv2
import numpy as np


def _亮像素(面板灰度, 上比例, 下比例, 左比例=0.04, 右比例=0.92):
    h, w = 面板灰度.shape
    上边 = max(0, min(h - 1, int(h * 上比例)))
    下边 = max(上边 + 1, min(h, int(h * 下比例)))
    左边 = max(0, min(w - 1, int(w * 左比例)))
    右边 = max(左边 + 1, min(w, int(w * 右比例)))
    return 面板灰度[上边:下边, 左边:右边] > 120


def _去掉粘上的边(面板: np.ndarray, x: int, y: int, w: int, h: int) -> tuple[int, int, int, int]:
    """弹窗背后的页面也是深色时，一小条同色的会粘在面板上下，把框撑高：只留大半都是面板色的行。

    12/25 11:40 2 本号的进攻页上弹「还在吗？」，框高 268 被算成 308，差 5 像素不合规格，不认、不点，卡了一刻钟。
    """
    行 = np.nonzero((面板[y:y + h, x:x + w] > 0).mean(axis=1) >= 0.45)[0]
    return (x, y, w, h) if len(行) < 20 else (x, y + int(行[0]), w, int(行[-1] - 行[0]) + 1)


def 检测断线弹窗(屏幕图像: np.ndarray, *, 登录: bool) -> tuple[bool, tuple[int, int]]:
    """模板失效时识别测试服断线弹窗，并返回文字按钮的点击中心。

    不能只看绿色按钮：战斗结算页底部也有绿色“回营”按钮，
    会导致把正常结算页误判为断线。这里先找中央近似均匀的深色
    弹窗主体，再确认标题、正文和左对齐操作文字三段白色文字。
    """
    if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim != 3:
        return False, (0, 0)
    高度, 宽度 = 屏幕图像.shape[:2]
    if 高度 < 300 or 宽度 < 400:
        return False, (0, 0)
    最小面积 = 0.15
    if 登录:
        from 模块.公共 import 任务端口

        页面识别 = 任务端口.取("页面识别")
        最小面积 = 页面识别.断线面板最小面积比例
        if 页面识别.页面识别器._断线弹窗分数(屏幕图像, 多按钮=True) >= 0.90:
            return False, (0, 0)
    # 取屏幕中心的弹窗底色作为参考，允许渲染/缩放造成的小幅色差。
    参考点 = 屏幕图像[高度 // 2, 宽度 // 2].astype(np.int16)
    差异 = np.max(
        np.abs(屏幕图像.astype(np.int16) - 参考点), axis=2
    )
    区域左, 区域上 = int(宽度 * 0.08), int(高度 * 0.16)
    区域右, 区域下 = int(宽度 * 0.92), int(高度 * 0.86)
    近似面板 = (差异[区域上:区域下, 区域左:区域右] <= 3).astype(np.uint8) * 255
    近似面板 = cv2.morphologyEx(
        近似面板, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8)
    )
    轮廓列表, _ = cv2.findContours(
        近似面板, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    灰度 = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2GRAY)
    大到小 = [(轮廓, cv2.boundingRect(轮廓)) for 轮廓 in sorted(轮廓列表, key=cv2.contourArea, reverse=True)[:12]]
    # 先按原来的框认；全都对不上，才把粘在上下的边去掉再认一遍（有的断线窗标题行本来就是浅色，先裁会裁坏）
    for 轮廓, (x, y, w, h) in 大到小 + [(轮廓, _去掉粘上的边(近似面板, *框)) for 轮廓, 框 in 大到小[:3]]:
        x += 区域左
        y += 区域上
        面积 = cv2.contourArea(轮廓)
        # 部分国际服/测试服使用右锚定的断线面板，不能只接受
        # 旧版居中面板，否则“重新登入游戏”会被识别为未知页面。
        居中面板 = 宽度 * 0.14 <= x <= 宽度 * 0.30
        右锚面板 = (
            宽度 * 0.32 <= x <= 宽度 * 0.48
            and x + w >= 宽度 * 0.88
        )
        if not (
            面积 >= 宽度 * 高度 * 最小面积
            and 宽度 * 0.42 <= w <= 宽度 * 0.75
            and 高度 * 0.25 <= h <= 高度 * 0.55
            and (居中面板 or (登录 and 右锚面板))
            and 高度 * 0.22 <= y <= 高度 * 0.45
        ):
            continue
        # 断线弹窗固定有标题、正文、操作文字三段；操作文字在
        # 面板左侧，正好区别于底部居中的“回营”按钮。
        面板灰度 = 灰度[y:y + h, x:x + w]
        if 面板灰度.size == 0:
            continue
        标题像素 = _亮像素(面板灰度, 0.10, 0.35)
        正文像素 = _亮像素(面板灰度, 0.35, 0.72)
        操作像素 = _亮像素(面板灰度, 0.72, 0.95, 0.04, 0.58)
        if (
            int(np.count_nonzero(标题像素)) < 180
            or int(np.count_nonzero(正文像素)) < 120
            or int(np.count_nonzero(操作像素)) < 120
        ):
            continue
        操作y1, 操作y2 = int(h * 0.72), int(h * 0.95)
        操作x1, 操作x2 = int(w * 0.04), int(w * 0.58)
        ys, xs = np.where(面板灰度[操作y1:操作y2, 操作x1:操作x2] > 120)
        if len(xs) == 0:
            continue
        return True, (
            x + 操作x1 + int((xs.min() + xs.max()) / 2),
            y + 操作y1 + int((ys.min() + ys.max()) / 2),
        )
    return False, (0, 0)


不是游戏画面说明 = "不是游戏画面（竖屏，或者手机系统自己的页面）"


def 像系统画面(图) -> bool:
    """手机系统自己的画面（最近任务、应用中心）：上边和左边整条是同一个亮色，一点花纹都没有，游戏画面不会这样。

    rc359：误按到「最近任务」时，安卓还说前台是游戏，画面又被认成战斗结算（12/23 实机）。
    核对过 4137 张实机截图，只有那几张最近任务的命中。
    """
    if not isinstance(图, np.ndarray) or 图.shape[:2] != (600, 800) or 图.ndim != 3:
        return False
    上, 左 = 图[2:42, 2:798].reshape(-1, 3), 图[2:598, 2:16].reshape(-1, 3)
    return bool(上.mean() > 120 and 上.std(0).max() < 1.5 and 左.std(0).max() < 1.5 and np.abs(上.mean(0) - 左.mean(0)).max() < 1.5)


def 是否包含指定颜色_HSV(图像: np.ndarray, 目标RGB: tuple,
                         色差H=10, 色差S=100, 色差V=100,
                         最少像素数=1000, 是否可视化=False) -> bool:

    "H (色相),S (饱和度),V (亮度)表示这三者的偏移的容忍程度"

    # 将图像转换为 HSV
    hsv图像 = cv2.cvtColor(图像, cv2.COLOR_BGR2HSV)

    # RGB → HSV（先转 BGR 再转 HSV）
    目标色_BGR = np.uint8([[list(reversed(目标RGB))]])  # RGB -> BGR
    目标色_HSV = cv2.cvtColor(目标色_BGR, cv2.COLOR_BGR2HSV)[0][0]
    h, s, v = map(int, 目标色_HSV)  # ⚠️ 转成 int 防止溢出

    # 定义 HSV 范围上下限
    下限 = np.array([max(0, h - 色差H), max(0, s - 色差S), max(0, v - 色差V)])
    上限 = np.array([min(179, h + 色差H), min(255, s + 色差S), min(255, v + 色差V)])

    # 掩码提取
    掩码 = cv2.inRange(hsv图像, 下限, 上限)
    匹配像素数 = cv2.countNonZero(掩码)

    #print(f"目标HSV: {目标色_HSV}  匹配像素数: {匹配像素数}")

    if 是否可视化:
        cv2.imshow("原图", 图像)
        cv2.imshow("匹配掩码", 掩码)
        cv2.waitKey(0)
        cv2.destroyAllWindows()

    return 匹配像素数 >= 最少像素数
