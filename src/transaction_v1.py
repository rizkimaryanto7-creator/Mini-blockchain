"""Kopi Chain Transaction Protocol V1 — codec eksperimental."""

from dataclasses import dataclass
import hashlib
import struct

VERSION_V1 = 1
TX_KIND_NORMAL = 0x00
MAX_TX_SIZE = 100_000
MAX_INPUTS = 1_000
MAX_OUTPUTS = 1_000
MAX_U64 = (1 << 64) - 1

NETWORK_IDS = {
    "kopi-mainnet-1",
    "kopi-testnet-1",
}

DOMAIN_TAG = b"KOPI-TX-SIGN-V1"


def sha256d(data: bytes) -> bytes:
    return hashlib.sha256(
        hashlib.sha256(data).digest()
    ).digest()


def encode_compact_size(value: int) -> bytes:
    if type(value) is not int or not 0 <= value <= MAX_U64:
        raise ValueError("CompactSize di luar rentang uint64")

    if value <= 252:
        return bytes([value])
    if value <= 0xFFFF:
        return b"\xfd" + struct.pack("<H", value)
    if value <= 0xFFFFFFFF:
        return b"\xfe" + struct.pack("<I", value)
    return b"\xff" + struct.pack("<Q", value)


def decode_compact_size(data: bytes, offset: int = 0):
    if not isinstance(data, bytes):
        raise TypeError("data harus bytes")
    if type(offset) is not int or offset < 0 or offset >= len(data):
        raise ValueError("CompactSize terpotong")

    prefix = data[offset]
    offset += 1

    if prefix <= 252:
        return prefix, offset

    sizes = {0xFD: 2, 0xFE: 4, 0xFF: 8}
    size = sizes[prefix]

    if offset + size > len(data):
        raise ValueError("CompactSize terpotong")

    value = int.from_bytes(data[offset:offset + size], "little")
    offset += size

    minimum = {
        0xFD: 253,
        0xFE: 0x10000,
        0xFF: 0x100000000,
    }[prefix]

    if value < minimum:
        raise ValueError("CompactSize nonminimal")

    return value, offset


@dataclass(frozen=True)
class TxInputV1:
    previous_txid: str
    previous_output_index: int
    public_key: bytes
    signature: bytes

    def validate(self):
        txid = self.previous_txid
        if (
            not isinstance(txid, str)
            or len(txid) != 64
            or any(c not in "0123456789abcdef" for c in txid)
        ):
            raise ValueError("previous_txid harus hex lowercase 64 karakter")

        if (
            type(self.previous_output_index) is not int
            or not 0 <= self.previous_output_index <= 0xFFFFFFFF
        ):
            raise ValueError("previous_output_index harus uint32")

        if (
            not isinstance(self.public_key, bytes)
            or len(self.public_key) != 33
            or self.public_key[0] not in (2, 3)
        ):
            raise ValueError("public_key harus SEC1 compressed 33 byte")

        if (
            not isinstance(self.signature, bytes)
            or not 1 <= len(self.signature) <= 72
        ):
            raise ValueError("signature harus 1 sampai 72 byte")


@dataclass(frozen=True)
class TxOutputV1:
    amount: int
    recipient_key_hash: bytes

    def validate(self):
        if type(self.amount) is not int or not 1 <= self.amount <= MAX_U64:
            raise ValueError("amount harus integer uint64 positif")

        if (
            not isinstance(self.recipient_key_hash, bytes)
            or len(self.recipient_key_hash) != 20
        ):
            raise ValueError("recipient_key_hash harus 20 byte")


@dataclass(frozen=True)
class TransactionV1:
    inputs: tuple[TxInputV1, ...]
    outputs: tuple[TxOutputV1, ...]
    version: int = VERSION_V1

    def validate(self):
        if type(self.version) is not int or self.version != VERSION_V1:
            raise ValueError("versi transaksi tidak didukung")

        if not isinstance(self.inputs, tuple) or not 1 <= len(self.inputs) <= MAX_INPUTS:
            raise ValueError("jumlah input tidak valid")

        if not isinstance(self.outputs, tuple) or not 1 <= len(self.outputs) <= MAX_OUTPUTS:
            raise ValueError("jumlah output tidak valid")

        seen = set()
        for txin in self.inputs:
            if not isinstance(txin, TxInputV1):
                raise ValueError("tipe input tidak valid")
            txin.validate()
            key = (txin.previous_txid, txin.previous_output_index)
            if key in seen:
                raise ValueError("outpoint duplikat")
            seen.add(key)

        for txout in self.outputs:
            if not isinstance(txout, TxOutputV1):
                raise ValueError("tipe output tidak valid")
            txout.validate()

    def serialize(self) -> bytes:
        self.validate()

        result = bytearray()
        result += bytes([TX_KIND_NORMAL])
        result += struct.pack("<I", self.version)
        result += encode_compact_size(len(self.inputs))

        for txin in self.inputs:
            result += bytes.fromhex(txin.previous_txid)
            result += struct.pack("<I", txin.previous_output_index)
            result += txin.public_key
            result += encode_compact_size(len(txin.signature))
            result += txin.signature

        result += encode_compact_size(len(self.outputs))

        for txout in self.outputs:
            result += struct.pack("<Q", txout.amount)
            result += txout.recipient_key_hash

        if len(result) > MAX_TX_SIZE:
            raise ValueError("ukuran transaksi melampaui batas")

        return bytes(result)

    @classmethod
    def deserialize(cls, raw: bytes):
        """Parse transaksi V1 secara ketat; tolak data terpotong/trailing."""
        if not isinstance(raw, bytes):
            raise TypeError("raw harus bytes")
        if not raw or len(raw) > MAX_TX_SIZE:
            raise ValueError("ukuran transaksi tidak valid")

        offset = 0

        def take(size):
            nonlocal offset
            if type(size) is not int or size < 0:
                raise ValueError("panjang field tidak valid")
            end = offset + size
            if end > len(raw):
                raise ValueError("transaksi terpotong")
            value = raw[offset:end]
            offset = end
            return value

        def read_compact_size():
            nonlocal offset
            value, offset = decode_compact_size(raw, offset)
            return value

        kind = take(1)[0]
        if kind != TX_KIND_NORMAL:
            raise ValueError("jenis transaksi tidak didukung")

        version = struct.unpack("<I", take(4))[0]
        if version != VERSION_V1:
            raise ValueError("versi transaksi tidak didukung")

        input_count = read_compact_size()
        if not 1 <= input_count <= MAX_INPUTS:
            raise ValueError("jumlah input tidak valid")

        inputs = []
        for _ in range(input_count):
            previous_txid = take(32).hex()
            previous_output_index = struct.unpack("<I", take(4))[0]
            public_key = take(33)
            signature_length = read_compact_size()

            if not 1 <= signature_length <= 72:
                raise ValueError("panjang signature tidak valid")

            signature = take(signature_length)
            inputs.append(
                TxInputV1(
                    previous_txid=previous_txid,
                    previous_output_index=previous_output_index,
                    public_key=public_key,
                    signature=signature,
                )
            )

        output_count = read_compact_size()
        if not 1 <= output_count <= MAX_OUTPUTS:
            raise ValueError("jumlah output tidak valid")

        outputs = []
        for _ in range(output_count):
            amount = struct.unpack("<Q", take(8))[0]
            recipient_key_hash = take(20)
            outputs.append(
                TxOutputV1(
                    amount=amount,
                    recipient_key_hash=recipient_key_hash,
                )
            )

        if offset != len(raw):
            raise ValueError("ada byte tambahan setelah transaksi")

        tx = cls(
            inputs=tuple(inputs),
            outputs=tuple(outputs),
            version=version,
        )
        tx.validate()

        # Pastikan representasi yang diterima benar-benar kanonis.
        if tx.serialize() != raw:
            raise ValueError("serialisasi transaksi tidak kanonis")

        return tx

    def txid(self) -> str:
        return sha256d(self.serialize()).hex()

    def signing_preimage(
        self,
        network_id: str,
        input_index: int,
        prevout_amount: int,
        prevout_key_hash: bytes,
    ) -> bytes:
        self.validate()

        if network_id not in NETWORK_IDS:
            raise ValueError("network_id tidak dikenal")

        if type(input_index) is not int or not 0 <= input_index < len(self.inputs):
            raise ValueError("indeks input tidak valid")

        if type(prevout_amount) is not int or not 1 <= prevout_amount <= MAX_U64:
            raise ValueError("prevout_amount tidak valid")

        if not isinstance(prevout_key_hash, bytes) or len(prevout_key_hash) != 20:
            raise ValueError("prevout_key_hash harus 20 byte")

        network = network_id.encode("ascii")
        result = bytearray(DOMAIN_TAG)
        result += encode_compact_size(len(network)) + network
        result += struct.pack("<I", self.version)
        result += encode_compact_size(len(self.inputs))

        for txin in self.inputs:
            result += bytes.fromhex(txin.previous_txid)
            result += struct.pack("<I", txin.previous_output_index)

        result += encode_compact_size(len(self.outputs))

        for txout in self.outputs:
            result += struct.pack("<Q", txout.amount)
            result += txout.recipient_key_hash

        result += struct.pack("<I", input_index)
        result += struct.pack("<Q", prevout_amount)
        result += prevout_key_hash

        return bytes(result)

    def signing_digest(self, *args, **kwargs) -> bytes:
        return sha256d(self.signing_preimage(*args, **kwargs))
