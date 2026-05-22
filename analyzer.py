"""Pattern Analyzer v2 - R:R toujours garanti via _make_signal"""
import random
from datetime import datetime, timedelta, date

PAIR_BASES = {
    "EURUSD": 1.0850, "GBPUSD": 1.2650, "USDJPY": 149.50,
    "USDCAD": 1.3600, "AUDUSD": 0.6520, "NZDUSD": 0.6050,
}

class Candle:
    def __init__(self, open_, high, low, close, volume=1000, timestamp=None):
        self.open = open_; self.high = high; self.low = low
        self.close = close; self.volume = volume
        self.ts = timestamp or datetime.now().isoformat()
    @property
    def body(self):       return abs(self.close - self.open)
    @property
    def range_(self):     return self.high - self.low
    @property
    def upper_wick(self): return self.high - max(self.open, self.close)
    @property
    def lower_wick(self): return min(self.open, self.close) - self.low
    @property
    def is_bullish(self): return self.close > self.open
    @property
    def is_bearish(self): return self.close < self.open
    @property
    def mid(self):        return (self.open + self.close) / 2
    def to_dict(self):
        return {"open":self.open,"high":self.high,"low":self.low,
                "close":self.close,"volume":self.volume,"ts":self.ts}

def generate_demo_data(pair="EURUSD", n=300, seed=None):
    """
    Génère des données de démo STABLES (même seed = mêmes bougies).
    Le seed par défaut change chaque jour mais reste fixe dans la journée,
    ce qui évite que les bougies bougent à chaque clic 'Analyser'.
    """
    if seed is None:
        # Seed reproductible : même paire + même jour → mêmes données
        seed = abs(hash(pair + str(date.today()))) % (2 ** 31)
    rng = random.Random(seed)

    base  = PAIR_BASES.get(pair, 1.0850)
    pip   = 0.0001 if "JPY" not in pair else 0.01
    price = base
    now   = datetime.now()
    candles = []

    for i in range(n):
        vol  = pip * rng.uniform(8, 25)
        bias = 0
        # Insérer quelques structures de marché intéressantes
        pct  = i / n
        if 0.25 < pct < 0.35: bias =  pip * 4   # tendance haussière
        elif 0.35 < pct < 0.45: bias = -pip * 3  # double top possible
        elif 0.60 < pct < 0.70: bias = -pip * 4  # tendance baissière
        elif 0.70 < pct < 0.80: bias =  pip * 2  # double bottom possible
        # Bougie Hammer sur le support
        if i == int(n * 0.72):
            o = price; l = price - pip*30; c = price + pip*5; h = price + pip*8
            candles.append(Candle(o,h,l,c,500,(now-timedelta(hours=n-i)).isoformat()))
            price = c; continue
        o = price
        c = round(o + bias + rng.uniform(-vol, vol), 5)
        h = round(max(o,c) + rng.uniform(0, vol*0.8), 5)
        l = round(min(o,c) - rng.uniform(0, vol*0.8), 5)
        candles.append(Candle(o, h, l, c, 1000, (now-timedelta(hours=n-i)).isoformat()))
        price = c
    return candles

def _pip(pair):  return 0.01 if "JPY" in pair else 0.0001
def _pm(pair):   return 100  if "JPY" in pair else 10000

def _sig(pair, tf, pattern, direction, entry, sl_price, conf, desc, coords=None):
    """Construit un signal avec TP exactement 2x et 3x la distance SL."""
    dist = abs(entry - sl_price)
    if direction == "LONG":
        tp1 = round(entry + 2.0 * dist, 5)
        tp2 = round(entry + 3.0 * dist, 5)
    else:
        tp1 = round(entry - 2.0 * dist, 5)
        tp2 = round(entry - 3.0 * dist, 5)
    result = {"pair":pair,"timeframe":tf,"pattern":pattern,"direction":direction,
              "entry":round(entry,5),"sl":round(sl_price,5),"tp1":tp1,"tp2":tp2,
              "pips_risk":round(dist*_pm(pair),1),"confidence":min(100,conf),"description":desc}
    if coords:
        result["coords"] = coords
    return result

class PatternAnalyzer:
    def __init__(self): self.min_confidence = 50

    def find_support_resistance(self, candles, tolerance=0.001):
        levels=[]; highs=[c.high for c in candles]; lows=[c.low for c in candles]
        for i in range(2, len(candles)-2):
            if highs[i]>highs[i-1] and highs[i]>highs[i-2] and highs[i]>highs[i+1] and highs[i]>highs[i+2]:
                lvl=highs[i]; t=sum(1 for h in highs if abs(h-lvl)/lvl<tolerance)
                if t>=2:
                    dup=next((l for l in levels if abs(l["price"]-lvl)/lvl<tolerance*2),None)
                    if dup: dup["touches"]=max(dup["touches"],t)
                    else: levels.append({"price":round(lvl,5),"type":"RESISTANCE","touches":t,"strength":min(100,t*20)})
        for i in range(2, len(candles)-2):
            if lows[i]<lows[i-1] and lows[i]<lows[i-2] and lows[i]<lows[i+1] and lows[i]<lows[i+2]:
                lvl=lows[i]; t=sum(1 for l in lows if abs(l-lvl)/lvl<tolerance)
                if t>=2:
                    dup=next((l for l in levels if abs(l["price"]-lvl)/lvl<tolerance*2),None)
                    if dup: dup["touches"]=max(dup["touches"],t)
                    else: levels.append({"price":round(lvl,5),"type":"SUPPORT","touches":t,"strength":min(100,t*20)})
        return sorted(levels, key=lambda x: x["strength"], reverse=True)

    def detect_double_top(self, candles, pair, tf):
        signals=[]; highs=[c.high for c in candles]; n=len(candles); p=_pip(pair)
        # Seulement les 120 dernières bougies — patterns anciens = non pertinents
        search_start = max(10, n - 120)
        for i in range(search_start, n-5):
            if not (highs[i]>highs[i-1] and highs[i]>highs[i-2] and highs[i]>highs[i+1]): continue
            peak1=highs[i]
            for j in range(i+5, min(i+31,n-2)):
                if not (highs[j]>highs[j-1] and highs[j]>highs[j+1]): continue
                peak2=highs[j]
                if abs(peak1-peak2)/peak1>0.003: continue
                valley=min(candles[k].low for k in range(i+1,j))
                if (peak1-valley)/peak1<0.002: continue
                bars_since_peak2 = n - 1 - j
                # Peak2 doit être dans les 60 dernières bougies
                if bars_since_peak2 > 60: continue
                near=abs(candles[-1].close-peak2)/peak2<0.003
                # Bonus fraicheur : plus le pattern est récent, plus il compte
                freshness = max(0, 15 - bars_since_peak2 // 4)
                conf=60+(15 if abs(peak1-peak2)/peak1<0.001 else 0)+(10 if (peak1-valley)/peak1>0.004 else 0)+(15 if near else 0)+freshness
                entry=valley-p*2; sl_p=max(peak1,peak2)+p*5
                coords={"type":"double_top","peak1":round(peak1,5),"peak2":round(peak2,5),
                        "neckline":round(valley,5),"peak1_bars_back":n-1-i,"peak2_bars_back":n-1-j}
                signals.append(_sig(pair,tf,"DOUBLE TOP","SHORT",entry,sl_p,conf,
                    "Double Top. Sommet1="+str(round(peak1,5))+" Sommet2="+str(round(peak2,5))+" Neckline="+str(round(valley,5)),coords))
                break
        return signals

    def detect_double_bottom(self, candles, pair, tf):
        signals=[]; lows=[c.low for c in candles]; n=len(candles); p=_pip(pair)
        # Seulement les 120 dernières bougies
        search_start = max(10, n - 120)
        for i in range(search_start, n-5):
            if not (lows[i]<lows[i-1] and lows[i]<lows[i-2] and lows[i]<lows[i+1]): continue
            trough1=lows[i]
            for j in range(i+5, min(i+31,n-2)):
                if not (lows[j]<lows[j-1] and lows[j]<lows[j+1]): continue
                trough2=lows[j]
                if abs(trough1-trough2)/trough1>0.003: continue
                neckline=max(candles[k].high for k in range(i+1,j))
                if (neckline-trough1)/trough1<0.002: continue
                bars_since_trough2 = n - 1 - j
                # Trough2 doit être dans les 60 dernières bougies
                if bars_since_trough2 > 60: continue
                near=abs(candles[-1].close-trough2)/trough2<0.003
                freshness = max(0, 15 - bars_since_trough2 // 4)
                conf=65+(15 if abs(trough1-trough2)/trough1<0.001 else 0)+(10 if (neckline-trough1)/trough1>0.004 else 0)+(10 if near else 0)+freshness
                entry=neckline+p*2; sl_p=min(trough1,trough2)-p*5
                coords={"type":"double_bottom","trough1":round(trough1,5),"trough2":round(trough2,5),
                        "neckline":round(neckline,5),"trough1_bars_back":n-1-i,"trough2_bars_back":n-1-j}
                signals.append(_sig(pair,tf,"DOUBLE BOTTOM","LONG",entry,sl_p,conf,
                    "Double Bottom. Creux1="+str(round(trough1,5))+" Creux2="+str(round(trough2,5))+" Neckline="+str(round(neckline,5)),coords))
                break
        return signals

    def detect_candlestick_patterns(self, candles, pair, tf):
        signals=[]; p=_pip(pair); n=len(candles)
        sr=self.find_support_resistance(candles[:-5])
        sups=[l["price"] for l in sr if l["type"]=="SUPPORT"]
        ress=[l["price"] for l in sr if l["type"]=="RESISTANCE"]
        def at_sup(price): return any(abs(price-s)/s<0.003 for s in sups)
        def at_res(price): return any(abs(price-r)/r<0.003 for r in ress)
        def mk_coords(i, c): return {"type":"candle","candle_bars_back":n-1-i,"candle_high":c.high,"candle_low":c.low}
        for i in range(max(2,len(candles)-6), len(candles)):
            c=candles[i]; c1=candles[i-1] if i>0 else None; c2=candles[i-2] if i>1 else None
            if c.range_==0: continue
            # Hammer
            if c.body/c.range_<0.35 and c.lower_wick/c.range_>0.60 and c.upper_wick/c.range_<0.10:
                on=at_sup(c.low); conf=65+(20 if on else 0)+(10 if c.is_bullish else 0)
                signals.append(_sig(pair,tf,"HAMMER","LONG",c.close+p*2,c.low-p*3,conf,
                    "Marteau"+("+support" if on else "")+". Rejet du bas.",mk_coords(i,c)))
            # Bullish Engulfing
            if c1 and c1.is_bearish and c.is_bullish and c.open<c1.close and c.close>c1.open:
                r=c.body/c1.body if c1.body>0 else 1; on=at_sup(c.low)
                conf=60+(15 if r>1.5 else 0)+(20 if on else 0)
                signals.append(_sig(pair,tf,"BULLISH ENGULFING","LONG",c.close+p,c.low-p*3,conf,
                    "Avalement haussier ratio="+str(round(r,1))+"x",mk_coords(i,c)))
            # Morning Star
            if (c2 and c1 and c2.is_bearish and c2.range_>0 and c2.body/c2.range_>0.5
                    and c1.range_>0 and c1.body/c1.range_<0.3 and c.is_bullish and c.close>c2.mid):
                on=at_sup(c1.low); conf=75+(15 if on else 0)
                signals.append(_sig(pair,tf,"MORNING STAR","LONG",c.close+p,
                    min(c1.low,c2.low)-p*3,conf,"Etoile du matin. Signal fort.",mk_coords(i,c)))
            # Doji au support
            if c.body/c.range_<0.10 and c1 and c1.is_bearish and at_sup(c.low):
                signals.append(_sig(pair,tf,"DOJI (support)","LONG",c.high+p,c.low-p*5,55,
                    "Doji au support. Retournement potentiel.",mk_coords(i,c)))
            # Piercing
            if (c1 and c1.is_bearish and c.is_bullish and c.open<c1.close
                    and c.close>c1.mid and c.close<c1.open):
                on=at_sup(c.low); conf=60+(20 if on else 0)
                signals.append(_sig(pair,tf,"PIERCING PATTERN","LONG",c.close+p,c.low-p*3,conf,
                    "Ligne de penetration.",mk_coords(i,c)))
            # Shooting Star
            if (c.body/c.range_<0.35 and c.upper_wick/c.range_>0.60
                    and c.lower_wick/c.range_<0.10 and at_res(c.high)):
                signals.append(_sig(pair,tf,"SHOOTING STAR","SHORT",c.close-p*2,c.high+p*3,65,
                    "Etoile filante sur resistance.",mk_coords(i,c)))
        return signals

    def detect_all(self, candles, pair="EURUSD", timeframe="H1"):
        if not candles or len(candles)<10: return []
        p = _pip(pair)
        current_price = candles[-1].close

        all_s = (self.detect_double_top(candles, pair, timeframe)
               + self.detect_double_bottom(candles, pair, timeframe)
               + self.detect_candlestick_patterns(candles, pair, timeframe))

        # 1. Filtre de confiance minimale
        filtered = [s for s in all_s if s["confidence"] >= self.min_confidence]

        # 2. Filtre de pertinence : entry à max 200 pips du prix actuel
        filtered = [s for s in filtered if abs(s["entry"] - current_price) / p <= 200]

        # 3. Tri par confiance décroissante
        filtered = sorted(filtered, key=lambda x: x["confidence"], reverse=True)

        # 4. Déduplication stricte — 40 pips dans la même direction
        deduped = []; seen = []
        for s in filtered:
            if not any(abs(s["entry"]-q["entry"]) < p*40 and s["direction"]==q["direction"]
                       for q in seen):
                deduped.append(s); seen.append(s)

        # 5. Résolution des conflits : si LONG et SHORT à moins de 60 pips,
        #    on garde seulement le plus confiant
        final = []
        for s in deduped:
            conflict = next(
                (q for q in deduped
                 if q["direction"] != s["direction"]
                 and abs(s["entry"] - q["entry"]) < p*60
                 and q["confidence"] > s["confidence"]),
                None
            )
            if not conflict:
                final.append(s)

        # 6. Maximum 6 signaux au total
        return final[:6]

    def get_sr_levels(self, candles, pair="EURUSD"):
        """Retourne les niveaux S/R détectés (pour dessin Pine Script)."""
        return self.find_support_resistance(candles)

    def generate_demo_data(self, pair="EURUSD"):
        return generate_demo_data(pair, n=300)
