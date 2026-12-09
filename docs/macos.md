# macOS 使用说明

原生 Mac 软件，有主窗口和菜单栏图标。支持宿舍区和教学区，无需安装学校客户端和第三方 Python 包。

## 运行要求

- macOS 13 或更新版本，Apple 芯片和 Intel 均可
- Python 3.10 或更新版本（python.org、Homebrew 或 `xcode-select --install` 自带的均可）
- 从源码构建还需要 Command Line Tools：`xcode-select --install`

## 安装

从 [Releases](https://github.com/royzrh/szu-campus-keepalive/releases/latest) 下载 `szu-campus-keepalive-<版本号>-macos.dmg`，打开后把“SZU 校园网保活”拖到旁边的“应用程序”文件夹。

软件没有 Apple 开发者签名，第一次打开时在“应用程序”里右键点软件，选“打开”。

## 从源码构建

在项目第一层运行：

```bash
sh start.sh
```

会生成并打开 `dist/SZU 校园网保活.app`，同时生成安装镜像 `dist/szu-campus-keepalive-<版本号>-macos.dmg`。可以把 .app 拖进“应用程序”文件夹，以后从启动台打开。移动位置后重新打开一次即可，后台服务会自动更新路径。

只构建不打开：

```bash
sh macos/build_app.sh
```

## 使用

1. 打开软件，在“账号与设置”填写账号、密码、认证区域和间隔，点“保存并应用”。
2. 回到“概览”，点“开始保活”。
3. 需要开机后自动保活时，打开“登录时自动保活”。

关闭窗口后软件留在菜单栏，保活继续运行。菜单栏图标可以打开主窗口、开始、停止、立即检查。“退出界面”只关闭软件，保活继续；“停止后台并退出”会结束保活进程，下次打开软件时按上次的开关状态恢复。

保活由 launchd 后台服务完成，不依赖软件窗口。

## 数据位置

```text
~/Library/Application Support/szu-campus-keepalive/   settings.json、ui.token
~/Library/Logs/szu-campus-keepalive/                  keepalive.log、运行状态
~/Library/LaunchAgents/io.github.xisusu-mutu.szu-campus-keepalive.plist
钥匙串                                                 密码（服务名 szu-campus-keepalive）
```

## 命令行

在项目第一层运行，适合无图形界面或排错：

| 操作 | 命令 |
| --- | --- |
| 查看状态 | `sh start.sh status` |
| 开始保活 | `sh start.sh start` |
| 立即检查 | `sh start.sh check` |
| 停止保活 | `sh start.sh stop` |
| 退出后台 | `sh start.sh quit` |
| 配置账号 | `sh start.sh configure` |
| 开机自启 | `sh start.sh autostart on` / `off` |
| 卸载 | `sh start.sh uninstall` |

## 卸载

```bash
sh start.sh uninstall
```

然后删除软件本身。如需清除账号，删除上面的配置目录，并在“钥匙串访问”中删除 `szu-campus-keepalive` 条目。
