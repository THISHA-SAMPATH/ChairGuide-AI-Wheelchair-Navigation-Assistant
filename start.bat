@echo off
rem Double-click to set up and start ChairGuide.
cd /d "%~dp0"
title ChairGuide
where py >nul 2>nul
if not errorlevel 1 (
  py -3 launch.py %*
  goto finished
)
where python >nul 2>nul
if not errorlevel 1 (
  python launch.py %*
  goto finished
)
echo ChairGuide needs Python 3.12 or newer: https://www.python.org/downloads/
echo Tick "Add python.exe to PATH" while installing, then start again.
cmd /c exit 1
:finished
if errorlevel 1 pause
