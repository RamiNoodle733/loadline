# Brand

Loadline's mark is two interlocking italic capital L's from Rami's sketch: the larger L in front,
the second tucked behind it. The primary logo is the **emblem**: that mark built as metal plates:
brushed emerald faces framed by 45° bevels of satin silver steel, with chrome edges and a faint inner glow. A plain flat version
of the mark covers the smallest sizes.

![Brand board](logo/board.png)

## Final files: [logo/](logo)

| File | Use |
|---|---|
| `emblem-hero.jpg` | the hero image: the exact Blender render, with lighting and finish polished by Codex |
| `emblem-hero-render.jpg`, `emblem-angle.jpg`, `emblem-icon.jpg`, `emblem-light.jpg` | Blender renders (2048 px): front, three-quarter, app icon, on light |
| `loadline-emblem-flat.svg`, `loadline-emblem-flat-1024.png`, `-256.png` | the emblem as flat vector facets, for 48 px and up ([sizes](logo/emblem-flat-sizes.png)) |
| `loadline-mark.svg` | the plain mark in `currentColor`, so it takes the color of the text around it |
| `loadline-mark-emerald.svg`, `loadline-mark-1024.png` | the plain mark in emerald, for dark backgrounds |
| `loadline-mark-deep.svg`, `loadline-mark-deep-1024.png` | the plain mark in deep emerald, for light backgrounds |
| `loadline-icon.svg`, `icon-512.png`, `icon-192.png`, `icon-180.png` | flat app icon: the plain mark on an obsidian rounded square (180 is the Apple touch icon) |
| `favicon.svg`, `favicon.ico`, `favicon-32.png`, `favicon-16.png` | browser tab icons, with wider gaps so the weave survives at 16 px |
| `board.png` | the brand board above, rendered from [board.html](board.html) |

## How it was made

1. **Concepts** came from image generation (Codex), using the briefs in [prompts/](prompts). Rounds of
   concepts are in [candidates/](candidates); Rami chose the woven arrangement.
2. **The vector mark**: [trace_logo.py](trace_logo.py) traced the chosen concept, and
   [finalize_mark.py](finalize_mark.py) rebuilt it with one gap width everywhere and the back L's foot
   in line with its stem. Every other version of the logo is made from this one shape.
3. **The look** came from Rami's reference boards (emerald metal with precision bevels; emerald glass
   framed in chrome). Codex turned them into concepts of this exact mark ([emerald](candidates/emerald),
   [prompt](prompts/emblem-emerald.md)), but its free renders drifted from the shape, so they're art
   direction only.
4. **The render**: [emblem_geometry.py](emblem_geometry.py) and [logo3d.py](logo3d.py) build the plates
   in Blender from the vector mark: chrome edge, silver bevels rising at 45°, a face split on the diagonal
   like a mitred frame, brushed grain running along each stroke, and a studio where each bevel
   direction faces its own light.
5. **The polish**: Codex edited the Blender hero's materials and lighting only
   ([prompt](prompts/emblem-polish-silver.md)). Comparing edge maps, the polished image's outline sits within
   about 1% of the render's, so it is still the exact mark. Its app-icon edit changed proportions by
   about 18%, so the app icon stays the Blender render.
6. **The flat emblem**: [flat_emblem.py](flat_emblem.py) draws the same plates as flat facets, shaded
   from the upper left like the renders.

```sh
uv pip install -e ".[brand]"       # shapely and Pillow, for these scripts
python brand/finalize_mark.py      # the vector mark, icons and favicons
python brand/emblem_geometry.py    # plate outlines for the 3D emblem
python brand/flat_emblem.py        # the flat emblem
blender -b --factory-startup -P brand/logo3d.py -- --geometry <abs>/brand/logo/emblem-geometry.json \
    --out <abs>/emblem --views hero,angle,icon,light --res 2048x2048 --samples 192
```

## Colors

| Name | Hex | Use |
|---|---|---|
| Emerald | #18A874 | the emblem, Loadline's forecast |
| Deep emerald | #0F7A52 | shadowed bevels, the mark on light backgrounds |
| Steel | #C9D2CF | chrome edges |
| Obsidian | #0B0F0E | background |
| Graphite | #141A18 | panels |
| Silver | #E3E9E6 | text, actual demand |
| Violet | #9085E9 | ERCOT's forecast |
| Amber | #F0A53A | hours to watch |
