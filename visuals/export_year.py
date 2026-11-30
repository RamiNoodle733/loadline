"""Export the last 365 complete days of ERCOT hourly demand (GW) as a day x hour grid for Blender.

python visuals/export_year.py visuals/year.csv

Hours are hour-beginning in Central time. A missing DST hour is filled from its neighbors; a day
EIA is missing entirely is filled by blending the days on either side, and the script says which.
"""
import sys
import pandas as pd
from loadline import eia

out = sys.argv[1]
demand = eia.load()["demand_mw"].dropna()
idx = demand.index
if idx.tz is None:
    idx = idx.tz_localize("UTC")
start = (idx - pd.Timedelta(hours=1)).tz_convert("America/Chicago")  # hour beginning, Central
frame = pd.DataFrame({"gw": demand.to_numpy() / 1000, "day": start.date, "hour": start.hour})
counts = frame.groupby("day").size()
grid = frame.groupby(["day", "hour"])["gw"].mean().unstack("hour").reindex(columns=range(24))
complete = counts[counts >= 23].index
last = max(complete)
days = pd.date_range(end=pd.Timestamp(last), periods=365, freq="D").date
grid = grid.reindex(days)
filled = [str(d) for d in grid.index if grid.loc[d].isna().sum() > 2]  # whole days EIA is missing
grid = grid.interpolate(axis=1, limit=2, limit_area="inside")  # a missing hour or two (DST)
grid = grid.interpolate(axis=0, limit_direction="both")  # a missing day: blend its neighbors
assert not grid.isna().any().any(), "gaps in the year"
print("filled whole days:", filled)
grid.columns = [f"h{h:02d}" for h in range(24)]
grid.index.name = "day"
grid.round(3).to_csv(out)

flat = grid.stack()
(peak_day, peak_hour), peak = flat.idxmax(), flat.max()
print(f"days {grid.index[0]} .. {grid.index[-1]} ({len(grid)})")
print(f"min {flat.min():.1f} GW  max {peak:.1f} GW on {peak_day} {peak_hour}")
daily_peak = grid.max(axis=1)
print("top daily peaks:", daily_peak.sort_values(ascending=False).head(5).round(1).to_dict())
winter = daily_peak[[d.month in (12, 1, 2) for d in daily_peak.index]]
print("winter top:", winter.sort_values(ascending=False).head(3).round(1).to_dict())
