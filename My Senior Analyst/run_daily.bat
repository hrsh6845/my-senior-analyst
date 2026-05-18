@echo off
REM ============================================================
REM Senior Analyst Desk - Daily refresh
REM Pulls live prices + IVs from Yahoo Finance via yfinance,
REM recomputes Black-Scholes, and updates the dashboard HTML.
REM
REM Schedule via Windows Task Scheduler:
REM   1. Open Task Scheduler  (Win+R -> taskschd.msc)
REM   2. Create Basic Task -> "Senior Analyst Refresh"
REM   3. Trigger: Daily at 8:00 AM (or your choice)
REM   4. Action: Start a program -> Browse to this .bat file
REM   5. Finish, then right-click the task -> Properties ->
REM      check "Run whether user is logged on or not" if you
REM      want it to fire even when you're away.
REM ============================================================

REM Move to the script's own folder so relative paths work
cd /d "%~dp0"

REM Use python (or full path if it's not on PATH)
python run_daily.py
if errorlevel 1 (
  echo.
  echo *** run_daily.py exited with an error.  ***
  echo *** If you see "No module named yfinance", run:
  echo ***    pip install yfinance pandas
  pause
  exit /b 1
)

REM Pause so you can read output when running by double-click.
REM Comment out the next line if you don't want the pause under Task Scheduler.
REM (Task Scheduler ignores the pause anyway.)
pause
