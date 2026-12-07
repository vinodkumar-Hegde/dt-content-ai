"""Shared geometry helpers for the teaching diagrams (paths as SVG strings)."""
import math


def f(v):
    return f"{v:.1f}"


def poly(pts, close=False):
    d = "M" + " L".join(f"{f(x)} {f(y)}" for x, y in pts)
    return d + (" Z" if close else "")


def smooth(pts, close=False):
    n = len(pts)
    if n < 3:
        return poly(pts, close)
    P = list(pts)
    d = f"M{f(P[0][0])} {f(P[0][1])}"
    for i in (range(n) if close else range(n - 1)):
        p0 = P[(i - 1) % n] if (close or i > 0) else P[0]
        p1, p2 = P[i], P[(i + 1) % n]
        p3 = P[(i + 2) % n] if (close or i + 2 < n) else P[-1]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += f" C{f(c1[0])} {f(c1[1])} {f(c2[0])} {f(c2[1])} {f(p2[0])} {f(p2[1])}"
    return d + (" Z" if close else "")


def offset(pts, w):
    L, R = [], []
    for i, (x, y) in enumerate(pts):
        a, b = pts[max(0, i - 1)], pts[min(len(pts) - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1
        nx, ny = -dy / n, dx / n
        L.append((x + nx * w / 2, y + ny * w / 2))
        R.append((x - nx * w / 2, y - ny * w / 2))
    return L, R


def tube(pts, w):
    L, R = offset(pts, w)
    return smooth(L) + " L" + smooth(R[::-1])[1:] + " Z"


def tube_open(pts, w):
    L, R = offset(pts, w)
    return smooth(L) + " " + smooth(R)


def ell(cx, cy, rx, ry, n=28):
    return smooth([(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)], close=True)


def rrect(x, y, w, h, r):
    return (f"M{f(x + r)} {f(y)} L{f(x + w - r)} {f(y)} Q{f(x + w)} {f(y)} {f(x + w)} {f(y + r)} L{f(x + w)} {f(y + h - r)} Q{f(x + w)} {f(y + h)} {f(x + w - r)} {f(y + h)} "
            f"L{f(x + r)} {f(y + h)} Q{f(x)} {f(y + h)} {f(x)} {f(y + h - r)} L{f(x)} {f(y + r)} Q{f(x)} {f(y)} {f(x + r)} {f(y)} Z")


def wavy(x1, y1, x2, y2, amp, waves, n=40):
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy)
    nx, ny = -dy / L, dx / L
    return [(x1 + dx * t / n + nx * amp * math.sin(t / n * waves * 2 * math.pi), y1 + dy * t / n + ny * amp * math.sin(t / n * waves * 2 * math.pi)) for t in range(n + 1)]


def mirror(pts, cx):
    return [(2 * cx - x, y) for x, y in pts]


def spiral(cx, cy, r0, r1, turns, n=60):
    return [(cx + (r0 + (r1 - r0) * i / n) * math.cos(i / n * turns * 2 * math.pi), cy + (r0 + (r1 - r0) * i / n) * math.sin(i / n * turns * 2 * math.pi)) for i in range(n + 1)]


def bone(p1, p2, w=10, knob=7):
    return tube([p1, p2], w) + " " + ell(p1[0], p1[1], knob, knob * 0.8, 16) + " " + ell(p2[0], p2[1], knob, knob * 0.8, 16)


def part(name, d, ax, ay, note=""):
    return {"name": name, "d": d, "ax": ax, "ay": ay, "note": note}


def body_details(cx=150):
    """A plain front-view body outline (head, trunk, arms, legs) used as faint context behind organ systems."""
    head = ell(cx, 52, 34, 42)
    trunk = smooth([(cx - 40, 96), (cx, 104), (cx + 40, 96), (cx + 72, 112), (cx + 82, 170), (cx + 72, 250), (cx + 56, 330), (cx + 44, 352), (cx, 358), (cx - 44, 352), (cx - 56, 330), (cx - 72, 250), (cx - 82, 170), (cx - 72, 112)], True)
    arm = tube([(cx - 76, 118), (cx - 100, 190), (cx - 108, 270), (cx - 112, 335)], 30)
    leg = smooth([(cx - 44, 352), (cx, 358), (cx - 4, 470), (cx - 10, 580), (cx - 12, 636), (cx - 44, 636), (cx - 46, 580), (cx - 50, 470)], True)
    return [head, trunk, arm, tube([(cx + 76, 118), (cx + 100, 190), (cx + 108, 270), (cx + 112, 335)], 30), leg,
            smooth([(cx + 44, 352), (cx, 358), (cx + 4, 470), (cx + 10, 580), (cx + 12, 636), (cx + 44, 636), (cx + 46, 580), (cx + 50, 470)], True)]
