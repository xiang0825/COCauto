"""实体手机原生长宽比映射：绝不修改分辨率，按原生截图合成虚拟 16:9 画面并反算点击。"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pytest

from 模块 import 画面几何
from 模块.ADB设备操作类 import ADB设备操作类, ADB错误
from 模块.画面几何 import 原生画面映射, 计算原生画面映射, 长屏画面映射, 估算边缘内缩

# 平板 5:3、iPad 式 4:3、16:10、长手机 20:9 / 19.5:9，横屏
非16比9尺寸 = [(2000, 1200), (2048, 1536), (1920, 1200), (2400, 1080), (2340, 1080), (1600, 720)]


def _标记图(宽: int, 高: int) -> np.ndarray:
    """每个像素编码自身原生坐标：B=x 低 8 位，G=y 低 8 位，R=(x>>8)|((y>>8)<<4)。"""
    xs = np.arange(宽, dtype=np.int64)[None, :].repeat(高, 0)
    ys = np.arange(高, dtype=np.int64)[:, None].repeat(宽, 1)
    图 = np.zeros((高, 宽, 3), dtype=np.uint8)
    图[..., 0] = xs & 0xFF
    图[..., 1] = ys & 0xFF
    图[..., 2] = ((xs >> 8) & 0x0F) | (((ys >> 8) & 0x0F) << 4)
    return 图


def _解码(像素) -> tuple[int, int]:
    b, g, r = (int(v) for v in 像素)
    return b | ((r & 0x0F) << 8), g | ((r >> 4) << 8)


@pytest.mark.parametrize("尺寸", [(1920, 1080), (1280, 720), (2560, 1440), (1600, 900), (800, 600)])
def test_16比9与旧参考尺寸不建映射(尺寸):
    if 尺寸 == (800, 600):
        # 800×600 是 4:3，实体手机不会是这个尺寸；按规则仍建映射，但不影响模拟器路径。
        assert 计算原生画面映射(*尺寸) is not None
    else:
        assert 计算原生画面映射(*尺寸) is None


@pytest.mark.parametrize("基准", 画面几何.缩放基准选项)
@pytest.mark.parametrize("尺寸", 非16比9尺寸)
def test_虚拟画面为16比9且其它轴不变(尺寸, 基准):
    映射 = 计算原生画面映射(*尺寸, 缩放基准=基准)
    assert 映射 is not None
    虚宽, 虚高 = 映射.虚拟尺寸
    assert abs(虚宽 / 虚高 - 16 / 9) < 0.002
    宽, 高 = 尺寸
    assert 虚宽 == 宽 or 虚高 == 高
    # 两条轴至多一条有多出部分
    assert len(映射.x分段) == 1 or len(映射.y分段) == 1


@pytest.mark.parametrize("基准", 画面几何.缩放基准选项)
@pytest.mark.parametrize("尺寸", 非16比9尺寸)
def test_合成画面每个像素恰好来自虚拟到原生给出的坐标(尺寸, 基准):
    映射 = 计算原生画面映射(*尺寸, 缩放基准=基准)
    原生 = _标记图(*尺寸)
    虚拟 = 映射.合成虚拟画面(原生)
    虚宽, 虚高 = 映射.虚拟尺寸
    assert 虚拟.shape[:2] == (虚高, 虚宽)
    rng = np.random.default_rng(7)
    点 = [(0, 0), (虚宽 - 1, 虚高 - 1), (虚宽 // 2, 虚高 // 2), (0, 虚高 - 1), (虚宽 - 1, 0)]
    点 += [(int(x), int(y)) for x, y in zip(rng.integers(0, 虚宽, 400), rng.integers(0, 虚高, 400))]
    for x, y in 点:
        assert _解码(虚拟[y, x]) == 映射.虚拟到原生(x, y), (尺寸, 基准, x, y)


@pytest.mark.parametrize("基准", 画面几何.缩放基准选项)
@pytest.mark.parametrize("尺寸", 非16比9尺寸)
def test_贴边与居中元素落在16比9校准位置(尺寸, 基准):
    """贴左/上、贴右/下、居中三类 HUD 元素经映射后与 16:9 设计区坐标一致。"""
    映射 = 计算原生画面映射(*尺寸, 缩放基准=基准)
    if isinstance(映射, 长屏画面映射):
        pytest.skip("长屏手机按布局贴边，见下方长屏专项测试")
    宽, 高 = 尺寸
    虚宽, 虚高 = 映射.虚拟尺寸
    多出x, 多出y = 宽 - 虚宽, 高 - 虚高
    # 左上角附近（贴前边缘）：原生 = 虚拟
    assert 映射.虚拟到原生(20, 20) == (20, 20)
    # 右下角附近（贴后边缘）：与原生右/下边缘距离不变
    assert 映射.虚拟到原生(虚宽 - 21, 虚高 - 21) == (宽 - 21, 高 - 21)
    # 正中（居中元素）：落在原生正中
    中x, 中y = 映射.虚拟到原生(虚宽 / 2, 虚高 / 2)
    assert abs(中x - 宽 / 2) <= 1 and abs(中y - 高 / 2) <= 1
    assert 多出x == 0 or 多出y == 0


@pytest.mark.parametrize("基准", 画面几何.缩放基准选项)
@pytest.mark.parametrize("尺寸", 非16比9尺寸)
def test_坐标往返_虚拟到原生到虚拟(尺寸, 基准):
    映射 = 计算原生画面映射(*尺寸, 缩放基准=基准)
    虚宽, 虚高 = 映射.虚拟尺寸
    rng = np.random.default_rng(11)
    for x, y in zip(rng.integers(0, 虚宽, 300), rng.integers(0, 虚高, 300)):
        原 = 映射.虚拟到原生(x, y)
        回 = 映射.原生到虚拟(*原)
        # 接缝重复区（原生比设计区短）可能回到另一段的同一原生像素：比较原生坐标
        assert 映射.虚拟到原生(*回) == 原


def test_非法参数与尺寸不匹配():
    with pytest.raises(ValueError):
        原生画面映射(0, 100)
    with pytest.raises(ValueError):
        原生画面映射(2000, 1200, 缩放基准="对角线")
    with pytest.raises(ValueError):
        原生画面映射(2000, 1200, 分界比例=(0.8, 0.2))
    映射 = 原生画面映射(2000, 1200)
    with pytest.raises(ValueError):
        映射.合成虚拟画面(np.zeros((1080, 1920, 3), dtype=np.uint8))


# ------------------------------------------------------------------ 长屏手机（20:9）
实机目录 = Path(__file__).parent / "fixtures" / "real_phone_20x9"


def _读实机(名: str) -> np.ndarray:
    import cv2

    图 = cv2.imread(str(实机目录 / 名))
    assert 图 is not None, 名
    return 图


def _逻辑到虚拟(映射, x, y):
    return x * 映射.虚拟宽 / 800, y * 映射.虚拟高 / 600


@pytest.mark.parametrize("尺寸", [(2700, 1224), (2400, 1080), (2340, 1080), (1600, 720)])
def test_长屏按高度基准居中并带对称HUD内缩(尺寸):
    映射 = 计算原生画面映射(*尺寸)
    assert isinstance(映射, 长屏画面映射)
    宽, 高 = 尺寸
    assert 映射.虚拟高 == 高 and abs(映射.虚拟宽 / 高 - 16 / 9) < 0.002
    多出 = 宽 - 映射.虚拟宽
    assert 映射.中偏移 == round(多出 / 2)
    assert 映射.左偏移 == 映射.边缘内缩 == 估算边缘内缩(宽, 高)
    assert 映射.右偏移 == 多出 - 映射.边缘内缩
    assert 0 <= 映射.左偏移 <= 映射.中偏移 <= 映射.右偏移 <= 多出


def test_ELP_NX9_2700x1224_实测偏移():
    """HONOR ELP-NX9 实机：贴左 HUD +105、居中 +262、贴右 HUD +419（模板实测 105/420）。"""
    映射 = 计算原生画面映射(2700, 1224)
    assert 映射.虚拟尺寸 == (2176, 1224)
    assert (映射.左偏移, 映射.中偏移, 映射.右偏移) == (105, 262, 419)


def _块标记图(宽: int, 高: int, 块: int = 12) -> np.ndarray:
    """按块编码坐标（块内颜色恒定），缩放采样后块内部仍可解码。"""
    xs = (np.arange(宽)[None, :] // 块).repeat(高, 0)
    ys = (np.arange(高)[:, None] // 块).repeat(宽, 1)
    图 = np.zeros((高, 宽, 3), dtype=np.uint8)
    图[..., 0] = xs & 0xFF
    图[..., 1] = ys & 0xFF
    图[..., 2] = ((xs >> 8) & 0x0F) | (((ys >> 8) & 0x0F) << 4)
    return 图


@pytest.mark.parametrize("布局", ["主页", "左侧面板", "战斗", "通用"])
@pytest.mark.parametrize("尺寸", [(2700, 1224), (2400, 1080)])
def test_长屏各布局合成画面与点击反算自洽(尺寸, 布局):
    映射 = 计算原生画面映射(*尺寸)
    虚宽, 虚高 = 映射.虚拟尺寸
    rng = np.random.default_rng(3)
    点 = [(0, 0), (虚宽 - 1, 虚高 - 1), (虚宽 // 2, 虚高 // 2), (0, 虚高 - 1), (虚宽 - 1, 0)]
    点 += [(int(x), int(y)) for x, y in zip(rng.integers(0, 虚宽, 800), rng.integers(0, 虚高, 800))]
    # 不缩放的 UI/居中像素：逐像素精确
    原生 = _标记图(*尺寸)
    虚拟 = 映射.合成虚拟画面(原生, 布局=布局)
    assert 映射.布局 == 布局 and 虚拟.shape[:2] == (虚高, 虚宽)
    assert _解码(原生[5, 7]) == (7, 5)  # 合成不改动原图
    地图点 = []
    for x, y in 点:
        if 映射._来源(x, y) is None:
            地图点.append((x, y))
            continue
        assert _解码(虚拟[y, x]) == 映射.虚拟到原生(x, y), (布局, x, y)
        回 = 映射.原生到虚拟(*映射.虚拟到原生(x, y))
        assert 映射.虚拟到原生(*回) == 映射.虚拟到原生(x, y)
    # 缩放地图层：点击落点所在的原生块 = 该虚拟像素看到的块（块边界允许差 1 块）
    块 = 12
    块图 = _块标记图(*尺寸, 块=块)
    块虚拟 = 映射.合成虚拟画面(块图, 布局=布局)
    for x, y in 地图点:
        原x, 原y = 映射.虚拟到原生(x, y)
        if 映射._地图到原生(x, y)[1] < 0 or 映射._地图到原生(x, y)[1] >= 尺寸[1]:
            assert not 块虚拟[y, x].any()  # 原生之外的地图行填黑
            continue
        看x, 看y = _解码(块虚拟[y, x])
        assert abs(看x - 原x // 块) <= 1 and abs(看y - 原y // 块) <= 1, (布局, x, y)
    if 映射._布局表[布局][0] == "地图":
        assert 地图点


def test_长屏地图层按整幅屏宽缩放并居中():
    """地图层 k = 原生宽/虚拟宽：整幅屏宽对应 16:9 的地图宽度，上下各约 119 行填黑。"""
    映射 = 计算原生画面映射(2700, 1224)
    assert abs(映射.地图缩放 - 2700 / 2176) < 1e-9
    映射.设置布局("战斗")
    cx, cy = 映射.虚拟到原生(1088, 612)
    assert abs(cx - 1350) <= 1 and abs(cy - 612) <= 1
    assert 映射.虚拟到原生(1088, 300)[0] in range(1349, 1352)
    assert abs(映射.虚拟到原生(5, 612)[0] - 6) <= 2
    assert abs(映射.虚拟到原生(2170, 612)[0] - 2693) <= 2
    assert 映射._地图到原生(1088, 110)[1] < 0 and 映射._地图到原生(1088, 130)[1] >= 0
    assert 映射._地图到原生(1088, 1115)[1] >= 1224 and 映射._地图到原生(1088, 1095)[1] < 1224


def test_显示P3转sRGB():
    from 模块.画面几何 import 显示P3转sRGB

    图 = np.zeros((4, 4, 3), dtype=np.uint8)
    图[0, 0] = (0, 0, 0)
    图[0, 1] = (255, 255, 255)
    图[0, 2] = (128, 128, 128)
    图[1, 0] = (60, 160, 80)  # BGR：P3 里的草绿
    输出 = 显示P3转sRGB(图)
    assert 输出.shape == 图.shape and 输出.dtype == np.uint8
    # 中性色不变（白点相同），彩色饱和度变高
    assert tuple(输出[0, 0]) == (0, 0, 0) and tuple(输出[0, 1]) == (255, 255, 255)
    assert all(abs(int(v) - 128) <= 1 for v in 输出[0, 2])
    import cv2

    s前 = cv2.cvtColor(图[1:2, 0:1], cv2.COLOR_BGR2HSV)[0, 0, 1]
    s后 = cv2.cvtColor(输出[1:2, 0:1], cv2.COLOR_BGR2HSV)[0, 0, 1]
    assert s后 > s前
    # 非 uint8 三通道原样返回
    灰 = np.zeros((4, 4), dtype=np.uint8)
    assert 显示P3转sRGB(灰) is 灰


def test_长屏布局决定HUD与居中内容的偏移():
    映射 = 计算原生画面映射(2700, 1224)
    映射.设置布局("主页")
    assert 映射.虚拟到原生(*_逻辑到虚拟(映射, 50, 50))[0] == round(50 * 2176 / 800) + 105   # 等级徽章
    assert 映射.虚拟到原生(*_逻辑到虚拟(映射, 750, 550))[0] == round(750 * 2176 / 800) + 419  # 建造按钮
    assert abs(映射.虚拟到原生(*_逻辑到虚拟(映射, 400, 300))[0] - 1350) <= 1                 # 地图以中心缩放
    映射.设置布局("通用")
    # 战斗兵栏居中：左下 (100, 560) 的卡牌不能按贴左 HUD 平移
    assert 映射.虚拟到原生(*_逻辑到虚拟(映射, 100, 560))[0] == 272 + 262
    # 居中弹窗右上关闭按钮 (680, 110) 按居中处理
    assert 映射.虚拟到原生(*_逻辑到虚拟(映射, 680, 110))[0] == 1850 + 262
    # 放弃按钮 / 摧毁率仍贴边
    assert 映射.虚拟到原生(*_逻辑到虚拟(映射, 40, 450))[0] == round(40 * 2176 / 800) + 105
    assert 映射.虚拟到原生(*_逻辑到虚拟(映射, 760, 440))[0] == round(760 * 2176 / 800) + 419
    with pytest.raises(ValueError):
        映射.设置布局("不存在")


@pytest.mark.parametrize(
    "文件,布局",
    [
        ("home_main_elp_2700x1224.jpg", "主页"),
        ("home_night_elp_2700x1224.jpg", "主页"),
        ("attack_panel_elp_2700x1224.jpg", "左侧面板"),
        ("battle_elp_2700x1224.jpg", "战斗"),
    ],
)
def test_实机长屏画面布局识别(文件, 布局):
    映射 = 计算原生画面映射(2700, 1224)
    原生 = _读实机(文件)
    assert 映射.识别布局(原生) == 布局
    # 整体压暗（居中弹窗遮罩）一律回到通用
    assert 映射.识别布局((原生 * 0.5).astype(np.uint8)) == "通用"


def _最佳匹配(画面, 模板):
    import cv2

    结果 = cv2.matchTemplate(画面, 模板, cv2.TM_CCOEFF_NORMED)
    _, 分数, _, 位置 = cv2.minMaxLoc(结果)
    return 分数, 位置


def test_实机主页HUD落在16比9校准位置():
    """16:9 校准画面（夜世界主页）里的贴边 HUD，在长屏合成画面里出现在同一位置。"""
    import cv2

    参考 = cv2.imread(str(Path(__file__).parent / "fixtures" / "night_home_clear_rc170.png"))
    映射 = 计算原生画面映射(2700, 1224)
    虚拟 = 映射.合成虚拟画面(_读实机("home_night_elp_2700x1224.jpg"))
    assert 映射.布局 == "主页"
    虚拟800 = cv2.resize(虚拟, (800, 600), interpolation=cv2.INTER_AREA)
    # 进攻按钮、等级徽章、商店、建造按钮、金币条
    for 左, 上, 右, 下 in [(15, 445, 90, 545), (10, 10, 70, 95), (730, 255, 790, 325), (710, 450, 790, 550),
                       (620, 15, 790, 50)]:
        分数, (x, y) = _最佳匹配(虚拟800, 参考[上:下, 左:右])
        assert 分数 > 0.6 and abs(x - 左) <= 3 and abs(y - 上) <= 3, ((左, 上), (x, y), 分数)


def test_实机战斗兵栏不被接缝切断():
    """战斗页兵栏按居中不缩放贴回：9 张卡牌全部完整（旧三段接缝会切掉第 2 张卡）。"""
    import cv2

    原生 = _读实机("battle_elp_2700x1224.jpg")
    映射 = 计算原生画面映射(2700, 1224)
    虚拟 = 映射.合成虚拟画面(原生)
    assert 映射.布局 == "战斗"
    # 兵栏区域（原生 y≥1000）与原生居中裁剪逐像素一致
    中 = 映射.中偏移
    np.testing.assert_array_equal(
        虚拟[1000:, 300:1800], 原生[1000:, 300 + 中:1800 + 中]
    )


# ------------------------------------------------------------------ ADB 层接入
def _完成结果(stdout=b"", returncode=0):
    return subprocess.CompletedProcess(args=["adb"], returncode=returncode, stdout=stdout, stderr=b"")


def _伪设备(tmp_path: Path, 序列号: str, 描述: str, 原生图, *, 允许实体设备: bool):
    import cv2

    adb文件 = tmp_path / "adb"
    adb文件.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    ok, png = cv2.imencode(".png", 原生图)
    assert ok
    命令记录: list[list[str]] = []

    def 假runner(cmd, **kwargs):
        命令记录.append([str(c) for c in cmd])
        文本模式 = bool(kwargs.get("text"))

        def 返回(内容: str | bytes):
            if 文本模式 and isinstance(内容, bytes):
                内容 = 内容.decode()
            if not 文本模式 and isinstance(内容, str):
                内容 = 内容.encode()
            return _完成结果(stdout=内容)

        if cmd[-2:] == ["devices", "-l"]:
            return 返回(f"List of devices attached\n{序列号} device {描述}\n")
        if "screencap" in cmd:
            return 返回(png.tobytes())
        if "dumpsys" in cmd:
            return 返回("mCurrentFocus=Window{1 u0 com.supercell.clashofclans/com.supercell.titan.GameApp}\n"
                       "topResumedActivity=ActivityRecord{u0 com.supercell.clashofclans/.GameApp}\n")
        return 返回("")

    设备 = ADB设备操作类(
        str(adb文件), 序列号, runner=假runner, 自动检测路径=False,
        允许实体设备=允许实体设备, 启用截图测速=False,
    )
    设备.设置目标包名("com.supercell.clashofclans")
    设备._截图使用PNG = True
    return 设备, 命令记录


def _输入坐标(命令记录) -> list[tuple[int, int]]:
    点 = []
    for c in 命令记录:
        if "tap" in c:
            i = c.index("tap")
            点.append((int(c[i + 1]), int(c[i + 2])))
    return 点


def test_实体平板截图合成虚拟16比9且点击反算回原生(tmp_path, monkeypatch):
    monkeypatch.setattr(ADB设备操作类, "_检查主机内存预算", lambda self: None)
    原生 = _标记图(2000, 1200)
    设备, 命令记录 = _伪设备(
        tmp_path, "ALNYUN3322G01202", "usb:17825792X product:HEY-W09 model:HEY_W09", 原生,
        允许实体设备=True,
    )
    参考图 = 设备.获取屏幕图像cv(0, 0, 800, 600)
    assert 参考图.shape[:2] == (600, 800)
    整屏 = 设备.获取屏幕图像cv(0, 0, 2000, 2000)
    映射 = 设备._原生画面映射
    assert 映射 is not None and 设备._原生屏幕尺寸 == (2000, 1200)
    assert 整屏.shape[:2] == (映射.虚拟高, 映射.虚拟宽)
    assert 画面几何.坐标恒等(画面几何.当前设备尺寸())

    for 参考点 in [(10, 10), (790, 590), (400, 300), (60, 540), (760, 40), (200, 450), (600, 150)]:
        命令记录.clear()
        设备.触控(*参考点)
        (原生点,) = _输入坐标(命令记录)
        虚x = 参考点[0] * 映射.虚拟宽 / 800
        虚y = 参考点[1] * 映射.虚拟高 / 600
        # 点击落点与合成画面在该参考点看到的原生像素一致
        看到 = _解码(整屏[min(映射.虚拟高 - 1, round(虚y)), min(映射.虚拟宽 - 1, round(虚x))])
        assert abs(原生点[0] - 看到[0]) <= 1 and abs(原生点[1] - 看到[1]) <= 1, (参考点, 原生点, 看到)
    # 全程未发送任何 wm/settings 写命令
    assert not any("wm" in c and len(c) > c.index("wm") + 2 for c in 命令记录)


def test_模拟器路径不变_开关关闭时线性映射(tmp_path, monkeypatch):
    monkeypatch.setattr(ADB设备操作类, "_检查主机内存预算", lambda self: None)
    原生 = _标记图(1920, 1080)
    设备, 命令记录 = _伪设备(tmp_path, "emulator-5554", "product:p3sxxx model:SM_G998B", 原生,
                         允许实体设备=False)
    设备.获取屏幕图像cv(0, 0, 2000, 2000)
    assert 设备._原生画面映射 is None
    命令记录.clear()
    设备.触控(400, 300)
    assert _输入坐标(命令记录) == [(960, 540)]


def test_实体机拦截修改分辨率与系统设置的命令_只读查询放行(tmp_path):
    原生 = _标记图(2000, 1200)
    设备, 命令记录 = _伪设备(
        tmp_path, "ALNYUN3322G01202", "usb:1 product:HEY-W09 model:HEY_W09", 原生, 允许实体设备=True,
    )
    for 危险 in (
        ["shell", "wm", "size", "1080x1920"],
        ["shell", "wm", "density", "320"],
        ["shell", "wm", "size", "reset"],
        ["shell", "settings", "put", "system", "user_rotation", "1"],
        ["shell", "sh", "-c", "input tap 1 2; wm density reset"],
        ["shell", "pm", "install", "/data/local/tmp/x.apk"],
    ):
        with pytest.raises(ADB错误, match="实体手机"):
            设备.执行(危险)
    设备.执行(["shell", "wm", "size"])
    设备.执行(["shell", "wm", "density"])
    设备.执行(["shell", "input", "tap", "1", "2"])
    assert not any(c[-3:] == ["wm", "size", "1080x1920"] for c in 命令记录)
    with pytest.raises(ADB错误, match="实体手机"):
        设备.设置屏幕尺寸(1080, 1920)


def test_模拟器不受实体机命令拦截影响(tmp_path):
    原生 = _标记图(1920, 1080)
    设备, 命令记录 = _伪设备(tmp_path, "emulator-5554", "product:p3sxxx model:SM_G998B", 原生,
                         允许实体设备=False)
    设备.执行(["shell", "wm", "size", "reset"])
    assert any(c[-3:] == ["wm", "size", "reset"] for c in 命令记录)


def test_实体长屏手机截图按布局合成且点击落在所见像素(tmp_path, monkeypatch):
    monkeypatch.setattr(ADB设备操作类, "_检查主机内存预算", lambda self: None)
    原生 = _标记图(2700, 1224)
    设备, 命令记录 = _伪设备(
        tmp_path, "AE6RUT5303001758", "usb:17825792X product:ELP-NX9 model:ELP_NX9", 原生,
        允许实体设备=True,
    )
    整屏 = 设备.获取屏幕图像cv(0, 0, 3000, 3000)
    映射 = 设备._原生画面映射
    assert isinstance(映射, 长屏画面映射) and 整屏.shape[:2] == (1224, 2176)
    for 参考点 in [(10, 10), (790, 590), (400, 300), (100, 560), (40, 450), (760, 440), (680, 110)]:
        命令记录.clear()
        设备.触控(*参考点)
        (原生点,) = _输入坐标(命令记录)
        看到 = _解码(整屏[min(1223, round(参考点[1] * 1224 / 600)), min(2175, round(参考点[0] * 2176 / 800))])
        assert abs(原生点[0] - 看到[0]) <= 1 and abs(原生点[1] - 看到[1]) <= 1, (参考点, 原生点, 看到)
    assert not any("wm" in c and len(c) > c.index("wm") + 2 for c in 命令记录)


def test_实体手机竖屏帧不建映射_回到横屏后恢复(tmp_path, monkeypatch):
    """锁屏/通知栏是竖屏：不得合成 4800×2700 巨型虚拟帧；回到横屏重新建映射。"""
    monkeypatch.setattr(ADB设备操作类, "_检查主机内存预算", lambda self: None)
    设备, _ = _伪设备(
        tmp_path, "AE6RUT5303001758", "usb:1 product:ELP-NX9 model:ELP_NX9", _标记图(2700, 1224),
        允许实体设备=True,
    )
    竖屏 = np.zeros((2700, 1224, 3), dtype=np.uint8)
    assert 设备._原生画面转虚拟16比9(竖屏) is 竖屏
    assert 设备._原生画面映射 is None and 设备._原生屏幕尺寸 == (1224, 2700)
    横屏 = _标记图(2700, 1224)
    虚拟 = 设备._原生画面转虚拟16比9(横屏)
    assert 虚拟.shape[:2] == (1224, 2176)
    assert isinstance(设备._原生画面映射, 长屏画面映射)
