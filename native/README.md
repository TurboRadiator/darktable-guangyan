# 光颜原生版安装与排查

Windows x64 和 Apple 芯片 Mac 分别使用各自的安装入口。两者都在独立的 Python 3.12 环境中运行工作台，用同一套修图代码和三份 MediaPipe 模型。首次安装需要网络。安装后可以离线修图。

## 安装前

1. 安装带 Lua 的 [darktable](https://www.darktable.org/install/)。先正常启动一次再完整退出。适配以 darktable 5.6.2 为基准，官方构建的 [Windows 依赖](https://github.com/darktable-org/darktable/blob/release-5.6.2/packaging/windows/README.md) 和 [macOS 依赖](https://github.com/darktable-org/darktable/blob/release-5.6.2/.ci/Brewfile) 都包含 Lua 5.4。第三方构建请用 `darktable --version` 确认 Lua 已启用。
2. 安装与当前系统及处理器匹配的 [Miniforge3](https://github.com/conda-forge/miniforge#download)，建议选当前用户和默认目录。无需预装独立 Python、GTK、Perl 或 ExifTool。
3. 将源码包完整解压至长期保留、当前用户可写的本地目录。不要在压缩包内直接运行。以下命令从解压后的仓库根目录执行。

## Windows x64

建议使用 Windows 10 或 11 的 x64 版本和 Miniforge3-Windows-x86_64。为兼容 Windows 命令行，插件和运行环境路径请避开百分号、感叹号和双引号。建议使用简短目录，如 `C:\PhotoTools\Guangyan`。照片可保留原名。

双击 `native\install-windows.cmd` 或在 Miniforge Prompt 执行以下命令。

```bat
native\install-windows.cmd
native\install-windows.cmd --verify
```

脚本将运行环境装在 `%LOCALAPPDATA%\Guangyan\runtime-04`。原生工作进程独立指定 GTK 的 DLL、字体配置和类型库位置，并通过 Perl 直接运行环境内的 ExifTool，照片路径不用经过批处理文件。若找不到 Miniforge，在 Miniforge Prompt 中重试。Windows ARM64 暂不在此安装清单内。

## macOS 15 及以上，Apple 芯片

使用 Miniforge3-MacOSX-arm64。打开普通终端，先确认 `uname -m` 输出 `arm64`。若显示 `x86_64`，请检查是否通过 Rosetta 运行终端。

```bash
bash native/install-macos.command
bash native/install-macos.command --verify
```

运行环境位于 `~/.local/share/guangyan/runtime-04`。工作进程使用环境内的 GTK 动态库、类型库和 LittleCMS，不依赖 Finder 的终端激活状态。若 Miniforge 在非默认位置，先运行 `conda activate base`。安装包按 [MediaPipe 0.10.35 的可用 wheel](https://pypi.org/project/mediapipe/0.10.35/#files) 与 OpenCV 依赖选择，暂不支持 Intel Mac。

## 初次使用

看到模型自检和安装成功后，重新打开 darktable。在暗房左栏或灯箱右栏展开「光颜 · AI 人像精修」，打开工作台。建议先在一张可写目录中的照片副本上测试。将曝光或滤镜轻调后，选择 16 位 PNG 或 TIFF，保存并确认副本出现在原片旁。若批处理，请先检查首张的蒙版和导出结果。

安装器调用 [PyGObject 官方文档介绍的 Conda 安装方式](https://pygobject.gnome.org/getting_started.html#conda)，使用 [environment.yml](environment.yml) 中的 GTK 3 依赖，并按 [requirements.txt](requirements.txt) 的 SHA-256 安装对应平台的 19 个 Python 包。三个公开模型在 [sources.json](../sources.json) 中登记哈希。已有 Linux 运行库不会被原生版加载。安装器在确认 GTK、16 位 ICC 转换、16 位 PNG 编解码、ExifTool 和模型推理后，才会更新 `luarc`。

## 更新、诊断和卸载

从 v0.5.12 开始，工作台和一键自然精修会在启动前[检查更新](../README.md#检查更新)。请把插件放在当前用户可写的目录。确认更新后，光颜沿用现有的 Miniforge 环境和模型。若首次从旧版升级、更新器提示依赖变化或需要更换启动器，请下载并解压新版源码，重新运行对应的安装命令，再重启 darktable。保留自定义配置目录的 `--config` 参数。

在相应系统的安装命令后追加选项即可。自定义目录请在安装、检查和卸载时传入相同的 `--config`。

| 选项 | 行为 |
|---|---|
| 无参数 | 部署或更新专用运行环境，校验依赖、模型，更新启动块。保留已有自定义配置，修改前备份原 luarc |
| `--config "目录"` | 选择 darktable 配置目录，传入目录本身，不能传入 luarc 文件名 |
| `--verify` | 离线自检已安装的环境、模型与启动项，不更新配置 |
| `--diagnose` | 输出经过筛选的本地诊断记录并运行离线自检 |
| `--offline` | 使用已有依赖和模型，重新挂接当前目录，可用于移动插件后的修复 |
| `--uninstall` | 只移除启动块，保留照片、模型、环境和个人配方 |

例如，在 Windows 的 Miniforge Prompt 中执行 `native\install-windows.cmd --diagnose`，在 Mac 的终端中执行 `bash native/install-macos.command --diagnose`。记录位于 [darktable 用户配置目录](https://docs.darktable.org/usermanual/5.6/en/preferences-settings/config-directory/)，Windows 默认为 `%LOCALAPPDATA%\darktable`，macOS 默认为 `~/.config/darktable`。工作进程与安装记录为 `guangyan.log`，Lua 启动记录为 `guangyan-launch.log`。对外反馈前检查终端输出，建议仅分享排查所需的阶段、版本、错误类型和错误码。包管理器完整输出可能包含本机路径。

**看不到面板时**，请检查 `--config` 是否对应当前用户和实例，并留意配置目录中的 `lua/tools/script_manager.lua`。根据 [darktable 5.6 的 Lua 启动规则](https://docs.darktable.org/usermanual/5.6/en/lua/basic-principles/)，已有旧版脚本管理器时可能跳过 `luarc`。光颜不会自动删除旧脚本。若提示运行环境目录不完整，请先确认目标确实是本安装器的目录，备份或移走不完整的环境后重试。

## 测试范围

`python -B native/test_native.py` 用标准库检查架构识别、安装与更新命令、离线模式、路径选择、日志脱敏和库文件定位。它使用模拟的安装步骤，无需真实图库和桌面会话。两种目标平台的 Conda 清单解析和 PyPI wheel 哈希已在 Linux 上交叉检查。Windows x64 的原生依赖、模型、工作台和处理脚本已在 GitHub 托管环境运行，详见[测试记录](../TESTING.md)。macOS 原生任务执行状态请查运行记录。两个系统的完整 darktable 窗口、权限提示、缩放与导入体验仍须在各自系统验证。自动化记录可查看 [桌面兼容性检查](https://github.com/TurboRadiator/darktable-guangyan/actions/workflows/desktop.yml)。
