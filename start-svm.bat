@echo off
setlocal
cd /d "%~dp0"
python -B ".opencode\skills\SplitVideoMaker\scripts\start_svm.py"
if errorlevel 1 pause
