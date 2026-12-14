"""Experimental Block V1 for Kopi Chain.

Genesis block is empty. Ordinary blocks begin with exactly one CoinbaseV1.
These rules remain experimental and are not frozen consensus rules.
"""
from dataclasses import dataclass

from src.consensus_v2 import BlockHeader, merkle_root
from src.coinbase_v1 import CoinbaseV1
from src.transaction_v1 import TransactionV1

MAX_BLOCK_SIZE = 1_000_000
MAX_BLOCK_TRANSACTIONS = 10_000


@dataclass
class BlockV1:
    height: int
    header: BlockHeader
    transactions: tuple[CoinbaseV1 | TransactionV1, ...]

    def validate(
        self,
        pow_limit_bits: int,
        expected_height: int | None = None,
        expected_previous_hash: str | None = None,
        max_timestamp: int | None = None,
    ) -> bool:
        """Validasi struktur, Coinbase, linkage, Merkle root, dan PoW."""
        if type(self.height) is not int or self.height < 0:
            raise ValueError("height blok tidak valid")

        if expected_height is not None:
            if type(expected_height) is not int or self.height != expected_height:
                raise ValueError("height blok tidak sesuai")

        if not isinstance(self.header, BlockHeader):
            raise ValueError("header blok tidak valid")

        # Header dapat dimutasi setelah konstruksi; validasi ulang semua field.
        for name in ("version", "timestamp", "bits", "nonce"):
            value = getattr(self.header, name)
            if type(value) is not int or not 0 <= value <= 0xFFFFFFFF:
                raise ValueError(f"header {name} tidak valid")

        for name in ("previous_hash", "merkle_root"):
            value = getattr(self.header, name)
            if (
                not isinstance(value, str)
                or len(value) != 64
                or any(char not in "0123456789abcdef" for char in value)
            ):
                raise ValueError(f"header {name} tidak valid")


        if not isinstance(self.transactions, tuple):
            raise ValueError("transactions harus berupa tuple")

        if len(self.transactions) > MAX_BLOCK_TRANSACTIONS:
            raise ValueError("jumlah transaksi dalam blok melewati batas")

        if self.height == 0:
            if self.transactions:
                raise ValueError("Genesis harus kosong tanpa transaksi atau reward")
        else:
            if not self.transactions:
                raise ValueError("Blok biasa wajib memiliki Coinbase")
            if not isinstance(self.transactions[0], CoinbaseV1):
                raise ValueError("Coinbase wajib berada di indeks pertama")
            if self.transactions[0].block_height != self.height:
                raise ValueError("Height Coinbase tidak sama dengan height blok")
            if sum(isinstance(tx, CoinbaseV1) for tx in self.transactions) != 1:
                raise ValueError("Blok harus memiliki tepat satu Coinbase")

        if expected_previous_hash is not None:
            if self.header.previous_hash != expected_previous_hash:
                raise ValueError("hash blok sebelumnya tidak sesuai")

        if max_timestamp is not None:
            if type(max_timestamp) is not int or max_timestamp < 0:
                raise ValueError("batas timestamp tidak valid")
            if self.header.timestamp > max_timestamp:
                raise ValueError("timestamp blok melewati batas")

        txids = []
        total_size = 0

        for index, tx in enumerate(self.transactions):
            if isinstance(tx, CoinbaseV1):
                if self.height == 0 or index != 0:
                    raise ValueError("Posisi Coinbase tidak valid")
                tx.validate()
                serialized = tx.serialize()
            elif isinstance(tx, TransactionV1):
                if self.height == 0:
                    raise ValueError("Genesis tidak boleh berisi transaksi")
                tx.validate()
                serialized = tx.serialize()
            else:
                raise ValueError("Blok berisi objek transaksi yang tidak valid")

            total_size += len(serialized)
            if total_size > MAX_BLOCK_SIZE:
                raise ValueError("ukuran transaksi dalam blok melewati batas")

            txids.append(tx.txid())

        if len(set(txids)) != len(txids):
            raise ValueError("blok mengandung txid duplikat")

        calculated_root = merkle_root(txids)
        if self.header.merkle_root != calculated_root:
            raise ValueError("Merkle root blok tidak sesuai")

        if not self.header.check_pow(pow_limit_bits):
            raise ValueError("Proof of Work blok tidak valid")

        return True

    def validate_and_apply(
        self,
        utxo_set,
        *,
        network_id: str,
        pow_limit_bits: int,
        expected_height: int | None = None,
        expected_previous_hash: str | None = None,
        max_timestamp: int | None = None,
    ) -> int:
        """Validasi blok lalu terapkan state secara atomik."""
        from src.utxo_v1 import UTXOSetV1

        if not isinstance(utxo_set, UTXOSetV1):
            raise ValueError("UTXO set tidak valid")

        self.validate(
            pow_limit_bits,
            expected_height=expected_height,
            expected_previous_hash=expected_previous_hash,
            max_timestamp=max_timestamp,
        )

        # Genesis tidak menerbitkan koin dan tidak mengubah UTXO.
        if self.height == 0:
            return 0

        coinbase = self.transactions[0]
        if not isinstance(coinbase, CoinbaseV1):
            raise ValueError("Coinbase blok tidak valid")

        normal_transactions = self.transactions[1:]
        return utxo_set.apply_block_atomically(
            coinbase,
            normal_transactions,
            network_id=network_id,
            block_height=self.height,
        )
