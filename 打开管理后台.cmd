@echo off
setlocal
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\open_admin.py"
if not errorlevel 1 exit /b 0
pause
exit /b 1
