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
app = Flask(name)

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

def analyze_pair(pair_name, timeframe_min):
symbol = FOREX_PAIRS.get(pair_name)
if not symbol:
return {"error": "Неизвестная валютная пара."}

dl_interval = "1m" if timeframe_min in (1, 3) else f"{timeframe_min}m"
dl_period = "5d" if dl_interval in ("5m", "15m") else "1d"

data = yf.download(
tickers=symbol,
period=dl_period,
interval=dl_interval,
progress=False,
auto_adjust=False,
threads=False,
)

if data is None or data.empty:
return {"error": "Нет котировок от Yahoo Finance. Возможно, рынок закрыт (выходные) или сбой сети."}

if isinstance(data.columns, pd.MultiIndex):
data.columns = data.columns.get_level_values(0)

if "Close" not in data.columns:
return {"error": "Ошибка формата данных котировок."}

close = data["Close"].dropna()

if timeframe_min == 3:
close = close.resample("3min").last().dropna()

if len(close) < 30:
return {"error": "Недостаточно свечей для расчёта EMA и RSI."}

frame = pd.DataFrame({"close": close})
frame["ema9"] = frame["close"].ewm(span=9, adjust=False).mean()
frame["ema21"] = frame["close"].ewm(span=21, adjust=False).mean()
frame["rsi"] = calc_rsi(frame["close"])

prev, last = frame.iloc[-2], frame.iloc[-1]
price = float(last["close"])
rsi_val = float(last["rsi"])
ema9_val = float(last["ema9"])
ema21_val = float(last["ema21"])

is_crossover_up = prev["ema9"] <= prev["ema21"] and ema9_val > ema21_val
is_crossover_down = prev["ema9"] >= prev["ema21"] and ema9_val < ema21_val

if is_crossover_up and rsi_val < 70:
direction = "BUY (ВВЕРХ)"
status = "Подтверждённое пересечение EMA 9/21 вверх"
confidence = min(94, int(78 + (70 - rsi_val) * 0.3))
elif is_crossover_down and rsi_val > 30:
direction = "SELL (ВНИЗ)"
status = "Подтверждённое пересечение EMA 9/21 вниз"
confidence = min(94, int(78 + (rsi_val - 30) * 0.3))
elif ema9_val > ema21_val and rsi_val < 70:
direction = "BUY (ВВЕРХ)"
status = "Текущий тренд вверх (EMA 9 > EMA 21)"
confidence = min(76, int(60 + (70 - rsi_val) * 0.25))
elif ema9_val < ema21_val and rsi_val > 30:
direction = "SELL (ВНИЗ)"
status = "Текущий тренд вниз (EMA 9 < EMA 21)"
confidence = min(76, int(60 + (rsi_val - 30) * 0.25))
else:
direction = "ОЖИДАНИЕ"
status = "Зона перекупленности/перепроданности RSI — лучше подождать"
confidence = 50
