@echo off
echo.
echo  ============================================
echo   FOREX AI DASHBOARD — Installation Windows
echo  ============================================
echo.

REM Vérifier Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERREUR] Python n'est pas installe.
    echo Telecharge-le sur https://www.python.org/downloads/
    echo Coche "Add Python to PATH" pendant l'installation.
    pause
    exit /b 1
)

REM Vérifier Node.js (pour TradingView MCP)
node --version >nul 2>&1
if errorlevel 1 (
    echo [ATTENTION] Node.js non trouve. Le MCP TradingView ne fonctionnera pas.
    echo Telecharge-le sur https://nodejs.org/ si tu veux la connexion live.
    echo.
) else (
    echo [OK] Node.js detecte
)

REM Installer Flask
echo.
echo [1/3] Installation de Flask...
pip install flask --quiet
if errorlevel 1 (
    echo [ERREUR] Impossible d'installer Flask.
    pause
    exit /b 1
)
echo [OK] Flask installe

REM (Optionnel) Cloner le repo TradingView MCP
echo.
set /p clone_mcp="[2/3] Veux-tu cloner le repo TradingView MCP ? (o/n) : "
if /i "%clone_mcp%"=="o" (
    where git >nul 2>&1
    if errorlevel 1 (
        echo [ERREUR] Git non trouve. Installe Git depuis https://git-scm.com/
    ) else (
        cd %USERPROFILE%
        if not exist tradingview-mcp (
            git clone https://github.com/tradesdontlie/tradingview-mcp.git
            cd tradingview-mcp
            npm install
            echo [OK] TradingView MCP clone et installe
        ) else (
            echo [OK] tradingview-mcp deja present
        )
        cd %~dp0
        setx TV_MCP_DIR "%USERPROFILE%\tradingview-mcp"
        echo [OK] Variable TV_MCP_DIR configuree
    )
)

echo.
echo [3/3] Demarrage du Dashboard...
echo.
echo  ============================================
echo   Dashboard disponible sur http://localhost:5000
echo   Appuie sur CTRL+C pour arreter
echo  ============================================
echo.
python app.py

pause
