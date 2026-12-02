@echo off
setlocal
pushd "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -B -X utf8 backend\server.py %*
) else (
  python -B -X utf8 backend\server.py %*
)
set "player_result=%errorlevel%"
popd
if not "%player_result%"=="0" pause
exit /b %player_result%
