@echo off
setlocal
if not exist "%~dp0runtime\python.exe" (
  echo {"event":"error","error":"Restore the pinned embedded runtime"}
  exit /b 2
)
"%~dp0runtime\python.exe" -I -B "%~dp0kit.py" %*
exit /b %errorlevel%
