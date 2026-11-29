# Edge Scanner - User Guide

A real-time intraday stock scanner. It streams 1-minute bars for a universe of US stocks, keeps per-symbol
state (VWAP, relative volume, relative strength vs SPY, prior-day and premarket levels, EMAs and more), and
fires alerts when a setup's conditions are met. Alerts, charts, rankings and news are shown in a
multi-window browser dashboard.

---

## Table of Contents

1. [Requirements](#1-requirements)
2. [First-Time Setup](#2-first-time-setup)
3. [Running the Scanner](#3-running-the-scanner)
4. [The Dashboard](#4-the-dashboard)
5. [Setups](#5-setups)
6. [Configuration](#6-configuration)
7. [Scripts Reference](#7-scripts-reference)
8. [Data and Files](#8-data-and-files)
9. [For Developers: Alert Feed](#9-for-developers-alert-feed)
10. [Adding a data provider](#10-adding-a-data-provider)
11. [Troubleshooting](#11-troubleshooting)
12. [Disclaimer](#12-disclaimer)

---

## 1. Requirements

- **Python 3.11 to 3.14** (3.13 recommended). Python 3.15 is too new: some packages have no
  Windows build for it yet. It can stay installed; `setup.bat` picks 3.13 when both are there.
- **Node.js 22 LTS or newer** (20.19+ also works; to build the dashboard once). `setup.bat` offers to
  install the current LTS when it finds an older one.
- **An Alpaca account** (paper is fine) and its API keys. The scanner only reads market data; it never
  places orders.
- **Market data.** Set `ALPACA_FEED` in `.env`:
  - `ALPACA_FEED=sip` (the default) is the full consolidated tape. It needs Alpaca's paid market data
    subscription (Algo Trader Plus).
  - `ALPACA_FEED=iex` is free, but it is a single exchange, so volume and relative volume read far lower
    and volume-based setups fire much less. All default thresholds were set on SIP data; the universe
    builder scales its dollar-volume floor down to match (from $150M to $7.50M a day).
- Windows, macOS or Linux. Launchers are included for both: `start_scanner.bat` and
  `restart_scanner.bat` on Windows, `start_scanner.sh` on macOS and Linux.

All times shown by the scanner are **US Eastern**.

---

## 2. First-Time Setup

Do this once on a new machine.

On Windows, `setup.bat` does steps 1 and 2 and creates `.env`, installing the packages into
`.venv`. The launchers use that `.venv` by themselves. For the `python scripts/...` commands in
this guide, run `.venv\Scripts\activate` in the terminal first (`source .venv/bin/activate` on
macOS and Linux).

### Step 1: Install the Python packages

Open a terminal in the project folder (ideally inside a virtual environment) and run:

```
pip install -r requirements.txt
```

### Step 2: Build the dashboard

```
npm --prefix dashboard-v2 install
npm --prefix dashboard-v2 run build
```

This writes `dashboard-v2/dist`, which the scanner serves. Re-run the build after pulling dashboard
changes; the scanner does not need a restart to pick up a new build.

### Step 3: Add your Alpaca keys

Copy `.env.example` to `.env` in the project folder and fill it in:

```
ALPACA_API_KEY=your_key_here
ALPACA_SECRET_KEY=your_secret_here
ALPACA_FEED=sip
```

Your keys are in the Alpaca dashboard under **API Keys**. Use `ALPACA_FEED=iex` if you do not have the SIP
subscription (see [Requirements](#1-requirements)). The `.env` file is gitignored; never commit or share
it.

#### Optional: Charles Schwab as the data provider

A Schwab brokerage account includes market data, so it can replace the paid Alpaca SIP plan. The
setups, alerts, conditions and parameters are the same on both providers. What differs is how the
1-minute bars arrive, because **Schwab streams real 1-minute bars for at most 300 symbols per
account**. The scanner ranks your universe by dollar volume and covers all of it in three tiers:

| Symbols (most liquid first) | Where the bars come from | How close to a real bar |
|---|---|---|
| 1 to 300 | Schwab's 1-minute bar stream | Real bars |
| 301 to 3,300 | Built from Schwab's live quote stream | Open, close and volume match closely; a spike that appears and reverts inside a fraction of a second can be missed |
| 3,301 and up | Built from quotes polled every 10 seconds | Open, close and volume are good; high and low are approximate, except a new high or low of the day, which is exact |

A universe of 300 symbols or fewer runs entirely on real bars. On a larger one, expect alerts built on
closing prices and volume to agree with Alpaca's, and alerts built on the exact high or low of a bar
(breakouts, wicks) to differ now and then in the lower tiers. Odd-lot trades add to a built bar's
volume but never set its price, the same rule real bars follow.

**Refresh the history after the close.** Schwab allows one symbol per history request, about 120 a
minute, and the scanner needs yesterday's bars for every symbol at startup: on a whole-market universe
that is two hours of requests. Run `python scripts/refresh_schwab_cache.py` after the close, ideally as
a scheduled task at 17:30 ET on weekdays (Windows Task Scheduler or cron), and the morning start finds
everything cached and takes minutes. It is REST only and safe to run while a scanner is live.

Start the scanner **before the open** when you can. Schwab allows one symbol per history request, so
only the 600 most liquid symbols are back-filled with today's bars at startup. On a start after the
open, the rest are caught up from quotes in a few seconds (the day's open, high, low, last and volume
so far), which keeps relative volume right; their VWAP is approximate, and their volume includes
premarket, until the next start before the open. To scan only the first 300 symbols on real bars, set
`SCHWAB_SYNTHETIC_BARS=0` in `.env`.

To run Alpaca and Schwab side by side and measure how closely they agree, start the second scanner
with `start_scanner_schwab.bat` (port 7787, its own alert archive) and run
`python scripts/compare_live_feeds.py`.
It is newer than the Alpaca path. Alpaca keys, if you keep them in `.env`, still supply the Benzinga
news; without them news comes from the free Yahoo and Nasdaq feeds.

Schwab has no official Python library, so this uses
[Schwabdev](https://github.com/tylerebowers/Schwabdev) (MIT, by Tyler Bowers) for the API calls and
the login. It installs with `pip install -r requirements.txt`, so there is nothing extra to fetch.
It is an independent project, not affiliated with Charles Schwab.

1. Create an app at [developer.schwab.com](https://developer.schwab.com) (callback URL
   `https://127.0.0.1`) and wait for it to be approved.
2. Add to `.env`:
   ```
   DATA_PROVIDER=schwab
   SCHWAB_APP_KEY=your_app_key
   SCHWAB_APP_SECRET=your_app_secret
   SCHWAB_CALLBACK_URL=https://127.0.0.1
   ```
3. Log in once: `python scripts/schwab_auth.py`. It opens the Schwab login; after you approve,
   the browser shows a page that fails to load. That is expected: paste the whole address from the
   address bar back into the terminal. Schwabdev saves the tokens under `~/.schwabdev/`, outside
   this folder, so they are never at risk of being committed.
4. **Schwab expires the login every 7 days.** Run `schwab_auth.py` again weekly, or the scanner
   stops at startup with a message telling you to.

Schwab allows one symbol per history request, so the first start takes longer than on Alpaca.
Its cache is separate (`data/schwab/`), so switching back and forth never mixes the two. To see how
closely the two providers agree on your universe: `python scripts/check_schwab_match.py`
(needs both logins; about an hour the first time).

### Step 4: Run it

```
python scripts/run_live.py
```

The first run builds the symbol universe and downloads daily and 5-minute history for every symbol, which
can take 10-20 minutes depending on the universe size. Later runs reuse the local cache and only fetch
what is new.

### Step 5 (optional): Install the sample setups

With the scanner running, install the library of ready-made custom setups:

```
python scripts/install_setup_library.py
```

See [The sample setup library](#the-sample-setup-library).

---

## 3. Running the Scanner

One command starts everything:

```
python scripts/run_live.py
```

Or use a launcher: double-click `start_scanner.bat` on Windows, or run `./start_scanner.sh` on macOS and
Linux. Both scan `data/universe_all.csv` when it exists (otherwise `data/universe.csv`) and load 380 days
of daily history; extra flags are passed through, for example `./start_scanner.sh --log-level INFO`.
`restart_scanner.bat` stops a running scanner and starts it again.

### What happens at startup

1. **Universe**: loads `data/universe.csv`, rebuilding it when it is more than 7 days old.
2. **Sector map**: maps symbols to their sector ETFs (refreshed weekly).
3. **Daily history**: refreshes the daily bar cache.
4. **Intraday history**: refreshes the 5-minute bar cache used for relative volume.
5. **Warmup**: seeds every symbol's state from that history. A start after 04:00 ET also replays
   today's 1-minute bars so far into every symbol (VWAP, high and low, 5-minute bars, relative
   strength vs SPY). No setup sees the replayed bars, so nothing from before the start alerts. The
   replay takes seconds even late in the day: the 5-minute relative strength is worked out once per
   symbol at its end, not on every replayed bar (`scanner/startup_seed.py`).
   The scanner's day starts at 04:00 ET. From 2026-12-06 exchanges also trade overnight
   (21:00-04:00 ET), and bars from before 04:00 are left out of the premarket levels, the
   candles and the triggers, live and in the replay (`scanner/overnight.py`).
6. **Live stream**: opens **one** Alpaca market-data WebSocket and starts scanning 1-minute bars.

When it is live, open **http://localhost:7777** in a browser (it redirects to the dashboard at `/v2/`).

### Stopping

Press **Ctrl+C** once in the terminal. The scanner shuts down cleanly.

### Useful flags

| Flag | Default | Description |
|---|---|---|
| `--universe PATH` | `data/universe.csv` | Universe CSV to scan. An explicit file is used as is, with no age check or rebuild |
| `--refresh-universe` | off | Force a universe rebuild even if it is fresh |
| `--history-days N` | `60` | Calendar days of daily history. Use about 380 if you want 200-day averages and 52-week levels |
| `--intraday-days N` | `20` | Days of 5-minute bars for the relative volume profile |
| `--keep-days N` | `5` | Days of alerts kept on disk |
| `--no-fundamentals` | off | Skip the background fundamentals prefetch for the Stock Info window |
| `--log-level` | `WARNING` | `DEBUG`, `INFO` or `WARNING` |

**Only one Alpaca stream per account.** Alpaca allows a single market-data WebSocket per account. Do not
run two scanners (or another app that streams market data) on the same keys at the same time, or one of
them will be disconnected.

---

## 4. The Dashboard

The dashboard (branded **Edge Scanner**) is a desktop-style workspace of free-floating windows. Drag a
window by its title bar, resize it from any edge, double-click the title bar to maximize, and hold `Alt`
while dragging to turn off snapping.

### Windows

| Window | What it shows |
|---|---|
| **Scanner** | The live alert stream. Each window has its own filters: setups, direction, minimum score and symbols. Column picker, row tint, and a sound or text-to-speech per window. **Hold** freezes the list while you read it; new alerts are still collected and sound, the button counts them (Resume +3), and Resume shows them |
| **Chart** | Intraday and daily candles with extended hours, VWAP (plus a dashed premarket VWAP, 04:00-09:29 ET, when extended hours are shown; display only, the engine's VWAP starts at 09:30), EMAs, daily SMAs, prior-day and premarket levels. On intraday frames (1m to 1H) regular-hours bars (09:30-16:00 ET, by a bar's start time) sit on a darker band, so premarket and after-hours read lighter, and a dashed vertical line marks the first bar of each new ET day. The **ORB ▾** menu adds opening-range breakout studies (OR1 or OR2, flat at 10:00 or 10:30 ET): where the 2026 research backtest entered, stopped and went flat, on every day of 1-minute bars the chart has, past days included. Display only, no orders. See [ORB studies on the chart](#orb-studies-on-the-chart) |
| **Rankings** | Ranked lists: RVOL leaders, gainers and losers (from the close or the open), 5-minute movers, premarket gainers, losers and volume, and a new high / low of day stream |
| **News** | News for the ticker last sent to its link color. Mode sets what it shows before then, or when unlinked: market-wide news, or the symbol in its settings |
| **Stock Info** | Live per-symbol state plus fundamentals |
| **Watchlist** | Editable symbol lists with live columns |
| **Clock** | Eastern time, session phase, market regime, SPY and feed health |
| **Setup check** | For one symbol, what every setup did over the last few minutes and which condition passed or failed. Use it to answer "why did (or didn't) this alert fire?" |
| **OV picks** | The OV picks module's 09:25 ET ranked list, when `OV_PICKS_DIR` is set: every name it ranked, its top picks highlighted, the columns the module sends, a row click sends the ticker to linked charts and news, ▸ shows the row's details (a trade card with levels and notes when the module sends them), the day's flags, and why there are no picks yet. From 09:00 to 09:25 ET, a preview of the list as of the latest minute. A calendar shows past days: a row click there sends that day too, and the "OV picks" watchlist holds that day's top picks. Display only. See [The OV picks window](#the-ov-picks-window) |

### Linking windows

Give windows the same link color and they follow each other: click a symbol in a Scanner, Rankings or
Watchlist window and every window of that color (chart, news, stock info, setup check) switches to it.
A News window follows its color in either mode: "Market-wide" only says what it shows before
the first ticker is sent to that color.

### Screens

A screen is a saved arrangement of windows. You can keep any number of named screens and switch between
them from the top bar. Screens are saved automatically on the server (`data/layouts/`) and keep their
proportions on any monitor size. Two screens are created on first run:

- **Pre-Market**: pre-market gainers, losers and volume rankings. Click a symbol and the pre-market
  chart, daily chart, news and stock info all follow it.
- **Price Action**: an Alerts scanner beside intraday and daily charts and News (the red
  link group), plus a second, independent group (blue): RVOL leaders and 5-min movers driving a
  1-minute chart. It shows how windows of any size sit side by side and how link groups keep
  two workflows apart.

Add either again at any time from Screens > Starter layouts; it arrives as a new screen and never
replaces one of yours.

### News sources

The News window merges the Alpaca news wire (Benzinga) with keyless Yahoo Finance and Nasdaq per-symbol
RSS feeds. When a symbol has no recent news, it widens the search to the last 30 days and says so. To
change or disable the RSS sources, set `NEWS_RSS_SOURCES` in `.env`, for example `NEWS_RSS_SOURCES=yahoo`
or `NEWS_RSS_SOURCES=` (empty) for Alpaca only.

### The top bar

- **ALERTS** is the connection to the scanner's alert stream, with today's alert counts.
- The chip beside it is the **market data**: the provider (Alpaca SIP, Schwab), the newest bar and how
  long ago it arrived. In regular hours it turns amber after 90 seconds without a bar and red after three
  minutes: the alert connection can be fine while the data has stopped. The browser tab shows the provider
  too, so two scanners side by side are easy to tell apart.
- **RV20**, beside the market regime, is SPY's 20-day realized volatility: the sample standard
  deviation of SPY's last 20 daily close-to-close returns, times the square root of 252, in percent.
  It is worked out from SPY's daily closes at startup and again before each session (03:30 ET, with
  the rest of the daily context), so it always runs through the last completed session; the tooltip
  names that session. It is red at 10.5 or lower (a calm SPY day) and green above. 10.5 comes from the
  realized-volatility study of 2026-11-11: on calm days OV's top picks lost their OR1/OR2 breakout edge,
  in 2026 and again out of sample in 2023-2025. There is no middle colour: days at 10.5-12 did as well as
  days at 12-15. The tooltip also states Ash's OR1 rule for the day: on a calm day no OR1 longs and
  shorts at full size (since 2026-11-17; the calm-day loss sat on longs in 2026, 2024 and 2025), on
  other days both sides at full size. It is display only; no setup or alert reads it. `RV20 –` means fewer than 21 daily
  closes are loaded. Click it to see how it moved: a small chart and a list of RV20 after each of the
  last 7, 14 or 30 closes, with the 10.5 line dashed and how many of those days were calm. The browser
  remembers the last choice. The code is in `scanner/spy_rv.py`.
- **⋯** holds the rarer controls: save the layout as a new screen, theme, hide the bar, fullscreen.

### Themes and shortcuts

Two themes ship, a dark default and a light one, under **⋯** in the top bar. Shortcuts: `Ctrl+K` add a window, `Ctrl+L` lock or
unlock the layout, `Ctrl+,` open Config, `Esc` close menus and dialogs.

### ORB studies on the chart

The chart's **ORB ▾** menu (also in the chart's settings) turns on four opening-range breakout
studies (Ash, 2026-11-08). Each one shows, for every day of 1-minute bars the chart has, where the
2026 research backtest would have entered, where its stop was and where it went flat:

| Study | Opening range | Flat at |
|-------|---------------|---------|
| OR1, flat 10:00 | the 09:30 ET bar | the 09:59 bar's close |
| OR1, flat 10:30 | the 09:30 ET bar | the 10:29 bar's close |
| OR2, flat 10:00 | the 09:30 and 09:31 bars | the 09:59 bar's close |
| OR2, flat 10:30 | the 09:30 and 09:31 bars | the 10:29 bar's close |

The rules are the backtest's (`dashboard-v2/src/lib/orbStudy.ts`, from the research files
`opening_drive/setups.py` and `or1_time_exits.py`):

- Entry: the first bar up to 10:15 ET whose high is at least 1 cent above the range high (long),
  or whose low is at least 1 cent below the range low (short). The fill is that price, or the
  bar's open if it opened past it. A bar that breaks both sides skips the day. A missing range bar
  means no trade.
- Stop: the other side of the range, but at least 2% of the daily ATR(14) away (Wilder's, from
  the chart's daily bars before the day).
- On the entry bar, a close through the stop stops the trade, and so does a trade through it on a
  down bar (long) or an up bar (short). One-minute bars hide which came first; this is the
  backtest's headline guess.
- Later bars: an open through the stop exits at that open, a trade through it at the stop.
- An entry on or after the flat bar is skipped for that flat time.

On the chart (redrawn 2026-11-08 so it reads at a glance; `dashboard-v2/src/lib/orbPrimitive.ts`):

- The range is a shaded box in the study's colour (OR1 violet, OR2 cyan), labelled on its left.
  With a trade it runs up to the entry bar; without one it runs to 10:15 and its label says why
  ("no break", "both sides", "entry after 10:00").
- The trade is a position box from the entry bar to the exit: the risk, entry to stop, shaded
  red with the stop as a dashed red line; the result, entry to exit, shaded green for a gain or
  red for a loss. A solid line in the study's colour marks the entry, with an arrow at the entry
  bar and a label such as "OR1 ▲ long 76.62" on the stop side of the line.
- A dot marks each exit, with a large green or red label: "+5.14R 10:00", "−1.00R stop" (R is
  profit per share over the stop distance). With OR1 and OR2 both on, each label names its range.
  Labels move up or down so they never cover each other.
- A box at the bottom left lists each study on the latest day: its name, R as a green or red
  badge, then the entry, stop and exit.

Today, a trade that has not reached its flat time shows "so far" and a hollow dot, and the study
waits for each minute to end (and up to 2 more minutes for a bar to arrive) before it uses it.

Every intraday frame shows the studies; a 5-minute chart marks the bar that holds each minute.
The studies always work from 1-minute bars, which `/api/bars` serves for about the last three
sessions, so older days on longer frames have no marks. A past day sent from the OV picks window
works the same way. The chart's bars are Alpaca's raw prices; the backtest used its own cleaned
2026 bars, so a day can differ by a cent or a missing minute.

### The OV picks window

The **OV picks** window shows the pre-market ranked list that the separate OV picks module
freezes at 09:25 ET each trading day: every name the module ranked, in rank order, with its top
picks (at most four) first and highlighted. You pick and size from the list by hand. It needs
`OV_PICKS_DIR` set when the scanner starts ([README: OV picks](README.md#ov-picks)). It is
display only: it places no orders and sizes nothing. It reads `GET /api/v2/ov-picks` every 15
seconds; **Refresh** reads it now. The code is in `dashboard-v2/src/windows/ovpicks/`.

**The header** shows the day (for example "Thu 2026-11-05"), when the list froze ("frozen
09:25:00 ET"), how many names are ranked and how many are top picks, and these badges:

| Badge | Meaning |
|---|---|
| **shadow: checking against OV** | The module is in its shadow run: its picks are still being proved against OpenVector's |
| **LATE** | The first scan ran between 09:25 and 09:35 ET, not on time |
| **READY** / **NOT READY** | Whether the module's warmup was ready at the 09:20 ET deadline. Not ready still makes picks |
| **SETTLED SAME** / **SETTLED DIFF** | The 09:26 ET re-check made the same top picks and the same ranked list, or bars that came in late for 09:24 would have changed them. The frozen list always stands |

**The table** has one row per ranked name, in rank order, at most 100. The top picks come first:
their rows are tinted and have an accent bar, and a dashed orange line separates them from the
rest of the list.

- **Ticker** comes first and stays in view when the table scrolls sideways. Before it, the
  **rank badge** (the owner's layout "C1", 2026-11-08): gold for the module's first pick, green
  for its other top picks, an outline for the two names after them, and plain for the rest. The
  first pick's row is tinted gold. Badges after it: **AMC**
  (reported after the prior close) or **BMO** (reports before this open) for an earnings label,
  and **no setups** for a name outside the scanner's universe (it gets no live bars and no
  setups, but charts work).
- **The other columns** are the ones the module sends (`metric_labels` in
  `ov_picks/CONTRACT.md`), in its order and with its labels. The window adds no column of its
  own. Numbers are right-aligned: whole numbers with thousands separators, others to two
  decimals (up to four in a column whose numbers are all below 1). A dash means no value.
- **Coloured cells** (the owner's layout "C1 + E1", 2026-11-07). The module can mark a value
  good (green), caution (amber) or a warning (red), and say in one line what it means. Hover a
  cell to read that line. A key under the table lists the colours in use. The module decides
  the colours from its research; the window only shows them.
- **Score parts** (the owner's layout "C1", 2026-11-08). When the module sends what made up
  each score, the parts follow the other columns, one column each, under the module's labels.
  A cell shows the part's value as the module wrote it, and in its top-left corner the part's
  score out of 100: its points against the most it can add, 100 only when full. A full part is
  faint green with a green 100, a part short of full is amber, and a part that lost a quarter
  of its points or more is orange. A blue ring marks the part that puts the name ahead of the
  next one, as the module says. Every other part that gives the name more points than the next
  name has a green ▲ in its top-right corner, and one that gives fewer a red ▼, so a lead made
  by several parts shows them all (round 4, "A1 + B1 + H1"). Each part's header says where full
  points start ("full ≥ …"); hover it for where the part starts scoring and the most points it
  can add. Hover a cell for its score, its points and what it gives against the next name. The
  key under the table lists the badges and these colours. The window works nothing out itself: the
  module sends the parts, their points and the reason (`ov_picks/CONTRACT.md`, "Score parts and
  rank reason"; `dashboard-v2/src/windows/ovpicks/parts.ts`). In a narrow window, scroll sideways
  to see them all.
- **Columns that fill from the open** have "live 09:30" under their header: the first
  minute's range in ATR, and the open against the pre-market range (**▲ above** the pre-market
  high, **▼ below** its low, or **inside**). Until 09:30 ET they show a dash, and the tooltip
  says when they fill. From 09:30:00 the window refreshes every 2 seconds until each name has
  its 09:30 bar (at most until 09:31:30), then goes back to every 15 seconds. Just after 09:31
  the cells fill from Alpaca's snapshot of the 09:30 bar, with a pulsing dot: not confirmed
  yet, and the tooltip says so. A few seconds later the 09:30 bar request confirms them and
  the dot goes; that is the final value. If the snapshot shows the minute while it forms, the
  cells show the minute so far first, with the dot and the time the values run to; on
  2026-11-13 it did not. A name the snapshot does not show yet says so. The cells also stay
  blank, with the reason in the tooltip, when the scanner has no Alpaca feed, a request fails
  (it asks again within seconds; **Refresh** shows the result), or a name had no trade in the
  09:30 minute. A past day fills them from that day's bar (`scanner/ov_picks_live.py`).

**Click a row** (or focus it and press Enter) to show its ticker in the window's linked charts
and news, like a watchlist row (the owner's request, 2026-11-07). The row stays marked, so you
can see which name the charts show. In a window without a link color the click does nothing
else. A linked **1-minute chart** opens on 08:30-11:30 ET of the day it shows (the owner's
request, 2026-11-08; `dashboard-v2/src/lib/openView.ts`). Before 11:30 the view runs on into
empty space and holds still while the morning's bars fill it in. With extended hours hidden it
starts at 09:30, and before 08:30 the chart keeps its usual view. Clicking the row again
frames it again after you scroll or zoom. Other frames, and names sent from any other window
or typed into the chart, keep the usual view: the latest session.

**Click the ▸ arrow** at the left of a row to open its details under it. Click ▾ to close them.
One row is open at a time. When the module says what the row's values mean, the details are a
**trade card** (the owner's layout "E1", 2026-11-07):

- the name, rank, status and earnings label on one line;
- **Levels**: the row's prices on one scale, highest at the top: the pre-market high and low
  (orange bar), the prior day's high, low and close (grey bar), the last pre-market price and,
  just after 09:31 ET, the first minute's high, low and open (blue bar), from Alpaca's snapshot until the 09:30 bar confirms it. A bracket on the left shows
  one ATR on the same scale;
- a **tile** for each number the module explains, coloured like its cell, with the module's
  note; the first-minute tiles also give the dollar width and where the open was;
- the module's first group of fields (for example "At a glance");
- **All fields, grouped**: every other field the module wrote, under the module's group names.

A module file without these shows the plain list instead: every field the module wrote for
that name, label and value, with numbers as written.

**Notes under the table**, when they apply:

- the picks are not today's (a weekend or holiday): the window shows the last trading day and
  when the next scan runs;
- LATE, with the time the first scan ran;
- why the warmup was not ready;
- the earnings data is unavailable, so no row has an earnings label;
- no name passed the module's gates (the list is empty), or the module marked fewer than four
  top picks, or none;
- which names are outside the scanner's universe (a count when there are more than five);
- the 09:26 re-check: the same list, what would have changed, or not run yet;
- the check against OpenVector: "matches OV", "differs from OV" with the first difference, "no OV
  run to compare", or "not run yet. It runs at 10:35 ET";
- the week's new listings, and a warning from the module's last sector and listing update.

When the day's top picks are in the "OV picks" watchlist, the footer says so. The watchlist
holds the top picks only; the rest of the list stays in this window.

**The preview, from 09:00 to 09:25 ET.** Before the picks freeze, the module previews the
ranked list each minute from 09:00 to 09:24 ET, so the top contenders show early and there is
time to read why they rank there (the owner's request, 2026-11-06). While there is no frozen
list, the window shows the latest preview in the same table, with the same columns, badges and
row details. The header says "preview as of 09:14 ET" (the bars before that minute) and has a
**PREVIEW: not frozen** badge. The notes say when the preview is from, that a new one comes each
minute, and that the "OV picks" watchlist and the notice wait for the frozen picks; a preview more
than 2 minutes old says no newer one has come, with the module's reason when it gave one. At 09:25
ET the window shows nothing from the preview again; once the picks freeze, it shows them. A row you
opened stays open from one preview to the next.

**Without picks** (and without a preview), the window says why:

| Title | When |
|---|---|
| No picks yet | A trading day before the picks freeze, or while the scan runs. A line shows the module's warmup: warming up, data ready, ready, not ready with the reason, or failed. From 09:00 to 09:25 ET a line also says why there is no preview: none yet, or the module's reason (for example the warmup did not get its data ready) |
| Market closed | A weekend, or a holiday the module's schedule shows, and no saved picks to show |
| No scan today | The module skipped today's scan: a holiday, or it started after 09:35 ET. The window can't tell which |
| The scan refused to run | For example the module's sector data was too thin. The reason is shown |
| The scan failed | The module's message is shown |
| The picks file can't be used | The day's file can't be read or breaks the contract |

It adds "Next scan:" with the time when the module has one.

**Past days.** The calendar at the left of the header shows an earlier day (the owner's
request, 2026-11-07):

- **‹** and **›** step to the previous and next day that has a list; **›** on the last past day
  goes back to today. The date box picks any day up to today. **Today** goes back to the live
  list. A reload of the page also opens on today.
- A past day shows the module's own picks for it when it ran that day, frozen at 09:25 ET as
  they were, with a **past day** badge. The notes are about that day.
- For a day before the module ran, the window shows OV's own ranked list for it, from the
  module's history files, with the same columns and row details and one of these badges:
  **OV rebuild** (OV's current code and settings, run again on clean bars for that day, for
  2020 to 2026; it can differ from what OV showed live that morning, or from OV's stored backtest) or **OV live scan** (OV's own live 09:25 ET
  scan that morning).
- A day with neither says "Nothing saved for this day": a market holiday, or a day before the
  saved history starts. A file that can't be used says so, with the reason.
- **Click a row** on a past day to send the ticker and that day to the window's linked
  windows. A linked **chart** then ends on that day (each frame keeps its usual history before
  it) and shows a "2026-11-04, not live ✕" chip; click the chip to show the stock live again. A
  linked **news** window shows the news up to that day's 16:00 ET close, over at least 3 days,
  and says so at the top. A ticker clicked in any other window, or typed into the chart, puts
  the linked windows back on live. Scanner alerts are today's, so a past day's chart does not
  mark them.
- **The "OV picks" watchlist follows the calendar** (the owner's request, 2026-11-07). On a past
  day it holds that day's top picks, and its name shows the date ("OV picks · 2026-10-30"). A
  click on a name in it sends that day too, like a row click. Back on **Today** (or after a
  reload, which opens on today), it holds the shown day's top picks again under its plain name.
  If today has no picks yet, it keeps the past day until the scanner fills it at 09:25 ET,
  which always puts today's picks back. The notice is today's only.
- Past days are read every 5 minutes, not every 15 seconds: they do not change.

**Jobs** (the owner's request, 2026-11-09). The **Jobs** button in the header opens a panel with
the module's jobs from its status file (`ov_picks/CONTRACT.md`, "Status file"), one row each in
the order of the day: Nightly (03:30 ET), Warmup and readiness (08:30, verdict at the 09:20
deadline: both live in the warmup entry), Preview (09:00-09:24), Scan (09:25), Settle (09:26),
Compare with OV (10:35), Archive (16:15) and Reference (Saturday 10:00). Each row shows the job's
last state as a coloured badge (hover it for what it means), when the state was set, when the job
runs next, and the module's message. A row from an earlier day is greyed: the job has not run yet
today. "overdue" means the time the module set for the next run is more than 15 minutes past and
no new entry has come, so check that the module is running (`OVERDUE_MS` in
`dashboard-v2/src/windows/ovpicks/jobs.ts`). The dot on the button takes the worst state: green
when all is well, amber for a warning or an overdue job, red for a failure or a difference from OV.
The panel stays open across reloads, per window. It reads the same answer as the list: no new calls.

**Set-up problems** replace the whole window: "OV picks are not set up" (`OV_PICKS_DIR` is not
set), "This scanner has no OV picks reader" (`ov_picks/contract.py` is missing), "The OV picks
folder is not there" (the folder is not mounted), or "OV picks could not be read". Each says what
to do. A date the route can't use says "That day can't be shown" with the reason (for example a
day after today); the calendar stays, so you can pick another day. A failed refresh keeps the last answer and says when it was read. Warnings from the module's
files are listed at the bottom.

To see the window without the module, run `python scripts/ov_picks_demo.py --sample frozen`, or
`--sample preview --at "2026-11-05 09:14:30"` for a preview, or
`--sample past_days --at "2026-11-05 10:40" --demo-market` for the calendar with a linked chart
and news window on made-up data (see
[Scripts Reference](#7-scripts-reference)).

---

## 5. Setups

A **setup** is a named rule that fires an alert. Every alert says which setup fired, the direction (long
or short), the trigger, the price and a score, plus the conditions it checked. Alerts also carry a
suggested stop (the low of the last few 1-minute bars for a long, the high for a short; see `STOP_BARS` in
[Configuration](#6-configuration)). The stop is information only; the scanner does not trade.

Setups are **edge-triggered**: an alert fires on the bar where the setup first becomes true, not on every
bar while it stays true, and the same symbol and setup do not repeat within a 5-minute cooldown.

### Custom setups

You compose setups yourself in the dashboard from three parts:

- **Triggers** from the trigger catalog (`scanner/trigger_catalog.py`, about 50 of them): the moment worth
  an alert, such as a cross above VWAP, a 5-minute breakout, a new high of day, a candle pattern, or
  relative volume crossing a level. Combine several with OR, AND or AT LEAST logic.
- **Parameters**: conditions that must hold when the trigger fires (for example gap of at least 2%,
  relative volume above 1.5, price above VWAP).
- **A universe filter**: which symbols the setup watches.

Custom setup ids start with `cs_`.

### The sample setup library

A library of ready-made custom setups ships in `scanner/setup_library.json`. With the scanner running,
install it with:

```
python scripts/install_setup_library.py
```

It only adds setups that are missing and never overwrites your edits (`--dry-run` shows what it would
add). The library contains:

**Long**

| Setup | What it looks for |
|---|---|
| Gap Up on Volume | Gapped up hard on real volume. Fires on RVOL crossing 2x, a new high of day, or a 5-minute breakout |
| Gap Up Holding | A gap up that is being bought: above VWAP with the last 15 minutes pointing up |
| Gap Down Recovering | A gap down that is being bought back: above VWAP with 15-minute momentum, working on the fill |
| Strong Stock Pullback | A daily leader that is weak this hour, turning back up: the pullback in a strong stock |
| Relative Strength Rising | Relative strength vs SPY is positive and building over the last 15 minutes |
| RS Leaders | The strongest names vs SPY over the past hour, on a daily chart that agrees, making a new push |
| Above Prior Day Range | Trading above yesterday's entire range with volume: a breakout day in progress |
| Testing Prior Day High | Pressing the high of day right at yesterday's high, before the breakout has happened |

**Short**

| Setup | What it looks for |
|---|---|
| Gap Down on Volume | Gapped down hard on real volume. Fires on RVOL crossing 2x, a new low of day, or a 5-minute breakdown |
| Gap Up Fading | A gap up that is being sold: lost VWAP and the last 15 minutes are pointing down |
| Gap Down Extending | A gap down that is still being sold: below VWAP, momentum down |
| Weak Stock Bounce | A daily underperformer bouncing hard this hour, rolling back over: the rally you short |
| Relative Strength Falling | Relative weakness vs SPY is negative and getting worse over the last 15 minutes |
| RS Laggards | The weakest names vs SPY over the past hour, on a daily chart that agrees, making a new leg down |
| Below Prior Day Range | Trading below yesterday's entire range with volume: a breakdown day in progress |
| Testing Prior Day Low | Pressing the low of day right at yesterday's low, before the breakdown has happened |

Each one is a normal custom setup afterwards: rename it, change its thresholds, or delete it. Open it in
Config to see the exact triggers and parameters it uses.

---

## 6. Configuration

Open **Config** from the top bar or with `Ctrl+,`. Changes apply on the next bar; no restart is needed.

### Setups

Create, edit, enable or disable custom setups, change their triggers and parameters, and assign each one
a universe filter.

### Settings

A small set of shared settings that the setups and universe conditions read:

| Setting | Default | What it does |
|---|---|---|
| `STOP_BARS` | `5` | Suggested stop = low (long) or high (short) of the last N 1-minute bars, including the signal bar |
| `GATE_RVOL_MIN` | `1.00` | Minimum time-of-day relative volume for the relative volume gate |
| `GATE_QUALITY_MIN` | `60` | Minimum chart-quality score (0-100): clean structure, not gappy or over-extended |
| `GATE_VOID_MIN_PCT` | `1.0%` | Minimum clear air to the next 60-day level in the trade direction |
| `GATE_RRS_WARMUP_5M_BARS` | `12` | 5-minute bars a symbol needs before a missing 5-minute relative strength blocks the gate (until then the daily figure is used) |
| `GATE_MARKET_ALIGN_FROM` | `10:00` | The SPY market-alignment gate only applies from this time on |

Each row shows its description, the default with a one-click reset, and today's pass rate for the gate
it drives, so you can see which one is doing the blocking before you touch it.

Settings are saved in `data/settings/` and loaded again at startup. **Presets** save the whole settings
set under a name so you can switch back later, and every save, reset and preset apply is recorded in a
change log (`data/settings/history.jsonl`).

### Rankings

Which universe filter each ranked list uses and how many rows it shows.

### Universe filters

Named symbol filters (for example price, average volume, dollar volume, ATR%) that setups and rankings
point at. Three ship by default (`scanner/universe_profiles_defaults.json`):

- **All symbols**: no filter; the default for every assignment.
- **Liquid movers**: price at least $15, 20-day average volume at least 5M shares, dollar volume at least
  $50M, ATR% at least 1.
- **Small cap runners**: price at least $1, ATR% at least 4, float under 20M shares, relative volume at
  least 3 and session volume at least 500K. The float figure comes from Yahoo Finance and can be stale.

The defaults are only seeded on first run; after that, edit them in the dashboard. They are stored under
`data/universe/profiles/`.

### The base universe

Filters narrow the base universe, the CSV the scanner streams. `scripts/build_universe.py` builds it from
all active US equities (see [Scripts Reference](#7-scripts-reference)). A larger base universe gives the
filters more to choose from but costs more CPU per minute and a longer first download.

---

## 7. Scripts Reference

| Script | What it does |
|---|---|
| `scripts/run_live.py` | The live scanner (section 3) |
| `scripts/build_universe.py` | Builds the base universe CSV. Called automatically by `run_live.py` when the default universe is over 7 days old |
| `scripts/install_setup_library.py` | Installs the sample custom setups into a running scanner |
| `scripts/fetch_history.py` | Seeds or refreshes the daily bar cache for a symbol list |
| `scripts/schwab_auth.py` | Logs in to Schwab (`DATA_PROVIDER=schwab`); repeat weekly |
| `scripts/check_schwab_match.py` | Compares Alpaca and Schwab universes and data side by side |
| `scripts/compare_live_feeds.py` | Compares two running scanners: symbol state and alerts, per data tier |
| `scripts/refresh_schwab_cache.py` | Downloads the day's Schwab history after the close so the next start is fast |
| `scripts/compare_universes.py` | Builds two universes and explains every difference |
| `start_scanner.bat`, `start_scanner.sh` | Launchers for Windows and for macOS / Linux (section 3) |
| `restart_scanner.bat` | Stops a running scanner and starts it again (Windows) |
| `scripts/ov_picks_demo.py` | The dashboard on a sample OV picks day, at a fake time, on 127.0.0.1:7787, without keys or market data (`--sample frozen`, `--at "2026-11-05 09:25:05"`; a preview: `--sample preview --at "2026-11-05 09:14:30"`; past days: `--sample past_days --at "2026-11-05 10:40" --demo-market`, which adds a linked chart and news window on made-up bars and headlines; coloured cells, the columns that fill after the open and the trade card: `--sample meanings --at "2026-11-05 10:40" --demo-market`; rank badges and score parts: `--sample score_parts --at "2026-11-05 10:40" --demo-market`) |

### build_universe.py

```
python scripts/build_universe.py
python scripts/build_universe.py --out data/universe_wide.csv --min-price 5 --min-avg-vol 1000000
```

| Flag | Default | Description |
|---|---|---|
| `--out` | `data/universe.csv` | Output CSV |
| `--min-price` | `15.0` | Minimum last price ($) |
| `--min-avg-vol` | `0` (off) | Minimum 20-day average daily share volume |
| `--min-dollar-vol-m` | `150.0`, or `7.5` with `ALPACA_FEED=iex` | Minimum 20-day average daily dollar volume (millions) |
| `--min-atr-pct` | `1.0` | Minimum ATR% |
| `--days` | `20` | Trading days used for the volume and ATR averages |

To scan a universe other than the default, pass it to the scanner: `python scripts/run_live.py --universe
data/universe_wide.csv`. A file passed this way is not rebuilt automatically, so rebuild it by hand when
its numbers get stale.

---

## 8. Data and Files

Everything the scanner writes lives under `data/` (gitignored).

| Path | Contents |
|---|---|
| `data/universe.csv` | The default base universe |
| `data/sector_map.csv` | Symbol to sector ETF map |
| `data/daily/`, `data/5m/` | Bar caches |
| `data/alerts/all/` | Every alert, one JSONL file per day |
| `data/settings/` | Settings, presets and change log |
| `data/setups/` | Custom setups and setup assignments |
| `data/universe/profiles/` | Universe filters |
| `data/layouts/` | Dashboard screens |
| `data/watchlists.json` | Watchlists |
| `data/ov_picks/notified.json` | The last day the "OV picks ready" notice went out (only with `OV_PICKS_DIR`) |

Alert files older than 5 days are deleted at startup (change with `--keep-days`). Copy them elsewhere if
you want a longer history.

---

## 9. For Developers: Alert Feed

The scanner serves everything on port **7777**:

- **REST API** under `/api/` (used by the dashboard). `GET /api/alerts` returns recent alerts, newest
  first, and takes the same filters as the WebSocket plus `limit`.
- **Alert WebSocket**: `ws://localhost:7777/ws/alerts`. Every alert, each with a `source` field (`custom`
  for custom setups). Filter with query parameters:

  | Parameter | Example |
  |---|---|
  | `sources` | `custom` |
  | `setups` | a custom setup id (`cs_...`), comma-separated for several |
  | `triggers` | `hod_breakout` |
  | `symbols` | `NVDA,AAPL` |
  | `direction` | `long` or `short` |
  | `min_score` | `50` |
  | `custom` | custom setup ids |

  Example: `ws://localhost:7777/ws/alerts?symbols=NVDA,AAPL&direction=long`

  On connect the server sends one `{"type": "replay", "alerts": [...]}` frame with the recent alerts that
  match your filter (newest first), then one `{"type": "alert", "alert": {...}}` frame per new alert.

Custom setup ids are stable: renaming a setup in the dashboard changes only its display name.

With `OV_PICKS_DIR` set, the feed also carries one notice a day that is not a setup alert: `notice`
is `"ov_picks"`, `source` is `custom`, `setup` is `ov_picks`, `direction` is `neutral`, `score` is 0,
`price` is null, and `setup_label` reads "OV picks ready: A, B, C, D". Skip records with a `notice`
field if you only want setup alerts.

---

## 10. Adding a data provider

Two providers ship: **Alpaca** and **Charles Schwab**. They ship because they are the two this
project actually runs on and is tested against, live, every session. Nothing about the engine is
tied to them: providers sit behind one interface, so any service that can stream 1-minute bars and
answer for history can be plugged in, including Polygon, Databento, Tradier, Interactive Brokers or
your own broker's API.

Adding one is a class and a line in a registry. Judging whether its data is good enough is the part
that takes real work, so this section covers both.

### The interface

Implement `DataFeed` in `scanner/data/interface.py`:

| Method | What it must return |
|---|---|
| `get_historical_daily(symbol, start, end)` | Daily OHLCV as a UTC-indexed DataFrame with `open, high, low, close, volume, vwap, trade_count` |
| `get_historical_bars(symbol, timeframe, start, end)` | The same shape for an intraday timeframe |
| `subscribe_minute_bars(symbols, callback)` | Start the stream; call `callback(bar)` once per closed 1-minute bar |
| `get_snapshot(symbols)` | Latest quote and trade per symbol |
| `stop_stream()` | Stop the stream (optional, default does nothing) |

The warmup also uses batch helpers where a provider has them: `get_historical_daily_multi`,
`get_historical_bars_multi`, `get_todays_bars`, `get_todays_bars_multi`. Without them, a full
universe takes a long time to warm up, as Schwab shows: it allows one symbol per history request, so
it threads and throttles instead of batching.

Register it in `scanner/data/__init__.py`:

```python
_BUILTIN = {"schwab": "scanner.data.schwab:SchwabFeed", "yours": "scanner.data.yours:YourFeed"}
```

Then `DATA_PROVIDER=yours` in `.env`, or `python scripts/run_live.py --feed yours`. No signal code
changes. `scanner/data/schwab.py` is the worked example, rate limiter and all.

### What to get right

These are where the bugs live. Each one has cost this project real time:

- **Split adjustment.** Request adjusted history, and never mix adjusted and raw bars in one cache.
  A reverse split in raw bars made a $3.5M/day stock look like a $194M/day stock and corrupted every
  average, level and ATR built from it.
- **Its own cache folder.** Schwab writes under `data/schwab/`, Alpaca under `data/daily_split` and
  `data/5m_split`. Two providers sharing a cache silently poison each other's history.
- **Bar timestamps are the bar's START, in UTC.** A bar labelled 15:30 covers 15:30:00 to 15:30:59
  and cannot exist before 15:31:00. Deliver it once, when it closes.
- **Extended hours.** Premarket and after-hours bars must be included; the engine decides what to do
  with them. Missing premarket bars break gap and premarket levels.
- **One stream.** The whole process shares one connection. Do not open a second one anywhere.
- **Rate limits and retries.** Back off on 429 and 5xx rather than dropping bars silently.
- **Enough history.** The relative-volume profile wants 20 trading days of 5-minute bars, and the
  200-period moving averages want a year of daily bars. A provider with a short lookback will run,
  but RVOL and the long averages stay empty or wrong.

### Prove it before you trade on it

Run the new provider beside a known one and compare, the way Schwab was checked before it shipped:

```bash
python scripts/compare_universes.py --a alpaca:alpaca --b yours:nasdaq
```

It builds a universe with each provider and explains every difference. What Schwab had to reach
before it was accepted: 97% or better overlap at every threshold set, with the remaining differences
explained, and at least 20 trading days of 5-minute history. Prices agreed to the cent on the median
stock. Then watch a live session side by side and check the alerts line up.

Until a provider passes that, treat it as untested: the thresholds and the sample setups were tuned
on Alpaca's consolidated tape, and a thinner feed changes what fires.

---

## 11. Troubleshooting

**The dashboard page is blank or returns 404.** The dashboard has not been built, or the build is
older than the code you updated to (the built files are not in git, so updating does not refresh them).
Stop the scanner, run `npm --prefix dashboard-v2 install` and `npm --prefix dashboard-v2 run build`,
start it again and reload with Ctrl+Shift+R. If the page stays dark and empty, open the browser
console (F12) and reload: the red error names what failed.

**Screens or setups I made are gone.** Everything you save lives under `data/` in the folder the
scanner was started from: screens in `data/layouts/`, setups in `data/setups/custom/`. Starting from a
different install folder, or with an empty `data/`, shows the starter screens and sample setups
instead; nothing is deleted. Copy the files back from the old folder (or start from it) and reload.

**Startup fails with an authorization or subscription error.** Check the keys in `.env`. If you do not
have Alpaca's SIP subscription, set `ALPACA_FEED=iex`.

**Almost nothing fires on the IEX feed.** Expected: IEX is one exchange, so volume and relative volume
read far lower than on SIP. Lower the volume thresholds in your setups and filters, or use SIP.

**The live stream keeps disconnecting, or another app lost its data.** Something else is streaming market
data on the same Alpaca account. Alpaca allows one stream per account; stop the other one.

**No alerts are firing.** Check that the market is open (Clock window), that you have setups enabled in
Config (install the sample library if you have none), and that their universe filter includes the
symbols you are watching. Then open a **Setup check** window on a symbol to see which condition is
failing. Relative volume needs the 5-minute history from startup; if that step failed, restart the
scanner.

**A setup fires too often or too rarely.** Adjust its parameters in Config, or the shared settings; the
pass rate next to each setting shows how restrictive it is today. Changes apply on the next bar.

**200-day averages or 52-week levels are empty.** Daily history is too short. Run with
`--history-days 380` (the launchers already do).

**Startup is slow or the scanner falls behind during the session.** The universe is too large for the
machine. Use a smaller universe CSV (see `build_universe.py` in section 7).

**The Stock Info window has no fundamentals.** They load in the background after warmup and can take a few
minutes. They are skipped when you run with `--no-fundamentals`.

---

## 12. Disclaimer

This is educational software. It is not financial advice and does not recommend buying or selling any
security. Alerts are the output of mechanical rules and can be wrong, late, or based on bad data. The
software is provided "as is", without warranty of any kind (see the MIT license). You are solely
responsible for your own trading decisions and their results.
