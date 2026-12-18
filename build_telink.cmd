@echo off
chcp 65001 >nul
set "SCRIPT=%~dp0build_telink.sh"
set "SCRIPT=%SCRIPT:\=/%"
set "WSLSH="
for /f "usebackq delims=" %%i in (`wsl -d Ubuntu-24.04 -u root wslpath -u "%SCRIPT%" 2^>nul`) do set "WSLSH=%%i"
if not defined WSLSH set "WSLSH=%SCRIPT%"
wsl -d Ubuntu-24.04 -u root -e bash "%WSLSH%" %*
if %errorlevel%==0 goto ok
echo.
echo [BUILD FAILED]
goto end
:ok
echo.
echo [BUILD SUCCESS]
:end
echo.
pause
