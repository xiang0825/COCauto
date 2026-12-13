<div align="center">

<img src="docs/图片/logo.png" width="112" alt="COCauto 图标">

# COCauto · 城控

**《部落冲突》桌面挂机助手**：自动搜对手、进攻、收资源，界面像 MAA 一样勾选就能跑。

[![最新版本](https://img.shields.io/github/v/release/xiang0825/COCauto?label=最新版本&color=f59e0b&style=flat-square)](https://github.com/xiang0825/COCauto/releases/latest)
[![下载次数](https://img.shields.io/github/downloads/xiang0825/COCauto/total?label=下载&color=22c55e&style=flat-square)](https://github.com/xiang0825/COCauto/releases)
![平台](https://img.shields.io/badge/平台-macOS%20%7C%20Windows-3b82f6?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.12-64748b?style=flat-square)

[**下载**](#-下载) · [能做什么](#-能做什么) · [怎么开始](#-怎么开始) · [使用说明](docs/使用说明.md) · [更新日志](docs/更新日志.md)

<img src="docs/图片/主界面.png" width="880" alt="主界面">

<sub>截图里的数字是示例</sub>

</div>

> [!WARNING]
> 自动化操作违反游戏的服务条款，**账号有被封的风险**，请自行承担。本项目仅供学习研究，与 Supercell 无关。详见[免责声明](docs/法律声明/免责声明.md)。

## 📥 下载

到 [**最新版本页面**](https://github.com/xiang0825/COCauto/releases/latest) 的 Assets 里选：

| 系统 | 下载哪个 | 怎么装 |
|---|---|---|
| 🍎 **macOS**（Apple 芯片） | `COCauto-macOS-….zip` | 解压，把 `COCauto.app` 拖进「应用程序」 |
| 🪟 **Windows** 10 / 11（64 位，测试中） | `COCauto-Windows.cmd` | 双击，自动装好最新版并在桌面放图标 |

<details>
<summary><b>macOS 第一次打开提示「无法验证开发者」</b></summary>

打开一次后，到「系统设置 → 隐私与安全性」，往下找到 COCauto，点「仍要打开」。只需要做一次。

</details>

<details>
<summary><b>Windows 双击以后会发生什么</b></summary>

- 有现成的 Windows 包就直接下载安装；没有就在你的电脑上自动打一个 exe，约 10～20 分钟，需要 5 GB 空间，临时文件用完会删掉。
- 装在 `%LOCALAPPDATA%\COCauto`。以后双击桌面图标就行，有新版会先问你。
- 更新只换程序，设置和数据库不动；新程序自检不过会保留原来的版本。
- 弹出蓝色安全提示时，点「更多信息 → 仍要运行」。
- Windows 版还没有在真实电脑上完整实测，遇到问题欢迎到 [Issues](https://github.com/xiang0825/COCauto/issues) 反馈。

</details>

## ✨ 能做什么

<table>
<tr>
<td width="50%" valign="top">⚔️ <b>主世界打鱼</b><br>按资源门槛搜对手；闪电先打防空火箭，主力单侧推进，王按血量放技能；打完核对兵有没有漏放</td>
<td width="50%" valign="top">🌙 <b>夜世界打鱼</b><br>两场连打，第一场活下来的兵第二场继续放；收圣水车</td>
</tr>
<tr>
<td width="50%" valign="top">🎁 <b>每日小事</b><br>铸造活动领奖、商人免费货品、宝库，不耽误开打</td>
<td width="50%" valign="top">📅 <b>今日活动</b><br>从游戏里读出正在进行的活动、还剩多久、什么快开始</td>
</tr>
<tr>
<td width="50%" valign="top">🏰 <b>玩家数据</b><br>一键识别大本营、建筑、兵种、王、装备等级和升级剩余时间，并给出升级建议</td>
<td width="50%" valign="top">🧱 <b>升级与刷墙</b><br>资源够时刷墙；可指定建筑、战宠、研究目标（默认全关）</td>
</tr>
<tr>
<td width="50%" valign="top">🏆 <b>部落竞赛</b><br>只接打鱼能顺手完成的任务</td>
<td width="50%" valign="top">🛡️ <b>整晚稳定</b><br>断线重连、卡住自动恢复；看不懂的画面宁可不点</td>
</tr>
<tr>
<td width="50%" valign="top">📊 <b>自主学习</b><br>记录战绩并比较进攻方向，自动试打法默认关闭，不改军队、不花宝石</td>
<td width="50%" valign="top">📝 <b>手动示范</b><br>自己进攻时只记录画面和成绩，供学习页查看</td>
</tr>
</table>

<div align="center">
<img src="docs/图片/今日活动.png" width="49%" alt="今日活动">
<img src="docs/图片/玩家数据.png" width="49%" alt="玩家数据">
<img src="docs/图片/学习.png" width="80%" alt="学习页，截图为示例数据">
</div>

### 绝不会做的事

- **不花真钱**：带价格的按钮、通行证、礼包一律不点。
- **不花宝石**：加速、刷新、补足资源都不点。
- **不替你说话**：向部落请求增援这类会用你名字发消息的功能，默认关闭，由你决定。

## 🚀 怎么开始

1. 装好安卓模拟器并登录游戏。macOS 用 [BlueStacks Air](https://www.bluestacks.com/mac)（主要实测环境），Windows 可用 MuMu、BlueStacks 等。
2. 打开 COCauto，在「模拟器连接」里点一键检测。
3. 勾选要做的任务，按 **F1** 开始，**F2** 暂停。

第一次建议只勾「主世界 → 刷资源」，看它打两三场再放着挂机。更多说明见[使用说明](docs/使用说明.md)。

## ❓ 常见问题

<details>
<summary><b>会不会把我的资源花光？</b></summary>

刷墙和各种升级默认都是关的，只有你打开才会用金币、圣水或黑油。宝石和真钱都不会用。

</details>

<details>
<summary><b>需要一直开着屏幕吗？</b></summary>

不用盯着，但电脑不能睡眠，模拟器要开着。程序运行时会阻止系统自动睡眠。

</details>

<details>
<summary><b>支持手机吗？</b></summary>

程序装在电脑上，主要控制安卓模拟器。也可以用 USB 连接一台安卓手机（实验功能，默认关闭，需要在设备连接页手动开启并确认）。不支持 iPhone。

</details>

<details>
<summary><b>程序会上传我的账号信息吗？</b></summary>

不会。截图、日志和玩家数据都只存在你的电脑上。程序只在这些时候联网：检查新版本；你开启 Scrcpy 截图时下载它的组件；你自己填了官方 API Token 时，向 Supercell 官方接口查询账号。

</details>

## 🛠️ 从源码运行

<details>
<summary>给开发者</summary>

Python 3.12 + PySide6，识别用 OpenCV、RapidOCR 和 YOLO（ONNX Runtime）。

```bash
pip install -r requirements.txt
python UI入口.py                                     # 打开界面
python -m pytest -q -p no:cacheprovider -n 6 tests   # 全量测试（需要 pytest、pytest-xdist）
bash scripts/静态检查.sh
bash 发布Mac.sh rcNNN                                # 测试 → 推送 → 打包 → 安装 → 自检 → 上架
```

- [核心架构](docs/核心文档/核心架构.md) · [任务开发](docs/开发指南/02-开发第一个任务.md) · [待办路线图](docs/待办路线图.md)
- 请不要提交本地数据库、日志和带玩家名字的截图。

</details>

## 📄 许可

[MIT 许可附加免责条款](LICENSE)。《部落冲突》及相关商标属于 Supercell Oy，本项目与 Supercell 没有关联，也未获其认可。
