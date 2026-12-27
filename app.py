import os
import threading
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
    if expiration_sec in (10, 15):
        return {
            "label": f"{expiration_sec} сек",
            "interval": "1m",
            "period": "1d",
            "ema_fast": 3,
            "ema_slow": 8,
            "rsi_period": 5,
            "rsi_buy": 25,
            "rsi_sell": 75,
            "bb_period": 10,
        }
    elif expiration_sec == 60:
        return {
            "label": "1 мин",
            "interval": "1m",
            "period": "1d",
            "ema_fast": 5,
            "ema_slow": 13,
            "rsi_period": 7,
            "rsi_buy": 30,
            "rsi_sell": 70,
            "bb_period": 14,
        }
    elif expiration_sec == 180:
        return {
            "label": "3 мин",
            "interval": "1m",
            "period": "1d",
            "ema_fast": 9,
            "ema_slow": 21,
            "rsi_period": 14,
            "rsi_buy": 35,
            "rsi_sell": 65,
            "bb_period": 20,
        }
    else:
        return {
            "label": "5 мин",
            "interval": "5m",
            "period": "5d",
            "ema_fast": 9,
            "ema_slow": 21,
            "rsi_period": 14,
            "rsi_buy": 35,
            "rsi_sell": 65,
            "bb_period": 20,
        }

def analyze_pair(pair_name, expiration_sec):
    symbol = FOREX_PAIRS.get(pair_name)
    if not symbol:
        return {"error": "Неизвестная валютная пара."}

    cfg = get_strategy_params(expiration_sec)

    data = yf.download(
        tickers=symbol,
        period=cfg["period"],
        interval=cfg["interval"],
        progress=False,
        auto_adjust=False,
        threads=False,
    )

    if data is None or data.empty or len(data) < 25:
        return {"error": "Нет котировок от Yahoo Finance. Возможно, сейчас выходные (рынок закрыт) или сбой сети."}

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

    c_last = float(close.iloc[-1])
    o_last = float(open_p.iloc[-1])
    h_last = float(high.iloc[-1])
    l_last = float(low.iloc[-1])

    ef_last, es_last = float(ema_f.iloc[-1]), float(ema_s.iloc[-1])
    rsi_last = float(rsi.iloc[-1])
    k_last, d_last = float(stoch_k.iloc[-1]), float(stoch_d.iloc[-1])
    hist_last, hist_prev = float(macd_hist.iloc[-1]), float(macd_hist.iloc[-2])
    atr_last = float(atr.iloc[-1])
    bb_up_last, bb_low_last = float(bb_upper.iloc[-1]), float(bb_lower.iloc[-1])

    atr_multiplier = 3.0 if expiration_sec in (10, 15) else 2.2
    candle_size = h_last - l_last
    if atr_last > 0 and candle_size > (atr_last * atr_multiplier):
        return {
            "direction": "WAIT",
            "confidence": 0,
            "price": round(c_last, 5),
            "expiration": cfg["label"],
            "score": "0/5",
            "details": "Аномальная свеча по ATR — высокий риск резкого отката.",
        }

    up_score, down_score = 0, 0
    reasons_up, reasons_down = [], []

    # 1. EMA
    if ef_last > es_last:
        up_score += 1
        reasons_up.append(f"EMA {cfg['ema_fast']}>{cfg['ema_slow']}")
    elif ef_last < es_last:
        down_score += 1
        reasons_down.append(f"EMA {cfg['ema_fast']}<{cfg['ema_slow']}")

    # 2. RSI
    if rsi_last < cfg["rsi_buy"]:
        up_score += 1
        reasons_up.append(f"RSI {rsi_last:.1f}")
    elif rsi_last > cfg["rsi_sell"]:
        down_score += 1
        reasons_down.append(f"RSI {rsi_last:.1f}")

    # 3. Stochastic
    if k_last < 25 and k_last > d_last:
        up_score += 1
        reasons_up.append("Stoch ↗")
    elif k_last > 75 and k_last < d_last:
        down_score += 1
        reasons_down.append("Stoch ↘")

    # 4. MACD
    if hist_last > hist_prev:
        up_score += 1
        reasons_up.append("MACD +")
    elif hist_last < hist_prev:
        down_score += 1
        reasons_down.append("MACD -")

    # 5. Bollinger Bands
    if c_last <= bb_low_last:
        up_score += 1
        reasons_up.append("Нижняя BB")
    elif c_last >= bb_up_last:
        down_score += 1
        reasons_down.append("Верхняя BB")

    # 6. Фильтр теней свечи (Price Action)
    if candle_size > 0:
        upper_wick = h_last - max(o_last, c_last)
        lower_wick = min(o_last, c_last) - l_last
        if upper_wick / candle_size > 0.55:
            up_score -= 1
        if lower_wick / candle_size > 0.55:
            down_score -= 1

    if up_score >= 2 and up_score > down_score:
        conf = min(95, 52 + up_score * 9)
        return {
            "direction": "BUY",
            "confidence": conf,
            "price": round(c_last, 5),
            "expiration": cfg["label"],
            "score": f"{up_score}/5",
            "details": ", ".join(reasons_up),
        }
    elif down_score >= 2 and down_score > up_score:
        conf = min(95, 52 + down_score * 9)
        return {
            "direction": "SELL",
            "confidence": conf,
            "price": round(c_last, 5),
            "expiration": cfg["label"],
            "score": f"{down_score}/5",
            "details": ", ".join(reasons_down),
        }
    else:
        return {
            "direction": "WAIT",
            "confidence": 40,
            "price": round(c_last, 5),
            "expiration": cfg["label"],
            "score": f"↑{up_score}/5 | ↓{down_score}/5",
            "details": "Рынок во флэте — нет перевеса индикаторов.",
        }

@app.route("/")
def index():
    return render_template("index.html", pairs=list(FOREX_PAIRS.keys()))

@app.route("/api/signal", methods=["POST"])
def get_signal():
    body = request.get_json() or {}
    pair = body.get("pair", "EUR/USD")
    exp_sec = int(body.get("expiration", 180))
    return jsonify(analyze_pair(pair, exp_sec))

@bot.message_handler(commands=["start"])
def send_welcome(message):
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton(text="📊 Открыть Pocket Signal Pro", web_app=WebAppInfo(url=WEBAPP_URL)))
    bot.send_message(
        message.chat.id,
        "Добро пожаловать в *Pocket Signal Pro*!\n\nНажмите кнопку ниже, чтобы выбрать пару, время экспирации (от 10 сек до 5 мин) и получить расчёт по 6 индикаторам.",
        parse_mode="Markdown",
        reply_markup=markup,
    )

def run_bot():
    bot.infinity_polling()

if __name__ == "__main__":
    threading.Thread(target=run_bot, daemon=True).start()
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
