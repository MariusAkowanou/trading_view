# 📊 Forex AI Dashboard — $10 → $1 000

Dashboard privé de trading Forex avec détection automatique de patterns,
calcul de position et suivi de progression.

---

## 🚀 Démarrage rapide (2 minutes)

### Étape 1 — Lancer le dashboard

Double-clique sur **`setup_windows.bat`**

OU ouvre un terminal dans ce dossier et tape :

```
pip install flask
python app.py
```

Puis ouvre **http://localhost:5000** dans ton navigateur.

---

## 📁 Structure des fichiers

```
tradingView/
├── app.py                    ← Serveur Flask (point d'entrée)
├── analyzer.py               ← Algorithmes de détection de patterns
├── tv_bridge.py              ← Connexion à TradingView Desktop (optionnel)
├── requirements.txt          ← Dépendances Python (juste Flask)
├── setup_windows.bat         ← Script d'installation Windows
├── trading.db                ← Base SQLite (créée automatiquement)
├── templates/
│   └── dashboard.html        ← Interface du dashboard
└── pine_scripts/
    └── forex_patterns.pine   ← Script à coller dans TradingView
```

---

## 🔌 Connexion TradingView (optionnelle)

Sans TradingView connecté, le dashboard fonctionne en **mode démo** avec
des données simulées réalistes.

Pour connecter TradingView Desktop :

1. Clone le repo MCP :
   ```
   git clone https://github.com/tradesdontlie/tradingview-mcp.git
   cd tradingview-mcp
   npm install
   ```

2. Lance TradingView Desktop avec le port de debug :
   ```
   scripts\launch_tv_debug.bat
   ```

3. Configure la variable d'environnement :
   ```
   set TV_MCP_DIR=C:\Users\TonNom\tradingview-mcp
   ```

4. Relance `python app.py` — le dashboard lira ton chart en direct.

---

## 🌿 Pine Script TradingView

Colle le contenu de `pine_scripts/forex_patterns.pine` dans l'éditeur
Pine Script de TradingView (compte gratuit compatible) :

1. Ouvre TradingView → Pine Script Editor
2. Colle le code → **Ajouter au graphique**
3. Le script détecte et affiche automatiquement :
   - Niveaux Support & Résistance (lignes pointillées)
   - Double Top / Double Bottom (labels + neckline)
   - Hammer 🔨, Bullish Engulfing ⚡, Morning Star ⭐, Doji ✦
   - Alertes TradingView pour chaque pattern

---

## 📊 Fonctionnalités du Dashboard

| Fonctionnalité | Description |
|---|---|
| **Détection patterns** | Double Top, Double Bottom, Hammer, Engulfing, Morning Star, Doji |
| **Support/Résistance** | Niveaux automatiques sur les 50 dernières bougies |
| **Entry/SL/TP auto** | Calculés pour chaque signal avec R:R 1:2 et 1:3 |
| **Calculateur de position** | Lot size exact selon ton capital et ton risque % |
| **Roadmap $10→$1000** | Projection du nombre de trades nécessaires |
| **Journal de trades** | Enregistre, suit et clôture chaque trade |
| **Statistiques** | Winrate, P&L total, R:R moyen |

---

## ⚠️ Avertissement sur l'objectif $10 → $1 000

$10 → $1 000 en 1 mois = ×100 (10 000% de retour).

**Scénario prudent** (2% risque, R:R 1:2, 60% winrate) :
- Environ 110 trades gagnants nécessaires
- 5 trades/jour pendant 22 jours de trading
- Drawdown maximum toléré : ~10%

**Scénario agressif** (10% risque, R:R 1:3, 65% winrate) :
- Environ 30 trades gagnants nécessaires
- Mais 5 pertes consécutives = -41% du capital
- Très difficile à tenir psychologiquement

**Règle d'or** : Ne risque jamais plus que ce que tu peux te permettre de perdre.

---

## 🛠️ API REST (pour usage avancé)

| Endpoint | Méthode | Description |
|---|---|---|
| `GET /` | GET | Dashboard principal |
| `POST /api/analyze` | POST | Lancer une analyse `{"pair":"EURUSD","timeframe":"H1"}` |
| `GET /api/signals` | GET | Signaux actifs |
| `GET /api/trades` | GET | Historique des trades |
| `POST /api/trades` | POST | Enregistrer un trade |
| `POST /api/trades/<id>/close` | POST | Clôturer un trade |
| `GET /api/position_size` | GET | Calculer le lot size |
| `GET /api/roadmap` | GET | Simulation $10→$1000 |
| `GET /api/stats` | GET | Statistiques du compte |
