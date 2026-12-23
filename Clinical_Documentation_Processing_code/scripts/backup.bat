@echo off
REM Back up documents, chunks, run files and the vector store. Stop the server first.
cd /d "%~dp0\.."
call .venv\Scripts\activate.bat || (echo Run scripts\setup.bat first & exit /b 1)
python -m backend.deploy.storage backup %*
