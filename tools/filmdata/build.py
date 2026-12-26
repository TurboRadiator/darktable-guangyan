"""Fit sRGB 33³ tables to dense, deterministic film-model samples.

Build-time only. Data sources, scope and installation are in README.md.
No vendor transforms, profile training photographs or network access required.
"""

import argparse
from functools import lru_cache
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import shutil
import sys

import colour
import numpy as np
from scipy.interpolate import RegularGridInterpolator
import spectral_film_lut as sfl
from spectral_film_lut.core.utils import film_conversion
from spectral_film_lut.film_spectral import FilmSpectral

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import lut3d

UPSTREAM = "https://github.com/JanLohse/spectral_film_lut/tree/v0.20.1"
SEED = 260051
SETTINGS = dict(
    input_colorspace="sRGB",
    gamma_func="sRGB",
    output_gamut="Rec. 709",  # primaries and white only; explicit sRGB encoding
    mode="full",
    exp_kelvin=6504,
    projector_kelvin=6504,
    exp_comp=0.0,
    push_pull=0.0,
    sat_adjust=1.0,
    color_masking=0.5,
    dye_inhibition=0.5,  # upstream GUI defaults, not measured per-film
    white_balance=1,
    white_clip=True,
    upsampling_method="SFL upsampling",
)

# Each pair is a complete output condition. Do not equate 100D with E100,
# Vista 100 with Vista 200, or the reversal materials with digital camera styles.
STOCKS = {
    "KODAK_PORTRA_ENDURA": (
        "KODAK_PORTRA_160", "KODAK_PORTRA_400", "KODAK_PORTRA_800",
        "KODAK_EKTAR_100", "KODAK_GOLD_200", "KODAK_ULTRAMAX_400",
        "KODAK_VERICOLOR_III", "AGFA_VISTA_100",
    ),
    "FUJI_CA_DPII": (
        "FUJI_C200", "FUJI_SUPERIA_XTRA_400", "FUJI_SUPERIA_REALA",
        "FUJI_PRO_160S", "FUJI_PRO_160C", "FUJI_PRO_400H", "FUJI_NATURA_1600",
    ),
    None: (
        "FUJI_PROVIA_100F", "FUJI_VELVIA_50", "KODACHROME_64", "KODAK_EKTACHROME_100D",
    ),
    "KODAK_2383": ("KODAK_5203", "KODAK_5207", "KODAK_5213", "KODAK_5219"),
    "FUJI_3513": ("FUJI_ETERNA_500", "FUJI_ETERNA_500_VIVID"),
    "KODAK_POLYMAX": ("KODAK_TRI_X_400",),
    "KODAK_2302": ("KODAK_5222",),
}


@lru_cache(maxsize=None)
def stock(key):
    return FilmSpectral(getattr(sfl, key)) if key else None


def render(rgb, key, paper):
    converted = film_conversion(
        np.array(rgb, dtype=np.float32, copy=True).reshape(-1, 3),
        stock(key),
        stock(paper),
        **SETTINGS,
    )
    if not np.all(np.isfinite(converted)):
        raise ValueError(f"{key} produced non-finite RGB values")
    return np.clip(converted.reshape(rgb.shape), 0, 1)


def fit(values):
    """Trilinear least squares on the 65³ lattice, separable over its axes."""
    eye = np.eye(33)
    basis = np.empty((65, 33))
    basis[::2] = eye
    basis[1::2] = (eye[:-1] + eye[1:]) / 2
    inverse = np.linalg.pinv(basis)
    out = values
    for axis in range(3):
        projected = np.tensordot(inverse, out, axes=(1, axis))
        out = np.moveaxis(projected, 0, axis)
    # Keep the model's actual black and white points after the projection.
    out[0, 0, 0] = values[0, 0, 0]
    out[-1, -1, -1] = values[-1, -1, -1]
    return np.clip(out, 0, 1)


def encode(grid):
    return np.rint(grid.astype(np.float64) * 65535).astype("<u2")


def stats(values):
    return {
        "mean": float(values.mean()),
        "p95": float(np.percentile(values, 95)),
        "p99": float(np.percentile(values, 99)),
        "max": float(values.max()),
    }


def lab(rgb):
    return colour.XYZ_to_Lab(colour.sRGB_to_XYZ(rgb))


def evaluate(table, samples, reference):
    result = lut3d.apply(samples, table.astype(np.float32) / 65535)
    ref_lab = lab(reference)
    de = colour.delta_E(lab(result / 65535.0), ref_lab, method="CIE 2000")
    err = np.abs(result / 65535.0 - reference)
    return dict(de00=stats(de), absolute_rgb=stats(err)), de, err


def validate(key, paper, table, naive, samples):
    rgb = samples.astype(np.float64) / 65535
    truth = render(rgb, key, paper)
    before, _, _ = evaluate(naive, samples, truth)
    after, de, err = evaluate(table, samples, truth)

    # Independent double-precision interpolation comparator, identical pixels.
    f = RegularGridInterpolator((np.linspace(0, 1, 33),) * 3, table.astype(np.float64))
    independent = np.rint(f(rgb)).astype(np.int32)
    actual = lut3d.apply(samples, table.astype(np.float32) / 65535)
    max_diff = int(np.abs(actual.astype(np.int32) - independent).max())
    gray = np.repeat(np.linspace(0, 1, 4097)[:, None], 3, axis=1)
    g = f(gray) / 65535
    y = (g @ [0.2126, 0.7152, 0.0722]) * 255
    drop = float(np.max(np.maximum.accumulate(y) - y))
    if max_diff > 1 or drop > 1 or y[-1] - y[0] < 128 or not np.isfinite(de).all():
        raise ValueError(f"{key} interpolation={max_diff}, gray drop={drop}, range={np.ptp(y)}")
    checks = dict(
        direct=before,
        fitted=after,
        scipy_max_16bit_difference=max_diff,
        neutral_max_luma_drop_255=drop,
        neutral_black_mid_white_rgb_255=np.round(g[[0, 2048, 4096]] * 255, 2).tolist(),
    )
    return checks, de, err


def metadata(key):
    if not key:
        return None
    data = getattr(sfl, key)
    return dict(
        symbol=key, name=data.name, year=data.year, iso=data.iso,
        log_sensitivity_points=[len(x) for x in (data.log_sensitivity or [])],
        density_curve_points=[len(x) for x in data.sensiometric_curve],
        spectral_density_points=[len(x) for x in (data.spectral_density or [])],
        reference_spectrum_points=len(data.d_ref_sd or {}),
        base_spectrum_points=len(data.d_min_sd or {}),
    )


def profile(dest, key, paper, samples):
    dense = render(lut3d.grid(65), key, paper)
    table = encode(fit(dense))
    checks, de, err = validate(key, paper, table, encode(dense[::2, ::2, ::2]), samples)
    name = getattr(sfl, key).name.replace("Kodak Vision3 ", "VISION3 ")
    if key == "KODAK_5222":
        name = "Kodak Double-X 5222"
    process = ("搭配 " + getattr(sfl, paper).name) if paper else "反转片直接透射观察"
    label = "胶片数据表光谱模拟，" + process + "，白平衡 D65。"
    file = dest / ("film_" + key.lower() + ".npy")
    np.save(file, table, allow_pickle=False)
    item = dict(
        id=file.stem, file=file.name, sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
        name=name, description=label, camera_stock=metadata(key), print_stock=metadata(paper),
        checks=checks,
    )
    print(key, "mean DE00", round(checks["direct"]["de00"]["mean"], 4),
          "->", round(checks["fitted"]["de00"]["mean"], 4), flush=True)
    return item, de, err


def build(dest, cubes=False):
    if version("spectral-film-lut") != "0.20.1":
        raise RuntimeError("Run with spectral-film-lut 0.20.1.")
    dest.mkdir(parents=True, exist_ok=False)
    rng = np.random.default_rng(SEED)
    samples = rng.integers(0, 65536, size=(128, 128, 3), dtype=np.uint16)
    records, deltas, errors = [], [], []
    for paper, keys in STOCKS.items():
        for key in keys:
            item, de, err = profile(dest, key, paper, samples)
            if cubes:
                table = np.load(dest / item["file"], allow_pickle=False).astype(np.float32) / 65535
                path = dest / (item["id"] + ".cube")
                lut3d.save_cube(path, table, "Guangyan SFL " + item["name"])
                if not np.array_equal(lut3d.load_cube(path), table):
                    raise ValueError(f"{key} .cube read-back mismatch")
            records.append(item)
            deltas.append(de)
            errors.append(err)
    if len(set(x["sha256"] for x in records)) != len(records):
        raise ValueError("Duplicate output")
    license_file = Path(__file__).with_name("SPECTRAL_FILM_LUT_LICENSE.txt")
    shutil.copyfile(license_file, dest / license_file.name)
    report = dict(
        upstream=UPSTREAM, license="MIT", author="Jan Lohse", license_file=license_file.name,
        versions={dist: version(dist) for dist in (
            "spectral-film-lut", "numpy", "scipy", "colour-science", "numba",
        )},
        settings=SETTINGS, seed=SEED, holdout_per_stock=int(samples.size // 3),
        grid=33, fit_grid=65, axes="R,G,B,output_RGB", dtype="<u2",
        summary=dict(de00=stats(np.stack(deltas)), absolute_rgb=stats(np.stack(errors))),
        profiles=records,
    )
    (dest / "manifest.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(report["summary"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New directory for output tables and manifest")
    parser.add_argument("--cube", action="store_true", help="Also write and verify standard .cube files")
    args = parser.parse_args()
    build(args.destination, cubes=args.cube)
