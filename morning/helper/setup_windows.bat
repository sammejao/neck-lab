@echo off
rem Morning Check-in helper: installs into %LOCALAPPDATA%\MorningCheckin and starts with Windows.
setlocal
set DEST=%LOCALAPPDATA%\MorningCheckin
set PY=
where py >nul 2>nul && set PY=py -3
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY (
  echo Python is needed. Installing it now ^(about a minute^)...
  winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
  if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
if not defined PY (
  echo Couldn't install Python by itself. Get it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then run this again.
  pause
  exit /b 1
)
echo Stopping the helper if it is running...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name like 'python%%'\" | Where-Object { $_.CommandLine -like '*checkin_helper.py*' } | ForEach-Object { Invoke-CimMethod -InputObject $_ -MethodName Terminate | Out-Null }"
timeout /t 2 /nobreak >nul
if not exist "%DEST%" mkdir "%DEST%"
copy /Y "%~dp0*.py" "%DEST%\" >nul
copy /Y "%~dp0*.bat" "%DEST%\" >nul
copy /Y "%~dp0requirements.txt" "%DEST%\" >nul
echo Setting up...
%PY% -m venv "%DEST%\venv" || goto :fail
"%DEST%\venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
"%DEST%\venv\Scripts\python.exe" -m pip install --quiet -r "%DEST%\requirements.txt" || goto :fail
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\Morning Check-in helper.lnk');$s.TargetPath='%DEST%\venv\Scripts\pythonw.exe';$s.Arguments='\"%DEST%\checkin_helper.py\"';$s.WorkingDirectory='%DEST%';$s.Save()"
start "" "%DEST%\venv\Scripts\pythonw.exe" "%DEST%\checkin_helper.py"
echo.
echo Done. The green sun icon is in the system tray (click the ^ arrow near the clock if you don't see it).
echo It starts by itself when you log in and updates itself.
pause
exit /b 0
:fail
echo Setup failed. Take a photo of this window and send it to Samuel.
pause
exit /b 1
