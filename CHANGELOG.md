# 更新日志

本文件记录项目的所有重要变更，格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.0] - 2026-12-09

首个使用语义化版本号的正式版本。此前的“版本1 / 版本2”分别对应现在的标准版和图片轮换版。

### 新增

- macOS 原生软件：SwiftUI 主窗口、菜单栏图标，launchd 后台保活，登录时自动启动，密码保存在钥匙串
- macOS 构建脚本，生成同时支持 Apple 芯片和 Intel 的 .dmg 安装镜像
- Windows 安装程序（Inno Setup）：按用户安装、开始菜单快捷方式、卸载时移除开机启动项
- Linux .deb 安装包，自动安装依赖
- GitHub Actions 自动测试并构建 macOS 安装包
- 统一版本号 `__version__`，安装包文件名和界面标题使用版本号
- 更新日志（本文件）

### 变更

- 目录结构调整：`outputs/` 拆分为 `common/`（共享核心）和 `windows/`（Windows 界面），各平台说明移到 `docs/`
- Windows 可执行文件改名为 `校园网保活.exe`，源码运行时配置保存在 `windows/data/`
- Release 直接提供安装包：Windows 安装程序（标准版、图片轮换版）、macOS .dmg、Linux .deb，不再提供压缩包
- 安装包命名为 `szu-campus-keepalive-<版本号>-<平台>`，所有平台发布在同一个 `v<版本号>` Release 中
- 界面标题不再使用“版本1”字样

[1.0.0]: https://github.com/royzrh/szu-campus-keepalive/releases/tag/v1.0.0
