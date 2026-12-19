# 光颜 · Guangyan for darktable

Local portrait retouching for darktable on Linux. A Lua panel opens a GTK editor with face and pose tracking, skin retouching, colour grading, manual brushes and batch processing. The interface is currently in Simplified Chinese. All image processing stays on your computer.

**v0.1.2 · Linux x86-64 · darktable Flatpak · GPL-3.0-or-later**

光颜把人像精修接到 darktable 的暗房和灯箱里。打开照片后，点击「打开光颜工作台」，就能在同一张图上试妆、调脸型、校正体态、套滤镜和比较原图。点击「保存副本」会在原片旁边生成 PNG，导回当前图库并与原片分组。

[所有控件](CONTROLS.md) · [验证记录](TESTING.md) · [第三方依赖和模型](THIRD_PARTY.md) · [许可证](LICENSE)

**v0.1.2** 自动按 darktable 的语言偏好选择可用的 UTF-8 区域设置。例如简体中文用 `zh_CN.UTF-8`，繁体中文可用 `zh_TW.UTF-8`，美式英语用 `en_US.UTF-8`。缺少对应语言包时会依次尝试其他偏好，最后使用 `C.UTF-8`。这只影响光颜子进程。GTK 系统按钮可跟随语言，光颜自有面板仍使用简体中文。文件名按原始字节传递，无需改名或修改系统编码。

通过 Git 安装的用户在原目录运行 `git pull --ff-only` 和 `python3 install.py --verify` 即可。旧窗口可以继续使用，下次启动会加载新版 Lua 面板。

## 安装和卸载

测试环境为 Ubuntu 24.04 x86-64、Flathub 的 darktable 5.6.2、Lua API 9.7 和 GNOME 51 运行时中的 Python 3.14、GTK 3。需要主机有 Python 3、Flatpak 和 Git。其他软件包格式及平台尚未测试。

将仓库放在 darktable 有权读取且长期保留的位置。首次安装会下载 16 个 Python 包和 3 个模型，按清单校验 SHA-256，解包后约占 335 MiB。无需 sudo，无需系统 pip，无需把照片交给在线服务。

```bash
git clone https://github.com/TurboRadiator/darktable-guangyan.git
cd darktable-guangyan
python3 install.py
python3 install.py --verify
```

完全退出并重新打开 darktable。暗房左栏在「图片信息」附近，灯箱右栏在「导出」附近，展开 **光颜 · AI 人像精修**。如果启动时打不开面板，检查插件目录是否挂载、Flatpak 能否访问、Lua 是否启用，再运行上面的验证命令。

脚本只在当前用户的 darktable 配置 `luarc` 添加可识别的启动块。已有配置在改动前会备份。运行 `python3 install.py --uninstall` 并重启即可移除启动项。照片、依赖和个人配方会保留。依赖完整时可用 `python3 install.py --offline` 重新挂接移动后的目录。

## 常用流程

- **一键自然精修** 直接磨皮、淡纹、匀肤、轻度重塑和提拉。没有识别到脸且画面未变时，跳过该图。
- **打开光颜工作台** 默认从自然精修开始。想只套滤镜时，先点「全部重置」。在「面部重塑」里调自动重塑和瘦脸，或在「自动美体」「姿态优化」里分别处理肩、腰、手臂和腿。
- **看细节** 用滚轮缩放，拖动平移。按空格查看原图，点「分屏」拖动分隔线。Ctrl+Z 撤销，Ctrl+Y 重做，Ctrl+S 确认。局部笔刷在裁剪前的画面上绘制，切换分类后恢复构图。
- **合影和批量** 可以按画面从左到右选脸，也可以选最大脸。灯箱多选后，工作台以首张预览，保存时逐张重新识别。选脸序号按每张独立计算，不追踪人物身份。全图发色、身体肤色和光效会影响其他人。局部笔迹只留在首张。
- **保存个人配方** 保留一个本机配方槽。只保存效果参数和追色统计，不保存照片、笔迹、文件路径、文字或选脸位置。

## 功能范围

| 类别 | 提供的操作 |
|---|---|
| 肤质和妆容 | 磨皮、肌理、淡斑、去油、分区淡纹、眼周、肤色、补光、眼妆、唇颊、白牙、发色 |
| 脸型 | 面部重塑、眉眼鼻唇、两侧轮廓、额头、太阳穴、苹果肌、丰盈、提拉和颅顶 |
| 美体 | 瘦身、腰胯、肩颈、手臂、腿型、双肩平衡、头肩对齐、躯干回正 |
| 调色 | 28 款原创滤镜、12 套配方、分区明暗、八色 HSL、四通道三点曲线、胶片和人像光效 |
| 创作 | 局部消除和变形、马赛克、涂鸦、参考图追色、换背景、裁剪、边框、文字、图片贴纸、2 至 9 张拼图 |

检测、姿态和人物分割使用 [MediaPipe](https://github.com/google-ai-edge/mediapipe)，像素运算使用 [OpenCV](https://github.com/opencv/opencv)、NumPy 和 [Pillow](https://github.com/python-pillow/Pillow)。插件实现了本地形变、遮罩、肤质处理与原创配色。功能范围参考了[醒图的公开产品说明](https://apps.apple.com/cn/app/id1500526240?platform=mac)。本项目独立开发，无商业产品代码、专属 LUT、会员素材或官方合作关系。

## 输出与边界

1. darktable 先将当前处理结果渲染为临时 8 位 RGB PNG。工作台用最长边 1550 像素的预览，保存时基于完整渲染图重新计算。裁剪、证件照和拼图可以改变尺寸。拼图限制最长边 8192 像素、总像素 2400 万。
2. 输出是嵌入 sRGB 配置的 8 位 PNG，命名如 `photo-光颜.png`。重名会递增编号，需原目录可写。原片保持不变。副本会继承星级，原始 EXIF、地理位置和 RAW 可调历史不随像素复制。建议在 darktable 中先调好曝光和白平衡。
3. 小脸、侧脸、遮挡、眼镜、宽松衣物与相邻人物可能影响定位。丰盈、提拉和姿态调整使用二维局部变形。轮廓附近的直线可能跟着弯曲。消除笔适合小瑕疵，背景替换依赖分割精度。参考图追色根据统计分布计算。没有生成式补画、三维换姿、云模板、视频编辑或完整商业素材库。证件照选项只设置像素尺寸。
4. 安装器从上游直接获取依赖。运行时无需联网，也不需要给 Flatpak 开通宿主机命令执行权限。若运行时 Python 主次版本变化，需重新核对安装清单。
