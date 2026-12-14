@echo off
rem Neck Lab desk helper: installs into %LOCALAPPDATA%\NeckLabDesk and starts with Windows.
setlocal
set DEST=%LOCALAPPDATA%\NeckLabDesk
where py >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Get it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then run this again.
  pause
  exit /b 1
)
echo Stopping the helper if it is running...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name like 'python%%'\" | Where-Object { $_.CommandLine -like '*neck_lab_desk.py*' } | ForEach-Object { Invoke-CimMethod -InputObject $_ -MethodName Terminate | Out-Null }"
timeout /t 2 /nobreak >nul
if not exist "%DEST%" mkdir "%DEST%"
copy /Y "%~dp0*.py" "%DEST%\" >nul
copy /Y "%~dp0requirements.txt" "%DEST%\" >nul
echo Setting up (a few minutes the first time)...
py -3 -m venv "%DEST%\venv" || goto :fail
"%DEST%\venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
"%DEST%\venv\Scripts\python.exe" -m pip install --quiet -r "%DEST%\requirements.txt" || goto :fail
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\Neck Lab desk helper.lnk');$s.TargetPath='%DEST%\venv\Scripts\pythonw.exe';$s.Arguments='\"%DEST%\neck_lab_desk.py\"';$s.WorkingDirectory='%DEST%';$s.Save()"
start "" "%DEST%\venv\Scripts\pythonw.exe" "%DEST%\neck_lab_desk.py"
echo.
echo Done. The Neck Lab icon is in the system tray (click the ^ arrow near the clock if you don't see it).
echo It starts by itself when you log in.
pause
exit /b 0
:fail
echo Setup failed. Copy the text above and send it to Claude.
pause
exit /b 1
