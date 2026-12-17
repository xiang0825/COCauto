"""打包版自检：在 EXE 内部逐项跑通关键能力，结果写入报告文件。

用法：部落冲突.exe --自检 [报告路径]
只读检查：不点击游戏、不修改设置；检测模拟器时会执行 adb connect。
"""
from __future__ import annotations

import os
import sys
import time
import traceback


def 运行自检(报告路径: str) -> int:
    行: list[str] = []
    失败 = 0

    def 记(名称, 函数):
        nonlocal 失败
        开始 = time.time()
        try:
            结果 = 函数()
            行.append(f"[通过] {名称}（{time.time() - 开始:.1f}s）{('：' + str(结果)) if 结果 is not None else ''}")
            return 结果
        except Exception as 异常:
            失败 += 1
            行.append(f"[失败] {名称}：{type(异常).__name__}: {异常}")
            行.append("".join(traceback.format_exc()).rstrip())
            return None

    行.append(f"自检开始 {time.strftime('%Y-%m-%d %H:%M:%S')}")
    行.append(f"frozen={getattr(sys, 'frozen', False)} exe={sys.executable} cwd={os.getcwd()}")

    def 版本():
        from 工具包.版本管理 import 获取本地版本号
        return 获取本地版本号()

    记("版本号", 版本)

    def 数据库():
        from 数据库.任务数据库 import 任务数据库
        库 = 任务数据库()
        return f"{库.文件路径}；{'已有设置' if 库.已有设置() else '尚无设置（用默认值）'}"

    记("数据库", 数据库)

    def 图像库():
        import cv2
        import numpy as np
        return f"cv2 {cv2.__version__}, numpy {np.__version__}"

    记("OpenCV/Numpy", 图像库)

    def OCR():
        import numpy as np
        from 模块.检测.OCR识别器 import 安全OCR引擎
        引擎 = 安全OCR引擎()
        图 = np.full((60, 200, 3), 255, np.uint8)
        import cv2
        cv2.putText(图, "1/7", (20, 45), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (0, 0, 0), 3)
        结果, _ = 引擎(图)
        return [项[1] for 项 in 结果 or []]

    记("OCR 模型", OCR)

    def YOLO():
        from 模块.检测.YOLO检测器 import 线程安全YOLO检测器
        检测器 = 线程安全YOLO检测器()
        # rc180：报告实际推理后端（macOS arm64 上应为 CoreML 且实机帧一致性自检通过）。
        return f"已加载；{getattr(type(检测器), '最近后端说明', '') or '后端未知'}"

    记("YOLO 模型", YOLO)

    def 模板():
        from 模块.检测.模板匹配器 import 模板匹配引擎
        from 模块.检测.页面识别器 import 页面识别器
        页面识别器(模板匹配引擎())
        return "已加载"

    记("模板/页面识别", 模板)

    def 任务模块():
        import importlib
        名单 = [
            "任务流程.启动模拟器", "任务流程.检测游戏登录状态", "任务流程.升级城墙",
            "任务流程.主世界打鱼.进攻", "任务流程.主世界打鱼.等待战斗结束并回营",
            "任务流程.建筑升级", "任务流程.战宠升级", "任务流程.兵种或法术升级",
            "任务流程.夜世界.夜世界打鱼.下兵", "模块.模拟器探测",
            "服务.官方API",
        ]
        for 名 in 名单:
            importlib.import_module(名)
        return f"{len(名单)} 个模块"

    记("任务模块导入", 任务模块)

    def 官方API连通():
        """确认打包版带有 HTTPS 支持并能连到官方 API；有配置时顺便验证 Token。"""
        import ssl  # noqa: F401  缺少 ssl 时这里直接失败
        from 数据库.任务数据库 import 任务数据库
        from 服务 import 官方API
        设置 = 任务数据库().获取设置()
        if not (设置.官方API令牌 and 设置.玩家标签):
            try:
                官方API.获取玩家("selftest-invalid-token", "#2PP", 重试次数=0)
            except 官方API.官方API错误 as 异常:
                if 异常.状态码 == 403:
                    return "HTTPS 正常，可连到官方 API（尚未填写 Token）"
                raise
            return "HTTPS 正常"
        try:
            摘要 = 官方API.同步账号(设置.官方API令牌, 设置.玩家标签)
            return f"{摘要.名字}（{摘要.标签}）大本营{摘要.大本营}"
        except 官方API.官方API错误 as 异常:
            return str(异常)

    # 自动打包的机器上没有模拟器，也不该去连外部服务：只验证程序本身能跑。
    无设备 = os.environ.get("COC_SELFTEST_NO_DEVICE") == "1"
    if 无设备:
        def 界面():
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
            from PySide6.QtWidgets import QApplication
            from 界面.小工具 import 小工具窗口
            应用 = QApplication.instance() or QApplication([])
            窗口 = 小工具窗口()
            窗口.show()
            应用.processEvents()
            页数 = len(窗口.页面)
            窗口.close()
            return f"{页数} 个小工具页"

        记("界面", 界面)

        def 离线升级():
            import importlib.util
            import json
            import tempfile
            import zipfile
            from pathlib import Path
            import numpy as np
            from 数据库.任务数据库 import 任务数据库
            from 应用.预设服务 import 预设服务, 方案预设
            from 应用.异常留证 import 写入异常现场
            from 应用.问题包 import 导出问题包

            if importlib.util.find_spec("模块.远程上报") is not None:
                raise RuntimeError("包内残留已移除的回传模块")
            with tempfile.TemporaryDirectory() as 目录:
                根 = Path(目录)
                库 = 任务数据库(str(根 / "upgrade.db"))
                try:
                    旧 = {"是否刷墙": False, "是否开启远程上报": True, "远程上报密钥": "offline-fixture"}
                    with 库._获取连接() as conn:
                        conn.execute("INSERT INTO 机器人设置 (设置JSON) VALUES (?)", (json.dumps(旧),))
                        conn.commit()
                    服务 = 预设服务(库)
                    if "offline-fixture" in 服务.导出当前配置JSON():
                        raise ValueError("旧凭据仍在方案中")
                    服务.应用预设(方案预设("临时", "", {"开启刷墙": True}))
                    if not 库.获取设置().开启刷墙 or not 服务.回退预设().成功 or 库.获取设置().开启刷墙:
                        raise ValueError("配置切换或撤销异常")
                    现场 = 写入异常现场("自检", "离线", "临时留证", 当前图像=np.zeros((80, 80, 3), np.uint8), 根目录=根)
                    if not 现场 or not (现场 / "当前.jpg").is_file():
                        raise ValueError("本地异常留证失败")
                    with zipfile.ZipFile(导出问题包(库, 根目录=根)) as 包:
                        if 包.testzip() or any(x.endswith(".jpg") for x in 包.namelist()):
                            raise ValueError("问题包损坏或默认带有截图")
                finally:
                    库.关闭本线程连接()
            return "旧设置、方案切换和撤销、本地留证、手动问题包、回传模块移除"

        记("临时库升级", 离线升级)

        def 主窗启停():
            import tempfile
            from pathlib import Path
            from PySide6.QtCore import QSettings
            from PySide6.QtWidgets import QApplication
            from 主入口 import 机器人监控中心
            from 应用.控制器 import 应用控制器
            from 数据库.任务数据库 import 任务数据库
            from 界面.主窗口 import 主窗口

            应用 = QApplication.instance() or QApplication([])
            with tempfile.TemporaryDirectory() as 临时:
                根 = Path(临时)
                库 = 任务数据库(str(根 / "ui.db"))
                中心 = 机器人监控中心(数据库=库)
                try:
                    偏好 = QSettings(str(根 / "ui.ini"), QSettings.IniFormat)
                    窗口 = 主窗口(应用控制器(中心), 中心.日志队列, 版本(), 自检设置=偏好)
                    窗口.载入()
                    窗口.show()
                    应用.processEvents()
                    if not 窗口.isVisible() or 窗口.运行页.计划.设置 is None:
                        raise RuntimeError("主窗口未载入任务设置")
                    if not 窗口.close():
                        raise RuntimeError("主窗口拒绝关闭")
                    应用.processEvents()
                    if 窗口.isVisible() or 中心.监控线程.is_alive():
                        raise RuntimeError("主窗口或监控线程没有退出")
                    偏好.sync()
                finally:
                    中心.关闭()
                    库.关闭本线程连接()
            return "主窗口已载入、显示、正常关闭，监控线程已退出"

        记("主窗启停", 主窗启停)

        def 随包资源():
            from pathlib import Path
            from 任务流程.日常 import 每日领取
            from 模块 import 账号档案
            缺 = [名 for 名 in 每日领取.入口阈值 if not (每日领取.图片库 / "主页入口" / f"{名}.png").is_file()]
            缺 += [名 for 名 in ("大本营", "防空火箭") if not list((Path(每日领取.图片库) / 名).glob("*.png"))]
            if 缺 or not 账号档案.编号表():
                raise FileNotFoundError(f"缺少随包资源：{缺 or '游戏编号.json'}")
            return f"游戏编号 {len(账号档案.编号表())} 项"

        记("随包资源", 随包资源)
    else:
        记("官方 API", 官方API连通)

    检测结果 = None if 无设备 else 记("模拟器一键检测", lambda: _检测())
    if 检测结果 and 检测结果[0]:
        adb路径, 序列号 = 检测结果

        def 截图与识别():
            from 模块.ADB设备操作类 import ADB设备操作类
            from 核心.ADB屏幕 import ADB屏幕
            from 模块.检测.模板匹配器 import 模板匹配引擎
            from 模块.检测.页面识别器 import 页面识别器
            设备 = ADB设备操作类(adb路径, 序列号, 自动检测路径=False)
            设备.设置目标包名("com.supercell.clashofclans")
            图 = ADB屏幕(设备).获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            结果 = 页面识别器(模板匹配引擎()).识别(图, 战斗中=False)
            return f"截图 {图.shape[1]}×{图.shape[0]}，页面={结果.页面}，可信度={结果.可信度:.2f}"

        记("ADB 截图与页面识别", 截图与识别)

    行.append(f"自检结束：{'全部通过' if not 失败 else f'{失败} 项失败'}")
    with open(报告路径, "w", encoding="utf-8") as 文件:
        文件.write("\n".join(行) + "\n")
    return 0 if not 失败 else 1


def _检测():
    from 模块.模拟器探测 import 检测
    结果 = 检测()
    if 结果.推荐 is None:
        return (None, "；".join(结果.日志[-2:]))
    return (结果.adb路径, 结果.推荐.序列号)
