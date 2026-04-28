import requests
import time
import json
import os
import sys
from datetime import datetime
import hmac
import hashlib

# ============================================================
# KONFIGURASI - Dibaca dari Environment Variables (Railway)
# Set di Railway Dashboard > Variables
# ============================================================
def _env(key, default=""):
    return os.environ.get(key, default)

def _env_int(key, default):
    try:
        return int(os.environ.get(key, default))
    except:
        return default

# Validasi token wajib ada
_token = _env("TELEGRAM_BOT_TOKEN")
_chat  = _env("TELEGRAM_CHAT_ID")
if not _token or not _chat:
    print("[FATAL] TELEGRAM_BOT_TOKEN dan TELEGRAM_CHAT_ID harus diset di environment variables!")
    print("        Pergi ke Railway Dashboard > project > Variables dan tambahkan kedua variabel tersebut.")
    sys.exit(1)

CONFIG = {
    "telegram": {
        "bot_token": _token,
        "chat_id":   _chat,
    },
    "bybit": {
        "api_key":    _env("BYBIT_API_KEY"),
        "api_secret": _env("BYBIT_API_SECRET"),
    },
    "scanner": {
        "top_n_coins":        50,
        "interval_minutes":   _env_int("SCAN_INTERVAL_MINUTES", 15),
        "timeframe":          "240",
        "candle_limit":       100,
    },
    "strategi": {
        "rsi_period":       14,
        "rsi_oversold":     30,
        "rsi_overbought":   70,
        "ema_fast":         20,
        "ema_slow":         50,
        "macd_fast":        12,
        "macd_slow":        26,
        "macd_signal":      9,
        "min_signal_score": _env_int("MIN_SIGNAL_SCORE", 2),
    }
}

# ============================================================
# KALKULASI INDIKATOR
# ============================================================

def calc_ema(prices, period):
    if len(prices) < period:
        return []
    ema = [sum(prices[:period]) / period]
    multiplier = 2 / (period + 1)
    for price in prices[period:]:
        ema.append((price - ema[-1]) * multiplier + ema[-1])
    return ema

def calc_rsi(prices, period=14):
    if len(prices) < period + 1:
        return None
    deltas = [prices[i+1] - prices[i] for i in range(len(prices)-1)]
    gains = [d if d > 0 else 0 for d in deltas]
    losses = [-d if d < 0 else 0 for d in deltas]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100
    rs = avg_gain / avg_loss
    return round(100 - (100 / (1 + rs)), 2)

def calc_macd(prices, fast=12, slow=26, signal=9):
    if len(prices) < slow + signal:
        return None, None, None
    ema_fast = calc_ema(prices, fast)
    ema_slow = calc_ema(prices, slow)
    min_len = min(len(ema_fast), len(ema_slow))
    macd_line = [ema_fast[-(min_len-i)] - ema_slow[-(min_len-i)] for i in range(min_len)]
    signal_line = calc_ema(macd_line, signal)
    if not signal_line:
        return None, None, None
    histogram = macd_line[-1] - signal_line[-1]
    return round(macd_line[-1], 6), round(signal_line[-1], 6), round(histogram, 6)

def calc_volume_spike(volumes, period=20):
    if len(volumes) < period:
        return 1.0
    avg_vol = sum(volumes[-period-1:-1]) / period
    if avg_vol == 0:
        return 1.0
    return round(volumes[-1] / avg_vol, 2)

# ============================================================
# AMBIL DATA DARI BYBIT
# ============================================================

FALLBACK_SYMBOLS = [
    "BTCUSDT","ETHUSDT","SOLUSDT","BNBUSDT","XRPUSDT","DOGEUSDT","ADAUSDT","AVAXUSDT",
    "DOTUSDT","LINKUSDT","MATICUSDT","UNIUSDT","LTCUSDT","BCHUSDT","XLMUSDT","ATOMUSDT",
    "NEARUSDT","FTMUSDT","ALGOUSDT","VETUSDT","ICPUSDT","FILUSDT","HBARUSDT","EGLDUSDT",
    "SANDUSDT","MANAUSDT","AXSUSDT","THETAUSDT","XTZUSDT","EOSUSDT","AAVEUSDT","MKRUSDT",
    "COMPUSDT","CRVUSDT","SUSHIUSDT","YFIUSDT","SNXUSDT","1INCHUSDT","ENJUSDT","CHZUSDT",
    "GALAUSDT","APEUSDT","GMTUSDT","OPUSDT","ARBUSDT","LDOUSDT","RNDRUSDT","INJUSDT",
    "SUIUSDT","SEIUSDT"
]

def get_top_symbols(n=50):
    """Ambil top N koin USDT berdasarkan volume 24h dari Bybit"""
    try:
        headers = {"Content-Type": "application/json"}
        url = "https://api.bybit.com/v5/market/tickers?category=spot"
        r = requests.get(url, timeout=15, headers=headers)
        r.raise_for_status()
        raw = r.text.strip()
        if not raw.startswith("{"):
            raise ValueError(f"Response bukan JSON: {raw[:100]}")
        data = r.json()
        if data.get("retCode") != 0:
            raise ValueError(f"Bybit error: {data.get('retMsg')}")
        tickers = data["result"]["list"]
        usdt_pairs = [
            t for t in tickers
            if t["symbol"].endswith("USDT") and float(t.get("turnover24h", 0) or 0) > 0
        ]
        usdt_pairs.sort(key=lambda x: float(x.get("turnover24h", 0) or 0), reverse=True)
        result = [t["symbol"] for t in usdt_pairs[:n]]
        print(f"  [OK] Berhasil ambil {len(result)} simbol dari Bybit API")
        return result
    except Exception as e:
        print(f"  [WARN] get_top_symbols gagal ({e}), pakai fallback list {len(FALLBACK_SYMBOLS)} koin")
        return FALLBACK_SYMBOLS[:n]

def get_klines(symbol, interval="240", limit=100):
    """Ambil data OHLCV dari Bybit"""
    try:
        url = f"https://api.bybit.com/v5/market/kline?category=spot&symbol={symbol}&interval={interval}&limit={limit}"
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        raw = r.text.strip()
        if not raw.startswith("{"):
            return [], [], [], []
        data = r.json()
        if data.get("retCode") != 0:
            return [], [], [], []
        candles = data["result"]["list"]
        if not candles:
            return [], [], [], []
        candles.reverse()  # oldest first
        closes  = [float(c[4]) for c in candles]
        volumes = [float(c[5]) for c in candles]
        highs   = [float(c[2]) for c in candles]
        lows    = [float(c[3]) for c in candles]
        return closes, highs, lows, volumes
    except Exception:
        return [], [], [], []

# ============================================================
# ANALISIS SINYAL
# ============================================================

def analyze_coin(symbol):
    cfg = CONFIG["strategi"]
    closes, highs, lows, volumes = get_klines(symbol, CONFIG["scanner"]["timeframe"], CONFIG["scanner"]["candle_limit"])
    if len(closes) < 60:
        return None

    rsi = calc_rsi(closes, cfg["rsi_period"])
    macd_val, macd_sig, macd_hist = calc_macd(closes, cfg["macd_fast"], cfg["macd_slow"], cfg["macd_signal"])
    ema_fast_arr = calc_ema(closes, cfg["ema_fast"])
    ema_slow_arr = calc_ema(closes, cfg["ema_slow"])
    vol_spike = calc_volume_spike(volumes)

    if not all([rsi, macd_val, ema_fast_arr, ema_slow_arr]):
        return None

    ema_fast = ema_fast_arr[-1]
    ema_slow = ema_slow_arr[-1]
    current_price = closes[-1]

    # Hitung support & resistance sederhana (swing high/low 20 candle terakhir)
    recent_highs = highs[-20:]
    recent_lows = lows[-20:]
    resistance = max(recent_highs)
    support = min(recent_lows)

    # Scoring sinyal BUY
    buy_score = 0
    buy_reasons = []
    if rsi < cfg["rsi_oversold"]:
        buy_score += 1
        buy_reasons.append(f"RSI oversold ({rsi})")
    if macd_hist and macd_hist > 0 and macd_val > macd_sig:
        buy_score += 1
        buy_reasons.append("MACD bullish crossover")
    if ema_fast > ema_slow:
        buy_score += 1
        buy_reasons.append(f"EMA{cfg['ema_fast']} > EMA{cfg['ema_slow']}")
    if vol_spike > 1.5:
        buy_score += 1
        buy_reasons.append(f"Volume spike {vol_spike}x")

    # Scoring sinyal SELL
    sell_score = 0
    sell_reasons = []
    if rsi > cfg["rsi_overbought"]:
        sell_score += 1
        sell_reasons.append(f"RSI overbought ({rsi})")
    if macd_hist and macd_hist < 0 and macd_val < macd_sig:
        sell_score += 1
        sell_reasons.append("MACD bearish crossover")
    if ema_fast < ema_slow:
        sell_score += 1
        sell_reasons.append(f"EMA{cfg['ema_fast']} < EMA{cfg['ema_slow']}")
    if vol_spike > 1.5:
        sell_score += 1
        sell_reasons.append(f"Volume spike {vol_spike}x")

    # Tentukan arah sinyal
    signal = None
    score = 0
    reasons = []
    if buy_score >= sell_score and buy_score >= cfg["min_signal_score"]:
        signal = "BUY"
        score = buy_score
        reasons = buy_reasons
        # Entry: harga saat ini atau dekat support
        entry = round(current_price, 6)
        stop_loss = round(support * 0.99, 6)
        take_profit = round(current_price * 1.06, 6)  # target 6%
        risk_reward = round((take_profit - entry) / (entry - stop_loss), 2) if entry != stop_loss else 0
    elif sell_score > buy_score and sell_score >= cfg["min_signal_score"]:
        signal = "SELL"
        score = sell_score
        reasons = sell_reasons
        entry = round(current_price, 6)
        stop_loss = round(resistance * 1.01, 6)
        take_profit = round(current_price * 0.94, 6)  # target 6%
        risk_reward = round((entry - take_profit) / (stop_loss - entry), 2) if entry != stop_loss else 0
    else:
        return None

    return {
        "symbol": symbol,
        "signal": signal,
        "score": score,
        "price": current_price,
        "entry": entry,
        "stop_loss": stop_loss,
        "take_profit": take_profit,
        "risk_reward": risk_reward,
        "rsi": rsi,
        "macd": macd_val,
        "ema_fast": round(ema_fast, 6),
        "ema_slow": round(ema_slow, 6),
        "vol_spike": vol_spike,
        "support": round(support, 6),
        "resistance": round(resistance, 6),
        "reasons": reasons,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

# ============================================================
# TELEGRAM NOTIFIKASI
# ============================================================

def send_telegram(message):
    token = CONFIG["telegram"]["bot_token"]
    chat_id = CONFIG["telegram"]["chat_id"]
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "HTML"
    }
    try:
        r = requests.post(url, json=payload, timeout=10)
        return r.status_code == 200
    except Exception as e:
        print(f"[ERROR] Telegram: {e}")
        return False

def format_signal_message(result):
    emoji = "🟢" if result["signal"] == "BUY" else "🔴"
    signal_bar = "⭐" * result["score"] + "☆" * (4 - result["score"])

    reasons_text = "\n".join([f"  • {r}" for r in result["reasons"]])

    msg = f"""
{emoji} <b>SINYAL {result['signal']} - {result['symbol']}</b>
{signal_bar} Kekuatan: {result['score']}/4

💰 <b>Harga Sekarang:</b> ${result['price']:,.6f}
━━━━━━━━━━━━━━━━━━
📍 <b>Entry Point:</b> ${result['entry']:,.6f}
🎯 <b>Take Profit:</b> ${result['take_profit']:,.6f}
🛡️ <b>Stop Loss:</b>  ${result['stop_loss']:,.6f}
📊 <b>Risk/Reward:</b> 1:{result['risk_reward']}
━━━━━━━━━━━━━━━━━━
📈 <b>Indikator:</b>
  • RSI: {result['rsi']}
  • MACD: {result['macd']}
  • EMA{CONFIG['strategi']['ema_fast']}: {result['ema_fast']} | EMA{CONFIG['strategi']['ema_slow']}: {result['ema_slow']}
  • Volume Spike: {result['vol_spike']}x
  • Support: ${result['support']:,.6f}
  • Resistance: ${result['resistance']:,.6f}

✅ <b>Alasan Sinyal:</b>
{reasons_text}

🕐 {result['timestamp']} (WIB)
#swingtrading #crypto #{result['symbol'].replace('USDT','')}
""".strip()
    return msg

# ============================================================
# MAIN SCANNER LOOP
# ============================================================

def run_scanner():
    print("=" * 60)
    print("🚀 CRYPTO SWING SCANNER AKTIF")
    print(f"   Timeframe : 4H")
    print(f"   Top Koin  : {CONFIG['scanner']['top_n_coins']}")
    print(f"   Interval  : {CONFIG['scanner']['interval_minutes']} menit")
    print(f"   Min Score : {CONFIG['strategi']['min_signal_score']}/4")
    print("=" * 60)

    send_telegram("🤖 <b>Crypto Swing Scanner AKTIF</b>\n\nSedang scan top 50 koin di Bybit (4H timeframe)...\nNotifikasi akan dikirim saat ada sinyal kuat (score ≥3/4)")

    already_notified = {}  # symbol -> last signal type (hindari spam)

    while True:
        print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Mulai scan...")
        symbols = get_top_symbols(CONFIG["scanner"]["top_n_coins"])
        print(f"  Scanning {len(symbols)} koin...")

        signals_found = []
        for i, symbol in enumerate(symbols):
            result = analyze_coin(symbol)
            if result:
                print(f"  >> Sinyal {result['signal']} {symbol} (score {result['score']}/4)")
                # Hindari notif duplikat dalam 1 siklus
                key = f"{symbol}_{result['signal']}"
                if already_notified.get(key) != result['timestamp'][:13]:  # per jam
                    signals_found.append(result)
                    already_notified[key] = result['timestamp'][:13]
            time.sleep(0.3)  # rate limit friendly

        print(f"  Sinyal ditemukan: {len(signals_found)}")

        if signals_found:
            # Sort by score tertinggi
            signals_found.sort(key=lambda x: x["score"], reverse=True)
            for result in signals_found[:5]:  # max 5 notif per siklus
                msg = format_signal_message(result)
                success = send_telegram(msg)
                print(f"  {'✅' if success else '❌'} Notif {result['signal']} {result['symbol']} (score {result['score']}/4)")
                time.sleep(1)
        else:
            print("  Tidak ada sinyal kuat saat ini.")

        wait = CONFIG["scanner"]["interval_minutes"] * 60
        print(f"  Tunggu {CONFIG['scanner']['interval_minutes']} menit...")
        time.sleep(wait)

if __name__ == "__main__":
    run_scanner()
