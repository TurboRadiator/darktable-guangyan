<div align="center">

# 光颜 · Guangyan

**darktable 的本地人像工作台**

人像精修　·　胶片与相机模拟　·　16 位副本　·　批量处理

[安装](#安装)　／　[第一张照片](#第一张照片)　／　[检查更新](#检查更新)　／　[下颌线微调](#下颌线微调)　／　[导出与隐私](#导出与隐私)　／　[English](#english-quick-start)

</div>

先在 darktable 暗房调好曝光和白平衡，再打开光颜处理肤质、脸型、体态和色彩。保存时，光颜在原片旁写入全尺寸副本，darktable 自动导入副本并将它与原片分组，沿用原片的星级。**原片保持不变，照片在本机处理。**

Guangyan brings offline portrait editing and batch processing to darktable. The interface is in Simplified Chinese. [English quick start](#english-quick-start)

**v0.5.12 · 启动前检查更新**

打开工作台或使用一键自然精修时，光颜会先向 GitHub 查询版本。有新版时可以查看更新说明，选择 **立即更新** 或 **暂不更新**。安装成功后，当前操作直接使用新版。离线也能继续修图。[检查方式与回退步骤](#检查更新)

**v0.5.11 · 瘦脸边缘与耳饰保护**

修复了亮背景前瘦脸时，原来的脸缘被一块块贴回、形成锯齿的问题。已有成片需要从原片重新精修。新版保留两种处理方式，便于在同一张照片上对比。

| 在「面部重塑」中保留「背景保护」 | 脸颊和耳饰如何移动 |
|---|---|
| **B · 开启 AI 非皮肤保护**，一键自然精修默认使用 | 只用附近脸部皮肤估算贴脸细饰的整体移动量，尽量保持耳环的弧度。磨皮、匀肤和淡纹也会排除识别到的非皮肤样本。 |
| **A · 关闭 AI 非皮肤保护** | 脸颊和贴脸细节随同一片区域连续移动，沿用原来的肤质取样。识别不准时可切换对照。 |

「肤质精修」和「面部重塑」中的 AI 开关同步。两种方式都允许轮廓附近的一小圈随人物移动。耳饰可能随脸平移，建议在 100% 查看细链、发丝与脸缘相接的地方。所有识别均在本机完成，沿用已安装的模型。[查看实测和限制](TESTING.md)

**v0.5.10 · 原片离线时恢复工作台**

光台能显示缩略图时，原片仍可能在未连接的存储卡上。单张打开工作台遇到这种情况，接回存储卡后点 **重试原片**，就能沿用原来的图库记录。也可以点 **选择本机照片…**，确认导入并打开所选文件。光颜不会用缩略图替代原片。

多选或使用「一键自然精修」时，光颜会跳过不可读的原片，继续处理其余照片。批量调节从第一张可用照片开始。

## 下颌线微调

**v0.5.9 · 35＋65 保持原样，双满档加强下巴正下方的收紧**

在 **面部重塑** 中取消勾选 **仅淡化重影**，点 **试用组合**，从减双下巴 35、去除赘肉 65 开始。想把下巴下方的阴影收得更窄，可以把两项一起调到 85，再试 100。两项都超过 65 时，光颜才会逐渐加强中央阴影区的收紧。单独调一项和「仅淡化重影」沿用原效果。

按住空格，对照下巴尖、两侧下颌线和颈纹的间距。新增提拉向两侧和脖子方向逐渐减到零。若横纹紧贴下巴，请先检查下颌锚点，或只淡化亮边。

侧光下，下巴旁的细亮线可能在靠近头发时变成一小片反光。光颜会沿下颌线检查相邻皮肤的明暗变化，只在检测到反光的地方柔化过渡。两侧分别判断，发丝和衣领不参与取样。想保留原来的下巴形状，先试 **下颌去重影**，再按住空格检查原图。

| 想保留什么 | 操作 |
| --- | --- |
| 保留原来的下巴和颈部形状 | 点 **一键预设 → 下颌去重影**。强度 80，只压低下颌下方的第二道亮带。它会替换当前效果配方，保留选脸、手动锚点和画笔。 |
| 保留已经调好的参数 | 进入 **面部重塑**，勾选 **仅淡化重影**。两项强度取较大值。其他塑形仍然生效，可在「完整预览」检查。 |
| 同时收紧下颌下方的褶皱和隆起 | 取消勾选「仅淡化重影」。**减双下巴**处理较窄的褶皱，**去除赘肉**收紧较宽的区域。「试用组合」将两项设为 35 和 65。 |

![下颌去重影预设，减双下巴 80，去除赘肉 0，勾选仅淡化重影](docs/jaw-guide.svg)

1. **找到下颌。** 打开工作台，点「面部重塑」→「编辑下颌线」→「定位下颌」。合影可以先从右上角选定一个人。
2. **贴合轮廓。** 让中央金点对准下巴尖，沿下颌与颈部的交界排好两侧的点。如果亮边被保护线挡住，先重置锚点，再只移动附近的点，让亮边落在颈部一侧。
3. **检查局部。** 拖动锚点和滑杆时，画面会连续更新。用「按住隐藏锚点」检查边缘，按住空格看原图。
4. **检查全图。** 勾选「完整预览」后，磨皮、瘦脸、调色和构图一起显示，两项强度仍可调。取消勾选可继续拖动锚点。点「完成编辑」或按 `Esc` 返回面部重塑。保存时会应用全部调节，照片不含辅助线和圆点。

| 想做的调整 | 操作 |
| --- | --- |
| 还原一个点 | 双击该点。一次拖动只需撤销一次，`Ctrl+Z` 撤销，`Ctrl+Y` 重做。 |
| 还原整条线 | 点「重置锚点」恢复当前所选人物的自动轮廓，保留两项强度。 |
| 只改褶皱强度 | 点「减双下巴 70」保留去除赘肉和其他设置。选用「一键预设」中的「下颌清晰」会替换原来整套效果参数。 |

> 编辑锚点时默认只预览下颌两项，以便在裁剪和形变前校准位置。手动锚点只在当前照片的本次编辑中有效。保存配方与批量处理会沿用模式和强度，下一张重新识别下颌线。

## 安装

| 系统 | 入口 |
| --- | --- |
| Linux x86-64 · Flatpak | [Flatpak 安装命令](#linux-flatpak) |
| Windows x64 | 安装 Miniforge3 后打开 `native\install-windows.cmd` |
| macOS 15+ · Apple 芯片 | 安装 arm64 Miniforge3 后运行 `bash native/install-macos.command` |

原生版的依赖、安装、自检、路径和已测范围详见 [Windows / macOS 说明](native/README.md)。桌面集成在 Linux 实测。三种版本均需 darktable 启用 Lua。首次安装或手动更换基础版本后，请完整退出并重新打开 darktable。

### Linux Flatpak

光颜在 [Flathub 版 darktable](https://flathub.org/apps/org.darktable.Darktable) 内运行。主机需要 Git、Python 3 和 Flatpak。安装器会检查 **darktable 沙箱内的 Python 是否为 3.14**，以及运行环境是否为 x86-64。无需更换系统 Python。

项目在 Ubuntu 24.04、darktable 5.6.2、Lua API 9.7 和 GNOME 51 运行时上做过测试。运行时还需提供 GTK 3、PyGObject、Cairo、LittleCMS 2 和 ExifTool。其他 Linux 打包方式尚未验证。

如果已配置 Flathub，但还没有安装 Flatpak 版 darktable，先运行下面的命令。已有 Flatpak 版的用户可以跳过这一步。

```bash
flatpak install flathub org.darktable.Darktable
```

从一个打算长期保留、darktable 能读取的位置运行以下命令。安装后请保留 `darktable-guangyan` 目录，darktable 每次启动都会从这里加载插件。

```bash
git clone https://github.com/TurboRadiator/darktable-guangyan.git
cd darktable-guangyan
python3 install.py
python3 install.py --verify
```

首次安装会下载 16 个 Python 包和 3 个模型，按 [sources.json](sources.json) 校验 SHA-256。依赖解包后约占 335 MiB，放在插件目录下的 `lib/` 和 `models/`。安装插件无需 `sudo` 或系统 `pip`。安装后，照片识别和修图都在本机完成，可离线使用。

看到「启动配置正确」后，**完全退出并重新打开 darktable**。在暗房左栏「图片信息」附近，或灯箱右栏「导出」附近，展开「光颜 · AI 人像精修」。

## 第一张照片

1. 在暗房打开一张人脸清晰的照片，点「打开光颜工作台」。检测到人脸时，工作台会先套用「自然精修」。只想调色时，先点「全部重置」。
2. 用滚轮放大到眼睛和脸颊，按住空格查看修图前的画面。也可以点「分屏」，拖动分隔线比较两侧。双击滑杆可还原该项，`Ctrl+Z` 撤销，`Ctrl+Y` 重做。
3. 点右上角的格式按钮，选择输出位深和是否保留拍摄信息。默认输出 16 位 PNG，并保留可用的 GPS 位置。准备公开分享时，可取消勾选「保留原片元数据（含 GPS 位置）」。
4. 点「保存副本」或按 `Ctrl+S`。例如，原片 `DSC01234.ARW` 旁会出现 `DSC01234-光颜.png`。再次保存会生成 `DSC01234-光颜-2.png`。即使只改格式，工作台也会导出副本。

如果无需预览，面板上的「一键自然精修」会直接应用磨皮、淡纹、匀肤、轻度重塑和提拉等调整，按默认设置保存。处理后像素没有变化的照片会被跳过。需要改格式或关闭元数据复制时，请使用工作台。

## 常用工具

[全部控件](CONTROLS.md)　·　[批量处理](#批量处理)　·　[胶片与相机](#胶片与相机)　·　[机型标定](CALIBRATION.md)　·　[诊断](#本地诊断)　·　[常见问题](#常见问题)

| 你想做什么 | 在工作台中怎么做 |
| --- | --- |
| 保留皮肤纹理 | 从「一键预设」中的「原生肌理」开始，在「肤质精修」里微调磨皮和肌理。用「局部画笔」的消除笔处理小瑕疵。 |
| 调整下颌线 | 打开「面部重塑」中的「编辑下颌线」，可分别修正左右两侧。[查看图解](#下颌线微调) |
| 调整肩颈和姿态 | 用「自动美体」调整肩颈、腰胯和四肢，用「姿态优化」调整双肩平衡和躯干。检查人物旁的门框、栏杆等直线。 |
| 给脸部补光 | 在「面部光影」中先试 +10 到 +25。光照沿面部轮廓连续过渡，可单独调整高光、鼻影等。 |
| 试妆 | 在「唇颊与牙齿」中试用淡杏、豆沙或冷莓，再微调腮红、唇色和各自的色调。这三个快捷组合保留原来的光线、滤镜和形变。 |
| 调整肤色与光线 | 试用 28 款滤镜，或用八色 HSL 分别调节色相、饱和度和明度。还可以用曲线、人像光效和参考图追色。 |
| 拼图或排版 | 在「构图与创作」中裁剪、加边框、文字和贴纸。拼图可加入 1 至 8 张附图，只有主图应用当前人像和调色参数。 |

「面部重塑」中的「背景保护」默认开启，作用于自动人像和体态变形。手动画笔、全图滤镜和主动换背景仍会改变对应区域。局部画笔在裁剪前的画面上工作，按住中键可平移，切换到其他分组会恢复构图。

侧脸、眼镜反光、多人遮挡和宽松衣物都可能影响定位。脸型和姿态调整使用二维变形，消除笔适合小范围修补。光颜不提供生成式补画、三维换姿或视频编辑。换背景时请检查发丝边缘。证件照选项只设置像素尺寸。所有 13 套预设、工具名称和滑杆范围见[控件索引](CONTROLS.md)。

## 批量处理

在灯箱多选照片，打开工作台，在首张照片上预览并调节。点「同步保存」后，光颜会逐张重新识别人脸和姿态，把同一组参数应用到每张照片。输出格式和元数据开关对整批生效，位置等拍摄信息逐张读取。

| 操作 | 会沿用什么 |
| --- | --- |
| 在合影中选脸 | 可选「全部人物」「最大人脸」或从左到右的序号。若两人互换位置，下一张的第 1 张脸就换了人。发色、身体肤色和全图光效仍可能影响其他人。 |
| 同步到其余照片 | 会沿用所选的参数和本次导入的外部色表。画笔笔迹和手动下颌锚点只用于首张，后续照片使用各自检测到的轮廓。 |
| 下次继续使用 | 在「一键预设」的「我的配方」中点「保存当前参数」，下次点「载入上次保存」。本机只保留一套个人配方，包含效果参数和追色统计，不含照片、笔迹、手动锚点、文字、文件路径或选脸位置。 |

## 胶片与相机

工作台左侧打开「胶片与相机」，在右侧下拉框切换系列。点缩略图预览，用「模拟强度」混合原图与效果。一次可使用一种内置风格或外部色表，也可以再叠加普通滤镜。若只想调色，请先点「全部重置」。

公开版含 81 款模拟。新加入 27 款胶片光谱模型、4 款开源富士 LUT，以及 2 款哈苏 X2D II 机内 JPEG 与 Phocus 默认 SDR 的实测互转表。旧版 48 款创意效果仍可使用。[来源、适用条件与测试误差](CALIBRATION.md) · [旧版配方](LUTS.md)

多机身混用时，可先在「输入标定」中选择按机型校色。插件默认关闭附加校正。内置四款机型的实验性色卡数据，也支持从自己的 RAW 照片取样 24 色卡。同步保存按每张照片的厂商和型号匹配。找不到色卡时保留 darktable 显影结果，仍可使用后续模拟。只有光照、曝光和显影都与色卡一致时才建议选「含灰阶」。

要在不同软件间复用配色，可以用「导入 .cube」和「导出 .cube」交换 3D LUT（三维颜色查找表）。请选择适用于非线性 sRGB 正片的色表，白点 D65，输入范围 0 至 1。光颜支持 2 至 256 阶三线性插值。用于 Log、负片反相或带一维预处理曲线的色表需要先转换。

导出只包含当前模拟和强度。例如把「日光 200」设为 40% 后导出，再导入时强度会设为 100%，因为色表已经包含这 40% 的效果。输入标定可在自己的面板单独导出。其他滤镜、美颜、画笔和构图不会写入 `.cube`。

## 导出与隐私

| 输出 | 每通道位深 | 适用场景 |
| --- | --- | --- |
| PNG（默认） | 16 位 | 无损保存，适合保留渐变和继续调色。 |
| TIFF | 16 位 | 使用 Deflate 无损压缩，适合交给支持 16 位 TIFF 的编辑器。 |
| PNG、TIFF | 8 位 | 适配只接受 8 位图像的软件。压缩无损，但量化到 8 位会减少色阶。 |
| JPG | 8 位 | 有损压缩，适合分享。使用 4:4:4 色度采样，质量范围 60 至 100，默认 95。 |

### 从 RAW 显影到全尺寸副本

darktable 先将当前显影结果以全尺寸、每通道 16 位的 RGB PNG 传给光颜。工作台预览的最长边不超过 1550 像素。保存时会在完整显影图上用 16 位 RGB 和浮点运算重新处理，显示和识别用的 8 位图不会替换主图。裁剪、旋转、边框、证件照和拼图可改变尺寸。拼图最长边不超过 8192 像素，总像素不超过 2400 万。

工作空间是非线性 sRGB。光颜保留识别到的原生 sRGB ICC 配置，使用 LittleCMS 以 16 位精度将其他带配置的 RGB 图像转换到 sRGB，未标记的图像按 sRGB 处理。写出 16 位副本后，光颜会回读位深、RGB 像素和 ICC 配置，校验通过才保存到目标文件名。

**请保留 RAW 原片。** 无损保存针对的是修图后的 RGB 像素。副本无法还原传感器马赛克数据、显影时已裁掉的高光或超出 sRGB 色域的颜色。

### 拍摄信息与位置

默认情况下，ExifTool 会复制兼容的 EXIF、GPS、IPTC、XMP 和可写的厂商注释，可能包括相机序列号。即使原片没有 GPS，光颜也会尝试使用这张照片在 darktable 图库中的坐标。取消勾选「保留原片元数据（含 GPS 位置）」可同时关闭原片信息复制和图库坐标补写，输出仍带有颜色配置。

<details>
<summary>Sony ARW 参数、元数据兼容性与读取命令</summary>

保留元数据时，光颜还会把 ExifTool 读到的 Sony ARW 拍摄与标定参数以 JSON 写到副本的 `XMP-guangyan:RawMetadata` 字段。记录可包含原始位深、黑电平、白平衡和色彩矩阵，不包含感光元件马赛克、像素偏移、旧预览或二进制私有块。

如果主机装有 ExifTool，在仓库目录下运行以下命令，把示例路径换成实际副本路径。

```bash
exiftool -config guangyan.config -b -XMP-guangyan:RawMetadata "/path/to/DSC01234-光颜.tif"
```

光颜按副本更新尺寸、方向和颜色信息，排除旧缩略图、预览、RAW 专属布局和编辑指令，不合并外部 XMP 边车文件。部分厂商私有块可能因包含旧预览而移除。部分查看器不识别 PNG 中的 IPTC。关键字段或 ARW 记录回读不一致时，光颜会中止该副本的保存。

</details>

## 本地诊断

工作台上方的 **诊断日志** 可查看、复制或保存近期记录。若工作台打不开，在 Linux 运行 `python3 install.py --diagnose`，Windows 或 macOS 参照[原生安装指引](native/README.md)给各自的安装命令加 `--diagnose`。

记录位于当前 darktable 配置目录。先看 `guangyan-launch.log` 中 darktable 显影、进程启动和图库导入的结果，再用同一 `run` 在 `guangyan.log` 中查模型、人脸数量、预览错误、渲染、元数据与保存耗时。时间统一为 UTC。日志达到约 128 KiB 和 512 KiB 时分别滚动保留一份旧记录。安装器和旧版 Lua 面板启动的工作进程也会记录自己的事件。

光颜不上传日志。工作台导出的文本仅包含筛选过的字段，排除照片、文件路径、GPS、人物特征、原始异常消息和设备序列号。分享前仍建议检查。终端和第三方程序的原始输出可能含本机路径。

## 更新与卸载

### 检查更新

从 v0.5.12 开始，选中照片后每次打开光颜工作台（含快捷键）或使用一键自然精修，插件会先读取 [GitHub 主分支的版本清单](release.json)。按主、次、修订版本号比较。一个批次只检查一次，整批使用同一版本。只打开 darktable 或拖动参数不会触发请求。

| 情况 | 光颜的处理方式 |
|---|---|
| 已是最新版，或 GitHub 暂时不可用 | 继续编辑。版本查询最多等待约 2.5 秒。 |
| 有新版本 | 显示当前版本、新版本和更新说明。按回车、关闭窗口或点「暂不更新」都沿用当前版本，下次启动再检查。 |
| 点「立即更新」 | 从同一公开仓库下载源码包，核对运行文件的 SHA-256、版本号和依赖清单。全部通过后切换版本，继续处理选中的照片。 |
| 下载、校验或写入失败 | 提示后继续使用当前版本。若新版需要新的运行环境，按下方手动更新步骤重新安装依赖。 |

**联网范围。** 检查只请求 `raw.githubusercontent.com` 上的公开清单，同意后才从 `codeload.github.com` 下载。请求不附带照片、文件名、位置、配方或日志，无需 GitHub 登录。版本清单和源码来自同一仓库，校验用于检查下载内容是否与提示的版本一致。

**完全离线。** 在 darktable 的用户配置目录（与 `luarc` 同级）创建空文件 `guangyan-no-update` 即可停用查询，移走该文件即可恢复。也可在启动 darktable 前设置环境变量 `GUANGYAN_NO_UPDATE=1`。两种方式都保留已安装的更新。

**查看版本与回退。** 打开工作台的「诊断日志」查看运行版本。更新保存在插件目录的 `.guangyan-updates/` 中，沿用基础安装的运行库、模型和本地 LUT，保留原始代码、Git 工作区和个人配方。若要回到基础版本，退出 darktable，将 `.guangyan-updates/current` 改名为 `current.bak`，下次选择「暂不更新」。改回原名即可重新使用该更新。基础版本达到或超过已下载版本时，优先使用基础版本。

### 手动更新与卸载

v0.5.11 及更早的安装需要手动升级一次。自动更新覆盖工作台和图像处理代码，基础启动器、更新器和运行环境仍由安装器维护。`--verify` 检查基础安装，启动时另行检查已下载版本。

以下命令供 Linux Flatpak 版使用。原生版请用各自的安装入口和[维护选项](native/README.md)。

安装器在当前用户的 `~/.var/app/org.darktable.Darktable/config/darktable/luarc` 中管理一段启动代码。修改已有文件前会在同一目录备份。如果使用自定义配置目录，安装、检查和卸载时都要用 `--config` 指定同一目录。

在原仓库目录运行以下命令更新并检查安装，完成后重启 darktable。

```bash
git pull --ff-only
python3 install.py
python3 install.py --verify
```

| 需要做什么 | 在仓库目录运行 |
| --- | --- |
| 离线检查依赖和启动配置，不改动配置 | `python3 install.py --verify` |
| 移动整个目录后，使用已有依赖更新启动路径 | `python3 install.py --offline` |
| 补齐缺失或损坏的依赖 | `python3 install.py` |
| 移除启动项，保留照片、依赖和个人配方 | `python3 install.py --uninstall` |

## 常见问题

| 现象 | 排查方法 |
| --- | --- |
| 安装器提示 Python 版本或架构不符 | 运行 `flatpak run --command=python3 org.darktable.Darktable --version` 查看沙箱内的版本。当前依赖锁定为 Python 3.14 和 x86-64。 |
| 找不到光颜面板 | 确认打开的是 Flatpak 版 darktable，Lua 已启用，插件所在磁盘已挂载且沙箱能读取目录。运行 `python3 install.py --verify`，再完整重启 darktable。 |
| 点击打开工作台后提示原片不可读 | 日志中 `source / unavailable` 表示原片离线或无权限。先检查存储卡、路径和读取权限。若整个文件夹已搬迁，请在光台更新原文件夹位置以保留原来的编辑历史。单独导入另一个路径下的照片不会迁移旧历史。 |
| 提示「收到旧版 8 位输入」 | 完全退出 darktable 并重新启动，加载新版 Lua 面板。只关闭工作台不会重载面板。 |
| 找不到锚点或拖动后没看到变化 | 在「面部重塑」中开启「编辑下颌线」，取消勾选「完整预览」，点「定位下颌」。至少一项强度要大于 0。头发和衣领通常会受到保护，过度侧脸或遮挡时效果会减弱或跳过。 |
| 脸部滑杆没有效果 | 查看工作台顶部检测到的人脸数量。如果为 0，可换一张人脸更大、遮挡更少的照片，或使用局部画笔。 |
| 副本保存或导入失败 | 先检查原片目录是否允许 Flatpak 写入。若提示「副本已保存，自动导入失败」，请从原目录手动导入已有副本，避免重复导出。 |

工作台自有控件使用简体中文，GTK 系统按钮可跟随语言偏好。插件会为子进程选择可用的 UTF-8 区域设置，最后回退到 `C.UTF-8`，无需修改系统编码或重命名照片。

## 测试与项目资料

<details>
<summary>维护者如何发布可检测的更新</summary>

在 `gy_log.py` 中提高 `VERSION`（如 `0.5.13`），将新增运行文件加入 Git，在项目根目录执行以下命令。说明限制在 280 字以内。把 `release.json` 和对应代码一起提交到 `main`。仅推送同一版本号的修改不会触发升级。

```bash
python3 -B tools/release.py "本次更新的主要变化"
python3 -I -B tests/check_update.py
```

更新器只安装 `gy_update.py` 中允许的运行文件。新增目录、修改启动协议或变更依赖时，先检查旧版启动器的兼容性，必要时发布手动升级指引。

</details>

[验证记录](TESTING.md) 列出了回归测试、运行方法和公开样片来源。项目在两张 Sony α7R ARW 上分别导出 16 位 PNG 和 TIFF。关闭调整时，4 份副本的 RGB 像素都与各自收到的显影图逐值一致。这项测试覆盖这两张照片的显影和导出流程，其他相机的完整 RAW 流程仍待验证。

[Lua 面板](guangyan.lua) 负责从 darktable 导出和导回照片。[工作台](studio.py) 提供预览和参数编辑。[人像检测](vision.py) 使用 MediaPipe，[渲染引擎](engine.py) 使用 OpenCV、NumPy 和 Pillow 处理图像，[导出模块](export_copy.py) 负责保存和回读校验。

光颜按 [GPL-3.0-or-later](LICENSE) 发布。[第三方说明](THIRD_PARTY.md) 列出了依赖、模型、测试素材及各自的许可。功能设计参考了[醒图的公开产品说明](https://apps.apple.com/cn/app/id1500526240?platform=mac)。本项目独立开发，与该产品无官方合作关系，不包含其代码、专属色表或会员素材。

## English quick start

**Updates since v0.5.12.** Opening the editor or starting a quick batch checks the public GitHub manifest once. Only **立即更新** downloads and activates an update. **暂不更新**, Enter or closing the prompt keeps the current version. Editing works offline. Create an empty `guangyan-no-update` file next to darktable’s `luarc` to disable checks. Older installations need one manual upgrade.

For **Windows x64** or **macOS 15+ on Apple Silicon**, install Miniforge3 and use the [native launcher](native/README.md) for your system. Run `native\install-windows.cmd` on Windows or `bash native/install-macos.command` on macOS. Append `--verify` to check the installation or `--diagnose` for offline diagnostics. See [test coverage](TESTING.md) for platform limitations.

### Linux

Guangyan runs inside the [darktable Flatpak](https://flathub.org/apps/org.darktable.Darktable) on x86-64 Linux. The installer requires Git, Python 3 and Flatpak on the host. The **Flatpak runtime** must provide Python 3.14, GTK 3 and ExifTool. The [tested setup](TESTING.md) used Ubuntu 24.04 and darktable 5.6.2.

Keep the checkout in a location darktable can read. The first install downloads and verifies 16 Python packages and three models (about 335 MiB unpacked). Editing works offline.

```bash
git clone https://github.com/TurboRadiator/darktable-guangyan.git
cd darktable-guangyan
python3 install.py
python3 install.py --verify
```

1. Restart darktable. Expand **光颜 · AI 人像精修** on the left in Darkroom or on the right in Lighttable. Click **打开光颜工作台** to open the editor.
2. If a face is detected, the editor starts with a portrait preset. Click **全部重置** to clear it. Hold Space to see the original render or use **分屏** for a split view.
3. Choose 16-bit PNG or TIFF for further editing, or 8-bit JPG for sharing. To exclude source metadata and catalog GPS coordinates, uncheck **保留原片元数据（含 GPS 位置）** in the format dialog.
4. Click **保存副本** to save an sRGB copy beside the original. The folder must be writable. The copy is grouped with the original in darktable. Keep the RAW file for future development.

### When the original is offline

Reconnect the drive and click **重试原片** to retry the same catalog entry. Use **选择本机照片…** to explicitly import and open a different local file. This leaves the old catalog entry and its edits in place. Quick and batch runs skip unavailable originals and continue with the first readable image.

### Fine-tune the jawline

For a gentle lift, turn off **仅淡化重影** and choose **试用组合**. The two controls start at 35 and 65. The lift fades out below the jaw to keep lower neck creases in place. Hold Space to compare the height and spacing of the creases. If a crease sits very close to the jaw, check the anchors or use the tone-only option.

For a stronger lift, try 85 on both sliders, then 100. Once both exceed 65, the extra lift gradually narrows the shadow directly under the chin and fades out toward the sides. The 35/65 setting, single-slider edits and tone-only mode retain their previous behavior.

In side light, a thin reflection can broaden where the jaw meets the hair. Guangyan follows the reflection into this area and feathers the brightness correction on skin. It checks each side independently so that a natural shadow can retain its shape.

Use **一键预设 → 下颌去重影** to soften a second highlight without reshaping the chin. This preset replaces the current effects. To keep them, enable **仅淡化重影** in **面部重塑**. The stronger of the two sliders sets the intensity. Other active face and body tools can still reshape the image.

Open **面部重塑 → 编辑下颌线**. Choose **定位下颌** to zoom in. Drag the 13 points along the jaw, keeping the center point at the chin tip. Double-click to reset one point or use **重置锚点** to reset the selected faces.

**减双下巴** targets the narrow crease. **去除赘肉** reduces broader fullness under the chin. Both adapt to local lighting along the jaw, reducing a second highlight while preserving broad natural shadows. Hold **按住隐藏锚点** to hide the guide. Check **完整预览** to see all edits together while adjusting both sliders. Uncheck it to move the anchors again. Press `Esc` to finish.

### Batch editing and calibration

For a batch, select several images in Lighttable and click **同步保存** after editing the first. Face positions are detected separately in each image. Brush strokes and manual jaw corrections apply only to the first image. The strength setting carries over to the batch.

Optional **输入标定** applies a camera-specific correction after darktable renders the RAW and before a look is applied. It defaults to off. Save a 24-patch chart for your model or inspect the four experimental camera records. Images with no matching record skip correction. See [measurements and limitations](CALIBRATION.md) before choosing a lookup table.

To remove the startup entry, run `python3 install.py --uninstall` in the checkout and restart darktable. This keeps your photos, downloaded dependencies and personal preset.
