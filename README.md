<div align="center">

<img src="docs/图片/logo.png" width="104" alt="COCauto 图标">

# COCauto · 城控

**挂在电脑上，自动帮你打《部落冲突》**<br>
找对手、下兵、放技能、收资源、派工人，你只要打勾，再按开始。

[![最新版本](https://img.shields.io/github/v/release/xiang0825/COCauto?label=最新版本&color=f59e0b&style=flat-square)](https://github.com/xiang0825/COCauto/releases/latest)
[![下载次数](https://img.shields.io/github/downloads/xiang0825/COCauto/total?label=下载&color=22c55e&style=flat-square)](https://github.com/xiang0825/COCauto/releases)
![平台](https://img.shields.io/badge/平台-macOS%20%7C%20Windows-3b82f6?style=flat-square)
![价格](https://img.shields.io/badge/价格-免费-64748b?style=flat-square)

[**⬇️ 下载**](#️-下载) · [**三步上手**](#-三步上手) · [能做什么](#-它会帮你做什么) · [常见问题](#-常见问题) · [使用说明](docs/使用说明.md) · [更新日志](docs/更新日志.md)

<br>

<img src="docs/图片/演示-自动进攻.webp" width="900" alt="动画：程序自己找对手、放闪电、下兵、放英雄技能，直到打完">

<sub>真实录像，已加速，名字已遮住。全程没有人碰鼠标。</sub>

</div>

> [!WARNING]
> 自动化操作违反游戏的服务条款，**账号有被封的风险**，请自行承担。本项目仅供学习研究，与 Supercell 无关。详见[免责声明](docs/法律声明/免责声明.md)。

## 🚀 三步上手

<div align="center">
<img src="docs/图片/演示-三步上手.webp" width="900" alt="动画：勾上要做的事，按开始，回来看成绩">
</div>

1. **装好两样东西**：[COCauto](#️-下载) 和安卓模拟器（Mac 用 [BlueStacks Air](https://www.bluestacks.com/mac)，Windows 用 MuMu 或 BlueStacks），然后在模拟器里登录游戏。
2. **打开 COCauto，勾上要做的事**。第一次只勾「主世界 → 刷资源」就好。
3. **按「开始」**（或键盘 **F1**）。想停一下按 **F2**。

先看它打两三场，没问题再放着挂机。连不上模拟器时，到「设置 → 模拟器」点「一键检测并连接」。

## ⬇️ 下载

| 你的电脑 | 点这里下载 | 怎么装 |
|---|---|---|
| 🍎 **Mac**（M1 或更新的芯片） | [最新版本页面](https://github.com/xiang0825/COCauto/releases/latest) → `COCauto-macOS-….zip` | 解压，把 `COCauto.app` 拖进「应用程序」 |
| 🪟 **Windows** 10 / 11（测试中） | [`COCauto-Windows.cmd`](https://github.com/xiang0825/COCauto/releases/latest/download/COCauto-Windows.cmd) | 双击，自动装好，桌面会多一个图标 |

<details>
<summary><b>Mac 第一次打开，提示「无法验证开发者」怎么办？</b></summary>

<br>

到「系统设置 → 隐私与安全性」，往下找到 COCauto，点「仍要打开」。只需要做一次。

</details>

<details>
<summary><b>Windows 双击以后会发生什么？</b></summary>

<br>

- 有现成的 Windows 包就直接下载安装；没有就在你的电脑上自动打一个，约 10～20 分钟，需要 5 GB 空间，临时文件用完会删掉。
- 弹出蓝色安全提示时，点「更多信息 → 仍要运行」。
- 以后双击桌面图标就行，有新版会先问你。更新只换程序，设置和记录都不动。
- Windows 版还没有在真实电脑上完整测过，遇到问题欢迎到 [Issues](https://github.com/xiang0825/COCauto/issues) 告诉我。

</details>

## ✨ 它会帮你做什么

<table>
<tr>
<td width="33%" valign="top">

### ⚔️ 自动打资源

先估这一家能抢多少，划算才打。闪电先打防空，全军从一侧推进，英雄看血量放技能。主世界、夜世界都会打。

</td>
<td width="33%" valign="top">

### 🧠 越打越会挑

每场都记成绩，自己比较阵容、进攻方向和放技能的时机，好的多用，差的停用。

</td>
<td width="33%" valign="top">

### 🏠 24 小时托管

工人空了就派下一个，研究所不闲着，钱多了刷墙。这一本该升的没升完，就不会去升大本营。

</td>
</tr>
<tr>
<td valign="top">

### 🎁 免费的都去领

宝库、铸币坊、商人免费货、铸造活动、战令免费那一排、成就奖励。

</td>
<td valign="top">

### 🏆 活动和部落

接部落竞赛里打仗就能完成的任务，打排位，突袭周末自动出击，捐都城金币。

</td>
<td valign="top">

### 👥 几个号轮流跑

主号有活先做主号，没活再换副号。每个号的数据分开存。

</td>
</tr>
</table>

刚装好时，只有几样领免费东西的小事是开着的。升级、刷墙、托管、排位、换号都默认关闭，**你打开了才会做**。

## 👀 界面长这样

<div align="center">

**总览**：今天打了几场、抢了多少、在升什么、接下来几点会发生什么

<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/图片/总览-深.webp">
<img src="docs/图片/总览-浅.webp" width="900" alt="总览页">
</picture>

<br><br>

<table>
<tr>
<td width="50%" align="center">
<b>回放</b>：每一场都能点开再看一遍<br><br>
<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/图片/回放-深.webp">
<img src="docs/图片/回放-浅.webp" alt="战斗回放页">
</picture>
</td>
<td width="50%" align="center">
<b>村庄</b>：这一本做到几成，还差什么<br><br>
<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/图片/村庄-深.webp">
<img src="docs/图片/村庄-浅.webp" alt="村庄页">
</picture>
</td>
</tr>
<tr>
<td width="50%" align="center">
<b>研究</b>：程序正在比较哪些打法<br><br>
<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/图片/研究-深.webp">
<img src="docs/图片/研究-浅.webp" alt="研究页">
</picture>
</td>
<td width="50%" align="center">
<b>徽章</b>：打着打着就攒到了<br><br>
<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/图片/徽章-深.webp">
<img src="docs/图片/徽章-浅.webp" alt="徽章页">
</picture>
</td>
</tr>
</table>

<sub>账号名和编号是示例，数字来自真实挂机记录。点图可以放大。</sub>

</div>

## 🔒 它绝不会做的事

- 💳 **不花真钱**：带价格的按钮、通行证、礼包一律不点。
- 💎 **不花宝石**：加速、刷新、补足资源都不点。
- 💬 **不替你说话**：向部落请求增援会用你的名字发消息，所以默认关闭，由你决定。
- 📤 **不上传你的资料**：截图、日志、账号数据都只存在你的电脑上。

## ❓ 常见问题

<details>
<summary><b>会不会把我的资源花光？</b></summary>

<br>

刚装好时，刷墙和各种升级都是关的，只有你打开才会花金币、圣水或黑油。宝石和真钱任何时候都不会花。

</details>

<details>
<summary><b>需要一直开着屏幕吗？</b></summary>

<br>

不用盯着，但电脑不能睡眠，模拟器要开着。程序运行时会阻止系统自动睡眠。

</details>

<details>
<summary><b>断线、卡住了怎么办？</b></summary>

<br>

断线会自己重连，挡路的窗口会自己关掉，意外停下会先检查画面再重新开始。看不懂的画面宁可不点。

</details>

<details>
<summary><b>我想自己玩一会儿怎么办？</b></summary>

<br>

按 **F2** 暂停，玩完按 **F1** 继续。

</details>

<details>
<summary><b>能装在手机上吗？</b></summary>

<br>

不能，程序装在电脑上，控制的是电脑里的安卓模拟器。也可以用 USB 连一台安卓手机来打（实验功能，默认关闭）。不支持 iPhone。

</details>

<details>
<summary><b>里面的 AI 是什么？一定要装吗？</b></summary>

<br>

不用。不装 AI 也能照常挂机。它只用来应付程序没见过的画面，和帮忙决定先做什么。想用的话到「设置 → 本地 AI」点「下载并启用」（约 3 GB），全程在你的电脑上运行，不联网问答。

</details>

<details>
<summary><b>程序什么时候会联网？</b></summary>

<br>

只有这几种：检查和下载新版本；你开启 Scrcpy 截图时下载它的组件；你点了下载内置 AI；你自己填了官方 API Token 时，向 Supercell 官方接口查询账号。

</details>

还有问题？看[使用说明](docs/使用说明.md)，或者到 [Issues](https://github.com/xiang0825/COCauto/issues) 问。

## 🛠️ 给开发者

<details>
<summary>从源码运行</summary>

<br>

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
