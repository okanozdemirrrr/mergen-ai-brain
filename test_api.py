import requests
import json

# API URL
BASE_URL = "http://localhost:8000"

def test_health():
    """Sağlık kontrolü testi"""
    print("🔍 Sağlık kontrolü yapılıyor...")
    response = requests.get(f"{BASE_URL}/health")
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}\n")

def test_modes():
    """Modları listele"""
    print("🎯 Mevcut modlar getiriliyor...")
    response = requests.get(f"{BASE_URL}/modes")
    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2, ensure_ascii=False)}\n")

def test_assignment():
    """Atama testi"""
    print("🚀 Kurye atama testi yapılıyor...")
    
    data = {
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
                "mevcut_hedef": None,
                "paket_sayisi": 0,
                "durum": "Boşta"
            },
            {
                "id": "Kurye_C",
                "konum": {"lat": 38.360, "lon": 38.340},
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
            },
            {
                "id": 2,
                "restoran_konum": {"lat": 38.358, "lon": 38.338},
                "musteri_konum": {"lat": 38.365, "lon": 38.345},
                "restoran_adi": "Restoran B",
                "musteri_adi": "Müşteri 2"
            }
        ],
        "mode": "restoran_oncelikli",
        "hard_limit": None
    }
    
    response = requests.post(f"{BASE_URL}/assign", json=data)
    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2, ensure_ascii=False)}\n")

def test_all_modes():
    """Tüm modları test et"""
    print("🧪 Tüm modlar test ediliyor...\n")
    
    modes = ["restoran_oncelikli", "agresif", "dengeli", "korumaci"]
    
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
        "mode": "restoran_oncelikli",
        "hard_limit": None
    }
    
    for mode in modes:
        print(f"📊 Mod: {mode}")
        data["mode"] = mode
        response = requests.post(f"{BASE_URL}/assign", json=data)
        result = response.json()
        if result["success"]:
            print(f"  ✅ Maliyet: {result['total_cost']}")
            print(f"  📈 Katsayılar: X1={result['katsayilar']['X1']}, X2={result['katsayilar']['X2']}")
        else:
            print(f"  ❌ Başarısız: {result['message']}")
        print()

if __name__ == "__main__":
    print("=" * 60)
    print("Mergen AI API Test Suite")
    print("=" * 60 + "\n")
    
    try:
        test_health()
        test_modes()
        test_assignment()
        test_all_modes()
        
        print("✅ Tüm testler tamamlandı!")
    except requests.exceptions.ConnectionError:
        print("❌ API'ye bağlanılamadı. Servisin çalıştığından emin olun:")
        print("   python main.py")
    except Exception as e:
        print(f"❌ Hata: {e}")
