@echo off
rem Daily Norwegian open AIS collection (BarentsWatch live AIS API), started by Windows Task Scheduler
rem (task "noise-floor BarentsWatch AIS"). Streams until the next 23:00 local into data\ais\barentswatch\ (gitignored)
rem and takes one snapshot first. Needs BARENTSWATCH_CLIENT_ID and BARENTSWATCH_CLIENT_SECRET as user environment
rem variables; without them the run logs one line and exits 0. Log: data\logs\barentswatch.log.
rem Stop early by creating data\ais\barentswatch\STOP.
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1
if not exist data\logs mkdir data\logs
echo === %DATE% %TIME% >> data\logs\barentswatch.log
.venv\Scripts\python.exe collectors\barentswatch_ais.py snapshot >> data\logs\barentswatch.log 2>&1
rem Stream until the next 23:00 local (collectors\hours_until.py), not a fixed 23.75 hours: the task also starts at
rem logon and retries hourly, and ignores a start while a stream runs, so a stream begun after a shutdown or crash
rem has to end before the nightly start. If the helper fails, fall back to 23.75 hours.
set "AIS_HOURS=23.75"
for /f %%h in ('.venv\Scripts\python.exe collectors\hours_until.py 23:00') do set "AIS_HOURS=%%h"
echo stream for %AIS_HOURS% h >> data\logs\barentswatch.log
.venv\Scripts\python.exe collectors\barentswatch_ais.py stream --hours %AIS_HOURS% >> data\logs\barentswatch.log 2>&1
set RC=%ERRORLEVEL%
echo === exit %RC% >> data\logs\barentswatch.log
endlocal & exit /b %RC%
