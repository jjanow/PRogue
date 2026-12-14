@echo off
rem Launcher for PRogue from a checkout on Windows: finds Python with curses and starts the game
rem in its window (pygame-ce), or in the console with --terminal or when no window can open.
rem Arguments are passed through (e.g. progue.cmd --terminal). Set PYTHON to pick an interpreter.
setlocal
set "HERE=%~dp0"
set "CHECK=import sys, curses; sys.exit(0 if sys.version_info >= (3, 10) else 3)"

if defined PYTHON goto run

for %%P in (py python python3) do (
    where %%P >nul 2>nul && (
        %%P -c "%CHECK%" >nul 2>nul && (
            set "PYTHON=%%P"
            goto run
        )
    )
)

echo PRogue needs Python 3.10 or newer with curses. On Windows, install windows-curses,
echo and pygame-ce for the window:
echo     py -m pip install windows-curses pygame-ce
exit /b 1

:run
%PYTHON% "%HERE%pRoguelike.py" %*
exit /b %ERRORLEVEL%
