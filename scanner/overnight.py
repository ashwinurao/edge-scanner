"""Bars from the overnight session (before 04:00 ET) stay out of the scanner's day.

From 2026-12-06 NYSE Arca, Nasdaq and other NMS exchanges trade overnight, 21:00-04:00 ET,
and the SIP carries those trades (NYSE Arca Regulatory Memo RM-26-08, 2026-11-10; Alpaca's
"NMS exchanges 23/5 overnight" page). Alpaca's SIP minute bars then hold bars from 00:00 to
03:59 ET, and the REST poller (scanner/data/alpaca_poll.py) runs all night, so those bars
reach the scanner.

The scanner's premarket is 04:00-09:29 ET (scanner/state.py, scanner/api.py, the 04:00
candle anchor in scanner/trigger_catalog.py). Before this rule every bar before 09:30
counted as premarket, so overnight bars fed the premarket high, low, volume and last, and
"pre" triggers could fire at night. Fork-owned (Ash, project thread, 2026-11-29, "Checks
plus small scanner PR").

Bars from 20:00 to 23:59 ET are left as they are: they are after the close, where the
scanner already ignores them for VWAP, volume and HOD/LOD.
"""
from __future__ import annotations

import functools

import pandas as pd

PREMARKET_START_MIN = 4 * 60     # 04:00 ET, minutes since midnight: the early session's start


@functools.lru_cache(maxsize=4096)
def before_premarket(timestamp) -> bool:
    """True for a bar that starts before 04:00 ET, i.e. in the overnight session.

    Cached because every stock's bar for a minute has the same time."""
    ts = pd.Timestamp(timestamp)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    et = ts.tz_convert("America/New_York")
    return et.hour * 60 + et.minute < PREMARKET_START_MIN
