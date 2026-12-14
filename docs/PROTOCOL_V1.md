# Mini-blockchain Protocol V1

Status: DRAFT SPECIFICATION — belum siap untuk testnet publik
Versi protokol: 1
Implementasi referensi: Python
Tipe jaringan: Independent Layer 1
Model konsensus: Proof of Work
Model transaksi: UTXO

Dokumen ini menetapkan aturan desain V1. Implementasi wajib mengikuti
dokumen ini. Perubahan terhadap aturan konsensus setelah jaringan
diluncurkan harus menggunakan versi protokol atau mekanisme aktivasi
yang ditentukan secara eksplisit.

Istilah MUST, MUST NOT, SHOULD, dan MAY menunjukkan tingkat kewajiban
normatif dalam dokumen ini.

---

## 1. Tujuan dan ruang lingkup

Mini-blockchain adalah blockchain Layer 1 independen dengan konsensus
Proof of Work, transaksi berbasis UTXO, dan validasi deterministik.

V1 mencakup:
- format blok dan header;
- hash dan Proof of Work;
- aturan pemilihan chain;
- transaksi, tanda tangan, dan UTXO;
- penerbitan koin, reward, dan biaya transaksi;
- aturan waktu dan difficulty;
- penyimpanan state serta reorganisasi chain;
- persyaratan jaringan dan pengujian.

Implementasi web, explorer, wallet UI, dan API bukan sumber kebenaran
konsensus. Semua keputusan validitas harus dibuat oleh core protokol.

V1 tidak mengklaim kompatibilitas dengan Bitcoin, Ethereum, Cosmos,
atau jaringan blockchain lainnya.

## 2. Parameter ekonomi

| Parameter | Nilai |
|---|---:|
| Batas suplai nominal | 21.000.000 koin |
| Unit terkecil | 1 sat-unit (nama sementara) |
| Unit per koin | 100.000.000 |
| Reward awal | 50 koin |
| Target waktu blok | 120 detik |
| Interval halving | 210.000 blok |
| Coinbase maturity | 100 blok |
| Interval retarget | 2.016 blok |
| Batas perubahan target | Faktor 4 per periode |
| Premine | Tidak ada |

Nama unit terkecil, nama koin, ticker, dan aturan tampilan wallet
belum menjadi identitas jaringan final.

Semua nominal transaksi MUST menggunakan integer unit terkecil.
Floating-point MUST NOT digunakan dalam perhitungan konsensus.

Batas nominal suplai dalam unit terkecil adalah:

21.000.000 x 100.000.000 = 2.100.000.000.000.000 unit.

Setiap nominal output, jumlah input, jumlah output, biaya, reward,
dan akumulasi suplai MUST diperiksa agar tidak melampaui batas
integer dan batas suplai protokol.

### 2.1 Subsidi blok

Untuk blok yang dapat ditambang pada height H >= 1:

halving_count = floor((H - 1) / 210000)

subsidy(H) = floor(5.000.000.000 / 2^halving_count)

Angka 5.000.000.000 adalah 50 koin dalam unit terkecil.

Jika hasil subsidi menjadi nol, subsidi tetap nol. Pembagian dilakukan
menggunakan integer, bukan floating-point.

Height 0 adalah genesis khusus dan tidak menghasilkan reward.
Blok pertama yang dapat ditambang adalah height 1.

Dengan pembulatan ke bawah, penerbitan aktual dapat sedikit di bawah
batas nominal 21 juta koin. Tidak boleh ada mekanisme yang menerbitkan
selisih tersebut secara otomatis.

### 2.2 Coinbase maturity

Output coinbase pada blok height H hanya boleh dibelanjakan oleh
transaksi pada blok dengan height >= H + 100.

Node MUST menolak transaksi yang membelanjakan output coinbase
sebelum memenuhi maturity.

### 2.3 Biaya transaksi

Biaya transaksi adalah:

fee = total_input - total_output

Transaksi biasa MUST memiliki total output <= total input.
Biaya tidak boleh negatif.

Biaya transaksi yang valid ditambahkan ke batas reward coinbase
pada blok yang sama. Coinbase MUST NOT mengklaim lebih dari:

subsidy(block_height) + total_fees_in_block.

Aturan kebijakan minimum fee untuk mempool dapat berbeda antar-node,
tetapi aturan validitas konsensus tidak boleh berbeda.

## 3. Identitas jaringan dan genesis

Jaringan testnet dan mainnet MUST memiliki konfigurasi identitas
terpisah.

Sebelum testnet publik, konfigurasi berikut MUST ditetapkan dan
dibekukan dalam manifest jaringan:

- nama jaringan dan network ID;
- network magic untuk framing pesan P2P;
- versi protokol P2P;
- prefix alamat;
- aturan genesis dan genesis hash;
- batas PoW dan compact target awal;
- aturan aktivasi versi protokol;
- port jaringan;
- konfigurasi seed node atau mekanisme bootstrap.

Nilai-nilai tersebut belum ditetapkan oleh dokumen ini. Implementasi
MUST NOT mengarang nilai berbeda secara otomatis pada tiap node.

### 3.1 Genesis

Genesis adalah blok khusus height 0, dengan previous hash berupa
32 byte nol dan tanpa alokasi koin.

Genesis tidak memberikan saldo awal kepada developer, validator,
miner, investor, maupun pihak lain.

Genesis hash MUST ditentukan melalui konfigurasi protokol yang
dipublikasikan. Semua node dalam jaringan yang sama MUST memverifikasi
genesis hash yang identik.

Testnet dan mainnet MUST menggunakan genesis hash berbeda.

Blok genesis adalah satu-satunya pengecualian terhadap aturan transaksi
coinbase pada blok biasa. Genesis tidak boleh menciptakan UTXO.

## 4. Hash dan encoding

Fungsi hash konsensus adalah:

SHA256d(data) = SHA256(SHA256(data))

Hasil hash terdiri dari 32 byte.

Representasi hash dalam dokumen dan API adalah 64 karakter hex
lowercase dari byte digest sesuai urutan hasil fungsi hash.

Saat membandingkan hash header untuk Proof of Work, implementasi
menafsirkan byte digest tersebut sebagai integer unsigned big-endian.
Aturan ini adalah aturan protokol Mini-blockchain, bukan klaim
kompatibilitas dengan aturan tampilan hash Bitcoin.

Semua implementasi MUST menghasilkan hasil yang identik untuk input
yang sama.

## 5. Format header blok

Header V1 berukuran tepat 80 byte:

| Field | Ukuran | Encoding |
|---|---:|---|
| version | 4 byte | uint32 little-endian |
| previous_hash | 32 byte | raw hash bytes |
| merkle_root | 32 byte | raw hash bytes |
| timestamp | 4 byte | uint32 little-endian |
| bits | 4 byte | uint32 little-endian |
| nonce | 4 byte | uint32 little-endian |

Urutan serialisasi MUST sama persis dengan tabel tersebut.

previous_hash dan merkle_root MUST dikonversi dari 64 karakter hex
lowercase menjadi 32 byte sebelum diserialisasi.

Header hash adalah SHA256d dari 80 byte hasil serialisasi.

Implementasi MUST menolak:
- integer di luar rentang uint32;
- hash dengan panjang atau format tidak valid;
- header yang tidak dapat diserialisasi menjadi tepat 80 byte;
- target compact yang tidak valid atau tidak kanonis.

Perubahan terhadap layout header setelah jaringan diluncurkan adalah
perubahan konsensus dan tidak boleh dilakukan diam-diam.

## 6. Compact target dan Proof of Work

Field bits menyimpan target dalam compact format V1. Decoder MUST
menolak target nol, target negatif, encoding tidak kanonis, dan
target di luar rentang 256-bit.

Setiap jaringan MUST menetapkan pow_limit_bits yang tetap dalam
manifest jaringan. Target blok tidak boleh lebih mudah daripada
batas tersebut, yaitu nilai target tidak boleh lebih besar dari
pow limit jaringan.

Blok valid jika:

integer_big_endian(SHA256d(serialized_header)) <= target

Nonce MUST berada pada rentang uint32. Jika ruang nonce habis,
miner boleh mengubah field header yang diizinkan protokol dan
mengulangi proses mining.

TEST_POW_LIMIT_BITS = 0x207FFFFF hanya untuk pengujian lokal.
Nilai ini bukan parameter mainnet dan tidak boleh otomatis digunakan
sebagai parameter peluncuran.

## 7. Merkle root dan transaksi blok

TxID adalah hash transaksi lengkap sesuai aturan serialisasi transaksi
pada bagian 10.

Merkle tree dibentuk dari byte TxID 32-byte sesuai urutan transaksi
dalam blok. Node internal adalah SHA256d(left_bytes + right_bytes).

Jika suatu tingkat memiliki jumlah hash ganjil, hash terakhir diduplikasi.
Proses berlanjut sampai tersisa satu root.

Blok biasa MUST memiliki minimal satu transaksi dan transaksi pertama
MUST merupakan satu-satunya coinbase pada blok tersebut.

Genesis adalah pengecualian khusus dan tidak memiliki transaksi.

Merkle root yang dihitung dari transaksi MUST sama dengan nilai
merkle_root pada header.

Merkle root yang valid hanya membuktikan komitmen terhadap daftar TxID.
Merkle root tidak membuktikan bahwa transaksi valid. Node MUST
memvalidasi isi transaksi dan transisi state secara terpisah.

## 8. Aturan waktu

Timestamp adalah Unix time dalam detik dan harus berada pada rentang
uint32.

Untuk blok baru, timestamp MUST lebih besar daripada median timestamp
11 blok sebelumnya, atau median seluruh blok sebelumnya jika jumlahnya
kurang dari 11. Untuk genesis, aturan ini tidak berlaku.

Timestamp blok MUST NOT lebih besar dari waktu node yang telah
disesuaikan ditambah dua jam. Batas ini merupakan aturan penerimaan
lokal; node dapat menolak sementara blok yang terlalu jauh di masa
depan dan mengevaluasinya kembali setelah waktu bergerak maju.

Timestamp tidak boleh menjadi satu-satunya dasar untuk memilih chain.

Implementasi final MUST menentukan satu fungsi median-time-past
yang identik untuk seluruh node.

## 9. Difficulty adjustment

Target waktu blok adalah 120 detik dan interval retarget adalah
2.016 blok.

Height 1 sampai 2.015 menggunakan target awal jaringan, kecuali
aturan genesis manifest secara eksplisit menentukan lain.

Pada height H ketika H > 0 dan H modulo 2.016 = 0, node menghitung
target baru secara deterministik dari riwayat blok yang sudah
diterima. Semua node MUST menggunakan algoritma dan integer rounding
yang sama.

Spesifikasi implementasi retarget:
1. Ambil target efektif blok height H-1.
2. Ambil timestamp blok height H-1 dan H-2016.
3. Hitung elapsed = timestamp[H-1] - timestamp[H-2016].
4. Batasi elapsed ke rentang [241.920 / 4, 241.920 x 4] detik.
5. Hitung new_target = old_target x elapsed / 241.920 menggunakan
   integer division ke bawah.
6. Batasi new_target agar tidak melebihi pow limit jaringan.
7. Encode hasil menjadi compact target kanonis.

Jika target hasil perhitungan tidak dapat direpresentasikan secara
kanonis, implementasi MUST menggunakan encoder compact V1 yang
ditentukan protokol, kemudian memverifikasi bahwa hasil decode
tidak melampaui pow limit.

Blok pada height retarget MUST memiliki bits yang sama dengan target
hasil perhitungan. Node MUST menolak blok yang menggunakan target
berbeda dari hasil deterministik tersebut.

Target awal dan algoritma retarget adalah aturan konsensus, bukan
pengaturan yang dapat dipilih bebas oleh miner.

## 10. Format transaksi biner

JSON boleh digunakan untuk konfigurasi, RPC, debugging, atau ekspor,
tetapi MUST NOT menjadi serialisasi konsensus transaksi V1.

Format berikut adalah usulan penyelarasan dokumentasi dan belum frozen.
Setiap jenis transaksi memiliki encoding khusus. Integer fixed-width
menggunakan little-endian kecuali dinyatakan lain.

CompactSize:
- 0..252: satu byte.
- 253..65535: 0xfd diikuti uint16 LE.
- 65536..4294967295: 0xfe diikuti uint32 LE.
- Nilai lebih besar sampai uint64 maksimum: 0xff diikuti uint64 LE.

Decoder MUST menolak CompactSize nonminimal, field terpotong,
panjang di luar batas, jenis transaksi tidak dikenal, dan trailing bytes.

### 10.1 Transaksi biasa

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

### 10.2 Coinbase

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

### 10.3 TxID, batas, dan status

TxID yang diusulkan adalah SHA256d dari seluruh byte serialisasi
transaksi, termasuk signature. Digest disimpan sebagai 32 byte
mentah; representasi hex menggunakan lowercase dan urutan byte
digest tanpa pembalikan. Konvensi ini wajib diuji dengan test vector.

Usulan batas yang belum frozen:
- Ukuran serialisasi transaksi maksimum 100.000 byte.
- Ukuran serialisasi blok penuh maksimum 2.000.000 byte.
- Transaksi biasa maksimum 1.000 input dan 1.000 output.
- Coinbase maksimum 100 output.
- Coinbase extra_nonce maksimum 100 byte.

Batas tersebut belum menjadi parameter final sampai disepakati,
diuji, dan diselaraskan dengan implementasi. Decoder MUST memeriksa
batas sebelum alokasi memori besar atau pemrosesan data dari peer.

Signing preimage lengkap dan test vector kriptografi wajib
diselesaikan sebelum Transaction Protocol V1 dianggap final.

## 11. Transaksi dan tanda tangan

OutPoint terdiri dari TxID 32 byte dan output_index uint32.

Transaksi biasa MUST memiliki minimal satu input dan satu output.
Input duplikat dalam transaksi dilarang.

Setiap input harus menunjuk UTXO yang tersedia. Public key yang
disertakan harus menghasilkan alamat pemilik UTXO tersebut.

Tanda tangan MUST mengikat:
- network ID;
- versi transaksi;
- semua outpoint input;
- semua output dan nominalnya;
- indeks input yang sedang ditandatangani;
- nominal dan identitas pemilik UTXO yang sedang dibelanjakan.

Tanda tangan tidak boleh mencakup field signature itu sendiri.
Signing digest dan TxID adalah dua hal berbeda.

V1 menggunakan ECDSA secp256k1 dengan public key SEC1 terkompresi.
Signature harus memiliki encoding DER kanonis dan memenuhi aturan
low-S. Implementasi harus menetapkan secara eksplisit bahwa digest
dihitung menggunakan SHA256d atas signing preimage kanonis, lalu
digest tersebut ditandatangani dan diverifikasi tanpa hashing ulang
yang berbeda antar-library.

Spesifikasi signing preimage lengkap dan test vector kriptografi
MUST diselesaikan sebelum transaksi V1 dianggap final. Kode wallet
lama yang memakai public key mentah 64 byte atau API tanda tangan
yang berbeda tidak otomatis kompatibel dengan format V1.

## 12. TxID dan identitas alamat

TxID adalah SHA256d dari serialisasi biner lengkap transaksi,
termasuk signature yang sudah tervalidasi.

Signing digest dihitung secara terpisah sesuai bagian 11 dan tidak
boleh bergantung pada TxID transaksi yang sedang ditandatangani.

Format alamat V1 MUST mencakup network prefix dan checksum sehingga
alamat testnet tidak diterima sebagai alamat mainnet. Algoritma alamat,
prefix, checksum, dan test vector harus dibekukan sebelum testnet.

Alamat hanya mengidentifikasi tujuan output; alamat bukan bukti
kepemilikan tanpa validasi public key dan signature.

## 13. Validasi transaksi dan UTXO

Untuk setiap transaksi biasa, node MUST:
1. memvalidasi struktur dan encoding;
2. memastikan semua input tersedia pada state saat ini;
3. menolak input duplikat dan double-spend;
4. memeriksa maturity output coinbase;
5. memverifikasi kepemilikan dan signature setiap input;
6. menjumlahkan input dan output menggunakan integer aman;
7. menolak output total yang melebihi input total;
8. memeriksa batas nominal dan aturan alamat;
9. menghitung fee;
10. menghapus UTXO yang dibelanjakan dan membuat output baru.

TxID output harus berasal dari serialisasi transaksi final. Output
yang dibuat transaksi tidak boleh berbenturan dengan outpoint lain.

Semua transaksi dalam satu blok diproses menurut urutan blok. Output
transaksi sebelumnya di blok yang sama boleh dibelanjakan kemudian
di blok yang sama jika seluruh aturan transaksi dan konsensus terpenuhi.
Transaksi yang membelanjakan output yang belum tersedia MUST ditolak.

Validasi blok harus menggunakan state sementara. Jika satu transaksi
gagal, seluruh perubahan state blok tersebut harus dibatalkan.

## 14. Coinbase dan penerbitan

Coinbase adalah transaksi pertama pada setiap blok biasa. Coinbase
tidak memiliki input UTXO biasa dan memiliki minimal satu output.

Coinbase MUST memiliki aturan encoding dan validasi khusus yang
ditentukan protokol. Coinbase tidak boleh diperlakukan sebagai
transaksi biasa yang dapat menciptakan nominal arbitrer.

Jumlah seluruh output coinbase tidak boleh melebihi subsidi pada
height tersebut ditambah total fee transaksi biasa yang valid.

Tidak ada premine atau alokasi genesis. Semua penerbitan setelah
genesis berasal dari subsidi blok yang sah. Tidak boleh ada suplai
negatif, overflow, atau penciptaan koin di luar aturan tersebut.

## 15. Validasi blok dan chain

Node MUST memvalidasi:
- versi header yang didukung;
- ukuran dan format header;
- previous hash;
- height dan urutan blok;
- timestamp dan median-time-past;
- bits yang diwajibkan algoritma difficulty;
- Proof of Work;
- Merkle root;
- keberadaan dan validitas coinbase;
- semua transaksi dan tanda tangan;
- semua aturan UTXO, reward, fee, serta maturity;
- batas ukuran blok dan transaksi;
- tidak adanya double-spend dalam blok;
- tidak adanya penerbitan di atas batas suplai.

Blok tidak boleh diterima hanya karena hash-nya memenuhi target.

Genesis divalidasi menggunakan aturan khusus manifest jaringan.
Blok biasa harus membangun rantai valid dari genesis yang benar.

## 16. Pemilihan chain dan reorganisasi

Chain aktif dipilih berdasarkan cumulative chainwork terbesar di antara
kandidat yang valid.

Work sebuah blok dihitung dari target valid sesuai formula konsensus:

work = floor(2^256 / (target + 1))

Cumulative chainwork adalah jumlah work semua blok sejak genesis.

Jika dua kandidat memiliki cumulative chainwork sama, aturan tie-break
harus ditetapkan secara eksplisit sebelum testnet publik. Tie-break
lokal berdasarkan hash terkecil pada prototipe saat ini belum otomatis
menjadi aturan konsensus V1.

Saat chain aktif berubah:
1. temukan common ancestor kedua chain;
2. batalkan transisi state blok lama dalam urutan terbalik;
3. terapkan blok chain baru dari ancestor ke tip;
4. validasi ulang seluruh transaksi dan state;
5. commit perubahan hanya jika seluruh proses berhasil.

Implementasi MUST mempertahankan data yang cukup untuk rollback.
Pemilihan tip tanpa pemulihan UTXO yang benar bukan reorganisasi valid.

## 17. Penyimpanan dan pemulihan

Penyimpanan blok dan state harus dapat dipulihkan setelah proses mati
atau perangkat kehilangan daya.

Penulisan state aktif harus atomik atau menggunakan mekanisme jurnal
yang memberikan hasil setara. Node tidak boleh menganggap file JSON
yang berhasil dibaca otomatis valid secara konsensus.

Saat startup, node MUST memverifikasi identitas jaringan, genesis,
integritas database, dan konsistensi state dengan chain yang dipilih.

Database rusak tidak boleh diam-diam menghasilkan saldo atau chain
yang berbeda dari hasil validasi ulang.

## 18. P2P dan sinkronisasi

Sebelum testnet publik, protokol P2P harus menentukan:
- framing pesan dan network magic;
- versi handshake;
- identitas network ID dan genesis;
- batas ukuran pesan;
- batas jumlah peer dan timeout;
- permintaan serta pengiriman header/blok;
- penanganan blok duplikat dan invalid;
- rate limiting dan perlindungan terhadap spam;
- strategi bootstrap dan sinkronisasi;
- perilaku saat menerima chain dengan cumulative work lebih besar.

Node MUST menolak peer yang menggunakan network ID atau genesis
berbeda. Data peer tidak tepercaya dan harus divalidasi sebelum
memengaruhi chain atau state lokal.

## 19. API, wallet, dan aplikasi

RPC, explorer, wallet UI, dan aplikasi web merupakan lapisan terpisah.
API tidak boleh melewati validasi konsensus atau menulis langsung
ke state UTXO tanpa validasi.

Private key MUST NOT ditulis ke log, dikirim ke node peer, atau
disimpan dalam repository. Wallet harus menggunakan format kunci
yang ditentukan V1 dan menyediakan proteksi yang sesuai.

## 20. Test vector dan persyaratan rilis

Sebelum testnet publik, proyek MUST memiliki test vector yang
dipublikasikan untuk:
- serialisasi header dan hash;
- compact target dan PoW;
- retarget difficulty pada batas periode;
- Merkle root;
- serialisasi transaksi dan CompactSize;
- TxID dan signing digest;
- signature valid dan invalid;
- UTXO, double-spend, fee, coinbase, dan maturity;
- batas suplai dan jadwal halving;
- validasi chain dan reorganisasi;
- penyimpanan dan pemulihan;
- kompatibilitas antar-node dari implementasi independen.

Pengujian MUST mencakup kasus invalid, batas angka, data terpotong,
encoding nonkanonis, crash/restart, dan chain alternatif.

Semua node yang kompatibel dengan V1 harus memberikan hasil validasi
yang sama terhadap data konsensus yang sama.

Lulus unit test saja tidak cukup untuk menyatakan jaringan aman.

## 21. Kriteria sebelum testnet publik

Testnet publik tidak boleh diluncurkan sampai seluruh hal berikut
diselesaikan:
- nama, ticker, network ID, network magic, dan address prefix;
- genesis manifest dan genesis hash;
- signing preimage dan test vector kriptografi;
- batas ukuran blok dan transaksi;
- aturan tie-break;
- implementasi retarget dan pengujian batas periode;
- validasi coinbase dan suplai;
- rollback state dan reorganisasi;
- P2P dan sinkronisasi;
- pengujian multi-node dan restart;
- dokumentasi operator dan pemulihan node;
- pemeriksaan keamanan dan rencana upgrade.

## 22. Status implementasi saat dokumen dibuat

Repository saat ini berisi eksperimen V2, termasuk header 80 byte,
compact target, chainwork, fork choice, penyimpanan JSON, transaksi,
dan UTXO.

Hasil audit awal yang dilaporkan:
- 56 unit test lulus;
- compileall berhasil;
- beberapa modul masih berupa prototipe.

Hasil tersebut tidak membuktikan bahwa semua aturan pada dokumen ini
telah diimplementasikan. Modul yang ada harus diaudit dan disesuaikan
secara bertahap. Perubahan tidak boleh menghapus file lama atau
perubahan lokal tanpa persetujuan eksplisit.


## Kopi Chain Network Identity

Status: DRAFT — parameter identitas awal, belum menjadi rilis protokol final.

| Parameter | Nilai rancangan |
|---|---|
| Nama jaringan | Kopi Chain |
| Nama aset | Kopi |
| Ticker tampilan | KOPI |
| Satuan terkecil | 1 base unit = 0.00000001 KOPI |
| Desimal | 8 |
| Mainnet network ID | `kopi-mainnet-1` |
| Testnet network ID | `kopi-testnet-1` |
| Address format | Bech32 |
| Mainnet address HRP | `kopi` |
| Testnet address HRP | `tkopi` |
| Mainnet network magic | ASCII `KOP1` (usulan) |
| Testnet network magic | ASCII `KPT1` (usulan) |
| Konsensus | Proof of Work (PoW) |
| Batas nominal suplai | 21,000,000 KOPI |
| Premine | Tidak ada |
| Target waktu blok | 120 detik |
| Pow limit lokal | `0x207fffff` — pengujian lokal saja |

### Aturan identitas dan pemisahan jaringan

1. Mainnet dan testnet harus memiliki network ID dan genesis hash yang berbeda.
2. Network ID harus terikat secara eksplisit pada aturan transaksi yang ditandatangani agar transaksi tidak dapat diputar ulang antarjaringan.
3. HRP mainnet adalah `kopi` dan HRP testnet adalah `tkopi`. HRP hanya awalan alamat yang dapat dibaca manusia; network ID dan genesis hash tetap harus diverifikasi.
4. Nilai network magic di atas masih usulan. Sebelum implementasi P2P, tetapkan representasi empat byte, urutan byte, dan test vector.
5. `0x207fffff` hanya untuk pengujian lokal. Nilai batas PoW mainnet belum ditetapkan.
6. Genesis hash belum boleh dianggap final sebelum seluruh byte genesis, konfigurasi konsensus, dan aturan serialisasi dibekukan.
7. Parameter identitas tidak dianggap final hanya karena tercantum di dokumen; implementasi dan test vector harus konsisten dengannya.
