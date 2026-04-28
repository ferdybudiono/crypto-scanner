# Crypto Swing Scanner - Deploy ke Railway

## Cara Deploy (15 menit)

### 1. Upload ke GitHub
```bash
git init
git add .
git commit -m "crypto swing scanner"
git remote add origin https://github.com/USERNAME/crypto-scanner.git
git push -u origin main
```

### 2. Deploy ke Railway
1. Buka https://railway.app → Login dengan GitHub
2. Klik **"New Project"** → **"Deploy from GitHub repo"**
3. Pilih repo `crypto-scanner` yang baru dibuat
4. Railway otomatis detect Procfile dan mulai deploy

### 3. Set Environment Variables
Di Railway Dashboard → project kamu → tab **"Variables"**, tambahkan:

| Variable | Value |
|----------|-------|
| `TELEGRAM_BOT_TOKEN` | Token bot Telegram kamu |
| `TELEGRAM_CHAT_ID` | Chat ID Telegram kamu |
| `BYBIT_API_KEY` | (opsional, untuk auto trade nanti) |
| `BYBIT_API_SECRET` | (opsional, untuk auto trade nanti) |
| `MIN_SIGNAL_SCORE` | `2` (testing) atau `3` (production) |
| `SCAN_INTERVAL_MINUTES` | `15` |

### 4. Aktifkan Worker
- Di Railway → project → tab **"Settings"**
- Pastikan service type = **Worker** (bukan Web)
- Klik **"Deploy"**

### 5. Monitor Log
- Railway Dashboard → project → tab **"Logs"**
- Kamu akan lihat scanner berjalan dan sinyal ditemukan

## Estimasi Biaya
- Railway gratis $5 credit/bulan
- Worker 24/7 ~$2-3/bulan → masih dalam free tier ✅

## Ubah Sensitivitas Sinyal
- `MIN_SIGNAL_SCORE=2` → lebih banyak sinyal (cocok untuk testing)
- `MIN_SIGNAL_SCORE=3` → sinyal lebih selektif (recommended untuk live)
