"""Run the breakout demo with and without the AssetFeed mood filter.

Run:  ASSETFEED_API_KEY=... python examples/mood_filter.py

The mood history is short by default (7 days), so only the newest candles carry
a value. Older candles keep the plain breakout signal. This is an example and
not a trading signal.
"""
import os

from confluence_engine import (
    AdapterConfig,
    AssetFeedMoodAdapter,
    BreakoutDemo,
    MoodFilter,
    StrategyConfig,
    calculate_indicators,
    get_adapter,
    run_backtest,
    run_strategy,
)


def main() -> None:
    cfg = StrategyConfig()
    adapter_cfg = AdapterConfig(
        exchange="binance", assetfeed_api_key=os.environ.get("ASSETFEED_API_KEY", "")
    )
    df = get_adapter("crypto", adapter_cfg).fetch_ohlcv("BTC/USDT", "1h", limit=300)
    df = calculate_indicators(df, cfg.ema_fast, cfg.ema_slow, cfg.rsi_length)
    df = AssetFeedMoodAdapter(adapter_cfg).add_mood(df, "crypto", "bitcoin")
    print(df[["timestamp", "close", "mentions", "sentiment"]].tail())

    for strategy in (BreakoutDemo(), MoodFilter(BreakoutDemo())):
        print(strategy.name, "latest:", run_strategy(df, strategy, cfg))
        result = run_backtest(df, strategy, cfg)
        print(f"{strategy.name}: {result.n_trades} trades, return {result.return_pct:.2f}%")


if __name__ == "__main__":
    main()
