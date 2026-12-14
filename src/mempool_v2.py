"""Mempool V2: validasi transaksi pending tanpa mengubah UTXO blockchain."""

from collections import OrderedDict
from threading import RLock

from src.transaction_v2 import TransactionV2
from src.utxo_v2 import UTXOSet


class MempoolV2:
    """Penyimpanan transaksi belum dikonfirmasi dengan validasi UTXO."""

    def __init__(self, node, *, max_transactions=5000):
        if type(max_transactions) is not int or not 1 <= max_transactions <= 100_000:
            raise ValueError("max_transactions tidak valid")

        if not isinstance(getattr(node, "utxo_set", None), UTXOSet):
            raise ValueError("Node harus memiliki UTXOSet")

        self.node = node
        self.max_transactions = max_transactions
        self._transactions = OrderedDict()
        self._lock = RLock()

    def __len__(self):
        with self._lock:
            return len(self._transactions)

    def txids(self):
        with self._lock:
            return tuple(self._transactions.keys())

    def transactions(self):
        with self._lock:
            return tuple(self._transactions.values())

    def get(self, txid):
        with self._lock:
            return self._transactions.get(txid)

    def _crypto_options(self):
        if self.node.signature_verifier is None:
            return {"network_id": self.node.network_id}

        return {
            "signature_verifier": self.node.signature_verifier,
            "address_from_public_key": self.node.address_from_public_key,
        }

    def _working_utxo(self):
        """Buat salinan UTXO aktif; tidak mengubah state node."""
        source = self.node.utxo_set

        with source._lock:
            working = UTXOSet(max_money=source.max_money)
            working._entries = source._entries.copy()
            working.issued_supply = source.issued_supply

        return working

    def _validate_sequence(self, transactions):
        """Validasi urutan transaksi pada salinan UTXO."""
        if not transactions:
            return

        working = self._working_utxo()
        candidate_height = self.node.chain.height() + 1
        working.apply_transactions_atomically(
            list(transactions),
            block_height=candidate_height,
            **self._crypto_options(),
        )

    def add_transaction(self, tx):
        """Validasi lalu masukkan transaksi pending."""
        if not isinstance(tx, TransactionV2):
            raise ValueError("Mempool hanya menerima TransactionV2")

        tx.validate_structure()
        txid = tx.txid()

        # Urutan lock mengikuti NodeV2: node lock lalu mempool lock.
        with self.node._lock:
            with self._lock:
                if txid in self._transactions:
                    return False

                if len(self._transactions) >= self.max_transactions:
                    raise ValueError("Mempool penuh")

                candidate = tuple(self._transactions.values()) + (tx,)

                # Memvalidasi seluruh urutan mencegah double-spend
                # dan mendukung transaksi anak dari transaksi pending.
                self._validate_sequence(candidate)

                self._transactions[txid] = tx
                return True

    def remove(self, txid):
        with self._lock:
            return self._transactions.pop(txid, None) is not None

    def remove_for_block(self, transactions):
        """Hapus transaksi terkonfirmasi lalu validasi ulang transaksi tersisa."""
        confirmed = set()

        for tx in transactions:
            if isinstance(tx, TransactionV2):
                confirmed.add(tx.txid())

        with self.node._lock:
            with self._lock:
                for txid in confirmed:
                    self._transactions.pop(txid, None)

                working = self._working_utxo()
                retained = OrderedDict()
                candidate_height = self.node.chain.height() + 1

                for txid, tx in self._transactions.items():
                    try:
                        working.apply_transactions_atomically(
                            [tx],
                            block_height=candidate_height,
                            **self._crypto_options(),
                        )
                    except (ValueError, TypeError, KeyError):
                        # Transaksi yang tidak lagi valid dibuang.
                        continue

                    retained[txid] = tx

                self._transactions = retained
                return len(retained)

    def clear(self):
        with self._lock:
            self._transactions.clear()
