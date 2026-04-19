"""
Stock Signal Telegram Bot v7.0
pip install requests schedule beautifulsoup4 lxml matplotlib numpy pillow openai
"""

import requests
import schedule
import time
import logging
import threading
import re
import io
import json
import numpy as np
from datetime import datetime, timedelta
from bs4 import BeautifulSoup

try:
    from openai import OpenAI
    OPENAI_OK = True
except ImportError:
    OPENAI_OK = False

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.ticker as mticker
    MATPLOTLIB_OK = True
except ImportError:
    MATPLOTLIB_OK = False

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

TELEGRAM_TOKEN   = "8644202231:AAGIgpy78-IDeLcKyjFiVMMn2WN7W9DeX7s"
TELEGRAM_CHAT_ID = "8644202231"
POLYGON_API_KEY  = "r5Vx6piDI5BbdWk1S6pqmDwmbx2ENxzt"
OPENAI_API_KEY   = "sk-proj-SC1oE2l_NusdoN5_JWTMl9E12U3D3YiACC5WMJeWmuBEWED0uSsFP2cNCEExuga5UlyGfIkocaT3BlbkFJ5CMLRXsDsPYCh0oGPHAz46KR7TSUx4Ecin2a--NjsvK7LiFcB2pKETi5wMnrYLqn8K5CXb0ph8A"

MIN_VOLUME_USD = 1_000_000
MIN_CHANGE_PCT = 2.0
MAX_CHANGE_PCT = 15.0
MIN_MARKET_CAP = 2_000_000_000

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}

WATCHLIST = [
    "AAPL","MSFT","NVDA","GOOGL","AMZN","META","TSLA","AVGO",
    "JPM","V","UNH","XOM","LLY","MA","JNJ","PG","HD","MRK",
    "ABBV","CVX","CRM","BAC","COST","NFLX","AMD","ADBE","WMT",
    "TMO","ACN","ORCL","MCD","QCOM","DIS","TXN","INTC","INTU",
    "AMGN","CAT","GS","HOOD","PLTR","SOFI","COIN","SQ","SNAP",
    "UBER","LYFT","RBLX","PYPL","SHOP","CRWD","DDOG","NET",
    "SNOW","ARM","SMCI","MU","LRCX","AMAT","MRVL","F","GM",
    "WFC","C","MS","BLK","SCHW","AXP","NKE","SBUX","ABNB",
]

user_history = {}


# ── Yordamchi funksiyalar ──────────────────────────────────────

def news_html(news_list, count=8):
    lines = []
    for n in news_list[:count]:
        url   = n.get("url", "")
        title = n.get("title", "")[:75]
        lines.append("• <a href='" + url + "'>" + title + "</a>")
    return "\n".join(lines)


def h_emoji(status):
    d = {"HALOL": "✅ HALOL", "HAROM": "❌ HAROM",
         "SHUBHALI": "⚠️ SHUBHALI", "NOMA'LUM": "❓ NOMA'LUM"}
    return d.get(status, "❓")


# ── OpenAI ────────────────────────────────────────────────────

def ai_tahlil(ticker, price, details, tech, sups, ress, trend, breakouts, atr, halal):
    if not OPENAI_OK:
        return ""
    try:
        client  = OpenAI(api_key=OPENAI_API_KEY)
        chg     = price.get("change_pct", 0)
        c       = price.get("price", 0)
        vol     = price.get("volume", 0) * c
        sup_str = ", ".join(["$" + str(s) for s in sups[:3]]) or "aniqlanmadi"
        res_str = ", ".join(["$" + str(r) for r in ress[:3]]) or "aniqlanmadi"
        tdir    = trend["direction"] if trend else "N/A"
        bo_str  = breakouts[0]["type"] if breakouts else "yo'q"

        prompt = (
            "Siz professional moliyaviy tahlilchisiz. "
            "Quyidagi aksiya ma'lumotlarini FAQAT O'ZBEK TILIDA qisqa tushuntiring.\n\n"
            "Aksiya: " + ticker + " - " + details.get("name", "") + "\n"
            "Narx: $" + str(round(c, 2)) + " (" + str(round(chg, 2)) + "%)\n"
            "Hajm: $" + str(round(vol / 1e6, 1)) + " mln\n"
            "RSI: " + str(tech.get("rsi", "N/A")) + "\n"
            "SMA50: $" + str(tech.get("sma50", "N/A")) + "\n"
            "Trend: " + tdir + "\n"
            "Support: " + sup_str + "\n"
            "Resistance: " + res_str + "\n"
            "Breakout: " + bo_str + "\n"
            "Halollik: " + halal.get("final", "NOMA'LUM") + "\n\n"
            "O'ZBEK TILIDA yozing (max 150 so'z):\n"
            "1. Hozirgi holat\n2. Texnik tahlil\n3. Tavsiya\nEmoji ishlating."
        )
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=400,
            temperature=0.7,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        logging.error("AI tahlil xato: " + str(e))
        return ""


def ai_savol(chat_id, savol):
    if not OPENAI_OK:
        return "⚠️ AI hozir mavjud emas."
    try:
        client = OpenAI(api_key=OPENAI_API_KEY)
        if chat_id not in user_history:
            user_history[chat_id] = [{
                "role": "system",
                "content": (
                    "Siz professional moliyaviy maslahatchi va investitsiya mutaxassisisiz. "
                    "FAQAT O'ZBEK TILIDA javob bering. "
                    "Amerika fond bozori, aksiyalar, kripto, halol investitsiya haqida bilimingiz bor. "
                    "Javoblar qisqa, aniq va foydali bo'lsin. Emoji ishlating."
                )
            }]
        if len(user_history[chat_id]) > 20:
            user_history[chat_id] = user_history[chat_id][:1] + user_history[chat_id][-10:]

        user_history[chat_id].append({"role": "user", "content": savol})
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=user_history[chat_id],
            max_tokens=500,
            temperature=0.8,
        )
        javob = resp.choices[0].message.content.strip()
        user_history[chat_id].append({"role": "assistant", "content": javob})
        return javob
    except Exception as e:
        logging.error("AI savol xato: " + str(e))
        return "⚠️ AI hozir band. Keyinroq urinib ko'ring."


def ai_signal_xulosa(signals):
    if not OPENAI_OK or not signals:
        return ""
    try:
        client = OpenAI(api_key=OPENAI_API_KEY)
        top3   = signals[:3]
        info   = "\n".join([
            s["ticker"] + ": $" + str(round(s["narx"], 2)) +
            " (" + str(round(s["chg"], 1)) + "%), " + s["trend"]
            for s in top3
        ])
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{
                "role": "user",
                "content": (
                    "Quyidagi 3 ta eng kuchli aksiya signalini O'ZBEK TILIDA "
                    "2-3 jumlada tushuntiring:\n" + info +
                    "\nSavdogar uchun eng muhim narsani aytib bering."
                )
            }],
            max_tokens=200,
            temperature=0.7,
        )
        return "\n\n🤖 <b>AI xulosasi:</b>\n" + resp.choices[0].message.content.strip()
    except Exception:
        return ""


# ── Halollik ──────────────────────────────────────────────────

def check_musaffa(ticker):
    url    = "https://musaffa.com/stock/" + ticker
    result = {"status": "NOMA'LUM", "url": url}
    try:
        r    = requests.get(url, headers=HEADERS, timeout=15)
        text = BeautifulSoup(r.text, "lxml").get_text().lower()
        if any(w in text for w in ["halal", "compliant", "permissible"]):
            result["status"] = "HALOL"
        elif any(w in text for w in ["haram", "not compliant", "prohibited"]):
            result["status"] = "HAROM"
        elif any(w in text for w in ["doubtful", "questionable"]):
            result["status"] = "SHUBHALI"
    except Exception as e:
        logging.warning("Musaffa xato (" + ticker + "): " + str(e))
    return result


def check_akooda(ticker):
    url    = "https://akooda.co/stocks/" + ticker
    result = {"status": "NOMA'LUM", "url": url}
    try:
        r    = requests.get(url, headers=HEADERS, timeout=15)
        text = BeautifulSoup(r.text, "lxml").get_text().lower()
        if any(w in text for w in ["halal", "compliant", "passed"]):
            result["status"] = "HALOL"
        elif any(w in text for w in ["haram", "not compliant", "failed"]):
            result["status"] = "HAROM"
        elif any(w in text for w in ["doubtful", "borderline"]):
            result["status"] = "SHUBHALI"
    except Exception as e:
        logging.warning("Akooda xato (" + ticker + "): " + str(e))
    return result


def get_halal(ticker):
    m  = check_musaffa(ticker)
    time.sleep(2)
    a  = check_akooda(ticker)
    ms = m["status"]
    as_ = a["status"]
    if "HAROM" in [ms, as_]:
        final = "HAROM"
    elif ms == "HALOL" or as_ == "HALOL":
        final = "HALOL"
    elif "SHUBHALI" in [ms, as_]:
        final = "SHUBHALI"
    else:
        final = "NOMA'LUM"
    return {
        "final": final, "musaffa": ms, "akooda": as_,
        "musaffa_url": m["url"], "akooda_url": a["url"],
    }


# ── Polygon ───────────────────────────────────────────────────

def get_price(ticker):
    url = ("https://api.polygon.io/v2/snapshot/locale/us/markets/stocks/tickers/"
           + ticker + "?apiKey=" + POLYGON_API_KEY)
    try:
        r    = requests.get(url, timeout=10)
        data = r.json().get("ticker", {})
        day  = data.get("day", {})
        prev = data.get("prevDay", {})
        last = data.get("lastTrade", {})
        return {
            "price":      last.get("p") or day.get("c", 0),
            "open":       day.get("o", 0),
            "high":       day.get("h", 0),
            "low":        day.get("l", 0),
            "close":      day.get("c", 0),
            "volume":     day.get("v", 0),
            "vwap":       day.get("vw", 0),
            "prev_close": prev.get("c", 0),
            "change_pct": data.get("todaysChangePerc", 0),
        }
    except Exception as e:
        logging.warning("Narx xato (" + ticker + "): " + str(e))
    return None


def get_candles(ticker, days=90):
    end   = datetime.now().strftime("%Y-%m-%d")
    start = (datetime.now() - timedelta(days=days + 30)).strftime("%Y-%m-%d")
    url   = ("https://api.polygon.io/v2/aggs/ticker/" + ticker +
             "/range/1/day/" + start + "/" + end +
             "?adjusted=true&sort=asc&limit=150&apiKey=" + POLYGON_API_KEY)
    try:
        r = requests.get(url, timeout=15)
        d = r.json().get("results", [])
        return d[-days:] if len(d) >= days else d
    except Exception:
        return []


def get_details(ticker):
    url = ("https://api.polygon.io/v3/reference/tickers/" + ticker +
           "?apiKey=" + POLYGON_API_KEY)
    try:
        r   = requests.get(url, timeout=10)
        res = r.json().get("results", {})
        return {
            "name":        res.get("name", ticker),
            "sector":      res.get("sic_description", "N/A"),
            "market_cap":  res.get("market_cap", 0) or 0,
            "employees":   res.get("total_employees", 0) or 0,
            "description": (res.get("description") or "")[:350],
        }
    except Exception:
        return {"name": ticker, "sector": "N/A",
                "market_cap": 0, "employees": 0, "description": ""}


def get_technicals(ticker):
    result = {"rsi": None, "sma50": None, "sma200": None}
    for ind, win, key in [("rsi", 14, "rsi"), ("sma", 50, "sma50"), ("sma", 200, "sma200")]:
        try:
            r = requests.get(
                "https://api.polygon.io/v1/indicators/" + ind + "/" + ticker +
                "?timespan=day&window=" + str(win) +
                "&series_type=close&limit=1&apiKey=" + POLYGON_API_KEY,
                timeout=10
            )
            vals = r.json().get("results", {}).get("values", [])
            if vals:
                result[key] = round(vals[0]["value"], 2)
        except Exception:
            pass
        time.sleep(13)
    return result


# ── Texnik tahlil ─────────────────────────────────────────────

def calc_sr(candles):
    if len(candles) < 10:
        return [], []
    highs  = np.array([c["h"] for c in candles])
    lows   = np.array([c["l"] for c in candles])
    closes = np.array([c["c"] for c in candles])
    sups, ress = [], []
    for i in range(3, len(lows) - 3):
        if lows[i] == min(lows[i-3:i+4]):
            sups.append(round(lows[i], 2))
    for i in range(3, len(highs) - 3):
        if highs[i] == max(highs[i-3:i+4]):
            ress.append(round(highs[i], 2))

    def cluster(lvs, thr=0.02):
        if not lvs:
            return []
        lvs = sorted(set(lvs))
        out = [lvs[0]]
        for lv in lvs[1:]:
            if abs(lv - out[-1]) / out[-1] > thr:
                out.append(lv)
        return out

    cur = closes[-1]
    return (sorted([s for s in cluster(sups) if s < cur], reverse=True)[:4],
            sorted([r for r in cluster(ress) if r > cur])[:4])


def calc_trend(candles, lb=30):
    if len(candles) < lb:
        lb = len(candles)
    recent = candles[-lb:]
    x      = np.arange(len(recent))
    closes = np.array([c["c"] for c in recent])
    slope, intercept = np.polyfit(x, closes, 1)
    if slope > closes[-1] * 0.0003:
        direction = "Yuqoriga (Uptrend)"
    elif slope < -closes[-1] * 0.0003:
        direction = "Pastga (Downtrend)"
    else:
        direction = "Yon (Sideways)"
    return {"slope": slope, "intercept": intercept,
            "direction": direction, "lookback": lb}


def calc_atr(candles, period=14):
    if len(candles) < period + 1:
        return 0
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = candles[i]["h"], candles[i]["l"], candles[i-1]["c"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    return round(np.mean(trs[-period:]), 2)


def detect_breakout(candles, sups, ress, price):
    if not candles or len(candles) < 5:
        return []
    cur       = price.get("price", 0)
    vol       = price.get("volume", 0)
    chg       = price.get("change_pct", 0)
    avg_vol   = np.mean([c["v"] for c in candles[-20:]]) if len(candles) >= 20 else vol
    vol_ratio = vol / avg_vol if avg_vol > 0 else 1
    results   = []

    for res in ress:
        dist = (cur - res) / res * 100
        if 0 < dist < 3:
            score = 2
            omil  = ["Resistance yorildi +" + str(round(dist, 1)) + "%"]
            if vol_ratio > 1.5:
                score += 2
                omil.append("Hajm " + str(round(vol_ratio, 1)) + "x yuqori")
            if chg > 2:
                score += 1
                omil.append("O'sish +" + str(round(chg, 1)) + "%")
            results.append({
                "type":    "RESISTANCE YORILDI",
                "level":   res, "score": score, "omillar": omil,
                "signal":  "KUCHLI SOTIB OL" if score >= 4 else "EHTIYOT BILAN SOTIB OL",
            })
        elif -1 < dist <= 0:
            results.append({
                "type": "Resistance ga yaqin", "level": res,
                "score": 1, "omillar": ["$" + str(res) + " — kuzat"],
                "signal": "KUZAT",
            })

    for sup in sups:
        dist = (sup - cur) / sup * 100
        if 0 < dist < 3:
            score = 2
            omil  = ["Support yorildi -" + str(round(dist, 1)) + "%"]
            if vol_ratio > 1.5:
                score += 2
                omil.append("Hajm " + str(round(vol_ratio, 1)) + "x yuqori")
            if chg < -2:
                score += 1
                omil.append("Tushish " + str(round(chg, 1)) + "%")
            results.append({
                "type":    "SUPPORT YORILDI",
                "level":   sup, "score": score, "omillar": omil,
                "signal":  "KUCHLI SOT" if score >= 4 else "EHTIYOT BO'L",
            })
        elif -1 < dist <= 0:
            results.append({
                "type": "Support ga yaqin", "level": sup,
                "score": 1, "omillar": ["$" + str(sup) + " — kuzat"],
                "signal": "KUZAT",
            })
    return results


# ── Chart ─────────────────────────────────────────────────────

def draw_chart(ticker, candles, sups, ress, price, trend, breakouts, atr):
    if not MATPLOTLIB_OK or len(candles) < 10:
        return None
    try:
        fig = plt.figure(figsize=(16, 10), facecolor="#0d1117")
        gs  = fig.add_gridspec(3, 1, height_ratios=[4, 1, 1], hspace=0.06)
        ax1 = fig.add_subplot(gs[0])
        ax2 = fig.add_subplot(gs[1], sharex=ax1)
        ax3 = fig.add_subplot(gs[2], sharex=ax1)

        for ax in [ax1, ax2, ax3]:
            ax.set_facecolor("#0d1117")
            ax.tick_params(colors="#8b949e", labelsize=7)
            ax.spines[:].set_color("#21262d")

        opens  = [c["o"] for c in candles]
        highs  = [c["h"] for c in candles]
        lows   = [c["l"] for c in candles]
        closes = [c["c"] for c in candles]
        vols   = [c["v"] for c in candles]

        for i in range(len(candles)):
            o, h, l, c_ = opens[i], highs[i], lows[i], closes[i]
            col = "#26a69a" if c_ >= o else "#ef5350"
            ax1.bar(i, abs(c_ - o) or 0.01, bottom=min(o, c_),
                    color=col, width=0.7, zorder=3, alpha=0.9)
            ax1.plot([i, i], [l, h], color=col, linewidth=0.8, zorder=2)

        if len(closes) >= 20:
            sma20 = np.convolve(closes, np.ones(20) / 20, mode="valid")
            ax1.plot(range(19, len(closes)), sma20, color="#7986cb",
                     linewidth=1.2, label="SMA20", zorder=4, alpha=0.85)
        if len(closes) >= 50:
            sma50 = np.convolve(closes, np.ones(50) / 50, mode="valid")
            ax1.plot(range(49, len(closes)), sma50, color="#ffb300",
                     linewidth=1.2, label="SMA50", zorder=4, alpha=0.85)

        if trend:
            lb = trend["lookback"]
            tx = np.arange(len(candles) - lb, len(candles))
            ty = trend["slope"] * np.arange(lb) + trend["intercept"]
            tc = ("#26a69a" if "Yuqoriga" in trend["direction"] else
                  "#ef5350" if "Pastga" in trend["direction"] else "#90a4ae")
            ax1.plot(tx, ty, color=tc, linewidth=2, linestyle="--",
                     zorder=5, label="Trend", alpha=0.9)
            fx = np.arange(len(candles), len(candles) + 6)
            fy = trend["slope"] * np.arange(lb, lb + 6) + trend["intercept"]
            ax1.plot(fx, fy, color=tc, linewidth=1.5, linestyle=":",
                     zorder=5, alpha=0.45)

        for i, s in enumerate(sups[:4]):
            ax1.axhline(y=s, color="#26a69a", linewidth=1.2,
                        linestyle="--", alpha=0.8, zorder=4)
            ax1.text(len(candles) + 0.3, s, " S" + str(i + 1) + " $" + str(s),
                     color="#26a69a", fontsize=7.5, va="center",
                     fontweight="bold", zorder=6)
        for i, r in enumerate(ress[:4]):
            ax1.axhline(y=r, color="#ef5350", linewidth=1.2,
                        linestyle="--", alpha=0.8, zorder=4)
            ax1.text(len(candles) + 0.3, r, " R" + str(i + 1) + " $" + str(r),
                     color="#ef5350", fontsize=7.5, va="center",
                     fontweight="bold", zorder=6)

        if breakouts:
            for bo in breakouts:
                if "YORILDI" in bo["type"]:
                    col = "#26a69a" if "RESISTANCE" in bo["type"] else "#ef5350"
                    mk  = "^" if "RESISTANCE" in bo["type"] else "v"
                    ax1.scatter([len(candles) - 1], [price.get("price", closes[-1])],
                                color=col, s=250, marker=mk, zorder=8)

        cur = price.get("price", closes[-1])
        ax1.axhline(y=cur, color="#f5a623", linewidth=1.8, linestyle="-", zorder=5)
        ax1.text(0, cur, " $" + str(round(cur, 2)), color="#f5a623",
                 fontsize=9.5, fontweight="bold", va="bottom", zorder=7)
        chg = price.get("change_pct", 0)
        ax1.set_title(
            ticker + "  $" + str(round(cur, 2)) +
            "  (" + str(round(chg, 2)) + "%)  ATR: $" + str(atr),
            color="#26a69a" if chg >= 0 else "#ef5350",
            fontsize=13, fontweight="bold", pad=10, loc="left"
        )
        ax1.legend(loc="upper left", fontsize=8, facecolor="#161b22",
                   labelcolor="white", framealpha=0.9, edgecolor="#30363d")
        ax1.set_xlim(-1, len(candles) + 8)
        ax1.yaxis.set_label_position("right")
        ax1.yaxis.tick_right()

        avg_vol = np.mean(vols) if vols else 1
        for i, (o, c_, v) in enumerate(zip(opens, closes, vols)):
            col   = "#26a69a" if c_ >= o else "#ef5350"
            alpha = min(1.0, 0.35 + 0.65 * v / (avg_vol * 2))
            ax2.bar(i, v, color=col, width=0.7, alpha=alpha)
        ax2.axhline(y=avg_vol, color="#90a4ae", linewidth=0.8,
                    linestyle="--", alpha=0.6)
        ax2.set_ylabel("Vol", color="#8b949e", fontsize=7)
        ax2.yaxis.set_major_formatter(
            mticker.FuncFormatter(
                lambda x, _: str(round(x / 1e6)) + "M" if x >= 1e6
                else str(round(x / 1e3)) + "K"
            )
        )
        ax2.yaxis.set_label_position("right")
        ax2.yaxis.tick_right()

        if len(closes) >= 28:
            deltas = np.diff(closes)
            gains  = np.where(deltas > 0, deltas, 0)
            losses = np.where(deltas < 0, -deltas, 0)
            ag     = np.convolve(gains,  np.ones(14) / 14, mode="valid")
            al     = np.convolve(losses, np.ones(14) / 14, mode="valid")
            rs     = np.where(al != 0, ag / al, 100)
            rsi    = 100 - 100 / (1 + rs)
            rx     = range(14 + 13, len(closes))
            ax3.plot(list(rx), rsi, color="#ce93d8", linewidth=1.2, zorder=3)
            ax3.axhline(y=70, color="#ef5350", linewidth=0.7,
                        linestyle="--", alpha=0.7)
            ax3.axhline(y=30, color="#26a69a", linewidth=0.7,
                        linestyle="--", alpha=0.7)
            ax3.fill_between(list(rx), rsi, 70, where=rsi >= 70,
                             alpha=0.12, color="#ef5350")
            ax3.fill_between(list(rx), rsi, 30, where=rsi <= 30,
                             alpha=0.12, color="#26a69a")
            ax3.set_ylim(0, 100)
            ax3.set_ylabel("RSI", color="#8b949e", fontsize=7)
            ax3.yaxis.set_label_position("right")
            ax3.yaxis.tick_right()

        plt.setp(ax1.get_xticklabels(), visible=False)
        plt.setp(ax2.get_xticklabels(), visible=False)
        fig.text(0.01, 0.005,
                 "Stock Signal Bot v7.0 | " + ticker + " | " +
                 datetime.now().strftime("%d.%m.%Y %H:%M"),
                 color="#484f58", fontsize=7)

        buf = io.BytesIO()
        plt.savefig(buf, format="png", dpi=130,
                    bbox_inches="tight", facecolor="#0d1117")
        buf.seek(0)
        plt.close(fig)
        return buf
    except Exception as e:
        logging.error("Chart xato: " + str(e))
        try:
            plt.close("all")
        except Exception:
            pass
        return None


# ── TradingView ───────────────────────────────────────────────

def get_tv(ticker):
    url     = "https://scanner.tradingview.com/america/scan"
    payload = {
        "symbols": {"tickers": [
            "NASDAQ:" + ticker, "NYSE:" + ticker, "AMEX:" + ticker
        ]},
        "columns": ["Recommend.All", "Recommend.MA", "Recommend.Other",
                    "RSI", "MACD.macd", "MACD.signal", "ADX"]
    }
    result = {"rating": "N/A", "ma": "N/A", "osc": "N/A",
              "rsi": "N/A", "macd": "N/A", "adx": "N/A"}
    try:
        r    = requests.post(url, json=payload, headers=HEADERS, timeout=12)
        data = r.json().get("data", [])
        if data:
            row = data[0].get("d", [])

            def lbl(v):
                if v is None:  return "N/A"
                if v >= 0.5:   return "KUCHLI SOTIB OL"
                if v >= 0.1:   return "SOTIB OL"
                if v > -0.1:   return "NEYTRAL"
                if v > -0.5:   return "SOT"
                return "KUCHLI SOT"

            if len(row) >= 5:
                result["rating"] = lbl(row[0])
                result["ma"]     = lbl(row[1])
                result["osc"]    = lbl(row[2])
                result["rsi"]    = round(row[3], 1) if row[3] else "N/A"
                if row[4] is not None and row[5] is not None:
                    result["macd"] = "Yuqoriga" if row[4] > row[5] else "Pastga"
                if len(row) > 6 and row[6]:
                    result["adx"] = round(row[6], 1)
    except Exception as e:
        logging.warning("TV xato (" + ticker + "): " + str(e))
    return result


# ── Yahoo Finance ─────────────────────────────────────────────

def get_yahoo(ticker):
    result = {"pe": "N/A", "eps": "N/A", "div": "N/A",
              "w52h": "N/A", "w52l": "N/A", "avg_vol": "N/A", "beta": "N/A"}
    try:
        r    = requests.get("https://finance.yahoo.com/quote/" + ticker + "/",
                            headers=HEADERS, timeout=15)
        soup = BeautifulSoup(r.text, "lxml")
        for field, key in [
            ("PE_RATIO", "pe"), ("EPS_RATIO", "eps"),
            ("FIFTY_TWO_WK_HIGH", "w52h"), ("FIFTY_TWO_WK_LOW", "w52l"),
            ("AVERAGE_VOLUME_3MONTH", "avg_vol"), ("BETA_3Y", "beta"),
            ("DIVIDEND_AND_YIELD", "div")
        ]:
            el = soup.find("fin-streamer", {"data-field": field})
            if el:
                result[key] = el.get_text(strip=True)
    except Exception:
        pass
    return result


def get_news(ticker=None, count=6):
    url  = ("https://finance.yahoo.com/quote/" + ticker + "/news/"
            if ticker else "https://finance.yahoo.com/news/")
    news = []
    try:
        r    = requests.get(url, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(r.text, "lxml")
        for art in soup.find_all("h3", limit=count * 2):
            a = art.find("a")
            if a and len(a.get_text(strip=True)) > 15:
                title = a.get_text(strip=True)
                href  = a.get("href", "")
                if href and not href.startswith("http"):
                    href = "https://finance.yahoo.com" + href
                news.append({"title": title, "url": href})
            if len(news) >= count:
                break
    except Exception:
        pass
    return news


# ── Finviz ────────────────────────────────────────────────────

def get_finviz(ticker):
    result = {"industry": "N/A", "country": "N/A",
              "target": "N/A", "recom": "N/A", "news": []}
    try:
        r    = requests.get("https://finviz.com/quote.ashx?t=" + ticker,
                            headers=HEADERS, timeout=15)
        soup = BeautifulSoup(r.text, "lxml")
        cells  = soup.select("td.snapshot-td2")
        labels = soup.select("td.snapshot-td2-cp")
        data   = {l.get_text(strip=True): c.get_text(strip=True)
                  for l, c in zip(labels, cells)}
        result.update({
            "industry": data.get("Industry", "N/A"),
            "country":  data.get("Country",  "N/A"),
            "target":   data.get("Target Price", "N/A"),
            "recom":    data.get("Recom", "N/A"),
        })
        for row in soup.select("table.fullview-news-outer tr")[:4]:
            a = row.find("a", class_="tab-link-news")
            if a:
                result["news"].append({
                    "title": a.get_text(strip=True),
                    "url":   a.get("href", ""),
                })
    except Exception:
        pass
    return result


# ── IPO ───────────────────────────────────────────────────────

def get_ipos():
    ipos = []
    try:
        r    = requests.get("https://api.nasdaq.com/api/ipo/calendar",
                            headers=HEADERS, timeout=15)
        data = r.json().get("data", {})
        for ipo in data.get("upcoming", {}).get("upcomingTable", {}).get("rows", [])[:6]:
            ipos.append({
                "nomi":  ipo.get("companyName", "N/A"),
                "ticker": ipo.get("proposedTickerSymbol", "N/A"),
                "birja":  ipo.get("proposedExchange", "N/A"),
                "narx":   ipo.get("priceRangeLow", "") + "-" + ipo.get("priceRangeHigh", ""),
                "sana":   ipo.get("expectedPriceDate", "N/A"),
                "holat":  "Kutilmoqda",
            })
        for ipo in data.get("recent", {}).get("recentTable", {}).get("rows", [])[:4]:
            ipos.append({
                "nomi":      ipo.get("companyName", "N/A"),
                "ticker":    ipo.get("proposedTickerSymbol", "N/A"),
                "ipo_narxi": ipo.get("ipoPrice", "N/A"),
                "hozir":     ipo.get("currentPrice", "N/A"),
                "daromad":   ipo.get("pctChange", "N/A"),
                "sana":      ipo.get("pricedDate", "N/A"),
                "holat":     "Yangi",
            })
    except Exception as e:
        logging.warning("IPO xato: " + str(e))
    return ipos


def ipo_xabari(ipos):
    if not ipos:
        return "IPO ma'lumotlari topilmadi."
    now   = datetime.now().strftime("%d.%m.%Y %H:%M")
    lines = ["━━━━━━━━━━━━━━━━━━━━",
             "🚀 <b>IPO YANGILIKLARI</b>",
             "🕐 " + now,
             "━━━━━━━━━━━━━━━━━━━━\n"]
    for ipo in ipos:
        if ipo["holat"] == "Kutilmoqda":
            lines.append(
                "🗓 <b>" + ipo["nomi"] + "</b> (" + ipo["ticker"] + ")\n"
                "  🏦 " + ipo["birja"] + " | 💰 $" + ipo["narx"] + " | 📅 " + ipo["sana"] + "\n"
            )
        else:
            try:
                pct = float(str(ipo.get("daromad", "0")).replace("%", "").replace("+", "") or 0)
            except Exception:
                pct = 0
            emoji = "🟢" if pct >= 0 else "🔴"
            lines.append(
                emoji + " <b>" + ipo["nomi"] + "</b> (" + ipo["ticker"] + ")\n"
                "  💰 IPO: $" + str(ipo.get("ipo_narxi", "N/A")) +
                " → Hozir: $" + str(ipo.get("hozir", "N/A")) + "\n"
                "  📊 " + str(ipo.get("daromad", "N/A")) + "% | 📅 " + ipo["sana"] + "\n"
            )
    lines.append("\n<i>⚠️ Moliyaviy maslahat emas.</i>")
    return "\n".join(lines)


# ── Telegram ──────────────────────────────────────────────────

def send_msg(text, chat_id=None, markup=None):
    cid    = chat_id or TELEGRAM_CHAT_ID
    url    = "https://api.telegram.org/bot" + TELEGRAM_TOKEN + "/sendMessage"
    chunks = [text[i:i+4000] for i in range(0, len(text), 4000)]
    for i, chunk in enumerate(chunks):
        payload = {
            "chat_id":                  cid,
            "text":                     chunk,
            "parse_mode":               "HTML",
            "disable_web_page_preview": True,
        }
        if markup and i == len(chunks) - 1:
            payload["reply_markup"] = json.dumps(markup)
        try:
            r = requests.post(url, json=payload, timeout=15)
            if r.status_code != 200:
                payload.pop("parse_mode", None)
                requests.post(url, json=payload, timeout=15)
        except Exception as e:
            logging.error("Xabar xatosi: " + str(e))
        time.sleep(0.4)


def send_photo(buf, caption, chat_id=None, markup=None):
    cid = chat_id or TELEGRAM_CHAT_ID
    url = "https://api.telegram.org/bot" + TELEGRAM_TOKEN + "/sendPhoto"
    try:
        files   = {"photo": ("chart.png", buf, "image/png")}
        payload = {"chat_id": cid, "caption": caption[:1024], "parse_mode": "HTML"}
        if markup:
            payload["reply_markup"] = json.dumps(markup)
        requests.post(url, data=payload, files=files, timeout=30)
    except Exception as e:
        logging.error("Rasm xatosi: " + str(e))


def asosiy_menu():
    return {"inline_keyboard": [
        [{"text": "📊 Signal",   "callback_data": "signal"},
         {"text": "☪️ Halol",    "callback_data": "halol"}],
        [{"text": "🚀 IPO",      "callback_data": "ipo"},
         {"text": "📰 Yangilik", "callback_data": "yangilik"}],
        [{"text": "⚡ Breakout", "callback_data": "breakout"}],
    ]}


def aksiya_menu(ticker):
    return {"inline_keyboard": [
        [{"text": "📺 TradingView",
          "url": "https://www.tradingview.com/chart/?symbol=" + ticker},
         {"text": "☪️ Musaffa",
          "url": "https://musaffa.com/stock/" + ticker}],
        [{"text": "🔄 Yangilash",   "callback_data": "yangi_" + ticker},
         {"text": "📰 Yangiliklar", "callback_data": "xabar_" + ticker}],
    ]}


# ── Tahlil xabari ─────────────────────────────────────────────

def tahlil_xabari(ticker, price, details, tech, yahoo, finviz, tv,
                  sups, ress, halal, trend, breakouts, atr, ai_text):
    c   = price.get("price", 0)
    o   = price.get("open", 0)
    h   = price.get("high", 0)
    l   = price.get("low", 0)
    v   = price.get("volume", 0)
    vw  = price.get("vwap", c)
    chg = price.get("change_pct", 0)
    vol_usd = v * (c or 1)
    cap_b   = details["market_cap"] / 1e9
    rsi     = tech.get("rsi")
    sma50   = tech.get("sma50")
    sma200  = tech.get("sma200")

    sup_str = " | ".join(["$" + str(s) for s in sups[:3]]) or "Aniqlanmadi"
    res_str = " | ".join(["$" + str(r) for r in ress[:3]]) or "Aniqlanmadi"
    tdir    = trend["direction"] if trend else "N/A"

    bo_text = ""
    if breakouts:
        strong = [b for b in breakouts if b["score"] >= 3]
        if strong:
            bo_text = "\n\n⚡ <b>BREAKOUT SIGNALI</b>\n"
            for bo in strong:
                bo_text += (
                    "  " + bo["type"] + " — $" + str(bo["level"]) + "\n"
                    "  " + bo["signal"] + "\n"
                    "  " + " | ".join(bo["omillar"]) + "\n"
                )

    h_line = (
        "  " + h_emoji(halal["final"]) + "\n"
        "  Musaffa: " + h_emoji(halal["musaffa"]) + "\n"
        "  Akooda:  " + h_emoji(halal["akooda"]) + "\n"
        "  🔗 <a href='" + halal["musaffa_url"] + "'>Musaffa da ko'rish</a>"
    )

    desc = details.get("description", "")
    now  = datetime.now().strftime("%d.%m.%Y %H:%M")

    ai_block = ("\n\n🤖 <b>AI tahlili (o'zbekcha)</b>\n" + ai_text) if ai_text else ""

    return (
        "━━━━━━━━━━━━━━━━━━━━\n"
        "📊 <b>" + ticker + "</b> — " + details["name"] + "\n"
        "🏭 " + details["sector"] + " | " + finviz.get("industry", "N/A") + "\n"
        "🌍 " + finviz.get("country", "N/A") + " | 🕐 " + now + "\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "📝 <b>Kompaniya haqida</b>\n"
        "<i>" + desc[:280] + ("..." if len(desc) > 280 else "") + "</i>\n\n"
        "💰 <b>Narx</b>\n"
        "  💵 Joriy: <b>$" + str(round(c, 2)) + "</b>  (" + str(round(chg, 2)) + "%)\n"
        "  Ochilish: $" + str(round(o, 2)) + " | VWAP: $" + str(round(vw, 2)) + "\n"
        "  Yuqori: $" + str(round(h, 2)) + " | Past: $" + str(round(l, 2)) + "\n"
        "  52 hafta: $" + str(yahoo.get("w52h", "N/A")) + " / $" + str(yahoo.get("w52l", "N/A")) + "\n\n"
        "📦 <b>Hajm</b>\n"
        "  Bugungi: <b>$" + str(round(vol_usd / 1e6, 1)) + " mln</b>"
        " | O'rtacha: " + str(yahoo.get("avg_vol", "N/A")) + "\n\n"
        "🏦 <b>Fundamental</b>\n"
        "  Bozor kap: <b>$" + str(round(cap_b, 1)) + " mlrd</b>\n"
        "  P/E: " + str(yahoo.get("pe", "N/A")) + " | EPS: " + str(yahoo.get("eps", "N/A")) + "\n"
        "  Beta: " + str(yahoo.get("beta", "N/A")) + " | Div: " + str(yahoo.get("div", "N/A")) + "\n"
        "  Xodimlar: " + str(details["employees"]) + "\n\n"
        "📐 <b>Texnik tahlil</b>\n"
        "  RSI(14): " + str(rsi or "N/A") + "\n"
        "  SMA50:  $" + str(sma50 or "N/A") + "\n"
        "  SMA200: $" + str(sma200 or "N/A") + "\n"
        "  ATR: $" + str(atr) + " | Trend: " + tdir + "\n\n"
        "📏 <b>Support & Resistance</b>\n"
        "  🟢 Support:    " + sup_str + "\n"
        "  🔴 Resistance: " + res_str + "\n"
        + bo_text + "\n\n"
        "📺 <b>TradingView</b>\n"
        "  Umumiy: " + tv.get("rating", "N/A") + " | MACD: " + tv.get("macd", "N/A") + "\n\n"
        "☪️ <b>Halollik holati</b>\n"
        + h_line + "\n\n"
        "🎯 <b>Yakuniy signal</b>\n"
        "  " + ("🟢 SOTIB OL" if chg >= 0 else "🔴 SOT") + "\n"
        "  Narx maqsadi: $" + str(finviz.get("target", "N/A")) +
        " | Analitik: " + str(finviz.get("recom", "N/A"))
        + ai_block + "\n\n"
        "<i>⚠️ Moliyaviy maslahat emas.</i>"
    )


# ── Ticker tahlil ─────────────────────────────────────────────

def ticker_tahlil(ticker, chat_id):
    ticker = ticker.upper().strip()
    send_msg(
        "🔍 <b>" + ticker + "</b> tahlil boshlanmoqda...\n"
        "⏳ Polygon • TV • Yahoo • Finviz • Musaffa • AI",
        chat_id
    )

    price = get_price(ticker)
    if not price or price.get("price", 0) == 0:
        send_msg("❌ <b>" + ticker + "</b> topilmadi.", chat_id)
        return
    time.sleep(13)

    details   = get_details(ticker);     time.sleep(13)
    tech      = get_technicals(ticker);  time.sleep(2)
    candles   = get_candles(ticker, 90)
    sups, ress = calc_sr(candles)
    trend      = calc_trend(candles) if candles else None
    atr        = calc_atr(candles)
    breakouts  = detect_breakout(candles, sups, ress, price)
    time.sleep(13)
    tv         = get_tv(ticker);     time.sleep(2)
    yahoo      = get_yahoo(ticker);  time.sleep(2)
    finviz     = get_finviz(ticker); time.sleep(2)
    halal      = get_halal(ticker);  time.sleep(2)

    send_msg("🤖 AI tahlil qilinmoqda...", chat_id)
    ai_text = ai_tahlil(ticker, price, details, tech, sups, ress,
                        trend, breakouts, atr, halal)

    chart = draw_chart(ticker, candles, sups, ress, price, trend, breakouts, atr)

    sup_str = " | ".join(["$" + str(s) for s in sups[:2]]) or "N/A"
    res_str = " | ".join(["$" + str(r) for r in ress[:2]]) or "N/A"
    caption = (
        "<b>" + ticker + "</b> — " + details["name"] + "\n"
        "💵 $" + str(round(price.get("price", 0), 2)) +
        "  (" + str(round(price.get("change_pct", 0), 2)) + "%)\n"
        "🟢 S: " + sup_str + "\n"
        "🔴 R: " + res_str + "\n"
        "📈 " + (trend["direction"] if trend else "N/A") +
        " | ☪️ " + h_emoji(halal["final"])
    )

    if chart:
        send_photo(chart, caption, chat_id, aksiya_menu(ticker))
    else:
        send_msg(
            "📺 <a href='https://www.tradingview.com/chart/?symbol=" +
            ticker + "'>TradingView — " + ticker + "</a>",
            chat_id
        )

    if breakouts:
        for bo in breakouts:
            if bo["score"] >= 4:
                send_msg(
                    "⚡ <b>KUCHLI BREAKOUT!</b>\n\n"
                    "📊 <b>" + ticker + "</b>\n"
                    "  " + bo["type"] + " — $" + str(bo["level"]) + "\n"
                    "  " + bo["signal"] + "\n\n"
                    "✅ " + " | ".join(bo["omillar"]),
                    chat_id
                )

    text = tahlil_xabari(ticker, price, details, tech, yahoo, finviz, tv,
                         sups, ress, halal, trend, breakouts, atr, ai_text)
    send_msg(text, chat_id, aksiya_menu(ticker))

    all_news = finviz.get("news", []) + get_news(ticker, count=3)
    if all_news:
        send_msg(
            "📰 <b>" + ticker + " YANGILIKLARI</b>\n\n" + news_html(all_news, 5),
            chat_id
        )


# ── Skreener ──────────────────────────────────────────────────

def skreener(halol_only=False, breakout_only=False):
    tag = "HALOL " if halol_only else "BREAKOUT " if breakout_only else ""
    logging.info("Skreener: " + tag)
    signals = []

    for ticker in WATCHLIST:
        price = get_price(ticker)
        if not price or price.get("price", 0) == 0:
            time.sleep(13); continue

        chg     = price.get("change_pct", 0)
        c       = price.get("price", 0)
        vol_usd = price.get("volume", 0) * c

        if vol_usd < MIN_VOLUME_USD:
            time.sleep(13); continue
        if not breakout_only and not (MIN_CHANGE_PCT <= abs(chg) <= MAX_CHANGE_PCT):
            time.sleep(13); continue

        details = get_details(ticker); time.sleep(13)
        if details["market_cap"] < MIN_MARKET_CAP:
            continue

        tv      = get_tv(ticker); time.sleep(2)
        candles = get_candles(ticker, 60)
        sups, ress = calc_sr(candles)
        trend   = calc_trend(candles) if candles else None
        breakouts = detect_breakout(candles, sups, ress, price)
        time.sleep(13)

        if halol_only:
            halal = get_halal(ticker); time.sleep(2)
            if halal["final"] == "HAROM":
                continue

        if breakout_only and not breakouts:
            continue

        sabablar = []
        if abs(chg) > 5:            sabablar.append("Kuchli harakat")
        if vol_usd > 10_000_000:    sabablar.append("Yuqori hajm")
        if "SOTIB OL" in tv.get("rating", ""):
            sabablar.append("TV: BUY")
        if breakouts:               sabablar.append(breakouts[0]["type"])
        if trend and "Yuqoriga" in trend["direction"]:
            sabablar.append("Uptrend")

        signals.append({
            "ticker":   ticker,
            "nomi":     details["name"],
            "signal":   "BUY" if chg > 0 else "SELL",
            "narx":     c,
            "chg":      chg,
            "vol_usd":  vol_usd,
            "cap":      details["market_cap"],
            "tv":       tv.get("rating", "N/A"),
            "trend":    trend["direction"] if trend else "N/A",
            "breakout": breakouts[0]["type"] if breakouts else "—",
            "sabab":    " | ".join(sabablar) or "Mezon bajarildi",
        })
        logging.info("  " + ticker + " " + str(round(chg, 1)) + "%")
        time.sleep(13)

    if signals:
        signals.sort(key=lambda x: abs(x["chg"]), reverse=True)
        now       = datetime.now().strftime("%d.%m.%Y %H:%M")
        ai_xulosa = ai_signal_xulosa(signals)
        lines = [
            "━━━━━━━━━━━━━━━━━━━━",
            "🤖 <b>AVTOMATIK " + tag + "SIGNAL</b>",
            "🕐 " + now,
            "Topilgan: <b>" + str(len(signals)) + " ta aksiya</b>",
            "━━━━━━━━━━━━━━━━━━━━\n",
        ]
        for s in signals[:10]:
            emoji = "🟢" if s["signal"] == "BUY" else "🔴"
            amal  = "SOTIB OL" if s["signal"] == "BUY" else "SOT"
            cap_b = s["cap"] / 1e9
            lines.append(
                emoji + " <b>" + s["ticker"] + "</b> — " + s["nomi"] + "\n"
                "  💵 $" + str(round(s["narx"], 2)) +
                "  (" + str(round(s["chg"], 1)) + "%)\n"
                "  📦 $" + str(round(s["vol_usd"] / 1e6, 1)) + " mln" +
                "  🏦 $" + str(round(cap_b, 1)) + " mlrd\n"
                "  📈 " + s["trend"] + " | ⚡ " + s["breakout"] + "\n"
                "  📺 " + s["tv"] + "\n"
                "  🎯 <b>" + amal + "</b> — " + s["sabab"] + "\n"
            )
        if ai_xulosa:
            lines.append(ai_xulosa)
        lines.append("\n<i>⚠️ Moliyaviy maslahat emas.</i>")
        send_msg("\n".join(lines), markup=asosiy_menu())
    else:
        send_msg("📊 " + tag + "Hozir shart bajargan aksiya topilmadi.")


# ── Polling ───────────────────────────────────────────────────

def polling():
    offset = None
    logging.info("Xabarlar tinglanmoqda...")

    while True:
        try:
            r = requests.get(
                "https://api.telegram.org/bot" + TELEGRAM_TOKEN + "/getUpdates",
                params={"timeout": 30, "offset": offset,
                        "allowed_updates": ["message", "callback_query"]},
                timeout=35
            )
            updates = r.json().get("result", [])

            for upd in updates:
                offset = upd["update_id"] + 1

                if "callback_query" in upd:
                    cb      = upd["callback_query"]
                    data    = cb.get("data", "")
                    chat_id = str(cb["message"]["chat"]["id"])
                    requests.post(
                        "https://api.telegram.org/bot" + TELEGRAM_TOKEN + "/answerCallbackQuery",
                        json={"callback_query_id": cb["id"], "text": "⏳"},
                        timeout=5
                    )
                    if data == "signal":
                        threading.Thread(target=skreener, daemon=True).start()
                    elif data == "halol":
                        send_msg("☪️ Halol aksiyalar tekshirilmoqda...", chat_id)
                        threading.Thread(
                            target=lambda: skreener(halol_only=True), daemon=True
                        ).start()
                    elif data == "ipo":
                        send_msg("🚀 IPO yuklanmoqda...", chat_id)
                        threading.Thread(
                            target=lambda c=chat_id: send_msg(ipo_xabari(get_ipos()), c),
                            daemon=True
                        ).start()
                    elif data == "yangilik":
                        send_msg("📰 Yangiliklar yuklanmoqda...", chat_id)
                        def send_yangilik_cb(c=chat_id):
                            news = get_news(count=8)
                            send_msg(
                                "<b>📰 MOLIYAVIY YANGILIKLAR</b>\n\n" + news_html(news, 8), c
                            )
                        threading.Thread(target=send_yangilik_cb, daemon=True).start()
                    elif data == "breakout":
                        send_msg("⚡ Breakout tekshirilmoqda...", chat_id)
                        threading.Thread(
                            target=lambda: skreener(breakout_only=True), daemon=True
                        ).start()
                    elif data.startswith("yangi_"):
                        tkr = data.replace("yangi_", "")
                        threading.Thread(
                            target=ticker_tahlil, args=(tkr, chat_id), daemon=True
                        ).start()
                    elif data.startswith("xabar_"):
                        tkr = data.replace("xabar_", "")
                        def send_xabar(t=tkr, c=chat_id):
                            news = get_news(t, count=5)
                            send_msg(
                                "<b>📰 " + t + " YANGILIKLARI</b>\n\n" + news_html(news, 5), c
                            )
                        threading.Thread(target=send_xabar, daemon=True).start()
                    continue

                msg     = upd.get("message", {})
                text    = msg.get("text", "").strip()
                chat_id = str(msg.get("chat", {}).get("id", ""))
                if not text or not chat_id:
                    continue

                logging.info("'" + text + "' — " + chat_id)

                if text in ("/start", "/help"):
                    send_msg(
                        "━━━━━━━━━━━━━━━━━━━━\n"
                        "👋 <b>Stock Signal Bot v7.0</b>\n"
                        "🤖 AI • Polygon • TV • Yahoo • Musaffa\n"
                        "━━━━━━━━━━━━━━━━━━━━\n\n"
                        "📌 <b>Qanday ishlatish:</b>\n"
                        "  • Ticker yozing: <code>AAPL</code>, <code>NVDA</code>\n"
                        "  • Istalgan savol: <i>TSLA haqida nima deysiz?</i>\n"
                        "  • /signal — Signallar\n"
                        "  • /halol  — Halol aksiyalar\n"
                        "  • /ipo    — IPO yangiliklari\n"
                        "  • /yangilik — Yangiliklar\n\n"
                        "🤖 AI O'ZBEK TILIDA tushuntiradi\n"
                        "☪️ Musaffa.com + Akooda.com halollik\n"
                        "⚡ Breakout + Trendline + S/R tahlili\n\n"
                        "⬇️ Tugmalar:",
                        chat_id, asosiy_menu()
                    )
                elif text == "/signal":
                    send_msg("🔍 Signal tekshirilmoqda...", chat_id)
                    threading.Thread(target=skreener, daemon=True).start()
                elif text in ("/halol", "/halal"):
                    send_msg("☪️ Halol aksiyalar...", chat_id)
                    threading.Thread(
                        target=lambda: skreener(halol_only=True), daemon=True
                    ).start()
                elif text == "/ipo":
                    send_msg("🚀 IPO yuklanmoqda...", chat_id)
                    threading.Thread(
                        target=lambda c=chat_id: send_msg(ipo_xabari(get_ipos()), c),
                        daemon=True
                    ).start()
                elif text in ("/yangilik", "/news"):
                    send_msg("📰 Yangiliklar yuklanmoqda...", chat_id)
                    def send_yn(c=chat_id):
                        news = get_news(count=8)
                        send_msg(
                            "<b>📰 MOLIYAVIY YANGILIKLAR</b>\n\n" + news_html(news, 8), c
                        )
                    threading.Thread(target=send_yn, daemon=True).start()
                elif text == "/breakout":
                    send_msg("⚡ Breakout...", chat_id)
                    threading.Thread(
                        target=lambda: skreener(breakout_only=True), daemon=True
                    ).start()
                elif text.startswith("/"):
                    send_msg("❓ Noma'lum buyruq. /help yozing.", chat_id)
                elif re.match(r"^[A-Za-z]{1,6}$", text):
                    threading.Thread(
                        target=ticker_tahlil, args=(text, chat_id), daemon=True
                    ).start()
                else:
                    send_msg("🤖 AI javob tayyorlanmoqda...", chat_id)
                    def send_ai(t=text, c=chat_id):
                        javob = ai_savol(c, t)
                        send_msg("🤖 <b>AI javobi:</b>\n\n" + javob, c)
                    threading.Thread(target=send_ai, daemon=True).start()

        except Exception as e:
            logging.error("Polling xato: " + str(e))
            time.sleep(5)


# ── Main ──────────────────────────────────────────────────────

def main():
    logging.info("Stock Signal Bot v7.0 ishga tushdi")

    schedule.every(4).hours.do(skreener)
    schedule.every().day.at("09:35").do(skreener)
    schedule.every().day.at("16:05").do(skreener)
    schedule.every().day.at("08:00").do(
        lambda: send_msg(
            "<b>🌅 ERTALABKI YANGILIKLAR</b>\n\n" + news_html(get_news(count=6), 6)
        )
    )

    threading.Thread(
        target=lambda: [(schedule.run_pending(), time.sleep(60))
                        for _ in iter(int, 1)],
        daemon=True
    ).start()

    send_msg(
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🤖 <b>Stock Signal Bot v7.0 ishga tushdi!</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "✅ Real vaqt narxlar\n"
        "✅ 🤖 OpenAI GPT-4o-mini — O'zbek tilida tahlil\n"
        "✅ Istalgan savol — AI javob beradi\n"
        "✅ Musaffa.com + Akooda.com ☪️\n"
        "✅ Trendline + S/R + Breakout\n"
        "✅ TradingView + Yahoo + Finviz\n\n"
        "💡 <code>AAPL</code> yozing yoki savol bering!",
        markup=asosiy_menu()
    )

    polling()


if __name__ == "__main__":
    main()
