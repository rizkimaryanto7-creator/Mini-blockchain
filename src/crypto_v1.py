"""Kriptografi Kopi Chain V1: secp256k1, DER, dan low-S."""

import hashlib

from ecdsa import SECP256k1, SigningKey, VerifyingKey
from ecdsa.util import (
    sigdecode_der,
    sigencode_der,
    sigencode_der_canonize,
)


def _hash160(data: bytes) -> bytes:
    sha = hashlib.sha256(data).digest()
    return hashlib.new("ripemd160", sha).digest()


def public_key_from_private_key(private_key_hex: str) -> bytes:
    """Turunkan public key SEC1 compressed 33 byte."""
    if not isinstance(private_key_hex, str):
        raise ValueError("Private key harus berupa hex string")

    try:
        raw = bytes.fromhex(private_key_hex)
    except ValueError as exc:
        raise ValueError("Private key bukan hex valid") from exc

    if len(raw) != 32:
        raise ValueError("Private key harus tepat 32 byte")

    try:
        key = SigningKey.from_string(raw, curve=SECP256k1)
    except (ValueError, AssertionError) as exc:
        raise ValueError("Private key secp256k1 tidak valid") from exc

    return key.get_verifying_key().to_string(encoding="compressed")


def key_hash_from_public_key(public_key: bytes) -> bytes:
    """HASH160 atas public key SEC1 compressed."""
    _load_public_key(public_key)
    return _hash160(public_key)


def _load_public_key(public_key: bytes) -> VerifyingKey:
    if (
        not isinstance(public_key, bytes)
        or len(public_key) != 33
        or public_key[0] not in (2, 3)
    ):
        raise ValueError("Public key harus SEC1 compressed 33 byte")

    try:
        return VerifyingKey.from_string(
            public_key,
            curve=SECP256k1,
            valid_encodings={"compressed"},
        )
    except Exception as exc:
        raise ValueError("Public key secp256k1 tidak valid") from exc


def sign_digest(private_key_hex: str, digest: bytes) -> bytes:
    """Tandatangani digest 32 byte tanpa melakukan hashing ulang pada pesan."""
    if not isinstance(digest, bytes) or len(digest) != 32:
        raise ValueError("Digest harus tepat 32 byte")

    public_key_from_private_key(private_key_hex)

    key = SigningKey.from_string(
        bytes.fromhex(private_key_hex),
        curve=SECP256k1,
    )

    return key.sign_digest_deterministic(
        digest,
        hashfunc=hashlib.sha256,  # Untuk nonce deterministik, bukan hash pesan.
        sigencode=sigencode_der_canonize,
    )


def verify_digest(
    public_key: bytes,
    signature: bytes,
    digest: bytes,
) -> bool:
    """Verifikasi DER kanonis, low-S, dan signature atas digest langsung."""
    if not isinstance(digest, bytes) or len(digest) != 32:
        return False

    if not isinstance(signature, bytes) or not 8 <= len(signature) <= 72:
        return False

    try:
        key = _load_public_key(public_key)
        r, s = sigdecode_der(signature, SECP256k1.order)

        # Tolak DER nonkanonis dan signature high-S.
        if sigencode_der(r, s, SECP256k1.order) != signature:
            return False
        if not (1 <= r < SECP256k1.order):
            return False
        if not (1 <= s <= SECP256k1.order // 2):
            return False

        return key.verify_digest(
            signature,
            digest,
            sigdecode=sigdecode_der,
        )
    except Exception:
        return False


def sign_transaction_input(
    transaction,
    network_id: str,
    input_index: int,
    prevout_amount: int,
    prevout_key_hash: bytes,
    private_key_hex: str,
):
    """Kembalikan transaksi baru dengan input terpilih ditandatangani."""
    from dataclasses import replace

    public_key = public_key_from_private_key(private_key_hex)

    if key_hash_from_public_key(public_key) != prevout_key_hash:
        raise ValueError("Private key tidak cocok dengan pemilik UTXO")

    digest = transaction.signing_digest(
        network_id,
        input_index,
        prevout_amount,
        prevout_key_hash,
    )
    signature = sign_digest(private_key_hex, digest)

    inputs = list(transaction.inputs)
    inputs[input_index] = replace(
        inputs[input_index],
        public_key=public_key,
        signature=signature,
    )

    return replace(transaction, inputs=tuple(inputs))
