# Food Delivery Ontology — Knowledge Base Dinamika Pasar & Logistik Global

Proyek Final Project mata kuliah **Rekayasa Sistem Berbasis Pengetahuan (RSBP)**, Institut Teknologi Sepuluh Nopember (ITS). Repositori ini membangun basis pengetahuan berbasis **OWL 2 + SWRL** untuk memodelkan transaksi pesanan *food delivery* global serta mendeteksi pesanan bermasalah (*flagged orders*) secara otomatis melalui inferensi reasoner.

---

## Struktur Direktori

```text
fp-ontology-rsbp/
├── data/
│   ├── dataset.csv                        # Dataset utama (8.000 transaksi, 26 kolom)
│   ├── dataset_anomaly_synthetic.csv      # Dataset sintetis uji Rule 4 (30 anomali + 10 kontrol)
│   └── dataset_with_anomaly.csv           # Gabungan dataset utama + sintetis (8.040 transaksi)
├── ontology/
│   ├── tbox_schema.ttl                    # Skema ontologi (TBox): kelas, properti, individu referensi, dan 6 aturan SWRL
│   ├── abox.ttl                           # Ontologi lengkap (TBox + 8.000 individu Order dari dataset.csv)
│   └── abox_with_anomaly.ttl              # Ontologi lengkap gabungan (TBox + 8.040 individu Order)
├── scripts/
│   ├── generate_abox.py                   # Pipeline ETL CSV -> Turtle ABox (memerlukan pandas)
│   └── generate_synthetic_anomaly.py      # Generator dataset sintetis DataAnomalyOrder & ABox (Python stdlib)
└── README.md
```

---

## Arsitektur Ontologi (TBox)

Skema didefinisikan pada [`ontology/tbox_schema.ttl`](ontology/tbox_schema.ttl) dengan IRI ontologi `http://rsbp.its.ac.id/ontology/food-delivery` (versi `1.0`) dan prefix utama:

```turtle
@prefix fd: <http://rsbp.its.ac.id/ontology/food-delivery#> .
```

### 1. Hierarki Kelas

```text
owl:Thing
├── fd:Order                          (disjoint dengan fd:Dimension)
│   ├── fd:FlaggedOrder               (kelas induk pesanan terindikasi bermasalah)
│   │   ├── fd:ChurnRiskOrder         (hasil inferensi Rule 1)
│   │   ├── fd:BleedingMarginOrder    (hasil inferensi Rule 2)
│   │   ├── fd:LogisticsBottleneckOrder (hasil inferensi Rule 3)
│   │   └── fd:DataAnomalyOrder       (hasil inferensi Rule 4a & 4b)
│   └── fd:ChurnRiskOrderLoose        (hasil inferensi Rule 1 ambang longgar)
└── fd:Dimension                      (seluruh 5 subkelas saling disjoint / owl:AllDisjointClasses)
    ├── fd:MetroCity                  (12 kota metropolitan)
    ├── fd:CuisineCategory            (7 kategori kuliner)
    ├── fd:OrderChannel               (3 saluran pemesanan)
    │   └── fd:OnSiteChannel          (≡ {fd:DineInPOS, fd:TakeawayPickup})
    ├── fd:WeatherCondition           (4 kondisi cuaca)
    │   └── fd:AdverseWeather         (≡ {fd:Rainy, fd:HeavyRainStorm})
    └── fd:SatisfactionTier           (4 tingkat kepuasan pelanggan)
```

Seluruh 30 individu referensi dimensi dideklarasikan saling berbeda (`owl:AllDifferent`):
- **MetroCity (12)**: `New York`, `Tokyo`, `Jakarta`, `London`, `Singapore`, `Paris`, `Sydney`, `Berlin`, `Sao Paulo`, `Seoul`, `Mumbai`, `Toronto`.
- **CuisineCategory (7)**: `Burgers & Fast Food`, `Japanese & Sushi`, `Italian & Pizza`, `Indonesian & Asian Street Food`, `Healthy & Bowls`, `Indian & Curries`, `Mexican & Tacos`.
- **OrderChannel (3)**: `Online Delivery App` (`fd:OnlineDeliveryApp`), `Dine-In POS` (`fd:DineInPOS`), `Takeaway / Pickup` (`fd:TakeawayPickup`).
- **WeatherCondition (4)**: `Clear`, `Cloudy / Fog` (`fd:CloudyFog`), `Rainy`, `Heavy Rain / Storm` (`fd:HeavyRainStorm`).
- **SatisfactionTier (4)**: `Delighted-5Star`, `Satisfied-4Star`, `Neutral-Tolerant-3Star`, `Dissatisfied-ChurRisk-1to2Star`.

### 2. Properti

Semua properti bersifat fungsional (`owl:FunctionalProperty`) dengan domain `fd:Order`.

**Object Properties**

| Properti | Range | Kolom CSV |
|---|---|---|
| `fd:hasCity` | `fd:MetroCity` | `metro_city` |
| `fd:hasCuisine` | `fd:CuisineCategory` | `cuisine_category` |
| `fd:hasChannel` | `fd:OrderChannel` | `order_channel` |
| `fd:hasWeather` | `fd:WeatherCondition` | `weather_condition` |
| `fd:hasSatisfactionTier` | `fd:SatisfactionTier` | `customer_satisfaction_tier` |

**Datatype Properties**

| Properti | Tipe | Keterangan |
|---|---|---|
| `fd:orderId` | `xsd:string` | Identitas unik pesanan (`order_id`) |
| `fd:orderValueUsd` | `xsd:decimal` | Nilai pesanan bruto dalam USD |
| `fd:discountUsd` | `xsd:decimal` | Nilai diskon promo dalam USD |
| `fd:deliveryFeeUsd` | `xsd:decimal` | Biaya pengiriman dalam USD |
| `fd:deliveryDistanceKm` | `xsd:decimal` | Jarak pengiriman dalam km |
| `fd:totalFulfillmentMin` | `xsd:decimal` | Total waktu pemenuhan pesanan dalam menit |
| `fd:customerRating` | `xsd:decimal` | Rating pelanggan (skala `1.0`–`5.0`) |
| `fd:restaurantNetMarginUsd` | `xsd:decimal` | Estimasi margin bersih restoran dalam USD (dapat bernilai negatif) |
| `fd:deliveryFeeRatio` | `xsd:decimal` | Rasio ongkir terhadap nilai pesanan (`delivery_fee_ratio` atau `fee / order_value`) |
| `fd:deliverySpeedKmh` | `xsd:decimal` | Kecepatan pengantaran (km/jam); hanya ditulis pada ABox bila `deliveryDistanceKm > 0` |
| `fd:confidenceScore` | `xsd:decimal` | Skor bawaan dataset (`confidence_score`, pembanding) |
| `fd:marketRationale` | `xsd:string` | Narasi dinamika pasar bawaan dataset (`cot_market_dynamics_rationale`, pembanding) |

---

## Aturan Inferensi SWRL

Enam aturan SWRL tertanam langsung di [`ontology/tbox_schema.ttl`](ontology/tbox_schema.ttl):

| Label Aturan | Kelas Target | Ekspresi SWRL |
|---|---|---|
| `Rule1_ChurnRisk` | `fd:ChurnRiskOrder` | `Order(?o) ^ totalFulfillmentMin(?o, ?t) ^ swrlb:greaterThan(?t, 45) ^ deliveryFeeRatio(?o, ?r) ^ swrlb:greaterThan(?r, 0.5) ^ customerRating(?o, ?s) ^ swrlb:lessThanOrEqual(?s, 2.5) -> ChurnRiskOrder(?o)` |
| `Rule1_ChurnRiskLoose` | `fd:ChurnRiskOrderLoose` | `Order(?o) ^ totalFulfillmentMin(?o, ?t) ^ swrlb:greaterThan(?t, 45) ^ deliveryFeeRatio(?o, ?r) ^ swrlb:greaterThan(?r, 0.3) ^ customerRating(?o, ?s) ^ swrlb:lessThanOrEqual(?s, 3) -> ChurnRiskOrderLoose(?o)` |
| `Rule2_BleedingMargin` | `fd:BleedingMarginOrder` | `Order(?o) ^ hasChannel(?o, OnlineDeliveryApp) ^ restaurantNetMarginUsd(?o, ?m) ^ swrlb:lessThanOrEqual(?m, 0) -> BleedingMarginOrder(?o)` |
| `Rule3_LogisticsBottleneck` | `fd:LogisticsBottleneckOrder` | `Order(?o) ^ hasWeather(?o, ?w) ^ AdverseWeather(?w) ^ deliveryDistanceKm(?o, ?d) ^ swrlb:greaterThan(?d, 5) ^ deliverySpeedKmh(?o, ?v) ^ swrlb:lessThan(?v, 10) -> LogisticsBottleneckOrder(?o)` |
| `Rule4a_DataAnomaly_Distance` | `fd:DataAnomalyOrder` | `Order(?o) ^ hasChannel(?o, ?c) ^ OnSiteChannel(?c) ^ deliveryDistanceKm(?o, ?d) ^ swrlb:greaterThan(?d, 0) -> DataAnomalyOrder(?o)` |
| `Rule4b_DataAnomaly_Fee` | `fd:DataAnomalyOrder` | `Order(?o) ^ hasChannel(?o, ?c) ^ OnSiteChannel(?c) ^ deliveryFeeUsd(?o, ?f) ^ swrlb:greaterThan(?f, 0) -> DataAnomalyOrder(?o)` |

---

## Dataset & Statistik Evaluasi

### 1. Dataset Utama vs. Dataset Sintetis

Dataset asli (`data/dataset.csv`, 8.000 baris) bersih dari inkonsistensi kanal *on-site*, sehingga memiliki **0** kasus `DataAnomalyOrder`. Untuk menguji efektivitas `Rule4a` dan `Rule4b` secara menyeluruh tanpa memodifikasi data asli, dibuat dataset sintetis (`data/dataset_anomaly_synthetic.csv`, 40 baris) dan versi gabungannya (`data/dataset_with_anomaly.csv`, 8.040 baris).

**Komposisi `data/dataset_anomaly_synthetic.csv` (40 baris):**

| Prefix `order_id` | Kanal | Karakteristik | Rule 4a | Rule 4b | Jumlah |
|---|---|---|:---:|:---:|---:|
| `syn_anom_dist_001..010` | 5 Dine-In POS, 5 Takeaway / Pickup | `delivery_distance_km > 0`, `delivery_fee_usd = 0` | Ya | Tidak | 10 |
| `syn_anom_fee_001..010` | 5 Dine-In POS, 5 Takeaway / Pickup | `delivery_distance_km = 0`, `delivery_fee_usd > 0` | Tidak | Ya | 10 |
| `syn_anom_both_001..010` | 5 Dine-In POS, 5 Takeaway / Pickup | `delivery_distance_km > 0` & `delivery_fee_usd > 0` | Ya | Ya | 10 |
| `syn_ctrl_norm_001..006` | 3 Dine-In POS, 3 Takeaway / Pickup | Kontrol normal *on-site* (`dist = 0`, `fee = 0`) | Tidak | Tidak | 6 |
| `syn_ctrl_norm_007..010` | 4 Online Delivery App | Kontrol normal *delivery* (`dist > 0`, `fee > 0`) | Tidak | Tidak | 4 |

### 2. Ringkasan Jumlah Hasil Inferensi per Aturan

| Aturan SWRL / Kelas | `dataset.csv` (8.000) | `dataset_anomaly_synthetic.csv` (40) | `dataset_with_anomaly.csv` (8.040) |
|---|---:|---:|---:|
| `Rule1_ChurnRisk` (`ChurnRiskOrder`) | 50 | 0 | 50 |
| `Rule1_ChurnRiskLoose` (`ChurnRiskOrderLoose`) | 196 | 0 | 196 |
| `Rule2_BleedingMargin` (`BleedingMarginOrder`) | 91 | 0 | 91 |
| `Rule3_LogisticsBottleneck` (`LogisticsBottleneckOrder`) | 46 | 0 | 46 |
| `Rule4a_DataAnomaly_Distance` | 0 | 20 | 20 |
| `Rule4b_DataAnomaly_Fee` | 0 | 20 | 20 |
| **Total `DataAnomalyOrder` (Rule 4a ∪ 4b)** | **0** | **30** | **30** |

---

## Penggunaan Skrip

### Prasyarat
- **Python 3.10+**
- `pandas` — hanya diperlukan untuk [`scripts/generate_abox.py`](scripts/generate_abox.py).
- [`scripts/generate_synthetic_anomaly.py`](scripts/generate_synthetic_anomaly.py) berjalan sepenuhnya dengan Python *standard library* tanpa instalasi paket tambahan.

### 1. Membangun ABox dari CSV (`scripts/generate_abox.py`)

Menghasilkan `ontology/abox.ttl` dari `data/dataset.csv` dan `ontology/tbox_schema.ttl`:

```bash
python scripts/generate_abox.py
```

Atau dengan path kustom (misalnya untuk dataset gabungan):

```bash
python scripts/generate_abox.py \
  --csv data/dataset_with_anomaly.csv \
  --tbox ontology/tbox_schema.ttl \
  --out ontology/abox_with_anomaly.ttl
```

### 2. Membuat Dataset Sintetis Anomali & ABox (`scripts/generate_synthetic_anomaly.py`)

Menghasilkan ulang `dataset_anomaly_synthetic.csv`, `dataset_with_anomaly.csv`, `abox_with_anomaly.ttl` (serta `abox_anomaly_test.ttl` bila diinginkan untuk uji ringan di Protégé):

```bash
python scripts/generate_synthetic_anomaly.py --seed 42
```

Opsi CLI yang tersedia: `--seed`, `--orig-csv`, `--tbox`, `--synth-csv`, `--merged-csv`, `--synth-abox`, dan `--merged-abox`.

---

## Pengujian Inferensi di Protégé

1. Buka [Protégé](https://protege.stanford.edu/) dan muat salah satu file ontologi:
   - `ontology/abox.ttl` — untuk mengevaluasi 8.000 data asli (Rule 1–3).
   - `ontology/abox_with_anomaly.ttl` — untuk mengevaluasi seluruh aturan termasuk Rule 4a & 4b (8.040 individu).
2. Pilih reasoner yang mendukung aturan SWRL + *built-ins* (seperti **Pellet** / **Openllet**, atau **SWRLTab + Drools**), lalu jalankan **Reasoner → Start reasoner**.
3. Periksa tab **Entities → Classes → `Order` → `FlaggedOrder`** untuk melihat jumlah dan daftar individu terinferensi pada masing-masing subkelas (`ChurnRiskOrder`, `BleedingMarginOrder`, `LogisticsBottleneckOrder`, dan `DataAnomalyOrder`).
4. Verifikasi bahwa pada `abox_with_anomaly.ttl`, tepat **30** individu (`order_syn_anom_dist_001..010`, `order_syn_anom_fee_001..010`, `order_syn_anom_both_001..010`) diklasifikasikan sebagai `DataAnomalyOrder`, sedangkan **10** individu kontrol (`order_syn_ctrl_norm_001..010`) tidak masuk ke kelas `FlaggedOrder` mana pun.
