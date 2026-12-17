@echo off
rem Morning Check-in helper: downloads the newest version and reinstalls it. Your settings stay.
setlocal
set TMPD=%TEMP%\checkin-update
echo Downloading the newest helper...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $d='%TMPD%'; if(Test-Path $d){Remove-Item $d -Recurse -Force}; New-Item -ItemType Directory $d | Out-Null; Invoke-WebRequest -UseBasicParsing 'https://codeload.github.com/sammejao/neck-lab/zip/refs/heads/main' -OutFile \"$d\repo.zip\"; Expand-Archive \"$d\repo.zip\" $d -Force" || goto :fail
call "%TMPD%\neck-lab-main\morning\helper\setup_windows.bat"
exit /b 0
:fail
echo Download failed. Check the internet connection and try again.
pause
exit /b 1
