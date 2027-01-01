# Rencana Kode

Dokumen ini menjelaskan kode yang akan ditulis, alasannya, dan hubungan antar-file. **Status: Langkah 1 (`schema.py`) selesai. Langkah 2-3 (`guards.py` dan tesnya) selesai untuk semua masalah critical. Flag dipisah ke `app/flags.py` dengan tes `tests/test_flags.py`, jadi totalnya menjadi 10 file kode.**

- Jadwal dan keputusan isi: [PLANNING.md](PLANNING.md)
- Aturan rinci tiap langkah: [PIPELINE.md](PIPELINE.md)

Keputusan yang perlu kamu ambil ada di bagian 6 (`K1`-`K5`).

## 1. Ringkasan: 12 file kode

Rencana awalnya 8 file. `flags.py` dan tesnya dipisah dari `guards.py` supaya kalimat dua bahasa tidak bercampur dengan aturan pemeriksaan.

| Urutan | File | Tugas dalam satu kalimat | Perkiraan baris |
|---|---|---|---|
| 1 | `app/schema.py` | menentukan bentuk JSON yang sah | 30 |
| 2 | `app/guards.py` | mencocokkan jawaban dengan catatan asli | 225 (selesai) |
| 3 | `tests/test_guards.py` | membuktikan jawaban salah tertangkap | selesai |
| 3a | `app/flags.py` | menambah flag yang belum disebut model | 78 (selesai) |
| 3b | `tests/test_flags.py` | membuktikan ketidakpastian selalu muncul | selesai |
| 4 | `app/pipeline.py` | menjalankan loop, retry, dan fallback | 82 (selesai) |
| 5 | `tests/test_pipeline.py` | membuktikan retry dan fallback bekerja | selesai |
| 6 | `app/llm.py` | memanggil model, atau membaca rekaman | 170 (ditulis, belum dites dengan model asli) |
| 6a | `tests/test_llm.py` | membuktikan sambungan, error, dan replay dengan server tiruan | selesai |
| 7 | `app/main.py` | menjalankan semua catatan dan mencetak JSON | 59 (selesai) |
| 7a | `tests/test_main.py` | membuktikan output JSON dan pesan error | selesai |
| 8 | `evaluate.py` | memberi skor, latency, token, dan biaya | 232 (selesai) |
| 8a | `tests/test_evaluate.py` | membuktikan jawaban salah mendapat `FAIL` | selesai |

Totalnya lebih panjang dari perkiraan awal 600 baris. `app/__init__.py` tetap kosong. `data/replay_thinking_*.json` dihasilkan oleh program, tidak ditulis tangan.

## 2. Bagaimana file terhubung

Panah berarti "memakai":

```text
 main.py      evaluate.py ------> data/expected.json
    |              |
    +------+-------+
           v
      pipeline.py
       |       |
       v       v
   guards.py  llm.py -----------> model AI  atau  data/replay_thinking_*.json
   flags.py
       |       |
       +---+---+
           v
       schema.py
```

`pipeline.py` juga memakai `schema.py` langsung, untuk langkah `validate`.

Tiga aturan yang menjaga kode tetap sederhana:

1. **Arahnya hanya ke bawah.** `schema.py` tidak mengenal file lain, jadi tidak ada import yang berputar.
2. **Hanya `llm.py` yang mengenal LangChain.** Kalau library atau provider diganti, file lain tidak berubah.
3. **`guards.py` tidak mengenal AI.** Isinya fungsi biasa: masukan sama, hasil selalu sama. Karena itu bisa dites tanpa server.

## 3. Fungsi utama tiap file

Nama fungsi bisa berubah sedikit saat ditulis.

| File | Fungsi atau class | Masuk | Keluar |
|---|---|---|---|
| `schema.py` | `Medication`, `ExtractionResult` | | model Pydantic |
| `guards.py` | `ground()` | jawaban, catatan | daftar `errors` |
| | `clean()` | jawaban, catatan | jawaban bersih, `guard_log` |
| `flags.py` | `add_flags()` | jawaban, catatan, `guard_log`, bahasa | jawaban dengan flag lengkap, daftar flag tambahan dari kode |
| `llm.py` | `Settings` | `.env` | URL, key, nama model |
| | `ask_model()` | catatan, jawaban sebelumnya, `errors` | jawaban mentah, latency, token |
| `pipeline.py` | `validate()` | jawaban mentah | jawaban atau `errors` |
| | `fallback()` | | hasil kosong dengan flag |
| | `extract_note()` | catatan, fungsi `ask` | hasil akhir dan metadata |

`extract_note()` menerima fungsi pemanggil model sebagai parameter:

```python
def extract_note(note, ask, language="en"):
    ...
```

Saat dijalankan biasa, `ask` adalah model asli. Dalam tes, `ask` diganti fungsi tiruan yang mengembalikan jawaban yang sudah ditentukan. Jadi retry dan fallback bisa dites tanpa model.

## 4. Contoh perjalanan satu catatan

Catatan 05: `Metf... 1000? Pause vor KM-CT am 14.05.` Jawaban model di sini ilustrasi, bukan hasil tes.

| No | File | Yang terjadi |
|---|---|---|
| 1 | `main.py` | membaca catatan, memanggil `extract_note()` |
| 2 | `pipeline.py` | percobaan 1, memanggil `ask_model()` |
| 3 | `llm.py` | mengirim prompt, menerima `Metformin`, `1000mg`, `active` |
| 4 | `pipeline.py` | `validate()` meloloskan, karena bentuk JSON benar |
| 5 | `guards.py` | `ground()` menolak: nama obat tidak ada di catatan |
| 6 | `pipeline.py` | percobaan 2, mengirim pesan error itu ke model |
| 7 | `llm.py` | menerima `Metf...`, `1000`, `active` |
| 8 | `guards.py` | `ground()` tidak meminta retry lagi, karena `...` dan `?` sudah pasti berarti meragukan |
| 9 | `guards.py` | `clean()` mengubah dosis jadi `null` dan status jadi `uncertain` |
| 10 | `guards.py` | `add_flags()` menambah flag: tidak terbaca, dosis meragukan, tahun tidak ada |
| 11 | `main.py` | mencetak JSON |

Model salah dua kali, tetapi hasil akhirnya tetap aman. Itu inti dari rancangan ini.

## 5. Langkah penulisan

Urutannya dari yang tidak bergantung pada apa pun. Lima langkah pertama tidak membutuhkan server model, yang saat ini belum bisa dihubungi. Karena itu urutannya berbeda dari Tahap 2 dan 3 di PLANNING.

### Langkah 1: `app/schema.py` (selesai)

- **Isi:** dua model Pydantic dengan 5 field dari soal. Field tambahan dan konversi tipe otomatis ditolak.
- **Alasan:** semua file lain memakai bentuk ini. Skema yang sama juga dikirim ke model, jadi cukup ditulis sekali.
- **Selesai kalau:** jawaban benar diterima, status `aktiv` ditolak.

### Langkah 2: `app/guards.py`

- **Isi:** penyamaan ejaan, pemeriksaan nama obat, dosis, gejala, dan angka, lalu pembersihan dan penambahan flag.
- **Alasan:** ini jawaban untuk syarat "never hallucinate". Prompt hanya meminta model jujur, sedangkan kode ini memeriksanya.
- **Selesai kalau:** semua contoh di tabel uji PIPELINE bagian 5 memberi hasil yang sama.
- **Perhatian:** ini file terpanjang dan paling mungkin ditanyakan saat interview.

### Langkah 3: `tests/test_guards.py`

- **Isi:** jawaban yang sengaja salah, misalnya `600mg`, `Metformin`, `Penicillin` sebagai obat, dan `Fieber` sebagai gejala.
- **Alasan:** membuktikan pengaman benar-benar menangkap kesalahan, dan memberi tahu kalau perubahan berikutnya merusaknya.
- **Selesai kalau:** semua tes lulus, dan gagal kalau pengamannya dimatikan.

### Langkah 4: `app/pipeline.py`

- **Isi:** loop `for` maksimal 3 percobaan, `validate()`, dan `fallback()`.
- **Alasan:** seluruh alur terlihat dalam satu fungsi pendek. Aturan isi tetap di `guards.py`, supaya loop mudah dibaca.
- **Selesai kalau:** berjalan dengan `ask` tiruan.

### Langkah 5: `tests/test_pipeline.py`

- **Isi:** empat skenario:
  1. langsung benar
  2. salah sekali, lalu benar
  3. selalu rusak, sehingga menjadi fallback
  4. percobaan ke-2 valid tetapi ke-3 rusak, sehingga jawaban ke-2 yang dipakai
- **Alasan:** soal meminta retry dan fallback. Dengan model asli, kegagalan ini sulit dimunculkan saat dibutuhkan.
- **Selesai kalau:** keempatnya lulus.

### Langkah 6: `app/llm.py`

- **Isi:** pembacaan `.env`, prompt, `ChatOpenAI` dengan structured output, penghitungan latency dan token, serta mode rekam dan replay.
- **Alasan:** semua urusan dengan dunia luar dikumpulkan di satu tempat. Replay membuat reviewer bisa menjalankan proyek tanpa GPU atau API key.
- **Selesai kalau:** 1 catatan menghasilkan JSON valid dari model asli.
- **Membutuhkan server model.**

### Langkah 7: `app/main.py`

- **Isi:** membaca 5 catatan, menjalankan pipeline, mencetak JSON. Kalau server mati, berhenti dengan pesan jelas.
- **Alasan:** ini yang didemokan di video. Sengaja tipis, tanpa logika ekstraksi.
- **Selesai kalau:** lima JSON tercetak.

### Langkah 8: `evaluate.py`

- **Isi:** 9 cek dari PLANNING bagian 6, lalu tabel skor, latency, token, biaya, retry, dan fallback per catatan. Aturan pakai dilaporkan di kolom bonus terpisah.
- **Alasan:** `guards.py` memperbaiki jawaban, sedangkan `evaluate.py` menilai hasilnya terhadap kunci. Hanya evaluasi yang bisa menemukan status obat yang salah.
- **Aturan penting:** tidak memakai `ground()` untuk menilai. Kalau aturannya keliru, evaluasi yang memakai aturan sama tidak akan menemukannya.
- **Selesai kalau:** laporan 5 catatan keluar, dan jawaban yang sengaja salah mendapat nilai gagal.

Setelah itu: README dengan setup 2 perintah, misalnya:

```bash
uv sync
uv run python evaluate.py --replay
```

## 6. Keputusan arah kode

Centang kalau setuju, atau ubah langsung.

- [x] **K1. `ground()` hanya melaporkan, `clean()` yang mengubah.** Di rancangan awal, `ground` juga memperbaiki sebagian nilai. Memisahkannya membuat tiap fungsi punya satu tugas dan semua perubahan tercatat di satu tempat. Hasil akhirnya sama. PIPELINE sudah disesuaikan.
- [x] **K2. Tambah `tests/test_pipeline.py`.** Konsekuensinya sekitar 50 baris lagi. Alternatif: retry dan fallback hanya didemokan manual.
- [x] **K3. `ask` sebagai parameter.** Alternatif: memakai `monkeypatch` di tes, yang lebih sulit dijelaskan.
- [x] **K4. Urutan tanpa model dulu.** Alternatif: kalau server sudah hidup, `llm.py` ditulis setelah `schema.py`, supaya kualitas model 1.7B diketahui lebih awal.
- [x] **K5. Cakupan penuh.** Kalau waktu mepet, `guards.py` bisa dimulai dari nama obat, dosis, dan gejala yang disangkal. Aturan obat dobel dan angka di tindak lanjut menyusul.

### Keputusan `evaluate.py`

Disetujui 1 Januari 2027 sesuai saran.

- [x] **E1. Yang dinilai:** hasil akhir saja, atau jawaban mentah model dan hasil akhir. Saran: keduanya, supaya terlihat mana yang benar karena model dan mana yang diperbaiki guard. `pipeline.py` perlu ikut menyimpan jawaban mentah percobaan pertama.
- [x] **E2. Cara memberi nilai:** lulus/gagal, atau tiga nilai. Saran: `PASS` (benar), `UNKNOWN` (aman tapi belum lengkap, termasuk obat yang terlewat atau dibuang), `FAIL` (salah). Target 0 `FAIL`.
- [x] **E3. Harga acuan token:** Claude Haiku 5.5 ($0.10 input, $0.50 output), GPT-5 mini ($0.25, $2.00), atau Claude Sonnet 5.6 ($2.00, $10.00) per 1 juta token, menurut daftar OpenRouter 1 Januari 2027. Saran: Claude Haiku 5.5.

## 7. Kalau ingin mengubah sesuatu

Berguna juga untuk perubahan langsung saat interview.

| Ingin mengubah | File |
|---|---|
| Menambah field, misalnya `frequency` | `schema.py`, prompt di `llm.py`, `expected.json`, rekam ulang replay |
| Menambah pilihan status | `schema.py`, prompt di `llm.py`, rekam ulang replay |
| Menambah satuan dosis, misalnya `Tropfen` | `guards.py` |
| Menambah bentuk aturan pakai, misalnya `tgl.` | `guards.py` |
| Menambah penanda flag, misalnya `fraglich` | `flags.py` |
| Jumlah retry | `pipeline.py` |
| Kalimat prompt | `llm.py`, rekam ulang replay |
| Provider atau model | `.env`, rekam ulang replay |
| Harga token | `evaluate.py` |
| Cek evaluasi baru | `evaluate.py`, mungkin `expected.json` |
