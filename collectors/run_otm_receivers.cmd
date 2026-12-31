@echo off
rem One short visit to OpenTrafficMap's live map feed: which receiver heard how many senders, by area and hour.
rem For a scheduled task that repeats every 14 minutes: a moving sender stays in the feed's snapshot for 15.
rem Output: data\otm\receivers (gitignored, private). The script writes its own log, data\logs\otm_receivers.log: with
rem a redirect here, a run that is still going would lock the next one out. After 3 hours without a good visit it writes
rem data\logs\OTM_RECEIVERS_FAILED.txt. Give the task normal priority (5; the default starves on a busy PC), a time
rem limit over 20 minutes and no second copy.
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
.venv\Scripts\python.exe collectors\otm_receivers.py
endlocal & exit /b %ERRORLEVEL%
