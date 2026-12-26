"""Measure registered, flat RGB patches from a rendered 16-bit PNG and matching sRGB JPEG."""

import cv2 as cv
import numpy as np


def reduced(image, limit):
    h, w = image.shape[:2]
    s = min(1., limit / max(h, w))
    return cv.resize(image, (round(w*s), round(h*s)), interpolation=cv.INTER_AREA)


def landmarks(frame):
    gray = cv.cvtColor(np.rint(frame * 255).astype('uint8'), cv.COLOR_RGB2GRAY)
    keys, desc = cv.SIFT_create(nfeatures=1900).detectAndCompute(gray, None)
    if len(keys) < 12:
        raise ValueError("Too few features to verify registration.")
    return np.float32([p.pt for p in keys]), desc


def align(a, b):
    # Register to the lower available resolution to avoid inventing image detail.
    limit = min(1152, max(a.shape[:2]), max(b.shape[:2]))
    a, b = reduced(a, limit), reduced(b, limit)
    src, sd = landmarks(a)
    dst, dd = landmarks(b)
    matches = cv.BFMatcher().knnMatch(sd, dd, k=2)
    good = [f for f, s in matches if f.distance < .72*s.distance]
    if len(good) < 12:
        raise ValueError("No matching image found.")
    p = src[[m.queryIdx for m in good]]
    q = dst[[m.trainIdx for m in good]]
    mat, inliers = cv.findHomography(q, p, cv.RANSAC, 2.5)
    if mat is None or inliers.sum() < max(12, .45 * len(p)):
        raise ValueError("Unreliable registration.")
    h, w = a.shape[:2]
    area = cv.contourArea(cv.convexHull(p[inliers.ravel() > 0])) / (w*h)
    if area < .1:
        raise ValueError("Too little matched area.")
    warped = cv.warpPerspective(b, mat, (w, h))
    return a, warped, {'matches': len(good), 'inliers': int(inliers.sum()), 'area': round(area, 4)}


def measure(a, b):
    a, b, info = align(a, b)
    h, w = a.shape[:2]
    stride = max(4, round(max(h, w)/104))
    yy, xx = np.mgrid[stride:h-stride:stride, stride:w-stride:stride]

    def patches(image):
        sample = lambda x: cv.blur(x, (stride, stride))[yy, xx]
        mean = sample(image)
        std = np.sqrt(np.maximum(0, sample(image**2) - mean**2))
        good = (std.max(axis=-1) < .055) & (mean.min(axis=-1) > .01) & (mean.max(axis=-1) < .99)
        return mean, good

    x, valid_x = patches(a)
    y, valid_y = patches(b)
    keep = valid_x & valid_y
    info['count'] = int(keep.sum())
    if info['count'] < 80:
        raise ValueError("Too few flat, unclipped blocks.")
    return x[keep].astype(float), y[keep].astype(float), info


def sample_pair(png, jpeg):
    # Both files must already represent sRGB. Never silently interpret a RAW as RGB.
    a = cv.imdecode(np.fromfile(png, np.uint8), cv.IMREAD_UNCHANGED)
    b = cv.imdecode(np.fromfile(jpeg, np.uint8), cv.IMREAD_REDUCED_COLOR_2)
    if a is None or a.dtype != np.uint16 or a.ndim != 3 or a.shape[-1] != 3 or b is None:
        raise ValueError("Expected 16-bit RGB PNG and matching sRGB JPEG.")
    return measure(a[:, :, ::-1].astype('f')/65535, b[:, :, ::-1].astype('f')/255)
