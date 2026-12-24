@echo off
rem Daily AIS collection over the focus areas, started by Windows Task Scheduler (task "noise-floor aisstream AIS").
rem collectors\ais_feed.py picks the feed: aisstream.io until it shuts down (31 Dec 2026 00:00 UTC), then Open Waters.
rem Areas: private\watch\maritime.json (gitignored). Log: data\logs\aisstream.log for both feeds.
rem   aisstream   collectors\aisstream_ais.py      needs AISSTREAM_API_KEY; without it the run logs a line and exits 0.
rem               Output data\ais\aisstream\ (gitignored; stays private)
rem   openwaters  collectors\openwaters_stream.py  OPENWATERS_TOKEN is optional (it raises the limits).
rem               Output data\ais\openwaters\ (gitignored)
rem Keys are user environment variables. Stop early by creating a file named STOP in the feed's output folder.
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1
if not exist data\logs mkdir data\logs
echo === %DATE% %TIME% >> data\logs\aisstream.log
rem The stream ends at the next 23:00 local (collectors\hours_until.py), not after a fixed 23.75 hours: the task also
rem starts at logon and retries hourly, and ignores a start while a stream runs, so a stream begun after a shutdown or
rem crash has to end before the nightly start. If the helper fails, fall back to Open Waters for 23.75 hours.
set "AIS_FEED=openwaters"
set "AIS_HOURS=23.75"
for /f "tokens=1,2" %%f in ('.venv\Scripts\python.exe collectors\ais_feed.py 23:00') do (
  set "AIS_FEED=%%f"
  set "AIS_HOURS=%%g"
)
echo %AIS_FEED% for %AIS_HOURS% h >> data\logs\aisstream.log
if not "%AIS_FEED%"=="aisstream" goto openwaters
if not defined AISSTREAM_API_KEY (
  for /f "usebackq delims=" %%t in (`powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('AISSTREAM_API_KEY','User')"`) do set "AISSTREAM_API_KEY=%%t"
)
if not defined AISSTREAM_API_KEY (
  echo no AISSTREAM_API_KEY yet: skipped >> data\logs\aisstream.log
  endlocal & exit /b 0
)
.venv\Scripts\python.exe collectors\aisstream_ais.py --hours %AIS_HOURS% >> data\logs\aisstream.log 2>&1
goto done
:openwaters
.venv\Scripts\python.exe collectors\openwaters_stream.py --hours %AIS_HOURS% >> data\logs\aisstream.log 2>&1
:done
set RC=%ERRORLEVEL%
echo === exit %RC% >> data\logs\aisstream.log
endlocal & exit /b %RC%
