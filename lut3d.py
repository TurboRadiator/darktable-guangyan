"""3D LUTs on normalized, standard nonlinear sRGB code values (D65).

The in-memory array is indexed as table[red, green, blue, output_channel].
A .cube file increments the red coordinate fastest. Its numeric samples do
not reliably identify a color space, so callers must supply sRGB-to-sRGB LUTs.
"""

import numbers
import os
from pathlib import Path
import stat
import tempfile

import numpy as np
from PIL import Image, ImageFilter


def _size(n):
    if isinstance(n, bool) or not isinstance(n, numbers.Integral) or not 2 <= n <= 256:
        raise ValueError("LUT_3D_SIZE 必须为 2 至 256 的整数")
    return int(n)


def grid(size=33):
    """Return a float32 identity LUT including both 0 and 1."""
    n = _size(size)
    axis = np.linspace(0, 1, n, dtype=np.float32)
    result = np.empty((n, n, n, 3), dtype=np.float32)
    result[..., 0] = axis[:, None, None]
    result[..., 1] = axis[None, :, None]
    result[..., 2] = axis
    return result


def _checked(table):
    t = np.asarray(table)
    if t.ndim != 4 or t.shape != (t.shape[0],) * 3 + (3,) or t.dtype.kind not in "iuf":
        raise ValueError("需要实数 LUT，形状为 (N,N,N,3)")
    _size(t.shape[0])
    with np.errstate(over="ignore"):
        t = t.astype(np.float32, copy=False)
    lo, hi = float(t.min()), float(t.max())
    # Leave headroom for interpolation and multiplication by 255.
    if not (-1e35 <= lo <= hi <= 1e35):
        raise ValueError("LUT 含无穷大、非数或超出可计算范围的数值")
    return t, lo, hi


def _stripes(frame, pixels):
    rows = max(1, pixels // frame.shape[1])
    for start in range(0, frame.shape[0], rows):
        yield slice(start, start + rows)


def _large_apply(rgb, table, amount, out):
    """Float trilinear path for larger cubes and extended output ranges."""
    n = table.shape[0]
    white = np.iinfo(rgb.dtype).max
    # Compute cell and fraction for each possible input code, once per frame.
    pos = np.arange(white + 1, dtype=np.int32) * (n - 1)
    lower = np.minimum(pos // white, n - 2)
    weight = (pos - lower * white).astype(np.float32) / white
    for sl in _stripes(rgb, 96 * 1024):
        pixels = rgb[sl].reshape(-1, 3)
        r, g, b = lower[pixels].T
        x, y, z = np.split(weight[pixels], 3, axis=1)
        result = np.zeros((len(pixels), 3), dtype=np.float32)
        for i, wi in ((0, 1 - x), (1, x)):
            for j, wj in ((0, 1 - y), (1, y)):
                for k, wk in ((0, 1 - z), (1, z)):
                    result += table[r + i, g + j, b + k] * (wi * wj * wk)
        result *= white * amount
        if amount != 1:
            result += pixels * np.float32(1 - amount)
        out[sl] = np.rint(np.clip(result, 0, white)).reshape(rgb[sl].shape)


def apply(rgb, table, strength=100):
    """Trilinearly map H×W×3 uint8/uint16 sRGB. Strength is a percentage from 0 to 100.

    Output samples may overshoot the unit interval. Blend in code space and
    clip only when quantizing the result. The input arrays are never modified.
    """
    if (
        not isinstance(rgb, np.ndarray)
        or rgb.dtype not in (np.uint8, np.uint16)
        or rgb.ndim != 3
        or rgb.shape[2] != 3
        or not all(rgb.shape)
    ):
        raise ValueError("输入必须是非空的 H×W×3 uint8/uint16 RGB 图像")
    if (
        isinstance(strength, bool)
        or not isinstance(strength, numbers.Real)
        or not 0 <= strength <= 100
    ):
        raise ValueError("LUT 强度必须在 0 至 100 之间")
    t, lo, hi = _checked(table)
    if strength == 0:
        return rgb.copy()
    alpha = float(strength) / 100
    n = t.shape[0]
    out = np.empty(rgb.shape, dtype=rgb.dtype)
    if rgb.dtype == np.uint8 and n <= 65 and lo >= -0.08 and hi <= 1.08:
        # Pillow's compiled trilinear implementation uses a fixed-point table
        # and a 65-point limit. Mixing with the identity cube before sampling
        # avoids a second full-frame copy and a second quantization.
        if alpha < 1:
            t = t * alpha + grid(n) * (1 - alpha)
        lut = ImageFilter.Color3DLUT(n, t.swapaxes(0, 2))
        for sl in _stripes(rgb, 1536 * 1024):
            out[sl] = np.asarray(Image.fromarray(np.ascontiguousarray(rgb[sl])).filter(lut))
    else:
        _large_apply(rgb, t, alpha, out)
    return out


def _rows(lines, output, start):
    if start + len(lines) > len(output):
        raise ValueError("LUT 数据行多于 LUT_3D_SIZE 的三次方")
    try:
        with np.errstate(over="ignore"):
            values = np.loadtxt(lines, dtype=np.float32, ndmin=2, comments=None)
    except ValueError as exc:
        raise ValueError("LUT 数据行应由三个数值组成") from exc
    if values.shape != (len(lines), 3):
        raise ValueError("LUT 数据行应由三个数值组成")
    output[start : start + len(values)] = values
    return start + len(values)


def load_cube(path):
    """Read an IRIDAS-style 3D .cube with unit input domain and red-fastest rows.

    Accept comments, a UTF-8 BOM, DOMAIN_MIN/MAX, and the Resolve unit-range
    variant. Reject 1D shapers and unknown transforms instead of guessing.
    """
    path = Path(path)
    meta = set()
    domains = {
        "DOMAIN_MIN": (0.0, 0.0, 0.0),
        "DOMAIN_MAX": (1.0, 1.0, 1.0),
        "LUT_3D_INPUT_RANGE": (0.0, 1.0),
    }
    if not path.is_file() or path.stat().st_size > 1 << 30:
        raise ValueError("需要不超过 1 GiB 的普通 .cube 文件")
    n = count = 0
    pending = []
    data = None
    with path.open("r", encoding="utf-8-sig", newline=None) as f:
        while True:
            raw = f.readline(4097)
            if not raw:
                break
            if len(raw) > 4096:
                raise ValueError("LUT 文件存在过长的数据行")
            line = raw.partition("#")[0].strip()
            if not line:
                continue
            if line[0].isalpha():
                key, *args = line.split()
                key = key.upper()
                if count or pending or key in meta:
                    raise ValueError("LUT 文件头重复或者出现在数据行之后")
                meta.add(key)
                if key == "TITLE" and args:
                    continue
                if (
                    key == "LUT_3D_SIZE"
                    and len(args) == 1
                    and args[0].isascii()
                    and args[0].isdigit()
                ):
                    n = _size(int(args[0]))
                    continue
                if key in domains:
                    if tuple(map(float, args)) != domains[key]:
                        raise ValueError("仅支持输入域为 0 至 1 的 sRGB LUT")
                    continue
                raise ValueError("只支持单个 3D LUT，不支持 1D LUT、混合变换或未知指令")
            if not n:
                raise ValueError("缺少 LUT_3D_SIZE 文件头")
            if data is None:
                data = np.empty((n**3, 3), dtype=np.float32)
            pending.append(line)
            if len(pending) == 8192:
                count = _rows(pending, data, count)
                pending.clear()
    if data is None:
        raise ValueError("LUT 没有数据行")
    if pending:
        count = _rows(pending, data, count)
    if count != n**3:
        raise ValueError(f"LUT 应有 {n**3} 行数据，实际有 {count} 行")
    t = data.reshape(n, n, n, 3).swapaxes(0, 2)
    return _checked(t)[0]


def save_cube(path, table, title="Guangyan", comments=()):
    """Atomically save a normalized-domain .cube, replacing only regular files.

    Confirm overwrites in the calling UI. Invalid input and incomplete writes
    leave the previous destination alone. Nine significant digits preserve
    float32 sample values on round-trip.
    """
    path = Path(path)
    if path.suffix.lower() != ".cube":
        raise ValueError("LUT 导出文件须使用 .cube 扩展名")
    if (
        not isinstance(title, str)
        or not title.strip()
        or not title.isprintable()
        or '"' in title
        or len(title.encode("utf-8")) > 250
    ):
        raise ValueError("LUT 标题不能含有双引号、控制字符或超过 250 字节")
    t, _, _ = _checked(table)
    try:
        old = path.lstat()
    except FileNotFoundError:
        old = None
    if old is not None and not stat.S_ISREG(old.st_mode):
        raise ValueError("拒绝覆盖符号链接或非普通文件")
    n = len(t)
    stream = tempfile.NamedTemporaryFile(
        dir=path.parent, mode="w", encoding="utf-8", newline="\n", suffix=".part", delete=False
    )
    try:
        with stream:
            stream.write("# Guangyan | sRGB D65, nonlinear input and output\n")
            for line in comments:
                if not line.isprintable() or len(line) > 1024:
                    raise ValueError("无效的色表说明")
                stream.write("# " + line + "\n")
            stream.write(f'TITLE "{title}"\nLUT_3D_SIZE {n}\n')
            stream.write("DOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n")
            for plane in t.swapaxes(0, 2):
                np.savetxt(stream, plane.reshape(-1, 3), fmt="%.9g")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(stream.name, path)
    finally:
        Path(stream.name).unlink(missing_ok=True)
