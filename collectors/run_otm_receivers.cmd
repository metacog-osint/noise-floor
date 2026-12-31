@echo off
rem One short visit to OpenTrafficMap's live map feed: which receiver heard how many senders, by area and hour.
rem For a scheduled task that repeats every 14 minutes: a moving sender stays in the feed's snapshot for 15.
rem Output: data\otm\receivers (gitignored, private). Log: data\logs\otm_receivers.log. After 3 hours without a good
rem visit it writes data\logs\OTM_RECEIVERS_FAILED.txt.
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
if not exist data\logs mkdir data\logs
.venv\Scripts\python.exe collectors\otm_receivers.py >> data\logs\otm_receivers.log 2>&1
endlocal & exit /b %ERRORLEVEL%
