"""The first minute's real high and low while it forms (scanner/first_minute_range.py), read by the
opening recorder from Alpaca's trade prints and served by the open tape and the plan bars.

Ash's go, Edge Trader project thread "Rest opening entries before the bell", 2026-12-02 15:28:41 UTC.
Hand-built prints, a fake clock and fake requests: nothing here reaches the network.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from scanner import first_minute_range as fmr
from scanner import open_recorder as rec
from scanner import open_tape, plan_bars
from tests.test_open_recorder import DAY, PICKS, Setup, _et

ET = ZoneInfo("America/New_York")
D = datetime(2026, 11, 5).date()


def pr(sec, p, i, c=("@",), s=100):
    """A print `sec` seconds after 09:30:00 ET of DAY (negative: before the minute)."""
    return {"t": _et(f"{DAY} 09:30:00") + timedelta(seconds=sec), "p": p, "s": s, "c": list(c), "x": "V", "i": i}


# ---- the running range --------------------------------------------------------------------------

def test_only_prints_inside_the_minute_that_set_a_bars_high_and_low_count():
    rr = fmr.RunningRange(D)
    n = rr.add("aaaa", [
        pr(-0.5, 99.0, 1),                     # 09:29:59.5, pre-market: not this bar
        pr(0.0, 100.0, 2, c=("@", "O")),       # the opening print sets the bar
        pr(1.2, 101.5, 3, c=("@", "I")),       # an odd lot: never the high
        pr(2.0, 100.8, 4),
        pr(3.0, 98.0, 5, c=("@", "Z")),        # out of sequence: never the low
        pr(4.0, 99.6, 6, c=("@", "F")),        # an intermarket sweep counts
        pr(60.0, 97.0, 7),                     # 09:31:00.000 belongs to the next minute
    ])
    assert n == 3
    v = rr.view()["AAAA"]
    assert (v["o"], v["h"], v["l"], v["c"], v["n"]) == (100.0, 100.8, 99.6, 99.6, 3)
    assert v["first"] == "2026-11-05T14:30:00.000000Z" and v["last"] == "2026-11-05T14:30:04.000000Z"
    assert v["newest"] == "2026-11-05T14:31:00.000000Z"       # the newest print seen of any kind


def test_a_print_counts_once_and_a_late_one_still_moves_the_range():
    rr = fmr.RunningRange(D)
    rr.add("AAAA", [pr(1.0, 100.0, 1), pr(2.0, 100.4, 2)])
    assert rr.add("AAAA", [pr(2.0, 100.4, 2), pr(3.0, 100.1, 3)]) == 1      # id 2 again adds nothing
    assert rr.view()["AAAA"]["n"] == 3
    # A print reported late, stamped before the last one: it sets the low, not the close.
    rr.add("AAAA", [pr(0.5, 99.7, 4)])
    v = rr.view()["AAAA"]
    assert (v["l"], v["c"], v["o"]) == (99.7, 100.1, 99.7)


def test_each_request_starts_two_seconds_before_the_last_good_one():
    rr = fmr.RunningRange(D)
    assert rr.since() == _et(f"{DAY} 09:30:00")
    rr.asked(_et(f"{DAY} 09:30:01"))
    assert rr.since() == _et(f"{DAY} 09:30:00")                 # never before the minute
    rr.asked(_et(f"{DAY} 09:30:10.5"))
    assert rr.since() == _et(f"{DAY} 09:30:08.5")
    rr.asked(_et(f"{DAY} 09:30:09"))                            # an older one changes nothing
    assert rr.since() == _et(f"{DAY} 09:30:08.5")


@pytest.mark.parametrize("c, ok", [(None, True), ("@", True), (["@", "F", "T"], False), (["W"], False),
                                   (["4"], False), (["O"], True), (["6"], True), ([" I "], False)])
def test_the_condition_rule(c, ok):
    assert fmr.counts(c) is ok


# ---- the recorder asks for prints in the first minute -------------------------------------------

class Trades:
    def __init__(self, s, book):
        self.s, self.book, self.calls, self.problem = s, book, [], None

    def __call__(self, tickers, start):
        self.calls.append((self.s.clock.now, list(tickers), start))
        self.s.clock.move(0.05)
        if self.problem is not None:
            raise self.problem
        return {t: [x for x in self.book.get(t, []) if x["t"] >= start] for t in tickers}


def setup(tmp_path, at, book=None):
    s = Setup(tmp_path, at, with_bars=False)
    t = Trades(s, book or {})
    s.recorder._trades = t
    return s, t


def test_prints_are_asked_each_second_of_the_minute_then_twice_a_second_and_stop_at_0930_59(tmp_path):
    s, t = setup(tmp_path, f"{DAY} 09:29:59.0")
    s.step()
    assert t.calls == []                                          # not before 09:30:00
    for at in ("09:30:00.0", "09:30:00.5", "09:30:01.2", "09:30:01.6", "09:30:54.8", "09:30:55.4",
               "09:30:55.9", "09:30:56.4", "09:30:58.95", "09:30:59.0", "09:30:59.5", "09:31:00.1"):
        s.step(f"{DAY} {at}")
    got = [c[0].astimezone(ET).strftime("%H:%M:%S.%f")[:10] for c in t.calls]
    # 1 s apart until 09:30:55, then 0.5 s. None starts from 09:30:59, even on a step that began at
    # 09:30:58.95: its snapshot read ended at 09:30:59.03 (the 09:31 snapshot reads go first).
    assert got == ["09:30:00.0", "09:30:01.2", "09:30:54.8", "09:30:55.9", "09:30:56.4"]
    assert all(c[1] == PICKS for c in t.calls)                     # the picks, never SPY


def test_the_range_line_has_each_picks_range_and_the_tape_serves_it(tmp_path):
    book = {"AAAA": [pr(0.1, 100.0, 1), pr(0.4, 100.6, 2), pr(0.7, 99.8, 3, c=("@", "I")), pr(0.8, 99.9, 4)],
            "BBBB": [pr(0.2, 20.0, 5)]}
    s, t = setup(tmp_path, f"{DAY} 09:30:00.9", book)
    tape = open_tape.OpenTape(rec.FROM_ET, rec.UNTIL_ET, rec.BAR_ET)
    tape.recorder_on()
    s.recorder._tape = tape
    s.step()
    line = [x for x in s.lines() if x["kind"] == "range"][-1]
    assert line["ok"] and line["new"] == 4 and line["from"] == "2026-11-05T14:30:00.000000Z"
    assert line["symbols"]["AAAA"]["h"] == 100.6 and line["symbols"]["AAAA"]["l"] == 99.9
    assert line["missing"] == ["CCCC", "DDDD"]
    # A new low one second later; the request starts 2 s before the last one began (not before 09:30).
    book["AAAA"].append(pr(1.5, 99.5, 6))
    s.step(f"{DAY} 09:30:02.0")
    assert t.calls[-1][2] == _et(f"{DAY} 09:30:00")
    view = tape.view(_et(f"{DAY} 09:30:02.2"))
    assert view["so_far"]["symbols"]["AAAA"]["l"] == 99.5 and view["so_far"]["symbols"]["AAAA"]["n"] == 4
    assert tape.so_far(_et(f"{DAY} 09:30:02.2"))["BBBB"]["h"] == 20.0
    assert tape.so_far(_et("2026-11-06 09:30:02")) == {}           # another day: nothing


def test_a_failed_trades_request_never_pauses_the_snapshots(tmp_path):
    s, t = setup(tmp_path, f"{DAY} 09:30:57.0")
    tape = open_tape.OpenTape(rec.FROM_ET, rec.UNTIL_ET, rec.BAR_ET)
    tape.recorder_on()
    s.recorder._tape = tape
    t.problem = RuntimeError("boom")
    s.step()
    assert s.step(f"{DAY} 09:30:57.6") == rec.RECORDED               # snapshots go on
    assert len(t.calls) == 1                                        # the trades wait 5 s on their own
    assert len(s.snapshot_calls) == 2
    v = tape.view(_et(f"{DAY} 09:30:57.7"))
    assert v["so_far_error"]["error"].startswith("RuntimeError") and v["state"]["error"] is None


def test_without_a_trades_request_the_recorder_is_as_before(tmp_path):
    s = Setup(tmp_path, f"{DAY} 09:30:10", with_bars=False)
    s.step()
    assert "range" not in s.kinds()


# ---- the plan bars draw the forming 09:30 bar from it -------------------------------------------

def t930(h=9, m=30):
    return int(datetime(2026, 11, 5, h, m, tzinfo=ET).timestamp())


def test_the_forming_0930_bar_takes_the_range_so_far_and_the_latest_trade_widens_it():
    now = _et(f"{DAY} 09:30:40")
    so_far = {"o": 100.0, "h": 100.6, "l": 99.5, "c": 100.2}
    # Alpaca's bars have no 09:30 bar yet: the range so far is the bar.
    out = plan_bars.with_forming([], (100.3, now - timedelta(seconds=0.2)), now, so_far)
    assert out == [{"t": t930(), "open": 100.0, "high": 100.6, "low": 99.5, "close": 100.3, "volume": 0.0,
                    "forming": True}]
    # A trade past the high widens it.
    out = plan_bars.with_forming([], (100.9, now - timedelta(seconds=0.2)), now, so_far)
    assert out[-1]["high"] == 100.9
    # Without the range: only the latest trade, as before.
    out = plan_bars.with_forming([], (100.3, now - timedelta(seconds=0.2)), now)
    assert (out[-1]["high"], out[-1]["low"]) == (100.3, 100.3)
    # Not the 09:30 minute: the range is not used.
    later = _et(f"{DAY} 09:31:20")
    out = plan_bars.with_forming([], (100.3, later - timedelta(seconds=0.2)), later, so_far)
    assert (out[-1]["high"], out[-1]["low"], out[-1]["t"]) == (100.3, 100.3, t930(9, 31))


def test_plan_bars_read_the_tapes_range_for_the_forming_minute():
    now = _et(f"{DAY} 09:30:40")
    got = plan_bars.PlanBars(lambda names, start, end: None, lambda names: {}, clock=lambda: now,
                             mono=lambda: 1.0, so_far=lambda at: {"AAAA": {"o": 10.0, "h": 10.4, "l": 9.8, "c": 10.1}})
    body = got.read(["AAAA"])
    assert body["bars"]["AAAA"][-1]["high"] == 10.4 and body["bars"]["AAAA"][-1]["low"] == 9.8


# ---- the picks route's forming minute comes from it ---------------------------------------------

from scanner import ov_picks_live  # noqa: E402


def _tape_with_range(tmp_path, book):
    s, t = setup(tmp_path, f"{DAY} 09:30:40.0", book)
    tape = open_tape.OpenTape(rec.FROM_ET, rec.UNTIL_ET, rec.BAR_ET)
    tape.recorder_on()
    s.recorder._tape = tape
    s.step()
    return tape, t


def test_the_tape_gives_the_range_so_far_as_the_picks_forming_minute(tmp_path):
    book = {"AAAA": [pr(0.1, 100.0, 1), pr(5.0, 100.6, 2), pr(9.0, 99.9, 3), pr(20.0, 100.2, 4)]}
    tape, t = _tape_with_range(tmp_path, book)
    got = tape.forming(D)
    asked = t.calls[-1][0]
    assert got == {"AAAA": {"open": 100.0, "high": 100.6, "low": 99.9, "close": 100.2, "as_of": asked}}
    assert tape.forming(datetime(2026, 11, 6).date()) == {}           # another day: nothing


def test_the_range_so_far_fills_the_cells_and_the_snapshots_whole_bar_takes_over_at_0931():
    at = _et(f"{DAY} 09:30:41")
    running = {"AAAA": {"open": 100.0, "high": 100.6, "low": 99.9, "close": 100.2, "as_of": at}}
    snap = {}
    forming = ov_picks_live.with_running_range(lambda day: running,
                                               lambda day, tickers: {t: snap[t] for t in tickers if t in snap})
    assert forming(D, ["AAAA", "BBBB"]) == running                    # the snapshot has no minute so far
    # An older snapshot value never replaces the newer range.
    snap["AAAA"] = {"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "as_of": at - timedelta(seconds=5)}
    assert forming(D, ["AAAA"])["AAAA"]["high"] == 100.6
    # From 09:31:00 the snapshot's minute bar is the whole 09:30 bar: it wins.
    whole = {"open": 100.0, "high": 100.9, "low": 99.8, "close": 100.5, "as_of": _et(f"{DAY} 09:31:00")}
    snap["AAAA"] = whole
    assert forming(D, ["AAAA"])["AAAA"] == whole
    # A ticker the route does not ask for is left out.
    assert forming(D, ["BBBB"]) == {}


def test_a_failed_snapshot_keeps_the_range_and_a_failed_tape_keeps_the_snapshot():
    at = _et(f"{DAY} 09:30:41")
    running = {"AAAA": {"open": 100.0, "high": 100.6, "low": 99.9, "close": 100.2, "as_of": at}}

    def boom(day, tickers):
        raise RuntimeError("snapshot down")

    assert ov_picks_live.with_running_range(lambda day: running, boom)(D, ["AAAA"]) == running
    with pytest.raises(RuntimeError):                                 # nothing at all: the store logs it
        ov_picks_live.with_running_range(lambda day: {}, boom)(D, ["AAAA"])

    def bad_tape(day):
        raise ValueError("tape")

    snap = {"AAAA": {"open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "as_of": at}}
    assert ov_picks_live.with_running_range(bad_tape, lambda d, t: snap)(D, ["AAAA"]) == snap
    assert ov_picks_live.with_running_range(lambda day: running, None)(D, ["AAAA"]) == running


def test_the_picks_row_shows_the_range_so_far_during_the_minute():
    at = _et(f"{DAY} 09:30:41")
    running = {"AAAA": {"open": 100.0, "high": 100.6, "low": 99.9, "close": 100.2, "as_of": at}}
    store = ov_picks_live.FirstMinuteBars(lambda day, tickers: {}, clock=lambda: 0.0,
                                          forming=ov_picks_live.with_running_range(lambda day: running,
                                                                                   lambda d, t: {}))
    look = store.get(D, ["AAAA"], _et(f"{DAY} 09:30:42"))
    row = {"ticker": "AAAA", "levels": {}, "metrics": [{"live": {"kind": ov_picks_live.KIND_RANGE_ATR}}]}
    ov_picks_live.fill([row], look)
    assert row["first_minute"] == {"open": 100.0, "high": 100.6, "low": 99.9, "close": 100.2}
    assert row["first_minute_as_of"] == "09:30:41"
