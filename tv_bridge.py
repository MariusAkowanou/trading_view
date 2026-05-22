"""
=============================================================
  TV BRIDGE — Interface avec TradingView via le MCP repo
=============================================================
  Prérequis : repo tradingview-mcp cloné + TradingView Desktop
              lancé avec --remote-debugging-port=9222

  Ce module utilise les commandes CLI 'tv' du repo MCP.
  Si TradingView n'est pas connecté → retourne None (l'app
  utilise alors les données démo de analyzer.py).
"""

import subprocess, json, os, socket
from analyzer import Candle

# Chemin vers le repo MCP (à adapter)
TV_MCP_DIR = os.environ.get(
    "TV_MCP_DIR",
    os.path.join(os.path.expanduser("~"), "tradingview-mcp")
)
TV_CDP_HOST = os.environ.get("TV_CDP_HOST", "localhost")
TV_CDP_PORT = int(os.environ.get("TV_CDP_PORT", 9222))

# ─────────────────────────────────────────────
#  VÉRIFICATION DE CONNEXION
# ─────────────────────────────────────────────

class TVBridge:

    def is_connected(self):
        """Vérifie si TradingView Desktop est bien lancé avec le port CDP."""
        try:
            sock = socket.create_connection((TV_CDP_HOST, TV_CDP_PORT), timeout=2)
            sock.close()
            return True
        except (socket.timeout, ConnectionRefusedError, OSError):
            return False

    def _run_tv(self, *args, timeout=10):
        """Exécute une commande CLI 'tv' et retourne la sortie JSON."""
        if not self.is_connected():
            return None

        cli_path = os.path.join(TV_MCP_DIR, "src", "cli", "index.js")
        if not os.path.exists(cli_path):
            return None

        try:
            result = subprocess.run(
                ["node", cli_path, *args],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=TV_MCP_DIR
            )
            if result.returncode == 0 and result.stdout.strip():
                return json.loads(result.stdout)
            return None
        except (subprocess.TimeoutExpired, json.JSONDecodeError, FileNotFoundError):
            return None

    # ─────────────────────────────────────────
    #  DONNÉES DE CHART
    # ─────────────────────────────────────────

    def get_quote(self, pair=None):
        """Récupère le prix actuel (bid/ask/last) depuis TradingView."""
        return self._run_tv("quote")

    def get_ohlcv(self, pair=None, timeframe="H1", bars=100):
        """
        Récupère les bougies OHLCV depuis TradingView.
        Retourne une liste de Candle ou None si non connecté.
        """
        if pair:
            # Changer le symbole si nécessaire
            self._run_tv("symbol", pair)

        tf_map = {
            "M1": "1", "M5": "5", "M15": "15", "M30": "30",
            "H1": "60", "H4": "240", "D1": "D", "W1": "W"
        }
        tv_tf = tf_map.get(timeframe, "60")
        self._run_tv("timeframe", tv_tf)

        raw = self._run_tv("ohlcv")
        if not raw or not isinstance(raw, list):
            return None

        candles = []
        for bar in raw[-bars:]:
            try:
                c = Candle(
                    open_=float(bar.get("open",  bar.get("o", 0))),
                    high =float(bar.get("high",  bar.get("h", 0))),
                    low  =float(bar.get("low",   bar.get("l", 0))),
                    close=float(bar.get("close", bar.get("c", 0))),
                    volume=int(bar.get("volume", bar.get("v", 1000))),
                    timestamp=bar.get("time", bar.get("t", "")),
                )
                if c.high > 0 and c.low > 0:
                    candles.append(c)
            except (TypeError, ValueError):
                continue

        return candles if candles else None

    def get_pine_levels(self, study_filter=None):
        """Récupère les niveaux Pine Script (support/résistance dessinés)."""
        args = ["data", "lines"]
        if study_filter:
            args += ["--filter", study_filter]
        return self._run_tv(*args)

    def get_chart_state(self):
        """État général du chart : symbole, timeframe, indicateurs actifs."""
        return self._run_tv("state")

    def inject_pine_script(self, pine_code):
        """
        Injecte un script Pine Script dans TradingView.
        Utilisé pour dessiner les S/R et patterns directement sur le chart.
        """
        # Écrire le script dans un fichier temporaire
        tmp_path = os.path.join(TV_MCP_DIR, "_claude_temp.pine")
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(pine_code)
            result = self._run_tv("pine", "set", tmp_path, timeout=15)
            if result:
                self._run_tv("pine", "compile", timeout=20)
            return result is not None
        except Exception:
            return False
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def draw_support_resistance(self, levels):
        """
        Dessine les niveaux S/R directement sur le chart TradingView.
        levels : liste de {"price": float, "type": "SUPPORT"/"RESISTANCE"}
        """
        if not levels or not self.is_connected():
            return False

        drawn = 0
        for lv in levels[:5]:  # Maximum 5 niveaux pour ne pas surcharger
            color = "#26a69a" if lv["type"] == "SUPPORT" else "#ef5350"
            args  = ["draw", "shape", "horizontal_line",
                     "--price", str(lv["price"]),
                     "--color", color,
                     "--text", f"{lv['type']} ({lv['touches']}x)"]
            result = self._run_tv(*args, timeout=5)
            if result:
                drawn += 1

        return drawn > 0

    def take_screenshot(self):
        """Capture le chart TradingView."""
        return self._run_tv("screenshot", "-r", "chart")

    def get_connection_status(self):
        connected = self.is_connected()
        state     = self.get_chart_state() if connected else None
        return {
            "connected" : connected,
            "cdp_port"  : TV_CDP_PORT,
            "mcp_dir"   : TV_MCP_DIR,
            "mcp_exists": os.path.exists(TV_MCP_DIR),
            "symbol"    : state.get("symbol") if state else None,
            "timeframe" : state.get("timeframe") if state else None,
        }
