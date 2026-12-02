"""The first minute's real high and low while it forms, from Alpaca's trade prints.

Fork-owned. Ash, Edge Trader project thread "Rest opening entries before the bell", 2026-12-02
15:28:41 UTC ("yes, build that"): Edge Trader's armed Opening plan is to rest each pick's near-side
entry just before 09:31:00 ET, on the first minute's range so far, and its cards are to size on that
range during the minute (2026-12-01 22:14:02 UTC).

Why prints: Alpaca's REST minute bars leave out the minute that is still forming (checked live on
2026-12-02 at 10:32:56 ET: the newest bar was the 10:31 one), and a snapshot shows only the latest
trade. So the range so far is built here from every print of the minute: Alpaca's trades request
(GET /v2/stocks/trades) is real time (2026-12-02: the newest print matched the clock; 18,000 prints
for four names over 60 s came in 1.2 s, two pages).

The rule for which prints count is the consolidated tape's rule for a bar's high and low: a print
with any condition in EXCLUDED does not set them (odd lots, average price, out of sequence, form T,
derivatively priced, the official open and close reports, and the others listed). The same list is
used by the OV research's print studies (ov-research close_confirm/stops_ticks.py), where it rebuilds
738 of 791 entry minutes exactly from their prints.

Only prints stamped inside the minute (09:30:00.000 to before 09:31:00 ET) count. A print is counted
once (by its id). Each request asks from OVERLAP_S before the last good request began, so the
requests stay small all minute and a print reported a little late is still seen.

Pure apart from `alpaca_trades`, which makes the request on the scanner's own Alpaca client. Never
a websocket (CONTRIBUTING.md "One market-data connection"; ALPACA_STREAM=0 on the server).
"""
from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable, Iterable, Mapping, Optional
from zoneinfo import ZoneInfo

_ET = ZoneInfo("America/New_York")
BAR_ET = time(9, 30)
# Conditions that do not set a bar's high or low (consolidated tape rules; ov-research stops_ticks.py).
EXCLUDED = frozenset("BW479CGHIMNPQRTUVZ")
# Each request starts this long before the last good one began. A start number: a print reported to
# the tape more than this late is missed (each request is a fresh page set, so prints are not lost
# between requests otherwise).
OVERLAP_S = 2.0

# (tickers, start) -> {ticker: [print, ...]}, each print {t: aware datetime, p, s, c: [str], x, i}.
Trades = Callable[[list, datetime], Mapping[str, Iterable[Mapping[str, Any]]]]


def counts(conditions: Any) -> bool:
    """True when a print with these conditions sets the bar's high and low."""
    if conditions is None:
        return True
    items = [conditions] if isinstance(conditions, str) else list(conditions)
    return not any(str(c).strip() in EXCLUDED for c in items)


class RunningRange:
    """One day's first-minute range per ticker, built from the prints handed to `add`."""

    def __init__(self, day: date, bar_et: time = BAR_ET) -> None:
        self.day = day
        self.start = datetime.combine(day, bar_et, tzinfo=_ET)
        self.end = self.start + timedelta(minutes=1)
        self._seen: dict[str, set] = {}
        self._ranges: dict[str, dict] = {}
        self._newest: dict[str, datetime] = {}
        self._asked_at: Optional[datetime] = None

    def since(self) -> datetime:
        """Where the next trades request starts: OVERLAP_S before the last good request began, so a
        print that reaches Alpaca a little late is still asked for (each print counts once); the
        minute's start before any good request."""
        if self._asked_at is None:
            return self.start
        return max(self.start, self._asked_at - timedelta(seconds=OVERLAP_S))

    def asked(self, at: datetime) -> None:
        """A trades request that began at `at` was answered and added."""
        if self._asked_at is None or at > self._asked_at:
            self._asked_at = at

    def add(self, ticker: str, prints: Iterable[Mapping[str, Any]]) -> int:
        """Count the new prints of `ticker`. Returns how many were new and inside the minute."""
        ticker = str(ticker).upper()
        seen = self._seen.setdefault(ticker, set())
        new = 0
        for pr in prints or ():
            at, price = _when(pr.get("t")), _num(pr.get("p"))
            if at is None or price is None or price <= 0:
                continue
            key = pr.get("i") if pr.get("i") is not None else (at, price, pr.get("s"), pr.get("x"))
            if key in seen:
                continue
            seen.add(key)
            if at > self._newest.get(ticker, self.start):
                self._newest[ticker] = at
            if not self.start <= at < self.end or not counts(pr.get("c")):
                continue
            new += 1
            r = self._ranges.get(ticker)
            if r is None:
                self._ranges[ticker] = {"o": price, "h": price, "l": price, "c": price, "n": 1,
                                        "first": at, "last": at}
                continue
            r["h"], r["l"], r["n"] = max(r["h"], price), min(r["l"], price), r["n"] + 1
            if at >= r["last"]:
                r["c"], r["last"] = price, at
            if at < r["first"]:
                r["o"], r["first"] = price, at
        return new

    def view(self) -> dict:
        """{ticker: {o, h, l, c, n, first, last, newest}}: times as UTC ISO text. `newest` is the
        newest print seen of any kind, so a reader can tell how far the range is known."""
        out = {}
        for ticker, r in self._ranges.items():
            out[ticker] = {"o": r["o"], "h": r["h"], "l": r["l"], "c": r["c"], "n": r["n"],
                           "first": _iso(r["first"]), "last": _iso(r["last"]),
                           "newest": _iso(self._newest.get(ticker))}
        return out


def alpaca_trades(feed: Any) -> Optional[Trades]:
    """The trades request on the scanner's Alpaca client, or None without one. One REST request
    (GET /v2/stocks/trades, every page) for all tickers from `start` to now, on the configured feed."""
    client = getattr(feed, "_client", None)
    if client is None or not callable(getattr(client, "get_stock_trades", None)):
        return None

    def ask(tickers: list, start: datetime) -> dict:
        from alpaca.data.requests import StockTradesRequest
        from scanner.data.alpaca import market_data_feed
        got = client.get_stock_trades(StockTradesRequest(symbol_or_symbols=list(tickers), start=start,
                                                         feed=market_data_feed()))
        data = getattr(got, "data", got) or {}
        return {str(t): [{"t": getattr(x, "timestamp", None), "p": getattr(x, "price", None),
                          "s": getattr(x, "size", None), "c": getattr(x, "conditions", None),
                          "x": _text(getattr(x, "exchange", None)), "i": getattr(x, "id", None)}
                         for x in rows or []]
                for t, rows in dict(data).items()}

    return ask


def _when(v: Any) -> Optional[datetime]:
    if isinstance(v, datetime):
        return v if v.tzinfo is not None else None
    if isinstance(v, str):
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return None
        return d if d.tzinfo is not None else None
    return None


def _num(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _text(v: Any) -> Optional[str]:
    return None if v is None else str(getattr(v, "value", v))


def _iso(d: Optional[datetime]) -> Optional[str]:
    if d is None:
        return None
    return d.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
