"""
=====================================================
  TEST DE CONNEXION — TradingView Dashboard
=====================================================
  Lance ce script APRES avoir execute launch_tv_debug.bat
  et ouvert TradingView Desktop.

  Usage (Windows, hors Docker) :
      python test_connection.py

  Usage (dans Docker) :
      docker compose exec dashboard python test_connection.py
=====================================================
"""

import sys
import os
import socket
import json
import subprocess

# ── Config ──────────────────────────────────────────────────────────────────
CDP_HOST = os.environ.get("TV_CDP_HOST", "localhost")
CDP_PORT = int(os.environ.get("TV_CDP_PORT", 9222))
MCP_DIR  = os.environ.get("TV_MCP_DIR", os.path.join(os.path.expanduser("~"), "tradingview-mcp"))
CLI_PATH = os.path.join(MCP_DIR, "src", "cli", "index.js")

OK   = "\033[92m[OK]\033[0m"
ERR  = "\033[91m[ERREUR]\033[0m"
WARN = "\033[93m[AVERT]\033[0m"
INFO = "\033[94m[INFO]\033[0m"

def sep(title=""):
    print("\n" + "─" * 60)
    if title:
        print(f"  {title}")
        print("─" * 60)

# ── ETAPE 1 : Port CDP ──────────────────────────────────────────────────────
sep("ETAPE 1 — Port CDP (TradingView Desktop)")
print(f"  Hôte  : {CDP_HOST}")
print(f"  Port  : {CDP_PORT}")

try:
    sock = socket.create_connection((CDP_HOST, CDP_PORT), timeout=3)
    sock.close()
    print(f"  {OK} Port {CDP_PORT} accessible — TradingView est connecté !")
    tv_connected = True
except Exception as e:
    print(f"  {ERR} Impossible de joindre {CDP_HOST}:{CDP_PORT} → {e}")
    print(f"\n  Solution :")
    print(f"    1. Lance launch_tv_debug.bat (ou execute :")
    print(f"       TradingView.exe --remote-debugging-port=9222)")
    print(f"    2. Si tu es dans Docker, assure-toi que docker-compose.yml")
    print(f"       contient  extra_hosts: ['host.docker.internal:host-gateway']")
    tv_connected = False

# ── ETAPE 2 : Repo MCP ──────────────────────────────────────────────────────
sep("ETAPE 2 — Repo tradingview-mcp")
print(f"  TV_MCP_DIR : {MCP_DIR}")
print(f"  CLI path   : {CLI_PATH}")

if os.path.isdir(MCP_DIR):
    print(f"  {OK} Dossier MCP trouvé")
else:
    print(f"  {ERR} Dossier MCP introuvable !")
    print(f"\n  Solution :")
    print(f"    git clone https://github.com/tradesdontlie/tradingview-mcp.git")
    print(f"    cd tradingview-mcp && npm install")

if os.path.isfile(CLI_PATH):
    print(f"  {OK} CLI index.js trouvé")
else:
    print(f"  {ERR} CLI introuvable : {CLI_PATH}")
    print(f"    → cd {MCP_DIR} && npm install")

# ── ETAPE 3 : Node.js disponible ────────────────────────────────────────────
sep("ETAPE 3 — Node.js")
try:
    r = subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=5)
    version = r.stdout.strip()
    print(f"  {OK} Node.js {version} disponible")
    node_ok = True
except FileNotFoundError:
    print(f"  {ERR} Node.js introuvable dans le PATH")
    print(f"    → Installe Node.js depuis https://nodejs.org (v20 recommandé)")
    node_ok = False

# ── ETAPE 4 : Commande CLI tv ────────────────────────────────────────────────
sep("ETAPE 4 — Test CLI tv (état du chart)")
if tv_connected and node_ok and os.path.isfile(CLI_PATH):
    try:
        result = subprocess.run(
            ["node", CLI_PATH, "state"],
            capture_output=True, text=True, timeout=10, cwd=MCP_DIR
        )
        if result.returncode == 0 and result.stdout.strip():
            try:
                state = json.loads(result.stdout)
                print(f"  {OK} CLI opérationnelle !")
                print(f"  Symbole    : {state.get('symbol', 'inconnu')}")
                print(f"  Timeframe  : {state.get('timeframe', 'inconnu')}")
            except json.JSONDecodeError:
                print(f"  {WARN} CLI répond mais sortie non-JSON : {result.stdout[:200]}")
        else:
            print(f"  {ERR} CLI a échoué (code {result.returncode})")
            if result.stderr:
                print(f"  stderr : {result.stderr[:300]}")
    except subprocess.TimeoutExpired:
        print(f"  {ERR} Timeout — TradingView ne répond pas assez vite")
    except Exception as e:
        print(f"  {ERR} Exception : {e}")
else:
    print(f"  {WARN} Skippé (prérequis non satisfaits)")

# ── ETAPE 5 : Données OHLCV ─────────────────────────────────────────────────
sep("ETAPE 5 — Récupération des bougies OHLCV")
if tv_connected and node_ok and os.path.isfile(CLI_PATH):
    try:
        # Changer en H1
        subprocess.run(["node", CLI_PATH, "timeframe", "60"],
                       capture_output=True, text=True, timeout=8, cwd=MCP_DIR)
        result = subprocess.run(
            ["node", CLI_PATH, "ohlcv"],
            capture_output=True, text=True, timeout=10, cwd=MCP_DIR
        )
        if result.returncode == 0 and result.stdout.strip():
            try:
                bars = json.loads(result.stdout)
                if isinstance(bars, list) and len(bars) > 0:
                    last = bars[-1]
                    print(f"  {OK} {len(bars)} bougies reçues !")
                    print(f"  Dernière bougie :")
                    print(f"    O={last.get('open', last.get('o','?'))}  "
                          f"H={last.get('high', last.get('h','?'))}  "
                          f"L={last.get('low', last.get('l','?'))}  "
                          f"C={last.get('close', last.get('c','?'))}")
                else:
                    print(f"  {WARN} Réponse vide ou format inattendu : {result.stdout[:200]}")
            except json.JSONDecodeError:
                print(f"  {WARN} Sortie non-JSON : {result.stdout[:200]}")
        else:
            print(f"  {ERR} ohlcv a échoué (code {result.returncode})")
            if result.stderr:
                print(f"  stderr : {result.stderr[:300]}")
    except subprocess.TimeoutExpired:
        print(f"  {ERR} Timeout sur ohlcv")
    except Exception as e:
        print(f"  {ERR} Exception : {e}")
else:
    print(f"  {WARN} Skippé")

# ── ETAPE 6 : Test du bridge Python ─────────────────────────────────────────
sep("ETAPE 6 — Test TVBridge Python (tv_bridge.py)")
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from tv_bridge import TVBridge
    bridge = TVBridge()
    connected = bridge.is_connected()
    if connected:
        print(f"  {OK} bridge.is_connected() = True")
        status = bridge.get_connection_status()
        print(f"  Symbole    : {status.get('symbol', 'inconnu')}")
        print(f"  Timeframe  : {status.get('timeframe', 'inconnu')}")
        print(f"  MCP existe : {status.get('mcp_exists')}")

        candles = bridge.get_ohlcv(timeframe="H1", bars=20)
        if candles:
            print(f"  {OK} {len(candles)} bougies via bridge !")
            print(f"  Dernière : close={candles[-1].close}")
        else:
            print(f"  {WARN} get_ohlcv() → None (TradingView connecté mais ohlcv échoue ?)")
    else:
        print(f"  {WARN} bridge.is_connected() = False → mode démo actif")
except Exception as e:
    print(f"  {ERR} Impossible d'importer tv_bridge : {e}")

# ── RESUME ───────────────────────────────────────────────────────────────────
sep("RÉSUMÉ")
if tv_connected:
    print(f"  {OK} TradingView Desktop → CONNECTÉ sur port {CDP_PORT}")
    print(f"  Le dashboard lira les données en TEMPS RÉEL.")
    print(f"\n  Lance maintenant :")
    print(f"    docker compose up --build     (avec Docker)")
    print(f"    — OU —")
    print(f"    python app.py                 (sans Docker)")
    print(f"\n  Puis ouvre http://localhost:5000")
else:
    print(f"  {WARN} TradingView NON connecté → mode DÉMO actif")
    print(f"  Le dashboard fonctionnera avec des données simulées.")
    print(f"  Pour la connexion live, suis les étapes ci-dessus.")

print()
