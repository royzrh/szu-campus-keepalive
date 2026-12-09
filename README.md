# 深圳大学校园网保活

支持宿舍区和教学区登录，断线后自动重试。Linux 教学区使用学校官方 [portal](https://www1.szu.edu.cn/nc/view.asp?id=639)。

## 下载和启动

选一个适合自己的版本即可，每个包只包含对应系统的文件。

| 版本 | 下载页面 | 解压后怎么启动 |
| --- | --- | --- |
| 版本1 · Windows | [下载 Windows 包](https://github.com/xisusu-mutu/szu-campus-keepalive/releases/tag/version1-windows) | 双击第一层的 `校园网保活-版本1.exe` |
| 版本1 · Linux | [下载 Linux 包](https://github.com/xisusu-mutu/szu-campus-keepalive/releases/tag/version1-linux) | 在解压目录运行 `sh start.sh` |
| 版本2 · Windows | [下载 Windows 包](https://github.com/xisusu-mutu/szu-campus-keepalive/releases/tag/version2-windows) | 双击第一层的 `校园网保活-版本2.exe` |
| 版本1 macOS | [下载 macOS 包](https://github.com/xisusu-mutu/szu-campus-keepalive/releases/tag/version1-macos) | 解压后把 `SZU 校园网保活.app` 拖进“应用程序”，首次右键选“打开” |

版本1使用浅色界面。版本2在相同保活功能上加入图片轮换，默认每15秒换一张，切换时渐隐渐明，也可以暂停或手动换图。

Windows 包自带运行环境，无需安装 Python、Anaconda 或浏览器驱动。完整解压到一个文件夹，保留 EXE 旁的 `_internal` 文件夹。Linux 的依赖和官方客户端安装方法见 [Linux 使用说明](linux/README.md)。下载页面中的 `Source code` 是源码，日常使用选择上表对应的 ZIP 或 tar.gz 即可。

## 第一次使用

打开“账号与设置”，填写账号、密码、认证区域和保活间隔，然后点击“开始保活”。默认每15分钟检查一次，可设置为0.5～1440分钟。间隔旁的 `− / +` 按钮可以直接调节数值。

“概览”分别显示校园网认证、外网连接、最近检查和下次检查时间。“日志”记录每轮检查结果。网络地址变化或电脑从休眠恢复后，程序会提前检查。

自动模式兼容宿舍区和教学区，也可以手动选择。检测到其他账号在线时，程序会继续定时等待，等对方离线后再登录自己的账号。

## Windows 后台运行和开机启动

- 点右上角 ×，窗口会收进右下角托盘，保活继续运行。
- 点击托盘中的蓝色 N 图标，或再次双击 EXE，可以重新打开窗口。
- 勾选“开机自动保活”，会保存设置、开始保活，并在以后登录 Windows 时启动程序。
- 点击“停止保活”，会停止检查并记住关闭状态。
- 在“程序”菜单或托盘菜单里选择“退出程序”，会结束进程，保留原来的保活开关。下次启动按上次状态恢复。

缺少账号或密码时，程序会在日志里提示；填写后点击“开始保活”。更多操作见 [Windows 使用说明](outputs/使用说明.md)。

## Linux 启动

桌面用户在解压后的文件夹中运行：

```bash
sh start.sh
```

程序会安装当前用户的后台服务和桌面入口，打开管理面板。以后从应用菜单里的“SZU 校园网保活”打开即可。关闭网页不会停止后台，停止保活和退出后台的按钮都在面板内。

没有桌面的主机可以运行：

```bash
sh start.sh configure
sh start.sh install --enable --start
```

学校官方说明：**[教学办公区Linux用户脚本认证指南](https://www1.szu.edu.cn/nc/view.asp?id=639)**。安装依赖、自启和远程打开面板的方法见 [Linux 使用说明](linux/README.md)。

## macOS 启动

在项目第一层运行 `sh start.sh`，会构建并打开原生软件 `dist/SZU 校园网保活.app`，可拖进“应用程序”。关闭窗口后留在菜单栏，保活由 launchd 后台继续运行。需要 macOS 13+、Python 3.10+ 和 Command Line Tools，详见 [macOS 使用说明](macos/README.md)。

## 更新和配置

Windows：先从菜单退出程序，解压新包，保留原来的 `data` 文件夹。换了目录或从旧脚本升级时，在新程序里重新勾选开机启动。版本1和版本2放在不同文件夹，各自使用自己的配置。

Linux：运行 `sh start.sh quit`，用新版文件替换程序，再运行 `sh start.sh`。账号保存在 `~/.config/szu-campus-keepalive/`，日志保存在 `~/.local/state/szu-campus-keepalive/`。

## 从源码运行

Windows 需要 Python 3.10+ 和 Tkinter，在项目第一层运行 `python start.pyw`。版本2还需 `python -m pip install -r requirements.txt`。Linux 在第一层运行 `sh start.sh`。源码中的 Windows 配置保存在 `outputs/data/`。

版本1源码在 `main`，版本2源码在 `sub`。


