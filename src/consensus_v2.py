"""Eksperimen konsensus PoW V2; belum terintegrasi ke node lama."""

import hashlib
import struct


UINT32_MAX = 0xFFFFFFFF
MAX_TARGET = (1 << 256) - 1

# Hanya untuk test lokal. Bukan parameter mainnet.
TEST_POW_LIMIT_BITS = 0x207FFFFF


def sha256d(data: bytes) -> bytes:
    """SHA256(SHA256(data)), menghasilkan 32 byte."""
    if not isinstance(data, bytes):
        raise TypeError("data harus bytes")
    return hashlib.sha256(
        hashlib.sha256(data).digest()
    ).digest()


def hash256_hex(data: bytes) -> str:
    """Representasi hex digest sesuai urutan byte hasil SHA256d."""
    return sha256d(data).hex()


def compact_to_target(bits: int) -> int:
    """Dekode compact target dan tolak encoding yang tidak kanonis."""
    if type(bits) is not int or not 0 <= bits <= UINT32_MAX:
        raise ValueError("bits harus uint32")

    exponent = bits >> 24
    mantissa = bits & 0x007FFFFF
    negative = bool(bits & 0x00800000)

    if negative:
        raise ValueError("target negatif tidak diizinkan")
    if mantissa == 0:
        raise ValueError("target nol tidak diizinkan")
    if not 3 <= exponent <= 32:
        raise ValueError("exponent target di luar rentang")

    if exponent <= 3:
        target = mantissa >> (8 * (3 - exponent))
    else:
        target = mantissa << (8 * (exponent - 3))

    if not 0 < target <= MAX_TARGET:
        raise ValueError("target di luar rentang 256-bit")

    if target_to_compact(target) != bits:
        raise ValueError("encoding compact target tidak kanonis")

    return target


def target_to_compact(target: int) -> int:
    """Encode target positif ke compact format kanonis."""
    if type(target) is not int or not 0 < target <= MAX_TARGET:
        raise ValueError("target harus integer positif 256-bit")

    size = (target.bit_length() + 7) // 8

    if size <= 3:
        mantissa = target << (8 * (3 - size))
    else:
        mantissa = target >> (8 * (size - 3))

    if mantissa & 0x00800000:
        mantissa >>= 8
        size += 1

    return (size << 24) | (mantissa & 0x007FFFFF)


def validate_target(bits: int, pow_limit_bits: int) -> int:
    """Pastikan target valid dan tidak lebih mudah dari batas jaringan."""
    target = compact_to_target(bits)
    pow_limit = compact_to_target(pow_limit_bits)

    if target > pow_limit:
        raise ValueError("target melampaui batas PoW jaringan")

    return target


def merkle_root(txids: list[str]) -> str:
    """
    Merkle root dari daftar txid hex 64 karakter.
    Leaf dan pasangan internal menggunakan digest 32-byte mentah.
    """
    if not isinstance(txids, list):
        raise TypeError("txids harus list")

    if not txids:
        return hash256_hex(b"")

    level = []
    for txid in txids:
        if (
            not isinstance(txid, str)
            or len(txid) != 64
            or any(c not in "0123456789abcdef" for c in txid)
        ):
            raise ValueError("txid harus hex lowercase 64 karakter")
        level.append(bytes.fromhex(txid))

    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])

        level = [
            sha256d(level[i] + level[i + 1])
            for i in range(0, len(level), 2)
        ]

    return level[0].hex()


class BlockHeader:
    """
    Header 80 byte:
    version(4), previous_hash(32), merkle_root(32),
    timestamp(4), bits(4), nonce(4).

    Hash ditampilkan sebagai hex digest SHA256d.
    Integer PoW ditafsirkan langsung dari hex tersebut (big-endian).
    """

    def __init__(
        self,
        version: int,
        previous_hash: str,
        merkle_root_hash: str,
        timestamp: int,
        bits: int,
        nonce: int = 0,
    ):
        for name, value in (
            ("version", version),
            ("timestamp", timestamp),
            ("bits", bits),
            ("nonce", nonce),
        ):
            if type(value) is not int or not 0 <= value <= UINT32_MAX:
                raise ValueError(f"{name} harus uint32")

        for name, value in (
            ("previous_hash", previous_hash),
            ("merkle_root", merkle_root_hash),
        ):
            if (
                not isinstance(value, str)
                or len(value) != 64
                or any(c not in "0123456789abcdef" for c in value)
            ):
                raise ValueError(f"{name} harus hex lowercase 64 karakter")

        self.version = version
        self.previous_hash = previous_hash
        self.merkle_root = merkle_root_hash
        self.timestamp = timestamp
        self.bits = bits
        self.nonce = nonce

    def serialize(self) -> bytes:
        raw = struct.pack(
            "<I32s32sIII",
            self.version,
            bytes.fromhex(self.previous_hash),
            bytes.fromhex(self.merkle_root),
            self.timestamp,
            self.bits,
            self.nonce,
        )
        if len(raw) != 80:
            raise AssertionError("ukuran header harus 80 byte")
        return raw

    def hash_bytes(self) -> bytes:
        return sha256d(self.serialize())

    def hash_hex(self) -> str:
        return self.hash_bytes().hex()

    def mine(self, pow_limit_bits: int, max_nonce: int = UINT32_MAX) -> bool:
        """Cari nonce valid; False jika rentang nonce habis."""
        if type(max_nonce) is not int or not 0 <= max_nonce <= UINT32_MAX:
            raise ValueError("max_nonce harus uint32")

        target = validate_target(self.bits, pow_limit_bits)

        for nonce in range(max_nonce + 1):
            self.nonce = nonce
            if int(self.hash_hex(), 16) <= target:
                return True

        return False

    def check_pow(self, pow_limit_bits: int) -> bool:
        target = validate_target(self.bits, pow_limit_bits)
        return int(self.hash_hex(), 16) <= target
