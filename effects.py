"""Exit effects and their sounds.

Every effect is fn(live, bg, mask, t) -> frame. mask is float32 HxW 0..1 (the person),
t runs 0 (fully visible) -> 1 (gone); t=0 returns live and t=1 returns bg exactly.
Pattern: the room crossfades from live to bg, the person layer (live where mask) animates on top.
Particles come from a fixed seed, so the same t gives the same frame and nothing strobes.
"""
import math
import wave
from collections import namedtuple
from functools import lru_cache

import cv2
import numpy as np

Effect = namedtuple("Effect", "name fn duration sound")
RANDOM, RANDOM_NAME = "random", "Random"
SR = 44100


def smoothstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def write_wav(path, x):
    """float -1..1 mono -> 16-bit 44.1 kHz wav."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


# --- frame helpers ---

@lru_cache(4)
def _grid(h, w):
    return np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))


@lru_cache(16)
def _noise(h, w, cells, seed):
    """Smooth 0..1 noise with about `cells` blobs across the width."""
    small = np.random.default_rng(seed).random((max(2, cells * h // w), cells)).astype(np.float32)
    n = cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)
    return cv2.normalize(n, None, 0, 1, cv2.NORM_MINMAX)


def _bbox(mask):
    x, y, w, h = cv2.boundingRect((mask > 0.5).astype(np.uint8))
    return (x, y, w, h) if w and h else None


def _points(mask, n, seed):
    """Fixed points inside the person: (xs, ys, keep, rng). Draw per-particle extras from rng
    with size n and index them with keep, so they stay stable from frame to frame."""
    rng = np.random.default_rng(seed)
    u, v = rng.random(n), rng.random(n)
    box = _bbox(mask)
    if box is None:
        return np.zeros(0, int), np.zeros(0, int), np.zeros(n, bool), rng
    x0, y0, bw, bh = box
    xs, ys = (x0 + u * (bw - 1)).astype(int), (y0 + v * (bh - 1)).astype(int)
    keep = mask[ys, xs] > 0.5
    return xs[keep], ys[keep], keep, rng


def _room(live, bg, mask, t):
    """float32 room: the live room fading to the captured one; behind the person it's bg."""
    b = bg.astype(np.float32)
    n = mask.shape[0] // 48 | 1  # grow the hole a little, or the soft mask edge leaves a ghost outline
    k = (1 - cv2.dilate(mask, np.ones((n, n), np.uint8))) * (1 - smoothstep(t))
    return b + (live.astype(np.float32) - b) * k[..., None]


def _over(base, layer, alpha):
    a = alpha[..., None] if alpha.ndim == 2 else alpha
    return base + (np.asarray(layer, np.float32) - base) * a


def _u8(x):
    return np.clip(x, 0, 255).astype(np.uint8)


def _ends(fn):
    def run(live, bg, mask, t):
        if t <= 0:
            return live.copy()
        if t >= 1:
            return bg.copy()
        return fn(live, bg, np.asarray(mask, np.float32), float(t))
    run.__name__ = fn.__name__
    return run


# --- effects ---

@lru_cache(4)
def _streaks(w):
    s = np.zeros(w, np.float32)
    rng = np.random.default_rng(7)
    for x in rng.integers(0, w, 25):
        s[x:x + rng.integers(2, 10)] = rng.uniform(0.3, 0.8)
    return s


@_ends
def transmission(live, bg, mask, t):
    """Wave warp + white speed streaks on the person, fading out."""
    h, w = mask.shape
    gx, gy = _grid(h, w)
    wave_ = (math.sin(math.pi * t) * 40 * np.sin(gy[:, :1] / 12 + t * 6)).astype(np.float32)
    mx = gx + wave_
    layer = cv2.remap(live, mx, gy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    m = cv2.remap(mask, mx, gy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    out = _over(_room(live, bg, mask, t), layer, m * (1 - smoothstep(t)))
    s = (_streaks(w)[None, :] * math.sin(math.pi * t) * m)[..., None]
    return _u8(out + (255 - out) * s)


def _crow_poly(cx, cy, s, tilt, flap):
    """A bird seen from behind: body, tail, two swept wings. flap -1 (down) .. 1 (up)."""
    tip, elb = -0.55 * flap, -0.15 * flap - 0.05
    pts = np.array([(0, -0.15), (0.14, -0.05), (0.45, elb), (1.0, tip), (0.7, tip + 0.12), (0.55, elb + 0.2),
                    (0.16, 0.14), (0.1, 0.42), (0, 0.36), (-0.1, 0.42), (-0.16, 0.14), (-0.55, elb + 0.2),
                    (-0.7, tip + 0.12), (-1.0, tip), (-0.45, elb), (-0.14, -0.05)])
    c, sn = math.cos(tilt), math.sin(tilt)
    rot = pts @ np.array([[c, sn], [-sn, c]])
    return (rot * s + (cx, cy)).astype(np.int32)


@_ends
def crows(live, bg, mask, t):
    """The body darkens, breaks apart in patches, and black crows and feathers scatter outward."""
    h, w = mask.shape
    room = _room(live, bg, mask, t)
    dark = 0.85 * smoothstep(t / 0.3)
    gone = smoothstep((t - 0.1 - 0.45 * _noise(h, w, 24, 3)) / 0.12)
    out = _over(room, live.astype(np.float32) * (1 - dark), mask * (1 - gone))

    canvas = np.zeros((h, w), np.uint8)
    n = 110
    xs, ys, keep, rng = _points(mask, n, 11)
    if len(xs):
        cx, cy = xs.mean(), ys.mean()
        launch = (0.08 + 0.45 * rng.random(n))[keep]
        size = (h * 0.045 * (0.7 + 0.6 * rng.random(n)))[keep]
        phase = rng.random(n)[keep]
        jitter = rng.normal(0, 0.35, (n, 2))[keep]
        crow = rng.random(n)[keep] < 0.55  # the rest are feathers
        d = np.stack([xs - cx, ys - cy], 1) / max(1.0, np.hypot(xs - cx, ys - cy).max())
        d = d + jitter + (0, -0.5)
        d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-6
        for i in range(len(xs)):
            tau = (t - launch[i]) / (1 - launch[i])
            if tau <= 0:
                continue
            if crow[i]:
                dist = 1.4 * max(w, h) * tau ** 1.6
                px, py = xs[i] + d[i, 0] * dist, ys[i] + d[i, 1] * dist
                s = size[i] * min(1.0, tau * 6) * (0.8 + 0.8 * tau)
                flap = math.sin(2 * math.pi * (phase[i] + t * 6))
                poly = _crow_poly(px, py, s, 0.5 * d[i, 0], flap)
                cv2.fillPoly(canvas, [poly], 255, cv2.LINE_AA)
                cv2.circle(canvas, (int(px - s * 0.15 * d[i, 0]), int(py - s * 0.2)), max(1, int(s * 0.14)), 255, -1, cv2.LINE_AA)
            else:  # feather: drifts out a little, then sways and falls
                px = xs[i] + d[i, 0] * h * 0.25 * tau + math.sin(phase[i] * 6 + tau * 9) * size[i] * 0.6
                py = ys[i] + d[i, 1] * h * 0.1 * tau + h * 0.3 * tau * tau
                ang = phase[i] * 360 + tau * 400
                fl = max(1, int(size[i] * 0.4))
                cv2.ellipse(canvas, (int(px), int(py)), (fl, max(1, fl // 4)), ang, 0, 360, 255, -1, cv2.LINE_AA)
    a = canvas.astype(np.float32) * ((1 - smoothstep((t - 0.8) / 0.2)) / 255)
    return _u8(_over(out, np.array((22, 18, 18), np.float32), a))


@_ends
def dust(live, bg, mask, t):
    """Thanos snap: the body crumbles right to left into dust that drifts off to the right."""
    h, w = mask.shape
    room = _room(live, bg, mask, t)
    box = _bbox(mask)
    if box is None:
        return _u8(room)
    x0, y0, bw, bh = box
    gx, _ = _grid(h, w)
    xn = np.clip((gx - x0) / bw, 0, 1)
    thr = 0.7 * (1 - xn) + 0.15 * _noise(h, w, 40, 5) + 0.15 * _noise(h, w, 300, 6)
    front = -0.05 + 1.1 * (t - 0.05) / 0.7
    keep = smoothstep((thr - front) / 0.02)
    ash = 1 - 0.55 * np.exp(-((thr - front) / 0.05) ** 2)  # darkening right at the crumbling edge
    out = _over(room, live.astype(np.float32) * ash[..., None], mask * keep)

    n = 4000
    xs, ys, k, rng = _points(mask, n, 21)
    if len(xs):
        r = rng.random((n, 4))[k]
        start = 0.05 + 0.7 * (thr[ys, xs] + 0.05) / 1.1
        tau = np.clip((t - start) / 0.45, 0, 1)
        on = tau > 0
        xs, ys, r, tau = xs[on], ys[on], r[on], tau[on]
        col = live[ys, xs].astype(np.float32)
        dustc = np.array((70, 92, 115), np.float32)
        col += (dustc - col) * np.minimum(1, tau * 1.5)[:, None]
        e = tau ** 1.3
        px = xs + w * 0.28 * (0.5 + r[:, 0]) * e + np.sin(r[:, 2] * 6 + tau * 8) * 10 * tau
        py = ys - h * 0.18 * r[:, 1] * e + np.cos(r[:, 3] * 6 + tau * 7) * 8 * tau
        alpha = ((1 - tau) ** 0.6 * (1 - smoothstep((t - 0.85) / 0.15)))[:, None]
        big = r[:, 3] < 0.4
        for dx, dy, sel in ((0, 0, None), (1, 0, None), (0, 1, None), (1, 1, None), (2, 0, big), (2, 1, big)):
            X, Y = (px + dx).astype(int), (py + dy).astype(int)
            ok = (X >= 0) & (X < w) & (Y >= 0) & (Y < h)
            if sel is not None:
                ok &= sel
            out[Y[ok], X[ok]] += (col[ok] - out[Y[ok], X[ok]]) * alpha[ok]
    return _u8(out)


@_ends
def smoke(live, bg, mask, t):
    """Cartoon smoke bomb: grey billows burst out of the body, hide it, then thin out and clear."""
    h, w = mask.shape
    room = _room(live, bg, mask, t)
    out = _over(room, live, mask * (1 - smoothstep((t - 0.12) / 0.2)))
    f = 4  # billows are drawn at 1/4 size, then blurred and scaled up
    sh, sw = h // f, w // f
    small = cv2.resize(mask, (sw, sh), interpolation=cv2.INTER_AREA)
    n = 60
    xs, ys, keep, rng = _points(small, n, 31)
    if not len(xs):
        return _u8(out)
    rad = (0.5 + rng.random(n))[keep]
    bright = (0.55 + 0.45 * rng.random(n))[keep]
    cx, cy = xs.mean(), ys.mean()
    box = _bbox(small)
    size = max(box[2], box[3])
    grow = smoothstep(t / 0.3)
    burst = 0.15 + 0.6 * grow + 0.3 * t
    alpha, shade = np.zeros((sh, sw), np.float32), np.zeros((sh, sw), np.float32)
    for i in np.argsort(bright):  # brighter billows on top
        px = xs[i] + (xs[i] - cx) * 0.5 * grow
        py = ys[i] + (ys[i] - cy) * 0.4 * grow - size * 0.12 * t
        r = max(1, int(size * 0.13 * rad[i] * burst))
        cv2.circle(alpha, (int(px), int(py)), r, 1.0, -1, cv2.LINE_AA)
        cv2.circle(shade, (int(px - r * 0.2), int(py - r * 0.25)), max(1, int(r * 0.8)), float(bright[i]), -1, cv2.LINE_AA)
        cv2.circle(shade, (int(px + r * 0.15), int(py + r * 0.3)), max(1, int(r * 0.6)), float(bright[i]) * 0.6, -1, cv2.LINE_AA)
    sig = max(1.0, size * 0.03)
    alpha = cv2.GaussianBlur(alpha, (0, 0), sig)
    shade = cv2.GaussianBlur(shade, (0, 0), sig * 1.5)
    fade = smoothstep(t / 0.06) * (1 - smoothstep((t - 0.45) / 0.5))
    wisp = _noise(sh, sw, 18, 9)
    d = np.clip(alpha * 1.4 - (1 - fade) * (0.3 + wisp), 0, 1) * fade
    grey = 135 + 110 * np.clip(shade / np.maximum(alpha, 1e-3), 0, 1)
    d = cv2.resize(d, (w, h))
    grey = cv2.resize(grey.astype(np.float32), (w, h))
    return _u8(_over(out, grey[..., None], d))


@_ends
def ragequit(live, bg, mask, t):
    """RGB split + scanlines + glitch bands, then an old-TV collapse to a line, a dot, and off."""
    h, w = mask.shape
    room = _room(live, bg, mask, t)
    box = _bbox(mask)
    if box is None:
        return _u8(room)
    x0, y0, bw, bh = box
    cx, cy = x0 + bw / 2, y0 + bh / 2
    split = int(min(w, h) * 0.035 * smoothstep(t / 0.3))
    lf = live.astype(np.float32)
    P = np.empty_like(lf)
    A = np.empty_like(lf)
    for c, sx in ((0, -split), (1, 0), (2, split)):  # B left, R right
        m = np.roll(mask, sx, axis=1)
        A[..., c] = m
        P[..., c] = np.roll(lf[..., c], sx, axis=1) * m
    rng = np.random.default_rng(int(t * 30))  # new glitch bands every ~1/30 of the effect
    if t < 0.5:
        for _ in range(4):
            y, bhgt = int(y0 + rng.random() * bh), int(bh * rng.uniform(0.02, 0.08))
            dx = int(rng.normal(0, bw * 0.08))
            P[y:y + bhgt] = np.roll(P[y:y + bhgt], dx, axis=1)
            A[y:y + bhgt] = np.roll(A[y:y + bhgt], dx, axis=1)
    P[::4] *= 1 - 0.5 * smoothstep(t / 0.2)  # scanlines
    P[1::4] *= 1 - 0.5 * smoothstep(t / 0.2)
    sy = max(0.004, 1 - smoothstep((t - 0.3) / 0.3))
    sx = max(0.004, 1 - smoothstep((t - 0.55) / 0.2))
    M = np.float32([[sx, 0, cx * (1 - sx)], [0, sy, cy * (1 - sy)]])
    P = cv2.warpAffine(P, M, (w, h))
    A = cv2.warpAffine(A, M, (w, h)) * (1 - smoothstep((t - 0.5) / 0.12))
    white = smoothstep((t - 0.3) / 0.25)
    P += (255 * A - P) * white
    out = room * (1 - A) + P
    glow = smoothstep((t - 0.45) / 0.1) * (1 - smoothstep((t - 0.82) / 0.16))
    if glow > 0:  # the bright line / dot, drawn in a strip around cy
        pad = 40
        r0, r1 = max(0, int(cy) - pad), min(h, int(cy) + pad)
        strip = np.zeros((r1 - r0, w), np.float32)
        half = max(4, int(bw / 2 * sx))
        cv2.ellipse(strip, (int(cx), int(cy) - r0), (half, 2 + int(3 * (1 - sx))), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
        s = strip + 1.5 * cv2.GaussianBlur(strip, (0, 0), 8)
        out[r0:r1] += (255 * glow * s)[..., None] * np.float32((0.95, 1.0, 0.9))
    return _u8(out)


@lru_cache(4)
def _columns(w):
    rng = np.random.default_rng(41)
    c = rng.random(w).astype(np.float32) ** 6
    c = cv2.GaussianBlur(c[None, :], (0, 0), 1.2)[0]
    return c / c.max(), rng.random(w).astype(np.float32) * 6.28


@_ends
def beam(live, bg, mask, t):
    """Transporter: shimmering light columns, then a sparkling front wipes the body away top to bottom."""
    h, w = mask.shape
    room = _room(live, bg, mask, t)
    box = _bbox(mask)
    if box is None:
        return _u8(room)
    x0, y0, bw, bh = box
    _, gy = _grid(h, w)
    yn = (gy[:, :1] - y0) / bh  # (h, 1)
    front = -0.08 + 1.16 * smoothstep((t - 0.15) / 0.75)
    vis = smoothstep((yn - front) / 0.04)
    out = _over(room, live, mask * vis)
    cols, ph = _columns(w)
    twinkle = cols * (0.55 + 0.45 * np.sin(ph + t * 45))
    d = yn - front
    energy = (0.45 * smoothstep(t / 0.2) * (d > 0) + 1.3 * np.exp(-(d / 0.07) ** 2)
              + 0.7 * np.exp(np.minimum(d, 0) / 0.12) * (d < 0)) * (1 - smoothstep((t - 0.85) / 0.15))
    g = mask * (0.15 + twinkle[None, :]) * energy
    color = np.float32((255, 225, 170))  # icy blue-white (BGR)
    out += g[..., None] * color * 0.8
    xs, ys, keep, rng = _points(mask, 700, 51)
    if len(xs):
        p = rng.random(700)[keep]
        dn = (ys - y0) / bh - front
        b = (np.maximum(0, np.sin(2 * np.pi * (p * 5 + t * 4))) ** 3
             * np.exp(-(dn / 0.12) ** 2) * (1 - smoothstep((t - 0.85) / 0.15)))
        on = b > 0.05
        for dx, dy, k in ((0, 0, 1.0), (1, 0, 0.5), (-1, 0, 0.5), (0, 1, 0.5), (0, -1, 0.5)):
            X, Y = np.clip(xs[on] + dx, 0, w - 1), np.clip(ys[on] + dy, 0, h - 1)
            out[Y, X] += 255 * k * b[on][:, None]
    return _u8(out)


def _star(cx, cy, r, ang):
    a = ang + np.arange(8) * np.pi / 4
    rr = np.where(np.arange(8) % 2 == 0, r, r * 0.22)
    return np.stack([cx + rr * np.cos(a), cy + rr * np.sin(a)], 1).astype(np.int32)


@_ends
def peaceout(live, bg, mask, t):
    """The person, as a white-outlined sticker cutout, spins and shrinks off to the top right corner,
    then a star twinkles there."""
    h, w = mask.shape
    out = _room(live, bg, mask, t)
    box = _bbox(mask)
    target = (w * 0.9, h * 0.1)
    if box is not None:
        x0, y0, bw, bh = box
        cx, cy = x0 + bw / 2, y0 + bh / 2
        e = smoothstep(t / 0.8)
        k = max(3, h // 70) | 1
        md = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        P = live.astype(np.float32) * mask[..., None] + (255 * (md - mask))[..., None]
        scale = max(0.0, 1 - e) ** 1.3
        M = cv2.getRotationMatrix2D((cx, cy), 600 * e ** 1.4, scale)
        M[0, 2] += (target[0] - cx) * e ** 1.5
        M[1, 2] += (target[1] - cy) * e ** 1.5
        if scale > 0.002:
            P = cv2.warpAffine(P, M, (w, h))
            A = cv2.warpAffine(md, M, (w, h))
            out = out * (1 - A[..., None]) + P
    st = math.sin(math.pi * float(np.clip((t - 0.66) / 0.34, 0, 1)))
    if st > 0:
        r = h * 0.07 * st
        tx, ty = int(target[0]), int(target[1])
        g = int(r * 1.5) + 2  # glow drawn in a small box around the star
        y0, y1, x0, x1 = max(0, ty - g), min(h, ty + g), max(0, tx - g), min(w, tx + g)
        glow = np.zeros((y1 - y0, x1 - x0, 3), np.float32)
        cv2.circle(glow, (tx - x0, ty - y0), int(r * 0.5) + 1, (120, 200, 230), -1, cv2.LINE_AA)
        out[y0:y1, x0:x1] += cv2.GaussianBlur(glow, (0, 0), max(1.0, r * 0.3)) * st
        o8 = _u8(out)
        cv2.fillPoly(o8, [_star(tx, ty, r, t * 4)], (215, 255, 255), cv2.LINE_AA)
        cv2.fillPoly(o8, [_star(tx, ty, r * 0.55, t * 4 + np.pi / 4)], (255, 255, 255), cv2.LINE_AA)
        return o8
    return _u8(out)


# --- sounds ---

def _time(dur):
    return np.arange(int(SR * dur)) / SR


def _lp(x, n):
    return np.convolve(x, np.ones(n) / n, "same")


def _save(path, x):
    write_wav(path, 0.8 * x / max(1e-9, np.abs(x).max()))


def transmission_sound(path):
    """Original anime-style 'shunk': rising zip + air burst, ~0.35 s."""
    dur = 0.35
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    zip_ = np.sin(2 * np.pi * np.cumsum(400 + 3600 * (t / dur) ** 2) / SR)
    air = np.random.default_rng(0).uniform(-1, 1, t.size) * np.exp(-t * 30)
    x = 0.6 * zip_ * np.minimum(1, t * 200) * np.exp(-t * 9) + 0.4 * air
    write_wav(path, x * 0.8)


def crows_sound(path):
    """A flock taking off: a dozen soft wing flaps that thin out."""
    t = _time(0.95)
    rng = np.random.default_rng(1)
    noise = _lp(rng.uniform(-1, 1, t.size), 14)
    x = np.zeros(t.size)
    at = 0.0
    while at < 0.8:
        dt = t - at
        env = np.where(dt >= 0, np.minimum(1, dt * 150) * np.exp(-np.maximum(dt, 0) * 35), 0)
        x += rng.uniform(0.5, 1.0) * env * (noise + 0.5 * np.sin(2 * np.pi * rng.uniform(90, 160) * t))
        at += rng.uniform(0.04, 0.1)
    _save(path, x * np.exp(-t * 2))


def dust_sound(path):
    """Sandy whisper: hissing grains that swell and blow away."""
    t = _time(0.9)
    rng = np.random.default_rng(2)
    n = rng.uniform(-1, 1, t.size)
    hiss = n - _lp(n, 6)
    grains = _lp((rng.random(t.size) < 0.004) * rng.uniform(-1, 1, t.size), 3) * 6
    _save(path, (0.6 * hiss + grains) * np.sin(np.pi * t / 0.9) ** 1.5)


def smoke_sound(path):
    """'Poof': a soft low burst of air with a thump."""
    t = _time(0.6)
    air = _lp(np.random.default_rng(3).uniform(-1, 1, t.size), 30)
    thump = np.sin(2 * np.pi * np.cumsum(150 * np.exp(-t * 6) + 45) / SR)
    env = np.minimum(1, t * 300)
    _save(path, env * (air * 3 * np.exp(-t * 8) + 0.6 * thump * np.exp(-t * 14)))


def ragequit_sound(path):
    """TV static, then the click of the power switch and a falling whine."""
    t = _time(0.55)
    rng = np.random.default_rng(4)
    chop = np.repeat(rng.uniform(0.3, 1, t.size // 600 + 1), 600)[:t.size]
    x = rng.uniform(-1, 1, t.size) * chop * 0.5 * (t < 0.33)
    c = t - 0.34
    x += (c >= 0) * np.exp(-np.maximum(c, 0) * 900) * np.sin(2 * np.pi * 2500 * t) * 1.2
    x += (c >= 0) * 0.25 * np.exp(-np.maximum(c, 0) * 25) * np.sin(2 * np.pi * np.cumsum(1500 * np.exp(-np.maximum(c, 0) * 20) + 80) / SR)
    _save(path, x)


def beam_sound(path):
    """Rising shimmer: a glassy chord gliding up, with tremolo."""
    t = _time(0.9)
    f = 500 * 3 ** (t / 0.9)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) + 0.6 * np.sin(1.5 * ph) + 0.4 * np.sin(2.01 * ph) + 0.25 * np.sin(3.02 * ph)
    x *= 0.6 + 0.4 * np.sin(2 * np.pi * 28 * t)
    _save(path, x * np.minimum(1, t * 8) * np.minimum(1, (0.9 - t) * 6))


def peaceout_sound(path):
    """A whoosh, then a bright 'ping'."""
    t = _time(1.0)
    n = np.random.default_rng(6).uniform(-1, 1, t.size)
    k = np.clip(t / 0.45, 0, 1)  # filter opens up as it rushes by
    whoosh = (_lp(n, 40) * (1 - k) * 4 + _lp(n, 6) * k) * np.sin(np.pi * k) ** 2
    p = np.maximum(t - 0.5, 0)
    ping = (t >= 0.5) * np.exp(-p * 7) * (np.sin(2 * np.pi * 1976 * p) + 0.3 * np.sin(2 * np.pi * 3952 * p))
    _save(path, 0.7 * whoosh + ping)


EFFECTS = {  # id -> Effect, in dropdown order
    "transmission": Effect("Instant Transmission (Goku)", transmission, 0.25, transmission_sound),
    "crows": Effect("Murder of Crows (Itachi)", crows, 0.8, crows_sound),
    "dust": Effect("Dust (the Snap)", dust, 0.8, dust_sound),
    "smoke": Effect("Smoke Bomb", smoke, 0.6, smoke_sound),
    "ragequit": Effect("Rage Quit", ragequit, 0.45, ragequit_sound),
    "beam": Effect("Beam Me Up", beam, 0.7, beam_sound),
    "peaceout": Effect("Peace Out", peaceout, 0.7, peaceout_sound),
}
