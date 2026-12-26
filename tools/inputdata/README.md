# 输入端的实拍证据与复测

光颜接收 darktable 显影后的 sRGB 正片。已经做过的白平衡、曝光、输入色彩转换及场景到显示的映射都会改变色块。这里测量**特定显影条件下的剩余误差**。即使为同一台相机换了光源、曝光或显影设置，也应重新拍摄色卡验证。

## 样片和取样

[raw.pixls.us](https://raw.pixls.us/) 的[文件索引](https://raw.pixls.us/json/getrepository.php)对下列各文件单独标注 [CC0](https://creativecommons.org/publicdomain/zero/1.0/)。此处收录测量值，不含原片。各 JSON 的 `url` 与 `raw_sha256` 可定位和校验原片。使用 darktable-cli 5.6.2，独立配置，空编辑历史，无 XMP，无自定义预设，关闭 OpenCL，原分辨率 16 位 RGB PNG，ICC sRGB。样片拍摄条件来自元数据和上传说明。没有用光谱仪复测照明。

| 记录 | 相机 | RAW 编号 | 取样情况 |
|---|---|---:|---|
| [5d](5d.json) | Canon EOS 5D 初代 | 1346 | 2013 年户外 Passport，自动白平衡，ISO 400 |
| [a7ii-d65](a7ii-d65.json) | Sony ILCE-7M2 | 967 | 上传者标注 D65，自动白平衡，蓝及青色块的 R 通道中位数接近零 |
| [coolpix-a](coolpix-a.json) | Nikon COOLPIX A | 2238 | 自动白平衡，蓝色块的 R 通道中位数接近零 |
| [k3ii](k3ii.json) | Pentax K-3 II | 1376 | 机内 DNG，橙色块的 R 通道削顶，EXIF 厂商为 Ricoh Imaging |
| [a7ii-a](a7ii-a.json) | Sony ILCE-7M2 | 968 | 上传者标注 StdA，曝光与白平衡均不同，多块削顶，作为拒绝样本 |
| [em1ii](em1ii.json) | Olympus E-M1 Mark II | 1993 | 多块暗部通道截断，作为拒绝样本 |
| [d2h](d2h.json) | Nikon D2H | 5227 | 灰阶偏色且存在削顶，作为拒绝样本 |

普通 ColorChecker 面板采用 4 行 6 列，深肤色开始，黑色结束。`corners` 依次为深肤色、蓝绿、黑、白四块**中心**，坐标原点为导出图片左上角。由这四点做透视投影，取 24 个中心附近的方窗像素统计量。坐标及窗宽写入各文件。边长为 2r 的窗口覆盖中心向左、上各 r 像素，向右、下各 r−1 像素。保留各通道 5%、50%、95% 分位数以及达到 0 或 65535 的通道样本比例。`rgb` 为中位数除以 65535。插件交互式取样另用随间距变化的奇数窗，重新点击时读数可能略有差异。

按拍摄日期和 [Passport 面板标记的年代线索](https://babelcolor.com/colorchecker.htm)判断色卡版本。例如 0411 和 0813 倾向于旧版，0616 倾向于新版。此推断存在不确定性。光颜的通用 D50 参考值见 [cc_reference.py](../../cc_reference.py)。不同实物卡的制造差异、老化、反射及场景色调曲线都可产生误差。每个有效机型只采用一张照片，留出色块的结果无法证明对另一张照片或另一台同型机的准确度。

### 同机跨光照的反例

以 Sony α7 II 的日光样片 967 拟合，把同机另拍的钨丝灯样片 968 留在拟合之外。用 968 的 18 块彩色块通道中位数，走插件的 16 位查表路径，与旧版通用参考值比较。平均 ΔE00 在关闭校正时为 22.83，仅校色度时为 22.46，包含灰阶时为 18.15。尽管有所改善，结果仍明显偏离目标。968 存在削顶，快门和白平衡不同，不能将误差全归于灯光或机型。这是一项极端条件压力测试。可在下文第一条检查命令后加 `--holdout` 复算。

## 其他机型的实际覆盖

以下三个原片用于核对显影、ICC、位深和 EXIF 机型，画面没有适用的色卡。SHA-256 收录在 [verify.py](verify.py) 的 `CONTROLS`。没有据此推算第二套校色矩阵。不同机型之间不借用测量结果。

| 样片来源 | 编号 | 16 位 sRGB 导出尺寸 |
|---|---:|---:|
| [Nikon Z 5](https://raw.pixls.us/data/Nikon/Z%205/) | 4136 | 6040 × 4032 |
| [Sony ILCE-7RM5](https://raw.pixls.us/data/Sony/ILCE-7RM5/) | 6235 | 9568 × 6376 |
| [Sony ILCE-7R](https://raw.pixls.us/data/Sony/ILCE-7R/) | 846 | 7366 × 4920 |

[darktable 工单 13035](https://github.com/darktable-org/darktable/issues/13035) 中上传者提到 35 mm、1/30 秒、5000 K 的色卡，但目录中 6235 是 50 mm、1/2000 秒、自动白平衡的草地照片。不能拿这条工单给当前照片贴上色卡标签。

## 核对 RAW 输入数据

对照了 darktable 5.6.2 Flatpak 随附的 RawSpeed 机型表、[上游 RawSpeed cameras.xml](https://github.com/darktable-org/rawspeed/blob/e45d1091f5ed56d8a1485a29d49cc5300af1cfe6/data/cameras.xml) 与 [LibRaw colordata.cpp](https://github.com/LibRaw/LibRaw/blob/a8f6488f4403ea3bd8d7ec6b16e904b2e82b89b3/src/tables/colordata.cpp)。Nikon Z 5、ILCE-7RM5、ILCE-7R 和 EOS 5D 对应的九项整数逐项相同。Z 5 的 12 位和 14 位记录各自核过。两处实现可能使用相同的上游数据，数值相等只说明表项一致。黑白电平取自表的默认值，显影程序还可使用文件专属元数据。

另行检查了以下文件。它们没有打包进插件，也不会直接作用于 sRGB 像素。

- [RawTherapee 的 Nikon Z 5 DCP](https://github.com/RawTherapee/RawTherapee/blob/ed85e6628fdc7a7ef305cb8c32c7075f70111abf/rtdata/dcpprofiles/NIKON%20Z%205.dcp) 自述为 public domain，包含标准 A 光源及 D65 的矩阵、90×30×1 色相饱和度映射与直线色调曲线。D65 矩阵与 RawSpeed 表项不同。该差异不能直接解释为显示 RGB 误差。
- [RawTherapee 的 EOS 5D DCP](https://github.com/RawTherapee/RawTherapee/blob/ed85e6628fdc7a7ef305cb8c32c7075f70111abf/rtdata/dcpprofiles/Canon%20EOS%205D.dcp) 为单光源 D50，色相饱和度映射尺寸 6×6×3。此处仅检查元数据。
- [LightCraft 的 ILCE-7RM5 配置](https://github.com/storytold/lightcraft/blob/86c879155efef27fc447d9636fcc93b71ad2043e/assets/camera-profiles/ILCE-7RM5.json) 的[来源说明](https://github.com/storytold/lightcraft/blob/86c879155efef27fc447d9636fcc93b71ad2043e/assets/ATTRIBUTION.md)注明由作者用 220 组 ARW 和机内 Standard JPEG 拟合，许可为 MIT 或 Apache-2.0。JSON 记录 790,553 个样本。目标包含机内风格，因此不作为中性校色参考。

## 如何复测

先安装光颜依赖，在仓库根目录运行以下命令。只读检查不联网。第一条检查记录的一致性。

```bash
app=org.darktable.Darktable
verify="$PWD/tools/inputdata/verify.py"
flatpak run --unshare=network --command=python3 "$app" -I -B "$verify"
```

要复测原图，另建一个可由 Flatpak 读写的工作目录。在 [5d.json](5d.json) 的 `url` 下载原片，命名为 `1346.CR2`，避免带入任何同名 XMP。让下面的 `frames` 指向该目录。脚本要求使用当前 JSON 中的完整扩展名及大小写。其他样片同理，使用编号加原扩展名，例如 `967.arw`。校验器会拒绝不同尺寸、位深、模型或配置文件的图像，并严格核对统计量。不同平台或 darktable 版本的数值可能有差异。

```bash
frames="$PWD/frames"
mkdir -p "$frames/config" "$frames/cache"
flatpak run --unshare=network --command=darktable-cli "$app" \
  "$frames/1346.CR2" "$frames/1346.CR2.png" --apply-custom-presets false \
  --icc-type SRGB --verbose --core --configdir "$frames/config" \
  --cachedir "$frames/cache" --disable-opencl -t 4 \
  --conf plugins/imageio/format/png/bpp=16 \
  --conf plugins/imageio/format/png/compression=1 --conf write_sidecar_files=never
flatpak run --unshare=network --command=python3 "$app" -I -B "$verify" --frames "$frames" 5d
```

省略 `5d` 可检查七组色卡。全部十组输入和输出文件齐备时再加 `--controls`。附加 `--routing` 可核对真实 EXIF 机型匹配、带机型标签的 PNG 跳过逻辑，并在横纵各每 12 像素取一个样本，检查校正开关是否生效。要核对输入矩阵，将上文固定提交的 `colordata.cpp` 放入同一目录。另行下载上述两份 DCP 与 LightCraft 数据时，分别命名为 `NIKON Z 5.dcp`、`Canon EOS 5D.dcp`、`ilce-7rm5-lightcraft.json`，并加上 `--sources "$frames"`。这一选项先检查文件散列，随后用 ExifTool 读取 DCP 的光源、矩阵和色相表尺寸。

```bash
flatpak run --unshare=network --command=cat "$app" /app/share/darktable/rawspeed/cameras.xml > "$frames/cameras.xml"
flatpak run --unshare=network --command=python3 "$app" -I -B "$verify" \
  --matrices "$frames/cameras.xml" "$frames/colordata.cpp"
```
