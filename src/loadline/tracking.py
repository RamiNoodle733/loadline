"""Experiment tracking with MLflow, optional: uv pip install -e ".[track]"

Runs are stored in mlflow.db at the repository root (artifacts in mlartifacts/), both kept out of git.
Browse them with:

    mlflow ui --backend-store-uri sqlite:///mlflow.db

Two experiments:
  loadline-backtest   every tuning setting as its own run, plus the walk-forward results by month
  loadline-agent-eval how the AI analyst did on the replayed briefs

Without MLflow installed, or with LOADLINE_TRACKING=0, `run` yields None and nothing is logged.
"""
import contextlib
import os
import subprocess

from .config import ROOT

DATABASE = ROOT / "mlflow.db"
ARTIFACTS = ROOT / "mlartifacts"


def available():
    if os.environ.get("LOADLINE_TRACKING", "1") == "0":
        return False
    try:
        import mlflow  # noqa: F401
    except ImportError:
        return False
    return True


def _commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


@contextlib.contextmanager
def run(experiment, name, **tags):
    """An MLflow run in `experiment`, or None when tracking is off."""
    if not available():
        yield None
        return
    import mlflow
    mlflow.set_tracking_uri(f"sqlite:///{DATABASE.as_posix()}")
    if mlflow.get_experiment_by_name(experiment) is None:
        mlflow.create_experiment(experiment, artifact_location=(ARTIFACTS / experiment).as_uri())
    mlflow.set_experiment(experiment)
    with mlflow.start_run(run_name=name, tags={"git_commit": _commit(), **tags}):
        yield mlflow
    print(f"Logged to MLflow: experiment '{experiment}', run '{name}'. "
          f"Browse with: mlflow ui --backend-store-uri sqlite:///{DATABASE.name}")


def flat(prefix, values):
    """{'a': 1} -> {'prefix.a': 1}, with None written out so MLflow keeps it."""
    return {f"{prefix}.{key}": ("none" if value is None else value) for key, value in values.items()}
