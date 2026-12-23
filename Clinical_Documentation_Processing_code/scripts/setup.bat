@echo off
REM Clinical NLP - one-time setup on Windows (no Docker, no database).
REM Usage:  scripts\setup.bat [storage folder]      e.g. scripts\setup.bat D:\ClinicalNLP\storage
setlocal
cd /d "%~dp0\.."
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist .venv (
  echo Creating virtual environment .venv ...
  %PY% -m venv .venv || goto :error
)
call .venv\Scripts\activate.bat || goto :error
python -m pip install --upgrade pip
python -m pip install -r requirements.txt || goto :error
if "%~1"=="" (
  python -m backend.deploy.configure || goto :error
) else (
  python -m backend.deploy.configure --storage "%~1" || goto :error
)
if not exist data\dataset (python -m backend.dataset.generate_dataset || goto :error)
echo Training the document classifier ...
python -m backend.ingestion.train_classifier || goto :error
echo.
echo Downloading the embedding model once (needs internet) and checking the machine ...
python -m backend.deploy.preflight --load-model
echo.
echo Next: add OPENROUTER_API_KEY to .env if it is not set, then run scripts\start.bat
exit /b 0
:error
echo Setup failed. See the messages above.
exit /b 1
