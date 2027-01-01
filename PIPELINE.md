# Rancangan Pipeline

Pelengkap [PLANNING.md](PLANNING.md). **Status: draf untuk dievaluasi. Keputusan `schema.py` selesai (D4, D13-D15).**

Cara pakai: baca per langkah, lalu centang keputusan `D1`-`D15` di bagian 8 atau ubah langsung.

## 1. Alur lengkap

Satu fungsi di `app/pipeline.py`, dijalankan untuk tiap catatan. Ini gambaran alurnya, bukan kode final:

```python
MAX_RETRIES = 2

raw, errors, candidate = None, [], None

for attempt in range(1 + MAX_RETRIES):
    raw = extract(text, raw, errors)           # satu-satunya yang memakai AI
    answer, errors = validate(raw)             # bentuk JSON benar?
    if errors:
        continue
    candidate = answer
    errors = ground(answer, text)              # isi cocok dengan catatan? hanya melapor
    if not errors:
        break

if candidate is None:
    result = fallback()                        # tidak pernah ada jawaban yang valid
else:
    result = clean(candidate, text)            # satu-satunya yang mengubah nilai

return flag(result, text)
```

- **Jatah:** 3 panggilan model per catatan (1 awal + 2 retry), dipakai bersama oleh `validate` dan `ground`.
- **Kandidat:** jawaban terakhir yang lolos `validate`. Kalau percobaan ke-2 berbentuk benar tetapi percobaan ke-3 rusak, jawaban ke-2 tetap dipakai dan tidak terbuang menjadi hasil kosong.

## 2. Data yang dihasilkan

Fungsi pipeline mengembalikan dua hal:

- **`result`:** JSON sesuai soal, persis 5 field.
- **Metadata untuk evaluasi:**

| Isi | Keterangan |
|---|---|
| `attempts` | 1 sampai 3 |
| `latency_ms`, `tokens` | jumlah dari semua percobaan |
| `guard_log` | nilai yang diubah atau dibuang, beserta alasannya |
| `used_fallback` | ya atau tidak |

## 3. Langkah 1: `extract`

**Tujuan:** meminta usulan jawaban dari model.

**Masuk:** `text`, `errors`, `raw` sebelumnya. **Keluar:** `raw`, `attempts`, `latency_ms`, `tokens`.

**Langkah kerja**

1. Susun pesan: aturan (system) dan catatan (user). Catatan diberi pembatas dan diperlakukan sebagai data, bukan perintah.
2. Kalau retry, tambahkan jawaban sebelumnya dan daftar `errors`.
3. Panggil model lewat `ChatOpenAI` dengan temperature 0, batas token, batas waktu, dan structured output (lihat di bawah).
4. Simpan jawaban, latency, dan token. Jawaban belum dinilai di sini.

**Structured output dengan LangChain**

```python
llm.with_structured_output(
    ExtractionResult.model_json_schema(),   # skema dari Pydantic, bukan class-nya
    method="json_schema",
    strict=True,
    include_raw=True,
)
```

Yang dikirim adalah JSON schema dari Pydantic, bukan class `ExtractionResult` langsung. Sudah dites dengan server tiruan: kalau class-nya yang dikirim, jawaban yang salah langsung menjadi exception, sehingga jawaban mentah dan jumlah tokennya hilang. Keduanya dibutuhkan untuk retry dan evaluasi. Validasi Pydantic tetap dilakukan di langkah `validate`.

**Aturan dalam prompt**

- Salin kata dari catatan. Jangan menerjemahkan, melengkapi singkatan, atau menghitung tanggal.
- `dose` berisi kekuatan obat, misalnya `5mg`. Kalau aturan pakai tertulis tepat setelahnya, salin juga, misalnya `5mg 1-0-0`. Pakai `null` kalau kekuatannya tidak ada atau tidak jelas.
- Arti status:

| Status | Arti |
|---|---|
| `active` | sedang dipakai |
| `stopped` | sudah dihentikan |
| `prescribed` | baru diresepkan |
| `uncertain` | baru dibahas atau tidak jelas |

- Gejala yang disangkal ("kein ...") dan diagnosis tidak masuk `symptoms`.
- Alergi bukan obat yang dipakai.

**Kalau gagal**

| Kejadian | Tindakan |
|---|---|
| Server mati, timeout, atau key ditolak | script berhenti dengan pesan error yang jelas. Tidak masuk `fallback` |
| Jawaban terpotong karena batas token | LangChain melempar `LengthFinishReasonError`; ditangkap dan dihitung sebagai jawaban tidak valid, lalu retry |

**Mode replay:** jawaban diambil dari `data/replay.json`, dengan kunci gabungan prompt, catatan, dan nomor percobaan. Kalau prompt diubah, rekaman tidak cocok lagi dan harus direkam ulang. Mengubah `flag` tidak merusak rekaman. Mengubah `validate` atau `ground` bisa merusaknya kalau pesan error retry ikut berubah.

**Yang bisa kamu kontrol:** prompt, model, temperature, batas token, batas waktu.

## 4. Langkah 2: `validate`

**Tujuan:** memastikan bentuk jawaban benar. Kebenaran isinya belum dicek.

**Masuk:** `raw`. **Keluar:** `answer` atau `errors`.

**Yang dicek dengan Pydantic**

1. Jawaban bisa dibaca sebagai JSON.
2. Kelima field ada, tanpa field tambahan.
3. Tipe data tepat, tanpa konversi otomatis (angka `400` bukan string `"400mg"`).
4. `status` salah satu dari 4 pilihan.

String kosong dan format dosis tidak ditolak di sini, tetapi diurus `guards.py` (D13, D14). Dengan begitu, satu nilai yang salah tidak menghapus seluruh jawaban.

**Contoh**

| Jawaban model | Hasil | Pesan untuk retry |
|---|---|---|
| `"status": "aktiv"` | ditolak | status harus active, stopped, prescribed, atau uncertain |
| `"dose": 400` | ditolak | dose harus string atau null |
| tidak ada `uncertainty_flags` | ditolak | field uncertainty_flags wajib ada |
| `Metformin`, `"1000mg"`, `active` | **lolos** | bentuknya benar; isinya ditangkap `ground` |

**Yang bisa kamu kontrol:** skema dan jumlah retry.

## 5. Langkah 3: `ground`

**Tujuan:** memastikan isi jawaban benar-benar berasal dari catatan.

**Masuk:** `candidate`, `text`. **Keluar:** `errors` (retry kalau ada isinya). `ground` hanya melaporkan. Setelah loop, `clean` mengubah nilai dan menghasilkan `result` dan `guard_log`.

**Langkah kerja**

1. Samakan penulisan catatan dan jawaban: huruf kecil, `ä/ae`, `ö/oe`, `ü/ue`, spasi (`400 mg` = `400mg`).
2. Lewati hal yang jawabannya sudah pasti (tabel A). Ini tidak memicu retry dan dibereskan oleh `clean`.
3. Cek sisanya (tabel B). Kalau ada masalah dan jatah masih ada, kirim `errors` dan retry.
4. Setelah loop selesai, `clean` menjalankan tabel A dan tindakan akhir di tabel B.
5. Validasi ulang hasilnya dengan Pydantic.

**A. Diperbaiki `clean`, tanpa retry**

| Kondisi | Tindakan |
|---|---|
| Nama obat diikuti `...`, atau dosisnya diikuti `?` | dosis `null`, status `uncertain`, + flag |
| Obat sama persis tertulis dua kali | digabung; versi dengan aturan pakai yang disimpan |
| Dosis berisi string kosong | dianggap `null`, lalu diperiksa seperti `null` biasa; dicatat di `guard_log` |
| Item kosong dalam daftar | dibuang; dicatat di `guard_log` |
| Aturan pakai pada `dose` tidak dikenal atau tidak cocok dengan catatan | dipotong, sisakan kekuatannya; dicatat di `guard_log` |

**B. Retry dulu**

| Masalah | Tindakan akhir kalau jatah habis |
|---|---|
| Nama obat kosong, atau tidak ada sebagai kata utuh di catatan | obat dibuang + flag |
| Kekuatan dosis tidak muncul tepat setelah nama obatnya, atau tanpa satuan | dosis `null` + flag |
| Dosis `null`, padahal catatan menulisnya dengan jelas | tetap `null` + flag |
| Obat sama dengan status berbeda | digabung, status `uncertain`, + flag |
| Kata pada gejala tidak ada di catatan | gejala dibuang + flag |
| Gejala disangkal ("kein ...") | gejala dibuang + flag |
| Angka atau tanggal pada tindak lanjut tidak ada di catatan | item dibuang + flag |
| Kata pada alergi atau peringatan tidak ada di catatan | **tetap ditampilkan** + flag |

**Isi `dose`: kekuatan wajib, aturan pakai bonus**

Aturan pakai diterima kalau bentuknya dikenal (`1-0-0`, `b. Bed.`, `Einmalgabe`) dan tertulis tepat setelah kekuatan obat itu di catatan.

| Jawaban untuk Ramipril | Tindakan | Evaluasi |
|---|---|---|
| `5mg 1-0-0` | diterima | lulus + bonus |
| `5mg` | diterima | lulus, tanpa bonus |
| `5mg 1-0-1` | dipotong jadi `5mg`, tanpa retry | lulus, tanpa bonus |
| `10mg 1-0-0` | retry, lalu `null` + flag | gagal kalau akhirnya `null` |

Flag tidak mengulang nilai yang dibuang, supaya dosis atau tanggal karangan tidak muncul lagi di hasil. Nilai aslinya hanya ada di `guard_log`. Flag buatan model yang memuat angka di luar catatan juga dibuang.

**Hasil uji aturan pada catatan asli** (script sementara, jawaban model disimulasikan)

| Catatan | Usulan | Hasil |
|---|---|---|
| 01 | Ibuprofen `400 mg` | lolos |
| 01 | Ibuprofen `600mg` | ditolak, catatan menulis 400mg |
| 01 | gejala `trockener Reizhusten` | lolos, walau catatan menulis "trockenen" |
| 01 | gejala `Fieber` | ditolak, disangkal |
| 02 | HCT `5mg` (tertukar dengan Ramipril) | ditolak, catatan menulis 12.5mg |
| 04 | obat `Penicillin` | ditolak, hanya ada sebagai "Penicillinallergie" |
| 04 | gejala `Dysurie` | ditolak, tidak ada di catatan |
| 05 | `Metformin` `1000mg` | ditolak, nama tidak ada di catatan |
| 05 | `Metf...` `1000` | dosis `null`, status `uncertain` |

**Celah yang ditemukan dari uji ini**

- **"Fieber" muncul dua kali di catatan 01:** "kein Fieber" dan "bei Fieber > 38.5 C". Karena itu, gejala ditolak kalau *salah satu* kemunculannya disangkal. Risikonya: "gestern kein Fieber, heute Fieber" ikut ditolak, tetapi tetap diberi flag.
- **Kata yang ada di catatan belum tentu benar perannya.** `Nitrit` atau `KM-CT` sebagai obat, dan `Hypertonie` sebagai gejala, tetap lolos. Ini dijaga oleh prompt dan diukur oleh evaluasi.
- **Status yang salah tidak diperbaiki,** misalnya Amlodipin `active`. Ini juga diukur oleh evaluasi.

**Yang bisa kamu kontrol:** daftar satuan, daftar bentuk aturan pakai, aturan tabel A dan B, dan pengecualian alergi.

## 6. Langkah 4: `flag`

**Tujuan:** menjamin hal yang tidak jelas selalu terlihat, walaupun model tidak menyebutnya.

**Masuk:** `result`, `text`. **Keluar:** `result` dengan `uncertainty_flags` yang lengkap.

**Langkah kerja**

1. Cari penanda di catatan dan tambahkan flag-nya.
2. Pastikan setiap obat yang `uncertain` atau dosisnya `null` punya flag.
3. Kalau daftar obat kosong, tambahkan flag bahwa ini bukan berarti pasien tidak minum obat.
4. Hapus flag yang sama persis.

Langkah ini hanya menambah dan merapikan flag. Field lain tidak disentuh.

| Penanda | Arti flag | Muncul di catatan |
|---|---|---|
| `V.a.` | baru dugaan | 04 |
| `nicht gesichert` | belum dipastikan | 04 |
| `unleserlich`, `unvollständig` | catatan tidak terbaca atau tidak lengkap | 05 |
| `verifiziert` | catatan sendiri meminta verifikasi | 05 |
| `?` | nilai diragukan penulis | 05 |
| tanggal tanpa tahun (`14.05.`) | tahun tidak ada | 05 |
| `liegt noch nicht vor` | dokumen belum ada | 03 |
| `kommenden` + hari | tanggal relatif, tanggal catatan tidak diketahui | 03 |
| `besprochen` | baru dibahas, belum tentu diresepkan | 02 |
| `selbst abgesetzt` | dihentikan sendiri oleh pasien | 02 |

Catatan 01 tidak memicu penanda apa pun. Ini berguna untuk mengecek bahwa sistem tidak asal memberi flag.

**Batasan:** daftar ini disusun dari 5 catatan yang sama dengan bahan evaluasi. Catatan baru bisa memakai istilah lain. Tulis ini dengan jujur di Decision Log.

**Yang bisa kamu kontrol:** daftar penanda dan kalimat flag.

## 7. Langkah 5: `fallback`

**Tujuan:** tetap memberi hasil yang valid dan jujur saat semua percobaan gagal.

**Masuk:** tidak ada kandidat setelah 3 percobaan. **Keluar:** `result` kosong dan `used_fallback`.

1. Isi keempat daftar lain dengan `[]`.
2. Isi `uncertainty_flags` dengan "ekstraksi otomatis gagal, baca catatan asli".
3. Lanjut ke `flag`, sehingga penanda dari catatan tetap muncul.

Evaluasi menghitung fallback sebagai kegagalan, bukan keberhasilan.

**Yang bisa kamu kontrol:** kalimat flag.

## 8. Keputusan

Centang kalau setuju, atau ubah langsung.

- [ ] **D1. Jatah:** 3 panggilan per catatan, dipakai bersama `validate` dan `ground`.
- [ ] **D2. Kandidat terakhir:** jawaban valid sebelumnya dipakai kalau percobaan terakhir rusak.
- [ ] **D3. Server mati:** script berhenti dengan error jelas, bukan `fallback`.
- [x] **D4. Isi `dose`:** kekuatan wajib (`5mg`), aturan pakai boleh ikut (`5mg 1-0-0`) dan hanya dinilai sebagai bonus. Aturan pakai yang dikarang dipotong. Konsekuensinya, format `dose` tidak selalu seragam.
- [ ] **D5. Dosis atau nama yang meragukan:** langsung `null` dan `uncertain`, tanpa retry.
- [ ] **D6. Obat dobel dengan status berbeda:** retry, lalu digabung menjadi `uncertain`.
- [ ] **D7. Gejala yang disangkal:** ditolak kalau salah satu kemunculannya disangkal.
- [ ] **D8. Alergi yang tidak cocok:** tetap ditampilkan dengan flag. Risikonya, alergi karangan model bisa ikut tampil.
- [ ] **D9. Status yang salah:** tidak dikoreksi kode, hanya diukur evaluasi.
- [ ] **D10. Nilai yang dibuang:** hanya dicatat di `guard_log`, tidak ditulis di flag.
- [ ] **D11. Penanda flag:** pakai 10 penanda di bagian 6.
- [ ] **D12. Bahasa:** isi hasil Jerman, flag Inggris (sama dengan PLANNING bagian 7).
- [x] **D13. Format dosis:** diperiksa di `guards.py`, bukan dengan pola di skema. Skema hanya melihat bentuk, jadi `HCT 5mg` atau `1000mg` karangan akan lolos. Pola di skema juga bisa membuat seluruh jawaban ditolak karena satu dosis.
- [x] **D14. String kosong:** skema menerimanya, `guards.py` merapikan dan mencatatnya. Retry hanya kalau informasinya memang ada di catatan atau nama obatnya kosong. Hasil akhir tidak pernah berisi string kosong.
- [x] **D15. Arti field dan status:** ditulis di prompt (`llm.py`) saja, karena tidak semua server meneruskan deskripsi skema ke model.
