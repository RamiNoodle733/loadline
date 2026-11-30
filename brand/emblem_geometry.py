"""Geometry for the 3D emblem: each plate's outline and its machined seam lines.

The seams are short engraved cuts across each plate (a straight run, a 45-degree jog, a straight run),
the detail that makes flat metal read as machined armor. They are placed by hand in the mark's
coordinates and clipped to each plate's inner face, so they always stop at its border.

python brand/emblem_geometry.py  ->  brand/logo/emblem-geometry.json  (read by brand/logo3d.py)
"""
import json
import math
import pathlib
import sys

from shapely.geometry import LineString, Polygon

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import finalize_mark  # noqa: E402

OUT = pathlib.Path(__file__).parent / "logo" / "emblem-geometry.json"
MARK_HEIGHT_3D = 4.0
FACE_INSET_3D = {"front": 0.188, "back": 0.175}  # chamfer + bezel + step + border + groove, as in logo3d.py
S = math.tan(finalize_mark.LEAN)

# Seam cuts: (start, jog start, jog end, finish) in the mark's coordinates (y down).
# Across the stem and the block: mostly horizontal with a jog down. Across the feet: along the slant with a jog left.
SEAMS = [
    [[(95, 118), (163, 118), (181, 136), (270, 136)],                          # front L, across the stem
     [(345, 262), (345 - 30 * S, 292), (327 - 30 * S, 310), (327 - 90 * S, 370)]],  # front L, across the foot
    [[(205, 186), (262, 186), (278, 202), (360, 202)]],                        # back L, across the stem
    [[(412, 370), (412 - 28 * S, 398), (396 - 28 * S, 414), (396 - 80 * S, 466)]],  # back L, across the foot
]


def main():
    shapes = finalize_mark.mark(16.0)
    height = max(y for s in shapes for _, y in s) - min(y for s in shapes for _, y in s)
    units = height / MARK_HEIGHT_3D  # mark units per 3D unit
    plates = []
    for k, (outline, seams) in enumerate(zip(shapes, SEAMS)):
        inset = FACE_INSET_3D["front" if k == 0 else "back"] * units
        face = Polygon(outline).buffer(-inset, join_style="mitre")
        cuts = []
        for seam in seams:
            clipped = LineString(seam).intersection(face.buffer(-1.5, join_style="mitre"))
            parts = getattr(clipped, "geoms", [clipped])
            cuts += [[list(map(float, p)) for p in part.coords] for part in parts if not part.is_empty]
        plates.append({"name": ["Front L", "Back L, stem", "Back L, foot"][k],
                       "outline": [list(map(float, p)) for p in outline], "seams": cuts})
    OUT.write_text(json.dumps({"units": "mark (y down)", "plates": plates}, indent=1))
    print(f"wrote {OUT.name}: {sum(len(p['seams']) for p in plates)} seams")


if __name__ == "__main__":
    main()
