import streamlit as st
import pandas as pd
import requests
import plotly.express as px
import plotly.graph_objects as go
from scipy.optimize import linear_sum_assignment
import numpy as np
import time

try:
    from geopy.distance import geodesic
except ImportError:
    geodesic = None


def validate_coordinates(konum, konum_adi="Konum"):
    """
    Koordinatların geçerli olup olmadığını kontrol eder.
    Returns: (bool, str) - (geçerli_mi, hata_mesajı)
    """
    try:
        lat, lon = float(konum[0]), float(konum[1])
        
        if lat == 0.0 and lon == 0.0:
            return False, f"{konum_adi}: Geçersiz koordinat (0,0)"
        
        if not (-90 <= lat <= 90):
            return False, f"{konum_adi}: Enlem -90 ile 90 arasında olmalı"
        
        if not (-180 <= lon <= 180):
            return False, f"{konum_adi}: Boylam -180 ile 180 arasında olmalı"
        
        return True, ""
    except (TypeError, ValueError, IndexError):
        return False, f"{konum_adi}: Koordinat formatı hatalı"


def get_bird_distance(nokta1, nokta2):
    """
    Kuş uçuşu mesafe hesaplama (geopy ile veya basit hesaplama)
    Returns: (km, tahmini_dakika)
    """
    try:
        if geodesic is not None:
            km = geodesic(nokta1, nokta2).kilometers
        else:
            # Basit Haversine benzeri yaklaşık hesaplama
            lat1, lon1 = nokta1
            lat2, lon2 = nokta2
            
            # Basit Euclidean mesafe (küçük mesafeler için yeterli)
            lat_diff = (lat2 - lat1) * 111  # 1 derece enlem ≈ 111 km
            lon_diff = (lon2 - lon1) * 111 * np.cos(np.radians(lat1))
            km = np.sqrt(lat_diff**2 + lon_diff**2)
        
        mins = (km / 30) * 60 * 1.2
        return round(km, 2), round(mins, 2)
    except Exception:
        return 99.0, 99.0


def get_real_distance(nokta1, nokta2, safe_mode=False):
    """
    OSRM ile gerçek sokak mesafesi hesaplama.
    Hata durumunda otomatik olarak Safe Mode'a geçer.
    """
    valid1, msg1 = validate_coordinates(nokta1, "Nokta 1")
    valid2, msg2 = validate_coordinates(nokta2, "Nokta 2")
    
    if not valid1 or not valid2:
        return 99.0, 99.0
    
    if safe_mode:
        return get_bird_distance(nokta1, nokta2)
    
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
        
    except (requests.exceptions.RequestException, KeyError, IndexError, ValueError):
        return get_bird_distance(nokta1, nokta2)


def calculate_direction_penalty(kurye_konum, kurye_hedef, restoran_konum):
    """
    Yön uyumu cezasını hesaplar (X3).
    Kuryenin mevcut hareket yönü ile restoran yönü arasındaki açısal farkı bulur.
    
    Args:
        kurye_konum: Kuryenin mevcut konumu (lat, lon)
        kurye_hedef: Kuryenin mevcut hedefi (lat, lon)
        restoran_konum: Restoranın konumu (lat, lon)
    
    Returns:
        direction_penalty: 0 (aynı yön) ile 1 (ters yön) arası değer
    """
    try:
        # Kuryenin mevcut hareket vektörü: mevcut konum → mevcut hedef
        vektor_mevcut = np.array([
            kurye_hedef[0] - kurye_konum[0],
            kurye_hedef[1] - kurye_konum[1]
        ])
        
        # Yeni restoran vektörü: mevcut konum → yeni restoran
        vektor_restoran = np.array([
            restoran_konum[0] - kurye_konum[0],
            restoran_konum[1] - kurye_konum[1]
        ])
        
        # Vektör büyüklüklerini hesapla
        norm_mevcut = np.linalg.norm(vektor_mevcut)
        norm_restoran = np.linalg.norm(vektor_restoran)
        
        # Sıfır vektör kontrolü
        if norm_mevcut == 0 or norm_restoran == 0:
            return 0.0
        
        # Cosine similarity hesapla
        cosine_sim = np.dot(vektor_mevcut, vektor_restoran) / (norm_mevcut * norm_restoran)
        
        # Cosine similarity: 1 (aynı yön), -1 (ters yön)
        # Cezaya çevir: 0 (aynı yön), 1 (ters yön)
        direction_penalty = (1 - cosine_sim) / 2
        
        return round(direction_penalty, 4)
    
    except Exception:
        return 0.0


def create_cost_matrix(kuryeler, paketler, mode="dengeli"):
    """
    Hungarian Algorithm için maliyet matrisi oluşturur.
    
    Modlar:
    - restoran_oncelikli: Restoran beklemez! Hızlı alış, sabit teslimat (Sahadan gelen tecrübe)
    - agresif: Maksimum verimlilik, kuryeler yüklenir (OPEX düşük, kurye yorgun)
    - dengeli: Dengeli yaklaşım (Önerilen)
    - korumaci: Kurye konforu öncelikli (OPEX yüksek, kurye mutlu)
    
    Args:
        kuryeler: Kurye listesi
        paketler: Paket listesi
        mode: "restoran_oncelikli", "agresif", "dengeli", veya "korumaci"
    
    Returns:
        cost_matrix: numpy array (kuryeler x paketler)
        details: Detaylı hesaplama bilgileri
    """
    # Mod bazlı katsayılar
    katsayilar = {
        "restoran_oncelikli": {
            "X1": 0.45,      # Restorana erişim (EN ÖNEMLİ - Paket tezgahta beklemez!)
            "X2": 0.15,      # Müşteriye teslimat (İkincil - Paket zaten kuryede)
            "yuk": 0.25,     # Yük cezası orta (Restorana yakınsa yükle)
            "trafik": 0.10,  # Trafik faktörü artırıldı
            "X3": 0.05,      # Yön uyumu
            "yuk_carpan": 6, # Her paket için 6 dk ceza
            "aciklama": "Restoran beklemez! Tezgah kapasitesi ve ürün kalitesi öncelikli."
        },
        "agresif": {
            "X1": 0.25,
            "X2": 0.45,      # Müşteri memnuniyeti (SLA öncelikli)
            "yuk": 0.15,     # Yük cezası düşük (kuryeler yüklenir)
            "trafik": 0.05,
            "X3": 0.10,      # Yön uyumu önemli
            "yuk_carpan": 5,
            "aciklama": "Maksimum verimlilik - Kuryeler yüklenir, OPEX düşük."
        },
        "dengeli": {
            "X1": 0.30,
            "X2": 0.40,      # Müşteri memnuniyeti öncelikli
            "yuk": 0.20,
            "trafik": 0.05,
            "X3": 0.05,
            "yuk_carpan": 7,
            "aciklama": "Dengeli yaklaşım - Müşteri ve restoran dengesi."
        },
        "korumaci": {
            "X1": 0.30,
            "X2": 0.25,
            "yuk": 0.35,     # Yük cezası yüksek (kuryeler korunur)
            "trafik": 0.05,
            "X3": 0.05,
            "yuk_carpan": 10,
            "aciklama": "Kurye konforu öncelikli - OPEX yüksek, kurye mutlu."
        }
    }
    
    k = katsayilar.get(mode, katsayilar["dengeli"])
    
    n_kuryeler = len(kuryeler)
    n_paketler = len(paketler)
    
    # Kare matris için boyut ayarla (Hungarian Algorithm gereksinimi)
    max_dim = max(n_kuryeler, n_paketler)
    cost_matrix = np.full((max_dim, max_dim), 999.0)  # Hayali maliyetler
    details = []
    
    for i, kurye in enumerate(kuryeler):
        for j, paket in enumerate(paketler):
            # X1: Kuryenin mevcut konumu → Restoran (Restorana Erişim)
            _, X1 = get_real_distance(kurye['konum'], paket['restoran_konum'])
            
            # X2: Restoran → Müşteri (Müşteriye Teslimat)
            _, X2 = get_real_distance(paket['restoran_konum'], paket['musteri_konum'])
            
            # Yük Cezası: Kuryenin mevcut paket sayısı
            yuk_cezasi = kurye['paket_sayisi'] * k['yuk_carpan']
            
            # Trafik Faktörü: Sabit %20 trafik payı (zaten get_real_distance'da var)
            trafik_faktoru = 0
            
            # X3: Yön Uyumu Cezası
            if kurye['mevcut_hedef']:
                X3_normalized = calculate_direction_penalty(
                    kurye['konum'], 
                    kurye['mevcut_hedef'], 
                    paket['restoran_konum']
                )
                # X3'ü dakika cinsine çevir
                X3 = X3_normalized * 20
            else:
                X3 = 0.0
                X3_normalized = 0.0
            
            # Nihai Skor Denklemi (Mod bazlı katsayılarla)
            skor = (X1 * k['X1']) + (X2 * k['X2']) + (yuk_cezasi * k['yuk']) + (trafik_faktoru * k['trafik']) + (X3 * k['X3'])
            
            cost_matrix[i, j] = skor
            
            # Detayları kaydet
            details.append({
                'kurye_idx': i,
                'paket_idx': j,
                'kurye_id': kurye['id'],
                'paket_id': paket['id'],
                'X1': round(X1, 2),
                'X2': round(X2, 2),
                'yuk_cezasi': round(yuk_cezasi, 2),
                'X3': round(X3, 2),
                'X3_normalized': round(X3_normalized, 4),
                'skor': round(skor, 2)
            })
    
    return cost_matrix[:n_kuryeler, :n_paketler], details, k


def hungarian_assignment(kuryeler, paketler, mode="dengeli", hard_limit=None):
    """
    Hungarian Algorithm (Linear Sum Assignment) ile optimum atama yapar.
    
    Args:
        kuryeler: Kurye listesi
        paketler: Paket listesi
        mode: Atama modu ("agresif", "dengeli", "korumaci")
        hard_limit: Maksimum maliyet limiti (None = limit yok, fallback devrede)
    
    Returns:
        assignments: Atama listesi
        details: Detaylı hesaplama bilgileri
        katsayilar: Kullanılan katsayılar
    """
    if len(paketler) == 0:
        return [], [], {}
    
    cost_matrix, details, katsayilar = create_cost_matrix(kuryeler, paketler, mode)
    
    # Hungarian Algorithm uygula
    kurye_indices, paket_indices = linear_sum_assignment(cost_matrix)
    
    assignments = []
    rejected = []
    
    for kurye_idx, paket_idx in zip(kurye_indices, paket_indices):
        # Sadece gerçek eşleşmeleri al (hayali değil)
        if kurye_idx < len(kuryeler) and paket_idx < len(paketler):
            maliyet = cost_matrix[kurye_idx, paket_idx]
            
            assignment_data = {
                'kurye_idx': kurye_idx,
                'paket_idx': paket_idx,
                'kurye': kuryeler[kurye_idx],
                'paket': paketler[paket_idx],
                'maliyet': round(maliyet, 2)
            }
            
            # Hard limit kontrolü (opsiyonel)
            if hard_limit and maliyet > hard_limit:
                rejected.append(assignment_data)
            else:
                assignments.append(assignment_data)
    
    # FALLBACK: Eğer hiçbir atama yapılamadıysa, en düşük maliyetli olanı al
    if len(assignments) == 0 and len(rejected) > 0:
        st.warning(f"⚠️ Tüm atamalar {hard_limit} dk limitini aştı. En düşük maliyetli atama yapılıyor (Fallback).")
        best_assignment = min(rejected, key=lambda x: x['maliyet'])
        assignments.append(best_assignment)
    
    return assignments, details, katsayilar


def visualize_cost_matrix(cost_matrix, kuryeler, paketler):
    """
    Maliyet matrisini ısı haritası olarak görselleştirir.
    """
    kurye_isimleri = [k['id'] for k in kuryeler]
    paket_isimleri = [f"Paket {p['id']}" for p in paketler]
    
    fig = go.Figure(data=go.Heatmap(
        z=cost_matrix,
        x=paket_isimleri,
        y=kurye_isimleri,
        colorscale='RdYlGn_r',
        text=np.round(cost_matrix, 1),
        texttemplate='%{text} dk',
        textfont={"size": 12},
        colorbar=dict(title="Maliyet (dk)")
    ))
    
    fig.update_layout(
        title="Maliyet Matrisi (Hungarian Algorithm)",
        xaxis_title="Paketler",
        yaxis_title="Kuryeler",
        height=400
    )
    
    return fig


def otomatik_atama_motoru(kuryeler, paketler, interval=5):
    """
    Otomatik atama motoru - Belirli aralıklarla Hungarian Algorithm çalıştırır.
    
    Args:
        kuryeler: Kurye listesi
        paketler: Bekleyen paket listesi
        interval: Çalışma aralığı (saniye)
    """
    if 'last_run' not in st.session_state:
        st.session_state.last_run = 0
    
    current_time = time.time()
    
    # Belirli aralıklarla otomatik çalıştır
    if current_time - st.session_state.last_run >= interval:
        st.session_state.last_run = current_time
        return True
    
    return False


def main():
    """Ana uygulama fonksiyonu"""
    st.set_page_config(page_title="Mergen AI Hub - Hungarian Algorithm", layout="wide")
    st.title("🚀 Mergen AI - Hungarian Algorithm (Linear Assignment)")
    
    st.info("� **Macar Algoritması** ile toplam sistem maliyetini minimize eden optimum atama yapılıyor.")

    # Session state başlatma
    if 'auto_mode' not in st.session_state:
        st.session_state.auto_mode = False

    # Kurye Verileri
    kuryeler = [
        {
            "id": "Kurye_A",
            "konum": (38.350, 38.330),
            "mevcut_hedef": (38.370, 38.350),
            "paket_sayisi": 1,
            "durum": "Yolda"
        },
        {
            "id": "Kurye_B",
            "konum": (38.352, 38.332),
            "mevcut_hedef": None,
            "paket_sayisi": 0,
            "durum": "Boşta"
        },
        {
            "id": "Kurye_C",
            "konum": (38.360, 38.340),
            "mevcut_hedef": None,
            "paket_sayisi": 0,
            "durum": "Boşta"
        }
    ]

    # Bekleyen Paketler
    paketler = [
        {
            "id": 1,
            "restoran_konum": (38.355, 38.335),
            "musteri_konum": (38.372, 38.352),
            "restoran_adi": "Restoran A",
            "musteri_adi": "Müşteri 1"
        },
        {
            "id": 2,
            "restoran_konum": (38.358, 38.338),
            "musteri_konum": (38.365, 38.345),
            "restoran_adi": "Restoran B",
            "musteri_adi": "Müşteri 2"
        }
    ]

    # Sidebar Kontrolleri
    st.sidebar.header("⚙️ Sistem Kontrolleri")
    
    # Mod Seçimi
    st.sidebar.subheader("🎯 Atama Stratejisi")
    mode = st.sidebar.radio(
        "Mod Seçin:",
        ["restoran_oncelikli", "agresif", "dengeli", "korumaci"],
        index=0,
        help="""
        **Restoran Öncelikli**: 🔥 Restoran beklemez! Paket tezgahta soğumaz (Sahadan gelen tecrübe)
        **Agresif**: Maksimum verimlilik, kuryeler yüklenir (OPEX düşük, kurye yorgun)
        **Dengeli**: Dengeli yaklaşım, müşteri memnuniyeti öncelikli
        **Korumacı**: Kurye konforu öncelikli (OPEX yüksek, kurye mutlu)
        """
    )
    
    # Mod açıklaması
    mod_aciklamalari = {
        "restoran_oncelikli": "🔥 **Restoran Öncelikli Mod Aktif!** Tezgah kapasitesi ve ürün kalitesi öncelikli. X1=%45",
        "agresif": "⚡ **Agresif Mod:** Maksimum verimlilik, kuryeler yüklenir. X2=%45",
        "dengeli": "⚖️ **Dengeli Mod:** Müşteri ve restoran dengesi. X2=%40",
        "korumaci": "�️ **Korumacı Mod:** Kurye konforu öncelikli. Yük=%35"
    }
    st.sidebar.info(mod_aciklamalari[mode])
    
    # Hard Limit Seçimi
    use_hard_limit = st.sidebar.checkbox("60 dk Hard Limit Kullan", value=False)
    hard_limit = 60 if use_hard_limit else None
    
    if not use_hard_limit:
        st.sidebar.info("💡 Hard limit kapalı - Fallback mekanizması aktif")
    
    col1, col2 = st.sidebar.columns(2)
    with col1:
        if st.button("▶️ Manuel Atama"):
            st.session_state.run_assignment = True
    
    with col2:
        auto_toggle = st.checkbox("🔄 Otomatik Mod (5s)", value=st.session_state.auto_mode)
        st.session_state.auto_mode = auto_toggle

    # Kurye ve Paket Bilgileri
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("👥 Aktif Kuryeler")
        kurye_df = pd.DataFrame([
            {
                "Kurye": k['id'],
                "Durum": k['durum'],
                "Mevcut Paket": k['paket_sayisi'],
                "Konum": f"{k['konum'][0]:.3f}, {k['konum'][1]:.3f}"
            }
            for k in kuryeler
        ])
        st.dataframe(kurye_df, use_container_width=True)
    
    with col2:
        st.subheader("📦 Bekleyen Paketler")
        paket_df = pd.DataFrame([
            {
                "Paket ID": p['id'],
                "Restoran": p['restoran_adi'],
                "Müşteri": p['musteri_adi']
            }
            for p in paketler
        ])
        st.dataframe(paket_df, use_container_width=True)

    # Otomatik mod kontrolü
    run_now = False
    if st.session_state.auto_mode:
        run_now = otomatik_atama_motoru(kuryeler, paketler, interval=5)
        if run_now:
            st.rerun()
    
    if 'run_assignment' in st.session_state and st.session_state.run_assignment:
        run_now = True
        st.session_state.run_assignment = False

    # Atama İşlemi
    if run_now or st.session_state.auto_mode:
        st.divider()
        st.subheader("🧮 Hungarian Algorithm Çalışıyor...")
        
        with st.spinner("Maliyet matrisi oluşturuluyor..."):
            # Maliyet matrisi oluştur
            cost_matrix, calculation_details, katsayilar = create_cost_matrix(kuryeler, paketler, mode)
            
            # Mod bilgisi göster
            st.success(f"🎯 **Seçili Mod:** {mode.upper()}")
            st.info(f"📊 **Katsayılar:** X1 (Restoran)={katsayilar['X1']}, X2 (Müşteri)={katsayilar['X2']}, Yük={katsayilar['yuk']}, X3 (Yön)={katsayilar['X3']}")
            st.caption(f"💡 {katsayilar['aciklama']}")
            
            # Maliyet matrisini görselleştir
            st.plotly_chart(visualize_cost_matrix(cost_matrix, kuryeler, paketler), use_container_width=True)
            
            # Detaylı hesaplama bilgilerini göster
            with st.expander("🔍 Detaylı Maliyet Hesaplamaları"):
                details_df = pd.DataFrame(calculation_details)
                st.dataframe(details_df, use_container_width=True)
                
                st.info(f"""
                **Formül ({mode.upper()} Mod):** 
                Skor = (X1 × {katsayilar['X1']}) + (X2 × {katsayilar['X2']}) + (Yük × {katsayilar['yuk']}) + (Trafik × {katsayilar['trafik']}) + (X3 × {katsayilar['X3']})
                
                - **X1**: Kurye → Restoran mesafesi (dk)
                - **X2**: Restoran → Müşteri mesafesi (dk) - **SLA kritik**
                - **Yük Cezası**: Mevcut paket sayısı × {katsayilar['yuk_carpan']} dk
                - **X3**: Yön uyumu cezası (0: aynı yön, 1: ters yön) × 20 dk
                """)
        
        with st.spinner("Optimum eşleşmeler hesaplanıyor..."):
            # Hungarian Algorithm ile atama yap
            assignments, _, _ = hungarian_assignment(kuryeler, paketler, mode, hard_limit)
        
        if len(assignments) == 0:
            st.error("❌ **ATAMA BAŞARISIZ:** Hiçbir kurye 60 dakika limitini sağlamıyor!")
        else:
            st.success(f"✅ **{len(assignments)} adet optimum eşleşme bulundu!**")
            
            # Atama Sonuçları Tablosu
            st.subheader("📋 Optimum Atama Sonuçları")
            
            atama_data = []
            for assignment in assignments:
                kurye = assignment['kurye']
                paket = assignment['paket']
                
                # Bu atamaya ait detayları bul
                detail = next((d for d in calculation_details 
                              if d['kurye_idx'] == assignment['kurye_idx'] 
                              and d['paket_idx'] == assignment['paket_idx']), None)
                
                atama_data.append({
                    "Kurye": kurye['id'],
                    "Durum": kurye['durum'],
                    "Paket ID": paket['id'],
                    "Restoran": paket['restoran_adi'],
                    "Müşteri": paket['musteri_adi'],
                    "X1 (Erişim)": f"{detail['X1']} dk" if detail else "-",
                    "X2 (Teslimat)": f"{detail['X2']} dk" if detail else "-",
                    "X3 (Yön)": f"{detail['X3_normalized']:.2f}" if detail else "-",
                    "Toplam Skor": assignment['maliyet'],
                    "Algoritma": "🇭🇺 Hungarian"
                })
            
            atama_df = pd.DataFrame(atama_data)
            st.dataframe(atama_df, use_container_width=True)
            
            # Toplam Sistem Maliyeti
            toplam_maliyet = sum([a['maliyet'] for a in assignments])
            col1, col2, col3 = st.columns(3)
            
            with col1:
                st.metric("Toplam Sistem Maliyeti", f"{toplam_maliyet:.1f} dk")
            with col2:
                st.metric("Ortalama Teslimat Süresi", f"{toplam_maliyet / len(assignments):.1f} dk")
            with col3:
                st.metric("Atanan Paket Sayısı", len(assignments))
            
            # Eşleşme Görselleştirmesi
            st.subheader("🔗 Kurye-Paket Eşleşmeleri")
            
            for assignment in assignments:
                kurye = assignment['kurye']
                paket = assignment['paket']
                
                col1, col2, col3 = st.columns([2, 1, 2])
                
                with col1:
                    st.info(f"**{kurye['id']}**\n\n{kurye['durum']} | {kurye['paket_sayisi']} paket")
                
                with col2:
                    st.markdown(f"<h2 style='text-align: center;'>→</h2>", unsafe_allow_html=True)
                    st.markdown(f"<p style='text-align: center;'>{assignment['maliyet']} dk</p>", unsafe_allow_html=True)
                
                with col3:
                    st.success(f"**Paket {paket['id']}**\n\n{paket['restoran_adi']} → {paket['musteri_adi']}")
            
            # Verimlilik Analizi
            if len(assignments) > 1:
                st.divider()
                st.subheader("📊 Verimlilik Analizi")
                
                fig = px.bar(
                    atama_df,
                    x='Kurye',
                    y='Toplam Skor',
                    color='Durum',
                    title="Kurye Bazlı Maliyet Dağılımı",
                    text_auto='.1f',
                    color_discrete_map={'Yolda': '#FF6B6B', 'Boşta': '#4ECDC4'}
                )
                
                st.plotly_chart(fig, use_container_width=True)
    
    # Otomatik mod bilgilendirmesi
    if st.session_state.auto_mode:
        st.sidebar.success("🔄 Otomatik mod aktif - Her 5 saniyede bir yenileniyor")
        time.sleep(5)
        st.rerun()


if __name__ == "__main__":
    main()
