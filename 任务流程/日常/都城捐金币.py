"""C1. 把都城金币捐到都城（任务键 capital_donate）—— 骨架，必须实机校准后才运行。

流程：主页点都城入口 → OCR 确认都城页 → OCR 读都城金币余额，低于「捐献起点」
不捐 → 点 JSON 指定的捐献目标（正在升级的都城建筑）→ OCR 找「捐献」按钮 →
确认捐献弹窗 → 确认按钮附近必须匹配到都城金币图标、且无宝石图标/危险词才点 →
点「返回」回主世界（调度器随后再确认主世界主页）。

护栏：
- 资源/日常/都城.json calibrated 不是 true，或没有配置都城金币图标模板 → 拒绝运行。
- 只用都城金币：确认按钮区域必须匹配到都城金币图标；出现宝石图标或
  「宝石/购买/跳过/重置/加速」等文字一律拒绝点击。
- 任何一步页面未确认：已进入都城时标记页面不可信（安全待命），不乱点。
"""

from __future__ import annotations

import time
import re

from 任务流程.日常 import 日常公共
from 模块 import 镜头
from 模块.检测.都城识别 import 在都城

任务键 = "capital_donate"

默认参数 = {
    "calibrated": False,
    "点击后等待毫秒": 1500,
    # 主页上都城入口（800x600）；未校准时为占位。
    "都城入口": [0, 0],
    "都城页确认区域": [200, 0, 600, 80],
    "都城页关键词": ["都城", "部落都城"],
    "都城金币余额区域": [600, 0, 800, 60],
    # 正在升级、要捐献的都城建筑（地图上的点）。
    "捐献目标点": [0, 0],
    "捐献按钮区域": [200, 450, 600, 600],
    "捐献按钮关键词": ["捐献", "贡献"],
    "捐献弹窗确认区域": [200, 60, 600, 160],
    "捐献弹窗关键词": ["捐献", "贡献"],
    "确认捐献按钮区域": [250, 380, 550, 520],
    "确认捐献按钮关键词": ["捐献", "贡献", "确定"],
    # 资源/ 下的都城金币图标模板，例如 "日常/都城模板/都城金币.png"；为空则拒绝运行。
    "都城金币图标模板": "",
    "都城金币图标阈值": 0.80,
    # 捐献弹窗外的空白处（点它关闭弹窗）；[0, 0] 表示未配置。
    "关闭捐献弹窗点": [0, 0],
    "返回按钮区域": [0, 500, 200, 600],
    "返回按钮关键词": ["返回", "回家"],
}


def 有效都城坐标(点):
    return (
        isinstance(点, (list, tuple))
        and len(点) == 2
        and all(type(v) is int for v in 点)
        and tuple(点) != (0, 0)
        and 0 <= 点[0] < 800
        and 0 <= 点[1] < 600
    )


def 资源缺项(参数):
    if not 日常公共.已校准(参数):
        return "资源/日常/都城.json 尚未实机校准（calibrated=false）"
    if 参数.get("城区名称") and not 有效都城坐标(参数.get("城区返回点")):
        return "城区返回点未校准"
    路径 = str(参数.get("都城金币图标模板") or "").strip()
    if not 路径 or 日常公共.读取图片(路径) is None:
        return "未配置或找不到都城金币图标模板"
    for 名称 in ("都城入口", "捐献目标点", "关闭捐献弹窗点"):
        if not 有效都城坐标(参数.get(名称)):
            return f"{名称}坐标未配置或无效"
    return ""


def 读取参数() -> dict:
    return 日常公共.加载日常参数("都城", 默认参数)


def 定位飞艇(图):
    模板 = 日常公共.读取图片("日常/都城模板/飞艇.png")
    命中 = 日常公共.匹配模板(
        图, 模板, (60, 180, 715, 565), 0.90, 缩放=(0.90, 1.0, 1.10)
    )
    if not 命中:
        开放 = 日常公共.读取图片("日常/都城模板/飞艇_开放.png")
        命中 = 日常公共.匹配模板(图, 开放, (65,180,715,565), .92, 缩放=(1.0,1.1,1.2,1.25,1.3,1.4,1.5))
    if not 命中:
        # 突袭还有次数时飞艇顶上多一个红角标盖住气球；村子缩到最远时整艘也小一圈（12/25 16:10 因此没打成）。
        剩 = 日常公共.读取图片("日常/都城模板/飞艇_剩次数.png")
        命中 = 日常公共.匹配模板(图, 剩, (60, 180, 715, 565), .86, 缩放=(.9, 1.0, 1.1, 1.2))
    return 命中[:2] if 命中 else None


class 都城导航(日常公共.日常面板任务基类):
    """C1/C2 共用：从主世界主页进入都城、从都城返回主世界。

    需要参数键：都城入口、都城页确认区域、都城页关键词、返回按钮区域、返回按钮关键词。
    """

    没进去 = ""        # 这次为什么没进都城；巡检账本如实记「没做成」，早报才看得到

    def 进入都城(self) -> str:
        """返回 "已进入" / "跳过"（未配置、护栏拒绝或点击未被接受，未离开主页）/ "失败"。"""
        图 = self.截图()
        x, y = self.参数["都城入口"]
        if (x, y) == (0, 0):
            self.日志("都城入口坐标未配置，跳过")
            return "跳过"
        if self.参数.get("匹配飞艇"):
            位置, 拖过 = 定位飞艇(图), []
            if not 位置:
                from 任务流程.日常.每日领取 import 拉到最远
                from 任务流程.日常.铸币坊 import 图标条展开, 收起箭头

                if 拉到最远(self.上下文, 图):
                    图 = self.截图()
                    位置 = 定位飞艇(图)
                箭头 = 收起箭头(图) if not 位置 and 图标条展开(图) else None
                if 箭头 and self.点击前护栏(图, 日常公共.扩展区域(箭头, 20, 15), "收起图标条"):
                    self.点击(*箭头, "收起图标条")
                    图 = self.截图()
                    位置 = 定位飞艇(图)
            if not 位置 and self.参数.get("搜寻飞艇拖动"):
                设备 = getattr(getattr(self.上下文, "鼠标", None), "_设备", None)
                滑动 = getattr(设备, "滑动", None)
                if callable(滑动):
                    原图, 待拖, 多推 = 图, list(self.参数.get("搜寻飞艇拖动") or ()), 2
                    while 待拖:
                        轨 = 待拖.pop(0)
                        if self.已停止() or not isinstance(轨, (list, tuple)) or len(轨) != 4:
                            continue
                        起, 止 = (int(轨[0]), int(轨[1])), (int(轨[2]), int(轨[3]))
                        try:
                            滑动(起, 止, 550)
                            拖过.append((起, 止))
                            self.上下文.脚本延时(1200)
                        except Exception:
                            break
                        拖前, 图 = 图, self.截图()
                        位置 = 定位飞艇(图)
                        if 位置:
                            break
                        # 飞艇在南边海岸：第一把往上拖还拖得动，就接着往上，拖到底再换方向（镜头偏得远时一把不够）。
                        if 多推 and 止[1] < 起[1] and 镜头.挪了多远(镜头.量平移(拖前, 图)) >= 镜头.算挪动:
                            多推 -= 1
                            待拖.insert(0, 轨)
            图 = self.截图()
            再看 = 定位飞艇(图) if 位置 else None
            # 飞艇一直在上下浮，两帧差几个像素是正常的；以前要求一模一样，12/22～12/23 四次都没进去。
            if not 再看 or max(abs(再看[0] - 位置[0]), abs(再看[1] - 位置[1])) > 8:
                self.没进去 = "两帧未确认都城飞艇" if 位置 else "拖动后也没看到都城飞艇"
                self.日志(self.没进去 + "，跳过")
                if 拖过:       # 没进去就把地图拖回原位，后面别的事还要看主页
                    def 拖一把(起点, 终点):
                        滑动(起点, 终点, 550)
                        self.上下文.脚本延时(1200)

                    镜头.拖回(原图, 拖过, self.截图, 拖一把)
                return "跳过"
            x, y = 再看
        if not self.点击前护栏(图, 日常公共.扩展区域((x, y), 40, 40), "都城入口"):
            return "跳过"
        if not self.点击(x, y, "进入都城"):
            return "跳过"
        if self._等到(self.都城页在) is None:
            self.日志("点了都城入口但未确认都城页，停止并保留画面")
            return "失败"
        self.已进入都城 = True
        return "已进入"

    def _等到(self, 是, 次数: int = 6):
        """飞进都城、城区有几秒云层过场（12/23 13:12 只看一眼就判失败，挂机停了手）；等到了返回那张图。"""
        for 次 in range(次数):
            if 次:
                if self.已停止():
                    break
                self.上下文.脚本延时(1000)
            图 = self.截图()
            if 是(图):
                return 图
        return None

    def 都城页在(self, 图) -> bool:
        return (
            self.区域有关键词(
                图, self.参数["都城页确认区域"], self.参数["都城页关键词"]
            )
            is not None
        )

    def _返回(self) -> bool:
        图 = self.截图()
        按钮 = self.区域有关键词(
            图, self.参数["返回按钮区域"], self.参数["返回按钮关键词"]
        )
        if (
            not 按钮
            or 按钮[0] not in ("返回", "回家", "回营", "回營")
            or 按钮[1] is None
        ):
            self.日志("没找到返回按钮，保留画面")
            return False
        if self.参数.get("匹配飞艇") and not self.都城页在(图):
            return False
        if not self.点击前护栏(图, 日常公共.扩展区域(按钮[1], 50, 22), "返回按钮"):
            return False
        if not self.点击(*按钮[1], "返回主世界"):
            return False
        self.已进入都城 = False
        return True


def 都城回家(上下文) -> bool:
    """不管停在城区还是都城地图，都点左下角回到主世界主页（待命、切世界前用）。"""
    导 = 都城导航.__new__(都城导航)
    导.上下文, 导.参数, 导.已进入都城 = 上下文, 读取参数(), True
    def 页面() -> str:
        return str(getattr(上下文.识别点击画面(强制=True), "页面", "") or "")

    def 在主页() -> bool:
        return 页面() == "主世界主页"

    点过 = False
    for _ in range(3):
        图 = 导.截图()
        if not 在都城(图):
            现 = 页面()
            if 现 == "主世界主页" or (现 not in ("", "未知") and not 点过):       # 到家了，或者本来就不在都城
                break
            图 = 导._等到(lambda 帧: 在都城(帧) or 在主页(), 5)      # 云层过场：等到又看见都城，或者已经到家
            if 图 is None or not 在都城(图):
                break
        按钮 = next((点 for 文, 点 in 导.OCR或空(图, (8, 480, 100, 592)) if 点 and 文 in ("地图", "地圖", "回营", "回營")), None)
        if 按钮 is None or not 导.点击前护栏(图, 日常公共.扩展区域(按钮, 45, 22), "离开都城") or not 导.点击(*按钮, "离开都城", 等待毫秒=3500):
            return False
        点过 = True
    return 在主页() or (点过 and 导._等到(lambda _图: 在主页(), 5) is not None)        # 最后一下点完也要等云层散


class 都城捐金币任务(都城导航):
    日志前缀 = "都城捐金币"

    def __init__(self, 上下文, 参数: dict | None = None):
        self.上下文 = 上下文
        self.数据库 = 上下文.数据库
        self.参数 = 参数 if 参数 is not None else 读取参数()
        self.已进入都城 = False
        self.已捐献 = False

    def _等待(self, 秒数, 原因):
        if not getattr(self, "托管检查", False):
            日常公共.请求等待(self.上下文, 秒数, 原因)

    def 可以运行(self) -> bool:
        原因 = 资源缺项(self.参数)
        if 原因:
            self.日志(f"{原因}，拒绝运行")
            self._等待(3600, 原因)
            return False
        记录 = 日常公共.今日记录(self.数据库, 任务键)
        if 记录.get("待复核") or 记录.get("今日捐献次数", 0):
            self.日志("今天已提交捐献，不重复点击")
            return False
        剩余 = 日常公共.冷却剩余秒(记录)
        if 剩余 > 0:
            self._等待(剩余, "都城捐献检查间隔")
            return False
        return True

    def _金币模板(self):
        路径 = str(self.参数.get("都城金币图标模板") or "").strip()
        return 日常公共.读取图片(路径) if 路径 else None

    def 执行(self) -> bool:
        if not self.可以运行():
            return True
        try:
            结果 = self._流程()
        except Exception as 异常:
            self.日志(f"异常：{异常}")
            结果 = False
        if self.已停止():
            # 停止后不再发任何点击，也不记完成，保留画面。
            return True
        if not 结果:
            # rc367：没捐成不是大事，自己回得到主页就过一小时再试，不让整个挂机停手。
            try:
                到家 = self.已进入都城 and 都城回家(self.上下文)
            except Exception as 异常:
                到家 = False
                self.日志(f"回主页时出错：{异常}")
            记录 = 日常公共.今日记录(self.数据库, 任务键)      # rc383：回不回得到家都歇一小时，免得恢复一次又来一次
            记录["下次检查时间"] = time.time() + 3600
            日常公共.写入任务记录(self.数据库, 任务键, 记录)
            self._等待(3600, "都城捐献没成，过一会儿再试")
            if 到家:
                self.日志("这次没捐成，已回到主页，一小时后再试")
                return True
            self.上下文.页面恢复失败 = True
            return False
        self.记录完成()
        return True

    # ------------------------------------------------------------ 流程
    def _流程(self) -> bool:
        """True=完成或安全跳过（且已回到都城外或从未进入）。"""
        进入 = self.进入都城()
        if 进入 != "已进入":
            return 进入 == "跳过"
        图 = self.截图()
        余额 = self._读余额(图)
        if 余额 is None and self._余额空着(图) and self._余额空着(self.截图()):
            余额 = 0
        起点 = int(getattr(self.上下文.设置, "都城金币捐献起点", 0) or 0)
        if 余额 is None:
            self.日志("都城金币余额读不出来，本轮不捐")
        elif 余额 <= 0 or 余额 < 起点:
            self.日志("手上没有都城金币，不用捐" if 余额 <= 0 else f"都城金币 {余额:,}，还不到设定的 {起点:,}，先不捐")
        else:
            if not self._捐献(余额):
                return False
        if self.参数.get("城区名称"):
            新图 = self.截图()
            if any(
                文 == self.参数["城区名称"]
                for 文, _ in self.OCR或空(新图, (200, 0, 600, 80))
            ):
                if not self.安全关闭(
                    self.参数["城区返回点"],
                    (200, 0, 600, 80),
                    [self.参数["城区名称"]],
                    "返回都城",
                ) or self._等到(self.都城页在) is None:      # 从城区出来也有几秒云层
                    return False
        return self._返回()

    def _读余额(self, 图) -> int | None:
        if self.参数.get("核对余额图标"):
            模板 = 日常公共.读取图片("日常/都城模板/余额图标.png")
            if not 日常公共.匹配模板(图, 模板, (680, 0, 800, 68), 0.70):      # 都城地图 0.92 以上，城区里 0.79
                return None
        数字 = [
            int(文.replace(",", ""))
            for 文, _ in self.OCR或空(图, self.参数["都城金币余额区域"])
            if re.fullmatch(r"(?:[0-9]{1,6}|[0-9]{1,3},[0-9]{3})", 文)
        ]
        return 数字[0] if len(数字) == 1 else None

    def _余额空着(self, 图) -> bool:
        """一个都城金币都没有时，右上只剩图标、不写 0（rc359 还当成「读不出来」）。"""
        if not self.参数.get("升级列表入口"):
            return False
        模板 = 日常公共.读取图片("日常/都城模板/余额图标.png")
        return bool(日常公共.匹配模板(图, 模板, (680, 0, 800, 68), 0.70)) and not any(
            re.search(r"\d", 文) for 文, _ in self.OCR或空(图, self.参数["都城金币余额区域"]))

    def _捐献(self, 余额: int) -> bool:
        """False 仅表示页面不可信。"""
        x, y = self.参数["捐献目标点"]
        if (x, y) == (0, 0):
            self.日志("捐献目标点未配置，不捐")
            return True
        图 = self.截图()
        城区 = self.参数.get("城区名称")
        if 城区:
            地点 = [
                点
                for 文, 点 in self.OCR或空(图, (100, 100, 710, 520))
                if 文 == 城区 and 点
            ]
            if len(地点) != 1 or not self.点击前护栏(
                图, 日常公共.扩展区域(地点[0], 50, 22), "城区"
            ):
                return True
            if not self.点击(*地点[0], "进入指定城区"):
                return False
            图 = self._等到(lambda 图: any(文 == 城区 for 文, _ in self.OCR或空(图, (200, 0, 600, 80))))
            if 图 is None:
                self.日志(f"点了「{城区}」，等了几秒还没进去")
                return False
        列表入口 = self.参数.get("升级列表入口")
        if 有效都城坐标(列表入口):
            if not self.点击前护栏(图, 日常公共.扩展区域(tuple(列表入口), 45, 20), "城区升级列表"):
                return True
            if not self.点击(int(列表入口[0]), int(列表入口[1]), "打开城区升级列表"):
                return True
            图 = self.截图()
            # 优先点「升级中：」下方第一项，其次点「其他升级：」下方第一项，保证建筑完工后依然自动切下一项。
            列表项 = self.OCR或空(图, (280, 90, 520, 470))
            锚点y = [
                点[1]
                for 文, 点 in 列表项
                if 点 and ("升级中" in 文 or "升級中" in 文)
            ] or [
                点[1]
                for 文, 点 in 列表项
                if 点 and ("其他升级" in 文 or "其他升級" in 文)
            ]
            if 锚点y:
                基y = min(锚点y)
                条目 = [
                    点
                    for 文, 点 in 列表项
                    if 点
                    and 基y + 15 <= 点[1] <= 基y + 65
                    and 点[0] <= 410
                    and not any(k in 文 for k in ("升级中", "其他升级", "升級中", "其他升級"))
                ]
                if 条目:
                    x, y = int(round(条目[0][0])), int(round(条目[0][1]))
        if not self.点击前护栏(图, 日常公共.扩展区域((x, y), 40, 40), "捐献目标"):
            return True
        if not self.点击(x, y, "选中捐献目标"):
            return True
        图 = self.截图()
        按钮 = self.区域有关键词(
            图, self.参数["捐献按钮区域"], self.参数["捐献按钮关键词"]
        )
        if 按钮 is None or 按钮[1] is None:
            self.日志("没找到捐献按钮（目标可能未在升级），不捐")
            return True
        if 日常公共.含危险词(按钮[0]) or not self.点击前护栏(
            图, 日常公共.扩展区域(按钮[1], 60, 22), "捐献按钮"
        ):
            return True
        if not self.点击(*按钮[1], "打开捐献弹窗"):
            return True
        图 = self.截图()
        if not self.区域有关键词(
            图, self.参数["捐献弹窗确认区域"], self.参数["捐献弹窗关键词"]
        ):
            self.日志("未确认捐献弹窗，停止并保留画面")
            return False
        确认区 = tuple(self.参数["确认捐献按钮区域"])
        确认 = self.区域有关键词(图, 确认区, self.参数["确认捐献按钮关键词"])
        if (
            not 确认
            or 确认[0] not in ("捐献", "贡献", "确定", "确认")
            or 确认[1] is None
        ):
            self.日志("捐献弹窗里没找到确认按钮，不捐")
            return self._关闭弹窗()
        if (
            日常公共.匹配模板(
                图,
                self._金币模板(),
                确认区,
                float(self.参数["都城金币图标阈值"]),
                缩放=(0.8, 1.0, 1.2),
            )
            is None
        ):
            self.日志("确认按钮附近没有都城金币图标，无法确认只用都城金币，拒绝点击")
            return self._关闭弹窗()
        if 日常公共.含危险词(确认[0]) or not self.点击前护栏(图, 确认区, "确认捐献"):
            return self._关闭弹窗()
        if not self.点击(*确认[1], "确认捐献", 等待毫秒=2500, 已确认=True):
            return self._关闭弹窗()
        记录 = 日常公共.今日记录(self.数据库, 任务键)
        记录.update(待复核=True, 捐前余额=余额)
        日常公共.写入任务记录(self.数据库, 任务键, 记录)
        if self.已停止():
            return True
        新图 = self.截图()
        新余额 = self._读余额(新图)
        if 新余额 is None and self._余额空着(新图):
            新余额 = 0
        if 新余额 is None or 新余额 >= 余额:
            self.日志("已提交但未确认余额下降，今天不再重复捐献")
            return True
        if 新余额 > 0 and self._读余额(self.截图()) != 新余额:
            self.日志("已提交但未确认余额下降，今天不再重复捐献")
            return True
        self.已捐献 = True
        # 核实了就记上：以前等回到主页才记，回家路上出岔子，一小时后又飞进来一趟（rc382）。
        记录.update(待复核=False, 本次捐献=余额 - 新余额, 今日捐献次数=int(记录.get("今日捐献次数", 0)) + 1)
        日常公共.写入任务记录(self.数据库, 任务键, 记录)
        self.日志(f"已核实捐献都城金币 {余额 - 新余额}")
        return True

    def _关闭弹窗(self) -> bool:
        """放弃捐献：点 JSON 指定的弹窗外空白处；未配置时视为页面不可信。"""
        self.日志("放弃本次捐献")
        x, y = self.参数.get("关闭捐献弹窗点", [0, 0])
        if (x, y) == (0, 0):
            self.日志("未配置关闭捐献弹窗点，保留画面")
            return False
        return self.安全关闭(
            (x, y),
            self.参数["捐献弹窗确认区域"],
            self.参数["捐献弹窗关键词"],
            "关闭捐献弹窗",
            已确认=True,
        )

    def 记录完成(self) -> None:
        间隔 = (
            max(30, int(getattr(self.上下文.设置, "都城捐献检查间隔分钟", 360) or 360))
            * 60
        )
        记录 = 日常公共.今日记录(self.数据库, 任务键)
        记录["下次检查时间"] = time.time() + 间隔
        日常公共.写入任务记录(self.数据库, 任务键, 记录)
        self._等待(间隔, "都城捐献检查间隔")
