"""Test both under-jaw controls and background locking on portrait.jpg.

Pass the samples directory or --synthetic for the photo-free geometry tests.
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform in ("win32", "darwin"):
    from native.runtime import prepare_environment

    prepare_environment()
else:
    sys.path.insert(1, str(ROOT / "lib"))

import cv2 as cv
import numpy as np

import engine
import geometry
from vision import Analysis, Detector


JAW = [172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397]
MODES = (dict(double_chin=100), dict(chin_fat=100), dict(double_chin=100, chin_fat=100))


def changed(a, b):
    return np.any(a != b, axis=2)


def check_asymmetric_light(landmarks, mask, dx, depth, shade_values):
    """Distinguish a second lit fold from a single natural chin shadow."""
    # Distances measured in face widths along the local neck axis. A narrow
    # peak at 2.2% has dark skin on either side. The opposite side has only
    # a broad contact shadow, with its lowest point near 6% below the jaw.
    lit = np.interp(
        depth, [-0.08, -0.02, 0.011, 0.022, 0.035, 0.125, 0.24], [155, 126, 48, 95, 50, 77, 89]
    )
    shade = np.interp(depth, [-0.08, -0.01, 0.064, 0.14, 0.24], shade_values)
    band = (depth > 0) & (depth < 0.14) & (abs(dx) > 0.11) & (abs(dx) < 0.18)
    locked = (depth <= 0) | ~np.isin(mask, [2, 3])
    bins = 250  # roughly one pixel per bin on this synthetic face

    def profile(image, region):
        gray = cv.cvtColor(image, cv.COLOR_RGB2GRAY)[region] / 257
        indices = np.int32(depth[region] * bins)
        return np.bincount(indices, gray) / np.bincount(indices)

    def prominence(line):
        # Search for a displaced peak too. Merely moving the roll closer to
        # the jaw should not count as having removed the second highlight.
        return max(line[i] - max(line[:i].min(), line[i + 1 : 16].min()) for i in range(2, 12))

    for side in (-1, 1):
        blend = 0.5 + 0.5 * np.tanh(side * dx / 0.045)
        light = shade + (lit - shade) * blend + 0.7 * np.sin(823 * side * dx + 211 * depth)
        rgb = np.rint(light[..., None] * np.float32([1.37, 0.88, 0.66]) * 257).astype("u2")
        bright, dark = band & (side * dx > 0), band & (side * dx < 0)
        peak = prominence(profile(rgb, bright))
        shadow = profile(rgb, dark)
        assert peak > 30 and prominence(shadow) < 1
        for opts in (*MODES, dict(double_chin=35, chin_fat=65)):
            out = geometry.apply(rgb, [landmarks], [], dict(_parts=mask, **opts))
            assert np.array_equal(out[locked], rgb[locked]), (side, opts)
            remaining = prominence(profile(out, bright))
            after = profile(out, dark)
            # Remove at least three quarters of the peak, but keep the
            # natural shadow's center within 2% of the original face width.
            shift = abs(after.argmin() - shadow.argmin()) / bins
            error = np.mean(abs(after - shadow))
            assert remaining < peak / 4, (side, opts, "visible ridge", remaining, peak)
            assert shift < 0.02, (side, opts, "shadow displaced", shift)
            assert error < np.ptp(shadow) / 5, (side, opts, "shadow flattened", error)


def check_shadow_texture(landmarks, mask, dx, depth):
    """Weak ripples must not relight an entire shadow or erase fine skin detail."""

    def render(light):
        rgb = np.rint(light[..., None] * np.float32([1.37, 0.88, 0.66]) * 257).astype("u2")
        out = geometry.apply(rgb, [landmarks], [], dict(_parts=mask, double_chin=35, chin_fat=65))
        return cv.cvtColor(out, cv.COLOR_RGB2GRAY).astype("f") / 257

    # A smooth shadow has a ripple rising to just 2.56 gray levels on one
    # side. It should not create a bright patch down the neck.
    shadow = np.interp(depth, [-0.08, -0.012, 0.013, 0.067, 0.14, 0.24], [150, 128, 48, 48, 90, 93])
    ripple = (1 + np.tanh(dx / 0.041)) * 1.28 * np.exp(-((depth - 0.038) / 0.008) ** 2)
    diff = np.abs(render(shadow + ripple) - render(shadow))
    neck = np.abs(dx) < 0.16
    for low, high, limit in [(0.013, 0.080, 4), (0.080, 0.15, 2)]:
        error = np.percentile(diff[neck & (depth > low) & (depth < high)], 95)
        assert error < limit, ("weak ripple amplified", low, error)

    # A real second ridge needs correction, but a small texture varying
    # across the neck should survive the longitudinal displacement.
    lit = np.interp(
        depth, [-0.08, -0.02, 0.011, 0.022, 0.035, 0.125, 0.24], [155, 126, 48, 95, 50, 77, 89]
    )
    detail = 2 * np.sin(dx * (2 * np.pi * 256 / 6))
    patch = neck & (depth > 0.035) & (depth < 0.060)
    original = detail[patch]
    retained = (render(lit + detail) - render(lit))[patch]
    amplitude = np.dot(retained, original) / np.dot(original, original)
    assert 0.60 < amplitude < 1.40, ("texture lost or amplified", amplitude)

    # The preset darkens a reflection without borrowing skin from a
    # different position. Encode both coordinates in the channel ratios,
    # including a narrow asymmetrical ridge, and recover them after editing.
    p = engine.PRESETS["下颌去重影"]
    assert p["jaw_tone_only"] and p["double_chin"] == 80
    brightness = 14000 + 14000 * np.exp(-((depth - 0.036) / 0.012) ** 2) * (dx < -0.02)
    axes = np.stack([1 + dx, np.ones_like(dx), 1 + np.clip(depth, -0.5, 0.5)], axis=2)
    src = np.rint(brightness[..., None] * np.clip(axes, 0.1, 2)).astype("u2")
    out = geometry.apply(src, [landmarks], [], dict(_parts=mask, **p))
    altered = changed(src, out)
    assert np.all(out <= src) and np.any(src[neck] - out[neck] > 6000)
    assert not altered[(depth <= 0) | (depth > 0.11) | (dx > 0.12)].any()
    assert not altered[~np.isin(mask, [2, 3])].any()
    before = src[altered].astype(float)
    after = out[altered].astype(float)
    drift = np.max(abs(before / before[:, 1:2] - after / after[:, 1:2])) * 256
    assert drift < 0.08, ("tone-only moved a pixel", drift)
    # Either slider can drive the same strength. Disabling both restores
    # the exact source even when the checkbox stays on.
    for opts in (dict(chin_fat=80), dict(chin_fat=55, double_chin=80)):
        other = geometry.apply(src, [landmarks], [], dict(_parts=mask, jaw_tone_only=True, **opts))
        assert np.array_equal(other, out)
    assert np.array_equal(src, geometry.apply(src, [landmarks], [], dict(jaw_tone_only=True)))
    assert np.array_equal(src, geometry.apply(src, [landmarks], [], dict(_parts=mask * 0, **p)))


def check_hairline_shoulder(landmarks, mask, dx, depth):
    """A second reflection can flatten into a ledge where the jaw meets hair."""
    # A distant dark collar can be mislabeled as skin. Its edge must not
    # turn the rise out of a natural shadow into a local peak.
    collar = np.interp(depth, [-0.04, 0, 0.02, 0.10, 0.12], [135, 80, 46, 84, 16])
    rgb = np.repeat(np.rint(collar * 257).astype("u2")[..., None], 3, axis=2)
    options = dict(_parts=mask, **engine.PRESETS["下颌去重影"])
    assert np.array_equal(geometry.apply(rgb, [landmarks], [], options), rgb)

    peak = np.interp(depth, [-0.04, 0, 0.008, 0.02, 0.03, 0.10], [140, 90, 62, 84, 30, 50])
    ledge = np.interp(depth, [-0.04, 0, 0.014, 0.028, 0.10], [140, 90, 82, 30, 50])
    shade = np.interp(depth, [-0.04, 0, 0.06, 0.10], [98, 70, 40, 50])
    for side in (-1, 1):
        x = side * dx
        parts = mask.copy()
        parts[(x > 0.16 - depth) & (depth > 0)] = 1
        light = np.where(x < -0.02, shade, np.where(x < 0.08, peak, ledge))
        light[parts == 1] = 15
        rgb = np.repeat(np.rint(light * 257).astype("u2")[..., None], 3, axis=2)
        options = dict(_parts=parts, **engine.PRESETS["下颌去重影"])
        out = geometry.apply(rgb, [landmarks], [], options)
        locked = (depth <= 0) | (x < -0.10) | ~np.isin(parts, [2, 3])
        assert np.array_equal(out[locked], rgb[locked]), side
        # Compare with a straight fall between the two known endpoints.
        band = (x > 0.096) & (x < 0.117) & (depth > 0.008) & (depth < 0.016)
        line = 90 - 60 * depth[band] / 0.028
        error = np.mean(np.abs(out[..., 1][band] / 257 - line))
        assert error < 0.5 * np.mean(np.abs(ledge[band] - line)), (side, error)


def check_neck_lines(landmarks, mask, dx, dy, depth, scale, tracks):
    """Keep horizontal neck creases fixed while lifting the pad in shadow."""
    light = np.interp(depth, [-0.08, 0, 0.06, 0.14, 0.24], [155, 95, 46, 83, 91])
    for center in (0.14, 0.17, 0.20):
        light -= 14 * np.exp(-((dy - center) / 0.004) ** 2)
    # Encode depth in R/G to separate real compression from relighting.
    rgb = np.repeat((light * 257)[..., None], 3, axis=2)
    rgb[..., 0] *= 1 + np.clip(depth, -0.5, 0.5)
    rgb = np.rint(rgb).astype("u2")
    pad = (abs(dx) < 0.05) & (depth > 0.055) & (depth < 0.080)

    def measure(opts):
        out = geometry.apply(rgb, [landmarks], [], dict(_parts=mask, **opts))
        assert np.array_equal(out[depth >= 0.13], rgb[depth >= 0.13]), ("neck lines moved", opts)
        assert np.array_equal(out[depth <= 0], rgb[depth <= 0]), ("jaw moved", opts)
        line = cv.remap(out, tracks, None, cv.INTER_LINEAR).astype("f")
        step = np.diff(line[..., 0] / line[..., 1], axis=1) * scale
        assert step.min() > 0 and step.max() < 2.7, (opts, step.min(), step.max())
        lift = (out[..., 0][pad] / out[..., 1][pad] - 1 - depth[pad]) * scale
        assert np.median(lift) > 0.5, ("no lift in shadow", opts, np.median(lift))
        return np.median(lift)

    singles = [measure(opts) for opts in MODES[:2]]
    trial = measure(dict(double_chin=35, chin_fat=65))
    levels = [measure(dict(double_chin=n, chin_fat=n)) for n in (65, 75, 85, 95, 100)]
    assert 1.2 < trial < 1.8, ("35 + 65 changed", trial)
    assert np.all(np.diff(levels) > 0), levels
    assert levels[-1] > max(3 * trial, 2 * max(singles)), (trial, singles, levels)


def measure_fold(angle, occluded=False):
    """Track the original jaw arc and neck positions in a tilted face frame."""
    rad = np.deg2rad(angle)
    axes = np.float32([[np.cos(rad), np.sin(rad)], [-np.sin(rad), np.cos(rad)]])
    center, scale = np.float32([220, 315]), 256
    face = np.zeros((478, 2), "f")
    face[[10, 17, 234, 454, 33, 263]] = [
        [0, -1.23], [0, -0.19], [-0.5, -0.6], [0.5, -0.6], [-0.25, -0.68], [0.25, -0.68]
    ]
    u = np.linspace(-0.4, 0.4, len(JAW))
    face[JAW] = np.column_stack([u, -1.3 * u * u])
    landmarks = center + (face * scale) @ axes
    y, x = np.indices((490, 490), dtype="f")
    dx, dy = np.moveaxis((np.stack((x, y), axis=-1) - center) @ axes.T / scale, -1, 0)
    depth = dy - np.interp(dx, u, face[JAW, 1])
    mask = np.where(dy <= 0.25, np.where(depth > 0, 2, 3), 4).astype("u1")
    mask[abs(dx) > 0.35] = 1
    mask[abs(dx) > 0.40] = 0
    if occluded:
        # A lock of hair partly conceals one side and the skin segmentation
        # places the neck a few pixels too high. Keep the whole jaw anchored.
        mask[(depth > -0.02) & (mask == 3)] = 2
        mask[(dx < -0.13 + 0.25 * dy) & (dx > -0.35) & (dy > -0.15)] = 1
    exterior = ~np.isin(mask, [2, 3])
    above_jaw = depth <= 0
    # R/G and B/G record vertical and lateral source coordinates. Ratios
    # cancel illumination gain, so changing brightness alone cannot pass.
    ramp = np.full((*dx.shape, 3), 30000, dtype=np.uint16)
    ramp[..., 0] = np.clip(30000 + dy * 65000, 0, 65535)
    ramp[..., 2] = np.clip(30000 + dx * 65000, 0, 65535)
    neck = (depth > 0) & (depth < 0.29) & (abs(dx) < 0.29)
    axis = np.arange(-12, 78, dtype="f") / scale
    tracks = np.float32([-0.08, 0, 0.08])
    jaw = np.interp(tracks, u, face[JAW, 1]).astype("f")
    local = np.stack(np.broadcast_arrays(tracks[:, None], jaw[:, None] + axis), axis=-1)
    xy = center + (local * scale) @ axes
    max_drift = 0.0

    def custom(points=None, **options):
        params = dict(_parts=mask, _jaws=[points], **options)
        return geometry.apply(ramp, [landmarks], [], params)

    def profile(frame, options):
        nonlocal max_drift
        assert frame.dtype == np.uint16
        altered = changed(frame, ramp)
        assert not altered[above_jaw].any(), (angle, options, "jaw or lower face moved")
        assert not altered[exterior].any(), (angle, options, "hair, background or collar moved")
        assert not altered[depth >= 0.13].any(), (angle, options, "lower neck moved")
        x_source = (frame[..., 2][neck] / frame[..., 1][neck] - 1) * 30000 / 65000
        drift_px = np.max(abs(x_source - dx[neck])) * scale
        assert drift_px < 0.20, (angle, options, "lateral drift", drift_px)
        max_drift = max(max_drift, drift_px)
        line = cv.remap(frame, xy, None, cv.INTER_LINEAR).astype("f")
        moved = (line[..., 0] / line[..., 1] - 1) * 30000 / 65000 - jaw[:, None]
        step = np.diff(moved, axis=1) * scale
        assert step.min() > 0, "Folded or reversed warp"
        # A steep rise previously sampled about five source pixels per output
        # pixel and left a knife edge, even though no landmark had moved.
        assert step.max() < 2.7, (angle, options, "abrupt compression", step.max())
        # Track both targets inside the pad. The old 0.19 target is now
        # in the protected neck region, where every pixel must stay fixed.
        return np.array([np.interp([0.08, 0.10], positions, axis) for positions in moved])

    check_neck_lines(landmarks, mask, dx, dy, depth, scale, xy)
    legacy = []
    for level in (0, 25, 50, 75, 100):
        frame = custom(double_chin=level)
        assert np.array_equal(frame, custom(double_chin=level, chin_fat=0))
        legacy.append(profile(frame, {"double_chin": level}))
    widths = np.array(legacy)[:, :, 0]
    assert np.all(np.diff(widths[:, 1]) < 0), widths
    # The broad control must do more than rename the original slider. Its
    # effect should be measurable at depth even without any fold reduction.
    defaults = [frame, custom(**MODES[1]), custom(**MODES[2])]
    half = profile(custom(chin_fat=50), {"chin_fat": 50})
    broad = profile(defaults[1], MODES[1])
    combined = profile(defaults[2], MODES[2])
    pair = dict(double_chin=35, chin_fat=65)
    trial = profile(custom(**pair), pair)
    assert np.all((combined[1] < trial[1]) & (trial[1] < legacy[0][1])), trial
    assert broad[1, 1] < half[1, 1] < legacy[0][1, 1], (broad, half)
    assert broad[1, 1] < legacy[-1][1, 1] - 0.005, (broad, legacy[-1])
    assert combined[1, 1] < broad[1, 1] and combined[1, 0] < broad[1, 0]
    if not occluded:
        check_shadow_texture(landmarks, mask, dx, depth)
        check_hairline_shoulder(landmarks, mask, dx, depth)
        for shade_values in ([80, 68, 43, 68, 77], [155, 110, 43, 68, 77]):
            check_asymmetric_light(landmarks, mask, dx, depth, shade_values)
        assert np.all(np.abs(widths[:, 0] - widths[:, 2]) < 0.003), widths
        assert np.all(widths[-1] < 0.85 * widths[0]), widths
        assert np.isclose(widths[-1, 1], 0.0505, atol=0.003), "Legacy fold strength changed"
        assert np.all(broad[:, 1] < 0.09), broad
        for sample in (broad, combined):
            assert np.allclose(sample[0], sample[2], atol=0.003), sample
        auto = geometry.automatic_jaw(landmarks)
        assert np.allclose(auto, landmarks[JAW])
        assert np.array_equal(frame, custom(auto, double_chin=100))
        assert np.array_equal(frame, custom(auto[:-1], double_chin=100))
        for i, shift in ((5, -0.07), (6, 0.07), (7, -0.07)):
            # A user can deliberately tuck the boundary into a concavity or
            # shield more skin. The exact polyline must be honored either way.
            manual = auto.copy()
            manual[i] += axes[1] * (shift * scale)
            contour = face[JAW, 1].copy()
            contour[i] += shift
            new_lock = dy <= np.interp(dx, u, contour)
            for opts, default in zip(MODES, defaults):
                adjusted = custom(manual, **opts)
                assert not changed(adjusted, ramp)[new_lock | exterior].any(), (i, opts)
                assert changed(adjusted, default)[new_lock != above_jaw].any(), (i, opts)
            assert np.array_equal(custom(manual, double_chin=0, chin_fat=0), ramp)
        assert np.array_equal(custom(manual, chin=45), custom(None, chin=45))
        assert np.array_equal(geometry.automatic_jaw(landmarks), auto)
    else:
        assert widths[-1, 1] < 0.95 * widths[0, 1], widths
        # One inward detection error must not notch the original jaw.
        misplaced = landmarks.copy()
        misplaced[377] -= axes[1] * (0.04 * scale)
        err = geometry.apply(ramp, [misplaced], [], dict(double_chin=100, _parts=mask))
        shown = geometry.automatic_jaw(misplaced)
        assert np.linalg.norm(shown[7] - misplaced[377]) > 0.035 * scale
        copied = geometry.apply(
            ramp, [misplaced], [], dict(double_chin=100, _parts=mask, _jaws=[shown])
        )
        assert np.array_equal(err, copied)
        assert np.array_equal(err[above_jaw], ramp[above_jaw])
        assert np.any(err[neck] != ramp[neck])
    # Uniform skin must not acquire a painted stripe. A covered neck must
    # not cause movement of the visible face above it.
    flat = np.full_like(ramp, 30000)
    scarf = np.where(dy > -0.07, 4, mask).astype("u1")
    for opts in MODES:
        even = geometry.apply(flat, [landmarks], [], dict(_parts=mask, **opts))
        assert np.array_equal(even, flat), opts
        covered = geometry.apply(ramp, [landmarks], [], dict(_parts=scarf, **opts))
        assert np.array_equal(covered, ramp), opts
    # A bright ridge against neutral skin should lose contrast, even after
    # searching across the full neck for its displaced peak.
    ridge = (9000 * np.exp(-((depth - 0.065) / 0.019) ** 2)).astype("u2")
    lit = flat + ridge[..., None]
    center_neck = neck & (np.abs(dx) < 0.04)
    for opts in MODES[1:]:
        repaired = geometry.apply(lit, [landmarks], [], dict(_parts=mask, **opts))
        assert repaired[..., 1][center_neck].max() < 37000, opts
        assert np.array_equal(repaired[above_jaw | exterior], lit[above_jaw | exterior])
    print(
        f"Jaw at {angle} degrees, occluded={occluded}, max lateral error {max_drift:.3f}px, "
        f"central fold: {widths[:, 1].round(4)}, broad: {broad[1].round(4)}, "
        f"combined: {combined[1].round(4)}"
    )
    return np.vstack((widths, broad[:, 1], combined[:, 1]))


def check_slim_boundary():
    """A coarse segmentation must not leave the original cheek behind."""
    y, x = np.indices((480, 640), dtype="f")
    distance = np.minimum(x, 640 - x) - (128.25 + 0.36 * (y - 128))
    alpha = np.clip(0.5 + distance / 3, 0, 1)
    sky = np.float32([51000, 55000, 59000])
    skin = np.float32([33000, 22000, 16500])
    rgb = np.rint(sky + alpha[..., None] * (skin - sky)).astype("u2")
    # Red carries background detail. Green measures coverage independently.
    rgb[..., 0] += (x % 11 * 200).astype("u2")
    mask = (alpha[2::4, 2::4] >= 0.5).astype("u1") * 3
    face = np.tile(np.float32([320, 208]), (478, 1))
    face[[10, 152, 33, 263, 234, 454]] = [
        [320, 5], [320, 460], [230, 125], [410, 125], [128, 128], [512, 128]
    ]
    face[[132, 172, 361, 397]] = [[148, 180], [193, 308], [492, 180], [447, 308]]

    def profile(image):
        # Follow each scanline from the sky into the face on both sides.
        rows = image[184:302, :, 1].astype("f")
        edges = np.stack((rows[:, :280], rows[:, ::-1][:, :280]))
        return np.clip((sky[1] - edges) / (sky[1] - skin[1]), 0, 1)

    far = distance < -30
    src = profile(rgb)
    for level, minimum in ((12, 2), (65, 10)):
        params = dict(slim=level, _parts=mask)
        free = geometry.apply(rgb, [face], [], dict(params, protect_bg=False))
        locked = geometry.apply(rgb, [face], [], dict(params, protect_bg=True))
        assert np.any(free[far] != rgb[far]) and np.array_equal(locked[far], rgb[far])
        # Integrating coverage gives subpixel displacement. Check both the
        # intended slimming and row-to-row stair steps in the new outline.
        p = profile(locked)
        shift = (src - p).sum(axis=2)
        expected = (src - profile(free)).sum(axis=2)
        assert np.all(np.median(shift, axis=1) > minimum), ("lost slimming", level)
        error = np.percentile(abs(shift - expected), 95, axis=1)
        steps = np.percentile(abs(np.diff(shift, n=2, axis=1)), 95, axis=1)
        # A second edge can cancel out in the integral. The transition from
        # background to skin should also be monotone up to interpolation noise.
        reverse = np.maximum(0, -np.diff(p, axis=2)).sum(axis=2)
        ghost = np.percentile(reverse, 95, axis=1)
        assert np.all(error < 0.75), ("slim edge displaced", level, error)
        assert np.all(steps < 0.45), ("jagged slim edge", level, steps)
        assert np.all(ghost < 0.10), ("residual cheek outline", level, ghost)

    # A thin hoop meets the cheek at both ends but is missing from the mask.
    # It may move with the face. Check continuity and the enclosed gap, not its position.
    wire = np.clip(1.65 - abs(np.hypot(distance, y - 244) - 24), 0, 1)
    wire *= (x < 320) & (distance <= 1)
    hoop = np.rint(rgb * (1 - 0.94 * wire[..., None])).astype("u2")

    def gap_area(image):
        green = image[196:292, 100:240, 1]
        assert cv.connectedComponents((green < 15500).astype("u1"))[0] == 2, "broken hoop"
        # The largest bright region is the sky outside the hoop.
        stats = cv.connectedComponentsWithStats((green > 38500).astype("u1"), connectivity=4)[2]
        return sorted(stats[1:, cv.CC_STAT_AREA])[-2] if len(stats) >= 3 else 0

    area = gap_area(hoop)
    settings = dict(slim=65, _parts=mask, protect_bg=True)
    a = geometry.apply(hoop, [face], [], dict(settings, protect_skin=False))
    b = geometry.apply(hoop, [face], [], settings)
    assert not np.array_equal(a, b)
    # Measure distance from the combined silhouette, including the wire.
    sky_only = ((alpha == 0) & (wire == 0)).astype("uint8")
    far_sky = cv.distanceTransform(sky_only, cv.DIST_L2, 5) > 30
    for moved in (a, b):
        assert 0.8 * area < gap_area(moved) < 1.2 * area, "hoop detached or stretched"
        assert np.array_equal(moved[far_sky], hoop[far_sky])
        assert np.median((profile(hoop) - profile(moved)).sum(axis=2)) > 10, "pinned cheek"


def check_selection():
    """A correction must follow the person across target and resolution changes."""
    shape = np.zeros((478, 2), "f")
    shape[[10, 17, 33, 263, 234, 454]] = [
        [0, -1.2], [0, -0.2], [-0.25, -0.7], [0.25, -0.7], [-0.5, -0.6], [0.5, -0.6]
    ]
    x = np.linspace(-0.4, 0.4, len(JAW))
    shape[JAW] = np.column_stack([x, -1.3 * x * x])
    size = np.float32([480, 300])
    faces = [(shape * s + np.float32([cx, 210])) / size for s, cx in [(116, 100), (160, 360)]]
    analysis = Analysis(faces, [], np.full((300, 480), 3, "u1"))
    lines = engine.jaw_lines(analysis, {})
    assert list(lines) == ["1", "2"] and list(engine.jaw_lines(analysis, {"target": -1})) == ["2"]
    line = lines["2"]
    extreme = engine.move_anchor(faces[1], size, line, 5, [2, -2])
    assert line[4][0] < extreme[0] < line[6][0] and 0 <= extreme[1] <= 1
    line[5] = engine.move_anchor(faces[1], size, line, 5, line[5] + np.float32([0, -0.035]))
    for scale in (1, 2):
        y, x = np.indices((300 * scale, 480 * scale))
        ramp = np.dstack((x * 52, y * 96, y * 70 + 5000)).astype("u2")
        for opts in MODES:
            params = dict(opts, jaw_points={"2": line})
            auto = engine.render(ramp, analysis, opts)
            manual = engine.render(ramp, analysis, params)
            delta = changed(auto, manual)
            assert delta.any() and not delta[:, :240 * scale].any(), (opts, scale)
            assert np.array_equal(
                engine.render(ramp, analysis, dict(params, target=1)),
                engine.render(ramp, analysis, dict(opts, target=1)),
            )
            for target in (-1, 2):
                single = engine.render(ramp, analysis, dict(params, target=target))
                assert np.array_equal(single[:, 240 * scale:], manual[:, 240 * scale:])
                assert np.array_equal(single[:, :240 * scale], ramp[:, :240 * scale])
    assert engine.jaw_lines(analysis, {})["2"] != line
    print("Manual contours stayed with their faces at both resolutions.")


def main(samples):
    cv.setNumThreads(3)
    controls = {key: (lo, hi, default) for key, _, lo, hi, default in geometry.GROUPS["面部重塑"]}
    assert controls["chin_fat"] == (0, 100, 0)
    check_selection()
    check_slim_boundary()
    front = measure_fold(0)
    for angle in (-20, 20):
        assert np.allclose(measure_fold(angle), front, atol=0.003)
        measure_fold(angle, occluded=True)
    if samples is None:
        return
    img = cv.cvtColor(cv.imread(str(samples / "portrait.jpg")), cv.COLOR_BGR2RGB)
    detector = Detector()
    try:
        faces, poses, mask = detector.analyze(img).for_image(img)
    finally:
        detector.close()
    assert len(faces) == 1 and np.any(mask == 0)
    original, old_labels = img.copy(), mask.copy()

    def edit(frame=img, **params):
        return geometry.apply(frame, faces, poses, dict(_parts=mask, **params))

    assert np.array_equal(img, edit(head_size=0, double_chin=0, chin_fat=0))
    protected = edit(head_size=80)
    unlocked = edit(head_size=80, protect_bg=False)
    assert np.array_equal(protected, edit(head_size=80, protect_bg=True))
    outside = mask == 0
    before = np.count_nonzero(changed(unlocked, img) & outside)
    inside = np.count_nonzero(changed(protected, img) & ~outside)
    assert before > 0 and inside > 0
    for result in (protected, edit(head_size=-60), edit(head_size=55, body_slim=40, posture=35)):
        assert np.array_equal(img[outside], result[outside])
    print(f"Small head: {inside} foreground pixels changed; outside, {before} unlocked, 0 locked")

    # A perfectly uniform background allows an exact check for disocclusion.
    # After contraction some formerly occupied pixels should match the backdrop.
    solid = np.zeros_like(img)
    solid[outside] = [20, 50, 180]
    solid[~outside] = [200, 150, 100]
    smaller = edit(solid, head_size=80)
    uncovered = np.count_nonzero(~outside & np.all(smaller == [20, 50, 180], axis=2))
    assert uncovered > 0 and np.array_equal(smaller[outside], solid[outside])
    print(f"Edge extension: {uncovered} vacated pixels filled from the solid backdrop")

    reduced = edit(double_chin=75)
    from engine import PRESETS

    preset = PRESETS["下颌清晰"]
    assert np.array_equal(edit(**preset), edit(double_chin=preset["double_chin"]))
    contour = changed(img, reduced)
    assert contour.any() and not np.any(contour & outside)
    assert not np.array_equal(reduced, edit(chin=-75))
    assert not np.array_equal(reduced, edit(jaw_lift=75))
    x, y = np.rint(faces[0][152]).astype(int)
    mouth = int(faces[0][17, 1])
    face = np.zeros_like(mask)
    cv.fillConvexPoly(face, cv.convexHull(np.rint(faces[0][JAW]).astype("i")), 1)
    for opts in (dict(double_chin=75), *MODES):
        delta = changed(img, edit(**opts))
        assert delta.any(), opts
        assert not delta[face > 0].any(), "Jaw arc or chin tip was reshaped"
        assert not delta[:mouth].any()
        assert not delta[~np.isin(mask, [2, 3])].any()
    # The upper neck should sample from farther down. The collar must not move.
    ramp = np.empty_like(img)
    ramp[:] = np.clip(np.arange(len(img))[:, None, None] - y + 120, 0, 255)
    compressed = edit(ramp, double_chin=100)
    neck = np.s_[y + 3 : y + 16, x - 3 : x + 4]
    assert compressed[neck].mean() > ramp[neck].mean()
    assert np.array_equal(compressed[mask == 4], ramp[mask == 4])
    print(f"Double chin: {contour.sum()} changed pixels, upper neck compressed, collar fixed")
    assert np.array_equal(original, img) and np.array_equal(old_labels, mask)


if __name__ == "__main__":
    main(None if sys.argv[1] == "--synthetic" else Path(sys.argv[1]))
