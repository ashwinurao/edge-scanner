"""Overnight-session bars (before 04:00 ET) stay out of the scanner's day (scanner/overnight.py).

Hand-built bars on both sides of 04:00 ET, including the 03:59 bar that must NOT count.
"""
import pandas as pd
import pytest

from scanner.alert_sink import AlertSink
from scanner.live_scanner import LiveScanner
from scanner.overnight import before_premarket
from scanner.startup_seed import replay_today
from scanner.state import SymbolState
from tests.test_live_scanner import _FakeFeed, _daily_bars as _ls_daily_bars
from tests.test_state import _make_state


def _bar(ts_et: str, price: float, volume: float = 1_000.0, symbol: str = "AAPL") -> dict:
    ts = pd.Timestamp(ts_et, tz="America/New_York").tz_convert("UTC")
    return {"symbol": symbol, "timestamp": ts, "open": price, "high": price + 0.05,
            "low": price - 0.05, "close": price, "volume": volume}


def _scanner() -> LiveScanner:
    sc = LiveScanner(["AAPL"], _FakeFeed(), AlertSink())
    sc.warmup(_ls_daily_bars(60, base=450.0, step=0.1), {"AAPL": _ls_daily_bars(60, base=100.0)})
    return sc


# ── the rule ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("ts_utc, expected", [
    # Winter (EST, UTC-5): 03:59 ET = 08:59 UTC, 04:00 ET = 09:00 UTC.
    ("2026-12-07 08:59", True),
    ("2026-12-07 09:00", False),
    ("2026-12-07 05:00", True),      # 00:00 ET
    # Summer (EDT, UTC-4): 03:59 ET = 07:59 UTC, 04:00 ET = 08:00 UTC.
    ("2027-06-07 07:59", True),
    ("2027-06-07 08:00", False),
    # 21:00 ET the evening before is after the close, not before 04:00: left as it was.
    ("2026-12-08 02:00", False),
])
def test_before_premarket_uses_et_with_dst(ts_utc, expected):
    assert before_premarket(pd.Timestamp(ts_utc, tz="UTC")) is expected
    assert before_premarket(pd.Timestamp(ts_utc)) is expected        # naive = UTC, as the feeds


# ── SymbolState: premarket levels start at 04:00 ──────────────────────────────

def test_state_ignores_a_0359_bar_and_counts_the_0400_bar():
    state = _make_state()
    b = _bar("2026-12-07 03:59", 150.0, volume=5_000.0)
    state.on_bar(b)
    assert state.pm_high is None and state.pm_low is None and state.pm_last is None
    assert state.pm_vol == 0.0

    state.on_bar(_bar("2026-12-07 04:00", 101.0, volume=2_000.0))
    assert state.pm_high == pytest.approx(101.05)
    assert state.pm_low == pytest.approx(100.95)
    assert state.pm_last == pytest.approx(101.0)
    assert state.pm_vol == pytest.approx(2_000.0)


def test_state_overnight_bar_touches_no_session_value():
    state = _make_state()
    state.on_bar(_bar("2026-12-07 02:30", 150.0, volume=5_000.0))
    assert state.session_open is None
    assert state.high_of_day is None
    assert state.vwap is None
    assert state.session_volume == 0.0


# ── LiveScanner: dropped before the day roll ──────────────────────────────────

def test_overnight_bar_does_not_roll_the_day_or_reach_the_state():
    sc = _scanner()
    sc._on_bar(_bar("2026-12-04 10:00", 100.0))                 # Friday's session
    st = sc._states["AAPL"]
    assert st.high_of_day == pytest.approx(100.05)

    sc._on_bar(_bar("2026-12-07 00:30", 150.0))                 # Monday 00:30 ET, overnight
    assert sc._session_day == "2026-12-04"                     # no roll yet
    assert st.high_of_day == pytest.approx(100.05)             # Friday's state untouched
    assert st.pm_high is None
    assert all(b["close"] != 150.0 for b in sc.series("AAPL").m1)

    sc._on_bar(_bar("2026-12-07 04:00", 101.0, volume=2_000.0))  # the early session's first bar
    assert sc._session_day == "2026-12-07"                     # the roll comes at 04:00
    assert st.high_of_day is None                              # intraday state reset
    assert st.pm_high == pytest.approx(101.05)
    assert st.pm_vol == pytest.approx(2_000.0)


def test_overnight_spy_bar_is_dropped_too():
    sc = _scanner()
    sc._on_bar(_bar("2026-12-07 03:59", 600.0, symbol="SPY"))
    assert sc._latest_spy_bar is None


# ── startup seeding: the same rule ────────────────────────────────────────────

def test_seed_replay_skips_overnight_bars():
    sc = _scanner()
    idx = pd.DatetimeIndex([pd.Timestamp("2026-12-07 03:59", tz="America/New_York"),
                            pd.Timestamp("2026-12-07 04:00", tz="America/New_York")]).tz_convert("UTC")
    df = pd.DataFrame({"open": [150.0, 101.0], "high": [150.05, 101.05], "low": [149.95, 100.95],
                       "close": [150.0, 101.0], "volume": [5_000.0, 2_000.0]}, index=idx)
    assert replay_today(sc, {"AAPL": df}, {}) == {"AAPL"}
    st = sc._states["AAPL"]
    assert st.pm_high == pytest.approx(101.05)
    assert st.pm_vol == pytest.approx(2_000.0)
    assert [b["close"] for b in sc.series("AAPL").m1] == [101.0]
