"""Tracking is optional: with it switched off (or MLflow missing), nothing is logged and nothing breaks."""
from loadline import tracking


def test_tracking_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("LOADLINE_TRACKING", "0")
    assert not tracking.available()
    with tracking.run("loadline-test", "should not be logged") as mlflow:
        assert mlflow is None


def test_flat_keeps_missing_settings():
    assert tracking.flat("loadline", {"max_depth": 4, "recency_half_life_days": None}) == {
        "loadline.max_depth": 4, "loadline.recency_half_life_days": "none"}
