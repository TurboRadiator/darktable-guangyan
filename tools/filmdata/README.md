# 从胶片数据表生成 27 款 3D LUT

这里复现的是**指定负片与相纸或电影拷贝的组合，以及反转片的透射观察**。输入和输出均为白点 D65 的非线性 sRGB 正片，范围 0–1。生成代码只在制作色表时运行。安装光颜后使用已生成的色表无需这些科学计算依赖。

## 数据来自哪里

采用 Jan Lohse 的 [Spectral Film LUT 0.20.1](https://github.com/JanLohse/spectral_film_lut/tree/v0.20.1)，对应提交 `dd6b3ff2131c3c52ffabcc72196d71d73e717a2c`。[上游 MIT 许可与归属](SPECTRAL_FILM_LUT_LICENSE.txt)随数据包保留。上游将胶片厂商技术资料中的光谱感光度、曝光与密度关系、光谱密度等曲线数字化。不同胶片的公开资料完整度不同。例如 [Portra 400](https://github.com/JanLohse/spectral_film_lut/blob/v0.20.1/src/spectral_film_lut/data/negative_film/kodak_portra_400.py) 的感光曲线有 45、42、39 个取样点，三条曝光密度曲线各有 31 个点，提供的是参考密度和片基密度光谱。模型据此估算各染料层的响应。[Velvia 50](https://github.com/JanLohse/spectral_film_lut/blob/v0.20.1/src/spectral_film_lut/data/reversal_film/fuji_velvia_50.py) 则提供三条单独的光谱密度曲线。生成的 `manifest.json` 逐一列出采样数量。

| 拍摄材料 | 输出条件 |
|---|---|
| Kodak Portra 160、400、800，Ektar 100、Gold 200、Ultramax 400、Vericolor III，Agfa Vista 100 | Kodak Portra Endura 相纸 |
| Fuji C200、Superia X-Tra 400、Superia Reala、Pro 160S、Pro 160C、Pro 400H、Natura 1600 | Fuji Crystal Archive DPII 相纸 |
| Fuji Provia 100F、Velvia 50，Kodachrome 64、Kodak Ektachrome 100D | 反转片直接透射观察 |
| Kodak Vision3 50D 5203、250D 5207、200T 5213、500T 5219 | Kodak Vision 2383 拷贝片 |
| Fuji Eterna 500、Eterna 500 Vivid | Fuji Eterna-CP Type 3513DI 拷贝片 |
| Kodak Tri-X 400 | Kodak Professional Polymax Fine-Art 相纸 |
| Kodak Double-X 5222 | Kodak 2302 拷贝片 |

这里把相纸与拷贝片的选择固定，以便重现结果。Ektachrome 100D、Vista 100 及富士反转片沿用上游材料名称。没有将其改名为其他感光度或数码相机里的同名预设。

## 厂家原图抽查

[核对程序](check_sheets.py) 直接读取两份厂商 PDF 的矢量绘图路径，根据图框和坐标轴标注还原曝光量与光学密度。对三条曲线逐一在上游取样位置插值，计算密度绝对差。使用原坐标，不调整曝光或密度来减小残差。5 个超出线段端点的点未做外推。

| 厂商曲线 | 比对点数 | 平均绝对密度差 | 最大绝对密度差 |
|---|---:|---:|---:|
| [Kodak Portra 400，E-4050 第 4 页](https://kodakprofessional.com/sites/default/files/2025-07/e4050.pdf#page=4) | 92 / 93 | 0.001492 | 0.003486 |
| [Fujicolor Pro 400H，AF3-176E 第 8 页](https://asset.fujifilm.com/www/in/files/2020-07/eda98c2cfd28460d1da2dc2c498a636d/films_pro-400h_datasheet_01.pdf#page=8) | 48 / 52 | 0.001944 | 0.005476 |

这项检查只衡量两种胶片的曝光密度曲线与厂商图表的一致程度。曲线线宽、版面和数字化采样都会影响残差。其他材料及光谱曲线没有逐条对照原图，亦未在实拍胶片上测色。

## 拟合和验证

1. 在 sRGB 立方体上各取 65 点，共 274,625 个输入颜色。按 sRGB 传递函数解码并转 XYZ，由上游推定 380 至 780 nm、间隔 10 nm 的光谱。按各材料的感光、显影、印放或投影模型生成对应颜色。输出原色采用 Rec. 709 的色度坐标和 D65 白点，传递函数明确选择 sRGB。
2. 曝光补偿、增减感与印片灯偏移均为零，场景白平衡和观察色温均为 6504 K。相同输入视作已经白平衡的显影图。层间染料抑制和色罩补偿均沿用[上游界面默认值](https://github.com/JanLohse/spectral_film_lut/blob/v0.20.1/src/spectral_film_lut/ui/panels/filmstock_panel.py) 0.5。厂商资料无法完整描述这些参数。负片和相纸的独立选择也会改变成色。
3. 对三个轴分别构造 65 行、33 列的线性插值矩阵，整点取对应节点，中点各取相邻两点的一半。沿三轴依次乘以其伪逆，最小化 65³ 个训练位置的 RGB 平方误差。还原模型的黑白端点，限制到 sRGB 范围后量化为每通道 16 位。保留完整 33³ 三维表。
4. 每款均使用同一组额外的 16,384 个均匀随机 16 位 RGB 输入进行检验，随机种子为 260051。共 442,368 组色样与材料组合。用光颜的实际 16 位插值输出和光谱模型输出在 D65 下计算 CIEDE2000。对照组直接采样 33³ 节点，量化与插值过程不变。

| 检查 | 结果 |
|---|---|
| 平均 ΔE00 | 直接取样 0.11751，最小二乘拟合 0.08914。27 款的均值均有下降 |
| 拟合后 ΔE00 | 第 95 百分位 0.32166，第 99 百分位 0.66524，最大 3.23362 |
| 单通道绝对误差 | 以 0–1 为范围，均值 0.000943，最大 0.087065。饱和色局部仍可能有较大误差 |
| 同一张表的独立插值核查 | 光颜和 SciPy 双精度三线性插值最大差 1 个 16 位色阶 |
| 4,097 个中性灰输入 | 按编码值加权，最大局部亮度回落约 0.147 个 8 位色阶。保留模型的片基和相纸黑白点 |

ΔE00 表示色表对软件模型的近似误差。不同光谱可产生完全相同的 sRGB，且输入图像可能经过相机曲线、局部调色或高光裁剪。无法由此反推出实际光谱、原始场景动态范围或真实冲扫照片。颗粒、晕光和锐度随空间位置变化，三维色表无法表达。相机输入端的校正需先完成。

## 复现步骤

以下命令在仓库根目录执行。使用单独的 Python 3.12 虚拟环境，以避免变更插件依赖。这里只使用上游计算核心，可省去它的 GUI 依赖。生成过程本身可以断网运行。

```bash
python -m pip install -r tools/filmdata/requirements.txt
python -m pip install --no-deps --only-binary=:all: spectral-film-lut==0.20.1
python -B tools/filmdata/build.py looks-output/film --cube
```

[PyPI 0.20.1](https://pypi.org/project/spectral-film-lut/0.20.1/#files) 的通用 wheel SHA-256 为 `d4622b06eff5a1d59bb319993a3e0450a971ca54d19098f343d1efdbf76fde00`。输出目录须为新目录。`.npy` 轴顺序为红、绿、蓝、输出通道，节点数值 0 至 65,535。指定 `--cube` 后会额外保存标准 .cube 文件并逐节点回读核查。不同架构的浮点库可能影响最低位的取整，跨机对照时应同时检查数值误差。

可选的原始图表核对步骤需要从上文两个厂商链接分别取得 PDF 并保存在同一目录，依次命名为 `portra.pdf` 和 `pro400h.pdf`。程序先核查 PDF 的 SHA-256，避免将原坐标用于新版版面。PDF 未打包。

```bash
python -m pip install pdfplumber==0.11.9
python -B tools/filmdata/check_sheets.py /path/to/sheets
```

## 公开样片回归

将 [THIRD_PARTY.md](../../THIRD_PARTY.md) 中列出的两张 MediaPipe 样片放在仓库的 `samples` 目录，执行 `python -B tools/filmdata/check_samples.py samples`。按行列各每隔 8 像素取一处，将 JPEG 通道码值乘以 257，逐一运行已打包的 27 张 16 位色表，对照完整光谱模型。该测试只读取两张公开图的固定版本。

| 输入 | 样点与材料组合 | 平均 ΔE00 | 第 95 百分位 | 最大值 |
|---|---:|---:|---:|---:|
| portrait.jpg | 355,968 | 0.08337 | 0.26466 | 3.45397 |
| pose.jpg | 283,500 | 0.05263 | 0.16783 | 1.24042 |

这里测试的是常见照片颜色上的数值近似。两张样片均没有对应的实拍胶片可供比较。
