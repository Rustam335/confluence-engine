"""AssetFeed adapter: daily mood columns to put next to any OHLCV frame.

AssetFeed counts how often people write about an asset (`mentions`, per day) and
scores the tone from 0 (very bearish) to 100 (very bullish) (`sentiment`). It
provides no prices, so this is not a `MarketAdapter`: take candles from one of
the market adapters and add the two columns with `add_mood`.

API reference:
https://assetfeed.com/market-data/api?utm_source=github&utm_medium=pr&utm_campaign=integrations&utm_content=confluence-engine

Asset classes: 'crypto' (slug, e.g. 'bitcoin'), 'stock' and 'etf' (ticker, e.g.
'AAPL'), 'forex' (pair, e.g. 'EUR-USD') and 'commodity' (slug).
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd
import requests

if TYPE_CHECKING:
    from ..config import AdapterConfig

_URL = "https://api.assetfeed.com/api/v2/get_chart_data"

# column -> `kind` of the chart endpoint
_KINDS = {"mentions": "mentions", "sentiment": "index"}


class AssetFeedMoodAdapter:
    def __init__(self, config: AdapterConfig | None = None) -> None:
        from ..config import AdapterConfig
        self._config = config or AdapterConfig()

    def fetch_mood(self, asset_class: str, identifier: str, days: int = 7) -> pd.DataFrame:
        """Return columns date (UTC day), mentions, sentiment, oldest first.

        A missing value stays NaN. It means "not known" (for sentiment, a day
        with too few posts to tell), never zero. The newest day can be behind
        today.
        """
        columns = {
            column: self._series(asset_class, identifier, kind, days)
            for column, kind in _KINDS.items()
        }
        df = pd.DataFrame(columns).sort_index()
        return df.rename_axis("date").reset_index()

    def add_mood(
        self,
        df: pd.DataFrame,
        asset_class: str,
        identifier: str,
        days: int = 7,
        lag_days: int = 2,
    ) -> pd.DataFrame:
        """Return a copy of an OHLCV frame with `mentions` and `sentiment` columns.

        A bar dated D gets the values of day D - `lag_days`. A daily value is
        only complete after its day ends and can arrive a day later still, so
        the default of 2 keeps a backtest from seeing what a live run could not.
        Bars without a value for that day get NaN.
        """
        mood = self.fetch_mood(asset_class, identifier, days).set_index("date")
        wanted = df["timestamp"].dt.normalize() - pd.Timedelta(days=lag_days)
        out = df.copy()
        for column in _KINDS:
            out[column] = wanted.map(mood[column]).astype(float)
        return out

    def _series(self, asset_class: str, identifier: str, kind: str, days: int) -> pd.Series:
        key = self._config.assetfeed_api_key
        if not key:
            raise RuntimeError("assetfeed_api_key is not set, pass it to AdapterConfig")
        r = requests.get(
            _URL,
            params={"class": asset_class, "identifier": identifier, "kind": kind, "days": days},
            headers={"Authorization": f"Bearer {key}"},
            timeout=30,
        )
        if r.status_code in (401, 403):
            raise RuntimeError(f"AssetFeed refused the API key ({r.status_code}), check assetfeed_api_key")
        if r.status_code == 429:
            raise RuntimeError("AssetFeed: the request limit of this key is reached (429), try again later")
        try:
            body = r.json()
        except ValueError:
            body = {}
        if r.status_code != 200 or not body.get("success"):
            message = (body.get("error") or {}).get("message") or body.get("message") or ""
            raise RuntimeError(f"AssetFeed error ({r.status_code}) for {kind}: {message}")
        points = body["data"]["series"]
        return pd.Series(
            [p["value"] for p in points],
            index=pd.to_datetime([p["date"] for p in points]),
            dtype=float,
        )
