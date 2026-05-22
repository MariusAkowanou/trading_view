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

    def __init__(self):
        """Patch automatique de connection.js pour fonctionner depuis Docker."""
        self._apply_docker_patch()

    def _apply_docker_patch(self):
        """
        Double patch de connection.js pour Docker :
        1. CDP_HOST/PORT : lire depuis env vars au lieu de 'localhost' hardcodé
        2. findChartTarget : utiliser CDP_TARGET_ID fourni par Python quand disponible,
           ce qui évite le Host-header mismatch de Chrome (Chrome refuse Host != localhost)
        Idempotent.
        """
        conn_path = os.path.join(TV_MCP_DIR, "src", "connection.js")
        if not os.path.isfile(conn_path):
            return

        try:
            with open(conn_path, "r", encoding="utf-8") as f:
                content = f.read()

            patched = content

            # ── Patch 1 : CDP_HOST/PORT ──────────────────────────────────────
            if "process.env.CDP_HOST" not in patched:
                patched = patched.replace(
                    "const CDP_HOST = 'localhost';",
                    "const CDP_HOST = process.env.CDP_HOST || process.env.TV_CDP_HOST || 'localhost';"
                ).replace(
                    "const CDP_PORT = 9222;",
                    "const CDP_PORT = parseInt(process.env.CDP_PORT || process.env.TV_CDP_PORT || '9222', 10);"
                )

            # ── Patch 2 : connect() → utiliser CDP_TARGET_ID si disponible ──
            # Python résout le target via http.client (Host header libre)
            # et passe l'ID à Node pour qu'il saute findChartTarget()
            if "_DOCKER_TARGET_PATCH_" not in patched:
                old_block = (
                    "      const target = await findChartTarget();\n"
                    "      if (!target) {\n"
                    "        throw new Error('No TradingView chart target found. Is TradingView open with a chart?');\n"
                    "      }\n"
                    "      targetInfo = target;"
                )
                new_block = (
                    "      // _DOCKER_TARGET_PATCH_ — target ID injected by Python (Host-header fix)\n"
                    "      let target;\n"
                    "      if (process.env.CDP_TARGET_ID) {\n"
                    "        target = { id: process.env.CDP_TARGET_ID };\n"
                    "        targetInfo = target;\n"
                    "      } else {\n"
                    "        target = await findChartTarget();\n"
                    "        if (!target) {\n"
                    "          throw new Error('No TradingView chart target found. Is TradingView open with a chart?');\n"
                    "        }\n"
                    "        targetInfo = target;\n"
                    "      }"
                )
                patched = patched.replace(old_block, new_block)

            if patched != content:
                with open(conn_path, "w", encoding="utf-8") as f:
                    f.write(patched)
                print(f"[TVBridge] Patches Docker appliqués à {conn_path} ✓")
            else:
                print("[TVBridge] connection.js déjà patché ✓")

        except Exception as e:
            print(f"[TVBridge] Patch échoué : {e}")

    def is_connected(self):
        """Vérifie si TradingView Desktop est bien lancé avec le port CDP."""
        try:
            sock = socket.create_connection((TV_CDP_HOST, TV_CDP_PORT), timeout=2)
            sock.close()
            return True
        except (socket.timeout, ConnectionRefusedError, OSError):
            return False

    def _get_cdp_target_id(self):
        """
        Découvre l'ID du tab TradingView via l'API CDP HTTP.
        Utilise http.client Python qui autorise un Host header personnalisé
        ('localhost'), contournant la vérification de sécurité de Chrome.
        """
        import http.client
        try:
            conn = http.client.HTTPConnection(TV_CDP_HOST, TV_CDP_PORT, timeout=5)
            conn.request("GET", "/json/list",
                         headers={"Host": f"localhost:{TV_CDP_PORT}"})
            resp = conn.getresponse()
            targets = json.loads(resp.read().decode())
            for t in targets:
                url = t.get("url", "")
                if t.get("type") == "page" and "tradingview" in url.lower():
                    print(f"[TVBridge] Tab TradingView trouvé : {url[:60]} (id={t['id'][:8]}…)")
                    return t.get("id")
        except Exception as e:
            print(f"[TVBridge] Découverte target CDP échouée : {e}")
        return None

    def _tv_env(self):
        """
        Variables d'environnement transmises au processus Node.js.
        Inclut CDP_TARGET_ID pour que Node.js saute findChartTarget()
        et évite le problème de Host header avec Chrome.
        """
        env = os.environ.copy()
        env.update({
            "CDP_HOST"               : TV_CDP_HOST,
            "CDP_PORT"               : str(TV_CDP_PORT),
            "TV_HOST"                : TV_CDP_HOST,
            "TV_PORT"                : str(TV_CDP_PORT),
            "CHROME_HOST"            : TV_CDP_HOST,
            "CHROME_PORT"            : str(TV_CDP_PORT),
            "TV_CDP_HOST"            : TV_CDP_HOST,
            "TV_CDP_PORT"            : str(TV_CDP_PORT),
            "REMOTE_DEBUGGING_HOST"  : TV_CDP_HOST,
            "REMOTE_DEBUGGING_PORT"  : str(TV_CDP_PORT),
        })
        # Clé principale : Python découvre le target, Node.js l'utilise directement
        target_id = self._get_cdp_target_id()
        if target_id:
            env["CDP_TARGET_ID"] = target_id
        return env

    def _run_tv(self, *args, timeout=25):
        """Exécute une commande CLI 'tv' et retourne la sortie JSON."""
        if not self.is_connected():
            return None

        cli_path = self._find_cli()
        if not cli_path:
            return None

        try:
            result = subprocess.run(
                ["node", cli_path, *args],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=TV_MCP_DIR,
                env=self._tv_env(),
            )
            if result.returncode == 0 and result.stdout.strip():
                return json.loads(result.stdout)
            return None
        except (subprocess.TimeoutExpired, json.JSONDecodeError, FileNotFoundError):
            return None

    def _run_tv_raw(self, *args, timeout=30):
        """Même chose que _run_tv mais retourne stdout/stderr bruts pour diagnostic."""
        cli_path = self._find_cli() or os.path.join(TV_MCP_DIR, "src", "cli", "index.js")
        try:
            result = subprocess.run(
                ["node", cli_path, *args],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=TV_MCP_DIR,
                env=self._tv_env(),
            )
            return {
                "returncode": result.returncode,
                "stdout"    : result.stdout[:2000],
                "stderr"    : result.stderr[:2000],
            }
        except subprocess.TimeoutExpired:
            return {"returncode": -1, "stdout": "", "stderr": "TIMEOUT (30s)"}
        except FileNotFoundError as e:
            return {"returncode": -2, "stdout": "", "stderr": str(e)}
        except Exception as e:
            return {"returncode": -3, "stdout": "", "stderr": str(e)}

    def _find_cli(self):
        """
        Cherche le fichier CLI du repo tradingview-mcp dans plusieurs emplacements
        possibles (le chemin varie selon la version / méthode d'installation).
        Retourne le chemin trouvé ou None.
        """
        candidates = [
            os.path.join(TV_MCP_DIR, "src", "cli", "index.js"),
            os.path.join(TV_MCP_DIR, "dist", "cli", "index.js"),
            os.path.join(TV_MCP_DIR, "dist", "index.js"),
            os.path.join(TV_MCP_DIR, "build", "index.js"),
            os.path.join(TV_MCP_DIR, "cli", "index.js"),
            os.path.join(TV_MCP_DIR, "index.js"),
        ]
        for p in candidates:
            if os.path.isfile(p):
                return p
        return None

    def diagnose(self):
        """
        Retourne un rapport complet de diagnostic de la connexion TradingView/MCP.
        Utilisé par /api/debug/tv pour identifier les problèmes.
        """
        import shutil

        cli_path = os.path.join(TV_MCP_DIR, "src", "cli", "index.js")

        # 1. État du port CDP
        connected = self.is_connected()
        cdp_target_id = self._get_cdp_target_id() if connected else None

        # 2. Node.js disponible ?
        node_path = shutil.which("node")
        node_version = ""
        if node_path:
            try:
                r = subprocess.run(["node", "--version"], capture_output=True,
                                   text=True, timeout=5)
                node_version = r.stdout.strip()
            except Exception:
                pass

        # 3. Repo MCP — lister les fichiers et sous-dossiers
        mcp_exists = os.path.isdir(TV_MCP_DIR)
        mcp_contents = []
        if mcp_exists:
            try:
                for entry in sorted(os.listdir(TV_MCP_DIR)):
                    full = os.path.join(TV_MCP_DIR, entry)
                    if os.path.isdir(full):
                        try:
                            sub = sorted(os.listdir(full))[:10]
                            mcp_contents.append(f"{entry}/ → {sub}")
                        except Exception:
                            mcp_contents.append(f"{entry}/")
                    else:
                        mcp_contents.append(entry)
            except Exception as e:
                mcp_contents = [str(e)]

        # 4. Chercher le CLI dans plusieurs emplacements
        cli_found = self._find_cli()
        cli_exists = cli_found is not None

        # 5. Commandes MCP (state + ohlcv)
        state_raw = None
        ohlcv_raw = None
        if connected and cli_found:
            state_raw = self._run_tv_raw("state")
            ohlcv_raw = self._run_tv_raw("ohlcv")

        # 6. Lire le source de connection.js pour vérifier le patch
        conn_src = "(not found)"
        cli_src  = "(not found)"
        for fname, varname in [("src/connection.js", "conn_src"), ("src/cli/index.js", "cli_src")]:
            fpath = os.path.join(TV_MCP_DIR, fname)
            if os.path.isfile(fpath):
                try:
                    with open(fpath, encoding="utf-8") as f:
                        raw = f.read(3000)
                    if varname == "conn_src":
                        conn_src = raw
                    else:
                        cli_src = raw
                except Exception as e:
                    if varname == "conn_src":
                        conn_src = f"READ ERROR: {e}"
                    else:
                        cli_src = f"READ ERROR: {e}"

        # Vérifier si le patch CDP est appliqué
        patch_applied = "process.env.CDP_HOST" in conn_src if conn_src != "(not found)" else False

        # 7. Construire le message d'action
        if not connected:
            action = "Vérifie que TradingView est ouvert dans Edge/Chrome avec --remote-debugging-port=9222 (lance launch_tv_debug.bat)"
        elif not mcp_exists:
            action = f"Dossier MCP introuvable : clone le repo → git clone https://github.com/tradesdontlie/tradingview-mcp {TV_MCP_DIR}"
        elif not cli_found:
            action = f"CLI introuvable dans {TV_MCP_DIR}. Exécute sur Windows : cd C:\\Users\\HP\\tradingview-mcp && npm install"
        elif state_raw and state_raw["returncode"] != 0:
            action = f"CLI trouvée mais erreur : {state_raw['stderr'][:300]}"
        else:
            action = "Tout OK — la connexion live devrait fonctionner !"

        return {
            "cdp_host"         : TV_CDP_HOST,
            "cdp_port"         : TV_CDP_PORT,
            "connected"        : connected,
            "cdp_target_id"    : cdp_target_id,
            "node_path"        : node_path,
            "node_version"     : node_version,
            "mcp_dir"          : TV_MCP_DIR,
            "mcp_exists"       : mcp_exists,
            "mcp_contents"     : mcp_contents,
            "cli_found"        : cli_found,
            "cli_exists"       : cli_exists,
            "patch_applied"    : patch_applied,
            "connection_js_head": conn_src[:600] if conn_src != "(not found)" else conn_src,
            "state_cmd"        : state_raw,
            "ohlcv_cmd"        : ohlcv_raw,
            "action"           : action,
        }

    # ─────────────────────────────────────────
    #  DONNÉES DE CHART
    # ─────────────────────────────────────────

    def get_quote(self, pair=None):
        """Récupère le prix actuel (bid/ask/last) depuis TradingView."""
        return self._run_tv("quote")

    def get_ohlcv(self, pair=None, timeframe="H1", bars=300):
        """
        Récupère les bougies OHLCV depuis TradingView.
        Retourne une liste de Candle ou None si non connecté.
        Inclut un retry automatique si le chart est encore en chargement.
        """
        if pair:
            self._run_tv("symbol", pair)

        tf_map = {
            "M1": "1", "M5": "5", "M15": "15", "M30": "30",
            "H1": "60", "H4": "240", "D1": "D", "W1": "W"
        }
        tv_tf = tf_map.get(timeframe, "60")
        self._run_tv("timeframe", tv_tf)

        # Retry jusqu'à 3 fois si le chart est en chargement
        import time as _time
        raw = None
        for attempt in range(3):
            raw = self._run_tv("ohlcv", timeout=25)
            if raw:
                break
            if attempt < 2:
                _time.sleep(3)

        if not raw:
            return None

        # Deux formats possibles selon la version du MCP :
        #   v1 : liste brute  [{"open":…}, …]
        #   v2 : objet        {"success": true, "bars": […], …}
        if isinstance(raw, dict):
            if not raw.get("success"):
                return None
            bar_list = raw.get("bars") or raw.get("data") or []
        elif isinstance(raw, list):
            bar_list = raw
        else:
            return None

        if not bar_list:
            return None

        candles = []
        for bar in bar_list[-bars:]:
            try:
                # Convertir le timestamp Unix en ISO si nécessaire
                ts = bar.get("time", bar.get("t", ""))
                if isinstance(ts, (int, float)) and ts > 0:
                    from datetime import datetime as _dt
                    ts = _dt.utcfromtimestamp(ts).isoformat()

                c = Candle(
                    open_ =float(bar.get("open",   bar.get("o", 0))),
                    high  =float(bar.get("high",   bar.get("h", 0))),
                    low   =float(bar.get("low",    bar.get("l", 0))),
                    close =float(bar.get("close",  bar.get("c", 0))),
                    volume=int(  bar.get("volume", bar.get("v", 1000))),
                    timestamp=ts,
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

    # ─────────────────────────────────────────
    #  GÉNÉRATION PINE SCRIPT + DESSIN PATTERNS
    # ─────────────────────────────────────────

    def generate_pine_script(self, signals, sr_levels=None, pair="EURUSD", timeframe="H1"):
        """
        Génère un Pine Script v5 qui dessine tous les patterns détectés
        directement sur le graphique TradingView.
        """
        pip = 0.01 if "JPY" in pair else 0.0001
        I = "    "  # indentation (bloc barstate.islast)

        lines = [
            "//@version=5",
            f'indicator("🤖 Claude AI — {pair} {timeframe}", overlay=true, '
            'max_lines_count=500, max_labels_count=500, max_boxes_count=100)',
            "",
            "if barstate.islast",
            "",
        ]

        # ── Support / Résistance ─────────────────────────────────────
        if sr_levels:
            lines.append(f"{I}// ══════════════════════════════════════")
            lines.append(f"{I}//  SUPPORT / RÉSISTANCE")
            lines.append(f"{I}// ══════════════════════════════════════")
            for lvl in sr_levels[:8]:
                p   = lvl["price"]
                t   = lvl["type"]
                nb  = lvl["touches"]
                is_r = (t == "RESISTANCE")
                # Couleurs RGB
                lc   = "color.rgb(239,83,80)"   if is_r else "color.rgb(38,166,154)"
                lc80 = "color.rgb(239,83,80,80)" if is_r else "color.rgb(38,166,154,80)"
                pfx  = "R" if is_r else "S"
                lbl  = f"  {pfx} {p} ({nb}x)  "
                lines.append(
                    f"{I}line.new(bar_index - 300, {p}, bar_index, {p}, "
                    f"color={lc80}, width=2, style=line.style_dashed, extend=extend.right)"
                )
                lines.append(
                    f'{I}label.new(bar_index, {p}, "{lbl}", '
                    f"style=label.style_label_left, color={lc}, "
                    f"textcolor=color.white, size=size.tiny)"
                )
            lines.append("")

        # ── Patterns ─────────────────────────────────────────────────
        top = sorted(signals, key=lambda x: x["confidence"], reverse=True)[:5]

        for s in top:
            pattern  = s["pattern"]
            direction= s["direction"]
            entry    = s["entry"]
            sl       = s["sl"]
            tp1      = s["tp1"]
            tp2      = s.get("tp2", tp1)
            conf     = s["confidence"]
            coords   = s.get("coords", {})
            is_long  = (direction == "LONG")
            arrow    = "▲" if is_long else "▼"
            main_col = "color.rgb(27,94,32)"   if is_long else "color.rgb(183,28,28)"
            box_col  = "color.rgb(76,175,80,80)" if is_long else "color.rgb(244,67,54,80)"
            lbl_sty  = "label.style_label_up"  if is_long else "label.style_label_down"

            lines.append(f"{I}// ─── {pattern} ({conf}%) ───")

            # ── Double Top ────────────────────────────────────────────
            if "DOUBLE TOP" in pattern:
                pk1 = coords.get("peak1", sl)
                pk2 = coords.get("peak2", sl)
                pk  = max(pk1, pk2)
                nk  = coords.get("neckline", entry)
                p1b = coords.get("peak1_bars_back", 120)
                p2b = coords.get("peak2_bars_back", 60)
                mid = (p1b + p2b) // 2
                txt = (f"🔴 DOUBLE TOP\\n"
                       f"Conf: {conf}%\\n"
                       f"Sommet 1 : {pk1}\\n"
                       f"Sommet 2 : {pk2}\\n"
                       f"Neckline  : {nk}\\n\\n"
                       f"{arrow} SHORT @ {entry}\\n"
                       f"SL  : {sl}\\n"
                       f"TP1 : {tp1}  (R:R 1:2 ✓)")
                # Ligne des sommets
                lines.append(
                    f"{I}line.new(bar_index - {p1b}, {pk}, bar_index - {p2b}, {pk}, "
                    f"color=color.rgb(211,47,47), width=3)"
                )
                # Neckline
                lines.append(
                    f"{I}line.new(bar_index - {p1b}, {nk}, bar_index, {nk}, "
                    f"color=color.rgb(255,112,67), width=2, style=line.style_dotted)"
                )
                # Zone colorée entre sommet et neckline
                lines.append(
                    f"{I}box.new(bar_index - {p1b}, {pk + pip}, bar_index - {p2b}, {nk - pip}, "
                    f"bgcolor=color.rgb(244,67,54,85), border_color=color.rgb(211,47,47), border_width=1)"
                )
                # Label centré sur le pattern
                lines.append(
                    f'{I}label.new(bar_index - {mid}, {pk + pip * 8}, "{txt}", '
                    f"style=label.style_label_down, color=color.rgb(183,28,28), "
                    f"textcolor=color.white, size=size.normal)"
                )
                # Marqueurs sur les deux sommets
                lines.append(
                    f'{I}label.new(bar_index - {p1b}, {pk1 + pip * 3}, "S1", '
                    f"style=label.style_label_down, color=color.rgb(183,28,28), "
                    f"textcolor=color.white, size=size.tiny)"
                )
                lines.append(
                    f'{I}label.new(bar_index - {p2b}, {pk2 + pip * 3}, "S2", '
                    f"style=label.style_label_down, color=color.rgb(183,28,28), "
                    f"textcolor=color.white, size=size.tiny)"
                )

            # ── Double Bottom ─────────────────────────────────────────
            elif "DOUBLE BOTTOM" in pattern:
                tr1 = coords.get("trough1", sl)
                tr2 = coords.get("trough2", sl)
                tr  = min(tr1, tr2)
                nk  = coords.get("neckline", entry)
                t1b = coords.get("trough1_bars_back", 120)
                t2b = coords.get("trough2_bars_back", 60)
                mid = (t1b + t2b) // 2
                txt = (f"🟢 DOUBLE BOTTOM\\n"
                       f"Conf: {conf}%\\n"
                       f"Creux 1  : {tr1}\\n"
                       f"Creux 2  : {tr2}\\n"
                       f"Neckline : {nk}\\n\\n"
                       f"{arrow} LONG @ {entry}\\n"
                       f"SL  : {sl}\\n"
                       f"TP1 : {tp1}  (R:R 1:2 ✓)")
                lines.append(
                    f"{I}line.new(bar_index - {t1b}, {tr}, bar_index - {t2b}, {tr}, "
                    f"color=color.rgb(27,94,32), width=3)"
                )
                lines.append(
                    f"{I}line.new(bar_index - {t1b}, {nk}, bar_index, {nk}, "
                    f"color=color.rgb(102,187,106), width=2, style=line.style_dotted)"
                )
                lines.append(
                    f"{I}box.new(bar_index - {t1b}, {nk + pip}, bar_index - {t2b}, {tr - pip}, "
                    f"bgcolor=color.rgb(76,175,80,85), border_color=color.rgb(27,94,32), border_width=1)"
                )
                lines.append(
                    f'{I}label.new(bar_index - {mid}, {tr - pip * 8}, "{txt}", '
                    f"style=label.style_label_up, color=color.rgb(27,94,32), "
                    f"textcolor=color.white, size=size.normal)"
                )
                lines.append(
                    f'{I}label.new(bar_index - {t1b}, {tr1 - pip * 3}, "C1", '
                    f"style=label.style_label_up, color=color.rgb(27,94,32), "
                    f"textcolor=color.white, size=size.tiny)"
                )
                lines.append(
                    f'{I}label.new(bar_index - {t2b}, {tr2 - pip * 3}, "C2", '
                    f"style=label.style_label_up, color=color.rgb(27,94,32), "
                    f"textcolor=color.white, size=size.tiny)"
                )

            # ── Chandeliers ───────────────────────────────────────────
            else:
                bars_back = coords.get("candle_bars_back", 2)
                c_high    = coords.get("candle_high", entry)
                c_low     = coords.get("candle_low",  entry)
                # Ancrage sous le bas ou au-dessus du haut selon direction
                price_anc  = c_low - pip * 4 if is_long else c_high + pip * 4
                txt = (f"{arrow} {pattern}\\n"
                       f"Conf: {conf}%\\n"
                       f"{direction} @ {entry}\\n"
                       f"SL : {sl}  |  TP1 : {tp1}")
                lines.append(
                    f'{I}label.new(bar_index - {bars_back}, {price_anc}, "{txt}", '
                    f"style={lbl_sty}, color={main_col}, "
                    f"textcolor=color.white, size=size.small)"
                )

            # ── Entry / SL / TP (communs à tous) ─────────────────────
            e_col = "color.rgb(33,150,243)"
            s_col = "color.rgb(244,67,54)"
            t_col = "color.rgb(76,175,80)"
            t2col = "color.rgb(129,199,132)"
            lines.append(
                f"{I}line.new(bar_index - 5, {entry}, bar_index, {entry}, "
                f"color={e_col}, width=2, extend=extend.right)"
            )
            lines.append(
                f"{I}line.new(bar_index - 5, {sl}, bar_index, {sl}, "
                f"color={s_col}, width=1, style=line.style_dotted, extend=extend.right)"
            )
            lines.append(
                f"{I}line.new(bar_index - 5, {tp1}, bar_index, {tp1}, "
                f"color={t_col}, width=1, style=line.style_dashed, extend=extend.right)"
            )
            if tp2 != tp1:
                lines.append(
                    f"{I}line.new(bar_index - 5, {tp2}, bar_index, {tp2}, "
                    f"color={t2col}, width=1, style=line.style_dashed, extend=extend.right)"
                )
            # Petits labels à droite
            dir1 = direction[0]
            lines.append(
                f'{I}label.new(bar_index, {entry}, "  ENTRY {dir1} {entry}", '
                f"style=label.style_label_left, color={e_col}, textcolor=color.white, size=size.tiny)"
            )
            lines.append(
                f'{I}label.new(bar_index, {sl}, "  SL {sl}", '
                f"style=label.style_label_left, color={s_col}, textcolor=color.white, size=size.tiny)"
            )
            lines.append(
                f'{I}label.new(bar_index, {tp1}, "  TP1 {tp1}", '
                f"style=label.style_label_left, color={t_col}, textcolor=color.white, size=size.tiny)"
            )
            lines.append("")

        return "\n".join(lines)

    def draw_patterns_on_chart(self, signals, sr_levels=None, pair="EURUSD", timeframe="H1"):
        """
        Injecte les patterns détectés directement sur le graphique TradingView
        via un indicateur Pine Script v5 généré dynamiquement.
        Retourne True si l'injection a réussi, False sinon.
        """
        if not self.is_connected():
            return False
        try:
            pine = self.generate_pine_script(signals, sr_levels, pair, timeframe)
            return self.inject_pine_script(pine)
        except Exception:
            return False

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
