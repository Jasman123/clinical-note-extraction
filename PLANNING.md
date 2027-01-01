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

Alurnya satu loop `for` biasa. Ini ringkasannya; detail tiap langkah ada di [PIPELINE.md](PIPELINE.md), dan itu yang berlaku kalau ada perbedaan.

```text
catatan -> extract -> validate -> ground -> flag -> JSON
              ^           |          |
              +---retry---+----------+     (maksimal 2 kali, dengan pesan kesalahannya)

skema tetap tidak valid setelah retry habis -> fallback -> flag -> JSON
```

| Langkah | Tugas |
|---|---|
| `extract` | kirim catatan dan prompt ke model, simpan jawaban mentah, latency, dan token |
| `validate` | cek jawaban dengan Pydantic |
| `ground` | cek nama obat dan dosis ke teks asli; kalau retry habis, nilai bermasalah dibuang dan diberi flag |
| `flag` | tambah flag dari penanda umum: `V.a.`, `?`, `nicht gesichert`, `unleserlich`, `liegt noch nicht vor` |
| `fallback` | hasil kosong dengan flag "baca catatan asli" |

Aturan pemeriksaan:

- Dosis harus punya satuan, muncul tepat setelah nama obatnya, dan tidak diikuti `?`. Angka yang sekadar ada di teks belum cukup (contoh: `1000` di catatan 05).
- Aturan dibuat umum, tidak khusus per nomor catatan.

### Stack

| Alat | Dipakai untuk |
|---|---|
| Pydantic | skema ketat dan pembacaan `.env` |
| LangChain (`langchain-openai`) | `ChatOpenAI` ke server OpenAI-compatible (llama.cpp, vLLM, OpenRouter) dan structured output JSON |
| Python biasa | loop `for`, retry, dan fallback |

LangChain hanya dipakai untuk memanggil model dan meminta JSON sesuai skema Pydantic. Tidak memakai LangGraph atau FastAPI: soal membolehkan "script or service", dan retry 2 kali cukup dengan loop.

### Struktur kode

Urutan penulisan, alasan, dan hubungan antar-file ada di [CODE_PLAN.md](CODE_PLAN.md).

| File | Isi |
|---|---|
| `app/schema.py` | model Pydantic |
| `app/llm.py` | konfigurasi, prompt, `ChatOpenAI`, dan mode replay |
| `app/guards.py` | pemeriksaan ke teks asli (fungsi biasa, tanpa AI) |
| `app/flags.py` | flag otomatis dalam Inggris dan Jerman |
| `app/pipeline.py` | loop `for`, retry, dan fallback |
| `app/main.py` | script: jalankan semua catatan, cetak JSON |
| `evaluate.py` | skor, latency, token, dan biaya |
| `tests/test_guards.py` | jawaban yang sengaja dibuat salah harus tertangkap |
| `tests/test_flags.py` | ketidakpastian selalu muncul, flag model tidak hilang |
| `data/expected.json` | kunci jawaban |
| `data/replay_thinking_off.json`, `data/replay_thinking_on.json` | jawaban asli model per mode thinking |

## 3. Model lokal

- llama.cpp (`llama-server`); alamat, key, dan nama model dibaca dari `.env`
- [ ] Server bisa dihubungi dari komputer ini (bereskan sebelum waktu 90 menit dimulai)
- Qwen3-1.7B Q4_K_M, jalan di RTX 3050 6 GB
- Sudah dites: chat, bahasa Jerman (ada salah tata bahasa), dan output JSON dengan skema
- Belum dites: catatan klinis

## 4. Tahapan

Target 85 menit. Berhenti di akhir tiap tahap untuk review.

- [ ] **Tahap 1: Kunci jawaban (10 menit).** Tulis hasil yang benar untuk 5 catatan. Draf dibuat AI, lalu diperiksa manual ke catatan asli.
  - Selesai kalau: isinya sudah disetujui.
- [ ] **Tahap 2: Skema dan model (20 menit).** Pydantic, prompt, `ChatOpenAI`, dan satu panggilan tanpa retry.
  - Selesai kalau: 1 catatan menghasilkan JSON valid.
- [ ] **Tahap 3: Pengaman (20 menit).** Fungsi `ground`, `flag`, dan `fallback`, ditambah loop retry.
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
8. Isi penting ditemukan (contoh: Ramipril di catatan 02), supaya hasil kosong tidak lulus
9. Jumlah retry dan fallback dicatat per catatan

**Bonus, di luar skor lulus:** aturan pakai ikut tersalin di `dose` (catatan 01, 02, dan 04). Cek dosis hanya membandingkan kekuatannya.

### Keterbatasan kunci jawaban

Saya AI engineer, bukan tenaga medis. Saya bisa memastikan kunci jawaban setia pada teks catatan dan desain evaluasinya benar, tetapi tidak bisa memastikan kebenaran klinisnya.

**Yang menjadi tanggung jawab saya**

- Setiap obat, dosis, angka, dan tanggal di `data/expected.json` bisa ditelusuri ke teks catatan.
- Label mengikuti apa yang tertulis, bukan tafsiran medis. Yang tidak jelas ditandai `uncertain` atau diberi flag, tidak ditebak.
- Kunci jawaban diuji dengan jawaban yang sengaja dibuat salah. Jawaban itu harus tertangkap.
- Label yang bisa diperdebatkan dicatat di bagian 7, beserta alasannya.

**Keterbatasan**

1. **Belum diperiksa tenaga medis.** Beberapa label perlu penilaian klinis, misalnya status HCT dan tempat Knöchelödem di catatan 02. Untuk pemakaian nyata, kunci jawaban harus disetujui dokter.
2. **Draf dibuat AI.** Kesalahan tafsir AI bisa ikut masuk ke kunci, jadi setiap label diperiksa manual ke catatan asli.
3. **Evaluasi mencocokkan kata, bukan makna.** Flag yang menyebut `HCT` dengan kesimpulan salah tetap lolos, jadi flag juga dibaca manual.
4. **Hanya 5 catatan, dan aturan dibuat dari catatan yang sama.** Skor tinggi belum membuktikan sistem bekerja pada catatan baru.
5. **Variasi ejaan.** Catatan 02 menulis `Knochelodem`, bukan `Knöchelödem`. Pencocokan harus menyamakan `ö`, `oe`, dan `o` (juga `ä` dan `ü`), supaya jawaban benar tidak dinilai salah.

## 7. Keputusan

Centang kalau setuju, atau ubah langsung.

- [x] **Stack:** Pydantic, LangChain (`ChatOpenAI` dan structured output), dan loop `for` dengan retry maksimal 2 kali. Tanpa LangGraph dan FastAPI.
- [x] **Isi `dose`:** kekuatan wajib, aturan pakai seperti `1-0-0` boleh ikut dan hanya dinilai sebagai bonus. Lihat D4 di PIPELINE.
- [ ] **Model:** mulai dari 1.7B. Pindah ke Qwen3-4B (unduhan 2,4 GB) hanya kalau skor evaluasi buruk, lalu bandingkan keduanya di Decision Log.
- [ ] **Reviewer tanpa GPU:** simpan jawaban asli model di repo sebagai mode *replay*, supaya bisa dijalankan tanpa llama.cpp.
- [ ] **Biaya:** biaya API $0. Jumlah token tetap dicatat, ditambah estimasi dengan harga acuan yang bisa diubah.
- [x] **HCT di catatan 02:** `uncertain`, karena baru dibahas.
- [x] **Diagnosis (Hypertonie, Zystitis):** skema tidak punya field-nya, jadi tidak dipaksa masuk gejala. Alasannya ditulis di Decision Log.
- [x] **Bahasa:** isi hasil tetap Jerman seperti catatan asli. Flag dalam Inggris (default) atau Jerman untuk dokter.
- [x] **Knöchelödem di catatan 02:** masuk `allergies_or_warnings`, karena alasan Amlodipin dihentikan, bukan gejala saat ini.
- [x] **Sturz di catatan 03:** kejadian, bukan gejala. Masuk flag bersama surat RS yang belum ada.
- [ ] **Exanthem 2018 di catatan 04:** bagian dari peringatan alergi. `symptoms` kosong.
- [ ] **Nama obat di catatan 05:** tetap `Metf...`. "Mungkin Metformin" hanya di flag.
- [ ] **Pause vor KM-CT di catatan 05:** masuk `follow_up_actions`, ditambah flag verifikasi.
- [x] **Ibuprofen di catatan 01:** `active`, karena dipakai bila perlu ("b. Bed."). "Bisher" juga bisa berarti "sampai sekarang", jadi alternatifnya `uncertain`.
- [ ] **Umstellung di catatan 02:** masuk `follow_up_actions` dengan kata "besprochen", supaya terlihat baru dibahas.
- [ ] **Verifikasi dosis dan termin di catatan 05:** masuk `follow_up_actions`, karena catatan memintanya secara eksplisit.

## 8. Perbaikan ke depan

1. **Model lebih besar untuk kasus HCT.** Di catatan 02, model 1.7B menjawab HCT `active`, padahal baru dibahas (`besprochen`).
   - **Sudah dicoba:** tiga versi prompt, dan bertanya ulang tanpa memaksa jawaban. Tanpa thinking, HCT tidak pernah menjadi `uncertain`. Bertanya ulang untuk semua obat bahkan mengubah Ibuprofen yang sudah benar.
   - **Dugaan:** model yang lebih besar, misalnya Qwen3-4B, lebih memahami konteks. Ini belum dites.
   - **Cara membuktikan:** ganti `LLM_MODEL`, jalankan `uv run python experiment.py`, lalu bandingkan kolom Status di `PROMPT_LOG.md`. Berhasil kalau status menjadi 6/6 tanpa menurunkan kolom lain.
2. **Kamus nama obat** untuk menemukan obat yang terlewat, misalnya `Metf...` di mode thinking.

## 9. Catatan saya

