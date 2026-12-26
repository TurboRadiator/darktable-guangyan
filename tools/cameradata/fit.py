"""Fit an sRGB residual 3D LUT from co-registered camera pairs, never sensor RGB."""

from pathlib import Path
import sys
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import chart
import lut3d


def basis(rgb, width):
    """Residual functions vanish at both end points. No fixed photographic look."""
    mean = rgb.mean(axis=1, keepdims=True)
    mask = 4*mean*(1-mean)
    tone = np.exp(-.5*((mean-np.linspace(0, 1, 13))/.09)**2)
    if not width:
        return mask*tone
    centers = lut3d.grid(5).reshape(-1, 3).astype(float)
    r2 = (rgb**2).sum(1, keepdims=True) + (centers**2).sum(1) - 2*rgb@centers.T
    return mask*np.hstack([tone, np.exp(-.5*r2/width**2)])


def design(rgb, width):
    # Enforce an achromatic gray axis. Any cast in one source white balance
    # should not turn into a neutral-axis bias in another photographer's image.
    feature = basis(rgb, width)
    if not width:
        return feature, np.zeros((len(rgb), 1))
    gray = np.broadcast_to(rgb.mean(axis=1, keepdims=True), rgb.shape)
    return feature, feature[:, 13:] - basis(gray, width)[:, 13:]


def solve(parts, penalty):
    return [np.linalg.solve(gram + np.eye(len(gram))*penalty, cross)
            for gram, cross in parts]


def normal(x, y, width):
    X, C = design(x, width)
    d = y-x
    tone = d.mean(axis=1, keepdims=True)
    return [(v.T @ v/len(x), v.T @ target/len(x))
            for v, target in [(X, tone), (C, d-tone)]]


def predict(x, features, weights):
    tone, chroma = [f@w for f, w in zip(features, weights)]
    return np.clip(x + tone + chroma, 0, 1)


def loss(x, y):
    return chart.de00(chart.lab(x), chart.lab(y))


def supported(nodes, predicted, training, width):
    """Shrink extrapolations toward identity far from observed colors."""
    # Separable exact squared Euclidean distance to measured RGB grid cells.
    distance2 = np.full((33,33,33), np.inf)
    for x, _ in training:
        distance2[tuple(np.rint(x*32).astype(int).T)] = 0.
    grid = np.linspace(0, 1, 33)
    cost = (grid[:,None] - grid[None,:])**2
    for axis in range(3):
        data = np.moveaxis(distance2, axis, -1)
        data[:] = np.min(data[..., None, :] + cost, axis=-1)
    # Use the selected basis length as the support scale. The upper bound
    # comes solely from the 99th percentile residual of the training set.
    radius = width or .09
    support = np.exp(-.5 * distance2.reshape(-1,1) / radius**2)
    observed = np.vstack([np.abs(x-y) for x, y in training])
    limit = np.percentile(observed.max(axis=1), 99)
    delta = (predicted - nodes) * support
    magnitude = np.max(np.abs(delta), axis=1, keepdims=True)
    return nodes + delta * np.minimum(1, limit / np.maximum(magnitude,1e-12))


def stabilize(table):
    """Preserve monotonic channel ramps and neutral interpolated grays."""
    t = table.astype(np.int64)
    # Along each diagonal mini-cube, the three one-step neighbours have
    # identical trilinear weights (likewise the three two-step neighbours).
    # Make their channel sums agree, including after 16-bit rounding.
    axis = np.arange(len(t))
    neutral = np.maximum.accumulate(t[axis, axis, axis].mean(1).round()).astype(int)
    t[axis, axis, axis] = neutral[:, None]
    for i, (low, high) in enumerate(zip(neutral, neutral[1:])):
        for count in (1, 2):
            mask = np.eye(3, dtype=int)
            if count == 2:
                mask = 1 - mask
            group = tuple((mask+i).T)
            old = t[group]
            total = (3-count)*low + count*high
            # Project all three corners. Use a channel-wise interpolation
            # of the measured gray curve only if projection clips.
            proposed = old + np.floor_divide(total - old.sum(0), 3)
            residue = total - proposed.sum(0)
            proposed += (np.arange(3)[:, None] < residue)
            t[group] = proposed if proposed.min() >= 0 and proposed.max() <= 65535 else (
                low + mask*(high-low))
    for channel in range(3):
        data = np.moveaxis(t[..., channel], channel, -1)
        low = np.maximum.accumulate(data, axis=-1)
        high = np.minimum.accumulate(data[..., ::-1], axis=-1)[..., ::-1]
        data[:] = (low+high)//2
    return t.astype('<u2')


def fit(training):
    """Cross-validate smoothing on complete training pairs, never test images."""
    if len(training) < 3:
        raise ValueError("Provide at least three independent training captures.")
    candidates = []
    for width in (0., .18, .32):
        stats = [normal(x, y, width) for x, y in training]
        sums = [[sum(items) for items in zip(*pair)] for pair in zip(*stats)]
        folds = []
        for (x, y), part in zip(training, stats):
            other = [[(a-b)/(len(training)-1) for a,b in zip(u,v)]
                     for u,v in zip(sums,part)]
            folds.append((x, y, design(x, width), other))
        for penalty in (1e-5, 1e-4, .001, .01, .1):
            fold_errors = []
            for x, y, features, other in folds:
                out = predict(x, features, solve(other, penalty))
                fold_errors.append(loss(out, y).mean())
            score = float(np.mean(fold_errors))
            weights = solve(sums, penalty*len(training))
            axis = np.repeat(np.linspace(0,1,1024)[:,None], 3, axis=1)
            gray = predict(axis, design(axis,width), weights)
            if np.diff(gray, axis=0).min() < 0:
                continue
            sem = float(np.std(fold_errors, ddof=1)/np.sqrt(len(training)))
            candidates.append((score, sem, width, penalty, weights))
    if not candidates:
        raise ValueError("No fit with monotonic gray response.")
    # One-standard-error rule. Prefer stronger shrinkage in sparsely
    # supported colors, so a few scenes cannot drive extreme extrapolation.
    best = min(candidates, key=lambda x: x[0])
    accepted = [item for item in candidates if item[0] <= best[0] + best[1]]
    score, _, width, penalty, weights = min(accepted, key=lambda x: (-x[3], x[0]))
    nodes = lut3d.grid(33).reshape(-1,3).astype(float)
    result = predict(nodes, design(nodes,width), weights)
    result = supported(nodes, result, training, width)
    table = np.rint(result*65535).astype('<u2').reshape((33,33,33,3))
    return stabilize(table), dict(cv_mean=score, width=width, ridge=penalty, cv_min=best[0], cv_se=best[1])


def evaluate(table, x, y):
    frame = np.rint(x*65535).astype(np.uint16)[None, :]
    fitted = lut3d.apply(frame, table.astype('f')/65535)[0]/65535
    before, after = loss(x, y), loss(fitted, y)
    return dict(blocks=len(x), before=float(before.mean()), after=float(after.mean()),
                p95_before=float(np.percentile(before, 95)), p95_after=float(np.percentile(after, 95)))
