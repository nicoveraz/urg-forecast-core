"""How good is a forecast: rolling backtest, metrics, calibration and paired comparison."""

from urgencias_core.eval.backtest import MIN_TRAIN_WEEKS, Backtest, Window, backtest, window_cuts
from urgencias_core.eval.calibration import apply_calibration, calibration_factors
from urgencias_core.eval.compare import (
    Comparison,
    PooledComparison,
    compare_establishments,
    compare_many,
    compare_models,
    pool_comparisons,
    sign_test,
)
from urgencias_core.eval.metrics import QUANTILES, quantile_loss, score

__all__ = [
    "MIN_TRAIN_WEEKS",
    "QUANTILES",
    "Backtest",
    "Comparison",
    "PooledComparison",
    "Window",
    "apply_calibration",
    "backtest",
    "calibration_factors",
    "compare_establishments",
    "compare_many",
    "compare_models",
    "pool_comparisons",
    "quantile_loss",
    "score",
    "sign_test",
    "window_cuts",
]
