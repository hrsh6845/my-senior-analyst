#!/usr/bin/env bash
# ============================================================
# Senior Analyst Desk - Daily refresh (macOS / Linux)
# Pulls live prices + IVs from Yahoo Finance via yfinance,
# recomputes Black-Scholes, and updates the dashboard HTML.
#
# First-time setup:
#   chmod +x run_daily.sh
#   pip3 install -r requirements.txt
#
# Run manually:    ./run_daily.sh
# Schedule daily:  see README.md  (cron or launchd)
# ============================================================

set -euo pipefail

# Move to the script's own folder so relative paths work
cd "$(dirname "$0")"

# Pick whichever python is available
if command -v python3 >/dev/null 2>&1; then
  PY=python3
elif command -v python >/dev/null 2>&1; then
  PY=python
else
  echo "ERROR: No python interpreter found on PATH." >&2
  echo "Install Python 3.9+ from https://www.python.org/downloads/ or via Homebrew: brew install python" >&2
  exit 1
fi

# Run it
if ! "$PY" run_daily.py; then
  echo "" >&2
  echo "*** run_daily.py exited with an error.  ***" >&2
  echo "*** If you saw 'No module named yfinance', run:" >&2
  echo "***    $PY -m pip install -r requirements.txt" >&2
  exit 1
fi
