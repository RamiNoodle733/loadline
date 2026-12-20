"""Existing launch commands must stay offline, even with a key in the environment."""

import sys

import pytest

from loadline import brief


@pytest.mark.parametrize("args", [[], ["--skip-download"], ["--day", "2026-07-22", "--skip-download"]])
def test_legacy_launch_skips_before_io(monkeypatch, capsys, args):
    def unexpected(*args, **kwargs):
        pytest.fail("A paused run attempted to read data or call the model")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-placeholder")
    monkeypatch.setattr(sys, "argv", ["brief", *args])
    monkeypatch.setattr(brief.eia, "download", unexpected)
    monkeypatch.setattr(brief.eia, "load", unexpected)
    monkeypatch.setattr(brief, "load_dotenv", unexpected)
    monkeypatch.setattr(brief.workflow, "run", unexpected)
    brief.main()
    assert "paused" in capsys.readouterr().out


def test_paid_permission_cannot_be_abbreviated(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["brief", "--allow"])
    with pytest.raises(SystemExit) as error:
        brief.main()
    assert error.value.code == 2
