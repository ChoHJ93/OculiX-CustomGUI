@echo off
rem Runs the PySide6 node graph prototype with the project's dev environment
rem (.venv in the project root, see Tools\MacroEditorQt\requirements.txt).
rem Keep this file ASCII-only: cmd.exe reads .bat files in the console code
rem page, so UTF-8 Korean text here breaks the lines apart.
setlocal
set "VENV=%~dp0..\..\..\.venv\Scripts\python.exe"
if not exist "%VENV%" goto :missing
"%VENV%" "%~dp0qt_graph.py" %*
exit /b %ERRORLEVEL%

:missing
echo Development environment not found. Run these two lines in the project folder:
echo     python -m venv .venv
echo     .venv\Scripts\python.exe -m pip install -r Tools\MacroEditorQt\requirements.txt
pause
exit /b 1
