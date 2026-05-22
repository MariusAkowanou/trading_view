@echo off
REM ============================================================
REM  Lance TradingView via Edge/Chrome avec port CDP 9222
REM ============================================================
REM  Utilise le navigateur (Edge ou Chrome) car TradingView
REM  Desktop (Store) ne supporte pas les flags de debug.
REM ============================================================

set TV_URL=https://www.tradingview.com/chart/
set CDP_PORT=9222
set DEBUG_PROFILE=C:\tv-debug-profile

REM ── Essayer Microsoft Edge ────────────────────────────────────
set EDGE=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe
if exist "%EDGE%" goto :launch_edge

set EDGE=C:\Program Files\Microsoft\Edge\Application\msedge.exe
if exist "%EDGE%" goto :launch_edge

REM ── Essayer Google Chrome ─────────────────────────────────────
set CHROME=C:\Program Files\Google\Chrome\Application\chrome.exe
if exist "%CHROME%" goto :launch_chrome

set CHROME=C:\Program Files (x86)\Google\Chrome\Application\chrome.exe
if exist "%CHROME%" goto :launch_chrome

echo [ERREUR] Ni Edge ni Chrome trouves sur ce systeme.
echo Installe Google Chrome depuis https://www.google.com/chrome/
pause
exit /b 1

:launch_edge
echo [OK] Microsoft Edge trouve : %EDGE%
echo [OK] Lancement de TradingView avec --remote-debugging-port=%CDP_PORT% ...
start "" "%EDGE%" --remote-debugging-port=%CDP_PORT% --user-data-dir="%DEBUG_PROFILE%" --no-first-run "%TV_URL%"
goto :check_port

:launch_chrome
echo [OK] Google Chrome trouve : %CHROME%
echo [OK] Lancement de TradingView avec --remote-debugging-port=%CDP_PORT% ...
start "" "%CHROME%" --remote-debugging-port=%CDP_PORT% --user-data-dir="%DEBUG_PROFILE%" --no-first-run "%TV_URL%"
goto :check_port

:check_port
echo.
echo [ATTENTE] Demarrage du navigateur...
timeout /t 4 /nobreak >nul

powershell -Command "try { $c = New-Object System.Net.Sockets.TcpClient('127.0.0.1', %CDP_PORT%); $c.Close(); Write-Host '[OK] Port %CDP_PORT% ouvert — TradingView connecte !' } catch { Write-Host '[INFO] Port pas encore ouvert. Attends 5 secondes puis relance test_connection.py' }"

echo.
echo ============================================================
echo  1. Connecte-toi a TradingView dans la fenetre qui s'ouvre
echo  2. Ouvre un graphique (EURUSD H1 par exemple)
echo  3. Reviens ici et lance le dashboard :
echo.
echo     docker compose up --build
echo     OU
echo     python app.py
echo.
echo  4. Teste la connexion :
echo     python test_connection.py
echo ============================================================
echo.
pause
