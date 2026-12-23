@echo off
REM Start the pilot server (demo page: http://localhost:8000/demo). Stop with Ctrl+C.
cd /d "%~dp0\.."
call .venv\Scripts\activate.bat || (echo Run scripts\setup.bat first & exit /b 1)
python -m backend.deploy.serve %*
