"""Validasi dan identitas deterministik konfigurasi genesis V2."""
from dataclasses import dataclass
import hashlib
import json

from src.crypto_v2 import NETWORK_IDS


@dataclass(frozen=True)
class GenesisAllocation:
    address: str
    amount: int

    def validate(self, *, max_money: int) -> None:
        if (
            not isinstance(self.address, str)
            or not self.address
            or len(self.address) > 128
            or not self.address.isprintable()
        ):
            raise ValueError("Alamat alokasi genesis tidak valid")

        if type(self.amount) is not int or not 0 < self.amount <= max_money:
            raise ValueError("Jumlah alokasi genesis tidak valid")


@dataclass(frozen=True)
class GenesisConfig:
    network_id: str
    timestamp: int
    pow_limit_bits: int
    initial_bits: int
    max_money: int
    allocations: tuple[GenesisAllocation, ...]

    def validate(self) -> None:
        if self.network_id not in NETWORK_IDS:
            raise ValueError("Network ID tidak didukung crypto_v2")

        if type(self.timestamp) is not int or not 0 <= self.timestamp <= 0xFFFFFFFF:
            raise ValueError("Timestamp genesis harus berupa uint32")

        if type(self.pow_limit_bits) is not int:
            raise ValueError("pow_limit_bits tidak valid")

        if type(self.initial_bits) is not int:
            raise ValueError("initial_bits tidak valid")

        if type(self.max_money) is not int or self.max_money <= 0:
            raise ValueError("max_money harus positif")

        if not isinstance(self.allocations, tuple):
            raise ValueError("Allocations harus berupa tuple")

        total = 0
        for allocation in self.allocations:
            if not isinstance(allocation, GenesisAllocation):
                raise ValueError("Tipe alokasi genesis tidak valid")

            allocation.validate(max_money=self.max_money)
            total += allocation.amount

            if total > self.max_money:
                raise ValueError("Total alokasi melebihi max_money")

        if len({item.address for item in self.allocations}) != len(self.allocations):
            raise ValueError("Alamat alokasi genesis duplikat")

        from src.consensus_v2 import validate_target

        validate_target(self.pow_limit_bits, self.pow_limit_bits)
        validate_target(self.initial_bits, self.pow_limit_bits)

    def to_dict(self) -> dict:
        """Representasi kanonis; urutan alokasi tidak memengaruhi identitas."""
        self.validate()

        return {
            "network_id": self.network_id,
            "timestamp": self.timestamp,
            "pow_limit_bits": self.pow_limit_bits,
            "initial_bits": self.initial_bits,
            "max_money": self.max_money,
            "allocations": [
                {"address": item.address, "amount": item.amount}
                for item in sorted(self.allocations, key=lambda item: item.address)
            ],
        }

    def canonical_bytes(self) -> bytes:
        """Serialisasi JSON stabil untuk identitas konfigurasi."""
        return json.dumps(
            self.to_dict(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")

    def config_hash(self) -> str:
        """SHA-256 ber-domain khusus konfigurasi genesis, bukan hash blok."""
        payload = b"KOPI-GENESIS-CONFIG-V2\x00" + self.canonical_bytes()
        return hashlib.sha256(payload).hexdigest()

    def genesis_txid(self) -> str:
        """TXID deterministik untuk output alokasi konfigurasi genesis."""
        payload = b"KOPI-GENESIS-OUTPOINT-V2\x00" + bytes.fromhex(
            self.config_hash()
        )
        return hashlib.sha256(hashlib.sha256(payload).digest()).hexdigest()

    def to_genesis_outputs(self) -> tuple:
        """Buat tuple (OutPoint, amount, address) untuk state replay."""
        from src.transaction_v2 import OutPoint

        self.validate()
        txid = self.genesis_txid()

        return tuple(
            (OutPoint(txid, index), allocation.amount, allocation.address)
            for index, allocation in enumerate(
                sorted(self.allocations, key=lambda item: item.address)
            )
        )
