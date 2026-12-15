@echo off
cd /d "%~dp0"
set PYTHON=py -3
%PYTHON% --version >nul 2>&1 || set PYTHON=python
if not exist .venv\Scripts\python.exe %PYTHON% -m venv .venv || goto failed
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto failed
echo.
echo Open http://127.0.0.1:8000 in your browser. Keep this window open.
echo.
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000 || goto failed
goto end
:failed
echo.
echo Something went wrong. Copy the messages above and send them.
:end
pause
