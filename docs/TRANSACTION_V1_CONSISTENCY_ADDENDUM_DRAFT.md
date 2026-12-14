# Kopi Chain V1 — Transaction Consistency Addendum

Status: PROPOSAL — NOT FROZEN

Dokumen ini adalah usulan penyelarasan dokumentasi.
Dokumen ini tidak membuktikan implementasi kode telah sesuai,
tidak mengaktifkan mainnet, dan tidak membekukan protokol.
Konflik dengan dokumen lain harus diselesaikan sebelum V1 dibekukan.

## 1. Identitas jaringan

- Mainnet network ID: kopi-mainnet-1
- Testnet network ID: kopi-testnet-1
- Mainnet address HRP: kopi
- Testnet address HRP: tkopi

Network ID diserialisasi sebagai panjang CompactSize diikuti
byte ASCII network ID. Network ID wajib dipisahkan dalam
signing preimage. Genesis hash tetap diverifikasi secara terpisah.

## 2. Integer dan CompactSize

Integer fixed-width menggunakan little-endian kecuali dinyatakan lain.

CompactSize:
- 0..252: satu byte.
- 253..65535: 0xfd + uint16 LE.
- 65536..4294967295: 0xfe + uint32 LE.
- Nilai lebih besar: 0xff + uint64 LE.

Encoding CompactSize tidak minimal, field terpotong, panjang
di luar batas, dan integer di luar rentang wajib ditolak.

## 3. Transaksi biasa

Urutan serialisasi yang diusulkan:

- tx_kind: 1 byte, nilai 0x00.
- version: uint32 LE, nilai V1 = 1.
- input_count: CompactSize.
- inputs: sebanyak input_count.
- output_count: CompactSize.
- outputs: sebanyak output_count.

Setiap input:

- previous_txid: 32 byte raw digest.
- previous_output_index: uint32 LE.
- public_key: tepat 33 byte SEC1 compressed, tanpa length field.
- signature_length: CompactSize.
- signature: DER ECDSA kanonis; low-S wajib.

Setiap output:

- amount: uint64 LE.
- recipient_key_hash: tepat 20 byte HASH160 dari public key
  SEC1 compressed.

Alamat Bech32 hanya format tampilan. String alamat tidak
dimasukkan ke serialisasi output konsensus.

## 4. Coinbase

Urutan serialisasi yang diusulkan:

- tx_kind: 1 byte, nilai 0x01.
- version: uint32 LE, nilai V1 = 1.
- block_height: uint64 LE.
- extra_nonce_length: CompactSize.
- extra_nonce: byte sebanyak panjang yang dinyatakan.
- output_count: CompactSize.
- outputs: format TxOutput yang sama dengan transaksi biasa.

Coinbase hanya boleh menjadi transaksi pertama pada blok biasa,
tepat satu coinbase per blok, dan tidak memiliki input UTXO biasa.
Height harus sama dengan height blok. Jumlah output coinbase tidak
boleh melebihi subsidi blok ditambah fee transaksi yang valid.

Genesis adalah pengecualian khusus: height 0, tanpa transaksi,
tanpa UTXO awal, dan tanpa reward coinbase.

## 5. TxID dan Merkle tree

TxID yang diusulkan adalah SHA256d dari seluruh byte serialisasi
transaksi, termasuk signature. Hasil internalnya adalah digest
32 byte mentah. Representasi hex adalah lowercase dan mengikuti
urutan byte digest tanpa pembalikan.

Daun Merkle adalah byte TxID mentah 32 byte dalam urutan transaksi
blok. Node induk dihitung dengan SHA256d(left_bytes || right_bytes).
Jika jumlah node pada suatu tingkat ganjil, node terakhir diduplikasi.

Genesis tidak memiliki transaksi dan mengikuti aturan khususnya.

Konvensi ini wajib dibuktikan dengan test vector independen sebelum
dapat dianggap final.

## 6. Batas ukuran yang diusulkan

Semua batas berikut masih proposal dan perlu pengujian implementasi:

- Ukuran serialisasi transaksi: maksimum 100.000 byte.
- Ukuran serialisasi blok penuh, termasuk header dan transaksi:
  maksimum 2.000.000 byte.
- Transaksi biasa: maksimum 1.000 input dan 1.000 output.
- Coinbase: maksimum 100 output.
- Coinbase extra_nonce: maksimum 100 byte.

Pemeriksaan batas harus dilakukan sebelum alokasi memori besar
atau pemrosesan data yang dikendalikan peer.

## 7. Signing preimage

Network ID wajib menjadi bagian signing preimage. Susunan byte
lengkap, field yang ditandatangani, perlakuan terhadap input lain,
prevout amount, prevout key hash, dan test vector belum dianggap
final hanya berdasarkan dokumen ini.

Sebelum pembekuan, signing preimage harus ditentukan byte demi byte
dan diuji dengan vektor yang dapat direproduksi secara independen.

## 8. Hal yang belum dibekukan

- Signing preimage lengkap dan test vector.
- TxID dan header Proof-of-Work test vector.
- Merkle root untuk 1, 2, 3, dan 4 transaksi.
- Target difficulty, retarget, dan fork-choice test vector.
- Batas ukuran dan jumlah yang diusulkan dalam dokumen ini.
- Genesis manifest dan genesis hash untuk setiap jaringan.
- Kesesuaian dokumentasi dengan implementasi kode.

Dokumen ini tidak menggantikan audit kode atau pengujian konsensus.
Jangan menyatakan protokol V1 frozen atau production-ready sebelum
semua keputusan, implementasi, dan test vector disepakati dan diuji.
