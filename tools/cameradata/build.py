"""Offline developer tool. Input images are not distributed with Guangyan."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(ROOT))
if sys.platform not in ('darwin', 'win32'):
    sys.path.insert(2, str(ROOT / 'lib'))


import cv2 as cv
import numpy as np

from fit import evaluate, fit
from measure import sample_pair


SERIES = {
    'x1d_50c': ('hasselblad_x1d_50c', 'X1D-50c', '哈苏 3FR 与机内 JPEG 同拍，JPEG 无配置文件，假设 sRGB。'),
    'xt5_provia': ('fujifilm_x_t5', 'X-T5 · Provia', '富士 X-T5 同拍，Provia 标准模式，DR100，曝光补偿 0 EV。'),
    'gr3_std_off': ('ricoh_gr_iii', 'GR III · 标准 DR 关', '理光标准模式，关闭动态范围扩展。留出样张仅三张，改善很小。'),
    'gr3_std_on': ('ricoh_gr_iii', 'GR III · 标准 DR 开', '理光标准模式的暗 RAW 提亮也包含在表内，仅适合动态范围扩展开启的相近输入。'),
}


def summary(rows):
    return {key: float(np.mean([row[key] for row in rows])) for key in ('before','after')}


def build(root, dest):
    cv.setNumThreads(3)
    pairs = json.loads(Path(__file__).with_name('pairs.json').read_text('utf-8'))
    manifest = {
        'profiles': [],
        'input': 'darktable 5.6.2 defaults, scene-referred (sigmoid), sRGB D65',
        'output': 'matched JPEG, sRGB D65',
        'grid': 33, 'dtype': '<u2', 'axes': 'R,G,B,output_RGB',
        'license': 'Local research only. No sample images or derived profiles for redistribution.',
        'metric': 'Mean of pair means, CIEDE2000 D50, registered unclipped low-variance patches',
    }
    dest.mkdir(parents=True, exist_ok=False)
    for key, (series, name, description) in SERIES.items():
        stages = {}
        for stage, indices in pairs[key].items():
            stages[stage] = []
            for a, b in indices:
                stem = f'{series}_{a:02d}'
                png, jpeg = root/(stem+'.png'), root/f'{series}_{b:02d}.jpg'
                x, y, info = sample_pair(png, jpeg)
                stages[stage].append((x, y, dict(raw_id=a, jpeg_id=b, **info)))
        table, fit_info = fit([(x, y) for x,y,_ in stages['train']])
        for c in range(3):
            if np.diff(table[...,c].astype(int), axis=c).min() < 0:
                raise RuntimeError("Nonmonotonic grid")
        profile = 'cam_'+key
        filename = dest/(profile+'.npy')
        np.save(filename, table, allow_pickle=False)
        row = dict(id=profile, file=filename.name, name=name, description=description,
                   sha256=hashlib.sha256(filename.read_bytes()).hexdigest(),
                   url=f'https://www.photographyblog.com/reviews/{series}_review',
                   training=[info for _, _, info in stages['train']], fit=fit_info)
        for stage in ('test', 'stress'):
            if stage not in stages:
                continue
            result = [dict(info, **evaluate(table, x, y)) for x, y, info in stages[stage]]
            row[stage] = dict(pairs=result, mean=summary(result))
        manifest['profiles'].append(row)
        print(profile, len(row['training']), len(row['test']['pairs']), row['test']['mean'], flush=True)
    (dest/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='16-bit PNG and matching JPEG files')
    parser.add_argument('dest', type=Path, help='A new output directory')
    args = parser.parse_args()
    build(args.source, args.dest)
