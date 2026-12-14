# Analisis Hasil Inferensi Ontologi Food Delivery

Pada **8.000 pesanan asli**, ontologi mengklasifikasikan **177 pesanan unik (2,21%)** sebagai `FlaggedOrder`. Setelah 40 pesanan sintetis ditambahkan, jumlahnya menjadi **207 dari 8.040 pesanan (2,57%)**. Seluruh penambahan berasal dari 30 anomali yang sengaja dibuat. Sepuluh pesanan kontrol sintetis tidak terklasifikasi sebagai anomali.

Prioritas tindak lanjut bergantung pada penyebabnya. Risiko churn perlu ditinjau oleh layanan pelanggan, margin nonpositif perlu diperiksa terhadap rincian biaya, hambatan logistik perlu ditelusuri lewat data perjalanan, dan anomali kanal perlu ditelusuri ke sistem sumber.

## 1. Data dan cara verifikasi

- **Data asli.** [Dataset utama](data/dataset.csv) berisi 8.000 pesanan dan direpresentasikan oleh [ABox utama](ontology/abox.ttl).
- **Data uji.** [Dataset sintetis](data/dataset_anomaly_synthetic.csv) berisi 30 anomali dan 10 kontrol. Data itu ditambahkan ke [dataset gabungan](data/dataset_with_anomaly.csv) yang direpresentasikan oleh [ABox gabungan](ontology/abox_with_anomaly.ttl).
- **Verifikasi.** Enam aturan dari [skema ontologi](ontology/tbox_schema.ttl) dijalankan melalui **SWRLAPI/Drools** pada kedua ABox. Keanggotaan kelas dicocokkan per ID dengan perhitungan kondisi aturan pada fakta pesanan. Pemicu 4a dan 4b dihitung dari fakta masing-masing karena kedua aturan menghasilkan kelas `DataAnomalyOrder` yang sama.

Angka di bawah menghitung **pesanan**, sehingga satu pelanggan bisa terwakili lebih dari sekali. Rasio ongkir ditampilkan dalam persen agar mudah dibaca. Nilai `0,5089` pada ABox berarti 50,89% dari nilai pesanan.

## 2. Ringkasan hasil inferensi

| Aturan atau kelas | Asli (8.000) | Sintetis (40) | Gabungan (8.040) | Persentase data asli |
|---|---:|---:|---:|---:|
| Rule 1 · `ChurnRiskOrder` | 50 | 0 | 50 | 0,63% |
| Rule 1 versi longgar · `ChurnRiskOrderLoose` | 196 | 0 | 196 | 2,45% |
| Rule 2 · `BleedingMarginOrder` | 91 | 0 | 91 | 1,14% |
| Rule 3 · `LogisticsBottleneckOrder` | 46 | 0 | 46 | 0,58% |
| Rule 4a · jarak pengiriman pada kanal on-site | 0 | 20 | 20 | 0,00% |
| Rule 4b · ongkir pada kanal on-site | 0 | 20 | 20 | 0,00% |
| `DataAnomalyOrder` · gabungan unik Rule 4a dan 4b | 0 | 30 | 30 | 0,00% |
| **`FlaggedOrder` · gabungan unik kelas masalah utama** | **177** | **30** | **207** | **2,21%** |

`FlaggedOrder` mencakup risiko churn ketat, margin nonpositif, hambatan logistik, dan anomali data melalui hierarki kelas OWL. `ChurnRiskOrderLoose` berada langsung di bawah `Order` sebagai kelas peringatan dini. Pesanan dalam kelas longgar bisa ikut masuk `FlaggedOrder` ketika memenuhi salah satu aturan masalah utama.

### Pesanan yang memicu beberapa aturan

| Kombinasi kelas masalah pada data asli | Pesanan unik |
|---|---:|
| Risiko churn ketat saja | 41 |
| Margin nonpositif saja | 88 |
| Hambatan logistik saja | 38 |
| Risiko churn ketat dan hambatan logistik | 7 |
| Risiko churn ketat dan margin nonpositif | 2 |
| Hambatan logistik dan margin nonpositif | 1 |
| Ketiga kelas sekaligus | 0 |
| **Total** | **177** |

Seluruh **50** pesanan risiko churn ketat memenuhi kriteria versi longgar. Versi longgar mencakup **146 pesanan tambahan**. Dari 146 itu, **16** sudah masuk `FlaggedOrder` karena margin atau logistik dan **130** sisanya hanya memicu peringatan dini. Jika kedua daftar digabung untuk pemantauan, cakupannya **307 pesanan unik** pada data asli.

## 3. Contoh, alasan klasifikasi, dan keputusan

### 3.1 Rule 1 · Risiko churn ketat

| Pesanan | Fakta yang diuji | Alasan masuk inferensi |
|---|---|---|
| `ord_01100132802c` · Jakarta | Pemenuhan **69,1 menit**; ongkir **50,89%**; rating **2,0** | Waktu > 45 menit, rasio ongkir > 50%, dan rating ≤ 2,5. Ketiganya terpenuhi. |
| `ord_06ef33d1769f` · Toronto | Pemenuhan **86,7 menit**; ongkir **67,81%**; rating **2,5** | Rating tepat di batas 2,5 tetap memenuhi syarat. Kedua kondisi lainnya juga terpenuhi. |

**Keputusan.** Masukkan pesanan ke antrean layanan pelanggan. Periksa waktu yang dijanjikan, keluhan, dan riwayat pesanan jika tersedia. Pada contoh Jakarta, 69,1 menit terdiri dari 25 menit persiapan dan 44,1 menit pengantaran. Lacak kedua tahap untuk mencari sumber keterlambatan. Bila keluhan terkonfirmasi, tindak lanjuti sesuai kebijakan layanan. Pantau keluhan berulang dan pemesanan ulang untuk menilai hasil tindak lanjut.

Seluruh 50 kasus pada data asli berasal dari aplikasi. Kondisi kanal sendiri tidak dipakai oleh Rule 1. Label ini menandai **risiko pada pesanan**. Konfirmasi churn membutuhkan riwayat pelanggan dan periode pengamatan yang sesuai.

### 3.2 Rule 1 versi longgar · Peringatan dini churn

| Pesanan | Fakta yang diuji | Alasan masuk inferensi |
|---|---|---|
| `ord_082bf4efc844` · Jakarta | Pemenuhan **53,2 menit**; ongkir **36,87%**; rating **3,0** | Waktu > 45 menit, rasio > 30%, dan rating ≤ 3. Rasio dan rating di luar ambang versi ketat. |
| `ord_0a5a7d6af493` · Berlin | Pemenuhan **104,0 menit**; ongkir **43,16%**; rating **2,5** | Ketiga syarat longgar terpenuhi. Rasio ongkir belum melewati ambang ketat 50%. |

**Keputusan.** Masukkan 130 pesanan yang hanya memicu versi longgar ke daftar pemantauan. Dahulukan keluhan berulang atau keterlambatan ekstrem untuk peninjauan manual. Gunakan daftar ini untuk melihat pola waktu dan ongkir menurut kota atau kelompok pesanan. Pisahkan jumlah peringatan dini dari jumlah kasus yang membutuhkan tindak lanjut langsung.

### 3.3 Rule 2 · Margin restoran nonpositif

| Pesanan | Fakta yang diuji | Alasan masuk inferensi |
|---|---|---|
| `ord_00a14f6a90ed` · Tokyo | Online Delivery App; margin **−USD 0,02**; nilai pesanan **USD 4,00**; diskon **USD 0,00** | Kanal aplikasi dan margin ≤ USD 0. Pesanan tetap terdeteksi ketika diskon nol. |
| `ord_0337e00c92a2` · Berlin | Online Delivery App; margin **−USD 0,21**; nilai pesanan **USD 3,50**; diskon **USD 1,20** | Kanal aplikasi dan margin ≤ USD 0. Nilai diskon memberi konteks untuk penyelidikan. |

**Keputusan.** Rekonsiliasi estimasi margin dengan rincian biaya restoran, komisi, dan pembagian subsidi promo. Untuk pesanan Tokyo, mulai dari biaya dan komisi karena diskonnya nol. Untuk pesanan Berlin, periksa juga porsi diskon yang ditanggung restoran. Jika pola rugi berulang, uji perubahan minimum pesanan atau skema promo pada segmen terkait. Pantau margin per pesanan dan perubahan volume pemesanan setelah penyesuaian.

Dari 91 pesanan terdeteksi, **57 memakai diskon dan 34 tanpa diskon**. Angka tersebut mendukung pemeriksaan di kedua kelompok. Atribut margin yang digunakan adalah estimasi pada dataset.

### 3.4 Rule 3 · Hambatan logistik

| Pesanan | Fakta yang diuji | Alasan masuk inferensi |
|---|---|---|
| `ord_03598929bcca` · New York | **Heavy Rain / Storm**; jarak **5,1 km**; kecepatan **9,36 km/jam** | Cuaca termasuk `AdverseWeather`, jarak > 5 km, dan kecepatan < 10 km/jam. |
| `ord_0501fbaf4112` · Jakarta | **Heavy Rain / Storm**; jarak **6,8 km**; kecepatan **9,71 km/jam** | Ketiga syarat terpenuhi. Rasio ongkir dan rating berada di luar kondisi aturan ini. |

**Keputusan.** Tim operasional memeriksa keterlambatan penugasan, rute, dan durasi antar. Jika pola berulang pada rute serupa saat hujan, sesuaikan estimasi waktu tiba, radius layanan, atau ketersediaan kurir. Ukur perubahan ketepatan waktu dan frekuensi kasus yang memenuhi Rule 3.

Sebanyak **44 dari 46** kasus terjadi saat hujan lebat atau badai, dan dua saat hujan. Angka ini menggambarkan kasus yang memenuhi aturan. Untuk membandingkan tingkat gangguan antarjenis cuaca, gunakan jumlah seluruh pesanan yang memenuhi cakupan pada masing-masing kondisi sebagai pembagi.

### 3.5 Rule 4a dan 4b · Anomali kanal on-site

Dalam ontologi, `OnSiteChannel` mencakup **Dine-In POS** dan **Takeaway / Pickup**. Rule 4a memeriksa jarak > 0 km. Rule 4b memeriksa ongkir > USD 0. Satu pemicu sudah cukup untuk memasukkan pesanan ke `DataAnomalyOrder`.

| Pesanan sintetis | Kanal | Jarak | Ongkir | Hasil dan alasan |
|---|---|---:|---:|---|
| `syn_anom_dist_001` | Dine-In POS | 0,6 km | USD 0,00 | **4a**. Kanal on-site memiliki jarak pengiriman positif. |
| `syn_anom_fee_001` | Dine-In POS | 0 km | USD 0,75 | **4b**. Ongkir positif tercatat pada kanal on-site. |
| `syn_anom_both_001` | Dine-In POS | 0,9 km | USD 2,15 | **4a dan 4b**. Kedua kondisi terpenuhi dan pesanan dihitung satu kali. |
| `syn_ctrl_norm_001` | Dine-In POS | 0 km | USD 0,00 | **Tanpa flag**. Kedua nilai sesuai dengan kondisi kontrol on-site. |
| `syn_ctrl_norm_007` | Online Delivery App | 1,8 km | USD 2,50 | **Tanpa flag**. Jarak dan ongkir relevan untuk kanal delivery. |

Masing-masing jalur menangkap **20 pesanan** dengan **10 pesanan** memenuhi keduanya, sehingga totalnya **30 pesanan unik**. Seluruh 30 anomali terdeteksi dan seluruh 10 kontrol lolos dari kedua aturan pada set uji ini. Pada data asli, tidak ada pesanan yang memenuhi pola anomali kanal yang diperiksa.

**Keputusan.** Kirim kasus serupa pada data operasional ke tim kualitas data untuk direkonsiliasi sebelum dipakai dalam analitik terkait. Untuk **4a**, cek pemetaan kanal dan asal nilai jarak. Untuk **4b**, cocokkan rincian tagihan untuk membedakan ongkir dari biaya lain. Jika keduanya aktif, periksa apakah transaksi delivery salah diberi label on-site. Koreksi berdasarkan catatan sumber dan catat perubahannya. Pesanan sintetis di atas digunakan untuk pengujian aturan.

## 4. Penanganan kasus yang muncul di beberapa kelas

Buat **satu tiket per `order_id`** dan simpan semua alasan inferensi pada tiket tersebut. Atur penanggung jawab sesuai dampak yang perlu diperiksa.

| Kombinasi dan contoh | Bukti dari pesanan | Tindak lanjut |
|---|---|---|
| **Churn ketat + logistik** · `ord_78cb81acb08c`, Jakarta | 108 menit; ongkir 53,52%; rating 2,5; hujan lebat/badai; 11,8 km; 9,44 km/jam | Layanan pelanggan menangani dampak ke pelanggan. Operasional menelusuri keterlambatan dan rute pada tiket yang sama. |
| **Churn ketat + margin** · `ord_db3ee014603d`, Mumbai | 70,3 menit; ongkir 216,67% dari nilai pesanan; rating 2,5; kanal aplikasi; margin −USD 0,08 | Tinjau keluhan dan rasio ongkir. Rekonsiliasi biaya sebelum menentukan perubahan promo atau kompensasi. |
| **Logistik + margin** · `ord_21d00560c495`, Berlin | Hujan lebat/badai; 7,1 km; 9,34 km/jam; kanal aplikasi; margin −USD 0,21 | Periksa kelayakan rute dan biaya per pesanan bersamaan agar perbaikan layanan bisa dinilai bersama dampaknya terhadap margin. |

### Batas penggunaan hasil

- **Keanggotaan kelas menunjukkan kondisi yang terpenuhi.** Penyebab seperti keterlambatan penugasan, komisi, atau kesalahan kanal tetap perlu dikonfirmasi ke sumber data.
- **Pesanan tanpa flag masih bisa punya kendala lain.** Properti yang tidak tersedia, misalnya kecepatan pengiriman yang tidak ditulis pada pesanan berjarak nol, tidak memberi bukti yang dibutuhkan untuk memicu aturan.
- **Uji sintetis mengukur cakupan skenario yang dirancang.** Hasil 30 anomali terdeteksi dan 10 kontrol lolos berlaku pada set uji itu. Penggunaan operasional perlu evaluasi pada kasus yang dilabeli dan dikonfirmasi dari sistem sumber.
