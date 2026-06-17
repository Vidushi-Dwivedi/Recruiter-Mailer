@echo off
REM ============================================================
REM  recruiter-mailer scheduled sender (Windows Task Scheduler)
REM  Sends approved + due Gmail drafts, then appends to a log.
REM  %~dp0 = the folder this .bat lives in, so paths are portable.
REM ============================================================
cd /d "%~dp0"
".venv\Scripts\python.exe" rmail.py send >> "output\send.log" 2>&1
