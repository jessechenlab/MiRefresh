# MiRefresh — 小米笔记本刷新率自动调节器

![icon](assets/app_icon_v2.png)

**MiRefresh** 是一款专为小米笔记本设计的屏幕刷新率自动切换工具。它会根据电源状态自动调节屏幕刷新率，兼顾流畅与续航：

- **插电（AC）** → 自动切换到 **120Hz**（高刷流畅）
- **离电（DC）** → 自动切换到 **60Hz**（省电，延长续航）

程序在系统托盘后台运行，插拔电源时自动切换，无需任何手动操作。

---

## 功能特性

- ⚡ **自动切换**：根据插电/离电状态自动在 60Hz 与 120Hz 间切换，省心省电
- 🎨 **状态图标**：托盘图标随刷新率实时变化——绿屏 60hz（省电）/ 橙屏 120hz（流畅），一眼可辨
- 🖱️ **手动切换**：特殊情况下可在托盘菜单中手动锁定 120Hz 或 60Hz
- 🚀 **开机自启**：托盘菜单中一键勾选「系统启动时运行」
- 📄 **单文件程序**：打包为自包含的单个 exe，双击即用，无需安装依赖
- 🛡️ **防抖保护**：电源状态需连续确认稳定才切换，过滤插电/离电抖动，避免反复闪屏
- 🔄 **失败回滚**：刷新率切换失败或验证未通过时自动恢复原刷新率，防止显示异常
- 🖥️ **全屏延迟**：全屏看视频/演示/游戏时，切换延迟到退出全屏后再执行，不打断画面
- 🔔 **更新检查**：启动时自动检查 GitHub 新版本，发现更新托盘提示

## 托盘菜单

```
☑ 系统启动时运行
──────────────
MiRefresh: DC 60Hz        ← 当前状态
──────────────
立即按当前电源重新应用
手动切换到 120Hz
手动切换到 60Hz
──────────────
退出
```

## 安装使用

**方式一：直接运行（推荐）**

从 [Releases](https://github.com/) 页面下载 `MiRefresh.exe`，双击即可运行，程序会在右下角托盘显示图标。

**方式二：安装并设置开机自启**

双击运行 `scripts/安装_开机自启.bat`，程序会复制到本地目录并写入开机自启。

## 自定义刷新率档位

默认 插电=120Hz、离电=60Hz。如需调整，编辑 `%APPDATA%\MiRefresh\config.ini`：

```ini
[refresh]
ac_hz = 120
dc_hz = 60
```

修改后重启程序生效。

## 从源码构建

需要 Python 3.8+，安装依赖：

```bash
pip install pyinstaller pystray pillow
```

打包为单文件 exe：

```bash
pyinstaller --noconsole --onefile --name MiRefresh \
  --icon assets/app_icon_v2.ico \
  --add-data "assets/tray_60.png;." \
  --add-data "assets/tray_120.png;." \
  src/refresh_guard.py
```

> 若打包时遇到 `ffi-8.dll` 缺失，请在命令中追加 `--add-binary "<Python路径>\Library\bin\ffi-8.dll;."`

## 系统要求

- 小米笔记本（已验证 Xiaomi Book Pro 14 / TM2424）
- Windows 10 / 11
- 支持 60Hz / 120Hz 双档刷新率的内置屏幕

## 目录结构

```
MiRefresh/
├── src/                  # Python 源码
│   └── refresh_guard.py
├── assets/               # 图标与素材
├── scripts/              # 安装/卸载脚本
└── release/              # 打包产物（通过 GitHub Releases 发布）
```

## 许可证

[MIT](LICENSE)

## 免责声明

本工具仅通过系统标准 API（`ChangeDisplaySettingsEx`）切换刷新率，不修改系统文件、不联网、不上传任何数据。请按设备实际情况使用。
