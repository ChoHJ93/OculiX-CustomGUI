@echo off
rem Runs the PySide6 node graph prototype.
rem PySide6 lives only in Tools\Prototypes\.venv (not in the system Python).
rem Keep this file ASCII-only: cmd.exe reads .bat files in the console code
rem page, so UTF-8 Korean text here breaks the lines apart.
setlocal
set "VENV=%~dp0..\.venv\Scripts\python.exe"
if not exist "%VENV%" goto :missing
"%VENV%" "%~dp0qt_graph.py" %*
exit /b %ERRORLEVEL%

:missing
echo PySide6 virtual environment not found. Run these two lines in the project folder:
echo     python -m venv Tools\Prototypes\.venv
echo     Tools\Prototypes\.venv\Scripts\python.exe -m pip install PySide6-Essentials
pause
exit /b 1
