# COCauto · 城控

[![Latest Release](https://img.shields.io/github/v/release/xiang0825/COCauto?label=Latest%20Release)](https://github.com/xiang0825/COCauto/releases/latest)

《部落冲突》桌面自动化工具，通过 ADB 控制安卓模拟器。本项目与 Supercell 无关；自动化操作可能违反游戏规则，使用者需自行承担账号风险。

## 支持平台

- **macOS（主要开发与实测平台）**：BlueStacks Air，安装为 `/Applications/COCauto.app`。
- **Windows**：MuMu 等模拟器，从 [GitHub Releases](https://github.com/xiang0825/COCauto/releases) 下载发布包，完整解压后运行 **部落冲突.exe**（保留同级 **_internal** 目录）。Windows 版目前不再随每个版本实测。

模拟器需要自行安装和启动；程序可按任务设置通过 ADB 启动游戏。手机控制与计划任务自动启动已从主线移除（提交 `8f5276a`）。

## 使用

- [简明使用说明](docs/使用说明.md)：启动、F1/F2、任务选项与旧版回滚。
- [更新日志](docs/更新日志.md) · [待办路线图](docs/待办路线图.md)
- [免责声明](docs/法律声明/免责声明.md) · [风险分析](docs/法律声明/风险分析.md)

F1 开始或继续，F2 暂停；暂停机器人不会暂停游戏内倒计时。部落竞赛奖励由主人手动领取。

## 开发者（macOS）

源码用 Python 3.12 + PySide6。

```bash
python UI入口.py                                   # 运行界面
python 主入口.py                                   # 无界面运行机器人
python -m pytest -q -p no:cacheprovider -n 6 tests  # 全量测试（需 pytest-xdist）
bash scripts/静态检查.sh                            # 静态检查（未定义名字、没用的变量、语法错误）
bash 发布Mac.sh rcNNN                              # 一键发版：静态检查→测试→提交推送→打包→备份旧版→安装→自检
bash 发布Mac.sh --回滚 [rcNNN]                     # 回滚到备份的旧版
```

实测、ADB 端口、数据库位置等约定见 [待办路线图](docs/待办路线图.md) 的「工作约定」。

请勿把本地数据库、日志、虚拟环境或构建缓存提交到仓库。
