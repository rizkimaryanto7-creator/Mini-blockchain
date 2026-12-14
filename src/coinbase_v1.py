"""Encoding awal Coinbase V1 sesuai usulan PROTOCOL_V1.md.

Modul ini hanya menangani struktur, serialisasi, dan TxID.
Validasi subsidi, fee, UTXO, dan blok dilakukan pada lapisan terpisah.
"""

from dataclasses import dataclass
import hashlib

TX_KIND_COINBASE = 0x01
TX_VERSION_V1 = 1
MAX_EXTRA_NONCE_SIZE = 100
MAX_COINBASE_OUTPUTS = 100
MAX_TX_SIZE = 100_000
MAX_UINT64 = (1 << 64) - 1


def encode_compact_size(value: int) -> bytes:
    """Encode CompactSize dengan representasi minimal."""
    if type(value) is not int or not 0 <= value <= MAX_UINT64:
        raise ValueError("CompactSize harus integer uint64")

    if value <= 252:
        return bytes([value])
    if value <= 0xFFFF:
        return b"\xfd" + value.to_bytes(2, "little")
    if value <= 0xFFFFFFFF:
        return b"\xfe" + value.to_bytes(4, "little")
    return b"\xff" + value.to_bytes(8, "little")


def decode_compact_size(data: bytes, offset: int = 0) -> tuple[int, int]:
    """Decode CompactSize; hasil berupa (nilai, offset berikutnya)."""
    if not isinstance(data, bytes):
        raise ValueError("data harus bytes")
    if type(offset) is not int or not 0 <= offset < len(data):
        raise ValueError("CompactSize terpotong atau offset tidak valid")

    prefix = data[offset]
    if prefix <= 252:
        return prefix, offset + 1

    widths = {253: 2, 254: 4, 255: 8}
    width = widths[prefix]
    end = offset + 1 + width
    if end > len(data):
        raise ValueError("CompactSize terpotong")

    value = int.from_bytes(data[offset + 1:end], "little")
    minimum = {253: 253, 254: 0x10000, 255: 0x100000000}[prefix]
    if value < minimum:
        raise ValueError("CompactSize nonminimal")

    return value, end


@dataclass(frozen=True)
class CoinbaseOutputV1:
    amount: int
    recipient_key_hash: bytes

    def validate(self) -> None:
        if type(self.amount) is not int or not 1 <= self.amount <= MAX_UINT64:
            raise ValueError("amount harus integer positif uint64")
        if not isinstance(self.recipient_key_hash, bytes):
            raise ValueError("recipient_key_hash harus bytes")
        if len(self.recipient_key_hash) != 20:
            raise ValueError("recipient_key_hash harus tepat 20 byte")

    def serialize(self) -> bytes:
        self.validate()
        return self.amount.to_bytes(8, "little") + self.recipient_key_hash


@dataclass(frozen=True)
class CoinbaseV1:
    block_height: int
    extra_nonce: bytes
    outputs: tuple[CoinbaseOutputV1, ...]
    version: int = TX_VERSION_V1

    def validate(self) -> None:
        if type(self.version) is not int or self.version != TX_VERSION_V1:
            raise ValueError("Versi coinbase tidak didukung")
        if type(self.block_height) is not int or not 1 <= self.block_height <= MAX_UINT64:
            raise ValueError("block_height harus uint64 positif; genesis tidak memakai coinbase")
        if not isinstance(self.extra_nonce, bytes):
            raise ValueError("extra_nonce harus bytes")
        if len(self.extra_nonce) > MAX_EXTRA_NONCE_SIZE:
            raise ValueError("extra_nonce melebihi batas 100 byte")
        if not isinstance(self.outputs, tuple) or not self.outputs:
            raise ValueError("Coinbase harus memiliki minimal satu output")
        if len(self.outputs) > MAX_COINBASE_OUTPUTS:
            raise ValueError("Coinbase melebihi 100 output")
        total = 0
        for output in self.outputs:
            if not isinstance(output, CoinbaseOutputV1):
                raise ValueError("Tipe output coinbase tidak valid")
            output.validate()
            total += output.amount
            if total > MAX_UINT64:
                raise ValueError("Total output melampaui uint64")

    def serialize(self) -> bytes:
        self.validate()
        encoded = (
            bytes([TX_KIND_COINBASE])
            + self.version.to_bytes(4, "little")
            + self.block_height.to_bytes(8, "little")
            + encode_compact_size(len(self.extra_nonce))
            + self.extra_nonce
            + encode_compact_size(len(self.outputs))
            + b"".join(output.serialize() for output in self.outputs)
        )
        if len(encoded) > MAX_TX_SIZE:
            raise ValueError("Ukuran serialisasi coinbase melebihi batas 100.000 byte")
        return encoded

    def txid_bytes(self) -> bytes:
        first = hashlib.sha256(self.serialize()).digest()
        return hashlib.sha256(first).digest()

    def txid(self) -> str:
        """Hex lowercase dengan urutan byte digest apa adanya."""
        return self.txid_bytes().hex()


def _read_exact(data: bytes, offset: int, size: int) -> tuple[bytes, int]:
    """Baca field dengan panjang tetap tanpa menerima data terpotong."""
    if size < 0 or offset + size > len(data):
        raise ValueError("Data Coinbase terpotong")
    return data[offset:offset + size], offset + size


def decode_coinbase_v1(data: bytes) -> CoinbaseV1:
    """Decode Coinbase V1 secara ketat; menolak trailing bytes."""
    if not isinstance(data, bytes):
        raise ValueError("Data serialisasi harus bytes")
    if not data or len(data) > MAX_TX_SIZE:
        raise ValueError("Ukuran serialisasi Coinbase tidak valid")

    offset = 0

    kind, offset = _read_exact(data, offset, 1)
    if kind[0] != TX_KIND_COINBASE:
        raise ValueError("Jenis transaksi bukan Coinbase")

    version_raw, offset = _read_exact(data, offset, 4)
    version = int.from_bytes(version_raw, "little")
    if version != TX_VERSION_V1:
        raise ValueError("Versi Coinbase tidak didukung")

    height_raw, offset = _read_exact(data, offset, 8)
    height = int.from_bytes(height_raw, "little")

    nonce_len, offset = decode_compact_size(data, offset)
    if nonce_len > MAX_EXTRA_NONCE_SIZE:
        raise ValueError("extra_nonce melebihi batas")
    nonce, offset = _read_exact(data, offset, nonce_len)

    output_count, offset = decode_compact_size(data, offset)
    if not 1 <= output_count <= MAX_COINBASE_OUTPUTS:
        raise ValueError("Jumlah output Coinbase tidak valid")

    # Setiap output selalu 28 byte. Periksa panjang sebelum membuat objek.
    remaining_outputs_size = output_count * 28
    if remaining_outputs_size > len(data) - offset:
        raise ValueError("Daftar output Coinbase terpotong")

    outputs = []
    for _ in range(output_count):
        amount_raw, offset = _read_exact(data, offset, 8)
        key_hash, offset = _read_exact(data, offset, 20)
        outputs.append(
            CoinbaseOutputV1(
                amount=int.from_bytes(amount_raw, "little"),
                recipient_key_hash=key_hash,
            )
        )

    if offset != len(data):
        raise ValueError("Trailing bytes tidak diperbolehkan")

    result = CoinbaseV1(
        block_height=height,
        extra_nonce=nonce,
        outputs=tuple(outputs),
        version=version,
    )
    result.validate()

    # Pastikan encoding yang diterima memang bentuk kanonis.
    if result.serialize() != data:
        raise ValueError("Serialisasi Coinbase tidak kanonis")

    return result
