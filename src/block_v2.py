"""Struktur dan validasi blok V2 untuk blockchain PoW eksperimental."""

from dataclasses import dataclass

from src.consensus_v2 import BlockHeader, merkle_root
from src.transaction_v2 import TransactionV2
from src.coinbase_v2 import CoinbaseV2

MAX_BLOCK_TRANSACTIONS = 10_000
MAX_BLOCK_SIZE = 1_000_000


@dataclass
class BlockV2:
    height: int
    header: BlockHeader
    txids: list[str]
    transactions: tuple[TransactionV2 | CoinbaseV2, ...] | list[TransactionV2 | CoinbaseV2] | None = None

    def validate(
        self,
        pow_limit_bits: int,
        expected_previous_hash: str | None = None,
        expected_height: int | None = None,
        max_timestamp: int | None = None,
    ) -> bool:
        """Validasi struktur, transaksi, Merkle root, linkage, dan PoW."""
        if type(self.height) is not int or self.height < 0:
            raise ValueError("Height blok tidak valid")

        if not isinstance(self.header, BlockHeader):
            raise ValueError("Header blok tidak valid")

        if not isinstance(self.txids, list):
            raise ValueError("Daftar txids harus berupa list")

        if not 1 <= len(self.txids) <= MAX_BLOCK_TRANSACTIONS:
            raise ValueError("Jumlah transaksi blok tidak valid")

        if len(set(self.txids)) != len(self.txids):
            raise ValueError("Blok mengandung txid duplikat")

        if expected_height is not None:
            if type(expected_height) is not int or self.height != expected_height:
                raise ValueError("Height tidak sesuai urutan chain")

        if expected_previous_hash is not None:
            if self.header.previous_hash != expected_previous_hash:
                raise ValueError("Previous hash tidak cocok")

        if max_timestamp is not None:
            if type(max_timestamp) is not int or max_timestamp < 0:
                raise ValueError("Batas timestamp tidak valid")
            if self.header.timestamp > max_timestamp:
                raise ValueError("Timestamp blok terlalu jauh ke depan")

        # Jika transaksi lengkap tersedia, txid harus dihitung ulang
        # dari transaksi tersebut. Jangan mempercayai txids dari pemanggil.
        if self.transactions is not None:
            if not isinstance(self.transactions, (tuple, list)):
                raise ValueError("Transaksi blok harus berupa tuple atau list")

            if not 1 <= len(self.transactions) <= MAX_BLOCK_TRANSACTIONS:
                raise ValueError("Jumlah transaksi blok tidak valid")

            calculated_txids = []
            total_size = 0

            coinbase_positions = [
                i for i, tx in enumerate(self.transactions)
                if isinstance(tx, CoinbaseV2)
            ]
            if len(coinbase_positions) > 1:
                raise ValueError("Blok hanya boleh memiliki satu coinbase")
            if self.height > 0 and not coinbase_positions:
                raise ValueError("Blok non-genesis wajib memiliki Coinbase")
            if coinbase_positions and (
                self.height == 0 or coinbase_positions[0] != 0
            ):
                raise ValueError(
                    "Coinbase hanya boleh di posisi pertama blok non-genesis"
                )

            for tx in self.transactions:
                if isinstance(tx, CoinbaseV2):
                    tx.validate()
                    if tx.height != self.height:
                        raise ValueError("Tinggi coinbase tidak cocok dengan blok")
                elif isinstance(tx, TransactionV2):
                    tx.validate_structure()
                else:
                    raise ValueError("Blok berisi tipe transaksi yang tidak valid")

                serialized = tx.serialize()
                total_size += len(serialized)
                if total_size > MAX_BLOCK_SIZE:
                    raise ValueError("Ukuran transaksi blok melewati batas")
                calculated_txids.append(tx.txid())

            if len(set(calculated_txids)) != len(calculated_txids):
                raise ValueError("Blok mengandung transaksi duplikat")

            if calculated_txids != self.txids:
                raise ValueError("Txid tidak cocok dengan transaksi blok")

        calculated_root = merkle_root(self.txids)
        if self.header.merkle_root != calculated_root:
            raise ValueError("Merkle root tidak cocok dengan txids")

        if not self.header.check_pow(pow_limit_bits):
            raise ValueError("Proof of Work tidak valid")

        return True

    def validate_and_apply(
        self,
        utxo_set,
        *,
        pow_limit_bits: int,
        signature_verifier=None,
        address_from_public_key=None,
        expected_previous_hash: str | None = None,
        expected_height: int | None = None,
        max_timestamp: int | None = None,
        fee_sink=None,
        network_id=None,
    ) -> int:
        """Validasi blok lalu terapkan seluruh transaksi secara atomik."""
        from src.utxo_v2 import UTXOSet

        if not isinstance(utxo_set, UTXOSet):
            raise ValueError("UTXO set tidak valid")

        # Blok harus membawa transaksi lengkap sebelum UTXO dapat diubah.
        if self.transactions is None:
            raise ValueError("Blok tidak memiliki data transaksi lengkap")

        self.validate(
            pow_limit_bits,
            expected_previous_hash=expected_previous_hash,
            expected_height=expected_height,
            max_timestamp=max_timestamp,
        )

        if any(isinstance(tx, CoinbaseV2) for tx in self.transactions):
            raise ValueError(
                "Blok dengan Coinbase harus diproses melalui "
                "NodeV2.accept_block() agar aturan reward konsensus diterapkan"
            )

        return utxo_set.apply_transactions_atomically(
            self.transactions,
            signature_verifier=signature_verifier,
            address_from_public_key=address_from_public_key,
            fee_sink=fee_sink,
            network_id=network_id,
        )

    def hash_hex(self) -> str:
        return self.header.hash_hex()
