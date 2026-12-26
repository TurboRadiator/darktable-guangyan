"""Pack reproducible open sRGB assets, or a *separate* local camera experiment."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform not in ("darwin", "win32"):
    sys.path.insert(1, str(ROOT / "lib"))
import numpy as np
from PIL import Image
import lut3d

SG = "https://github.com/sguyader/FilmSim/tree/1453b2b55c48d99a889b1e455f91f6898ba2db41"
HALDS = {
    "Provia_Std": (
        "Provia Std",
        "acf26aee152dbce9fff685aa727a5550855d425aa90610dd63b3ff2f15be0fe7",
    ),
    "Velvia_Vivid_v2": (
        "Velvia Vivid",
        "1b347b4c5afec78ad7f79103bf04b319e182b7133ffe2a8864c732a7003b7eea",
    ),
    "Classic_Chrome": (
        "Classic Chrome",
        "cc303723b76205aedf970dc814dbecd6d9795955411aa2d6b265873864de7a66",
    ),
    "Acros": ("Acros", "d4c9f720c1588531b7f748e13505e11f392af663415e625bda0ff3455b41c7a5"),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def hald(path, digest):
    if sha(path.read_bytes()) != digest:
        raise ValueError(f"Unexpected HaldCLUT: {path.name}")
    with Image.open(path) as img:
        assert img.mode == "RGB" and img.size == (1728, 1728)
        # Input TIFFs use sRGB transfer, first pixel index is the R coordinate.
        table = np.asarray(img).reshape(144, 144, 144, 3).transpose(2, 1, 0, 3).astype("f") / 255
    axis = np.rint(lut3d.grid(33) * 65535).astype("u2")
    # Sample exactly at normalized lattice points, including both endpoints.
    out = table
    for side in range(3):
        at = np.linspace(0, 143, 33)
        lower = np.minimum(at.astype(int), 142)
        fraction = (at - lower).reshape([33 if i == side else 1 for i in range(4)])
        out = np.take(out, lower, side) * (1 - fraction) + np.take(out, lower + 1, side) * fraction
    packed = np.rint(out * 65535).astype("<u2")
    assert (
        np.abs(
            lut3d.apply(axis.reshape(-1, 33, 3), table).astype(int) - packed.reshape(-1, 33, 3)
        ).max()
        <= 16
    )
    return packed


def group_for(key):
    if key.startswith("cam_"):
        return "同拍拟合 · 本机研究"
    if key.startswith("film_kodak_52") or "eterna" in key or "tri_x" in key:
        return "光谱 · 电影与黑白"
    if key.startswith("film_fuji"):
        return "光谱 · 富士"
    return "光谱 · 柯达与爱克发"


def build(src, output, private=False, fuji=None, hncs=None):
    if (
        private
        and output.resolve().is_relative_to(ROOT.resolve())
        and output.resolve() != (ROOT / "local_profiles" / "paired").resolve()
    ):
        raise ValueError(
            "Keep local camera data in local_profiles/paired or outside the repository"
        )
    output.mkdir(parents=True, exist_ok=True)
    records = {}

    def add(key, data, name, group, description, source):
        if not re.fullmatch(r"[a-z0-9_]{2,80}", key) or key in records:
            raise ValueError(f"invalid or duplicate key {key}")
        if data.dtype != np.dtype("<u2") or data.shape != (33, 33, 33, 3):
            raise ValueError(f"invalid grid {key}")
        raw = data.tobytes()
        (output / (key + ".rgb16")).write_bytes(raw)
        records[key] = dict(
            name=name, group=group, description=description, source=source, sha256=sha(raw)
        )

    manifest = json.loads((src / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest["profiles"]:
        key = entry["id"]
        if not key.startswith("cam_" if private else "film_") or entry["file"] != key + ".npy":
            raise ValueError("Wrong dataset")
        path = src / entry["file"]
        if not private and sha(path.read_bytes()) != entry["sha256"]:
            raise ValueError("Data hash mismatch")
        data = np.load(path, allow_pickle=False)
        add(
            key,
            data,
            entry["name"],
            group_for(key),
            entry["description"],
            "local" if private else manifest["upstream"],
        )
    if not private:
        if fuji is None or hncs is None:
            raise ValueError("Pass --fuji (FilmSim TIFFs) and --hncs (X2D II fit output)")
        for stem, (name, digest) in HALDS.items():
            add(
                "sg_" + stem.lower(),
                hald(fuji / (stem + ".tif"), digest),
                name,
                "开源 LUT · 富士",
                "S. Guyader / FilmSim · CC0。由原始 8 位 HaldCLUT 重采样，非原厂色表。",
                SG,
            )
        for entry in json.loads((hncs / "manifest.json").read_text(encoding="utf-8"))["profiles"]:
            key = entry["id"]
            if key not in ("hncs_jpeg_to_phocus", "hncs_phocus_to_jpeg"):
                raise ValueError("Unexpected X2D II profile")
            path = hncs / (key + ".npy")
            if sha(path.read_bytes()) != entry["sha256"]:
                raise ValueError("X2D II hash mismatch")
            add(
                key,
                np.load(path, allow_pickle=False),
                entry["name"],
                "实测互转 · X2D II",
                entry["description"] + " Thomas Hammoudi · CC BY 4.0",
                entry["url"],
            )
        if len(records) != 33:
            raise ValueError("Incomplete public collection")
        charts = {}
        for camera, key in [
            ("CANON / EOS 5D", "5d"),
            ("SONY / ILCE-7M2", "a7ii-d65"),
            ("NIKON / COOLPIX A", "coolpix-a"),
            ("RICOH IMAGING COMPANY, LTD. / PENTAX K-3 II", "k3ii"),
        ]:
            filename = key + ".json"
            row = json.loads((ROOT / "tools" / "inputdata" / filename).read_text(encoding="utf-8"))
            charts[camera] = {
                "version": "2014" if key == "k3ii" else "2000",
                "source": filename,
                "rgb": row["rgb"],
            }
        (output / "charts.json").write_text(json.dumps(charts, indent=2) + "\n", encoding="utf-8")
    (output / "index.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("Packed", len(records), "grids in", output.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--fuji", type=Path)
    parser.add_argument("--hncs", type=Path)
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    build(args.source, args.destination, args.local, args.fuji, args.hncs)
