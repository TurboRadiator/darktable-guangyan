"""CC BY 4.0 adaptation of measured X2D II JPEG and Phocus patches by Thomas Hammoudi."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
from fit import evaluate, fit
import numpy as np


REVISION = 'f3e9f7fea33dd13d0e64c447198a63215a451465'
SOURCE = f'https://github.com/ThomasHMD/hncs-lightroom-profile/tree/{REVISION}/data'
HASH = 'f9d78db20248fd1c6e7736b190106d41e9174e7df252a451a47e8a7b48f177a6'
ATTRIBUTION = '© Thomas Hammoudi · CC BY 4.0 · X2D II 100C block measurements'
# Bradford D50-adapted sRGB to XYZ. The upstream XYZ measurements have already
# been adapted to D50. Do not interpret Adobe RGB/P3 numbers as encoded sRGB.
XYZ_D50 = np.array([[.4360747, .3850649, .1430804], [.2225045, .7168786, .0606169],
                    [.0139322, .0971045, .7141733]])


def srgb(xyz):
    linear = xyz.astype(float) @ np.linalg.inv(XYZ_D50).T
    valid = ((linear > 0) & (linear < 1)).all(axis=1)
    linear = np.clip(linear, 0, 1)
    return np.where(linear <= .0031308, linear*12.92, 1.055*linear**(1/2.4)-.055), valid


def generate(src, dest):
    if hashlib.sha256(src.read_bytes()).hexdigest() != HASH:
        raise ValueError('Expected the documented samples-pass1.npz')
    with np.load(src, allow_pickle=False) as data:
        jpeg, vj = srgb(data['jpeg_xyz'])
        phocus, vp = srgb(data['phocus_xyz'])
        index = data['image']
    valid = vj & vp
    images = np.unique(index)
    training = [int(i) for i in images if i % 4 != 0]
    testing = [int(i) for i in images if i % 4 == 0]
    result = dict(profiles=[], upstream=SOURCE, author='Thomas Hammoudi', license='CC BY 4.0',
                  license_url='https://creativecommons.org/licenses/by/4.0/', attribution=ATTRIBUTION,
                  source_sha256=HASH, source_file='samples-pass1.npz',
                  changes='Transform XYZ D50 patch pairs to in-gamut sRGB, fit constrained residuals and sample two 3D LUTs.',
                  grid=33, dtype='<u2', axes='R,G,B,output_RGB', images=len(images),
                  blocks=len(index), in_gamut=int(valid.sum()), train_indices=training,
                  test_indices=testing)
    dest.mkdir(parents=True, exist_ok=False)
    for source, target, key, name, description in (
        (jpeg, phocus, 'hncs_jpeg_to_phocus', 'X2D II · JPEG → Phocus',
         '仅用于 X2D II 100C 机内 JPEG 已转 sRGB，拟合 Phocus 默认 SDR。'),
        (phocus, jpeg, 'hncs_phocus_to_jpeg', 'X2D II · Phocus → JPEG',
         '仅用于 X2D II 100C 的 Phocus 默认 SDR 已转 sRGB，拟合机内 JPEG。'),
    ):
        def pair(i):
            keep = valid & (index == i)
            return source[keep], target[keep]

        table, params = fit([pair(i) for i in training])
        scores = [dict(index=i, **evaluate(table, *pair(i))) for i in testing]
        means = build.summary(scores)
        filename = dest/(key+'.npy')
        np.save(filename, table, allow_pickle=False)
        row = dict(id=key, file=filename.name, name=name, description=description,
                   sha256=hashlib.sha256(filename.read_bytes()).hexdigest(),
                   url=SOURCE, attribution=ATTRIBUTION, fit=params, test=dict(mean=means, pairs=scores))
        result['profiles'].append(row)
        print(key, len(training), len(testing), means, flush=True)
    (dest/'manifest.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('dest', type=Path)
    args = parser.parse_args()
    generate(args.source, args.dest)
