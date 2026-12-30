"""Demo mood filter: hold back a BUY when the daily sentiment is bearish."""
from __future__ import annotations

import pandas as pd

from ..config import StrategyConfig
from ..strategy import Signal, Strategy

# The AssetFeed index runs 0..100; 40 and below is its "Bearish" range.
BEARISH_MAX = 40.0


class MoodFilter:
    """Wrap a strategy and turn its BUY into HOLD on a bearish day.

    Reads the `sentiment` column of the last bar (see
    `AssetFeedMoodAdapter.add_mood`). Without a value the base signal is kept.
    As with the scorer veto, `run_backtest` treats that HOLD as an exit for an
    open long.
    """

    def __init__(self, base: Strategy, max_bearish: float = BEARISH_MAX) -> None:
        self.base = base
        self.max_bearish = max_bearish
        self.name = f"{base.name}+mood"

    def generate_signal(self, df: pd.DataFrame, config: StrategyConfig) -> Signal:
        sig = self.base.generate_signal(df, config)
        if sig["signal"] != "BUY" or "sentiment" not in df.columns:
            return sig
        sentiment = df["sentiment"].iloc[-1]
        if pd.isna(sentiment) or sentiment > self.max_bearish:
            return sig
        return {
            "signal": "HOLD",
            "reason": f"{self.base.name} BUY held back: sentiment {sentiment:.0f} is bearish",
            "score": 0.0,
            "stop_loss": None,
            "take_profit": None,
        }
