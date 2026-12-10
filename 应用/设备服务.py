"""模拟器 ADB 连接服务：扫描、连接、保存与测试截图。

这些操作都会执行 adb 子进程，耗时不定；界面必须在后台线程调用。
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from 核心.ADB屏幕 import 检查分辨率比例告警
from 模块.ADB设备操作类 import ADB设备操作类, ADB错误

_LOGGER = logging.getLogger(__name__)

默认游戏包名 = "com.supercell.clashofclans"
_本机地址 = re.compile(r"(?:127\.0\.0\.1|localhost):(\d{1,5})")


@dataclass(frozen=True)
class 连接表单:
    adb路径: str
    自动检测路径: bool
    设备序列号: str
    已确认模拟器: bool
    允许实体设备: bool = False
    自动调整16比9分辨率: bool = True


@dataclass(frozen=True)
class 扫描结果:
    adb路径: str
    设备: tuple  # tuple[ADB设备信息, ...]


class 设备服务:
    def __init__(self, 数据库):
        self.数据库 = 数据库

    def 读取表单(self, 机器人ID: str) -> 连接表单:
        设置 = self.数据库.获取机器人设置(机器人ID)
        return 连接表单(
            adb路径=设置.ADB路径 or "",
            自动检测路径=bool(getattr(设置, "ADB自动检测路径", True)),
            设备序列号=设置.ADB设备序列号 or "",
            已确认模拟器=bool(设置.ADB已确认模拟器),
            允许实体设备=bool(getattr(设置, "ADB允许实体设备", False)),
            自动调整16比9分辨率=bool(getattr(设置, "ADB自动调整16比9分辨率", True)),
        )

    @staticmethod
    def 检测ADB路径(允许实体设备: bool = False) -> str:
        return ADB设备操作类.解析ADB路径("", 自动检测=True, 允许实体设备=允许实体设备)

    @staticmethod
    def 扫描(
        adb路径: str,
        自动检测: bool,
        已保存序列号: str = "",
        *,
        允许实体设备: bool = False,
    ) -> 扫描结果:
        已解析 = ADB设备操作类.解析ADB路径(adb路径, 自动检测=自动检测, 允许实体设备=允许实体设备)
        序列号 = 已保存序列号.strip()
        匹配 = _本机地址.fullmatch(序列号)
        允许重连本机 = bool(匹配 and 1 <= int(匹配.group(1)) <= 65535)
        允许重连局域网 = bool(允许实体设备 and ADB设备操作类._是局域网网络地址(序列号))
        if 允许重连本机 or 允许重连局域网:
            # 独立 ADB server 不继承默认 server 中的连接缓存；
            # 默认仅恢复已保存的 localhost serial，允许实体设备时兼容局域网 host:port。
            try:
                ADB设备操作类.连接网络设备(已解析, 序列号, 自动检测路径=False)
            except ADB错误:
                pass
        设备 = ADB设备操作类.扫描设备(已解析, 自动检测路径=False)
        return 扫描结果(已解析, tuple(设备))

    @staticmethod
    def 连接网络地址(
        adb路径: str,
        自动检测: bool,
        地址: str,
        *,
        允许实体设备: bool = False,
    ) -> tuple[str, str]:
        地址 = str(地址 or "").strip()
        if not 地址:
            raise ADB错误("请填写 host:port 地址")
        已解析 = ADB设备操作类.解析ADB路径(adb路径, 自动检测=自动检测, 允许实体设备=允许实体设备)
        return 已解析, ADB设备操作类.连接网络设备(已解析, 地址, 自动检测路径=False)

    def _已确认设备(self, 机器人ID: str | None, 表单: 连接表单) -> ADB设备操作类:
        if not 表单.设备序列号.strip():
            raise ADB错误("请先扫描并选择设备。")
        if not (表单.已确认模拟器 or 表单.允许实体设备):
            raise ADB错误("请确认目标是 Android 模拟器，不是实体手机。")
        设备 = ADB设备操作类(
            表单.adb路径.strip(), 表单.设备序列号.strip(),
            自动检测路径=表单.自动检测路径,
            允许实体设备=表单.允许实体设备,
        )
        # 多显示模拟器需要 CoC 包名才能选中真实游戏层，测试截图与正式运行一致。
        包名 = 默认游戏包名
        if 机器人ID:
            设置 = self.数据库.获取机器人设置(机器人ID)
            包名 = getattr(设置, "部落冲突包名", None) or 默认游戏包名
        设备.设置目标包名(包名)
        设备.确认在线()
        return 设备

    def 保存(self, 机器人ID: str, 表单: 连接表单) -> str:
        """保存连接配置，返回最终使用的 ADB 路径。"""
        if not 机器人ID:
            raise ValueError("请先选择机器人")
        adb路径 = 表单.adb路径.strip()
        序列号 = 表单.设备序列号.strip()
        if 表单.已确认模拟器 and not 序列号:
            raise ADB错误("请先扫描并选择设备。")
        if (表单.已确认模拟器 or 表单.允许实体设备) and 序列号:
            adb路径 = ADB设备操作类.解析ADB路径(
                adb路径,
                自动检测=表单.自动检测路径,
                允许实体设备=表单.允许实体设备,
            )
        设置 = self.数据库.获取机器人设置(机器人ID)
        设置.ADB路径 = adb路径
        设置.ADB自动检测路径 = 表单.自动检测路径
        设置.ADB设备序列号 = 序列号
        设置.ADB已确认模拟器 = bool(表单.已确认模拟器 and 设置.ADB设备序列号)
        设置.ADB允许实体设备 = bool(表单.允许实体设备)
        设置.ADB自动调整16比9分辨率 = bool(表单.自动调整16比9分辨率)
        self.数据库.保存机器人设置(机器人ID, 设置)
        return adb路径

    def 恢复手机分辨率(
        self,
        机器人ID: str | None,
        表单: 连接表单 | None = None,
    ) -> str:
        """一键执行 wm size reset 与 wm density reset，恢复手机默认分辨率。"""
        目标表单 = 表单 if 表单 is not None else (
            self.读取表单(机器人ID) if 机器人ID else None
        )
        if 目标表单 is None:
            raise ADB错误("缺少设备连接配置。")
        if not 目标表单.允许实体设备:
            # 模拟器流程保持不变：关闭实体手机开关时绝不向模拟器发送 wm 命令。
            raise ADB错误("仅在开启“允许连接实体 Android 手机”后才可恢复手机分辨率。")
        设备 = self._已确认设备(机器人ID, 目标表单)
        设备._验证目标()
        if not 设备._是实体设备连接():
            raise ADB错误("当前目标不是实体 Android 手机，已跳过 wm size/density 重置。")
        设备.恢复原始分辨率(强制重置=True)
        return f"已恢复 {目标表单.设备序列号.strip()} 默认分辨率与 DPI。"

    def 测试截图(self, 机器人ID: str | None, 表单: 连接表单):
        """返回 BGR 图像（numpy 数组）。"""
        设备 = self._已确认设备(机器人ID, 表单)
        图像 = 设备.获取屏幕图像cv(0, 0, 2000, 2000)
        shape = getattr(图像, "shape", None)
        if isinstance(shape, (tuple, list)) and len(shape) >= 2:
            告警 = 检查分辨率比例告警(shape[1], shape[0])
            if 告警:
                _LOGGER.warning(告警)
        return 图像


# ---------------------------------------------------------------- 一键检测
def _游戏包名(数据库, 机器人ID: str | None) -> str:
    if not 机器人ID:
        return 默认游戏包名
    设置 = 数据库.获取机器人设置(机器人ID)
    return getattr(设置, "部落冲突包名", None) or 默认游戏包名


def 一键检测(数据库, 机器人ID: str | None, 进度=None):
    """MAA 式检测：返回 模块.模拟器探测.检测结果。"""
    from 模块.模拟器探测 import 检测

    已保存路径 = ""
    允许实体设备 = False
    if 机器人ID:
        设置 = 数据库.获取机器人设置(机器人ID)
        已保存路径 = 设置.ADB路径 or ""
        允许实体设备 = bool(getattr(设置, "ADB允许实体设备", False))
    return 检测(
        _游戏包名(数据库, 机器人ID),
        已保存路径,
        进度=进度,
        包含实体设备=允许实体设备,
    )


def 使用检测结果(
    数据库,
    机器人ID: str,
    adb路径: str,
    序列号: str,
    *,
    是实体手机: bool = False,
) -> None:
    """保存检测到的设备。模拟器直接视为已确认；实体手机保持显式授权标记。"""
    设置 = 数据库.获取机器人设置(机器人ID)
    设置.ADB路径 = adb路径
    设置.ADB设备序列号 = 序列号
    if 是实体手机:
        设置.ADB允许实体设备 = True
        设置.ADB已确认模拟器 = False
    else:
        设置.ADB已确认模拟器 = True
    数据库.保存机器人设置(机器人ID, 设置)


def 设置自动检测(数据库, 机器人ID: str, 开启: bool) -> None:
    设置 = 数据库.获取机器人设置(机器人ID)
    设置.ADB自动检测路径 = bool(开启)
    数据库.保存机器人设置(机器人ID, 设置)


def 设置允许实体设备(数据库, 机器人ID: str, 开启: bool) -> None:
    设置 = 数据库.获取机器人设置(机器人ID)
    设置.ADB允许实体设备 = bool(开启)
    数据库.保存机器人设置(机器人ID, 设置)


def 设置自动调整16比9(数据库, 机器人ID: str, 开启: bool) -> None:
    设置 = 数据库.获取机器人设置(机器人ID)
    设置.ADB自动调整16比9分辨率 = bool(开启)
    数据库.保存机器人设置(机器人ID, 设置)


def 重启ADB(adb路径: str, *, 允许实体设备: bool = False) -> str:
    from 模块.模拟器探测 import 重启ADB服务

    if not adb路径:
        adb路径 = ADB设备操作类.解析ADB路径("", 自动检测=True, 允许实体设备=允许实体设备)
    return 重启ADB服务(adb路径)
