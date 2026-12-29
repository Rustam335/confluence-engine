"""Mocked tests for the AssetFeed mood adapter and the MoodFilter strategy."""
from datetime import date, timedelta

import pandas as pd
import pytest

from confluence_engine import (
    AdapterConfig,
    AssetFeedMoodAdapter,
    MoodFilter,
    StrategyConfig,
)

# The data is late: the newest day can be the day before yesterday.
LAST_DAY = date.today() - timedelta(days=2)
DAYS = [LAST_DAY - timedelta(days=i) for i in range(6, -1, -1)]
MENTIONS = [120, 130, 125, 140, 90, 80, 150]
SENTIMENT = [55, 62, None, 35, 40, 41, None]


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


def chart(values):
    series = [{"date": d.isoformat(), "value": v} for d, v in zip(DAYS, values)]
    return {"success": True, "data": {"series": series}, "meta": None}


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_get(url, params=None, headers=None, timeout=None):
        seen.append({"url": url, "params": params, "headers": headers})
        return FakeResponse(chart(MENTIONS if params["kind"] == "mentions" else SENTIMENT))

    monkeypatch.setattr("requests.get", fake_get)
    return seen


def adapter():
    return AssetFeedMoodAdapter(AdapterConfig(assetfeed_api_key="test-key"))


def bars(days):
    stamps = [pd.Timestamp(d) + pd.Timedelta(hours=15) for d in days]
    return pd.DataFrame({"timestamp": stamps, "close": [100.0] * len(stamps)})


def test_fetch_mood_asks_for_seven_days_of_each_kind(calls):
    mood = adapter().fetch_mood("crypto", "bitcoin")

    assert [c["params"]["kind"] for c in calls] == ["mentions", "index"]
    for call in calls:
        assert call["url"] == "https://api.assetfeed.com/api/v2/get_chart_data"
        assert call["params"]["days"] == 7
        assert call["params"]["class"] == "crypto"
        assert call["params"]["identifier"] == "bitcoin"
        assert call["headers"] == {"Authorization": "Bearer test-key"}
    assert list(mood.columns) == ["date", "mentions", "sentiment"]
    assert len(mood) == 7
    assert mood["date"].iloc[-1] == pd.Timestamp(LAST_DAY)


def test_null_sentiment_stays_missing_and_is_not_zero(calls):
    mood = adapter().fetch_mood("crypto", "bitcoin")

    assert pd.isna(mood["sentiment"].iloc[2])
    assert pd.isna(mood["sentiment"].iloc[6])
    assert (mood["sentiment"].dropna() > 0).all()


def test_add_mood_uses_the_day_two_days_before_each_bar(calls):
    today = date.today()
    df = bars([today - timedelta(days=1), today])

    out = adapter().add_mood(df, "crypto", "bitcoin")

    # yesterday's bar reads DAYS[5]; today's bar reads DAYS[6], which is a null day
    assert out["mentions"].tolist() == [80, 150]
    assert out["sentiment"].iloc[0] == 41
    assert pd.isna(out["sentiment"].iloc[1])
    assert "mentions" not in df.columns


def test_add_mood_leaves_bars_outside_the_history_empty(calls):
    out = adapter().add_mood(bars([DAYS[0] - timedelta(days=30)]), "crypto", "bitcoin")

    assert pd.isna(out["mentions"].iloc[0])
    assert pd.isna(out["sentiment"].iloc[0])


def test_missing_key_fails_without_a_request(calls):
    with pytest.raises(RuntimeError, match="assetfeed_api_key"):
        AssetFeedMoodAdapter(AdapterConfig()).fetch_mood("crypto", "bitcoin")
    assert calls == []


def test_api_error_is_reported(monkeypatch):
    payload = {"success": False, "error": {"code": "some_code", "message": "Some reason."}}
    monkeypatch.setattr("requests.get", lambda *a, **k: FakeResponse(payload, 422))

    with pytest.raises(RuntimeError, match="422.*Some reason"):
        adapter().fetch_mood("crypto", "bitcoin")


class Fixed:
    name = "fixed"

    def __init__(self, signal):
        self.signal = signal

    def generate_signal(self, df, config):
        return {"signal": self.signal, "reason": "base", "score": 0.7,
                "stop_loss": 1.0, "take_profit": 2.0}


def mood_frame(sentiment):
    return pd.DataFrame({"close": [100.0], "sentiment": [sentiment]})


@pytest.mark.parametrize("sentiment, expected", [
    (10, "HOLD"), (40, "HOLD"), (41, "BUY"), (80, "BUY"), (float("nan"), "BUY"),
])
def test_mood_filter_holds_a_buy_only_on_a_bearish_day(sentiment, expected):
    sig = MoodFilter(Fixed("BUY")).generate_signal(mood_frame(sentiment), StrategyConfig())

    assert sig["signal"] == expected


def test_mood_filter_keeps_sell_and_hold():
    for signal in ("SELL", "HOLD"):
        sig = MoodFilter(Fixed(signal)).generate_signal(mood_frame(10), StrategyConfig())
        assert sig["signal"] == signal
        assert sig["reason"] == "base"


def test_mood_filter_without_mood_columns_keeps_the_base_signal():
    df = pd.DataFrame({"close": [100.0]})

    assert MoodFilter(Fixed("BUY")).generate_signal(df, StrategyConfig())["signal"] == "BUY"


@pytest.mark.parametrize(
    "status, words",
    [(401, "refused the API key"), (403, "refused the API key"), (429, "request limit")],
)
def test_key_and_limit_errors_are_named(monkeypatch, status, words):
    body = {"success": False, "error": {"code": "credits_exhausted", "message": "Request could not be completed"}}
    monkeypatch.setattr("requests.get", lambda *a, **k: FakeResponse(body, status))

    with pytest.raises(RuntimeError, match=words) as error:
        adapter().fetch_mood("crypto", "bitcoin")

    assert "credits" not in str(error.value)
    assert "test-key" not in str(error.value)
