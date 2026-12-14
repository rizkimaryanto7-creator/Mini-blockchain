"""UTXO set untuk blockchain V2 eksperimental."""

from dataclasses import dataclass
from threading import RLock

from src.transaction_v2 import OutPoint, TransactionV2, _sha256d
from src.coinbase_v2 import CoinbaseV2
from src.subsidy_v1 import COINBASE_MATURITY, block_subsidy
from src.crypto_v2 import bech32_decode


@dataclass(frozen=True)
class UTXOEntry:
    amount: int
    recipient_address: str
    is_coinbase: bool = False
    created_height: int | None = None

    def __post_init__(self):
        if type(self.is_coinbase) is not bool:
            raise ValueError("Metadata Coinbase tidak valid")

        if self.is_coinbase:
            if type(self.created_height) is not int or self.created_height < 1:
                raise ValueError("Tinggi pembuatan Coinbase tidak valid")
        elif self.created_height is not None:
            raise ValueError("UTXO biasa tidak boleh memiliki created_height")


class UTXOSet:
    """Penyimpanan output yang belum dibelanjakan."""

    def __init__(self, max_money: int = 21_000_000 * 100_000_000):
        if type(max_money) is not int or max_money <= 0:
            raise ValueError("max_money harus integer positif")

        self.max_money = max_money
        self._entries: dict[OutPoint, UTXOEntry] = {}
        self.issued_supply = 0
        self._lock = RLock()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def _total_amount(self) -> int:
        """Hitung total nilai seluruh UTXO; panggil di dalam lock."""
        return sum(entry.amount for entry in self._entries.values())

    def get(self, outpoint: OutPoint) -> UTXOEntry | None:
        if not isinstance(outpoint, OutPoint):
            raise ValueError("OutPoint tidak valid")

        outpoint.validate()

        with self._lock:
            return self._entries.get(outpoint)

    def add_genesis_output(
        self,
        outpoint: OutPoint,
        amount: int,
        recipient_address: str,
    ) -> None:
        """Helper genesis untuk pengujian, bukan penerbitan koin produksi."""
        if not isinstance(outpoint, OutPoint):
            raise ValueError("OutPoint tidak valid")

        outpoint.validate()

        if type(amount) is not int or not 0 < amount <= self.max_money:
            raise ValueError("Jumlah output genesis tidak valid")

        if (
            not isinstance(recipient_address, str)
            or not recipient_address
            or len(recipient_address) > 128
            or not recipient_address.isprintable()
        ):
            raise ValueError("Alamat penerima tidak valid")

        with self._lock:
            if outpoint in self._entries:
                raise ValueError("OutPoint sudah ada")

            if self._total_amount() + amount > self.max_money:
                raise ValueError("Total suplai UTXO melebihi max_money")

            if self.issued_supply + amount > self.max_money:
                raise ValueError("Penerbitan historis melebihi max_money")

            self._entries[outpoint] = UTXOEntry(
                amount=amount,
                recipient_address=recipient_address,
            )
            self.issued_supply += amount

    def apply_transaction(
        self,
        tx: TransactionV2,
        *,
        signature_verifier=None,
        address_from_public_key=None,
        fee_sink=None,
        network_id=None,
        block_height: int | None = None,
    ) -> int:
        """
        Validasi dan terapkan satu transaksi biasa.

        signature_verifier(pubkey_hex, signature_hex, message_hash_hex)
        harus mengembalikan bool True hanya untuk signature yang valid.

        address_from_public_key(pubkey_hex) mengembalikan alamat pemilik.

        fee_sink(fee), jika diberikan, dipanggil sebelum commit UTXO.
        Callback tidak boleh melakukan efek eksternal yang tidak dapat
        dibatalkan. Pemanggil bertanggung jawab atas integrasi fee.
        """
        native_crypto = network_id is not None
        if native_crypto:
            if signature_verifier is not None or address_from_public_key is not None:
                raise ValueError("Mode native tidak boleh dicampur dengan callback")
            if not isinstance(network_id, str) or not network_id:
                raise ValueError("network_id tidak valid")
        else:
            if not callable(signature_verifier):
                raise ValueError("signature_verifier wajib berupa fungsi")
            if not callable(address_from_public_key):
                raise ValueError("address_from_public_key wajib berupa fungsi")

        if fee_sink is not None and not callable(fee_sink):
            raise ValueError("fee_sink harus berupa fungsi")

        if not isinstance(tx, TransactionV2):
            raise ValueError("Transaksi harus berupa TransactionV2")

        if block_height is not None and (
            type(block_height) is not int or block_height < 0
        ):
            raise ValueError("block_height transaksi tidak valid")

        with self._lock:
            tx.validate_structure()

            input_entries = []
            seen = set()

            for tx_input in tx.inputs:
                outpoint = tx_input.outpoint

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

                    if block_height < (
                        entry.created_height + COINBASE_MATURITY
                    ):
                        raise ValueError(
                            "UTXO Coinbase belum matang (maturity 100 blok)"
                        )

                input_entries.append(entry)

            input_total = sum(entry.amount for entry in input_entries)
            output_total = sum(output.amount for output in tx.outputs)

            if input_total > self.max_money or output_total > self.max_money:
                raise ValueError("Jumlah transaksi melebihi batas")

            if output_total > input_total:
                raise ValueError("Nilai output melebihi input")

            message_hash = (
                None if native_crypto
                else _sha256d(tx.signing_payload()).hex()
            )

            for input_index, (tx_input, entry) in enumerate(
                zip(tx.inputs, input_entries)
            ):
                pubkey = tx_input.public_key_hex
                signature = tx_input.signature_hex
                if not pubkey or not signature:
                    raise ValueError("Input tidak memiliki tanda tangan")

                try:
                    if native_crypto:
                        from src.crypto_v2 import (
                            address_from_public_key as native_address,
                            verify_transaction_input_v2,
                        )
                        owner_address = native_address(pubkey)
                    else:
                        owner_address = address_from_public_key(pubkey)
                except Exception as exc:
                    raise ValueError("Public key tidak valid") from exc

                if owner_address != entry.recipient_address:
                    raise ValueError("Public key bukan pemilik UTXO")

                try:
                    if native_crypto:
                        valid_signature = verify_transaction_input_v2(
                            tx, network_id, input_index,
                            entry.amount, entry.recipient_address,
                        )
                    else:
                        valid_signature = signature_verifier(
                            pubkey, signature, message_hash,
                        )
                except Exception as exc:
                    raise ValueError(
                        "Verifikasi tanda tangan gagal"
                    ) from exc

                if valid_signature is not True:
                    raise ValueError("Tanda tangan digital tidak valid")

            fee = input_total - output_total
            txid = tx.txid()

            new_entries = {}
            for index, output in enumerate(tx.outputs):
                outpoint = OutPoint(txid, index)

                if outpoint in self._entries:
                    raise ValueError("Konflik OutPoint output baru")

                new_entries[outpoint] = UTXOEntry(
                    amount=output.amount,
                    recipient_address=output.recipient_address,
                )

            new_total = self._total_amount() - input_total + output_total
            if new_total > self.max_money:
                raise ValueError("Total suplai UTXO melebihi max_money")

            # Callback dijalankan sebelum commit. Hindari callback dengan
            # efek eksternal yang tidak dapat dibatalkan.
            if fee_sink is not None:
                fee_sink(fee)

            # Seluruh validasi selesai; baru ubah state.
            for tx_input in tx.inputs:
                del self._entries[tx_input.outpoint]

            self._entries.update(new_entries)

            return fee


    def apply_block_atomically(
        self,
        coinbase: CoinbaseV2,
        transactions,
        *,
        block_height: int,
        expected_network_id: str,
        signature_verifier=None,
        address_from_public_key=None,
        network_id=None,
        fee_sink=None,
        founder_address=None,
        founder_activation_height=1,
    ) -> int:
        """Validasi dan commit transaksi biasa serta Coinbase sebagai satu operasi."""
        if not isinstance(coinbase, CoinbaseV2):
            raise ValueError("Coinbase V2 wajib ada")
        if type(block_height) is not int or block_height < 1:
            raise ValueError("Tinggi blok non-genesis tidak valid")
        if not isinstance(expected_network_id, str) or not expected_network_id:
            raise ValueError("Network ID wajib diisi")
        if not isinstance(transactions, (tuple, list)):
            raise ValueError("Daftar transaksi biasa tidak valid")
        if any(not isinstance(tx, TransactionV2) for tx in transactions):
            raise ValueError("Daftar transaksi berisi tipe yang tidak valid")
        if fee_sink is not None and not callable(fee_sink):
            raise ValueError("fee_sink harus berupa fungsi")

        coinbase.validate()
        if (
            type(founder_activation_height) is not int
            or founder_activation_height < 1
        ):
            raise ValueError("Tinggi aktivasi founder tidak valid")

        founder_active = (
            founder_address is not None
            and block_height >= founder_activation_height
        )
        if founder_address is not None:
            expected_hrp = (
                "kopi" if expected_network_id == "kopi-mainnet-1" else "tkopi"
            )
            try:
                bech32_decode(founder_address, expected_hrp=expected_hrp)
            except ValueError as exc:
                raise ValueError("Alamat founder konfigurasi tidak valid") from exc

        if founder_active:
            if coinbase.founder_address != founder_address:
                raise ValueError("Alamat founder Coinbase tidak cocok dengan konsensus")
        elif coinbase.founder_address is not None:
            raise ValueError("Founder Reward belum aktif pada tinggi blok ini")

        if coinbase.height != block_height:
            raise ValueError("Tinggi Coinbase tidak cocok")
        if coinbase.network_id != expected_network_id:
            raise ValueError("Network ID Coinbase tidak cocok")
        if coinbase.subsidy != block_subsidy(block_height):
            raise ValueError("Subsidi Coinbase tidak sesuai jadwal konsensus")

        with self._lock:
            working = UTXOSet(max_money=self.max_money)
            working._entries = self._entries.copy()
            working.issued_supply = self.issued_supply

            total_fees = 0
            if transactions:
                total_fees = working.apply_transactions_atomically(
                    transactions,
                    signature_verifier=signature_verifier,
                    address_from_public_key=address_from_public_key,
                    network_id=network_id,
                    block_height=block_height,
                )

            if coinbase.fees != total_fees:
                raise ValueError("Fee Coinbase tidak sama dengan fee aktual")

            if working.issued_supply + coinbase.subsidy > self.max_money:
                raise ValueError("Penerbitan historis melebihi batas suplai")

            founder_reward = (
                coinbase.subsidy * 5 // 100 if founder_active else 0
            )
            miner_reward = coinbase.subsidy - founder_reward + total_fees
            payout = founder_reward + miner_reward

            if working._total_amount() + payout > self.max_money:
                raise ValueError("Total UTXO melebihi max_money")

            miner_outpoint = OutPoint(coinbase.txid(), 0)
            miner_outpoint.validate()
            if miner_outpoint in working._entries:
                raise ValueError("OutPoint Coinbase miner sudah ada")
            if miner_reward:
                working._entries[miner_outpoint] = UTXOEntry(
                    amount=miner_reward,
                    recipient_address=coinbase.miner_address,
                    is_coinbase=True,
                    created_height=block_height,
                )

            if founder_reward:
                founder_outpoint = OutPoint(coinbase.txid(), 1)
                founder_outpoint.validate()
                if founder_outpoint in working._entries:
                    raise ValueError("OutPoint Coinbase founder sudah ada")
                working._entries[founder_outpoint] = UTXOEntry(
                    amount=founder_reward,
                    recipient_address=founder_address,
                    is_coinbase=True,
                    created_height=block_height,
                )

            if fee_sink is not None:
                fee_sink(total_fees)

            self._entries = working._entries
            self.issued_supply = working.issued_supply + coinbase.subsidy
            return total_fees

    def apply_transactions_atomically(
        self,
        transactions: tuple[TransactionV2, ...] | list[TransactionV2],
        *,
        signature_verifier=None,
        address_from_public_key=None,
        fee_sink=None,
        network_id=None,
        block_height: int | None = None,
    ) -> int:
        """Terapkan batch transaksi; batalkan perubahan UTXO jika gagal."""
        if not isinstance(transactions, (tuple, list)) or not transactions:
            raise ValueError("Daftar transaksi blok tidak valid")

        if block_height is not None and (
            type(block_height) is not int or block_height < 0
        ):
            raise ValueError("block_height batch tidak valid")

        native_crypto = network_id is not None
        if native_crypto:
            if signature_verifier is not None or address_from_public_key is not None:
                raise ValueError("Mode native tidak boleh dicampur dengan callback")
            if not isinstance(network_id, str) or not network_id:
                raise ValueError("network_id tidak valid")
        else:
            if not callable(signature_verifier):
                raise ValueError("signature_verifier wajib berupa fungsi")
            if not callable(address_from_public_key):
                raise ValueError("address_from_public_key wajib berupa fungsi")

        if fee_sink is not None and not callable(fee_sink):
            raise ValueError("fee_sink harus berupa fungsi")

        with self._lock:
            # Semua perubahan awal dilakukan di salinan terisolasi.
            working = UTXOSet(max_money=self.max_money)
            working._entries = self._entries.copy()

            total_fees = 0

            for tx in transactions:
                total_fees += working.apply_transaction(
                    tx,
                    signature_verifier=signature_verifier,
                    address_from_public_key=address_from_public_key,
                    network_id=network_id,
                    block_height=block_height,
                )

            # Callback hanya sekali setelah semua transaksi lolos.
            # Callback tetap harus menghindari efek eksternal yang
            # tidak bisa di-rollback jika callback melempar exception.
            if fee_sink is not None:
                fee_sink(total_fees)

            # Commit atomik untuk state UTXO.
            self._entries = working._entries

            return total_fees
