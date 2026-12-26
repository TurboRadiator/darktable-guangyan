# 从同一次拍摄的 RAW 与机内 JPEG 测量显影差异

目标是估计特定相机、特定设置下，darktable 默认显影结果与同次曝光的 JPEG 之间可由全局 3D LUT 表达的差异。相机的原始传感器数据由 darktable 显影。此工具只看到显影后的非线性 sRGB 正片，白点 D65。

另有两张 [X2D II 机内 JPEG 与 Phocus 默认 SDR 互转表](ATTRIBUTION.md)，独立采用 Thomas Hammoudi 的 CC BY 4.0 公开测量数据，与下文的样片实验分开。

**同拍实验公开测量代码、配对编号和统计。** 以下样片可在原网站查看。没有确认样片或衍生色表的再分发许可，照片、测量得到的色表及中间数据均限本地研究，未纳入仓库。

## 样片和测量条件

| 来源 | 使用条件 | 总对数 |
|---|---|---:|
| [Photography Blog · Hasselblad X1D-50c](https://www.photographyblog.com/reviews/hasselblad_x1d_50c_review) | 3FR，机内 JPEG 无 ICC 和明确的色彩空间标记，按 sRGB 解释。曝光补偿未标明 | 19 |
| [Photography Blog · Fujifilm X-T5](https://www.photographyblog.com/reviews/fujifilm_x_t5_review) | RAF，F0/Standard (Provia)，DR100，自动白平衡，JPEG 标记 sRGB | 21 |
| [Photography Blog · Ricoh GR III](https://www.photographyblog.com/reviews/ricoh_gr_iii_review) | DNG，Standard，自动白平衡，JPEG 标记 sRGB。按 DynamicRangeExpansion 实际生效状态分组 | 30 |

1. 用 ExifTool 读取型号、拍摄时间、ISO、快门、光圈和可用的影像风格等元数据，核对同次曝光。网页文件序号经常不一致，例如 X1D-50c 的 RAW 01 对应 JPEG 60，GR III 的 RAW 01 对应 JPEG 19。所有编号见 [pairs.json](pairs.json)。
2. darktable 5.6.2，独立空配置，无 XMP、无额外预设，默认场景工作流 sigmoid，导出长边 1800 像素的每通道 16 位 sRGB PNG。只用与原片分开提供的 JPEG 作为目标。曝光补偿不为零的三个极端样本单独检验。
3. [测量程序](measure.py)在长边不超过 1152 像素的图像中使用 SIFT 特征，距离比筛选和 RANSAC 单应配准。拒绝匹配数、内点比例或覆盖不足的图对。在配准后双方都平滑且未明显剪切的位置取小块均值。杆件、细纹和辉光等空间效果不在测量范围。
4. [拟合程序](fit.py)用明度基函数和三维高斯径向基分别学习明暗和色度残差。每张训练照片权重相同。按整张训练照片留一交叉验证，在训练集中按一个标准误规则选择核宽及正则化强度。远离实测颜色的修正衰减，最大幅度用训练集绝对残差的 99% 分位约束，保留中性灰和通道单调性。没有手填品牌风格曲线。
5. 固化为 R、G、B 各 33 个位置，输出每通道 16 位。实际走光颜 16 位三线性插值路径计算误差。完整的 65,536 档灰阶在四张表上均无倒退，输出通道间的最大差为 1 个 16 位色阶。

## 留出结果

最初 43 对样片揭示了负曝光补偿和 GR III 动态范围扩展状态的影响。按元数据拆分条件并补采同一来源的新图后，最终使用 42 对拟合，25 对未参与拟合的整张样片检验，另有 3 对负补偿压力样片。此处比较显影输出与配对 JPEG，使用 D50 Lab 中的 CIEDE2000。先对一张照片内的有效块算术平均，再对各张照片等权平均。数字越小越接近对应 JPEG。

| 目标 | 训练 | 留出 | 留出有效块 | 默认显影 ΔE00 | 套表 ΔE00 | 改善张数 |
|---|---:|---:|---:|---:|---:|---:|
| X1D-50c | 13 | 6 | 30,906 | 2.986 | 1.887 | 6 |
| X-T5 Provia | 13 | 7 | 23,665 | 2.899 | 2.097 | 7 |
| GR III 标准，动态范围扩展关 | 5 | 3 | 9,008 | 2.914 | 2.862 | 2 |
| GR III 标准，动态范围扩展开 | 11 | 9 | 31,711 | 9.572 | 2.651 | 9 |

在同一组 X1D 留出图上，旧版「X1D · 柔光」满强度的均值为 3.456。在 X-T5 留出图上，旧版「PROVIA · 标准」满强度为 2.218，FilmSim 的 Provia Std 为 2.972。以上结果仅在本次输入条件下可比。此前的理光「正片」「负片」等与本次 Standard 的目标不同。

**使用限制**

- GR III 开启动态范围扩展时，这批 DNG 的基准曝光比关闭时约高 1 EV。开启组的拟合包含显著提亮，用于正常亮度画面时可能过亮。关闭组样本很少且改善很小。
- 已知失效条件包括负曝光补偿。在一张 −3 EV 的 X-T5 样片上，均值从 24.072 变为 26.691。两张 −2 EV 的 GR III 开启组样片从 8.200 变为 16.571。默认显影中的曝光补偿处理会改变映射关系。
- 以上是同机型、同一来源的自然场景留出。几张照片可能拍摄同一场景，不能按有效块数量推断独立样本量。图像对齐误差、镜头校正、白平衡和动态范围都影响结果。尚未用受控光源、独立设备或跨品牌同景样片验证。其他机身上的色彩一致性需要单独评估输入端。

## 其他哈苏数据为何未采用

[哈苏 X 系列样片页](https://www.hasselblad.com/learn/sample-images/x-system/)中的五对 X1D 样片均有对应 RAW，但 JPEG 标签显示使用过 Photoshop 或 Lightroom，无法确认其等同于机内输出。

另从 [raw.pixls.us 的原片目录](https://raw.pixls.us/json/getrepository.php)下载标明 CC0 的样本，按目录 SHA-256 校验，实测 darktable 默认显影与 IFD0 内嵌缩略图或预览的差异。下表均用同样的配准和取样方法，缺少色彩标记时假设预览是 sRGB。数字描述预览与显影的差异。

| 目录编号 | 样本 | 对齐后有效块 | 平均 ΔE00 |
|---|---|---:|---:|
| 2851 | H3D，320×240 缩略图 | 4,339 | 4.366 |
| 2631 | 目录称 H4D，但 EXIF 为 H3D，320×240 缩略图 | 2,349 | 12.686 |
| 931 | H4D-40，FFF 预览 | 3,162 | 3.843 |
| 1640 | H5D-40，FFF 色卡照片的预览 | 5,475 | 6.576 |
| 6565、6567 | X2D 100C，两张时间相距 30 秒的 3FR 预览 | 2,403、2,414 | 3.485、3.491 |
| 6566、6568 | 上述两张原片对应的 FFF 预览 | 2,299、2,297 | 5.508、5.520 |

同一次曝光的 X2D 在两种预览路径下已有明显差异。H5D 拍到色卡，也不能据此确定机内 JPEG 或 Phocus 的目标风格。缺少足够独立的同拍 JPEG 和留出样片，所以没有据此发布新的 H 系列 CCD 或 X2D 色表。

## 离线复算

开发者若已获得相应素材的使用授权，可按 [配对编号](pairs.json)准备原片与同拍 JPEG。每一项依次为 RAW、JPEG 的网页编号。原片以网站原名去扩展名并改为 .png，例如 `ricoh_gr_iii_01.png`。JPEG 保留原名，例如 `ricoh_gr_iii_19.jpg`。先将所需原片复制到独立目录并排除同名 XMP，单张显影命令示例如下。配置和缓存目录使用临时空目录。

```bash
darktable-cli "$raw" "$png" --icc-type SRGB --width 1800 --height 1800 \
  --apply-custom-presets false --core --disable-opencl --configdir "$config" \
  --cachedir "$cache" --conf plugins/imageio/format/png/bpp=16 --conf write_sidecar_files=never
```

在光颜源码根目录下使用已配置依赖的 Python 执行。开发工具只读取本地文件。把 `samples` 和 `new-output` 换成本机路径，输出使用仓库外的新目录。

```bash
python -I -B tools/cameradata/check.py
python -I -B tools/cameradata/build.py samples new-output
```

合成数据自检覆盖未见颜色、灰阶、通道单调性和无特征图像的配准拒绝。复算测试使用 OpenCV 4.13 和 NumPy 2.4.3，离线从 70 对文件重新生成的 4 个数组及清单与第一次逐字节相同。要复核未采用的哈苏预览，在同一个目录中按目录编号命名，例如 `r2851.3FR`、`r2851.png`、`r1640.fff`、`r1640.png`，再运行 `python -I -B tools/cameradata/probe_previews.py samples`。
