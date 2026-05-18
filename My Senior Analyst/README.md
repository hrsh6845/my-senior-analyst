# Senior Analyst Desk — Daily Options Dashboard

A self-refreshing dashboard for **covered-call** and **cash-secured-put** plays on your watchlist of US equities, with a forward Q3 catalyst calendar and a senior-analyst memo. Built on Black-Scholes pricing with live data pulled from Yahoo Finance via the `yfinance` Python library.

Runs on **macOS, Windows, and Linux**. The same `run_daily.py` works everywhere; only the launcher and scheduler differ by OS.

---

## Quick start

### One-time setup (all platforms)

1. Install Python 3.9 or newer:
   - **macOS:** `brew install python` (or download from <https://www.python.org/downloads/>)
   - **Windows:** download from <https://www.python.org/downloads/> and check "Add Python to PATH" during install
   - **Linux:** `sudo apt install python3 python3-pip` (Debian/Ubuntu) or your distro's equivalent
2. Open a terminal in this folder, then install the dependencies:
   ```
   pip install -r requirements.txt
   ```
   (On macOS/Linux you may need `pip3` instead of `pip`.)

### Running the refresh

- **macOS / Linux:**
  ```
  ./run_daily.sh
  ```
  (First time only: `chmod +x run_daily.sh`)

- **Windows:** double-click `run_daily.bat`, or from Command Prompt:
  ```
  run_daily.bat
  ```

- **Direct (any OS):**
  ```
  python run_daily.py    # or python3 run_daily.py
  ```

After it finishes, open `senior_analyst_dashboard.html` in any browser. The "Prices fetched" timestamp in the header shows the latest run time.

---

## What it does

Every run, `run_daily.py`:

1. Reads `tickers.txt` from this folder. Lines starting with `#` are treated as comments.
2. For each ticker, calls Yahoo Finance via `yfinance`:
   - Pulls `last_price` and `previous_close` (fast_info)
   - Pulls the front-month option chain and computes ATM implied volatility (average of nearest-strike call & put IV)
   - Pulls sector from `info`
3. Computes `dte_days` to the next Friday close, then runs Black-Scholes:
   - Finds the strike with delta ≈ 0.25 for both a short OTM call (covered call) and short OTM put (cash-secured put)
   - Computes premium, capital required, return-on-capital, breakeven
4. Writes:
   - `ticker_data.json` — raw spot + IV per ticker
   - `options_data.json` — full Black-Scholes ladder
5. Splices the new option-pricing data into `senior_analyst_dashboard.html` in place, and updates the header timestamp.

The HTML dashboard has three sections:
- **§1** — This week's CC/CSP ladders, filtered to the $5K–$10K capital band and sorted by 1% ROC proximity
- **§2** — Q3 2026 catalyst calendar (earnings, conferences, macro events) + per-ticker summary table
- **§3** — Senior-analyst memo: macro frame, ranked trade book, risk register, recommended sizing

---

## Files in this folder

| File | Purpose |
|------|---------|
| `tickers.txt` | Your watchlist, one ticker per line. `#` comments allowed. |
| `requirements.txt` | Python dependencies. Install with `pip install -r requirements.txt`. |
| `run_daily.py` | **The one-shot daily runner.** End-to-end: fetch → compute → splice. OS-agnostic. |
| `run_daily.sh` | macOS / Linux launcher for `run_daily.py`. Use this for cron or launchd. |
| `run_daily.bat` | Windows launcher for `run_daily.py`. Use this for Task Scheduler. |
| `senior_analyst_dashboard.html` | The dashboard. Open in any browser. Self-contained — no internet needed once data is baked in. |
| `compute_options.py` | Standalone Black-Scholes engine. Reads `ticker_data.json`, writes `options_data.json`. Called internally by `run_daily.py`; can also be run on its own. |
| `fetch_yahoo.py` | Standalone Yahoo fetcher. Reads `tickers.txt`, writes `ticker_data.json`. `run_daily.py` does both in one process. |
| `ticker_data.json` | Latest spot + IV per ticker. Regenerated each run. |
| `options_data.json` | Latest BS ladder. Regenerated each run. |
| `README.md` | This file. |

---

## Scheduling daily runs

### macOS — option A: cron (simple)

The easy path. Edit your crontab:
```
crontab -e
```
Add this line (adjust the path to where you cloned this folder):
```
0 8 * * 1-5  /Users/you/path/to/My\ Senior\ Analyst/run_daily.sh >> /Users/you/path/to/My\ Senior\ Analyst/refresh.log 2>&1
```
That fires the script at 8:00 AM every weekday (Mon-Fri) and appends output to `refresh.log` so you can see what happened.

Notes:
- Spaces in the folder name need to be escaped with `\` as shown.
- macOS may prompt you the first time cron tries to access files in your home directory — grant Full Disk Access to `/usr/sbin/cron` in System Settings → Privacy & Security if so.

### macOS — option B: launchd (modern, more reliable)

Create `~/Library/LaunchAgents/com.user.senior-analyst.plist` with this content (update the two paths):

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.user.senior-analyst</string>
    <key>ProgramArguments</key>
    <array>
        <string>/Users/you/path/to/My Senior Analyst/run_daily.sh</string>
    </array>
    <key>WorkingDirectory</key>
    <string>/Users/you/path/to/My Senior Analyst</string>
    <key>StartCalendarInterval</key>
    <array>
        <dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>0</integer><key>Weekday</key><integer>1</integer></dict>
        <dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>0</integer><key>Weekday</key><integer>2</integer></dict>
        <dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>0</integer><key>Weekday</key><integer>3</integer></dict>
        <dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>0</integer><key>Weekday</key><integer>4</integer></dict>
        <dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>0</integer><key>Weekday</key><integer>5</integer></dict>
    </array>
    <key>StandardOutPath</key>
    <string>/Users/you/path/to/My Senior Analyst/refresh.log</string>
    <key>StandardErrorPath</key>
    <string>/Users/you/path/to/My Senior Analyst/refresh.log</string>
</dict>
</plist>
```

Then load it:
```
launchctl load ~/Library/LaunchAgents/com.user.senior-analyst.plist
```

To unload later: `launchctl unload ~/Library/LaunchAgents/com.user.senior-analyst.plist`.

### Windows — Task Scheduler

1. Press **Win + R**, type `taskschd.msc`, hit Enter.
2. Right pane → **Create Basic Task**.
3. **Name:** `Senior Analyst Refresh` · **Description:** Daily options dashboard refresh
4. **Trigger:** Weekly · check Mon–Fri · **Start:** tomorrow 8:00 AM
5. **Action:** Start a program → **Program/script:** Browse to `run_daily.bat` in this folder. Leave Arguments blank.
6. Finish.
7. *(Optional)* Find the task in the library → right-click → Properties → **General** tab → check **"Run whether user is logged on or not"** so it fires even when you're away from the PC.

### Linux — cron

Same as macOS cron above; the path syntax is identical.

---

## Customizing

### Add or remove tickers

Edit `tickers.txt`. One symbol per line, US listings. Comments allowed (lines starting with `#`). If Yahoo uses a different symbol than your label, update `SYMBOL_REMAP` near the top of `run_daily.py` (e.g. `FISV` → `FI`, `TSMC` → `TSM`).

### Change risk parameters

At the top of `run_daily.py`:
- `R = 0.040` — risk-free rate
- `TGT_D = 0.25` — target delta for strike selection (lower = safer / less premium)
- `TGT_ROC = 0.010` — target return on capital per week (1%)
- `TOL = 0.002` — tolerance band (±0.2%)
- `$5K–$10K` capital filter is hardcoded in `build_options_table`'s `fit` flag (change the `5000` / `10000`).

### Change expiry

The script auto-targets **the upcoming Friday** as the weekly expiry. To target longer-dated options (e.g. monthly), modify `days_to_friday()` in `run_daily.py`.

---

## Troubleshooting

**`ModuleNotFoundError: No module named 'yfinance'`**
→ Run `pip install -r requirements.txt` in the same Python environment you're using.

**`KeyError: 'last_price'` or empty prices**
→ Yahoo intermittently rate-limits. Run again in a few minutes. If it persists, `yfinance` may have a new release — upgrade with `pip install -U yfinance`.

**Permission denied: `./run_daily.sh` (macOS / Linux)**
→ `chmod +x run_daily.sh`

**Dashboard doesn't update visually**
→ Hard-refresh the browser (Cmd+Shift+R on macOS, Ctrl+F5 on Windows). The HTML is overwritten in place but your browser may cache.

**Task Scheduler / cron runs but nothing changes**
- Windows: check the task's "Last Run Result" in Task Scheduler. Common cause: Python isn't on PATH when run as a service. Edit `run_daily.bat` to use the full path, e.g. `C:\Python311\python.exe run_daily.py`.
- macOS cron: check `refresh.log` for errors. If cron silently doesn't run, it's usually a Full Disk Access issue — grant it to `/usr/sbin/cron` in System Settings.
- macOS launchd: `launchctl list | grep senior-analyst` shows the loaded task; non-zero "last exit code" means it failed — check `refresh.log`.

**Different Python versions: `pip` vs `pip3`**
→ On macOS especially, the system Python is often 2.x. Use `pip3` and `python3` consistently. You can verify with `python3 --version` (should print 3.9 or higher).

---

## Disclaimer

This tool produces model-derived option pricing for educational/analytical use. Always reconcile against your broker's live option chain before placing any trade. Options carry substantial risk including assignment and total loss of capital. Earnings dates in the calendar are estimates from prior-year cycles and must be confirmed against company IR. Not a recommendation, solicitation, or financial advice.
