# Log prompt dan performa model

Acuan untuk memilih prompt, pengaturan, dan perkiraan biaya. Teks prompt lengkap dan semua jawaban model ada di `experiments/runs.jsonl`.

```bash
uv run python experiment.py              # kedua mode, satu kali
uv run python experiment.py --repeat 2   # ulangi untuk melihat kestabilan
```

Kalau prompt di `app/llm.py` diubah: naikkan `PROMPT_VERSION`, jalankan perintah di atas, lalu tambahkan alasannya di bagian "Perubahan prompt".

## Setup

- **Model:** Qwen3 1.7B, Q4_K_M, konteks 8.192 token, lewat llama.cpp
- **Koneksi:** terowongan SSH ke mesin lain di jaringan lokal
- **Pengaturan:** temperature 0, JSON schema, batas 1.000 token (v1) atau 2.000 token (v2 dan seterusnya)

- **Thinking:** kedua mode didukung dengan model yang sama, lewat `--thinking on` atau `off` (default `off`)

| Mode | Cocok untuk | Konsekuensi |
|---|---|---|
| `off` | ekstraksi rutin dan banyak catatan | cepat dan stabil |
| `on` | tugas yang butuh penalaran lebih | 5 sampai 10 kali lebih lama, token keluar 6 sampai 11 kali, jawaban bisa berubah |

## Hasil

<!-- runs:start -->
| Prompt | Thinking | Dosis | Status | Isi penting | Flag model | Isi keliru | Panggilan | Detik/catatan | Terlama | Token masuk+keluar | Haiku 5.5 | GPT-5 mini | Sonnet 5.6 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v1 `f2f6bbdf` | mati | 6/6 | 5/6 | 6/10 | 2/10 | 4 | 5 | 1.3 | 1.5 | 421+104 | $0.09 | $0.31 | $1.88 |
| v1 `f2f6bbdf` | nyala | 6/6 | 6/6 | 7/10 | 3/10 | 2 | 5 | 8.8 | 12.3 | 417+708 | $0.40 | $1.52 | $7.92 |
| v2 `cf44b40f` | mati | 5/6 | 5/6 | 5/10 | 4/10 | 2 | 5 | 1.5 | 2.2 | 466+112 | $0.10 | $0.34 | $2.05 |
| v2 `cf44b40f` | mati | 5/6 | 5/6 | 5/10 | 4/10 | 2 | 5 | 1.5 | 2.2 | 466+112 | $0.10 | $0.34 | $2.05 |
| v2 `cf44b40f` | nyala | 5/6 | 5/6 | 5/10 | 4/10 | 1 | 5 | 9.8 | 18.1 | 462+778 | $0.44 | $1.67 | $8.71 |
| v2 `cf44b40f` | nyala | 4/6 | 4/6 | 7/10 | 4/10 | 2 | 7 | 16.2 | 25.2 | 727+1290 | $0.72 | $2.76 | $14.35 |
| v3 `eeaf8850` | mati | 6/6 | 5/6 | 5/10 | 4/10 | 0 | 5 | 1.6 | 2.2 | 468+115 | $0.10 | $0.35 | $2.09 |
| v3 `eeaf8850` | nyala | 4/6 | 4/6 | 6/10 | 3/10 | 3 | 6 | 8.7 | 12.2 | 597+668 | $0.39 | $1.49 | $7.88 |
<!-- runs:end -->

**Cara membaca**

- Kualitas diukur dari **jawaban pertama model**, sebelum diperbaiki guard.
- **Dosis, Status:** dari 6 obat di kunci jawaban. Obat yang terlewat atau namanya tidak persis (misalnya `Metf... 1000?`) dihitung salah.
- **Isi penting, Flag model:** kata kunci wajib yang ditemukan, masing-masing dari 10.
- **Isi keliru:** obat, gejala, atau peringatan yang seharusnya tidak ada. Makin kecil makin baik.
- **Panggilan:** 5 berarti tanpa retry.
- **Biaya:** USD per 1.000 catatan, kalau jumlah token yang sama dipakai di model cloud itu. Model lokal tidak punya biaya API. Harga dari daftar OpenRouter 1 Januari 2027. Model lain bisa memakai jumlah token yang berbeda. Menurut daftar yang sama, thinking di GPT-5 mini dan Sonnet 5.6 tidak bisa dimatikan, jadi biaya sebenarnya kemungkinan lebih tinggi dari baris "mati". Haiku 5.5 bisa dimatikan.

## Perubahan prompt

### v1
- Prompt awal.
- **Masalah:** contoh `V.a.` di prompt tersalin menjadi peringatan di catatan yang tidak memuatnya. Diagnosis masuk gejala.

### v2: lebih buruk dari v1
- **Diubah:** contoh `V.a.` dihapus; diagnosis dan hasil tes dikeluarkan dari gejala; rencana terapi masuk tindak lanjut; efek samping masuk peringatan; batas token menjadi 2.000.
- **Hasil:** HCT hilang dari daftar obat di semua percobaan, karena model memindahkannya ke tindak lanjut.

### v3
- **Diubah:** semua obat harus dicatat walaupun baru dibahas; aturan peringatan dan tindak lanjut dipendekkan.
- **Hasil tanpa thinking:** semua obat dan dosis benar, diagnosis tidak lagi masuk gejala, dan "Umstellung" tercatat. HCT masih `active`, dan beberapa tindak lanjut terlewat.
- **Hasil dengan thinking:** HCT tetap hilang, dan muncul kalimat salah `vor 2 Wochen besprochen`.

## Percobaan lain

**Bertanya ulang tentang status (v3, tanpa thinking, 1 Januari 2027).** Model diminta memeriksa lagi dan bebas memutuskan.

| Pertanyaan | HCT | Obat lain | Waktu tambahan |
|---|---|---|---|
| periksa lagi status semua obat | tetap `active` | Ibuprofen berubah menjadi `prescribed` (salah) | 7,7 detik untuk 4 catatan |
| HCT diminum atau baru dibahas? | tetap `active` | tidak berubah | 2,4 detik |

Kesimpulan: tidak dipakai. Langkah berikutnya adalah mencoba model yang lebih besar.

## Catatan

- Prompt disetel dengan 5 catatan yang sama dengan bahan uji. Hasil di catatan baru bisa berbeda.
- Mode thinking memberi jawaban berbeda di tiap percobaan walaupun temperature 0. Tanpa thinking, dua percobaan v2 memberi jawaban yang sama.
- Guard meloloskan dua kesalahan: HCT `active`, dan `vor 2 Wochen besprochen`, karena semua katanya memang ada di catatan.
