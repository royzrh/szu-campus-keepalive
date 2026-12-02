# 深圳大学校园网保活

支持 Windows 和 Linux，兼容宿舍区 Dr.COM 和教学区深澜认证。Linux 教学区使用学校官方 [portal](https://www1.szu.edu.cn/nc/view.asp?id=639)。

## 下载

只需下载自己系统对应的压缩包，解压后即可按下方说明使用，无须下载另一平台或完整仓库。

| 系统 | 下载 | 解压后的启动入口 |
| --- | --- | --- |
| Windows（推荐） | [下载 Windows 版 ZIP](https://github.com/xisusu-mutu/szu-campus-keepalive/releases/latest/download/szu-campus-keepalive-windows-app.zip) | 双击 `校园网保活.exe`，无需安装 Python |
| Windows 脚本版 | [下载 Python 脚本 ZIP](https://github.com/xisusu-mutu/szu-campus-keepalive/releases/latest/download/szu-campus-keepalive-windows.zip) | 双击 `启动校园网保活.vbs`，需要 Python 3.10+ |
| Linux | [下载 Linux 版 tar.gz](https://github.com/xisusu-mutu/szu-campus-keepalive/releases/latest/download/szu-campus-keepalive-linux.tar.gz) | `python3 campus_linux.py install --desktop --open` |

各个包只包含对应平台的程序和说明。[所有版本](https://github.com/xisusu-mutu/szu-campus-keepalive/releases) 页面中的 `Source code` 是完整源码。

| | Windows 桌面版 | Linux 版 |
| --- | --- | --- |
| 界面 | Tkinter 窗口与系统托盘 | 应用图标打开网页面板，也支持 SSH 隧道访问 |
| 后台与自启 | 系统托盘、用户登录启动项 | systemd 用户服务、Linger 开机运行 |
| 密码保存 | Windows DPAPI | Fernet |

## 功能

- 自动识别教学区与宿舍区，也可手动选择认证区域。
- 分别显示校园网认证和外网连接结果，认证成功但外网不可用时也能看出来。
- 界面分为“概览”“账号与设置”“日志”，连接详情可以展开查看。
- 保活间隔为 0.5～1440 分钟，默认 15 分钟。
- 其他账号在线时继续保活，按同一间隔等待检查；对方离线后再登录，不注销或替换其他账号。
- 开机启动状态与复选框，支持开始、停止和立即检查。
- Windows 托盘运行，Linux 后台服务与桌面入口。
- 带时间戳的运行日志和日志轮转。
- 网络地址或路由变化、电脑从休眠恢复后，会提前检查连接。

## Windows 环境与启动

推荐下载 Windows 版 ZIP，完整解压后双击 `校园网保活.exe`。它自带运行环境，不需要安装 Python、Anaconda 或浏览器驱动。保留同目录下的 `_internal` 文件夹。

首次打开会进入“账号与设置”。填写账号、密码、认证区域和间隔，点击“开始保活”。之后可在“概览”查看状态，在“日志”查看每次检查的结果。

脚本版需要 Python 3.10+ 和 Tkinter。双击 `启动校园网保活.vbs`，或在脚本目录打开 PowerShell：

```powershell
python .\campus_keepalive.py
```

脚本版会自动查找可用的 Python，不要求 Anaconda 或固定的安装目录。

双击 EXE 或 VBS 不显示命令行窗口。脚本版启动失败时，可用 `排错启动.bat` 查看原因。关闭排错窗口后，已启动的保活程序会继续运行。启动记录在 `data/launcher.log`。

已有保存的账号密码时，首次使用本版本会自动开始保活；以后普通启动和开机自启都会恢复上次的保活开关。缺少账号或密码时只在日志里提示，填写后点击“开始保活”即可保存并开始。

勾选“开机自动保活”会保存当前设置，并立即开启保活。点击“停止保活”会记住关闭状态；直接退出程序不会关闭记住的开关。需要覆盖上次的停止状态时，也可使用 `python .\campus_keepalive.py --start`。

| 操作 | 用途 |
| --- | --- |
| 窗口右上角 × | 隐藏到托盘 |
| 托盘“显示窗口” | 恢复界面 |
| “停止保活” | 停止定时检查，并在下次启动时保持停止 |
| 勾选“开机自动保活” | 保存设置、开启自启，并立即开启保活 |
| 托盘或“程序”菜单的“退出程序” | 退出进程并保留保活开关，下次启动按原状态恢复 |

移动程序后，在新位置重新设置开机启动。EXE 版启动报错时，先确认压缩包已完整解压、`_internal` 文件夹没有被移动；脚本版可用 `排错启动.bat` 查看错误。

完整操作见 [Windows 使用说明](outputs/使用说明.md)。

## Linux 环境与启动

学校官方说明与下载入口：**[教学办公区Linux用户脚本认证指南（深圳大学信息中心）](https://www1.szu.edu.cn/nc/view.asp?id=639)**。

按 [Linux 使用说明](linux/README.md) 准备 Python 3.10+、依赖和官方 `portal` 客户端。官方客户端适用于 Linux x86-64。

下载 Linux 版并解压，在解压后的程序目录，以当前用户执行：

```bash
python3 campus_linux.py install --desktop --open
```

以后在应用菜单搜索 **SZU 校园网保活**，或双击桌面快捷方式，即可打开面板。首次填写账号、密码和间隔，保存后前往“概览”点击“开始保活”；需要自启时勾选复选框。桌面快捷方式首次启动可能需要右键选择“允许启动”。

无图形桌面的主机使用命令行：

```bash
python3 campus_linux.py portal-info
python3 campus_linux.py configure
python3 campus_linux.py install --enable --start
```

后台服务需要 systemd 用户管理器，免登录开机运行需启用 Linger。默认面板地址为 `http://127.0.0.1:8765`；远程访问、日常控制和卸载命令见 [Linux 使用说明](linux/README.md)。

## 配置与日志

“校园网认证”来自学校认证接口，“外网连接”来自独立的 HTTP 检查。认证成功但外网检查失败时，可以打开网页确认网络是否正常；程序不会因此注销账号。

Windows 运行数据位于程序目录内的 `data/`：

- `settings.json`：账号、加密密码、区域与间隔。
- `run_state.json`：上次的保活开关，不包含账号密码。
- `keepalive.log` 及轮转文件：运行日志。

Linux 配置位于 `~/.config/szu-campus-keepalive/`，日志和状态位于 `~/.local/state/szu-campus-keepalive/`。完整文件列表见 [Linux 配置与日志](linux/README.md#配置与日志)。

## 更新

- Windows：从菜单退出程序，解压新版，保留或复制原来的 `data/` 文件夹，再启动。如果换了目录或从脚本版切换到 EXE 版，重新勾选开机启动。
- Linux：退出后台后，用新 Linux 包覆盖原程序目录，再按 [Linux 使用说明](linux/README.md#更新排错与卸载) 重新安装并启动服务。账号和状态保存在用户目录，不在下载包内。

如果从源码运行，Windows 入口位于 `outputs/`，Linux 入口位于 `linux/`；上面的命令均在各自入口所在目录执行。


