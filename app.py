"""
=============================================================
  FOREX TRADING DASHBOARD — Serveur Flask
  Objectif : $10 → $1000 | Détection automatique de patterns
=============================================================
  Lancer avec : python app.py
  Dashboard   : http://localhost:5000
"""

from flask import Flask, jsonify, request, render_template, redirect, url_for
import sqlite3, json, subprocess, os, threading, time
from datetime import datetime
from analyzer import PatternAnalyzer
from tv_bridge import TVBridge

app = Flask(__name__)
DB_PATH = "trading.db"
analyzer = PatternAnalyzer()
tv = TVBridge()

# ─────────────────────────────────────────────
#  BASE DE DONNÉES SQLite
# ─────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS signals (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at  TEXT DEFAULT (datetime('now')),
                pair        TEXT NOT NULL,
                timeframe   TEXT NOT NULL,
                pattern     TEXT NOT NULL,
                direction   TEXT NOT NULL,
                entry       REAL NOT NULL,
                sl          REAL NOT NULL,
                tp1         REAL NOT NULL,
                tp2         REAL NOT NULL,
                pips_risk   REAL NOT NULL,
                confidence  INTEGER NOT NULL,
                description TEXT,
                status      TEXT DEFAULT 'ACTIVE'
            );

            CREATE TABLE IF NOT EXISTS trades (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at   TEXT DEFAULT (datetime('now')),
                closed_at    TEXT,
                pair         TEXT NOT NULL,
                direction    TEXT NOT NULL,
                entry        REAL NOT NULL,
                sl           REAL NOT NULL,
                tp           REAL NOT NULL,
                lot_size     REAL NOT NULL,
                risk_usd     REAL NOT NULL,
                risk_pct     REAL NOT NULL,
                rr_ratio     REAL NOT NULL,
                pattern      TEXT,
                confidence   INTEGER,
                status       TEXT DEFAULT 'OPEN',
                close_price  REAL,
                pnl          REAL,
                notes        TEXT
            );

            CREATE TABLE IF NOT EXISTS account (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                updated_at TEXT DEFAULT (datetime('now')),
                balance    REAL NOT NULL,
                note       TEXT
            );

            CREATE TABLE IF NOT EXISTS chart_snapshots (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT DEFAULT (datetime('now')),
                pair       TEXT,
                timeframe  TEXT,
                data       TEXT
            );
        """)
        # Insérer le capital de départ si première utilisation
        existing = conn.execute("SELECT COUNT(*) as c FROM account").fetchone()
        if existing["c"] == 0:
            conn.execute("INSERT INTO account (balance, note) VALUES (10.0, 'Capital initial')")
        conn.commit()
    # Expirer automatiquement tous les signaux ACTIFS de plus de 24h
    with get_db() as conn:
        conn.execute("""
            UPDATE signals SET status='EXPIRED'
            WHERE status='ACTIVE'
            AND created_at < datetime('now', '-24 hours')
        """)
        conn.commit()
    print("[DB] Base de données initialisée ✓")

# ─────────────────────────────────────────────
#  HELPERS
# ─────────────────────────────────────────────

def get_current_balance():
    with get_db() as conn:
        row = conn.execute("SELECT balance FROM account ORDER BY id DESC LIMIT 1").fetchone()
        return row["balance"] if row else 10.0

def get_trading_stats():
    with get_db() as conn:
        trades = conn.execute("""
            SELECT status, pnl, risk_usd, rr_ratio
            FROM trades WHERE status IN ('WIN','LOSS')
        """).fetchall()

    total = len(trades)
    if total == 0:
        return {"total": 0, "wins": 0, "losses": 0, "winrate": 0,
                "avg_rr": 0, "total_pnl": 0, "best_trade": 0, "worst_trade": 0}

    wins   = [t for t in trades if t["status"] == "WIN"]
    losses = [t for t in trades if t["status"] == "LOSS"]
    pnls   = [t["pnl"] for t in trades if t["pnl"] is not None]

    return {
        "total"      : total,
        "wins"       : len(wins),
        "losses"     : len(losses),
        "winrate"    : round(len(wins) / total * 100, 1),
        "avg_rr"     : round(sum(t["rr_ratio"] for t in trades) / total, 2),
        "total_pnl"  : round(sum(pnls), 4),
        "best_trade" : round(max(pnls), 4) if pnls else 0,
        "worst_trade": round(min(pnls), 4) if pnls else 0,
    }

def calculate_position_size(balance, risk_pct, sl_pips, pair="EURUSD"):
    """Calcule le lot size pour respecter le risque en %."""
    risk_usd = balance * (risk_pct / 100)
    pip_value = 0.10  # Pour micro-lot (0.01) sur paire XXX/USD
    if "JPY" in pair:
        pip_value = 0.009
    lots = risk_usd / (sl_pips * pip_value * 100)
    lots = max(0.01, round(lots, 2))  # minimum micro-lot
    return {"lots": lots, "risk_usd": round(risk_usd, 4)}

def roadmap_to_1000(balance, risk_pct, rr_ratio=2.0, winrate=60):
    """Calcule le nombre de trades pour atteindre 1000$."""
    steps, current = [], balance
    target = 1000.0
    trade_num = 0
    max_steps = 200

    win_multiplier  = rr_ratio * (risk_pct / 100)
    loss_multiplier = risk_pct / 100

    while current < target and trade_num < max_steps:
        trade_num += 1
        # Simulation déterministe (60% wins)
        is_win = (trade_num % round(100 / winrate)) != 0
        if is_win:
            gain = current * win_multiplier
            current += gain
            steps.append({"trade": trade_num, "result": "WIN",
                          "gain": round(gain, 4), "balance": round(current, 4)})
        else:
            loss = current * loss_multiplier
            current -= loss
            steps.append({"trade": trade_num, "result": "LOSS",
                          "gain": round(-loss, 4), "balance": round(current, 4)})

    return {
        "trades_needed": trade_num,
        "final_balance": round(current, 4),
        "reached_target": current >= target,
        "steps": steps[:50]  # On retourne les 50 premiers pour l'affichage
    }

# ─────────────────────────────────────────────
#  ROUTES DASHBOARD
# ─────────────────────────────────────────────

@app.route("/")
def dashboard():
    balance = get_current_balance()
    stats   = get_trading_stats()
    return render_template("dashboard.html", balance=balance, stats=stats)

# ─────────────────────────────────────────────
#  API — ANALYSE DU CHART
# ─────────────────────────────────────────────

@app.route("/api/analyze", methods=["POST"])
def api_analyze():
    """Lance une analyse complète : lit le chart TradingView, détecte les patterns."""
    data = request.get_json(silent=True) or {}
    pair      = data.get("pair", "EURUSD")
    timeframe = data.get("timeframe", "H1")

    # 1. Tenter de lire les données depuis TradingView MCP (300 bougies)
    chart_data = tv.get_ohlcv(pair, timeframe, bars=300)
    data_source = "live"

    if not chart_data:
        # Fallback : données simulées réalistes pour démo
        chart_data = analyzer.generate_demo_data(pair)
        data_source = "demo"

    # 2. Détecter les patterns + niveaux S/R
    signals   = analyzer.detect_all(chart_data, pair, timeframe)
    sr_levels = analyzer.get_sr_levels(chart_data, pair)

    # 3. Dessiner les patterns sur le graphique TradingView (Pine Script)
    pine_drawn = False
    if data_source == "live":
        pine_drawn = tv.draw_patterns_on_chart(signals, sr_levels, pair, timeframe)

    # 4. Sauvegarder les signaux en DB
    with get_db() as conn:
        # Expirer les anciens signaux ACTIVE de cette paire/timeframe
        conn.execute("""
            UPDATE signals SET status='EXPIRED'
            WHERE status='ACTIVE' AND pair=? AND timeframe=?
        """, (pair, timeframe))
        for s in signals:
            conn.execute("""
                INSERT INTO signals
                (pair, timeframe, pattern, direction, entry, sl, tp1, tp2,
                 pips_risk, confidence, description)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, (s["pair"], s["timeframe"], s["pattern"], s["direction"],
                  s["entry"], s["sl"], s["tp1"], s["tp2"],
                  s["pips_risk"], s["confidence"], s["description"]))
        # Sauvegarder snapshot (100 dernières bougies)
        candle_dicts = [
            {"open": c.open, "high": c.high, "low": c.low,
             "close": c.close, "volume": c.volume, "ts": c.ts}
            for c in chart_data[-100:]
        ]
        conn.execute("""
            INSERT INTO chart_snapshots (pair, timeframe, data)
            VALUES (?,?,?)
        """, (pair, timeframe, json.dumps(candle_dicts)))
        conn.commit()

    # Retirer les coords du JSON public (trop verbeux)
    signals_out = [{k: v for k, v in s.items() if k != "coords"} for s in signals]

    # Envoyer les 80 dernières bougies au frontend pour le mini-chart
    candles_out = [
        {"open": c.open, "high": c.high, "low": c.low,
         "close": c.close, "ts": c.ts}
        for c in chart_data[-80:]
    ]

    return jsonify({
        "status"          : "ok",
        "signals"         : signals_out,
        "candles"         : candles_out,   # bougies réelles pour le mini-chart
        "candles_analyzed": len(chart_data),
        "data_source"     : data_source,   # "live" ou "demo"
        "pine_drawn"      : pine_drawn,    # True si patterns dessinés sur TV
        "sr_levels"       : sr_levels[:8], # top 8 niveaux S/R
    })

# ─────────────────────────────────────────────
#  API — DIAGNOSTIC MCP / TRADINGVIEW
# ─────────────────────────────────────────────

@app.route("/api/debug/tv")
def api_debug_tv():
    """
    Rapport de diagnostic complet pour comprendre pourquoi le MCP
    ne récupère pas les données TradingView en live.
    Ouvrir : http://localhost:5000/api/debug/tv
    """
    report = tv.diagnose()
    return jsonify(report)

@app.route("/api/debug/mcp-source")
def api_debug_mcp_source():
    """Lit et retourne le code source des fichiers clés du repo MCP."""
    import os
    mcp_dir = os.environ.get("TV_MCP_DIR", "/tradingview-mcp")
    result = {}
    files_to_read = [
        "src/connection.js",
        "src/cli/index.js",
        "src/wait.js",
        "package.json",
    ]
    for f in files_to_read:
        path = os.path.join(mcp_dir, f)
        try:
            with open(path, encoding="utf-8") as fh:
                result[f] = fh.read(4000)
        except Exception as e:
            result[f] = f"ERROR: {e}"
    return jsonify(result)

# ─────────────────────────────────────────────
#  API — SIGNAUX
# ─────────────────────────────────────────────

@app.route("/api/signals")
def api_signals():
    limit = request.args.get("limit", 20, type=int)
    pair  = request.args.get("pair", None)
    with get_db() as conn:
        q = "SELECT * FROM signals WHERE status='ACTIVE'"
        params = []
        if pair:
            q += " AND pair=?"
            params.append(pair)
        q += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        rows = conn.execute(q, params).fetchall()
    return jsonify([dict(r) for r in rows])

@app.route("/api/signals/clear", methods=["POST"])
def clear_signals():
    """Expire tous les signaux actifs — utile pour repartir propre après changement de mode."""
    pair = request.get_json(silent=True, force=True) or {}
    pair = pair.get("pair")
    with get_db() as conn:
        if pair:
            conn.execute("UPDATE signals SET status='EXPIRED' WHERE status='ACTIVE' AND pair=?", (pair,))
        else:
            conn.execute("UPDATE signals SET status='EXPIRED' WHERE status='ACTIVE'")
        conn.commit()
    return jsonify({"status": "ok", "message": "Signaux expirés"})

@app.route("/api/quote")
def api_quote():
    """Prix live depuis TradingView (si connecté) ou dernier prix connu en DB."""
    pair = request.args.get("pair", "GBPUSD")
    # Essayer d'obtenir le prix live via MCP
    quote = tv.get_quote(pair)
    if quote:
        return jsonify({"source": "live", "pair": pair, "quote": quote})
    # Fallback : dernier snapshot en DB
    with get_db() as conn:
        row = conn.execute("""
            SELECT data FROM chart_snapshots
            WHERE pair=? ORDER BY id DESC LIMIT 1
        """, (pair,)).fetchone()
    if row:
        try:
            bars = json.loads(row["data"])
            if bars:
                last = bars[-1]
                return jsonify({"source": "snapshot", "pair": pair,
                                "price": last.get("close"), "ts": last.get("ts")})
        except Exception:
            pass
    return jsonify({"source": "none", "pair": pair, "price": None})

@app.route("/api/signals/<int:signal_id>/expire", methods=["POST"])
def expire_signal(signal_id):
    with get_db() as conn:
        conn.execute("UPDATE signals SET status='EXPIRED' WHERE id=?", (signal_id,))
        conn.commit()
    return jsonify({"status": "ok"})

# ─────────────────────────────────────────────
#  API — TRADES
# ─────────────────────────────────────────────

@app.route("/api/trades", methods=["GET"])
def api_trades_get():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM trades ORDER BY created_at DESC LIMIT 50"
        ).fetchall()
    return jsonify([dict(r) for r in rows])

@app.route("/api/trades", methods=["POST"])
def api_trades_post():
    """Enregistrer un nouveau trade."""
    d = request.get_json()
    balance = get_current_balance()
    risk_pct = d.get("risk_pct", 2.0)
    sl_pips  = abs(d["entry"] - d["sl"]) * (10000 if "JPY" not in d["pair"] else 100)
    pos      = calculate_position_size(balance, risk_pct, sl_pips, d["pair"])
    rr       = abs(d["tp"] - d["entry"]) / abs(d["sl"] - d["entry"])

    with get_db() as conn:
        conn.execute("""
            INSERT INTO trades
            (pair, direction, entry, sl, tp, lot_size, risk_usd,
             risk_pct, rr_ratio, pattern, confidence, notes)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (d["pair"], d["direction"], d["entry"], d["sl"], d["tp"],
              pos["lots"], pos["risk_usd"], risk_pct, round(rr, 2),
              d.get("pattern"), d.get("confidence"), d.get("notes")))
        conn.commit()
    return jsonify({"status": "ok", "lot_size": pos["lots"], "risk_usd": pos["risk_usd"]})

@app.route("/api/trades/<int:trade_id>/close", methods=["POST"])
def close_trade(trade_id):
    """Clôturer un trade et mettre à jour le compte."""
    d = request.get_json()
    close_price = d["close_price"]

    with get_db() as conn:
        trade = conn.execute("SELECT * FROM trades WHERE id=?", (trade_id,)).fetchone()
        if not trade:
            return jsonify({"error": "Trade introuvable"}), 404

        trade = dict(trade)
        pip_mult = 10000 if "JPY" not in trade["pair"] else 100
        pip_diff = (close_price - trade["entry"]) * pip_mult
        if trade["direction"] == "SHORT":
            pip_diff = -pip_diff

        pnl    = pip_diff * trade["lot_size"] * 10
        status = "WIN" if pnl > 0 else "LOSS"
        balance = get_current_balance()
        new_balance = round(balance + pnl, 4)

        conn.execute("""
            UPDATE trades
            SET status=?, close_price=?, pnl=?, closed_at=datetime('now')
            WHERE id=?
        """, (status, close_price, round(pnl, 4), trade_id))

        conn.execute("INSERT INTO account (balance, note) VALUES (?,?)",
                     (new_balance, f"Trade #{trade_id} clôturé — {status} {round(pnl,4)}$"))
        conn.commit()

    return jsonify({"status": "ok", "result": status, "pnl": round(pnl, 4),
                    "new_balance": new_balance})

# ─────────────────────────────────────────────
#  API — COMPTE & STATISTIQUES
# ─────────────────────────────────────────────

@app.route("/api/account")
def api_account():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM account ORDER BY id DESC LIMIT 30"
        ).fetchall()
    return jsonify([dict(r) for r in rows])

@app.route("/api/account/update", methods=["POST"])
def api_account_update():
    d = request.get_json()
    balance = d.get("balance")
    note    = d.get("note", "Mise à jour manuelle")
    if balance is None or balance < 0:
        return jsonify({"error": "Balance invalide"}), 400
    with get_db() as conn:
        conn.execute("INSERT INTO account (balance, note) VALUES (?,?)", (balance, note))
        conn.commit()
    return jsonify({"status": "ok", "balance": balance})

@app.route("/api/stats")
def api_stats():
    stats   = get_trading_stats()
    balance = get_current_balance()
    return jsonify({**stats, "balance": balance, "target": 1000.0,
                    "progress_pct": round(balance / 10.0 * 100, 2)})

@app.route("/api/roadmap")
def api_roadmap():
    balance  = get_current_balance()
    risk_pct = request.args.get("risk_pct", 5.0, type=float)
    rr       = request.args.get("rr", 2.0, type=float)
    winrate  = request.args.get("winrate", 60, type=int)
    return jsonify(roadmap_to_1000(balance, risk_pct, rr, winrate))

@app.route("/api/position_size")
def api_position_size():
    balance  = get_current_balance()
    risk_pct = request.args.get("risk_pct", 2.0, type=float)
    sl_pips  = request.args.get("sl_pips", 20.0, type=float)
    pair     = request.args.get("pair", "EURUSD")
    result   = calculate_position_size(balance, risk_pct, sl_pips, pair)
    rr2      = sl_pips * 2
    rr3      = sl_pips * 3
    return jsonify({
        **result,
        "sl_pips"    : sl_pips,
        "tp_pips_r2" : rr2,
        "tp_pips_r3" : rr3,
        "risk_pct"   : risk_pct,
        "balance"    : balance,
    })

# ─────────────────────────────────────────────
#  AUTO-ANALYSE (thread en arrière-plan)
# ─────────────────────────────────────────────

def auto_analyze_loop():
    """Analyse automatique toutes les 5 minutes si TradingView est connecté."""
    pairs = ["EURUSD", "GBPUSD", "USDJPY"]
    while True:
        time.sleep(300)  # 5 minutes
        if tv.is_connected():
            for pair in pairs:
                try:
                    chart_data = tv.get_ohlcv(pair, "H1")
                    if chart_data:
                        signals = analyzer.detect_all(chart_data, pair, "H1")
                        with get_db() as conn:
                            for s in signals:
                                conn.execute("""
                                    INSERT INTO signals
                                    (pair,timeframe,pattern,direction,entry,sl,tp1,tp2,
                                     pips_risk,confidence,description)
                                    VALUES (?,?,?,?,?,?,?,?,?,?,?)
                                """, (s["pair"], s["timeframe"], s["pattern"],
                                      s["direction"], s["entry"], s["sl"],
                                      s["tp1"], s["tp2"], s["pips_risk"],
                                      s["confidence"], s["description"]))
                            conn.commit()
                        print(f"[AUTO] {pair}: {len(signals)} signaux détectés")
                except Exception as e:
                    print(f"[AUTO] Erreur {pair}: {e}")

# ─────────────────────────────────────────────
#  DÉMARRAGE
# ─────────────────────────────────────────────

if __name__ == "__main__":
    init_db()
    print("=" * 55)
    print("  🚀 FOREX TRADING DASHBOARD")
    print("  📊 Dashboard : http://localhost:5000")
    print("  💰 Objectif  : $10 → $1000")
    print("=" * 55)

    # Démarrer l'analyse auto en arrière-plan
    t = threading.Thread(target=auto_analyze_loop, daemon=True)
    t.start()

    app.run(debug=True, host="0.0.0.0", port=5000, use_reloader=False)
