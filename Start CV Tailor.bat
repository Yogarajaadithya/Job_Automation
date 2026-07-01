@echo off
title CV Tailor
cd /d "%~dp0"
echo ================================================================
echo    CV Tailor - starting your local server...
echo.
echo    A browser tab will open automatically in a few seconds.
echo    If it doesn't, open this address yourself:
echo        http://127.0.0.1:8000
echo.
echo    KEEP THIS WINDOW OPEN while you use the app.
echo    Close this window (or press Ctrl+C) to stop the server.
echo ================================================================
echo.
rem Open the browser ~5s later (gives the server time to start) without blocking
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 5; Start-Process 'http://127.0.0.1:8000'"
python server.py
echo.
echo The server has stopped.
pause
