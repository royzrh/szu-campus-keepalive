# SZU 校园网保活

[![Release](https://img.shields.io/github/v/release/royzrh/szu-campus-keepalive)](https://github.com/royzrh/szu-campus-keepalive/releases/latest)
[![Tests](https://github.com/royzrh/szu-campus-keepalive/actions/workflows/tests.yml/badge.svg)](https://github.com/royzrh/szu-campus-keepalive/actions/workflows/tests.yml)
![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-blue)

深圳大学校园网自动登录与保活工具，支持宿舍区（Dr.COM）和教学区（深澜），断线后自动重新登录。

## 功能

- 自动识别宿舍区和教学区，也可手动指定
- 按设定间隔检查认证状态和外网连通性，断线自动登录
- 检测到其他账号在线时只等待，不会挤掉对方
- 网络切换、休眠唤醒后立即检查
- 后台运行，支持开机或登录时自动保活
- 密码加密保存：Windows 使用当前用户加密，macOS 使用钥匙串，Linux 使用 Fernet 密钥

## 下载

从 [Releases](https://github.com/royzrh/szu-campus-keepalive/releases/latest) 下载对应平台的安装包：

| 平台 | 安装包 | 安装方式 |
| --- | --- | --- |
| Windows | 标准版 `szu-campus-keepalive-<版本号>-windows-setup.exe`<br>图片轮换版 `szu-campus-keepalive-<版本号>-windows-gallery-setup.exe` | 运行安装程序，从开始菜单打开 |
| macOS | `szu-campus-keepalive-<版本号>-macos.dmg` | 打开后把软件拖进“应用程序” |
| Linux | `szu-campus-keepalive-<版本号>-linux.deb` | 双击安装，或 `sudo apt install ./<文件名>` |

图片轮换版在标准版功能基础上加入背景图片轮换。

## 系统要求

| 平台 | 要求 |
| --- | --- |
| Windows | 64 位系统，自带运行环境，无需安装 Python 和管理员权限 |
| macOS | macOS 13 及以上（Apple 芯片或 Intel），Python 3.10+ |
| Linux | Debian / Ubuntu 系（.deb），Python 3.10+、systemd 用户服务；其他发行版见 [Linux 使用说明](docs/linux.md) |

## 快速开始

1. 打开程序，进入“账号与设置”，填写校园网账号、密码、认证区域和检查间隔（默认 15 分钟，可设 0.5～1440 分钟）。
2. 保存后回到“概览”，点击“开始保活”。
3. 需要开机自动运行时，打开“开机自动保活”（macOS 为“登录时自动保活”）。

关闭窗口后程序在后台继续保活：Windows 收进系统托盘，macOS 留在菜单栏，Linux 由 systemd 用户服务运行。

各平台的详细说明：

- [Windows 使用说明](docs/windows.md)
- [macOS 使用说明](docs/macos.md)
- [Linux 使用说明](docs/linux.md)

### macOS 首次打开

安装包没有 Apple 开发者签名。第一次打开时，在“应用程序”中右键点击软件，选择“打开”；或执行：

```bash
xattr -dr com.apple.quarantine "/Applications/SZU 校园网保活.app"
```

## 配置与数据位置

| 平台 | 位置 |
| --- | --- |
| Windows | 安装目录下的 `data/`（默认 `%LOCALAPPDATA%\Programs\SZU 校园网保活\data`） |
| macOS | `~/Library/Application Support/szu-campus-keepalive/`，日志在 `~/Library/Logs/szu-campus-keepalive/`，密码在钥匙串 |
| Linux | `~/.config/szu-campus-keepalive/`，日志在 `~/.local/state/szu-campus-keepalive/` |

升级时先退出程序（macOS 选“停止后台并退出”，Linux 运行 `szu-campus-keepalive quit`），再安装新版本，配置会保留。

## 项目结构

```text
.
├── common/                 共享保活核心（认证协议、状态检查、网络探测）
├── windows/                Windows 图形界面（Tkinter + 系统托盘）
├── macos/
│   ├── app/                原生界面（SwiftUI 主窗口 + 菜单栏）
│   ├── campus_macos.py     后台程序（launchd 用户服务）
│   └── build_app.sh        构建 .app 和 .dmg
├── linux/                  Linux 后台程序（systemd）和本机网页面板
├── docs/                   各平台使用说明
├── tools/                  Windows 安装程序、Linux .deb 打包和发布脚本
├── tests/                  测试
├── start.pyw               Windows 源码入口
├── start.sh                macOS / Linux 源码入口
└── CHANGELOG.md            更新日志
```

## 开发

### 从源码运行

| 平台 | 命令 | 说明 |
| --- | --- | --- |
| Windows | `python start.pyw` | 需要 Python 3.10+ 和 Tkinter；配置保存在 `windows/data/` |
| macOS | `sh start.sh` | 需要 Command Line Tools（`xcode-select --install`），会构建并打开 `dist/SZU 校园网保活.app` |
| Linux | `sh start.sh` | 先安装 `linux/requirements.txt` 中的依赖 |

### 运行测试

```bash
python -m unittest discover -s tests -v          # 共享核心、Windows、打包
python -m unittest discover -s linux/tests -v    # Linux（需 cryptography、pexpect）
python -m unittest discover -s macos/tests -v    # macOS
```

部分测试只在对应系统上运行，其余平台会自动跳过。

### 构建安装包

| 平台 | 命令 | 输出 |
| --- | --- | --- |
| Windows | `python tools/build_windows_app.py`，再用 Inno Setup 编译 `tools/windows_installer.iss` | `dist/szu-campus-keepalive-<版本号>-windows-setup.exe` |
| macOS | `sh macos/build_app.sh` | `dist/szu-campus-keepalive-<版本号>-macos.dmg` |
| Linux | `sh tools/build_linux_deb.sh`（需 `dpkg-deb`） | `dist/szu-campus-keepalive-<版本号>-linux.deb` |

Windows 构建需在干净的 CPython 虚拟环境中先安装 `tools/windows-build-requirements.txt`，完整步骤见 `.github/workflows/tests.yml`。

## 版本与发布

版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)（主版本.次版本.修订号），唯一来源是 `common/campus_core.py` 中的 `__version__`。

发布新版本：

1. 修改 `__version__`，并在 [CHANGELOG.md](CHANGELOG.md) 中记录变更。
2. 推送到 `main` 分支。
3. GitHub Actions 运行全部测试，构建并试装三个平台的安装包，通过后发布到 `v<版本号>` 的 Release。

图片轮换版的源码在 `sub` 分支，安装程序由原项目的构建重新打包。

## 致谢

本项目 fork 自 [xisusu-mutu/szu-campus-keepalive](https://github.com/xisusu-mutu/szu-campus-keepalive)，在其基础上新增 macOS 版本并整理了项目结构。Linux 教学区登录使用学校官方 [portal](https://www1.szu.edu.cn/nc/view.asp?id=639)。
