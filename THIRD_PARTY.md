# Third-party software, models and test inputs

The source repository contains the plugin, its tests and the download manifest
[in sources.json](sources.json). An installation obtains dependencies directly
from the publishers. The tracked source excludes wheel archives, extracted
libraries, model assets, third-party fonts, sample photos and rendered copies.
The [project license](LICENSE) applies to the plugin's own code. Each dependency
retains its upstream terms and notices.

## Host environment

The integration uses [darktable on Flathub](https://flathub.org/apps/org.darktable.Darktable)
and its [Lua API](https://docs.darktable.org/lua/stable/). The tested Flatpak
supplies Python 3.14 on Linux x86-64, GTK 3, PyGObject, GdkPixbuf, Cairo and [ExifTool](https://exiftool.org/). The plugin calls the bundled ExifTool executable locally to read source tags, write staged copies and verify metadata. It does not redistribute the executable. The bundled guangyan.config defines an XMP namespace for decoded ARW parameters. The runtime also provides [LittleCMS 2](https://www.littlecms.com/) for RGB16 ICC conversion via the system shared library.
These components stay in the host application and its runtime. The text tool
can use an installed copy of [Noto Sans CJK](https://github.com/notofonts/noto-cjk/blob/main/Sans/LICENSE)
under the SIL Open Font License 1.1.

## Google MediaPipe model assets

The installer retrieves three versioned files from Google's
`storage.googleapis.com/mediapipe-models` bucket. Full URLs and SHA-256
digests are in the [manifest](sources.json). Each model card below is linked
from the corresponding Google AI Edge documentation and identifies Apache
License 2.0. The model file digests match those in the linked repositories.
The models run locally.

| Model and task | Pinned local filename | Upstream license information |
| --- | --- | --- |
| [Face Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker) for facial landmarks | `face_landmarker.task` | [Model card](https://huggingface.co/litert-community/MediaPipe-FaceLandmarker#license-and-citation) |
| [Pose Landmarker Lite](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker) for body landmarks | `pose_landmarker_lite.task` | [Model card](https://huggingface.co/litert-community/MediaPipe-PoseLandmarker-Lite#license-and-citation) |
| [Selfie Multi-class Image Segmenter](https://developers.google.com/edge/mediapipe/solutions/vision/image_segmenter) for hair, body skin, facial skin, clothes, accessories and background | `selfie_multiclass_256x256.tflite` | [Model card](https://huggingface.co/litert-community/MediaPipe-ImageSegmenter-Selfie-Multiclass#license-and-citation) |

## Python packages

The installer matches each exact wheel filename and SHA-256 digest against the
version's PyPI JSON metadata. Downloads come from `files.pythonhosted.org`.
The table summarizes the licenses declared in the installed wheels. Some
wheels also carry native libraries, fonts or separately licensed components.
See their complete local notices for details.

| PyPI project | Locked version | Upstream license or notice |
| --- | --- | --- |
| [mediapipe](https://pypi.org/project/mediapipe/0.10.35/) | 0.10.35 | Apache-2.0 |
| [numpy](https://pypi.org/project/numpy/2.4.3/) | 2.4.3 | BSD-3-Clause, 0BSD, MIT, Zlib and CC0-1.0 |
| [opencv-python-headless](https://pypi.org/project/opencv-python-headless/4.13.0.92/) | 4.13.0.92 | MIT for the Python packaging, Apache-2.0 for OpenCV. See `LICENSE-3RD-PARTY.txt` for additional components. |
| [Pillow](https://pypi.org/project/pillow/12.2.0/) | 12.2.0 | MIT-CMU |
| [absl-py](https://pypi.org/project/absl-py/2.4.0/) | 2.4.0 | Apache-2.0 |
| [flatbuffers](https://pypi.org/project/flatbuffers/25.12.19/) | 25.12.19 | Apache-2.0, declared in `METADATA` |
| [certifi](https://pypi.org/project/certifi/2026.1.4/) | 2026.1.4 | MPL-2.0 |
| [matplotlib](https://pypi.org/project/matplotlib/3.11.2/) | 3.11.2 | Matplotlib License Agreement |
| [packaging](https://pypi.org/project/packaging/26.4/) | 26.4 | Apache-2.0 OR BSD-2-Clause |
| [kiwisolver](https://pypi.org/project/kiwisolver/1.5.1/) | 1.5.1 | BSD-3-Clause |
| [pyparsing](https://pypi.org/project/pyparsing/3.3.4/) | 3.3.4 | MIT |
| [cycler](https://pypi.org/project/cycler/0.12.1/) | 0.12.1 | BSD-3-Clause |
| [fonttools](https://pypi.org/project/fonttools/4.69.1/) | 4.69.1 | MIT, with separate notices in `LICENSE.external` |
| [contourpy](https://pypi.org/project/contourpy/1.4.0/) | 1.4.0 | BSD-3-Clause |
| [python-dateutil](https://pypi.org/project/python-dateutil/4.0.0/) | 4.0.0 | BSD-3-Clause, with Apache-2.0 also covering specified contributions |
| [six](https://pypi.org/project/six/1.17.0/) | 1.17.0 | MIT |

After installation, each project has a `lib/*.dist-info/` directory.
Look for `METADATA`, `LICENSE*` and `licenses/`. The
[RECORD file](https://packaging.python.org/en/latest/specifications/recording-installed-packages/)
lists installed files with sizes and hashes where supplied. Offline checks
compare unpacked files against those local records and model files against
the source manifest. A local RECORD cannot authenticate itself if edited.

## Public test inputs

Tests accept a directory of externally supplied samples. The test scripts read
these Google MediaPipe sample images locally. The source distribution leaves
them with the original host and grants no additional image rights.

| Image source | SHA-256 |
| --- | --- |
| [portrait.jpg](https://storage.googleapis.com/mediapipe-assets/portrait.jpg) | `a6f11efaa834706db23f275b6115058fa87fc7f14362681e6abe14e82749de3e` |
| [pose.jpg](https://storage.googleapis.com/mediapipe-assets/pose.jpg) | `c8a830ed683c0276d713dd5aeda28f415f10cd6291972084a40d0d8b934ed62b` |

With the two original files in a local `samples/` directory, run the focused
skin test from the plugin directory after installation.

```sh
flatpak run --command=python3 --unshare=network org.darktable.Darktable \
  -B -I "$PWD/tests/check_skin.py" "$PWD/samples"
```

The test uses the portrait fixture to measure luminance, fine detail and
changes outside the target region. It writes no photos. Its measurements
describe the supplied test image only.

## Colour profiles and test data

The ten public looks are computed from numeric curves and matrices in
`profiles.py`. Optional local research tables, proprietary calibration data,
camera firmware, third-party LUTs and images are excluded from this repository.
Names of local profiles identify the source experiment. They imply no vendor
endorsement. Additional metadata compatibility checks used small public
[ExifTool test fixtures](https://github.com/exiftool/exiftool/tree/master/t/images)
without embedding the fixtures in the plugin. FFmpeg is optional for LUT tests.


## Native desktop environments and v0.4 tests

Windows x64 and macOS arm64 use [Miniforge](https://github.com/conda-forge/miniforge), [conda-forge](https://conda-forge.org/) runtime packages listed in [environment.yml](native/environment.yml), and Python wheels listed in [requirements.txt](native/requirements.txt). These dependencies, operating system fonts and Google models are installed separately. Native hosts use the environment's GTK 3, PyGObject, Cairo, LittleCMS, Perl and ExifTool. The editor will also use suitable installed system fonts to render captions.

The additional portrait evaluation used test images from [Matplotlib](https://github.com/matplotlib/matplotlib/tree/main/lib/matplotlib/mpl-data/sample_data), [scikit-image](https://github.com/scikit-image/scikit-image/tree/v0.24.0/skimage/data), [face_recognition](https://github.com/ageitgey/face_recognition/tree/master/examples) and [OpenCV](https://github.com/opencv/opencv/tree/4.x/samples/data). They are not included in the repository or used to train any models. Camera and film names refer to creative color targets. No manufacturer LUT or proprietary camera data is included.

## Color data in v0.5

The `color_data` directory contains normalized 33³ RGB grids and patch statistics. The following credits and source terms apply to these assets.

* The 27 `film_` grids are fitted to output from [Spectral Film LUT 0.20.1](https://github.com/JanLohse/spectral_film_lut/tree/v0.20.1), copyright © 2026 Jan Lohse, [MIT notice](tools/filmdata/SPECTRAL_FILM_LUT_LICENSE.txt). [Model settings and limits](tools/filmdata/README.md). Original manufacturer PDF documents are not distributed.
* The four `sg_` grids are resampled from 8-bit sRGB TIFF HaldCLUTs in [FilmSim](https://github.com/sguyader/FilmSim/tree/1453b2b55c48d99a889b1e455f91f6898ba2db41) by Sébastien Guyader, [CC0 1.0](https://github.com/sguyader/FilmSim/blob/1453b2b55c48d99a889b1e455f91f6898ba2db41/LICENSE). The author's [development notes](https://discuss.pixls.us/t/creating-new-film-simulation-presets/1312) describe a ColorChecker comparison and subsequent manual adjustments. We cannot independently verify every preset against that chart.
* The two `hncs_` grids are adaptations of [X2D II 100C measurements](https://github.com/ThomasHMD/hncs-lightroom-profile/tree/f3e9f7fea33dd13d0e64c447198a63215a451465/data) © Thomas Hammoudi, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Converted to sRGB, restricted to in-gamut patch pairs and fitted to new 3D LUTs. [Full credit and change notes](tools/cameradata/ATTRIBUTION.md). Preserve this attribution when sharing.
* [Camera patch measurements](tools/inputdata/README.md) were computed from CC0 files at [raw.pixls.us](https://raw.pixls.us/). X-Rite D50 reference data in cc_reference.py are adapted from [darktable colorchecker.h](https://github.com/darktable-org/darktable/blob/release-5.6.2/src/common/colorchecker.h), © 2020–2023 darktable developers, GPL-3.0-or-later.
* [Other pair studies](tools/cameradata/README.md) document source pages, procedure and aggregate results. No source images, restricted derived grids, or personal calibration files are included. Names identify inputs and targets only. No manufacturer endorsement is implied.
