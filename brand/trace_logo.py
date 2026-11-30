"""Trace a Codex logo PNG into a clean vector SVG.

1. Mark coverage = green channel x alpha (the PNGs have semi-transparent backgrounds).
2. Contours at 50% coverage, simplified with Douglas-Peucker.
3. Optical cleanup: edges within a few degrees of horizontal become exactly horizontal, edges near
   the mark's dominant slant all get exactly that slant, and corners are re-solved as line
   intersections, so parallel edges really are parallel.
4. Fidelity check: rasterize the traced polygons and compare with the original coverage (IoU).
"""
import math
import sys

import contourpy
import numpy as np
from PIL import Image, ImageDraw

src, out_svg, out_png = sys.argv[1], sys.argv[2], sys.argv[3]
a = np.asarray(Image.open(src).convert("RGBA")).astype(float)
cov = np.clip((a[..., 1] * a[..., 3] / 255.0 - 60) / 80, 0, 1)
H, W = cov.shape

gen = contourpy.contour_generator(z=cov, name="serial", line_type="Separate")
rings = [r for r in gen.lines(0.5) if len(r) > 20]


def dp(points, tol):
    """Douglas-Peucker on an open polyline."""
    if len(points) < 3:
        return points
    start, end = points[0], points[-1]
    seg = end - start
    norm = np.hypot(*seg) or 1.0
    rel = points - start
    dist = np.abs(seg[0] * rel[:, 1] - seg[1] * rel[:, 0]) / norm
    i = int(dist.argmax())
    if dist[i] > tol:
        return np.vstack([dp(points[: i + 1], tol)[:-1], dp(points[i:], tol)])
    return np.vstack([start, end])


def simplify(ring, tol=1.6):
    ring = ring[:-1] if np.allclose(ring[0], ring[-1]) else ring
    far = int(np.hypot(*(ring - ring[0]).T).argmax())  # split a closed ring at its farthest point
    left, right = dp(ring[: far + 1], tol), dp(np.vstack([ring[far:], ring[:1]]), tol)
    poly = np.vstack([left[:-1], right[:-1]])
    # drop tiny edges left by anti-aliasing at corners
    keep = [poly[0]]
    for p in poly[1:]:
        if np.hypot(*(p - keep[-1])) > 5:
            keep.append(p)
    return np.array(keep)


polys = [simplify(r) for r in rings]

# dominant slant: length-weighted median angle of long, clearly non-horizontal edges
angles, weights = [], []
for poly in polys:
    for p, q in zip(poly, np.roll(poly, -1, axis=0)):
        dx, dy = q - p
        length = math.hypot(dx, dy)
        ang = math.degrees(math.atan2(dy, dx)) % 180
        if length > 25 and 30 < ang < 150:
            angles.append(ang)
            weights.append(length)
order = np.argsort(angles)
cum = np.cumsum(np.array(weights)[order])
slant = float(np.array(angles)[order][np.searchsorted(cum, cum[-1] / 2)])
print(f"{src.split(chr(92))[-1]}: slant {slant:.1f} deg from horizontal ({90 - abs(slant - 90):.1f} deg lean)")


def snap(poly):
    lines = []
    for p, q in zip(poly, np.roll(poly, -1, axis=0)):
        dx, dy = q - p
        ang = math.degrees(math.atan2(dy, dx)) % 180
        mid = (p + q) / 2
        if min(ang, 180 - ang) < 6:
            d = np.array([1.0, 0.0])
        elif abs(ang - slant) < 6:
            d = np.array([math.cos(math.radians(slant)), math.sin(math.radians(slant))])
        else:
            d = (q - p) / (math.hypot(dx, dy) or 1)
        lines.append((mid, d))
    pts = []
    for k in range(len(lines)):
        (p1, d1), (p2, d2) = lines[k - 1], lines[k]
        m = np.column_stack([d1, -d2])
        if abs(np.linalg.det(m)) < 1e-6:
            pts.append((p1 + p2) / 2)
        else:
            t = np.linalg.solve(m, p2 - p1)
            pts.append(p1 + t[0] * d1)
    return np.array(pts)


polys = [snap(p) for p in polys]

# fidelity check
check = Image.new("L", (W, H), 0)
draw = ImageDraw.Draw(check)
for poly in polys:  # even-odd: XOR each ring in
    layer = Image.new("L", (W, H), 0)
    ImageDraw.Draw(layer).polygon([tuple(v) for v in poly], fill=255)
    check = Image.fromarray(np.bitwise_xor(np.asarray(check), np.asarray(layer)))
traced = np.asarray(check) > 127
orig = cov > 0.5
iou = (traced & orig).sum() / (traced | orig).sum()
print(f"  {len(polys)} shapes, {sum(len(p) for p in polys)} corners, IoU vs original {iou:.4f}")

# SVG, cropped to the mark with an even margin
allpts = np.vstack(polys)
x0, y0 = allpts.min(0)
x1, y1 = allpts.max(0)
side = max(x1 - x0, y1 - y0) * 1.25
cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
ox, oy = cx - side / 2, cy - side / 2
scale = 512 / side
d = " ".join("M" + " L".join(f"{(x - ox) * scale:.2f},{(y - oy) * scale:.2f}" for x, y in p) + " Z" for p in polys)
with open(out_svg, "w") as f:
    f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
            f'<path fill="currentColor" fill-rule="evenodd" d="{d}"/></svg>\n')

# preview: traced outline over the original
prev = Image.fromarray((np.stack([cov] * 3, -1) * np.array([24, 168, 116]) + (1 - np.stack([cov] * 3, -1)) * np.array([11, 15, 14])).astype(np.uint8))
pd = ImageDraw.Draw(prev)
for poly in polys:
    pd.line([tuple(v) for v in poly] + [tuple(poly[0])], fill=(240, 165, 58), width=3)
prev.save(out_png)
