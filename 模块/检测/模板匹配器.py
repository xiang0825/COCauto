# 模板匹配器.py
from 工具包.异常记录 import 记录当前异常
import os
import sys

import cv2
from pathlib import Path
import numpy as np
import threading
import hashlib
from collections import OrderedDict
from typing import Tuple, Optional, Union


_匹配线程 = threading.local()


def _像素键(图):
    return 图.shape, 图.dtype.str, hashlib.sha256(memoryview(np.ascontiguousarray(图))).digest()


def _匹配极值(底图, 模板, 算法, 底图键):
    """缓存单个模板的相关系数极值，不缓存成败。阈值、框位置和输入护栏每次重新计算。"""
    if not isinstance(模板, np.ndarray) or not isinstance(底图, np.ndarray):
        return cv2.minMaxLoc(cv2.matchTemplate(底图, 模板, 算法))
    缓存 = getattr(_匹配线程, "极值", None)
    if 缓存 is None:
        缓存 = _匹配线程.极值 = OrderedDict()
    if not 底图键:
        底图键.append(_像素键(底图))
    键 = (底图键[0], _像素键(模板), 算法)
    if 键 in 缓存:
        缓存.move_to_end(键)
        return 缓存[键]
    值 = cv2.minMaxLoc(cv2.matchTemplate(底图, 模板, 算法))
    缓存[键] = 值
    if len(缓存) > 256:
        缓存.popitem(last=False)
    return 值


def 配置OpenCV线程上限(默认线程数: int = 2) -> int | None:
    """限制 OpenCV 线程池规模，避免 macOS 多核高频唤醒与高耗电。

    可通过环境变量 ``COCAUTO_CV2_THREADS`` 覆盖默认上限（非负整数）。
    """
    环境变量 = os.environ.get("COCAUTO_CV2_THREADS", "").strip()
    目标线程数 = int(默认线程数)
    if 环境变量:
        try:
            解析值 = int(环境变量)
            if 解析值 >= 0:
                目标线程数 = 解析值
        except ValueError:
            pass
    try:
        cv2.setNumThreads(目标线程数)
        return 目标线程数
    except Exception:
        记录当前异常()
        return None


配置OpenCV线程上限()


class 模板匹配引擎:
    """带缓存的线程安全模板匹配引擎（单例模式）"""
    _单例实例 = None
    _单例锁 = threading.Lock()
    _已初始化 = False

    def __new__(cls, *args, **kwargs):
        with cls._单例锁:
            if not cls._单例实例:
                cls._单例实例 = super().__new__(cls)
        return cls._单例实例

    def 获取资源目录(self):
        """返回包含 ``img`` 的资源根目录。

        PyInstaller 的 onedir 包、旧版启动器和源码运行时对当前工作目录
        的假设并不一致。过去只读取 ``sys._MEIPASS``，在旧包或被其他
        启动器导入时会退回到 ``cwd/img``，最终在线程初始化阶段直接退出。
        这里按稳定性排序尝试打包解包目录、EXE 旁的 ``_internal`` 和源码
        根目录；绝不把当前工作目录当成资源根目录。
        """
        候选目录 = []

        def 加入(目录):
            if not 目录:
                return
            目录 = Path(目录).resolve()
            if 目录 not in 候选目录:
                候选目录.append(目录)

        # PyInstaller 运行时优先使用它提供的解包目录。
        加入(getattr(sys, "_MEIPASS", None))

        # onedir 运行时如果 _MEIPASS 不可用，资源通常在 EXE 旁的
        # _internal；同时兼容用户把完整 img 目录放在 EXE 同级的发布包。
        if getattr(sys, "frozen", False):
            程序目录 = Path(sys.executable).resolve().parent
            加入(程序目录 / "_internal")
            加入(程序目录)

        # 源码运行时使用本模块所在项目根目录，不依赖 cwd。
        加入(Path(__file__).resolve().parents[2])

        for 目录 in 候选目录:
            if (目录 / "img").is_dir():
                return 目录

        # 保留一个确定且可诊断的结果；调用方会在初始化时给出完整候选路径。
        return 候选目录[0] if 候选目录 else Path(__file__).resolve().parents[2]

    def __init__(self, 最大缓存数=50, 图片库路径: Union[str, Path] = None):
        """初始化模板匹配引擎

        参数：
            最大缓存数: 最大缓存的模板数量（默认50）
            图片库路径: 模板图片的根目录（默认使用当前目录/img）
        """
        if self.__class__._已初始化:
            return

        # 初始化路径配置
        资源目录 = self.获取资源目录()
        self.图片库路径 = Path(图片库路径) if 图片库路径 else 资源目录 / "img"

        if not self.图片库路径.is_dir():
            raise ValueError(
                f"图片库路径不存在：{self.图片库路径}；"
                "请确认发布包包含 _internal\\img（或 EXE 同级 img），"
                "或使用完整源码目录运行。"
            )

        # 初始化缓存系统
        self.模板缓存 = OrderedDict()
        self.缓存锁 = threading.RLock()
        self.最大缓存数 = 最大缓存数

        # 线程计数器
        self.线程计数器 = 0
        self.计数器锁 = threading.Lock()

        self.__class__._已初始化 = True

    def _安全加载模板(self, 模板相对路径: str) -> Optional[np.ndarray]:
        """带LRU缓存的模板加载方法"""
        完整路径 = self.图片库路径 / 模板相对路径.strip()
        路径键 = str(完整路径)

        # 优先命中内存缓存，避免热路径反复触发文件系统 stat()。
        with self.缓存锁:
            if 路径键 in self.模板缓存:
                self.模板缓存.move_to_end(路径键)
                return self.模板缓存[路径键]

        # 检查文件是否存在
        if not 完整路径.exists():
            return None

        # 缓存未命中时加载
        try:
            # 从可能包含中文的路径读取文件
            文件数据 = np.fromfile(完整路径, dtype=np.uint8)
            模板图像 = cv2.imdecode(文件数据, cv2.IMREAD_COLOR)
            if 模板图像 is None:
                return None
        except Exception as 异常:
            print(f"加载模板失败：{完整路径}，错误：{异常}")
            return None

        # 更新缓存
        with self.缓存锁:
            self.模板缓存[str(完整路径)] = 模板图像
            if len(self.模板缓存) > self.最大缓存数:
                # 移除最久未使用的模板
                self.模板缓存.popitem(last=False)

        return 模板图像

    def 执行匹配(self, 底图: np.ndarray, 模板路径: Union[str, list], 相似度阈值=0.8, 匹配算法=cv2.TM_CCOEFF_NORMED, 调试模式=False) -> Tuple[bool, Tuple[int, int], Optional[np.ndarray]]:
        """执行模板匹配操作

        参数：
            底图: 要搜索的底图（BGR格式）
            模板路径: 模板路径（支持用|分隔多个路径）
            相似度阈值: 匹配阈值（0-1）
            匹配算法: OpenCV模板匹配算法
            调试模式: 是否生成调试图像

        返回：
            (是否匹配, 中心坐标, 调试图像)
        """
        # 更新线程计数器
        with self.计数器锁:
            self.线程计数器 += 1
            当前线程号 = self.线程计数器

        # 处理多模板路径
        if isinstance(模板路径, str):
            模板路径列表 = 模板路径.split('|')
        else:
            模板路径列表 = 模板路径

        调试图像 = 底图.copy() if 调试模式 else None
        匹配结果 = (False, (0, 0))

        底图键 = []
        for 相对路径 in 模板路径列表:
            # 加载模板图像
            模板 = self._安全加载模板(相对路径)
            if 模板 is None:
                continue

            # 校验模板尺寸
            模板高, 模板宽 = 模板.shape[:2]
            if 模板高 > 底图.shape[0] or 模板宽 > 底图.shape[1]:
                if 调试模式:
                    print(f"→ 线程 {当前线程号} 模板尺寸过大：{相对路径}")
                continue

            # 执行模板匹配
            try:
                min_val, max_val, min_loc, max_loc = _匹配极值(底图, 模板, 匹配算法, 底图键)

                # 根据算法类型判断匹配结果
                if 匹配算法 in [cv2.TM_SQDIFF, cv2.TM_SQDIFF_NORMED]:
                    最佳值, 最佳位置 = min_val, min_loc
                    是否匹配 = 最佳值 <= 相似度阈值
                else:
                    最佳值, 最佳位置 = max_val, max_loc
                    是否匹配 = 最佳值 >= 相似度阈值

                # 调试绘图
                if 调试模式 and 调试图像 is not None:
                    颜色 = (0, 255, 0) if 是否匹配 else (0, 0, 255)
                    cv2.rectangle(
                        调试图像,
                        最佳位置,
                        (最佳位置[0] + 模板宽, 最佳位置[1] + 模板高),
                        颜色,
                        2
                    )
                    cv2.putText(
                        调试图像,
                        f"{相对路径} {最佳值:.2f}",
                        (最佳位置[0], 最佳位置[1] - 10),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.5,
                        颜色,
                        1
                    )

                if 是否匹配:
                    中心点 = (最佳位置[0] + 模板宽 // 2, 最佳位置[1] + 模板高 // 2)
                    匹配结果 = (True, 中心点)
                    break

            except Exception as 异常:
                if 调试模式:
                    print(f"→ 线程 {当前线程号} 匹配出错：{str(异常)}")
                continue

        # 返回结果
        if 调试模式:
            return (*匹配结果, 调试图像)
        return (*匹配结果, None)

    def 执行最佳匹配(
        self,
        底图: np.ndarray,
        模板路径: Union[str, list],
        匹配算法=cv2.TM_CCOEFF_NORMED,
    ) -> Tuple[float, Tuple[int, int], Optional[str]]:
        """返回多个模板中的最佳分数、中心坐标和模板路径。

        ``执行匹配`` 为兼容旧任务仍然只返回是否命中；世界识别需要知道
        两套资源图标的相对分数，才能拒绝“两个世界都很像”的误判，因此
        增加这个只读评分接口。它不改变旧接口的阈值和返回值，也不在识别
        失败时抛出异常。
        """
        if not isinstance(底图, np.ndarray) or 底图.ndim < 2 or 底图.size == 0:
            return 0.0, (0, 0), None

        if isinstance(模板路径, str):
            模板路径列表 = 模板路径.split("|")
        else:
            模板路径列表 = 模板路径

        最佳值 = float("-inf")
        最佳位置 = (0, 0)
        最佳路径 = None

        底图键 = []
        for 相对路径 in 模板路径列表:
            模板 = self._安全加载模板(相对路径)
            if 模板 is None:
                continue

            模板高, 模板宽 = 模板.shape[:2]
            if 模板高 > 底图.shape[0] or 模板宽 > 底图.shape[1]:
                continue

            try:
                min_val, max_val, min_loc, max_loc = _匹配极值(底图, 模板, 匹配算法, 底图键)
                if 匹配算法 in (cv2.TM_SQDIFF, cv2.TM_SQDIFF_NORMED):
                    当前值 = 1.0 - float(min_val)
                    当前位置 = min_loc
                else:
                    当前值 = float(max_val)
                    当前位置 = max_loc

                if 当前值 > 最佳值:
                    最佳值 = 当前值
                    最佳位置 = 当前位置
                    最佳路径 = 相对路径
            except Exception:
                记录当前异常()
                continue

        if 最佳路径 is None:
            return 0.0, (0, 0), None

        模板 = self._安全加载模板(最佳路径)
        if 模板 is None:
            return 0.0, (0, 0), None
        中心点 = (
            最佳位置[0] + 模板.shape[1] // 2,
            最佳位置[1] + 模板.shape[0] // 2,
        )
        return max(0.0, min(1.0, 最佳值)), 中心点, 最佳路径

    def 执行多尺度最佳匹配(
        self,
        底图: np.ndarray,
        模板路径: Union[str, list],
        尺度列表=None,
        包含原尺度: bool = True,
    ) -> Tuple[float, Tuple[int, int], Optional[str], Tuple[float, float]]:
        """在原尺度和按设备几何推导的 (sx, sy) 尺度上寻找最佳匹配。

        返回 (分数, 中心坐标, 模板路径, (sx, sy))。``尺度列表`` 为 None 时
        使用 :func:`模块.画面几何.模板尺度候选`；800×600 参考尺寸或未知尺寸
        的候选为空，此时结果与 ``执行最佳匹配`` 完全一致。只读、不抛异常。
        """
        if not isinstance(底图, np.ndarray) or 底图.ndim < 2 or 底图.size == 0:
            return 0.0, (0, 0), None, (1.0, 1.0)
        if 尺度列表 is None:
            from 模块.画面几何 import 模板尺度候选
            尺度列表 = 模板尺度候选()
        尺度序列: list = [(1.0, 1.0)] if 包含原尺度 else []
        for 尺度 in 尺度列表 or ():
            try:
                sx, sy = float(尺度[0]), float(尺度[1])
            except (TypeError, ValueError, IndexError):
                continue
            if sx > 0 and sy > 0 and (sx, sy) not in 尺度序列:
                尺度序列.append((sx, sy))

        if isinstance(模板路径, str):
            模板路径列表 = 模板路径.split("|")
        else:
            模板路径列表 = list(模板路径)

        最佳 = (float("-inf"), (0, 0), None, (1.0, 1.0))
        底图键 = []
        for 相对路径 in 模板路径列表:
            模板 = self._安全加载模板(相对路径)
            if 模板 is None:
                continue
            原高, 原宽 = 模板.shape[:2]
            for sx, sy in 尺度序列:
                宽 = max(3, int(round(原宽 * sx)))
                高 = max(3, int(round(原高 * sy)))
                if 高 > 底图.shape[0] or 宽 > 底图.shape[1]:
                    continue
                try:
                    if (宽, 高) == (原宽, 原高):
                        缩放模板 = 模板
                    else:
                        插值 = cv2.INTER_AREA if 宽 * 高 < 原宽 * 原高 else cv2.INTER_CUBIC
                        缩放模板 = cv2.resize(模板, (宽, 高), interpolation=插值)
                    _, 当前值, _, 位置 = _匹配极值(底图, 缩放模板, cv2.TM_CCOEFF_NORMED, 底图键)
                except Exception:
                    记录当前异常()
                    continue
                当前值 = float(当前值)
                if 当前值 > 最佳[0]:
                    中心 = (int(位置[0]) + 宽 // 2, int(位置[1]) + 高 // 2)
                    最佳 = (当前值, 中心, 相对路径, (sx, sy))
        if 最佳[2] is None:
            return 0.0, (0, 0), None, (1.0, 1.0)
        return max(0.0, min(1.0, 最佳[0])), 最佳[1], 最佳[2], 最佳[3]

    def 执行原尺度优先匹配(
        self,
        底图: np.ndarray,
        模板路径: Union[str, list],
        相似度阈值: float,
        尺度列表=None,
    ):
        """先按原尺度匹配；原尺度未达阈值时才尝试几何尺度（阈值不变）。

        返回 (是否命中, 分数, 中心, 模板路径, (sx, sy), 命中框)。命中框为
        (左, 上, 右, 下)，供调用方检查与 HUD 排除区是否重叠。未命中时
        分数为两轮中的最高分，中心/命中框为 (0, 0)/None。
        """
        原分数, 原中心, 原路径 = self.执行最佳匹配(底图, 模板路径)
        原分数 = float(原分数)
        if 原路径 is not None and 原分数 >= float(相似度阈值):
            模板 = self._安全加载模板(原路径)
            高, 宽 = (模板.shape[:2] if 模板 is not None else (0, 0))
            框 = (
                int(原中心[0]) - 宽 // 2, int(原中心[1]) - 高 // 2,
                int(原中心[0]) - 宽 // 2 + 宽, int(原中心[1]) - 高 // 2 + 高,
            )
            return True, 原分数, 原中心, 原路径, (1.0, 1.0), 框
        分数, 中心, 路径, 尺度 = self.执行多尺度最佳匹配(
            底图, 模板路径, 尺度列表=尺度列表, 包含原尺度=False
        )
        分数 = float(分数)
        if 路径 is None or 分数 < float(相似度阈值):
            return False, max(原分数, 分数), (0, 0), None, (1.0, 1.0), None
        模板 = self._安全加载模板(路径)
        高, 宽 = 模板.shape[:2] if 模板 is not None else (0, 0)
        宽 = max(3, int(round(宽 * 尺度[0])))
        高 = max(3, int(round(高 * 尺度[1])))
        框 = (
            int(中心[0]) - 宽 // 2, int(中心[1]) - 高 // 2,
            int(中心[0]) - 宽 // 2 + 宽, int(中心[1]) - 高 // 2 + 高,
        )
        return True, 分数, 中心, 路径, 尺度, 框


# 使用示例
if __name__ == "__main__":
    # 初始化引擎（图片库路径根据实际情况修改）
    引擎 = 模板匹配引擎(图片库路径=str(Path(__file__).resolve().parents[2] / "img"))

    # 验证单例
    实例1 = 模板匹配引擎()
    实例2 = 模板匹配引擎()
    print(f"单例验证：{id(实例1) == id(实例2)}")

    # 模拟多线程测试

    def 测试任务(线程名称):
        底图 = cv2.imread(r"D:\yolo\coc\images\69906343.bmp")
        结果 = 引擎.执行匹配(
            底图=底图,
            模板路径="下兵界面兵种状态/未选中/弓箭女王.bmp",
            调试模式=True
        )
        print(11)
        if 结果[0]:
            cv2.imwrite(f"{线程名称}1.jpg", 结果[2])

    # 创建测试线程
    线程列表 = []
    for i in range(3):
        线程 = threading.Thread(target=测试任务, args=(f"线程{i + 1}",))
        线程列表.append(线程)
        线程.start()

    # 等待所有线程完成
    for 线程 in 线程列表:
        线程.join()
