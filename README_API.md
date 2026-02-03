# Mergen AI - Hungarian Algorithm API

FastAPI tabanlı kurye atama optimizasyon servisi.

## 🚀 Hızlı Başlangıç

### Lokal Çalıştırma

```bash
# Bağımlılıkları yükle
pip install -r requirements.txt

# Servisi başlat
python main.py
```

API: http://localhost:8000

### Docker ile Çalıştırma

```bash
# Docker image oluştur ve çalıştır
docker-compose up -d

# Logları izle
docker-compose logs -f

# Durdur
docker-compose down
```

## 📡 API Endpoints

### 1. Ana Sayfa
```bash
GET /
```

### 2. Sağlık Kontrolü
```bash
GET /health
```

### 3. Mevcut Modlar
```bash
GET /modes
```

### 4. Kurye Atama (Ana Endpoint)
```bash
POST /assign
Content-Type: application/json

{
  "kuryeler": [
    {
      "id": "Kurye_A",
      "konum": {"lat": 38.350, "lon": 38.330},
      "mevcut_hedef": {"lat": 38.370, "lon": 38.350},
      "paket_sayisi": 1,
      "durum": "Yolda"
    },
    {
      "id": "Kurye_B",
      "konum": {"lat": 38.352, "lon": 38.332},
      "mevcut_hedef": null,
      "paket_sayisi": 0,
      "durum": "Boşta"
    }
  ],
  "paketler": [
    {
      "id": 1,
      "restoran_konum": {"lat": 38.355, "lon": 38.335},
      "musteri_konum": {"lat": 38.372, "lon": 38.352},
      "restoran_adi": "Restoran A",
      "musteri_adi": "Müşteri 1"
    }
  ],
  "mode": "restoran_oncelikli",
  "hard_limit": null
}
```

## 🎯 Atama Modları

1. **restoran_oncelikli** (Önerilen)
   - Restoran beklemez! Tezgah kapasitesi öncelikli
   - X1=0.45, X2=0.15, Yük=0.25

2. **agresif**
   - Maksimum verimlilik, kuryeler yüklenir
   - X1=0.25, X2=0.45, Yük=0.15

3. **dengeli**
   - Müşteri ve restoran dengesi
   - X1=0.30, X2=0.40, Yük=0.20

4. **korumaci**
   - Kurye konforu öncelikli
   - X1=0.30, X2=0.25, Yük=0.35

## 📝 Örnek Kullanım (Python)

```python
import requests

url = "http://localhost:8000/assign"

data = {
    "kuryeler": [
        {
            "id": "Kurye_A",
            "konum": {"lat": 38.350, "lon": 38.330},
            "mevcut_hedef": None,
            "paket_sayisi": 0,
            "durum": "Boşta"
        }
    ],
    "paketler": [
        {
            "id": 1,
            "restoran_konum": {"lat": 38.355, "lon": 38.335},
            "musteri_konum": {"lat": 38.372, "lon": 38.352},
            "restoran_adi": "Restoran A",
            "musteri_adi": "Müşteri 1"
        }
    ],
    "mode": "restoran_oncelikli"
}

response = requests.post(url, json=data)
print(response.json())
```

## 📊 Yanıt Formatı

```json
{
  "success": true,
  "assignments": [
    {
      "kurye_id": "Kurye_A",
      "kurye_durum": "Boşta",
      "paket_id": 1,
      "restoran": "Restoran A",
      "musteri": "Müşteri 1",
      "maliyet": 15.5
    }
  ],
  "total_cost": 15.5,
  "mode": "restoran_oncelikli",
  "katsayilar": {
    "X1": 0.45,
    "X2": 0.15,
    "yuk": 0.25,
    "X3": 0.05
  },
  "message": "1 adet optimum atama yapıldı."
}
```

## 🌐 Deploy Seçenekleri

### 1. Heroku
```bash
# Heroku CLI ile
heroku create mergen-api
heroku container:push web
heroku container:release web
```

### 2. Railway
```bash
# Railway CLI ile
railway init
railway up
```

### 3. AWS EC2
```bash
# EC2'ye bağlan
ssh -i key.pem ubuntu@your-ec2-ip

# Repoyu klonla
git clone your-repo
cd your-repo

# Docker ile çalıştır
docker-compose up -d
```

### 4. DigitalOcean App Platform
- GitHub repo'yu bağla
- Dockerfile'ı seç
- Deploy et

## 🔧 Geliştirme

```bash
# Development mode
uvicorn main:app --reload --host 0.0.0.0 --port 8000

# API dokümantasyonu
http://localhost:8000/docs
```

## 📦 Gereksinimler

- Python 3.11+
- FastAPI
- Uvicorn
- NumPy
- SciPy
- Requests

## 🐛 Hata Ayıklama

```bash
# Logları kontrol et
docker-compose logs -f mergen-api

# Container'a gir
docker exec -it mergen-api bash
```

## 📄 Lisans

MIT License
