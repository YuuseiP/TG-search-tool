@echo off
setlocal
rem TeleScope CLI wrapper. Override the interpreter with TELESCOPE_PYTHON.
if not defined TELESCOPE_PYTHON set "TELESCOPE_PYTHON=D:\Soft\miniconda3\envs\tg-history-search\python.exe"
set "PYTHONIOENCODING=utf-8"
"%TELESCOPE_PYTHON%" "%~dp0cli.py" %*
exit /b %ERRORLEVEL%
