
import os
import threading
from concurrent.futures import ThreadPoolExecutor
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from flask import Flask, render_template, request, jsonify
import yfinance as yf
import pandas as pd

BOT_TOKEN = os.environ.get("BOT_TOKEN", "ВАШ_ТОКЕН_ОТ_BOTFATHER")
WEBAPP_URL = os.environ.get("WEBAPP_URL", "https://onrender.com")

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

FOREX_PAIRS = {
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "USD/JPY": "JPY=X",
    "USD/CHF": "CHF=X",
    "AUD/USD": "AUDUSD=X",
    "USD/CAD": "CAD=X",
    "NZD/USD": "NZDUSD=X",
    "EUR/GBP": "EURGBP=X",
    "EUR/JPY": "EURJPY=X",
    "GBP/JPY": "GBPJPY=X",
    "EUR/AUD": "EURAUD=X",
    "EUR/CAD": "EURCAD=X",
    "EUR/CHF": "EURCHF=X",
    "GBP/AUD": "GBPAUD=X",
    "GBP/CAD": "GBPCAD=X",
    "GBP/CHF": "GBPCHF=X",
    "AUD/JPY": "AUDJPY=X",
    "AUD/CAD": "AUDCAD=X",
    "AUD/CHF": "AUDCHF=X",
    "AUD/NZD": "AUDNZD=X",
    "CAD/JPY": "CADJPY=X",
    "CAD/CHF": "CADCHF=X",
    "CHF/JPY": "CHFJPY=X",
    "NZD/JPY": "NZDJPY=X",
    "NZD/CAD": "NZDCAD=X",
    "NZD/CHF": "NZDCHF=X",
}

def calc_rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    rs = gain / loss.replace(0, pd.NA)
    return 100 - (100 / (1 + rs))

def calc_stochastic(df, k_period=5, d_period=3):
    low_min = df["Low"].rolling(window=k_period).min()
    high_max = df["High"].rolling(window=k_period).max()
    denom = (high_max - low_min).replace(0, pd.NA)
    k = 100 * ((df["Close"] - low_min) / denom)
    d = k.rolling(window=d_period).mean()
    return k, d

def calc_macd(series, fast=6, slow=13, signal=5):
    ema_fast = series.ewm(span=fast, adjust=False).mean()
    ema_slow = series.ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    hist = macd_line - signal_line
    return macd_line, signal_line, hist

def calc_atr(df, period=14):
    high_low = df["High"] - df["Low"]
    high_close = (df["High"] - df["Close"].shift()).abs()
    low_close = (df["Low"] - df["Close"].shift()).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(window=period).mean()

def get_strategy_params(expiration_sec):
    if expiration_sec == 60:
        return {"label": "1 мин", "ema_fast": 5, "ema_slow": 13, "rsi_period": 7, "bb_period": 14}
    elif expiration_sec == 120:
        return {"label": "2 мин", "ema_fast": 7, "ema_slow": 17, "rsi_period": 10, "bb_period": 18}
    elif expiration_sec == 180:
        return {"label": "3 мин", "ema_fast": 9, "ema_slow": 21, "rsi_period": 14, "bb_period": 20}
    else:
        return {"label": "5 мин", "ema_fast": 15, "ema_slow": 35, "rsi_period": 21, "bb_period": 30}
       def analyze_pair(pair_name, expiration_sec):
    symbol = FOREX_PAIRS.get(pair_name)
    if not symbol:
        return {"pair": pair_name, "direction": "WAIT", "confidence": 0, "details": "Неизвестная пара"}

    cfg = get_strategy_params(expiration_sec)

    try:
        data = yf.download(
            tickers=symbol,
            period="1d",
            interval="1m",
            progress=False,
            auto_adjust=False,
            threads=False,
        )
    except Exception:
        return {"pair": pair_name, "direction": "WAIT", "confidence": 0, "details": "Ошибка загрузки котировок"}

    if data is None or data.empty or len(data) < 42:
        return {"pair": pair_name, "direction": "WAIT", "confidence": 0, "details": "Нет котировок от Yahoo Finance"}

    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)

    close = data["Close"]
    open_p = data["Open"]
    high = data["High"]
    low = data["Low"]

    ema_f = close.ewm(span=cfg["ema_fast"], adjust=False).mean()
    ema_s = close.ewm(span=cfg["ema_slow"], adjust=False).mean()
    rsi = calc_rsi(close, cfg["rsi_period"])

    bb_mid = close.rolling(window=cfg["bb_period"]).mean()
    bb_std = close.rolling(window=cfg["bb_period"]).std()
    bb_upper = bb_mid + (bb_std * 2)
    bb_lower = bb_mid - (bb_std * 2)

    stoch_k, stoch_d = calc_stochastic(data, 5, 3)
    _, _, macd_hist = calc_macd(close, 6, 13, 5)
    atr = calc_atr(data, 14)

    c_closed = float(close.iloc[-2])
    o_closed = float(open_p.iloc[-2])
    h_closed = float(high.iloc[-2])
    l_closed = float(low.iloc[-2])
    c_live = float(close.iloc[-1])

    ef_last, es_last = float(ema_f.iloc[-2]), float(ema_s.iloc[-2])
    rsi_last = float(rsi.iloc[-2])
    k_last, d_last = float(stoch_k.iloc[-2]), float(stoch_d.iloc[-2])
    hist_last, hist_prev = float(macd_hist.iloc[-2]), float(macd_hist.iloc[-3])
    atr_last = float(atr.iloc[-2])
    bb_mid_last = float(bb_mid.iloc[-2])
    bb_up_last, bb_low_last = float(bb_upper.iloc[-2]), float(bb_lower.iloc[-2])

    candle_size = h_closed - l_closed
    if atr_last > 0 and candle_size > (atr_last * 2.1):
        return {
            "pair": pair_name,
            "direction": "WAIT",
            "confidence": 40,
            "price": round(c_live, 5),
            "expiration": cfg["label"],
            "score": "0/5",
            "details": "Аномальный выстрел свечи (ATR).",
        }

    last_4_bull = sum(1 for i in range(-5, -1) if float(close.iloc[i]) > float(open_p.iloc[i]))
    last_4_bear = sum(1 for i in range(-5, -1) if float(close.iloc[i]) < float(open_p.iloc[i]))

    recent_high = float(high.iloc[-31:-1].max())
    recent_low = float(low.iloc[-31:-1].min())
    channel_height = recent_high - recent_low
    near_resistance = channel_height > 0 and (recent_high - c_closed) / channel_height < 0.14
    near_support = channel_height > 0 and (c_closed - recent_low) / channel_height < 0.14

    up_score, down_score = 0, 0
    reasons_up = []
    reasons_down = []

    if ef_last > es_last and c_closed > ef_last and c_live >= c_closed:
        up_score += 1
        reasons_up.append(f"EMA {cfg['ema_fast']}>{cfg['ema_slow']}")
    elif ef_last < es_last and c_closed < ef_last and c_live <= c_closed:
        down_score += 1
        reasons_down.append(f"EMA {cfg['ema_fast']}<{cfg['ema_slow']}")

    if 51 < rsi_last < 71:
        up_score += 1
        reasons_up.append(f"RSI {rsi_last:.0f}↗")
    elif 29 < rsi_last < 49:
        down_score += 1
        reasons_down.append(f"RSI {rsi_last:.0f}↘")

    if k_last > d_last and k_last < 76:
        up_score += 1
        reasons_up.append("Stoch ↗")
    elif k_last < d_last and k_last > 24:
        down_score += 1
        reasons_down.append("Stoch ↘")

    if hist_last > hist_prev and hist_last > 0:
        up_score += 1
        reasons_up.append("MACD +")
    elif hist_last < hist_prev and hist_last < 0:
        down_score += 1
        reasons_down.append("MACD -")

    if bb_mid_last < c_closed < bb_up_last:
        up_score += 1
        reasons_up.append("BB ↗")
    elif bb_low_last < c_closed < bb_mid_last:
        down_score += 1
        reasons_down.append("BB ↘")

    if near_resistance or last_4_bull == 4:
        up_score -= 2
    if near_support or last_4_bear == 4:
        down_score -= 2

    if candle_size > 0:
        upper_wick = h_closed - max(o_closed, c_closed)
        lower_wick = min(o_closed, c_closed) - l_closed
        if upper_wick / candle_size > 0.48:
            up_score -= 1
        if lower_wick / candle_size > 0.48:
            down_score -= 1

    if up_score >= 4 and up_score > down_score:
        conf = 83 if up_score == 4 else 92
        return {
            "pair": pair_name,
            "direction": "BUY",
            "confidence": conf,
            "price": round(c_live, 5),
            "expiration": cfg["label"],
            "score": f"{up_score}/5",
            "details": ", ".join(reasons_up),
        }
    elif down_score >= 4 and down_score > up_score:
        conf = 83 if down_score == 4 else 92
        return {
            "pair": pair_name,
            "direction": "SELL",
            "confidence": conf,
            "price": round(c_live, 5),
            "expiration": cfg["label"],
            "score": f"{down_score}/5",
            "details": ", ".join(reasons_down),
        }
    else:
        best_score = max(0, max(up_score, down_score))
        return {
            "pair": pair_name,
            "direction": "WAIT",
            "confidence": 45 + best_score * 6,
            "price": round(c_live, 5),
            "expiration": cfg["label"],
            "score": f"{best_score}/5",
            "details": f"Лучший результат по паре: {best_score}/5.",
        }

@app.route("/")
def index():
    return render_template("index.html", pairs=list(FOREX_PAIRS.keys()))

@app.route("/api/scan", methods=["POST"])
def scan_pairs():
    body = request.get_json() or {}
    pairs_list = body.get("pairs", ["EUR/USD"])[:8]
    exp_sec = int(body.get("expiration", 120))
    min_conf = int(body.get("min_conf", 75))
    cfg = get_strategy_params(exp_sec)

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda p: analyze_pair(p, exp_sec), pairs_list))

    valid_signals = [r for r in results if r.get("direction") in ("BUY", "SELL") and r.get("confidence", 0) >= min_conf]

    if valid_signals:
        best = max(valid_signals, key=lambda x: x["confidence"])
        return jsonify(best)

    return jsonify({
        "direction": "WAIT",
        "scanned_count": len(pairs_list),
        "expiration": cfg["label"],
        "details": "Ни на одной из выбранных пар сейчас нет чистого входа (4/5 или 5/5). Подождите следующую свечу.",
    })

@bot.message_handler(commands=["start"])
def send_welcome(message):
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton(text="📊 Открыть Pocket Signal Pro", web_app=WebAppInfo(url=WEBAPP_URL)))
    bot.send_message(
        message.chat.id,
        "Добро пожаловать в *Pocket Signal Pro*!\n\nОтметьте до 8 любимых пар звёздочкой и нажмите *«СКАНИРОВАТЬ ВЫБРАННЫЕ»*.",
        parse_mode="Markdown",
        reply_markup=markup,
    )

def run_bot():
    bot.infinity_polling()

if __name__ == "__main__":
    threading.Thread(target=run_bot, daemon=True).start()
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port) 
