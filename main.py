from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
import numpy as np
from scipy.optimize import linear_sum_assignment
import requests

app = FastAPI(
    title="Mergen AI - Hungarian Algorithm API",
    description="Kurye atama optimizasyonu için Hungarian Algorithm tabanlı API",
    version="1.0.0"
)

# CORS ayarları
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Pydantic modelleri
class Konum(BaseModel):
    lat: float = Field(..., ge=-90, le=90, description="Enlem")
    lon: float = Field(..., ge=-180, le=180, description="Boylam")


class Kurye(BaseModel):
    id: str
    konum: Konum
    mevcut_hedef: Optional[Konum] = None
    paket_sayisi: int = Field(0, ge=0)
    durum: str = Field("Boşta", description="Yolda veya Boşta")


class Paket(BaseModel):
    id: int
    restoran_konum: Konum
    musteri_konum: Konum
    restoran_adi: str
    musteri_adi: str


class AtamaRequest(BaseModel):
    kuryeler: List[Kurye]
    paketler: List[Paket]
    mode: str = Field("restoran_oncelikli", description="restoran_oncelikli, agresif, dengeli, korumaci")
    hard_limit: Optional[float] = None


class AtamaResponse(BaseModel):
    success: bool
    assignments: List[Dict[str, Any]]
    total_cost: float
    mode: str
    katsayilar: Dict[str, Any]
    message: Optional[str] = None


# Yardımcı fonksiyonlar
def validate_coordinates(lat: float, lon: float) -> bool:
    """Koordinat validasyonu"""
    if lat == 0.0 and lon == 0.0:
        return False
    if not (-90 <= lat <= 90):
        return False
    if not (-180 <= lon <= 180):
        return False
    return True


def get_bird_distance(nokta1: tuple, nokta2: tuple) -> tuple:
    """Kuş uçuşu mesafe hesaplama"""
    try:
        lat1, lon1 = nokta1
        lat2, lon2 = nokta2
        
        lat_diff = (lat2 - lat1) * 111
        lon_diff = (lon2 - lon1) * 111 * np.cos(np.radians(lat1))
        km = np.sqrt(lat_diff**2 + lon_diff**2)
        
        mins = (km / 30) * 60 * 1.2
        return round(km, 2), round(mins, 2)
    except Exception:
        return 99.0, 99.0


def get_real_distance(nokta1: tuple, nokta2: tuple) -> tuple:
    """OSRM ile gerçek mesafe hesaplama"""
    try:
        url = f"http://localhost:5000/route/v1/driving/{nokta1[1]},{nokta1[0]};{nokta2[1]},{nokta2[0]}?overview=false"
        r = requests.get(url, timeout=5)
        r.raise_for_status()
        data = r.json()
        
        if 'routes' not in data or len(data['routes']) == 0:
            return get_bird_distance(nokta1, nokta2)
            
        km = data['routes'][0]['distance'] / 1000
        mins = (data['routes'][0]['duration'] / 60) * 1.2
        return round(km, 2), round(mins, 2)
        
    except Exception:
        return get_bird_distance(nokta1, nokta2)


def calculate_direction_penalty(kurye_konum: tuple, kurye_hedef: tuple, restoran_konum: tuple) -> float:
    """Yön uyumu cezası hesaplama"""
    try:
        vektor_mevcut = np.array([
            kurye_hedef[0] - kurye_konum[0],
            kurye_hedef[1] - kurye_konum[1]
        ])
        
        vektor_restoran = np.array([
            restoran_konum[0] - kurye_konum[0],
            restoran_konum[1] - kurye_konum[1]
        ])
        
        norm_mevcut = np.linalg.norm(vektor_mevcut)
        norm_restoran = np.linalg.norm(vektor_restoran)
        
        if norm_mevcut == 0 or norm_restoran == 0:
            return 0.0
        
        cosine_sim = np.dot(vektor_mevcut, vektor_restoran) / (norm_mevcut * norm_restoran)
        direction_penalty = (1 - cosine_sim) / 2
        
        return round(direction_penalty, 4)
    
    except Exception:
        return 0.0


def get_katsayilar(mode: str) -> dict:
    """Mod bazlı katsayıları döndür"""
    katsayilar = {
        "restoran_oncelikli": {
            "X1": 0.45,
            "X2": 0.15,
            "yuk": 0.25,
            "trafik": 0.10,
            "X3": 0.05,
            "yuk_carpan": 6,
            "aciklama": "Restoran beklemez! Tezgah kapasitesi ve ürün kalitesi öncelikli."
        },
        "agresif": {
            "X1": 0.25,
            "X2": 0.45,
            "yuk": 0.15,
            "trafik": 0.05,
            "X3": 0.10,
            "yuk_carpan": 5,
            "aciklama": "Maksimum verimlilik - Kuryeler yüklenir, OPEX düşük."
        },
        "dengeli": {
            "X1": 0.30,
            "X2": 0.40,
            "yuk": 0.20,
            "trafik": 0.05,
            "X3": 0.05,
            "yuk_carpan": 7,
            "aciklama": "Dengeli yaklaşım - Müşteri ve restoran dengesi."
        },
        "korumaci": {
            "X1": 0.30,
            "X2": 0.25,
            "yuk": 0.35,
            "trafik": 0.05,
            "X3": 0.05,
            "yuk_carpan": 10,
            "aciklama": "Kurye konforu öncelikli - OPEX yüksek, kurye mutlu."
        }
    }
    return katsayilar.get(mode, katsayilar["dengeli"])


def create_cost_matrix(kuryeler: List[Kurye], paketler: List[Paket], mode: str):
    """Maliyet matrisi oluştur"""
    k = get_katsayilar(mode)
    
    n_kuryeler = len(kuryeler)
    n_paketler = len(paketler)
    
    max_dim = max(n_kuryeler, n_paketler)
    cost_matrix = np.full((max_dim, max_dim), 999.0)
    details = []
    
    for i, kurye in enumerate(kuryeler):
        kurye_konum = (kurye.konum.lat, kurye.konum.lon)
        
        for j, paket in enumerate(paketler):
            restoran_konum = (paket.restoran_konum.lat, paket.restoran_konum.lon)
            musteri_konum = (paket.musteri_konum.lat, paket.musteri_konum.lon)
            
            # X1: Kurye → Restoran
            _, X1 = get_real_distance(kurye_konum, restoran_konum)
            
            # X2: Restoran → Müşteri
            _, X2 = get_real_distance(restoran_konum, musteri_konum)
            
            # Yük Cezası
            yuk_cezasi = kurye.paket_sayisi * k['yuk_carpan']
            
            # X3: Yön Uyumu
            if kurye.mevcut_hedef:
                hedef_konum = (kurye.mevcut_hedef.lat, kurye.mevcut_hedef.lon)
                X3_normalized = calculate_direction_penalty(kurye_konum, hedef_konum, restoran_konum)
                X3 = X3_normalized * 20
            else:
                X3 = 0.0
                X3_normalized = 0.0
            
            # Skor hesaplama
            skor = (X1 * k['X1']) + (X2 * k['X2']) + (yuk_cezasi * k['yuk']) + (X3 * k['X3'])
            
            cost_matrix[i, j] = skor
            
            details.append({
                'kurye_id': kurye.id,
                'paket_id': paket.id,
                'X1': round(X1, 2),
                'X2': round(X2, 2),
                'yuk_cezasi': round(yuk_cezasi, 2),
                'X3': round(X3, 2),
                'skor': round(skor, 2)
            })
    
    return cost_matrix[:n_kuryeler, :n_paketler], details, k


def hungarian_assignment(kuryeler: List[Kurye], paketler: List[Paket], mode: str, hard_limit: Optional[float]):
    """Hungarian Algorithm ile atama"""
    if len(paketler) == 0:
        return [], [], {}
    
    cost_matrix, details, katsayilar = create_cost_matrix(kuryeler, paketler, mode)
    
    kurye_indices, paket_indices = linear_sum_assignment(cost_matrix)
    
    assignments = []
    rejected = []
    
    for kurye_idx, paket_idx in zip(kurye_indices, paket_indices):
        if kurye_idx < len(kuryeler) and paket_idx < len(paketler):
            maliyet = cost_matrix[kurye_idx, paket_idx]
            
            assignment_data = {
                'kurye_id': kuryeler[kurye_idx].id,
                'kurye_durum': kuryeler[kurye_idx].durum,
                'paket_id': paketler[paket_idx].id,
                'restoran': paketler[paket_idx].restoran_adi,
                'musteri': paketler[paket_idx].musteri_adi,
                'maliyet': round(maliyet, 2)
            }
            
            if hard_limit and maliyet > hard_limit:
                rejected.append(assignment_data)
            else:
                assignments.append(assignment_data)
    
    # Fallback
    if len(assignments) == 0 and len(rejected) > 0:
        best_assignment = min(rejected, key=lambda x: x['maliyet'])
        assignments.append(best_assignment)
    
    return assignments, details, katsayilar


# API Endpoints
@app.get("/")
def root():
    """API bilgisi"""
    return {
        "service": "Mergen AI - Hungarian Algorithm API",
        "version": "1.0.0",
        "status": "active",
        "endpoints": {
            "POST /assign": "Kurye atama optimizasyonu",
            "GET /health": "Sağlık kontrolü",
            "GET /modes": "Mevcut modlar"
        }
    }


@app.get("/health")
def health_check():
    """Sağlık kontrolü"""
    return {"status": "healthy", "service": "mergen-ai"}


@app.get("/modes")
def get_modes():
    """Mevcut modları listele"""
    return {
        "modes": [
            {
                "name": "restoran_oncelikli",
                "description": "Restoran beklemez! Tezgah kapasitesi ve ürün kalitesi öncelikli.",
                "katsayilar": get_katsayilar("restoran_oncelikli")
            },
            {
                "name": "agresif",
                "description": "Maksimum verimlilik - Kuryeler yüklenir, OPEX düşük.",
                "katsayilar": get_katsayilar("agresif")
            },
            {
                "name": "dengeli",
                "description": "Dengeli yaklaşım - Müşteri ve restoran dengesi.",
                "katsayilar": get_katsayilar("dengeli")
            },
            {
                "name": "korumaci",
                "description": "Kurye konforu öncelikli - OPEX yüksek, kurye mutlu.",
                "katsayilar": get_katsayilar("korumaci")
            }
        ]
    }


@app.post("/assign", response_model=AtamaResponse)
def assign_couriers(request: AtamaRequest):
    """
    Kurye atama optimizasyonu
    
    Hungarian Algorithm kullanarak kuryeleri paketlere optimal şekilde atar.
    """
    try:
        # Validasyon
        if len(request.kuryeler) == 0:
            raise HTTPException(status_code=400, detail="En az 1 kurye gerekli")
        
        if len(request.paketler) == 0:
            raise HTTPException(status_code=400, detail="En az 1 paket gerekli")
        
        # Koordinat validasyonu
        for kurye in request.kuryeler:
            if not validate_coordinates(kurye.konum.lat, kurye.konum.lon):
                raise HTTPException(status_code=400, detail=f"Geçersiz kurye koordinatı: {kurye.id}")
        
        for paket in request.paketler:
            if not validate_coordinates(paket.restoran_konum.lat, paket.restoran_konum.lon):
                raise HTTPException(status_code=400, detail=f"Geçersiz restoran koordinatı: Paket {paket.id}")
            if not validate_coordinates(paket.musteri_konum.lat, paket.musteri_konum.lon):
                raise HTTPException(status_code=400, detail=f"Geçersiz müşteri koordinatı: Paket {paket.id}")
        
        # Atama yap
        assignments, details, katsayilar = hungarian_assignment(
            request.kuryeler,
            request.paketler,
            request.mode,
            request.hard_limit
        )
        
        if len(assignments) == 0:
            return AtamaResponse(
                success=False,
                assignments=[],
                total_cost=0.0,
                mode=request.mode,
                katsayilar=katsayilar,
                message="Hiçbir atama yapılamadı. Tüm kuryeler limiti aşıyor."
            )
        
        total_cost = sum([a['maliyet'] for a in assignments])
        
        return AtamaResponse(
            success=True,
            assignments=assignments,
            total_cost=round(total_cost, 2),
            mode=request.mode,
            katsayilar=katsayilar,
            message=f"{len(assignments)} adet optimum atama yapıldı."
        )
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Sunucu hatası: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
