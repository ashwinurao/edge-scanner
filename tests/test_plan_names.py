"""Plan names: Edge Trader's Opening plan swaps a top pick for another ranked name between 09:25 and
09:30 ET (Ash, Edge Trader project thread "Swap Opening plan picks and cancel orders", 2026-12-17
13:14:57 UTC). The opening recorder reads those names with its top picks, in the same requests; the
open tape serves them as `extra`; the route takes them, before 09:30:00 ET only.

Same rig as tests/test_open_recorder.py: fake clock, fake Alpaca requests, files in tmp_path.
"""
import json
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from scanner import open_recorder as rec
from scanner import open_tape as ot
from scanner import ov_picks_route as route
sys.path.insert(0, str(Path(__file__).parent))          # the rig of the recorder's own tests
from test_open_recorder import DAY, PICKS, Setup, _et  # noqa: E402

D = date.fromisoformat(DAY)


def test_a_name_taken_before_the_open_is_asked_for_with_the_top_picks(tmp_path):
    s = Setup(tmp_path, "2026-11-05 09:26:00")
    got = s.recorder.set_names(D, ["gggg"])
    assert got == {"ok": True, "names": ["GGGG"], "changed": True}
    s.step("2026-11-05 09:29:10")
    # Top picks, then the plan name, then SPY: one snapshot request, no extra request.
    assert s.snapshot_calls[0][1] == PICKS + ["GGGG", "SPY"]
    lines = s.lines()
    assert [x["kind"] for x in lines] == ["start", "names", "snapshot"]
    assert lines[0]["tickers"] == PICKS + ["SPY"]           # the start line still names the top picks only
    assert lines[1]["extra"] == ["GGGG"]
    assert list(lines[2]["symbols"]) == PICKS + ["GGGG", "SPY"]


def test_a_name_taken_while_it_runs_joins_the_next_request_and_is_written(tmp_path):
    s = Setup(tmp_path, "2026-11-05 09:29:10")
    s.step()
    assert s.snapshot_calls[0][1] == PICKS + ["SPY"]
    s.recorder.set_names(D, ["GGGG"])
    s.step("2026-11-05 09:29:12")
    assert s.snapshot_calls[1][1] == PICKS + ["GGGG", "SPY"]
    assert [x["kind"] for x in s.lines()][-3:] == ["snapshot", "names", "snapshot"]


def test_the_bars_and_the_trades_requests_carry_the_name_too(tmp_path):
    s = Setup(tmp_path, "2026-11-05 09:26:00")
    seen = []
    s.recorder._trades = lambda picks, since: seen.append(list(picks)) or {}
    s.recorder.set_names(D, ["GGGG"])
    s.step("2026-11-05 09:30:05")                              # the range starts at 09:30:00
    assert seen and seen[0] == PICKS + ["GGGG"]                # SPY never goes into the trades request
    s.bars_ready = PICKS + ["GGGG", "SPY"]
    s.step("2026-11-05 09:31:01")
    assert s.bar_calls[0][2] == PICKS + ["GGGG", "SPY"]


def test_a_name_is_refused_from_0930_but_taking_it_off_is_not(tmp_path):
    s = Setup(tmp_path, "2026-11-05 09:26:00")
    assert s.recorder.set_names(D, ["GGGG"])["ok"] is True
    s.clock.set("2026-11-05 09:29:59.900")
    assert s.recorder.set_names(D, ["GGGG", "HHHH"])["ok"] is True           # 0.1 s before: still taken
    s.clock.set("2026-11-05 09:30:00")
    late = s.recorder.set_names(D, ["GGGG", "HHHH", "IIII"])
    assert late["ok"] is False and "IIII" in late["error"] and "09:30:00" in late["error"]
    assert s.recorder.names(D) == ["GGGG", "HHHH"]                           # nothing changed
    assert s.recorder.set_names(D, ["GGGG", "HHHH"]) == {"ok": True, "names": ["GGGG", "HHHH"], "changed": False}
    assert s.recorder.set_names(D, ["GGGG"])["ok"] is True                   # taking one off: allowed
    assert s.recorder.set_names(D, [])["names"] == []
    s.step("2026-11-05 09:30:10")
    assert s.snapshot_calls[-1][1] == PICKS + ["SPY"]


def test_top_picks_spy_bad_text_and_too_many_names(tmp_path):
    s = Setup(tmp_path, "2026-11-05 09:26:00")
    assert s.recorder.set_names(D, ["AAAA", "SPY", "gggg"])["names"] == ["GGGG"]     # already recorded: left out
    assert s.recorder.set_names(D, ["not a ticker"])["ok"] is False
    assert s.recorder.set_names(D, "GGGG")["ok"] is False
    assert s.recorder.set_names(D, ["A1", "B1", "C1", "D1", "E1"])["error"] == "At most 4 plan names."
    assert s.recorder.names(D) == ["GGGG"]
    other = s.recorder.set_names(date.fromisoformat("2026-11-06"), ["GGGG"])
    assert other["ok"] is False and "today" in other["error"]


def test_the_names_survive_a_restart_inside_the_window(tmp_path):
    s = Setup(tmp_path, "2026-11-05 09:26:00")
    s.recorder.set_names(D, ["GGGG", "HHHH"])
    assert json.loads((s.out / f"{DAY}.names.json").read_text()) == ["GGGG", "HHHH"]
    again = Setup(tmp_path, "2026-11-05 09:29:30")                 # a fresh recorder over the same folder
    assert again.recorder.names(D) == ["GGGG", "HHHH"]
    again.step()
    assert again.snapshot_calls[0][1] == PICKS + ["GGGG", "HHHH", "SPY"]
    assert again.lines()[1]["extra"] == ["GGGG", "HHHH"]           # the tape's start line cleared them: written again


def test_old_names_files_are_pruned_with_the_day_files_and_other_files_stay(tmp_path):
    s = Setup(tmp_path, "2026-11-05 09:26:00")
    s.out.mkdir(parents=True)
    for i in range(95):
        (s.out / f"2025-{1 + i // 28:02d}-{1 + i % 28:02d}.names.json").write_text("[]")
    (s.out / "notes.txt").write_text("keep")
    s.step("2026-11-05 09:29:10")
    left = sorted(p.name for p in s.out.iterdir() if p.name.endswith(".names.json"))
    assert len(left) == rec.KEEP_DAYS and (s.out / "notes.txt").exists()


# ---------------------------------------------------------------- the tape

def _tape_with(extra=("GGGG",)):
    t = ot.OpenTape(rec.FROM_ET, rec.UNTIL_ET, rec.BAR_ET)
    t.publish({"v": 1, "kind": "start", "t": "2026-11-05T14:29:00Z", "day": DAY, "tickers": PICKS + ["SPY"],
               "reference": "SPY", "poll_seconds": 0.5})
    t.publish({"v": 1, "kind": "names", "t": "2026-11-05T14:29:01Z", "day": DAY, "extra": list(extra)})
    return t


def test_the_tape_serves_the_names_as_extra_and_a_new_day_clears_them():
    t = _tape_with()
    body = t.view(_et("2026-11-05 09:29:30"))
    assert body["extra"] == ["GGGG"] and body["tickers"] == PICKS + ["SPY"]
    t.publish({"v": 1, "kind": "start", "t": "2026-11-05T14:29:02Z", "day": DAY, "tickers": PICKS + ["SPY"],
               "reference": "SPY", "poll_seconds": 0.5})
    assert t.view(_et("2026-11-05 09:29:30"))["extra"] == []           # a start line clears: _begin writes names again
    assert _tape_with().view(_et("2026-11-06 09:29:30"))["extra"] == []  # another day: nothing


# ---------------------------------------------------------------- the route

class _Recorder:
    def __init__(self):
        self.calls = []

    def set_names(self, day, names):
        self.calls.append((day, names))
        return {"ok": True, "names": list(names), "changed": True}


def _client(recorder):
    app = FastAPI()
    route.register(app, type("S", (), {})(), clock=lambda: _et("2026-11-05 09:27:00"))
    if recorder is not None:
        app.state.open_recorder = recorder
    return TestClient(app)


def test_the_route_hands_the_names_to_the_recorder():
    r = _Recorder()
    got = _client(r).post(route.NAMES_ROUTE, json={"day": DAY, "names": ["GGGG"]})
    assert got.status_code == 200 and got.json() == {"ok": True, "names": ["GGGG"], "changed": True}
    assert r.calls == [(D, ["GGGG"])]


def test_the_route_says_so_when_the_recorder_is_off_or_the_day_is_not_a_date():
    off = _client(None).post(route.NAMES_ROUTE, json={"day": DAY, "names": ["GGGG"]})
    assert off.status_code == 503 and off.json()["ok"] is False and "off" in off.json()["error"]
    bad = _client(_Recorder()).post(route.NAMES_ROUTE, json={"day": "today", "names": []})
    assert bad.status_code == 400


def test_the_route_answers_409_with_the_recorders_words_when_it_refuses():
    class Late(_Recorder):
        def set_names(self, day, names):
            return {"ok": False, "error": "Too late for GGGG."}
    got = _client(Late()).post(route.NAMES_ROUTE, json={"day": DAY, "names": ["GGGG"]})
    assert got.status_code == 409 and got.json() == {"ok": False, "error": "Too late for GGGG."}
