@echo off
set "SHORTCUT=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\ChehakVoiceAssistant.lnk"
if exist "%SHORTCUT%" (
    del "%SHORTCUT%"
    echo Chehak auto-start disabled and Startup shortcut removed.
) else (
    echo Chehak auto-start shortcut was not found.
)
pause
