"""UTXO V1 eksperimental untuk transaksi biner Kopi Chain."""

from dataclasses import dataclass
from threading import RLock

from src.crypto_v1 import key_hash_from_public_key, verify_digest
from src.transaction_v1 import TransactionV1
from src.coinbase_v1 import CoinbaseV1
from src.coinbase_validation_v1 import validate_coinbase_v1
from src.subsidy_v1 import COINBASE_MATURITY


DEFAULT_MAX_MONEY = 21_000_000 * 100_000_000


@dataclass(frozen=True)
class OutPointV1:
    txid: str
    index: int

    def validate(self):
        if (
            not isinstance(self.txid, str)
            or len(self.txid) != 64
            or any(c not in "0123456789abcdef" for c in self.txid)
        ):
            raise ValueError("txid harus hex lowercase 64 karakter")

        if type(self.index) is not int or not 0 <= self.index <= 0xFFFFFFFF:
            raise ValueError("index harus uint32")


@dataclass(frozen=True)
class UTXOEntryV1:
    amount: int
    recipient_key_hash: bytes
    is_coinbase: bool = False
    created_height: int | None = None

    def __post_init__(self):
        if type(self.amount) is not int or self.amount <= 0:
            raise ValueError("Jumlah UTXO tidak valid")
        if not isinstance(self.recipient_key_hash, bytes) or len(self.recipient_key_hash) != 20:
            raise ValueError("recipient_key_hash harus 20 byte")
        if type(self.is_coinbase) is not bool:
            raise ValueError("is_coinbase harus boolean")
        if self.is_coinbase:
            if type(self.created_height) is not int or self.created_height < 1:
                raise ValueError("UTXO Coinbase wajib memiliki created_height >= 1")
        elif self.created_height is not None:
            raise ValueError("UTXO biasa tidak boleh memiliki created_height")


class UTXOSetV1:
    """UTXO set eksperimental; bukan implementasi konsensus lengkap."""

    def __init__(self, max_money: int = DEFAULT_MAX_MONEY):
        if type(max_money) is not int or not 0 < max_money <= (1 << 64) - 1:
            raise ValueError("max_money tidak valid")

        self.max_money = max_money
        self.issued_supply = 0
        self._entries: dict[OutPointV1, UTXOEntryV1] = {}
        self._lock = RLock()

    def __len__(self):
        with self._lock:
            return len(self._entries)

    def get(self, outpoint: OutPointV1):
        outpoint.validate()
        with self._lock:
            return self._entries.get(outpoint)

    def add_genesis_output(
        self,
        outpoint: OutPointV1,
        amount: int,
        recipient_key_hash: bytes,
    ):
        """Helper setup/test saja; bukan mekanisme penerbitan koin."""
        outpoint.validate()

        if type(amount) is not int or not 0 < amount <= self.max_money:
            raise ValueError("Jumlah genesis output tidak valid")

        if (
            not isinstance(recipient_key_hash, bytes)
            or len(recipient_key_hash) != 20
        ):
            raise ValueError("recipient_key_hash harus 20 byte")

        with self._lock:
            if outpoint in self._entries:
                raise ValueError("Outpoint sudah ada")

            if self.issued_supply + amount > self.max_money:
                raise ValueError("Penerbitan genesis melebihi max_money")

            current_total = sum(
                entry.amount for entry in self._entries.values()
            )
            if current_total + amount > self.max_money:
                raise ValueError("Total suplai UTXO melebihi max_money")

            self._entries[outpoint] = UTXOEntryV1(
                amount=amount,
                recipient_key_hash=recipient_key_hash,
            )
            # Output genesis helper dianggap sudah diterbitkan.
            self.issued_supply += amount

    def apply_transaction(
        self,
        tx: TransactionV1,
        *,
        network_id: str,
        block_height: int | None = None,
    ) -> int:
        """Validasi dan terapkan transaksi biasa; kembalikan fee."""
        if not isinstance(tx, TransactionV1):
            raise ValueError("Transaksi harus TransactionV1")

        # Validasi struktur dan ukuran sebelum mengakses state.
        tx.validate()
        tx.serialize()

        if block_height is not None and (
            type(block_height) is not int or block_height < 1
        ):
            raise ValueError("block_height harus integer >= 1")

        with self._lock:
            input_entries = []
            seen = set()

            # Pastikan seluruh input tersedia sebelum ada perubahan state.
            for txin in tx.inputs:
                outpoint = OutPointV1(
                    txin.previous_txid,
                    txin.previous_output_index,
                )

                if outpoint in seen:
                    raise ValueError("Input ganda")
                seen.add(outpoint)

                entry = self._entries.get(outpoint)
                if entry is None:
                    raise ValueError(
                        "UTXO tidak tersedia atau sudah dibelanjakan"
                    )

                if entry.is_coinbase:
                    if block_height is None:
                        raise ValueError(
                            "block_height wajib untuk membelanjakan UTXO Coinbase"
                        )
                    if block_height < entry.created_height + COINBASE_MATURITY:
                        raise ValueError(
                            "UTXO Coinbase belum matang (maturity 100 blok)"
                        )

                input_entries.append(entry)

            input_total = 0
            for entry in input_entries:
                input_total += entry.amount
                if input_total > self.max_money:
                    raise ValueError("Total input melebihi batas suplai")

            output_total = 0
            for txout in tx.outputs:
                output_total += txout.amount
                if output_total > self.max_money:
                    raise ValueError("Total output melebihi batas suplai")

            if output_total > input_total:
                raise ValueError("Total output melebihi total input")

            # Validasi kepemilikan dan tanda tangan setiap input.
            for index, (txin, entry) in enumerate(
                zip(tx.inputs, input_entries)
            ):
                try:
                    actual_key_hash = key_hash_from_public_key(
                        txin.public_key
                    )
                except Exception as exc:
                    raise ValueError("Public key tidak valid") from exc

                if actual_key_hash != entry.recipient_key_hash:
                    raise ValueError("Public key bukan pemilik UTXO")

                try:
                    digest = tx.signing_digest(
                        network_id,
                        index,
                        entry.amount,
                        entry.recipient_key_hash,
                    )
                except Exception as exc:
                    raise ValueError("Signing digest tidak valid") from exc

                if not verify_digest(txin.public_key, txin.signature, digest):
                    raise ValueError("Tanda tangan digital tidak valid")

            fee = input_total - output_total
            txid = tx.txid()

            new_outpoints = [
                OutPointV1(txid, index)
                for index in range(len(tx.outputs))
            ]

            # Jangan menimpa UTXO yang sudah ada.
            for outpoint in new_outpoints:
                if outpoint in self._entries:
                    raise ValueError("Konflik outpoint output baru")

            # Semua validasi selesai. Perubahan state dilakukan di bawah lock.
            new_entries = {
                outpoint: UTXOEntryV1(
                    amount=output.amount,
                    recipient_key_hash=output.recipient_key_hash,
                )
                for outpoint, output in zip(new_outpoints, tx.outputs)
            }

            for txin in tx.inputs:
                del self._entries[
                    OutPointV1(
                        txin.previous_txid,
                        txin.previous_output_index,
                    )
                ]

            self._entries.update(new_entries)
            return fee

    def apply_transactions_atomically(
        self,
        transactions: tuple[TransactionV1, ...] | list[TransactionV1],
        *,
        network_id: str,
        block_height: int | None = None,
    ) -> int:
        """Terapkan seluruh transaksi blok; batalkan semuanya jika ada kegagalan."""
        if not isinstance(transactions, (tuple, list)) or not transactions:
            raise ValueError("Daftar transaksi blok tidak valid")
        if block_height is not None and (
            type(block_height) is not int or block_height < 1
        ):
            raise ValueError("block_height harus integer >= 1")

        with self._lock:
            # Kerjakan pada salinan agar state asli tidak berubah saat validasi.
            working = UTXOSetV1(max_money=self.max_money)
            working._entries = self._entries.copy()
            working.issued_supply = self.issued_supply

            total_fees = 0

            for tx in transactions:
                fee = working.apply_transaction(
                    tx,
                    network_id=network_id,
                    block_height=block_height,
                )
                total_fees += fee

            # Commit hanya jika semua transaksi berhasil.
            self._entries = working._entries
            self.issued_supply = working.issued_supply

            return total_fees


    def apply_block_atomically(
        self,
        coinbase: CoinbaseV1,
        transactions: tuple[TransactionV1, ...] | list[TransactionV1],
        *,
        network_id: str,
        block_height: int,
    ) -> int:
        """Terapkan transaksi dan Coinbase sebagai satu perubahan atomik."""
        if not isinstance(coinbase, CoinbaseV1):
            raise ValueError("Objek Coinbase V1 diperlukan")
        if not isinstance(transactions, (tuple, list)):
            raise ValueError("Daftar transaksi blok tidak valid")
        if type(block_height) is not int or block_height < 1:
            raise ValueError("block_height harus integer >= 1")

        coinbase.validate()
        if coinbase.block_height != block_height:
            raise ValueError("Height Coinbase tidak sama dengan height blok")

        with self._lock:
            working = UTXOSetV1(max_money=self.max_money)
            working._entries = self._entries.copy()
            working.issued_supply = self.issued_supply

            total_fees = 0
            for tx in transactions:
                total_fees += working.apply_transaction(
                    tx,
                    network_id=network_id,
                    block_height=block_height,
                )

            total_coinbase_output = validate_coinbase_v1(
                coinbase,
                block_height=block_height,
                total_fees=total_fees,
                current_money_supply=working.issued_supply,
                max_money=working.max_money,
            )
            new_issuance = max(0, total_coinbase_output - total_fees)

            if working.issued_supply + new_issuance > working.max_money:
                raise ValueError("Penerbitan melebihi max_money")

            txid = coinbase.txid()
            new_entries = {}
            for index, output in enumerate(coinbase.outputs):
                outpoint = OutPointV1(txid, index)
                if outpoint in working._entries or outpoint in new_entries:
                    raise ValueError("Konflik outpoint output Coinbase")
                new_entries[outpoint] = UTXOEntryV1(
                    amount=output.amount,
                    recipient_key_hash=output.recipient_key_hash,
                    is_coinbase=True,
                    created_height=block_height,
                )

            active_total = sum(
                entry.amount for entry in working._entries.values()
            ) + total_coinbase_output
            if active_total > working.max_money:
                raise ValueError("Total UTXO melebihi max_money")

            working._entries.update(new_entries)
            working.issued_supply += new_issuance

            # Commit setelah semua validasi berhasil.
            self._entries = working._entries
            self.issued_supply = working.issued_supply
            return total_fees
