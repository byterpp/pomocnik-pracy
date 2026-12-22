@echo off
cd /d "%~dp0"
set PYTHONPATH=%~dp0src
py -3.11 -c "" 2>nul && ( start "" pyw -3.11 -m pomocnik & exit /b )
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>nul && ( start "" pyw -3 -m pomocnik & exit /b )
echo Potrzebny jest Python 3.11 lub nowszy ze strony python.org.
pause
