# Kopi Chain V1 — Transaction Decisions Draft

Status: PROPOSAL — NOT FROZEN

Dokumen ini mencatat keputusan desain yang perlu diuji sebelum
Transaction Protocol V1 dibekukan. Dokumen ini bukan spesifikasi
final dan tidak mengaktifkan mainnet.

## 1. Identitas transaksi

Usulan awal V1:
- txid = SHA256d dari serialisasi transaksi lengkap.
- Serialisasi lengkap mencakup signature seluruh input.
- TxID direpresentasikan secara internal sebagai digest mentah
  32 byte; hex lowercase mengikuti urutan byte digest tanpa pembalikan.
- Konvensi ini masih proposal dan wajib dibuktikan dengan test vector
  independen sebelum protokol dibekukan.
- Referensi UTXO menggunakan pasangan (txid, output_index).
- wtxid tidak didefinisikan pada V1 awal.

Alasan:
Format sederhana menghindari pemisahan komitmen transaksi dan
signature yang membutuhkan aturan tambahan pada blok.

Catatan:
Jika kelak txid didefinisikan tanpa signature, protokol harus
menetapkan cara blok mengikat signature ke konsensus, misalnya
melalui witness commitment yang terdefinisi lengkap. Jangan
mengubah definisi txid secara sepihak setelah jaringan berjalan.

## 2. Jenis transaksi

Usulan format:
- tx_kind: 1 byte.
- 0x00 = transaksi biasa.
- 0x01 = coinbase.
- version: uint32 LE, V1 = 1.

Setiap jenis transaksi memiliki struktur tersendiri. Parser wajib
menolak tx_kind yang tidak dikenal dan field yang tidak diizinkan
untuk jenis transaksi tersebut.

Penambahan tx_kind ini merupakan perubahan terhadap draft format
biner sebelumnya dan harus direview sebelum freeze.

## 3. Struktur coinbase yang diusulkan

Coinbase:
- tx_kind: 0x01.
- version: uint32 LE, nilai 1.
- block_height: uint64 LE.
- extra_nonce_length: CompactSize.
- extra_nonce: byte sebanyak panjang yang dinyatakan.
- output_count: CompactSize.
- outputs: daftar TxOutput dengan format V1.

Batas yang diusulkan dan belum frozen:
- extra_nonce coinbase maksimum 100 byte.
- Output coinbase maksimum 100.
- Ukuran serialisasi transaksi maksimum 100.000 byte.
- Ukuran blok penuh maksimum 2.000.000 byte, termasuk header dan transaksi.
Batas tersebut harus diuji dan diselaraskan dengan implementasi sebelum
freeze.

Aturan validasi:
- Tepat satu coinbase per blok.
- Coinbase harus menjadi transaksi pertama dalam blok.
- Coinbase tidak memiliki input transaksi biasa.
- block_height harus sama dengan tinggi blok yang sedang divalidasi.
- Semua output coinbase harus lolos validasi nominal dan alamat.
- Total output coinbase tidak boleh melebihi subsidi blok yang sah
  ditambah fee dari seluruh transaksi biasa yang valid.
- Coinbase tidak boleh menciptakan nilai melalui overflow integer.
- Coinbase pada genesis mengikuti aturan genesis khusus dan tidak
  otomatis dianggap sebagai reward blok biasa.

## 4. Subsidi dan maturity

Parameter ekonomi rancangan:
- Subsidi awal: 50 KOPI.
- 1 KOPI = 100,000,000 base unit.
- Halving setiap 210,000 blok.
- Coinbase maturity: 100 blok.

Aturan maturity yang diusulkan:
Output coinbase pada height H hanya boleh dibelanjakan dalam blok
dengan height S jika S >= H + 100.

Subsidi harus dihitung memakai integer, bukan floating-point.
Ketika hasil subsidi mencapai nol, tidak boleh ada penerbitan
subsidi baru. Fee transaksi tetap mengikuti aturan coinbase.

Batas suplai 21 juta KOPI perlu diverifikasi dengan implementasi
aritmetika integer dan test vector, bukan hanya diasumsikan dari
parameter halving.

## 5. Merkle root dan blok

Usulan:
- Merkle tree transaksi menggunakan txid setiap transaksi.
- Urutan transaksi di dalam blok harus dipertahankan.
- Daun Merkle menggunakan TxID mentah 32 byte sesuai urutan transaksi.
- Node induk dihitung dengan SHA256d(left_bytes || right_bytes).
- Jika jumlah node ganjil, node terakhir diduplikasi.
- Konvensi byte-level ini masih harus dibuktikan dengan test vector.
- Coinbase ikut masuk ke Merkle tree.
- Blok tidak valid jika Merkle root tidak cocok dengan header.

Karena txid V1 mencakup signature, perubahan signature mengubah
txid dan Merkle root. Ini adalah pilihan desain yang disengaja
untuk rancangan sederhana V1, bukan klaim bahwa semua sistem
blockchain harus menggunakan model yang sama.

## 6. Atomicity dan reorganisasi

- Validasi blok dilakukan pada state sementara atau transaksi
  database yang dapat di-rollback.
- Blok tidak valid tidak boleh mengubah state aktif.
- Reorganisasi membatalkan blok lama dalam urutan terbalik.
- Cabang baru diterapkan dari common ancestor.
- Seluruh perubahan UTXO harus berhasil divalidasi sebelum commit.
- Jika penerapan cabang baru gagal, state aktif harus tetap konsisten.
- Efek samping eksternal, termasuk pencatatan fee, tidak boleh
  mendahului commit state konsensus.

## 7. Test vector wajib

Sebelum freeze, sediakan expected bytes dan hasil untuk:
- tx_kind transaksi biasa dan coinbase.
- txid transaksi dengan signature.
- Coinbase pada genesis dan blok biasa.
- Subsidi tepat sebelum dan sesudah setiap halving.
- Coinbase reward + fee, serta reward yang melebihi batas.
- Coinbase maturity pada H+99 dan H+100.
- Merkle root dengan 1, 2, 3, dan 4 transaksi.
- Transaksi malformed, tx_kind tidak dikenal, dan trailing bytes.
- Reorganisasi yang sukses dan gagal.
- Integer overflow dan batas nominal.

Status tetap PROPOSAL sampai semua keputusan konsisten dengan
dokumen protokol utama dan test vector lulus.
