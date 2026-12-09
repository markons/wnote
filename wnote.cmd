@echo off
rem No arguments: start the app without a console. Arguments: run a wnote command.
if "%~1"=="" (
    start "" pythonw "%~dp0wnote.py"
    exit /b
)
python "%~dp0wnote.py" %*
