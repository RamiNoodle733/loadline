"""The model must never see anything from after its deadline.

A forecast for day D may use actual demand and observed weather only through the end
of day D-2. These tests change every actual value after that point and check that the
model's inputs for day D don't change at all, then check the test would catch a leak.
"""
import numpy as np
import pandas as pd

from loadline import features
from loadline.config import CITIES
from loadline.live import day_hours

DAY = pd.Timestamp("2026-01-30")


def _fake_data(days=40, seed=0):
    rng = np.random.default_rng(seed)
    hours = pd.date_range("2026-01-01 07:00", periods=days * 24, freq="h", tz="UTC")
    demand = pd.DataFrame({"demand_mw": rng.uniform(40_000, 80_000, len(hours)),
                           "ercot_forecast_mw": rng.uniform(40_000, 80_000, len(hours))}, index=hours)
    instants = pd.date_range(hours[0] - pd.Timedelta(hours=1), hours[-1], freq="h", tz="UTC")
    weather = pd.DataFrame({f"{city}_{kind}": rng.uniform(20, 100, len(instants))
                            for city in CITIES for kind in ("temp_fc", "dew_fc", "temp_latest")}, index=instants)
    return demand, weather


def _inputs_for_day(demand, weather):
    return features.build(demand, weather).loc[day_hours(DAY), features.FEATURES]


def _change_after(demand, weather, cutoff, seed=1):
    """Replace actual demand and observed weather for every hour after `cutoff` with random numbers."""
    rng = np.random.default_rng(seed)
    demand, weather = demand.copy(), weather.copy()
    later = demand.index > cutoff
    demand.loc[later, ["demand_mw", "ercot_forecast_mw"]] = rng.uniform(40_000, 80_000, (later.sum(), 2))
    observed = [column for column in weather.columns if column.endswith("temp_latest")]
    later = weather.index > cutoff
    weather.loc[later, observed] = rng.uniform(20, 100, (later.sum(), len(observed)))
    return demand, weather


def test_inputs_for_day_d_ignore_everything_after_day_d_minus_2():
    demand, weather = _fake_data()
    deadline = day_hours(DAY - pd.Timedelta(days=2))[-1]  # the moment day D-2 ends
    before = _inputs_for_day(demand, weather)
    after = _inputs_for_day(*_change_after(demand, weather, deadline))
    pd.testing.assert_frame_equal(before, after)


def test_the_check_would_catch_a_leak():
    demand, weather = _fake_data()
    one_hour_early = day_hours(DAY - pd.Timedelta(days=2))[-2]  # changes D-2's last hour too
    before = _inputs_for_day(demand, weather)
    after = _inputs_for_day(*_change_after(demand, weather, one_hour_early))
    assert not before.equals(after)


def test_operating_days_follow_central_time_including_clock_changes():
    assert len(day_hours("2026-03-08")) == 23  # clocks spring forward
    assert len(day_hours("2026-11-01")) == 25  # clocks fall back
    hours = day_hours("2026-07-22")
    assert len(hours) == 24
    assert str(hours[0]) == "2026-07-22 06:00:00+00:00"  # 1 a.m. Central daylight time
