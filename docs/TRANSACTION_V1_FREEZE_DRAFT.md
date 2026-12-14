# Kopi Chain V1 — Transaction Protocol Freeze Draft

Status: PROPOSAL — NOT FROZEN
Network: kopi-mainnet-1 / kopi-testnet-1
Ticker: KOPI
Mainnet Address HRP: kopi
Testnet Address HRP: tkopi

Dokumen ini adalah rancangan aturan transaksi konsensus.
Jangan menganggapnya siap untuk mainnet sebelum seluruh
test vector dan implementasi independen lulus pengujian.

## 1. Aturan umum

1. Nominal menggunakan integer dalam base unit.
2. 1 KOPI = 100,000,000 base unit.
3. Floating-point dilarang untuk perhitungan konsensus.
4. Integer, panjang field, byte order, dan encoding wajib
   memiliki satu representasi kanonis.
5. Transaksi V1 menggunakan serialisasi biner, bukan JSON.
6. JSON hanya boleh digunakan sebagai format API/debugging.
7. Transaksi biasa tidak boleh membuat koin baru.
8. Tidak ada premine. Penerbitan hanya melalui coinbase
   yang valid menurut aturan konsensus.

## 2. Integer dan CompactSize

Semua integer fixed-width menggunakan little-endian, kecuali
dinyatakan berbeda.

CompactSize:
- 0..252: satu byte.
- 253..65535: 0xfd diikuti uint16 LE.
- 65536..4294967295: 0xfe diikuti uint32 LE.
- Nilai lebih besar sampai uint64 maksimum: 0xff diikuti uint64 LE.

Decoder MUST menolak CompactSize nonminimal, field terpotong,
panjang di luar batas, dan trailing bytes.

Usulan batas yang belum frozen:
- Ukuran serialisasi transaksi maksimum 100.000 byte.
- Ukuran serialisasi blok penuh maksimum 2.000.000 byte.
- Transaksi biasa maksimum 1.000 input dan 1.000 output.
- Coinbase maksimum 100 output.
- Coinbase extra_nonce maksimum 100 byte.

Batas tersebut harus diuji dan diselaraskan dengan implementasi
sebelum spesifikasi dibekukan. Decoder MUST memeriksa batas sebelum
alokasi memori besar atau pemrosesan data dari peer.

## 3. Identitas jaringan

Network ID:
- Mainnet: kopi-mainnet-1
- Testnet: kopi-testnet-1

Network ID dikodekan sebagai UTF-8 ASCII, diawali panjang
CompactSize. Hanya ID yang ditetapkan untuk jaringan node
yang boleh diterima.

Network ID wajib masuk ke signing preimage. Pemisahan network
ID tidak menggantikan kewajiban memisahkan genesis hash.

## 4. Format transaksi biner

Format berikut adalah usulan penyelarasan, belum frozen.
Serialisasi konsensus menggunakan biner, bukan JSON.

### 4.1 Transaksi biasa

Field berurutan:
1. tx_kind: 1 byte, nilai 0x00.
2. version: uint32 LE, nilai V1 = 1.
3. input_count: CompactSize.
4. Daftar input sebanyak input_count.
5. output_count: CompactSize.
6. Daftar output sebanyak output_count.

Transaksi biasa MUST memiliki minimal satu input dan satu output.

Setiap input:
- previous_txid: 32 byte raw digest.
- previous_output_index: uint32 LE.
- public_key: tepat 33 byte SEC1 compressed, tanpa length field.
- signature_length: CompactSize.
- signature: DER ECDSA kanonis dengan aturan low-S.

Setiap output:
- amount: uint64 LE.
- recipient_key_hash: tepat 20 byte HASH160 dari public key
  SEC1 compressed penerima.

Alamat Bech32 hanya untuk tampilan dan aplikasi. Teks alamat
tidak disimpan dalam serialisasi output konsensus.

### 4.2 Coinbase

Field berurutan:
1. tx_kind: 1 byte, nilai 0x01.
2. version: uint32 LE, nilai V1 = 1.
3. block_height: uint64 LE.
4. extra_nonce_length: CompactSize.
5. extra_nonce: byte sebanyak panjang yang dinyatakan.
6. output_count: CompactSize.
7. Daftar output dengan format TxOutput yang sama seperti di atas.

Coinbase MUST menjadi transaksi pertama dan satu-satunya coinbase
pada setiap blok biasa. Coinbase tidak memiliki input UTXO biasa,
MUST memiliki minimal satu output, dan block_height MUST sama
dengan height blok yang divalidasi.

Total output coinbase MUST NOT melebihi subsidi yang sah ditambah
fee transaksi biasa yang valid. Validasi MUST mencegah overflow.

Genesis adalah pengecualian khusus: height 0, tanpa transaksi,
tanpa UTXO awal, dan tanpa reward coinbase.

### 4.3 TxID dan Merkle

TxID yang diusulkan adalah SHA256d dari seluruh byte serialisasi
transaksi, termasuk signature. Digest disimpan sebagai 32 byte
mentah; representasi hex menggunakan lowercase dan urutan byte
digest tanpa pembalikan. Konvensi ini wajib diuji dengan test vector.

Untuk Merkle tree yang diusulkan:
- Daun menggunakan 32 byte raw TxID.
- Hash parent adalah SHA256d(left_bytes || right_bytes).
- Jika jumlah node pada satu tingkat ganjil, node terakhir
  diduplikasi untuk membentuk pasangan.
- Urutan transaksi di dalam blok dipertahankan.

Aturan TxID dan Merkle tersebut masih menunggu test vector
independen sebelum dapat dianggap final.

Signing preimage lengkap dan test vector kriptografi wajib
diselesaikan sebelum Transaction Protocol V1 dianggap final.

## 5. Public key dan signature

Algoritma:
- ECDSA secp256k1.
- Public key menggunakan SEC1 compressed, 33 byte.
- Signature menggunakan DER kanonis.
- Nilai S harus low-S.
- Signature malformed atau public key invalid wajib ditolak.

Signature disimpan sebagai DER tanpa menambahkan prefix
hash atau format signature khusus dari wallet lama.

Wallet lama menggunakan format public key dan alamat berbeda.
Wallet tersebut tidak otomatis kompatibel dengan V1.

## 6. Alamat V1

Rancangan encoding alamat:
- Encoding: Bech32, bukan Bech32m.
- Mainnet HRP: kopi.
- Testnet HRP: tkopi.
- Payload: 20 byte HASH160 dari public key SEC1 compressed.
- Checksum: Bech32 sesuai BIP-173.
- Case: alamat kanonis lowercase.
- Panjang dan checksum harus divalidasi oleh decoder.

Output transaksi menyimpan payload 20 byte, bukan teks alamat.
Alamat Bech32 adalah representasi untuk manusia dan aplikasi.

Decoder wajib menolak HRP yang salah, checksum salah,
payload yang panjangnya tidak tepat, mixed case, dan
representasi nonkanonis.

HRP kopi saja tidak membuktikan bahwa alamat berasal dari
mainnet; network ID dan genesis tetap harus diperiksa.

## 7. Signing preimage

Signing preimage V1 dibangun secara terpisah untuk setiap
input i. Signature tidak boleh menjadi bagian dari preimage.

Urutan field yang diusulkan:

- domain_tag: byte ASCII "KOPI-TX-SIGN-V1" dengan panjang tetap.
- network_id: CompactSize + byte ASCII.
- transaction_version: uint32 LE.
- input_count: CompactSize.
- untuk setiap input sesuai urutan transaksi:
  - previous_txid: 32 byte.
  - previous_output_index: uint32 LE.
- output_count: CompactSize.
- untuk setiap output sesuai urutan transaksi:
  - amount: uint64 LE.
  - recipient_key_hash: 20 byte.
- signing_input_index: uint32 LE.
- prevout_amount: uint64 LE untuk input i.
- prevout_key_hash: 20 byte untuk input i.

Signing digest yang diusulkan:
SHA256d(signing_preimage).

Wallet menandatangani digest menggunakan ECDSA secp256k1
dengan aturan prehash yang eksplisit. Implementasi tidak boleh
meng-hash digest secara diam-diam untuk kedua kalinya.

Sebelum freeze, test vector wajib memastikan bahwa:
- semua implementasi membentuk preimage byte-identik;
- perubahan network ID mengubah digest;
- perubahan input, output, nominal, atau indeks input
  membatalkan signature;
- metadata prevout yang salah membatalkan signature;
- signature tidak dapat dipindahkan ke input lain.

## 8. Validasi transaksi dan UTXO

Untuk setiap transaksi biasa, node wajib:

1. Memvalidasi format, jenis transaksi, dan batas ukuran.
2. Menolak input kosong, output kosong, dan input duplikat.
3. Memastikan seluruh UTXO tersedia dan belum dibelanjakan
   dalam state yang sedang divalidasi.
4. Memeriksa penjumlahan nominal input tanpa overflow.
5. Memvalidasi public key dan signature setiap input.
6. Memastikan HASH160 public key cocok dengan pemilik UTXO.
7. Memeriksa nominal setiap output sesuai batas protokol.
8. Memastikan total output tidak melebihi total input.
9. Menghitung fee dengan aritmetika integer yang aman.
10. Menolak OutPoint keluaran yang bertabrakan.
11. Memvalidasi transaksi dan perubahan UTXO sebelum commit state.

Semua perubahan UTXO untuk satu blok harus atomik. Jika transaksi
atau blok gagal divalidasi, state aktif tidak boleh tertinggal
dalam keadaan sebagian terubah.

Efek samping eksternal tidak boleh mendahului commit state yang
berhasil. Fee transaksi bukan penerbitan baru; fee hanya dapat
dimasukkan ke perhitungan reward coinbase menurut konsensus.

## 9. Coinbase dan suplai

Coinbase divalidasi terpisah dari transaksi biasa.

Untuk blok biasa:
- Harus ada tepat satu coinbase dan posisinya paling awal.
- Tinggi pada coinbase harus sama dengan tinggi blok.
- Coinbase tidak boleh memiliki input UTXO biasa.
- Total output coinbase tidak boleh melebihi subsidi sah ditambah
  fee seluruh transaksi biasa yang valid.
- Semua penjumlahan nominal harus memakai integer dan menolak
  overflow.
- Coinbase genesis mengikuti aturan genesis khusus dan tidak
  menerima reward blok biasa.

Usulan maturity:
Output coinbase pada height H hanya dapat dibelanjakan dalam
blok dengan height S jika S >= H + 100. Aturan ini tetap
merupakan proposal sampai diuji dan disepakati.

Subsidi awal yang diusulkan adalah 50 KOPI dengan halving setiap
210.000 blok. Perhitungan subsidi wajib menggunakan integer.
Batas nominal 21 juta KOPI harus diverifikasi dengan perhitungan
integer dan test vector; batas tersebut tidak menjamin seluruh
21 juta KOPI akan terbit akibat pembulatan subsidi.

Semua parameter di bagian ini tetap PROPOSAL — NOT FROZEN.

## 10. Atomicity dan reorganisasi

Validasi blok dilakukan terhadap state sementara atau
mekanisme transaksi database yang dapat di-rollback.

Jika validasi gagal, state aktif tidak boleh berubah.

Saat reorganisasi:
- rollback blok lama dalam urutan terbalik;
- terapkan blok cabang baru dari common ancestor;
- validasi kembali seluruh perubahan UTXO;
- commit hanya jika seluruh cabang baru valid.

Memilih tip berdasarkan chainwork tanpa memulihkan UTXO
secara benar bukan reorganisasi yang valid.

## 11. Test vector wajib sebelum freeze

Dokumentasikan input dan expected bytes untuk:
- CompactSize pada setiap batas encoding.
- Serialisasi transaksi lengkap.
- TxID dan byte order tampilannya.
- Public key compressed dan alamat Bech32.
- Signing preimage dan signing digest.
- Signature valid, malformed, dan high-S.
- Signature dengan network ID yang salah.
- Double-spend, input hilang, dan nominal overflow.
- Fee, coinbase reward, dan maturity.
- Rollback UTXO setelah reorganisasi.

Test vector kriptografi harus deterministik dan tidak
menggunakan private key bernilai atau wallet pengguna.

## 12. Status

Dokumen ini adalah rancangan, bukan spesifikasi final.
Belum boleh digunakan untuk meluncurkan mainnet.

Sebelum freeze, tetapkan batas ukuran transaksi/blok,
batas jumlah input/output, aturan coinbase lengkap,
genesis manifest, test vector byte-level, dan pengujian
interoperabilitas minimal dua implementasi independen.
