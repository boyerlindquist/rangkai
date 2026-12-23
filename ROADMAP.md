# Rangkai.click - Product Roadmap & Parked Feature Ideas

> **ATURAN UTAMA SAAT INI (JANGAN DILANGGAR):**
> **Fokus cari user & pembeli pertama dulu** (Threads early users + organik Reels/TikTok + Clicky + outreach WO) sebelum membangun fitur baru. Fitur di bawah ini sengaja **diparkir** dan baru dieksekusi setelah syarat validasi terpenuhi.

---

## Parkir #1: Add-On "WO Back-Office" (Monthly Subscription)
- **Status:** Parked (menunggu validasi dari minimal 2-3 owner WO yang siap pakai/bayar)
- **Latar Belakang & Benchmarking:**
  - Kompetitor seperti `ruangvendor.com` fokus 100% pada back-office B2B vendor (CRM, Form Order, Invoice PDF, Kontrak, Katalog Paket, Kalkulator HPP, Fee Crew, Arus Kas) dengan harga langganan `Rp 99rb - Rp 149rb / bulan`, namun lemah di sisi pengalaman calon pengantin dan tidak punya database 5.500+ vendor.
  - Rangkai.click unggul di pengalaman pasangan + kolaborasi WO (`Rp 99rb` Couple / `Rp 299rb` WO sekali bayar + Data 5.500+ Vendor).
- **Model Monetisasi (Hybrid):**
  - Core Workspace tetap **sekali bayar** (zero lock-in ketakutan data klien hilang).
  - Fitur administrasi bisnis WO dijual sebagai **Add-On Prepaid Bulanan / Tahunan** via QRIS/VA Sumopod (target harga kisaran **`Rp 49rb - Rp 79rb / bulan`** atau paket tahunan hemat, dengan reminder H-3 sebelum masa aktif habis).
  - Jika masa aktif add-on berhenti, workspace klien tetap aman dan bisa diakses; hanya pembuatan invoice/CRM/entry back-office baru yang di-pause.
- **Ruang Lingkup MVP Fase 1 (Fokus Khusus WO, Bukan Vendor Foto/Dekor/MUA):**
  1. **CRM Leads & Public Form Order Link:** Link form publik ber-logo whitelabel WO -> calon klien isi data mempelai, tanggal, jumlah tamu, dan estimasi budget -> masuk pipeline (*Inquiry -> Negosiasi -> DP -> Deal*) -> **1 klik "Aktifkan Workspace Klien"** otomatis membuat workspace Rangkai lengkap.
  2. **Katalog Paket Jasa WO:** Daftar paket layanan WO beserta rincian item dan harga jual.
  3. **Invoice PDF Whitelabel & Tracking Termin Klien:** Pembuatan tagihan DP / termin / pelunasan jasa WO dalam format PDF menggunakan logo whitelabel dari `/wo/branding/`.
  4. **Kontrak Kerjasama Digital:** Template draf perjanjian WO <-> klien + export PDF.
  5. **Rekap Fee Crew & Arus Kas Internal WO:** Pencatatan honor/fee per crew per project (status dibayar/belum) + arus kas masuk/keluar internal usaha WO (100% privat, tidak terlihat klien).
- **Hal yang Sengaja Tidak Dibuat (Anti-Bloat):**
  - Tidak membuat modul *post-production* fotografer, manajemen inventaris dekorasi, atau kalkulator HPP katering/dekor agar Rangkai tetap fokus dan ringan.

---

## Parkir #2: Pengembangan Ekosistem 5.500+ Direktori Vendor
- **Status:** Parked (setelah traffic organik `/direktori/` & SEO Search Console mulai naik)
- **Ide Fitur:**
  - Memperluas rute `/direktori/claim/` menjadi microsite profil vendor yang bisa diklaim & dikelola sendiri oleh vendor (update harga paket, foto, kontak WA), sehingga 5.589+ vendor terkurasi terhubung langsung ke calon pengantin aktif di workspace Rangkai.

---

## Parkir #3: Penguatan Konversi Landing & Ads Readiness
- **Status:** Dikerjakan setelah ada 3-5 transaksi organik pertama & testimoni asli
- **Checklist:**
  - Pasang testimoni asli dari early users Threads / WO di `landing.html`.
  - Aktifkan `GA4_MEASUREMENT_ID` dan `META_PIXEL_ID` di `.env` VPS + verifikasi event `Purchase`.
  - Jalankan tes kecil Meta Ads (`Rp 30rb - Rp 50rb/hari`) memakai paket video `9:16` (Reels/Stories) + `4:5` (Feed) yang sudah tersedia di `promo_videos/video_studio/export/`.
