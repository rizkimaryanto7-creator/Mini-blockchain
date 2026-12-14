"""Kriptografi transaksi Kopi Chain V2 eksperimental.

Mempertahankan alamat legacy Wallet: HASH160(public key raw 64-byte)
dan Base58Check dengan version byte 0x00 secara default.
"""

import copy
import hashlib
import re

from ecdsa import SECP256k1, SigningKey, VerifyingKey
from ecdsa.util import (
    sigdecode_der,
    sigencode_der,
    sigencode_der_canonize,
)

DOMAIN_TAG = b"KOPI-TX-SIGN-V2"
NETWORK_IDS = {"kopi-mainnet-1", "kopi-testnet-1"}
MAX_U64 = (1 << 64) - 1
MAX_NETWORK_ID_BYTES = 64
_HEX = re.compile(r"^(?:[0-9a-fA-F]{2})+$")
B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def sha256d(data: bytes) -> bytes:
    if not isinstance(data, bytes):
        raise ValueError("Data hash harus berupa bytes")
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def _private_key(private_key_hex: str) -> SigningKey:
    if not isinstance(private_key_hex, str) or not re.fullmatch(
        r"[0-9a-fA-F]{64}", private_key_hex
    ):
        raise ValueError("Private key harus berupa 32 byte hex")

    try:
        key = SigningKey.from_string(
            bytes.fromhex(private_key_hex), curve=SECP256k1
        )
    except (ValueError, AssertionError) as exc:
        raise ValueError("Private key secp256k1 tidak valid") from exc

    return key


def public_key_from_private_key(private_key_hex: str) -> str:
    """Public key raw X||Y, 64 byte, kompatibel dengan Wallet lama."""
    key = _private_key(private_key_hex)
    return key.get_verifying_key().to_string().hex()


def _load_public_key(public_key_hex: str) -> VerifyingKey:
    if not isinstance(public_key_hex, str) or not _HEX.fullmatch(
        public_key_hex
    ):
        raise ValueError("Public key harus berupa hex valid")

    try:
        raw = bytes.fromhex(public_key_hex)
        if len(raw) != 64:
            raise ValueError("Public key harus tepat 64 byte raw X||Y")
        return VerifyingKey.from_string(raw, curve=SECP256k1)
    except Exception as exc:
        raise ValueError("Public key secp256k1 tidak valid") from exc


def _base58_encode(data: bytes) -> str:
    number = int.from_bytes(data, "big")
    result = ""

    while number:
        number, remainder = divmod(number, 58)
        result = B58_ALPHABET[remainder] + result

    leading_zeros = len(data) - len(data.lstrip(b"\x00"))
    return B58_ALPHABET[0] * leading_zeros + result



_BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _bech32_polymod(values):
    generators = (0x3b6a57b2, 0x26508e6d, 0x1ea119fa,
                  0x3d4233dd, 0x2a1462b3)
    chk = 1
    for value in values:
        top = chk >> 25
        chk = ((chk & 0x1ffffff) << 5) ^ value
        for i, generator in enumerate(generators):
            if (top >> i) & 1:
                chk ^= generator
    return chk


def _bech32_hrp_expand(hrp):
    return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]


def _convert_bits(data, from_bits, to_bits, pad=True):
    acc = 0
    bits = 0
    result = []
    maxv = (1 << to_bits) - 1
    for value in data:
        if value < 0 or value >> from_bits:
            raise ValueError("Nilai data di luar rentang")
        acc = (acc << from_bits) | value
        bits += from_bits
        while bits >= to_bits:
            bits -= to_bits
            result.append((acc >> bits) & maxv)
    if pad:
        if bits:
            result.append((acc << (to_bits - bits)) & maxv)
    elif bits >= from_bits or ((acc << (to_bits - bits)) & maxv):
        raise ValueError("Padding Bech32 tidak valid")
    return result


def bech32_encode(hrp, payload):
    """Encode payload bytes menjadi Bech32 sesuai BIP-173."""
    if not isinstance(hrp, str) or not hrp or hrp.lower() != hrp:
        raise ValueError("HRP harus berupa teks lowercase yang tidak kosong")
    if any(ord(c) < 33 or ord(c) > 126 for c in hrp):
        raise ValueError("HRP mengandung karakter tidak valid")
    if not isinstance(payload, bytes):
        raise ValueError("Payload harus berupa bytes")

    data = _convert_bits(payload, 8, 5, pad=True)
    values = _bech32_hrp_expand(hrp) + data + [0] * 6
    polymod = _bech32_polymod(values) ^ 1
    checksum = [(polymod >> (5 * (5 - i))) & 31 for i in range(6)]
    encoded = hrp + "1" + "".join(
        _BECH32_CHARSET[v] for v in data + checksum
    )
    if len(encoded) > 90:
        raise ValueError("Alamat Bech32 melebihi 90 karakter")
    return encoded


def bech32_decode(address, expected_hrp=None):
    """Decode Bech32 dan kembalikan (HRP, payload bytes)."""
    if not isinstance(address, str) or not 8 <= len(address) <= 90:
        raise ValueError("Panjang alamat Bech32 tidak valid")
    if address.lower() != address and address.upper() != address:
        raise ValueError("Alamat Bech32 tidak boleh mencampur huruf besar/kecil")
    address = address.lower()
    pos = address.rfind("1")
    if pos < 1 or pos + 7 > len(address):
        raise ValueError("Pemisah atau checksum Bech32 tidak valid")
    hrp = address[:pos]
    if any(ord(c) < 33 or ord(c) > 126 for c in hrp):
        raise ValueError("HRP tidak valid")
    if expected_hrp is not None and hrp != expected_hrp:
        raise ValueError("HRP tidak cocok dengan jaringan yang diharapkan")
    try:
        data = [_BECH32_CHARSET.index(c) for c in address[pos + 1:]]
    except ValueError as exc:
        raise ValueError("Karakter Bech32 tidak valid") from exc
    if _bech32_polymod(_bech32_hrp_expand(hrp) + data) != 1:
        raise ValueError("Checksum Bech32 tidak valid")
    payload = bytes(_convert_bits(data[:-6], 5, 8, pad=False))
    return hrp, payload


def address_from_public_key(
    public_key_hex: str, version_byte=None, *, hrp="kopi"
) -> str:
    """
    Hitung alamat dari HASH160(public key raw 64-byte X||Y).
    Default Bech32 Kopi Chain; version_byte eksplisit mempertahankan
    kompatibilitas dengan alamat Base58Check legacy.
    """
    public_key = _load_public_key(public_key_hex)
    raw_public_key = public_key.to_string()
    key_hash = hashlib.new(
        "ripemd160", hashlib.sha256(raw_public_key).digest()
    ).digest()

    if version_byte is None:
        if hrp not in ("kopi", "tkopi"):
            raise ValueError("HRP jaringan tidak dikenal")
        return bech32_encode(hrp, key_hash)

    if not isinstance(version_byte, bytes) or len(version_byte) != 1:
        raise ValueError("version_byte harus tepat 1 byte")
    payload = version_byte + key_hash
    checksum = sha256d(payload)[:4]
    return _base58_encode(payload + checksum)

def _network_bytes(network_id: str) -> bytes:
    if not isinstance(network_id, str) or network_id not in NETWORK_IDS:
        raise ValueError("Network ID V2 tidak dikenal")

    raw = network_id.encode("ascii")
    if len(raw) > MAX_NETWORK_ID_BYTES:
        raise ValueError("Network ID terlalu panjang")
    return raw


def _length_prefixed(data: bytes) -> bytes:
    if not isinstance(data, bytes) or len(data) > 0xFFFFFFFF:
        raise ValueError("Field transaksi terlalu besar")
    return len(data).to_bytes(4, "little") + data


def signing_digest(
    transaction,
    network_id: str,
    input_index: int,
    prevout_amount: int,
    prevout_owner_address: str,
) -> bytes:
    """Digest V2 yang mengikat jaringan, input, nominal, pemilik, dan payload."""
    transaction.validate_structure()

    if type(input_index) is not int or not 0 <= input_index < len(
        transaction.inputs
    ):
        raise ValueError("Indeks input tidak valid")

    if type(prevout_amount) is not int or not 1 <= prevout_amount <= MAX_U64:
        raise ValueError("Nominal UTXO sebelumnya tidak valid")

    if (
        not isinstance(prevout_owner_address, str)
        or not prevout_owner_address
        or not prevout_owner_address.isprintable()
        or len(prevout_owner_address.encode("utf-8")) > 128
    ):
        raise ValueError("Alamat pemilik UTXO tidak valid")

    network = _network_bytes(network_id)
    owner = prevout_owner_address.encode("utf-8")
    payload = transaction.signing_payload()

    preimage = (
        DOMAIN_TAG
        + _length_prefixed(network)
        + input_index.to_bytes(4, "little")
        + prevout_amount.to_bytes(8, "little")
        + _length_prefixed(owner)
        + _length_prefixed(payload)
    )
    return sha256d(preimage)


def sign_transaction_v2(
    transaction,
    network_id: str,
    prevouts: list,
    private_keys: list,
):
    """Tandatangani semua input; prevouts berisi (amount, owner_address).

    Mengembalikan salinan transaksi dan tidak mengubah objek asal.
    Semua public key dipasang sebelum digest input mana pun dihitung.
    """
    transaction.validate_structure()

    if not isinstance(prevouts, list) or len(prevouts) != len(
        transaction.inputs
    ):
        raise ValueError("Jumlah prevouts harus sama dengan jumlah input")

    if not isinstance(private_keys, list) or len(private_keys) != len(
        transaction.inputs
    ):
        raise ValueError("Jumlah private key harus sama dengan jumlah input")

    _network_bytes(network_id)
    signed = copy.deepcopy(transaction)
    keys = [_private_key(value) for value in private_keys]

    # Tahap pertama: pasang SEMUA public key.
    for tx_input, key in zip(signed.inputs, keys):
        tx_input.public_key_hex = key.get_verifying_key().to_string().hex()
        tx_input.signature_hex = None

    # Tahap kedua: tanda tangani berdasarkan payload yang sudah stabil.
    for index, (tx_input, key, prevout) in enumerate(
        zip(signed.inputs, keys, prevouts)
    ):
        if not isinstance(prevout, (tuple, list)) or len(prevout) != 2:
            raise ValueError("Prevout harus berupa (amount, owner_address)")

        amount, owner_address = prevout
        public_key_hex = tx_input.public_key_hex

        if address_from_public_key(public_key_hex) != owner_address:
            raise ValueError(
                f"Private key input {index} bukan pemilik UTXO"
            )

        digest = signing_digest(
            signed, network_id, index, amount, owner_address
        )
        signature = key.sign_digest_deterministic(
            digest,
            hashfunc=hashlib.sha256,
            sigencode=sigencode_der_canonize,
        )
        tx_input.signature_hex = signature.hex()

    return signed


def verify_transaction_input_v2(
    transaction,
    network_id: str,
    input_index: int,
    prevout_amount: int,
    prevout_owner_address: str,
) -> bool:
    """Verifikasi public key, kepemilikan alamat, DER low-S, dan tanda tangan."""
    try:
        transaction.validate_structure()

        if type(input_index) is not int or not (
            0 <= input_index < len(transaction.inputs)
        ):
            return False

        tx_input = transaction.inputs[input_index]
        if tx_input.public_key_hex is None or tx_input.signature_hex is None:
            return False

        public_key = _load_public_key(tx_input.public_key_hex)
        if address_from_public_key(tx_input.public_key_hex) != (
            prevout_owner_address
        ):
            return False

        signature = bytes.fromhex(tx_input.signature_hex)
        if not 8 <= len(signature) <= 72:
            return False

        r, s = sigdecode_der(signature, SECP256k1.order)
        if not (1 <= r < SECP256k1.order):
            return False
        if not (1 <= s <= SECP256k1.order // 2):
            return False
        if sigencode_der(r, s, SECP256k1.order) != signature:
            return False

        digest = signing_digest(
            transaction,
            network_id,
            input_index,
            prevout_amount,
            prevout_owner_address,
        )
        return public_key.verify_digest(
            signature, digest, sigdecode=sigdecode_der
        )
    except Exception:
        return False
