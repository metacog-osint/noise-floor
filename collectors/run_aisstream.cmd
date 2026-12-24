@echo off
rem Daily AIS collection over the focus areas, started by Windows Task Scheduler (task "noise-floor aisstream AIS").
rem collectors\ais_feed.py runs the collectors side by side until the next 23:00 local:
rem   aisstream   collectors\aisstream_ais.py      until aisstream.io shuts down (31 Dec 2026 00:00 UTC). Needs
rem               AISSTREAM_API_KEY; without it only Open Waters runs. Output data\ais\aisstream\
rem   openwaters  collectors\openwaters_stream.py  OPENWATERS_TOKEN is optional (it raises the limits).
rem               Output data\ais\openwaters\
rem Both outputs are gitignored and stay private. Keys are user environment variables, read by the collectors.
rem Areas: private\watch\maritime.json (gitignored). Log: data\logs\aisstream.log for both.
rem Stop one early by creating a file named STOP in its output folder.
rem The streams end at 23:00, not after a fixed 23.75 hours: the task also starts at logon and retries hourly, and ignores
rem a start while it runs, so streams begun after a shutdown or crash have to end before the nightly start.
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1
if not exist data\logs mkdir data\logs
echo === %DATE% %TIME% >> data\logs\aisstream.log
.venv\Scripts\python.exe collectors\ais_feed.py 23:00 >> data\logs\aisstream.log 2>&1
set RC=%ERRORLEVEL%
echo === exit %RC% >> data\logs\aisstream.log
endlocal & exit /b %RC%
