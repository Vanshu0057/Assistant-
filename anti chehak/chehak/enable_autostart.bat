@echo off
set "BASE_DIR=%~dp0"
set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "TARGET=%BASE_DIR%start_chehak_silent.vbs"
set "SHORTCUT=%STARTUP_DIR%\ChehakVoiceAssistant.lnk"

powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%SHORTCUT%'); $s.TargetPath = '%TARGET%'; $s.WorkingDirectory = '%BASE_DIR%'; $s.Description = 'Chehak Voice Assistant'; $s.Save()"
echo.
echo Chehak auto-start enabled!
echo Shortcut created at: %SHORTCUT%
echo Chehak will now start automatically whenever you log into Windows.
echo Dashboard will always be available at http://127.0.0.1:8765
pause
