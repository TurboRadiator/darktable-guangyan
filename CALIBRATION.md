# 从 RAW 输入到胶片与相机 3D LUT

如果想让几台相机的照片套用同一款风格后更接近，先统一光照、曝光、白平衡和显影，再测量每台相机在这套设置下的色差。光颜将「输入标定」与「胶片与相机」分开，两步均可独立关闭或导出。

## 在工作台使用

1. 在 darktable 中打开 RAW。保留适用的[输入色彩档案](https://docs.darktable.org/usermanual/5.6/en/module-reference/processing-modules/input-color-profile/)，先设好白平衡与曝光。几台机身尽量用相同的显影流程。关闭局部调色和艺术风格。光颜收到的是已显影、经颜色管理转换至非线性 sRGB 的正片，白点 D65。它不会再乘一次传感器矩阵。
2. 打开光颜工作台，点「输入标定」，核对相机和色卡来源。附加校正默认关闭。日常可先试「按机型校色 · 仅色度」。只有光照、曝光与显影都匹配色卡时再用「按机型校色 · 含灰阶」，该选项还会改变明暗。
3. 有自己的 X-Rite 24 色卡时，最好在拍摄现场用每台相机各拍一张，光线均匀，避免高光剪切、反光和阴影。在每张色卡的工作台中点「从当前照片标定 24 色卡」，按实物选择 2014 年 11 月前或之后的版本，顺序点击**深肤色 → 蓝绿 → 黑 → 白**四个色块的中心。照片可旋转，顺序按颜色确定。检查取样和误差后按「保存到本机」，再主动选择校正方式。
4. 打开待处理的一张或一批 RAW。选好输入方式后，在「胶片与相机」选择系列和模拟强度。同步保存会逐张检查原始文件类型、EXIF 厂商和型号。缺少有效标定的 RAW 和继承了相机信息的 JPEG、PNG、TIFF 都跳过这一步，风格继续生效。混合批次建议把有可用标定的 RAW 放在首张，以便选择校正方式。
5. 迁移到其他软件时，用「单独导出输入 .cube」保存当前机型的校正，用「胶片与相机」的导出按钮保存风格和强度。在非线性 sRGB 正片上先校正、再套风格，各用一次。直接使用相机 RGB、Log、宽色域或线性图像会改变结果。输入端已经裁掉的颜色与高光无法通过查表还原。

个人标定保存在 darktable 配置目录下的 `guangyan-calibration`，优先于内置色卡。每个厂商和型号共用一份个人记录，未按序列号、镜头或光源区分。再次保存会替换该机型的记录，取消工作台不会撤回已保存的标定。换灯光或显影设置时建议重拍，保留原始色卡 RAW 以便重建。

## 输入端实测

用 [raw.pixls.us 的 CC0 原片](https://raw.pixls.us/)与 darktable 5.6.2 独立配置测量。以下每款机型各用**一张**色卡。表中是同一张照片上 18 块彩色块三折交叉验证的平均 ΔE00，越小越接近参考色。括号表示误差下降的色块数。

| 机型 | 默认显影 | 仅色度 | 含灰阶 |
|---|---:|---:|---:|
| Canon EOS 5D 初代 | 10.637 | 10.122（10/18） | 3.305（18/18） |
| Sony α7 II · ILCE-7M2 | 8.262 | 7.807（15/18） | 2.879（17/18） |
| Nikon COOLPIX A | 5.733 | 5.422（9/18） | 3.943（16/18） |
| Pentax K-3 II | 17.234 | 16.967（14/18） | 5.001（17/18） |

[拟合程序](chart.py)在 D50 Lab 中对 a、b 及其随明度变化的项做带正则化的回归，限制校正偏离原值的幅度。含灰阶模式额外利用 6 块中性灰拟合明度曲线。每折以 12 块彩色块拟合，经过实际 33³ 插值后检验另外 6 块。三折平均未改善的模式禁用。最终色表用全部有效彩色块拟合。中性轴另作约束以免灰阶偏色。

大部分改善来自灰阶匹配。结果不足以证明不同机身在另一场景或光源下能完全一致。Sony α7 II 的日光标定用到另一张钨丝灯样片时，即使包含灰阶，平均 ΔE00 仍有 18.15。

**Nikon Z5、Sony α7R V 和 α7R 初代**的真实 NEF、ARW 均测试过显影、机型识别和无匹配时的跳过逻辑。尚缺显影条件可核实的合适色卡，用户可自行拍卡。Z5 的 RawTherapee DCP 在 RAW 阶段使用，α7R V 的 LightCraft 拟合目标为机内 Standard 风格，两者都没有当作显影后正片的中性校正使用。详见[原片索引、机型矩阵、来源和复测命令](tools/inputdata/README.md)。

## 风格的证据和限制

| 工作台系列 | 数量 | 数据与适用范围 |
|---|---:|---|
| 光谱 · 柯达与爱克发、富士、电影与黑白 | 27 | 采用 [Spectral Film LUT 0.20.1](https://github.com/JanLohse/spectral_film_lut/tree/v0.20.1) 和指定相纸、拷贝片或反转片观察条件。从 65³ 光谱模型输出最小二乘拟合 33³ 表。抽查 Portra 400 和 Pro 400H 厂商曲线的 140 个点。[材料清单和复测](tools/filmdata/README.md) |
| 开源 LUT · 富士 | 4 | [FilmSim](https://github.com/sguyader/FilmSim/tree/1453b2b55c48d99a889b1e455f91f6898ba2db41) 的 Provia Std、Velvia Vivid、Classic Chrome、Acros。由 8 位 HaldCLUT 重采样，保留源表精度限制。[作者说明](https://discuss.pixls.us/t/creating-new-film-simulation-presets/1312)含人工调整 |
| 实测互转 · X2D II | 2 | [Thomas Hammoudi 的测量数据](tools/cameradata/ATTRIBUTION.md)覆盖 33 张 X2D II 100C 照片。只在已正确转成 sRGB 的该机机内 JPEG 与 Phocus 默认 SDR 之间互转。不能当作其他机型的 RAW 转哈苏模拟 |
| 同拍拟合 · 本机研究 | 4 | 可选。X1D-50c、X-T5 Provia、GR III Standard 动态范围扩展开和关。起点是对应机型的 darktable 默认显影，请先关闭额外输入标定。样片及衍生表再分发许可未确认，仓库仅含[复算方法和统计](tools/cameradata/README.md) |
| 创意及旧版系列 | 48 | 保留[旧版配方](LUTS.md)供旧照片复用。H3D、H4D、H5D 等暂缺足够独立同拍资料，继续标为创意模拟 |

公开版本合计 81 款。新增 33 款公开色表见[逐表来源和 SHA-256](color_data/index.json)与[第三方许可](THIRD_PARTY.md)。品牌名说明数据来源或创作参考，均未经相机或胶片厂商认证。

**三种误差要分开看。** 色卡误差衡量到参考色的距离。相机同拍误差衡量与机内 JPEG 的接近程度。光谱模型的 442,368 组独立输入与材料组合平均 ΔE00 为 0.08914，衡量的是查表与模型之间的误差。胶片实拍还受照明、曝光、冲洗和扫描影响。3D LUT 只按输入颜色查表，无法表示颗粒、晕光和局部色调映射。

## 复算公开资源

分别按[胶片说明](tools/filmdata/README.md)和 [X2D II 说明](tools/cameradata/ATTRIBUTION.md)生成 `looks-output/film` 和 `looks-output/x2d`。将上述固定版本的 FilmSim 中的 `Provia_Std.tif`、`Velvia_Vivid_v2.tif`、`Classic_Chrome.tif` 和 `Acros.tif` 放入同一目录 `FilmSim`。在项目根目录运行以下命令，使用已装光颜依赖的 Python 和新的输出目录。

```bash
python -I -B tools/build_color_data.py looks-output/film looks-output/public --fuji FilmSim --hncs looks-output/x2d
python -I -B tests/check_calibration.py
python -I -B tests/check_profiles.py
```

生成器校验源文件并写出色表、索引与色卡样本。两项测试读取当前安装目录中的数据。可对照新目录和 `color_data` 的文件摘要，跨架构的浮点运算可能影响最低位。若自行使用有权处理的配对素材，可在[相机复算](tools/cameradata/README.md)后用 `python -I -B tools/build_color_data.py new-output local_profiles/paired --local` 安装本机研究表。请单独保管这些文件。
