# X2D II 100C · 机内 JPEG 与 Phocus SDR 实测互转

**适用范围**　两份 3D LUT 的输入和输出均为非线性 sRGB D65 正片。先将自带配置文件的原图按 ICC 转换至 sRGB。按输入来源选一个方向，不能直接把 RAW、Display P3 或 Adobe RGB 的数值当成 sRGB。请勿在普通暗房显影的 RAW、其他品牌相机或 HDR 图像上用这两张表推断真实的哈苏输出。

## 归属与更改

- 测量数据为 **© Thomas Hammoudi**，[HNCS Lightroom Profile 的数据目录](https://github.com/ThomasHMD/hncs-lightroom-profile/tree/f3e9f7fea33dd13d0e64c447198a63215a451465/data)，按 [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) 使用。
- 来源文件为 [samples-pass1.npz](https://github.com/ThomasHMD/hncs-lightroom-profile/blob/f3e9f7fea33dd13d0e64c447198a63215a451465/data/samples-pass1.npz)，SHA-256 为 `f9d78db20248fd1c6e7736b190106d41e9174e7df252a451a47e8a7b48f177a6`。
- 光颜将同次曝光的 JPEG 与 Phocus 输出测量结果转换到 sRGB，筛选两侧均未超出色域的数据块，按照片划分训练集和留出集，再分别拟合、正则化并量化为每通道 16 位的 33³ 三维表。两张派生色表 `hncs_jpeg_to_phocus`、`hncs_phocus_to_jpeg` 均按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 提供。再分发请保留上游数据署名、来源、许可链接及修改说明。代码许可见项目根目录。
- English credit for reuse — X2D II 100C block measurements © Thomas Hammoudi, [source](https://github.com/ThomasHMD/hncs-lightroom-profile/tree/f3e9f7fea33dd13d0e64c447198a63215a451465/data), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Guangyan converted the XYZ D50 patch pairs to in-gamut sRGB, fitted two directional mappings and sampled them as 33³ RGB16 LUTs under CC BY 4.0.

未使用作者照片、DCP、Adobe 相机矩阵、厂商程序或固件。两张表均为光颜根据测量值独立拟合，未经相机厂商或数据作者认证。

## 数据和结果

原始数据含 33 张 X2D II 100C 照片的 124,414 组均匀区域块。机内 JPEG 原空间是 Display P3，Phocus 在默认 HNCS 设置下导出 Adobe RGB SDR 16 位 TIFF。上游已将两者转换到线性 XYZ D50。光颜使用 Bradford 适配至 D50 的 sRGB 矩阵求逆，再用 sRGB 分段传递函数编码，共保留 119,749 组。未使用超出 sRGB 表达范围的块，所以对高饱和区域的误差没有同等把握。

按上游照片索引从 0 开始每 4 张留出 1 张，训练 24 张，检验 9 张共 30,794 块。每张图先取块平均再对各图等权平均，指标为 D50 Lab 下的 CIEDE2000。拟合方法与 [RAW 同拍实验](README.md) 相同。两个方向各自拟合，来回应用不能保证还原原始像素。

| 输入已转至 sRGB | 目标 | 未调整 ΔE00 | 套用 ΔE00 | 改善张数 |
|---|---|---:|---:|---:|
| X2D II 机内 JPEG | Phocus 默认 SDR | 2.237 | 1.953 | 7/9 |
| X2D II Phocus 默认 SDR | 机内 JPEG | 2.237 | 1.721 | 8/9 |

检验样本 32 在反向转换时均值从 0.629 升至 2.923。两方向均不能保证每张照片都改善。第二批资料包含 146 张照片的传感器 RGB 和 Phocus 测量值，缺少独立 JPEG 和 darktable 显影基线。传感器 RGB 尚未白平衡或完成颜色转换，因此两张 LUT 均未将其视为光颜的输入。

## 复算

先从上方数据源取得 samples-pass1.npz。使用安装光颜依赖后的 Python，从仓库根目录执行以下命令，指定仓库外新目录作为输出。

```bash
python -I -B tools/cameradata/hncs.py samples-pass1.npz new-output
```

[复算程序](hncs.py)检查源数据哈希，再离线生成两个方向的数组和包含留出统计的 manifest.json。
