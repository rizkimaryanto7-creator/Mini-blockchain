"""Struktur transaksi UTXO untuk blockchain V2 eksperimental."""

from dataclasses import dataclass
import hashlib
import json
import re


_HEX_256 = re.compile(r"^[0-9a-f]{64}$")
_HEX_BYTES = re.compile(r"^(?:[0-9a-f]{2})+$")

# Batas ukuran berdasarkan format kriptografi KOPI V2.
MAX_PUBLIC_KEY_HEX_LENGTH = 128  # 64 byte raw secp256k1
MAX_SIGNATURE_HEX_LENGTH = 144  # 72 byte DER maksimum


def _canonical_json(value: dict) -> bytes:
    """Representasi deterministik untuk hashing."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")


def _sha256d(data: bytes) -> bytes:
    first = hashlib.sha256(data).digest()
    return hashlib.sha256(first).digest()


@dataclass(frozen=True)
class OutPoint:
    """Referensi ke satu output transaksi sebelumnya."""
    txid: str
    output_index: int

    def validate(self) -> None:
        if not isinstance(self.txid, str) or not _HEX_256.fullmatch(self.txid):
            raise ValueError("txid harus berupa 64 karakter hex lowercase")
        if type(self.output_index) is not int or self.output_index < 0:
            raise ValueError("output_index harus integer nonnegatif")

    def to_dict(self) -> dict:
        self.validate()
        return {
            "txid": self.txid,
            "output_index": self.output_index,
        }


@dataclass
class TxInput:
    """Input menunjuk UTXO dan nantinya dibuktikan dengan tanda tangan."""
    outpoint: OutPoint
    public_key_hex: str | None = None
    signature_hex: str | None = None

    def validate(self) -> None:
        if not isinstance(self.outpoint, OutPoint):
            raise ValueError("outpoint tidak valid")
        self.outpoint.validate()

        if self.public_key_hex is not None:
            if (
                not isinstance(self.public_key_hex, str)
                or not _HEX_BYTES.fullmatch(self.public_key_hex)
            ):
                raise ValueError("Format public key hex tidak valid")
            if len(self.public_key_hex) > MAX_PUBLIC_KEY_HEX_LENGTH:
                raise ValueError("Public key melebihi batas 64 byte")

        if self.signature_hex is not None:
            if (
                not isinstance(self.signature_hex, str)
                or not _HEX_BYTES.fullmatch(self.signature_hex)
            ):
                raise ValueError("Format signature hex tidak valid")
            if len(self.signature_hex) > MAX_SIGNATURE_HEX_LENGTH:
                raise ValueError("Signature melebihi batas 72 byte")

    def to_dict(self, include_signatures: bool = True) -> dict:
        self.validate()
        result = {
            "outpoint": self.outpoint.to_dict(),
            "public_key_hex": self.public_key_hex,
        }
        if include_signatures:
            result["signature_hex"] = self.signature_hex
        return result


@dataclass(frozen=True)
class TxOutput:
    """Output berisi nominal integer dan alamat penerima."""
    amount: int
    recipient_address: str

    def validate(self) -> None:
        if type(self.amount) is not int or self.amount <= 0:
            raise ValueError("amount harus integer positif")
        if (
            not isinstance(self.recipient_address, str)
            or not self.recipient_address
            or len(self.recipient_address) > 128
            or not self.recipient_address.isprintable()
        ):
            raise ValueError("Alamat penerima tidak valid")

    def to_dict(self) -> dict:
        self.validate()
        return {
            "amount": self.amount,
            "recipient_address": self.recipient_address,
        }


@dataclass
class TransactionV2:
    """Transaksi UTXO; validasi saldo dan tanda tangan dilakukan terpisah."""
    inputs: list[TxInput]
    outputs: list[TxOutput]
    version: int = 1

    def validate_structure(self) -> None:
        if type(self.version) is not int or self.version != 1:
            raise ValueError("Versi transaksi tidak didukung")
        if not isinstance(self.inputs, list) or not self.inputs:
            raise ValueError("Transaksi harus memiliki minimal satu input")
        if not isinstance(self.outputs, list) or not self.outputs:
            raise ValueError("Transaksi harus memiliki minimal satu output")

        seen = set()
        for tx_input in self.inputs:
            if not isinstance(tx_input, TxInput):
                raise ValueError("Tipe input transaksi tidak valid")
            tx_input.validate()
            key = (tx_input.outpoint.txid, tx_input.outpoint.output_index)
            if key in seen:
                raise ValueError("Input duplikat: double-spend dalam transaksi")
            seen.add(key)

        for tx_output in self.outputs:
            if not isinstance(tx_output, TxOutput):
                raise ValueError("Tipe output transaksi tidak valid")
            tx_output.validate()

    def to_dict(self, include_signatures: bool = True) -> dict:
        self.validate_structure()
        return {
            "version": self.version,
            "inputs": [
                item.to_dict(include_signatures)
                for item in self.inputs
            ],
            "outputs": [item.to_dict() for item in self.outputs],
        }

    def serialize(self) -> bytes:
        """Serialisasi lengkap; signature termasuk dalam txid."""
        return _canonical_json(self.to_dict(include_signatures=True))

    def signing_payload(self) -> bytes:
        """Payload deterministik tanpa signature agar tidak self-referential."""
        return _canonical_json(self.to_dict(include_signatures=False))

    def txid(self) -> str:
        """ID transaksi sebagai SHA-256d dalam hex lowercase."""
        return _sha256d(self.serialize()).hex()
