"""Final Loadline mark ("Heavy"), rebuilt exactly from the traced Codex image.

Measurements below come from candidates/A-heavy.svg (traced from the generated image). The rebuild
keeps them and fixes three things a finished mark shouldn't have:
  - the gaps between the letters were 17.3, 14.8 and 15.4 units: now one width everywhere
  - the back L's foot started about 6 units left of its own stem's edge: now one straight line
  - a stray extra corner on the front stem: gone
Nothing moves by more than 6 units on the 512-unit canvas.

python brand/finalize_mark.py  ->  brand/logo/*
"""
import math
import pathlib

from PIL import Image, ImageDraw

OUT = pathlib.Path(__file__).parent / "logo"
EMERALD, DEEP, OBSIDIAN = "#18A874", "#0F7A52", "#0B0F0E"

LEAN = math.radians(15.5)  # every slanted edge leans 15.5 degrees from vertical
S = math.tan(LEAN)


def mark(gap=16.0):
    """Corners of the three shapes (y down). `gap` is the channel width, measured square to the edges."""
    top, base = 52.0, 364.0           # front L: top and baseline
    left = 51.2                       # front L: bottom-left corner
    stem = 113.8                      # front stem width, measured horizontally
    foot = 85.8                       # front foot height
    reach = 403.8                     # front foot: top-right corner
    back = 0.94                       # back L strokes are 94% of the front's
    back_top, back_reach = 143.4, 460.8

    foot_top = base - foot
    x_at = lambda x0, y0, y: x0 - S * (y - y0)        # follow a slanted edge from (x0, y0) to height y
    tl = (x_at(left, base, top), top)
    front = [
        (left, base), tl, (tl[0] + stem, top),
        (x_at(tl[0] + stem, top, foot_top), foot_top),  # inside corner
        (reach, foot_top), (x_at(reach, foot_top, base), base),
    ]
    shift = gap / math.cos(LEAN)                         # the same gap, measured along the horizontal
    back_left = lambda y: x_at(tl[0] + stem + shift, top, y)  # back L's left edge, one straight line
    block_bottom = foot_top - gap
    block_w = stem * back
    block = [
        (back_left(back_top), back_top), (back_left(back_top) + block_w, back_top),
        (back_left(block_bottom) + block_w, block_bottom), (back_left(block_bottom), block_bottom),
    ]
    bf_top, bf_bottom = base + gap, base + gap + foot * back
    back_foot = [
        (back_left(bf_top), bf_top), (back_reach, bf_top),
        (x_at(back_reach, bf_top, bf_bottom), bf_bottom), (back_left(bf_bottom), bf_bottom),
    ]
    return [front, block, back_foot]


def bounds(shapes):
    xs = [x for s in shapes for x, _ in s]
    ys = [y for s in shapes for _, y in s]
    return min(xs), min(ys), max(xs), max(ys)


def svg(shapes, fill="currentColor", pad=0.0, background=None, radius=0.0):
    x0, y0, x1, y1 = bounds(shapes)
    side = max(x1 - x0, y1 - y0) + 2 * pad
    ox, oy = x0 - (side - (x1 - x0)) / 2, y0 - (side - (y1 - y0)) / 2
    k = 1000 / side
    d = " ".join("M" + " L".join(f"{(x - ox) * k:.1f},{(y - oy) * k:.1f}" for x, y in s) + " Z" for s in shapes)
    bg = f'<rect width="1000" height="1000" rx="{radius * 1000:.0f}" fill="{background}"/>' if background else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000">{bg}'
            f'<path fill="{fill}" d="{d}"/></svg>\n')


def png(shapes, size, fill, pad=0.0, background=None, radius=0.0, ss=8):
    x0, y0, x1, y1 = bounds(shapes)
    side = max(x1 - x0, y1 - y0) + 2 * pad
    ox, oy = x0 - (side - (x1 - x0)) / 2, y0 - (side - (y1 - y0)) / 2
    big = size * ss
    k = big / side
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    if background:
        draw.rounded_rectangle([0, 0, big - 1, big - 1], radius=int(radius * big), fill=background)
    for s in shapes:
        draw.polygon([((x - ox) * k, (y - oy) * k) for x, y in s], fill=fill)
    return im.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    full, small = mark(16.0), mark(30.0)  # wider channels for 16-32 px so the weave survives
    (OUT / "loadline-mark.svg").write_text(svg(full))
    (OUT / "loadline-mark-emerald.svg").write_text(svg(full, EMERALD))
    (OUT / "loadline-mark-deep.svg").write_text(svg(full, DEEP))
    (OUT / "loadline-icon.svg").write_text(svg(full, EMERALD, pad=70, background=OBSIDIAN, radius=0.22))
    (OUT / "favicon.svg").write_text(svg(small, EMERALD, pad=20, background=OBSIDIAN, radius=0.22))
    png(full, 1024, EMERALD).save(OUT / "loadline-mark-1024.png")
    png(full, 1024, DEEP).save(OUT / "loadline-mark-deep-1024.png")
    for size in (512, 192, 180):
        png(full, size, EMERALD, pad=70, background=OBSIDIAN, radius=0.22).save(OUT / f"icon-{size}.png")
    icons = [png(small, s, EMERALD, pad=20, background=OBSIDIAN, radius=0.22) for s in (16, 32, 48)]
    icons[1].save(OUT / "favicon-32.png")
    icons[0].save(OUT / "favicon-16.png")
    icons[2].save(OUT / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)], append_images=icons[:2])
    print("wrote", sorted(p.name for p in OUT.iterdir()))
