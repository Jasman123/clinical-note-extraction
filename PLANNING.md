# Planning: Clinical Note Extraction

Soal: [NoscAi AI Engineer exercise](https://github.com/noscai/hiring-challenges/tree/main/ai-engineer)

- **Batas pengerjaan:** 60-90 menit
- **Dikumpulkan:** dalam 72 jam (tenggat: _isi tanggal dan jam_)
- **Status:** draf, belum disetujui

## 1. Tujuan

Mengubah 5 catatan klinis bahasa Jerman (sintetis) menjadi JSON yang ketat:

| Field | Isi |
|---|---|
| `symptoms` | daftar gejala |
| `medications` | `name`, `dose` (boleh `null`), `status`: `active`, `stopped`, `prescribed`, atau `uncertain` |
| `allergies_or_warnings` | alergi dan peringatan |
| `follow_up_actions` | tindak lanjut |
| `uncertainty_flags` | hal yang hilang, tidak jelas, atau perlu dicek dokter |

Aturan utama: dosis, tanggal, dan diagnosis tidak boleh dikarang.

## 2. Prinsip dan alur

Model hanya mengusulkan jawaban, lalu kode biasa memeriksanya terhadap catatan asli. Ini penting karena model 1.7B kecil dan bisa salah.

1. Catatan dan prompt dikirim ke model lokal.
2. Jawaban divalidasi terhadap skema.
3. Isi jawaban dicek ke teks asli.
4. Kalau gagal, coba ulang maksimal 2 kali dengan pesan kesalahannya.
5. Kalau tetap gagal:
   - skema valid tetapi ada nilai bermasalah: nilai itu dibuang dan diberi flag
   - skema tidak valid: hasil kosong dengan flag "baca catatan asli"

## 3. Model lokal

- llama.cpp (`llama-server`) di `http://127.0.0.1:8085`
- Qwen3-1.7B Q4_K_M, jalan di RTX 3050 6 GB
- Sudah dites: chat, bahasa Jerman (ada salah tata bahasa), dan output JSON dengan skema
- Belum dites: catatan klinis

## 4. Tahapan

Target 85 menit. Berhenti di akhir tiap tahap untuk review.

- [ ] **Tahap 1: Kunci jawaban (10 menit).** Tulis hasil yang benar untuk 5 catatan, tanpa AI.
  - Selesai kalau: isinya sudah disetujui.
- [ ] **Tahap 2: Skema dan model (20 menit).** Pydantic, prompt, koneksi ke llama.cpp.
  - Selesai kalau: 1 catatan menghasilkan JSON valid.
- [ ] **Tahap 3: Pengaman (20 menit).** Cek dosis dan nama obat, retry, fallback.
  - Selesai kalau: jawaban yang sengaja dibuat salah tertangkap.
- [ ] **Tahap 4: Evaluasi (20 menit).** Skor, latency, token, dan estimasi biaya per catatan.
  - Selesai kalau: laporan untuk 5 catatan keluar.
- [ ] **Tahap 5: README (15 menit).** Setup 2 perintah dan Decision Log 5-6 baris.
  - Selesai kalau: bisa dijalankan dari clone baru.
- [ ] **Setelah itu:** rekam Loom 3-5 menit, beri akses repo ke reviewer, kirim.

## 5. Jebakan per catatan

| Catatan | Yang harus benar |
|---|---|
| 01 | "kein Fieber" bukan gejala. Ibuprofen 400mg dipakai bila perlu ("b. Bed."). |
| 02 | Amlodipin `stopped`, dihentikan sendiri oleh pasien. HCT 12.5mg baru dibahas ("besprochen"). Ramipril hanya dicatat sekali. |
| 03 | Daftar obat kosong, tetapi "tidak ada obat baru" bukan berarti tidak minum obat. Surat RS belum ada. "Selasa depan" tidak diubah menjadi tanggal. |
| 04 | Alergi penisilin baru dugaan ("V.a."). Penisilin tidak masuk daftar obat. Fosfomycin 3g `prescribed`. |
| 05 | "Metf... 1000?": dosis `null`, status `uncertain`. Metformin hanya dugaan. 14.05 tidak punya tahun. |

## 6. Cek evaluasi

1. Skema valid
2. Setiap dosis dan angka ada di teks asli
3. Setiap nama obat ada di teks asli
4. Status obat sesuai kunci jawaban
5. "kein Fieber" tidak menjadi gejala
6. Catatan 03, 04, dan 05 punya flag yang tepat
7. Penisilin tidak masuk daftar obat

## 7. Keputusan

Centang kalau setuju, atau ubah langsung.

- [ ] **Model:** mulai dari 1.7B. Pindah ke Qwen3-4B (unduhan 2,4 GB) hanya kalau skor evaluasi buruk, lalu bandingkan keduanya di Decision Log.
- [ ] **Reviewer tanpa GPU:** simpan jawaban asli model di repo sebagai mode *replay*, supaya bisa dijalankan tanpa llama.cpp.
- [ ] **Biaya:** biaya API $0. Jumlah token tetap dicatat, ditambah estimasi dengan harga acuan yang bisa diubah.
- [ ] **HCT di catatan 02:** `uncertain`, karena baru dibahas.
- [ ] **Diagnosis (Hypertonie, Zystitis):** skema tidak punya field-nya, jadi tidak dipaksa masuk gejala. Alasannya ditulis di Decision Log.
- [ ] **Bahasa:** isi hasil tetap Jerman seperti catatan asli, flag dalam bahasa Inggris.

## 8. Catatan saya

