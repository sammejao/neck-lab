@echo off
rem Neck Lab desk helper: downloads the newest version from GitHub and installs it.
rem Double-click it. Your settings and logs in %USERPROFILE%\.neck-lab stay as they are.
setlocal
set TMPD=%TEMP%\necklab-update
echo Downloading the newest desk helper...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $d='%TMPD%'; if(Test-Path $d){Remove-Item $d -Recurse -Force}; New-Item -ItemType Directory $d | Out-Null; Invoke-WebRequest -UseBasicParsing 'https://codeload.github.com/sammejao/neck-lab/zip/refs/heads/main' -OutFile \"$d\neck-lab.zip\"; Expand-Archive \"$d\neck-lab.zip\" $d -Force" || goto :fail
call "%TMPD%\neck-lab-main\desk\setup_windows.bat"
exit /b 0
:fail
echo Download failed. Check the internet connection, or send the text above to Claude.
pause
exit /b 1
