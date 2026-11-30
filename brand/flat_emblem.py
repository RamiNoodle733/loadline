"""The flat emblem: the 3D emblem (silver bevels, emerald faces) drawn as flat vector facets.

Each plate gets a thin steel edge, then its bevel split into one facet per side, shaded by which way
that side faces (light comes from the upper left, as in the renders), then the emerald face with a
soft gradient. Same geometry as the 3D emblem, so the two always match. Below about 48 px the plain
mark (logo/favicon-*) takes over.

python brand/flat_emblem.py  ->  brand/logo/loadline-emblem-flat.svg and PNGs at 1024 and 256 px
"""
import math
import pathlib
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import finalize_mark  # noqa: E402

OUT = pathlib.Path(__file__).parent / "logo"
STEEL_EDGE = 3.0     # mark units
BEVEL = {"front": 20.0, "back": 18.0}
LIGHT = (-0.6, -0.8)  # from the upper left (y points down)
DARKEST, LIGHTEST = (64, 74, 71), (236, 241, 239)  # steel: shadowed facets to lit facets
FACE_TOP, FACE_BOTTOM = (34, 190, 132), (18, 140, 96)
BACK_DIM = 0.82


def offset(poly, distance):
    """Move every edge inward by `distance` and re-solve the corners, keeping one corner per corner."""
    area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1])) / 2
    sign = 1 if area > 0 else -1
    lines = []
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        nx, ny = -dy / length * sign, dx / length * sign  # inward normal
        lines.append(((x0 + nx * distance, y0 + ny * distance), (dx, dy)))
    corners = []
    for k in range(len(lines)):
        (p1, d1), (p2, d2) = lines[k - 1], lines[k]
        det = d1[0] * -d2[1] - d1[1] * -d2[0]
        t = ((p2[0] - p1[0]) * -d2[1] - (p2[1] - p1[1]) * -d2[0]) / det
        corners.append((p1[0] + t * d1[0], p1[1] + t * d1[1]))
    return corners


def _mix(a, b, t):
    return tuple(round(u + (v - u) * t) for u, v in zip(a, b))


def _hex(color):
    return "#{:02X}{:02X}{:02X}".format(*color)


def shapes():
    """[(polygon, color or ('gradient', top, bottom))] in drawing order: back plates first."""
    front, *back = finalize_mark.mark(16.0)
    drawn = []
    for outline, kind in [(b, "back") for b in back] + [(front, "front")]:
        dim = BACK_DIM if kind == "back" else 1.0
        drawn.append((outline, _hex(_mix((0, 0, 0), (201, 210, 207), dim))))  # steel edge
        outer = offset(outline, STEEL_EDGE)
        inner = offset(outer, BEVEL[kind])
        area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(outer, outer[1:] + outer[:1])) / 2
        sign = 1 if area > 0 else -1
        for k in range(len(outer)):
            a, b = outer[k], outer[(k + 1) % len(outer)]
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = math.hypot(dx, dy)
            outward = (dy / length * sign, -dx / length * sign)
            facing = outward[0] * LIGHT[0] + outward[1] * LIGHT[1]  # 1 = faces the light, below 0 = faces away
            color = _mix(DARKEST, LIGHTEST, 0.15 + 0.85 * max(0.0, facing))
            drawn.append(([a, b, inner[(k + 1) % len(inner)], inner[k]], _hex(_mix((0, 0, 0), color, dim))))
        drawn.append((inner, ("gradient", _hex(_mix((0, 0, 0), FACE_TOP, dim)), _hex(_mix((0, 0, 0), FACE_BOTTOM, dim)))))
    return drawn


def frame(pad=0.08):
    pts = [p for s in finalize_mark.mark(16.0) for p in s]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    side = max(max(xs) - min(xs), max(ys) - min(ys)) * (1 + 2 * pad)
    return (min(xs) + max(xs)) / 2 - side / 2, (min(ys) + max(ys)) / 2 - side / 2, side


def svg():
    ox, oy, side = frame()
    k = 1000 / side
    defs, paths = [], []
    for n, (poly, color) in enumerate(shapes()):
        d = "M" + " L".join(f"{(x - ox) * k:.1f},{(y - oy) * k:.1f}" for x, y in poly) + " Z"
        if isinstance(color, tuple):
            defs.append(f'<linearGradient id="g{n}" x1="0" y1="0" x2="0.35" y2="1">'
                        f'<stop offset="0" stop-color="{color[1]}"/><stop offset="1" stop-color="{color[2]}"/></linearGradient>')
            color = f"url(#g{n})"
        paths.append(f'<path fill="{color}" d="{d}"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000"><defs>{"".join(defs)}</defs>'
            f'{"".join(paths)}</svg>\n')


def png(size, ss=6):
    ox, oy, side = frame()
    big = size * ss
    k = big / side
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    for poly, color in shapes():
        points = [((x - ox) * k, (y - oy) * k) for x, y in poly]
        if isinstance(color, tuple):  # vertical gradient, drawn through a mask
            top, bottom = (int(color[1][i:i + 2], 16) for i in (1, 3, 5)), (int(color[2][i:i + 2], 16) for i in (1, 3, 5))
            top, bottom = tuple(top), tuple(bottom)
            ys = [p[1] for p in points]
            gradient = Image.new("RGBA", (big, big))
            g = ImageDraw.Draw(gradient)
            for row in range(int(min(ys)), int(max(ys)) + 1):
                t = (row - min(ys)) / max(1, max(ys) - min(ys))
                g.line([(0, row), (big, row)], fill=_mix(top, bottom, t) + (255,))
            mask = Image.new("L", (big, big), 0)
            ImageDraw.Draw(mask).polygon(points, fill=255)
            image.paste(gradient, (0, 0), mask)
        else:
            draw.polygon(points, fill=color)
    return image.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    (OUT / "loadline-emblem-flat.svg").write_text(svg())
    png(1024).save(OUT / "loadline-emblem-flat-1024.png")
    png(256).save(OUT / "loadline-emblem-flat-256.png")
    print("wrote loadline-emblem-flat.svg and PNGs")
