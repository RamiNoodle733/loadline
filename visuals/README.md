# Visuals

The hero image is rendered in Blender from real data. None of its shapes are drawn by hand or
made by an image generator.

## What the image shows

One year of hourly electricity demand on the Texas grid, November 29, 2025 to November 28, 2026,
as 365 thin obsidian slices standing one behind another.

- Each slice is one day. Its top edge is that day's 24-hour load curve: low overnight, rising
  into the afternoon. The glowing line is that curve.
- Hours run left to right, midnight to 11 p.m. Days run away from the viewer.
- Height is demand above 30 GW, so the shape shows how demand changes, not its total.
- The white line is July 22, 2026, the year's peak: 91.1 GW in the hour from 5 to 6 p.m. Central.
- Lines on the first day of each month glow slightly brighter.
- Days are never blended into each other, because day-to-day swings from weather are real.
  Within a day, the line is a smooth curve through the 24 real hourly values.

## Files

- `year.csv`: the data behind the image, one row per day and one column per hour (GW, hour
  starting in Central time). Source: U.S. Energy Information Administration, EIA-930.
  EIA has no ERCOT data for December 5, 2025; that day is a blend of December 4 and 6.
  The nightly job rewrites it after each forecast, so the 3D year that opens the website always
  ends at the newest complete day; the renders here were made from the year ending November 28, 2026.
- `export_year.py`: writes `year.csv` from the downloaded EIA-930 files.
- `landscape.py`: builds the Blender scene from `year.csv` and renders it.

## Art direction

The look (glossy black material, emerald lines, violet backlight, mirror floor) came from two
style frames made with image generation, in [style-frames/](style-frames) with the prompt that
made them. Their landscapes are imagined; the render uses only `year.csv` for its shapes.

Finished renders are in [renders/](renders): `hero.jpg`, `object.jpg` and `banner.jpg`.

## Render it

Blender 5.2 with Cycles. Pass absolute paths.

```sh
python visuals/export_year.py visuals/year.csv
blender -b --factory-startup -P visuals/landscape.py -- --csv <abs>/visuals/year.csv \
    --out <abs>/renders/loadline-year --views hero,object,low --res 2560x1440 --samples 192
```

Views: `hero` (three-quarter, room for a headline at top left), `object` (the whole year as one
object), `low` (eye level, the summer range against the glow; `banner.jpg` is this view at
2560x1100). `--save-blend file.blend` keeps the scene for opening in Blender. On a laptop
NVIDIA T600, each 2560x1440 view takes about a minute.

## Texas in 3D: [texas.py](texas.py)

The real state outline (US Census boundaries via the us-atlas package, saved in
[texas_outline.json](texas_outline.json)) built as an obsidian slab with brushed-silver edges and a
glowing border, with violet arcs between the four cities Loadline reads weather for. It exports
`site/img/3d/texas.glb` for the website, which adds a pillar at each city as tall as that day's forecast
high, and renders [renders/texas.png](renders/texas.png) as a still.

## The backtest as bars: [bars.py](bars.py)

Three brushed-metal bars as tall as each forecast's average miss per hour in 2026, read from
`results/scorecard.json`, with glass caps in each forecast's color. Rendered on a transparent background
for the track record section of the website.

## The +1°F study's stand: [heat.py](heat.py)

An obsidian base with brushed-silver sides and an amber inlay, holding three glass panes in silver frames,
one per summer (2024, 2025, 2026). It exports `site/img/3d/heat.glb`; the website places every summer
weekday from `results/temperature_sensitivity.json` on its summer's pane (across: the day's high, up: its
peak demand) with that summer's fitted line, using the scale written at the top of the script.
[renders/heat-stand.png](renders/heat-stand.png) is a check render of the empty stand.

## The 2026 calendar: [calendar_board.py](calendar_board.py)

A year at a glance on an obsidian slab: twelve month grids framed in silver, Monday to Sunday across, with
an emerald inlay along the front. Exported twice, four months across (`site/img/3d/calendar-4.glb`, wide
screens) and three across (`calendar-3.glb`, phones). The website stands a bar on each day of the 2026
backtest, as tall as that day's average miss per hour, using the layout written at the top of the script.
[renders/calendar-base.png](renders/calendar-base.png) is a check render of the empty base.
